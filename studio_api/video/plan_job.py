"""
video.plan — the Auto Edit planning job (PHASE3_M5_PLAN.md §4.1): light lane,
data-only, input = one sequence revision (not media files).

  * the API runs the goal's preflight first (§3.0): media that need an M4
    analysis are listed (409 needs_analysis); still images never are
  * deduplicated by plan_key = SHA-256 over the sequence, base revision, goal,
    normalised parameters, analyser/planner versions and measurement models
  * at job start AND in on_commit under the write lock: owner, sequence live
    and in its project, every referenced media item live/owned/in the project
    and not purged, and the revision still equal to the base revision.
    A moved revision stores the plan as 'stale'; cancel, sequence delete or
    purge stores nothing
  * a non-default silence threshold runs one extra tracked silencedetect pass
    per media item over the original audio; YuNet framing for 9:16 also runs
    here. Both honour the job's cancel and time limit
"""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Optional

from ..db import transaction, utcnow
from ..jobs import repository as repo
from ..jobs.runner import JobType, register_job_type
from . import analysis, analyze, cutplan, faces, planner
from . import sequences as seqs
from .timeline import MediaFacts, TimelineError, validate_timeline

TYPE = "video.plan"


# ── media lookups on a plain connection (the job has no request context) ───

def _facts(row) -> MediaFacts:
    probe = json.loads(row["probe_json"] or "{}") if row["probe_json"] else {}
    if row["media_type"] == "image":
        return MediaFacts("image", None, False, False)
    return MediaFacts(row["media_type"], int(round((row["duration_s"] or 0) * 1_000_000)),
                      bool(probe.get("video")) and row["media_type"] == "video", bool(probe.get("audio")),
                      (probe.get("audio") or {}).get("channels"))


def lookup_for(conn, owner: int, project_id: str, used=()):
    used = set(used)

    def lookup(mid):
        r = conn.execute("SELECT * FROM media_assets WHERE id=? AND owner_user_id=? AND project_id=?"
                         " AND purged_at IS NULL", (mid, owner, project_id)).fetchone()
        if not r or r["media_type"] not in ("video", "audio", "image"):
            return None
        if r["deleted_at"] is not None and mid not in used:
            return None
        return _facts(r)
    return lookup


def media_info(conn, owner: int, doc: dict) -> dict:
    from .timeline import media_refs
    out = {}
    for mid in media_refs(doc):
        r = conn.execute("SELECT id, media_type, width, height, duration_s, storage_relpath, project_id"
                         " FROM media_assets WHERE id=? AND owner_user_id=? AND purged_at IS NULL",
                         (mid, owner)).fetchone()
        if r:
            out[mid] = {"type": r["media_type"], "width": r["width"], "height": r["height"],
                        "duration_s": r["duration_s"], "relpath": r["storage_relpath"], "project_id": r["project_id"]}
    return out


def base_document(conn, owner: int, seq_row, revision: int):
    """The base revision's document, validated again (normalised, duration)."""
    raw = seqs.revision_doc(conn, owner, seq_row["id"], revision)
    if raw is None:
        raise cutplan.PlanError("that revision no longer exists", code="stale")
    used = [r["media_id"] for r in conn.execute(
        "SELECT media_id FROM sequence_media WHERE sequence_id=? AND owner_user_id=?", (seq_row["id"], owner))]
    try:
        doc, dur, _w = validate_timeline(raw, lookup_for(conn, owner, seq_row["project_id"], used))
    except TimelineError as exc:
        raise cutplan.PlanError(f"the sequence refers to media that is no longer available ({exc.message})",
                                code="media_unavailable") from None
    return doc, dur


# ── keys, preflight, queueing ──────────────────────────────────────────────

def _model_hash(name: str) -> str:
    from .. import models
    try:
        return models.MODELS[name].sha256 if models.is_installed(name) else "none"
    except Exception:  # noqa: BLE001
        return "none"


def plan_key(sequence_id: str, base_revision: int, goal: str, params: dict) -> str:
    mode = {"analyzer": analysis.ANALYZER_VERSION, "planner": planner.PLANNER_VERSION,
            "plan": cutplan.PLAN_VERSION}
    if goal == "remove_silences":
        mode["measure"] = (f"silencedetect:{params['threshold_db']}" if params["source"] == "silence"
                           else f"silero:{_model_hash('silero_vad')}")
    if goal == "short_form":
        mode["speech"] = f"silero:{_model_hash('silero_vad')}"
        if params["aspect"] == "9:16":
            mode["faces"] = f"yunet:{_model_hash('yunet_face')}"
    blob = json.dumps({"sequence": sequence_id, "revision": base_revision, "goal": goal, "params": params,
                       "mode": mode}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def preflight(conn, owner: int, seq_row, goal: str, params: dict):
    """→ (missing media ids needing analysis, error code or None)."""
    doc, _dur = base_document(conn, owner, seq_row, seq_row["revision"])
    media = media_info(conn, owner, doc)
    need, code = planner.relevant_media(goal, params, doc, media)
    if code:
        return [], code
    missing = [mid for mid in need if analyze.cached(conn, owner, mid) is None]
    return missing, None


def active_job(conn, owner: int, key: str):
    return conn.execute(
        f"SELECT * FROM jobs WHERE owner_user_id=? AND type=? AND json_extract(config_json, '$.plan_key')=?"
        f" AND status IN ('queued',{','.join(repr(s) for s in repo.ACTIVE)}) ORDER BY created_at DESC LIMIT 1",
        (owner, TYPE, key)).fetchone()


def existing_plan(conn, owner: int, sequence_id: str, key: str):
    return conn.execute("SELECT * FROM cut_plans WHERE owner_user_id=? AND sequence_id=? AND plan_key=?"
                        " AND status='proposed' ORDER BY created_at DESC LIMIT 1",
                        (owner, sequence_id, key)).fetchone()


def queue(conn, owner: int, seq_row, goal: str, params: dict):
    """('plan', row) when an identical proposed plan exists, else ('job', job_id).
    Checked and created in one write transaction."""
    key = plan_key(seq_row["id"], seq_row["revision"], goal, params)
    with transaction(conn):
        row = existing_plan(conn, owner, seq_row["id"], key)
        if row:
            return "plan", row
        j = active_job(conn, owner, key)
        if j:
            return "job", j["id"]
        cfg = {"sequence_id": seq_row["id"], "base_revision": seq_row["revision"], "goal": goal,
               "params": params, "plan_key": key}
        return "job", repo.create_job_in_tx(conn, owner, TYPE, cfg, [], seq_row["project_id"])


# ── the job ────────────────────────────────────────────────────────────────

def _check_live(conn, owner: int, cfg: dict):
    """Owner, sequence live, project live, every referenced media item usable.
    Returns (sequence row, revision moved?)."""
    row = seqs.get(conn, owner, cfg["sequence_id"])
    if row is None:
        raise RuntimeError("The sequence was deleted.")
    if not conn.execute("SELECT 1 FROM projects WHERE id=? AND owner_user_id=? AND deleted_at IS NULL",
                        (row["project_id"], owner)).fetchone():
        raise RuntimeError("The project was deleted.")
    for r in conn.execute("SELECT m.id, m.purged_at, m.project_id FROM sequence_media sm JOIN media_assets m"
                          " ON m.id=sm.media_id AND m.owner_user_id=sm.owner_user_id"
                          " WHERE sm.sequence_id=? AND sm.owner_user_id=?", (row["id"], owner)):
        if r["purged_at"] is not None or r["project_id"] != row["project_id"]:
            raise RuntimeError("A file in the sequence was deleted.")
    return row, row["revision"] != cfg["base_revision"]


def _silence_pass(ctx, path, dur_s: float, threshold_db: int) -> list:
    log = ctx.tmp_dir / f"silence_{uuid.uuid4().hex[:8]}.log"
    ctx.ffmpeg([*ctx.thread_args(), "-i", str(path), "-map", "0:a:0", "-af",
                f"silencedetect=noise={int(threshold_db)}dB:d={analysis.SILENCE_MIN_S}", "-f", "null", "-"],
               duration_s=dur_s, step="Measuring silence at the chosen level", stderr_file=log)
    return [[round(a, 3), round(b, 3)] for a, b in
            analysis.parse_silence(log.read_text(encoding="utf-8", errors="replace"), dur_s)]


def _handler(ctx):
    from .. import storage
    cfg = ctx.config
    conn = ctx.worker.conn
    owner = ctx.owner_id
    seq_row, moved = _check_live(conn, owner, cfg)
    if moved:
        return {"stale": True, "config": cfg}
    ctx.progress(5, "Reading the sequence")
    doc, dur = base_document(conn, owner, seq_row, cfg["base_revision"])
    media = media_info(conn, owner, doc)
    goal, params = cfg["goal"], cfg["params"]
    need, code = planner.relevant_media(goal, params, doc, media)
    if code:
        raise RuntimeError(planner.MESSAGES[code])
    analyses = {}
    for mid in need:
        a = analyze.cached(conn, owner, mid)
        if a is None or "planning" not in a:
            raise RuntimeError("A file in the sequence has not been analysed yet.")
        analyses[mid] = a["planning"]
    overrides = None
    if goal == "remove_silences" and params["source"] == "silence" and params["threshold_db"] != analysis.SILENCE_DB:
        overrides = {}
        for k, mid in enumerate(need):
            m = media[mid]
            if m["type"] not in ("video", "audio"):
                continue
            path = storage.resolve_media(m["relpath"], owner, m["project_id"])
            ctx.progress(10 + 70 * k / max(1, len(need)), "Measuring silence at the chosen level")
            overrides[mid] = _silence_pass(ctx, path, float(m["duration_s"] or 0), params["threshold_db"])
    ctx.progress(82, "Planning")
    plan, report = planner.make_plan(goal, params, doc, seq_row["id"], cfg["base_revision"], media, analyses,
                                     overrides)
    if goal == "short_form" and params["aspect"] == "9:16":
        _frame_suggestions(ctx, plan, doc, media)
    plan = cutplan.validate_plan(plan, doc, dur, lambda mid: mid in media, seq_row["id"], cfg["base_revision"])
    ctx.progress(98, "Saving the plan")
    return {"stale": False, "config": cfg, "plan": plan, "report": report}


def _frame_suggestions(ctx, plan, doc, media):
    """Static per-item face-centred framing (R2): within each clip's own
    source range in the window; centred, and saying so, without a face/model."""
    from .. import storage
    have = faces.available()
    for op in plan["ops"]:
        framing, notes = [], []
        for it, mid, a, b, is_image in planner.framing_targets(doc, media, tuple(op["ranges"][0])):
            m = media[mid]
            if not have:
                framing.append({"item": it["id"], "x": 0.0, "basis": "centred_no_model"})
                continue
            path = storage.resolve_media(m["relpath"], ctx.owner_id, m["project_id"])
            if not is_image:
                from . import analyze as an
                proxy, _v = an._proxy_for(ctx, mid)
                path = proxy or path
            cx, found, n = faces.face_centre(path, a, b, is_image, ctx.cancelled)
            if cx is None:
                framing.append({"item": it["id"], "x": 0.0, "basis": "centred_no_face"})
                continue
            framing.append({"item": it["id"], "basis": "face",
                            "x": cutplan.portrait_offset(cx, int(m["width"] or 0), int(m["height"] or 0))})
        bases = {f["basis"] for f in framing}
        if "centred_no_model" in bases:
            notes.append("9:16: centred (face model not installed)")
        elif "centred_no_face" in bases and "face" in bases:
            notes.append("9:16: face-centred where a face was found, otherwise centred (static, not tracked)")
        elif "centred_no_face" in bases:
            notes.append("9:16: centred (no face found)")
        elif framing:
            notes.append("9:16: static face-centred framing (not tracked)")
        op["framing"] = framing
        op["notes"] = (op.get("notes", []) + notes)[:12]


def _on_commit(conn, job_row, result: dict) -> dict:
    owner = job_row["owner_user_id"]
    cfg = result["config"]
    row, moved = _check_live(conn, owner, cfg)
    stale = result.get("stale") or moved
    now = utcnow()
    pid = uuid.uuid4().hex
    plan = result.get("plan") or {"version": cutplan.PLAN_VERSION, "goal": cfg["goal"],
                                  "sequence_id": cfg["sequence_id"], "base_revision": cfg["base_revision"],
                                  "params": cfg["params"], "ripple_tracks": [], "ops": []}
    conn.execute("INSERT INTO cut_plans(id, owner_user_id, project_id, sequence_id, base_revision, goal,"
                 " params_json, plan_key, plan_json, report_json, status, applied_revision, job_id,"
                 " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,?,?,?)",
                 (pid, owner, row["project_id"], cfg["sequence_id"], cfg["base_revision"], cfg["goal"],
                  json.dumps(cfg["params"]), cfg["plan_key"], json.dumps(plan), json.dumps(result.get("report") or {}),
                  "stale" if stale else "proposed", job_row["id"], now, now))
    return {"plan_id": pid, "status": "stale" if stale else "proposed", "ops": len(plan["ops"])}


def _max_runtime(ctx) -> int:
    r = ctx.worker.conn.execute("SELECT duration_us FROM sequences WHERE id=? AND owner_user_id=?",
                                (ctx.config.get("sequence_id"), ctx.owner_id)).fetchone()
    return 900 + int(2 * ((r["duration_us"] if r else 0) / 1_000_000))


JOB = JobType(name=TYPE, handler=_handler, output_media_type=None, lane="light",
              on_commit=_on_commit, max_runtime_s=_max_runtime)


def register() -> None:
    register_job_type(JOB)


# ── plans: read, preview, apply, discard, new sequences ────────────────────

def plan_row(conn, owner: int, pid: str):
    return conn.execute("SELECT * FROM cut_plans WHERE id=? AND owner_user_id=?", (pid, owner)).fetchone()


def plan_dict(row) -> dict:
    return {"id": row["id"], "sequence_id": row["sequence_id"], "base_revision": row["base_revision"],
            "goal": row["goal"], "params": json.loads(row["params_json"]), "status": row["status"],
            "applied_revision": row["applied_revision"], "plan": json.loads(row["plan_json"]),
            "report": json.loads(row["report_json"]), "created_at": row["created_at"]}


def _types(media: dict) -> dict:
    return {k: v["type"] for k, v in media.items()}


def preview(conn, owner: int, prow, enabled) -> dict:
    """The applied result without writing anything (same function as apply)."""
    seq_row = seqs.get(conn, owner, prow["sequence_id"])
    if seq_row is None:
        raise cutplan.PlanError("the sequence was deleted", code="not_found")
    doc, dur = base_document(conn, owner, seq_row, prow["base_revision"])
    media = media_info(conn, owner, doc)
    plan = cutplan.validate_plan(json.loads(prow["plan_json"]), doc, dur, lambda mid: mid in media,
                                 prow["sequence_id"], prow["base_revision"])
    ids = cutplan.check_enabled(plan, enabled)
    out, report = cutplan.apply_plan(doc, plan, ids, _types(media))
    used = list(media)
    try:
        out, out_dur, warnings = validate_timeline(out, lookup_for(conn, owner, seq_row["project_id"], used))
    except TimelineError as exc:                     # never expected: a bug, not a user error
        raise cutplan.PlanError(f"the result failed validation ({exc.message})", code="apply_failed") from None
    report["duration_before_us"], report["duration_after_us"] = dur, out_dur
    return {"timeline": out, "duration_us": out_dur, "report": report, "warnings": warnings,
            "revision": seq_row["revision"]}


class StateConflict(Exception):
    pass


def apply(conn, owner: int, pid: str, enabled, base_revision: int) -> dict:
    """One BEGIN IMMEDIATE transaction: re-check, validate, apply, save with
    reason 'plan', and move the plan proposed → applied (exactly one row)."""
    with transaction(conn):
        prow = plan_row(conn, owner, pid)
        if prow is None:
            raise cutplan.PlanError("plan not found", code="not_found")
        if prow["status"] != "proposed":
            raise StateConflict(f"This plan is {prow['status']}.")
        if prow["goal"] == "short_form":
            raise cutplan.PlanError("short-form suggestions become new sequences", code="not_applicable")
        seq_row = seqs.get(conn, owner, prow["sequence_id"])
        if seq_row is None:
            raise cutplan.PlanError("the sequence was deleted", code="not_found")
        if not (base_revision == prow["base_revision"] == seq_row["revision"]):
            raise seqs.Conflict(seq_row)
        res = preview(conn, owner, prow, enabled)
        n_cut = len(res["report"]["removed"])
        label = {"remove_silences": "Remove silences", "dead_air": "Remove dead air",
                 "scene_markers": "Scene markers"}[prow["goal"]]
        if n_cut:
            removed = res["report"]["removed_us"] / 1_000_000
            label += f": {n_cut} cut{'s' if n_cut != 1 else ''}, −{int(removed // 60)}:{removed % 60:04.1f}"
        else:
            label += f": {len(enabled)} change{'s' if len(enabled) != 1 else ''}"
        new_rev = seqs.save_in_tx(conn, owner, prow["sequence_id"], base_revision, res["timeline"],
                                  res["duration_us"], reason="plan", label=label[:120])
        cur = conn.execute("UPDATE cut_plans SET status='applied', applied_revision=?, updated_at=?"
                           " WHERE id=? AND owner_user_id=? AND status='proposed'", (new_rev, utcnow(), pid, owner))
        if cur.rowcount != 1:
            raise StateConflict("This plan was changed by another request.")
    return {"revision": new_rev, "previous_revision": base_revision, "report": res["report"]}


def discard(conn, owner: int, pid: str) -> None:
    with transaction(conn):
        cur = conn.execute("UPDATE cut_plans SET status='discarded', updated_at=? WHERE id=? AND owner_user_id=?"
                           " AND status='proposed'", (utcnow(), pid, owner))
        if cur.rowcount != 1:
            if plan_row(conn, owner, pid) is None:
                raise cutplan.PlanError("plan not found", code="not_found")
            raise StateConflict("Only a proposed plan can be discarded.")


def create_sequences(conn, owner: int, pid: str, suggestion_ids, name_prefix: str) -> list:
    """New sequences from short-form suggestions (§2.5). The source sequence
    is never written. All in one transaction."""
    with transaction(conn):
        prow = plan_row(conn, owner, pid)
        if prow is None:
            raise cutplan.PlanError("plan not found", code="not_found")
        if prow["goal"] != "short_form" or prow["status"] != "proposed":
            raise StateConflict("Only proposed short-form suggestions can become sequences.")
        seq_row = seqs.get(conn, owner, prow["sequence_id"])
        if seq_row is None:
            raise cutplan.PlanError("the sequence was deleted", code="not_found")
        doc, dur = base_document(conn, owner, seq_row, prow["base_revision"])
        media = media_info(conn, owner, doc)
        plan = cutplan.validate_plan(json.loads(prow["plan_json"]), doc, dur, lambda mid: mid in media,
                                     prow["sequence_id"], prow["base_revision"])
        ids = cutplan.check_enabled(plan, suggestion_ids)
        aspect = plan["params"]["aspect"]
        made = []
        for n, op in enumerate(o for o in plan["ops"] if o["id"] in ids):
            out, report = cutplan.apply_keep_only(doc, op, _types(media), aspect=aspect)
            out, out_dur, _w = validate_timeline(out, lookup_for(conn, owner, seq_row["project_id"], list(media)))
            a, b = op["ranges"][0][0] / 1e6, op["ranges"][-1][1] / 1e6
            name = (f"{name_prefix} – clip {n + 1} ({int(a // 60)}:{int(a % 60):02d}–"
                    f"{int(b // 60)}:{int(b % 60):02d})")[:120]
            sid = seqs.create_in_tx(conn, owner, seq_row["project_id"], name, out, out_dur)
            made.append({"id": sid, "name": name, "duration_us": out_dur, "op": op["id"], "report": report})
    return made
