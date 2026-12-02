"""
Auto Edit planners (PHASE3_M5_PLAN.md §3): pure rules over measured M4
findings that produce a CutPlan. Nothing here understands content; every op
carries its reason and the measurements behind it.

Inputs are the base revision's validated timeline, per-media facts, and each
analysed media item's `planning` data (analysis.planning_data: silences,
speech or sound ranges, black, frozen, scene cuts, per-second levels — all in
SOURCE seconds). Findings are mapped to sequence time through each clip's in
point and speed; only the part inside the clip counts.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from .cutplan import (GOALS, PLAN_VERSION, PlanError, frame_us, intersect, item_end, merge, sequence_end,
                      snap, subtract)

PLANNER_VERSION = 1
US = 1_000_000
W_SPEECH, W_LEVEL, W_SCENES = 0.5, 0.3, 0.2
LEVEL_FLOOR_DB = -60.0
SNAP_RADIUS_S = 2
SILERO_PREFIX = "Silero"

Range = Tuple[int, int]


# ── tracks and clips ───────────────────────────────────────────────────────

def default_ripple_tracks(doc, cut_music: bool) -> List[str]:
    """Every video track, every non-music audio track, every caption track;
    music only when the user asked for it (§2.1)."""
    out = []
    for t in doc["tracks"]:
        if t["kind"] == "audio" and t.get("role") == "music" and not cut_music:
            continue
        out.append(t["id"])
    return out


def _locked_check(doc, listed) -> None:
    for t in doc["tracks"]:
        if t["id"] in listed and t.get("locked"):
            raise PlanError(f"track '{t['name']}' is locked; unlock it to cut it", "ripple_tracks", code="track_locked")


def _audio_clips(doc, listed: Optional[set], *, heard_only=False):
    """[(track, item)] on non-music audio tracks (restricted to `listed` when
    given). heard_only applies track mute, effective solo and clip mute."""
    tracks = [t for t in doc["tracks"] if t["kind"] == "audio"]
    solo = any(t.get("solo") for t in tracks)
    out = []
    for t in tracks:
        if t.get("role") == "music" or (listed is not None and t["id"] not in listed):
            continue
        if heard_only and (t.get("muted") or (solo and not t.get("solo"))):
            continue
        for it in t.get("items", []):
            if heard_only and it.get("muted"):
                continue
            out.append((t, it))
    return out


def _video_clips(doc, media):
    """[(track, item)] of VIDEO media (not still images) on non-hidden video tracks."""
    return [(t, it) for t in doc["tracks"] if t["kind"] == "video" and not t.get("hidden")
            for it in t.get("items", []) if media.get(it["media_id"], {}).get("type") == "video"]


def relevant_media(goal: str, params: dict, doc: dict, media: Dict[str, dict]) -> Tuple[List[str], Optional[str]]:
    """(video/audio media ids that need a current analysis, error code or None).
    Still images are never listed (§3.0)."""
    def ids(pairs):
        seen = []
        for _t, it in pairs:
            mid = it["media_id"]
            if media.get(mid, {}).get("type") in ("video", "audio") and mid not in seen:
                seen.append(mid)
        return seen
    listed = set(default_ripple_tracks(doc, params.get("cut_music", False)))
    if goal == "remove_silences":
        a = _audio_clips(doc, listed)
        return (ids(a), None) if a else ([], "no_measurable_audio")
    if goal == "dead_air":
        v, a = _video_clips(doc, media), _audio_clips(doc, listed)
        return (ids(v + a), None) if (v or a) else ([], "no_video_to_analyse")
    if goal == "scene_markers":
        v = _video_clips(doc, media)
        return (ids(v), None) if v else ([], "no_video_to_analyse")
    if goal == "short_form":
        v, a = _video_clips(doc, media), _audio_clips(doc, None)
        return (ids(v + a), None) if (v or a) else ([], "no_video_to_analyse")
    raise PlanError("unknown goal", "goal")


MESSAGES = {
    "no_measurable_audio": "There is no dialogue or effects audio to measure silence in. Music is not used for this.",
    "no_video_to_analyse": "There is no video clip to analyse here (still images are not analysed).",
}


# ── source ↔ sequence time ─────────────────────────────────────────────────

def span(it) -> Range:
    return it["start_us"], item_end(it)


def to_seq(it, src_ranges_s) -> List[Range]:
    """Source ranges (s) → sequence ranges (µs) inside the clip."""
    cs, ce = span(it)
    sp, i0 = it["speed"], it["in_us"]
    out = []
    for a, b in src_ranges_s:
        x = cs + (a * US - i0) / sp
        y = cs + (b * US - i0) / sp
        x, y = max(cs, int(round(x))), min(ce, int(round(y)))
        if x < y:
            out.append((x, y))
    return merge(out)


def to_src(it, a: int, b: int) -> List[float]:
    cs = it["start_us"]
    return [round((it["in_us"] + (a - cs) * it["speed"]) / US, 3), round((it["in_us"] + (b - cs) * it["speed"]) / US, 3)]


def _complement(ranges_s, dur_s):
    out, cur = [], 0.0
    for a, b in sorted(ranges_s):
        if a > cur:
            out.append((cur, a))
        cur = max(cur, b)
    if cur < dur_s:
        out.append((cur, dur_s))
    return out


# ── the shared "quiet on every relevant audio track" rule (§3.1) ───────────

def quiet_candidates(clips, quiet_src):
    """Times where at least one relevant clip covers t AND every covering clip
    is measured quiet. Gaps (no clip) are neutral, never silent.
    quiet_src(item) → source quiet ranges (s), or None when unmeasured."""
    covered = merge(span(it) for _t, it in clips)
    noisy = []
    per_track_quiet: Dict[str, List[Range]] = {}
    per_track_noisy: Dict[str, List[Range]] = {}
    for t, it in clips:
        q = quiet_src(it)
        qs = to_seq(it, q) if q is not None else []
        nq = subtract([span(it)], qs)
        noisy.extend(nq)
        per_track_quiet.setdefault(t["id"], []).extend(qs)
        per_track_noisy.setdefault(t["id"], []).extend(nq)
    cand = subtract(covered, merge(noisy))
    return cand, {k: merge(v) for k, v in per_track_quiet.items()}, {k: merge(v) for k, v in per_track_noisy.items()}


def _src_quiet(analyses, source, overrides=None):
    def f(it):
        a = analyses.get(it["media_id"])
        snd = (a or {}).get("sound")
        if snd is None:
            return None
        if source == "pauses":
            if not str(snd.get("active_engine", "")).startswith(SILERO_PREFIX):
                return None
            return _complement(snd["active"], a["duration_s"])
        if overrides is not None and it["media_id"] in overrides:
            return overrides[it["media_id"]]
        return snd["silences"]
    return f


# ── plan skeleton ──────────────────────────────────────────────────────────

def _plan(goal, sequence_id, base_revision, params, ripple, ops):
    return {"version": PLAN_VERSION, "goal": goal, "sequence_id": sequence_id, "base_revision": base_revision,
            "params": params, "ripple_tracks": ripple, "ops": ops}


def _ev(clips, a, b, measure):
    out = []
    for t, it in clips:
        x, y = max(a, span(it)[0]), min(b, span(it)[1])
        if x < y and len(out) < 64:
            out.append({"media_id": it["media_id"], "track": t["id"], "source_range_s": to_src(it, x, y),
                        "measure": measure[:120]})
    return out


def _fmt(us: int) -> str:
    s = us / US
    return f"{int(s // 60)}:{s % 60:04.1f}"


# ── goals ──────────────────────────────────────────────────────────────────

def plan_remove_silences(doc, params, seq_id, rev, analyses, overrides=None):
    listed = default_ripple_tracks(doc, params["cut_music"])
    _locked_check(doc, set(listed))
    clips = _audio_clips(doc, set(listed))
    if not clips:
        raise PlanError(MESSAGES["no_measurable_audio"], code="no_measurable_audio")
    src = params["source"]
    if src == "pauses":
        missing = [it["media_id"] for _t, it in clips
                   if not str(((analyses.get(it["media_id"]) or {}).get("sound") or {}).get("active_engine", ""))
                   .startswith(SILERO_PREFIX)]
        if missing:
            raise PlanError("“Pauses between speech” needs Silero speech detection on every dialogue clip. "
                            "Install it in the Model Center and analyse again.", code="silero_needed")
    cand, own_q, own_n = quiet_candidates(clips, _src_quiet(analyses, src, overrides))
    settings = doc["settings"]
    fr = frame_us(settings)
    min_us, pad = int(round(params["min_pause_s"] * US)), int(round(params["padding_s"] * US))
    measure = (f"silencedetect {params['threshold_db']} dB" if src == "silence" else "Silero: no speech")
    label = "silence" if src == "silence" else "pause between speech"
    ops, short = [], 0
    for a, b in cand:
        if b - a < min_us:
            short += 1
            continue
        x, y = snap(a + pad, settings), snap(b - pad, settings)
        if y - x < 2 * fr:
            short += 1
            continue
        ops.append({"id": f"o_{len(ops) + 1}", "op": "remove_range", "start_us": x, "end_us": y,
                    "reason": (f"{(b - a) / US:.2f} s {label} on every dialogue and effects track"
                               f" ({measure}); {params['padding_s']:g} s kept each side"),
                    "evidence": _ev(clips, x, y, measure), "enabled": True})
    names = {t["id"]: t["name"] for t in doc["tracks"]}
    blocked: Dict[str, int] = {}
    for tid, qs in own_q.items():
        for a, b in qs:
            if b - a < min_us:
                continue
            if any(y - x >= min_us for x, y in intersect([(a, b)], cand)):
                continue
            for other, nq in own_n.items():
                if other != tid and intersect([(a, b)], nq):
                    blocked[names[other]] = blocked.get(names[other], 0) + 1
    removed = sum(o["end_us"] - o["start_us"] for o in ops)
    report = {"candidates": len(ops), "kept_short": short, "blocked_by": blocked, "removes_us": removed,
              "source": src, "threshold_db": params["threshold_db"] if src == "silence" else None}
    return _plan("remove_silences", seq_id, rev, params, listed, ops), report


def _picture_dead(doc, media, analyses, end_us) -> List[Range]:
    """Times where the TOP visible picture is black or frozen, or there is no
    picture (§3.2). A lower clip only counts where the clip above is not fully
    opaque, and then both must be dead."""
    vtracks = [t for t in doc["tracks"] if t["kind"] == "video" and not t.get("hidden")]
    edges = {0, end_us}
    for t in vtracks:
        for it in t["items"]:
            edges.update(span(it))
    edges = sorted(e for e in edges if 0 <= e <= end_us)
    dead = []
    for u, v in zip(edges, edges[1:]):
        if u >= v:
            continue
        stack = [it for t in vtracks for it in t["items"] if span(it)[0] <= u and span(it)[1] >= v]
        parts = [(u, v)]
        for it in stack:
            mt = media.get(it["media_id"], {}).get("type")
            if mt != "video":
                parts = []
                break
            pic = ((analyses.get(it["media_id"]) or {}).get("picture")) or None
            mine = to_seq(it, (pic["black"] + pic["frozen"]) if pic else [])
            parts = intersect(parts, merge(mine))
            if it.get("opacity", 1.0) >= 1.0 or not parts:
                break
        dead.extend(parts)
    return merge(dead)


def plan_dead_air(doc, params, seq_id, rev, media, analyses):
    listed = default_ripple_tracks(doc, params["cut_music"])
    _locked_check(doc, set(listed))
    vclips, aclips = _video_clips(doc, media), _audio_clips(doc, set(listed))
    if not vclips and not aclips:
        raise PlanError(MESSAGES["no_video_to_analyse"], code="no_video_to_analyse")
    end = 0
    for t in doc["tracks"]:
        if t["id"] in listed:
            for it in t.get("items", []):
                end = max(end, item_end(it))
    pic_dead = _picture_dead(doc, media, analyses, end)
    cand, _q, _n = quiet_candidates(aclips, _src_quiet(analyses, "silence")) if aclips else ([], {}, {})
    dead = intersect(pic_dead, cand)
    settings = doc["settings"]
    fr = frame_us(settings)
    ops, notes = [], []
    covered = merge(span(it) for _t, it in aclips)
    for edge in ("start", "end"):
        if edge == "start":
            run = next(((a, b) for a, b in dead if a <= 0), None)
            pd = next(((a, b) for a, b in pic_dead if a <= 0), None)
        else:
            run = next(((a, b) for a, b in dead if b >= end - fr), None)
            pd = next(((a, b) for a, b in pic_dead if b >= end - fr), None)
        if run:
            x, y = snap(run[0], settings), snap(min(run[1], end), settings)
            if y - x >= 2 * fr:
                ops.append({"id": f"o_{len(ops) + 1}", "op": "remove_range", "start_us": x, "end_us": y,
                            "reason": (f"{(y - x) / US:.2f} s of dead air at the {edge}: black or frozen picture "
                                       "(or none) and silence below −30 dB on every dialogue and effects track"),
                            "evidence": _ev(vclips + aclips, x, y, "blackdetect/freezedetect + silencedetect −30 dB")
                            or _ev(aclips, x, y, "silencedetect −30 dB"), "enabled": True})
        elif pd and pd[1] - pd[0] >= 2 * fr and not intersect([pd], covered):
            notes.append(f"Black or frozen picture at the {edge} ({_fmt(pd[1] - pd[0])}), but no dialogue audio "
                         "there to confirm silence; not cut.")
    ops = [o for o in ops if o["evidence"]]
    for i, o in enumerate(ops):
        o["id"] = f"o_{i + 1}"
    return _plan("dead_air", seq_id, rev, params, listed, ops), {"notes": notes, "rippled_end_us": end}


def _top_visible(doc, media, end_us):
    """[(u, v, track, item)] of the top visible clip over time (video or image)."""
    vtracks = [t for t in doc["tracks"] if t["kind"] == "video" and not t.get("hidden")]
    edges = {0, end_us}
    for t in vtracks:
        for it in t["items"]:
            edges.update(span(it))
    edges = sorted(e for e in edges if 0 <= e <= end_us)
    out = []
    for u, v in zip(edges, edges[1:]):
        for t in vtracks:
            it = next((i for i in t["items"] if span(i)[0] <= u and span(i)[1] >= v), None)
            if it:
                out.append((u, v, t, it))
                break
    return out


def _cuts_seq(doc, media, analyses):
    """[(t_us, score, track, item)] of confirmed scene cuts of the top visible picture."""
    out = []
    for u, v, t, it in _top_visible(doc, media, sequence_end(doc)):
        if media.get(it["media_id"], {}).get("type") != "video":
            continue
        pic = ((analyses.get(it["media_id"]) or {}).get("picture")) or {}
        for ts, sc in pic.get("cuts", []):
            r = to_seq(it, [(ts, ts + 1e-6)])
            if r and u <= r[0][0] < v:
                out.append((r[0][0], sc, t, it))
    return sorted(out, key=lambda c: c[0])


def plan_scene_markers(doc, params, seq_id, rev, media, analyses):
    vclips = _video_clips(doc, media)
    if not vclips:
        raise PlanError(MESSAGES["no_video_to_analyse"], code="no_video_to_analyse")
    listed = default_ripple_tracks(doc, False) if params["split"] else []
    if listed:
        _locked_check(doc, set(listed))
    settings = doc["settings"]
    ops, seen = [], set()
    for t_us, sc, tr, it in _cuts_seq(doc, media, analyses):
        at = snap(t_us, settings)
        if at in seen:
            continue
        seen.add(at)
        ev = [{"media_id": it["media_id"], "track": tr["id"], "source_range_s": to_src(it, at, at),
               "measure": f"scdet {sc:.1f}, confirmed by frame matching"}]
        ops.append({"id": f"o_{len(ops) + 1}", "op": "add_marker", "at_us": at,
                    "label": f"Scene change (score {sc:.1f})",
                    "reason": f"Scene change measured at {_fmt(at)} (scdet score {sc:.1f} ≥ 10, confirmed)",
                    "evidence": ev, "enabled": True})
        if params["split"]:
            ops.append({"id": f"o_{len(ops) + 1}", "op": "split_at", "at_us": at,
                        "reason": f"Split at the scene change at {_fmt(at)}", "evidence": ev, "enabled": True})
    return _plan("scene_markers", seq_id, rev, params, listed, ops), {"cuts": len(seen)}


# ── short-form suggestions (§3.4) ──────────────────────────────────────────

def _per_second_union(ranges: List[Range], n: int) -> List[float]:
    out = [0.0] * n
    for a, b in ranges:
        i = int(a // US)
        while i < n and i * US < b:
            out[i] += max(0, min(b, (i + 1) * US) - max(a, i * US)) / US
            i += 1
    return out


def plan_short_form(doc, params, seq_id, rev, media, analyses):
    L = params["window_s"]
    dur = sequence_end(doc)
    n = int(dur // US)
    report: dict = {"excluded": [], "engine": None, "windows": 0}
    if n < 15:
        report["notes"] = ["The sequence is shorter than 15 s, so there is nothing to suggest."]
        return _plan("short_form", seq_id, rev, params, [], []), report
    if n < L:
        report["notes"] = [f"The sequence is shorter than the {L} s window."]
        return _plan("short_form", seq_id, rev, params, [], []), report
    heard = _audio_clips(doc, None, heard_only=True)
    vclips = _video_clips(doc, media)
    snds = [((analyses.get(it["media_id"]) or {}).get("sound")) for _t, it in heard]
    use_speech = bool(heard) and all(s is not None for s in snds)
    silero = use_speech and all(str(s.get("active_engine", "")).startswith(SILERO_PREFIX) for s in snds)
    report["engine"] = ("Silero speech" if silero else "sound (energy-based)") if use_speech else None
    # per-second measures
    speech = [0.0] * n
    if use_speech:
        speech = _per_second_union(merge(r for t, it in heard for r in to_seq(it, analyses[it["media_id"]]["sound"]["active"])), n)
    use_level = bool(heard) and all(s is not None and s.get("level_1s") for s in snds)
    power = [0.0] * n
    if use_level:
        tracks = {t["id"]: t for t in doc["tracks"]}
        for t, it in heard:
            lv = analyses[it["media_id"]]["sound"]["level_1s"]
            gain = it.get("gain_db", 0.0) + tracks[t["id"]].get("gain_db", 0.0)
            cs, ce = span(it)
            for i in range(max(0, int(cs // US)), min(n, int(math.ceil(ce / US)))):
                mid = i * US + US // 2
                if not cs <= mid < ce:
                    continue
                src = int((it["in_us"] + (mid - cs) * it["speed"]) // US)
                if 0 <= src < len(lv):
                    power[i] += 10 ** ((lv[src] + gain) / 10)
    level = [max(LEVEL_FLOOR_DB, 10 * math.log10(p)) if p > 0 else LEVEL_FLOOR_DB for p in power]
    cuts = [0] * n
    for t_us, _sc, _t, _it in _cuts_seq(doc, media, analyses):
        if int(t_us // US) < n:
            cuts[int(t_us // US)] += 1
    end_all = sequence_end(doc)
    listed = set(default_ripple_tracks(doc, False))
    aclips = _audio_clips(doc, listed)
    pic_dead = _picture_dead(doc, media, analyses, end_all) if (vclips or aclips) else []
    quiet, _q, _n = quiet_candidates(aclips, _src_quiet(analyses, "silence")) if aclips else ([], {}, {})
    dead = _per_second_union(intersect(pic_dead, quiet), n)

    def window_sum(arr):
        pre = [0.0]
        for v in arr:
            pre.append(pre[-1] + v)
        return lambda s: pre[s + L] - pre[s]
    ws_speech, ws_level, ws_cuts, ws_dead = map(window_sum, (speech, level, cuts, dead))
    starts = list(range(0, n - L + 1))
    report["windows"] = len(starts)
    raw = {"speech": [ws_speech(s) / L for s in starts] if use_speech else None,
           "level": [ws_level(s) / L for s in starts] if use_level else None,
           "scenes": [ws_cuts(s) / (L / 60) for s in starts] if vclips else None}
    weights = {"speech": W_SPEECH, "level": W_LEVEL, "scenes": W_SCENES}
    norm = {}
    for k, vals in raw.items():
        if vals is None:
            report["excluded"].append(f"{k}: not measured")
            continue
        lo, hi = min(vals), max(vals)
        if hi - lo < 1e-9:
            report["excluded"].append(f"{k}: constant here")
            continue
        norm[k] = [(v - lo) / (hi - lo) for v in vals]
    if not norm:
        report["notes"] = ["No measure varies along this sequence, so nothing can be ranked."]
        return _plan("short_form", seq_id, rev, params, [], []), report
    wsum = sum(weights[k] for k in norm)
    scores = []
    for j, s in enumerate(starts):
        sc = sum(weights[k] * norm[k][j] for k in norm) / wsum
        if ws_dead(s) / L > 0.5:
            sc = 0.0
        scores.append(round(sc, 9))
    # pauses for snapping: the same quiet intersection as §3.1 (M4 silence)
    p_end = [b for a, b in quiet]
    p_start = [a for a, b in quiet]
    order = sorted(range(len(starts)), key=lambda j: (-scores[j], starts[j]))
    chosen: List[Tuple[int, int, int]] = []
    settings = doc["settings"]
    taken = [False] * len(starts)
    ops = []
    for j in order:
        if len(chosen) >= params["count"] or scores[j] <= 0:
            break
        if taken[j]:
            continue
        s_us, e_us = starts[j] * US, (starts[j] + L) * US
        notes = []
        snapped_s, snapped_e = s_us, e_us
        cs = [p for p in p_end if abs(p - s_us) <= SNAP_RADIUS_S * US]
        ce = [p for p in p_start if abs(p - e_us) <= SNAP_RADIUS_S * US]
        if cs:
            snapped_s = min(cs, key=lambda p: (abs(p - s_us), p))
        if ce:
            snapped_e = min(ce, key=lambda p: (abs(p - e_us), p))

        def ok(a, b):
            return 15 * US <= b - a <= 60 * US and not any(a < c2 and c1 < b for c1, c2, _ in chosen)
        if not ok(s_us, e_us):
            continue
        a, b = s_us, e_us
        if cs and ok(snapped_s, b):
            a = snapped_s
            notes.append("start on a pause")
        else:
            notes.append("start not snapped: " + ("no pause within 2 s" if not cs else "would break the 15–60 s rule or overlap"))
        if ce and ok(a, snapped_e):
            b = snapped_e
            notes.append("end on a pause")
        else:
            notes.append("end not snapped: " + ("no pause within 2 s" if not ce else "would break the 15–60 s rule or overlap"))
        a, b = snap(a, settings), snap(b, settings)
        chosen.append((a, b, j))
        for k, s2 in enumerate(starts):
            if s2 * US < b and a < (s2 + L) * US:
                taken[k] = True
        parts = []
        if raw["speech"] is not None:
            parts.append(f"{report['engine']} {raw['speech'][j] * 100:.0f}%")
        if raw["level"] is not None:
            parts.append(f"level {raw['level'][j]:.0f} dBFS")
        if raw["scenes"] is not None:
            parts.append(f"{raw['scenes'][j]:.1f} scene changes/min")
        ev_clips = [(t, it) for t, it in vclips + heard]
        ev = []
        for t, it in ev_clips:
            x, y = max(a, span(it)[0]), min(b, span(it)[1])
            if x >= y or len(ev) >= 64:
                continue
            ev.append({"media_id": it["media_id"], "track": t["id"], "source_range_s": to_src(it, x, y),
                       "measure": "; ".join(parts)[:120]})
        if not ev:
            continue
        ops.append({"id": f"o_{len(ops) + 1}", "op": "keep_only_ranges", "ranges": [[a, b]],
                    "score": round(scores[j], 4),
                    "reason": (f"Suggested clip {_fmt(a)}–{_fmt(b)} (score {scores[j]:.2f}): " + ", ".join(parts)
                               + ". Heuristic scoring of measurements, not an understanding of what is said.")[:300],
                    "notes": notes + [f"excluded {x}" for x in report["excluded"]][:6],
                    "evidence": ev, "enabled": True, "framing": []})
    return _plan("short_form", seq_id, rev, params, [], ops), report


def framing_targets(doc, media, window: Range):
    """Video clips inside a suggestion window: [(item, media_id, src_a_s, src_b_s, is_image)]."""
    out = []
    for t in doc["tracks"]:
        if t["kind"] != "video":
            continue
        for it in t["items"]:
            x, y = max(window[0], span(it)[0]), min(window[1], span(it)[1])
            if x < y:
                a, b = to_src(it, x, y)
                out.append((it, it["media_id"], a, b, media.get(it["media_id"], {}).get("type") == "image"))
    return out


def make_plan(goal, params, doc, seq_id, rev, media, analyses, overrides=None):
    if goal not in GOALS:
        raise PlanError("unknown goal", "goal")
    if goal == "remove_silences":
        return plan_remove_silences(doc, params, seq_id, rev, analyses, overrides)
    if goal == "dead_air":
        return plan_dead_air(doc, params, seq_id, rev, media, analyses)
    if goal == "scene_markers":
        return plan_scene_markers(doc, params, seq_id, rev, media, analyses)
    return plan_short_form(doc, params, seq_id, rev, media, analyses)
