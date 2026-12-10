"""Deleting renders from a sequence's render history (Export manager, owner request).

  * several finished renders (done, cancelled, failed) are deleted in one request:
    they leave the history, their job rows stay (dismissed_at), and a done
    render's export is deleted permanently (row purged, file removed);
  * an export used in a sequence is refused (409 in_use), nothing deleted;
  * all or nothing: a render that is waiting or rendering is refused (409
    still_running), and nothing else in that request is deleted;
  * unknown, foreign or already deleted renders → 404; bad input → 400;
  * a deleted render cannot be retried;
  * other renders and later renders of the sequence are unaffected;
  * deleting the newest attempt of an older attempt chain deletes the whole chain:
    no older attempt can be retried into an export nobody sees (nor before the
    delete: an attempt with a newer attempt is refused, 409 superseded).
"""
from __future__ import annotations

import json

from conftest import BASE
from studio_api import storage
from studio_api.jobs import repository as repo
from studio_api.video import render_job
from test_render_jobs import (RENDER, clear_queue, clips, drain, job, project, sequence,  # noqa: F401
                              start, upload, worker)


def _seq(u, w, clip, name="Delete cut"):
    pid = project(u)
    m = upload(u, pid, clip)
    sid, rev = sequence(u, pid, m["id"], seconds=2.0, name=name)
    return pid, sid, rev


def _queue(u, w, sid, rev, **settings):
    r = start(u, sid, rev, **settings)
    assert r.status_code == 202, r.get_data(as_text=True)
    jid = r.get_json()["job_id"]
    clear_queue(w.conn, [jid])
    return jid


def _history(u, sid):
    r = u.get(f"/api/v2/sequences/{sid}/renders", base_url=BASE)
    assert r.status_code == 200
    return r.get_json()["renders"]


def _delete(u, sid, ids):
    return u.post(f"/api/v2/sequences/{sid}/renders/delete", base_url=BASE, json={"job_ids": ids})


def _export_files(u, pid):
    d = storage.project_subdir(u.id, pid, "exports")
    return sorted(p.name for p in d.iterdir() if p.is_file())


def test_delete_several_finished_renders(make_user, worker, clips):
    u, other = make_user(), make_user()
    pid, sid, rev = _seq(u, worker, clips["talk"])
    done = _queue(u, worker, sid, rev, quality="small")
    assert drain(worker, RENDER) == [done]
    cancelled = _queue(u, worker, sid, rev, format="wav")
    assert u.post(f"/api/v2/jobs/{cancelled}/cancel", base_url=BASE).get_json()["status"] == "cancelled"
    failed = _queue(u, worker, sid, rev, format="wav", loudness="-23")
    worker.conn.execute("UPDATE jobs SET status='failed', error_summary='boom' WHERE id=?", (failed,))
    kept = _queue(u, worker, sid, rev, format="wav", loudness="-14")
    assert u.post(f"/api/v2/jobs/{kept}/cancel", base_url=BASE).status_code == 200
    assert len(_history(u, sid)) == 4
    export = job(worker, done)["output_media_id"]
    files = _export_files(u, pid)
    assert len(files) == 1

    assert _delete(other, sid, [done]).status_code == 404                     # another user's sequence
    r = _delete(u, sid, [done, cancelled, failed, done])                      # a repeated id counts once
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert sorted(body["deleted"]) == sorted([done, cancelled, failed])
    assert body["files_deleted"] == 1 and body["freed_bytes"] > 0 and body["pending_files"] == 0

    assert [e["job"]["id"] for e in _history(u, sid)] == [kept]               # only the one left
    for jid in (done, cancelled, failed):                                     # the job rows stay
        j = job(worker, jid)
        assert j["dismissed_at"] is not None
    assert job(worker, kept)["dismissed_at"] is None
    assert job(worker, done)["status"] == "completed" and job(worker, failed)["status"] == "failed"
    ev = worker.conn.execute("SELECT message FROM job_events WHERE job_id=? ORDER BY id DESC", (done,)).fetchone()
    assert ev["message"] == "Deleted from the render history by owner"
    # the export is deleted for good: gone from the project, its file removed, not restorable
    media = u.get(f"/api/v2/projects/{pid}", base_url=BASE).get_json()["media"]
    assert export not in {m["id"] for m in media}
    removed = u.get(f"/api/v2/projects/{pid}/removed", base_url=BASE).get_json()["media"]
    assert export not in {m["id"] for m in removed}
    assert worker.conn.execute("SELECT purged_at FROM media_assets WHERE id=?", (export,)).fetchone()["purged_at"]
    assert _export_files(u, pid) == []
    assert u.get(f"/api/v2/media/{export}/file", base_url=BASE).status_code == 404
    assert u.post(f"/api/v2/media/{export}/restore", base_url=BASE).status_code == 404
    # the rows that refer to it stay (as for any permanent delete)
    assert worker.conn.execute("SELECT COUNT(*) FROM renders WHERE sequence_id=?", (sid,)).fetchone()[0] == 1
    # deleted once: a second delete of the same render is not found, and nothing else changes
    assert _delete(u, sid, [done]).status_code == 404
    assert _delete(u, sid, [kept, done]).status_code == 404
    assert [e["job"]["id"] for e in _history(u, sid)] == [kept]


def test_a_waiting_render_is_refused_and_nothing_is_deleted(make_user, worker, clips):
    u = make_user()
    _pid, sid, rev = _seq(u, worker, clips["talk"])
    finished = _queue(u, worker, sid, rev, format="wav")
    assert u.post(f"/api/v2/jobs/{finished}/cancel", base_url=BASE).status_code == 200
    waiting = _queue(u, worker, sid, rev, format="wav", loudness="-14")
    r = _delete(u, sid, [finished, waiting])
    assert r.status_code == 409
    assert r.get_json()["code"] == "still_running" and r.get_json()["job_ids"] == [waiting]
    assert {e["job"]["id"] for e in _history(u, sid)} == {finished, waiting}
    assert job(worker, finished)["dismissed_at"] is None and job(worker, waiting)["status"] == "queued"
    # once it has finished it can be deleted
    assert drain(worker, RENDER) == [waiting]
    assert _delete(u, sid, [finished, waiting]).status_code == 200
    assert _history(u, sid) == []


def test_bad_requests_and_other_sequences(make_user, worker, clips):
    u = make_user()
    pid, sid, rev = _seq(u, worker, clips["talk"])
    jid = _queue(u, worker, sid, rev, format="wav")
    assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
    sid2, rev2 = sequence(u, pid, upload(u, pid, clips["talk"])["id"], seconds=2.0, name="Other")
    jid2 = _queue(u, worker, sid2, rev2, format="wav")
    assert u.post(f"/api/v2/jobs/{jid2}/cancel", base_url=BASE).status_code == 200
    url = f"/api/v2/sequences/{sid}/renders/delete"
    for body in ({"job_ids": []}, {"job_ids": "x"}, {"job_ids": ["not-an-id"]}, {"job_ids": [jid] * 101}):
        assert u.post(url, base_url=BASE, json=body).status_code == 400, body
    assert u.post(url, base_url=BASE, json={"job_ids": [jid], "extra": 1}).status_code == 400
    assert u.post(url, base_url=BASE, json=[jid]).status_code == 400
    assert _delete(u, sid, [jid2]).status_code == 404                         # a render of another sequence
    assert _delete(u, sid, [jid, "0" * 32]).status_code == 404                # unknown id: nothing deleted
    other_job = repo.create_job(worker.conn, u.id, "video.preview", {"sequence_id": sid}, project_id=pid)
    worker.conn.execute("UPDATE jobs SET status='failed' WHERE id=?", (other_job,))
    assert _delete(u, sid, [other_job]).status_code == 404                    # not a render
    assert [e["job"]["id"] for e in _history(u, sid)] == [jid]
    assert [e["job"]["id"] for e in _history(u, sid2)] == [jid2]
    assert u.post(f"/api/v2/sequences/{'f' * 32}/renders/delete", base_url=BASE,
                  json={"job_ids": [jid]}).status_code == 404


def test_a_deleted_render_cannot_be_retried(make_user, worker, clips):
    u = make_user()
    _pid, sid, rev = _seq(u, worker, clips["talk"])
    jid = _queue(u, worker, sid, rev, format="wav")
    assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
    assert _delete(u, sid, [jid]).status_code == 200
    r = u.post(f"/api/v2/jobs/{jid}/retry", base_url=BASE)
    assert r.status_code == 409 and "deleted" in r.get_json()["error"]
    j = job(worker, jid)
    assert j["status"] == "cancelled" and j["attempt"] == 1
    # the in-transaction guard too: a requeue of a deleted render changes nothing
    try:
        with worker.conn:
            repo.requeue_in_tx(worker.conn, jid, u.id, "test")
        raised = False
    except repo.InvalidTransition:
        raised = True
    assert raised and job(worker, jid)["status"] == "cancelled"
    # a new render of the sequence is listed as usual
    jid2 = _queue(u, worker, sid, rev, format="wav")
    assert [e["job"]["id"] for e in _history(u, sid)] == [jid2]


def test_deleting_the_newest_attempt_hides_an_older_chain(make_user, worker, clips):
    u = make_user()
    _pid, sid, rev = _seq(u, worker, clips["talk"])
    jid = _queue(u, worker, sid, rev, format="wav")
    assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
    row = job(worker, jid)
    inputs = [r["media_id"] for r in worker.conn.execute("SELECT media_id FROM job_inputs WHERE job_id=?", (jid,))]
    newest = repo.create_job(worker.conn, u.id, render_job.TYPE, json.loads(row["config_json"]), inputs,
                             row["project_id"], retry_of=jid, attempt=2)       # what the old retry made
    worker.conn.execute("UPDATE jobs SET status='cancelled' WHERE id=?", (newest,))
    assert [e["job"]["id"] for e in _history(u, sid)] == [newest]
    assert _delete(u, sid, [newest]).status_code == 200
    assert _history(u, sid) == []


def test_older_attempts_of_a_deleted_render_cannot_be_retried(make_user, worker, clips):
    """A chain a <- b <- c made by the old retry (the history lists only c). Before the delete an
    older attempt is refused (409 superseded); deleting c dismisses b and a too, and no retry of any
    of them (API, Processing Queue path, in-transaction guard) queues a run, an export or a file."""
    u = make_user()
    pid, sid, rev = _seq(u, worker, clips["talk"])
    a = _queue(u, worker, sid, rev, format="wav")
    assert u.post(f"/api/v2/jobs/{a}/cancel", base_url=BASE).status_code == 200
    row = job(worker, a)
    inputs = [r["media_id"] for r in worker.conn.execute("SELECT media_id FROM job_inputs WHERE job_id=?", (a,))]
    chain = [a]
    for n in (2, 3):                                         # what the old retry made
        j = repo.create_job(worker.conn, u.id, render_job.TYPE, json.loads(row["config_json"]), inputs,
                            row["project_id"], retry_of=chain[-1], attempt=n)
        worker.conn.execute("UPDATE jobs SET status=? WHERE id=?", ("failed" if n == 2 else "cancelled", j))
        chain.append(j)
    _, b, c = chain
    keep = _queue(u, worker, sid, rev, quality="small")      # an ordinary render, done: kept
    assert drain(worker, RENDER) == [keep]
    assert [e["job"]["id"] for e in _history(u, sid)] == [keep, c]

    def retry(j):
        return u.post(f"/api/v2/jobs/{j}/retry", base_url=BASE)

    def state():
        return {j: (job(worker, j)["status"], job(worker, j)["attempt"], job(worker, j)["output_media_id"])
                for j in chain}
    media = lambda: worker.conn.execute("SELECT COUNT(*) FROM media_assets WHERE owner_user_id=?",  # noqa: E731
                                        (u.id,)).fetchone()[0]
    before, n_media, files = state(), media(), _export_files(u, pid)
    # before the delete: the hidden older attempts are refused, the newest is not touched
    for j in (a, b):
        r = retry(j)
        assert r.status_code == 409 and r.get_json()["code"] == "superseded", r.get_data(as_text=True)
    assert state() == before
    # the delete takes the whole chain
    r = _delete(u, sid, [c])
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json()["deleted"] == [c] and r.get_json()["older_attempts"] == [a, b]
    assert all(job(worker, j)["dismissed_at"] for j in chain)
    assert worker.conn.execute("SELECT COUNT(*) FROM job_events WHERE job_id IN (?,?) AND message LIKE"
                               " '%older attempt of a deleted render%'", (a, b)).fetchone()[0] == 2
    assert [e["job"]["id"] for e in _history(u, sid)] == [keep]
    for j in chain:                                          # API (and the Processing Queue's retry)
        r = retry(j)
        assert r.status_code == 409 and r.get_json()["code"] == "not_found", r.get_data(as_text=True)
    for j in chain:                                          # the guard inside the transaction
        try:
            with repo.transaction(worker.conn):
                repo.requeue_in_tx(worker.conn, j, u.id, "test")
            raise AssertionError("requeued a deleted attempt")
        except repo.InvalidTransition:
            pass
    assert state() == before
    assert drain(worker, RENDER) == []                       # nothing queued, nothing rendered
    assert media() == n_media and _export_files(u, pid) == files
    assert [e["job"]["id"] for e in _history(u, sid)] == [keep]
    assert retry(keep).status_code == 409                    # a done render: unchanged rule


def test_an_attempt_with_a_newer_attempt_is_not_requeued(make_user, worker, clips):
    """The in-transaction guard alone (no dismissed_at): an older attempt is never queued again."""
    u = make_user()
    _pid, sid, rev = _seq(u, worker, clips["talk"])
    a = _queue(u, worker, sid, rev, format="wav")
    assert u.post(f"/api/v2/jobs/{a}/cancel", base_url=BASE).status_code == 200
    row = job(worker, a)
    newer = repo.create_job(worker.conn, u.id, render_job.TYPE, json.loads(row["config_json"]), [],
                            row["project_id"], retry_of=a, attempt=2)
    worker.conn.execute("UPDATE jobs SET status='failed' WHERE id=?", (newer,))
    try:
        with repo.transaction(worker.conn):
            repo.requeue_in_tx(worker.conn, a, u.id, "test")
        raise AssertionError("requeued an older attempt")
    except repo.InvalidTransition:
        pass
    assert job(worker, a)["status"] == "cancelled" and job(worker, a)["attempt"] == 1
    # the newest attempt itself is retried in place as usual
    r = u.post(f"/api/v2/jobs/{newer}/retry", base_url=BASE)
    assert r.status_code == 200 and r.get_json()["job_id"] == newer, r.get_data(as_text=True)
    assert job(worker, newer)["status"] == "queued" and job(worker, newer)["attempt"] == 3


def test_an_export_in_use_is_refused_and_nothing_is_deleted(make_user, worker, clips):
    u = make_user()
    pid, sid, rev = _seq(u, worker, clips["talk"])
    done = _queue(u, worker, sid, rev, quality="small")
    assert drain(worker, RENDER) == [done]
    other = _queue(u, worker, sid, rev, format="wav")
    assert u.post(f"/api/v2/jobs/{other}/cancel", base_url=BASE).status_code == 200
    export = job(worker, done)["output_media_id"]
    files = _export_files(u, pid)
    # the export is used in a sequence (e.g. added to a timeline)
    worker.conn.execute("INSERT INTO sequence_media(sequence_id, owner_user_id, media_id) VALUES (?,?,?)",
                        (sid, u.id, export))
    r = _delete(u, sid, [other, done])
    assert r.status_code == 409, r.get_data(as_text=True)
    body = r.get_json()
    assert body["code"] == "in_use" and body["job_ids"] == [done] and "Delete cut" in body["error"]
    assert {e["job"]["id"] for e in _history(u, sid)} == {done, other}          # nothing deleted
    assert job(worker, other)["dismissed_at"] is None
    assert worker.conn.execute("SELECT deleted_at, purged_at FROM media_assets WHERE id=?",
                               (export,)).fetchone()["purged_at"] is None
    assert _export_files(u, pid) == files
    # once it is no longer used, it can be deleted
    worker.conn.execute("DELETE FROM sequence_media WHERE media_id=?", (export,))
    assert _delete(u, sid, [other, done]).status_code == 200
    assert _history(u, sid) == [] and _export_files(u, pid) == []


def test_a_done_render_whose_export_was_already_deleted(make_user, worker, clips):
    """The export was deleted permanently from the project before: the render is still deleted."""
    u = make_user()
    pid, sid, rev = _seq(u, worker, clips["talk"])
    done = _queue(u, worker, sid, rev, quality="small")
    assert drain(worker, RENDER) == [done]
    export = job(worker, done)["output_media_id"]
    assert u.delete(f"/api/v2/media/{export}?permanent=1", base_url=BASE).status_code == 200
    r = _delete(u, sid, [done])
    assert r.status_code == 200 and r.get_json()["files_deleted"] == 0
    assert _history(u, sid) == []
