"""
M6 S3: looped audio items (PHASE3_M6_PLAN.md §5.3, §10.2 "Loop schema and lifecycle").

  * every shared fixture in tests/fixtures/loop is recomputed (so the files
    cannot drift from the code; vitest checks the TypeScript twin against the
    same files);
  * every edit result is checked against the §5.3 formula on EVERY sample:
    the edited pieces sound identical to the original over the kept ranges;
  * frame-grid edit points at 30000/1001 fps convert once: 100 alternating
    splits and trims leave no drift;
  * the CutPlan applier cuts a looped music item (φ ≠ 0) by two ranges;
  * validation: loop fields on audio items only, schema stays 1.
Validation edge cases (B at 1 s and 10 min ± 1 sample, φ = B, speed, link,
L < B − φ, overlap at the looped end, 4 h, the 512 MiB budget for stereo and
mono at the limit ± 1) are shared fixtures 15–35 in tests/fixtures/timeline,
run by test_video_timeline.py and by vitest.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from studio_api.video import cutplan, loops
from studio_api.video.timeline import MediaFacts, TimelineError, validate_timeline

FIX = Path(__file__).parent / "fixtures" / "loop"
R = 48000

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("make_s3_fixtures", Path(__file__).parents[1] / "tools" / "make_s3_fixtures.py")
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)


def src_samples(it, k0: int, n: int) -> np.ndarray:
    """Source sample indices heard at timeline samples S+k0 … S+k0+n−1 (looped or plain)."""
    k = np.arange(k0, k0 + n, dtype=np.int64)
    if loops.is_looped(it):
        p = loops.params(it, R)
        return p["I"] + np.mod(p["phi"] + k, p["B"])
    return loops.n_of(it["in_us"], R) + k


def assert_same_sound(orig, pieces, origins):
    """Each piece, over its whole length, plays what the original (formula
    extended beyond its ends) plays from the matching original sample."""
    S0 = loops.n_of(orig["start_us"], R)
    for piece, origin in zip(pieces, origins):
        L = loops.n_of(loops.extent_us(piece), R)
        assert L >= 1
        if not loops.is_looped(orig):
            # a plain original has no formula past its own end (Loop to fill then wraps to its in point)
            L = min(L, loops.n_of(loops.item_end_us(orig), R) - origin)
            got = src_samples(piece, 0, loops.n_of(loops.extent_us(piece), R))
            body = loops.params(piece, R)["B"]
            assert np.array_equal(got[body:], got[:len(got) - body])          # then it repeats every B samples
        got = src_samples(piece, 0, L)
        want = src_samples(orig, origin - S0, L)
        bad = np.nonzero(got != want)[0]
        assert bad.size == 0, f"{piece['id']}: first mismatch at sample {bad[:1]}"


FILES = sorted(FIX.glob("edit_*.json"))


def test_fixture_count():
    assert len(FILES) >= 16 and len(list(FIX.glob("segments_*.json"))) == 2


@pytest.mark.parametrize("path", FILES, ids=[p.stem for p in FILES])
def test_loop_edit_fixture(path):
    fx = json.loads(path.read_text(encoding="utf-8"))
    it, op, exp = fx["item"], fx["op"], fx["expect"]
    if "error" in exp:
        with pytest.raises(ValueError):
            gen.apply_op(copy.deepcopy(it), op)
        return
    items, origins = gen.apply_op(copy.deepcopy(it), op)
    assert items == exp["items"] and origins == exp["origins"]
    assert_same_sound(it, items, origins)
    if op["kind"] == "ripple" and len(items) == 2:
        # the right piece starts at a and continues exactly where the sound was at b
        assert loops.n_of(items[1]["start_us"], R) == op["a"]
    if op["kind"] == "move":
        assert items[0]["loop"]["phase_us"] == it["loop"]["phase_us"]


def test_remove_loop_is_identical_sound_and_refused_otherwise():
    it = gen.base_item(loop={"length_us": loops.t_of(20_000, R), "phase_us": loops.t_of(48_000, R)})
    plain = loops.remove_loop(it, R)
    assert "loop" not in plain
    assert_same_sound(it, [plain], [loops.n_of(it["start_us"], R)])
    with pytest.raises(ValueError):
        loops.remove_loop(gen.base_item(), R)          # L > B − φ: would change the sound


@pytest.mark.parametrize("name", ["segments_all", "segments_visible"])
def test_segments_fixture(name):
    fx = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    it, op = fx["item"], fx["op"]
    segs = loops.segments(it, op["a_us"], op["b_us"], R)
    assert segs == fx["expect"]["segments"]
    assert loops.boundaries(it, R) == fx["expect"]["boundaries"]
    p = loops.params(it, R)
    for s in segs:                                    # each segment is one contiguous run of the formula
        got = src_samples(it, s["start_n"] - p["S"], s["end_n"] - s["start_n"])
        assert got[0] == s["src_n"] and np.all(np.diff(got) == 1)
    starts = [s["start_n"] for s in segs if s["pass_start"]]
    assert set(starts) <= set(fx["expect"]["boundaries"])


def test_ntsc_alternating_splits_and_trims_do_not_drift():
    """Edit points on the 30000/1001 frame grid are converted to samples once;
    100 alternating splits and trims keep every piece on the formula."""
    num, den = 30000, 1001
    from studio_api.video.timebase import time_of
    orig = gen.base_item(loop={"length_us": 600_000_000, "phase_us": 1_234_567})
    S0 = loops.n_of(orig["start_us"], R)
    pieces = [(orig, S0)]                               # (piece, origin sample in the original)
    frame = 37
    for i in range(100):
        piece, origin = pieces[-1]
        p = loops.params(piece, R)
        frame += 41
        at_us = time_of(frame, num, den)
        at = loops.n_of(at_us, R)
        if not (p["S"] < at < p["S"] + p["L"]):
            continue
        if i % 2 == 0:
            left, right = loops.split(piece, at, R)
            pieces[-1] = (left, origin)
            pieces.append((right, origin + (at - p["S"])))
        else:
            d = at - p["S"]
            trimmed = loops.trim_start(piece, d, R)
            pieces[-1] = (trimmed, origin + d)
    assert len(pieces) > 40
    for piece, origin in pieces:
        assert_same_sound(orig, [piece], [origin])


def test_cutplan_two_ranges_fixture_and_formula():
    fx = json.loads((FIX / "cutplan_two_ranges.json").read_text(encoding="utf-8"))
    out, report = cutplan.apply_plan(fx["base"], fx["plan"], [o["id"] for o in fx["plan"]["ops"]], {gen.M: "audio"})
    items = out["tracks"][1]["items"]
    assert items == fx["expect"]["items"] and report["removed"] == fx["expect"]["removed"]
    orig = fx["base"]["tracks"][1]["items"][0]
    m = cutplan.Mapping([tuple(r) for r in report["removed"]])
    # each kept piece corresponds to the base sample it was cut from
    kept = cutplan.subtract([(orig["start_us"], loops.item_end_us(orig))], m.R)
    assert len(kept) == len(items) == 3
    for (x, _y), piece in zip(kept, items):
        assert loops.n_of(piece["start_us"], R) == loops.n_of(m(x), R)
        assert_same_sound(orig, [piece], [loops.n_of(x, R)])
    assert loops.params(items[0], R)["phi"] != 0
    validate_timeline(out, gen.lookup)                 # the result is a valid document


def test_cutplan_pieces_share_boundaries_on_ntsc_grid():
    """On a 30000/1001 grid a cut never leaves pieces overlapping by a sample."""
    base = gen.doc([gen.atrack("t_m", "music", [gen.aitem("c_l", gen.M, 1_001_000, 3_000_000, 10_000_000,
                                                           loop={"length_us": 60_000_000, "phase_us": 2_500_000})])],
                   fps=(30000, 1001))
    base, _d, _w = validate_timeline(base, gen.lookup)
    for k in range(1, 30):
        a = 1_001_000 + k * 1_234_567
        plan = {"goal": "remove_silences", "ripple_tracks": ["t_m"],
                "ops": [{"id": "o_1", "op": "remove_range", "start_us": a, "end_us": a + 700_701},
                        {"id": "o_2", "op": "remove_range", "start_us": a + 2_002_002, "end_us": a + 3_003_003}]}
        out, _r = cutplan.apply_plan(base, plan, ["o_1", "o_2"], {gen.M: "audio"})
        validate_timeline(out, gen.lookup)            # raises on any overlap


def test_loop_field_only_on_audio_items_and_schema_unchanged():
    raw = gen.doc([{"id": "t_v", "kind": "video", "name": "V", "items": [
        {"id": "c_v", "media_id": gen.D1, "start_us": 0, "in_us": 0, "out_us": 1_000_000,
         "loop": {"length_us": 5_000_000}}]}])
    with pytest.raises(TimelineError, match="unknown field 'loop'"):
        validate_timeline(raw, gen.lookup)
    plain = gen.doc([gen.atrack("t_m", "music", [gen.aitem("c_p", gen.M, 0, 0, 1_000_000)])])
    d, _dur, _w = validate_timeline(plain, gen.lookup)
    assert d["schema"] == 1 and "loop" not in d["tracks"][0]["items"][0]   # older documents are unchanged
    nul = gen.doc([gen.atrack("t_m", "music", [gen.aitem("c_p", gen.M, 0, 0, 1_000_000, loop=None)])])
    d, _dur, _w = validate_timeline(nul, gen.lookup)
    assert "loop" not in d["tracks"][0]["items"][0]


def test_validator_snaps_loop_to_the_sample_grid():
    raw = gen.doc([gen.atrack("t_m", "music", [gen.aitem("c_l", gen.M, 1_000_007, 1_000_003, 3_000_011,
                                                         loop={"length_us": 5_000_013, "phase_us": 13})])])
    d, dur, _w = validate_timeline(raw, gen.lookup)
    it = d["tracks"][0]["items"][0]
    for v in (it["start_us"], it["in_us"], it["out_us"], it["loop"]["length_us"], it["loop"]["phase_us"]):
        assert loops.t_of(loops.n_of(v, R), R) == v
    assert loops.n_of(it["start_us"] + it["loop"]["length_us"], R) == loops.n_of(it["start_us"], R) + loops.n_of(it["loop"]["length_us"], R)
    assert dur >= it["start_us"] + it["loop"]["length_us"]


def test_memory_budget_message_names_the_total():
    fx = json.loads((Path(__file__).parent / "fixtures" / "timeline" / "32_loop_memory_stereo_plus_item.json").read_text("utf-8"))
    lookup = lambda mid: MediaFacts(**{k: v for k, v in fx["media"][mid].items() if k != "audio_channels"},  # noqa: E731
                                    channels=fx["media"][mid]["audio_channels"]) if mid in fx["media"] else None
    with pytest.raises(TimelineError) as ei:
        validate_timeline(fx["timeline"], lookup)
    assert "looped music uses too much memory (512.4 MiB of 512 MiB)" in ei.value.message
