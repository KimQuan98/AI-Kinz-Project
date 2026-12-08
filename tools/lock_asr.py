"""
Regenerate requirements-asr.lock.txt (PHASE3_M6_PLAN.md §9.1).

    .venv\\Scripts\\python tools\\lock_asr.py            # writes the lock + the recorded report
    .venv\\Scripts\\python tools\\lock_asr.py --check    # regenerate in memory, compare, write nothing

What it does:
  1. `pip freeze` of this venv becomes a constraints file, so every package
     that is already installed is held at its current version.
  2. `pip install --dry-run --ignore-installed --only-binary=:all:` with
     `--report` resolves the COMPLETE closure of the ASR roots (ROOTS below),
     including packages that are already installed, without installing
     anything.
  3. The 14-day rule: every package the lock ADDS to this venv must have been
     uploaded to PyPI at least 14 days before RELEASE_CUTOFF (the date the
     lock was planned). Packages already installed are held at their current
     version by step 1's constraints, so the rule does not choose them; their
     upload dates are still recorded. The upload times come from PyPI's JSON
     API; a younger new file stops the tool.
  4. The lock is written as one `name==version --hash=sha256:<hex>` line per
     package (the exact wheel the resolver chose for this platform), sorted by
     name, with no -r, -e or URL lines, so it is a standalone file that works
     with `pip install --require-hashes --no-deps`.
  5. tests/fixtures/asr_lock_report.json records the resolver's closure (name,
     version, file name, sha256) so tests/test_asr_lock.py can check the lock
     equals it without network access.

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


def canonical(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def resolve(python: str) -> list:
    """[{name, version, filename, sha256}] — the resolver's full closure."""
    with tempfile.TemporaryDirectory() as td:
        freeze = subprocess.run([python, "-m", "pip", "freeze", "--all"], check=True,
                                capture_output=True, text=True).stdout
        cons = Path(td) / "constraints.txt"
        cons.write_text("\n".join(l for l in freeze.splitlines()
                                  if "==" in l and not l.startswith(("-e", "pip=="))) + "\n", encoding="utf-8")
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
    out = subprocess.run([python, "-m", "pip", "freeze", "--all"], check=True,
                         capture_output=True, text=True).stdout
    return {canonical(n): v for n, _, v in (l.partition("==") for l in out.splitlines()) if v}


def check_ages(closure: list, have: dict) -> list:
    """Upload time of each locked file from PyPI; raises if a NEW one is too young."""
    for r in closure:
        r["new"] = have.get(canonical(r["name"])) != r["version"]
        url = f"https://pypi.org/pypi/{canonical(r['name'])}/{r['version']}/json"
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "aikinz-lock"}),
                                    timeout=30) as resp:
            files = json.load(resp)["urls"]
        f = next((f for f in files if f["digests"]["sha256"] == r["sha256"]), None)
        if f is None:
            raise SystemExit(f"{r['name']} {r['version']}: the resolved file is not on PyPI")
        up = dt.datetime.fromisoformat(f["upload_time_iso_8601"].replace("Z", "+00:00"))
        r["uploaded"] = up.date().isoformat()
        if r["new"] and RELEASE_CUTOFF - up < MIN_AGE:
            raise SystemExit(f"{r['name']} {r['version']} was uploaded {up.date()}, "
                             f"less than 14 days before {RELEASE_CUTOFF.date()}")
    return closure


def render(closure: list) -> str:
    head = ["# AI Kinz — optional speech-to-text (ASR) install: the COMPLETE, standalone,",
            "# hash-locked closure (PHASE3_M6_PLAN.md §9.1). Generated by tools/lock_asr.py;",
            "# never edit by hand. Platform: Windows x64, CPython 3.12.",
            "#",
            "#   pip install --require-hashes --only-binary=:all: --no-deps -r requirements-asr.lock.txt",
            "#   pip check",
            "#",
            f"# 14-day rule: every file uploaded at least 14 days before {RELEASE_CUTOFF.date()}.",
            ""]
    return "\n".join(head + [f"{r['name']}=={r['version']} --hash=sha256:{r['sha256']}" for r in closure]) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="compare with the committed files, write nothing")
    ap.add_argument("--python", default=sys.executable)
    a = ap.parse_args()
    have = installed(a.python)
    closure = check_ages(resolve(a.python), have)
    text = render(closure)
    report = {"roots": list(ROOTS), "release_cutoff": RELEASE_CUTOFF.date().isoformat(),
              "platform": "win_amd64 cp312", "closure": closure}
    if a.check:
        same = LOCK.exists() and LOCK.read_text(encoding="utf-8") == text
        print("lock up to date" if same else "lock DIFFERS from a fresh resolve")
        return 0 if same else 1
    LOCK.write_text(text, encoding="utf-8")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {LOCK.name} ({len(closure)} packages) and {REPORT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
