"""
Exact frame arithmetic for the Video Studio (PHASE3_PLAN.md §4.2.1).

Times are integer microseconds; rates are fractions N/D. Everything here is
integer maths, so Python and the TypeScript editor agree bit for bit (both
are checked against tests/fixtures/timeline/*.json).

  F(t) = (2·t·N + D·10⁶) // (2·D·10⁶)      frame containing time t (halves round up)
  T(f) = ceil(f·D·10⁶ / N)                 start time of frame f
  F(T(f)) == f for every rate below 500 000 fps.
"""
from __future__ import annotations

US = 1_000_000


def frame_of(t_us: int, num: int, den: int) -> int:
    """F(t): the frame index for time t (µs), rounding halves up."""
    return (2 * t_us * num + den * US) // (2 * den * US)


def time_of(frame: int, num: int, den: int) -> int:
    """T(f): the first whole microsecond of frame f (ceil, so F(T(f)) == f)."""
    return -((-frame * den * US) // num)


def frames_for_duration(duration_us: int, num: int, den: int) -> int:
    """A length in µs rounded to whole frames (halves up)."""
    return frame_of(duration_us, num, den)


def item_length_us(in_us: int, out_us: int, speed: float) -> int:
    """Timeline length of a clip: round((out − in) / speed)."""
    return int(round((out_us - in_us) / speed))


def item_frames(start_us: int, in_us: int, out_us: int, speed: float, num: int, den: int):
    """(S, E): first frame and end frame (exclusive) of an item on the timeline.
    The two boundaries are rounded, not the length, so touching items share a
    boundary and rounding never accumulates."""
    s = frame_of(start_us, num, den)
    e = frame_of(start_us + item_length_us(in_us, out_us, speed), num, den)
    return s, e


def split_transition(d_frames: int):
    """(L, R): frames of a transition before and after the cut."""
    left = d_frames // 2
    return left, d_frames - left
