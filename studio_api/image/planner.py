"""
Rule-based recommendation engine: analysis findings → EditPlan.

Deterministic and explainable: every step records the measured value that
triggered it, and the strength is derived from that measurement. It is not a
language model. It only ever proposes registered, available operations; the
result is passed through plan.validate_plan() like any other plan.
"""
from __future__ import annotations

import math

from . import analysis as A
from .operations import CANONICAL_ORDER, OPS, available
from .plan import PLAN_VERSION


def _r(x: float, step: float = 0.05) -> float:
    return round(round(x / step) * step, 4)


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _ev_to_reach(L_from: float, L_to: float) -> float:
    yf, yt = A.l_to_y(L_from), A.l_to_y(L_to)
    if yf <= 0:
        return 2.0
    return math.log2(yt / yf)


def build_plan(result: dict) -> dict:
    """result = analysis.analyze_path(...) output."""
    f = {x["id"]: x for x in result["findings"]}
    m = result["metrics"]
    Lm = m["lightness"]
    steps, notes = [], []

    def add(op, params, reason, finding=None, enabled=True):
        ok, why = available(op)
        if not ok:
            notes.append(f"{OPS[op].label} would help, but it is not available: {why}")
            return
        step = {"op": op, "params": params, "enabled": enabled, "reason": reason}
        if finding:
            step["finding"] = finding
        steps.append(step)

    mono = "monochrome" in f
    noisy = f.get("noisy")
    under, over = f.get("underexposed"), f.get("overexposed")

    # Noise first, so later steps don't amplify it.
    if noisy:
        sigma = noisy["metric"]["sigma"]
        add("denoise", {"strength": _r(_clamp(1.5 * sigma, 3, 15), 0.5)},
            f"Noise measured at σ ≈ {sigma:.1f}; strength set from that level.", "noisy")

    cast = f.get("colour_cast")
    if cast and not mono:
        deg = cast["metric"]["cast_deg"]
        warm = cast["metric"]["hue"] in ("orange", "yellow")
        strength = 0.9 if cast["severity"] == "major" else 0.7
        if warm:
            strength *= 0.8
        add("white_balance", {"strength": _r(strength), "method": "gray_edge"},
            f"{cast['metric']['hue'].capitalize()} cast of {deg:.1f}° measured on edges"
            + ("; warm light may be intentional, so correction is partial." if warm else "."),
            "colour_cast")

    if under:
        ev_mid = _ev_to_reach(Lm["median"], 50.0)
        ev_hi = _ev_to_reach(Lm["p98"], 92.0)
        ev_clip = _ev_to_reach(Lm["p99_5"], 99.0)
        ev = min((ev_mid + ev_hi) / 2.0, max(ev_clip, 0.0))
        if under["severity"] == "minor":
            ev *= 0.85
        ev = _r(_clamp(ev, 0.0, 2.0))
        if ev >= 0.15:
            add("exposure", {"ev": ev},
                f"Median brightness L* {Lm['median']:.0f}, brightest tones L* {Lm['p98']:.0f}; "
                f"+{ev:.2f} EV brings them up without clipping the highlights.", "underexposed")
        if ev < (ev_mid + ev_hi) / 2.0 - 0.3:
            add("highlights_shadows", {"highlights": 0.0, "shadows": 0.35},
                "Bright lights limit how much exposure can be added, so the shadows are lifted instead.",
                "underexposed")
    elif over:
        ev = _r(_clamp(_ev_to_reach(Lm["median"], 55.0) * 0.8, -1.5, -0.15))
        add("exposure", {"ev": ev},
            f"Median brightness L* {Lm['median']:.0f} is high; {ev:.2f} EV brings it back toward mid-tones.",
            "overexposed")
        clip = over["metric"].get("clipped_pct", 0)
        if clip > A.OVER_CLIP_PCT:
            add("highlights_shadows", {"highlights": -0.5, "shadows": 0.0},
                "Tones the highlights down where detail still exists.", "overexposed")
            notes.append(f"{clip:.1f}% of the image is pure white; detail there cannot be recovered.")

    flat = f.get("low_contrast") or f.get("lifted_blacks")
    if flat and not over:
        add("auto_levels", {"clip_low": 0.5, "clip_high": 0.5},
            "Stretches the tones to use the full range from black to white.", flat["id"])
        if f.get("low_contrast"):
            amt = 0.15 if f["low_contrast"]["severity"] == "major" else 0.1
            add("contrast", {"amount": amt}, "Adds a gentle S-curve after levels for depth.", "low_contrast")

    muted = f.get("muted_colour")
    if muted and not mono:
        amt = 0.2 if flat else 0.3
        add("saturation", {"amount": amt},
            f"Colour is muted (chroma {muted['metric']['chroma_p90']:.0f}); vibrance enriches it while "
            "protecting skin and already-saturated colours.", "muted_colour")

    blurry = f.get("blurry")
    if blurry:
        major = blurry["severity"] == "major"
        if major and available("ai_deblur")[0]:
            add("ai_deblur", {}, "Strong blur: a neural network can restore more detail than sharpening.",
                "blurry")
        else:
            amount, radius = (1.5, 2.0) if major else (0.8, 1.0)   # chosen by visual check: no halos
            if noisy:
                amount *= 0.6
            q = (result.get("source") or {}).get("jpeg_quality")
            if q is not None and q < A.JPEG_LOW_Q:
                amount *= 0.75
            add("sharpen", {"amount": _r(amount), "radius": _r(radius, 0.1)},
                f"Edge energy {blurry['metric']['edge_energy']:.0f} is low; sharpening restores edge definition"
                + (" (reduced because of noise)." if noisy else "."), "blurry")
            if major:
                ok, why = available("ai_deblur")
                notes.append("The image is strongly blurred. Sharpening helps edges but cannot recreate detail."
                             + ("" if ok else f" AI deblur would do better but is unavailable: {why}"))

    res = f.get("resolution")
    if res and res["severity"] == "minor":
        add("upscale", {"scale": 2},
            f"Only {res['metric']['width']} × {res['metric']['height']} px. Lanczos upscaling makes it larger "
            "but does not add real detail — turn on if you need a bigger file.", "resolution", enabled=False)

    faces = result.get("faces") or 0
    if faces:
        add("auto_retouch", {},
            f"{faces} face{'s' if faces > 1 else ''} found. Optional skin smoothing.", "faces", enabled=False)

    steps.sort(key=lambda s: CANONICAL_ORDER.index(s["op"]))
    # Merge duplicate highlights/shadows steps (e.g. under + crushed) — keep the strongest.
    merged, seen = [], {}
    for s in steps:
        if s["op"] == "highlights_shadows" and "highlights_shadows" in seen:
            prev = seen["highlights_shadows"]
            prev["params"]["highlights"] = min(prev["params"]["highlights"], s["params"]["highlights"])
            prev["params"]["shadows"] = max(prev["params"]["shadows"], s["params"]["shadows"])
            continue
        seen[s["op"]] = s
        merged.append(s)

    if not any(s["enabled"] for s in merged):
        notes.insert(0, "No corrections are needed — the analysis found nothing to fix."
                     if not merged else "Only optional suggestions were found; turn on the ones you want.")
    return {"version": PLAN_VERSION, "steps": merged, "notes": notes}
