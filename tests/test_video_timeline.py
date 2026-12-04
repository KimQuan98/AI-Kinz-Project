"""Phase 3 / M1: Timeline schema v1 — exact frame maths, the shared JSON
fixtures (also used by the frontend tests), and rejection/normalisation of
every kind of bad input."""
import copy
import json
from pathlib import Path

import pytest

from studio_api.video import timebase as tb
from studio_api.video.timeline import (LIMITS, MediaFacts, TimelineError, canonical_json, media_refs,
                                       new_timeline, validate_timeline)

FIX = Path(__file__).parent / "fixtures" / "timeline"
V, S, A, I = "a" * 32, "b" * 32, "c" * 32, "d" * 32


def lookup_from(media: dict):
    facts = {k: MediaFacts(v["media_type"], v["duration_us"], v["has_video"], v["has_audio"], v.get("audio_channels"))
             for k, v in media.items()}
    return facts.get


LOOKUP = lookup_from(json.loads((FIX / "02_touching_fade.json").read_text(encoding="utf-8"))["media"])


# ── frame maths (PHASE3_PLAN §4.2.1) ───────────────────────────────────────

RATES = [(24, 1), (25, 1), (30, 1), (50, 1), (60, 1), (24000, 1001), (30000, 1001), (60000, 1001), (120, 1)]


@pytest.mark.parametrize("num,den", RATES)
def test_frame_of_time_of_round_trip(num, den):
    for f in list(range(0, 2000)) + [10**6, 4 * 3600 * 60 - 1]:
        assert tb.frame_of(tb.time_of(f, num, den), num, den) == f


@pytest.mark.parametrize("num,den", RATES)
def test_frame_boundaries_are_monotonic_and_half_up(num, den):
    frame_us = 1_000_000 * den / num
    for f in range(1, 300):
        exact = f * frame_us
        lo = int(exact - frame_us / 2)          # just below the half-frame point → f-1 or f
        assert tb.frame_of(int(exact), num, den) in (f - 1, f) or tb.frame_of(int(exact) + 1, num, den) == f
        assert tb.frame_of(lo, num, den) <= f
        assert tb.frame_of(tb.time_of(f, num, den) - 1, num, den) <= f


def test_touching_items_share_a_boundary_without_drift():
    # 1000 one-third-second clips at 29.97: boundaries stay exact (no accumulation).
    num, den = 30000, 1001
    start, ends = 0, []
    for _ in range(1000):
        s, e = tb.item_frames(start, 0, 333_667, 1.0, num, den)
        assert not ends or s == ends[-1]
        ends.append(e)
        start += 333_667
    assert ends[-1] == tb.frame_of(1000 * 333_667, num, den)


@pytest.mark.parametrize("d,L,R", [(1, 0, 1), (2, 1, 1), (15, 7, 8), (30, 15, 15), (31, 15, 16)])
def test_transition_split(d, L, R):
    assert tb.split_transition(d) == (L, R)


# ── shared fixtures ────────────────────────────────────────────────────────

FIXTURES = sorted(FIX.glob("*.json"))


def test_there_are_shared_fixtures():
    assert len(FIXTURES) >= 12


@pytest.mark.parametrize("path", FIXTURES, ids=[p.stem for p in FIXTURES])
def test_shared_fixture(path):
    case = json.loads(path.read_text(encoding="utf-8"))
    exp = case["expect"]
    lookup = lookup_from(case["media"])
    if not exp["valid"]:
        with pytest.raises(TimelineError) as ei:
            validate_timeline(case["timeline"], lookup)
        assert exp["message_contains"] in ei.value.message, ei.value
        if "path_contains" in exp:
            assert exp["path_contains"] in ei.value.path, ei.value.path
        return
    doc, duration, warnings = validate_timeline(case["timeline"], lookup)
    assert duration == exp["duration_us"]
    assert sorted(w["code"] for w in warnings) == sorted(exp["warnings"])
    fps = doc["settings"]["fps"]
    for tr in doc["tracks"]:
        for it in tr.get("items", []):
            if it["id"] in exp.get("frames", {}) and tr["kind"] == "video":
                got = tb.item_frames(it["start_us"], it["in_us"], it["out_us"], it["speed"], fps["num"], fps["den"])
                assert list(got) == exp["frames"][it["id"]], it["id"]
            if exp.get("transition", {}).get("item") == it["id"]:
                t = exp["transition"]
                d = tb.frame_of(it["transition_in"]["duration_us"], fps["num"], fps["den"])
                L, R = tb.split_transition(d)
                assert (d, L, R) == (t["d"], t["L"], t["R"])
                assert [t["cut"] - L, t["cut"] + R] == t["interval"]
    # Normalised output validates again to the identical document (idempotent).
    again, d2, _ = validate_timeline(doc, lookup)
    assert canonical_json(again) == canonical_json(doc) and d2 == duration


# ── normalisation ──────────────────────────────────────────────────────────

def _base():
    return {"schema": 1, "settings": {"width": 1920, "height": 1080, "fps": {"num": 30, "den": 1}},
            "tracks": [{"id": "t_v1", "kind": "video", "name": "Video 1",
                        "items": [{"id": "c_b", "media_id": V, "start_us": 3_000_000, "in_us": 0, "out_us": 1_000_000},
                                  {"id": "c_a", "media_id": V, "start_us": 0, "in_us": 0, "out_us": 2_000_000}]},
                       {"id": "t_a1", "kind": "audio", "name": "Dialogue", "role": "dialogue",
                        "items": [{"id": "c_s", "media_id": A, "start_us": 0, "in_us": 0, "out_us": 5_000_000}]},
                       {"id": "t_c1", "kind": "caption", "name": "Captions",
                        "cues": [{"id": "q_2", "start_us": 2_000_000, "end_us": 3_000_000, "text": "  two "},
                                 {"id": "q_1", "start_us": 0, "end_us": 1_000_000, "text": "one"}]}],
            "markers": [{"id": "m_2", "at_us": 5, "label": "b"}, {"id": "m_1", "at_us": 1, "label": "a"}]}


def test_normalisation_sorts_fills_defaults_and_reduces_rates():
    raw = _base()
    raw["settings"]["fps"] = {"num": 60000, "den": 2002}          # = 30000/1001
    doc, duration, warnings = validate_timeline(raw, LOOKUP)
    assert doc["settings"]["fps"] == {"num": 30000, "den": 1001}
    assert doc["settings"]["sample_rate"] == 48000 and doc["settings"]["background"] == "#000000"
    assert [i["id"] for i in doc["tracks"][0]["items"]] == ["c_a", "c_b"]
    item = doc["tracks"][0]["items"][0]
    assert item["speed"] == 1.0 and item["fit"] == "contain" and item["opacity"] == 1.0
    assert item["transform"] == {"scale": 1.0, "x": 0.0, "y": 0.0, "rotate": 0}
    assert item["transition_in"] is None and item["effects"] == [] and item["link"] is None
    assert [c["id"] for c in doc["tracks"][2]["cues"]] == ["q_1", "q_2"]
    assert doc["tracks"][2]["cues"][1]["text"] == "two"
    assert doc["tracks"][2]["style"]["font"] == "Inter"
    assert [m["id"] for m in doc["markers"]] == ["m_1", "m_2"]
    assert doc["master"] == {"gain_db": 0.0, "loudness_target": "off", "limiter": True}
    # Longest item: the 5 s audio clip. At 29.97 fps 5.0 s falls in frame 150 (149.85 rounds up),
    # so the sequence is frames [0, 150) and lasts T(150) = 5 005 000 µs.
    assert duration == 5_005_000
    assert warnings == []
    assert media_refs(doc) == [V, A]


def test_new_timeline_is_valid_and_empty():
    doc, duration, warnings = validate_timeline(new_timeline(), LOOKUP)
    assert duration == 0 and warnings == []
    assert [t["kind"] for t in doc["tracks"]] == ["video", "audio", "audio", "caption"]


def test_control_and_bidi_characters_are_removed_from_text():
    raw = _base()
    raw["tracks"][2]["cues"][0]["text"] = "he‮llo\x07 there\nline two"
    doc, _, _ = validate_timeline(raw, LOOKUP)
    assert doc["tracks"][2]["cues"][1]["text"] == "hello there\nline two"


def test_json_text_input_and_size_limit():
    doc, _, _ = validate_timeline(json.dumps(_base()), LOOKUP)
    assert doc["schema"] == 1
    with pytest.raises(TimelineError, match="2 MB"):
        validate_timeline("x" * (LIMITS["doc_bytes"] + 1), LOOKUP)
    with pytest.raises(TimelineError, match="not valid JSON"):
        validate_timeline("{nope", LOOKUP)


# ── rejections: every rule, one case each ──────────────────────────────────

def _set(path, value):
    def f(d):
        cur = d
        for k in path[:-1]:
            cur = cur[k]
        cur[path[-1]] = value
    return f


def _del(path):
    def f(d):
        cur = d
        for k in path[:-1]:
            cur = cur[k]
        del cur[path[-1]]
    return f


def _append_track(t):
    return lambda d: d["tracks"].append(t)


VID = ("tracks", 0, "items", 0)          # c_b (unsorted input order)
AUD = ("tracks", 1, "items", 0)
CAP = ("tracks", 2)

REJECT = [
    ("not an object", lambda d: d.clear() or d.update({"x": 1}), "unknown field"),
    ("schema 2", _set(("schema",), 2), "schema version"),
    ("unknown top field", _set(("script",), "rm -rf"), "unknown field"),
    ("missing settings", _del(("settings",)), "required"),
    ("odd width", _set(("settings", "width"), 1921), "even"),
    ("width too big", _set(("settings", "width"), 10000), "between"),
    ("height zero", _set(("settings", "height"), 0), "between"),
    ("fps as float", _set(("settings", "fps", "num"), 29.97), "whole number"),
    ("fps 0", _set(("settings", "fps", "num"), 0), "between"),
    ("fps too high", _set(("settings", "fps"), {"num": 1000, "den": 1}), "frame rate"),
    ("fps extra key", _set(("settings", "fps", "x"), 1), "unknown field"),
    ("sample rate", _set(("settings", "sample_rate"), 22050), "one of"),
    ("background colour", _set(("settings", "background"), "red"), "colour"),
    ("tracks empty", _set(("tracks",), []), "non-empty"),
    ("tracks not list", _set(("tracks",), {}), "non-empty"),
    ("track kind", _set(("tracks", 0, "kind"), "3d"), "one of"),
    ("track id format", _set(("tracks", 0, "id"), "Video 1"), "ids look like"),
    ("duplicate id", _set(("tracks", 1, "id"), "t_v1"), "duplicate id"),
    ("duplicate item id across tracks", _set(AUD + ("id",), "c_a"), "duplicate id"),
    ("track name empty", _set(("tracks", 0, "name"), "  "), "characters"),
    ("track name long", _set(("tracks", 0, "name"), "x" * 61), "characters"),
    ("track hidden not bool", _set(("tracks", 0, "hidden"), "yes"), "true or false"),
    ("unknown track field", _set(("tracks", 0, "shader"), "x"), "unknown field"),
    ("too many video tracks", lambda d: d["tracks"].extend(
        {"id": f"t_x{i}", "kind": "video", "name": "V", "items": []} for i in range(8)), "at most 8 video"),
    ("media id not hex", _set(VID + ("media_id",), "../../etc/passwd"), "media id"),
    ("media not available", _set(VID + ("media_id",), "f" * 32), "not available"),
    ("audio on video track", _set(VID + ("media_id",), A), "video track"),
    ("silent video on audio track", _set(AUD + ("media_id",), S), "audio track"),
    ("start negative", _set(VID + ("start_us",), -1), "between"),
    ("start float", _set(VID + ("start_us",), 1.5), "whole number"),
    ("start bool", _set(VID + ("start_us",), True), "whole number"),
    ("out before in", _set(VID + ("out_us",), 0), "between"),
    ("out equals in", lambda d: (_set(VID + ("in_us",), 500)(d), _set(VID + ("out_us",), 500)(d)), "after in_us"),
    ("out past media", _set(VID + ("out_us",), 11_000_000), "past the end"),
    ("speed too fast", _set(VID + ("speed",), 8), "between"),
    ("speed NaN", _set(VID + ("speed",), float("nan")), "number"),
    ("speed infinite", _set(VID + ("speed",), float("inf")), "number"),
    ("fit", _set(VID + ("fit",), "zoom"), "one of"),
    ("rotate 45", _set(VID + ("transform",), {"rotate": 45}), "one of"),
    ("scale 0", _set(VID + ("transform",), {"scale": 0}), "between"),
    ("transform extra", _set(VID + ("transform",), {"skew": 1}), "unknown field"),
    ("crop too much", _set(VID + ("crop",), {"l": 0.5}), "between"),
    ("opacity > 1", _set(VID + ("opacity",), 1.5), "between"),
    ("effect op", _set(VID + ("effects",), [{"op": "lua", "params": {}}]), "one of"),
    ("effect look", _set(VID + ("effects",), [{"op": "look", "params": {"preset": "x;rm"}}]), "one of"),
    ("effect color range", _set(VID + ("effects",), [{"op": "color", "params": {"contrast": 9}}]), "between"),
    ("effect extra param", _set(VID + ("effects",), [{"op": "color", "params": {"gamma": 2}}]), "unknown field"),
    ("too many effects", _set(VID + ("effects",), [{"op": "look", "params": {"preset": "bw"}}] * 9), "at most"),
    ("audio effect on video", _set(VID + ("effects",), [{"op": "denoise", "params": {}}]), "one of"),
    ("video effect on audio", _set(AUD + ("effects",), [{"op": "look", "params": {"preset": "bw"}}]), "one of"),
    ("transition type", _set(VID + ("transition_in",), {"type": "explode", "duration_us": 500_000}), "one of"),
    ("transition duration 0", _set(VID + ("transition_in",), {"type": "fade", "duration_us": 0}), "between"),
    ("transition first clip", lambda d: d["tracks"][0]["items"].__setitem__(
        1, {**d["tracks"][0]["items"][1], "transition_in": {"type": "fade", "duration_us": 500_000}}), "ends exactly"),
    ("audio transition type", _set(AUD + ("transition_in",), {"type": "fade", "duration_us": 500_000}), "one of"),
    ("audio gain", _set(AUD + ("gain_db",), 40), "between"),
    ("audio fades too long", _set(AUD + ("fade_in_us",), 6_000_000), "fades are longer"),
    ("audio muted not bool", _set(AUD + ("muted",), 0), "true or false"),
    ("audio item video field", _set(AUD + ("opacity",), 1), "unknown field"),
    ("audio role", _set(("tracks", 1, "role"), "boss"), "one of"),
    ("duck under own role", _set(("tracks", 1, "duck"), {"under": "dialogue"}), "own role"),
    ("duck amount", _set(("tracks", 1, "duck"), {"under": "music", "amount_db": 99}), "between"),
    ("link format", _set(VID + ("link",), "L 1"), "id or null"),
    ("caption language", _set(CAP + ("language",), "english!"), "language code"),
    ("caption font", _set(CAP + ("style",), {"font": "../../windows/fonts/x.ttf"}), "one of"),
    ("caption size", _set(CAP + ("style",), {"size": 5}), "between"),
    ("caption colour", _set(CAP + ("style",), {"color": "#12345"}), "colour"),
    ("caption too short", _set(CAP + ("cues", 0, "end_us"), 2_100_000), "0.2 s"),
    ("caption ends past 4 hours", _set(CAP + ("cues", 0, "end_us"), LIMITS["duration_us"] + 1), "between"),
    ("caption text empty", _set(CAP + ("cues", 0, "text"), " \x00 "), "characters"),
    ("caption text huge", _set(CAP + ("cues", 0, "text"), "x" * 501), "characters"),
    ("caption 4 lines", _set(CAP + ("cues", 0, "text"), "a\nb\nc\nd"), "3 lines"),
    ("caption extra field", _set(CAP + ("cues", 0, "style"), "x"), "unknown field"),
    ("marker label long", _set(("markers", 0, "label"), "x" * 81), "characters"),
    ("too many markers", _set(("markers",), [{"id": f"m_{i:04d}", "at_us": i} for i in range(501)]), "at most"),
    ("master loudness", _set(("master",), {"loudness_target": "-99"}), "one of"),
    ("master extra", _set(("master",), {"ffmpeg": "-i x"}), "unknown field"),
    ("still image with speed", lambda d: d["tracks"][0]["items"].append(
        {"id": "c_i", "media_id": I, "start_us": 9_000_000, "in_us": 0, "out_us": 1_000_000, "speed": 2}), "still image"),
    ("linked items with different media", lambda d: (_set(VID + ("link",), "l_1")(d), _set(AUD + ("link",), "l_1")(d)),
     "linked clips"),
    ("past 4 hours", _set(VID + ("start_us",), LIMITS["duration_us"] - 10), "4-hour"),
]


def test_there_are_at_least_60_rejection_cases():
    assert len(REJECT) >= 60


@pytest.mark.parametrize("name,mutate,expected", REJECT, ids=[r[0] for r in REJECT])
def test_rejected(name, mutate, expected):
    raw = copy.deepcopy(_base())
    mutate(raw)
    with pytest.raises(TimelineError) as ei:
        validate_timeline(raw, LOOKUP)
    assert expected in ei.value.message, (name, str(ei.value))


# ── M6 amendment A1: no per-caption maximum ──────────────────────────────────

@pytest.mark.parametrize("length", [20_100_000, 30_000_000, 120_000_000, 3600_000_000, LIMITS["duration_us"]])
def test_a_caption_may_last_any_length_up_to_the_sequence_limit(length):
    raw = _base()
    raw["tracks"][2]["cues"] = [{"id": "q_1", "start_us": 0, "end_us": length, "text": "long"}]
    doc, duration, _ = validate_timeline(raw, LOOKUP)
    assert [(c["start_us"], c["end_us"]) for c in doc["tracks"][2]["cues"]] == [(0, length)]
    assert duration == max(5_000_000, length)
    again, _, _ = validate_timeline(doc, LOOKUP)
    assert canonical_json(again) == canonical_json(doc)


def test_long_captions_keep_the_minimum_no_overlap_and_4_hour_rules():
    def check(cues):
        raw = _base()
        raw["tracks"][2]["cues"] = [{"id": f"q_{i}", "start_us": s, "end_us": e, "text": "x"} for i, (s, e) in enumerate(cues)]
        return validate_timeline(raw, LOOKUP)
    check([(0, 200_000), (200_000, 7_200_000_000)])                       # 0.2 s, then a 2-hour caption touching it
    for bad, part in [([(0, 199_999)], "0.2 s"), ([(0, 60_000_000), (59_000_000, 61_000_000)], "overlap"),
                      ([(3600_000_000, LIMITS["duration_us"] + 1)], "between")]:
        with pytest.raises(TimelineError) as ei:
            check(bad)
        assert part in ei.value.message, (bad, ei.value.message)


def test_too_many_items_and_cues():
    raw = _base()
    raw["tracks"][0]["items"] = [{"id": f"c_{i:05d}", "media_id": V, "start_us": i * 100_000, "in_us": 0,
                                  "out_us": 100_000} for i in range(LIMITS["items"] + 1)]
    with pytest.raises(TimelineError, match="at most 2000 clips"):
        validate_timeline(raw, LOOKUP)
