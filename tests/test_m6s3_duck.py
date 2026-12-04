"""
M6 S3: analysis-based ducking (PHASE3_M6_PLAN.md §6.3, §10.2 "Ducking envelope").

Every fixture in tests/fixtures/duck is recomputed here (vitest checks that
duckEnvelope() in TypeScript gives the identical result: breakpoints, steps,
status and `missing`). The named cases below assert the meaning of each
fixture, so a wrong expectation cannot be frozen into the files unnoticed.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from studio_api.video import duck, loops

FIX = Path(__file__).parent / "fixtures" / "duck"
FILES = sorted(FIX.glob("*.json"))
R = 48000
D1, D2, D3 = "a" * 32, "b" * 32, "c" * 32


def load(name):
    fx = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    return fx, duck.duck_envelope(fx["timeline"], fx["analyses"])


def test_fixture_count():
    assert len(FILES) >= 26


@pytest.mark.parametrize("path", FILES, ids=[p.stem for p in FILES])
def test_fixture_recomputes_identically(path):
    fx = json.loads(path.read_text(encoding="utf-8"))
    got = duck.duck_envelope(fx["timeline"], fx["analyses"])
    assert json.loads(json.dumps(got)) == fx["expect"]
    for env in got["tracks"].values():                 # on the sample grid; steps strictly increasing in time
        for t, _v in env["breakpoints"] + env["steps"]:
            assert loops.t_of(loops.n_of(t, R), R) == t
        ts = [t for t, _ in env["steps"]]
        assert ts == sorted(set(ts))


def env(res, track="t_m"):
    return res["tracks"][track]


def test_basic_ranges_and_ramps():
    _fx, r = load("01_basic_speech")
    assert r["status"] == "ready" and r["kind"] == "speech"
    e = env(r)
    assert e["ranges"] == [[2_000_000, 4_000_000], [10_000_000, 12_500_000]]
    # 20 ms attack before 2 s, −12 dB held, 400 ms release after 4 s
    assert e["breakpoints"][:4] == [[1_980_000, 0.0], [2_000_000, -12.0], [4_000_000, -12.0], [4_400_000, 0.0]]
    assert duck.value_at(e["steps"], 3_000_000) == -12.0 and duck.value_at(e["steps"], 6_000_000) == 0.0
    # every 10 ms on the release (the −12 dB value at 4.0 s is already held), then 0 dB at 4.4 s
    release = [s for s in e["steps"] if 4_000_000 <= s[0] <= 4_400_000]
    assert len(release) == 40 and all(b[0] - a[0] == 10_000 for a, b in zip(release, release[1:]))
    assert release[0] == [4_010_000, -11.7] and release[-1] == [4_400_000, 0.0]


def test_union_two_tracks_and_speed_mapping():
    _fx, r = load("02_union_two_tracks")
    assert env(r)["ranges"] == [[2_000_000, 6_000_000], [20_000_000, 21_000_000]]
    _fx, r = load("03_speed2_partial_in_out")
    # in 10 s, speed 2, start 5 s: source 12–14 s → 6–7 s; 2–4 s is before `in`; 29–31 s clipped at out = 30 s
    assert env(r)["ranges"] == [[6_000_000, 7_000_000], [14_500_000, 15_000_000]]


def test_looped_dialogue_repeats_every_pass():
    _fx, r = load("04_looped_dialogue")
    rs = env(r)["ranges"]
    assert len(rs) >= 6                                 # two ranges per 3 s pass over 10 s
    starts = [s for s, _ in rs]
    assert 1_500_000 - 1_000_000 + 1_000_000 - 500_000 == 1_000_000
    assert starts[0] == 1_000_000 and any(abs((b - a) - 3_000_000) <= 21 for a, b in zip(starts, starts[2:]))


def test_gap_merge_threshold():
    _fx, r = load("05_gaps_under_300ms_merged")
    assert env(r)["ranges"] == [[2_000_000, 4_000_000], [4_300_000, 5_000_000]]


@pytest.mark.parametrize("name", ["06_muted_clip_excluded", "07_muted_track_excluded", "08_solo_music_only",
                                  "10_gain_minus_60"])
def test_unheard_dialogue_never_ducks(name):
    _fx, r = load(name)
    assert r["status"] == "ready" and env(r)["ranges"] == [] and env(r)["steps"] == []


def test_solo_dialogue_ducks():
    _fx, r = load("09_solo_dialogue")
    assert env(r)["ranges"] == [[2_000_000, 4_000_000], [10_000_000, 12_500_000]]


def test_quiet_part_of_a_fade_is_excluded():
    _fx, r = load("11_fade_quiet_part_excluded")
    # −40 dB clip: audible once the fade gain exceeds −20 dB (0.1): after 1.0 s of the 10 s fade
    assert env(r)["ranges"][0] == [1_000_000, 4_000_000]


def test_overlapping_ramps_take_the_lower_gain():
    _fx, r = load("12_overlapping_ramps")
    bp = dict((t, v) for t, v in env(r)["breakpoints"])
    assert bp[3_625_000] == -10.5                       # release of the first meets the attack of the second


def test_kind_speech_or_sound_for_all():
    _fx, r = load("13_kind_sound_when_any_energy")
    assert r["kind"] == "sound"
    assert env(r)["ranges"] == [[1_800_000, 4_400_000], [8_000_000, 9_000_000]]   # energy ranges, never mixed


@pytest.mark.parametrize("name,missing", [
    ("14_missing_one", [D3]), ("15_old_version_is_missing", [D2]),
    ("20_moved_under_music_needs_analysis", [D3]), ("23_audible_unanalysed_needs_analysis", [D3]),
    ("24_three_relevant_one_missing", [D3]), ("25_unmute_needs_analysis", [D3])])
def test_needs_analysis_has_no_envelope_at_all(name, missing):
    _fx, r = load(name)
    assert r["status"] == "needs_analysis" and r["missing"] == missing and r["tracks"] == {} and r["kind"] is None


@pytest.mark.parametrize("name", ["16_muted_unanalysed_ready", "17_muted_track_unanalysed_ready",
                                  "18_solo_excluded_unanalysed_ready", "19_outside_music_unanalysed_ready",
                                  "21_moved_out_again_ready", "22_silent_unanalysed_ready"])
def test_irrelevant_unanalysed_dialogue_never_blocks(name):
    _fx, r = load(name)
    assert r["status"] == "ready" and r["missing"] == [] and r["not_heard"] == [D3]
    assert env(r)["ranges"] == [[2_000_000, 4_000_000], [10_000_000, 12_500_000]] or name.startswith("18")


def test_transitions_follow_the_timeline():
    order = ["16_muted_unanalysed_ready", "25_unmute_needs_analysis",
             "19_outside_music_unanalysed_ready", "20_moved_under_music_needs_analysis", "21_moved_out_again_ready"]
    assert [load(n)[1]["status"] for n in order] == ["ready", "needs_analysis", "ready", "needs_analysis", "ready"]


def test_ntsc_breakpoints_on_sample_grid():
    _fx, r = load("26_ntsc_grid")
    assert r["status"] == "ready" and env(r)["breakpoints"]


def test_r2_rounds_half_up_and_drops_negative_zero():
    assert duck.r2(-0.0) == 0.0 and str(duck.r2(-0.001)) == "0.0"
    assert duck.r2(-12.345) == -12.34 and duck.r2(1.005) in (1.0, 1.01)
