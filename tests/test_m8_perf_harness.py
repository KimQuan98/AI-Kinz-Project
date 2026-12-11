"""M8 S3: the arithmetic of the performance harness (tests/e2e/m8_perf.py), checked without a browser."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "e2e"))
import m8_perf  # noqa: E402


def test_nearest_rank_percentile():
    v = list(range(1, 21))                      # 1..20
    assert m8_perf.pct(v, 0.95) == 19           # ceil(0.95 × 20) = 19th value
    assert m8_perf.pct(v, 0.5) == 10
    assert m8_perf.pct([7], 0.95) == 7
    assert m8_perf.pct([], 0.95) is None
    assert m8_perf.pct([5, 1, 3], 1.0) == 5     # order of input does not matter


def test_the_generator_is_m5s():
    """Same seed and draw order as m5_timeline_perf.py: the same 2,000-item document."""
    import random
    rng = random.Random(5)
    ln = rng.uniform(3, 11)
    i0 = rng.uniform(0, 20 - ln)
    pairs = m8_perf.build_items()
    assert len(pairs) == 1000
    assert pairs[0] == {"k": 0, "start": 0, "in": int(i0 * 1e6), "out": int((i0 + ln) * 1e6)}
    assert pairs[999]["start"] == int(999 * 14.4 * 1e6)
    assert all(3e6 - 1 <= p["out"] - p["in"] <= 11e6 + 1 and p["out"] <= 20e6 for p in pairs)


def test_autosaves_pair_marks_requests_and_long_tasks():
    got = {
        "marks": [{"name": "autosave:serialise:start", "t": 100.0}, {"name": "autosave:serialise:end", "t": 101.5},
                  {"name": "autosave:serialise:start", "t": 900.0}, {"name": "autosave:serialise:end", "t": 900.4}],
        "resources": [{"start": 101.6, "dur": 120.0, "end": 221.6}, {"start": 900.5, "dur": 80.0, "end": 980.5}],
        # a task inside the first save (up to 250 ms after its response) and one long after both
        "longtasks": [{"start": 300.0, "dur": 70.0}, {"start": 2000.0, "dur": 400.0}],
    }
    a = m8_perf.autosaves(got)
    assert a["count"] == 2
    assert a["saves"][0] == {"serialise_ms": 1.5, "put_ms": 120.0, "longest_task_ms": 70.0}
    assert a["saves"][1]["longest_task_ms"] == 0
    assert a["serialise_max_ms"] == 1.5 and a["put_p95_ms"] == 120.0 and a["longest_task_ms"] == 70.0


def test_judge_compares_medians_with_the_approved_thresholds():
    med = {k: 0 for k in m8_perf.THRESHOLDS}
    med.update({"P2_p95_ms": 51.0, "P10_nodes_60s": 1000})
    res = {"medians": med, "P8_pooled": {"serialise_max_ms": 2, "longest_task_ms": 0, "put_p95_ms": 200},
           "P9_after_load": {"js_heap_used_mb": 20}, "P9_after_script": {"js_heap_used_mb": 100},
           "P9_after_soak": {"js_heap_used_mb": 121},
           "P11": {"final_edit_saved": True, "new_console_errors": [], "new_failed_requests": []}}
    g = m8_perf.judge(res)
    assert g["P2_p95_ms"]["pass"] is False          # 51 > 50
    assert g["P10_nodes_60s"]["pass"] is True       # 1000 <= 1000
    assert g["P9_soak_growth_mb"]["value"] == 21 and g["P9_soak_growth_mb"]["pass"] is True
    assert g["P9_soak_growth_pct"]["value"] == 21.0 and g["P9_soak_growth_pct"]["pass"] is False   # > 20 %
    assert g["P11_stability"]["pass"] is True
    res["P11"]["new_failed_requests"] = ["PUT /x 500"]
    assert m8_perf.judge(res)["P11_stability"]["pass"] is False
    assert m8_perf.judge(res, gated=False)["_kind"].startswith("diagnostic")


def test_thresholds_are_the_plans():
    """§9.4 (plan revision 6): the values may not change after a run (§4.0)."""
    assert m8_perf.THRESHOLDS == {
        "P1_first_paint_ms": 3000, "P1_interactive_ms": 5000, "P2_p95_ms": 50, "P2_max_ms": 100,
        "P3_steps_p95_ms": 50, "P3_fit_ms": 500, "P4_p95_ms": 33.4, "P5_max_ms": 200, "P5_count_50ms": 3,
        "P6_p95_ms": 100, "P7_p95_ms": 100, "P8_serialise_ms": 100, "P8_longest_task_ms": 200,
        "P8_put_p95_ms": 1500, "P9_heap_after_load_mb": 300, "P9_soak_growth_mb": 50, "P9_soak_growth_pct": 20,
        "P10_nodes_60s": 1000}


def test_p12_seek_gate_counts_only_seeks_verified_on_the_proxy():
    from m8_perf_large_media import SEEKS_PER_FILE, seek_gate

    def clicks(n_proxy, n_file=0, n_missing=0, ms=40.0):
        return ([{"seek_ms": ms, "proxy_verified": True}] * n_proxy + [{"seek_ms": 10.0, "proxy_verified": False}] * n_file
                + [{"seek_ms": None, "proxy_verified": False}] * n_missing)
    ok = {"a.mp4": {"per_click": clicks(20)}, "b.mp4": {"per_click": clicks(20, ms=60.0)}}
    g = seek_gate(ok)
    assert SEEKS_PER_FILE == 20 and g["pass"] and g["value"] == 60.0 and g["threshold"] == 500
    assert g["per_file_measured_on_proxy"] == {"a.mp4": "20/20", "b.mp4": "20/20"}
    # a seek on the original file is not a P12 measurement: 19/20 on the proxy fails, fast /file seeks or not
    one_file = {"a.mp4": {"per_click": clicks(19, n_file=1)}, "b.mp4": {"per_click": clicks(20)}}
    assert not seek_gate(one_file)["pass"] and seek_gate(one_file)["per_file_measured_on_proxy"]["a.mp4"] == "19/20"
    assert not seek_gate({"a.mp4": {"per_click": clicks(19, n_missing=1)}})["pass"]          # a seek not found
    assert not seek_gate({"a.mp4": {"per_click": clicks(20, ms=501.0)}})["pass"]             # over the threshold
    assert not seek_gate({"a.mp4": {"per_click": clicks(0, n_file=20)}})["pass"]             # all on /file
    assert not seek_gate({})["pass"]


def test_p12_clicks_stay_on_the_clip():
    """A ruler click past the clip's end leaves no picture to seek (the 2160p file's click 8 at seed 12 did):
    the clicks are drawn from the part of the ruler that is over the clip, inside the viewport."""
    from m8_perf_large_media import click_span
    corner = {"x": 0, "width": 200}
    ruler = {"x": 200, "width": 1400}
    assert click_span(corner, ruler, {"x": 200, "width": 1300}, 1600) == (204, 1496)     # the clip ends before the ruler
    assert click_span(corner, ruler, {"x": 200, "width": 5000}, 1600) == (204, 1596)     # wider than the view
    assert click_span(corner, ruler, {"x": 150, "width": 900}, 1600) == (204, 1046)      # starts under the corner
