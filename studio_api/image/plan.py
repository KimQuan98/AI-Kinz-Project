"""
The EditPlan format and its strict validator.

    {"version": 1,
     "steps": [{"op": "white_balance", "params": {"strength": 0.8},
                "enabled": true, "reason": "…"}]}

Every plan — from the planner, from the user, or in future from a language
model — passes through validate_plan() before anything runs. Only registered,
available operations with declared, in-range parameters survive. Strings are
never executed or used as paths; media references must be ids of images the
caller owns.
"""
from __future__ import annotations

import math
import re
from typing import Callable

from .operations import OPS, available

PLAN_VERSION = 1
MAX_STEPS = 12
MAX_REASON = 300
_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


class PlanError(ValueError):
    """A user-facing reason why a plan was rejected."""


def _num(value, kind: str, name: str, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PlanError(f"'{name}' must be a number.")
    if isinstance(value, float) and not math.isfinite(value):
        raise PlanError(f"'{name}' must be a finite number.")
    if kind == "int" and int(value) != value:
        raise PlanError(f"'{name}' must be a whole number.")
    if (lo is not None and value < lo) or (hi is not None and value > hi):
        raise PlanError(f"'{name}' must be between {lo} and {hi}.")
    return int(value) if kind == "int" else float(value)


def validate_plan(raw, *, media_ok: Callable[[str], bool], require_enabled: bool = True) -> dict:
    """Return a normalised copy of the plan or raise PlanError.

    media_ok(media_id) must return True only for live images the caller owns.
    """
    if not isinstance(raw, dict):
        raise PlanError("The plan must be a JSON object.")
    extra = set(raw) - {"version", "steps", "notes"}
    if extra:
        raise PlanError(f"Unknown plan field(s): {', '.join(sorted(extra))}.")
    if raw.get("version") != PLAN_VERSION:
        raise PlanError(f"Unsupported plan version (expected {PLAN_VERSION}).")
    steps = raw.get("steps")
    if not isinstance(steps, list) or not steps:
        raise PlanError("The plan has no steps.")
    if len(steps) > MAX_STEPS:
        raise PlanError(f"A plan can have at most {MAX_STEPS} steps.")

    out = []
    for i, step in enumerate(steps, 1):
        where = f"Step {i}"
        if not isinstance(step, dict):
            raise PlanError(f"{where} must be an object.")
        extra = set(step) - {"op", "params", "enabled", "reason", "finding"}
        if extra:
            raise PlanError(f"{where}: unknown field(s) {', '.join(sorted(extra))}.")
        op_id = step.get("op")
        if not isinstance(op_id, str) or op_id not in OPS:
            raise PlanError(f"{where}: unknown operation.")
        spec = OPS[op_id]
        ok, reason = available(op_id)
        if not ok:
            raise PlanError(f"{where}: {spec.label} is not available on this computer. {reason}")
        params = step.get("params", {})
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise PlanError(f"{where}: params must be an object.")
        unknown = set(params) - {p.name for p in spec.params}
        if unknown:
            raise PlanError(f"{where} ({spec.label}): unknown parameter(s) {', '.join(sorted(unknown))}.")
        clean = {}
        for p in spec.params:
            v = params.get(p.name, p.default)
            if p.kind in ("float", "int"):
                clean[p.name] = _num(v, p.kind, p.name, p.min, p.max)
            elif p.kind == "enum":
                match = next((c for c in p.choices if c == v or (isinstance(v, str) and str(c) == v)), None)
                if match is None or isinstance(v, bool):
                    raise PlanError(f"{where} ({spec.label}): '{p.name}' must be one of "
                                    f"{', '.join(str(c) for c in p.choices)}.")
                clean[p.name] = match
            elif p.kind == "color":
                if not isinstance(v, str) or not _COLOR.match(v):
                    raise PlanError(f"{where} ({spec.label}): '{p.name}' must be a colour like #1a2b3c.")
                clean[p.name] = v.lower()
            elif p.kind == "media":
                if v is None:
                    clean[p.name] = None
                    continue
                if not isinstance(v, str) or not _HEX32.match(v) or not media_ok(v):
                    raise PlanError(f"{where} ({spec.label}): '{p.name}' must be one of your images.")
                clean[p.name] = v
        # Op-specific rules
        if op_id == "replace_background" and clean.get("mode") == "image" and not clean.get("background_media_id"):
            raise PlanError(f"{where} (Replace background): choose a background image.")
        enabled = step.get("enabled", True)
        if not isinstance(enabled, bool):
            raise PlanError(f"{where}: 'enabled' must be true or false.")
        reason_text = step.get("reason", "")
        if not isinstance(reason_text, str):
            raise PlanError(f"{where}: 'reason' must be text.")
        finding = step.get("finding")
        if finding is not None and (not isinstance(finding, str) or len(finding) > 40):
            raise PlanError(f"{where}: invalid finding reference.")
        entry = {"op": op_id, "params": clean, "enabled": enabled, "reason": reason_text[:MAX_REASON]}
        if finding:
            entry["finding"] = finding
        out.append(entry)

    if require_enabled and not any(s["enabled"] for s in out):
        raise PlanError("Turn on at least one step.")
    notes = raw.get("notes") or []
    if not isinstance(notes, list) or not all(isinstance(n, str) for n in notes):
        raise PlanError("'notes' must be a list of text.")
    return {"version": PLAN_VERSION, "steps": out, "notes": [n[:MAX_REASON] for n in notes[:10]]}


def enabled_steps(plan: dict) -> list:
    return [s for s in plan["steps"] if s.get("enabled", True)]


def describe(plan: dict) -> str:
    """Short human label, e.g. 'White balance + Exposure + Sharpen'."""
    names = [OPS[s["op"]].label for s in enabled_steps(plan)]
    if len(names) > 3:
        return " + ".join(names[:3]) + f" + {len(names) - 3} more"
    return " + ".join(names) or "No changes"


def media_refs(plan: dict) -> list:
    """Media ids referenced by enabled steps (e.g. a background image)."""
    refs = []
    for s in enabled_steps(plan):
        for p in OPS[s["op"]].params:
            if p.kind == "media" and s["params"].get(p.name):
                refs.append(s["params"][p.name])
    return refs
