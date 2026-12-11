"""
M8 S4 render evidence (PHASE3_M8_PLAN §10, §4.0 "no measurement is invented"): runs the S4 render tests in this
process and writes what they measured, with the outcome and run time of every test, the machine, the FFmpeg
build and the commit.

  tests/test_render_matrix.py    R1–R5, R8 (§10.1, §10.2)
  tests/test_render_parity.py    R6, R7, R9, R13
  tests/test_caption_fonts.py    R11, the burn-in half (the browser half is tests/e2e/phase3_m8_parity.py)

Writes docs/screenshots/phase3/m8-render-evidence.json and the m8-s4-r*.png evidence frames.
Usage:  .venv\\Scripts\\python tests\\m8_render_evidence.py
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots" / "phase3"
FILES = ["tests/test_render_matrix.py", "tests/test_render_parity.py", "tests/test_caption_fonts.py"]


class Outcomes:
    def __init__(self):
        self.tests = {}

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
            self.tests[report.nodeid] = {"outcome": report.outcome, "seconds": round(report.duration, 2)}
            if report.outcome == "failed":
                self.tests[report.nodeid]["failure"] = str(report.longrepr).splitlines()[-1][:400]


def main() -> int:
    import pytest
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["AIKINZ_RENDER_EVIDENCE_DIR"] = str(OUT)
    os.chdir(ROOT)
    sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
    col = Outcomes()
    t0 = time.time()
    code = pytest.main([*FILES, "-q", "-p", "no:cacheprovider", "--no-header"], plugins=[col])
    elapsed = round(time.time() - t0, 1)
    import renderlib as rl
    from processors import FFMPEG
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True,
                                text=True, cwd=ROOT).stdout.strip())
    per_file = {}
    for nid, t in col.tests.items():
        f = nid.split("::")[0]
        per_file.setdefault(f, {"passed": 0, "failed": 0, "seconds": 0.0})
        per_file[f]["passed" if t["outcome"] == "passed" else "failed"] += 1
        per_file[f]["seconds"] = round(per_file[f]["seconds"] + t["seconds"], 1)
    out = {
        "procedure": "pytest " + " ".join(FILES) + " in one process (tests/m8_render_evidence.py); every render through"
                     " render_job.produce with the bundled FFmpeg; generated fixtures only",
        "environment": {"ffmpeg": subprocess.run([FFMPEG, "-version"], capture_output=True, text=True).stdout.splitlines()[0],
                        "python": platform.python_version(), "os": platform.platform(), "cpu": platform.processor(),
                        "commit": head, "tracked_changes_uncommitted": dirty},
        "exit_code": int(code), "run_time_s": elapsed, "per_file": per_file, "tests": col.tests,
        "measured": rl.RESULTS,
    }
    (OUT / "m8-render-evidence.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    print(json.dumps(per_file, indent=1))
    print(f"exit {int(code)}, {elapsed} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
