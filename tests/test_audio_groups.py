"""M7 review item 2: more than 32 audio items are mixed in groups (PHASE3_PLAN §4.3 item 5).

- graph structure (pure): with at most 32 heard clips the graph is the M6 one (no groups); above,
  every graph (each group and the final one) has at most 32 inputs, a group only mixes clips of one
  track (or earlier groups of that track), groups come in dependency order, and every heard clip is
  used exactly once;
- measured: the grouped mix equals the single-graph mix of the same timeline (clip gain, fades,
  speed, track gain, analysis-based ducking, two-pass loudness, limiter) to float rounding, and 1100
  clips (two levels of groups) rebuild their source sample for sample.

The identity of the ≤ 32 graph with the accepted build was also checked against every build() call
of test_audiograph.py and the M7 render tests (reported in PHASE3_REPORT.md).
"""
from __future__ import annotations

import shutil

import numpy as np
import pytest

import renderlib as rl
from studio_api.video import audiograph, render, render_job
from test_render_measured import TONE, aitem, files_of, fx, mkdoc  # noqa: F401  (fx is a fixture)

US = 1_000_000


def mids(n):
    return [f"{i:032x}" for i in range(1, n + 1)]


def one_track_doc(n, clip_us=100_000, mid=TONE, **item_kw):
    items = [aitem(i, mid, i * clip_us, (i * clip_us) % (9 * US), (i * clip_us) % (9 * US) + clip_us, **item_kw)
             for i in range(n)]
    return mkdoc(atracks=[items])


def leaves(g, k_or_final, seen=None):
    """The clip inputs a graph mixes, through its groups: [(media_id, track index of the graph)]."""
    graph = g if k_or_final == "final" else g["groups"][k_or_final]
    out = []
    for inp in graph["inputs"]:
        if "group" in inp:
            assert k_or_final == "final" or inp["group"] < k_or_final, "a group uses a later group"
            out += leaves(g, inp["group"])
        else:
            out.append(inp["media_id"])
    return out


# ── structure ──────────────────────────────────────────────────────────────

def test_32_clips_make_the_single_m6_graph_and_33_are_grouped():
    g32 = audiograph.build(one_track_doc(32), {}, (0, 4 * US))
    assert g32["groups"] == [] and len(g32["inputs"]) == 32
    assert not any("group" in i for i in g32["inputs"])
    g33 = audiograph.build(one_track_doc(33), {}, (0, 4 * US))
    assert [len(x["inputs"]) for x in g33["groups"]] == [32, 1]
    assert g33["inputs"] == [{"group": 0, "seek_s": "0.000000"}, {"group": 1, "seek_s": "0.000000"}]
    assert "amix=inputs=32:normalize=0:duration=longest" in g33["groups"][0]["filter_script"]
    assert any("33 clips: mixed in 2 group(s)" in n for n in g33["notes"])


def test_muted_and_out_of_range_clips_do_not_count():
    d = one_track_doc(40)
    for it in d["tracks"][0]["items"][:8]:
        it["muted"] = True
    assert audiograph.build(d, {}, (0, 4 * US))["groups"] == []              # 32 heard
    assert audiograph.build(one_track_doc(40), {}, (0, 3_200_000))["groups"] == []   # 32 in range


@pytest.mark.parametrize("tracks,per_track", [(1, 33), (1, 2000), (2, 17), (3, 20), (8, 250), (8, 5)])
def test_every_graph_has_at_most_32_inputs_and_groups_stay_in_their_track(tracks, per_track):
    ids = mids(tracks)
    d = mkdoc(atracks=[[aitem(t * 10_000 + i, ids[t], i * 10_000, 0, 10_000) for i in range(per_track)]
                       for t in range(tracks)])
    g = audiograph.build(d, {}, (0, per_track * 10_000))
    total = tracks * per_track
    if total <= audiograph.GROUP_MAX:
        assert g["groups"] == []
        return
    assert len(g["inputs"]) <= audiograph.GROUP_MAX
    assert all(len(x["inputs"]) <= audiograph.GROUP_MAX for x in g["groups"])
    for k in range(len(g["groups"])):
        assert len(set(leaves(g, k))) == 1, "a group mixes clips of two tracks"
    used = leaves(g, "final")
    assert len(used) == total and all(used.count(m) == per_track for m in ids)
    for x in [g, *g["groups"]]:
        assert set(audiograph.filters_used(x["filter_script"])) <= set(audiograph.ALLOWED_FILTERS)
    if (tracks, per_track) == (1, 2000):                     # 63 groups of clips, then 2 groups of groups
        assert len(g["groups"]) == 65 and len(g["inputs"]) == 2


# ── measured ───────────────────────────────────────────────────────────────

def _render_wav(fx, doc, name, envelope=None, loudness="off"):
    settings = render_job.validate_settings({"format": "wav", "captions": "none", "loudness": loudness}, doc)
    work = fx["dir"] / f"work_{name}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    env = render_job.Env(render.subprocess_run, lambda *a: None, lambda: False, lambda *a: None, work, fx["cache"])
    path, stats = render_job.produce(env, doc, settings, files_of(fx, doc), envelope, {})
    return rl.read_audio(path), stats


def _busy_doc():
    """45 clips: 40 touching pieces on the dialogue track (gains, fades, speeds, and a 40 ms crossfade on
    every other cut, where two clips of one group sound together), 5 on a ducked music track."""
    a = []
    for i in range(40):
        a.append(aitem(i, TONE, i * 150_000, (i * 230_000) % (8 * US), (i * 230_000) % (8 * US) + 150_000,
                       gain_db=-(i % 7), fade_in_us=20_000 if i % 3 == 0 else 0,
                       fade_out_us=30_000 if i % 4 == 0 else 0, speed=1.5 if i % 5 == 0 else 1.0))
    for it in a:
        if it["speed"] != 1.0:
            it["out_us"] = it["in_us"] + int(150_000 * it["speed"])
    for i in range(2, 40, 2):
        a[i]["transition_in"] = {"type": "crossfade", "duration_us": 40_000}
    m = [aitem(100 + i, TONE, i * 1_200_000, i * 500_000, i * 500_000 + 1_200_000, gain_db=-3.0) for i in range(5)]
    d = mkdoc(atracks=[a, m], loudness="-16")
    d["tracks"][1].update(role="music", gain_db=-2.0,
                          duck={"under": "dialogue", "amount_db": 12.0, "attack_ms": 20, "release_ms": 400})
    env = {"status": "ready", "kind": "sound",
           "tracks": {"t_a2": {"steps": [(0, 0.0), (1_500_000, -12.0), (3_000_000, -4.0), (4_500_000, 0.0)]}}}
    return d, env


def test_grouped_mix_equals_the_single_graph_mix(fx, monkeypatch):
    d, env = _busy_doc()
    g = audiograph.build(d, fx["afacts"], (0, 6 * US), envelope=env)
    assert [len(x["inputs"]) for x in g["groups"]] == [32, 8] and len(g["inputs"]) == 7
    grouped, st_g = _render_wav(fx, d, "grouped", env, "sequence")
    monkeypatch.setattr(audiograph, "GROUP_MAX", 10_000)                 # the same timeline as one graph
    single, st_s = _render_wav(fx, d, "single", env, "sequence")
    assert grouped.shape == single.shape and grouped.shape[0] == 6 * 48000
    diff = float(np.max(np.abs(grouped - single)))
    assert diff < 1e-4, diff                                               # float rounding (−80 dBFS)
    assert float(np.max(np.abs(single))) > 0.05                            # not silence


def test_1100_clips_rebuild_their_source_through_two_levels_of_groups(fx):
    clip = 9_000                                                           # 432 samples
    n = 1100
    d = one_track_doc(n, clip_us=clip)
    for it in d["tracks"][0]["items"]:
        it["in_us"], it["out_us"] = it["start_us"], it["start_us"] + clip  # each piece in its own place
    d["master"]["limiter"] = False
    g = audiograph.build(d, fx["afacts"], (0, n * clip))
    assert len(g["groups"]) == 37 and len(g["inputs"]) == 2               # 35 groups of clips, 2 of groups
    out, _ = _render_wav(fx, d, "many")
    src = rl.read_audio(fx["paths"][TONE])[: n * 432]
    assert out.shape == src.shape
    assert float(np.max(np.abs(out - src))) < 1e-4


# ── range-aware groups (second M7 review) ──────────────────────────────────
# A group WAV holds only the render range [out_a, out_b): a short range far from zero must not make
# group files with minutes or hours of leading silence. The renders below use their own cache folder.

def _render_range(fx, doc, name, cache, rng_us, envelope=None, loudness="off"):
    raw = {"format": "wav", "captions": "none", "loudness": loudness,
           "range": {"in_us": rng_us[0], "out_us": rng_us[1]}}
    settings = render_job.validate_settings(raw, doc)
    work = fx["dir"] / f"work_{name}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    cache.mkdir(exist_ok=True)
    env = render_job.Env(render.subprocess_run, lambda *a: None, lambda: False, lambda *a: None, work, cache)
    path, stats = render_job.produce(env, doc, settings, files_of(fx, doc), envelope, {})
    return path, stats


def _rebuild_doc(n, clip_us, t0_us):
    """n touching clips of clip_us from timeline t0_us; each plays the tone from (start − t0), so the mix
    of any range [a, b) is the tone's [a − t0, b − t0), sample for sample."""
    d = mkdoc(atracks=[[aitem(i, TONE, t0_us + i * clip_us, i * clip_us, (i + 1) * clip_us) for i in range(n)]])
    d["master"]["limiter"] = False
    return d


def _adelays(script):
    import re
    return [int(x) for x in re.findall(r"adelay=delays=(\d+)S", script)]


def test_a_short_range_far_from_zero_makes_range_sized_groups_and_validates_the_group_cache(fx, tmp_path):
    t0, clip = 600 * US, 45_000                        # 80 clips of 45 ms: timeline 600.0 → 603.6 s
    d = _rebuild_doc(80, clip, t0)
    a, b = t0 + 1 * US, t0 + 3 * US                     # 2 s from 10:01; clips 22 and 66 straddle the edges
    n = (b - a) * 48000 // US
    g = audiograph.build(d, fx["afacts"], (a, b))
    assert [len(x["inputs"]) for x in g["groups"]] == [32, 13] and len(g["inputs"]) == 2   # clips 22–66 heard
    for grp in g["groups"]:
        assert grp["samples"] == n
        assert max(_adelays(grp["filter_script"]), default=0) < n              # delays relative to the range
        assert f"apad=whole_len={n},atrim=end_sample={n}" in grp["filter_script"]
    # the clip that starts before the range keeps its tail: trimmed by out_a − S after its own chain
    s22 = (t0 + 22 * clip) * 48000 // US
    assert f"atrim=start_sample={a * 48000 // US - s22}" in g["groups"][0]["filter_script"]
    assert _adelays(g["filter_script"]) == [a * 48000 // US] * 2               # final graph: back to out_a

    cache = tmp_path / "cache"
    out_path, st = _render_range(fx, d, "far1", cache, (a, b))
    assert st["audio"]["groups"] == 2 and st["audio"]["groups_rendered"] == 2
    out = rl.read_audio(out_path)
    assert render.wav_samples(out_path) == n and out.shape[0] == n           # exactly the range
    src = rl.read_audio(fx["paths"][TONE])
    want = src[(a - t0) * 48000 // US:(b - t0) * 48000 // US]
    assert float(np.max(np.abs(out - want))) < 1e-4                          # aligned, no leading silence
    assert float(np.max(np.abs(out[:480]))) > 0.05                          # sound from the first 10 ms
    grp_files = sorted(cache.glob("*.grp.wav"))
    assert len(grp_files) == 2
    for f in grp_files:                                                      # range-sized files only
        assert render.wav_samples(f) == n
        assert f.stat().st_size < n * 8 + 4096

    # a repeat render whose final mix differs (master gain) reuses both valid group entries
    d["master"]["gain_db"] = -6.0
    out_path2, st2 = _render_range(fx, d, "far2", cache, (a, b))
    assert st2["audio"].get("groups_reused") == 2 and not st2["audio"].get("groups_rendered")
    out2 = rl.read_audio(out_path2)
    assert out2.shape[0] == n and float(np.max(np.abs(out2 - want * 10 ** (-6 / 20)))) < 1e-4

    # a truncated entry (bytes cut off, header unchanged) and a garbage entry are rendered again
    raw0 = grp_files[0].read_bytes()
    grp_files[0].write_bytes(raw0[: len(raw0) // 2])
    grp_files[1].write_bytes(b"not a wav")
    d["master"]["gain_db"] = -3.0
    out_path3, st3 = _render_range(fx, d, "far3", cache, (a, b))
    assert st3["audio"].get("groups_invalid") == 2 and st3["audio"].get("groups_rendered") == 2
    assert all(render.wav_samples(f) == n for f in grp_files)
    out3 = rl.read_audio(out_path3)
    assert out3.shape[0] == n and float(np.max(np.abs(out3 - want * 10 ** (-3 / 20)))) < 1e-4


def test_1100_clips_far_from_zero_rebuild_their_range_through_two_levels_of_groups(fx, tmp_path):
    t0, clip = 300 * US, 9_000                                               # 432 samples a clip
    d = _rebuild_doc(1100, clip, t0)
    a, b = t0 + 300_000, t0 + 9_900_000                                      # 9.6 s: 1067 clips heard
    n = (b - a) * 48000 // US
    g = audiograph.build(d, fx["afacts"], (a, b))
    assert len(g["inputs"]) == 2 and len(g["groups"]) == 36                  # 34 groups of clips, 2 of groups
    assert all(x["samples"] == n and len(x["inputs"]) <= audiograph.GROUP_MAX for x in g["groups"])
    level2 = [x for x in g["groups"] if all("group" in i for i in x["inputs"])]
    assert len(level2) == 2 and all(_adelays(x["filter_script"]) == [] for x in level2)   # same range: no shift
    cache = tmp_path / "cache"
    out_path, st = _render_range(fx, d, "far_many", cache, (a, b))
    out = rl.read_audio(out_path)
    assert render.wav_samples(out_path) == n and out.shape[0] == n
    src = rl.read_audio(fx["paths"][TONE])
    assert float(np.max(np.abs(out - src[300 * 48:9_900 * 48]))) < 1e-4
    assert all(render.wav_samples(f) == n for f in cache.glob("*.grp.wav"))
    assert len(list(cache.glob("*.grp.wav"))) == 36


def test_grouped_mix_of_a_range_far_from_zero_equals_the_single_graph(fx, tmp_path, monkeypatch):
    """The busy 45-clip timeline (fades, speed, crossfades across group boundaries, track gain, ducking,
    two-pass loudness, limiter) moved to 2 min, rendered for a 4 s range that cuts through clips."""
    d, env = _busy_doc()
    shift = 120 * US
    for t in d["tracks"]:
        for it in t["items"]:
            it["start_us"] += shift
    env["tracks"]["t_a2"]["steps"] = [(t + shift, v) for t, v in env["tracks"]["t_a2"]["steps"]]
    a, b = shift + 1_100_000, shift + 5_100_000
    g = audiograph.build(d, fx["afacts"], (a, b), envelope=env)
    assert g["groups"] and all(x["samples"] == 4 * 48000 for x in g["groups"])
    p_g, st_g = _render_range(fx, d, "far_grouped", tmp_path / "c1", (a, b), env, "sequence")
    monkeypatch.setattr(audiograph, "GROUP_MAX", 10_000)
    p_s, st_s = _render_range(fx, d, "far_single", tmp_path / "c2", (a, b), env, "sequence")
    assert st_g["audio"]["groups"] >= 1 and st_s["audio"]["groups"] == 0
    grouped, single = rl.read_audio(p_g), rl.read_audio(p_s)
    assert grouped.shape == single.shape and grouped.shape[0] == 4 * 48000
    assert float(np.max(np.abs(grouped - single))) < 1e-4
    assert float(np.max(np.abs(single))) > 0.05
