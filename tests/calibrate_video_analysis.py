"""
Calibration run for video analysis (plan §6.1; not part of pytest).

Builds every generated clip in tests/videolib.py, analyses each one directly
(the same analysis code the job runs, with tracked FFmpeg processes), and
prints the measured values next to the thresholds. With --real <file>…, real
recordings are analysed too. Writes docs/screenshots/phase3/m4-calibration-energy.json (or -vad.json).

Usage:
  .venv\\Scripts\\python tests\\calibrate_video_analysis.py [--vad <silero.onnx> | --no-vad] [--real a.mp4 b.mov]
"""
import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from processors import FFMPEG  # noqa: E402
from studio_api.jobs import procs  # noqa: E402
from studio_api.video import analysis, probe, vad  # noqa: E402
import videolib  # noqa: E402


class Ctx:
    """The parts of the job context that analysis uses."""

    def __init__(self, tmp: Path, job_id="calibration"):
        self.tmp_dir, self.job_id = tmp, job_id

    def thread_args(self):
        return ["-threads", "2", "-filter_threads", "2"]

    def progress(self, pct, step=None):
        pass

    def cancelled(self):
        return False

    def ffmpeg_stream(self, args, *, chunk_bytes, on_chunk, total_bytes=None, step=None,
                      progress_span=(0, 100), stderr_file=None):
        return procs.run_ffmpeg_stream(self.job_id, FFMPEG, list(args), chunk_bytes=chunk_bytes,
                                       on_chunk=on_chunk, total_bytes=total_bytes,
                                       stderr_file=str(stderr_file) if stderr_file else None)


def analyse_file(path: Path, tmp: Path, proxy: Path = None) -> dict:
    facts = probe.describe(path)
    work = tmp / ("w_" + path.stem)
    work.mkdir(exist_ok=True)
    return analysis.analyze(Ctx(work), path, proxy, facts, None)


def use_vad(model: str):
    """Point the models directory at a temp copy of the model for this run."""
    from studio_api import models
    d = Path(tempfile.mkdtemp(prefix="aikinz_vad_"))
    shutil.copy(model, d / models.MODELS["silero_vad"].filename)
    models.models_dir = lambda: d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vad")
    ap.add_argument("--no-vad", action="store_true", help="energy-based only, even if Silero is installed")
    ap.add_argument("--real", nargs="*", default=[])
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    if a.vad:
        use_vad(a.vad)
    elif a.no_vad:
        from studio_api import models
        empty = Path(tempfile.mkdtemp(prefix="aikinz_novad_"))
        models.models_dir = lambda: empty
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_calib_"))
    rows, out = [], {"vad": vad.available(), "clips": {}, "real": {}}
    names = a.only or list(videolib.CLIPS)
    for name in names:
        _fn, must, must_not = videolib.CLIPS[name]
        path = videolib.build(name, tmp)
        t = time.perf_counter()
        r = analyse_file(path, tmp)
        dt = time.perf_counter() - t
        got = {f["id"]: f["severity"] for f in r["findings"]}
        ok_must = all(got.get(k) == v for k, v in must.items())
        ok_not = not any(k in got and got[k] in ("major", "minor", "info") and k in must_not for k in got)
        major_unexpected = [k for k, v in got.items() if v == "major" and k not in must]
        passed = ok_must and ok_not and not major_unexpected
        out["clips"][name] = {"passed": passed, "expected": must, "must_not": must_not, "found": got,
                              "measurements": r["measurements"], "seconds": round(dt, 2)}
        rows.append((name, passed, got, r["measurements"]))
        print(f"{'PASS' if passed else 'FAIL'} {name:13s} {dt:5.1f}s  " +
              ", ".join(f"{k}:{v}" for k, v in got.items() if v != "good"))
    for p in a.real:
        p = Path(p)
        t = time.perf_counter()
        r = analyse_file(p, tmp)
        out["real"][p.name] = {"result": r, "seconds": round(time.perf_counter() - t, 2)}
        print(f"REAL {p.name}: {r['summary']['headline']}  " +
              ", ".join(f"{f['id']}:{f['severity']}" for f in r["findings"]))
    dest = ROOT / "docs" / "screenshots" / "phase3" / f"m4-calibration-{'vad' if out['vad'] else 'energy'}.json"
    dest.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    print(f"{sum(1 for r in rows if r[1])}/{len(rows)} generated clips as expected; VAD: {out['vad']}")
    return 0 if all(r[1] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
