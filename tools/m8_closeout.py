"""
M8 closeout helper: the final §13.2 regression (PHASE3_M8_CHECKLIST.md,
"Closeout evidence requirements", steps 3 to 5), with the screenshot handling
of the L2 decision (commit 166).

    .venv\\Scripts\\python tools\\m8_closeout.py                       # plan only: prints the steps, runs nothing
    .venv\\Scripts\\python tools\\m8_closeout.py --run                 # real: on or after 2026-12-25, into m8-final/
    .venv\\Scripts\\python tools\\m8_closeout.py --run --practice DIR  # practice: any date, outside the repository
    .venv\\Scripts\\python tools\\m8_closeout.py --run --resume MANIFEST

It does NOT re-lock filelock or run the audits (steps 1 and 2). It does not
commit, push, install, write the checklist, or change app code, tests or limits.
Every result is recorded as it comes out; nothing is rebaselined or suppressed.

Refuses to start unless:
- the worktree is clean, with no git-ignored files under docs/screenshots/;
- the owner's Studio (web_server.py) is not running;
- the 13 S5 files equal a3d0064;
- m8-final/ does not exist yet (unless resuming its own manifest);
- the date is 2026-12-25 or later (real mode).

After every step:
1. Every process the step started is stopped (a Windows job object, so
   grandchildren are included). If one cannot be stopped, the run STOPS.
2. HEAD must not have moved, and git status may only show unstaged changes
   under docs/screenshots/ (git-ignored files there included). Otherwise the
   run STOPS, with nothing restored.
3. Every new or changed file is copied to <out>/<step>/<path>, with its
   SHA-256, BEFORE anything is restored.
4. The changed tracked files are restored by exact path, and the new files
   are removed (they are already copied).
5. The worktree must be clean again, and the 13 S5 files must equal a3d0064.
   Otherwise the run STOPS.
6. Owner data and models are checked quickly (size and modification time of
   every file), and every git-ignored file outside docs/screenshots/ is
   hashed (.venv, node_modules, __pycache__ and the build left out). Any
   change STOPS the run, and the step is never counted as passed.
7. The manifest is written.

The ASR tests' results file (tests/_asr_results.json, git-ignored) is not
written: each pytest step gets AIKINZ_ASR_RESULTS=<logs>/<step>.asr_results.json.
A stop checks owner data and models in full and records it, and a resumed run
can never end better than "NOT as expected" if an earlier part of it changed
owner data, models or the repository: after any safety stop, after a part
that was killed (no stop record) and found something different on resume, or
after a second Ctrl+C during the stop's own check (which cannot finish).

A failing step (including one that cannot be launched) does not stop the run.
A safety problem or an unexpected error does: the manifest then records what
was already copied and restored, and what is left to restore by hand.
Owner data (aikinz_users.db, every file in ~/.aikinz except tmp/, every model
file) is hashed before and after; any change is reported as a failure. The
built app (static/studio) is copied aside (outside the repository) before the
build step, and put back if the build step fails. The half-written build is
then deleted, not kept as evidence (the build log is kept), and the copy
aside stays in %TEMP% (aikinz_closeout_build_*) until removed by hand.

Pass/fail is judged from the output, not only the exit code: pytest failures
by exact node id (tools/m8_closeout_pytest_plugin.py, reporting only), the
m8_perf gates from the JSON file it writes during the step. The verdict says whether only the expected outcomes failed.

Exit codes: 0 all passed; 1 a step or final check failed; 2 refused to start;
3 stopped (safety or unexpected error).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
S5_COMMIT = "a3d0064"
S5_DIR = "docs/screenshots/phase3/"
S5_FILES = ["e2e-m8-flow-results.json", "m8-s5-01-uploaded.png", "m8-s5-02-position.png",
            "m8-s5-02-transition.png", "m8-s5-03-captions.png", "m8-s5-04-audio.png",
            "m8-s5-05-export-history.png", "m8-s5-07-reopened-playing.png", "m8-s5-08-rerendered.png",
            "m8-s5-signin-forgot-password.png", "m8-s5-signin-login.png",
            "m8-s5-signin-look-results.json", "m8-s5-signin-register.png"]
EARLIEST = dt.date(2026, 12, 25)                     # Q-S7-1 option A
FINAL_DIR = "docs/screenshots/phase3/m8-final"
ALLOW = ("docs/screenshots/",)
EXPECTED_SKIPS = {"silero": 12, "yunet": 5, "evidence": 1}
KNOWN_OPEN_FAILURES = [                              # 12295d6: reported as a failure, by name
    "tests/test_asr_multilingual.py::test_quiet_chinese_speech_with_and_without_include_quiet_speech"
    "[mixed_-25dB_noise]"]
EXPECTED_OUTCOMES = {                               # recorded as they come out, never suppressed
    "e2e-m8_s5_signin_look": "15/18 expected under Q-S7-2 (E6: Login, Register, Forgot password pixel differences)",
    "pytest-2-asr_multilingual": "1 known open failure expected (12295d6)",
    "perf-m8_perf-headed": "P2_max_ms may fail: known open issue since Edge 159 (c2932ba); limit unchanged",
}
# exactly what "expected" means for the verdict; anything else in these steps is unexpected
EXPECTED_FAILURES = {
    "pytest-2-asr_multilingual": {"failed_tests": KNOWN_OPEN_FAILURES},
    "e2e-m8_s5_signin_look": {"checks": "15/18", "failed_checks": ["login_pixel_identical", "register_pixel_identical",
                                                                   "forgot-password_pixel_identical"]},
    # c2932ba: only P2_max_ms may fail; any other failed gate, or none checked, is unexpected
    "perf-m8_perf-headed": {"failed_gates": ["P2_max_ms"]},
}
PERF_RESULT = "docs/screenshots/phase3/m8-perf-headed.json"
PLUGIN = "m8_closeout_pytest_plugin"                 # tools/m8_closeout_pytest_plugin.py
LABEL_REAL = "M8 closeout evidence (§13.2 final regression)"
LABEL_PRACTICE = "PRACTICE ONLY - not M8 acceptance evidence"


class Refused(Exception):
    pass


class SafetyStop(Exception):
    pass


@dataclass
class Step:
    name: str
    cmd: List[str]
    kind: str = "cmd"                 # pytest | e2e | perf | frontend | build | cmd
    cwd: Optional[Path] = None
    env: Dict[str, str] = field(default_factory=dict)
    timeout: float = 2400
    server: bool = False              # run against a throwaway server; "{base}" in cmd is replaced
    result_file: Optional[str] = None  # perf: the gates JSON the step writes (repo-relative)


@dataclass
class Config:
    root: Path
    out: Path
    practice: bool
    steps: List[Step]
    owner_files: List[Path]
    owner_dirs: List[Path]
    models_dir: Optional[Path]
    s5_paths: List[str]
    s5_commit: str = S5_COMMIT
    today: dt.date = field(default_factory=dt.date.today)
    earliest: dt.date = EARLIEST
    allow: tuple = ALLOW
    server_cmd: Optional[Callable[[Path, int], tuple]] = None   # (cmd, env) for a throwaway server
    server_wait: float = 120
    build_dir: Optional[Path] = None
    resume: Optional[Path] = None
    expected_skips: Optional[dict] = None             # None: skips are recorded, not judged
    expected_failures: dict = field(default_factory=lambda: EXPECTED_FAILURES)
    owner_exclude: tuple = ()                          # top-level names in owner_dirs that are not hashed
    kill_wait: float = 60
    build_backup_root: Optional[Path] = None           # None: a new temporary folder, outside the repository
    studio_running: Callable[[], List[str]] = lambda: []
    ignored_skip: tuple = (".venv", "node_modules", "__pycache__")   # folder names left out of the ignored-file watch
    log: Callable[[str], None] = print


# ── small helpers ──────────────────────────────────────────────────────────

def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def git(root: Path, *args, check=True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "--literal-pathspecs", "-C", str(root), *args],
                          capture_output=True, check=check)


def head(root: Path) -> str:
    return git(root, "rev-parse", "HEAD").stdout.decode().strip()


def status_entries(root: Path) -> List[tuple]:
    """(index, worktree, path) for every change, untracked files included."""
    raw = git(root, "status", "--porcelain=v1", "-z", "-uall").stdout.decode("utf-8", "surrogateescape")
    parts = raw.split("\0")
    out, i = [], 0
    while i < len(parts):
        e = parts[i]
        i += 1
        if not e:
            continue
        x, y, path = e[0], e[1], e[3:]
        if x in "RC":
            i += 1                    # the original path follows a rename or copy
        out.append((x, y, path))
    return out


def under(path: str, prefix: str) -> bool:
    return path == prefix.rstrip("/") or path.startswith(prefix.rstrip("/") + "/")


def out_prefix(cfg: Config) -> Optional[str]:
    try:
        return cfg.out.resolve().relative_to(cfg.root.resolve()).as_posix()
    except ValueError:
        return None


def ignored_entries(cfg: Config) -> List[tuple]:
    """git-ignored files under the allowlist (git status does not show them): ('!', '!', path)."""
    raw = git(cfg.root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--",
              *cfg.allow).stdout.decode("utf-8", "surrogateescape")
    return [("!", "!", x) for x in raw.split("\0") if x]


def rel_posix(cfg: Config, p: Optional[Path]) -> Optional[str]:
    try:
        return p.resolve().relative_to(cfg.root.resolve()).as_posix() if p else None
    except ValueError:
        return None


def ignored_elsewhere(cfg: Config) -> dict:
    """Size and SHA-256 of every git-ignored file OUTSIDE the allowlist (git status shows none of them), such
    as tests/_asr_results.json. Left out: folders named in cfg.ignored_skip (.venv, node_modules,
    __pycache__: they change whenever Python or npm runs), the build (judged on its own), the owner files
    (judged on their own) and the evidence folder. Any change here stops the run: none of it is restored."""
    raw = git(cfg.root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--",
              ".").stdout.decode("utf-8", "surrogateescape")
    skip = [x for x in [out_prefix(cfg), rel_posix(cfg, cfg.build_dir)] if x]
    owners = {rel_posix(cfg, f) for f in cfg.owner_files} - {None}
    fp = {}
    for x in raw.split("\0"):
        if (not x or x in owners or any(under(x, a) for a in cfg.allow) or any(under(x, k) for k in skip)
                or set(x.split("/")[:-1]) & set(cfg.ignored_skip)):
            continue
        fp[x] = file_print(cfg.root / x)
    return fp


def changes(cfg: Config) -> List[tuple]:
    """Status entries and ignored files under the allowlist, without the evidence folder itself."""
    op = out_prefix(cfg)
    return [e for e in status_entries(cfg.root) + ignored_entries(cfg) if not (op and under(e[2], op))]


def s5_ok(cfg: Config) -> bool:
    if not all((cfg.root / p).is_file() for p in cfg.s5_paths):
        return False
    return git(cfg.root, "diff", "--quiet", cfg.s5_commit, "--", *cfg.s5_paths, check=False).returncode == 0


def file_print(p: Path):
    try:
        return [p.stat().st_size, sha256(p)]
    except OSError as e:
        return f"unreadable: {e.__class__.__name__}"


def owner_fingerprint(cfg: Config) -> dict:
    """Size and SHA-256 of every owner file (models are hashed separately)."""
    fp = {}
    for p in cfg.owner_files:
        fp[str(p)] = file_print(p) if p.is_file() else None
    for d in cfg.owner_dirs:
        if not d.is_dir():
            fp[str(d)] = None
            continue
        for x in sorted(d.rglob("*")):
            rel = x.relative_to(d)
            if rel.parts[0] in cfg.owner_exclude or not x.is_file():
                continue
            fp[f"{d}/{rel.as_posix()}"] = file_print(x)
    return fp


def quick_print(cfg: Config) -> dict:
    """Size and modification time of every owner and model file: cheap enough to run after every step."""
    q = {}
    for p in cfg.owner_files:
        q[str(p)] = [p.stat().st_size, p.stat().st_mtime_ns] if p.is_file() else None
    dirs = [(d, cfg.owner_exclude) for d in cfg.owner_dirs] + ([(cfg.models_dir, ())] if cfg.models_dir else [])
    for d, excl in dirs:
        if not d.is_dir():
            q[str(d)] = None
            continue
        for x in d.rglob("*"):
            rel = x.relative_to(d)
            if rel.parts[0] in excl or not x.is_file():
                continue
            try:
                st = x.stat()
                q[f"{d}/{rel.as_posix()}"] = [st.st_size, st.st_mtime_ns]
            except OSError:
                q[f"{d}/{rel.as_posix()}"] = "unreadable"
    return q


def quick_diff(a: dict, b: dict) -> List[str]:
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def studio_processes() -> List[str]:
    """Running web_server.py processes (the owner's Studio) other than this tool's own."""
    if os.name != "nt":
        return []
    return studio_query(subprocess.run)


STUDIO_PS = ("$ErrorActionPreference = 'Stop'; Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and "
             "($_.CommandLine -like '*web_server.py*' -or ($_.Name -like 'python*' -and -not $_.CommandLine)) } | "
             "ForEach-Object { if ($_.CommandLine) { \"$($_.ProcessId) $($_.CommandLine)\" } else { "
             "\"$($_.ProcessId) $($_.Name) (command line not readable, e.g. run as administrator: it may be the Studio)\" } }")


def studio_query(runner) -> List[str]:
    """A failed check is reported as a problem, never as 'no Studio running'. A Python process whose command
    line cannot be read (one run as administrator, when this tool is not) is reported too: it may be the Studio."""
    try:
        r = runner(["powershell", "-NoProfile", "-Command", STUDIO_PS], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return [f"(could not check for a running Studio: {e.__class__.__name__})"]
    if r.returncode != 0:
        return [f"(could not check for a running Studio: PowerShell exit {r.returncode}: {(r.stderr or '').strip()[:200]})"]
    return [l.strip() for l in r.stdout.splitlines() if l.strip()]


def models_fingerprint(cfg: Config) -> Optional[dict]:
    d = cfg.models_dir
    if not d or not d.is_dir():
        return None
    return {x.relative_to(d).as_posix(): file_print(x) for x in sorted(d.rglob("*")) if x.is_file()}


def tree_hash(d: Optional[Path]) -> Optional[dict]:
    if not d or not d.is_dir():
        return None
    return {x.relative_to(d).as_posix(): sha256(x) for x in sorted(d.rglob("*")) if x.is_file()}


def kill_tree(pid: int):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
    else:
        try:
            os.killpg(pid, 9)
        except Exception:
            pass


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ── every process a step starts (Windows job object; process group elsewhere) ─

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                               ctypes.c_void_p]
    _k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _ntdll = ctypes.WinDLL("ntdll")
    _ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    _ntdll.NtResumeProcess.restype = ctypes.c_long
    CREATE_SUSPENDED = 0x4
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000

    class _BasicLimit(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _IoCounters(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOps", "WriteOps", "OtherOps", "ReadBytes", "WriteBytes",
                                                   "OtherBytes")]

    class _ExtendedLimit(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _BasicLimit), ("IoInfo", _IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class _Accounting(ctypes.Structure):
        _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                    ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                    ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                    ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]


class TrackingFailed(Exception):
    pass


def start_tracked(cmd, **kw) -> "ProcGroup":
    """Starts cmd so that it and everything it starts can be stopped. On Windows the process is created
    suspended, put in a job object (kill-on-close, so the processes die with the tool), then resumed: nothing
    it starts can escape the job. If it cannot be put in the job, it is ended and TrackingFailed is raised."""
    if os.name != "nt":
        return ProcGroup(subprocess.Popen(cmd, start_new_session=True, **kw))
    p = subprocess.Popen(cmd, creationflags=CREATE_SUSPENDED, **kw)
    job = _k32.CreateJobObjectW(None, None)
    ok = bool(job)
    if ok:
        info = _ExtendedLimit()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = bool(_k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)))
    if ok:
        ok = bool(_k32.AssignProcessToJobObject(job, int(p._handle)))
    if not ok:
        err = ctypes.get_last_error()
        p.kill()                                     # still suspended: it has run nothing
        p.wait()
        if job:
            _k32.CloseHandle(job)
        raise TrackingFailed(f"could not put the process in a job object (Windows error {err}); it was not run")
    status = _ntdll.NtResumeProcess(int(p._handle))
    if status != 0:                                  # still suspended: end it now, not at the step's time limit
        _k32.TerminateJobObject(job, 1)
        try:
            p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pass                                     # closing the job ends it
        finally:
            _k32.CloseHandle(job)
        raise TrackingFailed(f"could not resume the process (NTSTATUS 0x{status & 0xFFFFFFFF:08X}); it was ended "
                             "before running anything")
    return ProcGroup(p, job)


class ProcGroup:
    """A started process and everything it starts (a Windows job object, or a process group elsewhere)."""

    def __init__(self, p: subprocess.Popen, job=None):
        self.p = p
        self.job = job

    def active(self) -> int:
        if self.job:
            a = _Accounting()
            if _k32.QueryInformationJobObject(self.job, 1, ctypes.byref(a), ctypes.sizeof(a), None):
                return int(a.ActiveProcesses)
        return 0 if self.p.poll() is not None else 1

    def stop(self, wait: float) -> int:
        """Stops every process still running; returns how many there were. Raises SafetyStop if any survive."""
        n = self.active()
        if n:
            if self.job:
                _k32.TerminateJobObject(self.job, 1)
            else:
                kill_tree(self.p.pid)
        t_end = time.time() + wait
        while self.active() and time.time() < t_end:
            time.sleep(0.2)
        try:
            self.p.wait(timeout=max(0.1, t_end - time.time()))
        except subprocess.TimeoutExpired:
            pass
        if self.active():
            raise SafetyStop(f"process {self.p.pid} (or one it started) is still running after being stopped; "
                             "it could still write files, so nothing more is run or restored")
        return n

    def close(self):
        if self.job:
            _k32.CloseHandle(self.job)               # kill-on-close: anything still in the job ends here
            self.job = None


# ── result parsing (from the output, not only the exit code) ──────────────

def last_json(text: str) -> Optional[dict]:
    i = text.rfind("\n{\n")
    if i < 0:
        i = 0 if text.startswith("{\n") else -1
    if i < 0:
        return None
    try:
        return json.loads(text[i:])
    except ValueError:
        return None


def plugin_failures(path: Path) -> Optional[List[str]]:
    """Node ids written by tools/m8_closeout_pytest_plugin.py, in order, without repeats."""
    if not path.is_file():
        return None
    seen = []
    for l in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if l and l not in seen:
            seen.append(l)
    return seen


def perf_gates(r: dict, j) -> None:
    if isinstance(j, dict) and isinstance(j.get("gates"), dict):
        g = j["gates"]
        r["failed_gates"] = sorted(k for k, v in g.items() if isinstance(v, dict) and v.get("pass") is False)
        r["gates_checked"] = sum(1 for v in g.values() if isinstance(v, dict) and "pass" in v)


def parse_result(kind: str, text: str, named: Optional[List[str]] = None, perf_json=None) -> dict:
    r: dict = {}
    if kind == "pytest":
        line = next((l for l in reversed(text.splitlines()) if re.search(r"\d+ (passed|failed|error)", l)), "")
        for k in ("passed", "failed", "skipped", "error", "errors", "deselected"):
            m = re.search(rf"(\d+) {k}\b", line)
            if m:
                r["errors" if k in ("error", "errors") else k] = int(m.group(1))
        r["summary"] = line.strip("= ").strip()
        r["failed_tests_from"] = "plugin" if named is not None else "output"
        if named is None:
            named = re.findall(r"^(?:FAILED|ERROR) (\S+)", text, re.M)
        r["failed_tests"] = [t.replace("\\", "/") for t in named]
        skips = []
        for m in re.finditer(r"^SKIPPED \[(\d+)\] ([^:]+:\d+): (.*)$", text, re.M):
            skips.append({"count": int(m.group(1)), "where": m.group(2), "reason": m.group(3).strip()})
        r["skips"] = skips
        r["known_open_failures"] = [t for t in r["failed_tests"] if t in KNOWN_OPEN_FAILURES]
        r["unexpected_failures"] = [t for t in r["failed_tests"] if t not in KNOWN_OPEN_FAILURES]
        if (r.get("failed", 0) + r.get("errors", 0)) and not r["failed_tests"]:
            r["unexpected_failures"].append("(failures not named in the report)")
    elif kind in ("e2e", "perf"):
        counts = re.findall(r"(?:^|\s)(\d+)/(\d+)(?=\s|$)", text, re.M)
        if counts:
            r["checks"] = [f"{a}/{b}" for a, b in counts[-5:]]
        fails = re.findall(r"^FAIL (\S+)", text, re.M)
        if fails:
            r["failed_checks"] = fails
        ce = re.findall(r"console errors: (\d+)", text)
        if ce:
            r["console_errors"] = sum(int(x) for x in ce)
        j = last_json(text)
        if isinstance(j, dict) and "ok" in j:
            r["ok"] = bool(j["ok"])
        if kind == "perf":
            r["gates_checked"] = 0
            perf_gates(r, perf_json)            # only the file the step wrote counts, never the printed copy
    return r


def step_passed(rec: dict) -> bool:
    if rec.get("hung") or rec.get("error") or rec.get("exit") != 0:
        return False
    res = rec.get("result", {})
    if res.get("failed") or res.get("errors") or res.get("failed_gates"):
        return False
    if res.get("ok") is False or res.get("console_errors"):
        return False
    if rec.get("kind") == "perf" and not res.get("gates_checked"):
        return False                            # no gates read means nothing was judged
    return True


def as_expected(rec: dict, expected: dict) -> bool:
    """True when a failed step failed in exactly the expected way (and no other)."""
    exp = expected.get(rec.get("name"))
    if not exp or rec.get("hung") or rec.get("error"):
        return False
    r = rec.get("result", {})
    if r.get("errors") or r.get("console_errors"):
        return False
    if r.get("failed_gates") and sorted(r["failed_gates"]) != sorted(exp.get("failed_gates") or []):
        return False
    if "failed_gates" in exp and (not r.get("gates_checked") or not r.get("failed_gates")
                                  or r.get("ok") is False or rec.get("exit") != 0):   # m8_perf exits 0 on a failed gate; 1 = crash
        return False
    if "failed_tests" in exp:
        if sorted(r.get("failed_tests") or []) != sorted(exp["failed_tests"]) or r.get("failed") != len(exp["failed_tests"]):
            return False
    if "failed_checks" in exp and sorted(r.get("failed_checks") or []) != sorted(exp["failed_checks"]):
        return False
    if "checks" in exp and (r.get("checks") or [None])[-1] != exp["checks"]:
        return False
    return True


def skip_buckets(records: List[dict]) -> dict:
    b = {"silero": 0, "yunet": 0, "evidence": 0, "other": 0}
    for rec in records:
        if rec.get("kind") != "pytest" or not rec.get("name", "").startswith("pytest-"):
            continue
        for s in rec.get("result", {}).get("skips", []):
            t = s["reason"].lower()
            k = ("evidence" if "aikinz_m8_evidence" in t else "silero" if "silero" in t else
                 "yunet" if "yunet" in t else "other")
            b[k] += s["count"]
    return b


# ── the run ────────────────────────────────────────────────────────────────

def preconditions(cfg: Config) -> List[str]:
    p = []
    if not cfg.practice and cfg.today < cfg.earliest:
        p.append(f"real mode before {cfg.earliest} (Q-S7-1 option A); use --practice for a practice run")
    if cfg.practice and out_prefix(cfg) is not None:
        p.append("the practice output folder must be outside the repository")
    if changes(cfg):
        p.append("the worktree is not clean: " + ", ".join(e[2] for e in changes(cfg)[:10]))
    if not s5_ok(cfg):
        p.append(f"the 13 S5 files do not equal {cfg.s5_commit}")
    if cfg.out.exists() and not cfg.resume and any(cfg.out.iterdir()):
        p.append(f"{cfg.out} already exists and is not empty")
    if cfg.resume and not cfg.resume.is_file():
        p.append(f"no manifest at {cfg.resume}")
    running = cfg.studio_running()
    if running:
        p.append("the Studio (web_server.py) is running; close it first, or its normal changes to ~/.aikinz "
                 "would look like the run changed owner data: " + "; ".join(running[:3]))
    return p


def outside_allowlist(cfg: Config, ch: List[tuple]) -> List[tuple]:
    """Staged changes, or any change outside the allowlist: never made by a normal step, never restored."""
    return [e for e in ch if e[0] not in " ?!" or not any(under(e[2], a) for a in cfg.allow)]


def repository_checks(cfg: Config, commit: str) -> dict:
    """Recorded at every stop, so a later resume knows the repository was changed even after the owner
    has put it back. Changes under docs/screenshots/ are the tool's own business and are allowed."""
    try:
        return {"head_unchanged": head(cfg.root) == commit,
                "repository_unchanged_outside_screenshots": not outside_allowlist(cfg, changes(cfg))}
    except Exception as e:
        return {"could_not_check_repository": repr(e)}


def handle_changes(cfg: Config, step: Step, commit: str, tag: str, done: dict) -> dict:
    """Copy, then restore. `done` is filled in as it goes, so a stop can say what was already done."""
    now = head(cfg.root)
    if now != commit:
        raise SafetyStop(f"after {step.name}: HEAD moved from {commit} to {now} (a step made a commit); "
                         "nothing restored")
    ch = changes(cfg)
    outside = outside_allowlist(cfg, ch)
    if outside:
        raise SafetyStop(f"after {step.name}: changes outside {list(cfg.allow)} or staged; nothing restored: "
                         + ", ".join(f"{e[0]}{e[1]} {e[2]}" for e in outside))
    modified = [e[2] for e in ch if e[0] == " " and e[1] in "MDT"]
    new = [e[2] for e in ch if e[0] in "?!"]          # untracked, or git-ignored under the allowlist
    deleted = [e[2] for e in ch if e[0] == " " and e[1] == "D"]
    done.update({"captured": [], "restored": [], "removed_after_copy": [], "deleted_then_restored": deleted})
    for p in modified + new:
        src = cfg.root / p
        if not src.is_file():
            continue
        dst = cfg.out / tag / p
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        h = sha256(dst)
        if h != sha256(src):
            raise SafetyStop(f"after {step.name}: the copy of {p} does not match; nothing restored")
        done["captured"].append({"path": p, "suite": step.name, "sha256": h, "size": dst.stat().st_size,
                                 "commit": commit, "timestamp": now_utc(),
                                 "kind": "new" if p in new else "overwrote a tracked file",
                                 "stored_at": dst.relative_to(cfg.out).as_posix()})
    for p in modified:
        git(cfg.root, "checkout", "--", p)
        done["restored"].append(p)
    for p in new:
        (cfg.root / p).unlink()
        done["removed_after_copy"].append(p)
    left = changes(cfg)
    if left:
        raise SafetyStop(f"after {step.name}: not clean after restoring: " + ", ".join(e[2] for e in left))
    if not s5_ok(cfg):
        raise SafetyStop(f"after {step.name}: the 13 S5 files no longer equal {cfg.s5_commit}")
    return done


def start_server(cfg: Config, logs: Path, tag: str, env: dict, rec: dict):
    if cfg.server_cmd is None:
        raise RuntimeError("this step needs a throwaway server, but no server command is configured")
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_closeout_server_"))
    rec["throwaway_server"] = {"data": str(tmp)}
    group = slog = None
    try:
        port = free_port()
        scmd, senv = cfg.server_cmd(tmp, port)
        slog = open(logs / f"{tag}.server.txt", "w", encoding="utf-8", errors="replace")
        group = start_tracked(scmd, cwd=str(cfg.root), env={**env, **senv}, stdout=slog, stderr=subprocess.STDOUT)
        rec["throwaway_server"]["port"] = port
        t_end = time.time() + cfg.server_wait
        while True:
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    return group, slog, tmp, port
            if group.p.poll() is not None or time.time() > t_end:
                why = (f"exited with {group.p.returncode}" if group.p.poll() is not None
                       else f"not listening after {cfg.server_wait} s")
                raise RuntimeError(f"the throwaway server {why}; the suite was not run")
            time.sleep(0.25)
    except BaseException:                             # any failure or Ctrl+C here: nothing is left behind
        if group:
            try:
                group.stop(cfg.kill_wait)
            finally:
                group.close()
        if slog:
            slog.close()
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def run_step(cfg: Config, step: Step, logs: Path, tag: str, rec: dict) -> dict:
    """Runs one step. `rec` is already in the manifest and is filled in as the step goes, so an
    interrupted step is still on record."""
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / f"{tag}.txt"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", **step.env}
    cmd = list(step.cmd)
    failures = None
    if step.kind == "pytest":                         # reporting only: names every failure exactly
        failures = logs / f"{tag}.failures.txt"
        failures.write_text("", encoding="utf-8")
        cmd += ["-p", PLUGIN]
        env["PYTHONPATH"] = os.pathsep.join([str(Path(__file__).resolve().parent)]
                                            + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
        env["M8_CLOSEOUT_FAILURES"] = str(failures)
        # tests/_asr_results.json is a git-ignored file in the repository that the ASR tests merge into;
        # the tests read this setting, so the step writes its own copy in the logs instead
        env["AIKINZ_ASR_RESULTS"] = str(logs / f"{tag}.asr_results.json")
        rec["redirected"] = {"AIKINZ_ASR_RESULTS": f"{tag}.asr_results.json"}
    rec.update({"cmd": cmd, "env_overrides": step.env, "log": log.name, "started": now_utc()})
    before_result = None
    if step.result_file:
        rf = cfg.root / step.result_file
        before_result = sha256(rf) if rf.is_file() else None
    server = slog = tmp = None
    t_start = time.time()
    try:
        if step.server:
            server, slog, tmp, port = start_server(cfg, logs, tag, env, rec)
            cmd = [c.replace("{base}", f"http://127.0.0.1:{port}") for c in cmd]
            rec["cmd"] = cmd
        with open(log, "w", encoding="utf-8", errors="replace") as f:
            try:
                group = start_tracked(cmd, cwd=str(step.cwd or cfg.root), env=env, stdout=f,
                                      stderr=subprocess.STDOUT)
            except (OSError, TrackingFailed) as e:
                rec.update({"exit": None, "hung": False, "error": f"could not start: {e!r}"})
                f.write(f"could not start: {e!r}\n")
                group = None
            if group:
                p = group.p
                rec["process_tracking"] = "job object" if group.job else "process group"
                try:
                    try:
                        rec["exit"], rec["hung"] = p.wait(timeout=step.timeout), False
                    except subprocess.TimeoutExpired:
                        rec["exit"], rec["hung"] = None, True
                    except BaseException:              # Ctrl+C or an error while waiting: stop it first
                        group.stop(cfg.kill_wait)
                        raise
                    left = group.stop(cfg.kill_wait)
                    if left and not rec["hung"]:
                        rec["leftover_processes_stopped"] = left
                finally:
                    group.close()
        rec["seconds"] = round(time.time() - t_start, 1)
    finally:
        if server:
            try:
                server.stop(cfg.kill_wait)
            finally:
                server.close()
                slog.close()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    text = log.read_text(encoding="utf-8", errors="replace")
    perf_json = None
    if step.result_file:
        rf = cfg.root / step.result_file
        after = sha256(rf) if rf.is_file() else None
        fresh = after is not None and after != before_result
        rec["result_file"] = {"path": step.result_file, "written_by_this_step": fresh}
        if fresh:
            try:
                perf_json = json.loads(rf.read_text(encoding="utf-8"))
            except ValueError:
                rec["result_file"]["unreadable"] = True
    rec["result"] = parse_result(step.kind, text, plugin_failures(failures) if failures else None, perf_json)
    rec["tail"] = text.splitlines()[-5:]
    rec.pop("status", None)
    return rec


def write_json_atomic(path: Path, m: dict):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def write_manifest(cfg: Config, m: dict):
    cfg.out.mkdir(parents=True, exist_ok=True)
    write_json_atomic(cfg.out / "manifest.json", m)


def environment() -> dict:
    env = {"python": sys.version.split()[0], "platform": platform.platform()}
    try:
        env["node"] = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
    except OSError:
        env["node"] = None
    from importlib import metadata
    for d in ("faster-whisper", "ctranslate2", "onnxruntime", "numpy", "av", "tokenizers", "playwright", "filelock"):
        try:
            env[d] = metadata.version(d)
        except metadata.PackageNotFoundError:
            env[d] = None
    return env


def backup_build(cfg: Config, m: dict):
    """The build overwrites static/studio, which git does not track: keep the previous build first, outside
    the repository."""
    if m.get("build_dir_backup") or not cfg.build_dir or not cfg.build_dir.is_dir():
        return
    root = cfg.build_backup_root or Path(tempfile.mkdtemp(prefix="aikinz_closeout_build_"))
    dst = root / "studio-before-build"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(cfg.build_dir, dst)
    if tree_hash(dst) != tree_hash(cfg.build_dir):
        raise SafetyStop("the copy of the existing build does not match; the build step was not run")
    m["build_dir_backup"] = str(dst)


def restore_build(cfg: Config, m: dict, rec: dict):
    """A build step that did not pass may have left static/studio half-written: put the previous build back."""
    src = Path(m["build_dir_backup"]) if m.get("build_dir_backup") else None
    if not src or not src.is_dir() or not cfg.build_dir:
        return
    if tree_hash(cfg.build_dir) == tree_hash(src):
        return
    if cfg.build_dir.exists():
        shutil.rmtree(cfg.build_dir)
    shutil.copytree(src, cfg.build_dir)
    if tree_hash(cfg.build_dir) != tree_hash(src):
        raise SafetyStop("putting the previous build back did not give identical files")
    rec["build_put_back"] = True


def stop_record(cfg: Config, m: dict, why: str, step: Optional[str], partial: Optional[dict],
                refs: Optional[tuple] = None):
    m["stopped"] = why
    m["stopped_during"] = step
    m["partial_restore"] = partial
    for r in m["steps"]:
        if r.get("status") == "running":
            r["status"] = "interrupted"
    if refs is not None:                         # a full check, so a later resume knows what happened here
        repo = repository_checks(cfg, m["commit"])
        m["checks_at_stop"] = {**repo, "could_not_check": "the check was interrupted"}
        write_manifest(cfg, m)                   # hashing ~/.aikinz takes a while: the stop is on record first
        try:
            m["checks_at_stop"] = {**repo, "owner_data_unchanged": owner_fingerprint(cfg) == refs[0],
                                   "models_unchanged": models_fingerprint(cfg) == refs[1],
                                   "ignored_outside_screenshots_unchanged": ignored_elsewhere(cfg) == refs[2]}
        except Exception as e:
            m["checks_at_stop"] = {**repo, "could_not_check": repr(e)}
    try:
        left = [f"{e[0]}{e[1]} {e[2]}" for e in changes(cfg)]
    except Exception as e:                       # git itself failing is reported, not hidden
        left = [f"(could not run git status: {e!r})"]
    m["left_to_restore_by_hand"] = left
    if left:
        copied = {c["path"] for c in (partial or {}).get("captured", [])}
        not_copied = [x for x in left if x[3:] not in copied]
        m["how_to_restore"] = (
            ("Copies of these files are under the output folder (partial_restore.captured): "
             + ", ".join(sorted(copied)) + ". " if copied else "")
            + ("NO copy was made of: " + ", ".join(not_copied) + ". Copy them somewhere first if you want to "
               "keep them. " if not_copied else "")
            + "Then: tracked files, git checkout -- <path>; new or ignored files, delete them. Changes outside "
              "docs/screenshots/ were not made by this tool's restore: look at them first.")
    m["finished"] = now_utc()
    write_manifest(cfg, m)
    cfg.log(f"STOPPED: {why}")
    for x in left:
        cfg.log(f"  left: {x}")


RESULT_KEYS = ("verdict", "final_checks", "failed_steps", "unexpected_failures", "expected_failures_seen", "finished")
STOP_KEYS = ("stopped", "stop_kind", "stopped_during", "partial_restore", "left_to_restore_by_hand",
             "how_to_restore", "checks_at_stop", "finished")
SAFETY_KEYS = ("clean_worktree", "head_unchanged", "owner_data_unchanged", "models_unchanged",
               "ignored_outside_screenshots_unchanged", "build_dir_identical")


def earlier_safety_problems(m: dict) -> List[str]:
    """What earlier parts of this run (before a resume) did to the owner's data or the repository. A resume
    can rerun a step, but it cannot undo such a change, so these keep the verdict at NOT as expected."""
    out = []
    for i, s in enumerate(m.get("earlier_stops", []), 1):
        if s.get("stop_kind") == "safety":           # a resume cannot undo what made the tool stop
            out.append(f"stop {i} was a safety stop: {s.get('stopped')}")
        for k, v in (s.get("checks_at_stop") or {}).items():
            if v is False:
                out.append(f"stop {i}: {k} was false")
            elif k.startswith("could_not_check"):
                out.append(f"stop {i}: owner data could not be checked ({v})")
    for i, r in enumerate(m.get("earlier_results", []), 1):
        for k, v in (r.get("final_checks") or {}).items():
            if v is False and (k in SAFETY_KEYS or k.startswith("s5_")):
                out.append(f"earlier result {i}: {k} was false")
    for r in m.get("earlier_attempts", []) + m["steps"]:
        if r.get("owner_data_changed"):
            out.append(f"{r.get('tag', r['name'])} changed owner data or models")
        if r.get("ignored_changed"):
            out.append(f"{r.get('tag', r['name'])} changed git-ignored files outside docs/screenshots/")
    return out


def free_tag(cfg: Config, name: str, attempt: int) -> tuple:
    """A tag whose log and copy folder do not exist yet, so nothing earlier is overwritten."""
    while True:
        tag = name if attempt == 1 else f"{name}.attempt{attempt}"
        if not (cfg.out / "logs" / f"{tag}.txt").exists() and not (cfg.out / tag).exists():
            return tag, attempt
        attempt += 1


def record_died_part(cfg: Config):
    """The previous part of a resumed run ended without a stop record (killed, or the PC restarted): nothing
    checked what its last step did. Before anything can refuse this resume (and before the owner cleans up),
    compare the repository, owner data, models and ignored files with the last reference and write that
    down as its stop. The tool cannot tell whether that step or the owner made a difference, so any
    difference counts as an earlier safety problem."""
    m = json.loads(cfg.resume.read_text(encoding="utf-8"))
    if m.get("stopped") or m.get("verdict") or m.get("final_checks"):
        return
    last = (m.get("owner_data_at_resume") or [None])[-1]
    o_ref = last["owner_data"] if last else m.get("owner_data_before")
    mo_ref = last["models"] if last else m.get("models_before")
    i_ref = (m.get("ignored_outside_screenshots_watched") or [{}])[-1].get("files")
    m["stopped"] = "the previous part ended without a stop record (killed or the PC restarted)"
    m["stop_kind"] = "died"
    m["checks_at_stop"] = {**repository_checks(cfg, m["commit"]), "could_not_check": "the check was interrupted"}
    write_json_atomic(cfg.resume, m)
    try:
        m["checks_at_stop"].update({"owner_data_unchanged": owner_fingerprint(cfg) == o_ref,
                                    "models_unchanged": models_fingerprint(cfg) == mo_ref,
                                    "ignored_outside_screenshots_unchanged": ignored_elsewhere(cfg) == i_ref})
        del m["checks_at_stop"]["could_not_check"]
    except Exception as e:
        m["checks_at_stop"]["could_not_check"] = repr(e)
    for r in m["steps"]:
        if r.get("status") == "running":
            r["status"] = "interrupted"
    m["finished"] = now_utc()
    write_json_atomic(cfg.resume, m)


def run(cfg: Config) -> int:
    if cfg.resume and cfg.resume.is_file():
        record_died_part(cfg)
    problems = preconditions(cfg)
    if problems:
        for p in problems:
            cfg.log(f"REFUSED: {p}")
        raise Refused("; ".join(problems))
    commit = head(cfg.root)
    if cfg.resume:
        m = json.loads(cfg.resume.read_text(encoding="utf-8"))
        if m["commit"] != commit:
            raise Refused(f"the manifest is for {m['commit']}, HEAD is {commit}")
        if m.get("stopped"):
            m.setdefault("earlier_stops", []).append({k: m.pop(k) for k in STOP_KEYS if k in m})
        if m.get("verdict") or m.get("final_checks"):
            m.setdefault("earlier_results", []).append({k: m.pop(k) for k in RESULT_KEYS if k in m})
        for r in m["steps"]:
            if r.get("status") == "running":
                r["status"] = "interrupted"
        # the owner may have used Studio since: judge this resume against data as it is now
        m.setdefault("owner_data_at_resume", []).append({"at": now_utc(), "owner_data": owner_fingerprint(cfg),
                                                         "models": models_fingerprint(cfg)})
        m.setdefault("resumed", []).append(now_utc())
        owner_ref, models_ref = m["owner_data_at_resume"][-1]["owner_data"], m["owner_data_at_resume"][-1]["models"]
    else:
        m = {"label": LABEL_PRACTICE if cfg.practice else LABEL_REAL, "commit": commit,
             "started": now_utc(), "started_local": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
             "tool_sha256": sha256(Path(__file__)), "environment": environment(),
             "known_open_failures": KNOWN_OPEN_FAILURES, "expected_skips": cfg.expected_skips,
             "expected_outcomes": EXPECTED_OUTCOMES, "expected_failures": cfg.expected_failures,
             "owner_data_before": owner_fingerprint(cfg), "models_before": models_fingerprint(cfg),
             "build_dir_before": tree_hash(cfg.build_dir), "steps": []}
        owner_ref, models_ref = m["owner_data_before"], m["models_before"]
    quick_ref = quick_print(cfg)
    ign_ref = ignored_elsewhere(cfg)
    m.setdefault("ignored_outside_screenshots_watched", []).append({"at": now_utc(), "files": ign_ref})
    done = {r["name"] for r in m["steps"] if r.get("passed")}   # set only after its files were handled
    write_manifest(cfg, m)
    current, partial = None, None
    try:
        for step in cfg.steps:
            current, partial = step.name, None
            if step.name in done:
                cfg.log(f"skip {step.name} (passed in the manifest)")
                continue
            earlier = [r for r in m["steps"] if r["name"] == step.name]
            m.setdefault("earlier_attempts", []).extend(earlier)    # kept, never replaced
            m["steps"] = [r for r in m["steps"] if r["name"] != step.name]
            tag, attempt = free_tag(cfg, step.name,
                                    1 + sum(1 for r in m["earlier_attempts"] if r["name"] == step.name))
            rec = {"name": step.name, "kind": step.kind, "attempt": attempt, "tag": tag, "status": "running",
                   "started": now_utc()}
            m["steps"].append(rec)
            if step.kind == "build":
                backup_build(cfg, m)
            write_manifest(cfg, m)                     # on record before it runs, so an interruption keeps it
            cfg.log(f"[{time.strftime('%H:%M:%S')}] START {tag}")
            try:
                run_step(cfg, step, cfg.out / "logs", tag, rec)
            except (SafetyStop, KeyboardInterrupt):
                raise
            except Exception as e:                  # recorded as a failed step; the run goes on
                rec.update({"exit": rec.get("exit"), "hung": rec.get("hung", False), "error": repr(e),
                            "result": rec.get("result", {})})
                rec.pop("status", None)
            write_manifest(cfg, m)                     # recorded before the restore, so a stop keeps it
            partial = {}
            rec.update(handle_changes(cfg, step, commit, tag, partial))
            ok = step_passed(rec)
            if step.kind == "build" and not ok:
                restore_build(cfg, m, rec)
            changed = quick_diff(quick_ref, quick_print(cfg))
            if changed:
                rec["passed"] = False                  # never "passed", so a resume reruns it and keeps this
                rec["owner_data_changed"] = changed[:50]
                write_manifest(cfg, m)
                raise SafetyStop(f"after {step.name}: owner data or models changed: " + ", ".join(changed[:20]))
            ign = quick_diff(ign_ref, ignored_elsewhere(cfg))
            if ign:
                rec["passed"] = False
                rec["ignored_changed"] = ign[:50]
                write_manifest(cfg, m)
                raise SafetyStop(f"after {step.name}: git-ignored files outside docs/screenshots/ changed (not "
                                 "copied or restored; look at them first): " + ", ".join(ign[:20]))
            rec["passed"] = ok
            write_manifest(cfg, m)
            cfg.log(f"[{time.strftime('%H:%M:%S')}] END {tag}: exit={rec['exit']} hung={rec['hung']} "
                    f"passed={rec['passed']} captured={len(rec['captured'])}"
                    + (f" error={rec['error']}" if rec.get("error") else ""))
        current, partial = "final checks", None
        fin = {"clean_worktree": not changes(cfg), "head_unchanged": head(cfg.root) == commit,
               "s5_13_equal_" + cfg.s5_commit: s5_ok(cfg),
               "owner_data_unchanged": owner_fingerprint(cfg) == owner_ref,
               "models_unchanged": models_fingerprint(cfg) == models_ref,
               "build_dir_identical": tree_hash(cfg.build_dir) == m["build_dir_before"],
               "ignored_outside_screenshots_unchanged": ignored_elsewhere(cfg) == ign_ref}
    except SafetyStop as e:
        m["stop_kind"] = "safety"
        stop_record(cfg, m, str(e), current, partial, (owner_ref, models_ref, ign_ref))
        return 3
    except BaseException as e:                         # an unexpected error, or Ctrl+C: stop, and say where
        m["stop_kind"] = "interrupted" if isinstance(e, KeyboardInterrupt) else "error"
        stop_record(cfg, m, f"unexpected error: {e!r}", current, partial, (owner_ref, models_ref, ign_ref))
        return 3
    buckets = skip_buckets(m["steps"])
    fin["skips"] = buckets
    if cfg.expected_skips is not None:
        fin["expected_skips_match"] = (all(buckets[k] == v for k, v in cfg.expected_skips.items())
                                       and not buckets["other"])
    m["earlier_safety_problems"] = earlier_safety_problems(m)
    fin["no_earlier_safety_problem"] = not m["earlier_safety_problems"]
    m["final_checks"] = fin
    failed = [r for r in m["steps"] if not step_passed(r)]
    m["failed_steps"] = [r["name"] for r in failed]
    m["expected_failures_seen"] = [r["name"] for r in failed if as_expected(r, cfg.expected_failures)]
    m["unexpected_failures"] = [r["name"] for r in failed if not as_expected(r, cfg.expected_failures)]
    bad_checks = [k for k, v in fin.items() if isinstance(v, bool) and not v]
    if not failed and not bad_checks:
        m["verdict"] = "all passed"
    elif not m["unexpected_failures"] and not bad_checks:
        m["verdict"] = "only the expected outcomes failed: " + ", ".join(m["expected_failures_seen"])
    else:
        m["verdict"] = ("NOT as expected: " + "; ".join(
            ([f"unexpected failures: {', '.join(m['unexpected_failures'])}"] if m["unexpected_failures"] else [])
            + ([f"final checks failed: {', '.join(bad_checks)}"] if bad_checks else [])
            + ([f"before a resume: {'; '.join(m['earlier_safety_problems'])}"] if m["earlier_safety_problems"] else [])))
    m["finished"] = now_utc()
    write_manifest(cfg, m)
    cfg.log(json.dumps({"verdict": m["verdict"], "failed_steps": m["failed_steps"], **fin}, ensure_ascii=False))
    return 0 if not failed and not bad_checks else 1


# ── the §13.2 step list (checklist step 3, in its order) ──────────────────

NAMED = {
    "L3": ["test_subtitles", "test_captions_api", "test_caption_fonts", "test_caption_position",
           "test_ass_writer", "test_cues_from_transcript"],
    "L4": ["test_video_prepare"],
    "I2": ["test_processors_regression", "test_processors_m1_fixes", "test_phase1_closeout"],
    "C1": ["test_image_advanced", "test_image_analysis", "test_image_edit", "test_image_m1", "test_image_plan",
           "test_image_preview", "test_image_security", "test_image_versions"],
    "S8": ["test_historical_projects", "test_m8_recovery"],
}
# the 25 existing suites (tests/e2e/ at 96352a0 without m5_timeline_perf.py). Three of them run at the
# place the checklist names them: caption_drag_live (throwaway server), caption_nav (whisper_base),
# and capture_screens (last). Each runs once.
EXISTING = ["delete_flow_check", "phase2_image_flow", "phase3_m1_flow", "phase3_m2_flow", "phase3_m3_closeout",
            "phase3_m3_flow", "phase3_m4_flow", "phase3_m5_flow", "phase3_m5_ux_flow", "phase3_m6_audio_flow",
            "phase3_m6_audio_review", "phase3_m6_caption_duration", "phase3_m6_caption_lowzoom",
            "phase3_m6_caption_position", "phase3_m6_caption_rows_responsive", "phase3_m6_clip_move",
            "phase3_m6_flow", "phase3_m6_keyboard_a11y", "phase3_m6_s4_ui", "phase3_m6_timeline_scroll",
            "phase3_m7_render_flow", "upload_progress_check"]
M8_OTHER = ["phase3_m8_historical", "m8_s1_signout", "m8_s2_scope_scan", "m8_s3_quick_preview",
            "m8_s5_signin_look", "m8_s7_version_numbering", "m8_s7_version_restore_keyboard"]


def closeout_steps(root: Path) -> List[Step]:
    py = str(root / ".venv" / "Scripts" / "python.exe") if os.name == "nt" else str(root / ".venv/bin/python")
    asr = {"AIKINZ_TEST_ASR": "whisper_base"}
    pt = [py, "-m", "pytest", "-rs", "-q", "-p", "no:cacheprovider", "-o", "faulthandler_timeout=600"]
    e = lambda n: str(root / "tests" / "e2e" / f"{n}.py")
    fe = root / "frontend"
    npx = shutil.which("npx.cmd") or shutil.which("npx") or "npx"
    npm = shutil.which("npm.cmd") or shutil.which("npm") or "npm"
    s = [Step("pytest-1-main", pt + ["tests", "--ignore=tests/test_asr_multilingual.py",
                                     "--ignore=tests/test_transcribe_job.py"], "pytest", env=asr, timeout=7200),
         Step("pytest-2-asr_multilingual", pt + ["tests/test_asr_multilingual.py"], "pytest", env=asr, timeout=3600),
         Step("pytest-3-transcribe_job", pt + ["tests/test_transcribe_job.py"], "pytest", env=asr, timeout=3600)]
    for row, files in NAMED.items():
        s += [Step(f"named-{row}-{t}", pt + [f"tests/{t}.py"], "pytest", env=asr, timeout=1800) for t in files]
    s += [Step("fe-tsc", [npx, "--no-install", "tsc", "-b"], "frontend", cwd=fe, timeout=900),
          Step("fe-oxlint", [npx, "--no-install", "oxlint", "--deny-warnings"], "frontend", cwd=fe, timeout=900),
          Step("fe-vitest", [npx, "--no-install", "vitest", "run"], "frontend", cwd=fe, timeout=1800),
          Step("BUILD-npm-run-build", [npm, "run", "build"], "build", cwd=fe, timeout=1800)]
    s += [Step(f"e2e-{n}", [py, e(n)], "e2e", env=asr) for n in EXISTING]
    s.append(Step("e2e-phase3_m6_caption_drag_live", [py, e("phase3_m6_caption_drag_live"), "--base", "{base}",
                                                       "--label", "m8-final"], "e2e", env=asr, server=True))
    s += [Step("e2e-phase3_m8_full_flow", [py, e("phase3_m8_full_flow"), "--runs", "3"], "e2e", env=asr, timeout=5400),
          Step("e2e-phase3_m8_recovery", [py, e("phase3_m8_recovery")], "e2e", env=asr, timeout=3600),
          Step("e2e-phase3_m8_keyboard_a11y", [py, e("phase3_m8_keyboard_a11y"), "--part", "all"], "e2e", env=asr,
               timeout=3600),
          Step("e2e-phase3_m8_parity", [py, e("phase3_m8_parity")], "e2e", env=asr, timeout=3600)]
    s += [Step(f"e2e-{n}", [py, e(n)], "e2e", env=asr) for n in M8_OTHER]
    s += [Step("e2e-phase3_m6_caption_nav", [py, e("phase3_m6_caption_nav")], "e2e", env=asr),
          Step("perf-m8_perf-headed", [py, e("m8_perf")], "perf", env=asr, timeout=3600, result_file=PERF_RESULT),
          Step("e2e-capture_screens", [py, e("capture_screens")], "e2e", env=asr)]
    return s


def server_cmd(root: Path):
    py = str(root / ".venv" / "Scripts" / "python.exe") if os.name == "nt" else str(root / ".venv/bin/python")

    def make(tmp: Path, port: int):
        env = {"AIKINZ_PORT": str(port), "AIKINZ_DATA_DIR": str(tmp / "data"), "AIKINZ_USERS_DB": str(tmp / "users.db"),
               "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"), "AIKINZ_OUTPUT_DIR": str(tmp / "output"),
               "AIKINZ_GEN_DIR": str(tmp / "gen")}
        return [py, str(root / "web_server.py")], env
    return make


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", action="store_true", help="run (without it: print the plan only)")
    ap.add_argument("--practice", metavar="DIR", help="practice run into DIR, outside the repository")
    ap.add_argument("--resume", metavar="MANIFEST", help="rerun only the steps that did not pass")
    a = ap.parse_args(argv)
    home = Path.home() / ".aikinz"
    out = Path(a.practice).resolve() if a.practice else ROOT / FINAL_DIR
    if a.resume:
        out = Path(a.resume).resolve().parent
    cfg = Config(root=ROOT, out=out, practice=bool(a.practice), steps=closeout_steps(ROOT),
                 owner_files=[ROOT / "aikinz_users.db"], owner_dirs=[home], owner_exclude=("tmp", "models"),
                 models_dir=home / "models",
                 s5_paths=[S5_DIR + f for f in S5_FILES], server_cmd=server_cmd(ROOT),
                 build_dir=ROOT / "static" / "studio", expected_skips=EXPECTED_SKIPS,
                 resume=Path(a.resume).resolve() if a.resume else None, studio_running=studio_processes)
    if not a.run:
        print(f"PLAN ONLY (nothing runs). Output: {cfg.out}. Label: {LABEL_PRACTICE if cfg.practice else LABEL_REAL}")
        for i, s in enumerate(cfg.steps, 1):
            print(f"{i:2}. {s.name}  [{s.kind}, timeout {int(s.timeout)} s{', throwaway server' if s.server else ''}]"
                  f"  env {s.env or {}}\n    {' '.join(s.cmd)}")
        problems = preconditions(cfg)
        print("preconditions:", "OK" if not problems else "; ".join(problems))
        return 0 if not problems else 2
    try:
        return run(cfg)
    except Refused:
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
