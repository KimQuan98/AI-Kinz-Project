"""
Writes the shared M6 S3 fixtures (PHASE3_M6_PLAN.md §10.2, §10.4):

  tests/fixtures/timeline/15_* … : loop validation (both validators)
  tests/fixtures/loop/*.json      : loop_piece edits, segments, boundaries, CutPlan
  tests/fixtures/duck/*.json      : analysis-based ducking envelopes

Expected results come from the Python implementation; pytest re-computes them
(so a later change cannot drift silently) and vitest checks that the
TypeScript twins give identical results. Every loop edit is also checked
against the §5.3 formula on every sample, independently of these files.

    python tools/make_s3_fixtures.py
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from studio_api.video import cutplan, duck, loops  # noqa: E402
from studio_api.video.timeline import MediaFacts, validate_timeline  # noqa: E402

R = 48000
FIX = ROOT / "tests" / "fixtures"
D1, D2, D3, M, M2 = "a" * 32, "b" * 32, "c" * 32, "e" * 32, "f" * 32
LONG = "9" * 32                                       # a 700 s file for loop bodies up to 10 min


def t(n):
    return loops.t_of(n, R)


MEDIA = {
    D1: {"media_type": "video", "duration_us": 60_000_000, "has_video": True, "has_audio": True, "audio_channels": 2},
    D2: {"media_type": "audio", "duration_us": 60_000_000, "has_video": False, "has_audio": True, "audio_channels": 1},
    D3: {"media_type": "audio", "duration_us": 60_000_000, "has_video": False, "has_audio": True, "audio_channels": 2},
    M: {"media_type": "audio", "duration_us": 120_000_000, "has_video": False, "has_audio": True, "audio_channels": 2},
    M2: {"media_type": "audio", "duration_us": 120_000_000, "has_video": False, "has_audio": True, "audio_channels": None},
    LONG: {"media_type": "audio", "duration_us": 700_000_000, "has_video": False, "has_audio": True, "audio_channels": 2},
}
MONO_LONG = "8" * 32
MEDIA[MONO_LONG] = {"media_type": "audio", "duration_us": 700_000_000, "has_video": False, "has_audio": True,
                    "audio_channels": 1}


def lookup(mid):
    v = MEDIA.get(mid)
    return v and MediaFacts(v["media_type"], v["duration_us"], v["has_video"], v["has_audio"], v["audio_channels"])


def aitem(id_, mid, start, in_, out, **kw):
    it = {"id": id_, "media_id": mid, "link": None, "start_us": start, "in_us": in_, "out_us": out, "speed": 1.0,
          "effects": [], "transition_in": None, "gain_db": 0.0, "muted": False, "fade_in_us": 0, "fade_out_us": 0}
    it.update(kw)
    return it


def atrack(id_, role, items, **kw):
    tr = {"id": id_, "kind": "audio", "name": id_, "role": role, "gain_db": 0.0, "muted": False, "solo": False,
          "locked": False, "duck": None, "items": items}
    tr.update(kw)
    return tr


def doc(tracks, fps=(30, 1)):
    return {"schema": 1, "settings": {"width": 1920, "height": 1080, "fps": {"num": fps[0], "den": fps[1]},
                                       "sample_rate": R, "background": "#000000"},
            "tracks": tracks, "markers": [], "master": {"gain_db": 0.0, "loudness_target": "off", "limiter": True}}


def write(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


# ── 1. validation (tests/fixtures/timeline/15_*) ───────────────────────────

def validation():
    cases = []
    loop = lambda L, phi=0: {"length_us": t(L), "phase_us": t(phi)}  # noqa: E731

    def case(name, desc, tracks, valid, msg=None, fps=(30, 1)):
        raw = doc(tracks, fps)
        exp = {"valid": valid}
        if valid:
            _d, dur, warns = validate_timeline(copy.deepcopy(raw), lookup)
            exp.update(duration_us=dur, warnings=[w["code"] for w in warns])
        else:
            exp["message_contains"] = msg
        cases.append((name, {"description": desc, "media": {k: MEDIA[k] for k in MEDIA}, "timeline": raw, "expect": exp}))

    one_s = R
    case("15_loop_basic", "Looped music: body 3–10 s (B = 7 s), phase 2.5 s, 30 s long from 1 s.",
         [atrack("t_m", "music", [aitem("c_l", M, 1_000_000, 3_000_000, 10_000_000,
                                        loop={"length_us": 30_000_000, "phase_us": 2_500_000})])], True)
    case("16_loop_body_min", "A loop body of exactly 1 s (48,000 samples) is allowed.",
         [atrack("t_m", "music", [aitem("c_l", M, 0, 0, t(one_s), loop=loop(5 * R))])], True)
    case("17_loop_body_min_minus_one", "A loop body one sample shorter than 1 s is refused.",
         [atrack("t_m", "music", [aitem("c_l", M, 0, 0, t(one_s - 1), loop=loop(5 * R))])], False, "loop body")
    case("18_loop_body_max", "A loop body of exactly 10 min is allowed.",
         [atrack("t_m", "music", [aitem("c_l", LONG, 0, 0, t(600 * R), loop=loop(5 * R))])], True)
    case("19_loop_body_max_plus_one", "A loop body one sample longer than 10 min is refused.",
         [atrack("t_m", "music", [aitem("c_l", LONG, 0, 0, t(600 * R + 1), loop=loop(5 * R))])], False, "loop body")
    case("20_loop_phase_equals_body", "φ = B is refused (the phase must be inside the body).",
         [atrack("t_m", "music", [aitem("c_l", M, 0, 0, t(2 * R), loop=loop(5 * R, 2 * R))])], False, "phase")
    case("21_loop_speed", "A looped clip at speed 2 is refused.",
         [atrack("t_m", "music", [aitem("c_l", M, 0, 0, 4_000_000, speed=2.0, loop=loop(5 * R))])], False,
         "normal speed")
    case("22_loop_linked", "A linked clip cannot loop.",
         [{"id": "t_v", "kind": "video", "name": "V", "hidden": False, "locked": False,
           "items": [{"id": "c_v", "media_id": D1, "link": "l_x", "start_us": 0, "in_us": 0, "out_us": 4_000_000,
                      "speed": 1.0, "effects": [], "transition_in": None}]},
          atrack("t_d", "dialogue", [aitem("c_a", D1, 0, 0, 4_000_000, link="l_x", loop=loop(5 * R))])], False,
         "linked")
    case("23_loop_partial_pass", "L < B − φ (one partial pass, reached by trimming) is allowed.",
         [atrack("t_m", "music", [aitem("c_l", M, 0, 0, t(10 * R), loop=loop(2 * R, 3 * R))])], True)
    case("24_loop_overlap_at_end", "A clip starting before the looped clip's end overlaps it.",
         [atrack("t_m", "music", [aitem("c_l", M, 0, 0, t(2 * R), loop=loop(5 * R)),
                                  aitem("c_n", M, t(5 * R - 1), 0, 1_000_000)])], False, "overlap")
    case("25_loop_touching_end", "A clip starting exactly at the looped clip's end does not overlap.",
         [atrack("t_m", "music", [aitem("c_l", M, 0, 0, t(2 * R), loop=loop(5 * R)),
                                  aitem("c_n", M, t(5 * R), 0, 1_000_000)])], True)
    case("26_loop_past_4h", "A loop ending after 4 h is refused.",
         [atrack("t_m", "music", [aitem("c_l", M, 10_800_000_000, 0, t(2 * R), loop=loop(3600 * R + R))])], False,
         "4-hour")
    case("27_loop_transition", "A looped clip cannot have a transition.",
         [atrack("t_m", "music", [aitem("c_p", M, 0, 0, 2_000_000),
                                  aitem("c_l", M, 2_000_000, 0, t(2 * R), loop=loop(5 * R),
                                        transition_in={"type": "crossfade", "duration_us": 500_000})])], False,
         "transition")
    case("28_loop_fades_too_long", "Fades longer than the looped clip are refused.",
         [atrack("t_m", "music", [aitem("c_l", M, 0, 0, t(2 * R), loop=loop(5 * R), fade_in_us=3_000_000,
                                        fade_out_us=3_000_000)])], False, "fades")
    case("29_loop_ntsc", "A loop at 30000/1001 fps: its extent is on the sample grid.",
         [atrack("t_m", "music", [aitem("c_l", M, 1_001_000, 1_234_567, 4_321_000,
                                        loop={"length_us": 9_876_543, "phase_us": 777_777})])], True,
         fps=(30000, 1001))

    def budget(name, desc, mid, bodies, valid):
        items = []
        start = 0
        for i, B in enumerate(bodies):
            items.append(atrack(f"t_{i}", "music", [aitem(f"c_{i}", mid, start, 0, t(B), loop=loop(R))]))
        case(name, desc, items[:8], valid, None if valid else "memory")
    full = 512 * 1024 * 1024
    st = full // 8                                    # stereo samples
    budget("30_loop_memory_stereo_at_limit", "Stereo loop bodies totalling exactly 512 MiB are allowed.",
           LONG, [600 * R, 600 * R, st - 1200 * R], True)
    budget("31_loop_memory_stereo_plus_one_sample", "One sample over 512 MiB (stereo) is refused.",
           LONG, [600 * R, 600 * R, st - 1200 * R + 1], False)
    budget("32_loop_memory_stereo_plus_item", "One more looped item over 512 MiB (stereo) is refused.",
           LONG, [600 * R, 600 * R, st - 1200 * R, R], False)
    mo = full // 4                                    # mono samples
    budget("33_loop_memory_mono_at_limit", "Mono loop bodies count 4 bytes per sample: 512 MiB exactly is allowed.",
           MONO_LONG, [600 * R] * 4 + [mo - 2400 * R], True)
    budget("34_loop_memory_mono_plus_item", "One more looped item over 512 MiB (mono) is refused.",
           MONO_LONG, [600 * R] * 4 + [mo - 2400 * R, R], False)
    budget("35_loop_memory_unknown_channels", "Unknown channel counts count as stereo.",
           M2, [100 * R], True)
    for name, c in cases:
        write(FIX / "timeline" / f"{name}.json", c)
    return len(cases)


# ── 2. loop edits (tests/fixtures/loop) ────────────────────────────────────

def base_item(**kw):
    it = aitem("c_l", M, 1_000_000, 3_000_000, 4_500_000,                 # B = 1.5 s = 72,000 samples
               loop={"length_us": 4_000_000, "phase_us": 1_000_000})      # L = 4 s, φ = 1 s
    it.update(kw)
    loops.normalise(it, R)
    return it


def apply_op(it, op):
    """→ (items, origins) — origins: the original timeline sample each piece's start corresponds to."""
    k = op["kind"]
    if k == "loop_to_fill":
        return [loops.loop_to_fill(it, op["end_us"], R)], [loops.n_of(it["start_us"], R)]
    p = loops.params(it, R)
    if k == "move":
        return [loops.move(it, op["start_n"], R)], [p["S"]]
    if k == "trim_end":
        return [loops.trim_end(it, op["d"], R)], [p["S"]]
    if k == "trim_start":
        return [loops.trim_start(it, op["d"], R)], [p["S"] + op["d"]]
    if k == "split":
        return list(loops.split(it, op["at"], R)), [p["S"], op["at"]]
    if k == "lift":
        pcs = loops.lift_range(it, op["a"], op["b"], R)
        return pcs, ([p["S"]] if op["a"] > p["S"] else []) + ([op["b"]] if op["b"] < p["S"] + p["L"] else [])
    if k == "ripple":
        pcs = loops.ripple_range(it, op["a"], op["b"], R)
        return pcs, ([p["S"]] if op["a"] > p["S"] else []) + ([op["b"]] if op["b"] < p["S"] + p["L"] else [])
    if k == "remove_loop":
        return [loops.remove_loop(it, R)], [p["S"]]
    if k == "loop_to_fill":
        return [loops.loop_to_fill(it, op["end_us"], R)], [loops.n_of(it["start_us"], R)]
    if k == "piece":
        return [loops.loop_piece(it, op["a"], op["b"], R)], [op["a"]]
    raise ValueError(k)


def loop_edits():
    B, S, phi = 72_000, loops.n_of(1_000_000, R), 48_000
    L = 4 * R
    first_wrap = S + B - phi                           # first pass boundary
    plain = aitem("c_p", M, 2_000_000, 5_000_000, 7_000_000)
    cases = {
        "move": (base_item(), {"kind": "move", "start_n": S + 12_345}),
        "trim_end_shorter": (base_item(), {"kind": "trim_end", "d": -50_000}),
        "trim_end_longer": (base_item(), {"kind": "trim_end", "d": 100_001}),
        "trim_start_in": (base_item(), {"kind": "trim_start", "d": 30_000}),
        "trim_start_in_past_wrap": (base_item(), {"kind": "trim_start", "d": 80_000}),
        "trim_start_out_negative_wraps_phase": (base_item(start_us=2_000_000), {"kind": "trim_start", "d": -48_001}),
        "split_at_pass_boundary": (base_item(), {"kind": "split", "at": first_wrap}),
        "split_inside_pass": (base_item(), {"kind": "split", "at": first_wrap + 10_007}),
        "lift_range": (base_item(), {"kind": "lift", "a": S + 20_000, "b": S + 110_000}),
        "ripple_range": (base_item(), {"kind": "ripple", "a": S + 20_000, "b": S + 110_000}),
        "ripple_from_start": (base_item(), {"kind": "ripple", "a": S, "b": S + 90_000}),
        "remove_loop_allowed": (base_item(loop={"length_us": t(20_000), "phase_us": t(phi)}), {"kind": "remove_loop"}),
        "remove_loop_refused": (base_item(), {"kind": "remove_loop"}),
        "loop_to_fill_looped": (base_item(), {"kind": "loop_to_fill", "end_us": 30_000_000}),
        "loop_to_fill_plain": (plain, {"kind": "loop_to_fill", "end_us": 30_000_000}),
        "piece_middle": (base_item(), {"kind": "piece", "a": S + 1_000, "b": S + L - 2_000}),
    }
    n = 0
    for name, (it, op) in cases.items():
        try:
            items, origins = apply_op(it, op)
            exp = {"items": items, "origins": origins}
        except ValueError as exc:
            exp = {"error": str(exc)}
        write(FIX / "loop" / f"edit_{name}.json", {"description": name.replace("_", " "), "rate": R, "item": it,
                                                    "op": op, "expect": exp})
        n += 1
    seg_it = base_item()
    for name, a_us, b_us in (("segments_all", 0, 10_000_000), ("segments_visible", 2_000_000, 3_200_000)):
        write(FIX / "loop" / f"{name}.json", {"description": name.replace("_", " "), "rate": R, "item": seg_it,
                                               "op": {"kind": "segments", "a_us": a_us, "b_us": b_us},
                                               "expect": {"segments": loops.segments(seg_it, a_us, b_us, R),
                                                          "boundaries": loops.boundaries(seg_it, R)}})
        n += 1
    # CutPlan (Python applier only): a looped music item, φ ≠ 0, cut by two ranges with music listed.
    music = atrack("t_m", "music", [aitem("c_l", M, 1_000_000, 3_000_000, 10_000_000,
                                          loop={"length_us": 30_000_000, "phase_us": 2_500_000})])
    base = doc([{"id": "t_v", "kind": "video", "name": "V", "hidden": False, "locked": False, "items": []}, music])
    base, _dur, _w = validate_timeline(base, lookup)
    plan = {"goal": "remove_silences", "ripple_tracks": ["t_m"],
            "ops": [{"id": "o_1", "op": "remove_range", "start_us": 5_000_000, "end_us": 7_000_000},
                    {"id": "o_2", "op": "remove_range", "start_us": 12_000_000, "end_us": 15_500_000}]}
    out, report = cutplan.apply_plan(base, plan, ["o_1", "o_2"], {M: "audio"})
    write(FIX / "loop" / "cutplan_two_ranges.json", {"description": "CutPlan: a looped music item (φ = 2.5 s) cut by two ranges",
                                                      "base": base, "plan": plan,
                                                      "expect": {"items": out["tracks"][1]["items"],
                                                                 "removed": report["removed"]}})
    return n + 1


# ── 3. ducking (tests/fixtures/duck) ───────────────────────────────────────

SIL = "Silero VAD v5.1.2"


def an(active, energy=None, engine=SIL):
    return {"duration_s": 60.0, "sound": {"active": active, "energy_active": energy if energy is not None else active,
                                          "active_engine": engine, "silences": []}}


def ducking():
    duckset = {"under": "dialogue", "amount_db": 12.0, "attack_ms": 20, "release_ms": 400}
    music = lambda **kw: atrack("t_m", "music", [aitem("c_m", M, 0, 0, 60_000_000)], duck=duckset, **kw)  # noqa: E731
    SP = [[2.0, 4.0], [10.0, 12.5]]
    cases = []

    def case(name, desc, tracks, analyses, fps=(30, 1)):
        d, _dur, _w = validate_timeline(doc(tracks, fps), lookup)
        cases.append((name, {"description": desc, "timeline": d, "analyses": analyses,
                             "expect": duck.duck_envelope(d, analyses)}))

    dlg = lambda id_="t_d", items=None, **kw: atrack(id_, "dialogue", items if items is not None else  # noqa: E731
                                                       [aitem("c_d", D2, 0, 0, 30_000_000)], **kw)
    case("01_basic_speech", "One dialogue clip with Silero speech ranges under the music.", [dlg(), music()], {D2: an(SP)})
    case("02_union_two_tracks", "The union across two dialogue tracks.",
         [dlg(), dlg("t_d2", [aitem("c_e", D3, 0, 0, 30_000_000)]), music()],
         {D2: an([[2.0, 4.0]]), D3: an([[3.5, 6.0], [20.0, 21.0]])})
    case("03_speed2_partial_in_out", "Speed 2 and a partial [in, out): a range outside it is ignored.",
         [dlg(items=[aitem("c_d", D2, 5_000_000, 10_000_000, 30_000_000, speed=2.0)]), music()],
         {D2: an([[2.0, 4.0], [12.0, 14.0], [29.0, 31.0]])})
    case("04_looped_dialogue", "A looped dialogue clip repeats its speech on every pass.",
         [dlg(items=[aitem("c_d", D2, 1_000_000, 1_000_000, 4_000_000,
                           loop={"length_us": 10_000_000, "phase_us": 500_000})]), music()],
         {D2: an([[1.5, 2.2], [3.0, 3.6]])})
    case("05_gaps_under_300ms_merged", "Gaps under 300 ms are merged; a 300 ms gap is not.",
         [dlg(), music()], {D2: an([[2.0, 3.0], [3.299, 4.0], [4.3, 5.0]])})
    case("06_muted_clip_excluded", "A muted dialogue clip (analysed) does not duck.",
         [dlg(items=[aitem("c_d", D2, 0, 0, 30_000_000, muted=True)]), music()], {D2: an(SP)})
    case("07_muted_track_excluded", "A muted dialogue track does not duck.", [dlg(muted=True), music()], {D2: an(SP)})
    case("08_solo_music_only", "Solo on the music only: no dialogue is heard, so no ducking.",
         [dlg(), music(solo=True)], {D2: an(SP)})
    case("09_solo_dialogue", "Solo on the dialogue: it is heard, so the music ducks.",
         [dlg(solo=True), music()], {D2: an(SP)})
    case("10_gain_minus_60", "Clip + track gain = −60 dB: excluded.",
         [dlg(items=[aitem("c_d", D2, 0, 0, 30_000_000, gain_db=-30.0)], gain_db=-30.0), music()], {D2: an(SP)})
    case("11_fade_quiet_part_excluded", "During a fade, the part at or below −60 dB is excluded.",
         [dlg(items=[aitem("c_d", D2, 0, 0, 30_000_000, gain_db=-40.0, fade_in_us=10_000_000)]), music()],
         {D2: an([[0.0, 4.0], [10.0, 11.0]])})
    case("12_overlapping_ramps", "Long ramps overlap between two ranges: the lower gain wins.",
         [dlg(), atrack("t_m", "music", [aitem("c_m", M, 0, 0, 60_000_000)],
                        duck={"under": "dialogue", "amount_db": 18.0, "attack_ms": 900, "release_ms": 1500})],
         {D2: an([[2.0, 3.0], [4.0, 5.0]])})
    case("13_kind_sound_when_any_energy", "One relevant clip without Silero: sound ranges for all clips.",
         [dlg(), dlg("t_d2", [aitem("c_e", D3, 0, 0, 30_000_000)]), music()],
         {D2: an([[2.0, 4.0]], energy=[[1.8, 4.4]]), D3: an([[8.0, 9.0]], engine="energy")})
    case("14_missing_one", "A relevant file without current analysis: needs_analysis, no envelope at all.",
         [dlg(), dlg("t_d2", [aitem("c_e", D3, 0, 0, 30_000_000)]), music()], {D2: an(SP), D3: None})
    case("15_old_version_is_missing", "An analysis from an older version counts as missing (served as null).",
         [dlg(), music()], {D2: None})
    case("16_muted_unanalysed_ready", "Muted dialogue without analysis, the rest analysed: ready; ignored.",
         [dlg(), dlg("t_d2", [aitem("c_e", D3, 0, 0, 30_000_000, muted=True)]), music()], {D2: an(SP), D3: None})
    case("17_muted_track_unanalysed_ready", "A clip on a muted track without analysis: ready.",
         [dlg(), dlg("t_d2", [aitem("c_e", D3, 0, 0, 30_000_000)], muted=True), music()], {D2: an(SP), D3: None})
    case("18_solo_excluded_unanalysed_ready", "Another dialogue track soloed: the unsoloed one needs no analysis.",
         [dlg(solo=True), dlg("t_d2", [aitem("c_e", D3, 0, 0, 30_000_000)]), music(solo=True)],
         {D2: an(SP), D3: None})
    music_short = lambda: atrack("t_m", "music", [aitem("c_m", M, 0, 0, 20_000_000)], duck=duckset)  # noqa: E731
    case("19_outside_music_unanalysed_ready", "Dialogue outside the music's range without analysis: ready.",
         [dlg(), dlg("t_d2", [aitem("c_e", D3, 25_000_000, 0, 10_000_000)]), music_short()], {D2: an(SP), D3: None})
    case("20_moved_under_music_needs_analysis", "The same clip moved under the music: needs_analysis.",
         [dlg(), dlg("t_d2", [aitem("c_e", D3, 15_000_000, 0, 10_000_000)]), music_short()], {D2: an(SP), D3: None})
    case("21_moved_out_again_ready", "Moved out again: ready.",
         [dlg(), dlg("t_d2", [aitem("c_e", D3, 20_000_000, 0, 10_000_000)]), music_short()], {D2: an(SP), D3: None})
    case("22_silent_unanalysed_ready", "Dialogue at −60 dB throughout without analysis: ready.",
         [dlg(), dlg("t_d2", [aitem("c_e", D3, 0, 0, 30_000_000, gain_db=-60.0)]), music()], {D2: an(SP), D3: None})
    case("23_audible_unanalysed_needs_analysis", "Audible, overlapping dialogue without analysis: needs_analysis.",
         [dlg(), dlg("t_d2", [aitem("c_e", D3, 0, 0, 30_000_000)]), music()], {D2: an(SP), D3: None})
    case("24_three_relevant_one_missing", "Three relevant clips, one lacking analysis, two ducked tracks: no partial envelope.",
         [dlg(items=[aitem("c_d", D2, 0, 0, 10_000_000), aitem("c_f", D1, 10_000_000, 0, 10_000_000)]),
          dlg("t_d2", [aitem("c_e", D3, 0, 0, 30_000_000)]), music(),
          atrack("t_x", "effects", [aitem("c_x", M2, 0, 0, 40_000_000)], duck=duckset)],
         {D2: an(SP), D1: an([[1.0, 2.0]]), D3: None})
    case("25_unmute_needs_analysis", "Unmuting the muted clip of case 16: needs_analysis.",
         [dlg(), dlg("t_d2", [aitem("c_e", D3, 0, 0, 30_000_000, muted=False)]), music()], {D2: an(SP), D3: None})
    case("26_ntsc_grid", "30000/1001 fps: breakpoints stay on the sample grid.",
         [dlg(items=[aitem("c_d", D2, 1_001_000, 333_667, 30_000_000)]), music()], {D2: an([[2.002, 4.004], [7.5, 9.1]])},
         fps=(30000, 1001))
    for name, c in cases:
        write(FIX / "duck" / f"{name}.json", c)
    return len(cases)


if __name__ == "__main__":
    print("timeline", validation(), "loop", loop_edits(), "duck", ducking())
