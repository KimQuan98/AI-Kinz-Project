"""
First-word onset in genuine silence (transcriber version 4, S5 follow-up T1).

Whisper's word alignment can start the first word of a segment up to ~0.7 s
early, inside the pause before it (the T1 word-timing gate failed at p95
535 ms). The worker moves ONLY that start, ONLY later, and only when the
audio there is genuinely silent and the sound then clearly starts; music,
noise and effects leave every word where it is. These tests need no model:
the levels are synthetic, and the worker runs with a stub engine whose
words are placed where the test wants them, through the real block merge.
"""
import json
import random

import numpy as np
import pytest

from studio_api.video import asr, asr_worker as w, transcribe as tr, transcript_merge as tm

SR = 16_000
P = dict(asr.FIRST_WORD_ONSET)
QUIET = -200.0          # digital silence
LOUD = -20.0            # speech
MUSIC = -35.0           # music bed: far above the -70 dBFS threshold


def levels(spans, n_ms, floor=QUIET):
    """10 ms frame levels: `floor`, with (start_ms, end_ms, dB) spans laid over it."""
    lv = np.full(n_ms // 10, floor)
    for a, b, d in spans:
        lv[a // 10: b // 10] = d
    return lv


# ── the rule ───────────────────────────────────────────────────────────────

def test_the_settings_are_the_reviewed_ones():
    assert P == {"silence_dbfs": -70, "max_shift_ms": 1000, "min_silence_ms": 150, "sustain_ms": 30,
                 "min_word_ms": 30}
    assert asr.TRANSCRIBER_VERSION == 5


def test_a_start_in_silence_moves_later_to_the_onset():
    lv = levels([(500, 900, LOUD), (2000, 2600, LOUD)], 4000)
    # speech at 2000; Whisper says 1450 (550 ms early, inside the pause)
    assert w.onset_in_silence(lv, 1450, 2300, 4000, P) == 2000
    assert w.onset_in_silence(lv, 1455, 2300, 4000, P) == 2000        # inside a frame: still the onset frame


def test_a_start_already_on_sound_never_moves():
    lv = levels([(2000, 2600, LOUD)], 4000)
    assert w.onset_in_silence(lv, 2000, 2300, 4000, P) is None
    assert w.onset_in_silence(lv, 2100, 2300, 4000, P) is None


def test_over_music_or_noise_nothing_moves():
    lv = levels([(2000, 2600, LOUD)], 4000, floor=MUSIC)
    assert w.onset_in_silence(lv, 1450, 2300, 4000, P) is None
    for floor in (-55.0, -62.0, -65.0, -69.0):                           # quiet beds, all above -70
        lv = levels([(2000, 2600, LOUD)], 4000, floor=floor)
        assert w.onset_in_silence(lv, 1450, 2300, 4000, P) is None


def test_a_quiet_music_bed_with_lulls_is_not_silence():
    """The FLEURS "mixed_music" case that moved words at -60 dBFS: a -55 dBFS
    music bed whose 10 ms frames dip to -61..-68 dBFS between notes."""
    rng = random.Random(7)
    bed = [rng.choice((-55.0, -58.0, -61.0, -63.0, -66.0, -68.0)) for _ in range(400)]
    lv = np.array(bed)
    lv[200:260] = LOUD
    for start in range(1000, 2000, 10):
        assert w.onset_in_silence(lv, start, 2300, 4000, P) is None


def test_room_tone_below_the_threshold_is_silence():
    lv = levels([(2000, 2600, LOUD)], 4000, floor=-80.0)                 # a quiet recording's pause
    assert w.onset_in_silence(lv, 1450, 2300, 4000, P) == 2000


def test_a_short_gap_is_not_a_pause():
    """A stop consonant's closure (here 100 ms) is not evidence of a pause."""
    lv = levels([(1000, 1900, LOUD), (2000, 2600, LOUD)], 4000)
    assert w.onset_in_silence(lv, 1920, 2300, 4000, P) is None
    lv = levels([(1000, 1850, LOUD), (2000, 2600, LOUD)], 4000)          # 150 ms: enough
    assert w.onset_in_silence(lv, 1900, 2300, 4000, P) == 2000


def test_a_click_is_not_an_onset():
    lv = levels([(1600, 1620, LOUD), (2000, 2600, LOUD)], 4000)          # 20 ms click < sustain_ms
    assert w.onset_in_silence(lv, 1450, 2300, 4000, P) is None


def test_the_shift_is_limited():
    lv = levels([(3000, 3600, LOUD)], 5000)
    assert w.onset_in_silence(lv, 2000, 3300, 5000, P) == 3000           # exactly max_shift_ms
    assert w.onset_in_silence(lv, 1990, 3300, 5000, P) is None           # 1010 ms: too far, left alone


def test_never_past_the_word_end_or_the_region_end():
    lv = levels([(2000, 2600, LOUD)], 4000)
    assert w.onset_in_silence(lv, 1450, 2030, 4000, P) == 2000           # 30 ms of word left: allowed
    assert w.onset_in_silence(lv, 1450, 2029, 4000, P) is None           # would leave < min_word_ms
    assert w.onset_in_silence(lv, 1450, 1900, 4000, P) is None           # the word ends before the sound
    assert w.onset_in_silence(lv, 1450, 2300, 2000, P) is None           # the onset is the region's end
    assert w.onset_in_silence(lv, 1450, 2300, 2010, P) == 2000


def test_the_block_edges_are_safe():
    lv = levels([(200, 600, LOUD)], 1000)
    assert w.onset_in_silence(lv, 0, 400, 1000, P) == 200                # silence from the block start
    assert w.onset_in_silence(lv, 990, 1500, 2000, P) is None            # no sound left in the block
    assert w.onset_in_silence(lv, 5000, 5300, 6000, P) is None           # past the levels
    lv = levels([(980, 1000, LOUD)], 1000)
    assert w.onset_in_silence(lv, 700, 1100, 2000, P) is None            # sound shorter than sustain_ms at the end


def test_random_levels_only_ever_move_a_start_later_within_every_bound():
    rng = random.Random(4)
    for _ in range(3000):
        n = rng.randrange(50, 400)
        lv = np.array([rng.choice((QUIET, QUIET, QUIET, -80.0, -71.0, -70.0, -69.0, -62.0, MUSIC, LOUD)) for _ in range(n)])
        start = rng.randrange(0, n * 10)
        end = start + rng.randrange(1, 2000)
        bound = start + rng.randrange(1, 3000)
        new = w.onset_in_silence(lv, start, end, bound, P)
        if new is None:
            continue
        assert start < new <= start + P["max_shift_ms"]
        assert new <= end - P["min_word_ms"] and new < bound
        assert lv[new // 10 - 1] <= P["silence_dbfs"] < lv[new // 10]   # silence before it, sound at it
        assert all(x <= P["silence_dbfs"] for x in lv[start // 10: new // 10])


def test_frame_levels_of_silence_and_a_tone():
    a = np.zeros(SR, np.float32)
    a[SR // 2:] = 0.1 * np.sin(np.arange(SR // 2) * 2 * np.pi * 440 / SR)
    lv = w.frame_levels(a)
    assert len(lv) == 100
    assert lv[:50].max() < -150 and abs(lv[60] - (-23.0)) < 0.5        # 0.1 sine ≈ -23 dBFS
    assert len(w.frame_levels(np.zeros(165, np.float32))) == 1           # partial frames are dropped


def test_the_word_stays_in_its_region():
    regions = [[1000, 3000], [5000, 9000]]
    assert w.region_end(regions, 1500, 60000) == 3000
    assert w.region_end(regions, 5000, 60000) == 9000
    assert w.region_end(regions, 3000, 60000) is None                    # between regions: never moved
    assert w.region_end(None, 3000, 60000) == 60000                      # no regions: the block


@pytest.mark.parametrize("bad", [{"silence_dbfs": -60}, dict(P, x=1), dict(P, silence_dbfs=5),
                                 dict(P, silence_dbfs=-60.0), dict(P, max_shift_ms=-1), dict(P, sustain_ms=5),
                                 dict(P, min_word_ms=True), dict(P, max_shift_ms=20_000), [1, 2]])
def test_bad_settings_stop_the_child(bad):
    with pytest.raises(SystemExit):
        w._first_word_onset({"first_word_onset": bad})
    assert w._first_word_onset({"first_word_onset": None}) is None
    assert w._first_word_onset({}) is None


def test_the_request_carries_the_settings_and_they_are_part_of_its_identity(monkeypatch):
    monkeypatch.setattr(asr, "engine_status", lambda e: {"installed": True, "usable": True, "tested_combination": True,
                                                         "versions": {"faster-whisper": "1.2.1"}, "reason": None})
    monkeypatch.setattr(asr, "model_info", lambda e, m: {"digest": "d" * 64, "path": "x"})
    for vad in (True, False):
        p = tr.request_params("m" * 32, "faster-whisper", "whisper_base", "zh", "standard", vad)
        assert p["first_word_onset"] == asr.FIRST_WORD_ONSET and p["transcriber_version"] == 5
        req, _ = tr.worker_request("p.pcm", 10 * SR, p, "model", 4)
        assert req["first_word_onset"] == asr.FIRST_WORD_ONSET
        assert tr.request_key(p) != tr.request_key(dict(p, first_word_onset=None))
        assert tr.request_key(p) != tr.request_key(dict(p, transcriber_version=4))


# ── the worker, end to end with a stub engine and the real merge ──────────

class StubEngine:
    """Words placed by the test, in block-local seconds; regions_ms as the
    real engine reports them (None = no regions)."""
    versions = {"stub": "1"}

    def __init__(self, plan, regions=None):
        self.plan, self.regions, self.block = plan, regions, -1

    def speech(self, audio, req):
        return audio[:0]

    def language_probs(self, window):
        return {"en": 1.0}

    def transcribe(self, audio, language, req):
        self.block += 1
        segs = [{"text": " ".join(t for _a, _b, t in words), "avg_logprob": -0.1, "no_speech_prob": 0.01,
                 "words": [(a, b, t, 0.9) for a, b, t in words]} for words in self.plan[self.block]]
        regions = None if self.regions is None else self.regions[self.block]
        return iter(segs), {"language": "en", "probability": 1.0, "regions_ms": regions}


def write_pcm(tmp_path, spans, seconds, floor=None):
    """int16 PCM: silence (or a floor tone) with loud noise bursts at the given spans (s)."""
    rng = np.random.default_rng(1)
    x = np.zeros(int(seconds * SR), np.float32)
    if floor is not None:
        x += floor * np.sin(np.arange(len(x)) * 2 * np.pi * 220 / SR).astype(np.float32)
    for a, b in spans:
        x[int(a * SR): int(b * SR)] += rng.uniform(-0.3, 0.3, int(b * SR) - int(a * SR)).astype(np.float32)
    p = tmp_path / "a.pcm"
    p.write_bytes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return p, len(x)


def run_worker(monkeypatch, pcm, samples, engine, stride_s, overlap_s, onset=True):
    params = {"engine": "faster-whisper", "model_digest": "d", "requested_language": "en", "beam_size": 5,
              "vad_filter": True, "vad_parameters": None, "speech_regions": None,
              "first_word_onset": dict(asr.FIRST_WORD_ONSET) if onset else None,
              "block_stride_s": stride_s, "block_overlap_s": overlap_s}
    req, blocks_ms = tr.worker_request(pcm, samples, params, "model", 1)
    lines = []
    monkeypatch.setattr(w, "_engine", lambda r: engine)
    monkeypatch.setattr(w, "emit", lambda obj: lines.append(json.dumps(obj, ensure_ascii=False)))
    w.run(req)
    reader = tr.OutputReader(blocks_ms)
    for line in lines:
        reader.line(line)
    return reader, tm.merge_blocks(reader.blocks)


def flat(merged):
    return [(x["word"].strip(), round(x["start"] * 1000), round(x["end"] * 1000))
            for s in merged["segments"] for x in s["words"]]


def test_only_eligible_first_words_move_and_everything_else_is_unchanged(tmp_path, monkeypatch):
    # speech bursts at 1.0, 4.0 and 6.5 s in silence; the 6.5 s segment's first word is already on its sound
    pcm, n = write_pcm(tmp_path, [(1.0, 1.8), (4.0, 5.0), (6.5, 7.2)], 9)
    plan = [[
        [(0.45, 1.3, "one"), (1.3, 1.8, "two")],            # 550 ms early in silence → 1.0
        [(3.6, 4.4, "three"), (4.4, 5.0, "four")],         # 400 ms early → 4.0
        [(6.5, 6.9, "five"), (6.9, 7.2, "six")],           # on its sound: unchanged
    ]]
    reader, merged = run_worker(monkeypatch, pcm, n, StubEngine(plan), 600, 30)
    assert flat(merged) == [("one", 1000, 1300), ("two", 1300, 1800), ("three", 4000, 4400), ("four", 4400, 5000),
                            ("five", 6500, 6900), ("six", 6900, 7200)]
    assert [round(s["start"] * 1000) for s in merged["segments"]] == [1000, 4000, 6500]
    assert reader.stats["first_word_onsets"] == 2

    # the same words without the correction: the version 3 times, word for word
    plan_again = [[list(s) for s in plan[0]]]
    _r, off = run_worker(monkeypatch, pcm, n, StubEngine(plan_again), 600, 30, onset=False)
    assert flat(off) == [("one", 450, 1300), ("two", 1300, 1800), ("three", 3600, 4400), ("four", 4400, 5000),
                         ("five", 6500, 6900), ("six", 6900, 7200)]
    assert _r.stats["first_word_onsets"] == 0


@pytest.mark.parametrize("amp", [0.02, 0.0025, 0.0011])     # tones of about -37, -55 and -62 dBFS
def test_over_music_no_word_moves(tmp_path, monkeypatch, amp):
    pcm, n = write_pcm(tmp_path, [(1.0, 1.8), (4.0, 5.0)], 6, floor=amp)
    plan = [[[(0.45, 1.3, "one"), (1.3, 1.8, "two")], [(3.6, 4.4, "three"), (4.4, 5.0, "four")]]]
    reader, merged = run_worker(monkeypatch, pcm, n, StubEngine(plan), 600, 30)
    assert flat(merged) == [("one", 450, 1300), ("two", 1300, 1800), ("three", 3600, 4400), ("four", 4400, 5000)]
    assert reader.stats["first_word_onsets"] == 0


def test_over_a_bed_below_the_threshold_words_move(tmp_path, monkeypatch):
    pcm, n = write_pcm(tmp_path, [(1.0, 1.8), (4.0, 5.0)], 6, floor=0.0002)  # about -77 dBFS: room tone
    plan = [[[(0.45, 1.3, "one"), (1.3, 1.8, "two")], [(3.6, 4.4, "three"), (4.4, 5.0, "four")]]]
    reader, merged = run_worker(monkeypatch, pcm, n, StubEngine(plan), 600, 30)
    assert flat(merged) == [("one", 1000, 1300), ("two", 1300, 1800), ("three", 4000, 4400), ("four", 4400, 5000)]
    assert reader.stats["first_word_onsets"] == 2


def test_a_first_word_never_leaves_its_speech_region(tmp_path, monkeypatch):
    pcm, n = write_pcm(tmp_path, [(1.0, 1.8), (4.0, 5.0)], 6)
    plan = [[[(0.45, 1.3, "one"), (1.3, 1.8, "two")], [(3.6, 4.4, "three"), (4.4, 5.0, "four")]]]
    # region 1 ends at 0.9 s (before the sound); "three" starts between regions
    regions = [[[0, 900], [3700, 6000]]]
    reader, merged = run_worker(monkeypatch, pcm, n, StubEngine(plan, regions), 600, 30)
    assert flat(merged)[0] == ("one", 450, 1300) and flat(merged)[2] == ("three", 3600, 4400)
    assert reader.stats["first_word_onsets"] == 0


def test_words_in_overlapping_blocks_are_corrected_alike_and_merged_once(tmp_path, monkeypatch):
    """Blocks [0, 16) and [10, 20) s share [10, 16). A segment starting in the
    overlap is first in BOTH blocks; both copies move to the same onset, the
    merge pairs them (|Δstart| = 0) and keeps exactly one, in order."""
    spans = [(2.0, 2.8), (12.0, 12.9), (17.0, 17.6)]
    pcm, n = write_pcm(tmp_path, spans, 20)
    plan = [
        [[(1.5, 2.4, "alpha"), (2.4, 2.8, "beta")],
         [(11.5, 12.4, "gamma"), (12.4, 12.9, "delta")]],                  # block 0 (local = absolute)
        [[(1.6, 2.4, "gamma"), (2.4, 2.9, "delta")],                       # block 1 starts at 10 s
         [(6.5, 7.2, "epsilon"), (7.2, 7.6, "zeta")]],
    ]
    reader, merged = run_worker(monkeypatch, pcm, n, StubEngine(plan), 10, 6)
    assert len(reader.blocks) == 2
    assert flat(merged) == [("alpha", 2000, 2400), ("beta", 2400, 2800), ("gamma", 12000, 12400),
                            ("delta", 12400, 12900), ("epsilon", 17000, 17200), ("zeta", 17200, 17600)]
    assert reader.stats["first_word_onsets"] == 4
    starts = [s for _t, s, _e in flat(merged)]
    assert starts == sorted(starts)
    assert merged["boundary_flags"] == 0 and all(b.get("reliable", True) for b in merged["blocks"])


# ── version 5 (S5 follow-up review): the engine's own first word, never past the next word ──

def test_first_word_start_refuses_a_start_past_the_next_word():
    lv = levels([(2000, 2600, LOUD)], 4000)
    word = [1450, 2300, "one", 0.9]
    assert w.first_word_start(lv, None, 0, 4000, word, None, P) == 2000
    assert w.first_word_start(lv, None, 0, 4000, word, 2000, P) == 2000      # equal: allowed, as the parent allows it
    assert w.first_word_start(lv, None, 0, 4000, word, 1999, P) is False     # past it: refused
    assert w.first_word_start(lv, None, 0, 4000, word, 1500, P) is False
    # absolute times: a block starting at 10 s
    assert w.first_word_start(lv, None, 10_000, 14_000, [11_450, 12_300, "one", 0.9], 11_990, P) is False
    assert w.first_word_start(lv, None, 10_000, 14_000, [11_450, 12_300, "one", 0.9], 12_000, P) == 12_000
    # no candidate: None whatever the next word
    assert w.first_word_start(lv, None, 0, 4000, [2100, 2300, "on", 0.9], 1000, P) is None


def test_a_dropped_engine_first_word_does_not_make_the_next_word_first(tmp_path, monkeypatch):
    """The engine's first word starts before the block and is dropped; the
    next word starts in silence before its sound, but it is NOT the segment's
    first word to the engine and must keep its start (version 4 moved it)."""
    pcm, n = write_pcm(tmp_path, [(1.0, 1.8), (4.0, 5.0)], 6)
    plan = [[
        [(-0.3, 0.2, "was"), (0.45, 1.3, "one"), (1.3, 1.8, "two")],     # "was" lies before the block
        [(3.6, 4.4, "three"), (4.4, 5.0, "four")],                      # a normal correction, still made
    ]]
    reader, merged = run_worker(monkeypatch, pcm, n, StubEngine(plan), 600, 30)
    assert reader.stats["words_outside_block"] == 1
    assert flat(merged) == [("one", 450, 1300), ("two", 1300, 1800), ("three", 4000, 4400), ("four", 4400, 5000)]
    assert reader.stats["first_word_onsets"] == 1 and reader.stats["first_word_onsets_refused_order"] == 0


def test_a_dropped_first_word_at_an_overlap_block_start(tmp_path, monkeypatch):
    """The realistic case: a segment that began in the previous block is cut at
    the start of the next block, so its engine-first word lies before that
    block. The surviving words keep their starts; the merge still keeps one
    copy of each word, in order."""
    spans = [(2.0, 2.8), (9.5, 10.2), (12.0, 12.9)]
    pcm, n = write_pcm(tmp_path, spans, 20)
    plan = [
        [[(1.5, 2.4, "alpha"), (2.4, 2.8, "beta")],
         [(9.5, 10.0, "gamma"), (10.0, 10.2, "delta")],
         [(11.5, 12.4, "eps"), (12.4, 12.9, "zeta")]],                   # block 0 (local = absolute)
        [[(-0.3, 0.0, "delta"), (1.5, 2.4, "eps"), (2.4, 2.9, "zeta")]],   # block 1 at 10 s
    ]
    reader, merged = run_worker(monkeypatch, pcm, n, StubEngine(plan), 10, 6)
    b1 = [(x["word"].strip(), x["start"]) for s in reader.blocks[1]["segments"] for x in s["words"]]
    # "eps" starts in silence 0.5 s before its sound, but in block 1 it is not
    # the engine's first word ("delta" was, before the block): not moved there
    assert b1 == [("eps", 11_500), ("zeta", 12_400)]
    b0 = [(x["word"].strip(), x["start"]) for s in reader.blocks[0]["segments"] for x in s["words"]]
    assert ("eps", 12_000) in b0                                        # in block 0 it IS engine-first: moved
    assert reader.stats["words_outside_block"] == 1
    starts = [s for _t, s, _e in flat(merged)]
    assert starts == sorted(starts)
    assert [t for t, _s, _e in flat(merged)] == ["alpha", "beta", "gamma", "delta", "eps", "zeta"]


def test_a_correction_past_the_next_word_in_the_segment_is_refused(tmp_path, monkeypatch):
    pcm, n = write_pcm(tmp_path, [(1.0, 1.8), (4.0, 5.0)], 6)
    plan = [[
        [(0.45, 1.3, "one"), (0.9, 1.8, "two")],         # onset 1.0 would pass "two" at 0.9
        [(3.6, 4.4, "three"), (4.0, 5.0, "four")],       # onset 4.0 equals "four": allowed
    ]]
    reader, merged = run_worker(monkeypatch, pcm, n, StubEngine(plan), 600, 30)
    assert flat(merged) == [("one", 450, 1300), ("two", 900, 1800), ("three", 4000, 4400), ("four", 4000, 5000)]
    assert reader.stats["first_word_onsets"] == 1 and reader.stats["first_word_onsets_refused_order"] == 1


def test_a_correction_past_the_next_segment_is_refused(tmp_path, monkeypatch):
    """A one-word segment: the next word is the next segment's first word."""
    pcm, n = write_pcm(tmp_path, [(1.0, 1.8), (4.0, 5.0)], 6)
    plan = [[
        [(0.45, 1.3, "one")],
        [(0.95, 1.8, "two")],                             # onset 1.0 for "one" would pass it
        [(3.6, 4.4, "three")],                            # last segment of the block: bounded by nothing else
    ]]
    reader, merged = run_worker(monkeypatch, pcm, n, StubEngine(plan), 600, 30)
    # "one" is refused (1.0 s would pass "two" at 0.95 s, its ORIGINAL start: a
    # later correction only moves "two" later still); "two" is itself an
    # engine-first word in silence and moves to its onset; "three" moves.
    assert flat(merged) == [("one", 450, 1300), ("two", 1000, 1800), ("three", 4000, 4400)]
    assert [s["start"] for s in reader.blocks[0]["segments"]] == [450, 1000, 4000]
    assert reader.stats["first_word_onsets"] == 2 and reader.stats["first_word_onsets_refused_order"] == 1


def test_the_version_4_output_for_that_case_is_rejected_by_the_parent():
    """Why the refusal matters: version 4 would have emitted "one" at 1.0 s
    before "two" at 0.9 s, and the real OutputReader fails the job."""
    reader = tr.OutputReader([(0, 6000)])
    for obj in ({"type": "ready", "versions": {"stub": "1"}}, {"type": "block", "block": 0}):
        reader.line(json.dumps(obj))
    bad = {"type": "segment", "block": 0, "start": 1000, "end": 1800, "text": "one two", "avg_logprob": -0.1,
           "no_speech_prob": 0.01, "words": [[1000, 1300, "one", 0.9], [900, 1800, "two", 0.9]]}
    with pytest.raises(tr.BadOutput):
        reader.line(json.dumps(bad))
    # across segments: "one" alone at 1.0 s, then "two" at 0.95 s
    reader = tr.OutputReader([(0, 6000)])
    for obj in ({"type": "ready", "versions": {"stub": "1"}}, {"type": "block", "block": 0}):
        reader.line(json.dumps(obj))
    seg = {"type": "segment", "block": 0, "avg_logprob": -0.1, "no_speech_prob": 0.01}
    reader.line(json.dumps({**seg, "start": 1000, "end": 1300, "text": "one", "words": [[1000, 1300, "one", 0.9]]}))
    with pytest.raises(tr.BadOutput, match="backwards"):
        reader.line(json.dumps({**seg, "start": 950, "end": 1800, "text": "two", "words": [[950, 1800, "two", 0.9]]}))


def test_a_dropped_segment_does_not_bound_the_previous_one(tmp_path, monkeypatch):
    """Only SURVIVING words bound a correction: an implausible segment that the
    worker drops does not block the one before it."""
    pcm, n = write_pcm(tmp_path, [(1.0, 1.8), (4.0, 5.0)], 6)
    junk = [(0.5 + i * 0.01, 0.505 + i * 0.01, "x") for i in range(w.IMPLAUSIBLE_MIN_WORDS)]
    plan = [[[(0.45, 1.3, "one")], junk, [(3.6, 4.4, "three")]]]
    reader, merged = run_worker(monkeypatch, pcm, n, StubEngine(plan), 600, 30)
    assert reader.stats["implausible_segments"] == 1
    assert flat(merged) == [("one", 1000, 1300), ("three", 4000, 4400)]


def test_random_plans_stay_valid_and_only_engine_first_words_move_later(tmp_path, monkeypatch):
    """Random segments, overlapping words, dropped first words and one-word
    segments: the real parent accepts every output, and against the same plan
    without the correction only engine-first words differ, only later."""
    rng = random.Random(5)
    pcm, n = write_pcm(tmp_path, [(1.0, 1.6), (2.4, 3.0), (4.0, 4.5), (5.2, 5.9), (7.0, 7.8)], 9)
    moved_total = refused_total = 0
    for _ in range(150):
        segs, t = [], rng.uniform(-0.4, 0.3)
        for _s in range(rng.randint(1, 6)):
            words = []
            for _w in range(rng.randint(1, 4)):
                d = rng.uniform(0.05, 0.9)
                words.append((round(t, 3), round(t + d, 3), f"w{len(words)}"))
                t += d * rng.uniform(0.3, 1.2)                         # words may overlap
            segs.append(words)
            t += rng.uniform(0.0, 1.2)
        if t > 9:
            continue
        reader, _m = run_worker(monkeypatch, pcm, n, StubEngine([[list(s) for s in segs]]), 600, 30)
        ref, _m = run_worker(monkeypatch, pcm, n, StubEngine([[list(s) for s in segs]]), 600, 30, onset=False)
        got = [[(x["start"], x["end"]) for x in s["words"]] for s in reader.blocks[0]["segments"]]
        old = [[(x["start"], x["end"]) for x in s["words"]] for s in ref.blocks[0]["segments"]]
        assert len(got) == len(old)
        starts = [a for s in got for a, _b in s]
        assert starts == sorted(starts)
        firsts = [s[0][0] < 0 for s in segs]                           # engine-first word dropped
        kept = [f for s, f in zip(segs, firsts) if any(a >= 0 for a, _b, _t in s)]
        for g, o, dropped in zip(got, old, kept):
            assert g[1:] == o[1:] and g[0][1] == o[0][1]
            assert g[0][0] >= o[0][0]
            if dropped:
                assert g[0][0] == o[0][0]
        moved_total += reader.stats["first_word_onsets"]
        refused_total += reader.stats["first_word_onsets_refused_order"]
    assert moved_total > 0 and refused_total > 0                       # both paths were exercised
