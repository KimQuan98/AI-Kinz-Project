"""
M7 measured evidence (PHASE3_PLAN §10 M7): renders generated fixtures through the real pipeline and records the
numbers the acceptance criteria name. The pass/fail tests are tests/test_render_measured.py; this script writes
the measured values for the report.

  * frame accuracy: per case, the largest |shown source frame − exact source position| in source frames;
  * transition: the A-weight of every frame around the span;
  * joins: frame count, missing/duplicate frames, timestamp steps (in 1/90000 s) across 1-second segments;
  * A/V sync: flash-to-beep offset of every second across joins, in ms and frames;
  * loudness: integrated LUFS and true peak at −14 / −16 / −23 targets;
  * cache: segments reused on an unchanged re-render and after a one-clip edit;
  * speed: render time of 20 s at 1080p30 (H.264 standard) on this machine.

Writes docs/screenshots/phase3/m7-render-evidence.json.
Usage:  .venv\\Scripts\\python tests\\render_evidence.py
"""
from __future__ import annotations

import json
import platform
import subprocess
import sys
import tempfile
import time
from fractions import Fraction
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import renderlib as rl  # noqa: E402
import test_render_measured as tm  # noqa: E402
from processors import FFMPEG  # noqa: E402
from studio_api.video import compiler, render  # noqa: E402
from studio_api.video.timebase import time_of  # noqa: E402


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m7evidence_"))
    fx = tm.make_fixtures(tmp)
    out: dict = {"environment": {}, "frame_accuracy": {}, "loudness": {}}
    v = subprocess.run([FFMPEG, "-version"], capture_output=True, text=True).stdout.splitlines()[0]
    out["environment"] = {"ffmpeg": v, "python": platform.python_version(), "os": platform.platform(),
                          "cpu": platform.processor()}
    compiler.FINAL_SEGMENT_S, compiler.MIN_SEGMENT_S = 1, 0          # many joins

    # frame accuracy
    for seq_fps, speed in [((30000, 1001), 1.0), ((30000, 1001), 2.0), ((30000, 1001), 0.5), ((24000, 1001), 1.0),
                           ((30, 1), 1.0)]:
        N, D = seq_fps
        n = 70
        it = tm.vitem(1, tm.C, 0, 7, 0, fps=seq_fps, src_fps=tm.NTSC, speed=speed)
        it["in_us"] = time_of(7, *tm.NTSC)
        it["out_us"] = it["in_us"] + int(round(time_of(n, N, D) * speed))
        p, st = tm.render_doc(fx, tm.mkdoc([[it]], fps=seq_fps), f"ev{N}_{speed}")
        got = rl.decode_all(p)
        src = Fraction(*tm.NTSC)
        errs = [abs(float(idx - (Fraction(it["in_us"], 10**6) + Fraction(k * D, N) * Fraction(speed)) * src))
                for k, (_, idx) in enumerate(got)]
        out["frame_accuracy"][f"{N}/{D} speed {speed}"] = {"frames": len(got), "expected_frames": st["frames"],
                                                          "max_error_source_frames": round(max(errs), 4),
                                                          "segments": st["segments"]}

    # transition
    d = tm.mkdoc([[tm.vitem(1, tm.A, 0, 0, 50), tm.vitem(2, tm.B, 50, 100, 40, tr=10)]])
    p, _ = tm.render_doc(fx, d, "evxf")
    w = tm._weight_of_a(fx, p)
    out["transition"] = {"cut_frame": 50, "d": 10, "span": [45, 55],
                         "a_weight_frames_42_to_57": {k: round(float(w[k]), 3) for k in range(42, 58)}}

    # joins
    it = tm.vitem(1, tm.C, 0, 0, 0, fps=tm.NTSC, src_fps=tm.NTSC)
    it["out_us"] = time_of(251, *tm.NTSC)
    p, st = tm.render_doc(fx, tm.mkdoc([[it]], fps=tm.NTSC), "evjoin")
    got = [i for _, i in rl.decode_all(p)]
    t = render.frame_times(render.subprocess_run, p, tmp)
    out["joins"] = {"segments": st["segments"], "frames": len(got), "missing": sorted(set(range(251)) - set(got)),
                    "duplicates": len(got) - len(set(got)), "pts_steps": sorted({int(x) for x in np.diff(t)})}

    # A/V sync
    N, D = tm.NTSC
    T = lambda f: time_of(f, N, D)  # noqa: E731
    cl = [(0, 0, 90), (90, 150, 240), (210, 60, 150)]
    vv, aa = [], []
    for i, (s, x, y) in enumerate(cl):
        vi = tm.vitem(i, tm.FB, 0, 0, 0, fps=tm.NTSC, src_fps=tm.NTSC, link=f"l_{i}")
        vi.update(start_us=T(s), in_us=T(x), out_us=T(y))
        vv.append(vi)
        aa.append(tm.aitem(i, tm.FB, T(s), T(x), T(y), link=f"l_{i}"))
    p, st = tm.render_doc(fx, tm.mkdoc([vv], [aa], fps=tm.NTSC), "evsync")
    lum = rl.read_gray(p, 32, 18).mean(axis=(1, 2))
    fl = [k * D / N for k in range(len(lum)) if lum[k] > 128 and (k == 0 or lum[k - 1] <= 128)]
    be = rl.onsets(rl.read_audio(p), thresh=0.02)
    off = [round((b - f) * 1000, 2) for f, b in zip(fl, be)]
    out["av_sync"] = {"segments": st["segments"], "flashes": len(fl), "beeps": len(be), "offsets_ms": off,
                      "max_abs_ms": max(abs(x) for x in off), "one_frame_ms": round(1000 * D / N, 2)}

    # loudness
    compiler.FINAL_SEGMENT_S = 60
    for target in ("-14", "-16", "-23"):
        d = tm.mkdoc([[tm.vitem(1, tm.A, 0, 0, 240)]], [[tm.aitem(1, tm.TONE, 0, 0, 8_000_000)]], loudness=target)
        p, _ = tm.render_doc(fx, d, f"evloud{target}")
        m = rl.ebur128(p)
        out["loudness"][target] = {**m, "error_lu": round(m["integrated_lufs"] - float(target), 2)}

    # cache
    compiler.FINAL_SEGMENT_S = 1
    items = [tm.vitem(1, tm.A, 0, 0, 30), tm.vitem(2, tm.B, 30, 0, 30), tm.vitem(3, tm.A, 60, 150, 30),
             tm.vitem(4, tm.B, 90, 150, 30)]
    _, s1 = tm.render_doc(fx, tm.mkdoc([items]), "evc1")
    _, s2 = tm.render_doc(fx, tm.mkdoc([items]), "evc2")
    ed = items[:2] + [dict(items[2], in_us=time_of(200, 30, 1), out_us=time_of(230, 30, 1))] + items[3:]
    _, s3 = tm.render_doc(fx, tm.mkdoc([ed]), "evc3")
    out["cache"] = {"first": [s1["rendered"], s1["reused"]], "unchanged": [s2["rendered"], s2["reused"]],
                    "one_clip_edited": [s3["rendered"], s3["reused"]], "note": "[rendered, reused] segments"}

    # speed: 20 s of 1080p30 (H.264 standard, 60 s segments)
    compiler.FINAL_SEGMENT_S = 60
    src = tmp / "hd.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=20", "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)], check=True)
    HD = "9" * 32
    fx["paths"][HD], fx["shas"][HD] = src, render.file_sha256(src)
    fx["src"][HD] = compiler.Source("video", 1920, 1080, 20_000_000, fps=30.0)
    d = tm.mkdoc([[tm.vitem(1, HD, 0, 0, 600)]], w=1920, h=1080)
    t0 = time.time()
    tm.render_doc(fx, d, "evspeed", {"format": "mp4_h264", "quality": "standard", "captions": "none"})
    el = time.time() - t0
    out["speed"] = {"input": "20 s testsrc2 1920x1080 30 fps", "output": "MP4 H.264 standard 1080p",
                    "seconds": round(el, 1), "x_realtime": round(20 / el, 2)}

    dest = ROOT / "docs" / "screenshots" / "phase3" / "m7-render-evidence.json"
    dest.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
