"""
M8 S8: projects saved by the accepted earlier milestones, opened by today's code (PHASE3_M8_PLAN.md §7.2;
checklist rows M1–M5).

Each fixture in tests/fixtures/historical/<m>/ was written by that milestone's own code, in its own
worktree and venv (tools/make_historical_fixtures.py). It is never replaced by another milestone's
fixture: a milestone without a fixture fails here as "unproven".

For each fixture, today's web_server.py runs on a copy (its own process, port 5097), and:

  1. the migrations run up to the current schema on start: no table lost, every row kept with the same
     values in its original columns, owners unchanged, integrity and foreign keys clean;
  2. every stored revision reads, validates with today's validator (no field it wrote is dropped or
     changed; added defaults are listed), exports its caption tracks (SRT and VTT) and the chain is
     unbroken (1..N);
  3. the sequence opens (GET) and its timeline equals the stored document (canonical JSON) and the
     document the old server returned when it saved;
  4. it stays editable: a trim, a caption edit and a gain change are saved as revision N+1, and the
     reopened document equals the expected one;
  5. it renders (mp4_h264, captions burned): the §10.2 video checks, and the frame content read back
     from the frame-numbered sources. For M7, which rendered, the same revision rendered again today
     is compared with M7's own export. Thresholds, set before the first run: the same frame count;
     every frame's mean absolute difference of the decoded luma at 640 × 360 ≤ 1.0 level (of 255);
     decoded audio samples equal within one AAC frame (1024); integrated loudness within ±0.5 LU;
  6. behaviour is retained: the diff between the stored document and today's saved N+1 is exactly the
     edited fields;
  7. an older revision restores as a new revision equal to it.

The measured values are written to the file named by AIKINZ_S8_RESULTS, when it is set.
"""
from __future__ import annotations

import copy
import json
import os
import sqlite3
from pathlib import Path

import numpy as np
import pytest

import renderlib as rl
import s8lib
from s8lib import S, canonical, doc_diff

PORT = 5097
FPS = 30
RESULTS: dict = {}


def fr(n: int) -> int:
    return n * S // FPS


@pytest.fixture(scope="module", params=s8lib.NAMES)
def hist(request, tmp_path_factory):
    name = request.param
    st = s8lib.fixture_status().get(name)
    if not st or st.get("status") != "produced" or not (s8lib.FIXTURES / name / "manifest.json").exists():
        pytest.fail(f"{name.upper()} is unproven: no fixture from its own code ({st})")
    fx = s8lib.HistoricalFixture(name)
    bad = fx.verify()
    assert not bad, f"the {name} fixture differs from its manifest: {bad}"
    root = fx.copy_to(tmp_path_factory.mktemp(f"hist_{name}"))
    db = root / "data" / "studio.db"
    before = s8lib.snapshot(db)
    srv = s8lib.TodayServer(root, PORT).start()
    after = s8lib.snapshot(db)                       # migrated by today's start-up, before any request
    api = s8lib.Api(srv.base).sign_in(fx.manifest["user"]["username"], fx.manifest["user"]["password"])
    h = type("H", (), {})()
    h.name, h.fx, h.m, h.root, h.db, h.srv, h.api = name, fx, fx.manifest, root, db, srv, api
    h.before, h.after, h.sid = before, after, fx.manifest["sequence_id"]
    h.res = RESULTS.setdefault(name, {"commit": fx.manifest["commit"]})
    yield h
    srv.stop()
    out = os.environ.get("AIKINZ_S8_RESULTS")
    if out:
        Path(out).write_text(json.dumps(RESULTS, indent=1, sort_keys=True, default=str), encoding="utf-8")


def stored_doc(h, revision=None):
    conn = sqlite3.connect(f"file:{h.db.as_posix()}?mode=ro", uri=True)
    try:
        if revision is None:
            revision = conn.execute("SELECT revision FROM sequences WHERE id=?", (h.sid,)).fetchone()[0]
        row = conn.execute("SELECT timeline_json FROM sequence_revisions WHERE sequence_id=? AND revision=?",
                           (h.sid, revision)).fetchone()
        return revision, json.loads(row[0])
    finally:
        conn.close()


def facts_lookup(h):
    """Today's validator's media lookup, built from the fixture's own media rows (video_api._facts)."""
    from studio_api.video_api import _facts
    conn = sqlite3.connect(f"file:{h.db.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = {r["id"]: _facts(r) for r in conn.execute("SELECT * FROM media_assets")}
    conn.close()
    return rows.get


# ── 1. migrations ─────────────────────────────────────────────────────────

def test_1_migrations_keep_every_row_and_owner(hist):
    from studio_api.db import _migration_files
    latest = _migration_files()[-1][0]
    rep = s8lib.compare_rows(hist.before, hist.after)
    hist.res["migration"] = {"schema_before": hist.before["_schema_version"],
                             "schema_after": hist.after["_schema_version"], "latest": latest,
                             "integrity": hist.after["_integrity"], "foreign_key_problems": len(hist.after["_foreign_keys"]),
                             "tables": rep}
    assert hist.after["_schema_version"] == latest
    assert hist.after["_integrity"] == "ok" and hist.after["_foreign_keys"] == []
    versions = sorted(r[0] for r in hist.after["schema_migrations"]["rows"])
    assert versions == list(range(1, latest + 1))
    for t, r in rep.items():
        if t.startswith("_"):
            continue
        assert not r.get("missing_table"), t
        if t == "schema_migrations":
            assert r["changed_or_lost"] == 0 and r["after"] == latest, r
            continue
        assert r["before"] == r["after"] and r["changed_or_lost"] == 0, (t, r)
        assert r["owners_same"] in (None, True), (t, r)
    # the project's own rows are all there and keep their owner
    conn = sqlite3.connect(f"file:{hist.db.as_posix()}?mode=ro", uri=True)
    owners = {r[0] for r in conn.execute("SELECT owner_user_id FROM sequences WHERE id=?", (hist.sid,))}
    conn.close()
    assert len(owners) == 1


# ── 2. every revision ─────────────────────────────────────────────────────

def test_2_every_revision_reads_validates_and_exports_captions(hist):
    from studio_api.video.timeline import validate_timeline
    revs = hist.api.get(f"/sequences/{hist.sid}/revisions")["revisions"]
    numbers = sorted(r["revision"] for r in revs)
    assert numbers == list(range(1, hist.m["revision"] + 1)) == sorted(r["revision"] for r in hist.m["revisions"])
    lookup = facts_lookup(hist)
    per = {}
    for n in numbers:
        got = hist.api.get(f"/sequences/{hist.sid}/revisions/{n}")["timeline"]
        _, stored = stored_doc(hist, n)
        assert canonical(got) == canonical(stored), n
        norm, _dur, _warn = validate_timeline(copy.deepcopy(stored), lookup)
        d = doc_diff(stored, norm)
        assert d["removed"] == [] and d["changed"] == [], (n, d)
        caps = {}
        for t in stored["tracks"]:
            if t["kind"] != "caption":
                continue
            for fmt in ("srt", "vtt"):
                r = hist.api.raw("GET", f"/sequences/{hist.sid}/captions/{t['id']}.{fmt}?revision={n}")
                assert r.status_code == 200, (n, t["id"], fmt, r.status_code, r.text[:200])
                body = r.content.decode("utf-8")
                for c in t.get("cues", []):
                    assert c["text"].split("\n")[0] in body, (n, fmt, c["text"])
                caps[f"{t['id']}.{fmt}"] = {"bytes": len(r.content), "cues": len(t.get("cues", []))}
        per[n] = {"validator_added": d["added"], "captions": caps}
    hist.res["revisions"] = per


# ── 3. opens and equals the stored document ───────────────────────────────

def test_3_opens_and_equals_the_stored_document(hist):
    full = hist.api.get(f"/sequences/{hist.sid}")
    n, stored = stored_doc(hist)
    assert full["sequence"]["revision"] == n == hist.m["revision"]
    assert canonical(full["timeline"]) == canonical(stored) == canonical(hist.m["timeline"])
    # the media it uses are there, with their derivatives
    for mid in hist.m["media"].values():
        m = hist.api.get(f"/media/{mid}")
        assert m["media"]["id"] == mid
    if hist.name in ("m5", "m6", "m7"):
        plans = hist.api.get(f"/sequences/{hist.sid}/plans")["plans"]
        assert any(p["status"] == "applied" for p in plans), plans
    if hist.name in ("m6", "m7"):
        env = hist.api.raw("GET", f"/sequences/{hist.sid}/duck-envelope?revision={n}")
        assert env.status_code == 200, env.text[:300]
    if hist.name == "m7":
        h = hist.api.get(f"/sequences/{hist.sid}/renders")["renders"]
        done = [x for x in h if (x.get("job") or {}).get("status") == "completed"]
        assert len(done) == 1, h
    hist.res["open"] = {"revision": n, "tracks": [t["id"] for t in stored["tracks"]]}


# ── 4 + 6. editable, and every other field kept ───────────────────────────

def edited(doc, name):
    """The three edits, and the paths they change (flatten() keys)."""
    d = copy.deepcopy(doc)
    t = {x["id"]: x for x in d["tracks"]}
    paths = set()
    for tid, cid in (("t_v1", "c_vb"), ("t_a1", "c_ab")):          # trim: B ends 6 frames earlier
        for it in t[tid]["items"]:
            if it["id"] == cid:
                it["out_us"] -= fr(6)
                paths.add(f"tracks[{tid}].items[{cid}].out_us")
    a1 = t["t_a1"]["items"][0]                                       # gain on the first dialogue clip
    a1["gain_db"] = -4.5
    paths.add(f"tracks[t_a1].items[{a1['id']}].gain_db")
    c = t["t_c1"]
    if c.get("cues"):                                                # caption edit: text of the last cue
        c["cues"][-1]["text"] = "Edited today"
        paths.add(f"tracks[t_c1].cues[{c['cues'][-1]['id']}].text")
    else:                                                            # no cues yet (M3, M5): a new caption
        c["cues"] = [{"id": "q_t", "start_us": fr(30), "end_us": fr(45), "text": "Edited today"}]
        paths |= {"tracks[t_c1].cues", "tracks[t_c1].cues#order", "tracks[t_c1].cues[q_t].id",
                  "tracks[t_c1].cues[q_t].start_us", "tracks[t_c1].cues[q_t].end_us", "tracks[t_c1].cues[q_t].text"}
    return d, paths


def test_4_stays_editable_and_6_keeps_every_other_field(hist):
    n, stored = stored_doc(hist)
    want, paths = edited(stored, hist.name)
    r = hist.api.put(f"/sequences/{hist.sid}/timeline", json={"base_revision": n, "timeline": want,
                                                              "reason": "manual"})
    assert r["revision"] == n + 1
    full = hist.api.get(f"/sequences/{hist.sid}")
    assert full["sequence"]["revision"] == n + 1
    assert canonical(full["timeline"]) == canonical(want), doc_diff(want, full["timeline"])
    d = doc_diff(stored, full["timeline"])
    touched = set(d["removed"]) | set(d["added"]) | set(d["changed"])
    assert touched == paths, {"unexpected": sorted(touched - paths), "missing": sorted(paths - touched)}
    hist.res["edit"] = {"base": n, "saved": n + 1, "diff": d}
    hist.edit_rev = n + 1


# ── 5. renders ────────────────────────────────────────────────────────────

def render(hist, revision, label):
    r = hist.api.post(f"/sequences/{hist.sid}/render", expect=(202,), json={
        "revision": revision, "settings": {"format": "mp4_h264", "quality": "standard", "captions": "burn"}})
    j = hist.api.wait_job(r["job_id"], timeout=900)
    assert j["status"] == "completed", j
    out_mid = j["output_media_id"]
    path = hist.root / f"{label}.mp4"
    path.write_bytes(hist.api.download(out_mid))
    return path, j


def test_5_renders_and_matches_the_milestone_export(hist):
    rev = getattr(hist, "edit_rev", None)
    assert rev, "test 4 did not save revision N+1"
    _, doc = stored_doc(hist, rev)
    seq = hist.api.get(f"/sequences/{hist.sid}")["sequence"]
    frames = round(seq["duration_us"] * FPS / S)
    out, job = render(hist, rev, f"{hist.name}_today_rev{rev}")
    integ = s8lib.mp4_integrity(out, frames, seq["duration_us"], 640, 360)
    # content: frame 0 is the first V1 clip's first frame (source 1 = A); the last frame is B (source 2)
    g = rl.read_gray(out, rl.PW, rl.PH)
    v1 = {t["id"]: t for t in doc["tracks"]}["t_v1"]["items"]
    first, last = v1[0], v1[-1]
    # B's last frame: the end of the last V1 clip (the M6/M7 music loop runs on past the trimmed picture,
    # so the output's last frames can be the background)
    end_f = (last["start_us"] + last["out_us"] - last["in_us"]) * FPS // S
    content = {"first": rl.decode(g[0]), "last": rl.decode(g[end_f - 1]), "last_index": end_f - 1,
               "first_want": (1, first["in_us"] * FPS // S),
               "last_want": (2, (last["out_us"] * FPS) // S - 1)}
    checks = dict(integ["checks"])
    if hist.name != "m7":                                          # M7's first clip is scaled (transform)
        checks["content_first_frame"] = content["first"] == content["first_want"]
    checks["content_last_frame"] = content["last"] == content["last_want"]
    hist.res["render_today"] = {"revision": rev, "frames": frames, **integ, "checks": checks, "content": content}
    assert all(checks.values()), {k: v for k, v in checks.items() if not v}

    if hist.name == "m7":
        rr = hist.m["revision"]
        old = [x for x in hist.m["render_history"] if (x.get("job") or {}).get("status") == "completed"][0]
        old_path = hist.root / "m7_own_export.mp4"
        old_path.write_bytes(hist.api.download(old["output"]["media_id"]))
        exports = [v for k, v in hist.fx.manifest["files"].items() if "/exports/" in k]
        assert len(exports) == 1 and s8lib.sha256(old_path) == exports[0]["sha256"]
        again, _ = render(hist, rr, "m7_today_same_revision")
        a = rl.read_gray(old_path, 640, 360).astype(np.int16)
        b = rl.read_gray(again, 640, 360).astype(np.int16)
        mad = [float(np.abs(x - y).mean()) for x, y in zip(a, b)] if len(a) == len(b) else []
        la, lb = rl.ebur128(old_path)["integrated_lufs"], rl.ebur128(again)["integrated_lufs"]
        sa, sb = rl.decoded_samples(old_path)[0], rl.decoded_samples(again)[0]
        cmp = {"frames_m7": len(a), "frames_today": len(b), "max_frame_mad": max(mad) if mad else None,
               "identical_frames": sum(1 for m in mad if m == 0.0), "bit_identical_file":
               s8lib.sha256(old_path) == s8lib.sha256(again), "lufs_m7": la, "lufs_today": lb,
               "samples_m7": sa, "samples_today": sb}
        hist.res["m7_export_comparison"] = cmp
        assert len(a) == len(b) and max(mad) <= 1.0, cmp
        assert abs(sa - sb) <= 1024 and abs(la - lb) <= 0.5, cmp


# ── 7. restore an older revision ──────────────────────────────────────────

def test_7_an_older_revision_restores_as_a_new_revision(hist):
    cur = hist.api.get(f"/sequences/{hist.sid}")["sequence"]["revision"]
    _, two = stored_doc(hist, 2)
    r = hist.api.post(f"/sequences/{hist.sid}/restore", json={"revision": 2, "base_revision": cur})
    assert r["revision"] == cur + 1
    _, now = stored_doc(hist, cur + 1)
    d = doc_diff(two, now)
    assert d["removed"] == [] and d["changed"] == [], d
    hist.res["restore"] = {"restored": 2, "as": cur + 1, "validator_added": d["added"]}
