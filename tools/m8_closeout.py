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
- the worktree is clean;
- the 13 S5 files equal a3d0064;
- m8-final/ does not exist yet (unless resuming its own manifest);
- the date is 2026-12-25 or later (real mode).

After every step:
1. git status. Any change outside docs/screenshots/ (or a staged change) STOPS
   the run, with nothing restored or moved.
2. Every new or changed file is copied to <out>/<step>/<path>, with its
   SHA-256, BEFORE anything is restored.
3. The changed tracked files are restored by exact path, and the new files
   are removed (they are already copied).
4. The worktree must be clean again, and the 13 S5 files must equal a3d0064.
   Otherwise the run STOPS.
5. The manifest is written.

A failing step does not stop the run. A safety problem does.
Owner data (aikinz_users.db, ~/.aikinz, every model file) is fingerprinted
before and after; any change is reported as a failure.

Exit codes: 0 all passed; 1 a step or final check failed; 2 refused to start;
3 stopped for safety.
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
}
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
    build_dir: Optional[Path] = None
    resume: Optional[Path] = None
    expected_skips: Optional[dict] = None             # None: skips are recorded, not judged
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


def changes(cfg: Config) -> List[tuple]:
    """Status entries, without the evidence folder itself."""
    op = out_prefix(cfg)
    return [e for e in status_entries(cfg.root) if not (op and under(e[2], op))]


def s5_ok(cfg: Config) -> bool:
    if not all((cfg.root / p).is_file() for p in cfg.s5_paths):
        return False
    return git(cfg.root, "diff", "--quiet", cfg.s5_commit, "--", *cfg.s5_paths, check=False).returncode == 0


def owner_fingerprint(cfg: Config) -> dict:
    fp = {}
    for p in cfg.owner_files:
        fp[str(p)] = sha256(p) if p.is_file() else None
    for d in cfg.owner_dirs:
        files = [x for x in d.rglob("*") if x.is_file()] if d.is_dir() else []
        fp[f"{d} (files, bytes, newest mtime)"] = [len(files), sum(x.stat().st_size for x in files),
                                                  max((x.stat().st_mtime for x in files), default=0)]
    return fp


def models_fingerprint(cfg: Config) -> Optional[dict]:
    d = cfg.models_dir
    if not d or not d.is_dir():
        return None
    return {x.relative_to(d).as_posix(): [x.stat().st_size, sha256(x)] for x in sorted(d.rglob("*")) if x.is_file()}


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


def parse_result(kind: str, text: str) -> dict:
    r: dict = {}
    if kind == "pytest":
        line = next((l for l in reversed(text.splitlines()) if re.search(r"\d+ (passed|failed|error)", l)), "")
        for k in ("passed", "failed", "skipped", "error", "errors", "deselected"):
            m = re.search(rf"(\d+) {k}\b", line)
            if m:
                r["errors" if k in ("error", "errors") else k] = int(m.group(1))
        r["summary"] = line.strip("= ").strip()
        r["failed_tests"] = re.findall(r"^(?:FAILED|ERROR) (\S+)", text, re.M)
        skips = []
        for m in re.finditer(r"^SKIPPED \[(\d+)\] ([^:]+:\d+): (.*)$", text, re.M):
            skips.append({"count": int(m.group(1)), "where": m.group(2), "reason": m.group(3).strip()})
        r["skips"] = skips
        r["known_open_failures"] = [t for t in r["failed_tests"] if t.replace("\\", "/") in KNOWN_OPEN_FAILURES]
    elif kind in ("e2e", "perf"):
        counts = re.findall(r"(?:^|\s)(\d+)/(\d+)(?=\s|$)", text, re.M)
        if counts:
            r["checks"] = [f"{a}/{b}" for a, b in counts[-5:]]
        ce = re.findall(r"console errors: (\d+)", text)
        if ce:
            r["console_errors"] = sum(int(x) for x in ce)
        j = last_json(text)
        if isinstance(j, dict) and "ok" in j:
            r["ok"] = bool(j["ok"])
        if kind == "perf" and isinstance(j, dict) and isinstance(j.get("gates"), dict):
            g = j["gates"]
            r["failed_gates"] = sorted(k for k, v in g.items() if isinstance(v, dict) and v.get("pass") is False)
            r["gates_checked"] = sum(1 for v in g.values() if isinstance(v, dict) and "pass" in v)
    return r


def step_passed(rec: dict) -> bool:
    if rec.get("hung") or rec.get("exit") != 0:
        return False
    res = rec.get("result", {})
    if res.get("failed") or res.get("errors") or res.get("failed_gates"):
        return False
    if res.get("ok") is False or res.get("console_errors"):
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
    return p


def handle_changes(cfg: Config, step: Step, commit: str) -> dict:
    ch = changes(cfg)
    outside = [e for e in ch if e[0] not in " ?" or not any(under(e[2], a) for a in cfg.allow)]
    if outside:
        raise SafetyStop(f"after {step.name}: changes outside {list(cfg.allow)} or staged; nothing restored: "
                         + ", ".join(f"{e[0]}{e[1]} {e[2]}" for e in outside))
    modified = [e[2] for e in ch if e[0] == " " and e[1] in "MDT"]
    new = [e[2] for e in ch if e[0] == "?"]
    deleted = [e[2] for e in ch if e[0] == " " and e[1] == "D"]
    captured = []
    for p in modified + new:
        src = cfg.root / p
        if not src.is_file():
            continue
        dst = cfg.out / step.name / p
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        h = sha256(dst)
        if h != sha256(src):
            raise SafetyStop(f"after {step.name}: the copy of {p} does not match; nothing restored")
        captured.append({"path": p, "suite": step.name, "sha256": h, "size": dst.stat().st_size,
                         "commit": commit, "timestamp": now_utc(),
                         "kind": "new" if p in new else "overwrote a tracked file",
                         "stored_at": dst.relative_to(cfg.out).as_posix()})
    if modified:
        git(cfg.root, "checkout", "--", *modified)
    for p in new:
        (cfg.root / p).unlink()
    left = changes(cfg)
    if left:
        raise SafetyStop(f"after {step.name}: not clean after restoring: " + ", ".join(e[2] for e in left))
    if not s5_ok(cfg):
        raise SafetyStop(f"after {step.name}: the 13 S5 files no longer equal {cfg.s5_commit}")
    return {"captured": captured, "restored": modified, "removed_after_copy": new, "deleted_then_restored": deleted}


def run_step(cfg: Config, step: Step, logs: Path) -> dict:
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / f"{step.name}.log"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", **step.env}
    cmd = list(step.cmd)
    server = None
    rec = {"name": step.name, "kind": step.kind, "cmd": cmd, "env_overrides": step.env,
           "started": now_utc(), "log": log.name}
    tmp = None
    try:
        if step.server:
            tmp = Path(tempfile.mkdtemp(prefix="aikinz_closeout_server_"))
            port = free_port()
            scmd, senv = cfg.server_cmd(tmp, port)
            slog = open(logs / f"{step.name}.server.log", "w", encoding="utf-8", errors="replace")
            server = subprocess.Popen(scmd, cwd=str(cfg.root), env={**env, **senv}, stdout=slog,
                                      stderr=subprocess.STDOUT)
            for _ in range(240):
                with socket.socket() as s:
                    if s.connect_ex(("127.0.0.1", port)) == 0:
                        break
                time.sleep(0.5)
            cmd = [c.replace("{base}", f"http://127.0.0.1:{port}") for c in cmd]
            rec["cmd"] = cmd
            rec["throwaway_server"] = {"port": port, "data": str(tmp)}
        t0 = time.time()
        with open(log, "w", encoding="utf-8", errors="replace") as f:
            p = subprocess.Popen(cmd, cwd=str(step.cwd or cfg.root), env=env, stdout=f, stderr=subprocess.STDOUT,
                                 start_new_session=(os.name != "nt"))
            try:
                rec["exit"], rec["hung"] = p.wait(timeout=step.timeout), False
            except subprocess.TimeoutExpired:
                kill_tree(p.pid)
                p.wait()
                rec["exit"], rec["hung"] = None, True
        rec["seconds"] = round(time.time() - t0, 1)
    finally:
        if server:
            kill_tree(server.pid)
            server.wait()
            slog.close()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    text = log.read_text(encoding="utf-8", errors="replace")
    rec["result"] = parse_result(step.kind, text)
    rec["tail"] = text.splitlines()[-5:]
    return rec


def write_manifest(cfg: Config, m: dict):
    cfg.out.mkdir(parents=True, exist_ok=True)
    tmp = cfg.out / "manifest.json.tmp"
    tmp.write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, cfg.out / "manifest.json")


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


def run(cfg: Config) -> int:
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
        m.setdefault("resumed", []).append(now_utc())
    else:
        m = {"label": LABEL_PRACTICE if cfg.practice else LABEL_REAL, "commit": commit,
             "started": now_utc(), "started_local": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
             "tool_sha256": sha256(Path(__file__)), "environment": environment(),
             "known_open_failures": KNOWN_OPEN_FAILURES, "expected_skips": cfg.expected_skips,
             "expected_outcomes": EXPECTED_OUTCOMES,
             "owner_data_before": owner_fingerprint(cfg), "models_before": models_fingerprint(cfg),
             "build_dir_before": tree_hash(cfg.build_dir), "steps": []}
    done = {r["name"] for r in m["steps"] if step_passed(r)}
    write_manifest(cfg, m)
    rc = 0
    try:
        for step in cfg.steps:
            if step.name in done:
                cfg.log(f"skip {step.name} (passed in the manifest)")
                continue
            cfg.log(f"[{time.strftime('%H:%M:%S')}] START {step.name}")
            rec = run_step(cfg, step, cfg.out / "logs")
            m["steps"] = [r for r in m["steps"] if r["name"] != step.name] + [rec]
            write_manifest(cfg, m)                     # recorded before the restore, so a stop keeps it
            rec.update(handle_changes(cfg, step, commit))
            rec["passed"] = step_passed(rec)
            write_manifest(cfg, m)
            cfg.log(f"[{time.strftime('%H:%M:%S')}] END {step.name}: exit={rec['exit']} hung={rec['hung']} "
                    f"passed={rec['passed']} captured={len(rec['captured'])}")
    except SafetyStop as e:
        m["stopped"] = str(e)
        m["finished"] = now_utc()
        write_manifest(cfg, m)
        cfg.log(f"STOPPED: {e}")
        return 3
    fin = {"clean_worktree": not changes(cfg), "head_unchanged": head(cfg.root) == commit,
           "s5_13_equal_" + cfg.s5_commit: s5_ok(cfg),
           "owner_data_unchanged": owner_fingerprint(cfg) == m["owner_data_before"],
           "models_unchanged": models_fingerprint(cfg) == m["models_before"],
           "build_dir_identical": tree_hash(cfg.build_dir) == m["build_dir_before"]}
    buckets = skip_buckets(m["steps"])
    fin["skips"] = buckets
    if cfg.expected_skips is not None:
        fin["expected_skips_match"] = (all(buckets[k] == v for k, v in cfg.expected_skips.items())
                                       and not buckets["other"])
    m["final_checks"] = fin
    m["failed_steps"] = [r["name"] for r in m["steps"] if not step_passed(r)]
    m["finished"] = now_utc()
    write_manifest(cfg, m)
    ok = all(v for k, v in fin.items() if isinstance(v, bool))
    if m["failed_steps"] or not ok:
        rc = 1
    cfg.log(json.dumps({"failed_steps": m["failed_steps"], **fin}, ensure_ascii=False))
    return rc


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
          Step("perf-m8_perf-headed", [py, e("m8_perf")], "perf", env=asr, timeout=3600),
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
                 owner_files=[ROOT / "aikinz_users.db", home / "studio.db", home / "studio.db-wal",
                              home / "studio.db-shm", home / "secret_key", home / "presets.json"],
                 owner_dirs=[home / "media", home / "backups", home / "logs"], models_dir=home / "models",
                 s5_paths=[S5_DIR + f for f in S5_FILES], server_cmd=server_cmd(ROOT),
                 build_dir=ROOT / "static" / "studio", expected_skips=EXPECTED_SKIPS, resume=Path(a.resume).resolve() if a.resume else None)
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
