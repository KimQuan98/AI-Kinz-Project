"""M7 renders, measured (PHASE3_PLAN §4.4 / §10 M7 acceptance).

Every test renders generated fixtures through the real pipeline
(render_job.produce: compiler → segments → join → audio → mux → output
check) with the bundled FFmpeg, then reads the result back:

- frame-numbered pattern sources: each rendered frame decodes to
  (source id, source frame), so cuts, speed, joins and rates are checked
  frame by frame;
- flash-and-beep: a white frame and a 1 kHz beep at each whole second, so
  A/V sync across segment joins is measured in frames;
- EBU R128 integrated loudness of the output (ffmpeg ebur128).

No real footage: Testing123.mp4 is never read.
"""
from __future__ import annotations

import shutil
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

import renderlib as rl
from studio_api.video import audiograph, compiler, render, render_job
from studio_api.video.timebase import time_of

A, B, C, FB, TONE, RED = "a" * 32, "b" * 32, "c" * 32, "d" * 32, "e" * 32, "f" * 32
NTSC = (30000, 1001)


# ── fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def fx(tmp_path_factory):
    return make_fixtures(tmp_path_factory.mktemp("m7fx"))


def make_fixtures(d: Path) -> dict:
    """Pattern, flash-and-beep and tone sources in d (also used by tests/render_evidence.py)."""
    from PIL import Image
    Image.new("RGB", (200, 200), (255, 0, 0)).save(d / "red.png")
    sr = 48000
    t = np.arange(10 * sr) / sr
    # a steady programme: 220 Hz + 660 Hz, amplitude-modulated (not a pure tone, so loudnorm behaves as on speech)
    x = (0.12 * np.sin(2 * np.pi * 220 * t) + 0.06 * np.sin(2 * np.pi * 660 * t)) * (0.75 + 0.25 * np.sin(2 * np.pi * 3 * t))
    tone = rl.write_wav(d / "tone.wav", np.stack([x, x], 1).astype(np.float32), sr)
    paths = {A: rl.pattern_video(d / "a.mp4", 300, 1),
             B: rl.pattern_video(d / "b.mp4", 300, 2),
             C: rl.pattern_video(d / "c.mp4", 600, 3, rate="30000/1001"),
             FB: rl.flash_beep(d / "fb.mp4", 12, Fraction(*NTSC)),
             TONE: tone,
             RED: d / "red.png"}
    src = {A: compiler.Source("video", 320, 180, 10_000_000, fps=30.0),
           B: compiler.Source("video", 320, 180, 10_000_000, fps=30.0),
           C: compiler.Source("video", 320, 180, int(600 * 1001 / 30), fps=30000 / 1001),
           FB: compiler.Source("video", 320, 180, 12_000_000, fps=30000 / 1001),
           RED: compiler.Source("image", 200, 200)}
    afacts = {A: audiograph.Facts(2, 10_000_000), FB: audiograph.Facts(2, 12_000_000),
              TONE: audiograph.Facts(2, 10_000_000)}
    shas = {k: render.file_sha256(p) for k, p in paths.items()}
    cache = d / "cache"
    cache.mkdir()
    return {"dir": d, "paths": paths, "src": src, "afacts": afacts, "shas": shas, "cache": cache}


def vitem(i, mid, start_f, in_f, n, fps=(30, 1), src_fps=(30, 1), tr=None, link=None, **kw):
    N, D = fps
    sn, sd = src_fps
    it = {"id": f"c_v{i}", "media_id": mid, "link": link, "start_us": time_of(start_f, N, D),
          "in_us": time_of(in_f, sn, sd), "out_us": time_of(in_f + n, sn, sd), "speed": 1.0, "effects": [],
          "transition_in": None if tr is None else {"type": "fade", "duration_us": time_of(tr, N, D)},
          "fit": "contain", "transform": {"scale": 1.0, "x": 0.0, "y": 0.0, "rotate": 0},
          "crop": {"l": 0.0, "t": 0.0, "r": 0.0, "b": 0.0}, "opacity": 1.0}
    it.update(kw)
    return it


def aitem(i, mid, start_us, in_us, out_us, link=None, **kw):
    it = {"id": f"c_a{i}", "media_id": mid, "link": link, "start_us": start_us, "in_us": in_us, "out_us": out_us,
          "speed": 1.0, "effects": [], "transition_in": None, "gain_db": 0.0, "muted": False, "fade_in_us": 0,
          "fade_out_us": 0}
    it.update(kw)
    return it


def mkdoc(vtracks=(), atracks=(), fps=(30, 1), w=320, h=180, captions=(), loudness="off", bg="#000000"):
    d = {"schema": 1, "settings": {"width": w, "height": h, "fps": {"num": fps[0], "den": fps[1]},
                                   "sample_rate": 48000, "background": bg},
         "tracks": [], "markers": [], "master": {"gain_db": 0.0, "loudness_target": loudness, "limiter": True}}
    for i, items in enumerate(vtracks):
        d["tracks"].append({"id": f"t_v{i + 1}", "kind": "video", "name": f"V{i + 1}", "hidden": False,
                            "locked": False, "items": items})
    for i, items in enumerate(atracks):
        d["tracks"].append({"id": f"t_a{i + 1}", "kind": "audio", "name": f"A{i + 1}", "role": "dialogue",
                            "gain_db": 0.0, "muted": False, "solo": False, "locked": False, "duck": None,
                            "items": items})
    for i, (cues, style) in enumerate(captions):
        d["tracks"].append({"id": f"t_c{i + 1}", "kind": "caption", "name": "C", "language": "en", "hidden": False,
                            "locked": False, "style": style, "cues": cues})
    return d


def style(**kw):
    s = {"font": "Inter", "size": 40, "color": "#FFFFFF", "outline": "#000000", "outline_px": 0, "bold": False,
         "box": False, "box_color": "#000000", "box_opacity": 0.6, "position": "bottom", "margin_v": 10,
         "max_chars_per_line": 42}
    s.update(kw)
    return s


def files_of(fx, doc) -> render_job.Files:
    f = render_job.Files()
    for t in doc["tracks"]:
        for it in t.get("items", []):
            m = it["media_id"]
            if t["kind"] == "video":
                f.vpaths[m], f.vshas[m], f.sources[m] = fx["paths"][m], fx["shas"][m], fx["src"][m]
            elif t["kind"] == "audio":
                f.apaths[m], f.ashas[m], f.afacts[m] = fx["paths"][m], fx["shas"][m], fx["afacts"][m]
    return f


def render_doc(fx, doc, name, raw=None, preview=False):
    """produce() into a fresh work folder (shared segment cache). Returns (path, stats)."""
    settings = render_job.validate_settings(raw or {"format": "mp4_h264", "captions": "none"}, doc)
    work = fx["dir"] / f"work_{name}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    env = render_job.Env(render.subprocess_run, lambda *a: None, lambda: False, lambda *a: None, work, fx["cache"])
    return render_job.produce(env, doc, settings, files_of(fx, doc), None, {}, preview=preview)


@pytest.fixture
def short_segments(monkeypatch):
    """1-second segments, so a few seconds of timeline cross several joins."""
    monkeypatch.setattr(compiler, "FINAL_SEGMENT_S", 1)
    monkeypatch.setattr(compiler, "MIN_SEGMENT_S", 0)


def lin_frames(n):
    return list(range(n))


# ── 1. frame-exact cuts ────────────────────────────────────────────────────

def test_frame_exact_cuts_across_joins(fx, short_segments):
    d = mkdoc([[vitem(1, A, 0, 10, 50), vitem(2, B, 50, 100, 40), vitem(3, A, 90, 200, 37)]])
    out, st = render_doc(fx, d, "cuts")
    got = rl.decode_all(out)
    want = [(1, 10 + k) for k in range(50)] + [(2, 100 + k) for k in range(40)] + [(1, 200 + k) for k in range(37)]
    assert st["segments"] >= 4 and st["frames"] == 127
    assert got == want


def test_gaps_are_background(fx):
    d = mkdoc([[vitem(1, A, 0, 0, 20), vitem(2, A, 30, 20, 10)]], bg="#000000")
    out, _ = render_doc(fx, d, "gap")
    g = rl.read_gray(out)
    assert len(g) == 40
    assert all(g[k].max() < 20 for k in range(20, 30))           # black between the clips
    assert [rl.decode(g[k]) for k in (0, 19, 30, 39)] == [(1, 0), (1, 19), (1, 20), (1, 29)]


def _src_index_ok(got, seq_fps, start_f, src_in_s, speed, src_fps, n):
    """Each output frame shows the source frame nearest its time (ties either way)."""
    N, D = seq_fps
    bad = []
    for k in range(n):
        t = Fraction(k * D, N)                            # exact frame time from the clip start
        exact = (Fraction(src_in_s) + t * Fraction(speed)) * src_fps
        sid, idx = got[start_f + k]
        if abs(idx - exact) > Fraction(1, 2):
            bad.append((k, idx, float(exact)))
    return bad


@pytest.mark.parametrize("seq_fps,speed", [(NTSC, 1.0), (NTSC, 2.0), (NTSC, 0.5), ((24000, 1001), 1.0),
                                           ((30, 1), 1.0)])
def test_fractional_rates_and_speed_pick_the_nearest_source_frame(fx, short_segments, seq_fps, speed):
    N, D = seq_fps
    n = 70
    it = vitem(1, C, 0, 7, 0, fps=seq_fps, src_fps=NTSC, speed=speed)
    it["in_us"] = time_of(7, *NTSC)                       # source frame 7 (30000/1001)
    it["out_us"] = it["in_us"] + int(round(time_of(n, N, D) * speed))
    d = mkdoc([[it]], fps=seq_fps)
    out, st = render_doc(fx, d, f"rate{N}_{speed}")
    got = rl.decode_all(out)
    assert len(got) == st["frames"]
    assert abs(st["frames"] - n) <= 1
    assert all(s == 3 for s, _ in got)
    src_fps = Fraction(*NTSC)
    in_s = Fraction(it["in_us"], 1_000_000)
    assert _src_index_ok(got, seq_fps, 0, in_s, speed, src_fps, len(got)) == []


# ── 2. transitions ─────────────────────────────────────────────────────────

def _weight_of_a(fx, out):
    """Per frame, the share of A in an A→B mix, from the source-id block A lights and B does not."""
    g = rl.read_gray(out)
    y0, y1 = rl.PH * 5 // 18, rl.PH // 2
    sw = rl.PW // 4
    a_block = g[:, y0 + 4:y1 - 4, 4:sw - 4].mean(axis=(1, 2))      # sid bit 0: A=1, B=2 → 255 for A, 0 for B
    return a_block / 255.0


def test_transition_placement_and_frame_count(fx, short_segments):
    d = mkdoc([[vitem(1, A, 0, 0, 50), vitem(2, B, 50, 100, 40, tr=10)]])
    out, st = render_doc(fx, d, "xf")
    w = _weight_of_a(fx, out)
    assert st["frames"] == 90 and len(w) == 90
    got = rl.decode_all(out)
    assert got[:45] == [(1, k) for k in range(45)]                  # span is [C−L, C+R) = [45, 55)
    assert got[55:] == [(2, 105 + k) for k in range(35)]
    mid = w[45:55]
    assert all(np.diff(mid) < 0)                                     # strictly A → B
    assert mid[0] > 0.85 and mid[-1] < 0.15
    assert sum(1 for v in mid if 0.03 < v < 0.97) >= 9               # the blend lasts the 10 frames
    assert w[44] > 0.97 and w[55] < 0.03


def test_chained_transitions_and_segments_never_split_a_transition(fx, short_segments):
    d = mkdoc([[vitem(1, A, 0, 0, 40), vitem(2, B, 40, 100, 30, tr=8), vitem(3, A, 70, 200, 30, tr=6)]])
    p = compiler.plan(d, fx["src"], compiler.Output(320, 180, 1))
    spans = compiler.transition_spans(d)
    for s in p.segments:
        for a, b in spans:
            assert not (a < s.f0 < b) and not (a < s.f1 < b)
    out, st = render_doc(fx, d, "chain")
    got = rl.decode_all(out)
    assert st["frames"] == 100
    assert got[:36] == [(1, k) for k in range(36)]                   # [36, 44)
    assert got[44:67] == [(2, 104 + k) for k in range(23)]           # [67, 73)
    assert got[73:] == [(1, 203 + k) for k in range(27)]


# ── 3. multi-track stacking, transform, opacity, crop, hidden, effects ─────

def _rgb(out, w=320, h=180):
    return rl.read_rgb(out, w, h)


def test_upper_track_is_on_top_with_transform_and_opacity(fx):
    top = vitem(9, RED, 0, 0, 30, transform={"scale": 0.5, "x": 0.25, "y": -0.25, "rotate": 0}, fit="contain")
    top["in_us"], top["out_us"] = 0, time_of(30, 30, 1)
    d = mkdoc([[top], [vitem(1, A, 0, 0, 30)]])                       # first track is on top
    out, _ = render_doc(fx, d, "stack")
    f = _rgb(out)[10]
    # red square: contain 200² in 320×180 → 180², scaled 0.5 → 90², centred at (160+80, 90−45) = (240, 45)
    r, g, b = f[45, 240]
    assert r > 200 and g < 50 and b < 50
    red = lambda px: px[0] > 200 and px[1] < 50
    assert red(f[45, 198]) and not red(f[45, 191])                     # left edge at x = 195
    assert red(f[87, 240]) and not red(f[94, 240])                     # bottom edge at y = 90
    assert tuple(f[150, 40]) == pytest.approx((40, 40, 40), abs=6)  # A shows below
    d2 = mkdoc([[dict(top, opacity=0.5)], [vitem(1, A, 0, 0, 30)]])
    f2 = _rgb(render_doc(fx, d2, "opacity")[0])[10]
    r2, g2, _ = f2[45, 240]
    # 50 % red over A; A at (240, 45) is in the top-row bit blocks (0 or 255 per bit) → R between them
    assert 110 <= r2 <= 220 and abs(int(r2) - int(g2)) > 90
    d3 = mkdoc([[top], [vitem(1, A, 0, 0, 30)]])
    d3["tracks"][0]["hidden"] = True
    assert rl.decode_all(render_doc(fx, d3, "hidden")[0]) == [(1, k) for k in range(30)]


def test_crop_and_rotate(fx):
    crop = vitem(1, A, 0, 0, 10, crop={"l": 0.5, "t": 0.0, "r": 0.0, "b": 0.0}, fit="stretch")
    f = rl.read_gray(render_doc(fx, mkdoc([[crop]]), "crop")[0])[0]
    # the right half of A (bits 8..15) stretched over the full width: frame 0 → all top blocks black
    assert f[:30].max() < 40
    a = rl.read_gray(render_doc(fx, mkdoc([[vitem(1, A, 0, 0, 10)]]), "nocrop")[0])[0]
    rot = vitem(1, A, 0, 0, 10, transform={"scale": 1.0, "x": 0.0, "y": 0.0, "rotate": 180})
    r = rl.read_gray(render_doc(fx, mkdoc([[rot]]), "rot")[0])[0]
    assert np.abs(r.astype(int) - a[::-1, ::-1].astype(int)).mean() < 6


def test_effects_and_looks_apply(fx):
    bw = vitem(1, RED, 0, 0, 10, effects=[{"op": "look", "params": {"preset": "bw"}}], fit="stretch")
    bw["in_us"], bw["out_us"] = 0, time_of(10, 30, 1)
    f = _rgb(render_doc(fx, mkdoc([[bw]]), "bw")[0])[5]
    r, g, b = f[90, 160].astype(int)
    assert abs(r - g) < 8 and abs(g - b) < 8                         # red → grey
    plain = rl.read_gray(render_doc(fx, mkdoc([[dict(bw, effects=[])]]), "plain")[0])[5]
    br = dict(bw, effects=[{"op": "color", "params": {"brightness": -0.2, "contrast": 1.0, "saturation": 1.0}}])
    dark = rl.read_gray(render_doc(fx, mkdoc([[br]]), "dark")[0])[5]
    assert plain.mean() - dark.mean() > 15                           # measured 76 → 57


# ── 7. joins: no duplicate / missing frames, monotonic timestamps ──────────

def test_joins_have_every_frame_once_and_monotonic_timestamps(fx, short_segments):
    d = mkdoc([[vitem(1, C, 0, 0, 0, fps=NTSC, src_fps=NTSC)]], fps=NTSC)
    d["tracks"][0]["items"][0]["out_us"] = time_of(251, *NTSC)
    out, st = render_doc(fx, d, "joins")
    assert st["segments"] >= 8
    got = rl.decode_all(out)
    assert got == [(3, k) for k in range(251)]
    t = render.frame_times(render.subprocess_run, out, fx["dir"])
    assert len(t) == 251
    steps = set(np.diff(t))
    assert all(s > 0 for s in steps) and max(steps) - min(steps) <= 1   # constant step (±1 tick of rounding)


# ── 4. A/V sync across joins ───────────────────────────────────────────────

def test_flash_and_beep_stay_within_one_frame_across_joins(fx, short_segments):
    N, D = NTSC
    T = lambda f: time_of(f, N, D)
    cl = [(0, 0, 90), (90, 150, 240), (210, 60, 150)]                 # cut, jump, gap of 1 s, jump back
    v = [vitem(i, FB, 0, 0, 0, fps=NTSC, src_fps=NTSC, link=f"l_{i}") for i in range(3)]
    a = []
    for i, (s, x, y) in enumerate(cl):
        v[i].update(start_us=T(s), in_us=T(x), out_us=T(y))
        a.append(aitem(i, FB, T(s), T(x), T(y), link=f"l_{i}"))
    d = mkdoc([v], [a], fps=NTSC)
    out, st = render_doc(fx, d, "sync")
    assert st["segments"] >= 8
    g = rl.read_gray(out, 32, 18)
    lum = g.mean(axis=(1, 2))
    flashes = [k * D / N for k in range(len(lum)) if lum[k] > 128 and (k == 0 or lum[k - 1] <= 128)]
    beeps = rl.onsets(rl.read_audio(out), thresh=0.02)
    assert len(flashes) == len(beeps) >= 8
    frame = D / N
    errs = [abs(f - b) for f, b in zip(flashes, beeps)]
    assert max(errs) <= frame, errs


# ── 5. loudness ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("target", ["-14", "-16", "-23"])
def test_two_pass_loudness_within_one_lu(fx, target):
    d = mkdoc([[vitem(1, A, 0, 0, 240)]], [[aitem(1, TONE, 0, 0, 8_000_000)]], loudness=target)
    out, st = render_doc(fx, d, f"loud{target}")
    m = rl.ebur128(out)
    assert abs(m["integrated_lufs"] - float(target)) <= 1.0, m
    assert st["audio"]["measured"] is not None


def test_loudness_setting_overrides_the_sequence_target(fx):
    d = mkdoc([[vitem(1, A, 0, 0, 120)]], [[aitem(1, TONE, 0, 0, 4_000_000)]], loudness="-23")
    out, _ = render_doc(fx, d, "loudover", {"format": "mp4_h264", "captions": "none", "loudness": "-14"})
    assert abs(rl.ebur128(out)["integrated_lufs"] + 14) <= 1.0


def test_audio_crossfade_keeps_a_continuous_tone_level(fx):
    """A ends at 2 s, B starts at 2 s of the same source: equal content under complementary tri fades."""
    a = aitem(1, TONE, 0, 0, 2_000_000)
    b = aitem(2, TONE, 2_000_000, 2_000_000, 4_000_000, transition_in={"type": "crossfade", "duration_us": 500_000})
    d = mkdoc([[vitem(1, A, 0, 0, 120)]], [[a, b]])
    x = rl.read_audio(render_doc(fx, d, "acf")[0])
    d0 = mkdoc([[vitem(1, A, 0, 0, 120)]], [[a, dict(b, transition_in=None)]])     # the same cut, no crossfade
    y = rl.read_audio(render_doc(fx, d0, "acf0")[0])
    sr = 48000
    rms = lambda z, s: float(np.sqrt(np.mean(z[int(s * sr):int((s + 0.05) * sr)] ** 2)))
    for s in np.arange(1.70, 2.30, 0.05):                              # the 0.5 s fade is [1.75, 2.25)
        assert abs(20 * np.log10(rms(x, s) / rms(y, s))) < 0.5


# ── 6. captions burned in, positioned ──────────────────────────────────────

def _text_pixels(frame, rows):
    return int((frame[rows] > 200).sum())


def test_caption_burn_in_present_on_its_frames_and_positioned(fx, short_segments):
    cue = {"id": "q_1", "start_us": time_of(10, 30, 1), "end_us": time_of(40, 30, 1), "text": "HELLO"}
    for pos, band, other in (("bottom", slice(120, 180), slice(0, 60)), ("top", slice(0, 60), slice(120, 180))):
        red = vitem(1, RED, 0, 0, 60, fit="stretch", effects=[{"op": "color", "params": {
            "brightness": -0.3, "contrast": 1.0, "saturation": 1.0}}])      # dark red: grey ≈ 30, text > 200
        d = mkdoc([[red]], captions=[([cue], style(position=pos))])
        out, st = render_doc(fx, d, f"cap_{pos}", {"format": "mp4_h264", "captions": "burn"})
        assert st["segments"] >= 2                                    # the cue crosses a join
        g = rl.read_gray(out)
        on = [k for k in range(len(g)) if _text_pixels(g[k], band) > 30]
        assert on == list(range(10, 40)), (pos, on)
        assert all(_text_pixels(g[k], other) == 0 for k in on)


def test_soft_and_no_captions(fx):
    cue = {"id": "q_1", "start_us": 0, "end_us": 1_000_000, "text": "HELLO"}
    d = mkdoc([[vitem(1, A, 0, 0, 60)]], captions=[([cue], style())])
    _, st = render_doc(fx, d, "soft", {"format": "mp4_h264", "captions": "soft"})
    assert st["subtitles"] == 1 and st["output"]["subtitle_streams"] == 1
    _, st = render_doc(fx, d, "softwebm", {"format": "webm_vp9", "captions": "soft"})
    assert st["subtitles"] == 1
    out, st = render_doc(fx, d, "nocap", {"format": "mp4_h264", "captions": "none"})
    assert st["subtitles"] == 0
    assert rl.decode_all(out) == [(1, k) for k in range(60)]          # nothing drawn over the pattern


# ── 9 (pure half). cache reuse and partial re-render ───────────────────────

def test_cache_reuse_and_an_edit_re_renders_only_its_segments(fx, short_segments):
    items = [vitem(1, A, 0, 0, 30), vitem(2, B, 30, 0, 30), vitem(3, A, 60, 100, 30), vitem(4, B, 90, 100, 30)]
    d = mkdoc([items])
    out1, s1 = render_doc(fx, d, "cache1")
    assert s1["segments"] == 4 and s1["rendered"] + s1["reused"] == 4
    out2, s2 = render_doc(fx, d, "cache2")
    assert s2["reused"] == s2["segments"] and s2["rendered"] == 0
    assert rl.decode_all(out2) == rl.decode_all(out1)
    d2 = mkdoc([items[:2] + [dict(items[2], in_us=time_of(150, 30, 1), out_us=time_of(180, 30, 1))] + items[3:]])
    out3, s3 = render_doc(fx, d2, "cache3")
    assert s3["rendered"] == 1 and s3["reused"] == s3["segments"] - 1
    assert rl.decode_all(out3)[60:90] == [(1, 150 + k) for k in range(30)]


def test_a_corrupt_cached_segment_is_rendered_again(fx):
    d = mkdoc([[vitem(1, B, 0, 200, 20)]])
    _, s1 = render_doc(fx, d, "corrupt1")
    seg = fx["cache"] / (s1["segment_keys"][0] + ".mp4")
    assert seg.is_file()
    seg.write_bytes(seg.read_bytes()[:500])
    out, s2 = render_doc(fx, d, "corrupt2")
    assert s2["rendered"] == 1
    assert rl.decode_all(out) == [(2, 200 + k) for k in range(20)]


# ── 10. formats and range ──────────────────────────────────────────────────

@pytest.mark.parametrize("fmt", list(render.FORMATS))
def test_every_format_passes_the_output_check(fx, fmt):
    d = mkdoc([[vitem(1, A, 0, 0, 60, link="l_1")]], [[aitem(1, A, 0, 0, time_of(60, 30, 1), link="l_1")]])
    d["tracks"][1]["items"][0]["media_id"] = TONE
    out, st = render_doc(fx, d, f"fmt_{fmt}", {"format": fmt, "captions": "none"})
    assert out.suffix == render.FORMATS[fmt]["ext"]
    o = st["output"]                                       # check_output raises on any failure
    assert o["size_bytes"] > 0 and abs(o["duration_s"] - 2.0) <= 0.1
    if render.FORMATS[fmt]["video"] and fmt != "gif":
        assert o["frames"] == 60 and (o["width"], o["height"]) == (320, 180)
    if render.FORMATS[fmt]["audio"]:
        assert o["max_volume_db"] > -30


def test_range_render_is_exact(fx, short_segments):
    d = mkdoc([[vitem(1, A, 0, 0, 120)]])
    out, st = render_doc(fx, d, "range", {"format": "mp4_h264", "captions": "none",
                                          "range": {"in_us": time_of(33, 30, 1), "out_us": time_of(71, 30, 1)}})
    assert st["range"] == [33, 71]
    assert rl.decode_all(out) == [(1, 33 + k) for k in range(38)]


def test_rendered_preview_uses_the_preview_encoder_and_is_exact(fx):
    d = mkdoc([[vitem(1, A, 0, 0, 45)]], w=640, h=360)
    out, st = render_doc(fx, d, "prev", preview=True)
    assert (st["width"], st["height"]) == (640, 360)
    assert [x for x in rl.decode_all(out)] == [(1, k) for k in range(45)]


# ── HDR (partial support): tone-mapped to BT.709 ───────────────────────────

def test_an_hdr_source_is_tone_mapped_to_an_sdr_bt709_output(fx, tmp_path):
    """A generated 10-bit PQ (HDR10-tagged) clip: probe flags it, the render tone-maps it to 8-bit BT.709."""
    import subprocess
    from processors import FFMPEG
    from studio_api.video import probe
    src = tmp_path / "pq.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=1", "-vf",
                    "format=yuv420p10le", "-c:v", "libx265", "-x265-params", "log-level=error:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc",
                    "-pix_fmt", "yuv420p10le",
                    "-color_primaries", "bt2020", "-color_trc", "smpte2084", "-colorspace", "bt2020nc", str(src)], check=True)
    v = probe.describe(src)["video"]
    assert v["hdr"]
    H = "7" * 32
    fx["paths"][H], fx["shas"][H] = src, render.file_sha256(src)
    fx["src"][H] = compiler.Source("video", 320, 180, 1_000_000, bool(v["hdr"]), 30.0)
    out, st = render_doc(fx, mkdoc([[vitem(1, H, 0, 0, 30)]]), "hdr")
    o = probe.describe(out)["video"]
    assert not o.get("hdr") and st["output"]["frames"] == 30
    g = rl.read_gray(out)
    assert 30 < g.mean() < 220 and g.std() > 20                     # a picture, not black, white or flat
