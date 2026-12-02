"""M5 UX corrections: cancelling and clearing a video analysis.

  * cancel a queued and an active analysis: nothing is stored, and a previous
    completed result is kept
  * DELETE /api/v2/media/<mid>/video-analysis clears the cached result for
    good (a fresh read is empty), cancels a waiting or running analysis, and
    never touches the file, its derivatives, sequences, revisions or plans
  * owner-only, CSRF and Origin required, images refused
  * clear versus the analysis job's commit, in both orders and while the
    commit holds the write lock: a cleared result is never written back
  * Auto Edit: a cancelled required analysis gives no plan (409
    needs_analysis); planning works again after a new analysis
"""
import threading
import time

import pytest

import videolib
from conftest import BASE, file_tuple
from studio_api.db import connect
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import Worker
from studio_api.video import analyze

S = 1_000_000
ANALYZE, PLAN, PREP = ["video.analyze"], ["video.plan"], ["video.prepare"]


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("m5ux")
    return {n: videolib.build(n, d) for n in ("long_silence", "clean")}


@pytest.fixture
def worker():
    w = Worker()
    yield w
    drain(w, None)
    w.conn.close()


def drain(w, types):
    while (row := repo.claim_next(w.conn, include_types=types)) is not None:
        w.run_one(row)


def project(u):
    return u.post("/api/v2/projects", base_url=BASE, json={"name": "UX", "kind": "video"}).get_json()["project"]["id"]


def upload(u, pid, path):
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()["media"]["id"]


def state(u, mid):
    r = u.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE)
    assert r.status_code == 200
    return r.get_json()


def rows(w, mid):
    return w.conn.execute("SELECT COUNT(*) FROM video_analyses WHERE media_id=?", (mid,)).fetchone()[0]


def job_status(w, jid):
    return w.conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0]


def analysed(u, w, mid):
    r = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE)
    assert r.status_code == 202
    drain(w, ANALYZE)
    a = state(u, mid)["analysis"]
    assert a is not None
    return a


# ── cancel ─────────────────────────────────────────────────────────────────

def test_cancel_a_queued_analysis_stores_nothing_and_it_can_run_again(make_user, worker, clips):
    u = make_user()
    mid = upload(u, project(u), clips["clean"])
    jid = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).get_json()["job_id"]
    assert state(u, mid)["job"]["status"] == "queued"
    r = u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE)
    assert r.status_code == 200
    st = state(u, mid)
    assert st["job"]["id"] == jid and st["job"]["status"] == "cancelled" and st["job"]["cancel_requested"] is True
    assert st["analysis"] is None
    drain(worker, ANALYZE)
    assert job_status(worker, jid) == "cancelled" and rows(worker, mid) == 0
    # Analyse again: a new job, which completes
    r = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE)
    assert r.status_code == 202 and r.get_json()["job_id"] != jid
    drain(worker, ANALYZE)
    assert state(u, mid)["analysis"] is not None and state(u, mid)["job"]["status"] == "completed"


def test_cancel_an_active_analysis_keeps_the_previous_result(make_user, worker, clips, monkeypatch):
    u = make_user()
    mid = upload(u, project(u), clips["clean"])
    old = analysed(u, worker, mid)
    jid = u.post(f"/api/v2/media/{mid}/video-analyze?force=1", base_url=BASE).get_json()["job_id"]
    real = analyze.JOB.handler
    seen = {}

    def handler_then_cancel(ctx):
        out = real(ctx)                        # measured; the job is now 'processing'
        seen["status"] = job_status(worker, jid)
        assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
        return out
    monkeypatch.setattr(analyze.JOB, "handler", handler_then_cancel)
    drain(worker, ANALYZE)
    assert seen["status"] == "processing"
    assert job_status(worker, jid) == "cancelled"
    st = state(u, mid)
    assert st["job"]["status"] == "cancelled"
    assert rows(worker, mid) == 1 and st["analysis"]["analysed_at"] == old["analysed_at"]   # the old result is kept


# ── clear ──────────────────────────────────────────────────────────────────

def test_clear_is_persistent_and_touches_nothing_else(make_user, worker, clips, monkeypatch):
    monkeypatch.setenv("AIKINZ_AUTO_PREPARE", "1")
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["long_silence"])
    drain(worker, PREP)
    derivs = worker.conn.execute("SELECT kind, storage_relpath FROM media_derivatives WHERE media_id=? ORDER BY kind",
                                 (mid,)).fetchall()
    assert {d["kind"] for d in derivs} >= {"proxy", "filmstrip", "waveform"}
    # a sequence using the file, and an Auto Edit plan made from its analysis
    s = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "Cut"}).get_json()
    sid, tl = s["sequence"]["id"], s["timeline"]
    for t in tl["tracks"]:
        if t["id"] in ("t_v1", "t_a1"):
            t["items"] = [{"id": f"c_{t['id'][2:]}", "media_id": mid, "link": "l_1", "start_us": 0, "in_us": 0,
                           "out_us": 20 * S}]
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE, json={"base_revision": 1, "timeline": tl, "reason": "manual"})
    assert r.status_code == 200
    rev = r.get_json()["revision"]
    analysed(u, worker, mid)
    assert u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE,
                  json={"goal": "remove_silences", "base_revision": rev}).status_code == 202
    drain(worker, PLAN)
    plans_before = u.get(f"/api/v2/sequences/{sid}/plans", base_url=BASE).get_json()["plans"]
    assert len(plans_before) == 1
    revs_before = worker.conn.execute("SELECT COUNT(*) FROM sequence_revisions WHERE sequence_id=?", (sid,)).fetchone()[0]
    original = u.get(f"/api/v2/media/{mid}/file", base_url=BASE)
    original_bytes = original.data if original.status_code == 200 else None
    jobs_before = worker.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    r = u.delete(f"/api/v2/media/{mid}/video-analysis", base_url=BASE)
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["analysis"] is None and body["cleared"] == 1 and body["cancelled_jobs"] == []
    # cleared for good: a fresh read (as after a page reload) is empty, and nothing was queued
    assert state(u, mid)["analysis"] is None and rows(worker, mid) == 0
    assert worker.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == jobs_before
    # nothing else changed: file, derivatives, sequence, revisions, plans
    assert worker.conn.execute("SELECT kind, storage_relpath FROM media_derivatives WHERE media_id=? ORDER BY kind",
                               (mid,)).fetchall() == derivs
    from studio_api import storage
    m = worker.conn.execute("SELECT storage_relpath, project_id, purged_at, deleted_at FROM media_assets WHERE id=?",
                            (mid,)).fetchone()
    assert m["purged_at"] is None and m["deleted_at"] is None
    assert storage.resolve_media(m["storage_relpath"], u.id, m["project_id"]).is_file()
    if original_bytes is not None:
        assert u.get(f"/api/v2/media/{mid}/file", base_url=BASE).data == original_bytes
    for kind in ("proxy", "filmstrip", "waveform"):
        assert u.get(f"/api/v2/media/{mid}/derivatives/{kind}", base_url=BASE).status_code in (200, 206)
    seq = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()
    assert seq["sequence"]["revision"] == rev
    assert worker.conn.execute("SELECT COUNT(*) FROM sequence_revisions WHERE sequence_id=?", (sid,)).fetchone()[0] == revs_before
    plans_after = u.get(f"/api/v2/sequences/{sid}/plans", base_url=BASE).get_json()["plans"]
    assert [(p["id"], p["status"]) for p in plans_after] == [(p["id"], p["status"]) for p in plans_before]
    # clearing again is harmless; Analyse regenerates the result (not a cached hit)
    assert u.delete(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).get_json()["cleared"] == 0
    r = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE)
    assert r.status_code == 202 and r.get_json()["cached"] is False
    drain(worker, ANALYZE)
    assert state(u, mid)["analysis"] is not None


def test_clear_cancels_a_waiting_analysis(make_user, worker, clips):
    u = make_user()
    mid = upload(u, project(u), clips["clean"])
    analysed(u, worker, mid)
    jid = u.post(f"/api/v2/media/{mid}/video-analyze?force=1", base_url=BASE).get_json()["job_id"]
    body = u.delete(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).get_json()
    assert body["cleared"] == 1 and body["cancelled_jobs"] == [{"id": jid, "status": "cancelled"}]
    assert body["job"]["status"] == "cancelled"
    drain(worker, ANALYZE)
    assert rows(worker, mid) == 0 and state(u, mid)["analysis"] is None


def test_clear_is_owner_only_and_needs_csrf_and_origin(make_user, anon, worker, clips, media):
    a, b = make_user(), make_user()
    pid = project(a)
    mid = upload(a, pid, clips["clean"])
    analysed(a, worker, mid)
    assert b.delete(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).status_code == 404
    assert anon.delete(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).status_code in (400, 401, 302, 403)
    assert a.client.delete(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).status_code in (400, 403)
    assert a.client.delete(f"/api/v2/media/{mid}/video-analysis", base_url=BASE,
                           headers={"X-CSRFToken": a.token, "Origin": "http://evil.example"}).status_code in (400, 403)
    assert rows(worker, mid) == 1                     # untouched by every refused request
    # images and bad ids
    img = a.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(media["image"])},
                 content_type="multipart/form-data").get_json()["media"]["id"]
    assert a.delete(f"/api/v2/media/{img}/video-analysis", base_url=BASE).status_code == 404
    assert a.delete("/api/v2/media/" + "z" * 32 + "/video-analysis", base_url=BASE).status_code == 404
    # another user's cancel of the owner's job is refused too (the existing job endpoint)
    jid = a.post(f"/api/v2/media/{mid}/video-analyze?force=1", base_url=BASE).get_json()["job_id"]
    assert b.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 404
    assert job_status(worker, jid) == "queued"


# ── clear versus the analysis job's commit ─────────────────────────────────

def test_clear_during_the_analysis_wins_and_nothing_is_written_back(make_user, worker, clips, monkeypatch):
    u = make_user()
    mid = upload(u, project(u), clips["clean"])
    jid = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).get_json()["job_id"]
    real = analyze.JOB.handler

    def handler_then_clear(ctx):
        out = real(ctx)                        # measurements done; the commit has not started
        assert u.delete(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).status_code == 200
        return out
    monkeypatch.setattr(analyze.JOB, "handler", handler_then_clear)
    drain(worker, ANALYZE)
    assert job_status(worker, jid) == "cancelled"
    assert rows(worker, mid) == 0 and state(u, mid)["analysis"] is None


def test_clear_waiting_for_the_commit_lock_removes_the_result_after_it(make_user, worker, clips, monkeypatch):
    """The clear arrives while the job's commit transaction holds the write
    lock: it waits, then deletes what was committed. Cleared, either way."""
    u = make_user()
    mid = upload(u, project(u), clips["clean"])
    jid = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).get_json()["job_id"]
    real_commit = analyze.JOB.on_commit
    box = {}

    def clear_from_another_connection():
        c = connect()
        try:
            box["out"] = analyze.clear(c, u.id, mid)
        finally:
            c.close()

    def commit_while_a_clear_waits(conn, row, result):
        t = threading.Thread(target=clear_from_another_connection)
        t.start()
        box["t"] = t
        time.sleep(0.4)
        box["waiting"] = t.is_alive()          # blocked on BEGIN IMMEDIATE
        return real_commit(conn, row, result)
    monkeypatch.setattr(analyze.JOB, "on_commit", commit_while_a_clear_waits)
    drain(worker, ANALYZE)
    box["t"].join(timeout=10)
    assert box["waiting"] is True
    assert job_status(worker, jid) == "completed"          # the commit went first …
    assert box["out"]["cleared"] == 1                       # … and the clear then removed its row
    assert rows(worker, mid) == 0 and state(u, mid)["analysis"] is None


def test_clear_after_completion_removes_the_result(make_user, worker, clips):
    u = make_user()
    mid = upload(u, project(u), clips["clean"])
    analysed(u, worker, mid)
    assert u.delete(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).get_json()["cleared"] == 1
    assert rows(worker, mid) == 0


# ── Auto Edit after a cancelled analysis ───────────────────────────────────

def test_a_cancelled_required_analysis_gives_no_plan_and_planning_can_be_retried(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["long_silence"])
    s = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "Cut"}).get_json()
    sid, tl = s["sequence"]["id"], s["timeline"]
    for t in tl["tracks"]:
        if t["id"] in ("t_v1", "t_a1"):
            t["items"] = [{"id": f"c_{t['id'][2:]}", "media_id": mid, "link": "l_1", "start_us": 0, "in_us": 0,
                           "out_us": 20 * S}]
    rev = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
                json={"base_revision": 1, "timeline": tl, "reason": "manual"}).get_json()["revision"]
    pre = u.get(f"/api/v2/sequences/{sid}/plan-preflight?goal=remove_silences", base_url=BASE).get_json()
    assert pre["needs_analysis"] == [mid]
    jid = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE).get_json()["job_id"]
    assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
    drain(worker, ANALYZE)
    # still needs the analysis; planning is refused and nothing is stored
    pre = u.get(f"/api/v2/sequences/{sid}/plan-preflight?goal=remove_silences", base_url=BASE).get_json()
    assert pre["needs_analysis"] == [mid]
    r = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json={"goal": "remove_silences", "base_revision": rev})
    assert r.status_code == 409 and r.get_json()["code"] == "needs_analysis"
    drain(worker, PLAN)
    assert worker.conn.execute("SELECT COUNT(*) FROM cut_plans WHERE sequence_id=?", (sid,)).fetchone()[0] == 0
    # retry: analyse, then plan
    analysed(u, worker, mid)
    r = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json={"goal": "remove_silences", "base_revision": rev})
    assert r.status_code == 202
    drain(worker, PLAN)
    assert len(u.get(f"/api/v2/sequences/{sid}/plans", base_url=BASE).get_json()["plans"]) == 1
