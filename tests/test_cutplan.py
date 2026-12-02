"""
CutPlan v1 (PHASE3_M5_PLAN.md §2): the closed-schema validator (abuse cases)
and the single applier, against hand-computed fixtures in
tests/fixtures/cutplan/*.json. Pure: no app, no FFmpeg.

Fixture format (times in seconds unless the key ends in _us):
  media   {letter: [type, duration_s]}
  tracks  {track_id: [[id, media, start, in, out, link, transition_s?, speed?], ...]}
  cues    {caption_track_id: [[id, start, end, text], ...]};  markers [[id, at, label]]
  plan    {ripple_tracks, ops: [[op, ...args]]} → ops o_1, o_2, … ;  enabled "all" | [ids]
  keep    [[a, b], ...]  (a keep_only_ranges extraction instead of a plan)
  expect  tracks {id: [[start, in, out]]} | tracks_us, linked, cues, markers, transitions,
          dropped, duration_s, report (exact values), report_counts (list lengths)
"""
import copy
import json
from pathlib import Path

import pytest

from studio_api.video import cutplan as cp
from studio_api.video.timeline import MediaFacts, new_timeline, validate_timeline

S = 1_000_000
FIX = Path(__file__).parent / "fixtures" / "cutplan"
HEX = {k: (k.lower() * 32)[:32] if k.lower() in "abcdef" else (format(ord(k), "x") * 16)[:32] for k in "AMIBCD"}


def us(x):
    return int(round(x * S))


def build(fx):
    media = {HEX[k]: MediaFacts(t, None if t == "image" else us(d), t == "video", t in ("video", "audio"))
             for k, (t, d) in fx["media"].items()}
    doc = new_timeline(fps=tuple(fx.get("fps", (30, 1))))
    by_id = {t["id"]: t for t in doc["tracks"]}
    for tid, items in fx.get("tracks", {}).items():
        tr = by_id[tid]
        for row in items:
            iid, m, start, i0, o0, link = row[:6]
            tr_s = row[6] if len(row) > 6 else None
            speed = row[7] if len(row) > 7 else 1.0
            it = {"id": iid, "media_id": HEX[m], "link": link, "start_us": us(start), "in_us": us(i0),
                  "out_us": us(o0), "speed": speed}
            if tr_s:
                it["transition_in"] = {"type": "fade", "duration_us": us(tr_s)}
            tr["items"].append(it)
    for tid, cues in fx.get("cues", {}).items():
        by_id[tid]["cues"] = [{"id": c[0], "start_us": us(c[1]), "end_us": us(c[2]), "text": c[3]} for c in cues]
    doc["markers"] = [{"id": m[0], "at_us": us(m[1]), "label": m[2]} for m in fx.get("markers", [])]
    d, dur, _w = validate_timeline(doc, media.get)
    return d, dur, media


def make_plan(fx, base_doc):
    ops = []
    for n, o in enumerate(fx["plan"]["ops"], 1):
        kind, args = o[0], o[1:]
        op = {"id": f"o_{n}", "op": kind, "reason": "fixture", "enabled": True,
              "evidence": [{"media_id": next(iter(HEX[k] for k in fx["media"])), "track": "t_v1",
                            "source_range_s": [0, 1], "measure": "fixture"}]}
        if kind == "remove_range":
            op.update(start_us=us(args[0]), end_us=us(args[1]))
        elif kind in ("split_at", "add_marker"):
            op["at_us"] = us(args[0])
            if kind == "add_marker":
                op["label"] = args[1]
        elif kind == "add_transition":
            op.update(item=args[0], type=args[1], duration_us=us(args[2]))
        elif kind == "set_gain":
            op.update(item=args[0], gain_db=args[1])
        ops.append(op)
    return {"version": 1, "goal": "remove_silences", "sequence_id": "f" * 32, "base_revision": 1, "params": {},
            "ripple_tracks": fx["plan"]["ripple_tracks"], "ops": ops}


FIXTURES = sorted(FIX.glob("*.json"))


@pytest.mark.parametrize("path", FIXTURES, ids=[p.stem for p in FIXTURES])
def test_applier_fixture(path):
    fx = json.loads(path.read_text(encoding="utf-8"))
    base, dur, media = build(fx)
    types = {k: v.media_type for k, v in media.items()}
    if "keep" in fx:
        op = {"id": "o_1", "op": "keep_only_ranges", "ranges": [[us(a), us(b)] for a, b in fx["keep"]],
              "reason": "fixture", "enabled": True, "score": 0.5, "notes": [], "framing": [],
              "evidence": [{"media_id": next(iter(media)), "track": "t_v1", "source_range_s": [0, 1],
                            "measure": "fixture"}]}
        plan = {"version": 1, "goal": "short_form", "sequence_id": "f" * 32, "base_revision": 1, "params": {},
                "ripple_tracks": [], "ops": [op]}
        plan = cp.validate_plan(plan, base, dur, lambda m: m in media)
        out, report = cp.apply_keep_only(base, plan["ops"][0], types)
    else:
        plan = cp.validate_plan(make_plan(fx, base), base, dur, lambda m: m in media)
        enabled = [o["id"] for o in plan["ops"]] if fx["enabled"] == "all" else fx["enabled"]
        out, report = cp.apply_plan(base, plan, enabled, types)
    res, res_dur, _w = validate_timeline(out, media.get)          # every result is a valid timeline
    exp = fx["expect"]
    tracks = {t["id"]: t for t in res["tracks"]}
    for tid, rows in exp.get("tracks", {}).items():
        got = [[it["start_us"], it["in_us"], it["out_us"]] for it in tracks[tid]["items"]]
        assert got == [[us(a), us(b), us(c)] for a, b, c in rows], (tid, got)
    for tid, rows in exp.get("tracks_us", {}).items():
        assert [[it["start_us"], it["in_us"], it["out_us"]] for it in tracks[tid]["items"]] == rows
    for ta, ia, tb, ib in exp.get("linked", []):
        la, lb = tracks[ta]["items"][ia]["link"], tracks[tb]["items"][ib]["link"]
        assert la and la == lb
    links = [it["link"] for t in res["tracks"] for it in t.get("items", []) if it["link"]]
    for ln in set(links):                                          # every link group is a pair (one per kind)
        assert links.count(ln) == 2
    for tid, rows in exp.get("cues", {}).items():
        assert [[c["id"], c["start_us"], c["end_us"]] for c in tracks[tid]["cues"]] == \
               [[i, us(a), us(b)] for i, a, b in rows]
    if "markers" in exp:
        assert [[m["at_us"], m["label"]] for m in res["markers"]] == [[us(a), lab] for a, lab in exp["markers"]]
    items = {it["id"]: it for t in res["tracks"] for it in t.get("items", [])}
    for iid, has in exp.get("transitions", {}).items():
        assert (items[iid].get("transition_in") is not None) == has, iid
    dropped = {d["item"]: d["reason"] for d in report["transitions_dropped"]}
    for iid, reason in exp.get("dropped", {}).items():
        assert dropped.get(iid) == reason, dropped
    if "duration_s" in exp:
        assert res_dur == us(exp["duration_s"]), res_dur
    for k, v in exp.get("report", {}).items():
        assert report[k] == v, (k, report[k])
    for k, n in exp.get("report_counts", {}).items():
        assert len(report[k]) == n, (k, report[k])


def test_toggling_a_subset_equals_planning_only_that_subset():
    fx = json.loads((FIX / "01_disjoint_cuts_subset.json").read_text(encoding="utf-8"))
    base, dur, media = build(fx)
    types = {k: v.media_type for k, v in media.items()}
    plan = cp.validate_plan(make_plan(fx, base), base, dur, lambda m: m in media)
    a, _ = cp.apply_plan(base, plan, ["o_1", "o_3"], types)
    sub = copy.deepcopy(plan)
    sub["ops"] = [o for o in sub["ops"] if o["id"] in ("o_1", "o_3")]
    b, _ = cp.apply_plan(base, sub, ["o_3", "o_1"], types)           # order does not matter
    assert a == b


def test_mapping_is_in_base_coordinates():
    m = cp.Mapping([(10 * S, 15 * S), (20 * S, 30 * S)])
    assert [m(t * S) for t in (0, 9, 10, 12, 15, 19, 20, 25, 30, 40)] == \
           [us(x) for x in (0, 9, 10, 10, 10, 14, 15, 15, 15, 25)]
    assert m.inside(12 * S) == (10 * S, 15 * S) and m.inside(15 * S) is None
    assert m.touches(15 * S) and m.touches(10 * S) and not m.touches(16 * S)
    assert m.total == 15 * S


def test_portrait_offset_puts_the_face_in_the_middle_and_stays_covered():
    # a 1920×1080 source in a 1080×1920 cover frame is 3413 px wide: 3.16 output widths
    assert cp.portrait_offset(0.5, 1920, 1080) == 0.0
    left, right = cp.portrait_offset(0.25, 1920, 1080), cp.portrait_offset(0.75, 1920, 1080)
    assert left == pytest.approx(0.7901, abs=1e-3) and right == -left
    assert cp.portrait_offset(0.0, 1920, 1080) == pytest.approx((3413.33 / 1080 - 1) / 2, abs=1e-3)   # clamped
    assert cp.portrait_offset(0.5, 1080, 1920) == 0.0 and cp.portrait_offset(0.9, 1080, 1920) == 0.0


# ── validator abuse ────────────────────────────────────────────────────────

M_A, M_X = HEX["A"], "9" * 32


@pytest.fixture(scope="module")
def base():
    fx = {"media": {"A": ["video", 120], "M": ["audio", 120]},
          "tracks": {"t_v1": [["c_v", "A", 0, 0, 60, "l_1"]], "t_a1": [["c_a", "A", 0, 0, 60, "l_1"]],
                     "t_a2": [["c_m", "M", 0, 0, 60, None]]}}
    return build(fx)


def good():
    ev = [{"media_id": M_A, "track": "t_a1", "source_range_s": [10, 12], "measure": "silencedetect −30 dB"}]
    return {"version": 1, "goal": "remove_silences", "sequence_id": "f" * 32, "base_revision": 4,
            "params": {}, "ripple_tracks": ["t_v1", "t_a1", "t_c1"],
            "ops": [{"id": "o_1", "op": "remove_range", "start_us": 10 * S, "end_us": 12 * S, "reason": "pause",
                     "evidence": ev, "enabled": True},
                    {"id": "o_2", "op": "add_marker", "at_us": 30 * S, "label": "Scene", "reason": "cut",
                     "evidence": ev, "enabled": True}]}


def _set(path, value):
    def f(p):
        cur = p
        for k in path[:-1]:
            cur = cur[k]
        if value is _DEL:
            del cur[path[-1]]
        else:
            cur[path[-1]] = value
    return f


_DEL = object()


def _locked(p, base):
    base[0]["tracks"][1]["locked"] = True


ABUSE = [
    # structure
    ("not an object", lambda p: p.clear() or p.update({"x": 1}), "unknown field"),
    ("version 2", _set(["version"], 2), "unsupported plan version"),
    ("version true", _set(["version"], True), "unsupported plan version"),
    ("unknown goal", _set(["goal"], "make_viral"), "unknown goal"),
    ("bad sequence id", _set(["sequence_id"], "../etc"), "must be a sequence id"),
    ("revision zero", _set(["base_revision"], 0), "between"),
    ("revision float", _set(["base_revision"], 4.0), "whole number"),
    ("extra top field", _set(["shell"], "rm -rf /"), "unknown field"),
    ("missing ops", _set(["ops"], _DEL), "'ops' is required"),
    ("ops not a list", _set(["ops"], {"a": 1}), "operations"),
    ("unknown op", _set(["ops", 0, "op"], "exec"), "unknown operation"),
    ("extra op field", _set(["ops", 0, "cmd"], "ffmpeg -i"), "unknown field"),
    ("bad op id", _set(["ops", 0, "id"], "x"), "op ids"),
    ("duplicate op id", _set(["ops", 1, "id"], "o_1"), "duplicate op id"),
    ("enabled not bool", _set(["ops", 0, "enabled"], 1), "true or false"),
    # times
    ("start ≥ end", _set(["ops", 0, "start_us"], 12 * S), "at least one frame"),
    ("sub-frame range", _set(["ops", 0, "end_us"], 10 * S + 1000), "at least one frame"),
    ("negative start", _set(["ops", 0, "start_us"], -1), "between"),
    ("past the end", _set(["ops", 0, "end_us"], 61 * S), "between"),
    ("huge integer", _set(["ops", 0, "end_us"], 10 ** 30), "between"),
    ("float time", _set(["ops", 0, "start_us"], 10.5), "whole number"),
    ("NaN time", _set(["ops", 0, "start_us"], float("nan")), "whole number"),
    ("bool time", _set(["ops", 0, "start_us"], True), "whole number"),
    ("marker past end", _set(["ops", 1, "at_us"], 99 * S), "between"),
    # text
    ("reason with control char", _set(["ops", 0, "reason"], "a\x1b[31mb"), "control characters"),
    ("reason with newline", _set(["ops", 0, "reason"], "a\nb"), "control characters"),
    ("reason too long", _set(["ops", 0, "reason"], "x" * 301), "characters"),
    ("empty reason", _set(["ops", 0, "reason"], "  "), "characters"),
    ("label with bidi override", _set(["ops", 1, "label"], "abc‮def"), "control characters"),
    ("label too long", _set(["ops", 1, "label"], "x" * 81), "characters"),
    ("reason not text", _set(["ops", 0, "reason"], ["a"]), "must be text"),
    # evidence
    ("no evidence", _set(["ops", 0, "evidence"], []), "entries"),
    ("evidence not a list", _set(["ops", 0, "evidence"], {"media_id": M_A}), "entries"),
    ("foreign media", _set(["ops", 0, "evidence", 0, "media_id"], M_X), "media item used in this sequence"),
    ("media id path", _set(["ops", 0, "evidence", 0, "media_id"], "../../secret"), "media item"),
    ("unknown evidence track", _set(["ops", 0, "evidence", 0, "track"], "t_zz"), "unknown track"),
    ("evidence range reversed", _set(["ops", 0, "evidence", 0, "source_range_s"], [5, 4]), "end before start"),
    ("evidence range NaN", _set(["ops", 0, "evidence", 0, "source_range_s"], [float("inf"), 4]), "number"),
    ("evidence extra field", _set(["ops", 0, "evidence", 0, "url"], "http://x"), "unknown field"),
    ("too much evidence", _set(["ops", 0, "evidence"], [{"media_id": M_A, "track": "t_a1",
                                                       "source_range_s": [0, 1], "measure": "m"}] * 65), "entries"),
    # tracks
    ("unknown ripple track", _set(["ripple_tracks"], ["t_v1", "t_zz"]), "unknown track"),
    ("duplicate ripple track", _set(["ripple_tracks"], ["t_v1", "t_v1", "t_a1"]), "duplicate track"),
    ("caption-only list", _set(["ripple_tracks"], ["t_c1"]), "at least one video or audio track"),
    ("empty list with a cut", _set(["ripple_tracks"], []), "at least one video or audio track"),
    ("link split across tracks", _set(["ripple_tracks"], ["t_v1"]), "out of sync"),
    ("ripple not a list", _set(["ripple_tracks"], "t_v1"), "list of track ids"),
    # params
    ("unknown param", _set(["params"], {"exec": "x"}), "unknown parameter"),
    ("threshold too low", _set(["params"], {"threshold_db": -61}), "whole number from -60"),
    ("threshold too high", _set(["params"], {"threshold_db": -19}), "whole number from -60"),
    ("min pause below detection", _set(["params"], {"min_pause_s": 0.3}), "from 0.5"),
    ("padding ≥ half pause", _set(["params"], {"min_pause_s": 1.0, "padding_s": 0.5}), "half the minimum"),
    ("bad source", _set(["params"], {"source": "transcript"}), "must be one of"),
    ("params not object", _set(["params"], [1]), "must be an object"),
    # ops on items
    ("gain on video", lambda p: p["ops"].append({"id": "o_9", "op": "set_gain", "item": "c_v", "gain_db": 3,
                                                 "reason": "r", "evidence": p["ops"][0]["evidence"], "enabled": True}),
     "gain applies to audio"),
    ("gain out of range", lambda p: p["ops"].append({"id": "o_9", "op": "set_gain", "item": "c_a", "gain_db": 99,
                                                     "reason": "r", "evidence": p["ops"][0]["evidence"],
                                                     "enabled": True}), "between"),
    ("unknown item", lambda p: p["ops"].append({"id": "o_9", "op": "set_gain", "item": "c_nope", "gain_db": 1,
                                                "reason": "r", "evidence": p["ops"][0]["evidence"], "enabled": True}),
     "clip of the base revision"),
    ("unknown transition", lambda p: p["ops"].append({"id": "o_9", "op": "add_transition", "item": "c_v",
                                                      "type": "explode", "duration_us": S, "reason": "r",
                                                      "evidence": p["ops"][0]["evidence"], "enabled": True}),
     "must be one of"),
    ("transition too long", lambda p: p["ops"].append({"id": "o_9", "op": "add_transition", "item": "c_v",
                                                       "type": "fade", "duration_us": 11 * S, "reason": "r",
                                                       "evidence": p["ops"][0]["evidence"], "enabled": True}),
     "between"),
    # combinations
    ("overlapping removals", lambda p: p["ops"].append({"id": "o_9", "op": "remove_range", "start_us": 11 * S,
                                                        "end_us": 14 * S, "reason": "r",
                                                        "evidence": p["ops"][0]["evidence"], "enabled": True}),
     "overlap"),
    ("keep_only mixed with cuts", lambda p: p["ops"].append({"id": "o_9", "op": "keep_only_ranges",
                                                             "ranges": [[0, 20 * S]], "reason": "r",
                                                             "evidence": p["ops"][0]["evidence"], "enabled": True}),
     "cannot be combined"),
    ("too many ops", lambda p: p.update(ops=[dict(p["ops"][1], id=f"o_{i}") for i in range(2001)]),
     "at most 2000"),
]


@pytest.mark.parametrize("name,mutate,needle", ABUSE, ids=[a[0] for a in ABUSE])
def test_validator_rejects(base, name, mutate, needle):
    doc, dur, media = base
    p = good()
    mutate(p)
    with pytest.raises(cp.PlanError) as e:
        cp.validate_plan(p, doc, dur, lambda m: m in media)
    assert needle in str(e.value), str(e.value)


KEEP_ABUSE = [
    ("unsorted ranges", [[20 * S, 30 * S], [0, 10 * S]], "sorted"),
    ("overlapping ranges", [[0, 20 * S], [10 * S, 30 * S]], "sorted"),
    ("range not a pair", [[0, 10 * S, 20 * S]], "start_us, end_us"),
    ("sub-frame kept range", [[0, 1000]], "at least one frame"),
    ("no ranges", [], "ranges"),
]


@pytest.mark.parametrize("name,ranges,needle", KEEP_ABUSE, ids=[a[0] for a in KEEP_ABUSE])
def test_keep_only_ranges_rejects(base, name, ranges, needle):
    doc, dur, media = base
    p = good()
    p["goal"] = "short_form"
    p["ops"] = [{"id": "o_1", "op": "keep_only_ranges", "ranges": ranges, "reason": "r", "enabled": True,
                 "evidence": good()["ops"][0]["evidence"]}]
    with pytest.raises(cp.PlanError) as e:
        cp.validate_plan(p, doc, dur, lambda m: m in media)
    assert needle in str(e.value)


def test_locked_track_is_refused_not_narrowed(base):
    doc, dur, media = base
    locked = copy.deepcopy(doc)
    locked["tracks"][1]["locked"] = True
    with pytest.raises(cp.PlanError) as e:
        cp.validate_plan(good(), locked, dur, lambda m: m in media)
    assert e.value.code == "track_locked" and "locked" in e.value.message


def test_plan_for_another_sequence_or_revision_is_refused(base):
    doc, dur, media = base
    with pytest.raises(cp.PlanError):
        cp.validate_plan(good(), doc, dur, lambda m: m in media, sequence_id="e" * 32)
    with pytest.raises(cp.PlanError) as e:
        cp.validate_plan(good(), doc, dur, lambda m: m in media, base_revision=5)
    assert e.value.code == "stale"


def test_shell_and_path_strings_stay_inert_text(base):
    doc, dur, media = base
    p = good()
    p["ops"][0]["reason"] = "$(rm -rf /); `id` > /etc/passwd ../../x [in]scale=1:1[out]"
    p["ops"][1]["label"] = "%(ffmpeg)s ; drop table"
    out = cp.validate_plan(p, doc, dur, lambda m: m in media)
    assert out["ops"][0]["reason"].startswith("$(rm")              # kept verbatim as data, never interpreted


def test_oversized_plan_json_is_refused(base):
    doc, dur, media = base
    with pytest.raises(cp.PlanError):
        cp.validate_plan("x" * (cp.LIMITS["plan_bytes"] + 1), doc, dur, lambda m: m in media)
    with pytest.raises(cp.PlanError):
        cp.validate_plan("{not json", doc, dur, lambda m: m in media)


def test_enabled_ids_are_checked(base):
    doc, dur, media = base
    p = cp.validate_plan(good(), doc, dur, lambda m: m in media)
    for bad, code in (([], "nothing_enabled"), (None, "nothing_enabled"), (["o_9"], "invalid_plan"),
                      (["o_1", "o_1"], "invalid_plan"), ([1], "invalid_plan")):
        with pytest.raises(cp.PlanError) as e:
            cp.check_enabled(p, bad)
        assert e.value.code == code
    assert cp.check_enabled(p, ["o_2", "o_1"]) == ["o_2", "o_1"]


def test_short_form_plans_are_not_applied_to_the_source(base):
    doc, dur, media = base
    p = good()
    p["goal"] = "short_form"
    p["ops"] = [{"id": "o_1", "op": "keep_only_ranges", "ranges": [[0, 20 * S]], "reason": "r", "enabled": True,
                 "evidence": good()["ops"][0]["evidence"]}]
    p = cp.validate_plan(p, doc, dur, lambda m: m in media)
    with pytest.raises(cp.PlanError) as e:
        cp.apply_plan(doc, p, ["o_1"], {})
    assert e.value.code == "not_applicable"


def test_set_gain_applies_to_every_piece_of_a_split_clip(base):
    doc, dur, media = base
    p = good()
    p["ops"].append({"id": "o_3", "op": "set_gain", "item": "c_a", "gain_db": -6.0, "reason": "r",
                     "evidence": p["ops"][0]["evidence"], "enabled": True})
    p = cp.validate_plan(p, doc, dur, lambda m: m in media)
    out, rep = cp.apply_plan(doc, p, ["o_1", "o_3"], {k: v.media_type for k, v in media.items()})
    a1 = next(t for t in out["tracks"] if t["id"] == "t_a1")["items"]
    assert len(a1) == 2 and all(it["gain_db"] == -6.0 for it in a1)


def test_fades_follow_the_clip_edges(base):
    doc, dur, media = base
    d = copy.deepcopy(doc)
    a = next(t for t in d["tracks"] if t["id"] == "t_a1")["items"][0]
    a["fade_in_us"], a["fade_out_us"] = S, 2 * S
    p = cp.validate_plan(good(), d, dur, lambda m: m in media)
    out, _ = cp.apply_plan(d, p, ["o_1"], {k: v.media_type for k, v in media.items()})
    first, second = next(t for t in out["tracks"] if t["id"] == "t_a1")["items"]
    assert (first["fade_in_us"], first["fade_out_us"]) == (S, 0)
    assert (second["fade_in_us"], second["fade_out_us"]) == (0, 2 * S)


def test_still_images_keep_in_point_zero():
    fx = {"media": {"I": ["image", None], "A": ["video", 60]},
          "tracks": {"t_v1": [["c_i", "I", 0, 0, 20, None]], "t_a1": [["c_a", "A", 0, 0, 20, None]]}}
    doc, dur, media = build(fx)
    plan = {"version": 1, "goal": "remove_silences", "sequence_id": "f" * 32, "base_revision": 1, "params": {},
            "ripple_tracks": ["t_v1", "t_a1"],
            "ops": [{"id": "o_1", "op": "remove_range", "start_us": 5 * S, "end_us": 8 * S, "reason": "r",
                     "enabled": True, "evidence": [{"media_id": HEX["A"], "track": "t_a1",
                                                    "source_range_s": [5, 8], "measure": "m"}]}]}
    plan = cp.validate_plan(plan, doc, dur, lambda m: m in media)
    out, _ = cp.apply_plan(doc, plan, ["o_1"], {k: v.media_type for k, v in media.items()})
    res, _d, _w = validate_timeline(out, media.get)
    img = next(t for t in res["tracks"] if t["id"] == "t_v1")["items"]
    assert [(i["start_us"], i["in_us"], i["out_us"]) for i in img] == [(0, 0, 5 * S), (5 * S, 0, 12 * S)]
