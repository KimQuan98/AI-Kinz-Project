"""
Regenerate requirements-asr.lock.txt (PHASE3_M6_PLAN.md §9.1; 14-day policy:
PHASE3_M8_PLAN.md §12 step 2).

    .venv\\Scripts\\python tools\\lock_asr.py            # writes the lock + the recorded report
    .venv\\Scripts\\python tools\\lock_asr.py --check    # verify the committed pair, write nothing

What it does:
  1. The baseline is the lock and report committed at HEAD, read with
     `git show` (never the working copy). The tool refuses to run if either
     file differs from HEAD, does not exist at HEAD, or git is unavailable.
  2. `pip freeze` of this venv becomes a constraints file, except for the
     packages named in ROOTS (a root pin may move without being installed
     first); every other installed package is held at its current version.
     `pip install --dry-run --ignore-installed --only-binary=:all:` with
     `--report` resolves the COMPLETE closure of the ASR roots without
     installing anything.
  3. The 14-day rule applies to every NEW ARTIFACT: a locked package whose
     version, selected file name or SHA-256 differs from its baseline entry,
     or which has none. Its file must have been uploaded to PyPI at least 14
     days before RELEASE_CUTOFF, which may not be later than today (UTC).
     The installed environment plays no part in this. The only way past the
     rule is an exact entry in AGE_EXCEPTIONS (package, version, file name and
     SHA-256, with the owner's decision); an entry that matches no new
     artifact stops the tool.
  4. The lock is written as one `name==version --hash=sha256:<hex>` line per
     package (the exact wheel the resolver chose for this platform), sorted by
     name, with no -r, -e or URL lines, so it is a standalone file that works
     with `pip install --require-hashes --no-deps`.
  5. tests/fixtures/asr_lock_report.json records the closure (name, version,
     file name, sha256, upload date, new), the exceptions used, and
     `baseline_commit`: the commit the baseline was read from when this lock
     was generated. Commit the lock and report TOGETHER, in one single-parent
     commit whose parent is exactly baseline_commit.

--check writes nothing and never recomputes baseline_commit. It verifies:
  (1) the artifacts: a fresh resolve gives exactly the committed lock, and
      the committed report's closure, roots, cutoff, platform and exceptions;
  (2) the provenance: the lock and the report were last changed in the same
      commit, which has exactly one parent, equal to baseline_commit;
  (3) the age policy again, against the report at baseline_commit.
The report generated before this policy (no baseline_commit) is accepted only
if its blob is exactly LEGACY_REPORT_BLOB; its artifacts are still verified,
and its lock and report must have been last changed in the same commit.

An upgrade is an explicit regeneration with new ROOTS or a new cutoff, never a
drift. Platform: Windows x64, CPython 3.12 only (other platforms are Untested).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "requirements-asr.lock.txt"
REPORT = ROOT / "tests" / "fixtures" / "asr_lock_report.json"

# The roots of the resolve (plan §9): the engine plus the transitive packages
# whose newest release was younger than 14 days on the cutoff date, pinned
# to the newest release older than that.
ROOTS = (
    "faster-whisper==1.2.1", "av==19.0.2", "tokenizers==0.23.3", "hf-xet==1.8.0",
    "fsspec==2026.9.0", "ctranslate2==4.9.0", "huggingface_hub==2.4.0",
    "PyYAML==6.0.3", "filelock==4.2.11",
    # Core runtime pin (requirements.txt, plan §9.4). No ASR package needs it,
    # so it is a root: the lock lists it at the same version as the core pin.
    "regex==2026.11.15",
)
RELEASE_CUTOFF = dt.datetime(2026, 12, 2, tzinfo=dt.timezone.utc)
MIN_AGE = dt.timedelta(days=14)
PLATFORM = "win_amd64 cp312"

# Exceptions to the 14-day rule (PHASE3_M8_PLAN.md §12 step 2(e)). Each entry
# is a dict with: package, version, filename, sha256, reason, decision (the
# approving owner decision, e.g. "Q4 (B)") and date. It covers only the
# artifact with all four identifying fields equal. None is approved.
AGE_EXCEPTIONS: tuple = ()

# The blob of tests/fixtures/asr_lock_report.json at the accepted M7 baseline
# 96352a0829480ffead3aff02734e92a660853cda, generated before baseline_commit
# existed (§12 step 2(g), legacy report).
LEGACY_REPORT_BLOB = "16b5c19c0396770fb47d7af66f7e751bf096b08b"

IDENT = ("version", "filename", "sha256")
EXCEPTION_FIELDS = ("package", "version", "filename", "sha256", "reason", "decision", "date")


class PolicyError(SystemExit):
    """The tool stops: a policy or provenance rule is not met."""


def canonical(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def utc_today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


# -- git ---------------------------------------------------------------------
def _rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def _git(*args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True)
    except FileNotFoundError:
        raise PolicyError("git is not available: the baseline must be read from the committed HEAD")


def _git_out(*args: str) -> str:
    r = _git(*args)
    if r.returncode:
        raise PolicyError(f"git {' '.join(args)} failed: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout.decode("utf-8")


def require_clean() -> None:
    """The working copy of the lock and the report must equal HEAD (§12 step 2(a))."""
    for p in (LOCK, REPORT):
        if _git("cat-file", "-e", f"HEAD:{_rel(p)}").returncode:
            raise PolicyError(f"{_rel(p)} does not exist at HEAD: there is no committed baseline")
    r = _git("diff", "--quiet", "HEAD", "--", _rel(LOCK), _rel(REPORT))
    if r.returncode == 1:
        raise PolicyError(f"{_rel(LOCK)} or {_rel(REPORT)} differs from HEAD: "
                          "commit or restore them first (the baseline is the committed HEAD)")
    if r.returncode:
        raise PolicyError(f"git diff failed: {r.stderr.decode('utf-8', 'replace').strip()}")


def show(commit: str, path: Path) -> str:
    return _git_out("show", f"{commit}:{_rel(path)}").replace("\r\n", "\n")


def baseline_report(commit: str = "HEAD") -> dict:
    """The report as committed at `commit`, read with git show (never the working copy)."""
    return json.loads(show(commit, REPORT))


def head_commit() -> str:
    return _git_out("rev-parse", "HEAD").strip()


# -- the resolve -------------------------------------------------------------
def resolve(python: str) -> list:
    """[{name, version, filename, sha256}] — the resolver's full closure."""
    roots = {canonical(r.split("==", 1)[0]) for r in ROOTS}
    with tempfile.TemporaryDirectory() as td:
        freeze = subprocess.run([python, "-m", "pip", "freeze", "--all"], check=True,
                                capture_output=True, text=True).stdout
        cons = Path(td) / "constraints.txt"
        # Roots override the frozen constraint (§12 step 2(c)).
        cons.write_text("\n".join(l for l in freeze.splitlines()
                                  if "==" in l and not l.startswith(("-e", "pip=="))
                                  and canonical(l.split("==", 1)[0]) not in roots) + "\n", encoding="utf-8")
        rep = Path(td) / "report.json"
        subprocess.run([python, "-m", "pip", "install", "--dry-run", "--ignore-installed",
                        "--only-binary=:all:", "--quiet", "-c", str(cons), "--report", str(rep), *ROOTS],
                       check=True)
        data = json.loads(rep.read_text(encoding="utf-8"))
    out = []
    for item in data["install"]:
        meta, info = item["metadata"], item["download_info"]
        hashes = info.get("archive_info", {}).get("hashes") or {}
        sha = hashes.get("sha256")
        if not sha:
            h = info.get("archive_info", {}).get("hash", "")
            sha = h.split("=", 1)[1] if h.startswith("sha256=") else None
        if not sha:
            raise SystemExit(f"no sha256 for {meta['name']}")
        out.append({"name": meta["name"], "version": meta["version"],
                    "filename": info["url"].rsplit("/", 1)[-1], "sha256": sha})
    return sorted(out, key=lambda r: canonical(r["name"]))


def installed(python: str) -> dict:
    """pip freeze of the venv. Recorded for information only: it never decides the age rule."""
    out = subprocess.run([python, "-m", "pip", "freeze", "--all"], check=True,
                         capture_output=True, text=True).stdout
    return {canonical(n): v for n, _, v in (l.partition("==") for l in out.splitlines()) if v}


# -- the 14-day policy ---------------------------------------------------------
def check_cutoff(cutoff: dt.datetime, today: dt.date) -> None:
    if cutoff.date() > today:
        raise PolicyError(f"RELEASE_CUTOFF {cutoff.date()} is later than today ({today}, UTC): "
                          "a future cutoff is refused")


def upload_time(r: dict) -> dt.datetime:
    url = f"https://pypi.org/pypi/{canonical(r['name'])}/{r['version']}/json"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "aikinz-lock"}),
                                timeout=30) as resp:
        files = json.load(resp)["urls"]
    f = next((f for f in files if f["digests"]["sha256"] == r["sha256"]), None)
    if f is None:
        raise PolicyError(f"{r['name']} {r['version']}: the resolved file is not on PyPI")
    return dt.datetime.fromisoformat(f["upload_time_iso_8601"].replace("Z", "+00:00"))


def new_artifacts(closure: list, base_closure: list) -> set:
    """Canonical names whose version, file name or SHA-256 differs from the baseline (or is absent)."""
    base = {canonical(r["name"]): tuple(r[k] for k in IDENT) for r in base_closure}
    return {canonical(r["name"]) for r in closure if base.get(canonical(r["name"])) != tuple(r[k] for k in IDENT)}


def _matches(e: dict, r: dict) -> bool:
    return (canonical(e["package"]) == canonical(r["name"])
            and all(e[k] == r[k] for k in IDENT))


def apply_age_policy(closure: list, base_closure: list, cutoff: dt.datetime, exceptions) -> None:
    """Record upload dates; stop on a young new artifact without an exact exception, or a stale exception."""
    for e in exceptions:
        missing = [k for k in EXCEPTION_FIELDS if not e.get(k)]
        if missing:
            raise PolicyError(f"AGE_EXCEPTIONS entry for {e.get('package')!r} lacks {', '.join(missing)}")
    new = new_artifacts(closure, base_closure)
    young = []
    for r in closure:
        up = upload_time(r)
        r["new"] = canonical(r["name"]) in new
        r["uploaded"] = up.date().isoformat()
        if r["new"] and cutoff - up < MIN_AGE:
            if not any(_matches(e, r) for e in exceptions):
                young.append(f"{r['name']} {r['version']} ({r['filename']}) was uploaded {up.date()}, "
                             f"less than 14 days before {cutoff.date()}")
    stale = [e for e in exceptions
             if not any(_matches(e, r) for r in closure if canonical(r["name"]) in new)]
    if stale:
        raise PolicyError("stale AGE_EXCEPTIONS entry (matches no new artifact): "
                          + "; ".join(f"{e['package']} {e['version']} {e['filename']}" for e in stale))
    if young:
        raise PolicyError("14-day rule: " + "; ".join(young))


def render(closure: list, exceptions=(), baseline_commit: str | None = None) -> str:
    head = ["# AI Kinz — optional speech-to-text (ASR) install: the COMPLETE, standalone,",
            "# hash-locked closure (PHASE3_M6_PLAN.md §9.1). Generated by tools/lock_asr.py;",
            "# never edit by hand. Platform: Windows x64, CPython 3.12.",
            "#",
            "#   pip install --require-hashes --only-binary=:all: --no-deps -r requirements-asr.lock.txt",
            "#   pip check",
            "#",
            f"# 14-day rule: every file uploaded at least 14 days before {RELEASE_CUTOFF.date()}."]
    if baseline_commit:
        # Provenance in the lock as well as the report, so every generation
        # changes both files and they are committed together (§12 step 2(g)).
        head.append(f"# Generated from the lock and report committed at {baseline_commit}.")
    for e in exceptions:
        head.append(f"# 14-day exception: {e['package']}=={e['version']} {e['filename']} "
                    f"sha256:{e['sha256']} ({e['decision']}, {e['date']}): {e['reason']}")
    head.append("")
    return "\n".join(head + [f"{r['name']}=={r['version']} --hash=sha256:{r['sha256']}" for r in closure]) + "\n"


# -- provenance (--check) -----------------------------------------------------
def _last_commit(p: Path) -> str:
    return _git_out("log", "-1", "--format=%H", "--", _rel(p)).strip()


def provenance_failures() -> list:
    """Point 2 of --check, offline: who last changed the committed pair, and from which baseline."""
    fails = []
    rep = baseline_report("HEAD")
    lock_c, rep_c = _last_commit(LOCK), _last_commit(REPORT)
    if not lock_c or lock_c != rep_c:
        fails.append(f"the lock (last changed in {lock_c[:12] or 'no commit'}) and the report "
                     f"({rep_c[:12] or 'no commit'}) were not last changed in the same commit: "
                     "regenerate and commit them together")
    base = rep.get("baseline_commit")
    if base is None:
        blob = _git_out("rev-parse", f"HEAD:{_rel(REPORT)}").strip()
        if blob != LEGACY_REPORT_BLOB:
            fails.append(f"the report has no baseline_commit and is not the legacy report "
                         f"(blob {blob[:12]}, expected {LEGACY_REPORT_BLOB[:12]})")
        return fails
    if lock_c and lock_c == rep_c:
        parents = _git_out("rev-list", "--parents", "-n", "1", lock_c).split()[1:]
        if parents != [base]:
            fails.append(f"the pair commit {lock_c[:12]} has parent(s) {[p[:12] for p in parents]}, "
                         f"not exactly baseline_commit {base[:12]}")
    return fails


def check(python: str) -> list:
    fails = []
    rep = baseline_report("HEAD")
    lock_text = show("HEAD", LOCK)
    closure = resolve(python)
    # (1) the artifacts
    if render(closure, AGE_EXCEPTIONS, rep.get("baseline_commit")) != lock_text:
        fails.append("the committed lock differs from a fresh resolve")
    fresh = {canonical(r["name"]): (r["name"], *(r[k] for k in IDENT)) for r in closure}
    committed = {canonical(r["name"]): (r["name"], *(r[k] for k in IDENT)) for r in rep.get("closure", [])}
    if fresh != committed:
        differ = sorted(n for n in set(fresh) | set(committed) if fresh.get(n) != committed.get(n))
        fails.append("the committed report's closure differs from a fresh resolve: " + ", ".join(differ))
    for key, want in (("roots", list(ROOTS)), ("release_cutoff", RELEASE_CUTOFF.date().isoformat()),
                      ("platform", PLATFORM), ("age_exceptions", [dict(e) for e in AGE_EXCEPTIONS])):
        got = rep.get(key, [] if key == "age_exceptions" else None)
        if got != want:
            fails.append(f"report {key} {got!r} != the tool's {want!r}")
    # (2) the provenance
    fails += provenance_failures()
    # (3) the age policy, against the report at baseline_commit
    base = rep.get("baseline_commit")
    if base is not None and not fails:
        try:
            cutoff = dt.datetime.fromisoformat(rep["release_cutoff"]).replace(tzinfo=dt.timezone.utc)
            check_cutoff(cutoff, utc_today())
            apply_age_policy([{k: r[k] for k in ("name", *IDENT)} for r in rep["closure"]],
                             baseline_report(base)["closure"], cutoff, AGE_EXCEPTIONS)
        except PolicyError as e:
            fails.append(str(e.code))
    return fails


def generate(python: str) -> int:
    base_commit = head_commit()
    base = baseline_report(base_commit)
    closure = resolve(python)
    apply_age_policy(closure, base["closure"], RELEASE_CUTOFF, AGE_EXCEPTIONS)
    report = {"roots": list(ROOTS), "release_cutoff": RELEASE_CUTOFF.date().isoformat(),
              "platform": PLATFORM, "baseline_commit": base_commit,
              "age_exceptions": [dict(e) for e in AGE_EXCEPTIONS], "closure": closure}
    LOCK.write_text(render(closure, AGE_EXCEPTIONS, base_commit), encoding="utf-8", newline="\n")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    moved = sorted(new_artifacts(closure, base["closure"]))
    print(f"wrote {LOCK.name} ({len(closure)} packages) and {_rel(REPORT)}; "
          f"baseline_commit {base_commit}; new artifacts: {', '.join(moved) or 'none'}.\n"
          f"Commit both files together, in one commit whose parent is {base_commit[:12]}, "
          "then run --check.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="verify the committed pair, write nothing")
    ap.add_argument("--python", default=sys.executable)
    a = ap.parse_args()
    require_clean()
    check_cutoff(RELEASE_CUTOFF, utc_today())
    if a.check:
        fails = check(a.python)
        for f in fails:
            print("FAIL:", f)
        print("lock verified" if not fails else "lock check FAILED")
        return 0 if not fails else 1
    return generate(a.python)


if __name__ == "__main__":
    raise SystemExit(main())
