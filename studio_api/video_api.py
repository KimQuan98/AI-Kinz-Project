"""
/api/v2 — Video Studio routes (Phase 3). Same rules as api.py and
image_api.py: login required (enforced globally), the owner comes from the
session only, ids are validated, CSRF + Origin are checked on every
state-changing request, and other users' sequences answer 404.

  GET  /api/v2/projects/<pid>/sequences        POST (create)
  GET  /api/v2/sequences/<sid>                 (sequence, timeline, media facts)
  PUT  /api/v2/sequences/<sid>/timeline        (save; 409 on a stale base revision)
  PATCH / DELETE /api/v2/sequences/<sid>       (rename / remove)
  POST /api/v2/sequences/<sid>/duplicate
  GET  /api/v2/sequences/<sid>/revisions       GET .../revisions/<n>
  POST /api/v2/sequences/<sid>/restore         (restored copy becomes a new revision)
  GET  /api/v2/media/<mid>/derivatives         (prepare state + derivative files)
  GET  /api/v2/projects/<pid>/derivatives      (the same for every video/audio item)
  GET  /api/v2/media/<mid>/derivatives/<kind>  (proxy with Range, filmstrip, waveform)
  POST /api/v2/media/<mid>/prepare             (queue / rebuild derivatives)
  GET  /api/v2/media/<mid>/metadata            (fps, VFR, HDR, rotation, audio)
  POST /api/v2/media/<mid>/video-analyze       (queue analysis; cached result unless ?force=1)
  GET  /api/v2/media/<mid>/video-analysis      (cached analysis or null, latest job, speech engine)
  DELETE /api/v2/media/<mid>/video-analysis   (clear the cached analysis; cancels a waiting/running one)
  POST /api/v2/sequences/<sid>/plans           (Auto Edit plan job; 409 needs_analysis / conflict,
                                                422 no_measurable_audio / no_video_to_analyse)
  GET  /api/v2/sequences/<sid>/plan-preflight  (the same preflight as a read)
  GET  /api/v2/sequences/<sid>/plans           GET /api/v2/plans/<id>
  POST /api/v2/plans/<id>/preview | apply | discard | sequences
  GET  /api/v2/video/fonts                     (caption font manifest, M6)
  POST /api/v2/sequences/<sid>/captions/parse  ({media_id} of a project subtitle file → cues + report; no write)
  GET  /api/v2/sequences/<sid>/captions/<track>.srt|.vtt?revision=N   (export a saved revision)
  GET  /api/v2/video/transcription             (engines, Whisper models, languages; M6 S4)
  POST /api/v2/media/<mid>/transcribe          (202 job / 200 stored transcript; 422 engine_unavailable,
                                                model_not_installed, untested_combination, no_audio)
  GET  /api/v2/media/<mid>/transcript          DELETE (clear: cancels and deletes in one transaction)
       (all three take an optional caption track session: sequence_id + caption_track_id)
  POST /api/v2/sequences/<sid>/captions/from-transcript   (proposed cues + report; no write; 409 stale)
  GET  /api/v2/video/render-formats            (formats, presets and limits for the Render dialog; M7)
  POST /api/v2/sequences/<sid>/render          ({revision, settings} → 202 job; 409 needs_analysis /
                                                media_removed; 422 invalid settings)
  GET  /api/v2/sequences/<sid>/renders         (render history: jobs, revisions, settings, outputs)
  POST /api/v2/sequences/<sid>/renders/delete  ({job_ids} → deletes finished renders and their exports for good;
                                                409 still_running / in_use)
  POST /api/v2/sequences/<sid>/preview         ({revision, range?} → 202 job: Rendered preview, light lane)
  GET  /api/v2/previews/<key>                  (the caller's own preview file; Range; no-store)
  POST /api/v2/media/<mid>/stabilize           (202 job: a stabilised version of the video; 422 unavailable)
  GET  /api/v2/media/<mid>/stabilize           (the file's stabilised versions, active job, availability)

Every save re-validates the whole document (video/timeline.py) against a
media lookup limited to the caller's own media in the sequence's project.
"""
from __future__ import annotations

import json
import re

from flask import Blueprint, Response, jsonify, request, send_file

from . import storage
from .api import (NOT_A_JSON_OBJECT, _emit_job, _media_row, _project_row, _removed_media_row, _valid_id, db, err,
                  json_object)
from .media_validation import MediaValidationError
from .security import current_owner_id
from .video import sequences as seqs
from .video.timeline import LIMITS, MediaFacts, TimelineError, new_timeline, validate_timeline

bp = Blueprint("studio_video", __name__, url_prefix="/api/v2")

SEQUENCE_PROJECT_KINDS = ("video", "mixed")


@bp.errorhandler(seqs.MediaUnavailable)
def _media_unavailable(exc):
    # Found inside the save transaction (a concurrent remove / permanent delete).
    return jsonify({"error": str(exc), "path": None}), 422


@bp.errorhandler(seqs.NotFound)
def _sequence_gone(_exc):
    return err("Sequence or project not found.", 404)
CLIENT_REASONS = ("autosave", "manual", "keep_mine")
_TAB = re.compile(r"^[a-z0-9]{6,32}$")


# ── helpers ────────────────────────────────────────────────────────────────

def _facts(row) -> MediaFacts:
    try:
        probe = json.loads(row["probe_json"] or "{}")
    except ValueError:
        probe = {}
    if row["media_type"] == "image":
        return MediaFacts("image", None, False, False)
    dur = row["duration_s"]
    return MediaFacts(row["media_type"], int(round((dur or 0) * 1_000_000)),
                      bool(probe.get("video")) and row["media_type"] == "video",
                      bool(probe.get("audio")),
                      (probe.get("audio") or {}).get("channels"))


def media_lookup(owner: int, project_id: str, already_used=()):
    """lookup(media_id) → MediaFacts, or None when the item is not the caller's,
    not in this project, not usable on a timeline, or removed. A removed item
    that the sequence already uses is still accepted so saving never gets
    stuck; previews and renders refuse it (M7)."""
    used = set(already_used)

    def lookup(mid: str):
        r = db().execute("SELECT * FROM media_assets WHERE id=? AND owner_user_id=? AND project_id=?",
                         (mid, owner, project_id)).fetchone()
        if not r or r["media_type"] not in ("video", "audio", "image"):
            return None
        if r["deleted_at"] is not None and mid not in used:
            return None
        return _facts(r)
    return lookup


def _used_media(owner: int, sid: str) -> list:
    return [r["media_id"] for r in db().execute(
        "SELECT media_id FROM sequence_media WHERE sequence_id=? AND owner_user_id=?", (sid, owner))]


def _media_info(owner: int, doc: dict) -> list:
    """Facts the editor needs about every item the timeline uses."""
    from .video.timeline import media_refs
    out = []
    for mid in media_refs(doc):
        r = db().execute("SELECT * FROM media_assets WHERE id=? AND owner_user_id=?", (mid, owner)).fetchone()
        if not r:
            continue
        f = _facts(r)
        out.append({"id": r["id"], "filename": r["original_filename"], "media_type": r["media_type"],
                    "duration_us": f.duration_us, "has_video": f.has_video, "has_audio": f.has_audio,
                    "audio_channels": f.channels if f.has_audio else None,
                    "width": r["width"], "height": r["height"], "removed": r["deleted_at"] is not None,
                    "url": f"/api/v2/media/{r['id']}/file"})
    return out


def _removed_warnings(owner: int, doc: dict) -> list:
    removed = [m["id"] for m in _media_info(owner, doc) if m["removed"]]
    if not removed:
        return []
    return [{"code": "media_removed", "media": removed,
             "message": "Some clips use media that was removed from the project. They must be replaced "
                        "or deleted before this sequence can be rendered."}]


def _sequence_or_404(sid: str):
    if not _valid_id(sid):
        return None
    return seqs.get(db(), current_owner_id(), sid)


def _full(row, warnings=None) -> dict:
    owner = current_owner_id()
    doc = json.loads(row["timeline_json"])
    return {"sequence": seqs.summary(row), "timeline": doc, "media": _media_info(owner, doc),
            "warnings": (warnings or []) + _removed_warnings(owner, doc)}


def _emit(row, tab):
    from . import sockets
    sockets.emit_sequence(row["owner_user_id"], {"sequence_id": row["id"], "revision": row["revision"],
                                                 "tab": tab if isinstance(tab, str) and _TAB.match(tab) else None})


def _name(value, default=None):
    if value is None:
        value = default or ""
    if not isinstance(value, str):                    # a wrong type is refused, not converted
        raise ValueError("Sequence name must be text.")
    name = value.strip()
    if not 1 <= len(name) <= 120:
        raise ValueError("Sequence name must be 1–120 characters.")
    return name


def _too_large() -> bool:
    return (request.content_length or 0) > LIMITS["doc_bytes"] + 64 * 1024


# ── sequences ──────────────────────────────────────────────────────────────

@bp.get("/projects/<pid>/sequences")
def list_sequences(pid):
    owner = current_owner_id()
    if not _valid_id(pid) or not _project_row(pid, owner):
        return err("Project not found.", 404)
    return jsonify({"sequences": [seqs.summary(r) for r in seqs.list_for_project(db(), owner, pid)]})


@bp.post("/projects/<pid>/sequences")
def create_sequence(pid):
    owner = current_owner_id()
    p = _project_row(pid, owner) if _valid_id(pid) else None
    if not p:
        return err("Project not found.", 404)
    if p["kind"] not in SEQUENCE_PROJECT_KINDS:
        return err("Sequences belong to video projects.", 400)
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    try:
        name = _name(body.get("name"), "Sequence 1")
    except ValueError as exc:
        return err(str(exc), 422)
    raw = new_timeline()
    if body.get("settings") is not None:
        if not isinstance(body["settings"], dict):
            return err("settings must be an object.", 422)
        raw["settings"] = {**raw["settings"], **body["settings"]}
    try:
        doc, duration, warnings = validate_timeline(raw, media_lookup(owner, pid))
    except TimelineError as exc:
        return jsonify({"error": exc.message, "path": exc.path}), 422
    sid = seqs.create(db(), owner, pid, name, doc, duration)
    return jsonify(_full(seqs.get(db(), owner, sid), warnings)), 201


@bp.get("/sequences/<sid>")
def get_sequence(sid):
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    return jsonify(_full(row))


def _locked_track_change(old: dict, new: dict):
    """U8 (M8 S2): a track locked in the stored revision is not removed, and while it stays locked
    its contents (items, or cues for a caption track) do not change, a caption track keeps its
    style (track position included) and language, and it keeps its place among the tracks of its
    kind: it does not move and no track moves past it (commands.ts moveTrack). Order is compared
    among the tracks in both documents, so adding a track or deleting an unlocked one is not a
    move. Renaming or hiding it is allowed, as in the editor. A document that unlocks it may change
    it in the same save (owner decision: the editor's autosave coalesces an Unlock and the next
    edit). → (message, path) or None."""
    new_tracks = {t["id"]: (i, t) for i, t in enumerate(new["tracks"])}
    common = {t["id"] for t in old.get("tracks", [])} & new_tracks.keys()

    def before(doc, tid, kind):
        ids = [t["id"] for t in doc["tracks"] if t["kind"] == kind and t["id"] in common]
        return set(ids[:ids.index(tid)])

    for t in old.get("tracks", []):
        if not t.get("locked"):
            continue
        key = "cues" if t["kind"] == "caption" else "items"
        hit = new_tracks.get(t["id"])
        if hit is None:
            return f"track '{t['name']}' is locked, so it cannot be removed; unlock it first", "tracks"
        i, nt = hit
        if not nt["locked"]:
            continue
        if nt["kind"] != t["kind"] or nt.get(key, []) != t.get(key, []):
            return (f"track '{t['name']}' is locked; unlock it and save before editing it",
                    f"tracks[{i}].{key}")
        if t["kind"] == "caption":
            for field, what in (("style", "style or position"), ("language", "language")):
                if nt.get(field) != t.get(field):
                    return (f"track '{t['name']}' is locked, so its caption {what} cannot change; unlock it first",
                            f"tracks[{i}].{field}")
        if before(old, t["id"], t["kind"]) != before(new, t["id"], t["kind"]):
            return (f"track '{t['name']}' is locked, so it cannot be moved and no track can move past it; "
                    "unlock it first", f"tracks[{i}]")
    return None


@bp.put("/sequences/<sid>/timeline")
def save_timeline(sid):
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    if _too_large():
        return err("The timeline is larger than 2 MB.", 413)
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return err("Expected a JSON object.", 400)
    base = body.get("base_revision")
    if isinstance(base, bool) or not isinstance(base, int) or base < 1:
        return err("base_revision must be the revision this edit started from.", 422)
    reason = body.get("reason", "autosave")
    if reason not in CLIENT_REASONS:
        return err(f"reason must be one of {', '.join(CLIENT_REASONS)}.", 422)
    label = body.get("label")
    if label is not None and (not isinstance(label, str) or len(label.strip()) > 120):
        return err("label must be text of at most 120 characters.", 422)
    try:
        doc, duration, warnings = validate_timeline(
            body.get("timeline"), media_lookup(owner, row["project_id"], _used_media(owner, sid)))
    except TimelineError as exc:
        return jsonify({"error": exc.message, "path": exc.path}), 422
    # A stale base is left to seqs.save, which answers it with 409 as before.
    if base == row["revision"]:
        locked = _locked_track_change(json.loads(row["timeline_json"]), doc)
        if locked:
            return jsonify({"error": locked[0], "path": locked[1], "code": "track_locked"}), 422
    try:
        rev = seqs.save(db(), owner, sid, base, doc, duration, reason,
                        label.strip() if isinstance(label, str) and label.strip() else None)
    except seqs.Conflict as c:
        return jsonify({"error": "This sequence was changed in another tab or window.",
                        "current": _full(c.row)}), 409
    except seqs.NotFound:
        return err("Sequence not found.", 404)
    row = seqs.get(db(), owner, sid)
    _emit(row, body.get("tab"))
    return jsonify({"revision": rev, "duration_us": duration, "timeline": doc,
                    "warnings": warnings + _removed_warnings(owner, doc)})


@bp.patch("/sequences/<sid>")
def rename_sequence(sid):
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    try:
        name = _name(body.get("name"))
    except ValueError as exc:
        return err(str(exc), 422)
    seqs.rename(db(), current_owner_id(), sid, name)
    return jsonify({"sequence": seqs.summary(seqs.get(db(), current_owner_id(), sid))})


@bp.delete("/sequences/<sid>")
def delete_sequence(sid):
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    seqs.remove(db(), current_owner_id(), sid)
    return jsonify({"ok": True})


@bp.post("/sequences/<sid>/duplicate")
def duplicate_sequence(sid):
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    try:
        name = _name(body.get("name"), f"{row['name']} copy"[:120])
        doc, duration, _w = validate_timeline(json.loads(row["timeline_json"]),
                                              media_lookup(owner, row["project_id"]))
    except ValueError as exc:
        msg = exc.message if isinstance(exc, TimelineError) else str(exc)
        return err(msg, 422)
    new_id = seqs.create(db(), owner, row["project_id"], name, doc, duration, reason="duplicate")
    return jsonify(_full(seqs.get(db(), owner, new_id))), 201


@bp.get("/sequences/<sid>/revisions")
def list_revisions(sid):
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    return jsonify({"current": row["revision"], "revisions": [
        {"revision": r["revision"], "reason": r["reason"], "label": r["label"],
         "pinned": bool(r["pinned"]), "created_at": r["created_at"]}
        for r in seqs.revisions(db(), current_owner_id(), sid)]})


@bp.get("/sequences/<sid>/revisions/<int:rev>")
def get_revision(sid, rev):
    row = _sequence_or_404(sid)
    doc = seqs.revision_doc(db(), current_owner_id(), sid, rev) if row else None
    if doc is None:
        return err("Revision not found.", 404)
    return jsonify({"revision": rev, "timeline": doc})


@bp.post("/sequences/<sid>/restore")
def restore_revision(sid):
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    rev, base = body.get("revision"), body.get("base_revision")
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 1 for v in (rev, base)):
        return err("revision and base_revision must be revision numbers.", 422)
    old = seqs.revision_doc(db(), owner, sid, rev)
    if old is None:
        return err("Revision not found.", 404)
    try:
        doc, duration, warnings = validate_timeline(
            old, media_lookup(owner, row["project_id"], _used_media(owner, sid)))
    except TimelineError as exc:
        return jsonify({"error": f"This revision can no longer be restored: {exc.message}",
                        "path": exc.path}), 422
    try:
        new_rev = seqs.save(db(), owner, sid, base, doc, duration, "restore", f"Restored revision {rev}")
    except seqs.Conflict as c:
        return jsonify({"error": "This sequence was changed in another tab or window.",
                        "current": _full(c.row)}), 409
    row = seqs.get(db(), owner, sid)
    _emit(row, body.get("tab"))
    return jsonify({"revision": new_rev, "duration_us": duration, "timeline": doc, "warnings": warnings})


# ── derivatives (M2) ───────────────────────────────────────────────────────

DERIVATIVE_MIME = {"proxy": "video/mp4", "filmstrip": "image/jpeg", "waveform": "application/json"}


def _av_media(mid: str, owner: int):
    """The caller's video/audio item: live, or removed but still on disk (a
    sequence may still use it). Purged and other users' items are 404."""
    m = _media_row(mid, owner) or _removed_media_row(mid, owner)
    return m if m and m["media_type"] in ("video", "audio") else None


@bp.get("/media/<mid>/derivatives")
def media_derivatives(mid):
    from .video import prepare
    owner = current_owner_id()
    m = _av_media(mid, owner)
    if not m:
        return err("Media not found.", 404)
    return jsonify(prepare.status(db(), owner, m))


@bp.get("/media/<mid>/derivatives/<kind>")
def media_derivative_file(mid, kind):
    owner = current_owner_id()
    if kind not in DERIVATIVE_MIME:
        return err("Unknown derivative.", 404)
    m = _av_media(mid, owner)
    if not m:
        return err("Media not found.", 404)
    d = db().execute("SELECT storage_relpath FROM media_derivatives WHERE media_id=? AND owner_user_id=?"
                     " AND kind=?", (mid, owner, kind)).fetchone()
    if not d:
        return err("Not prepared yet.", 404)
    try:
        path = storage.resolve_media(d["storage_relpath"], owner, m["project_id"])
    except (PermissionError, ValueError):
        return err("Not prepared yet.", 404)
    if not path.is_file():
        return err("The file is missing; prepare it again.", 410)
    # conditional=True: Range requests (206) for seeking in the proxy, ETag.
    resp = send_file(path, mimetype=DERIVATIVE_MIME[kind], conditional=True, etag=True, max_age=0)
    resp.headers["Cache-Control"] = "private, no-cache"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@bp.post("/media/<mid>/prepare")
def prepare_media(mid):
    from .video import prepare
    owner = current_owner_id()
    m = _media_row(mid, owner)           # only live items can be (re)prepared
    if not m or m["media_type"] not in ("video", "audio"):
        return err("Media not found.", 404)
    job_id = prepare.queue(db(), owner, m)
    return jsonify({"job_id": job_id, **prepare.status(db(), owner, m)}), 202


@bp.post("/media/<mid>/video-analyze")
def video_analyze(mid):
    """Queue an analysis (plan §6). A cached result for the current analyser
    version is returned instead unless ?force=1. Only live items."""
    from .video import analyze
    owner = current_owner_id()
    m = _media_row(mid, owner)
    if not m or m["media_type"] not in ("video", "audio"):
        return err("Media not found.", 404)
    if request.args.get("force") != "1":
        hit = analyze.cached(db(), owner, mid)
        if hit:
            return jsonify({"analysis": hit, "job": None, "cached": True})
    job_id = analyze.queue(db(), owner, m)
    return jsonify({"analysis": None, "job": analyze.job_status(db(), owner, mid), "job_id": job_id,
                    "cached": False}), 202


@bp.get("/media/<mid>/video-analysis")
def video_analysis(mid):
    """The cached analysis for the current analyser version (null when not
    analysed yet) and the latest analysis job. Owner-checked; a removed item
    that is still on disk can be read, a purged or another user's item is 404."""
    from .video import analysis as an, analyze
    owner = current_owner_id()
    m = _av_media(mid, owner)
    if not m:
        return err("Media not found.", 404)
    from .video import vad
    return jsonify({"analysis": analyze.cached(db(), owner, mid), "job": analyze.job_status(db(), owner, mid),
                    "analyzer_version": an.ANALYZER_VERSION,
                    "speech_detection": {"installed": vad.available(), "engine": vad.ENGINE if vad.available() else None}})


@bp.delete("/media/<mid>/video-analysis")
def video_analysis_clear(mid):
    """Clear the cached analysis of one of the caller's video/audio files and
    cancel its waiting or running analysis (one transaction; see
    analyze.clear). The file, its preview copy, filmstrip, waveform,
    sequences, revisions and Auto Edit plans are never touched. Another
    user's or a purged item is 404; CSRF and Origin are required."""
    from .video import analyze
    owner = current_owner_id()
    m = _av_media(mid, owner)
    if not m:
        return err("Media not found.", 404)
    out = analyze.clear(db(), owner, mid)
    return jsonify({"analysis": None, "job": analyze.job_status(db(), owner, mid), **out})


@bp.get("/media/<mid>/metadata")
def media_metadata(mid):
    from .video import probe
    owner = current_owner_id()
    m = _av_media(mid, owner)
    if not m:
        return err("Media not found.", 404)
    try:
        path = storage.resolve_media(m["storage_relpath"], owner, m["project_id"])
        facts = probe.describe(path)
    except (PermissionError, ValueError, FileNotFoundError):
        return err("The media file is missing from disk.", 410)
    except MediaValidationError as exc:
        return err(str(exc), 422)
    proxy = db().execute("SELECT params_json FROM media_derivatives WHERE media_id=? AND owner_user_id=?"
                         " AND kind='proxy'", (mid, owner)).fetchone()
    p = json.loads(proxy["params_json"]) if proxy else {}
    facts["vfr"] = p.get("vfr") if proxy else None          # measured; None = not measured yet
    facts["vfr_ratio"] = p.get("vfr_ratio") if proxy else None
    facts["filename"] = m["original_filename"]
    return jsonify(facts)


@bp.get("/projects/<pid>/derivatives")
def project_derivatives(pid):
    """Prepare state of every live video/audio item in the project (media bin)."""
    from .video import prepare
    owner = current_owner_id()
    if not (_project_row(pid, owner) if _valid_id(pid) else None):
        return err("Project not found.", 404)
    rows = db().execute("SELECT * FROM media_assets WHERE project_id=? AND owner_user_id=? AND deleted_at IS NULL"
                        " AND media_type IN ('video','audio')", (pid, owner)).fetchall()
    return jsonify({"media": {r["id"]: prepare.status(db(), owner, r) for r in rows}})


# ── Auto Edit plans (M5, PHASE3_M5_PLAN.md §4.2) ───────────────────────────

_PLAN_STATUS = {"not_found": 404, "stale": 409, "not_applicable": 400, "apply_failed": 500}


def _plan_error(exc):
    code = getattr(exc, "code", "invalid_plan")
    return jsonify({"error": exc.message, "path": exc.path or None, "code": code}), _PLAN_STATUS.get(code, 422)


def _plan_or_404(pid: str):
    from .video import plan_job
    if not _valid_id(pid):
        return None
    row = plan_job.plan_row(db(), current_owner_id(), pid)
    if row is None or seqs.get(db(), current_owner_id(), row["sequence_id"]) is None:
        return None
    return row


@bp.post("/sequences/<sid>/plans")
def create_plan(sid):
    """Queue a plan (202), or return the identical proposed plan (200).
    409 needs_analysis lists the files to analyse first; 409 conflict when
    base_revision is not current; 422 no_measurable_audio /
    no_video_to_analyse when the goal has nothing it can measure."""
    from .video import cutplan, plan_job
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return err("Expected a JSON object.", 400)
    base = body.get("base_revision")
    if isinstance(base, bool) or not isinstance(base, int) or base < 1:
        return err("base_revision must be the current revision.", 422)
    if base != row["revision"]:
        return jsonify({"error": "This sequence was changed; plan again from the current version.",
                        "code": "conflict", "revision": row["revision"]}), 409
    try:
        goal = body.get("goal")
        if goal not in cutplan.GOALS:
            raise cutplan.PlanError(f"goal must be one of {', '.join(cutplan.GOALS)}", "goal")
        params = cutplan.normalise_params(goal, body.get("params"))
        missing, code = plan_job.preflight(db(), owner, row, goal, params)
    except cutplan.PlanError as exc:
        return _plan_error(exc)
    if code:
        from .video import planner
        return jsonify({"error": planner.MESSAGES[code], "code": code}), 422
    if missing:
        return jsonify({"error": "Some files need to be analysed first.", "code": "needs_analysis",
                        "media": missing}), 409
    kind, val = plan_job.queue(db(), owner, row, goal, params)
    if kind == "plan":
        return jsonify({"plan": plan_job.plan_dict(val), "job": None})
    return jsonify({"plan": None, "job_id": val}), 202


@bp.get("/sequences/<sid>/plan-preflight")
def plan_preflight(sid):
    """The same goal preflight as POST /plans, as a read: which files need an
    analysis first, or the goal-specific reason nothing can be measured
    (?goal=…&params=<json>). The browser asks this before planning."""
    from .video import cutplan, plan_job, planner
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    try:
        goal = request.args.get("goal")
        if goal not in cutplan.GOALS:
            raise cutplan.PlanError(f"goal must be one of {', '.join(cutplan.GOALS)}", "goal")
        try:
            raw = json.loads(request.args.get("params") or "{}")
        except ValueError:
            raise cutplan.PlanError("params must be JSON", "params") from None
        params = cutplan.normalise_params(goal, raw)
        missing, code = plan_job.preflight(db(), owner, row, goal, params)
    except cutplan.PlanError as exc:
        return _plan_error(exc)
    return jsonify({"revision": row["revision"], "needs_analysis": missing, "code": code,
                    "error": planner.MESSAGES.get(code) if code else None})


@bp.get("/sequences/<sid>/plans")
def list_plans(sid):
    from .video import plan_job
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    plans = db().execute("SELECT * FROM cut_plans WHERE sequence_id=? AND owner_user_id=?"
                         " ORDER BY created_at DESC LIMIT 20", (sid, owner)).fetchall()
    jobs = db().execute("SELECT * FROM jobs WHERE owner_user_id=? AND type=? AND"
                        " json_extract(config_json, '$.sequence_id')=? ORDER BY created_at DESC LIMIT 5",
                        (owner, plan_job.TYPE, sid)).fetchall()
    return jsonify({"plans": [plan_job.plan_dict(p) for p in plans],
                    "jobs": [{"id": j["id"], "status": j["status"], "progress": j["progress"],
                              "step": j["current_step"], "error": j["error_summary"],
                              "goal": json.loads(j["config_json"]).get("goal")} for j in jobs]})


@bp.get("/plans/<pid>")
def get_plan(pid):
    from .video import plan_job
    row = _plan_or_404(pid)
    if not row:
        return err("Plan not found.", 404)
    return jsonify({"plan": plan_job.plan_dict(row)})


@bp.post("/plans/<pid>/preview")
def preview_plan(pid):
    from .video import cutplan, plan_job
    row = _plan_or_404(pid)
    if not row:
        return err("Plan not found.", 404)
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    try:
        res = plan_job.preview(db(), current_owner_id(), row, body.get("enabled"))
    except cutplan.PlanError as exc:
        return _plan_error(exc)
    return jsonify(res)


@bp.post("/plans/<pid>/apply")
def apply_plan(pid):
    from .video import cutplan, plan_job
    owner = current_owner_id()
    row = _plan_or_404(pid)
    if not row:
        return err("Plan not found.", 404)
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    if body.get("confirm") is not True:
        return jsonify({"error": "Applying needs an explicit confirmation.", "code": "confirm_required"}), 422
    base = body.get("base_revision")
    if isinstance(base, bool) or not isinstance(base, int) or base < 1:
        return err("base_revision must be the current revision.", 422)
    try:
        res = plan_job.apply(db(), owner, pid, body.get("enabled"), base)
    except cutplan.PlanError as exc:
        return _plan_error(exc)
    except plan_job.StateConflict as exc:
        return jsonify({"error": str(exc), "code": "plan_state"}), 409
    except seqs.Conflict as c:
        return jsonify({"error": "This sequence was changed since the plan was made; plan again.",
                        "code": "conflict", "current": _full(c.row)}), 409
    srow = seqs.get(db(), owner, row["sequence_id"])
    _emit(srow, body.get("tab"))
    return jsonify({**res, "sequence": _full(srow)})


@bp.post("/plans/<pid>/discard")
def discard_plan(pid):
    from .video import cutplan, plan_job
    row = _plan_or_404(pid)
    if not row:
        return err("Plan not found.", 404)
    try:
        plan_job.discard(db(), current_owner_id(), pid)
    except cutplan.PlanError as exc:
        return _plan_error(exc)
    except plan_job.StateConflict as exc:
        return jsonify({"error": str(exc), "code": "plan_state"}), 409
    return jsonify({"ok": True})


@bp.post("/plans/<pid>/sequences")
def plan_sequences(pid):
    """Short-form suggestions → new sequences. The source is never written."""
    from .video import cutplan, plan_job
    owner = current_owner_id()
    row = _plan_or_404(pid)
    if not row:
        return err("Plan not found.", 404)
    body = json_object()
    if body is None:
        return err(NOT_A_JSON_OBJECT, 400)
    src = seqs.get(db(), owner, row["sequence_id"])
    try:
        made = plan_job.create_sequences(db(), owner, pid, body.get("suggestions"), src["name"])
    except cutplan.PlanError as exc:
        return _plan_error(exc)
    except plan_job.StateConflict as exc:
        return jsonify({"error": str(exc), "code": "plan_state"}), 409
    except TimelineError as exc:
        return jsonify({"error": exc.message, "path": exc.path, "code": "apply_failed"}), 500
    return jsonify({"sequences": made}), 201


# ── captions without transcription (M6 S2, PHASE3_M6_PLAN.md §3.4–§4.3) ────

SUBTITLE_MAX_BYTES = 2 * 1024 * 1024
_SAFE_NAME = re.compile(r"[^A-Za-z0-9 ._-]+")


@bp.get("/video/fonts")
def caption_fonts():
    from .video import fonts
    return jsonify(fonts.public_manifest())


@bp.post("/sequences/<sid>/captions/parse")
def captions_parse(sid):
    """Parse one of the project's own subtitle files into cues and a report.
    Writes nothing: the browser applies the result as one edit."""
    from .video import subtitles
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or set(body) != {"media_id"}:
        return err("Expected exactly {media_id}.", 400)
    if not isinstance(body["media_id"], str):
        return err("media_id must be an id.", 400)
    m = _media_row(body["media_id"], owner)
    if not m or m["project_id"] != row["project_id"]:
        return err("Subtitle file not found in this project.", 404)
    if m["media_type"] != "subtitle":
        return jsonify({"error": "This file is not a subtitle file.", "line": None}), 422
    try:
        path = storage.resolve_media(m["storage_relpath"], owner, m["project_id"])
        data = path.read_bytes()[: SUBTITLE_MAX_BYTES + 1]
    except (OSError, PermissionError, ValueError):
        return err("The subtitle file is missing.", 410)
    if len(data) > SUBTITLE_MAX_BYTES:
        return jsonify({"error": "The subtitle file is larger than 2 MB.", "line": None}), 422
    fps = json.loads(row["timeline_json"])["settings"]["fps"]
    try:
        out = subtitles.parse(data, (fps["num"], fps["den"]))
    except subtitles.SubtitleError as exc:
        return jsonify({"error": exc.reason, "line": exc.line}), 422
    return jsonify({**out, "media_id": m["id"], "name": m["original_filename"]})


@bp.get("/sequences/<sid>/captions/<track_id>.<fmt>")
def captions_export(sid, track_id, fmt):
    """SRT or VTT of one caption track from a saved revision (default: the
    current one)."""
    from .video import subtitles
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row or fmt not in ("srt", "vtt"):
        return err("Not found.", 404)
    raw = request.args.get("revision")
    if raw is not None and not (raw.isdigit() and 0 < int(raw) < 10**9):
        return err("revision must be a revision number.", 422)
    rev = int(raw) if raw is not None else row["revision"]
    doc = seqs.revision_doc(db(), owner, sid, rev) if rev != row["revision"] else json.loads(row["timeline_json"])
    if doc is None:
        return err("Revision not found.", 404)
    track = next((t for t in doc["tracks"] if t["kind"] == "caption" and t["id"] == track_id), None)
    if track is None:
        return err("Caption track not found.", 404)
    if fmt == "srt":
        text, warn = subtitles.export_srt(track["cues"])
        mime = "application/x-subrip; charset=utf-8"
    else:
        text, warn = subtitles.export_vtt(track["cues"]), []
        mime = "text/vtt; charset=utf-8"
    base = _SAFE_NAME.sub("_", f"{row['name']}-{track['name']}").strip(" ._") or "captions"
    resp = Response(text.encode("utf-8"), headers={"Content-Type": mime})
    resp.headers["Content-Disposition"] = f'attachment; filename="{base[:80]}.{fmt}"'
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Caption-Revision"] = str(rev)
    if warn:
        resp.headers["X-Caption-Warnings"] = ",".join(map(str, warn[:200]))
    return resp


# ── audio (M6 S3, PHASE3_M6_PLAN.md §5.1, §5.4, §6.3) ──────────────────────

@bp.get("/sequences/<sid>/duck-envelope")
def duck_envelope(sid):
    """The analysis-based ducking envelope (Python, duck.duck_envelope) of a
    saved revision (default: the current one). Reads the current-version M4
    analysis of every dialogue file; never analyses anything itself. Used by
    the browser test (it equals the editor's own result) and by M7."""
    from .video import analyze, duck
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    if set(request.args) - {"revision"}:
        return err("Unknown query parameter.", 400)
    raw = request.args.get("revision")
    if raw is not None and not (raw.isdigit() and 0 < int(raw) < 10**9):
        return err("revision must be a revision number.", 422)
    rev = int(raw) if raw is not None else row["revision"]
    doc = seqs.revision_doc(db(), owner, sid, rev) if rev != row["revision"] else json.loads(row["timeline_json"])
    if doc is None:
        return err("Revision not found.", 404)
    analyses = {}
    for t in doc["tracks"]:
        for it in (t.get("items", []) if t["kind"] == "audio" else []):
            if it["media_id"] not in analyses:
                hit = analyze.cached(db(), owner, it["media_id"])
                analyses[it["media_id"]] = hit.get("planning") if hit else None
    return jsonify({"revision": rev, **duck.duck_envelope(doc, analyses)})


@bp.post("/media/<mid>/extract-audio")
def extract_audio(mid):
    """Extract a file's sound as a new audio file in the same project (copy
    for AAC/MP3/Opus/FLAC, FLAC otherwise). One active job per source; the
    original is never changed. 202 {job}; 422 no_audio."""
    from .video import extract_audio as ex
    owner = current_owner_id()
    body = request.get_json(silent=True)
    if body is None and not request.get_data():
        body = {}
    if not isinstance(body, dict) or body:
        return err("Expected an empty JSON object.", 400)
    m = _media_row(mid, owner)
    if not m or m["media_type"] not in ("video", "audio"):
        return err("Media not found.", 404)
    try:
        job_id = ex.queue(db(), owner, m)
    except ex.NoAudio as exc:
        return jsonify({"error": str(exc), "code": "no_audio"}), 422
    _emit_job(job_id)
    return jsonify({"job": ex.job_status(db(), owner, job_id), "job_id": job_id}), 202


# ── transcription (M6 S4, PHASE3_M6_PLAN.md §2.3, §5.1, §5.4) ──────────────

_TRANSCRIBE_KEYS = {"engine", "model", "language", "quality", "vad_filter"}
_SESSION_KEYS = {"sequence_id", "caption_track_id"}
_TRACK_ID = re.compile(r"^[a-z]_[0-9a-z]{1,24}$")


def _transcript_session(values, media_row):
    """The caption track a transcription belongs to: (session, None), (None, None)
    when neither key is given, or (None, error response). The sequence must be
    the caller's and in the file's project; the track may not be saved yet."""
    from .video import transcribe as tr
    sid, tid = values.get("sequence_id"), values.get("caption_track_id")
    if sid is None and tid is None:
        return None, None
    if not isinstance(sid, str) or not isinstance(tid, str) or not _TRACK_ID.fullmatch(tid):
        return None, err("sequence_id and caption_track_id go together: a sequence id and a caption track id.", 400)
    row = _sequence_or_404(sid)
    if not row or row["project_id"] != media_row["project_id"]:
        return None, err("Sequence not found in this file's project.", 404)
    return tr.session_of(sid, tid), None


@bp.get("/video/transcription")
def transcription_status():
    """Engines (installed versions, tested combination, reason), the Whisper
    models (installed, size, digest, superseded folders), the languages and
    an overall status. Never imports an ASR package."""
    from .video import asr
    return jsonify(asr.report())


@bp.post("/media/<mid>/transcribe")
def transcribe_media(mid):
    """Queue a transcription of one of the caller's live video/audio files.
    The same request key returns the stored transcript (200) or the active
    job (202). quiet_speech (optional, default false) = Include quiet
    speech (asr.QUIET_FILTER, default VAD). 422 engine_unavailable / model_not_installed /
    untested_combination / no_audio; 429 when the queue is full."""
    from .video import asr, transcribe as tr
    owner = current_owner_id()
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or set(body) - {"quiet_speech"} - _SESSION_KEYS != _TRANSCRIBE_KEYS:
        return err("Expected exactly {engine, model, language, quality, vad_filter} and optionally quiet_speech,"
                   " sequence_id and caption_track_id.", 400)
    engine, model, language, quality, vad = (body[k] for k in ("engine", "model", "language", "quality", "vad_filter"))
    quiet = body.get("quiet_speech", False)
    if engine not in asr.ENGINES:
        return err("Unknown engine.", 400)
    if not isinstance(model, str) or len(model) > 40:
        return err("model must be a model name.", 400)
    if language != "auto" and language not in asr.LANGUAGES:
        return err("language must be 'auto' or a Whisper language code.", 400)
    if not isinstance(quality, str) or quality not in tr.QUALITY:
        return err("quality must be 'standard' or 'fast'.", 400)
    if not isinstance(vad, bool):
        return err("vad_filter must be true or false.", 400)
    if not isinstance(quiet, bool):
        return err("quiet_speech must be true or false.", 400)
    m = _media_row(mid, owner)
    if not m or m["media_type"] not in ("video", "audio"):
        return err("Media not found.", 404)
    session, bad = _transcript_session(body, m)
    if bad:
        return bad
    if not _facts(m).has_audio:
        return jsonify({"error": "This file has no sound to transcribe.", "code": "no_audio"}), 422
    try:
        params = tr.request_params(mid, engine, model, language, quality, vad, quiet, session)
    except tr.TranscribeRefused as exc:
        return jsonify({"error": str(exc), "code": exc.code}), exc.status
    kind, value = tr.queue(db(), owner, m, params)
    if kind == "transcript":
        return jsonify({"transcript": tr.transcript_dict(value), "job": None, "cached": True})
    _emit_job(value)
    return jsonify({"transcript": None, "job": tr.job_status(db(), owner, mid, session), "job_id": value,
                    "cached": False}), 202


@bp.get("/media/<mid>/transcript")
def media_transcript(mid):
    """The latest transcript of the file (or null) and its latest
    transcription job (with cancel_requested). With ?sequence_id=&caption_track_id=,
    only that caption track's transcript and jobs (a new track has none).
    A removed file still on disk can be read; a purged or another user's file is 404."""
    from .video import transcribe as tr
    owner = current_owner_id()
    m = _av_media(mid, owner)
    if not m:
        return err("Media not found.", 404)
    session, bad = _transcript_session(request.args, m)
    if bad:
        return bad
    return jsonify({"transcript": tr.transcript_dict(tr.latest(db(), owner, mid, session)),
                    "job": tr.job_status(db(), owner, mid, session)})


@bp.delete("/media/<mid>/transcript")
def media_transcript_clear(mid):
    """Clear transcript: cancel every active transcription of the file and
    delete its transcripts in one transaction (transcribe.clear), then stop
    the running job's processes. The file itself is never touched. With
    ?sequence_id=&caption_track_id=, only that caption track's transcription."""
    from .jobs import procs
    from .video import transcribe as tr
    owner = current_owner_id()
    m = _av_media(mid, owner)
    if not m:
        return err("Media not found.", 404)
    session, bad = _transcript_session(request.args, m)
    if bad:
        return bad
    out = tr.clear(db(), owner, mid, session)
    for jid in out.pop("running"):
        procs.kill_job(jid)
    for c in out["cancelled_jobs"]:
        _emit_job(c["id"])
    return jsonify({"transcript": None, "job": tr.job_status(db(), owner, mid, session), **out})


_FROM_TRANSCRIPT_KEYS = {"base_revision", "audio_track_id", "caption_track_id", "media_id", "rules"}


@bp.post("/sequences/<sid>/captions/from-transcript")
def captions_from_transcript(sid):
    """Proposed cues from a transcript (§3.2) and a report: transcript_id names
    the one the browser shows, which must belong to this caption track
    (422 transcript_other_track); without it, the caption track's newest
    transcript, else the newest made without a caption track — never
    another track's. Writes nothing: the browser applies them as one edit.
    409 when the revision is stale; 422 for a wrong track kind or no transcript."""
    from .video import captions, transcribe as tr
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not _FROM_TRANSCRIPT_KEYS <= set(body) <= _FROM_TRANSCRIPT_KEYS | {"range", "transcript_id"}:
        return err("Expected {base_revision, audio_track_id, caption_track_id, media_id, rules[, range, transcript_id]}.", 400)
    if "transcript_id" in body and (not isinstance(body["transcript_id"], str) or not _valid_id(body["transcript_id"])):
        return err("transcript_id must be an id.", 400)
    rev = body["base_revision"]
    if isinstance(rev, bool) or not isinstance(rev, int) or rev < 1:
        return err("base_revision must be a revision number.", 400)
    for k in ("audio_track_id", "caption_track_id", "media_id"):
        if not isinstance(body[k], str) or len(body[k]) > 64:
            return err(f"{k} must be an id.", 400)
    rng = body.get("range")
    if rng is not None:
        if (not isinstance(rng, list) or len(rng) != 2 or any(isinstance(x, bool) or not isinstance(x, int) for x in rng)
                or not 0 <= rng[0] < rng[1] <= LIMITS["duration_us"]):
            return err("range must be [start_us, end_us].", 400)
    if rev != row["revision"]:
        return jsonify({"error": "The sequence changed since you opened it.", "code": "conflict",
                        "current_revision": row["revision"]}), 409
    m = _media_row(body["media_id"], owner)
    if not m or m["project_id"] != row["project_id"] or m["media_type"] not in ("video", "audio"):
        return err("Media not found in this project.", 404)
    session = tr.session_of(sid, body["caption_track_id"])
    if "transcript_id" in body:
        t = tr.by_id(db(), owner, m["id"], body["transcript_id"])
        if t and not tr.session_matches(t, session):
            return jsonify({"error": "That transcript was made for another caption track. Transcribe for this track first.",
                            "code": "transcript_other_track"}), 422
    else:
        t = tr.latest(db(), owner, m["id"], session) or tr.latest_without_session(db(), owner, m["id"])
    if not t:
        return jsonify({"error": "This file has no transcript yet.", "code": "no_transcript"}), 422
    doc = json.loads(row["timeline_json"])
    try:
        out = captions.cues_from_transcript(doc, body["audio_track_id"], body["caption_track_id"], m["id"],
                                            json.loads(t["result_json"]), body["rules"], rng)
    except captions.CueError as exc:
        return jsonify({"error": str(exc), "code": "bad_request"}), 422
    return jsonify({**out, "revision": row["revision"], "transcript_id": t["id"]})


# ── rendering (M7, PHASE3_PLAN.md §4) ──────────────────────────────────────

def _refused(exc):
    return jsonify({"error": str(exc), "code": exc.code, **exc.extra}), exc.status


def _json_body(keys_required=(), keys_allowed=()):
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return None, err("Expected a JSON object.", 400)
    extra = set(body) - set(keys_allowed)
    if extra:
        return None, err(f"Unknown field '{sorted(extra)[0]}'.", 400)
    for k in keys_required:
        if k not in body:
            return None, err(f"'{k}' is required.", 400)
    return body, None


@bp.get("/video/render-formats")
def render_formats():
    from .video import render_job
    return jsonify(render_job.formats())


@bp.post("/sequences/<sid>/render")
def start_render(sid):
    """Render a saved revision into the project's exports (video.render, heavy lane)."""
    from .video import render_job as rj
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    body, bad = _json_body(("revision", "settings"), ("revision", "settings"))
    if bad:
        return bad
    try:
        job_id, settings = rj.queue(db(), owner, sid, body["revision"], body["settings"])
    except rj.RenderRefused as exc:
        return _refused(exc)
    _emit_job(job_id)
    from .jobs import repository as repo
    j = db().execute("SELECT * FROM jobs WHERE id=? AND owner_user_id=?", (job_id, owner)).fetchone()
    return jsonify({"job_id": job_id, "job": repo.job_dict(j), "settings": settings}), 202


@bp.get("/sequences/<sid>/renders")
def list_renders(sid):
    from .video import render_job as rj
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    return jsonify({"renders": rj.history(db(), current_owner_id(), sid)})


@bp.post("/sequences/<sid>/renders/delete")
def delete_renders(sid):
    from .video import render_job as rj
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    body, bad = _json_body(("job_ids",), ("job_ids",))
    if bad:
        return bad
    try:
        out = rj.delete_renders(db(), current_owner_id(), sid, body["job_ids"])
    except rj.RenderRefused as exc:
        return _refused(exc)
    return jsonify({"ok": True, **out})


@bp.post("/sequences/<sid>/preview")
def start_preview(sid):
    """Rendered preview of a saved revision (video.preview, light lane); the result names a cache file."""
    from .video import preview_job as pj, render_job as rj
    owner = current_owner_id()
    row = _sequence_or_404(sid)
    if not row:
        return err("Sequence not found.", 404)
    body, bad = _json_body(("revision",), ("revision", "range"))
    if bad:
        return bad
    try:
        job_id = pj.queue(db(), owner, sid, body["revision"], body.get("range"))
    except rj.RenderRefused as exc:
        return _refused(exc)
    _emit_job(job_id)
    from .jobs import repository as repo
    j = db().execute("SELECT * FROM jobs WHERE id=? AND owner_user_id=?", (job_id, owner)).fetchone()
    return jsonify({"job_id": job_id, "job": repo.job_dict(j)}), 202


@bp.get("/previews/<key>")
def get_preview(key):
    """The caller's own preview file (the cache is split by owner); never cached by the browser."""
    from .video import preview_job as pj
    path = pj.preview_path(current_owner_id(), key)
    if path is None:
        return err("Preview not found.", 404)
    resp = send_file(path, mimetype="video/mp4", conditional=True, max_age=0)
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@bp.post("/media/<mid>/stabilize")
def stabilize_media(mid):
    """A stabilised copy of a video as a new version of it (video.stabilize, heavy lane)."""
    from .video import stabilize as st
    owner = current_owner_id()
    body = request.get_json(silent=True)
    if body is None and not request.get_data():
        body = {}
    if not isinstance(body, dict) or body:
        return err("Expected an empty JSON object.", 400)
    m = _media_row(mid, owner)
    if not m or m["media_type"] != "video":
        return err("Video not found.", 404)
    try:
        job_id = st.queue(db(), owner, m)
    except st.Unavailable as exc:
        return jsonify({"error": str(exc), "code": "unavailable"}), 422
    _emit_job(job_id)
    from .jobs import repository as repo
    j = db().execute("SELECT * FROM jobs WHERE id=? AND owner_user_id=?", (job_id, owner)).fetchone()
    return jsonify({"job_id": job_id, "job": repo.job_dict(j)}), 202


@bp.get("/media/<mid>/stabilize")
def stabilize_status(mid):
    from .video import stabilize as st
    owner = current_owner_id()
    m = _media_row(mid, owner)
    if not m:
        return err("Media not found.", 404)
    job = st.active_job(db(), owner, mid)
    return jsonify({"stabilised": st.versions_of(db(), owner, mid),
                    "job": None if not job else {"id": job["id"], "status": job["status"], "progress": job["progress"]},
                    "available": st.vidstab_available()})
