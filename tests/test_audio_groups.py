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
