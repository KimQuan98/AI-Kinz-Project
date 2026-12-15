"""
Per-job process tracking: FFmpeg and, since M6 S4, any child process.

Each running job registers its subprocesses under its own job id, so a cancel
kills only that job's processes (unlike the legacy single `_active_proc`).
FFmpeg is run with `-progress pipe:1` so progress is real, not simulated.
run_child() starts any other child process the same way (the transcription
worker, PHASE3_M6_PLAN.md §2.5): registered under the job, killed by cancel,
by its time limit and at shutdown, with its stderr tail kept for the job log
and its peak memory measured (GetProcessMemoryInfo on Windows).
"""
from __future__ import annotations

import subprocess
import threading
from typing import Callable, Dict, List, Optional, Set

_lock = threading.Lock()
_procs: Dict[str, Set[subprocess.Popen]] = {}


class JobCancelled(Exception):
    pass


# ── the server's death ends its jobs' processes (M8 S8-F3) ─────────────────
# On Windows every process registered here is put in one Job Object that only
# this server process holds open (the handle is not inheritable), created with
# KILL_ON_JOB_CLOSE. When the server process ends for any reason (a crash,
# TerminateProcess, a closed console), Windows closes that handle and ends
# those processes, so none keeps running for a job that restart recovery
# marks interrupted, or keeps files of its temporary folder open past the
# start-up sweep (storage.sweep_tmp). Processes they start themselves are in
# the Job Object too. A failure here never fails the job; it is only logged.
_kill_job_handle = None
_kill_job_failed = False


def _kill_on_close_job():
    global _kill_job_handle, _kill_job_failed
    import sys
    if sys.platform != "win32" or _kill_job_failed:
        return None
    with _lock:
        if _kill_job_handle is None:
            import ctypes
            from ctypes import wintypes

            class BASIC(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                            ("SchedulingClass", wintypes.DWORD)]

            class EXTENDED(ctypes.Structure):
                _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", ctypes.c_uint64 * 6),
                            ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.CreateJobObjectW.restype = wintypes.HANDLE
            k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            h = k.CreateJobObjectW(None, None)
            info = EXTENDED()
            info.BasicLimitInformation.LimitFlags = 0x2000                 # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not h or not k.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info)):
                import logging                                           # 9 = JobObjectExtendedLimitInformation
                logging.getLogger(__name__).warning("job processes will not end with the server (error %s)",
                                                    ctypes.get_last_error())
                if h:
                    k.CloseHandle(h)
                _kill_job_failed = True
                return None
            _kill_job_handle = h
    return _kill_job_handle


def _contain(p: subprocess.Popen) -> None:
    h = _kill_on_close_job()
    handle = getattr(p, "_handle", None)
    if not h or not handle:
        return
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    if not k.AssignProcessToJobObject(h, wintypes.HANDLE(int(handle))) and p.poll() is None:
        import logging
        logging.getLogger(__name__).warning("process %s will not end with the server (error %s)",
                                            p.pid, ctypes.get_last_error())


def _register(job_id: str, p: subprocess.Popen) -> None:
    _contain(p)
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


def _drain_stderr(p: subprocess.Popen, tail: List[str], path: Optional[str]) -> None:
    fh = open(path, "w", encoding="utf-8") if path else None
    try:
        for line in p.stderr:
            if fh:
                fh.write(line)
            tail.append(line.rstrip())
            del tail[:-40]
    finally:
        if fh:
            fh.close()


def run_ffmpeg(job_id: str, ffmpeg: str, args: List[str], *,
               duration_s: Optional[float] = None,
               on_progress: Optional[Callable[[float], None]] = None,
               is_cancelled: Callable[[], bool] = lambda: False,
               log: Optional[Callable[[str], None]] = None,
               timeout_s: int = 3600,
               stderr_file: Optional[str] = None,
               cwd: Optional[str] = None) -> List[str]:
    """Run FFmpeg for a job with real progress; raises on failure/cancel.
    `cwd`: the working folder (the M7 audio graph names its command scripts relatively).
    Returns the last 40 lines of FFmpeg's log (filters such as vfrdet report there).
    `stderr_file`: also write FFmpeg's whole log there (analysis filters report
    one line per event, far more than 40).
    `timeout_s` is a real deadline: a timer kills the process when it passes
    (reading FFmpeg's output would otherwise block until it ends)."""
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats", *args]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd,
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

    t = threading.Thread(target=_drain_stderr, args=(p, stderr_tail, stderr_file), daemon=True)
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


def run_ffmpeg_stream(job_id: str, ffmpeg: str, args: List[str], *,
                      chunk_bytes: int,
                      on_chunk: Callable[[bytes], None],
                      total_bytes: Optional[int] = None,
                      on_progress: Optional[Callable[[float], None]] = None,
                      is_cancelled: Callable[[], bool] = lambda: False,
                      log: Optional[Callable[[str], None]] = None,
                      timeout_s: int = 3600,
                      stderr_file: Optional[str] = None) -> List[str]:
    """Run FFmpeg for a job with raw output on stdout (`args` must end with an
    output to `pipe:1`), handing it to `on_chunk` in pieces of `chunk_bytes`
    (the last piece may be shorter). Used by analysis, so long files need no
    huge temporary files. The process is registered under the job like
    run_ffmpeg's, so only its own job's cancel kills it; progress is the share
    of `total_bytes` read; the deadline, failure and cancel rules are the same.
    Returns the last 40 lines of FFmpeg's log."""
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-nostats", *args]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False)
    _register(job_id, p)
    tail: List[str] = []
    timed_out = threading.Event()

    def _expire():
        if p.poll() is None:
            timed_out.set()
            p.kill()

    watchdog = threading.Timer(max(1, timeout_s), _expire)
    watchdog.daemon = True
    watchdog.start()

    def _drain():
        fh = open(stderr_file, "w", encoding="utf-8") if stderr_file else None
        try:
            for raw in p.stderr:
                line = raw.decode("utf-8", "replace")
                if fh:
                    fh.write(line)
                tail.append(line.rstrip())
                del tail[:-40]
        finally:
            if fh:
                fh.close()

    t = threading.Thread(target=_drain, daemon=True)
    t.start()
    read = 0
    last_pct = -1.0
    try:
        buf = b""
        while True:
            if is_cancelled():
                kill_job(job_id)
                raise JobCancelled()
            data = p.stdout.read(chunk_bytes - len(buf))
            if not data:
                break
            buf += data
            read += len(data)
            if len(buf) >= chunk_bytes:
                on_chunk(buf)
                buf = b""
            if total_bytes and on_progress:
                pct = min(99.0, read / total_bytes * 100)
                if pct - last_pct >= 1:
                    last_pct = pct
                    on_progress(pct)
        if buf:
            on_chunk(buf)
        p.wait(timeout=timeout_s)
        t.join(timeout=2)
        if is_cancelled():
            raise JobCancelled()
        if timed_out.is_set():
            raise TimeoutError(f"FFmpeg was stopped after its {timeout_s} s time limit.")
        if p.returncode != 0:
            if log:
                for l in tail:
                    log(l)
            raise RuntimeError(f"FFmpeg failed (exit {p.returncode}): " + (tail[-1] if tail else "no output"))
        return list(tail)
    finally:
        watchdog.cancel()
        if p.poll() is None:
            p.kill()
        _unregister(job_id, p)


# ── any child process (M6 S4) ───────────────────────────────────────────────

def peak_memory_mb(p: subprocess.Popen) -> Optional[float]:
    """Peak working set of a child process (Windows: GetProcessMemoryInfo
    through ctypes; it stays readable while the Popen handle is open, also
    after the process ended). None where unsupported."""
    import sys
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    handle = getattr(p, "_handle", None)
    if not handle:
        return None
    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    fn = ctypes.WinDLL("psapi").GetProcessMemoryInfo
    fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
    fn.restype = wintypes.BOOL
    if not fn(wintypes.HANDLE(int(handle)), ctypes.byref(c), c.cb):
        return None
    return round(c.PeakWorkingSetSize / (1 << 20), 1)


def run_child(job_id: str, cmd: List[str], *, stdin_text: str,
              on_line: Callable[[str], None],
              env: Optional[dict] = None,
              is_cancelled: Callable[[], bool] = lambda: False,
              log: Optional[Callable[[str], None]] = None,
              timeout_s: int = 3600,
              name: str = "child process") -> dict:
    """Run a child process for a job: write `stdin_text`, hand every stdout
    line to `on_line` (which may raise to fail the job: the child is then
    killed), and return {"returncode", "stderr_tail", "peak_memory_mb"}.
    Raises JobCancelled on cancel, TimeoutError when `timeout_s` passes
    (a timer kills the child) and RuntimeError on a non-zero exit — a native
    crash of the child fails only this job."""
    import sys
    flags = 0x08000000 if sys.platform == "win32" else 0          # CREATE_NO_WINDOW
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         shell=False, text=True, encoding="utf-8", errors="replace", env=env,
                         creationflags=flags)
    _register(job_id, p)
    tail: List[str] = []
    timed_out = threading.Event()

    def _expire():
        if p.poll() is None:
            timed_out.set()
            p.kill()

    watchdog = threading.Timer(max(1, timeout_s), _expire)
    watchdog.daemon = True
    watchdog.start()
    t = threading.Thread(target=_drain_stderr, args=(p, tail, None), daemon=True)
    t.start()
    peak = None
    try:
        try:
            p.stdin.write(stdin_text)
            p.stdin.close()
        except OSError:
            pass                                      # the child already ended; reported below
        for line in p.stdout:
            if is_cancelled():
                kill_job(job_id)
                raise JobCancelled()
            on_line(line)
        p.wait(timeout=timeout_s)
        t.join(timeout=2)
        peak = peak_memory_mb(p)
        if is_cancelled():
            raise JobCancelled()
        if timed_out.is_set():
            raise TimeoutError(f"The {name} was stopped after its {timeout_s} s time limit.")
        if p.returncode != 0:
            if log:
                for l in tail:
                    log(l)
            raise RuntimeError(f"The {name} failed (exit {p.returncode}): "
                               + (tail[-1] if tail else "no output"))
        return {"returncode": p.returncode, "stderr_tail": list(tail), "peak_memory_mb": peak}
    finally:
        watchdog.cancel()
        if p.poll() is None:
            p.kill()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        _unregister(job_id, p)
