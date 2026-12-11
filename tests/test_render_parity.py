"""M8 S4: frame accuracy late in 4 hours, A/V sync, rendered preview / export parity and audio peaks
(PHASE3_M8_PLAN §10.1 R6, R7, R9, R13; checklist H6, H7, H11, H15).

Real pipeline (render_job.produce) with the bundled FFmpeg; generated fixtures only. The pass conditions are
the plan's, unchanged:

  R6   a 4-hour sparse sequence, a range near the end: exact frame numbers at 3:59:50;
  R7   flash and beep at the start, the middle and the end of a 4-hour sequence, and after a 1.5× speed
       change: ≤ 1 frame;
  R9   one range with a caption (bold, positioned), a look, a transform, a transition and two audio clips,
       rendered as the rendered preview and as an MP4 export: every decoded frame within PSNR ≥ 45 dB, the
       caption's bounding box within 2 px, the audio correlating ≥ 0.999 at the same offset. Quick preview is
       not claimed (Partial by design);
  R13  a loud mix (3 clips at +6 dB) through the existing limiter: true peak ≤ −1 dBTP (as test_audiograph.py)
       in the WAV and in each lossy format's decode; loudness as set.

Each document is validated by timeline.validate_timeline before it is rendered. Measured values are kept with
renderlib.record and written by tests/m8_render_evidence.py (frames only when AIKINZ_RENDER_EVIDENCE_DIR names a
folder). Testing123.mp4 is never read.
"""
from __future__ import annotations

import dataclasses
import os
from pathlib import Path

import numpy as np
import pytest

import renderlib as rl
import test_render_measured as tm
from studio_api.video import audiograph, render, timeline
from studio_api.video.timebase import frame_of, time_of

EVIDENCE_DIR = os.environ.get("AIKINZ_RENDER_EVIDENCE_DIR")
LOUD = "f" * 31 + "0"
HOUR = 3600 * 1_000_000


@pytest.fixture(scope="module")
def px(tmp_path_factory):
    d = tmp_path_factory.mktemp("m8s4p")
    fx = tm.make_fixtures(d)
    # test_render_measured gives source C (600 frames at 29.97) duration_us = int(600 * 1001 / 30) = 20,020: that
    # is milliseconds. The compiler does not read it; validate_timeline does, so the true 20.02 s is used here.
    fx["src"][tm.C] = dataclasses.replace(fx["src"][tm.C], duration_us=time_of(600, *tm.NTSC))
    sr = 48000
    t = np.arange(4 * sr) / sr
    x = (0.45 * np.sin(2 * np.pi * 110 * t) + 0.3 * np.sin(2 * np.pi * 440 * t + 1) + 0.2 * np.sin(
        2 * np.pi * 1700 * t + 2)) * (0.8 + 0.2 * np.sin(2 * np.pi * 2 * t))
    x = 0.9 * x / np.abs(x).max()                                 # peaks at −0.9 dBFS before any gain
    fx["paths"][LOUD] = rl.write_wav(d / "loud.wav", np.stack([x, x], 1).astype(np.float32), sr)
    fx["afacts"][LOUD] = audiograph.Facts(2, 4_000_000)
    fx["shas"][LOUD] = render.file_sha256(fx["paths"][LOUD])
    return fx


def validated(fx, doc):
    """timeline.validate_timeline with the fixtures' facts: the document is one the app accepts."""
    def lookup(mid):
        if mid in fx["src"] and fx["src"][mid].kind == "image":
            return timeline.MediaFacts("image", None, False, False)
        if mid in fx["src"]:
            s = fx["src"][mid]
            return timeline.MediaFacts("video", s.duration_us, True, mid in fx["afacts"], 2)
        if mid in fx["afacts"]:
            return timeline.MediaFacts("audio", fx["afacts"][mid].duration_us, False, True, 2)
        return None
    out, _dur, _warn = timeline.validate_timeline(doc, lookup)
    return out


# ── R6 frame accuracy late in 4 hours (H6) ─────────────────────────────────

R6_CASES = {
    # fps, source, source frames, frame at 3:59:50
    "30": ((30, 1), tm.A, 300),
    "29.97": (tm.NTSC, tm.C, 600),
}


@pytest.mark.parametrize("case", list(R6_CASES))
def test_r6_exact_frames_at_3_59_50_of_a_4_hour_sequence(px, case):
    fps, mid, n_src = R6_CASES[case]
    N, D = fps
    end_f = frame_of(4 * HOUR, N, D)                                    # the last frame ends at (or before) 4:00:00
    while time_of(end_f, N, D) > 4 * HOUR:
        end_f -= 1
    at = frame_of(int((3 * 3600 + 59 * 60 + 50) * 1_000_000), N, D)    # 3:59:50
    S = end_f - n_src
    first = tm.vitem(1, mid, 0, 0, 30, fps=fps, src_fps=fps)          # sparse: one clip at the start, one at the end
    last = tm.vitem(2, mid, S, 0, n_src, fps=fps, src_fps=fps)
    doc = validated(px, tm.mkdoc([[first, last]], fps=fps))
    f0 = at - 30
    out, st = tm.render_doc(px, doc, f"r6_{case}", {"format": "mp4_h264", "captions": "none",
                                                    "range": {"in_us": time_of(f0, N, D), "out_us": time_of(end_f, N, D)}})
    got = rl.decode_all(out)
    g = rl.read_gray(out)
    sid = 1 if mid == tm.A else 3
    lead = max(0, S - f0)                                              # gap frames before the last clip
    want = [(sid, f - S) for f in range(max(S, f0), end_f)]
    gap_dark = all(g[k].max() < 20 for k in range(lead))
    rec = {"fps": f"{N}/{D}", "sequence_end_frame": end_f, "sequence_end_us": time_of(end_f, N, D),
           "frame_at_3_59_50": at, "range": st["range"], "frames": len(got), "gap_frames": lead,
           "shown_at_3_59_50": list(got[at - f0]), "expected_at_3_59_50": [sid, at - S],
           "mismatches": sum(1 for x, w in zip(got[lead:], want) if x != w) + abs(len(got) - lead - len(want))}
    rl.record("R6", case, rec)
    assert time_of(end_f, N, D) <= 4 * HOUR and st["range"] == [f0, end_f]
    assert gap_dark
    assert got[at - f0] == (sid, at - S), rec
    assert got[lead:] == want, rec


# ── R7 A/V sync at the start, middle and end, and after 1.5× speed (H7) ────

def _sync(out, D, N):
    g = rl.read_gray(out, 32, 18)
    lum = g.mean(axis=(1, 2))
    flashes = [k * D / N for k in range(len(lum)) if lum[k] > 128 and (k == 0 or lum[k - 1] <= 128)]
    beeps = rl.onsets(rl.read_audio(out), thresh=0.02, min_gap_s=0.4)
    return flashes, beeps


def test_r7_flash_and_beep_within_one_frame_at_start_middle_end_and_after_speed(px):
    N, D = tm.NTSC
    T = lambda f: time_of(f, N, D)  # noqa: E731
    end_f = frame_of(4 * HOUR, N, D)
    while T(end_f) > 4 * HOUR:
        end_f -= 1
    six = frame_of(6_000_000, N, D)                                    # 6 s of the 12 s source
    mid_f = frame_of(2 * HOUR, N, D)
    clips = {"start": (0, 0, six, 1.0), "after_speed_1.5": (six + 30, 0, six, 1.5),
             "middle": (mid_f, 0, six, 1.0), "end": (end_f - six, 0, six, 1.0)}
    v, a, spans = [], [], {}
    for i, (name, (s, x, n, speed)) in enumerate(clips.items()):
        out_us = T(n)                                                  # source range [0, 6 s)
        vi = tm.vitem(i, tm.FB, s, 0, 0, fps=tm.NTSC, src_fps=tm.NTSC, link=f"l_{i}", speed=speed)
        vi.update(in_us=0, out_us=out_us)
        ai = tm.aitem(i, tm.FB, T(s), 0, out_us, link=f"l_{i}", speed=speed)
        v.append(vi)
        a.append(ai)
        length = int(round(n / speed))
        spans[name] = (s, s + length)
    doc = validated(px, tm.mkdoc([v], [a], fps=tm.NTSC))
    res = {}
    for name, (f0, f1) in spans.items():
        out, st = tm.render_doc(px, doc, f"r7_{name}", {"format": "mp4_h264", "captions": "none",
                                                         "range": {"in_us": T(f0), "out_us": T(f1)}})
        flashes, beeps = _sync(out, D, N)
        offs = [round((b - f) * 1000, 2) for f, b in zip(flashes, beeps)]
        res[name] = {"range_frames": [f0, f1], "at": f"{T(f0) / 1e6:.3f} s", "flashes": len(flashes),
                     "beeps": len(beeps), "offsets_ms": offs, "max_abs_ms": max(abs(o) for o in offs) if offs else None}
    rl.record("R7", "cases", res)
    rl.record("R7", "one_frame_ms", round(1000 * D / N, 3))
    for name, r in res.items():
        assert r["flashes"] == r["beeps"] >= 4, (name, r)
        assert r["max_abs_ms"] <= 1000 * D / N, (name, r)


# ── R9 rendered preview / export parity (H11) ──────────────────────────────

YELLOW = "#FFFF00"


def _yellow(f):
    return (f[..., 0] > 170) & (f[..., 1] > 170) & (f[..., 2] < 110)


def test_r9_rendered_preview_and_mp4_export_agree(px):
    W, H = 960, 540                                                   # the preview's 540 lines: the same size
    a = tm.vitem(1, tm.A, 0, 0, 60)
    b = tm.vitem(2, tm.B, 60, 100, 40, tr=10)                         # a dissolve on the cut at frame 60
    red = tm.vitem(3, tm.RED, 0, 0, 100, transform={"scale": 0.3, "x": 0.3, "y": -0.25, "rotate": 0},
                   effects=[{"op": "look", "params": {"preset": "vintage"}}])
    red["in_us"], red["out_us"] = 0, time_of(100, 30, 1)
    cue = {"id": "q_1", "start_us": time_of(20, 30, 1), "end_us": time_of(90, 30, 1), "text": "Parity check",
           "pos": {"x": 0.5, "y": 0.8}}
    st_cap = tm.style(size=64, bold=True, color=YELLOW, outline_px=3, outline="#000000")
    aud = [[tm.aitem(1, tm.TONE, 0, 0, 3_000_000)], [tm.aitem(2, tm.FB, 0, 0, time_of(100, 30, 1))]]
    doc = validated(px, tm.mkdoc([[red], [a, b]], aud, w=W, h=H, captions=[([cue], st_cap)]))
    exp, s_exp = tm.render_doc(px, doc, "r9_export", {"format": "mp4_h264", "captions": "burn"})
    prev, s_prev = tm.render_doc(px, doc, "r9_preview", {"format": "mp4_h264", "captions": "burn"}, preview=True)
    assert (s_prev["width"], s_prev["height"]) == (W, H) == (s_exp["width"], s_exp["height"])
    psnr = rl.psnr_per_frame(exp, prev)
    fe, fp = rl.read_rgb(exp, W, H), rl.read_rgb(prev, W, H)
    boxes = []
    for k in (20, 50, 89):
        be, bp = rl.ink_box(_yellow(fe[k])), rl.ink_box(_yellow(fp[k]))
        boxes.append({"frame": k, "export": be, "preview": bp,
                      "max_edge_diff_px": max(abs(x - y) for x, y in zip(be, bp)) if be and bp else None})
    xe, xp = rl.read_audio(exp), rl.read_audio(prev)
    n = min(len(xe), len(xp))
    lags = range(-480, 481, 1)
    seg_e, seg_p = xe[2400:n - 2400], xp[2400:n - 2400]
    best = max(lags, key=lambda L: float(np.dot(seg_e, xp[2400 + L:n - 2400 + L])))
    corr = float(np.corrcoef(xe[:n], xp[:n])[0, 1])
    rec = {"size": [W, H], "frames": [len(fe), len(fp)], "psnr_min_db": round(min(psnr), 2),
           "psnr_median_db": round(float(np.median(psnr)), 2), "psnr_per_frame_db": [round(v, 2) for v in psnr],
           "caption_boxes": boxes, "audio_correlation_lag0": round(corr, 6), "audio_best_lag_samples": best,
           "encoders": {"export": "libx264 veryfast crf 21 (standard)", "preview": "libx264 veryfast crf 28"}}
    rl.record("R9", "parity", rec)
    if EVIDENCE_DIR:
        from PIL import Image
        Image.fromarray(np.concatenate([fe[50], fp[50]], axis=1)).save(Path(EVIDENCE_DIR) / "m8-s4-r9-parity.png")
    assert len(fe) == len(fp) == 100 and len(psnr) == 100
    assert all(b["export"] and b["preview"] and b["max_edge_diff_px"] <= 2 for b in boxes), boxes
    assert best == 0 and corr >= 0.999, (best, corr)
    assert min(psnr) >= 45.0, rec["psnr_min_db"]


# ── R13 audio peaks and loudness (H15) ─────────────────────────────────────

R13_FORMATS = ("wav", "m4a", "mp3", "webm_vp9")


@pytest.mark.parametrize("loudness", ["off", "-14"])
def test_r13_a_loud_mix_stays_under_the_limiter_in_every_format(px, loudness):
    aud = [[tm.aitem(i, LOUD, 0, 0, 3_000_000, gain_db=6.0)] for i in range(3)]
    res = {}
    for fmt in R13_FORMATS:
        v = [[tm.vitem(1, tm.A, 0, 0, 90)]] if render.FORMATS[fmt]["video"] else []
        doc = validated(px, tm.mkdoc(v, aud, loudness=loudness))
        out, st = tm.render_doc(px, doc, f"r13_{fmt}_{loudness}", {"format": fmt, "captions": "none"})
        m = rl.ebur128(out)
        res[fmt] = {"true_peak_dbtp": m["true_peak_dbtp"], "integrated_lufs": m["integrated_lufs"],
                    "codec": [s["codec"] for s in rl.streams(out) if s["kind"] == "audio"][0]}
    rl.record("R13", f"loudness_{loudness}", {"ceiling_dbtp": -1.0, "limiter_db": audiograph.LIMIT_DB,
                                             "sources": "3 clips of a −0.9 dBFS programme at +6 dB each",
                                             "formats": res})
    for fmt, r in res.items():
        assert r["true_peak_dbtp"] is not None and r["true_peak_dbtp"] <= -1.0, (fmt, r)
        if loudness != "off":
            assert abs(r["integrated_lufs"] - float(loudness)) <= 1.0, (fmt, r)


# S4-F3 (correction approved; clamping not approved): a loudness target on a mix that measures above 0 LUFS.
# The renderer must give the mix enough headroom before the measurement the second pass uses, measure again,
# and use those actual values. Loud, ordinary and quiet mixes, every R13 format, target −14 LUFS: ±1 LU and
# true peak ≤ −1 dBTP (the R13 conditions, unchanged).
F3_LEVELS = {
    # name: (clips, clip gain dB)
    "loud": (3, 6.0),
    "ordinary": (1, -12.0),
    "quiet": (1, -30.0),
}


@pytest.mark.parametrize("level", list(F3_LEVELS))
def test_s4f3_minus14_lufs_from_loud_ordinary_and_quiet_mixes(px, level):
    n, gain = F3_LEVELS[level]
    aud = [[tm.aitem(i, LOUD, 0, 0, 3_000_000, gain_db=gain)] for i in range(n)]
    res, audio = {}, None
    for fmt in R13_FORMATS:
        v = [[tm.vitem(1, tm.A, 0, 0, 90)]] if render.FORMATS[fmt]["video"] else []
        doc = validated(px, tm.mkdoc(v, aud, loudness="-14"))
        out, st = tm.render_doc(px, doc, f"f3_{level}_{fmt}", {"format": fmt, "captions": "none"})
        m = rl.ebur128(out)
        res[fmt] = {"true_peak_dbtp": m["true_peak_dbtp"], "integrated_lufs": m["integrated_lufs"]}
        audio = st["audio"]
    first, used, pre = audio.get("first_measured"), audio.get("measured"), audio.get("pre_gain_db")
    rl.record("R13", f"s4f3_{level}", {"clips": n, "clip_gain_db": gain, "target_lufs": -14.0,
                                       "first_measured": first, "measured_for_second_pass": used,
                                       "pre_gain_db": pre, "formats": res})
    assert first is not None and used is not None and pre is not None, audio
    assert -99.0 <= used["input_i"] <= 0.0 and -99.0 <= used["input_thresh"] <= 0.0, used
    if level == "loud":
        assert first["input_i"] > 0.0 and pre < 0.0, (first, pre)
    else:
        assert pre == 0.0 and first == used, (first, used, pre)
    for fmt, r in res.items():
        assert r["true_peak_dbtp"] is not None and r["true_peak_dbtp"] <= -1.0, (fmt, r)
        assert abs(r["integrated_lufs"] + 14.0) <= 1.0, (fmt, r)


def test_s4f3_headroom_gain_and_remeasurement_are_in_the_cache_keys(px):
    """A loud mix: two measurements are cached (before and after the headroom gain); the same document is
    reused as a whole; a louder clip gain gives another headroom gain and another mix key."""
    def doc(gain):
        aud = [[tm.aitem(i, LOUD, 0, 0, 3_000_000, gain_db=gain)] for i in range(3)]
        return validated(px, tm.mkdoc([], aud, loudness="-14"))

    before = set(px["cache"].glob("*.loud.json"))
    _, s1 = tm.render_doc(px, doc(6.5), "f3_key_1", {"format": "wav", "captions": "none"})
    new_measurements = set(px["cache"].glob("*.loud.json")) - before
    _, s2 = tm.render_doc(px, doc(6.5), "f3_key_2", {"format": "wav", "captions": "none"})
    _, s3 = tm.render_doc(px, doc(7.5), "f3_key_3", {"format": "wav", "captions": "none"})
    a1, a2, a3 = s1["audio"], s2["audio"], s3["audio"]
    rl.record("R13", "s4f3_cache", {"measurements_cached": len(new_measurements),
                                    "runs": [{k: a.get(k) for k in ("key", "reused", "pre_gain_db")}
                                             for a in (a1, a2, a3)]})
    assert len(new_measurements) == 2, new_measurements
    assert a2["reused"] and a2["key"] == a1["key"] and a2.get("pre_gain_db") == a1.get("pre_gain_db")
    assert a3["key"] != a1["key"] and a3.get("pre_gain_db") != a1.get("pre_gain_db")
