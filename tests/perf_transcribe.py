"""
Transcription benchmark (PHASE3_M6_PLAN.md §2.4, §10.5) — not part of pytest;
reported, not gated.

Runs the REAL video.transcribe handler (FFmpeg decode → transcription child
process → merge) with a minimal job context, on SAPI speech fixtures
(tests/speechlib.py, never committed):

  * the 10-minute fixture with pauses (the gate fixture) for every installed
    model in Standard and Fast quality
  * whisper_base on 60 minutes (the fixture repeated 6×)
  * whisper_tiny on 4 hours (repeated 24×) when --hours4 is given

Recorded per run: wall time, real-time factor (wall / audio), the child's
peak working set (it reports its own: a venv's python.exe is a launcher),
the largest temporary disk use (the 16 kHz PCM), the word count and the
uncertain boundaries. The environment (CPU, threads, versions) is recorded
too. Models are read from ~/.aikinz/models (or AIKINZ_TEST_ASR_MODELS).

Usage: .venv\\Scripts\\python tests\\perf_transcribe.py [--models whisper_tiny whisper_base whisper_small]
                                                [--hours4] [--out s4-performance.json]
"""
import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from processors import FFMPEG  # noqa: E402
from studio_api import config, models  # noqa: E402
from studio_api.video import asr, transcribe as tr  # noqa: E402
import speechlib  # noqa: E402

REAL_MODELS = Path(os.environ.get("AIKINZ_TEST_ASR_MODELS") or (Path.home() / ".aikinz" / "models"))


class Ctx:
    """The parts of JobContext the handler uses."""

    def __init__(self, src: Path, params: dict, tmp: Path):
        self.job_id = f"perf-{time.time_ns()}"
        self.config = {"params": params, "request_key": tr.request_key(params)}
        self.tmp_dir = tmp
        self.threads = config.LANE_THREADS["heavy"]
        self._src = src
        self._t0 = time.monotonic()

    def input_items(self):
        return [("perf", self._src)]

    def thread_args(self):
        return ["-threads", str(self.threads), "-filter_threads", str(self.threads)]

    def ffmpeg(self, args, duration_s=None, step=None, progress_span=(0.0, 100.0)):
        subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *args], check=True)

    def progress(self, *_a, **_k):
        pass

    def cancelled(self):
        return False

    def log(self, _msg):
        pass

    def remaining_s(self):
        return 6 * 3600


def dir_size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def run(src: Path, model: str, quality: str) -> dict:
    params = tr.request_params("perf", "faster-whisper", model, "auto", quality, True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz-perf-asr-"))
    peak_disk = [0]
    stop = threading.Event()

    def watch():
        while not stop.wait(0.5):
            try:
                peak_disk[0] = max(peak_disk[0], dir_size(tmp))
            except OSError:
                pass
    t = threading.Thread(target=watch, daemon=True)
    t.start()
    t0 = time.monotonic()
    try:
        out = tr._handler(Ctx(src, params, tmp))
    finally:
        stop.set()
        t.join()
        peak_disk[0] = max(peak_disk[0], dir_size(tmp) if tmp.exists() else 0)
        shutil.rmtree(tmp, ignore_errors=True)
    wall = time.monotonic() - t0
    r = out["result"]
    return {"model": model, "quality": quality, "audio_s": r["duration_s"], "wall_s": round(wall, 1),
            "rtf": round(wall / r["duration_s"], 4), "load_s": r["stats"]["child"].get("load_s"),
            "peak_rss_mb": r["stats"]["peak_rss_mb"], "temp_disk_mb": round(peak_disk[0] / (1 << 20), 1),
            "temp_disk_mb_per_hour": round(peak_disk[0] / (1 << 20) / (r["duration_s"] / 3600), 1),
            "words": r["stats"]["words"], "blocks": len(r["blocks"]),
            "uncertain_boundaries": r["summary"]["uncertain_boundaries"], "language": r["language"]}


def repeated(base: Path, n: int, out: Path) -> Path:
    if not out.exists():
        speechlib.concat_wavs([base] * n, out)
    return out


def environment() -> dict:
    import ctranslate2
    return {"os": platform.platform(), "cpu": platform.processor(), "logical_cpus": os.cpu_count(),
            "heavy_lane_threads": config.LANE_THREADS["heavy"], "python": platform.python_version(),
            "versions": asr.faster_whisper_status()["versions"], "compute_type": "int8",
            "ctranslate2_cuda_devices": ctranslate2.get_cuda_device_count()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="*", default=list(models.BUNDLES))
    ap.add_argument("--hours4", action="store_true")
    ap.add_argument("--out", default="s4-performance.json")
    a = ap.parse_args()
    models.models_dir = lambda: REAL_MODELS                      # read-only use of the installed models
    st = asr.faster_whisper_status()
    if not st["tested_combination"]:
        sys.exit(st["reason"])
    ten, _truth = speechlib.synthesize(speechlib.script_with_pauses(10, seed=1))
    work = Path(tempfile.gettempdir()) / "aikinz_speech_fixtures"
    rows = []
    for m in a.models:
        if not models.is_bundle_installed(m):
            print(f"skip {m}: not installed in {REAL_MODELS}", flush=True)
            continue
        for q in ("standard", "fast"):
            rows.append(run(ten, m, q))
            print(json.dumps(rows[-1]), flush=True)
    if "whisper_base" in a.models and models.is_bundle_installed("whisper_base"):
        rows.append(run(repeated(ten, 6, work / "perf_60min.wav"), "whisper_base", "standard"))
        print(json.dumps(rows[-1]), flush=True)
    if a.hours4 and models.is_bundle_installed("whisper_tiny"):
        rows.append(run(repeated(ten, 24, work / "perf_4h.wav"), "whisper_tiny", "standard"))
        print(json.dumps(rows[-1]), flush=True)
    rep = {"environment": environment(), "runs": rows}
    Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(json.dumps(rep["environment"], indent=1))


if __name__ == "__main__":
    main()
