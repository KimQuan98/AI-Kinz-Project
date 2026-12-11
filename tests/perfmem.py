"""
Process memory on Windows, read from outside the process (M8 S3, PHASE3_M8_PLAN.md §9.4.1).

The Windows process API through ctypes: K32GetProcessMemoryInfo with PROCESS_MEMORY_COUNTERS_EX
(WorkingSetSize, PeakWorkingSetSize, PrivateUsage), and a Toolhelp32 process snapshot for the
process tree (children by parent process id). psutil is not installed and is not added.

`server_process(pid)`: a venv's python.exe on Windows is a launcher that starts the real
interpreter as its child; the Flask server and its job threads run in that child. Given the pid that
subprocess.Popen returned, this returns the pid of the process that actually runs the server.
"""
from __future__ import annotations

import ctypes
import sys
import threading
import time
from ctypes import wintypes

if sys.platform != "win32":   # pragma: no cover - the M8 benchmark machine is Windows
    raise ImportError("perfmem reads Windows process counters")

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_VM_READ = 0x0010
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX), wintypes.DWORD]
_k32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
_k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
_k32.GetExitCodeProcess.restype = wintypes.BOOL
STILL_ACTIVE = 259
_k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
_k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]


def memory(pid: int) -> dict | None:
    """WorkingSetSize, PeakWorkingSetSize and PrivateUsage of a process, in bytes; None if it is gone."""
    h = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, pid)
    if not h:
        return None
    try:
        code = wintypes.DWORD()
        if not _k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != STILL_ACTIVE:
            return None         # exited (another handle can keep its process object alive)
        c = PROCESS_MEMORY_COUNTERS_EX()
        c.cb = ctypes.sizeof(c)
        if not _k32.K32GetProcessMemoryInfo(h, ctypes.byref(c), c.cb):
            return None
        return {"working_set": c.WorkingSetSize, "peak_working_set": c.PeakWorkingSetSize,
                "private": c.PrivateUsage}
    finally:
        _k32.CloseHandle(h)


def processes() -> list[tuple[int, int, str]]:
    """(pid, parent pid, exe name) of every process, from one Toolhelp32 snapshot."""
    snap = _k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE_VALUE:
        raise OSError(ctypes.get_last_error(), "CreateToolhelp32Snapshot failed")
    out = []
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = _k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile))
            ok = _k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        _k32.CloseHandle(snap)
    return out


def descendants(pid: int, procs=None) -> list[tuple[int, str]]:
    """Every process below pid in the tree (by parent process id), with its exe name."""
    procs = procs if procs is not None else processes()
    kids: dict[int, list[tuple[int, str]]] = {}
    for p, pp, name in procs:
        if p != pp:
            kids.setdefault(pp, []).append((p, name))
    out, todo = [], [pid]
    while todo:
        for child in kids.get(todo.pop(), []):
            out.append(child)
            todo.append(child[0])
    return out


def server_process(pid: int, timeout: float = 20.0) -> int:
    """The pid running the server: pid itself, or its python child when pid is a venv launcher."""
    end = time.time() + timeout
    while True:
        kids = [(p, n) for p, n in descendants(pid) if n.lower().startswith("python")]
        if kids:
            return kids[0][0]
        if time.time() > end:
            return pid          # no python child: pid is the interpreter itself
        time.sleep(0.2)


class Sampler:
    """Reads the server's working set (and its FFmpeg descendants') every `interval` seconds."""

    def __init__(self, pid: int, interval: float = 0.25):
        self.pid, self.interval = pid, interval
        self.samples: list[dict] = []
        self.phase = "start"
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t0 = time.perf_counter()

    def start(self):
        self._t.start()
        return self

    def stop(self):
        self._stop.set()
        self._t.join(5)

    def _run(self):
        while not self._stop.is_set():
            t = time.perf_counter() - self._t0
            m = memory(self.pid)
            ff = [p for p, n in descendants(self.pid) if "ffmpeg" in n.lower()]
            ffm = [x for x in (memory(p) for p in ff) if x]
            if m:
                self.samples.append({"t": round(t, 3), "phase": self.phase, "ws": m["working_set"],
                                     "private": m["private"], "ffmpeg_ws": sum(x["working_set"] for x in ffm),
                                     "ffmpeg_n": len(ffm)})
            self._stop.wait(self.interval)


def peak(samples: list[dict], key: str, phases=None) -> int | None:
    vals = [s[key] for s in samples if phases is None or s["phase"] in phases]
    return max(vals) if vals else None
