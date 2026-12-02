"""
Auto Edit planners (PHASE3_M5_PLAN.md §3), pure: goal preflight, the
cross-track quiet rule, dead air on the top visible picture, scene markers,
deterministic multi-track short-form scoring. Measurements are written by
hand here (planning data in SOURCE seconds), so every expectation is exact.
"""
import copy

import pytest

from studio_api.video import cutplan as cp, planner
from studio_api.video.timeline import validate_timeline
from test_cutplan import HEX, build, us

S = 1_000_000


def snd(silences, active=None, dur=60.0, engine="energy", level=None):
    return {"silences": silences, "silence_db": -30, "silence_min_s": 0.5,
            "active": active if active is not None else cp_complement(silences, dur),
            "active_engine": engine, "level_1s": level if level is not None else [-20] * int(dur)}


def cp_complement(r, dur):
    out, cur = [], 0.0
    for a, b in sorted(r):
        if a > cur:
            out.append([cur, a])
        cur = max(cur, b)
    if cur < dur:
        out.append([cur, dur])
    return out


def pic(black=(), frozen=(), cuts=()):
    return {"black": [list(x) for x in black], "frozen": [list(x) for x in frozen], "cuts": [list(c) for c in cuts]}


def seq(fx, extra_tracks=(), top_first=()):
    """build() plus extra tracks inserted (top_first: video tracks placed above t_v1)."""
    fx = copy.deepcopy(fx)
    base, dur, media = build({**fx, "tracks": {}})
    doc = copy.deepcopy(base)
    for t in extra_tracks:
        doc["tracks"].append({**t, "items": []} if t["kind"] != "caption" else {**t, "cues": []})
    for t in top_first:
        doc["tracks"].insert(0, {**t, "items": []})
    by = {t["id"]: t for t in doc["tracks"]}
    for tid, rows in fx.get("tracks", {}).items():
        for row in rows:
            iid, m, start, i0, o0, link = row[:6]
            it = {"id": iid, "media_id": HEX[m], "link": link, "start_us": us(start), "in_us": us(i0),
                  "out_us": us(o0), "speed": 1.0}
            if len(row) > 6 and row[6]:
                it.update(row[6])
            by[tid]["items"].append(it)
    for tid, flags in fx.get("track_flags", {}).items():
        by[tid].update(flags)
    d, dur, _w = validate_timeline(doc, media.get)
    return d, dur, media


def minfo(media):
    return {k: {"type": v.media_type, "width": 1920, "height": 1080} for k, v in media.items()}


def plan(goal, doc, media, analyses, **params):
    p = cp.normalise_params(goal, params)
    out, rep = planner.make_plan(goal, p, doc, "f" * 32, 1, minfo(media), analyses)
    dur = validate_timeline(doc, media.get)[1]
    cp.validate_plan(out, doc, dur, lambda m: m in media)           # planners only emit valid plans
    return out, rep


A, B, I, M = HEX["A"], HEX["B"], HEX["I"], HEX["M"]


# ── preflight (§3.0) ───────────────────────────────────────────────────────

def test_image_only_video_track_never_requests_m4_analysis():
    doc, _d, media = seq({"media": {"I": ["image", None]}, "tracks": {"t_v1": [["c_i", "I", 0, 0, 10, None]]}})
    for goal in ("scene_markers", "dead_air", "short_form"):
        need, code = planner.relevant_media(goal, cp.normalise_params(goal, {}), doc, minfo(media))
        assert need == [] and code == "no_video_to_analyse", goal
    need, code = planner.relevant_media("remove_silences", cp.normalise_params("remove_silences", {}), doc,
                                        minfo(media))
    assert need == [] and code == "no_measurable_audio"


def test_image_with_dialogue_requests_only_the_dialogue():
    doc, _d, media = seq({"media": {"I": ["image", None], "A": ["video", 60]},
                          "tracks": {"t_v1": [["c_i", "I", 0, 0, 10, None]], "t_a1": [["c_a", "A", 0, 0, 10, None]]}})
    for goal in ("dead_air", "remove_silences", "short_form"):
        need, code = planner.relevant_media(goal, cp.normalise_params(goal, {}), doc, minfo(media))
        assert need == [A] and code is None, goal


# ── no measurable non-music audio (§3.1) ───────────────────────────────────

@pytest.mark.parametrize("tracks", [
    {"t_v1": [["c_v", "A", 0, 0, 30, None]]},                                   # video-only
    {"t_a2": [["c_m", "M", 0, 0, 30, None]]},                                   # music-only
], ids=["video_only", "music_only"])
def test_no_measurable_audio_makes_no_plan(tracks):
    doc, _d, media = seq({"media": {"A": ["video", 60], "M": ["audio", 60]}, "tracks": tracks})
    with pytest.raises(cp.PlanError) as e:
        plan("remove_silences", doc, media, {A: {"duration_s": 60, "sound": snd([[0, 30]])},
                                             M: {"duration_s": 60, "sound": snd([[0, 30]])}})
    assert e.value.code == "no_measurable_audio" and "Music is not used" in e.value.message


def test_an_empty_dialogue_track_does_not_hide_another_measurable_one():
    extra = [{"id": "t_a3", "kind": "audio", "name": "Dialogue 2", "role": "dialogue"}]
    doc, _d, media = seq({"media": {"A": ["video", 60]}, "tracks": {"t_a3": [["c_a", "A", 0, 0, 20, None]]}},
                         extra_tracks=extra)                              # t_a1 (Dialogue) stays empty
    p, rep = plan("remove_silences", doc, media, {A: {"duration_s": 60, "sound": snd([[5, 8]])}})
    assert [(o["start_us"], o["end_us"]) for o in p["ops"]] == [(us(5.2), us(7.8))]


# ── the cross-track quiet rule (§3.1) ──────────────────────────────────────

def _two_dialogue(muted=False):
    extra = [{"id": "t_a3", "kind": "audio", "name": "Dialogue 2", "role": "dialogue"}]
    fx = {"media": {"A": ["video", 20], "B": ["audio", 20]},
          "tracks": {"t_v1": [["c_v", "A", 0, 0, 20, "l_1"]], "t_a1": [["c_a", "A", 0, 0, 20, "l_1"]],
                     "t_a3": [["c_b", "B", 0, 0, 20, None, {"muted": True} if muted else None]]}}
    doc, _d, media = seq(fx, extra_tracks=extra)
    an = {A: {"duration_s": 20, "sound": snd([[8.0, 11.5]], dur=20)},
          B: {"duration_s": 20, "sound": snd([[0, 9.0], [10.0, 20.0]], dur=20)}}      # B speaks 9–10
    return doc, media, an


@pytest.mark.parametrize("muted", [False, True], ids=["heard", "muted_still_blocks"])
def test_silence_on_one_track_never_cuts_speech_on_another(muted):
    doc, media, an = _two_dialogue(muted)
    p, rep = plan("remove_silences", doc, media, an)
    cuts = [(o["start_us"], o["end_us"]) for o in p["ops"]]
    assert cuts == [(us(8.2), us(8.8)), (us(10.2), us(11.3))]
    assert all(not (a < us(10) and us(9) < b) for a, b in cuts)          # B's speech 9–10 is never inside a cut
    assert rep["blocked_by"] == {}                                        # shortened, not blocked
    out, _r = cp.apply_plan(doc, cp.validate_plan(p, doc, validate_timeline(doc, media.get)[1],
                                                  lambda m: m in media),
                            [o["id"] for o in p["ops"]], {k: v.media_type for k, v in media.items()})
    b_items = next(t for t in out["tracks"] if t["id"] == "t_a3")["items"]
    kept_src = [(i["in_us"], i["out_us"]) for i in b_items]
    assert any(a <= us(9) and us(10) <= b for a, b in kept_src)            # 9–10 of B survives whole


def test_a_pause_fully_covered_by_another_tracks_sound_is_reported_as_blocked():
    doc, media, an = _two_dialogue()
    an[B] = {"duration_s": 20, "sound": snd([], active=[[0, 20]], dur=20)}            # B never pauses
    p, rep = plan("remove_silences", doc, media, an)
    assert p["ops"] == [] and rep["blocked_by"] == {"Dialogue 2": 1}


def test_gaps_are_neutral_never_silent():
    fx = {"media": {"A": ["video", 60]},
          "tracks": {"t_v1": [["c_v", "A", 0, 0, 30, None]],
                     "t_a1": [["c_1", "A", 0, 0, 10, None], ["c_2", "A", 20, 20, 30, None]]}}
    doc, _d, media = seq(fx)
    an = {A: {"duration_s": 60, "sound": snd([[0, 60]], dur=60)}}                # quiet wherever measured
    p, _rep = plan("remove_silences", doc, media, an)
    cuts = [(o["start_us"], o["end_us"]) for o in p["ops"]]
    assert cuts == [(us(0.2), us(9.8)), (us(20.2), us(29.8))]             # 10–20 (no audio) is never cut


def test_a_clip_without_analysis_blocks():
    doc, media, an = _two_dialogue()
    del an[B]
    p, _rep = plan("remove_silences", doc, media, an)
    assert p["ops"] == []


def test_pauses_need_silero_on_every_clip():
    doc, media, an = _two_dialogue()
    with pytest.raises(cp.PlanError) as e:
        plan("remove_silences", doc, media, an, source="pauses")
    assert e.value.code == "silero_needed"
    for k in an:
        an[k]["sound"]["active_engine"] = "Silero VAD v5.1.2"
    p, _ = plan("remove_silences", doc, media, an, source="pauses")
    assert "pause between speech" in p["ops"][0]["reason"] and "silence" not in p["ops"][0]["reason"].split("(")[0]


def test_music_is_not_listed_by_default_and_listed_when_asked():
    fx = {"media": {"A": ["video", 60], "M": ["audio", 60]},
          "tracks": {"t_a1": [["c_a", "A", 0, 0, 20, None]], "t_a2": [["c_m", "M", 0, 0, 20, None]]}}
    doc, _d, media = seq(fx)
    an = {A: {"duration_s": 60, "sound": snd([[5, 8]])}, M: {"duration_s": 60, "sound": snd([])}}
    p, _ = plan("remove_silences", doc, media, an)
    assert "t_a2" not in p["ripple_tracks"] and len(p["ops"]) == 1         # music sound does not block
    p, _ = plan("remove_silences", doc, media, an, cut_music=True)
    assert "t_a2" in p["ripple_tracks"] and len(p["ops"]) == 1


def test_locked_dialogue_track_refuses_the_plan():
    fx = {"media": {"A": ["video", 60]}, "tracks": {"t_a1": [["c_a", "A", 0, 0, 20, None]]},
          "track_flags": {"t_a1": {"locked": True}}}
    doc, _d, media = seq(fx)
    with pytest.raises(cp.PlanError) as e:
        plan("remove_silences", doc, media, {A: {"duration_s": 60, "sound": snd([[5, 8]])}})
    assert e.value.code == "track_locked"


def test_min_pause_applies_before_padding_and_removed_amount_after():
    fx = {"media": {"A": ["video", 60]}, "tracks": {"t_a1": [["c_a", "A", 0, 0, 30, None]]}}
    doc, _d, media = seq(fx)
    an = {A: {"duration_s": 60, "sound": snd([[2, 2.9], [5, 6.0], [10, 13]])}}
    p, rep = plan("remove_silences", doc, media, an, min_pause_s=1.0, padding_s=0.2)
    assert [(o["start_us"], o["end_us"]) for o in p["ops"]] == [(us(5.2), us(5.8)), (us(10.2), us(12.8))]
    assert rep["kept_short"] == 1


# ── dead air on the top visible picture (§3.2) ─────────────────────────────

def _dead_air(upper_kind="image", opacity=1.0, upper_black=False):
    v2 = {"id": "t_v2", "kind": "video", "name": "Titles"}
    media = {"A": ["video", 60], "B": ["video", 60], "I": ["image", None]}
    up = ["c_t", "I" if upper_kind == "image" else "B", 1, 0, 2, None, {"opacity": opacity}] \
        if upper_kind == "image" else ["c_t", "B", 1, 0, 1, None, {"opacity": opacity}]
    if upper_kind == "image":
        up = ["c_t", "I", 1, 0, 1, None, {"opacity": opacity}]
    fx = {"media": media, "tracks": {"t_v2": [up], "t_v1": [["c_v", "A", 0, 0, 20, "l_1"]],
                                     "t_a1": [["c_a", "A", 0, 0, 20, "l_1"]]}}
    doc, _d, m = seq(fx, top_first=[v2])
    an = {A: {"duration_s": 60, "picture": pic(black=[[0, 3]]), "sound": snd([[0, 3.2]], dur=60)},
          B: {"duration_s": 60, "picture": pic(black=[[0, 60]] if upper_black else []), "sound": snd([])}}
    return doc, m, an


def test_dead_air_under_a_visible_upper_clip_is_not_cut():
    doc, media, an = _dead_air()
    p, _ = plan("dead_air", doc, media, an)
    assert [(o["start_us"], o["end_us"]) for o in p["ops"]] == [(0, us(1))]   # 1–2 shows the title; 2–3 not leading


def test_dead_air_with_a_translucent_upper_clip_needs_both_dead():
    doc, media, an = _dead_air(upper_kind="video", opacity=0.5, upper_black=False)
    p, _ = plan("dead_air", doc, media, an)
    assert [(o["start_us"], o["end_us"]) for o in p["ops"]] == [(0, us(1))]
    doc, media, an = _dead_air(upper_kind="video", opacity=0.5, upper_black=True)
    p, _ = plan("dead_air", doc, media, an)
    assert [(o["start_us"], o["end_us"]) for o in p["ops"]] == [(0, us(3))]


def test_dead_air_without_dialogue_audio_is_reported_not_cut():
    fx = {"media": {"A": ["video", 60]}, "tracks": {"t_v1": [["c_v", "A", 0, 0, 20, None]]}}
    doc, _d, media = seq(fx)
    p, rep = plan("dead_air", doc, media, {A: {"duration_s": 60, "picture": pic(black=[[0, 3]])}})
    assert p["ops"] == [] and "no dialogue audio" in rep["notes"][0]


def test_dead_air_cuts_the_trailing_run_too():
    fx = {"media": {"A": ["video", 60]}, "tracks": {"t_v1": [["c_v", "A", 0, 0, 20, "l_1"]],
                                                     "t_a1": [["c_a", "A", 0, 0, 20, "l_1"]]}}
    doc, _d, media = seq(fx)
    an = {A: {"duration_s": 60, "picture": pic(frozen=[[16, 20]]), "sound": snd([[15.5, 20]])}}
    p, _ = plan("dead_air", doc, media, an)
    assert [(o["start_us"], o["end_us"]) for o in p["ops"]] == [(us(16), us(20))]


# ── scene markers (§3.3) ───────────────────────────────────────────────────

def test_scene_markers_follow_the_clip_mapping():
    fx = {"media": {"A": ["video", 60]}, "tracks": {"t_v1": [["c_v", "A", 2, 10, 30, None]]}}
    doc, _d, media = seq(fx)
    an = {A: {"duration_s": 60, "picture": pic(cuts=[[5, 30.0], [15, 24.9], [25, 18.0], [40, 20]])}}
    p, rep = plan("scene_markers", doc, media, an)
    assert [o["at_us"] for o in p["ops"]] == [us(7), us(17)] and p["ripple_tracks"] == []
    assert "24.9" in p["ops"][0]["label"]
    p, _ = plan("scene_markers", doc, media, an, split=True)
    assert [o["op"] for o in p["ops"]] == ["add_marker", "split_at", "add_marker", "split_at"]


# ── short-form scoring (§3.4) ──────────────────────────────────────────────

def _multitrack(effects_muted=False, effects_level=True, effects_silero=False):
    extra = [{"id": "t_a3", "kind": "audio", "name": "Effects", "role": "effects"}]
    fx = {"media": {"A": ["video", 60], "B": ["audio", 60]},
          "tracks": {"t_v1": [["c_v", "A", 0, 0, 60, "l_1"]], "t_a1": [["c_a", "A", 0, 0, 60, "l_1"]],
                     "t_a3": [["c_e", "B", 0, 0, 30, None, {"muted": True} if effects_muted else None]]}}
    doc, _d, media = seq(fx, extra_tracks=extra)
    an = {A: {"duration_s": 60, "picture": pic(),
              "sound": snd([], active=[[0, 20]], dur=60, engine="Silero VAD v5.1.2", level=[-20] * 60)},
          B: {"duration_s": 60, "sound": snd([], active=[[10, 30]], dur=60,
                                             engine="Silero VAD v5.1.2" if effects_silero else "energy",
                                             level=[-20] * 60 if effects_level else [])}}
    return doc, media, an


def test_short_form_speech_is_a_union_and_level_a_power_sum():
    doc, media, an = _multitrack()
    p, rep = plan("short_form", doc, media, an, window_s=15, count=1)
    op = p["ops"][0]
    assert op["ranges"] == [[0, us(15)]]
    assert "100%" in op["reason"] and "level -17 dBFS" in op["reason"]   # union ≤ 100 %; −20 ⊕ −20 = −17
    assert rep["engine"] == "sound (energy-based)"                       # one clip lacks Silero → energy for all


def test_short_form_is_deterministic():
    doc, media, an = _multitrack()
    a = plan("short_form", doc, media, an, window_s=15, count=3)
    b = plan("short_form", copy.deepcopy(doc), media, copy.deepcopy(an), window_s=15, count=3)
    assert a == b and len(a[0]["ops"]) >= 2
    starts = [o["ranges"][0][0] for o in a[0]["ops"]]
    assert len(set(starts)) == len(starts)
    spans = sorted((o["ranges"][0][0], o["ranges"][0][1]) for o in a[0]["ops"])
    assert all(x[1] <= y[0] for x, y in zip(spans, spans[1:]))            # never overlapping


def test_short_form_respects_mute_and_solo():
    doc, media, an = _multitrack(effects_muted=True)
    p, _ = plan("short_form", doc, media, an, window_s=15, count=1)
    assert "level -20 dBFS" in p["ops"][0]["reason"]                       # the muted effects add nothing
    doc, media, an = _multitrack()
    solo = copy.deepcopy(doc)
    next(t for t in solo["tracks"] if t["id"] == "t_a3")["solo"] = True   # only the effects are heard
    p, _ = plan("short_form", solo, media, an, window_s=15, count=1)
    assert p["ops"][0]["ranges"][0][0] >= us(5) and "level -20 dBFS" in p["ops"][0]["reason"]


def test_short_form_excludes_a_measure_missing_on_any_clip():
    doc, media, an = _multitrack(effects_level=False)
    _p, rep = plan("short_form", doc, media, an, window_s=15, count=1)
    assert "level: not measured" in rep["excluded"]


def test_short_form_uses_silero_only_when_every_clip_has_it():
    doc, media, an = _multitrack(effects_silero=True)
    _p, rep = plan("short_form", doc, media, an, window_s=15, count=1)
    assert rep["engine"] == "Silero speech"


def test_short_form_scores_dead_air_windows_zero_and_short_sequences_get_nothing():
    fx = {"media": {"A": ["video", 60]}, "tracks": {"t_v1": [["c_v", "A", 0, 0, 60, "l_1"]],
                                                     "t_a1": [["c_a", "A", 0, 0, 60, "l_1"]]}}
    doc, _d, media = seq(fx)
    an = {A: {"duration_s": 60, "picture": pic(black=[[20, 60]]),
              "sound": snd([[20, 60]], active=[[0, 20]], dur=60, level=[-20] * 20 + [-90] * 40)}}
    p, _ = plan("short_form", doc, media, an, window_s=15, count=5)
    assert all(o["ranges"][0][0] < us(13) for o in p["ops"])               # nothing from the dead 20–60 s
    short = {"media": {"A": ["video", 60]}, "tracks": {"t_v1": [["c_v", "A", 0, 0, 10, None]]}}
    doc, _d, media = seq(short)
    p, rep = plan("short_form", doc, media, an)
    assert p["ops"] == [] and "shorter than 15 s" in rep["notes"][0]


def test_short_form_snaps_to_pauses_within_two_seconds():
    fx = {"media": {"A": ["video", 90]}, "tracks": {"t_v1": [["c_v", "A", 0, 0, 90, "l_1"]],
                                                     "t_a1": [["c_a", "A", 0, 0, 90, "l_1"]]}}
    doc, _d, media = seq(fx)
    lv = [-30] * 30 + [-10] * 30 + [-30] * 30
    an = {A: {"duration_s": 90, "picture": pic(),
              "sound": snd([[29.0, 29.5], [59.2, 59.9], [75, 77]],
                           active=[[0, 29.0], [29.5, 59.2], [59.9, 75], [77, 90]], dur=90, level=lv)}}
    p, _ = plan("short_form", doc, media, an, window_s=30, count=1)
    op = p["ops"][0]
    assert op["ranges"] == [[us(29.5), us(59.2)]] and "start on a pause" in op["notes"]
