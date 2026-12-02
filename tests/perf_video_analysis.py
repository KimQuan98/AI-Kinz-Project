"""
Analysis performance and peak memory on long recordings (not part of pytest).

Builds a 16 min 13 s 1920×1080 30 fps clip (the length of the user's real
recording): the camera-style scene from videolib with the speech passage
looped under faint room noise, AAC 48 kHz stereo. Makes its preview copy with
the same FFmpeg settings as video.prepare (processors.make_proxy). Longer
recordings (--hours) are that clip and its preview copy repeated with stream
copy (concat demuxer), so they decode like one long file.

Each analysis runs in a fresh Python process with the light lane's thread
budget, so its peak memory is its own. Recorded per run (Windows
GetProcessMemoryInfo): the Python process's peak working set and peak private
bytes (commit), its working set and private bytes just before analysis (after
the analysis modules are imported; OpenCV and onnxruntime load lazily during
analysis, so they are not in this baseline), and the peak working
set of every FFmpeg process the analysis started. Temporary disk (logs, PCM)
is measured too.

Usage: .venv\\Scripts\\python tests\\perf_video_analysis.py [--vad <silero.onnx>] [--keep <dir>]
                                                     [--hours 0.27 1 4] [--out m4-performance.json]
"""
import argparse
import ctypes
import json
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from processors import FFMPEG, VideoProcessor  # noqa: E402
from studio_api import config  # noqa: E402
from studio_api.video import probe  # noqa: E402
import videolib  # noqa: E402

LENGTH = 16 * 60 + 13
MB = 1024 * 1024


# ── Windows process memory ────────────────────────────────────────────────

class _PMC(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]


def mem(handle=None) -> _PMC:
    pmc = _PMC()
    pmc.cb = ctypes.sizeof(pmc)
    h = handle if handle is not None else ctypes.windll.kernel32.GetCurrentProcess()
    ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(h), ctypes.byref(pmc), pmc.cb)
    return pmc


class FfmpegPeaks:
    """Polls the job's registered FFmpeg processes; their peak working set is a
    running maximum kept by Windows, so polling only has to see each process."""

    def __init__(self):
        from studio_api.jobs import procs
        self.procs, self.peaks, self.stop = procs, {}, False
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def run(self):
        while not self.stop:
            with self.procs._lock:
                ps = [p for s in self.procs._procs.values() for p in s]
            for p in ps:
                try:
                    self.peaks[p.pid] = max(self.peaks.get(p.pid, 0), mem(int(p._handle)).PeakWorkingSetSize)
                except Exception:
                    pass
            time.sleep(0.05)

    def done(self):
        self.stop = True
        self.t.join()
        return sorted(round(v / MB) for v in self.peaks.values())


# ── one analysis in this process (child mode) ──────────────────────────────

def child(src: Path, proxy: Path, work: Path, model: str) -> dict:
    import calibrate_video_analysis as cal
    from studio_api.video import analysis

    class LaneCtx(cal.Ctx):
        def thread_args(self):
            n = str(config.LANE_THREADS["light"])
            return ["-threads", n, "-filter_threads", n]

    if model:
        cal.use_vad(model)
    else:                                         # energy-based even if Silero is installed
        from studio_api import models
        empty = Path(tempfile.mkdtemp(prefix="aikinz_novad_"))
        models.models_dir = lambda: empty
    facts = probe.describe(src)
    base = mem()
    work.mkdir(parents=True, exist_ok=True)
    disk = {"peak_mb": 0.0}

    def watch_disk():
        while not stop_disk:
            try:
                disk["peak_mb"] = max(disk["peak_mb"], sum(f.stat().st_size for f in work.iterdir()) / MB)
            except OSError:
                pass
            time.sleep(0.2)
    stop_disk = False
    td = threading.Thread(target=watch_disk, daemon=True)
    td.start()
    ff = FfmpegPeaks()
    t = time.perf_counter()
    r = analysis.analyze(LaneCtx(work), src, proxy, facts, None)
    wall = time.perf_counter() - t
    ffp = ff.done()
    stop_disk = True
    td.join()
    end = mem()
    return {"duration_s": facts["duration_s"], "wall_s": round(wall, 1),
            "realtime_factor": round(facts["duration_s"] / wall, 1), "timings": r["timings"],
            "speech_engine": r["speech_engine"],
            "findings": {f["id"]: f["severity"] for f in r["findings"]},
            "result_json_kb": round(len(json.dumps(r)) / 1024, 1),
            "python_before_analysis_mb": round(base.WorkingSetSize / MB),
            "python_before_analysis_private_mb": round(base.PagefileUsage / MB),
            "python_peak_working_set_mb": round(end.PeakWorkingSetSize / MB),
            "python_peak_private_mb": round(end.PeakPagefileUsage / MB),
            "ffmpeg_peak_working_set_mb": ffp,
            "temp_disk_peak_mb": round(disk["peak_mb"], 1)}


# ── building the recordings ───────────────────────────────────────────────

def build(d: Path) -> Path:
    out = d / "long_1080p.mp4"
    if out.exists():
        return out
    scene = videolib.scene_png(d)
    videolib.ff("-loop", "1", "-framerate", "30", "-t", str(LENGTH), "-i", str(scene),
                "-f", "lavfi", "-i", f"testsrc2=s=200x150:r=30:d={LENGTH}",
                "-stream_loop", "-1", "-i", str(videolib.SPEECH),
                "-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.0006:d={LENGTH}:r=48000",
                "-filter_complex", "[0:v][1:v]overlay=x='300+mod(t*25\\,1000)':y=520:shortest=1,noise=alls=6:allf=t,"
                "scale=1920:1080,format=yuv420p[v];[2:a]aresample=48000,volume=-3dB,atrim=duration=" + str(LENGTH)
                + "[sp];[sp][3:a]amix=inputs=2:normalize=0,aformat=channel_layouts=stereo[a]",
                "-map", "[v]", "-map", "[a]", "-t", str(LENGTH), "-c:v", "libx264", "-preset", "ultrafast",
                "-crf", "28", "-c:a", "aac", "-b:a", "128k", str(out))
    return out


def repeat(src: Path, n: int, out: Path) -> Path:
    if out.exists():
        return out
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{src.as_posix()}'\n" for _ in range(n)), encoding="utf-8")
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(out)], check=True)
    return out


def recording(d: Path, hours: float):
    src = build(d)
    proxy = d / "proxy.mp4"
    if not proxy.exists():
        assert VideoProcessor.make_proxy(str(src), str(proxy))
    n = max(1, round(hours * 3600 / LENGTH))
    if n == 1:
        return src, proxy
    return repeat(src, n, d / f"long_x{n}.mp4"), repeat(proxy, n, d / f"proxy_x{n}.mp4")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vad")
    ap.add_argument("--keep")
    ap.add_argument("--hours", nargs="*", type=float, default=[LENGTH / 3600])
    ap.add_argument("--out", default="m4-performance.json")
    ap.add_argument("--child", nargs=4, metavar=("SRC", "PROXY", "WORK", "MODEL"), help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.child:
        s, p, w, m = a.child
        print("RESULT " + json.dumps(child(Path(s), Path(p), Path(w), m if m != "-" else "")))
        return
    d = Path(a.keep) if a.keep else Path(tempfile.mkdtemp(prefix="aikinz_perf_"))
    d.mkdir(parents=True, exist_ok=True)
    res = {"light_lane_threads": config.LANE_THREADS["light"], "runs": []}
    for h in a.hours:
        src, proxy = recording(d, h)
        facts = probe.describe(src)
        for label, model in (("energy", None), ("silero_vad", a.vad)):
            if label == "silero_vad" and not model:
                continue
            work = d / f"work_{src.stem}_{label}"
            out = subprocess.run([sys.executable, __file__, "--child", str(src), str(proxy), str(work), model or "-"],
                                 capture_output=True, text=True, cwd=str(ROOT))
            line = next((x for x in out.stdout.splitlines() if x.startswith("RESULT ")), None)
            if not line:
                print(out.stdout[-2000:], out.stderr[-4000:])
                raise SystemExit(f"{label} on {src.name} failed")
            run = {"recording": f"{facts['duration_s'] / 3600:.2f} h", "source_mb": round(src.stat().st_size / MB),
                   "video": f"{facts['video']['width']}x{facts['video']['height']} @ {facts['video']['fps']}",
                   "mode": label, **json.loads(line[7:])}
            res["runs"].append(run)
            print(json.dumps({k: v for k, v in run.items() if k != "findings"}))
    dest = ROOT / "docs" / "screenshots" / "phase3" / a.out
    dest.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print("wrote", dest)


if __name__ == "__main__":
    main()
