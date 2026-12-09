"""A caption moved in the video frame (owner request before M6 S5).

A cue may carry `pos` = {x, y}: the centre of its text block as fractions of the frame. The validator
keeps it closed and in range; the ASS writer (the file M7 gives to libass) turns it into one leading
{\\an5\\pos(x,y)} tag in whole pixels of the output size. A cue without `pos` is written exactly as before.
The libass renders below are the same burn-in path M7 uses; they show the caption lands on the stored
point at two output sizes.

Owner amendment A3 adds the track's position: style.pos (same shape) centres every caption of the track that
has no pos of its own. Precedence: the cue's pos, else the track's style.pos, else the style's place
(position and margin_v), as before.
"""
import copy
import sys
from pathlib import Path

import pytest

from studio_api.video import captions
from studio_api.video.timeline import TimelineError, canonical_json, validate_timeline
from test_ass_writer import style
from test_video_timeline import LOOKUP, _base

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import libass_render as L  # noqa: E402

S = 1_000_000
CAP = ("tracks", 2, "cues", 0)


def _with_pos(pos):
    raw = copy.deepcopy(_base())
    raw["tracks"][2]["cues"][0]["pos"] = pos            # q_2 ("two"), sorted second after validation
    return raw


# ── the timeline schema ─────────────────────────────────────────────────────

def test_a_cue_keeps_its_position_and_validates_again_to_the_same_document():
    doc, _, _ = validate_timeline(_with_pos({"x": 0.25, "y": 0.4}), LOOKUP)
    q2 = next(c for c in doc["tracks"][2]["cues"] if c["id"] == "q_2")
    assert q2["pos"] == {"x": 0.25, "y": 0.4}
    assert (q2["start_us"], q2["end_us"], q2["text"]) == (2_000_000, 3_000_000, "two")     # nothing else changes
    again, _, _ = validate_timeline(doc, LOOKUP)
    assert canonical_json(again) == canonical_json(doc)


def test_a_cue_without_a_position_is_unchanged():
    doc, _, _ = validate_timeline(_base(), LOOKUP)
    assert all("pos" not in c for c in doc["tracks"][2]["cues"])
    doc2, _, _ = validate_timeline(_with_pos(None), LOOKUP)                # null = default placement
    assert canonical_json(doc2) == canonical_json(doc)


@pytest.mark.parametrize("x,y", [(0, 0), (1, 1), (0.5, 0.0), (0.999, 0.001)])
def test_the_whole_frame_is_allowed(x, y):
    doc, _, _ = validate_timeline(_with_pos({"x": x, "y": y}), LOOKUP)
    assert next(c for c in doc["tracks"][2]["cues"] if c["id"] == "q_2")["pos"] == {"x": x, "y": y}


@pytest.mark.parametrize("pos,expected", [
    ({"x": -0.01, "y": 0.5}, "between"), ({"x": 0.5, "y": 1.01}, "between"), ({"x": "0.5", "y": 0.5}, "number"),
    ({"x": True, "y": 0.5}, "number"), ({"x": float("nan"), "y": 0.5}, "number"), ({"x": 0.5}, "required"),
    ({"x": 0.5, "y": 0.5, "an": 7}, "unknown field"), ([0.5, 0.5], "object"), ("center", "object"),
])
def test_a_bad_position_is_refused(pos, expected):
    with pytest.raises(TimelineError) as ei:
        validate_timeline(_with_pos(pos), LOOKUP)
    assert expected in ei.value.message and ".pos" in ei.value.path, (ei.value.message, ei.value.path)


# ── the ASS writer ──────────────────────────────────────────────────────────

def dialogue(ass: str) -> list[str]:
    """The Text field of each Dialogue line (the 10th field; the text itself may contain commas)."""
    return [ln.split(",", 9)[9] for ln in ass.splitlines() if ln.startswith("Dialogue:")]


def _track(*cues, **kw):
    return {"style": style(**kw), "cues": [{"id": f"q_{i}", "start_us": i * 2 * S, "end_us": i * 2 * S + 1_500_000,
                                            "text": t, **({"pos": p} if p else {})} for i, (t, p) in enumerate(cues)]}


def test_a_moved_caption_gets_one_position_tag_in_output_pixels():
    d = dialogue(captions.write_ass(_track(("Moved", {"x": 0.25, "y": 0.3}), ("Default", None)), 1920, 1080))
    assert d == ["{\\an5\\pos(480,324)}Moved", "Default"]
    d720 = dialogue(captions.write_ass(_track(("Moved", {"x": 0.25, "y": 0.3})), 1280, 720))
    assert d720 == ["{\\an5\\pos(320,216)}Moved"]                            # the same place at another size


def test_without_positions_the_file_is_byte_for_byte_the_old_one():
    plain = _track(("Hello", None), ("Two\nlines", None))
    assert "\\pos" not in captions.write_ass(plain, 1920, 1080) and "\\an" not in captions.write_ass(plain, 1920, 1080)
    assert captions.write_ass(plain, 1920, 1080) == captions.write_ass(
        {"style": plain["style"], "cues": [{k: v for k, v in c.items() if k != "pos"} for c in plain["cues"]]}, 1920, 1080)


def test_user_text_still_cannot_add_tags_to_a_moved_caption():
    hostile = "{\\an1\\pos(0,0)}x {\\fs200}"
    line = dialogue(captions.write_ass(_track((hostile, {"x": 0.5, "y": 0.5})), 1920, 1080))[0]
    assert line.startswith("{\\an5\\pos(960,540)}")
    rest = line[len("{\\an5\\pos(960,540)}"):]
    assert "{\\an" not in rest and "{\\fs" not in rest and "\\{" in rest                   # escaped, literal


def test_the_style_alignment_still_applies_to_captions_that_were_not_moved():
    ass = captions.write_ass(_track(("Moved", {"x": 0.5, "y": 0.2}), ("Top", None), position="top"), 1920, 1080)
    assert next(ln for ln in ass.splitlines() if ln.startswith("Style:")).split(",")[18] == "8"


# ── libass: the burn-in path M7 uses ────────────────────────────────────────

def _centre(frame):
    t, b, l, r = L.ink_box(frame)
    return (l + r) / 2 / frame.shape[1], (t + b) / 2 / frame.shape[0], (t, b, l, r)


@pytest.mark.parametrize("x,y", [(0.25, 0.3), (0.5, 0.5), (0.8, 0.85), (0.12, 0.08)])
def test_libass_draws_a_moved_caption_centred_on_its_point_at_two_sizes(x, y):
    for w, h in ((1920, 1080), (1280, 720)):
        img, _ = L.render(captions.write_ass(_track(("HHHH", {"x": x, "y": y})), w, h), w, h, 0.5)
        cx, cy, box = _centre(img)
        # Ink of capital H: centred on the point within 0.6 % of the frame (cap height is not the line box,
        # so the vertical centre of the ink sits a few pixels off the line box's centre).
        assert abs(cx - x) < 0.006 and abs(cy - y) < 0.02, (w, h, cx, cy, box)


def test_libass_two_line_caption_is_centred_as_a_block():
    img, _ = L.render(captions.write_ass(_track(("HHHH\nHH", {"x": 0.5, "y": 0.5})), 1920, 1080), 1920, 1080, 0.5)
    cx, cy, (t, b, l, r) = _centre(img)
    assert abs(cx - 0.5) < 0.006 and abs(cy - 0.5) < 0.02 and b - t > 54          # two lines, around the centre


def test_libass_keeps_the_default_place_for_a_caption_that_was_not_moved():
    img, _ = L.render(captions.write_ass(_track(("HHHH", None)), 1920, 1080), 1920, 1080, 0.5)
    t, b, l, r = L.ink_box(img)
    assert abs((l + r) / 2 - 960) < 6 and 1080 - 60 - 30 < b <= 1080 - 60    # bottom-centred above margin_v 60


# ── the track position (owner amendment A3) ─────────────────────────────────

def _with_track_pos(pos, cue_pos=None):
    raw = copy.deepcopy(_base())
    raw["tracks"][2].setdefault("style", {})["pos"] = pos
    if cue_pos is not None:
        raw["tracks"][2]["cues"][0]["pos"] = cue_pos
    return raw


def test_the_track_position_is_kept_and_validates_again_to_the_same_document():
    doc, _, _ = validate_timeline(_with_track_pos({"x": 0.5, "y": 0.2}), LOOKUP)
    assert doc["tracks"][2]["style"]["pos"] == {"x": 0.5, "y": 0.2}
    assert all("pos" not in c for c in doc["tracks"][2]["cues"])                       # stored once, on the style
    again, _, _ = validate_timeline(doc, LOOKUP)
    assert canonical_json(again) == canonical_json(doc)


def test_a_style_without_a_position_is_unchanged():
    doc, _, _ = validate_timeline(_base(), LOOKUP)
    assert "pos" not in doc["tracks"][2]["style"]
    doc2, _, _ = validate_timeline(_with_track_pos(None), LOOKUP)
    assert canonical_json(doc2) == canonical_json(doc)


@pytest.mark.parametrize("pos,expected", [
    ({"x": 1.5, "y": 0.5}, "between"), ({"x": 0.5, "y": float("inf")}, "number"), ({"y": 0.5}, "required"),
    ({"x": 0.5, "y": 0.5, "z": 0}, "unknown field"), ("bottom", "object"),
])
def test_a_bad_track_position_is_refused(pos, expected):
    with pytest.raises(TimelineError) as ei:
        validate_timeline(_with_track_pos(pos), LOOKUP)
    assert expected in ei.value.message and ".style.pos" in ei.value.path, (ei.value.message, ei.value.path)


def test_the_writer_places_every_caption_at_the_track_position_unless_it_has_its_own():
    tr = _track(("One", None), ("Own", {"x": 0.25, "y": 0.3}), ("Three", None), pos={"x": 0.5, "y": 0.2})
    assert dialogue(captions.write_ass(tr, 1920, 1080)) == [
        "{\\an5\\pos(960,216)}One", "{\\an5\\pos(480,324)}Own", "{\\an5\\pos(960,216)}Three"]
    assert dialogue(captions.write_ass(tr, 1280, 720))[0] == "{\\an5\\pos(640,144)}One"


@pytest.mark.parametrize("w,h", [(1920, 1080), (1280, 720)])
def test_libass_draws_captions_without_their_own_place_at_the_track_position(w, h):
    tr = _track(("HHHH", None), ("HH", None), pos={"x": 0.3, "y": 0.25})
    for at in (0.5, 2.5):                                                               # each caption in turn
        img, _ = L.render(captions.write_ass(tr, 1920, 1080), w, h, at)                 # written at the sequence size
        cx, cy, box = _centre(img)
        assert abs(cx - 0.3) < 0.006 and abs(cy - 0.25) < 0.02, (w, h, at, cx, cy, box)


# ── presets: the anchor of the caption block (owner amendment A3, Caption position) ─

@pytest.mark.parametrize("anchor", [1, 2, 3, 4, 5, 6, 7, 8, 9])
def test_a_track_position_may_carry_an_anchor(anchor):
    doc, _, _ = validate_timeline(_with_track_pos({"x": 0.05, "y": 0.9, "anchor": anchor}), LOOKUP)
    assert doc["tracks"][2]["style"]["pos"] == {"x": 0.05, "y": 0.9, "anchor": anchor}
    again, _, _ = validate_timeline(doc, LOOKUP)
    assert canonical_json(again) == canonical_json(doc)


@pytest.mark.parametrize("anchor,expected", [(0, "between"), (10, "between"), ("7", "whole number"), (True, "whole number"), (2.5, "whole number")])
def test_a_bad_anchor_is_refused(anchor, expected):
    with pytest.raises(TimelineError) as ei:
        validate_timeline(_with_track_pos({"x": 0.5, "y": 0.5, "anchor": anchor}), LOOKUP)
    assert expected in ei.value.message and ei.value.path.endswith(".style.pos.anchor"), (ei.value.message, ei.value.path)


def test_a_caption_s_own_position_has_no_anchor():
    with pytest.raises(TimelineError) as ei:
        validate_timeline(_with_pos({"x": 0.5, "y": 0.5, "anchor": 7}), LOOKUP)
    assert "unknown field" in ei.value.message


def test_the_writer_uses_the_anchor_in_the_tag():
    mv = round(60 / 1080, 4)
    tr = _track(("Top left", None), ("Own", {"x": 0.25, "y": 0.3}), pos={"x": 0.05, "y": mv, "anchor": 7})
    assert dialogue(captions.write_ass(tr, 1920, 1080)) == ["{\\an7\\pos(96,60)}Top left", "{\\an5\\pos(480,324)}Own"]
    tr = _track(("Bottom right", None), pos={"x": 0.95, "y": round(1 - 60 / 1080, 4), "anchor": 3})
    assert dialogue(captions.write_ass(tr, 1280, 720)) == ["{\\an3\\pos(1216,680)}Bottom right"]


@pytest.mark.parametrize("anchor", [7, 9, 1, 3, 4, 6])
@pytest.mark.parametrize("w,h", [(1920, 1080), (1280, 720)])
def test_libass_keeps_a_long_two_line_caption_inside_the_margins_at_each_preset(anchor, w, h):
    mv = 60 / 1080
    x = [0.05, 0.5, 0.95][(anchor - 1) % 3]
    y = mv if anchor >= 7 else 0.5 if anchor >= 4 else 1 - mv
    tr = _track(("A much longer caption line near the edge\nand a second line", None),
                pos={"x": x, "y": round(y, 4), "anchor": anchor})
    img, _ = L.render(captions.write_ass(tr, 1920, 1080), w, h, 0.5)
    t, b, l, r = L.ink_box(img)
    col = (anchor - 1) % 3
    if col == 0:
        assert 0.05 * w - 3 <= l <= 0.05 * w + 12, (l, w)                  # the block starts at the left margin
    else:
        assert 0.95 * w - 12 <= r <= 0.95 * w + 3, (r, w)                  # and ends at the right margin
    if anchor >= 7:
        assert t >= mv * h - 3, (t, h)
    elif anchor <= 3:
        assert b <= (1 - mv) * h + 3, (b, h)
    else:
        assert abs((t + b) / 2 - h / 2) < 0.02 * h
    assert l >= 0 and r < w and t >= 0 and b < h
