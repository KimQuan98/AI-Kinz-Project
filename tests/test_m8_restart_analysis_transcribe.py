"""
M8 S8, plan §7.3 "restart during prepare, analysis or transcription" (PHASE3_M8_PLAN.md; checklist row M8).
Prepare is covered by tests/e2e/phase3_m8_recovery.py (R6); this file covers video.analyze and
video.transcribe (independent review of S8 at 0a71273).

How the restart is simulated: the job runs in a real child process (tests/s8_job_child.py: the real
Worker.run_one, the real FFmpeg, for transcription the real asr_worker.py child with only the speech engine
replaced, as in tests/test_transcribe_job.py). When the job is active and has partial output in its temporary
folder, the test kills that process with TerminateProcess, so no `finally` and no shutdown code runs. The
in-process stand-in other tests use (raising a BaseException out of the handler) is not enough here: the
runner's `finally` removes the job's temporary folder and run_child's `finally` kills its child, which a dead
process never does. The restart is then Worker().recover(), the code the server runs at start-up before its
worker starts (runner.Worker.start).

Each case checks, against the existing rules (jobs/repository.recover_after_restart: a data-only job has no
expected output, so an active one becomes `interrupted`, never re-run automatically):
  * the job is left active by the dead process, with partial output in its temporary folder and nothing stored;
  * after the restart it is `interrupted` with the restart reason, nothing is stored (no video_analyses or
    transcripts row), its temporary folder is gone, and no process it started is still running;
  * the owner sees the interruption through the API;
  * Retry (POST /api/v2/jobs/<id>/retry; both types are retry_safe and not retried in place) makes attempt 2 as
    a new job; asking again for the same analysis or transcription returns that retry, not the dead job; the
    retry completes and stores exactly one result; the interrupted job stays interrupted.
"""
from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import pytest

from conftest import BASE, file_tuple
from processors import FFMPEG
from studio_api import storage
from studio_api.db import connect
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import Worker
from studio_api.video import analyze, transcribe as tr
from test_transcribe_job import BODY, fake  # noqa: F401  (`fake`: the fake speech engine fixture)

CHILD = Path(__file__).with_name("s8_job_child.py")
INTERRUPTED = "Interrupted by an application restart"


# ── processes (no psutil: the Toolhelp snapshot gives each process's parent) ──

class _PE(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_char * 260)]


def _processes() -> list:
    """[(pid, parent pid, exe)] of every process."""
    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k.CreateToolhelp32Snapshot(0x2, 0)                       # TH32CS_SNAPPROCESS
    out = []
    try:
        e = _PE()
        e.dwSize = ctypes.sizeof(_PE)
        ok = k.Process32First(snap, ctypes.byref(e))
        while ok:
            out.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile.decode(errors="replace")))
            ok = k.Process32Next(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return out


def _created(pid: int):
    """Creation time of a running process (FILETIME as an int), None when it cannot be opened."""
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)                           # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        t = [wintypes.FILETIME() for _ in range(4)]
        if not k.GetProcessTimes(h, *(ctypes.byref(x) for x in t)):
            return None
        return (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
    finally:
        k.CloseHandle(h)


def descendants_of(pid: int) -> list:
    """[(pid, exe)] of every process started by `pid`, its children's children included. Windows keeps a
    process's parent pid after that parent has ended and its pid has been reused, so a process counts as a
    child only when it was created after its parent (an unrelated program whose old parent pid matches is
    not one)."""
    procs, out, todo = _processes(), [], [(pid, _created(pid))]
    while todo:
        parent, born = todo.pop()
        for p, pp, exe in procs:
            if pp == parent and p != pid and (p, exe) not in out:
                c = _created(p)
                if born is None or c is None or c < born:
                    continue
                out.append((p, exe))
                todo.append((p, c))
    return out


def terminate(pid: int) -> None:
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x0001 | 0x00100000, False, pid)              # PROCESS_TERMINATE | SYNCHRONIZE
    assert h, f"cannot open process {pid}"
    try:
        assert k.TerminateProcess(h, 1)
        k.WaitForSingleObject(h, 10_000)
    finally:
        k.CloseHandle(h)


def alive(pid: int) -> bool:
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)                           # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = wintypes.DWORD()
    k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return code.value == 259                                        # STILL_ACTIVE


# ── helpers ───────────────────────────────────────────────────────────────

def project(u):
    return u.post("/api/v2/projects", base_url=BASE, json={"name": "S8 restart", "kind": "video"}).get_json()["project"]["id"]


def upload(u, pid, path):
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()["media"]["id"]


def row(jid):
    c = connect()
    try:
        return c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    finally:
        c.close()


def count(sql, *args):
    c = connect()
    try:
        return c.execute(sql, args).fetchone()[0]
    finally:
        c.close()


def tmp_files(jid) -> dict:
    d = storage.tmp_root() / jid
    return {p.name: p.stat().st_size for p in d.iterdir()} if d.exists() else {}


_STARTED: list = []          # every process a killed worker had started: stopped at teardown if still running


@pytest.fixture(autouse=True)
def _reap():
    yield
    while _STARTED:
        pid, exe = _STARTED.pop()
        if alive(pid) and exe.lower() in ("python.exe", "ffmpeg.exe"):
            terminate(pid)


def run_and_kill(jid, job_type, ready, extra=None, timeout=120):
    """Run the job in a child process; when ready(row, tmp_files) is true, kill that process with
    TerminateProcess. Returns what the dead process left: the processes it had started (children and their
    children), the job row, its tmp files."""
    p = subprocess.Popen([sys.executable, str(CHILD), json.dumps({"job_id": jid, "type": job_type, **(extra or {})})],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    t0 = time.monotonic()
    try:
        first = p.stdout.readline().split()
        assert first[:1] == ["claimed"], f"the child did not claim the job: {first} {p.stdout.read()[-2000:]}"
        worker_pid = int(first[1])                                  # the interpreter running Worker.run_one
        while True:
            r, files = row(jid), tmp_files(jid)
            if r["status"] == "processing" and ready(r, files):
                break
            assert p.poll() is None, f"the job ended before it could be interrupted: {r['status']} " \
                                     f"{r['error_summary']} {p.stdout.read()[-2000:]}"
            assert time.monotonic() - t0 < timeout, f"never reached the interruption point: {dict(r)} {files}"
            time.sleep(0.05)
        kids = descendants_of(worker_pid)
        _STARTED.extend(kids)
        terminate(worker_pid)                                       # no `finally`, no shutdown code runs
        p.wait(10)                                                  # the venv launcher ends with it
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(10)
        p.stdout.close()
    return {"children": kids, "row": row(jid), "tmp": tmp_files(jid)}


def restart():
    """What the server does at start-up before its worker starts (runner.Worker.start → recover)."""
    w = Worker()
    try:
        return w.recover()
    finally:
        w.conn.close()


def drain(types):
    w = Worker()
    try:
        while (r := repo.claim_next(w.conn, include_types=types)) is not None:
            w.run_one(r)
    finally:
        w.conn.close()


def record_kill(record_property, left, summary=None):
    """What the dead worker left and what the restart did, for the results JSON (junit properties)."""
    r = left["row"]
    record_property("killed_at", {"status": r["status"], "step": r["current_step"],
                                  "progress": round(r["progress"] or 0, 1)})
    record_property("tmp_files_left_by_the_dead_worker", left["tmp"])
    record_property("processes_started_by_the_dead_worker", [exe for _, exe in left["children"]])
    if summary is not None:
        record_property("recover_summary", {k: v for k, v in summary.items() if k != "changed"})
        record_property("still_running_after_restart", [exe for pid, exe in left["children"] if alive(pid)])


def check_interrupted(jid, left, summary):
    """The rules after a restart, shared by both job types."""
    j = row(jid)
    assert jid in summary["changed"], summary
    assert j["status"] == "interrupted" and j["error_summary"] == INTERRUPTED, dict(j)
    assert j["output_media_id"] is None and j["result_json"] is None
    c = connect()
    try:
        events = [e["message"] for e in c.execute("SELECT message FROM job_events WHERE job_id=?", (jid,))]
    finally:
        c.close()
    assert "Interrupted by restart; not retried automatically" in events
    assert not (storage.tmp_root() / jid).exists(), f"temporary output left after the restart: {tmp_files(jid)}"
    still = [(pid, exe) for pid, exe in left["children"] if alive(pid)]
    assert not still, f"processes started by the interrupted job are still running: {still}"


# ── video.analyze ──────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def av_clip(tmp_path_factory):
    out = tmp_path_factory.mktemp("s8restart") / "long.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=120", "-f", "lavfi",
                    "-i", "sine=f=300:d=120", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


ANALYSIS_POINTS = {
    # picture pass running, its log already in the job's temporary folder
    "picture": lambda r, f: r["current_step"] == "Analysing the picture" and r["progress"] >= 5
                            and f.get("picture.log", 0) > 0,
    # sound pass running, part of its 16 kHz PCM already written to the temporary folder
    "sound": lambda r, f: r["current_step"] == "Analysing the sound" and f.get("audio16k.raw", 0) > 0,
}


@pytest.mark.parametrize("point", list(ANALYSIS_POINTS))
def test_restart_during_analysis(make_user, av_clip, point, record_property):
    u = make_user()
    mid = upload(u, project(u), av_clip)
    r = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE)
    assert r.status_code == 202
    jid = r.get_json()["job_id"]

    left = run_and_kill(jid, analyze.TYPE, ANALYSIS_POINTS[point])
    assert left["row"]["status"] == "processing"                    # as the dead process left it
    assert left["tmp"], "no partial output to clean up: the interruption point was missed"
    assert count("SELECT COUNT(*) FROM video_analyses WHERE media_id=?", mid) == 0

    summary = restart()
    record_kill(record_property, left, summary)
    check_interrupted(jid, left, summary)
    assert count("SELECT COUNT(*) FROM video_analyses WHERE media_id=?", mid) == 0
    seen = u.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).get_json()
    assert seen["analysis"] is None and seen["job"]["id"] == jid and seen["job"]["status"] == "interrupted"
    assert seen["job"]["error"] == INTERRUPTED

    # Retry: attempt 2 as a new job; asking again attaches to it, not to the dead job
    r = u.post(f"/api/v2/jobs/{jid}/retry", base_url=BASE)
    assert r.status_code == 201, r.get_data(as_text=True)
    new = r.get_json()["job_id"]
    assert new != jid and r.get_json()["job"]["attempt"] == 2 and r.get_json()["job"]["retry_of_job_id"] == jid
    again = u.post(f"/api/v2/media/{mid}/video-analyze", base_url=BASE)
    assert again.status_code == 202 and again.get_json()["job_id"] == new
    drain([analyze.TYPE])
    assert row(new)["status"] == "completed", row(new)["error_summary"]
    assert row(jid)["status"] == "interrupted"
    assert count("SELECT COUNT(*) FROM video_analyses WHERE media_id=?", mid) == 1
    record_property("retry", {"job_attempt": row(new)["attempt"], "status": row(new)["status"],
                              "video_analyses_rows": 1})
    done = u.get(f"/api/v2/media/{mid}/video-analysis", base_url=BASE).get_json()
    assert done["analysis"]["media_id"] == mid and done["job"]["id"] == new
    assert not (storage.tmp_root() / new).exists()


# ── video.transcribe (fake speech engine; no ASR package or model) ─────────

@pytest.fixture(scope="module")
def speech_wav(tmp_path_factory):
    out = tmp_path_factory.mktemp("s8restart_asr") / "speechlike.wav"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=330:d=60", "-ar", "48000", "-ac", "2",
                    str(out)], check=True)
    return out


TRANSCRIPTION_POINTS = {
    # the engine is printing segments (0.4 s apart): progress is past decoding's 10 %
    "segments": ("slow", lambda r: r["progress"] > tr.DECODE_SPAN[1]),
    # the engine is busy and prints nothing for a while (a long block on a slow machine)
    "busy": ("hang", lambda r: True),
}


@pytest.mark.parametrize("point", list(TRANSCRIPTION_POINTS))
def test_restart_during_transcription(make_user, speech_wav, fake, point, record_property):  # noqa: F811
    mode, engine_ready = TRANSCRIPTION_POINTS[point]
    fake(mode)
    model_dir = str(fake.dir.parent / "model")
    u = make_user()
    mid = upload(u, project(u), speech_wav)
    r = u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=BODY)
    assert r.status_code == 202, r.get_data(as_text=True)
    jid = r.get_json()["job_id"]
    pcm_bytes = 60 * tr.SR * 2

    # the child engine is running (its pid file is written), the whole decoded PCM is in the job's
    # temporary folder, and the engine is at the chosen point
    left = run_and_kill(jid, tr.TYPE, lambda r, f: fake.pidfile.exists() and r["current_step"] == "Transcribing"
                        and f.get("audio16k.pcm") == pcm_bytes and engine_ready(r),
                        extra={"fake_asr_model_dir": model_dir})
    asr_pid = int(fake.pidfile.read_text())
    assert left["row"]["status"] == "processing"
    assert left["tmp"].get("audio16k.pcm") == pcm_bytes
    assert asr_pid in [pid for pid, _ in left["children"]]          # the engine process was running
    assert count("SELECT COUNT(*) FROM transcripts WHERE media_id=?", mid) == 0

    summary = restart()
    record_kill(record_property, left, summary)
    check_interrupted(jid, left, summary)
    assert not alive(asr_pid)
    assert count("SELECT COUNT(*) FROM transcripts WHERE media_id=?", mid) == 0
    seen = u.get(f"/api/v2/jobs/{jid}", base_url=BASE).get_json()["job"]
    assert seen["status"] == "interrupted" and seen["error_summary"] == INTERRUPTED

    # Retry: attempt 2 as a new job; the same request attaches to it, not to the dead job
    fake("ok")
    fake.pidfile.unlink(missing_ok=True)
    r = u.post(f"/api/v2/jobs/{jid}/retry", base_url=BASE)
    assert r.status_code == 201, r.get_data(as_text=True)
    new = r.get_json()["job_id"]
    assert new != jid and r.get_json()["job"]["attempt"] == 2 and r.get_json()["job"]["retry_of_job_id"] == jid
    again = u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=BODY)
    assert again.status_code == 202 and again.get_json()["job_id"] == new
    drain([tr.TYPE])
    assert row(new)["status"] == "completed", row(new)["error_summary"]
    assert row(jid)["status"] == "interrupted"
    assert count("SELECT COUNT(*) FROM transcripts WHERE media_id=?", mid) == 1
    record_property("retry", {"job_attempt": row(new)["attempt"], "status": row(new)["status"],
                              "transcripts_rows": 1})
    stored = u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=BODY)
    assert stored.status_code == 200 and stored.get_json()["cached"] is True
    assert not (storage.tmp_root() / new).exists()
