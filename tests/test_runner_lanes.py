"""Phase 3 / M1 (amendment A4): the one job runner now has two lanes, CPU
budgets, time limits, fair claiming between users, data-only jobs and
derivative outputs — all on the same jobs table and state machine."""
import json
import threading
import time
import uuid

import pytest

from processors import FFMPEG
from studio_api import config, storage
from studio_api.db import connect, transaction, utcnow
from studio_api.jobs import procs, repository as repo
from studio_api.jobs.runner import JOB_TYPES, JobType, Worker, light_types, register_job_type


def _render(ctx):
    secs = float(ctx.config.get("seconds", 1))
    out = ctx.tmp_dir / "r.mp4"
    args = (["-re"] if ctx.config.get("realtime") else []) + [
        "-f", "lavfi", "-i", f"testsrc=size=160x120:rate=25:duration={secs}",
        *ctx.thread_args(), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)]
    ctx.ffmpeg(args, duration_s=secs, step="Rendering")
    return out


def _data(ctx):
    return {"answer": 42, "lane": ctx.lane, "threads": ctx.threads}


def _data_commit(conn, row, result):
    if result.get("explode"):
        raise RuntimeError("store failed")
    conn.execute("INSERT INTO user_settings(owner_user_id, key, value_json, updated_at) VALUES (?,?,?,?)",
                 (row["owner_user_id"], "lanes_test_" + row["id"][:8], json.dumps(result), utcnow()))
    return {"stored": True}


def _data_explode(ctx):
    return {"explode": True}


def _derivs(ctx):
    from PIL import Image
    d = ctx.tmp_dir
    import subprocess
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=1",
                    "-pix_fmt", "yuv420p", str(d / "p.mp4")], check=True)
    Image.new("RGB", (40, 30), (1, 2, 3)).save(d / "f.jpg")
    (d / "w.json").write_text(json.dumps({"peaks": [0.1, 0.5]}), encoding="utf-8")
    if ctx.config.get("bad"):
        (d / "p.mp4").write_bytes(b"not a video" * 50)
    return {"proxy": (d / "p.mp4", {"height": 48}), "filmstrip": d / "f.jpg", "waveform": d / "w.json"}


@pytest.fixture(autouse=True, scope="module")
def _types():
    regs = [JobType("lt.heavy", _render, "video"),
            JobType("lt.light_data", _data, None, lane="light", on_commit=_data_commit),
            JobType("lt.light_explode", _data_explode, None, lane="light", on_commit=_data_commit),
            JobType("lt.derivs", _derivs, None, lane="light", derivatives=True),
            JobType("lt.slow", _render, "video", max_runtime_s=lambda ctx: 2)]
    for jt in regs:
        register_job_type(jt)
    yield
    for jt in regs:
        JOB_TYPES.pop(jt.name, None)


@pytest.fixture
def conn():
    c = connect()
    c.execute("UPDATE jobs SET status='cancelled' WHERE status='queued'")      # isolate from other tests
    yield c
    c.execute("UPDATE jobs SET status='cancelled' WHERE status='queued'")
    c.close()


def _project(conn, owner=1):
    pid, now = uuid.uuid4().hex, utcnow()
    with transaction(conn):
        conn.execute("INSERT INTO projects(id, owner_user_id, name, kind, created_at, updated_at)"
                     " VALUES (?,?,?,?,?,?)", (pid, owner, "lanes", "video", now, now))
    return pid


def _media_row(conn, owner, pid, src):
    import shutil
    from studio_api.jobs.runner import insert_media_row
    dst = storage.unique_path(storage.project_subdir(owner, pid, "originals"), "src", src.suffix)
    shutil.copy(src, dst)
    with transaction(conn):
        return insert_media_row(conn, owner, pid, "original", dst)


def _job(conn, jid):
    return conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()


def _wait(pred, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.1)
    return False


# ── lanes ──────────────────────────────────────────────────────────────────

def test_lane_assignment_and_budgets():
    assert JOB_TYPES["image.edit"].lane == "heavy" and JOB_TYPES["image.export"].lane == "heavy"
    assert "lt.light_data" in light_types() and "lt.heavy" not in light_types()
    assert config.LANE_THREADS["heavy"] + config.LANE_THREADS["light"] <= max(2, config.CPU_THREADS)
    with pytest.raises(ValueError):
        register_job_type(JobType("lt.bad", _data, None, lane="turbo"))


def test_lanes_only_claim_their_own_types(conn):
    pid = _project(conn)
    heavy = repo.create_job(conn, 1, "lt.heavy", {}, project_id=pid)
    light = repo.create_job(conn, 1, "lt.light_data", {}, project_id=pid)
    unknown = repo.create_job(conn, 1, "lt.not_registered", {}, project_id=pid)
    w = Worker()
    try:
        assert w.claim("light")["id"] == light
        assert w.claim("light") is None                       # heavy/unknown are not light work
        got = {w.claim("heavy")["id"], w.claim("heavy")["id"]}
        assert got == {heavy, unknown}                        # unregistered types fail in the heavy lane
    finally:
        w.conn.close()


def test_a_long_heavy_job_does_not_block_light_jobs(conn):
    pid = _project(conn)
    heavy = repo.create_job(conn, 1, "lt.heavy", {"seconds": 8, "realtime": True}, project_id=pid)
    w = Worker()
    assert w.start()
    try:
        assert _wait(lambda: _job(conn, heavy)["status"] == "processing" and procs.active_count(heavy) == 1)
        light = repo.create_job(conn, 1, "lt.light_data", {}, project_id=pid)
        w.wake()
        assert _wait(lambda: _job(conn, light)["status"] == "completed", 10)
        assert _job(conn, heavy)["status"] == "processing"       # still rendering meanwhile
        res = json.loads(_job(conn, light)["result_json"])
        assert res == {"stored": True}
        repo.request_cancel(conn, heavy, 1)
        assert _wait(lambda: _job(conn, heavy)["status"] == "cancelled", 15)
    finally:
        w.stop()
        w.conn.close()


# ── fairness and limits ────────────────────────────────────────────────────

def test_claiming_is_fair_between_users(conn):
    # owners no other test creates: fairness looks at each owner's job history
    pa, pb = _project(conn, 9011), _project(conn, 9012)
    a1, a2, a3 = (repo.create_job(conn, 9011, "lt.heavy", {}, project_id=pa) for _ in range(3))
    b1 = repo.create_job(conn, 9012, "lt.heavy", {}, project_id=pb)
    order = []
    for _ in range(4):
        row = repo.claim_next(conn, include_types=["lt.heavy"])
        order.append(row["id"])
        time.sleep(0.002)                                         # distinct started_at values
    assert order == [a1, b1, a2, a3]                              # B is not stuck behind all of A
    conn.execute("UPDATE jobs SET status='cancelled' WHERE status='validating' AND type='lt.heavy'")


def test_job_time_limit_kills_and_fails(conn):
    pid = _project(conn)
    jid = repo.create_job(conn, 1, "lt.slow", {"seconds": 30, "realtime": True}, project_id=pid)
    w = Worker()
    try:
        started = time.time()
        w.run_one(w.claim("heavy"))
        assert time.time() - started < 15
    finally:
        w.conn.close()
    j = _job(conn, jid)
    assert j["status"] == "failed" and "time limit" in j["error_summary"]
    assert procs.active_count(jid) == 0


def test_run_ffmpeg_deadline_is_real():
    jid = uuid.uuid4().hex
    started = time.time()
    with pytest.raises(TimeoutError):
        procs.run_ffmpeg(jid, FFMPEG, ["-re", "-f", "lavfi", "-i", "testsrc=duration=30", "-f", "null", "-"],
                         timeout_s=2)
    assert time.time() - started < 10 and procs.active_count(jid) == 0


def test_thread_budget_reaches_the_job():
    row = {"id": uuid.uuid4().hex, "owner_user_id": 1, "project_id": None, "config_json": "{}",
           "type": "lt.light_data"}
    from studio_api.jobs.runner import JobContext

    class W:
        conn = None
    ctx = JobContext(W(), row)
    assert ctx.lane == "light" and ctx.threads == config.LIGHT_THREADS
    assert ctx.thread_args() == ["-threads", str(config.LIGHT_THREADS), "-filter_threads", str(config.LIGHT_THREADS)]
    storage.remove_job_tmp(row["id"])


# ── data-only jobs ─────────────────────────────────────────────────────────

def test_data_job_result_and_completion_are_atomic(conn):
    pid = _project(conn)
    ok = repo.create_job(conn, 1, "lt.light_data", {}, project_id=pid)
    bad = repo.create_job(conn, 1, "lt.light_explode", {}, project_id=pid)
    w = Worker()
    try:
        w.run_one(w.claim("light"))
        w.run_one(w.claim("light"))
    finally:
        w.conn.close()
    assert _job(conn, ok)["status"] == "completed" and _job(conn, ok)["output_media_id"] is None
    stored = conn.execute("SELECT value_json FROM user_settings WHERE key=?", ("lanes_test_" + ok[:8],)).fetchone()
    assert json.loads(stored[0]) == {"answer": 42, "lane": "light", "threads": config.LIGHT_THREADS}
    assert _job(conn, bad)["status"] == "failed" and "store failed" in _job(conn, bad)["error_summary"]
    assert conn.execute("SELECT COUNT(*) FROM user_settings WHERE key=?", ("lanes_test_" + bad[:8],)).fetchone()[0] == 0


# ── derivative outputs ─────────────────────────────────────────────────────

def test_derivatives_are_validated_moved_recorded_and_replaced(conn, media):
    pid = _project(conn)
    mid = _media_row(conn, 1, pid, media["video"])
    w = Worker()
    try:
        first = repo.create_job(conn, 1, "lt.derivs", {}, [mid], pid)
        w.run_one(w.claim("light"))
        rows1 = {r["kind"]: r for r in conn.execute("SELECT * FROM media_derivatives WHERE media_id=?", (mid,))}
        assert set(rows1) == {"proxy", "filmstrip", "waveform"}
        assert json.loads(rows1["proxy"]["params_json"]) == {"height": 48}
        paths1 = {k: storage.resolve_media(r["storage_relpath"], 1, pid) for k, r in rows1.items()}
        assert all(p.is_file() and p.parent.name == "derived" for p in paths1.values())
        assert _job(conn, first)["status"] == "completed"
        # Not user media: the project's media list is unchanged.
        assert conn.execute("SELECT COUNT(*) FROM media_assets WHERE project_id=?", (pid,)).fetchone()[0] == 1
        # Running again replaces the rows and removes the old files after the commit.
        repo.create_job(conn, 1, "lt.derivs", {}, [mid], pid)
        w.run_one(w.claim("light"))
        rows2 = {r["kind"]: r for r in conn.execute("SELECT * FROM media_derivatives WHERE media_id=?", (mid,))}
        assert len(rows2) == 3 and all(rows2[k]["id"] != rows1[k]["id"] for k in rows2)
        assert not any(p.exists() for p in paths1.values())
        # An invalid file fails the job: no rows change, nothing is left in derived/.
        before = sorted(p.name for p in (paths1["proxy"].parent).iterdir())
        bad = repo.create_job(conn, 1, "lt.derivs", {"bad": True}, [mid], pid)
        w.run_one(w.claim("light"))
        assert _job(conn, bad)["status"] == "failed" and "proxy" in _job(conn, bad)["error_summary"]
        rows3 = {r["kind"]: r["id"] for r in conn.execute("SELECT * FROM media_derivatives WHERE media_id=?", (mid,))}
        assert rows3 == {k: r["id"] for k, r in rows2.items()}
        assert sorted(p.name for p in (paths1["proxy"].parent).iterdir()) == before
    finally:
        w.conn.close()
