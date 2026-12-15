"""M8 S6 review: the plain failure text of S6-F15 is limited to the case K10 needs.

The shared job runner records a failed job's error as it was raised (str(exc)), for every job type, as before
S6. Only a job type that opts in (the video render) gets the cause and the next step in place of an
operating-system error, and only when the error happens while the finished output is moved into the project's
folder. The job's log keeps the operating-system error with its path and code in every case.
"""
import errno
import os
import re
import uuid

import pytest

from studio_api import storage
from studio_api.db import connect, transaction, utcnow
from studio_api.jobs import repository as repo
from studio_api.jobs import runner
from studio_api.jobs.runner import JOB_TYPES, JobType, Worker, register_job_type

RAW = re.compile(r"\[WinError|\[Errno|[A-Za-z]:\\|PermissionError|OSError")
SRC = r"C:\data\media\1\p\clip.mp4"


def _read_fails(ctx):
    raise PermissionError(errno.EACCES, "Access is denied", SRC)


def _missing(ctx):
    raise FileNotFoundError(errno.ENOENT, "No such file or directory", SRC)


def _output(ctx):
    out = ctx.tmp_dir / "output.mp4"
    ctx.ffmpeg(["-f", "lavfi", "-i", "testsrc=size=160x120:rate=25:duration=1", "-c:v", "libx264",
                "-pix_fmt", "yuv420p", str(out)], duration_s=1, step="Rendering")
    return out


TYPES = ("test.read_fails", "test.missing", "test.output_plain", "test.output_raw")


@pytest.fixture(autouse=True, scope="module")
def _types():
    register_job_type(JobType("test.read_fails", _read_fails, "video"))
    register_job_type(JobType("test.missing", _missing, "video"))
    register_job_type(JobType("test.output_raw", _output, "video"))
    yield
    for k in TYPES:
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


def _project(conn):
    pid, now = uuid.uuid4().hex, utcnow()
    with transaction(conn):
        conn.execute("INSERT INTO projects(id, owner_user_id, name, kind, created_at, updated_at)"
                     " VALUES (?,?,?,?,?,?)", (pid, 1, "scope", "video", now, now))
    return pid


def _run(conn, worker, jtype):
    conn.execute("UPDATE jobs SET status='cancelled' WHERE status='queued'")
    jid = repo.create_job(conn, 1, jtype, {}, project_id=_project(conn))
    row = repo.claim_next(worker.conn)
    assert row is not None and row["id"] == jid
    worker.run_one(row)
    return conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()


@pytest.fixture
def output_move_denied(monkeypatch):
    """The move of the finished output into the project's folder is refused, as with a read-only exports folder."""
    real = os.replace

    def replace(src, dst, *a, **k):
        if str(src).endswith("output.mp4") and "media" in str(dst):
            raise PermissionError(errno.EACCES, "Access is denied", str(src), None, str(dst))
        return real(src, dst, *a, **k)
    monkeypatch.setattr(runner.os, "replace", replace)


def test_other_job_types_keep_the_os_error_as_raised(conn, worker):
    """The shared runner does not rewrite an operating-system error (read or write) of a job type that did not opt in."""
    for jtype, exc in (("test.read_fails", PermissionError(errno.EACCES, "Access is denied", SRC)),
                       ("test.missing", FileNotFoundError(errno.ENOENT, "No such file or directory", SRC))):
        j = _run(conn, worker, jtype)
        assert j["status"] == "failed"
        assert j["error_summary"] == str(exc)


def test_output_write_is_plain_only_for_a_type_that_opts_in(conn, worker, output_move_denied):
    register_job_type(JobType("test.output_plain", _output, "video", plain_output_write_error=True))
    j = _run(conn, worker, "test.output_plain")
    assert j["status"] == "failed"
    t = j["error_summary"]
    assert "denied" in t and "retry" in t and not RAW.search(t)
    log = storage.job_log_path(j["id"]).read_text(encoding="utf-8")
    assert "Access is denied" in log and "output.mp4" in log         # the full error stays in the job's log

    j = _run(conn, worker, "test.output_raw")
    assert j["status"] == "failed"
    assert "Access is denied" in j["error_summary"] and "output.mp4" in j["error_summary"]


def test_the_video_render_opts_in_and_no_other_job_type_does():
    import importlib
    from studio_api.video import render_job
    assert render_job.JOB.plain_output_write_error is True
    jobs = [getattr(importlib.import_module(f"studio_api.video.{m}"), "JOB") for m in
            ("analyze", "extract_audio", "plan_job", "prepare", "preview_job", "stabilize", "transcribe")]
    jobs += [jt for n, jt in JOB_TYPES.items() if n not in TYPES and n != render_job.TYPE]
    assert jobs and not [jt.name for jt in jobs if jt.plain_output_write_error]
