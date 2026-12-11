"""
M8 S3 timeline performance (PHASE3_M8_PLAN.md §9; checklist G1–G11, G13). Not part of pytest.

Sequence (§9.1): M5's generator, unchanged: seed 5, 4 hours, 2,000 items = 1,000 video clips and
1,000 linked audio clips (clip k starts at k × 14.4 s; lengths uniform 3–11 s) over 4 prepared
videolib media, made through the API. --shape layers spreads the same 2,000 items over 4 video and
4 audio tracks (pair k on video track k mod 4 and audio track k mod 4): the many-layers diagnostic
(G13). A second, one-clip sequence ("Other") is opened before every timed open.

Environment (§9.2): Edge, 1600 × 1000 viewport, device scale factor 1. Headed is the gate;
--headless is recorded for comparison with M5. One warm-up run, then 3 runs; the median of the three
per-run values is judged. Every raw sample is in the JSON.

Instrumentation (§9.3): tests/e2e/m8_perf_instrument.js, injected with add_init_script (its SHA-256
is recorded). Continuous inputs: input-to-visual-update latency per wheel/pointermove event. Discrete
inputs: Event Timing (input to next paint; an event below the 16 ms threshold counts as <= 16 ms)
and input-to-final-state (the last change of the watched value within the wait); the threshold
applies to the longer of the two. App marks (Q15): tl:clips-drawn (P1), autosave:serialise:start/end
(P8). Memory (P9): CDP HeapProfiler.collectGarbage, then Performance.getMetrics JSHeapUsedSize.

One run, in order:
  P1   open: from "Other", click the sequence -> tl:clips-drawn + the next frame (first paint); then
       ArrowRight -> the playhead drawn (interactive, an upper bound: it includes the harness noticing
       the mark). Opened twice: into the Zoom to Fit view (diagnostic, worst case) and into the 60 s
       view (gated); the view is the sequence's stored view, written before the click.
  P10  DOM nodes under .tl-grid at the 60 s view.
  P2   60 Shift+wheel steps of 400 px, 16 ms apart (pointer at x = 800); P4 rAF intervals and P5 long
       tasks over the same steps. Then plain wheel through the tracks when the tracks overflow: 40
       wheels alternating down and up by min(100 px, the overflow), so each one can move the scroller
       (the overflow and step are recorded); otherwise recorded as not applicable. A wheel that meets
       the scroll limit is counted at_limit by the probe, never charged to a later change. P10 again
       after scrolling.
  P3   20 Ctrl+wheel steps (10 in, 10 out); "=" and "-" 3 times each; P5 over the wheel steps.
  P6   10 clip clicks and 10 Enter presses on focused clips (selection + inspector).
  P7   a drag of one clip (a 10 px start, then 12 moves of +2 px and 10 of -2 px, 16 ms apart; then
       the drop); 10 nudges (. and , alternately); 4 Out-field trims (Enter); 4 undo; 4 redo.
  P8   every autosave in the run: serialisation (marks), the longest task from serialisation start to
       250 ms after the PUT's response, the PUT round trip (Resource Timing).
  P3   Zoom to Fit (Event Timing + final state); P10 at the fit view (recorded).
After the runs: an uninstrumented scroll run (frames and long tasks only) for the instrumentation
overhead (X12); P9 after the script; the soak (P11; --soak seconds, default 600 headed, 0 headless):
scroll, zoom, select, nudge and undo in a loop, then one edit saved with the Save button; P9 after.

Usage: .venv\\Scripts\\python tests\\e2e\\m8_perf.py [--headless] [--shape primary|layers] [--soak S]
Writes docs/screenshots/phase3/m8-perf-{headed,headless,8track}.json.
"""
import argparse
import hashlib
import json
import math
import os
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
INSTRUMENT = Path(__file__).with_name("m8_perf_instrument.js")
PORT = 5083
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
SEED = 5
BIG = "Four hours"
OTHER = "Other"
MEDIA = ("clean", "scenes", "long_silence", "shaky")

THRESHOLDS = {   # §9.4, approved with plan revision 6; not changed after a run (§4.0)
    "P1_first_paint_ms": 3000, "P1_interactive_ms": 5000,
    "P2_p95_ms": 50, "P2_max_ms": 100,
    "P3_steps_p95_ms": 50, "P3_fit_ms": 500,
    "P4_p95_ms": 33.4,
    "P5_max_ms": 200, "P5_count_50ms": 3,
    "P6_p95_ms": 100, "P7_p95_ms": 100,
    "P8_serialise_ms": 100, "P8_longest_task_ms": 200, "P8_put_p95_ms": 1500,
    "P9_heap_after_load_mb": 300, "P9_soak_growth_mb": 50, "P9_soak_growth_pct": 20,
    "P10_nodes_60s": 1000,
}


# ── statistics ──
def pct(values, p):
    """Nearest-rank percentile (the smallest value with at least p of the samples at or below it)."""
    v = sorted(values)
    if not v:
        return None
    return v[max(0, math.ceil(p * len(v)) - 1)]


def summary(values):
    if not values:
        return {"n": 0}
    return {"n": len(values), "p50": round(pct(values, 0.5), 1), "p95": round(pct(values, 0.95), 1),
            "max": round(max(values), 1)}


def median_of(runs, path):
    vals = []
    for r in runs:
        v = r
        for k in path:
            v = v.get(k) if isinstance(v, dict) else None
        if v is not None:
            vals.append(v)
    return round(statistics.median(vals), 1) if vals else None


# ── environment ──
def wait_up(url, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url + "/login", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("server did not start")


def register(page, name):
    page.goto(f"{BASE}/register"); page.wait_for_timeout(1500)
    page.fill("input[name=username]", name); page.fill("input[name=email]", f"{name}@example.test")
    page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
    page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(800)
    page.goto(f"{BASE}/login"); page.wait_for_timeout(1500)
    page.fill("input[name=identifier]", name); page.fill("input[name=password]", "secret123")
    page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")
    token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
    return {"X-CSRFToken": token, "Origin": BASE}


def machine():
    info = {"os": platform.platform(), "python": platform.python_version()}
    ps = ("(Get-CimInstance Win32_Processor | Select-Object -First 1).Name; "
          "(Get-CimInstance Win32_Processor | Measure-Object NumberOfLogicalProcessors -Sum).Sum; "
          "[math]::Round((Get-CimInstance Win32_OperatingSystem).TotalVisibleMemorySize/1MB,1); "
          "(Get-CimInstance Win32_VideoController | Select-Object -First 1).Name; "
          "(Get-ItemProperty 'HKCU:/Control Panel/Desktop/WindowMetrics' -ErrorAction SilentlyContinue).AppliedDPI")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=60).stdout.split("\n")
        info.update(cpu=out[0].strip(), threads=out[1].strip(), ram_gb=out[2].strip(), gpu=out[3].strip(),
                    windows_applied_dpi=out[4].strip() or None)
    except Exception as exc:  # noqa: BLE001
        info["machine_error"] = str(exc)
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()  # noqa: E731
    info["commit"] = git("rev-parse", "--short", "HEAD")
    info["uncommitted_frontend_or_harness"] = bool(git("status", "--porcelain", "frontend/src", "tests/e2e"))
    return info


# ── the sequences ──
def build_items():
    """M5's generator (m5_timeline_perf.py), unchanged: the same seed and draw order."""
    rng = random.Random(SEED)
    pairs = []
    for k in range(1000):
        ln = rng.uniform(3, 11)
        i0 = rng.uniform(0, 20 - ln)
        pairs.append({"k": k, "start": int(k * 14.4 * S), "in": int(i0 * S), "out": int((i0 + ln) * S)})
    return pairs


def make_sequences(page, hdr, proj, mids, shape):
    pairs = build_items()
    s = page.request.post(f"{BASE}/api/v2/projects/{proj}/sequences", headers=hdr, data={"name": BIG}).json()
    tl = s["timeline"]
    tracks = {t["id"]: t for t in tl["tracks"]}
    if shape == "layers":
        vids = ["t_v1", "t_v2", "t_v3", "t_v4"]
        auds = ["t_a1", "t_a2", "t_a3", "t_a4"]
        extra_v = [{"id": f"t_v{i}", "kind": "video", "name": f"Video {i}", "items": []} for i in (2, 3, 4)]
        extra_a = [{"id": f"t_a{i}", "kind": "audio", "name": f"Audio {i}", "role": "dialogue", "items": []}
                   for i in (3, 4)]
        v_at = [i for i, t in enumerate(tl["tracks"]) if t["kind"] == "video"][-1] + 1
        tl["tracks"][v_at:v_at] = extra_v
        a_at = [i for i, t in enumerate(tl["tracks"]) if t["kind"] == "audio"][-1] + 1
        tl["tracks"][a_at:a_at] = extra_a
        tracks = {t["id"]: t for t in tl["tracks"]}
    else:
        vids, auds = ["t_v1"], ["t_a1"]
    for p in pairs:
        k = p["k"]
        common = {"media_id": mids[k % 4], "link": f"l_{k}", "start_us": p["start"], "in_us": p["in"],
                  "out_us": p["out"], "speed": 1}
        tracks[vids[k % len(vids)]]["items"].append({**common, "id": f"c_v{k}"})
        tracks[auds[k % len(auds)]]["items"].append({**common, "id": f"c_a{k}"})
    body = {"base_revision": 1, "timeline": tl, "reason": "manual"}
    r = page.request.put(f"{BASE}/api/v2/sequences/{s['sequence']['id']}/timeline", headers=hdr, data=body)
    assert r.ok, r.text()[:300]
    doc_bytes = len(json.dumps(tl, separators=(",", ":")).encode())
    o = page.request.post(f"{BASE}/api/v2/projects/{proj}/sequences", headers=hdr, data={"name": OTHER}).json()
    otl = o["timeline"]
    next(t for t in otl["tracks"] if t["id"] == "t_v1")["items"] = [
        {"id": "c_o0", "media_id": mids[0], "link": None, "start_us": 0, "in_us": 0, "out_us": 5 * S, "speed": 1}]
    assert page.request.put(f"{BASE}/api/v2/sequences/{o['sequence']['id']}/timeline", headers=hdr,
                            data={"base_revision": 1, "timeline": otl, "reason": "manual"}).ok
    return s["sequence"]["id"], o["sequence"]["id"], {
        "shape": shape, "items": 2000, "video_tracks": len(vids), "audio_tracks": len(auds), "seed": SEED,
        "duration_s": round((999 * 14.4 * S + max(p["out"] - p["in"] for p in pairs[-1:])) / S, 1),
        "doc_bytes_compact_json": doc_bytes, "doc_limit_bytes": 2 * 1024 * 1024}


# ── measurement helpers ──
class Harness:
    def __init__(self, page, cdp, big, other, view_w):
        self.page, self.cdp, self.big, self.other, self.view_w = page, cdp, big, other, view_w

    def now(self):
        return self.page.evaluate("() => performance.now()")

    def arm(self, label, sig, types, arg=None, key=None):
        return self.page.evaluate("(s) => window.__m8.arm(s)",
                                  {"label": label, "sig": sig, "types": types, "arg": arg, "key": key})

    def disarm(self):
        self.page.wait_for_timeout(50)            # the last rAF callbacks
        return self.page.evaluate("() => window.__m8.disarm()")

    def since(self, t):
        return self.page.evaluate("(t) => window.__m8.since(t)", t)

    def heap_mb(self):
        self.cdp.send("HeapProfiler.collectGarbage")
        self.page.wait_for_timeout(300)
        self.cdp.send("HeapProfiler.collectGarbage")
        m = {x["name"]: x["value"] for x in self.cdp.send("Performance.getMetrics")["metrics"]}
        pm = self.page.evaluate("() => performance.memory ? performance.memory.usedJSHeapSize : null")
        return {"performance_memory_used_mb": round(pm / 2 ** 20, 1) if pm else None,"js_heap_used_mb": round(m["JSHeapUsedSize"] / 2 ** 20, 1),
                "js_heap_total_mb": round(m["JSHeapTotalSize"] / 2 ** 20, 1),
                "dom_nodes": int(m.get("Nodes", 0)), "listeners": int(m.get("JSEventListeners", 0))}

    def idle(self, seconds=5):
        """Diagnostic (S3 finding): nothing is pressed for `seconds`, playback paused. Media seeks counted by the
        instrument, and the main thread's busy time from CDP (TaskDuration, ScriptDuration deltas)."""
        def metrics():
            return {x["name"]: x["value"] for x in self.cdp.send("Performance.getMetrics")["metrics"]}
        c0, m0 = self.page.evaluate("() => ({ ...window.__m8.seekCount })"), metrics()
        self.page.wait_for_timeout(int(seconds * 1000))
        c1, m1 = self.page.evaluate("() => ({ ...window.__m8.seekCount })"), metrics()
        return {"seconds": seconds,
                "seeking_per_s": round((c1["seeking"] - c0["seeking"]) / seconds, 1),
                "seeked_per_s": round((c1["seeked"] - c0["seeked"]) / seconds, 1),
                "main_thread_busy_pct": round(100 * (m1["TaskDuration"] - m0["TaskDuration"]) / seconds, 1),
                "script_pct": round(100 * (m1["ScriptDuration"] - m0["ScriptDuration"]) / seconds, 1)}

    def nodes(self):
        return self.page.evaluate("() => document.querySelectorAll('.tl-grid *').length")

    def visible(self):
        return self.page.evaluate("() => ({ state: document.visibilityState, focus: document.hasFocus() })")

    def point(self):
        box = self.page.locator(".tl-scroll").bounding_box()
        return box["x"] + 800, box["y"] + 120

    def set_view(self, pps):
        self.page.evaluate("([k, v]) => localStorage.setItem(k, JSON.stringify(v))",
                           [f"aikinz.video.view.{self.big}", {"pps": pps, "scrollLeft": 0, "scrollTop": 0}])

    def open_other(self):
        self.page.locator(".seq-item", has_text=OTHER).click()
        self.page.wait_for_function("() => document.querySelector('[data-clip=\"c_o0\"]')", timeout=30000)
        self.page.wait_for_timeout(400)

    def wait_saved(self, timeout=30000):
        self.page.wait_for_function(
            "() => { const s = document.querySelector('.save-state'); return s && s.textContent.includes('Saved') }",
            timeout=timeout)

    # P1
    def open_big(self, pps):
        self.open_other()
        self.set_view(pps)
        t0 = self.now()
        self.page.evaluate("() => window.__m8.ringStart()")
        self.page.locator(".seq-item", has_text=BIG).click()
        self.page.wait_for_function(
            "([t0, sid]) => window.__m8.marks.some((m) => m.name === 'tl:clips-drawn' && m.t >= t0 "
            "&& m.detail && m.detail.sequenceId === sid)", arg=[t0, self.big], timeout=60000, polling=10)
        self.arm("P1 interactive", "playhead", ["keydown"], key="ArrowRight")
        self.page.keyboard.press("ArrowRight")
        self.page.wait_for_timeout(500)
        inter = self.disarm()
        self.page.wait_for_timeout(1500)
        self.page.evaluate("() => window.__m8.ringStop()")
        got = self.since(t0)
        click = next(c for c in got["clicks"] if BIG in c["text"])
        mark = next(m for m in got["marks"] if m["name"] == "tl:clips-drawn")
        frame = self.page.evaluate("(t) => window.__m8.firstFrameAfter(t)", mark["t"])
        ok = bool(inter["results"])
        return {"view_pps": round(pps, 4), "click_t": click["t"], "mark_t": mark["t"],
                "clips_drawn_ms": round(mark["t"] - click["t"], 1),
                "first_paint_ms": round(frame + self.page.evaluate("() => window.__m8.FRAME") - click["t"], 1),
                "interactive_ms": round(inter["results"][-1]["tv"] - click["t"], 1) if ok else None,
                "interactive_key_answered": ok,
                "longtasks": [round(x["dur"]) for x in got["longtasks"]],
                "loafs": got["loafs"][:6]}

    # discrete input helper: arm, act, wait, disarm; latency = last update's t_vis − the input's t_in
    def discrete(self, label, sig, types, act, arg=None, key=None, wait=400):
        t0 = self.now()
        self.arm(label, sig, types, arg=arg, key=key)
        act()
        self.page.wait_for_timeout(wait)
        rec = self.disarm()
        tin = rec["inputs"][0]["t"] if rec["inputs"] else None
        final = (rec["updates"][-1]["tv"] - tin) if (rec["updates"] and tin is not None
                                                    and rec["updates"][-1]["tv"]) else None
        # Event Timing: the longest entry of this interaction (its events start within 300 ms of the input)
        ev = [e for e in self.since(t0)["events"] if tin is not None and abs(e["start"] - tin) <= 300]
        paint = max((e["dur"] for e in ev), default=None)
        return {"label": label, "final_ms": round(final, 1) if final is not None else None,
                "event_timing_ms": round(paint, 1) if paint is not None else "<=16",
                "value_ms": round(max(final or 0, paint or 16), 1) if final is not None else None,
                "updates": len(rec["updates"]), "inputs": len(rec["inputs"])}

    def stream(self, label, sig, types, act, arg=None, frames=False):
        t0 = self.now()
        if frames:
            self.page.evaluate("() => window.__m8.framesStart()")
        self.arm(label, sig, types, arg=arg)
        act()
        self.page.wait_for_timeout(300)
        rec = self.disarm()
        ft = self.page.evaluate("() => window.__m8.framesStop()") if frames else None
        got = self.since(t0)
        lat = [r["lat"] for r in rec["results"]]
        lt = [x["dur"] for x in got["longtasks"]]
        out = {"label": label, "inputs": len(rec["inputs"]), "answered": len(lat), "unanswered": rec["unanswered"],
               "at_limit": rec.get("at_limit", 0),
               "latency_ms": summary(lat), "longtasks_ms": [round(x) for x in lt],
               "longtasks_50": sum(1 for x in lt if x >= 50), "longtask_max_ms": round(max(lt), 1) if lt else 0,
               "loafs": got["loafs"][:6], "raw_latency_ms": [round(x, 1) for x in lat]}
        if frames:
            out["frames"] = summary(ft[1:])
            out["raw_frames_ms"] = [round(x, 2) for x in ft[1:]]
        # diagnostic: the first change to the timeline's elements after each input (virtualised redraw)
        ct = rec["childTimes"]
        redraw = []
        for inp in rec["inputs"]:
            nxt = next((c for c in ct if c >= inp["t"]), None)
            if nxt is not None and nxt - inp["t"] <= 250:
                redraw.append(nxt - inp["t"])
        out["redraw_after_input_ms"] = summary(redraw)
        return out

    def visible_clips(self, kind="video", n=10):
        return self.page.evaluate("""([kind, n]) => {
          const sc = document.querySelector('.tl-scroll').getBoundingClientRect()
          const head = document.querySelector('.tl-corner').getBoundingClientRect().right
          return [...document.querySelectorAll('.tl-clip.' + kind)].filter((e) => {
            const r = e.getBoundingClientRect(); return r.left > head + 4 && r.right < sc.right - 4 && r.width >= 30
          }).slice(0, n).map((e) => e.dataset.clip) }""", [kind, n])

    # one measured run
    def run(self, shape):
        page = self.page
        r = {"visible_start": self.visible()}
        r["P1_fit"] = self.open_big(self.fit_pps)
        r["P1"] = self.open_big(self.view_w / 60)
        page.wait_for_timeout(800)
        r["P10_nodes_60s"] = self.nodes()
        t_run = self.now()
        x, y = self.point()
        page.mouse.move(x, y)

        def shift_scroll():
            page.keyboard.down("Shift")
            for _ in range(60):
                page.mouse.wheel(0, 400)
                page.wait_for_timeout(16)
            page.keyboard.up("Shift")
        r["P2"] = self.stream("P2 Shift+wheel", "scrollX", ["wheel"], shift_scroll, frames=True)
        r["P10_nodes_after_scroll"] = self.nodes()
        overflow = page.evaluate("() => { const e = document.querySelector('.tl-scroll'); "
                                 "return e.scrollHeight - e.clientHeight }")
        if overflow > 0:
            step = min(100, overflow)       # within the overflow, so every wheel can move the scroller

            def v_scroll():
                for i in range(40):
                    page.mouse.wheel(0, step if i % 2 == 0 else -step)
                    page.wait_for_timeout(16)
            r["P2_tracks"] = self.stream("P2 wheel through tracks", "scrollY", ["wheel"], v_scroll)
            r["P2_tracks"].update({"overflow_px": overflow, "step_px": step})
        else:
            r["P2_tracks"] = {"not_applicable": f"the tracks fit the timeline (overflow {overflow} px)"}

        def ctrl_zoom():
            page.keyboard.down("Control")
            for i in range(20):
                page.mouse.wheel(0, -100 if i < 10 else 100)
                page.wait_for_timeout(16)
            page.keyboard.up("Control")
        r["P3_wheel"] = self.stream("P3 Ctrl+wheel", "zoom", ["wheel"], ctrl_zoom)
        keys = []
        page.evaluate("() => document.activeElement && document.activeElement.blur()")
        for k in ["=", "-"] * 3:
            keys.append(self.discrete(f"P3 key {k}", "zoom", ["keydown"], lambda k=k: page.keyboard.press(k), key=k))
        r["P3_keys"] = keys

        # P6 selection
        page.keyboard.press("Escape")
        clips = self.visible_clips()
        order = [clips[i % len(clips)] for i in range(10)]     # consecutive clicks are on different clips
        sel = []
        for cid in order:
            loc = page.locator(f'[data-clip="{cid}"]')
            sel.append(self.discrete(f"P6 click {cid}", "selection", ["click"], lambda loc=loc: loc.click()))
        for cid in order:
            loc = page.locator(f'[data-clip="{cid}"]')
            loc.focus()
            sel.append(self.discrete(f"P6 Enter {cid}", "selection", ["keydown"],
                                     lambda: page.keyboard.press("Enter"), key="Enter"))
        r["P6"] = sel

        # P7 edits on one clip. Field trims first: a drag selects the linked partner too, and the
        # inspector shows the time fields only for one selected clip.
        page.keyboard.press("Escape")
        cid = self.visible_clips(n=3)[1]
        loc = page.locator(f'[data-clip="{cid}"]')
        loc.click()
        page.wait_for_timeout(300)
        edits = {"selected_before_trim": page.evaluate(
            "() => [...document.querySelectorAll('.tl-clip.selected')].map((e) => e.dataset.clip)")}
        out_field = page.locator(".ci-times .ci-field input").nth(2)
        trims = []
        for i in range(4):
            cur = out_field.input_value()
            target = ["-0.5", "+0.5"][i % 2]
            out_field.click()
            out_field.fill(self._shift_tc(cur, target))
            trims.append(self.discrete(f"P7 trim {target}", "clip", ["keydown"],
                                       lambda: page.keyboard.press("Enter"), arg=cid, key="Enter"))
        edits["trim"] = trims
        loc.focus()
        nud = []
        for k in [".", ","] * 4 + [".", "."]:           # net +2 frames, so undoing the nudges shows a change
            nud.append(self.discrete(f"P7 nudge {k}", "clip", ["keydown"], lambda k=k: page.keyboard.press(k),
                                     arg=cid, key=k))
        edits["nudge"] = nud
        edits["undo"] = [self.discrete("P7 undo", "clip", ["keydown"], lambda: page.keyboard.press("Control+z"),
                                       arg=cid, key="z") for _ in range(4)]
        edits["redo"] = [self.discrete("P7 redo", "clip", ["keydown"],
                                       lambda: page.keyboard.press("Control+Shift+z"), arg=cid, key="z")
                         for _ in range(4)]
        b = loc.bounding_box()
        cx, cy = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        page.mouse.move(cx, cy)
        page.mouse.down()
        page.mouse.move(cx + 10, cy)
        page.wait_for_timeout(100)
        moves = [2] * 12 + [-2] * 10
        pos = {"x": cx + 10}

        def drag():
            for d in moves:
                pos["x"] += d
                page.mouse.move(pos["x"], cy)
                page.wait_for_timeout(16)
        edits["drag_moves"] = self.stream("P7 drag", "clip", ["pointermove"], drag, arg=cid)
        edits["drop"] = self.discrete("P7 drop", "drop", ["pointerup"], lambda: page.mouse.up(), arg=cid, wait=600)
        r["P7"] = edits
        page.wait_for_timeout(2500)                 # the last edit's autosave
        try:
            self.wait_saved()
        except Exception:  # noqa: BLE001
            r["autosave_not_saved"] = True

        # P3 Zoom to Fit, last (the next run reopens into the 60 s view)
        fit_btn = page.get_by_role("button", name="Zoom to fit")
        r["P3_fit"] = self.discrete("P3 Zoom to Fit", "zoom", ["click"], lambda: fit_btn.click(), wait=1200)
        page.wait_for_timeout(500)
        r["P10_nodes_fit"] = self.nodes()

        # P8 from everything recorded during the run
        got = self.since(t_run)
        r["P8"] = autosaves(got)
        r["visible_end"] = self.visible()
        return r

    @staticmethod
    def _shift_tc(tc, delta):
        """Return the Out timecode moved by ±0.5 s, typed as seconds (the field accepts seconds)."""
        parts = tc.split(":")
        h, m, s, f = (int(p) for p in parts) if len(parts) == 4 else (0, *(int(p) for p in parts))
        secs = h * 3600 + m * 60 + s + f / 30
        return f"{max(0.5, secs + float(delta)):.3f}"


def autosaves(got):
    starts = [m for m in got["marks"] if m["name"] == "autosave:serialise:start"]
    ends = [m for m in got["marks"] if m["name"] == "autosave:serialise:end"]
    res = sorted(got["resources"], key=lambda x: x["start"])
    saves = []
    for st in starts:
        en = next((e for e in ends if e["t"] >= st["t"]), None)
        put = next((x for x in res if x["start"] >= st["t"] - 1), None)
        if not en:
            continue
        stop = (put["end"] if put else en["t"]) + 250
        tasks = [x["dur"] for x in got["longtasks"] if x["start"] < stop and x["start"] + x["dur"] > st["t"]]
        saves.append({"serialise_ms": round(en["t"] - st["t"], 2), "put_ms": round(put["dur"], 1) if put else None,
                      "longest_task_ms": round(max(tasks), 1) if tasks else 0})
    return {"saves": saves, "count": len(saves),
            "serialise_max_ms": max((s["serialise_ms"] for s in saves), default=None),
            "put_p95_ms": pct([s["put_ms"] for s in saves if s["put_ms"] is not None], 0.95),
            "longest_task_ms": max((s["longest_task_ms"] for s in saves), default=None)}


def run_values(r):
    """The per-run value of each metric (the median of these over the 3 runs is judged)."""
    vals = lambda xs: [x["value_ms"] for x in xs if x.get("value_ms") is not None]  # noqa: E731
    none = lambda xs: sum(1 for x in xs if x.get("value_ms") is None)  # noqa: E731
    p7 = r["P7"]
    p7_samples = (r["P7"]["drag_moves"]["raw_latency_ms"] + vals([p7["drop"]]) + vals(p7["nudge"])
                  + vals(p7["trim"]) + vals(p7["undo"]) + vals(p7["redo"]))
    p3_steps = r["P3_wheel"]["raw_latency_ms"] + vals(r["P3_keys"])
    p2 = r["P2"]["raw_latency_ms"] + (r["P2_tracks"].get("raw_latency_ms") or [])
    return {
        "P1_first_paint_ms": r["P1"]["first_paint_ms"], "P1_interactive_ms": r["P1"]["interactive_ms"],
        "P1_fit_first_paint_ms": r["P1_fit"]["first_paint_ms"], "P1_fit_interactive_ms": r["P1_fit"]["interactive_ms"],
        "P2_p95_ms": pct(p2, 0.95), "P2_max_ms": max(p2) if p2 else None,
        "P3_steps_p95_ms": pct(p3_steps, 0.95), "P3_fit_ms": r["P3_fit"]["value_ms"],
        "P4_p95_ms": r["P2"]["frames"]["p95"],
        "P5_max_ms": max(r["P2"]["longtask_max_ms"], r["P3_wheel"]["longtask_max_ms"]),
        "P5_count_50ms": max(r["P2"]["longtasks_50"], r["P3_wheel"]["longtasks_50"]),
        "P6_p95_ms": pct(vals(r["P6"]), 0.95), "P7_p95_ms": pct(p7_samples, 0.95),
        "P7_samples": len(p7_samples), "P6_samples": len(vals(r["P6"])),
        "P8_serialise_ms": r["P8"]["serialise_max_ms"], "P8_longest_task_ms": r["P8"]["longest_task_ms"],
        "P8_put_p95_ms": r["P8"]["put_p95_ms"], "P8_saves": r["P8"]["count"],
        "P10_nodes_60s": r["P10_nodes_60s"], "P10_nodes_after_scroll": r["P10_nodes_after_scroll"],
        "P10_nodes_fit": r["P10_nodes_fit"],
        "discrete_without_visible_change": (none(r["P3_keys"]) + none(r["P6"]) + none(p7["nudge"]) + none(p7["trim"])
                                            + none(p7["undo"]) + none(p7["redo"]) + none([p7["drop"], r["P3_fit"]])),
        "unanswered_inputs": (r["P2"]["unanswered"] + r["P2_tracks"].get("unanswered", 0) + r["P3_wheel"]["unanswered"]
                              + r["P7"]["drag_moves"]["unanswered"]),
        "wheels_at_scroll_limit": r["P2"]["at_limit"] + r["P2_tracks"].get("at_limit", 0),
    }


def soak(h, seconds, errors, failed):
    page = h.page
    end = time.time() + seconds
    cycles = 0
    x, y = h.point()
    while time.time() < end:
        page.mouse.move(x, y)
        page.keyboard.down("Shift")
        for i in range(40):
            page.mouse.wheel(0, 400 if i < 20 else -400)
            page.wait_for_timeout(16)
        page.keyboard.up("Shift")
        page.keyboard.down("Control")
        for i in range(8):
            page.mouse.wheel(0, -100 if i < 4 else 100)
            page.wait_for_timeout(16)
        page.keyboard.up("Control")
        clips = h.visible_clips(n=4)
        if clips:
            loc = page.locator(f'[data-clip="{clips[cycles % len(clips)]}"]')
            loc.click()
            loc.focus()
            page.keyboard.press(".")
            page.wait_for_timeout(200)
            page.keyboard.press("Control+z")
        page.keyboard.press("Escape")
        page.wait_for_timeout(1000)
        cycles += 1
    # the final edit and save
    clips = h.visible_clips(n=2)
    rev_before = page.evaluate("() => document.querySelector('.save-state').textContent")
    loc = page.locator(f'[data-clip="{clips[0]}"]')
    loc.click()
    loc.focus()
    page.keyboard.press(".")
    page.wait_for_timeout(200)
    page.get_by_role("button", name="Save", exact=True).click()
    saved = True
    try:
        h.wait_saved()
    except Exception:  # noqa: BLE001
        saved = False
    rev_after = page.evaluate("() => document.querySelector('.save-state').textContent")
    return {"seconds": seconds, "cycles": cycles, "final_edit_saved": saved, "save_state_before": rev_before,
            "save_state_after": rev_after, "console_errors": list(errors), "failed_requests": list(failed)}


def main():
    import videolib
    from playwright.sync_api import sync_playwright
    ap = argparse.ArgumentParser()
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--shape", choices=("primary", "layers"), default="primary")
    ap.add_argument("--soak", type=int, default=None)
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    soak_s = a.soak if a.soak is not None else (0 if a.headless else 600)
    label = "8track" if a.shape == "layers" else ("headless" if a.headless else "headed")
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m8perf_"))
    files = {n: videolib.build(n, tmp) for n in MEDIA}
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    src = INSTRUMENT.read_text(encoding="utf-8")
    res = {"label": label, "machine": machine(), "procedure": __doc__.split("Usage:")[0].strip(),
           "instrument_sha256": hashlib.sha256(INSTRUMENT.read_bytes()).hexdigest(), "thresholds": THRESHOLDS,
           "percentile": "nearest rank", "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    errors, failed, aborted = [], [], []
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=a.headless)
            res["browser"] = f"Microsoft Edge {browser.version} ({'headless' if a.headless else 'headed'})"
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, device_scale_factor=1)
            ctx.add_init_script(src)
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and errors.append(m.text))
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("crash", lambda: errors.append("page crashed"))
            # A media element cancels its own range requests when it seeks or changes source (net::ERR_ABORTED);
            # those are listed apart. Any other network failure, and any HTTP status >= 400, is a failure.
            page.on("requestfailed", lambda q: (aborted if q.failure == "net::ERR_ABORTED" else failed).append(
                f"{q.method} {q.url} {q.failure}"))
            page.on("response", lambda r: r.status >= 400 and failed.append(f"{r.request.method} {r.url} {r.status}"))
            hdr = register(page, "perf")
            proj = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                     data={"name": "Perf", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={proj}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(p) for p in files.values()])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 4", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
            mids = [m["id"] for m in page.request.get(f"{BASE}/api/v2/projects/{proj}").json()["media"]]
            big, other, seq_info = make_sequences(page, hdr, proj, mids, a.shape)
            res["sequence"] = seq_info
            page.goto(f"{BASE}/studio/video?project={proj}&seq={other}")
            page.wait_for_selector('[data-clip="c_o0"]', timeout=60000)
            page.wait_for_timeout(1000)
            view_w = page.evaluate("() => document.querySelector('.tl-scroll').clientWidth - "
                                   "document.querySelector('.tl-corner').offsetWidth")
            cdp = ctx.new_cdp_session(page)
            cdp.send("Performance.enable")
            h = Harness(page, cdp, big, other, view_w)
            dur_s = seq_info["duration_s"]
            h.fit_pps = max(0.02, view_w * 0.95 / max(10, dur_s))   # zoom.fitPps for the stored fit view
            res["display"] = page.evaluate("""async () => {
              const t = []; await new Promise((ok) => { let n = 0; const f = (x) => { t.push(x);
                if (++n < 121) requestAnimationFrame(f); else ok() }; requestAnimationFrame(f) })
              const d = t.slice(1).map((x, i) => x - t[i]).sort((a, b) => a - b)
              return { dpr: devicePixelRatio, screen: [screen.width, screen.height], inner: [innerWidth, innerHeight],
                       idle_frame_median_ms: d[Math.floor(d.length / 2)] } }""")
            res["view_width_px"] = view_w
            page.evaluate("(f) => { window.__m8.FRAME = f }", res["display"]["idle_frame_median_ms"])
            h.open_big(view_w / 60)
            page.wait_for_timeout(1500)
            res["idle_after_open"] = h.idle(5)
            res["P9_after_load"] = h.heap_mb()
            res["warmup"] = h.run(a.shape)
            runs = []
            for i in range(a.runs):
                runs.append(h.run(a.shape))
                print(f"run {i + 1}: {json.dumps(run_values(runs[-1]))}", flush=True)
            res["runs"] = runs
            res["per_run"] = [run_values(r) for r in runs]
            # X12: the same scroll, uninstrumented (no probe armed): frames and long tasks only
            h.open_big(view_w / 60)
            page.wait_for_timeout(800)
            x, y = h.point()
            page.mouse.move(x, y)
            t0 = h.now()
            page.evaluate("() => window.__m8.framesStart()")
            page.keyboard.down("Shift")
            for _ in range(60):
                page.mouse.wheel(0, 400)
                page.wait_for_timeout(16)
            page.keyboard.up("Shift")
            page.wait_for_timeout(300)
            ft = page.evaluate("() => window.__m8.framesStop()")
            lt = [x["dur"] for x in h.since(t0)["longtasks"]]
            res["overhead_uninstrumented_scroll"] = {"frames": summary(ft[1:]), "longtasks_ms": [round(x) for x in lt]}
            res["P9_after_script"] = h.heap_mb()
            errors_before_soak = len(errors)
            failed_before_soak = len(failed)
            if soak_s:
                t_soak = h.now()
                res["P11"] = soak(h, soak_s, errors, failed)
                res["P8_soak"] = autosaves(h.since(t_soak))
                res["P11"]["new_console_errors"] = errors[errors_before_soak:]
                res["P11"]["new_failed_requests"] = failed[failed_before_soak:]
                res["P9_after_soak"] = h.heap_mb()
                res["idle_after_soak"] = h.idle(5)
            res["console_errors"] = errors
            res["failed_requests"] = failed
            res["aborted_requests"] = {"count": len(aborted), "urls": sorted({a.split(" ")[1].split("?")[0] for a in aborted})}
            page.screenshot(path=str(OUT / f"m8-perf-{label}.png"))
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except Exception:  # noqa: BLE001
            server.kill()
    res["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    res["medians"] = {k: median_of(res["per_run"], [k]) for k in res["per_run"][0]}
    pooled = [s for r in res["runs"] for s in r["P8"]["saves"]] + res.get("P8_soak", {}).get("saves", [])
    res["P8_pooled"] = {"saves": len(pooled),
                        "serialise_max_ms": max((s["serialise_ms"] for s in pooled), default=None),
                        "put_p95_ms": pct([s["put_ms"] for s in pooled if s["put_ms"] is not None], 0.95),
                        "longest_task_ms": max((s["longest_task_ms"] for s in pooled), default=None)}
    res["gates"] = judge(res, gated=(label != "8track"))
    (OUT / f"m8-perf-{label}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps({"medians": res["medians"], "gates": res["gates"]}, indent=1))


def judge(res, gated=True):
    m, t = res["medians"], THRESHOLDS
    g = {}

    def le(name, value, limit):
        g[name] = {"value": value, "threshold": limit, "pass": value is not None and value <= limit}
    for k in ("P1_first_paint_ms", "P1_interactive_ms", "P2_p95_ms", "P2_max_ms", "P3_steps_p95_ms", "P3_fit_ms",
              "P4_p95_ms", "P5_max_ms", "P6_p95_ms", "P7_p95_ms", "P10_nodes_60s"):
        le(k, m.get(k), t[k])
    # P8: every autosave of the 3 runs and the soak together (a run has only a few)
    pp = res["P8_pooled"]
    le("P8_serialise_ms", pp["serialise_max_ms"], t["P8_serialise_ms"])
    le("P8_longest_task_ms", pp["longest_task_ms"], t["P8_longest_task_ms"])
    le("P8_put_p95_ms", pp["put_p95_ms"], t["P8_put_p95_ms"])
    le("P5_count_50ms", m.get("P5_count_50ms"), t["P5_count_50ms"])
    if "P9_after_load" in res:
        le("P9_heap_after_load_mb", res["P9_after_load"]["js_heap_used_mb"], t["P9_heap_after_load_mb"])
    if "P9_after_soak" in res:
        a, b = res["P9_after_script"]["js_heap_used_mb"], res["P9_after_soak"]["js_heap_used_mb"]
        le("P9_soak_growth_mb", round(b - a, 1), t["P9_soak_growth_mb"])
        le("P9_soak_growth_pct", round(100 * (b - a) / a, 1), t["P9_soak_growth_pct"])
    if "P11" in res:
        p = res["P11"]
        ok = p["final_edit_saved"] and not p["new_console_errors"] and not p["new_failed_requests"]
        g["P11_stability"] = {"value": "pass" if ok else "fail", "threshold": "pass", "pass": ok}
    g["_kind"] = "gate" if gated else "diagnostic (G13, not gated)"
    return g


if __name__ == "__main__":
    main()
