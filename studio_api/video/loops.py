"""
Looped audio items (PHASE3_M6_PLAN.md §5.3; C5). Pure, integer arithmetic.

An audio item may carry  "loop": {"length_us": …, "phase_us": …}.  All loop
maths is done in integer samples at the sequence rate R, on the existing audio
grid  n(t) = frame_of(t, R, 1)  (halves round up) and  t(n) = time_of(n, R, 1):

    B = n(out) − n(in)     the loop body: the source range [in, out)
    L = n(length_us)       the item's length on the timeline
    φ = n(phase_us)        where in the body playback begins
    S = n(start_us)        the item's start on the timeline

    output sample at timeline sample S + k (0 ≤ k < L) = source sample n(in) + ((φ + k) mod B)

Every edit reduces to loop_piece(item, a, b): the part covering timeline
samples [a, b). The TypeScript twin is frontend/src/features/video/loops.ts;
both are checked against tests/fixtures/loop/*.json.

A looped item's start, length and phase (and in/out) are normalised to the
sample grid, so its timeline extent is exactly [start_us, start_us + length_us)
and n(start_us + length_us) == S + L (2 µs of ceil error is < 0.1 sample at
48 kHz, so the round trip is exact).
"""
from __future__ import annotations

import copy
from typing import Dict, Iterable, List, Optional, Tuple

from .timebase import US, frame_of, item_length_us, time_of

BODY_MIN_S, BODY_MAX_S = 1, 600                     # 1 s ≤ B ≤ 10 min
BUDGET_BYTES = 512 * 1024 * 1024                    # aggregate aloop buffers per sequence
BYTES_PER_SAMPLE = 4                                # float
DEFAULT_CHANNELS = 2                                # when the file's channel count is unknown


def n_of(t_us: int, rate: int) -> int:
    return frame_of(int(t_us), rate, 1)


def t_of(n: int, rate: int) -> int:
    return time_of(int(n), rate, 1)


def is_looped(it) -> bool:
    return bool(it.get("loop"))


def extent_us(it) -> int:
    """Timeline length of any audio or video item (a looped item uses its loop length)."""
    if is_looped(it):
        return it["loop"]["length_us"]
    return item_length_us(it["in_us"], it["out_us"], it["speed"])


def item_end_us(it) -> int:
    return it["start_us"] + extent_us(it)


def item_span(it, num: int, den: int) -> Tuple[int, int]:
    """[S, E) of an item on a grid (sample grid for audio, frame grid for video)."""
    return frame_of(it["start_us"], num, den), frame_of(item_end_us(it), num, den)


def params(it, rate: int) -> Dict[str, int]:
    """S, B, L, φ, I (= n(in)) of a looped item, in samples."""
    lp = it["loop"]
    i0 = n_of(it["in_us"], rate)
    return {"S": n_of(it["start_us"], rate), "B": n_of(it["out_us"], rate) - i0,
            "L": n_of(lp["length_us"], rate), "phi": n_of(lp["phase_us"], rate), "I": i0}


def source_index(p: Dict[str, int], k: int) -> int:
    """Source sample heard at timeline sample S + k (the §5.3 formula)."""
    return p["I"] + ((p["phi"] + k) % p["B"])


def normalise(it, rate: int) -> None:
    """Snap a looped item's times to the sample grid (in place)."""
    if not is_looped(it):
        return
    for k in ("start_us", "in_us", "out_us"):
        it[k] = t_of(n_of(it[k], rate), rate)
    lp = it["loop"]
    it["loop"] = {"length_us": t_of(n_of(lp["length_us"], rate), rate),
                  "phase_us": t_of(n_of(lp["phase_us"], rate), rate)}


def _with(it, rate: int, start_n: int, length_n: int, phase_n: int):
    p = copy.deepcopy(it)
    p["start_us"] = t_of(start_n, rate)
    p["loop"] = {"length_us": t_of(length_n, rate), "phase_us": t_of(phase_n, rate)}
    return p


def loop_piece(it, a: int, b: int, rate: int):
    """The part of a looped item covering timeline samples [a, b), S ≤ a < b ≤ S + L:
    start = a, L' = b − a, φ' = (φ + (a − S)) mod B, in/out unchanged."""
    p = params(it, rate)
    if not (p["S"] <= a < b <= p["S"] + p["L"]):
        raise ValueError(f"loop_piece: [{a}, {b}) is not inside [{p['S']}, {p['S'] + p['L']})")
    return _with(it, rate, a, b - a, (p["phi"] + (a - p["S"])) % p["B"])


# ── edits (the TS commands do the same; tests/fixtures/loop) ──────────────

def move(it, start_n: int, rate: int):
    p = params(it, rate)
    return _with(it, rate, start_n, p["L"], p["phi"])


def trim_end(it, d: int, rate: int):
    p = params(it, rate)
    return _with(it, rate, p["S"], p["L"] + d, p["phi"])


def trim_start(it, d: int, rate: int):
    """start' = S + d, L' = L − d, φ' = (φ + d) mod B (non-negative mod for d < 0)."""
    p = params(it, rate)
    return _with(it, rate, p["S"] + d, p["L"] - d, (p["phi"] + d) % p["B"])


def split(it, at: int, rate: int):
    p = params(it, rate)
    left, right = loop_piece(it, p["S"], at, rate), loop_piece(it, at, p["S"] + p["L"], rate)
    left["fade_out_us"], right["fade_in_us"] = 0, 0
    right["transition_in"] = None
    return left, right


def lift_range(it, a: int, b: int, rate: int):
    """Delete timeline samples [a, b) inside the item and leave the gap."""
    p = params(it, rate)
    out = []
    if a > p["S"]:
        left = loop_piece(it, p["S"], a, rate)
        left["fade_out_us"] = 0
        out.append(left)
    if b < p["S"] + p["L"]:
        right = loop_piece(it, b, p["S"] + p["L"], rate)
        right["fade_in_us"], right["transition_in"] = 0, None
        out.append(right)
    return out


def ripple_range(it, a: int, b: int, rate: int):
    """As lift, then the right piece starts at a: the sound after the cut
    continues exactly where it would have been at b."""
    pieces = lift_range(it, a, b, rate)
    p = params(it, rate)
    if b < p["S"] + p["L"]:
        r = pieces[-1]
        r["start_us"] = t_of(a, rate)
    return pieces


def can_remove_loop(it, rate: int) -> bool:
    p = params(it, rate)
    return p["L"] <= p["B"] - p["phi"]


def remove_loop(it, rate: int):
    """Only when L ≤ B − φ: a plain item with in' = in + φ, out' = in' + L (identical audio)."""
    p = params(it, rate)
    if p["L"] > p["B"] - p["phi"]:
        raise ValueError("removing the loop would change the sound")
    q = copy.deepcopy(it)
    q.pop("loop", None)
    q["start_us"] = t_of(p["S"], rate)
    q["in_us"] = t_of(p["I"] + p["phi"], rate)
    q["out_us"] = t_of(p["I"] + p["phi"] + p["L"], rate)
    return q


def loop_to_fill(it, end_us: int, rate: int):
    """L = end − start (end: the picture's end, or the sequence end)."""
    p = params(it, rate) if is_looped(it) else None
    S = n_of(it["start_us"], rate)
    L = n_of(end_us, rate) - S
    if L < 1:
        raise ValueError("nothing to fill after this clip")
    if p is None:
        q = copy.deepcopy(it)
        q["loop"] = {"length_us": 0, "phase_us": 0}
        return _with(q, rate, S, L, 0)
    return _with(it, rate, S, L, p["phi"])


# ── drawing and scheduling ─────────────────────────────────────────────────

def segments(it, a_us: int, b_us: int, rate: int) -> List[Dict[str, int]]:
    """One entry per pass inside [a_us, b_us): timeline start/end and the source
    start, in samples and µs. Pass boundaries are where the body wraps."""
    p = params(it, rate)
    S, B, L, phi, I = p["S"], p["B"], p["L"], p["phi"], p["I"]
    a, b = max(S, n_of(a_us, rate)), min(S + L, n_of(b_us, rate))
    out: List[Dict[str, int]] = []
    if a >= b:
        return out
    k = a - S                                         # offset into the item
    while S + k < b:
        pos = (phi + k) % B                           # position in the body
        run = min(B - pos, b - (S + k))
        s0 = S + k
        out.append({"start_n": s0, "end_n": s0 + run, "src_n": I + pos, "pass_start": pos == 0 and k > 0,
                    "start_us": t_of(s0, rate), "end_us": t_of(s0 + run, rate), "src_us": t_of(I + pos, rate)})
        k += run
    return out


def boundaries(it, rate: int) -> List[int]:
    """Timeline samples where a new pass begins (inside the item)."""
    p = params(it, rate)
    out, k = [], p["B"] - p["phi"]
    while k < p["L"]:
        out.append(p["S"] + k)
        k += p["B"]
    return out


# ── validation helpers (timeline.py calls these) ───────────────────────────

def body_limits(rate: int) -> Tuple[int, int]:
    return BODY_MIN_S * rate, BODY_MAX_S * rate


def cost_bytes(it, channels: Optional[int], rate: int) -> int:
    p = params(it, rate)
    return p["B"] * (channels or DEFAULT_CHANNELS) * BYTES_PER_SAMPLE


def total_cost(items_with_channels: Iterable[Tuple[dict, Optional[int]]], rate: int) -> int:
    return sum(cost_bytes(it, ch, rate) for it, ch in items_with_channels if is_looped(it))


def budget_message(total: int) -> str:
    return (f"looped music uses too much memory ({total / (1024 * 1024):.1f} MiB of "
            f"{BUDGET_BYTES // (1024 * 1024)} MiB): shorten a loop body")


def plays_times(it, rate: int) -> float:
    """How many body lengths the item lasts ("Plays 4.6 times")."""
    p = params(it, rate)
    return p["L"] / p["B"]


__all__ = ["US", "n_of", "t_of", "is_looped", "extent_us", "item_end_us", "item_span", "params", "source_index",
           "normalise", "loop_piece", "move", "trim_end", "trim_start", "split", "lift_range", "ripple_range",
           "can_remove_loop", "remove_loop", "loop_to_fill", "segments", "boundaries", "body_limits", "cost_bytes",
           "total_cost", "budget_message", "plays_times", "BUDGET_BYTES"]
