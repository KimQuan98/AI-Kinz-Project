"""
CutPlan v1: the typed, allow-listed edit plan of Auto Edit (PHASE3_M5_PLAN.md §2).

    {"version": 1, "goal": "remove_silences", "sequence_id": "<32 hex>", "base_revision": 41,
     "params": {...}, "ripple_tracks": ["t_v1", "t_a1", "t_c1"],
     "ops": [{"id": "o_1", "op": "remove_range", "start_us": …, "end_us": …,
              "reason": "…", "evidence": [{…}], "enabled": true}, …]}

Every plan — from the planner, from a user, or in future from a language
model — passes validate_plan() before anything is applied. Strings are plain
text; they are never used as paths, commands or filter syntax.

apply_plan() is the ONE applier (preview and apply call it with the same
arguments). All op times are in the base revision's coordinates (§2.4): the
enabled removals form one sorted, disjoint list R on the sequence frame grid
(timebase.frame_of / time_of, halves round up), and one mapping
m(t) = t − (removed length before t) places everything that survives.
apply_keep_only() builds a short-form sequence from one keep_only_ranges op
(§2.5). Both results are plain timelines that the caller validates with
timeline.validate_timeline.
"""
from __future__ import annotations

import bisect
import copy
import json
import math
import re
import unicodedata
from typing import Callable, Dict, List, Optional, Tuple

from . import loops
from .timebase import frame_of, item_length_us, split_transition, time_of
from .timeline import LIMITS as TL_LIMITS, TRANSITIONS

PLAN_VERSION = 1
GOALS = ("remove_silences", "dead_air", "scene_markers", "short_form")
OPS = ("remove_range", "keep_only_ranges", "split_at", "add_marker", "set_gain", "add_transition")
LIMITS = {"ops": 2000, "plan_bytes": 1024 * 1024, "reason": 300, "label": 80, "measure": 120,
          "evidence": 64, "notes": 12, "note": 160, "ranges": 64}
MAX_US = TL_LIMITS["duration_us"]

_OP_ID = re.compile(r"^o_[0-9a-z]{1,24}$")
_ID = re.compile(r"^[a-z]_[0-9a-z]{1,24}$")
_HEX32 = re.compile(r"^[0-9a-f]{32}$")

Range = Tuple[int, int]


class PlanError(ValueError):
    """A user-facing reason a plan (or its use) was rejected."""

    def __init__(self, message: str, path: str = "", code: str = "invalid_plan"):
        super().__init__(f"{path}: {message}" if path else message)
        self.message, self.path, self.code = message, path, code


# ── parameters (per goal; defaults, ranges, normalisation) ──────────────────

PARAMS = {
    # name: (kind, default, lo, hi, step)
    "remove_silences": {"source": ("choice", "silence", ("silence", "pauses")),
                        "threshold_db": ("int", -30, -60, -20),
                        "min_pause_s": ("num", 1.0, 0.5, 10.0, 0.1),
                        "padding_s": ("num", 0.2, 0.0, 1.0, 0.05),
                        "cut_music": ("bool", False)},
    "dead_air": {"cut_music": ("bool", False)},
    "scene_markers": {"split": ("bool", False)},
    "short_form": {"window_s": ("int", 30, 15, 60), "count": ("int", 3, 1, 10),
                   "aspect": ("choice", "keep", ("keep", "9:16"))},
}


def normalise_params(goal: str, raw) -> dict:
    """Defaults filled, numbers rounded to their step, unknown keys rejected."""
    if goal not in GOALS:
        raise PlanError("unknown goal", "goal")
    spec = PARAMS[goal]
    raw = {} if raw is None else raw
    if not isinstance(raw, dict):
        raise PlanError("must be an object", "params")
    extra = set(raw) - set(spec)
    if extra:
        raise PlanError(f"unknown parameter '{sorted(extra)[0]}'", "params")
    out = {}
    for name, sp in spec.items():
        v = raw.get(name, sp[1])
        p = f"params.{name}"
        kind = sp[0]
        if kind == "bool":
            if not isinstance(v, bool):
                raise PlanError("must be true or false", p)
        elif kind == "choice":
            if v not in sp[2]:
                raise PlanError(f"must be one of {', '.join(sp[2])}", p)
        elif kind == "int":
            if isinstance(v, bool) or not isinstance(v, int) or not sp[2] <= v <= sp[3]:
                raise PlanError(f"must be a whole number from {sp[2]} to {sp[3]}", p)
        else:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise PlanError("must be a number", p)
            v = round(round(float(v) / sp[4]) * sp[4], 4)
            if not sp[2] <= v <= sp[3]:
                raise PlanError(f"must be from {sp[2]} to {sp[3]}", p)
        out[name] = v
    if goal == "remove_silences" and not out["padding_s"] < out["min_pause_s"] / 2:
        raise PlanError("padding must be less than half the minimum pause", "params.padding_s")
    return out


# ── small helpers ──────────────────────────────────────────────────────────

def _obj(v, path, allowed, required=()):
    if not isinstance(v, dict):
        raise PlanError("must be an object", path)
    extra = set(v) - set(allowed)
    if extra:
        raise PlanError(f"unknown field '{sorted(extra)[0]}'", path)
    for k in required:
        if k not in v:
            raise PlanError(f"'{k}' is required", path)
    return v


def _int(v, path, lo, hi):
    if isinstance(v, bool) or not isinstance(v, int):
        raise PlanError("must be a whole number", path)
    if not lo <= v <= hi:
        raise PlanError(f"must be between {lo} and {hi}", path)
    return v


def _num(v, path, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise PlanError("must be a number", path)
    if not lo <= v <= hi:
        raise PlanError(f"must be between {lo} and {hi}", path)
    return float(v)


def _text(v, path, max_len, min_len=1):
    """Plain text: control/format characters are REJECTED (not stripped)."""
    if not isinstance(v, str):
        raise PlanError("must be text", path)
    if any(unicodedata.category(ch)[0] == "C" for ch in v):
        raise PlanError("must not contain control characters", path)
    v = v.strip()
    if not min_len <= len(v) <= max_len:
        raise PlanError(f"must be {min_len}–{max_len} characters", path)
    return v


def _bool(v, path):
    if not isinstance(v, bool):
        raise PlanError("must be true or false", path)
    return v


def item_end(it) -> int:
    return loops.item_end_us(it)                   # a looped item ends at start + loop length (M6 §5.3)


def _grid(track, settings):
    if track["kind"] == "audio":
        return settings["sample_rate"], 1
    return settings["fps"]["num"], settings["fps"]["den"]


def snap(t: int, settings) -> int:
    """To the sequence frame grid (timebase, halves round up)."""
    num, den = settings["fps"]["num"], settings["fps"]["den"]
    return time_of(frame_of(max(0, int(t)), num, den), num, den)


def frame_us(settings) -> int:
    return time_of(1, settings["fps"]["num"], settings["fps"]["den"])


def merge(ranges) -> List[Range]:
    out: List[List[int]] = []
    for s, e in sorted(ranges):
        if e <= s:
            continue
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(s, e) for s, e in out]


def subtract(a, b) -> List[Range]:
    """a − b for sorted, disjoint range lists."""
    out = []
    b = list(b)
    for s, e in a:
        cur = s
        for bs, be in b:
            if be <= cur or bs >= e:
                continue
            if bs > cur:
                out.append((cur, bs))
            cur = max(cur, be)
            if cur >= e:
                break
        if cur < e:
            out.append((cur, e))
    return out


def intersect(a, b) -> List[Range]:
    out, i, j = [], 0, 0
    a, b = list(a), list(b)
    while i < len(a) and j < len(b):
        s, e = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if s < e:
            out.append((s, e))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return out


class Mapping:
    """m(t) for a sorted, disjoint list of removed ranges R (base coordinates)."""

    def __init__(self, removed: List[Range]):
        self.R = list(removed)
        self.starts = [s for s, _ in self.R]
        self.cum = [0]
        for s, e in self.R:
            self.cum.append(self.cum[-1] + (e - s))

    def inside(self, t: int) -> Optional[Range]:
        i = bisect.bisect_right(self.starts, t) - 1
        if i >= 0 and self.R[i][0] <= t < self.R[i][1]:
            return self.R[i]
        return None

    def touches(self, t: int) -> bool:
        """t is inside a removed range or on one of its edges."""
        i = bisect.bisect_right(self.starts, t) - 1
        if i >= 0 and self.R[i][0] <= t <= self.R[i][1]:
            return True
        return i + 1 < len(self.R) and self.R[i + 1][0] == t

    def __call__(self, t: int) -> int:
        i = bisect.bisect_right(self.starts, t) - 1        # ranges starting at or before t
        if i >= 0 and t < self.R[i][1]:
            return self.R[i][0] - self.cum[i]               # inside → the cut point
        return t - self.cum[i + 1]

    def segment(self, t: int) -> int:
        """Index of the kept segment holding t (number of removals ending at or before t)."""
        return bisect.bisect_right([e for _, e in self.R], t)

    @property
    def total(self) -> int:
        return self.cum[-1]


class _Ids:
    def __init__(self, doc):
        self.taken = set()
        for tr in doc["tracks"]:
            self.taken.add(tr["id"])
            for it in tr.get("items", []):
                self.taken.add(it["id"])
                if it.get("link"):
                    self.taken.add(it["link"])
            for c in tr.get("cues", []):
                self.taken.add(c["id"])
        for m in doc.get("markers", []):
            self.taken.add(m["id"])
        self.n = 0

    def new(self, prefix: str) -> str:
        while True:
            self.n += 1
            cand = f"{prefix}_ap{self.n:x}"
            if cand not in self.taken:
                self.taken.add(cand)
                return cand


# ── validation ─────────────────────────────────────────────────────────────

def _tracks_by_id(doc) -> Dict[str, dict]:
    return {t["id"]: t for t in doc["tracks"]}


def _items_by_id(doc) -> Dict[str, Tuple[dict, dict]]:
    out = {}
    for tr in doc["tracks"]:
        for it in tr.get("items", []):
            out[it["id"]] = (tr, it)
    return out


def _evidence(v, path, tracks, media_ok):
    if not isinstance(v, list) or not 1 <= len(v) <= LIMITS["evidence"]:
        raise PlanError(f"must be a list of 1–{LIMITS['evidence']} entries", path)
    out = []
    for i, e in enumerate(v):
        p = f"{path}[{i}]"
        e = _obj(e, p, ("media_id", "track", "source_range_s", "measure"),
                 ("media_id", "track", "source_range_s", "measure"))
        mid = e["media_id"]
        if not isinstance(mid, str) or not _HEX32.match(mid) or not media_ok(mid):
            raise PlanError("must be a media item used in this sequence", f"{p}.media_id")
        if e["track"] not in tracks:
            raise PlanError("unknown track", f"{p}.track")
        r = e["source_range_s"]
        if not isinstance(r, list) or len(r) != 2:
            raise PlanError("must be [start, end] in seconds", f"{p}.source_range_s")
        a = _num(r[0], f"{p}.source_range_s[0]", 0, MAX_US / 1e6)
        b = _num(r[1], f"{p}.source_range_s[1]", 0, MAX_US / 1e6)
        if b < a:
            raise PlanError("end before start", f"{p}.source_range_s")
        out.append({"media_id": mid, "track": e["track"], "source_range_s": [round(a, 3), round(b, 3)],
                    "measure": _text(e["measure"], f"{p}.measure", LIMITS["measure"])})
    return out


_COMMON = ("id", "op", "reason", "evidence", "enabled")
_FIELDS = {
    "remove_range": _COMMON + ("start_us", "end_us"),
    "keep_only_ranges": _COMMON + ("ranges", "score", "notes", "framing"),
    "split_at": _COMMON + ("at_us",),
    "add_marker": _COMMON + ("at_us", "label"),
    "set_gain": _COMMON + ("item", "gain_db"),
    "add_transition": _COMMON + ("item", "type", "duration_us"),
}
_REQUIRED = {
    "remove_range": ("start_us", "end_us"), "keep_only_ranges": ("ranges",), "split_at": ("at_us",),
    "add_marker": ("at_us", "label"), "set_gain": ("item", "gain_db"),
    "add_transition": ("item", "type", "duration_us"),
}


def validate_plan(raw, base_doc: dict, base_duration_us: int, media_ok: Callable[[str], bool],
                  sequence_id: Optional[str] = None, base_revision: Optional[int] = None) -> dict:
    """Closed-schema check of a plan against its base revision's (validated)
    timeline. Returns the normalised plan. Raises PlanError."""
    if isinstance(raw, (str, bytes)):
        if len(raw) > LIMITS["plan_bytes"]:
            raise PlanError("the plan is larger than 1 MB")
        try:
            raw = json.loads(raw)
        except ValueError:
            raise PlanError("the plan is not valid JSON") from None
    plan = _obj(raw, "plan", ("version", "goal", "sequence_id", "base_revision", "params", "ripple_tracks", "ops"),
                ("version", "goal", "sequence_id", "base_revision", "params", "ripple_tracks", "ops"))
    if plan["version"] != PLAN_VERSION or isinstance(plan["version"], bool):
        raise PlanError(f"unsupported plan version (this server reads {PLAN_VERSION})", "version")
    if plan["goal"] not in GOALS:
        raise PlanError("unknown goal", "goal")
    if not isinstance(plan["sequence_id"], str) or not _HEX32.match(plan["sequence_id"]):
        raise PlanError("must be a sequence id", "sequence_id")
    if sequence_id is not None and plan["sequence_id"] != sequence_id:
        raise PlanError("the plan belongs to another sequence", "sequence_id")
    rev = _int(plan["base_revision"], "base_revision", 1, 2 ** 31)
    if base_revision is not None and rev != base_revision:
        raise PlanError("the plan was made for another revision", "base_revision", code="stale")
    params = normalise_params(plan["goal"], plan["params"])
    tracks = _tracks_by_id(base_doc)
    items = _items_by_id(base_doc)
    settings = base_doc["settings"]
    fr = frame_us(settings)

    # ripple_tracks: the sole authority for which tracks a plan cuts, splits or shifts
    rt = plan["ripple_tracks"]
    if not isinstance(rt, list) or len(rt) > len(tracks):
        raise PlanError("must be a list of track ids", "ripple_tracks")
    seen = set()
    for i, t in enumerate(rt):
        if t not in tracks:
            raise PlanError("unknown track", f"ripple_tracks[{i}]")
        if t in seen:
            raise PlanError("duplicate track", f"ripple_tracks[{i}]")
        seen.add(t)
        if tracks[t].get("locked"):
            raise PlanError(f"track '{tracks[t]['name']}' is locked; unlock it to cut it", f"ripple_tracks[{i}]",
                            code="track_locked")

    ops_in = plan["ops"]
    if not isinstance(ops_in, list) or len(ops_in) > LIMITS["ops"]:
        raise PlanError(f"must be a list of at most {LIMITS['ops']} operations", "ops")
    ops, ids, kinds = [], set(), set()
    for i, o in enumerate(ops_in):
        p = f"ops[{i}]"
        if not isinstance(o, dict):
            raise PlanError("must be an object", p)
        kind = o.get("op")
        if kind not in OPS:
            raise PlanError("unknown operation", f"{p}.op")
        o = _obj(o, p, _FIELDS[kind], ("id", "op", "reason", "evidence", "enabled") + _REQUIRED[kind])
        oid = o["id"]
        if not isinstance(oid, str) or not _OP_ID.match(oid):
            raise PlanError("op ids look like 'o_12'", f"{p}.id")
        if oid in ids:
            raise PlanError(f"duplicate op id '{oid}'", f"{p}.id")
        ids.add(oid)
        kinds.add(kind)
        out = {"id": oid, "op": kind, "reason": _text(o["reason"], f"{p}.reason", LIMITS["reason"]),
               "evidence": _evidence(o["evidence"], f"{p}.evidence", tracks, media_ok),
               "enabled": _bool(o["enabled"], f"{p}.enabled")}
        if kind == "remove_range":
            s = _int(o["start_us"], f"{p}.start_us", 0, base_duration_us)
            e = _int(o["end_us"], f"{p}.end_us", 0, base_duration_us)
            if e - s < fr:
                raise PlanError("a removed range must be at least one frame long", p)
            out.update(start_us=s, end_us=e)
        elif kind == "keep_only_ranges":
            rs = o["ranges"]
            if not isinstance(rs, list) or not 1 <= len(rs) <= LIMITS["ranges"]:
                raise PlanError(f"must be a list of 1–{LIMITS['ranges']} ranges", f"{p}.ranges")
            clean, last = [], -1
            for j, r in enumerate(rs):
                if not isinstance(r, list) or len(r) != 2:
                    raise PlanError("must be [start_us, end_us]", f"{p}.ranges[{j}]")
                a = _int(r[0], f"{p}.ranges[{j}][0]", 0, base_duration_us)
                b = _int(r[1], f"{p}.ranges[{j}][1]", 0, base_duration_us)
                if b - a < fr:
                    raise PlanError("a kept range must be at least one frame long", f"{p}.ranges[{j}]")
                if a < last:
                    raise PlanError("ranges must be sorted and must not overlap", f"{p}.ranges[{j}]")
                last = b
                clean.append([a, b])
            out["ranges"] = clean
            out["score"] = _num(o.get("score", 0.0), f"{p}.score", 0, 1)
            notes = o.get("notes", [])
            if not isinstance(notes, list) or len(notes) > LIMITS["notes"]:
                raise PlanError(f"must be a list of at most {LIMITS['notes']} notes", f"{p}.notes")
            out["notes"] = [_text(n, f"{p}.notes[{j}]", LIMITS["note"]) for j, n in enumerate(notes)]
            fr_in = o.get("framing", [])
            if not isinstance(fr_in, list) or len(fr_in) > len(items):
                raise PlanError("must be a list", f"{p}.framing")
            framing = []
            for j, f in enumerate(fr_in):
                q = f"{p}.framing[{j}]"
                f = _obj(f, q, ("item", "x", "basis"), ("item", "x", "basis"))
                if f["item"] not in items or items[f["item"]][0]["kind"] != "video":
                    raise PlanError("must be a video clip of the base revision", f"{q}.item")
                if f["basis"] not in ("face", "centred_no_face", "centred_no_model", "centred_still"):
                    raise PlanError("unknown framing basis", f"{q}.basis")
                framing.append({"item": f["item"], "x": round(_num(f["x"], f"{q}.x", -2, 2), 4),
                                "basis": f["basis"]})
            out["framing"] = framing
        elif kind in ("split_at", "add_marker"):
            out["at_us"] = _int(o["at_us"], f"{p}.at_us", 0, base_duration_us)
            if kind == "add_marker":
                out["label"] = _text(o["label"], f"{p}.label", LIMITS["label"])
        else:
            iid = o["item"]
            if not isinstance(iid, str) or iid not in items:
                raise PlanError("must be a clip of the base revision", f"{p}.item")
            tr, _it = items[iid]
            out["item"] = iid
            if kind == "set_gain":
                if tr["kind"] != "audio":
                    raise PlanError("gain applies to audio clips", f"{p}.item")
                out["gain_db"] = _num(o["gain_db"], f"{p}.gain_db", -60, 24)
            else:
                types = ("crossfade",) if tr["kind"] == "audio" else TRANSITIONS
                if o["type"] not in types:
                    raise PlanError(f"must be one of {', '.join(types)}", f"{p}.type")
                out["type"] = o["type"]
                out["duration_us"] = _int(o["duration_us"], f"{p}.duration_us", 1, 10 * 1_000_000)
        ops.append(out)

    if "keep_only_ranges" in kinds and kinds != {"keep_only_ranges"}:
        raise PlanError("keep_only_ranges cannot be combined with other operations", "ops")
    if kinds - {"keep_only_ranges", "add_marker"}:          # these ops cut, split or shift tracks
        if not any(tracks[t]["kind"] in ("video", "audio") for t in rt):
            raise PlanError("must include at least one video or audio track", "ripple_tracks")
        _check_links(base_doc, set(rt))
    rem = sorted((o["start_us"], o["end_us"], o["id"]) for o in ops if o["op"] == "remove_range")
    for (a, b, i1), (c, d, i2) in zip(rem, rem[1:]):
        if c < b:
            raise PlanError(f"removed ranges '{i1}' and '{i2}' overlap", "ops")
    out = {"version": PLAN_VERSION, "goal": plan["goal"], "sequence_id": plan["sequence_id"],
           "base_revision": rev, "params": params, "ripple_tracks": list(rt), "ops": ops}
    if len(json.dumps(out)) > LIMITS["plan_bytes"]:
        raise PlanError("the plan is larger than 1 MB")
    return out


def _check_links(doc, listed: set) -> None:
    groups: Dict[str, set] = {}
    for tr in doc["tracks"]:
        for it in tr.get("items", []):
            if it.get("link"):
                groups.setdefault(it["link"], set()).add(tr["id"])
    for link, trs in groups.items():
        if trs & listed and trs - listed:
            raise PlanError("a linked clip is on a track that is not cut: picture and sound would go out of "
                            "sync. Include both tracks or unlink the clips.", "ripple_tracks", code="link_split")


def check_enabled(plan: dict, enabled) -> List[str]:
    """The enabled op ids: non-empty, known, no duplicates (422 otherwise)."""
    if not isinstance(enabled, list) or not enabled:
        raise PlanError("choose at least one operation to apply", "enabled", code="nothing_enabled")
    known = {o["id"] for o in plan["ops"]}
    seen = set()
    for i, e in enumerate(enabled):
        if not isinstance(e, str) or e not in known:
            raise PlanError("unknown operation id", f"enabled[{i}]")
        if e in seen:
            raise PlanError("duplicate operation id", f"enabled[{i}]")
        seen.add(e)
    return list(enabled)


# ── applying ───────────────────────────────────────────────────────────────

def _rhu(x: float) -> int:
    return int(math.floor(x + 0.5))


def _piece(it, x: int, y: int, still: bool):
    """The part of item `it` over base times [x, y): (in_us, out_us), with the
    piece's timeline length never longer than y − x (so pieces never overlap)."""
    cs, ce = it["start_us"], item_end(it)
    if still:
        return 0, y - x
    sp = it["speed"]
    i0 = it["in_us"] if x == cs else it["in_us"] + _rhu((x - cs) * sp)
    o0 = it["out_us"] if y == ce else it["in_us"] + _rhu((y - cs) * sp)
    while o0 > i0 and item_length_us(i0, o0, sp) > y - x:
        o0 -= 1
    return i0, o0


def _fits_on_grid(it, num, den) -> bool:
    s, e = loops.item_span(it, num, den)
    return e - s >= 1


def _drop_bad_transitions(items, num, den, report, why_too_short="the clip is now too short for the transition"):
    """The validator's transition rules (timeline._check_track_items), applied
    on the result: a transition that no longer fits is dropped and reported."""
    changed = True
    while changed:
        changed = False
        spans = [loops.item_span(it, num, den) for it in items]
        for i, it in enumerate(items):
            tr = it.get("transition_in")
            if not tr:
                continue
            s, e = spans[i]
            reason = None
            if i == 0 or spans[i - 1][1] != s:
                reason = "the clip before it no longer ends where this one starts"
            else:
                d = max(1, frame_of(tr["duration_us"], num, den))
                left, right = split_transition(d)
                ps, pe = spans[i - 1]
                if left > pe - ps or right > e - s:
                    reason = why_too_short
                else:
                    nxt = items[i + 1].get("transition_in") if i + 1 < len(items) else None
                    if nxt and right + split_transition(max(1, frame_of(nxt["duration_us"], num, den)))[0] > e - s:
                        reason = why_too_short
            if reason:
                it["transition_in"] = None
                report["transitions_dropped"].append({"item": it["id"], "reason": reason})
                changed = True
                break


def _new_report():
    return {"removed": [], "removed_us": 0, "markers_moved": [], "markers_dropped": [], "splits_dropped": [],
            "cues_deleted": [], "cues_trimmed": [], "transitions_dropped": [], "pieces_dropped": [],
            "ops_dropped": [], "fades_clamped": []}


def _cut_tracks(doc, R: List[Range], listed: set, splits: List[int], media_types: Dict[str, str],
                report: dict, mode: str = "remove"):
    """Cut every listed track against R (and split at `splits`), in base
    coordinates, and map what survives through m. Returns (doc, m, origin)
    where origin maps each new item id to its base item id(s)."""
    m = Mapping(R)
    settings = doc["settings"]
    ids = _Ids(doc)
    bounds = sorted(set(splits))
    origin: Dict[str, str] = {}
    link_map: Dict[Tuple[str, int], str] = {}
    out_tracks = []
    for tr in doc["tracks"]:
        tr = copy.deepcopy(tr)
        if tr["id"] not in listed:
            for it in tr.get("items", []):
                origin[it["id"]] = it["id"]
            out_tracks.append(tr)
            continue
        if tr["kind"] == "caption":
            tr["cues"] = _map_cues(tr["cues"], m, report, mode)
            out_tracks.append(tr)
            continue
        num, den = _grid(tr, settings)
        new_items = []
        for it in tr["items"]:
            cs, ce = it["start_us"], item_end(it)
            kept = subtract([(cs, ce)], R)
            # split points inside the clip divide its kept parts further
            parts = []
            for x, y in kept:
                cuts = [b for b in bounds if x < b < y]
                edges = [x] + cuts + [y]
                parts.extend(zip(edges, edges[1:]))
            still = media_types.get(it["media_id"]) == "image"
            first = True
            for x, y in parts:
                if loops.is_looped(it):
                    # A looped item: each kept piece is a loop_piece of its range (sample-exact),
                    # shifted by m, so the music after a cut continues where it would have been.
                    # The piece's mapped edges are n(m(x)) and n(m(y)): every neighbour uses the same
                    # mapped points, so pieces never overlap or leave a one-sample gap on any frame grid.
                    rate = settings["sample_rate"]
                    lp = loops.params(it, rate)
                    a = max(lp["S"], loops.n_of(x, rate))
                    s_new = loops.n_of(m(x), rate)
                    b = min(lp["S"] + lp["L"], a + loops.n_of(m(y), rate) - s_new)
                    if b <= a:
                        report["pieces_dropped"].append({"item": it["id"], "reason": "less than a frame left"})
                        continue
                    p = loops.loop_piece(it, a, b, rate)
                    p["start_us"] = loops.t_of(s_new, rate)
                else:
                    i0, o0 = _piece(it, x, y, still)
                    if o0 <= i0:
                        report["pieces_dropped"].append({"item": it["id"], "reason": "less than a frame left"})
                        continue
                    p = copy.deepcopy(it)
                    p["in_us"], p["out_us"] = i0, o0
                    p["start_us"] = m(x)
                if not _fits_on_grid(p, num, den):
                    report["pieces_dropped"].append({"item": it["id"], "reason": "less than a frame left"})
                    continue
                if first:
                    p["id"] = it["id"]               # the transition (if any) is judged below
                else:
                    p["id"] = ids.new(it["id"][0])
                    p["transition_in"] = None
                first = False
                if p.get("link"):
                    seg = (m.segment(x), bisect.bisect_right(bounds, x))
                    key = (it["link"], seg)
                    if key not in link_map:
                        link_map[key] = ids.new("l")
                    p["link"] = link_map[key]
                if tr["kind"] == "audio":
                    if x != cs:
                        p["fade_in_us"] = 0
                    if y != ce:
                        p["fade_out_us"] = 0
                    length = loops.extent_us(p)
                    if p["fade_in_us"] + p["fade_out_us"] > length:
                        p["fade_out_us"] = max(0, length - p["fade_in_us"])
                        p["fade_in_us"] = min(p["fade_in_us"], length)
                        report["fades_clamped"].append(p["id"])
                origin[p["id"]] = it["id"]
                new_items.append(p)
        # transitions: the boundary must survive and no cut may pass through the span
        base_items = {it["id"]: it for it in tr["items"]}
        for p in new_items:
            tri = p.get("transition_in")
            if not tri:
                continue
            b = base_items[origin[p["id"]]]["start_us"]
            prev = [q for q in tr["items"] if item_end(q) == b and q["id"] != origin[p["id"]]]
            d = max(1, frame_of(tri["duration_us"], num, den))
            left, right = split_transition(d)
            fb = frame_of(b, num, den)
            span = (time_of(fb - left, num, den), time_of(fb + right, num, den))
            prev_alive = bool(prev) and any(
                origin.get(q["id"]) == prev[0]["id"]
                and loops.item_span(q, num, den)[1] == loops.item_span(p, num, den)[0]
                for q in new_items)
            reason = None
            if not prev or not subtract([(prev[0]["start_us"], item_end(prev[0]))], R):
                reason = "the clip before it was removed"
            elif m.inside(b) or intersect([span], R):
                reason = ("a removed range cuts through the transition" if mode == "remove"
                          else "the clip range starts or ends inside the transition")
            elif m.touches(b):
                reason = ("a removed range starts or ends at the transition" if mode == "remove"
                          else "the clip range starts or ends at the transition")
            elif not prev_alive:
                reason = "the clip before it was removed"
            if reason:
                p["transition_in"] = None
                report["transitions_dropped"].append({"item": p["id"], "reason": reason})
        new_items.sort(key=lambda q: (q["start_us"], q["id"]))
        _drop_bad_transitions(new_items, num, den, report)
        # links that ended up with a single member are cleared
        tr["items"] = new_items
        out_tracks.append(tr)
    counts: Dict[str, int] = {}
    for tr in out_tracks:
        for it in tr.get("items", []):
            if it.get("link"):
                counts[it["link"]] = counts.get(it["link"], 0) + 1
    for tr in out_tracks:
        for it in tr.get("items", []):
            if it.get("link") and counts[it["link"]] < 2:
                it["link"] = None
    res = copy.deepcopy(doc)
    res["tracks"] = out_tracks
    return res, m, origin


def _map_cues(cues, m: Mapping, report, mode):
    out = []
    for c in cues:
        kept = subtract([(c["start_us"], c["end_us"])], m.R)
        if not kept:
            report["cues_deleted"].append({"cue": c["id"], "reason": "inside a removed range"})
            continue
        s, e = m(kept[0][0]), m(kept[-1][1] - 1) + 1
        if e - s < TL_LIMITS["cue_min_us"]:
            report["cues_deleted"].append({"cue": c["id"], "reason": "shorter than 0.2 s after the cut"})
            continue
        if (s, e) != (m(c["start_us"]), m(c["start_us"]) + (c["end_us"] - c["start_us"])):
            report["cues_trimmed"].append({"cue": c["id"], "from": [c["start_us"], c["end_us"]], "to": [s, e]})
        out.append({**c, "start_us": s, "end_us": e})
    return out


def _content_end(doc, track_ids) -> int:
    end = 0
    for tr in doc["tracks"]:
        if tr["id"] not in track_ids:
            continue
        for it in tr.get("items", []):
            end = max(end, item_end(it))
        for c in tr.get("cues", []):
            end = max(end, c["end_us"])
    return end


def sequence_end(doc) -> int:
    return _content_end(doc, {t["id"] for t in doc["tracks"]})


def apply_plan(base_doc: dict, plan: dict, enabled_ids: List[str], media_types: Dict[str, str]):
    """→ (timeline, report). The same function serves preview and apply.
    Ops refer to the base revision; R and m are computed once (§2.4)."""
    if plan["goal"] == "short_form":
        raise PlanError("short-form suggestions become new sequences; they are not applied to this one",
                        code="not_applicable")
    enabled = set(enabled_ids)
    ops = [o for o in plan["ops"] if o["id"] in enabled]
    settings = base_doc["settings"]
    fr = frame_us(settings)
    report = _new_report()
    R = merge((snap(o["start_us"], settings), snap(o["end_us"], settings)) for o in ops if o["op"] == "remove_range")
    R = [(a, b) for a, b in R if b - a >= fr]
    listed = set(plan["ripple_tracks"])
    m0 = Mapping(R)
    splits = []
    for o in ops:
        if o["op"] == "split_at":
            p = snap(o["at_us"], settings)
            if m0.touches(p):
                report["splits_dropped"].append({"op": o["id"], "at_us": o["at_us"],
                                                 "reason": "inside or on the edge of a removed range"})
            else:
                splits.append(p)
    doc, m, origin = _cut_tracks(base_doc, R, listed, splits, media_types, report)
    report["removed"] = [[a, b] for a, b in R]
    report["removed_us"] = m.total
    # markers: existing ones and added ones, all through m
    markers = []
    for mk in base_doc.get("markers", []):
        r = m.inside(mk["at_us"])
        if r:
            report["markers_moved"].append({"marker": mk["id"], "reason": "inside a removed range; moved to the cut"})
        markers.append({**mk, "at_us": m(mk["at_us"])})
    ids = _Ids(doc)
    for o in ops:
        if o["op"] == "add_marker":
            markers.append({"id": ids.new("m"), "at_us": m(o["at_us"]), "label": o["label"]})
    markers.sort(key=lambda k: (k["at_us"], k["id"]))
    doc["markers"] = markers[:TL_LIMITS["markers"]]
    if len(markers) > TL_LIMITS["markers"]:
        report["markers_dropped"].append({"count": len(markers) - TL_LIMITS["markers"],
                                          "reason": "the timeline holds at most 500 markers"})
    # gain and transitions on the surviving pieces of a base item
    pieces: Dict[str, list] = {}
    for tr in doc["tracks"]:
        for it in tr.get("items", []):
            pieces.setdefault(origin.get(it["id"], it["id"]), []).append((tr, it))
    for o in ops:
        if o["op"] == "set_gain":
            got = pieces.get(o["item"], [])
            if not got:
                report["ops_dropped"].append({"op": o["id"], "reason": "its clip was removed"})
            for _tr, it in got:
                it["gain_db"] = o["gain_db"]
        elif o["op"] == "add_transition":
            got = sorted(pieces.get(o["item"], []), key=lambda ti: ti[1]["start_us"])
            if not got:
                report["ops_dropped"].append({"op": o["id"], "reason": "its clip was removed"})
                continue
            tr, it = got[0]
            it["transition_in"] = {"type": o["type"], "duration_us": o["duration_us"]}
            num, den = _grid(tr, settings)
            tr["items"].sort(key=lambda q: (q["start_us"], q["id"]))
            _drop_bad_transitions(tr["items"], num, den, report,
                                  why_too_short="the clips around it are too short for this transition")
            if it.get("transition_in") is None:
                report["ops_dropped"].append({"op": o["id"], "reason": "the transition does not fit there"})
    # duration facts (§2.3): rippled end, sequence end, audio-only tail
    listed_ids = listed
    picture_ids = {t["id"] for t in base_doc["tracks"] if t["kind"] == "video"}
    report["rippled_end_before"] = _content_end(base_doc, listed_ids)
    report["rippled_end_after"] = _content_end(doc, listed_ids)
    report["sequence_end_before"] = sequence_end(base_doc)
    report["sequence_end_after"] = sequence_end(doc)
    shown_end = _content_end(doc, listed_ids | picture_ids)
    report["audio_only_tail_us"] = max(0, report["sequence_end_after"] - shown_end)
    return doc, report


def apply_keep_only(base_doc: dict, op: dict, media_types: Dict[str, str],
                    media_dims: Optional[Dict[str, Tuple[int, int]]] = None, aspect: str = "keep"):
    """A short-form suggestion as a NEW sequence document (§2.5): every track
    takes part; the kept ranges are concatenated from 0."""
    settings = base_doc["settings"]
    fr = frame_us(settings)
    K = merge((snap(a, settings), snap(b, settings)) for a, b in op["ranges"])
    K = [(a, b) for a, b in K if b - a >= fr]
    end = max(sequence_end(base_doc), K[-1][1] if K else 0)
    R = subtract([(0, end + 1)], K)
    report = _new_report()
    listed = {t["id"] for t in base_doc["tracks"]}
    doc, m, origin = _cut_tracks(base_doc, R, listed, [], media_types, report, mode="keep")
    markers = []
    for mk in base_doc.get("markers", []):
        if m.inside(mk["at_us"]):
            report["markers_dropped"].append({"marker": mk["id"], "reason": "outside the clip"})
            continue
        markers.append({**mk, "at_us": m(mk["at_us"])})
    doc["markers"] = sorted(markers, key=lambda k: (k["at_us"], k["id"]))
    report["kept"] = [[a, b] for a, b in K]
    report["duration_us"] = sum(b - a for a, b in K)
    report["empty_tracks"] = [t["name"] for t in doc["tracks"]
                              if not t.get("items") and not t.get("cues") and t["kind"] != "caption"]
    if aspect == "9:16":
        doc["settings"] = {**doc["settings"], "width": 1080, "height": 1920}
        frame = {f["item"]: f for f in op.get("framing", [])}
        for tr in doc["tracks"]:
            if tr["kind"] != "video":
                continue
            for it in tr["items"]:
                f = frame.get(origin.get(it["id"], it["id"]))
                it["fit"] = "cover"
                it["transform"] = {**it.get("transform", {"scale": 1.0, "y": 0.0, "rotate": 0}),
                                   "x": f["x"] if f else 0.0}
    return doc, report


def portrait_offset(cx: float, src_w: int, src_h: int, out_w: int = 1080, out_h: int = 1920) -> float:
    """transform.x (fraction of the output width, positive = right) that puts
    a face centred at cx (0–1 of the source width) in the middle of a cover-fit
    portrait frame, clamped so the frame stays covered."""
    if src_w <= 0 or src_h <= 0:
        return 0.0
    s = max(out_w / src_w, out_h / src_h)
    shown_w = src_w * s
    excess = max(0.0, (shown_w - out_w) / out_w)            # in output widths
    x = -(cx - 0.5) * shown_w / out_w
    return round(max(-excess / 2, min(excess / 2, x)), 4)
