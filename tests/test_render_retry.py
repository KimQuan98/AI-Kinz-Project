"""Retry of a render is the same logical render again (owner request after M7).

  * cancelled or failed render → Retry → the same job (id, sequence, revision,
    settings, place in the history) is queued again; no new job row, no new
    entry in the history;
  * the retry that succeeds turns that entry Completed with its download;
    exactly one `renders` row, one export media row and one file in exports/;
  * a retry that fails again leaves Retry available on the same entry;
  * many retry requests at once → one attempt (the others are refused);
  * a retry is checked again first (a removed file → 409, the entry unchanged);
  * an interrupted render's unregistered leftover output is removed by the retry;
  * older attempt chains (one job row per attempt) show as one entry;
  * every other job type keeps its retry: a new job row with retry_of_job_id.
"""
from __future__ import annotations

import json
import threading

from conftest import BASE
from studio_api import storage
from studio_api.db import connect
from studio_api.jobs import repository as repo
from test_render_jobs import (RENDER, Crash, clear_queue, clips, drain, job, project, sequence,  # noqa: F401
                              start, upload, worker)
from studio_api.video import render_job


def _render(u, w, clip, seconds=2.0, **settings):
    pid = project(u)
    m = upload(u, pid, clip)
    sid, rev = sequence(u, pid, m["id"], seconds=seconds, name="Retry cut")
    r = start(u, sid, rev, **settings)
    assert r.status_code == 202, r.get_data(as_text=True)
    jid = r.get_json()["job_id"]
    clear_queue(w.conn, [jid])
    return pid, m, sid, rev, jid


def _history(u, sid):
    r = u.get(f"/api/v2/sequences/{sid}/renders", base_url=BASE)
    assert r.status_code == 200
    return r.get_json()["renders"]


def _retry(u, jid):
    return u.post(f"/api/v2/jobs/{jid}/retry", base_url=BASE)


def _counts(w, u, sid, pid):
    c = w.conn
    return {
        "jobs": c.execute("SELECT COUNT(*) FROM jobs WHERE type=? AND json_extract(config_json, '$.sequence_id')=?",
                          (render_job.TYPE, sid)).fetchone()[0],
        "renders": c.execute("SELECT COUNT(*) FROM renders WHERE sequence_id=?", (sid,)).fetchone()[0],
        "exports": c.execute("SELECT COUNT(*) FROM media_assets WHERE project_id=? AND role='export'",
                             (pid,)).fetchone()[0],
        "files": sum(1 for p in storage.project_subdir(u.id, pid, "exports").iterdir() if p.is_file()),
    }


def _assert_one_completed_render(w, u, sid, pid, jid, rev, stored):
    h = _history(u, sid)
    assert len(h) == 1 and h[0]["job"]["id"] == jid and h[0]["job"]["status"] == "completed"
    assert h[0]["output"] and h[0]["output"]["filename"] == f"Retry cut (rev {rev}).mp4"
    assert u.get(h[0]["output"]["url"], base_url=BASE).status_code == 200
    assert _counts(w, u, sid, pid) == {"jobs": 1, "renders": 1, "exports": 1, "files": 1}
    rr = w.conn.execute("SELECT * FROM renders WHERE sequence_id=?", (sid,)).fetchone()
    j = job(w, jid)
    assert rr["job_id"] == jid and rr["revision"] == rev and rr["output_media_id"] == j["output_media_id"]
    assert json.loads(rr["settings_json"]) == stored
    return j


def test_cancelled_render_retry_runs_the_same_render_again(make_user, worker, clips):
    u, other = make_user(), make_user()
    pid, _m, sid, rev, jid = _render(u, worker, clips["talk"], quality="small")
    cfg_before = job(worker, jid)["config_json"]
    stored = json.loads(cfg_before)["settings"]
    assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).get_json()["status"] == "cancelled"
    h = _history(u, sid)
    assert [e["job"]["status"] for e in h] == ["cancelled"]
    # a later revision is saved before the retry: the retry still renders the one it was made from
    t = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["timeline"]
    t["tracks"][0]["items"][0]["out_us"] = t["tracks"][1]["items"][0]["out_us"] = 4_000_000
    assert u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
                 json={"base_revision": rev, "timeline": t}).status_code == 200
    assert _retry(other, jid).status_code == 404                              # owner only
    r = _retry(u, jid)
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["job_id"] == jid and body["same_job"] is True
    assert body["job"]["status"] == "queued" and body["job"]["attempt"] == 2 and body["job"]["retry_of_job_id"] is None
    h = _history(u, sid)
    assert len(h) == 1 and h[0]["job"]["id"] == jid and h[0]["job"]["status"] == "queued"
    assert h[0]["revision"] == rev and h[0]["settings"] == stored
    assert job(worker, jid)["config_json"] == cfg_before                     # sequence, revision, settings kept
    assert _counts(worker, u, sid, pid)["jobs"] == 1
    assert drain(worker, RENDER) == [jid]
    j = _assert_one_completed_render(worker, u, sid, pid, jid, rev, stored)
    res = json.loads(j["result_json"])
    assert res["frames"] == 60                                                # 2 s: the original revision
    assert j["attempt"] == 2 and j["error_summary"] is None
    # completed: no further retry
    assert _retry(u, jid).status_code == 409
    assert _counts(worker, u, sid, pid) == {"jobs": 1, "renders": 1, "exports": 1, "files": 1}


def test_failed_render_retry_fails_again_then_succeeds_on_the_same_entry(make_user, worker, clips, monkeypatch):
    u = make_user()
    pid, _m, sid, rev, jid = _render(u, worker, clips["talk"])
    stored = json.loads(job(worker, jid)["config_json"])["settings"]
    real = render_job.produce

    def broken(*a, **k):
        raise RuntimeError("encoder exploded")

    monkeypatch.setattr(render_job, "produce", broken)
    drain(worker, RENDER)
    j = job(worker, jid)
    assert j["status"] == "failed" and "encoder exploded" in j["error_summary"]
    h = _history(u, sid)
    assert len(h) == 1 and h[0]["job"]["status"] == "failed"
    # retry → fails again: still one entry, failed, Retry still possible
    assert _retry(u, jid).status_code == 200
    assert job(worker, jid)["error_summary"] is None                         # the old error is cleared on requeue
    drain(worker, RENDER)
    h = _history(u, sid)
    assert len(h) == 1 and h[0]["job"]["id"] == jid and h[0]["job"]["status"] == "failed"
    assert h[0]["job"]["attempt"] == 2 and "encoder exploded" in h[0]["job"]["error_summary"]
    assert _counts(worker, u, sid, pid) == {"jobs": 1, "renders": 0, "exports": 0, "files": 0}
    # third attempt works
    monkeypatch.setattr(render_job, "produce", real)
    r = _retry(u, jid)
    assert r.status_code == 200 and r.get_json()["job"]["attempt"] == 3
    drain(worker, RENDER)
    j = _assert_one_completed_render(worker, u, sid, pid, jid, rev, stored)
    assert j["attempt"] == 3
    # each attempt is recorded internally (job events)
    msgs = [e["message"] for e in worker.conn.execute(
        "SELECT message FROM job_events WHERE job_id=? ORDER BY id", (jid,))]
    assert "Retry requested by owner (attempt 2)" in msgs and "Retry requested by owner (attempt 3)" in msgs
    assert sum(1 for m in msgs if m and "encoder exploded" in m) == 2


def test_rapid_retries_queue_one_attempt(make_user, worker, clips):
    u = make_user()
    pid, _m, sid, _rev, jid = _render(u, worker, clips["talk"])
    assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
    # many requests at the same moment, each on its own database connection
    n = 8
    conns = [connect() for _ in range(n)]
    barrier = threading.Barrier(n)
    results = []

    def go(c):
        barrier.wait()
        try:
            results.append(("ok", repo.retry_job(c, jid, u.id)))
        except repo.InvalidTransition as exc:
            results.append(("refused", str(exc)))

    threads = [threading.Thread(target=go, args=(c,)) for c in conns]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    for c in conns:
        c.close()
    assert len(results) == n
    oks = [r for r in results if r[0] == "ok"]
    assert oks == [("ok", jid)], results
    assert all("already queued" in r[1] for r in results if r[0] == "refused")
    j = job(worker, jid)
    assert j["status"] == "queued" and j["attempt"] == 2
    # and through the API, a second click while it waits is refused
    r = _retry(u, jid)
    assert r.status_code == 409 and "already queued" in r.get_json()["error"]
    assert _counts(worker, u, sid, pid)["jobs"] == 1
    assert worker.conn.execute("SELECT COUNT(*) FROM job_events WHERE job_id=? AND message LIKE 'Retry requested%'",
                               (jid,)).fetchone()[0] == 1
    assert drain(worker, RENDER) == [jid]                                      # one attempt runs
    assert job(worker, jid)["status"] == "completed"
    assert _counts(worker, u, sid, pid) == {"jobs": 1, "renders": 1, "exports": 1, "files": 1}


def test_retry_is_checked_again_and_refused_without_changing_the_entry(make_user, worker, clips):
    u = make_user()
    pid, m, sid, _rev, jid = _render(u, worker, clips["talk"])
    assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
    worker.conn.execute("UPDATE media_assets SET deleted_at='2026-12-10T00:00:00Z' WHERE id=?", (m["id"],))
    r = _retry(u, jid)
    assert r.status_code == 409 and r.get_json()["code"] == "media_removed"
    j = job(worker, jid)
    assert j["status"] == "cancelled" and j["attempt"] == 1
    worker.conn.execute("UPDATE media_assets SET deleted_at=NULL WHERE id=?", (m["id"],))
    assert u.delete(f"/api/v2/sequences/{sid}", base_url=BASE).status_code == 200
    r = _retry(u, jid)
    assert r.status_code == 409 and r.get_json()["code"] == "not_found"
    assert job(worker, jid)["status"] == "cancelled"


def test_retry_of_an_interrupted_render_removes_its_leftover_output(make_user, worker, clips, monkeypatch):
    """A crash after the atomic move into exports/ and before the commit; the file is damaged while the
    app is down, so recovery does not register it. The retry removes it: one file in the end."""
    from studio_api.jobs import runner
    u = make_user()
    pid, _m, sid, rev, jid = _render(u, worker, clips["talk"])
    stored = json.loads(job(worker, jid)["config_json"])["settings"]
    real_insert = runner.insert_media_row

    def crash(*a, **k):
        raise Crash()

    monkeypatch.setattr(runner, "insert_media_row", crash)
    with __import__("pytest").raises(Crash):
        worker.run_one(repo.claim_next(worker.conn, include_types=RENDER))
    monkeypatch.setattr(runner, "insert_media_row", real_insert)
    rel = job(worker, jid)["expected_output_relpath"]
    left = storage.resolve_media(rel, u.id, pid)
    left.write_bytes(b"not a video")
    worker.recover()
    assert job(worker, jid)["status"] == "interrupted" and left.is_file()
    assert _retry(u, jid).status_code == 200
    assert not left.exists() and job(worker, jid)["expected_output_relpath"] is None
    drain(worker, RENDER)
    _assert_one_completed_render(worker, u, sid, pid, jid, rev, stored)


def test_older_attempt_chains_show_as_one_entry(make_user, worker, clips):
    """Renders retried before this change have one job row per attempt (retry_of_job_id): only the
    newest attempt is listed."""
    u = make_user()
    _pid, _m, sid, _rev, jid = _render(u, worker, clips["talk"])
    assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
    row = job(worker, jid)
    inputs = [r["media_id"] for r in worker.conn.execute("SELECT media_id FROM job_inputs WHERE job_id=?", (jid,))]
    old = repo.create_job(worker.conn, u.id, render_job.TYPE, json.loads(row["config_json"]), inputs,
                          row["project_id"], retry_of=jid, attempt=2)      # what the old retry made
    h = _history(u, sid)
    assert [e["job"]["id"] for e in h] == [old]


def test_other_job_types_keep_their_retry(make_user, worker, clips):
    """Only video.render retries in place; e.g. a rendered preview or any other type still gets a new
    attempt row linked by retry_of_job_id (201)."""
    assert set(repo.RETRY_IN_PLACE) == {render_job.TYPE}
    u = make_user()
    pid = project(u)
    for jtype in ("video.preview", "image.edit", "test.render"):
        jid = repo.create_job(worker.conn, u.id, jtype, {"x": 1}, project_id=pid)
        worker.conn.execute("UPDATE jobs SET status='failed' WHERE id=?", (jid,))
        r = _retry(u, jid)
        assert r.status_code == 201, r.get_data(as_text=True)
        body = r.get_json()
        assert body["job_id"] != jid and body["same_job"] is False
        new = job(worker, body["job_id"])
        assert new["retry_of_job_id"] == jid and new["attempt"] == 2 and new["type"] == jtype
        assert job(worker, jid)["status"] == "failed"                           # the old row is left as it was
        worker.conn.execute("UPDATE jobs SET status='cancelled' WHERE id=?", (body["job_id"],))
