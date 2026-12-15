"""
M8 S8, pytest part of §7.3 (PHASE3_M8_PLAN.md; checklist rows M6, M7, M9, M10). The cases that need a real
process to be killed, and the browser, are in tests/e2e/phase3_m8_recovery.py.

  * failed export: the render job's environment fails (injected, as test_render_jobs.py's crashing
    environment does). The job ends `failed` with a readable reason; nothing is registered, nothing is left
    in the project's exports folder or the job's tmp folder; Retry works once the cause is removed, and the
    output passes the §10.2 video checks;
  * a save that fails part-way (after the sequence row and the revision row are written, before the
    transaction commits) writes nothing: the revision, the document and the revision rows are unchanged,
    and the next save continues the chain without a gap;
  * media still referenced: permanent deletion of media a sequence uses is refused with its usage; removing
    it from the project keeps the sequence openable, saveable and reopenable with the same references; a
    render reports it (409 media_removed); restoring the media makes the render work;
  * the export job lifecycle (queued → processing with progress → completed / failed / cancelled → retry →
    delete) is the same in the API and in the owner's Socket.IO events.
"""
from __future__ import annotations

import json
import subprocess

import pytest

import s8lib
from conftest import BASE, file_tuple
from processors import FFMPEG
from studio_api import storage
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import Worker
from studio_api.video import render_job, sequences

RENDER = [render_job.TYPE]
S = 1_000_000


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    p = tmp_path_factory.mktemp("s8clip") / "talk.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=4", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=4", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(p)], check=True)
    return p


@pytest.fixture
def worker():
    w = Worker()
    yield w
    w.conn.close()


def drain(w):
    while (row := repo.claim_next(w.conn, include_types=RENDER)) is not None:
        w.run_one(row)


def clear_queue(conn, keep=()):
    marks = ",".join("?" * len(keep)) or "''"
    conn.execute(f"UPDATE jobs SET status='cancelled' WHERE status='queued' AND type=? AND id NOT IN ({marks})",
                 (render_job.TYPE, *keep))


def setup_seq(u, clip, seconds=3.0):
    pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "S8", "kind": "video"}).get_json()["project"]["id"]
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(clip)},
               content_type="multipart/form-data")
    assert r.status_code == 201
    mid = r.get_json()["media"]["id"]
    s = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "Recover"}).get_json()
    sid, t = s["sequence"]["id"], s["timeline"]
    t["settings"]["width"], t["settings"]["height"] = 640, 360
    out = int(seconds * S)
    t["tracks"][0]["items"] = [{"id": "c_v", "media_id": mid, "link": "l_1", "start_us": 0, "in_us": 0, "out_us": out}]
    t["tracks"][1]["items"] = [{"id": "c_a", "media_id": mid, "link": "l_1", "start_us": 0, "in_us": 0, "out_us": out}]
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
              json={"base_revision": s["sequence"]["revision"], "timeline": t, "reason": "manual"})
    assert r.status_code == 200
    return pid, mid, sid, r.get_json()["revision"]


def render(u, sid, rev):
    return u.post(f"/api/v2/sequences/{sid}/render", base_url=BASE,
                  json={"revision": rev, "settings": {"format": "mp4_h264", "captions": "none"}})


def job(w, jid):
    return w.conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()


def exports_of(w, u, pid):
    rows = w.conn.execute("SELECT COUNT(*) FROM media_assets WHERE owner_user_id=? AND project_id=? AND id IN "
                          "(SELECT output_media_id FROM jobs WHERE output_media_id IS NOT NULL)", (u.id, pid)).fetchone()[0]
    files = [p.name for p in (storage.project_dir(u.id, pid) / "exports").glob("*")] \
        if (storage.project_dir(u.id, pid) / "exports").exists() else []
    return rows, files


# ── failed export ─────────────────────────────────────────────────────────

class InjectedFailure(RuntimeError):
    pass


def test_failed_export_is_readable_leaves_nothing_and_retry_works(make_user, worker, clip, monkeypatch):
    u = make_user()
    pid, _mid, sid, rev = setup_seq(u, clip)
    r = render(u, sid, rev)
    assert r.status_code == 202
    jid = r.get_json()["job_id"]
    clear_queue(worker.conn, [jid])
    real_env = render_job.job_env

    def failing_env(ctx, cache):
        env = real_env(ctx, cache)

        def progress(pct, step=None):
            if step is None:                               # the first finished segment
                raise InjectedFailure("the render environment stopped (injected by the S8 test)")
            ctx.progress(pct, step)
        env.progress = progress
        return env

    monkeypatch.setattr(render_job, "job_env", failing_env)
    drain(worker)
    j = job(worker, jid)
    assert j["status"] == "failed"
    reason = j["error_summary"] or ""
    assert "render environment stopped" in reason and "Traceback" not in reason, reason
    api_job = u.get(f"/api/v2/jobs/{jid}", base_url=BASE).get_json()["job"]
    assert api_job["status"] == "failed" and "render environment stopped" in (api_job.get("error_summary") or "")
    assert exports_of(worker, u, pid) == (0, [])
    assert worker.conn.execute("SELECT COUNT(*) FROM renders WHERE sequence_id=?", (sid,)).fetchone()[0] == 0
    assert not (storage.tmp_root() / jid).exists()
    hist = u.get(f"/api/v2/sequences/{sid}/renders", base_url=BASE).get_json()["renders"]
    assert len(hist) == 1 and hist[0]["job"]["status"] == "failed" and not hist[0].get("output")
    # the cause removed → Retry completes, on the same entry
    monkeypatch.setattr(render_job, "job_env", real_env)
    assert u.post(f"/api/v2/jobs/{jid}/retry", base_url=BASE).status_code == 200
    drain(worker)
    j = job(worker, jid)
    assert j["status"] == "completed", j["error_summary"]
    rows, files = exports_of(worker, u, pid)
    assert rows == 1 and len(files) == 1
    out = storage.project_dir(u.id, pid) / "exports" / files[0]
    seq = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["sequence"]
    integ = s8lib.mp4_integrity(out, 90, seq["duration_us"], 640, 360)
    assert all(integ["checks"].values()), integ


# ── a save that fails part-way writes nothing ─────────────────────────────

class Boom(RuntimeError):
    pass


def test_a_save_that_fails_part_way_writes_nothing_and_the_chain_continues(make_user, worker, clip, monkeypatch):
    u = make_user()
    _pid, _mid, sid, rev = setup_seq(u, clip)
    before = worker.conn.execute("SELECT revision, timeline_json FROM sequences WHERE id=?", (sid,)).fetchone()
    revs_before = [r[0] for r in worker.conn.execute(
        "SELECT revision FROM sequence_revisions WHERE sequence_id=? ORDER BY revision", (sid,))]
    doc = json.loads(before["timeline_json"])
    doc["tracks"][1]["items"][0]["gain_db"] = -6.0
    real = sequences._sync_media
    calls = {"n": 0}

    def explode(*a, **k):                         # runs after UPDATE sequences and INSERT sequence_revisions
        calls["n"] += 1
        raise Boom("the process stopped in the middle of a save (injected)")

    monkeypatch.setattr(sequences, "_sync_media", explode)
    with pytest.raises(Boom):
        u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
              json={"base_revision": rev, "timeline": doc, "reason": "autosave"})
    assert calls["n"] == 1
    after = worker.conn.execute("SELECT revision, timeline_json FROM sequences WHERE id=?", (sid,)).fetchone()
    assert tuple(after) == tuple(before)
    assert [r[0] for r in worker.conn.execute("SELECT revision FROM sequence_revisions WHERE sequence_id=? "
                                              "ORDER BY revision", (sid,))] == revs_before
    assert worker.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    monkeypatch.setattr(sequences, "_sync_media", real)
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
              json={"base_revision": rev, "timeline": doc, "reason": "autosave"})
    assert r.status_code == 200 and r.get_json()["revision"] == rev + 1
    stored = worker.conn.execute("SELECT timeline_json FROM sequence_revisions WHERE sequence_id=? AND revision=?",
                                 (sid, rev + 1)).fetchone()[0]
    assert json.loads(stored)["tracks"][1]["items"][0]["gain_db"] == -6.0


# ── media still referenced ────────────────────────────────────────────────

def test_media_a_sequence_uses_is_never_removed_silently(make_user, worker, clip):
    u = make_user()
    _pid, mid, sid, rev = setup_seq(u, clip)
    r = u.delete(f"/api/v2/media/{mid}?permanent=1", base_url=BASE)
    assert r.status_code == 409
    usage = r.get_json()["usage"]
    assert sid in json.dumps(usage), usage
    # removed from the project (restorable): the sequence still opens, saves and reopens with its references
    assert u.delete(f"/api/v2/media/{mid}", base_url=BASE).status_code == 200
    g = u.get(f"/api/v2/sequences/{sid}", base_url=BASE)
    assert g.status_code == 200
    doc = g.get_json()["timeline"]
    assert [i["media_id"] for t in doc["tracks"] for i in t.get("items", [])] == [mid, mid]
    doc["markers"] = [{"id": "m_s8", "at_us": S, "label": "still here"}]
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
              json={"base_revision": rev, "timeline": doc, "reason": "manual"})
    assert r.status_code == 200, r.get_json()
    assert any("removed" in json.dumps(w).lower() for w in r.get_json()["warnings"]), r.get_json()["warnings"]
    again = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()
    assert [i["media_id"] for t in again["timeline"]["tracks"] for i in t.get("items", [])] == [mid, mid]
    assert again["timeline"]["markers"][0]["id"] == "m_s8"
    # a render reports it instead of producing a silent gap
    r = render(u, sid, again["sequence"]["revision"])
    assert r.status_code == 409 and r.get_json().get("code") == "media_removed", r.get_json()
    # restored: the render is accepted
    assert u.post(f"/api/v2/media/{mid}/restore", base_url=BASE).status_code == 200
    r = render(u, sid, again["sequence"]["revision"])
    assert r.status_code == 202
    clear_queue(worker.conn)


# ── export job lifecycle: API and Socket.IO agree ─────────────────────────

def test_export_lifecycle_is_the_same_in_the_api_and_socket_events(ws, app, make_user, clip, monkeypatch):
    from studio_api import sockets
    worker = Worker(notify=sockets.emit_job)              # as the server's worker (studio_api.init_studio)
    u = make_user()
    _pid, _mid, sid, rev = setup_seq(u, clip, seconds=2.0)
    sock = ws.socketio.test_client(app, flask_test_client=u.client)
    sock.get_received()

    def events(jid):
        return [m["args"][0] for m in sock.get_received() if m["name"] == "studio:job" and m["args"][0]["id"] == jid]

    seen = {}
    # completed, with progress
    jid = render(u, sid, rev).get_json()["job_id"]
    clear_queue(worker.conn, [jid])
    drain(worker)
    ev = events(jid)
    api = u.get(f"/api/v2/jobs/{jid}", base_url=BASE).get_json()["job"]
    seen["completed"] = [e["status"] for e in ev]
    assert ev and ev[-1]["status"] == api["status"] == "completed"
    assert any(e["status"] == "processing" and (e.get("progress") or 0) > 0 for e in ev), seen
    assert ev[-1].get("output_media_id") == api.get("output_media_id") and api.get("output_media_id")
    # failed, then retry → completed (same job id)
    jid2 = render(u, sid, rev).get_json()["job_id"]
    if jid2 == jid:                                        # same revision + settings: the finished render is returned
        u2 = u.post(f"/api/v2/sequences/{sid}/render", base_url=BASE,
                    json={"revision": rev, "settings": {"format": "mp4_h264", "captions": "none", "quality": "small"}})
        jid2 = u2.get_json()["job_id"]
    clear_queue(worker.conn, [jid2])
    real = render_job.produce
    monkeypatch.setattr(render_job, "produce", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("encoder failed")))
    drain(worker)
    ev = events(jid2)
    api = u.get(f"/api/v2/jobs/{jid2}", base_url=BASE).get_json()["job"]
    seen["failed"] = [e["status"] for e in ev]
    assert ev[-1]["status"] == api["status"] == "failed" and ev[-1]["error_summary"] == api["error_summary"]
    monkeypatch.setattr(render_job, "produce", real)
    assert u.post(f"/api/v2/jobs/{jid2}/retry", base_url=BASE).status_code == 200
    drain(worker)
    ev = events(jid2)
    api = u.get(f"/api/v2/jobs/{jid2}", base_url=BASE).get_json()["job"]
    seen["retried"] = [e["status"] for e in ev]
    assert ev[0]["status"] == "queued" and ev[-1]["status"] == api["status"] == "completed"
    # cancelled while queued
    jid3 = u.post(f"/api/v2/sequences/{sid}/render", base_url=BASE, json={"revision": rev, "settings": {
        "format": "mp4_h264", "captions": "none", "quality": "high"}}).get_json()["job_id"]
    sock.get_received()
    assert u.post(f"/api/v2/jobs/{jid3}/cancel", base_url=BASE).status_code == 200
    ev = events(jid3)
    api = u.get(f"/api/v2/jobs/{jid3}", base_url=BASE).get_json()["job"]
    seen["cancelled"] = [e["status"] for e in ev]
    assert ev and ev[-1]["status"] == api["status"] == "cancelled"
    # delete the finished ones: the history and the API agree
    r = u.post(f"/api/v2/sequences/{sid}/renders/delete", base_url=BASE, json={"job_ids": [jid, jid2]})
    assert r.status_code == 200, r.get_json()
    hist = u.get(f"/api/v2/sequences/{sid}/renders", base_url=BASE).get_json()["renders"]
    assert {h["job"]["id"] for h in hist} == {jid3}
    sock.disconnect()
    worker.conn.close()


# ── S8-F1: a job recovery changed at start-up reaches the owner's open views ──

def test_jobs_interrupted_by_a_restart_are_sent_to_the_owner_when_they_connect(ws, app, make_user, clip):
    """Start-up recovery (Worker.recover) marks the jobs a crash left active as interrupted. No browser is
    connected at that moment, so no studio:job event carried the change: a view left open across the restart
    (the Export manager, the media viewer) showed "processing" until it was reloaded (S8 R5/R6). The owner's
    next connection (a reconnect included) must receive the job's current state; another user's must not."""
    a, b = make_user(), make_user()
    pid = a.post("/api/v2/projects", base_url=BASE, json={"name": "F1", "kind": "video"}).get_json()["project"]["id"]
    w = Worker()
    jid = repo.create_job(w.conn, a.id, render_job.TYPE, {"sequence_id": "x", "revision": 1}, project_id=pid)
    repo.transition(w.conn, jid, "validating")
    repo.transition(w.conn, jid, "scheduled")
    repo.transition(w.conn, jid, "processing", progress=40, step="Rendering segment 2 of 3")
    w.recover()                                            # as at start-up, after the crash
    assert job(w, jid)["status"] == "interrupted"
    sa = ws.socketio.test_client(app, flask_test_client=a.client)
    sb = ws.socketio.test_client(app, flask_test_client=b.client)
    got_a = [m["args"][0] for m in sa.get_received() if m["name"] == "studio:job" and m["args"][0]["id"] == jid]
    got_b = [m["args"][0] for m in sb.get_received() if m["name"] == "studio:job" and m["args"][0]["id"] == jid]
    sa.disconnect(); sb.disconnect()
    w.conn.close()
    assert [e["status"] for e in got_a] == ["interrupted"], got_a
    assert got_a[0]["error_summary"] == "Interrupted by an application restart"
    assert got_b == []
