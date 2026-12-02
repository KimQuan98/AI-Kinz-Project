"""
Per-job FFmpeg process tracking.

Each running job registers its subprocesses under its own job id, so a cancel
kills only that job's processes (unlike the legacy single `_active_proc`).
FFmpeg is run with `-progress pipe:1` so progress is real, not simulated.
"""
from __future__ import annotations

import subprocess
import threading
from typing import Callable, Dict, List, Optional, Set

_lock = threading.Lock()
_procs: Dict[str, Set[subprocess.Popen]] = {}


class JobCancelled(Exception):
    pass


def _register(job_id: str, p: subprocess.Popen) -> None:
    with _lock:
        _procs.setdefault(job_id, set()).add(p)


def _unregister(job_id: str, p: subprocess.Popen) -> None:
    with _lock:
        s = _procs.get(job_id)
        if s:
            s.discard(p)
            if not s:
                _procs.pop(job_id, None)


def operation_key(job_id: str) -> str:
    """processors.operation() key for a Studio job (processes started via processors._run)."""
    return f"studio-job:{job_id}"


def kill_job(job_id: str) -> int:
    """Terminate every process belonging to this job — the ones started here
    and any started through processors._run under this job's operation.
    Returns how many."""
    with _lock:
        procs = list(_procs.get(job_id, ()))
    for p in procs:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
    import processors
    return len(procs) + processors.kill_operation(operation_key(job_id))


def active_count(job_id: str) -> int:
    with _lock:
        return len(_procs.get(job_id, ()))


def run_ffmpeg(job_id: str, ffmpeg: str, args: List[str], *,
               duration_s: Optional[float] = None,
               on_progress: Optional[Callable[[float], None]] = None,
               is_cancelled: Callable[[], bool] = lambda: False,
               log: Optional[Callable[[str], None]] = None,
               timeout_s: int = 3600) -> List[str]:
    """Run FFmpeg for a job with real progress; raises on failure/cancel.
    Returns the last 40 lines of FFmpeg's log (filters such as vfrdet report there).
    `timeout_s` is a real deadline: a timer kills the process when it passes
    (reading FFmpeg's output would otherwise block until it ends)."""
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats", *args]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         shell=False, text=True, encoding="utf-8", errors="replace")
    _register(job_id, p)
    stderr_tail: List[str] = []
    timed_out = threading.Event()

    def _expire():
        if p.poll() is None:
            timed_out.set()
            p.kill()

    watchdog = threading.Timer(max(1, timeout_s), _expire)
    watchdog.daemon = True
    watchdog.start()

    def _drain_stderr():
        for line in p.stderr:
            stderr_tail.append(line.rstrip())
            del stderr_tail[:-40]

    t = threading.Thread(target=_drain_stderr, daemon=True)
    t.start()
    try:
        for line in p.stdout:
            if is_cancelled():
                kill_job(job_id)
                raise JobCancelled()
            key, _, val = line.strip().partition("=")
            if key == "out_time_us" and duration_s and on_progress and val.isdigit():
                on_progress(min(99.0, int(val) / 1e6 / duration_s * 100))
        p.wait(timeout=timeout_s)
        t.join(timeout=2)
        if is_cancelled():
            raise JobCancelled()
        if timed_out.is_set():
            raise TimeoutError(f"FFmpeg was stopped after its {timeout_s} s time limit.")
        if p.returncode != 0:
            if log:
                for l in stderr_tail:
                    log(l)
            raise RuntimeError(f"FFmpeg failed (exit {p.returncode}): "
                               + (stderr_tail[-1] if stderr_tail else "no output"))
        return list(stderr_tail)
    finally:
        watchdog.cancel()
        if p.poll() is None:
            p.kill()
        _unregister(job_id, p)
