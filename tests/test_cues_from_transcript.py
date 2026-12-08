"""
Captions from a stored transcript (PHASE3_M6_PLAN.md §3.2, §10.2 "Cue
generation", ≥ 45 fixtures): the reading rules in grapheme clusters, breaks,
CJK, timing (extension, merging, reporting), clip-bounded mapping (in/out
clamping, speed 2, two clips of one file, a looped clip), frame snapping at
30 and 30000/1001 fps, and validity of every result.
"""
import copy

import pytest

from studio_api.video import captions as cap
from studio_api.video.timebase import frame_of, time_of
from studio_api.video.timeline import MediaFacts, new_timeline, validate_timeline

S = 1_000_000
M = "a" * 32


def doc(items, fps=(30, 1), lang="en", mcpl=42, media_s=600):
    d = new_timeline(fps=fps)
    d["tracks"][1]["items"] = items
    d["tracks"][3]["language"] = lang
    d["tracks"][3]["style"] = {"max_chars_per_line": mcpl}
    d["_media_s"] = media_s
    return d


def clip(start_s, in_s, out_s, speed=1.0, cid="c_a1", **kw):
    return {"id": cid, "media_id": M, "start_us": int(start_s * S), "in_us": int(in_s * S),
            "out_us": int(out_s * S), "speed": speed, **kw}


def transcript(words, blocks=None):
    return {"segments": [{"start": words[0][1] if words else 0, "end": words[-1][2] if words else 0, "text": "",
                          "words": [{"start": s, "end": e, "word": t, "p": 0.9} for t, s, e in words]}],
            "blocks": blocks or []}


def spoken(text, start=1.0, step=0.4, dur=0.3):
    """Words of `text` (split on spaces), one every `step` seconds."""
    out, t = [], start
    for k, w in enumerate(text.split(" ")):
        out.append((" " + w, round(t, 3), round(t + dur, 3)))
        t += step
    return out


def gen(d, words, rules=None, rng=None, blocks=None):
    d2 = {k: v for k, v in d.items() if k != "_media_s"}
    return cap.cues_from_transcript(d2, "t_a1", "t_c1", M, transcript(words, blocks), rules, rng)


def valid(d, cues):
    """Every result passes validate_timeline."""
    d2 = copy.deepcopy({k: v for k, v in d.items() if k != "_media_s"})
    d2["tracks"][3]["cues"] = [{"id": f"q_{i:04d}", **c} for i, c in enumerate(cues)]
    media_us = d.get("_media_s", 600) * S
    validate_timeline(d2, lambda mid: MediaFacts("audio", media_us, False, True, 2))
    return True


def on_grid(us, fps):
    return time_of(frame_of(us, *fps), *fps) == us


def texts(out):
    return [c["text"] for c in out["cues"]]


# ── wrapping and the character rules (graphemes) ───────────────────────────

def test_one_line_at_the_limit():
    t = "a" * 20 + " " + "b" * 21                          # 42 clusters
    assert cap.wrap_text(t, 42) == [t]


def test_wraps_one_over_the_limit():
    t = "a" * 21 + " " + "b" * 21                          # 43
    assert cap.wrap_text(t, 42) == ["a" * 21, "b" * 21]


def test_too_long_for_two_lines():
    assert cap.wrap_text(" ".join(["abcdefghij"] * 9), 42) is None


def test_single_word_longer_than_a_line_never_breaks_inside():
    assert cap.wrap_text("x" * 43, 42) is None


@pytest.mark.parametrize("cluster", ["👩‍👩‍👧‍👦", "🇯🇵", "é", "é̂", "각", "क्षि"])
def test_a_complex_cluster_counts_once(cluster):
    t = cluster * 42
    assert cap.wrap_text(t, 42) == [t]


def test_emoji_line_wraps_between_words_not_inside_clusters():
    line = " ".join(["👍🏽👍🏽"] * 15)                      # 15 × 2 + 14 spaces = 44 clusters
    out = cap.wrap_text(line, 42)
    assert out and all(cap.graphemes.count(x) <= 42 for x in out)
    assert "".join(out).replace(" ", "") == line.replace(" ", "")


def test_balanced_break_prefers_the_middle():
    out = cap.wrap_text("one two three four five six seven eight nine ten eleven", 42)
    a, b = (cap.graphemes.count(x) for x in out)
    assert abs(a - b) <= 6


def test_break_after_punctuation_preferred():
    out = cap.wrap_text("We went to the market, and then we came home again", 30)
    assert out[0].endswith(",")


# ── CJK ────────────────────────────────────────────────────────────────────

def test_cjk_sixteen_fits():
    assert cap.wrap_text("你" * 16, 16) == ["你" * 16]


def test_cjk_seventeen_wraps_between_clusters():
    out = cap.wrap_text("你好" * 8 + "世", 16)
    assert len(out) == 2 and all(cap.graphemes.count(x) <= 16 for x in out)


def test_cjk_never_breaks_before_closing_punctuation():
    t = "你好世界你好世界你好世界你好世界。你好"                # the full stop sits at 17
    out = cap.wrap_text(t, 16)
    assert not out[1].startswith("。")


def test_cjk_track_gets_sixteen_per_line_by_default():
    d = doc([clip(0, 0, 60)], lang="zh")
    assert cap.cue_rules(None, d["tracks"][3])["max_chars_per_line"] == 16


# ── rules ──────────────────────────────────────────────────────────────────

def test_default_rules():
    d = doc([clip(0, 0, 60)], mcpl=37)
    assert cap.cue_rules(None, d["tracks"][3]) == {"max_chars_per_line": 37, "max_lines": 2, "min_s": 1.0,
                                                   "max_s": 7.0, "max_cps": 17.0, "pause_s": 0.5}


@pytest.mark.parametrize("bad", [{"nope": 1}, {"max_chars_per_line": 15}, {"max_chars_per_line": 81},
                                 {"max_s": True}, {"max_cps": "17"}, {"min_s": 8, "max_s": 7}, {"pause_s": 0}])
def test_bad_rules_are_refused(bad):
    d = doc([clip(0, 0, 60)])
    with pytest.raises(cap.CueError):
        cap.cue_rules(bad, d["tracks"][3])


def test_wrong_track_kinds_are_refused():
    d = doc([clip(0, 0, 60)])
    with pytest.raises(cap.CueError):
        cap.cues_from_transcript(d, "t_c1", "t_c1", M, transcript(spoken("a b")))
    with pytest.raises(cap.CueError):
        cap.cues_from_transcript(d, "t_a1", "t_a2", M, transcript(spoken("a b")))


# ── breaks ─────────────────────────────────────────────────────────────────

def test_a_pause_of_half_a_second_closes_a_cue():
    d = doc([clip(0, 0, 60)])
    w = spoken("one two three", 1.0) + spoken("four five six", 2.7)                    # 2.1 → 2.7: 0.6 s
    out = gen(d, w)
    assert texts(out) == ["one two three", "four five six"] and valid(d, out["cues"])


def test_a_shorter_pause_does_not_close():
    d = doc([clip(0, 0, 60)])
    w = [(" one", 1.0, 1.3), (" two", 1.4, 1.7), (" three", 2.19, 2.5)]            # gap 0.49 s
    assert texts(gen(d, w)) == ["one two three"]


def test_sentence_end_closes_once_long_enough():
    d = doc([clip(0, 0, 60)])
    w = spoken("This is a sentence. And another one", 1.0, step=0.3, dur=0.25)
    assert texts(gen(d, w))[0] == "This is a sentence."


def test_sentence_end_before_min_s_does_not_close():
    d = doc([clip(0, 0, 60)])
    w = spoken("Hi. there friend", 1.0, step=0.2, dur=0.15)
    assert texts(gen(d, w)) == ["Hi. there friend"]


def _segments(*segs):
    """A transcript of several Whisper segments, each a list of (word, start, end)."""
    return {"segments": [{"start": ws[0][1], "end": ws[-1][2], "text": "",
                          "words": [{"start": s, "end": e, "word": t, "p": 0.9} for t, s, e in ws]} for ws in segs],
            "blocks": []}


def test_a_segment_end_closes_an_unpunctuated_cjk_cue():
    """Owner test (S4 review follow-up): Whisper writes Chinese without punctuation and with
    no pause between lines; the segment boundary is the only line break. Words and times from
    the owner's recording (1:29–1:33; the burned-in subtitles split here too)."""
    d = doc([clip(0, 0, 120)], lang="zh")
    a = [(c, 89.06 + k * 0.25, 89.06 + (k + 1) * 0.25) for k, c in enumerate("想必他的死活")]
    b = [(c, 90.58 + k * 0.3, 90.58 + (k + 1) * 0.3) for k, c in enumerate("对梦仙子来讲才更重要吧")]
    out = cap.cues_from_transcript({k: v for k, v in d.items() if k != "_media_s"}, "t_a1", "t_c1", M,
                                   _segments(a, b), None, None)
    assert texts(out) == ["想必他的死活", "对梦仙子来讲才更重要吧"] and valid(d, out["cues"])
    assert out["cues"][1]["start_us"] <= int(90.6 * S)                     # the second line starts when it is said


def test_a_segment_shorter_than_min_s_does_not_close():
    d = doc([clip(0, 0, 60)])
    out = cap.cues_from_transcript({k: v for k, v in d.items() if k != "_media_s"}, "t_a1", "t_c1", M,
                                   _segments([(" Oh", 1.0, 1.3)], [(" well", 1.35, 1.6), (" then", 1.65, 2.0)]), None, None)
    assert texts(out) == ["Oh well then"]


def test_comma_closes_when_over_sixty_percent_full():
    d = doc([clip(0, 0, 60)], mcpl=20)                  # 40 clusters → closes after 24
    w = spoken("alpha beta gamma delta epsilon, zeta eta", 1.0, step=0.25, dur=0.2)
    assert texts(gen(d, w))[0].replace("\n", " ") == "alpha beta gamma delta epsilon,"


def test_comma_in_a_short_cue_does_not_close():
    d = doc([clip(0, 0, 60)])
    w = spoken("well, yes", 1.0, step=0.3)
    assert texts(gen(d, w)) == ["well, yes"]


def test_a_cjk_comma_closes_a_cue_that_lasts_min_s():
    """Owner sync report: Whisper joins two subtitle lines of the owner's recording with a comma
    (若论武功,堪称同辈第一 at 6:31–6:34); the second line must not be shown before it is said."""
    d = doc([clip(0, 0, 600)], lang="zh")
    a = [(c, 390.9 + k * 0.3, 390.9 + (k + 1) * 0.3) for k, c in enumerate("若论武功")] + [(",", 392.1, 392.1)]
    b = [(c, 392.3 + k * 0.25, 392.3 + (k + 1) * 0.25) for k, c in enumerate("堪称同辈第一")]
    words = [(t, s, e if e > s else s + 0.01) for t, s, e in a + b]
    out = cap.cues_from_transcript({k: v for k, v in d.items() if k != "_media_s"}, "t_a1", "t_c1", M,
                                   _segments(words), None, None)
    assert texts(out) == ["若论武功,", "堪称同辈第一"] and valid(d, out["cues"])
    assert out["cues"][1]["start_us"] <= int(392.3 * S) + 33_334


def test_a_cjk_comma_in_a_cue_shorter_than_min_s_does_not_close():
    d = doc([clip(0, 0, 600)], lang="zh")
    words = [("既", 418.4, 418.55), ("如", 418.55, 418.7), ("此", 418.7, 418.8), ("，", 418.8, 418.81)] + \
        [(c,418.82 + k * 0.12, 418.82 + (k + 1) * 0.12) for k, c in enumerate("哪怕杀了你也胜之不武")]
    out = cap.cues_from_transcript({k: v for k, v in d.items() if k != "_media_s"}, "t_a1", "t_c1", M,
                                   _segments(words), None, None)
    # 0.41 s and the next line follows at once: too short to stand alone (with a pause it closes and is lengthened)
    assert texts(out)[0].startswith("既如此，哪")


@pytest.mark.parametrize("start_s,in_s,speed", [(0, 0, 1.0), (12.5, 30.0, 1.0), (3.0, 7.25, 1.25), (40.0, 2.0, 0.8),
                                                 (1.0, 0.5, 2.0)])
def test_every_word_lands_at_clip_start_plus_source_offset_over_speed(start_s, in_s, speed):
    """timeline = clip start + (source − in) / speed, word by word (§3.2 step 1; owner sync report)."""
    rng = __import__("random").Random(7)
    words, t = [], in_s + 0.2
    while t < in_s + 50:
        d = rng.uniform(0.08, 0.6)
        words.append({"start": round(t, 3), "end": round(t + d, 3), "word": "x"})
        t += d + rng.choice((0.0, 0.05, 0.4, 1.3))
    d = doc([clip(start_s, in_s, in_s + 50, speed)])
    track = d["tracks"][1]
    units = cap.map_words({k: v for k, v in d.items() if k != "_media_s"}, track, M, words)
    got = [w for u in units for w in u["words"]]
    assert len(got) == sum(1 for w in words if (w["start"] + w["end"]) / 2 < in_s + 50)
    for w_in, w_out in zip(words, got):
        want0 = int(start_s * S) + round((round(w_in["start"] * S) - int(in_s * S)) / speed)
        want1 = int(start_s * S) + round((round(w_in["end"] * S) - int(in_s * S)) / speed)
        assert abs(w_out["t0"] - want0) <= 1 and abs(w_out["t1"] - min(want1, units[0]["end"])) <= 1


def test_max_s_closes_a_cue():
    d = doc([clip(0, 0, 60)])
    w = spoken(" ".join(["go"] * 30), 1.0, step=0.3, dur=0.28)       # 9 s of short words
    out = gen(d, w)
    assert len(out["cues"]) >= 2
    assert all(c["end_us"] - c["start_us"] <= 7 * S for c in out["cues"])


def test_two_line_limit_closes_a_cue():
    d = doc([clip(0, 0, 60)], mcpl=16)
    w = spoken("aaaa bbbb cccc dddd eeee ffff gggg hhhh", 1.0, step=0.2, dur=0.18)
    out = gen(d, w)
    for c in out["cues"]:
        assert len(c["text"].split("\n")) <= 2 and all(cap.graphemes.count(x) <= 16 for x in c["text"].split("\n"))
    assert " ".join(x.replace("\n", " ") for x in texts(out)).split() == "aaaa bbbb cccc dddd eeee ffff gggg hhhh".split()


def test_wrapped_text_uses_a_line_break():
    d = doc([clip(0, 0, 60)], mcpl=16)
    out = gen(d, spoken("hello there my good friend", 1.0, step=0.3))
    assert "\n" in out["cues"][0]["text"]


# ── timing ─────────────────────────────────────────────────────────────────

def test_a_short_cue_is_extended_into_the_gap():
    d = doc([clip(0, 0, 60)])
    out = gen(d, [(" Hi", 1.0, 1.2)])
    c = out["cues"][0]
    assert c["end_us"] - c["start_us"] >= 1 * S and not out["report"]


def test_extension_stops_two_frames_before_the_next_cue():
    d = doc([clip(0, 0, 60)])
    # pause 0.6 s → two cues; merging them would last over 7 s, so they stay apart
    w = [(" Hi", 1.0, 1.2)] + spoken("there is a lot more to say about this subject", 1.8, step=0.7, dur=0.6)
    out = gen(d, w)
    a, b = out["cues"][:2]
    frame = time_of(1, 30, 1)
    assert a["text"] == "Hi" and a["end_us"] <= b["start_us"] - 2 * frame + frame // 2 + 1
    assert valid(d, out["cues"])


def test_extension_never_passes_the_clip_end():
    d = doc([clip(0, 0, 1.5)])
    out = gen(d, [(" Hi", 1.0, 1.2)])
    c = out["cues"][0]
    assert c["end_us"] <= int(1.5 * S)
    assert any(r["code"] == "short" for r in out["report"])                  # kept and reported


def test_too_fast_cue_is_extended_for_cps():
    d = doc([clip(0, 0, 60)])
    out = gen(d, [(" Supercalifragilistic", 1.0, 1.9)])                     # 20 clusters in 0.9 s
    c = out["cues"][0]
    assert 20 * S <= 17 * (c["end_us"] - c["start_us"]) + 1


def test_what_cannot_be_fixed_is_reported():
    d = doc([clip(0, 0, 3.1)])
    w = [(" extraordinarily", 1.0, 1.5), (" complicated", 1.5, 2.0), (" explanations", 2.0, 2.5),
         (" everywhere", 2.5, 3.0)]
    out = gen(d, w)
    assert any(r["code"] == "cps" for r in out["report"])
    assert " ".join(texts(out)).replace("\n", " ").split() == [x.strip() for x, _, _ in w]   # nothing cut


def test_neighbours_merge_when_the_result_fits():
    d = doc([clip(0, 0, 60)])
    w = [(" Hi.", 1.0, 1.2), (" Yes.", 1.75, 1.95)]                        # pause 0.55 s
    out = gen(d, w)
    assert texts(out) == ["Hi. Yes."]


def test_no_merge_across_clips():
    d = doc([clip(0, 0, 2.0), clip(2.0, 10.0, 20.0, cid="c_a2")])
    w = [(" Hi", 1.0, 1.2), (" Yes", 10.1, 10.3)]
    out = gen(d, w)
    assert texts(out) == ["Hi", "Yes"]
    assert out["cues"][0]["end_us"] <= 2 * S <= out["cues"][1]["start_us"]


# ── clip-bounded mapping ───────────────────────────────────────────────────

def test_word_straddling_in_with_its_midpoint_inside_is_clamped_to_in():
    d = doc([clip(5, 10, 20)])
    out = gen(d, [(" hello", 9.8, 10.4), (" world", 10.5, 10.8)])
    assert texts(out) == ["hello world"] and out["cues"][0]["start_us"] == 5 * S


def test_word_with_its_midpoint_before_in_is_dropped():
    d = doc([clip(5, 10, 20)])
    out = gen(d, [(" hello", 9.5, 10.1), (" world", 10.5, 10.8)])
    assert texts(out) == ["world"]


def test_word_straddling_out_is_clamped():
    d = doc([clip(0, 0, 10)])
    out = gen(d, [(" bye", 9.6, 10.3)])                                   # midpoint 9.95 s: inside
    assert out["cues"][0]["end_us"] <= 10 * S and texts(out) == ["bye"]


def test_no_cue_starts_before_or_ends_after_its_clip():
    d = doc([clip(3, 0, 2.2)])
    out = gen(d, [(" a", 0.0, 0.1), (" b", 2.0, 2.15)])
    for c in out["cues"]:
        assert 3 * S <= c["start_us"] < c["end_us"] <= int(5.2 * S)


def test_a_clip_boundary_always_ends_a_cue():
    d = doc([clip(0, 0, 2.0), clip(2.0, 2.0, 6.0, cid="c_a2")])            # the same source, cut in two
    w = spoken("one two three four five six seven eight", 1.0, step=0.3)
    out = gen(d, w)
    assert any(c["end_us"] == 2 * S for c in out["cues"]) or any(c["end_us"] <= 2 * S for c in out["cues"])
    for c in out["cues"]:
        assert c["end_us"] <= 2 * S or c["start_us"] >= 2 * S


def test_speed_two_maps_to_half_the_time():
    d = doc([clip(1, 0, 20, speed=2.0)])
    out = gen(d, [(" fast", 4.0, 4.4), (" talk", 4.5, 4.9)])
    assert out["cues"][0]["start_us"] == 3 * S                            # 1 + 4 / 2


def test_two_clips_of_the_same_file():
    d = doc([clip(0, 10, 12), clip(5, 30, 32, cid="c_a2")])
    out = gen(d, [(" first", 10.5, 10.9), (" middle", 20.0, 20.4), (" second", 30.5, 30.9)])
    assert texts(out) == ["first", "second"]
    assert out["cues"][1]["start_us"] == int(5.5 * S)


def test_a_looped_clip_repeats_its_words():
    it = clip(0, 2, 6, loop={"length_us": 12 * S, "phase_us": 0})          # body 4 s, three passes
    d = doc([it])
    out = gen(d, [(" la", 3.0, 3.4)])
    assert texts(out) == ["la", "la", "la"]
    assert [c["start_us"] for c in out["cues"]] == [1 * S, 5 * S, 9 * S]


def test_a_looped_clip_with_phase():
    it = clip(0, 2, 6, loop={"length_us": 8 * S, "phase_us": 2 * S})       # starts mid-body
    d = doc([it])
    out = gen(d, [(" la", 3.0, 3.4), (" di", 4.5, 4.9)])
    # pass 1 plays source 4–6 (di at 0.5 s), pass 2 the whole body (la at 3, di at 4.5)
    assert texts(out)[0] == "di"
    assert valid(d, out["cues"])


def test_words_of_other_files_and_other_tracks_are_ignored():
    d = doc([clip(0, 0, 10), {**clip(0, 0, 10, cid="c_a9"), "media_id": "b" * 32}])
    out = gen(d, spoken("only once", 1.0))
    assert texts(out) == ["only once"]


def test_muted_clips_are_captioned():
    d = doc([clip(0, 0, 10, gain_db=0, muted=True)])
    assert texts(gen(d, spoken("still said", 1.0))) == ["still said"]


def test_range_limits_the_cues():
    d = doc([clip(0, 0, 60)])
    w = spoken("one", 1.0) + spoken("two", 10.0) + spoken("three", 20.0)
    out = gen(d, w, rng=[5 * S, 15 * S])
    assert texts(out) == ["two"]
    assert all(5 * S <= c["start_us"] and c["end_us"] <= 15 * S for c in out["cues"])


# ── frames and validity ────────────────────────────────────────────────────

@pytest.mark.parametrize("fps", [(30, 1), (30000, 1001), (25, 1), (24000, 1001)])
def test_cues_snap_to_frames_and_stay_valid(fps):
    d = doc([clip(0.37, 1.13, 40.0), clip(41.0, 50.0, 70.0, cid="c_a2")], fps=fps)
    w = spoken("the quick brown fox jumps over the lazy dog", 1.21, step=0.37) + \
        spoken("and then. it ran away, very far into the woods", 52.03, step=0.41)
    out = gen(d, w)
    assert out["cues"]
    for c in out["cues"]:
        assert on_grid(c["start_us"], fps) and on_grid(c["end_us"], fps)
    assert valid(d, out["cues"])


def test_snapping_moves_an_edge_by_at_most_half_a_frame():
    fps = (30000, 1001)
    d = doc([clip(0, 0, 60)], fps=fps)
    out = gen(d, [(" exact", 10.0, 10.3), (" words", 10.35, 10.6), (" here", 10.65, 11.9)])
    c = out["cues"][0]
    assert abs(c["start_us"] - 10 * S) <= time_of(1, *fps) // 2 + 1


@pytest.mark.parametrize("seed", range(4))
def test_random_transcripts_always_validate(seed):
    import random
    rnd = random.Random(seed)
    items, t, k = [], 0.0, 0
    for k in range(4):
        ln = rnd.uniform(2, 15)
        src = rnd.uniform(0, 100)
        items.append(clip(round(t, 3), round(src, 3), round(src + ln, 3), cid=f"c_x{k}",
                          speed=rnd.choice([1.0, 1.0, 0.5, 2.0])))
        t += ln / items[-1]["speed"] + rnd.uniform(0, 2)
    d = doc(items, fps=rnd.choice([(30, 1), (30000, 1001)]), media_s=200)
    words, x = [], 0.0
    vocab = ["hello", "world,", "this", "is", "a", "test.", "😀", "naïve", "über", "日本"]
    while x < 120:
        dur = rnd.uniform(0.1, 0.6)
        words.append((" " + rnd.choice(vocab), round(x, 3), round(x + dur, 3)))
        x += dur + rnd.choice([0.02, 0.05, 0.1, 0.7])
    out = gen(d, words)
    assert valid(d, out["cues"])
    for c in out["cues"]:
        assert any(it["start_us"] <= c["start_us"] and c["end_us"] <= it["start_us"] +
                   int(round((it["out_us"] - it["in_us"]) / it["speed"])) for it in items)


def test_uncertain_join_warning():
    d = doc([clip(0, 0, 60)])
    blocks = [{"cut_after": 3.0, "reliable": False, "uncertain_words": [{"start": 3.1}]},
              {"cut_after": None, "reliable": True}]
    out = gen(d, spoken("near the join here", 2.5, step=0.3), blocks=blocks)
    assert any(r["code"] == "uncertain_join" for r in out["report"])
    out2 = gen(d, spoken("far away", 30.0, step=0.3), blocks=blocks)
    assert not any(r["code"] == "uncertain_join" for r in out2["report"])


def test_stats_and_nothing_written():
    d = doc([clip(0, 0, 10)])
    before = copy.deepcopy(d)
    out = gen(d, spoken("one two", 1.0) + [(" outside", 50.0, 50.3)])
    assert out["stats"] == {"words": 3, "words_used": 2, "clips": 1, "cues": 1}
    assert d == before
