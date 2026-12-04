"""
Analysis-based ducking (PHASE3_M6_PLAN.md §6.3; C6). Pure.

The music (any audio track with a `duck` setting) is lowered where the M4
analysis found speech — or, when any relevant clip lacks Silero speech
detection, energy-based sound — in the dialogue that can actually be heard
under it. It is never a live sidechain compressor: the envelope comes from the
saved timeline and the stored analyses only.

duck_envelope(doc, analyses) → {status, kind, missing, not_heard, tracks}
  analyses: {media_id: the current-version analysis "planning" dict, or None}

The TypeScript twin is frontend/src/features/video/duck.ts. Both work in
integer samples on the sequence's audio grid and round the same way (half up),
so they give identical breakpoints, steps, status and `missing` lists on the
shared fixtures (tests/fixtures/duck/*.json).
"""
from __future__ import annotations

import bisect
import math
from typing import Dict, List, Optional, Tuple

from . import loops

SILENT_DB = -60.0            # a clip at or below this is not heard
MERGE_GAP_US = 300_000       # gaps shorter than this are merged (no pumping between words)
STEP_US = 10_000             # steps every 10 ms on the ramps
R_SCALE = 100_000            # fade threshold ratio in 1e-5 units (integer maths below)
SILERO_PREFIX = "Silero"

Range = Tuple[int, int]


def _rhu(x: float) -> int:
    return int(math.floor(x + 0.5))


def r2(x: float) -> float:
    """dB rounded to 0.01 (half up); -0 becomes 0."""
    return math.floor(x * 100 + 0.5) / 100 + 0.0


def _merge(ranges: List[Range], gap: int = 0) -> List[Range]:
    out: List[List[int]] = []
    for s, e in sorted(ranges):
        if e <= s:
            continue
        if out and s - out[-1][1] < gap or out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(s, e) for s, e in out]


def _intersect(a: List[Range], b: List[Range]) -> List[Range]:
    out, i, j = [], 0, 0
    while i < len(a) and j < len(b):
        s, e = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if s < e:
            out.append((s, e))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return out


# ── audibility (step 2) ────────────────────────────────────────────────────

def _heard(track, item, solo: bool) -> bool:
    return not item["muted"] and not track["muted"] and (not solo or track["solo"])


def audible_span(track, item, rate: int, solo: bool) -> Optional[Range]:
    """The clip's audible part on the timeline, in samples, or None.
    Audible where clip + track + fade gain (dB) > −60, with the same linear
    fades as the players (gainAt)."""
    if not _heard(track, item, solo):
        return None
    g = item["gain_db"] + track["gain_db"]
    if g <= SILENT_DB:
        return None
    r = _rhu(10 ** ((SILENT_DB - g) / 20) * R_SCALE)      # fade gain must exceed this ratio
    a_us = item["start_us"] + (r * item["fade_in_us"]) // R_SCALE
    b_us = loops.item_end_us(item) - (r * item["fade_out_us"]) // R_SCALE
    a, b = loops.n_of(a_us, rate), loops.n_of(b_us, rate)
    return (a, b) if a < b else None


# ── source ranges → timeline samples (step 4) ──────────────────────────────

def _ms_us(sec: float) -> int:
    return int(math.floor(sec * 1000 + 0.5)) * 1000


def map_ranges(item, src_ranges_s, rate: int) -> List[Range]:
    """Source ranges (s) clipped to [in, out) and mapped to timeline samples
    (through every pass of a looped clip)."""
    out: List[Range] = []
    i0, o0 = item["in_us"], item["out_us"]
    clipped = []
    for rs, re in src_ranges_s:
        s, e = max(_ms_us(rs), i0), min(_ms_us(re), o0)
        if s < e:
            clipped.append((s, e))
    if not clipped:
        return out
    if loops.is_looped(item):
        src_n = [(loops.n_of(s, rate), loops.n_of(e, rate)) for s, e in clipped]
        for seg in loops.segments(item, item["start_us"], loops.item_end_us(item), rate):
            ts, te, src = seg["start_n"], seg["end_n"], seg["src_n"]
            for s, e in src_n:
                lo, hi = max(s, src), min(e, src + (te - ts))
                if lo < hi:
                    out.append((ts + lo - src, ts + hi - src))
        return _merge(out)
    sp, st = item["speed"], item["start_us"]
    for s, e in clipped:
        a = loops.n_of(st + _rhu((s - i0) / sp), rate)
        b = loops.n_of(st + _rhu((e - i0) / sp), rate)
        if a < b:
            out.append((a, b))
    return _merge(out)


def _ranges_of(planning, kind: str):
    snd = (planning or {}).get("sound") or {}
    return snd.get("active" if kind == "speech" else "energy_active", [])


def _has_silero(planning) -> bool:
    snd = (planning or {}).get("sound") or {}
    return str(snd.get("active_engine", "")).startswith(SILERO_PREFIX)


def _usable(planning) -> bool:
    snd = (planning or {}).get("sound")
    return isinstance(snd, dict) and "active" in snd and "energy_active" in snd


# ── the envelope ───────────────────────────────────────────────────────────

def _gain(k: int, R: List[Range], starts: List[int], A: float, a: int, r: int) -> float:
    """min over ranges of each range's gain at sample k (0 dB outside every ramp)."""
    g = 0.0
    i = bisect.bisect_right(starts, k + a) - 1
    while i >= 0:
        s, e = R[i]
        if e + r < k:
            break
        if s <= k <= e:
            v = -A
        elif s - a <= k < s:
            v = -A * (k - s + a) / a
        elif e < k <= e + r:
            v = -A * (e + r - k) / r
        else:
            v = 0.0
        if v < g:
            g = v
        i -= 1
    return g


def breakpoints(R: List[Range], A: float, a: int, r: int) -> List[Tuple[int, float]]:
    """Corners of the envelope (samples, dB): every ramp end plus the crossings
    where a release meets the next attack (the lower gain wins)."""
    if not R or A == 0:
        return []
    cand = set()
    for s, e in R:
        cand.update((max(0, s - a), s, e, e + r))
    for i, (s1, e1) in enumerate(R):
        for s2, e2 in R[i + 1:]:
            if s2 - a >= e1 + r:
                break
            num, den = a * (e1 + r) + r * (s2 - a), a + r
            x = (2 * num + den) // (2 * den)                # round half up, exact integers
            if max(e1, s2 - a) <= x <= min(e1 + r, s2):
                cand.add(x)
    starts = [s for s, _ in R]
    pts = [(k, r2(_gain(k, R, starts, A, a, r))) for k in sorted(cand)]
    out: List[Tuple[int, float]] = []
    for i, p in enumerate(pts):                        # drop the inner points of flat runs
        if 0 < i < len(pts) - 1 and pts[i - 1][1] == p[1] == pts[i + 1][1]:
            continue
        out.append(p)
    return out


def steps(bps: List[Tuple[int, float]], rate: int) -> List[Tuple[int, float]]:
    """The envelope as held values: every 10 ms on the ramps (on the sample
    grid) and the held value between them, dB rounded to 0.01."""
    out: List[Tuple[int, float]] = []

    def put(k, v):
        if not out or out[-1][1] != v:
            out.append((k, v))
    for (k0, v0), (k1, v1) in zip(bps, bps[1:]):
        if v0 == v1:
            put(k0, v0)
            continue
        t0, j = loops.t_of(k0, rate), 0
        while True:
            kk = loops.n_of(t0 + j * STEP_US, rate)
            if kk >= k1:
                break
            put(kk, r2(v0 + (v1 - v0) * (kk - k0) / (k1 - k0)))
            j += 1
    if bps:
        put(*bps[-1])
    return out


def duck_envelope(doc: dict, analyses: Dict[str, Optional[dict]]) -> dict:
    rate = doc["settings"]["sample_rate"]
    audio = [t for t in doc["tracks"] if t["kind"] == "audio"]
    solo = any(t["solo"] for t in audio)
    ducked = [t for t in audio if t.get("duck")]
    relevant_by_track: Dict[str, list] = {}
    missing, unheard = set(), set()
    for T in ducked:
        target = _merge([(loops.n_of(it["start_us"], rate), loops.n_of(loops.item_end_us(it), rate))
                         for it in T["items"]])
        rel = []
        for tr in audio:
            if tr["id"] == T["id"] or tr["role"] != T["duck"]["under"]:
                continue
            for it in tr["items"]:
                span = audible_span(tr, it, rate, solo)
                ok = span is not None and bool(_intersect([span], target))
                if ok:
                    rel.append((tr, it, span))
                    if not _usable(analyses.get(it["media_id"])):
                        missing.add(it["media_id"])
                elif not _usable(analyses.get(it["media_id"])):
                    unheard.add(it["media_id"])
        relevant_by_track[T["id"]] = rel
    unheard -= missing
    if missing:
        return {"status": "needs_analysis", "kind": None, "missing": sorted(missing),
                "not_heard": sorted(unheard), "tracks": {}}
    all_rel = [x for rel in relevant_by_track.values() for x in rel]
    kind = None
    if all_rel:
        kind = "speech" if all(_has_silero(analyses[it["media_id"]]) for _t, it, _s in all_rel) else "sound"
    gap = loops.n_of(MERGE_GAP_US, rate)
    tracks = {}
    for T in ducked:
        d = T["duck"]
        found: List[Range] = []
        for _tr, it, span in relevant_by_track[T["id"]]:
            found.extend(_intersect(map_ranges(it, _ranges_of(analyses[it["media_id"]], kind), rate), [span]))
        R = _merge(found, gap)
        a = max(1, loops.n_of(d["attack_ms"] * 1000, rate))
        r = max(1, loops.n_of(d["release_ms"] * 1000, rate))
        bps = breakpoints(R, float(d["amount_db"]), a, r)
        tracks[T["id"]] = {"ranges": [[loops.t_of(s, rate), loops.t_of(e, rate)] for s, e in R],
                           "breakpoints": [[loops.t_of(k, rate), v] for k, v in bps],
                           "steps": [[loops.t_of(k, rate), v] for k, v in steps(bps, rate)]}
    return {"status": "ready", "kind": kind, "missing": [], "not_heard": sorted(unheard), "tracks": tracks}


def value_at(steps_us: List[List[float]], t_us: int) -> float:
    """The held step value at time t (0 dB before the first step)."""
    i = bisect.bisect_right([s[0] for s in steps_us], t_us) - 1
    return steps_us[i][1] if i >= 0 else 0.0
