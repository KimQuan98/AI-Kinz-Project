"""
Block merging (PHASE3_M6_PLAN.md §2.4, §10.2): a fake engine with jitter,
S = 60 s and O = 10 s, ground-truth word lists, and one fixture per revision 3
and revision 4 case. Times in the fixtures are integer milliseconds.

Overlap of the first boundary: [60 000, 70 000); inner overlap (margin O/6)
[61 666, 68 334]; centre 65 000.
"""
import json
import random

import pytest

from studio_api.video import transcript_merge as tm

S, O = 60_000, 10_000
S1, E0 = 60_000, 70_000
CENTRE = 65_000


# ── helpers ────────────────────────────────────────────────────────────────

def w(text, s, e, p=0.9):
    return {"word": " " + text, "start": s, "end": e, "p": p}


def block(start, end, words, per_seg=5):
    words = sorted(words, key=lambda x: x["start"])
    segs = []
    for i in range(0, len(words), per_seg):
        ws = words[i:i + per_seg]
        segs.append({"start": ws[0]["start"], "end": max(x["end"] for x in ws),
                     "text": "".join(x["word"] for x in ws).strip(), "avg_logprob": -0.2,
                     "no_speech_prob": 0.01, "words": ws})
    return {"start": start, "end": end, "segments": segs}


def pair(b0, b1, end1=130_000):
    return [block(0, E0, b0), block(S1, end1, b1)]


def carpet(prefix="c", start=S1, end=E0, step=400, length=None, shift=0):
    """Contiguous words (no gaps) named c0, c1, … over [start, end)."""
    out, k, t = [], 0, start
    while t < end:
        out.append(w(f"{prefix}{k}", t + shift, t + shift + (length or step)))
        k, t = k + 1, t + step
    return out


def merged_words(res):
    return [x for s in res["segments"] for x in s["words"]]


def texts(res):
    return [x["word"].strip() for x in merged_words(res)]


def check_invariants(res):
    ws = merged_words(res)
    for x in ws:
        assert x["end"] > x["start"], x
    for a, b in zip(ws, ws[1:]):
        assert b["start"] >= a["start"]
    for s in res["segments"]:
        assert s["text"] == "".join(x["word"] for x in s["words"]).strip()
        assert s["end"] > s["start"]
    for a, b in zip(res["segments"], res["segments"][1:]):
        assert a["end"] <= b["start"], (a, b)


def b1(res):
    return res["blocks"][0]


def outcomes(res):
    return sorted((u["outcome"], u["text"].strip()) for u in b1(res)["uncertain_words"])


# ── the fake engine ────────────────────────────────────────────────────────

def truth_with_pauses(seed, duration=150_000):
    rnd = random.Random(seed)
    out, t, k = [], 300, 0
    while t < duration - 2000:
        for _ in range(rnd.randint(6, 10)):
            d = rnd.randint(250, 400)
            if t + d >= duration:
                break
            out.append((f"w{k}", t, t + d))
            k += 1
            t += d + rnd.randint(30, 80)
        t += rnd.randint(400, 2000)
    return out


def fake_blocks(truth, duration, jitter=0, seed=0, shift=None, relabel=None):
    """What a fake engine reports per block: the truth words whose start lies
    in the block (a word reaching past the block end is truncated there; a
    word starting just before the block start is heard from the block start
    if at least half of it is inside), with ±jitter ms per block copy."""
    rnd = random.Random(seed)
    out = []
    for k, (bs, be) in enumerate(tm.plan_blocks(duration, S, O)):
        ws = []
        for text, s, e in truth:
            if s < bs:
                if e > bs and (e - bs) * 2 >= (e - s):
                    s = bs                                       # truncated at the start edge
                else:
                    continue
            if s >= be:
                continue
            e = min(e, be)                                       # truncated at the end edge
            j = rnd.randint(-jitter, jitter) if jitter else 0
            ss = max(bs, s + j + (shift or {}).get(k, 0))
            ee = min(be, max(ss + 1, e + j + (shift or {}).get(k, 0)))
            label = relabel(k, text, s) if relabel else text
            ws.append(w(label, ss, ee))
        out.append(block(bs, be, ws))
    return out


def assert_no_loss_no_dup(res, truth):
    got = texts(res)
    assert sorted(got) == sorted(t for t, _, _ in truth), set(got) ^ {t for t, _, _ in truth}


# ── no loss, no duplication ────────────────────────────────────────────────

@pytest.mark.parametrize("seed", range(6))
def test_jitter_joint_gap_cut_keeps_every_word_once(seed):
    truth = truth_with_pauses(seed)
    res = tm.merge_blocks(fake_blocks(truth, 150_000, jitter=80, seed=seed))
    assert_no_loss_no_dup(res, truth)
    check_invariants(res)
    cuts = [b for b in res["blocks"] if b["cut_after"] is not None]
    assert len(cuts) == 2
    assert all(b["reliable"] and b["cut_method"] == "joint_gap" for b in cuts), cuts
    assert res["boundary_flags"] == 0


def test_word_crossing_the_stride_is_kept_once():
    """59.8–60.4 s crosses the stride (block 1's start): block 0 is
    authoritative there and keeps it; block 1's truncated copy is dropped."""
    truth = [("before", 58_000, 58_400), ("crossing", 59_800, 60_400)] + \
            [(f"x{k}", 61_000 + 500 * k, 61_400 + 500 * k) for k in range(16)]
    res = tm.merge_blocks(fake_blocks(truth, 100_000))
    assert_no_loss_no_dup(res, truth)
    x = next(v for v in merged_words(res) if v["word"].strip() == "crossing")
    assert (x["start"], x["end"]) == (59.8, 60.4)


def test_word_crossing_block_0_end_keeps_block_1_offset_times():
    """69.8–70.4 s crosses block 0's end (70 s): block 0 heard it truncated
    (69.8–70.0, its unreliable edge, dropped to edge_dropped); block 1 heard
    it whole at local 9.8–10.4 s + its 60 s offset → kept once, ±1 ms."""
    truth = [(f"x{k}", 61_000 + 500 * k, 61_400 + 500 * k) for k in range(16)] + [("crossing", 69_800, 70_400)]
    blocks = fake_blocks(truth, 100_000)
    res = tm.merge_blocks(blocks)
    assert_no_loss_no_dup(res, truth)
    x = next(v for v in merged_words(res) if v["word"].strip() == "crossing")
    assert abs(x["start"] - 69.8) <= 0.001 and abs(x["end"] - 70.4) <= 0.001
    assert any(d["text"].strip() == "crossing" and d["reason"] == "edge" for d in b1(res)["edge_dropped"])
    assert b1(res)["reliable"]


def test_continuous_speech_uses_an_anchor_and_is_reliable():
    truth = [(f"w{k}", 300 * k, 300 * k + 300) for k in range(400)]       # 120 s, no gaps
    res = tm.merge_blocks(fake_blocks(truth, 120_000, shift={1: 40}))
    assert_no_loss_no_dup(res, truth)
    check_invariants(res)
    b = b1(res)
    assert b["cut_method"] == "aligned" and b["reliable"] and b["risk"] == 0
    assert res["boundary_flags"] == 0


def test_disagreement_uses_the_midpoint_and_is_flagged():
    truth = [(f"w{k}", 300 * k, 300 * k + 300) for k in range(400)]
    res = tm.merge_blocks(fake_blocks(truth, 120_000, relabel=lambda k, t, s: ("z" + t) if k == 1 and s < E0 else t))
    b = b1(res)
    assert b["cut_method"] == "midpoint" and not b["reliable"]
    assert res["boundary_flags"] == 1
    check_invariants(res)
    sm = tm.summary(res["blocks"])
    assert sm["uncertain_boundaries"] == 1 and "no reliable cut found" in sm["boundaries"][0]["message"]


def test_edge_words_never_anchor_and_edge_only_words_are_not_flagged():
    b0 = carpet(end=69_600) + [w("ghost", 69_700, 69_990)]          # only block 0 heard it, at its end edge
    b1w = carpet(end=E0) + carpet("d", E0, 75_000)
    res = tm.merge_blocks(pair(b0, b1w))
    b = b1(res)
    assert b["reliable"] and b["cut_method"] == "aligned"
    assert [d["text"].strip() for d in b["edge_dropped"]] == ["ghost"]
    assert "ghost" not in texts(res)
    bd = tm.Boundary([tm.Word(0, 0, x["start"], x["end"], x["word"], 0.9, tm.normalise(x["word"])) for x in b0],
                     [tm.Word(1, 0, x["start"], x["end"], x["word"], 0.9, tm.normalise(x["word"])) for x in b1w],
                     S1, E0, 1)
    for c in bd.anchor_candidates():                              # no anchor outside the inner overlap
        assert bd.lo * 2 <= bd.right[c.anchor[1]].mid2 <= bd.hi * 2


def test_segments_are_rebuilt_from_kept_words():
    truth = [(f"w{k}", 300 * k, 300 * k + 300) for k in range(400)]
    res = tm.merge_blocks(fake_blocks(truth, 120_000, shift={1: 40}))
    check_invariants(res)
    assert " ".join(s["text"] for s in res["segments"]).split() == [t for t, _, _ in truth]
    assert any(s["trimmed"] for s in res["segments"])


# ── revision 3: partial disagreement ───────────────────────────────────────

def test_extra_word_in_block_0_that_a_cut_can_keep():
    b0 = carpet() + [w("zebra", 62_300, 62_350)]
    res = tm.merge_blocks(pair(b0, carpet()))
    assert "zebra" in texts(res)
    assert b1(res)["reliable"] and b1(res)["cut_method"] == "aligned"


def test_extra_word_in_block_0_that_every_cut_discards():
    b0 = carpet() + [w("zebra", 68_300, 68_330)]                 # after the last inner anchor
    res = tm.merge_blocks(pair(b0, carpet()))
    b = b1(res)
    assert not b["reliable"] and b["cut_method"] == "aligned_uncertain"
    assert outcomes(res) == [("possible_loss", "zebra")]
    assert b["uncertain_words"][0]["block"] == 0
    assert tm.summary(res["blocks"])["totals"] == {"possible_loss": 1}


def test_extra_word_in_block_1_that_a_cut_can_keep():
    b1w = carpet() + [w("yak", 67_300, 67_350)]
    res = tm.merge_blocks(pair(carpet(), b1w))
    assert "yak" in texts(res)
    assert b1(res)["reliable"]


def test_extra_word_in_block_1_that_every_cut_discards():
    b1w = carpet() + [w("yak", 61_700, 61_750)]                  # before the first inner anchor
    res = tm.merge_blocks(pair(carpet(), b1w))
    b = b1(res)
    assert not b["reliable"] and b["cut_method"] == "aligned_uncertain"
    assert outcomes(res) == [("possible_loss", "yak")]
    assert b["uncertain_words"][0]["block"] == 1


def test_insertions_on_both_sides_of_the_anchor():
    b0 = carpet() + [w("zebra", 68_100, 68_150)]                 # block 0 extra, late
    b1w = carpet() + [w("yak", 61_700, 61_750)]                  # block 1 extra, early
    res = tm.merge_blocks(pair(b0, b1w))
    b = b1(res)
    assert b["cut_method"] == "aligned_uncertain" and not b["reliable"]
    assert outcomes(res) == [("possible_loss", "yak"), ("possible_loss", "zebra")]


def _repeat_fixture(missing_one, late=False):
    base = 67_600 if late else 64_000
    c0 = [x for x in carpet() if not base <= x["start"] < base + 400]
    c1 = list(c0)
    nos0 = [w("no", base, base + 120), w("no", base + 140, base + 260), w("no", base + 280, base + 400)]
    nos1 = [w("no", base + 10, base + 130), w("no", base + 150, base + 270)] + \
           ([] if missing_one else [w("no", base + 290, base + 400)])
    return pair(c0 + nos0, c1 + nos1)


def test_repeated_words_align_the_same_way_every_run_and_never_anchor():
    blocks = _repeat_fixture(missing_one=False)
    runs = {json.dumps(tm.merge_blocks(json.loads(json.dumps(blocks))), sort_keys=True) for _ in range(5)}
    assert len(runs) == 1
    left = [tm.Word(0, 0, x["start"], x["end"], x["word"], 0.9, tm.normalise(x["word"]))
            for s in blocks[0]["segments"] for x in s["words"]]
    right = [tm.Word(1, 0, x["start"], x["end"], x["word"], 0.9, tm.normalise(x["word"]))
             for s in blocks[1]["segments"] for x in s["words"]]
    bd = tm.Boundary(left, right, S1, E0, 1)
    assert all(bd.left[c.anchor[0]].norm != "no" for c in bd.anchor_candidates())
    assert sum(1 for i, j in bd.pairs if bd.left[bd.u0[i]].norm == "no") == 3


def test_repeated_word_missing_once_is_kept_by_a_cut_after_it():
    res = tm.merge_blocks(_repeat_fixture(missing_one=True))
    assert texts(res).count("no") == 3 and b1(res)["reliable"]


def test_repeated_word_missing_once_flagged_when_no_cut_keeps_it():
    res = tm.merge_blocks(_repeat_fixture(missing_one=True, late=True))
    b = b1(res)
    assert not b["reliable"] and ("possible_loss", "no") in outcomes(res)
    assert b["risk"] == 1


def _words(spec, block):
    return [tm.Word(block, 0, s, e, t, 0.9, tm.normalise(t)) for t, s, e in spec]


def test_several_alignments_smallest_delta_then_earliest():
    a = _words([("a", 10_000, 10_200)], 0)
    # two equally long matchings: the smaller |Δstart| wins
    assert tm.align(a, _words([("a", 10_100, 10_150), ("a", 10_300, 10_500)], 1)) == [(0, 0)]
    assert tm.align(a, _words([("a", 9_800, 9_900), ("a", 10_050, 10_150)], 1)) == [(0, 1)]
    # equal |Δ| → the earliest pairs
    assert tm.align(a, _words([("a", 9_900, 10_000), ("a", 10_100, 10_150)], 1)) == [(0, 0)]


def test_permutation_of_dictionary_order_gives_the_identical_result():
    blocks = _repeat_fixture(missing_one=True)
    ref = json.dumps(tm.merge_blocks(json.loads(json.dumps(blocks))), sort_keys=True)
    rnd = random.Random(7)
    for _ in range(5):
        shuffled = json.loads(json.dumps(blocks))
        for b in shuffled:
            for s in b["segments"]:
                s["words"] = [dict(rnd.sample(list(x.items()), len(x))) for x in s["words"]]
        assert json.dumps(tm.merge_blocks(shuffled), sort_keys=True) == ref


def test_same_text_far_apart_is_not_matched_and_is_flagged():
    b0 = carpet() + [w("okay", 64_050, 64_150)]
    b1w = carpet() + [w("okay", 64_850, 64_950)]                 # Δ 0.8 s > 0.5 s
    res = tm.merge_blocks(pair(b0, b1w))
    b = b1(res)
    assert not b["reliable"] and outcomes(res) == [("possible_loss", "okay")]


def test_gap_cut_that_splits_a_pair_loses_to_a_zero_risk_anchor():
    c0 = [x for x in carpet() if not 64_000 <= x["start"] < 64_800] + [w("hello", 64_000, 64_400)]
    c1 = [x for x in carpet() if not 64_000 <= x["start"] < 64_800] + [w("hello", 64_450, 64_800)]
    res = tm.merge_blocks(pair(c0, c1))
    b = b1(res)
    assert b["cut_method"] == "aligned" and b["reliable"]
    assert texts(res).count("hello") == 1


def test_gap_cut_that_splits_a_pair_with_no_anchor_is_flagged():
    f0 = [w(f"f{k}", S1 + 400 * k, S1 + 400 * k + 400) for k in range(10)]          # up to 64 000
    f1 = [w(f"g{k}", 64_800 + 400 * k, 64_800 + 400 * k + 400) for k in range(13)]  # 64 800 … 70 000
    res = tm.merge_blocks(pair(f0 + [w("hello", 64_000, 64_400)], [w("hello", 64_450, 64_800)] + f1))
    b = b1(res)
    assert b["cut_method"] == "joint_gap_uncertain" and not b["reliable"]
    assert outcomes(res) == [("duplicate", "hello")]


def test_possible_repeat_across_the_cut():
    b0 = [w("a", 64_000, 64_200), w("b", 64_200, 64_400), w("c", 64_400, 64_600)]
    b1w = [w("a", 64_700, 64_900), w("b", 64_900, 65_100), w("c", 65_100, 65_300)]   # drift 0.7 s
    res = tm.merge_blocks(pair(b0, b1w))
    b = b1(res)
    assert b["risk"] == 0 and b["possible_repeat"] and not b["reliable"]
    assert b["cut_method"] == "joint_gap_uncertain"
    assert [u["outcome"] for u in b["uncertain_words"]] == ["possible_repeat"] * 3


# ── step 4: tie-break order ────────────────────────────────────────────────

def test_tie_gap_before_anchor():
    c = [x for x in carpet() if not 64_000 <= x["start"] < 64_400]
    res = tm.merge_blocks(pair(c, list(c)))
    assert b1(res)["cut_method"] == "joint_gap" and b1(res)["cut_after"] == 64.2


def test_tie_widest_gap():
    c = [x for x in carpet() if not (62_000 <= x["start"] < 62_400 or 66_000 <= x["start"] < 66_800)]
    res = tm.merge_blocks(pair(c, list(c)))
    assert b1(res)["cut_after"] == 66.4


def test_tie_longest_run():
    c = carpet()
    # runs: c0–c8 (9 words), c9–c14 (6, around the centre), c15–c24 (10)
    b0 = c + [w("xone", 63_200, 63_250), w("xtwo", 65_600, 65_650)]
    b1w = c + [w("yone", 63_200, 63_250), w("ytwo", 65_600, 65_650)]
    res = tm.merge_blocks(pair(b0, b1w))
    b = b1(res)
    assert b["risk"] == 2 and b["cut_method"] == "aligned_uncertain"
    assert b["cut_after"] == 66.4          # the longest run (after 65.6 s) beats the run at the centre


def test_tie_nearest_centre():
    c = carpet(start=S1 + 100, end=E0)
    res = tm.merge_blocks(pair(c, list(c)))
    assert b1(res)["cut_after"] == 64.9


def test_tie_earliest():
    res = tm.merge_blocks(pair(carpet(), carpet()))
    assert b1(res)["cut_after"] == 64.8      # 64.8 and 65.2 are equally near 65.0


# ── exact boundary and revision 4 ──────────────────────────────────────────

def test_anchor_clamps_the_last_kept_block_0_word():
    b0 = carpet(length=450)                                   # each word overlaps the next by 50 ms
    res = tm.merge_blocks(pair(b0, carpet()))
    b = b1(res)
    assert b["reliable"]
    p = b["cut_after"]
    ws = merged_words(res)
    before = [x for x in ws if x["start"] < p]
    assert before[-1]["end"] == p and before[-1].get("clamped")
    assert not [x for x in ws if x["start"] < p and x["end"] > p]


def _drift(lo, hi, seed=3):
    rnd = random.Random(seed)
    step = 300
    b1w = carpet(step=step)
    b0 = []
    for k, x in enumerate(b1w):
        d = rnd.randint(lo, hi)
        b0.append(w(x["word"].strip(), x["start"] + d, min(E0, x["start"] + d + step)))
    return pair([x for x in b0 if x["start"] < E0], b1w)


def test_anchor_with_positive_drift_reclassifies_the_late_start():
    res = tm.merge_blocks(_drift(300, 450))
    b = b1(res)
    assert b["risk"] >= 1 and not b["reliable"] and b["cut_method"] == "aligned_uncertain"
    late = [u for u in b["uncertain_words"] if u.get("late_start")]
    assert late and all(u["outcome"] == "loss" for u in late)
    check_invariants(res)


def test_anchor_with_small_drift_clamps_and_stays_reliable():
    res = tm.merge_blocks(_drift(200, 200))
    b = b1(res)
    assert b["risk"] == 0 and b["reliable"] and b["cut_method"] == "aligned"
    assert any(x.get("clamped") for x in merged_words(res))
    check_invariants(res)


def _fillers():
    f0 = [w(f"f{k}", S1 + 250 * k, S1 + 250 * k + 250) for k in range(18)]     # up to 64 500
    f1 = [w(f"g{k}", 65_300 + 250 * k, 65_300 + 250 * k + 250) for k in range(19)]
    return f0, f1


@pytest.mark.parametrize("kind", ["two_matches", "repeated_middle"])
@pytest.mark.parametrize("split", ["loss", "duplicate"])
def test_midpoint_classifies_a_split_matched_pair(kind, split):
    f0, f1 = _fillers()
    if split == "loss":       # block 0's copy midpoint p+0.1 s, block 1's p−0.2 s → both discarded
        c0, c1 = (64_900, 65_300), (64_600, 65_000)
    else:                     # the mirror: both kept
        c0, c1 = (64_600, 65_000), (64_900, 65_300)
    if kind == "two_matches":
        b0 = f0 + [w("alpha", 64_500, c0[0]), w("beta", *c0)]
        b1w = [w("alpha", 64_200, c1[0]), w("beta", *c1)] + f1
        word = "beta"
    else:                     # "no no no": the middle pair is repeated, so not an anchor
        b0 = f0 + [w("no", c0[0] - 400, c0[0] - 200), w("no", c0[0] - 200, c0[0]), w("no", *c0)]
        b1w = [w("no", c1[0] - 400, c1[0] - 200), w("no", c1[0] - 200, c1[0]), w("no", *c1)] + f1
        word = "no"
    res = tm.merge_blocks(pair(b0, b1w))
    b = b1(res)
    assert b["cut_method"] == "midpoint" and not b["reliable"]
    hit = [u for u in b["uncertain_words"] if u["outcome"] == split]
    assert len(hit) == 1 and hit[0]["text"].strip() == word
    assert sorted(c["block"] for c in hit[0]["copies"]) == [0, 1]
    assert b["counts"][split] == 1 and b["counts"]["single_pass"] > 0
    assert tm.summary(res["blocks"])["totals"][split] == 1
    check_invariants(res)


def test_midpoint_with_zero_risk_is_still_unreliable():
    f0, f1 = _fillers()
    f0 += [w("tail", 64_500, 65_000)]
    f1 = [w("head", 65_000, 65_300)] + f1
    res = tm.merge_blocks(pair(f0, f1))
    b = b1(res)
    assert b["cut_method"] == "midpoint" and b["risk"] == 0 and not b["reliable"]
    assert set(b["counts"]) == {"single_pass"}
    assert "no reliable cut found" in tm.summary(res["blocks"])["boundaries"][0]["message"]
    assert res["boundary_flags"] == 1


def test_merge_error_on_a_bad_kept_interval(monkeypatch):
    """The output invariant is asserted, never repaired: a forced bad
    candidate raises MergeError."""
    blocks = pair(carpet(length=450), carpet())
    orig = tm.Boundary.choose

    def bad(self):
        c = orig(self)
        c.keep0 = [True] * len(self.left)             # keep words that start after the cut
        return c
    monkeypatch.setattr(tm.Boundary, "choose", bad)
    with pytest.raises(tm.MergeError):
        tm.merge_blocks(blocks)


def test_plan_blocks():
    assert tm.plan_blocks(150_000, S, O) == [(0, 70_000), (60_000, 130_000), (120_000, 150_000)]
    assert tm.plan_blocks(65_000, S, O) == [(0, 65_000)]
    assert tm.plan_blocks(70_000, S, O) == [(0, 70_000)]
    assert tm.plan_blocks(70_001, S, O) == [(0, 70_000), (60_000, 70_001)]
    assert tm.plan_blocks(1_260_000, 600_000, 30_000) == [(0, 630_000), (600_000, 1_230_000), (1_200_000, 1_260_000)]
