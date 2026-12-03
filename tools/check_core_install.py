"""
Clean-installation check for captions without speech-to-text
(PHASE3_M6_PLAN.md §10.2; run once per release, in S2 and S5, and reported).

    .venv/Scripts/python tools/check_core_install.py [--keep]

1. Creates a fresh venv in a temporary folder (with the same Python).
2. Installs `regex` hash-checked from tools/regex.hash.txt
   (pip --require-hashes --only-binary=:all: --no-deps), then requirements.txt
   only (regex is then already satisfied, so the hashed wheel is the one used).
3. Runs `pip check`, confirms that none of the ASR packages is importable,
   and records `pip freeze`.
4. Runs tests/test_captions_core_only.py's core-only interpreter check with
   the fresh venv's Python.

Prints a JSON summary; exit code 0 only if every step passed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
ASR = ["faster_whisper", "ctranslate2", "av", "tokenizers", "huggingface_hub", "whisper", "torch"]


def run(args, **kw):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)
    if r.returncode != 0:
        raise SystemExit(f"FAILED: {' '.join(map(str, args))}\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
    return r.stdout


def main() -> int:
    keep = "--keep" in sys.argv
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_coreenv_"))
    t0 = time.time()
    summary = {"venv": str(tmp / "venv"), "python": sys.version.split()[0]}
    try:
        run([sys.executable, "-m", "venv", str(tmp / "venv")])
        py = str(tmp / "venv" / ("Scripts" if sys.platform == "win32" else "bin") / "python")
        run([py, "-m", "pip", "install", "-q", "--require-hashes", "--only-binary=:all:", "--no-deps",
             "-r", str(ROOT / "tools" / "regex.hash.txt")])
        run([py, "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements.txt")])
        summary["pip_check"] = run([py, "-m", "pip", "check"]).strip()
        probe = ("import importlib.util, json, sys; "
                 f"print(json.dumps({{m: importlib.util.find_spec(m) is not None for m in {ASR!r}}}))")
        present = json.loads(run([py, "-c", probe]).strip().splitlines()[-1])
        summary["asr_packages_present"] = [m for m, ok in present.items() if ok]
        freeze = run([py, "-m", "pip", "freeze"]).split()
        summary["pip_freeze"] = freeze
        summary["regex"] = next((ln for ln in freeze if ln.lower().startswith("regex==")), None)
        from test_captions_core_only import check, run_core_only
        out = run_core_only(py, tmp)
        check(out)
        summary["core_only_test"] = out
        summary["ok"] = not summary["asr_packages_present"] and summary["regex"] == "regex==2026.11.15"
    finally:
        summary["seconds"] = round(time.time() - t0, 1)
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps(summary, indent=1))
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
