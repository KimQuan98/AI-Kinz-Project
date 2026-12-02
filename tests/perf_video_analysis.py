"""
Analysis performance on a long recording (not part of pytest).

Builds a 16 min 13 s 1920×1080 30 fps clip (the length of the user's real
recording): the camera-style scene from videolib with the speech passage
looped under faint room noise, AAC 48 kHz stereo. Makes its preview copy with
the same FFmpeg settings as video.prepare (processors.make_proxy), then times
analysis with the light lane's thread budget, with and without Silero VAD.

Usage: .venv\\Scripts\\python tests\\perf_video_analysis.py [--vad <silero.onnx>] [--keep <dir>]
"""
import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from processors import VideoProcessor  # noqa: E402
from studio_api import config  # noqa: E402
from studio_api.video import probe  # noqa: E402
import calibrate_video_analysis as cal  # noqa: E402
import videolib  # noqa: E402

LENGTH = 16 * 60 + 13


class LaneCtx(cal.Ctx):
    def thread_args(self):
        n = str(config.LANE_THREADS["light"])
        return ["-threads", n, "-filter_threads", n]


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vad")
    ap.add_argument("--keep")
    a = ap.parse_args()
    d = Path(a.keep) if a.keep else Path(tempfile.mkdtemp(prefix="aikinz_perf_"))
    d.mkdir(parents=True, exist_ok=True)
    t = time.perf_counter()
    src = build(d)
    built_s = time.perf_counter() - t
    proxy = d / "proxy.mp4"
    if not proxy.exists():
        assert VideoProcessor.make_proxy(str(src), str(proxy))
    facts = probe.describe(src)
    res = {"source": {"duration_s": facts["duration_s"], "size_mb": round(src.stat().st_size / 1e6, 1),
                      "video": f"{facts['video']['width']}x{facts['video']['height']} @ {facts['video']['fps']}"},
           "light_lane_threads": config.LANE_THREADS["light"], "build_s": round(built_s, 1), "runs": {}}
    for label, model in (("energy", None), ("silero_vad", a.vad)):
        if label == "silero_vad" and not model:
            continue
        if model:
            cal.use_vad(model)
        work = d / f"work_{label}"
        work.mkdir(exist_ok=True)
        t = time.perf_counter()
        r = cal.analysis.analyze(LaneCtx(work), src, proxy, facts, None)
        res["runs"][label] = {"wall_s": round(time.perf_counter() - t, 1), "timings": r["timings"],
                              "summary": r["summary"],
                              "findings": {f["id"]: f["severity"] for f in r["findings"]},
                              "realtime_factor": round(facts["duration_s"] / max(0.01, time.perf_counter() - t), 1),
                              "result_json_kb": round(len(json.dumps(r)) / 1024, 1)}
        print(label, json.dumps(res["runs"][label], indent=1))
    out = ROOT / "docs" / "screenshots" / "phase3" / "m4-performance.json"
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "runs"}))


if __name__ == "__main__":
    main()
