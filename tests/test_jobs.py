"""
Persistent job runner: lifecycle, atomic claim, real FFmpeg progress,
cancellation, failure logging, output validation, restart recovery,
retry and single-instance worker. Uses a test-only job type.
"""
import threading
import time
import uuid
from pathlib import Path

import pytest

from conftest import BASE
from studio_api import storage
from studio_api.db import connect, transaction, utcnow
from studio_api.jobs import procs, repository as repo
from studio_api.jobs.runner import JOB_TYPES, JobType, Worker, register_job_type


def _render(ctx):
    secs = float(ctx.config.get("seconds", 1))
    out = ctx.tmp_dir / "render.mp4"
    args = []
    if ctx.config.get("realtime"):
        args.append("-re")
    args += ["-f", "lavfi", "-i", f"testsrc=size=160x120:rate=25:duration={secs}",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)]
    ctx.ffmpeg(args, duration_s=secs, step="Rendering")
    return out


def _garbage(ctx):
    out = ctx.tmp_dir / "bad.mp4"
    out.write_bytes(b"not a video" * 100)
    return out


def _boom(ctx):
    raise ValueError("handler exploded")


@pytest.fixture(autouse=True, scope="module")
def _types():
    register_job_type(JobType("test.render", _render, "video"))
    register_job_type(JobType("test.garbage", _garbage, "video"))
    register_job_type(JobType("test.boom", _boom, "video"))
    yield
    for k in ("test.render", "test.garbage", "test.boom"):
        JOB_TYPES.pop(k, None)


@pytest.fixture
def conn():
    c = connect()
    yield c
    c.close()


@pytest.fixture
def worker():
    w = Worker()
    yield w
    w.conn.close()


def _project(conn, owner=1):
    pid, now = uuid.uuid4().hex, utcnow()
    with transaction(conn):
        conn.execute("INSERT INTO projects(id, owner_user_id, name, kind, created_at, updated_at)"
                     " VALUES (?,?,?,?,?,?)", (pid, owner, "jobs", "video", now, now))
    return pid


def _run_next(worker):
    row = repo.claim_next(worker.conn)
    assert row is not None
    worker.run_one(row)
    return row["id"]


def _job(conn, jid):
    return conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()


def _drain(conn):
    """Cancel leftover queued jobs from other tests so claims are deterministic."""
    conn.execute("UPDATE jobs SET status='cancelled' WHERE status='queued'")


def test_job_completes_with_validated_atomic_output(conn, worker):
    _drain(conn)
    pid = _project(conn)
    jid = repo.create_job(conn, 1, "test.render", {"seconds": 1}, project_id=pid)
    assert _run_next(worker) == jid
    j = _job(conn, jid)
    assert j["status"] == "completed" and j["progress"] == 100 and j["output_media_id"]
    m = conn.execute("SELECT * FROM media_assets WHERE id=?", (j["output_media_id"],)).fetchone()
    path = storage.resolve_media(m["storage_relpath"], 1, pid)
    assert path.exists() and "/generated/" in m["storage_relpath"]
    assert not (storage.tmp_root() / jid).exists()                 # scratch cleaned
    assert not storage.job_log_path(jid).exists()                  # success log not kept
    statuses = [r["status"] for r in conn.execute(
        "SELECT status FROM job_events WHERE job_id=? AND status IS NOT NULL ORDER BY id", (jid,))]
    assert statuses == ["queued", "validating", "scheduled", "processing", "completed"]


def test_failure_is_recorded_and_log_kept(conn, worker):
    _drain(conn)
    pid = _project(conn)
    jid = repo.create_job(conn, 1, "test.boom", {}, project_id=pid)
    _run_next(worker)
    j = _job(conn, jid)
    assert j["status"] == "failed" and "handler exploded" in j["error_summary"]
    assert "handler exploded" in storage.job_log_path(jid).read_text(encoding="utf-8")


def test_invalid_output_is_not_committed(conn, worker):
    _drain(conn)
    pid = _project(conn)
    jid = repo.create_job(conn, 1, "test.garbage", {}, project_id=pid)
    _run_next(worker)
    j = _job(conn, jid)
    assert j["status"] == "failed" and "validation" in j["error_summary"]
    assert j["output_media_id"] is None


def test_unknown_job_type_fails_honestly(conn, worker):
    _drain(conn)
    jid = repo.create_job(conn, 1, "image.enhance", {}, project_id=_project(conn))
    _run_next(worker)
    j = _job(conn, jid)
    assert j["status"] == "failed" and "not available" in j["error_summary"]


def test_cancel_queued_job(conn):
    jid = repo.create_job(conn, 1, "test.render", {}, project_id=_project(conn))
    assert repo.request_cancel(conn, jid, 2) is None            # not the owner
    assert repo.request_cancel(conn, jid, 1) == "cancelled"
    assert _job(conn, jid)["status"] == "cancelled"


def test_cancel_running_job_kills_only_its_ffmpeg(conn, worker):
    _drain(conn)
    pid = _project(conn)
    jid = repo.create_job(conn, 1, "test.render", {"seconds": 30, "realtime": True}, project_id=pid)
    row = repo.claim_next(worker.conn)
    t = threading.Thread(target=worker.run_one, args=(row,))
    t.start()
    end = time.time() + 20
    while time.time() < end and not (_job(conn, jid)["progress"] > 0 and procs.active_count(jid)):
        time.sleep(0.2)
    assert procs.active_count(jid) == 1
    assert repo.request_cancel(conn, jid, 1) == "processing"
    procs.kill_job(jid)
    t.join(15)
    assert not t.is_alive()
    assert _job(conn, jid)["status"] == "cancelled"
    assert procs.active_count(jid) == 0


def test_real_progress_is_reported(conn, worker):
    _drain(conn)
    seen = []
    jid = repo.create_job(conn, 1, "test.render", {"seconds": 3, "realtime": True},
                          project_id=_project(conn))
    worker.notify = lambda j: seen.append(_job(conn, j)["progress"])
    _run_next(worker)
    mid_values = [p for p in seen if 0 < p < 99]
    assert len(set(mid_values)) >= 2            # several distinct real progress updates


def test_atomic_claim_single_winner(conn):
    _drain(conn)
    repo.create_job(conn, 1, "test.render", {}, project_id=_project(conn))
    results, barrier = [], threading.Barrier(4)

    def claim():
        c = connect()
        barrier.wait()
        results.append(repo.claim_next(c))
        c.close()

    ts = [threading.Thread(target=claim) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(1 for r in results if r is not None) == 1
    conn.execute("UPDATE jobs SET status='cancelled' WHERE status='validating'")


def _force_processing(conn, jid):
    with transaction(conn):
        conn.execute("UPDATE jobs SET status='processing', started_at=? WHERE id=?", (utcnow(), jid))


def test_recovery_interrupts_and_never_reruns(conn, worker):
    pid = _project(conn)
    queued = repo.create_job(conn, 1, "test.render", {}, project_id=pid)
    running = repo.create_job(conn, 1, "test.render", {}, project_id=pid)
    _force_processing(conn, running)
    worker.recover()
    assert _job(conn, running)["status"] == "interrupted"
    assert _job(conn, queued)["status"] == "queued"
    conn.execute("UPDATE jobs SET status='cancelled' WHERE id=?", (queued,))


def test_recovery_completes_only_with_valid_output(conn, worker, media):
    import shutil
    pid = _project(conn)
    good = repo.create_job(conn, 1, "test.render", {}, project_id=pid)
    bad = repo.create_job(conn, 1, "test.render", {}, project_id=pid)
    gdir = storage.project_subdir(1, pid, "generated")
    good_path = gdir / "crashed_after_rename.mp4"
    shutil.copy(media["video"], good_path)
    bad_path = gdir / "half_written.mp4"
    bad_path.write_bytes(b"\x00" * 2048)
    for jid, p in ((good, good_path), (bad, bad_path)):
        _force_processing(conn, jid)
        repo.set_expected_output(conn, jid, storage.relpath_for(p))
    worker.recover()
    assert _job(conn, good)["status"] == "completed" and _job(conn, good)["output_media_id"]
    assert _job(conn, bad)["status"] == "interrupted"    # a file existing is not enough


def test_retry_rules(conn, worker):
    pid = _project(conn)
    jid = repo.create_job(conn, 1, "test.render", {"seconds": 1}, project_id=pid)
    _force_processing(conn, jid)
    worker.recover()
    new = repo.retry_job(conn, jid, 1)
    n = _job(conn, new)
    assert n["status"] == "queued" and n["attempt"] == 2 and n["retry_of_job_id"] == jid
    with pytest.raises(KeyError):
        repo.retry_job(conn, jid, 2)                      # other owner
    conn.execute("UPDATE jobs SET status='completed' WHERE id=?", (new,))
    with pytest.raises(repo.InvalidTransition):
        repo.retry_job(conn, new, 1)                      # completed jobs are not retried


def test_tmp_sweep_on_recovery(conn, worker):
    orphan = storage.tmp_root() / uuid.uuid4().hex
    orphan.mkdir()
    (orphan / "junk.bin").write_bytes(b"x")
    worker.recover()
    assert not orphan.exists()


def test_single_instance_worker():
    w1, w2 = Worker(), Worker()
    try:
        assert w1.start() is True
        assert w2.start() is False
    finally:
        w1.stop()
        w2.conn.close()
        w1.conn.close()


def test_job_api_owner_scoped(make_user, conn):
    a, b = make_user(), make_user()
    pid = _project(conn, a.id)
    jid = repo.create_job(conn, a.id, "test.render", {}, project_id=pid)
    assert a.get(f"/api/v2/jobs/{jid}", base_url=BASE).status_code == 200
    assert b.get(f"/api/v2/jobs/{jid}", base_url=BASE).status_code == 404
    assert b.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 404
    assert _job(conn, jid)["status"] == "queued"
    assert a.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).get_json()["status"] == "cancelled"
    assert any(j["id"] == jid for j in a.get("/api/v2/jobs", base_url=BASE).get_json()["jobs"])
    assert all(j["id"] != jid for j in b.get("/api/v2/jobs", base_url=BASE).get_json()["jobs"])


def test_studio_job_socket_event_is_owner_only(ws, app, make_user, conn):
    from studio_api import sockets
    a, b = make_user(), make_user()
    sa = ws.socketio.test_client(app, flask_test_client=a.client)
    sb = ws.socketio.test_client(app, flask_test_client=b.client)
    sa.get_received(); sb.get_received()
    jid = repo.create_job(conn, a.id, "test.render", {}, project_id=_project(conn, a.id))
    sockets.emit_job(jid)
    ga = [m for m in sa.get_received() if m["name"] == "studio:job"]
    gb = [m for m in sb.get_received() if m["name"] == "studio:job"]
    assert ga and ga[0]["args"][0]["id"] == jid and not gb
    conn.execute("UPDATE jobs SET status='cancelled' WHERE id=?", (jid,))
    sa.disconnect(); sb.disconnect()
