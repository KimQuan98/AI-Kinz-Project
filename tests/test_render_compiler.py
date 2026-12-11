"""M7 render compiler (pure): graphs, segment boundaries, geometry, settings, keys.

No FFmpeg runs here; tests/test_render_measured.py renders and measures."""
from __future__ import annotations

import copy
import itertools

import pytest

from studio_api.video import audiograph, compiler, render, render_job
from studio_api.video.timebase import frame_of, time_of

M1, M2, IMG = "a" * 32, "b" * 32, "c" * 32
SRC = {M1: compiler.Source("video", 1920, 1080, 600_000_000, fps=30.0),
       M2: compiler.Source("video", 1080, 1920, 600_000_000, fps=30.0),
       IMG: compiler.Source("image", 400, 400)}


def vitem(i, mid=M1, start_f=0, in_f=0, n=30, fps=(30, 1), tr=None, **kw):
    N, D = fps
    it = {"id": f"c_{i}", "media_id": mid, "link": None, "start_us": time_of(start_f, N, D),
          "in_us": time_of(in_f, N, D), "out_us": time_of(in_f + n, N, D), "speed": 1.0, "effects": [],
          "transition_in": None if tr is None else {"type": "fade", "duration_us": time_of(tr, N, D)},
          "fit": "contain", "transform": {"scale": 1.0, "x": 0.0, "y": 0.0, "rotate": 0},
          "crop": {"l": 0.0, "t": 0.0, "r": 0.0, "b": 0.0}, "opacity": 1.0}
    it.update(kw)
    return it


def doc(*tracks, fps=(30, 1), w=1920, h=1080, captions=()):
    out = {"schema": 1, "settings": {"width": w, "height": h, "fps": {"num": fps[0], "den": fps[1]},
                                     "sample_rate": 48000, "background": "#102030"},
           "tracks": [], "markers": [], "master": {"gain_db": 0.0, "loudness_target": "off", "limiter": True}}
    for i, items in enumerate(tracks):
        out["tracks"].append({"id": f"t_v{i + 1}", "kind": "video", "name": f"V{i + 1}", "hidden": False,
                              "locked": False, "items": items})
    for i, cues in enumerate(captions):
        out["tracks"].append({"id": f"t_c{i + 1}", "kind": "caption", "name": "C", "language": "en",
                              "hidden": False, "locked": False, "style": caption_style(), "cues": cues})
    return out


def caption_style(**kw):
    s = {"font": "Inter", "size": 54, "color": "#FFFFFF", "outline": "#000000", "outline_px": 3, "bold": False,
         "box": False, "box_color": "#000000", "box_opacity": 0.6, "position": "bottom", "margin_v": 60,
         "max_chars_per_line": 42}
    s.update(kw)
    return s


OUT = compiler.Output(640, 360)


# ── graphs are built from allow-listed nodes; no user text ────────────────

def test_every_filter_is_allow_listed_and_no_user_text_enters():
    d = doc([vitem(1, effects=[{"op": "look", "params": {"preset": "vintage"}},
                               {"op": "color", "params": {"brightness": 0.1, "contrast": 1.2, "saturation": 0.8}}]),
             vitem(2, start_f=30, in_f=60, tr=10, opacity=0.5, crop={"l": 0.1, "t": 0, "r": 0.2, "b": 0.05},
                   transform={"scale": 1.5, "x": 0.1, "y": -0.2, "rotate": 90})],
            [vitem(3, IMG, n=60)],
            captions=[[{"id": "q_1", "start_us": 0, "end_us": 1_000_000, "text": "evil'];[x]subtitles=/etc/passwd"}]])
    d["tracks"][0]["name"] = "a,b;[c]"
    p = compiler.plan(d, SRC, OUT)
    for seg in p.segments:
        assert set(compiler.filters_used(seg.script)) <= set(compiler.ALLOWED_FILTERS)
        assert "passwd" not in seg.script and "a,b;[c]" not in seg.script and "evil" not in seg.script
        assert "{ASS0}" in seg.script and "{FONTS}" in seg.script        # placeholders, filled by the runner
    assert {i.media_id for s in p.segments for i in s.inputs} == {M1, IMG}


def test_a_filter_outside_the_allow_list_is_refused(monkeypatch):
    monkeypatch.setattr(compiler, "_look", lambda preset: "geq=r=0")
    d = doc([vitem(1, effects=[{"op": "look", "params": {"preset": "warm"}}])])
    with pytest.raises(compiler.CompileError, match="not allowed: geq"):
        compiler.plan(d, SRC, OUT)


def test_looks_come_from_the_one_shared_constant():
    import processors
    from studio_api.video.timeline import LOOKS
    assert set(processors.COLOR_PRESETS) == set(LOOKS)
    for name in LOOKS:
        assert compiler._effects([{"op": "look", "params": {"preset": name}}]) == [processors.COLOR_PRESETS[name]]


# ── frame counts and transitions ──────────────────────────────────────────

@pytest.mark.parametrize("fps", [(30, 1), (30000, 1001), (24000, 1001), (25, 1)])
def test_total_frames_is_max_end_and_transitions_never_change_it(fps):
    a = [vitem(1, n=50, fps=fps), vitem(2, start_f=50, in_f=100, n=40, fps=fps)]
    b = copy.deepcopy(a)
    b[1]["transition_in"] = {"type": "fade", "duration_us": time_of(10, *fps)}
    assert compiler.total_frames(doc(a, fps=fps)) == compiler.total_frames(doc(b, fps=fps)) == 90
    p = compiler.plan(doc(b, fps=fps), SRC, OUT)
    assert p.frames == 90 and sum(s.frames for s in p.segments) == 90


def test_captions_extend_the_length():
    d = doc([vitem(1, n=30)], captions=[[{"id": "q_1", "start_us": 0, "end_us": time_of(75, 30, 1), "text": "x"}]])
    assert compiler.total_frames(d) == 75


def test_xfade_offset_and_duration_follow_the_cut():
    """A [0, 60), B [60, 120) with a 10-frame fade: L=5, R=5, so the transition is [55, 65);
    xfade offset = (C − L − S_A)/fps, duration = d/fps; A reads 5 frames past its out point."""
    d = doc([vitem(1, n=60), vitem(2, start_f=60, in_f=200, n=60, tr=10)])
    seg = compiler.plan(d, SRC, OUT).segments[0]
    assert "xfade=transition=fade:duration=0.333333:offset=1.833333" in seg.script
    a, b = seg.inputs
    assert "tpad=stop=65:stop_mode=clone,trim=end_frame=65" in seg.script     # A_ext = [0, 65)
    assert "tpad=stop=65:stop_mode=clone,trim=end_frame=65" in seg.script     # B_ext = [55, 120): 65 frames
    assert b.seek_us <= time_of(195, 30, 1)                                   # B starts 5 frames before its in


def test_odd_transition_lengths_split_left_shorter():
    d = doc([vitem(1, n=60), vitem(2, start_f=60, in_f=200, n=60, tr=9)])
    assert compiler.transition_spans(d) == [(56, 65)]


# ── segments (§4.4) ───────────────────────────────────────────────────────

def chain_doc(n_clips=40, fps=(30, 1)):
    items = []
    for i in range(n_clips):
        n = 37 + (i * 11) % 50
        start = sum(37 + (j * 11) % 50 for j in range(i))
        tr = 8 + (i % 5) if i % 3 == 1 else None
        items.append(vitem(i, start_f=start, in_f=100, n=n, fps=fps, tr=tr))
    return doc(items, fps=fps)


@pytest.mark.parametrize("seconds", [1, 2, 3, 10])
def test_segment_boundaries_never_fall_inside_a_transition(seconds):
    d = chain_doc()
    spans = compiler.transition_spans(d)
    total = compiler.total_frames(d)
    bounds = compiler.segment_bounds(d, 0, total, frame_of(seconds * 1_000_000, 30, 1))
    assert bounds[0][0] == 0 and bounds[-1][1] == total
    for (a, b), (c, _e) in zip(bounds, bounds[1:]):
        assert b == c and b > a
    for a, b in bounds:
        assert not compiler._inside(a, spans)
        for s, e in spans:                         # each transition lies wholly inside one segment
            assert e <= a or s >= b or (a <= s and e <= b)


def test_boundaries_prefer_clip_edges_so_a_ripple_keeps_later_segments():
    """Inserting time near the start shifts every later clip; segments anchored on clip edges keep their
    content and relative frame numbers, so their scripts (and keys) are unchanged."""
    items = [vitem(i, start_f=i * 90, in_f=i * 10, n=90) for i in range(12)]
    d1 = doc(items)
    d2 = doc([items[0]] + [{**it, "start_us": it["start_us"] + time_of(45, 30, 1)} for it in items[1:]])
    s1 = {s.script for s in compiler.plan(d1, SRC, compiler.Output(640, 360, 6)).segments}
    s2 = [s.script for s in compiler.plan(d2, SRC, compiler.Output(640, 360, 6)).segments]
    assert sum(1 for s in s2 if s in s1) >= len(s2) - 2


def test_many_overlapping_clips_split_the_segment():
    tracks = [[vitem(t * 100 + i, start_f=i * 3, n=3) for i in range(60)] for t in range(3)]
    p = compiler.plan(doc(*tracks), SRC, compiler.Output(640, 360, 60))
    assert all(len(s.inputs) <= compiler.MAX_INPUTS for s in p.segments)
    assert sum(s.frames for s in p.segments) == 180


def test_the_range_selects_frames():
    d = doc([vitem(1, n=300)])
    p = compiler.plan(d, SRC, OUT, rng=(45, 150))
    assert (p.f0, p.f1, p.frames) == (45, 150, 105)
    with pytest.raises(compiler.CompileError):
        compiler.plan(d, SRC, OUT, rng=(10, 301))


# ── geometry ──────────────────────────────────────────────────────────────

def test_contain_letterboxes_and_cover_crops():
    g = compiler.geometry(vitem(1, M2, fit="contain"), SRC[M2], 1920, 1080)       # portrait into 16:9
    assert "scale=608:1080" in ",".join(g.chain) and g.pad == "pad=1920:1080:656:0:color=black@0"
    g = compiler.geometry(vitem(1, M2, fit="cover"), SRC[M2], 1920, 1080)
    assert g.pad is None and any(c.startswith("crop=1080:608:0:") for c in g.chain)
    g = compiler.geometry(vitem(1, M2, fit="stretch"), SRC[M2], 1920, 1080)
    assert "scale=1920:1080" in ",".join(g.chain) and g.pad is None


def test_transform_x_is_a_fraction_of_the_output_width_as_in_m5():
    """M5: transform.x shifts a cover-fit picture right by x · output width. The visible window of a
    1920×1080 source covering a 1080×1920 frame (scaled ×16/9 to 3413 px wide) moves left by x · 1080."""
    from studio_api.video.cutplan import portrait_offset
    x = portrait_offset(0.3, 1920, 1080)                                 # a face at 30 % of the width
    g0 = compiler.geometry(vitem(1, fit="cover"), SRC[M1], 1080, 1920)
    g1 = compiler.geometry(vitem(1, fit="cover", transform={"scale": 1, "x": x, "y": 0, "rotate": 0}), SRC[M1],
                           1080, 1920)
    crop0 = [c for c in g0.chain if c.startswith("crop=")][0].split("=")[1].split(":")
    crop1 = [c for c in g1.chain if c.startswith("crop=")][0].split("=")[1].split(":")
    scale = 1920 / 1080                                                 # cover scale
    moved_src_px = int(crop0[2]) - int(crop1[2])
    assert abs(moved_src_px * scale - x * 1080) <= 2 * scale
    # the face (0.3 of the source width) is now within 2 px of the frame centre
    face_x = 0.3 * 1920 - int(crop1[2])
    assert abs(face_x * scale - 540) <= 4


def test_offscreen_clips_are_invisible_and_partly_visible_ones_are_padded():
    g = compiler.geometry(vitem(1, transform={"scale": 1, "x": 1.2, "y": 0, "rotate": 0}), SRC[M1], 640, 360)
    assert not g.visible
    g = compiler.geometry(vitem(1, transform={"scale": 0.5, "x": -0.5, "y": 0.5, "rotate": 0}), SRC[M1], 640, 360)
    assert g.visible and g.pad.startswith("pad=640:360:0:")


def test_crop_then_rotate():
    g = compiler.geometry(vitem(1, crop={"l": 0.25, "t": 0, "r": 0.25, "b": 0}, fit="stretch",
                                transform={"scale": 1, "x": 0, "y": 0, "rotate": 90}), SRC[M1], 640, 360)
    assert g.chain[0] == "crop=960:1080:480:0:exact=1" and g.chain[1] == "transpose=clock"   # exact: S4-F2


@pytest.mark.parametrize("res,size", [("sequence", (1920, 1080)), (2160, (3840, 2160)), (720, (1280, 720)),
                                      (480, (854, 480))])
def test_output_sizes_keep_the_shape(res, size):
    assert compiler.output_size(doc([]), res) == size


def test_vertical_and_square_variants():
    assert compiler.output_size(doc([], w=1080, h=1920), 720) == (720, 1280)
    assert compiler.output_size(doc([], w=1080, h=1080), 480) == (480, 480)


# ── frame selection (nearest source frame) ────────────────────────────────

def test_half_a_source_frame_shift_is_in_the_graph():
    seg = compiler.plan(doc([vitem(1, speed=2.0, out_us=time_of(60, 30, 1))]), SRC, OUT).segments[0]
    assert "/TB-0.008333/TB" in seg.script and "round=up" in seg.script


# ── captions ──────────────────────────────────────────────────────────────

def test_segment_ass_is_shifted_and_rounds_down():
    d = doc([vitem(1, n=300)], fps=(30000, 1001),
            captions=[[{"id": "q_1", "start_us": time_of(40, 30000, 1001), "end_us": time_of(95, 30000, 1001),
                        "text": "Hello {\\fs200}"}]])
    tr = d["tracks"][1]
    text = render.segment_ass(d, tr, 30, 90)
    line = [l for l in text.splitlines() if l.startswith("Dialogue:")][0]
    # starts 10 frames into the segment (333.667 ms → 0.33), ends at the segment end (2.002 s → 2.00)
    assert line.startswith("Dialogue: 0,0:00:00.33,0:00:02.00,Default,,0,0,0,,")
    assert "\\{\\fs200\\}" not in line and "\\{\\" + "⁠" + "fs200\\}" in line
    assert "PlayResX: 1920" in text and "PlayResY: 1080" in text


def test_hidden_caption_tracks_are_not_burned():
    d = doc([vitem(1)], captions=[[{"id": "q_1", "start_us": 0, "end_us": 500_000, "text": "x"}]])
    d["tracks"][1]["hidden"] = True
    assert compiler.plan(d, SRC, OUT).segments[0].ass == []
    d["tracks"][1]["hidden"] = False
    assert compiler.plan(d, SRC, OUT).segments[0].ass == ["t_c1"]
    assert compiler.plan(d, SRC, OUT, burn_captions=False).segments[0].ass == []


# ── cache keys (§4.4) ─────────────────────────────────────────────────────

def _key(d, enc=None, shas=None, ass=(), fonts=()):
    p = compiler.plan(d, SRC, OUT)
    job = render.VideoJob(d, p, {}, shas or {M1: "1" * 64, M2: "2" * 64, IMG: "3" * 64},
                          enc or render.video_args("h264", (30, 1)), ".mp4", None, None)
    return render.segment_key(job, p.segments[0], list(ass), list(fonts))


def test_the_key_changes_with_every_input(monkeypatch):
    monkeypatch.setattr(render, "ffmpeg_identity", lambda: "f" * 64)
    base = doc([vitem(1, M2, n=60)])            # portrait in 16:9, so contain and cover differ
    k0 = _key(base)
    assert _key(copy.deepcopy(base)) == k0
    variants = []
    for path, value in [("in_us", time_of(1, 30, 1)), ("speed", 1.5), ("opacity", 0.9), ("fit", "cover"),
                        ("effects", [{"op": "look", "params": {"preset": "bw"}}]),
                        ("transform", {"scale": 1.1, "x": 0, "y": 0, "rotate": 0}),
                        ("crop", {"l": 0.01, "t": 0, "r": 0, "b": 0})]:
        d = copy.deepcopy(base)
        d["tracks"][0]["items"][0][path] = value
        variants.append(_key(d))
    d = copy.deepcopy(base)
    d["settings"]["background"] = "#FFFFFF"
    variants.append(_key(d))
    variants.append(_key(base, enc=render.video_args("h264", (30, 1), "high")))
    variants.append(_key(base, shas={M2: "9" * 64}))
    variants.append(_key(base, ass=["[Script Info]"], fonts=["0" * 64]))
    monkeypatch.setattr(render, "ffmpeg_identity", lambda: "e" * 64)
    variants.append(_key(base))
    assert len(set(variants)) == len(variants) and k0 not in variants


# ── settings ──────────────────────────────────────────────────────────────

def _settings(raw, d=None):
    return render_job.validate_settings(raw, d or doc([vitem(1, n=300)]))


def test_settings_are_a_closed_schema():
    s = _settings({"format": "mp4_h264"})
    assert s == {"format": "mp4_h264", "quality": "standard", "resolution": "sequence", "range": None,
                 "captions": "none", "loudness": "sequence"}
    for bad in [{"format": "avi"}, {"format": "mp4_h264", "extra": 1}, {"quality": "max"}, {"resolution": 1440},
                {"captions": "yes"}, {"loudness": "-20"}, {"range": [0, 10]}, {"range": {"in_us": 0}},
                {"range": {"in_us": 0, "out_us": 1.5}}, {"range": {"in_us": 5_000_000, "out_us": 5_000_000}},
                {"range": {"in_us": 0, "out_us": 99_000_000}}, "x", None]:
        with pytest.raises(render_job.RenderRefused):
            _settings(bad)


def test_format_specific_rules():
    assert _settings({"format": "mp4_h265", "quality": "high"})["quality"] is None
    with pytest.raises(render_job.RenderRefused, match="no captions"):
        _settings({"format": "wav", "captions": "burn"})
    with pytest.raises(render_job.RenderRefused, match="subtitles"):
        _settings({"format": "gif", "captions": "soft"})
    long_doc = doc([vitem(1, n=30 * 61)])
    with pytest.raises(render_job.RenderRefused, match="60 seconds"):
        _settings({"format": "gif"}, long_doc)
    ok = _settings({"format": "gif", "range": {"in_us": 0, "out_us": 60_000_000}}, long_doc)
    assert ok["range"] == [0, 1800]
    assert render_job.output_dims(doc([], w=1080, h=1920), "gif", "sequence") == (406, 720)
    with pytest.raises(render_job.RenderRefused, match="4K"):
        _settings({"format": "mp4_h264", "resolution": 2160}, doc([vitem(1)], w=1000, h=3000))  # 2160×6480
    assert _settings({"format": "mp4_h264", "resolution": 2160}, doc([vitem(1)], w=2160, h=2160))["resolution"] == 2160


def test_stored_settings_round_trip():
    d = doc([vitem(1, n=300)], fps=(30000, 1001))
    s = _settings({"format": "webm_vp9", "range": {"in_us": 1_000_000, "out_us": 4_000_000}}, d)
    stored = render_job.stored_settings(s, d)
    assert render_job.validate_settings(render_job._raw_settings(stored), d) == s


# ── audio crossfades (audiograph, additive to M6) ─────────────────────────

def _aitem(i, start, inn, out, tr=None):
    return {"id": f"c_a{i}", "media_id": M1, "link": None, "start_us": start, "in_us": inn, "out_us": out,
            "speed": 1.0, "effects": [], "transition_in": tr, "gain_db": 0.0, "muted": False, "fade_in_us": 0,
            "fade_out_us": 0}


def test_audio_crossfade_extends_both_clips_and_fades_over_d():
    a = _aitem(1, 0, 0, 2_000_000)
    b = _aitem(2, 2_000_000, 5_000_000, 7_000_000, {"type": "crossfade", "duration_us": 500_000})
    d = {"settings": {"sample_rate": 48000}, "master": {"gain_db": 0.0, "loudness_target": "off", "limiter": False},
         "tracks": [{"id": "t_a1", "kind": "audio", "role": "dialogue", "gain_db": 0.0, "muted": False,
                     "solo": False, "duck": None, "items": [a, b]}]}
    g = audiograph.build(d, {M1: audiograph.Facts(2, 10_000_000)}, (0, 5_000_000))
    c0, c1 = g["filter_script"].split(";\n")[:2]
    # A: [0, 2 s + 12000 samples), fades out over the last 24000; B starts 12000 samples early, fades in over 24000
    assert "atrim=start_sample=0:end_sample=108000" in c0 and "afade=t=out:ss=84000:ns=24000:curve=tri" in c0
    assert "afade=t=in:ss=0:ns=24000:curve=tri" in c1 and "adelay=delays=84000S:all=1" in c1
    assert g["inputs"][1]["seek_s"] == "2.000000"                 # (5 s − 0.25 s) − 2 s, whole seconds
    assert "atrim=start_sample=132000:end_sample=240000" in c1     # 4.75 s − 2 s; 2.25 s of source


def test_no_crossfade_leaves_the_m6_graph_unchanged():
    a = _aitem(1, 0, 0, 2_000_000)
    b = _aitem(2, 2_000_000, 5_000_000, 7_000_000)
    d = {"settings": {"sample_rate": 48000}, "master": {"gain_db": 0.0, "loudness_target": "off", "limiter": False},
         "tracks": [{"id": "t_a1", "kind": "audio", "role": "dialogue", "gain_db": 0.0, "muted": False,
                     "solo": False, "duck": None, "items": [a, b]}]}
    g = audiograph.build(d, {M1: audiograph.Facts(2, 10_000_000)}, (0, 5_000_000))
    assert "afade" not in g["filter_script"]
    assert "atrim=start_sample=0:end_sample=96000" in g["filter_script"]


def test_an_hdr_source_is_tone_mapped_and_sdr_is_not():
    hdr = {M1: compiler.Source("video", 1920, 1080, 600_000_000, hdr=True, fps=30.0)}
    p = compiler.plan(doc([vitem(1)]), hdr, OUT)
    assert compiler.TONEMAP in p.segments[0].script
    assert compiler.TONEMAP not in compiler.plan(doc([vitem(1)]), SRC, OUT).segments[0].script
