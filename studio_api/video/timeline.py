"""
Timeline schema v1: the single source of truth for what a saved edit may
contain (PHASE3_PLAN.md §3).

validate_timeline() checks a document from the browser (or from a stored
revision, before a render) and returns a normalised copy:

  * closed schema — unknown fields are rejected, every value is typed and
    range-checked, names come from allow-lists;
  * media references must pass `media_lookup` (the caller's own, live, in the
    sequence's project — the API supplies that lookup) and suit the track;
  * clips never overlap on a track (checked on the frame grid);
  * transitions follow the exact rules of §4.2.1;
  * size limits.

The result is plain data. It is never turned into code: the render compiler
(M7) builds FFmpeg graphs from it using allow-listed node builders only.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Callable, Optional

from . import loops
from .timebase import US, frame_of, split_transition, time_of

SCHEMA_VERSION = 1

LIMITS = {
    "video_tracks": 8, "audio_tracks": 8, "caption_tracks": 4,
    "items": 2000, "cues": 10_000, "markers": 500, "effects": 8,
    "doc_bytes": 2 * 1024 * 1024,
    "duration_us": 4 * 3600 * US,
    "cue_text": 500, "cue_min_us": 200_000,     # no per-caption maximum (M6 amendment A1): only duration_us bounds a cue
    "name": 60, "marker_label": 80,
}

TRANSITIONS = ("fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight", "wipeup",
               "wipedown", "slideleft", "slideright", "slideup", "slidedown", "circleopen",
               "circleclose", "radial", "smoothleft", "smoothright", "pixelize", "zoomin",
               "distance", "hblur")
LOOKS = ("cinematic", "vintage", "bw", "warm", "cool", "vivid", "fade")   # processors.color_filter presets
# Bundled OFL caption fonts (D3, C9; assets/fonts), in menu order. Inter is the default.
FONTS = ("Inter", "Roboto", "Open Sans", "Lato", "Montserrat", "Poppins", "Nunito Sans", "Noto Sans",
         "Oswald", "Merriweather", "Playfair Display", "Noto Sans SC")
AUDIO_ROLES = ("dialogue", "music", "effects", "other")
LOUDNESS = ("off", "-14", "-16", "-23")
FITS = ("contain", "cover", "stretch")
POSITIONS = ("top", "middle", "bottom")

_ID = re.compile(r"^[a-z]_[0-9a-z]{1,24}$")
_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
# Caption track language: a defined subset of BCP 47 (language[-Script][-REGION]
# [-variant]{0,2}), matched case-insensitively; extensions (-u-, -t-), private use
# (-x-) and irregular tags are refused. _LANG_S2 is the S2 rule; every value it
# accepted stays valid so older projects still load. fullmatch, so a trailing
# newline is refused as in the browser ("$" alone would allow "en\n").
_LANG_S2 = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
_LANG_BCP47 = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z]{4})?(-(?:[A-Za-z]{2}|[0-9]{3}))?"
                         r"(-(?:[A-Za-z0-9]{5,8}|[0-9][A-Za-z0-9]{3})){0,2}$")
LANG_MAX = 35


def valid_language(v) -> bool:
    return isinstance(v, str) and len(v) <= LANG_MAX and bool(_LANG_S2.fullmatch(v) or _LANG_BCP47.fullmatch(v))


class TimelineError(ValueError):
    """A user-facing reason the document was rejected, with where it happened."""

    def __init__(self, message: str, path: str = ""):
        super().__init__(f"{path}: {message}" if path else message)
        self.message, self.path = message, path


@dataclass(frozen=True)
class MediaFacts:
    media_type: str                    # video | audio | image
    duration_us: Optional[int]         # None for still images
    has_video: bool
    has_audio: bool
    channels: Optional[int] = None     # first audio stream's channel count (None = unknown → 2 for loop budgets)


MediaLookup = Callable[[str], Optional[MediaFacts]]


# ── primitive checks ───────────────────────────────────────────────────────

def _obj(v, path, allowed, required=()):
    if not isinstance(v, dict):
        raise TimelineError("must be an object", path)
    extra = set(v) - set(allowed)
    if extra:
        raise TimelineError(f"unknown field '{sorted(extra)[0]}'", path)
    for k in required:
        if k not in v:
            raise TimelineError(f"'{k}' is required", path)
    return v


def _int(v, path, lo, hi):
    if isinstance(v, bool) or not isinstance(v, int):
        raise TimelineError("must be a whole number", path)
    if not lo <= v <= hi:
        raise TimelineError(f"must be between {lo} and {hi}", path)
    return v


def _num(v, path, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise TimelineError("must be a number", path)
    if not lo <= v <= hi:
        raise TimelineError(f"must be between {lo} and {hi}", path)
    return float(v)


def _bool(v, path):
    if not isinstance(v, bool):
        raise TimelineError("must be true or false", path)
    return v


def _choice(v, path, options):
    if v not in options:
        raise TimelineError(f"must be one of {', '.join(map(str, options))}", path)
    return v


def _color(v, path):
    if not isinstance(v, str) or not _COLOR.match(v):
        raise TimelineError("must be a colour like #RRGGBB", path)
    return v.upper()


def _text(v, path, max_len, allow_newlines=False, min_len=1):
    if not isinstance(v, str):
        raise TimelineError("must be text", path)
    keep = "\n" if allow_newlines else ""
    # Control and format characters are removed (incl. bidi overrides); the
    # caption writer escapes the rest for its own format later.
    v = "".join(ch for ch in v.replace("\r\n", "\n")
                if ch in keep or unicodedata.category(ch)[0] != "C")
    v = v.strip()
    if not min_len <= len(v) <= max_len:
        raise TimelineError(f"must be {min_len}–{max_len} characters", path)
    return v


class _Ids:
    def __init__(self):
        self.seen = set()

    def take(self, v, path):
        if not isinstance(v, str) or not _ID.match(v):
            raise TimelineError("ids look like 'c_8f2k1x0a' (letter, underscore, 1–24 of a-z0-9)", path)
        if v in self.seen:
            raise TimelineError(f"duplicate id '{v}'", path)
        self.seen.add(v)
        return v


# ── sections ───────────────────────────────────────────────────────────────

def _settings(v, path):
    v = _obj(v, path, ("width", "height", "fps", "sample_rate", "background"),
             ("width", "height", "fps"))
    w = _int(v["width"], f"{path}.width", 16, 7680)
    h = _int(v["height"], f"{path}.height", 16, 4320)
    if w % 2 or h % 2:
        raise TimelineError("width and height must be even numbers", path)
    fps = _obj(v["fps"], f"{path}.fps", ("num", "den"), ("num", "den"))
    num = _int(fps["num"], f"{path}.fps.num", 1, 240_000)
    den = _int(fps["den"], f"{path}.fps.den", 1, 100_000)
    if not 1 <= num / den <= 240:
        raise TimelineError("frame rate must be between 1 and 240 fps", f"{path}.fps")
    g = math.gcd(num, den)
    return {"width": w, "height": h, "fps": {"num": num // g, "den": den // g},
            "sample_rate": _choice(v.get("sample_rate", 48000), f"{path}.sample_rate", (44100, 48000)),
            "background": _color(v.get("background", "#000000"), f"{path}.background")}


def _transition(v, path, audio):
    if v is None:
        return None
    v = _obj(v, path, ("type", "duration_us"), ("type", "duration_us"))
    types = ("crossfade",) if audio else TRANSITIONS
    return {"type": _choice(v["type"], f"{path}.type", types),
            "duration_us": _int(v["duration_us"], f"{path}.duration_us", 1, 10 * US)}


def _effects(v, path, audio):
    if not isinstance(v, list) or len(v) > LIMITS["effects"]:
        raise TimelineError(f"must be a list of at most {LIMITS['effects']} effects", path)
    out = []
    for i, e in enumerate(v):
        p = f"{path}[{i}]"
        e = _obj(e, p, ("op", "params"), ("op", "params"))
        op = e["op"]
        if audio:
            _choice(op, f"{p}.op", ("denoise",))
            prm = _obj(e["params"], f"{p}.params", ("method", "strength"))
            out.append({"op": op, "params": {
                "method": _choice(prm.get("method", "afftdn"), f"{p}.params.method", ("afftdn", "anlmdn")),
                "strength": _int(prm.get("strength", 10), f"{p}.params.strength", 1, 30)}})
        else:
            _choice(op, f"{p}.op", ("look", "color"))
            if op == "look":
                prm = _obj(e["params"], f"{p}.params", ("preset",), ("preset",))
                out.append({"op": op, "params": {"preset": _choice(prm["preset"], f"{p}.params.preset", LOOKS)}})
            else:
                prm = _obj(e["params"], f"{p}.params", ("brightness", "contrast", "saturation"))
                out.append({"op": op, "params": {
                    "brightness": _num(prm.get("brightness", 0.0), f"{p}.params.brightness", -1, 1),
                    "contrast": _num(prm.get("contrast", 1.0), f"{p}.params.contrast", 0, 3),
                    "saturation": _num(prm.get("saturation", 1.0), f"{p}.params.saturation", 0, 3)}})
    return out


_ITEM_COMMON = ("id", "media_id", "link", "start_us", "in_us", "out_us", "speed", "effects", "transition_in")
_VIDEO_ITEM = _ITEM_COMMON + ("fit", "transform", "crop", "opacity")
_AUDIO_ITEM = _ITEM_COMMON + ("gain_db", "muted", "fade_in_us", "fade_out_us", "loop")


def _item(v, path, audio, ids, lookup, settings):
    v = _obj(v, path, _AUDIO_ITEM if audio else _VIDEO_ITEM,
             ("id", "media_id", "start_us", "in_us", "out_us"))
    it = {"id": ids.take(v["id"], f"{path}.id")}
    mid = v["media_id"]
    if not isinstance(mid, str) or not _HEX32.match(mid):
        raise TimelineError("must be a media id", f"{path}.media_id")
    facts = lookup(mid)
    if facts is None:
        raise TimelineError("this media item is not available in the sequence's project", f"{path}.media_id")
    if audio and not facts.has_audio:
        raise TimelineError("an audio track needs audio or a video with sound", f"{path}.media_id")
    if not audio and not (facts.has_video or facts.media_type == "image"):
        raise TimelineError("a video track needs a video or a still image", f"{path}.media_id")
    it["media_id"] = mid
    link = v.get("link")
    if link is not None and (not isinstance(link, str) or not _ID.match(link)):
        raise TimelineError("must be an id or null", f"{path}.link")
    it["link"] = link
    start = _int(v["start_us"], f"{path}.start_us", 0, LIMITS["duration_us"])
    in_us = _int(v["in_us"], f"{path}.in_us", 0, LIMITS["duration_us"])
    out_us = _int(v["out_us"], f"{path}.out_us", 1, LIMITS["duration_us"])
    if out_us <= in_us:
        raise TimelineError("out_us must be after in_us", path)
    still = facts.media_type == "image"
    speed = _num(v.get("speed", 1.0), f"{path}.speed", 0.25, 4.0)
    if still:
        if in_us != 0 or speed != 1.0:
            raise TimelineError("a still image starts at in_us 0 and plays at speed 1", path)
    else:
        num, den = settings["fps"]["num"], settings["fps"]["den"]
        tolerance = time_of(1, num, den)                       # one sequence frame
        if out_us > facts.duration_us + tolerance:
            raise TimelineError(f"out_us is past the end of the media ({facts.duration_us} µs)", f"{path}.out_us")
    it.update(start_us=start, in_us=in_us, out_us=out_us, speed=speed)
    it["effects"] = _effects(v.get("effects", []), f"{path}.effects", audio)
    it["transition_in"] = _transition(v.get("transition_in"), f"{path}.transition_in", audio)
    length = int(round((out_us - in_us) / speed))
    if audio and v.get("loop") is not None:
        it["loop"] = _loop(v["loop"], f"{path}.loop", it, settings)
        length = it["loop"]["length_us"]
        start = it["start_us"]
    if audio:
        it["gain_db"] = _num(v.get("gain_db", 0.0), f"{path}.gain_db", -60, 24)
        it["muted"] = _bool(v.get("muted", False), f"{path}.muted")
        it["fade_in_us"] = _int(v.get("fade_in_us", 0), f"{path}.fade_in_us", 0, LIMITS["duration_us"])
        it["fade_out_us"] = _int(v.get("fade_out_us", 0), f"{path}.fade_out_us", 0, LIMITS["duration_us"])
        if it["fade_in_us"] + it["fade_out_us"] > length:
            raise TimelineError("fades are longer than the clip", path)
    else:
        it["fit"] = _choice(v.get("fit", "contain"), f"{path}.fit", FITS)
        tr = _obj(v.get("transform", {}), f"{path}.transform", ("scale", "x", "y", "rotate"))
        it["transform"] = {"scale": _num(tr.get("scale", 1.0), f"{path}.transform.scale", 0.1, 10),
                           "x": _num(tr.get("x", 0.0), f"{path}.transform.x", -2, 2),
                           "y": _num(tr.get("y", 0.0), f"{path}.transform.y", -2, 2),
                           "rotate": _choice(tr.get("rotate", 0), f"{path}.transform.rotate", (0, 90, 180, 270))}
        cr = _obj(v.get("crop", {}), f"{path}.crop", ("l", "t", "r", "b"))
        crop = {k: _num(cr.get(k, 0.0), f"{path}.crop.{k}", 0, 0.45) for k in ("l", "t", "r", "b")}
        it["crop"] = crop
        it["opacity"] = _num(v.get("opacity", 1.0), f"{path}.opacity", 0, 1)
    if start + length > LIMITS["duration_us"]:
        raise TimelineError("the clip ends after the 4-hour limit", path)
    it["_facts"] = facts                                   # removed before returning
    return it


def _loop(v, path, it, settings):
    """A looped audio item (M6 plan §5.3). Normalises the item's times to the
    sample grid (in place) and returns the normalised loop field."""
    v = _obj(v, path, ("length_us", "phase_us"), ("length_us",))
    length = _int(v["length_us"], f"{path}.length_us", 1, LIMITS["duration_us"])
    phase = _int(v.get("phase_us", 0), f"{path}.phase_us", 0, LIMITS["duration_us"])
    if it["speed"] != 1.0:
        raise TimelineError("a looped clip plays at normal speed", path)
    if it["link"] is not None:
        raise TimelineError("a linked clip cannot loop: unlink it first", path)
    if it["transition_in"] is not None:
        raise TimelineError("a looped clip cannot have a transition (crossfades come with rendering, M7)", path)
    rate = settings["sample_rate"]
    it["loop"] = {"length_us": length, "phase_us": phase}
    loops.normalise(it, rate)
    p = loops.params(it, rate)
    lo, hi = loops.body_limits(rate)
    if not lo <= p["B"] <= hi:
        raise TimelineError("a loop body (in to out) lasts between 1 second and 10 minutes", path)
    if p["phi"] >= p["B"]:
        raise TimelineError("the loop phase must be shorter than the loop body", f"{path}.phase_us")
    one_frame = loops.n_of(time_of(1, settings["fps"]["num"], settings["fps"]["den"]), rate)
    if p["L"] < one_frame:
        raise TimelineError("a looped clip lasts at least one frame", f"{path}.length_us")
    return it["loop"]


def _duck(v, path):
    if v is None:
        return None
    v = _obj(v, path, ("under", "amount_db", "attack_ms", "release_ms"), ("under",))
    return {"under": _choice(v["under"], f"{path}.under", AUDIO_ROLES),
            "amount_db": _num(v.get("amount_db", 12.0), f"{path}.amount_db", 0, 40),
            "attack_ms": _int(v.get("attack_ms", 20), f"{path}.attack_ms", 1, 2000),
            "release_ms": _int(v.get("release_ms", 400), f"{path}.release_ms", 10, 5000)}


def _caption_style(v, path):
    v = _obj(v, path, ("font", "size", "color", "outline", "outline_px", "bold", "box", "box_color",
                       "box_opacity", "position", "margin_v", "max_chars_per_line", "pos"))
    out = {"font": _choice(v.get("font", "Inter"), f"{path}.font", FONTS),
            "size": _int(v.get("size", 54), f"{path}.size", 12, 200),
            "color": _color(v.get("color", "#FFFFFF"), f"{path}.color"),
            "outline": _color(v.get("outline", "#000000"), f"{path}.outline"),
            "outline_px": _int(v.get("outline_px", 3), f"{path}.outline_px", 0, 12),
            "bold": _bool(v.get("bold", False), f"{path}.bold"),
            "box": _bool(v.get("box", False), f"{path}.box"),
            "box_color": _color(v.get("box_color", "#000000"), f"{path}.box_color"),
            "box_opacity": _num(v.get("box_opacity", 0.6), f"{path}.box_opacity", 0, 1),
            "position": _choice(v.get("position", "bottom"), f"{path}.position", POSITIONS),
            "margin_v": _int(v.get("margin_v", 60), f"{path}.margin_v", 0, 1000),
            "max_chars_per_line": _int(v.get("max_chars_per_line", 42), f"{path}.max_chars_per_line", 16, 80)}
    # The track's position (owner amendment A3): every caption of the track without its own pos is centred
    # here. Absent (or null) = the style's place (position and margin_v), as before.
    if v.get("pos") is not None:
        out["pos"] = _track_pos(v["pos"], f"{path}.pos")
    return out


def _cue_pos(v, path):
    """Where one caption is drawn: the centre of its text block as fractions of the frame (0 = left / top,
    1 = right / bottom), so it is the same at every preview size and output resolution. Without it the
    caption is placed by its track's position (style.pos) if it has one, else by the style's place
    (position and margin_v), as before."""
    v = _obj(v, path, ("x", "y"), ("x", "y"))
    return {"x": _num(v["x"], f"{path}.x", 0, 1), "y": _num(v["y"], f"{path}.y", 0, 1)}


def _track_pos(v, path):
    """A caption track's Caption position (owner amendment A3): a point in frame fractions, as a cue's pos,
    and optionally the anchor of the caption block on it, numbered like ASS \\an (7 8 9 = top left, centre,
    right; 4 5 6 = middle; 1 2 3 = bottom). Without it the block is centred on the point (5)."""
    v = _obj(v, path, ("x", "y", "anchor"), ("x", "y"))
    out = {"x": _num(v["x"], f"{path}.x", 0, 1), "y": _num(v["y"], f"{path}.y", 0, 1)}
    if v.get("anchor") is not None:
        out["anchor"] = _int(v["anchor"], f"{path}.anchor", 1, 9)
    return out


def _cues(v, path, ids):
    if not isinstance(v, list):
        raise TimelineError("must be a list", path)
    out = []
    for i, c in enumerate(v):
        p = f"{path}[{i}]"
        c = _obj(c, p, ("id", "start_us", "end_us", "text", "pos"), ("id", "start_us", "end_us", "text"))
        s = _int(c["start_us"], f"{p}.start_us", 0, LIMITS["duration_us"])
        e = _int(c["end_us"], f"{p}.end_us", 1, LIMITS["duration_us"])
        if e - s < LIMITS["cue_min_us"]:
            raise TimelineError("a caption lasts at least 0.2 s", p)
        text = _text(c["text"], f"{p}.text", LIMITS["cue_text"], allow_newlines=True)
        if text.count("\n") > 2:
            raise TimelineError("a caption has at most 3 lines", f"{p}.text")
        cue = {"id": ids.take(c["id"], f"{p}.id"), "start_us": s, "end_us": e, "text": text}
        if c.get("pos") is not None:                   # a caption moved in the frame (owner request before S5)
            cue["pos"] = _cue_pos(c["pos"], f"{p}.pos")
        out.append(cue)
    out.sort(key=lambda c: (c["start_us"], c["end_us"], c["id"]))
    for a, b in zip(out, out[1:]):
        if b["start_us"] < a["end_us"]:
            raise TimelineError(f"captions '{a['id']}' and '{b['id']}' overlap", path)
    return out


# ── track-level rules: overlaps and transitions (§4.2.1) ───────────────────

def _check_track_items(items, path, audio, settings, warnings):
    """Items are sorted by start. Video uses the sequence frame grid; audio
    uses the sample grid (so audio edits can be sample-accurate)."""
    if audio:
        num, den = settings["sample_rate"], 1
    else:
        num, den = settings["fps"]["num"], settings["fps"]["den"]
    spans = []
    for it in items:
        s, e = loops.item_span(it, num, den)
        if e - s < 1:
            raise TimelineError("a clip must be at least one frame long", f"{path}/{it['id']}")
        spans.append((s, e))
    for i, (it, (s, e)) in enumerate(zip(items, spans)):
        if i and s < spans[i - 1][1]:
            raise TimelineError(f"clips '{items[i - 1]['id']}' and '{it['id']}' overlap", path)
        tr = it["transition_in"]
        if tr is None:
            continue
        if i == 0 or spans[i - 1][1] != s:
            raise TimelineError("a transition needs a clip that ends exactly where this one starts",
                                f"{path}/{it['id']}.transition_in")
        d = max(1, frame_of(tr["duration_us"], num, den))
        left, right = split_transition(d)
        prev, (ps, pe) = items[i - 1], spans[i - 1]
        if left > pe - ps or right > e - s:
            raise TimelineError("the transition is longer than the clips around it",
                                f"{path}/{it['id']}.transition_in")
        nxt = items[i + 1]["transition_in"] if i + 1 < len(items) else None
        if nxt is not None:
            nd = max(1, frame_of(nxt["duration_us"], num, den))
            if right + split_transition(nd)[0] > e - s:
                raise TimelineError("this clip is too short for the transitions on both of its ends",
                                    f"{path}/{it['id']}")
        # Handles: source material beyond the cut on each side (held frames if missing).
        unit = time_of(1, num, den)
        a_facts, b_facts = prev["_facts"], it["_facts"]
        short = []
        if a_facts.duration_us is not None and not loops.is_looped(prev) and \
                prev["out_us"] + int(right * unit * prev["speed"]) > a_facts.duration_us + unit:
            short.append(prev["id"])
        if b_facts.duration_us is not None and it["in_us"] - int(left * unit * it["speed"]) < -unit:
            short.append(it["id"])
        if short:
            warnings.append({"code": "handle_short", "item": it["id"], "clips": short,
                             "message": "Not enough extra footage beyond the cut; the edge frame is held "
                                        "during part of the transition."})
    return spans


def validate_timeline(raw, media_lookup: MediaLookup):
    """→ (normalised document, duration_us, warnings). Raises TimelineError."""
    if isinstance(raw, (str, bytes)):
        if len(raw) > LIMITS["doc_bytes"]:
            raise TimelineError("the timeline is larger than 2 MB")
        try:
            raw = json.loads(raw)
        except ValueError:
            raise TimelineError("the timeline is not valid JSON") from None
    doc = _obj(raw, "timeline", ("schema", "settings", "tracks", "markers", "master"),
               ("schema", "settings", "tracks"))
    if doc["schema"] != SCHEMA_VERSION:
        raise TimelineError(f"unsupported schema version (this server reads {SCHEMA_VERSION})", "timeline.schema")
    settings = _settings(doc["settings"], "settings")
    ids = _Ids()
    tracks_in = doc["tracks"]
    if not isinstance(tracks_in, list) or not tracks_in:
        raise TimelineError("must be a non-empty list", "tracks")
    counts = {"video": 0, "audio": 0, "caption": 0}
    n_items = n_cues = 0
    tracks, warnings, max_end_us = [], [], 0
    num, den = settings["fps"]["num"], settings["fps"]["den"]
    for ti, t in enumerate(tracks_in):
        p = f"tracks[{ti}]"
        if not isinstance(t, dict):
            raise TimelineError("must be an object", p)
        kind = _choice(t.get("kind"), f"{p}.kind", ("video", "audio", "caption"))
        counts[kind] += 1
        if counts[kind] > LIMITS[f"{kind}_tracks"]:
            raise TimelineError(f"at most {LIMITS[f'{kind}_tracks']} {kind} tracks", p)
        if kind == "caption":
            t = _obj(t, p, ("id", "kind", "name", "language", "hidden", "locked", "style", "cues"),
                     ("id", "kind", "name"))
        elif kind == "audio":
            t = _obj(t, p, ("id", "kind", "name", "role", "gain_db", "muted", "solo", "locked", "duck", "items"),
                     ("id", "kind", "name"))
        else:
            t = _obj(t, p, ("id", "kind", "name", "hidden", "locked", "items"), ("id", "kind", "name"))
        tr = {"id": ids.take(t["id"], f"{p}.id"), "kind": kind,
              "name": _text(t["name"], f"{p}.name", LIMITS["name"]),
              "locked": _bool(t.get("locked", False), f"{p}.locked")}
        if kind == "caption":
            lang = t.get("language", "en")
            if not valid_language(lang):
                raise TimelineError("must be a language code like 'en', 'zh-Hant' or 'pt-BR'", f"{p}.language")
            tr.update(language=lang, hidden=_bool(t.get("hidden", False), f"{p}.hidden"),
                      style=_caption_style(t.get("style", {}), f"{p}.style"),
                      cues=_cues(t.get("cues", []), f"{p}.cues", ids))
            n_cues += len(tr["cues"])
            if tr["cues"]:
                max_end_us = max(max_end_us, tr["cues"][-1]["end_us"])
        else:
            audio = kind == "audio"
            if audio:
                tr.update(role=_choice(t.get("role", "other"), f"{p}.role", AUDIO_ROLES),
                          gain_db=_num(t.get("gain_db", 0.0), f"{p}.gain_db", -60, 12),
                          muted=_bool(t.get("muted", False), f"{p}.muted"),
                          solo=_bool(t.get("solo", False), f"{p}.solo"),
                          duck=_duck(t.get("duck"), f"{p}.duck"))
                if tr["duck"] and tr["duck"]["under"] == tr["role"]:
                    raise TimelineError("a track cannot duck under its own role", f"{p}.duck.under")
            else:
                tr["hidden"] = _bool(t.get("hidden", False), f"{p}.hidden")
            items_in = t.get("items", [])
            if not isinstance(items_in, list):
                raise TimelineError("must be a list", f"{p}.items")
            items = [_item(v, f"{p}.items[{i}]", audio, ids, media_lookup, settings)
                     for i, v in enumerate(items_in)]
            items.sort(key=lambda it: (it["start_us"], it["id"]))
            _check_track_items(items, p, audio, settings, warnings)
            for it in items:
                max_end_us = max(max_end_us, loops.item_end_us(it))
            n_items += len(items)
            tr["items"] = items
        tracks.append(tr)
    if n_items > LIMITS["items"]:
        raise TimelineError(f"at most {LIMITS['items']} clips in a sequence", "tracks")
    if n_cues > LIMITS["cues"]:
        raise TimelineError(f"at most {LIMITS['cues']} captions in a sequence", "tracks")
    # Looped bodies are buffered whole by the renderer (aloop): 512 MiB in total per sequence.
    loop_bytes = loops.total_cost(((it, it["_facts"].channels) for tr in tracks if tr["kind"] == "audio"
                                   for it in tr["items"]), settings["sample_rate"])
    if loop_bytes > loops.BUDGET_BYTES:
        raise TimelineError(loops.budget_message(loop_bytes), "tracks")
    # Link groups: items sharing a link use the same media, one per track kind.
    groups = {}
    for tr in tracks:
        for it in tr.get("items", []):
            if it["link"]:
                groups.setdefault(it["link"], []).append((tr["kind"], it))
    for link, members in groups.items():
        kinds = [k for k, _ in members]
        if len(set(kinds)) != len(kinds) or len({it["media_id"] for _, it in members}) != 1:
            raise TimelineError("linked clips must share one media item, one clip per track kind", f"link {link}")
    markers_in = doc.get("markers", [])
    if not isinstance(markers_in, list) or len(markers_in) > LIMITS["markers"]:
        raise TimelineError(f"must be a list of at most {LIMITS['markers']} markers", "markers")
    markers = []
    for i, m in enumerate(markers_in):
        p = f"markers[{i}]"
        m = _obj(m, p, ("id", "at_us", "label"), ("id", "at_us"))
        markers.append({"id": ids.take(m["id"], f"{p}.id"),
                        "at_us": _int(m["at_us"], f"{p}.at_us", 0, LIMITS["duration_us"]),
                        "label": _text(m.get("label", ""), f"{p}.label", LIMITS["marker_label"], min_len=0)})
    markers.sort(key=lambda m: (m["at_us"], m["id"]))
    ma = _obj(doc.get("master", {}), "master", ("gain_db", "loudness_target", "limiter"))
    master = {"gain_db": _num(ma.get("gain_db", 0.0), "master.gain_db", -30, 12),
              "loudness_target": _choice(ma.get("loudness_target", "off"), "master.loudness_target", LOUDNESS),
              "limiter": _bool(ma.get("limiter", True), "master.limiter")}
    for tr in tracks:
        for it in tr.get("items", []):
            it.pop("_facts", None)
    out = {"schema": SCHEMA_VERSION, "settings": settings, "tracks": tracks,
           "markers": markers, "master": master}
    end_frame = frame_of(max_end_us, num, den) if max_end_us else 0
    if max_end_us and time_of(end_frame, num, den) < max_end_us:
        end_frame += 1                                     # a partial last frame still counts
    duration_us = time_of(end_frame, num, den)
    if len(canonical_json(out)) > LIMITS["doc_bytes"]:
        raise TimelineError("the timeline is larger than 2 MB")
    return out, duration_us, warnings


def canonical_json(doc) -> str:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def media_refs(doc) -> list:
    """Every media id the document uses, in first-use order."""
    seen = {}
    for tr in doc.get("tracks", []):
        for it in tr.get("items", []):
            seen.setdefault(it["media_id"], None)
    return list(seen)


def new_timeline(width=1920, height=1080, fps=(30, 1)) -> dict:
    """The starting document of a new sequence: one video and two audio tracks
    and a caption track, all empty."""
    return {"schema": SCHEMA_VERSION,
            "settings": {"width": width, "height": height, "fps": {"num": fps[0], "den": fps[1]},
                         "sample_rate": 48000, "background": "#000000"},
            "tracks": [{"id": "t_v1", "kind": "video", "name": "Video 1", "items": []},
                       {"id": "t_a1", "kind": "audio", "name": "Dialogue", "role": "dialogue", "items": []},
                       {"id": "t_a2", "kind": "audio", "name": "Music", "role": "music", "items": []},
                       {"id": "t_c1", "kind": "caption", "name": "Captions", "language": "en", "cues": []}],
            "markers": [], "master": {"gain_db": 0.0, "loudness_target": "off", "limiter": True}}
