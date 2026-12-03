"""
Phase 3 / M5 UX corrections in a real browser with the real worker (not part of pytest).

  1. Analyse a long video → Cancel analysis while it is processing → "Cancelling…",
     then a cancelled status, nothing stored → Analyse again completes
  2. Clear analysis (with a confirmation) → findings and timeline marks gone →
     page reload → still cleared; the file, its preview copy and plans are kept
  3. Timeline marks are hidden by default; "Show analysis marks" draws them
  4. "Hide analysis marks" removes them; the findings stay in the Analyze tab;
     the setting is remembered per sequence (reload; another sequence differs)
  5. With marks shown they stay visible while a clip is dragged or trimmed: they move
     with the clip (linked partner and multi-selection too), keep their source-time
     position when the start is trimmed, and sit BEHIND the clip's filename label
     (z-order checked where a scene-cut mark overlaps the label). Hidden marks stay
     hidden during and after a drag. The playhead, thumbnails, waveform, selection
     outline and resize handles are unaffected; Auto Edit plan shading is the same
     with marks shown or hidden.
  6. Auto Edit starts the analysis it needs → that analysis is cancelled from
     the Analyze tab → Auto Edit reports it, makes no plan, and Plan works again
  + scrolled sideways, the playhead is not drawn over the track-name column
  + the playhead: dragged by its knob, by its line over an empty track (also after scrolling; the
    timecode updates while dragging), and with Alt over a clip; a view action (no edit, no revision);
    without Alt the clip moves, an edge under the playhead trims, and a file dropped from the bin at
    the playhead is added there
  + another user cannot clear the analysis (404); 0 console errors

Writes screenshots 37–43 (39 and 39b: a drag with marks under the label; 42: playhead behind the track names; 44–46: playhead over an empty track, Alt over a clip, a normal clip drag; 47: Analyse again with a long name) + e2e-m5-ux-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m5_ux_flow.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5068
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
MARKS = "document.querySelectorAll('.tl-clip .clip-mark').length"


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
    page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")   # / now forwards to the Studio
    token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
    return {"X-CSRFToken": token, "Origin": BASE}


def av(mid, a, b, link="l_1"):
    v = {"id": "c_v", "media_id": mid, "link": link, "start_us": 0, "in_us": int(a * S), "out_us": int(b * S), "speed": 1}
    return {"t_v1": [v], "t_a1": [{**v, "id": "c_a"}]}


def make_seq(page, hdr, pid, name, tracks):
    s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": name}).json()
    tl = s["timeline"]
    for t in tl["tracks"]:
        if t["id"] in tracks:
            t["items"] = tracks[t["id"]]
    r = page.request.put(f"{BASE}/api/v2/sequences/{s['sequence']['id']}/timeline", headers=hdr,
                         data={"base_revision": 1, "timeline": tl, "reason": "manual"})
    assert r.ok, r.text()[:400]
    return s["sequence"]["id"]


def open_seq(page, pid, sid):
    page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
    page.wait_for_selector(".tl-clip[data-clip=c_v]", timeout=30000)


def analyze_tab(page, cid="c_v"):
    page.get_by_role("tab", name="Analyze").click()
    page.locator(f".tl-clip[data-clip={cid}]").click(position={"x": 60, "y": 15})
    page.wait_for_selector(".analysis-panel")


def state(page, mid):
    return page.request.get(f"{BASE}/api/v2/media/{mid}/video-analysis").json()


def wait_job(page, mid, statuses, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        j = state(page, mid)["job"]
        if j and j["status"] in statuses:
            return j
        time.sleep(0.1)
    raise RuntimeError(f"job never reached {statuses}")


def clip_marks(page, cid):
    return page.locator(f".tl-clip[data-clip={cid}] .clip-mark").count()


# A clip's box, its marks (screen x and x within the clip) and its layers.
GEO = """(cid) => {
  const c = document.querySelector(`.tl-clip[data-clip=${cid}]`)
  if (!c) return null
  const r = c.getBoundingClientRect()
  const z = (el) => (el ? getComputedStyle(el).zIndex : null)
  const lab = c.querySelector('.clip-label'), lr = lab.getBoundingClientRect()
  const marks = [...c.querySelectorAll('.clip-mark')].map((m) => {
    const b = m.getBoundingClientRect()
    return { x: b.left, rel: b.left - r.left, w: b.width, under_label: b.left < lr.right && b.right > lr.left
      && b.top < lr.bottom && b.bottom > lr.top }
  })
  return { x: r.left, w: r.width, marks, isolation: getComputedStyle(c).isolation, z_mark: z(c.querySelector('.clip-mark')),
    z_label: z(lab), z_edge: z(c.querySelector('.clip-edge')), edges: c.querySelectorAll('.clip-edge').length,
    tiles: c.querySelectorAll('.clip-tile').length, wave: !!c.querySelector('canvas.clip-wave'),
    outline: getComputedStyle(c).outlineStyle, selected: c.classList.contains('selected') }
}"""
PLAYHEAD = "() => [document.querySelector('.tl-playhead')?.style.left, document.querySelector('.tl-tools .tl-timecode')?.textContent]"


def moved_with(before, during, shift):
    """Same marks, same place inside the clip, shifted on screen with the clip."""
    return (before and during and len(before["marks"]) == len(during["marks"]) > 0
            and all(abs(a["rel"] - b["rel"]) <= 1 and abs((b["x"] - a["x"]) - shift) <= 1
                    for a, b in zip(before["marks"], during["marks"])))


def drag(page, x, y, dx, steps=5, hold=None):
    """Press at (x, y), move by dx in steps, call hold() while still pressed, release."""
    page.mouse.move(x, y); page.mouse.down()
    for k in range(1, steps + 1):
        page.mouse.move(x + dx * k / steps, y)
        page.wait_for_timeout(30)
    out = hold() if hold else None
    page.mouse.up()
    return out


def main() -> int:
    import videolib
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m5ux_"))
    dead = videolib.build("dead_air", tmp)
    scenes = videolib.build("scenes", tmp)          # cuts at 5/10/15 s: full-height scene-cut marks
    tone = videolib.build("tone_wav", tmp)          # an audio file to drop from the bin at the playhead
    longs = []
    for k, f in enumerate((300, 520)):         # two different 10-minute files: analysis runs for several seconds
        p = tmp / f"long{k + 1}.mp4"
        videolib.ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=600", "-f", "lavfi", "-i", f"sine=f={f}:d=600",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p))
        longs.append(p)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}}
    chk = results["checks"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, device_scale_factor=2)   # sharp close-ups
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hdr = register(page, "rosa")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Analyse controls", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(dead), str(scenes), str(tone), *map(str, longs)])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 5", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
            media = {m["filename"]: m["id"] for m in page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]}
            D, SC, L1, L2 = media["dead_air.mp4"], media["scenes.mp4"], media["long1.mp4"], media["long2.mp4"]
            # dead air from its 2 s point at 0 s (linked picture + sound); the scenes file from 4.6 s at 22 s,
            # so its 5 s cut lies 0.4 s (16 px) into the clip, under the filename label
            dtr = av(D, 2, 20)
            sv = {"id": "c_s", "media_id": SC, "link": "l_2", "start_us": 22 * S, "in_us": int(4.6 * S), "out_us": 20 * S, "speed": 1}
            dtr["t_v1"].append(sv); dtr["t_a1"].append({**sv, "id": "c_sa"})
            dead_seq = make_seq(page, hdr, pid, "Dead air", dtr)
            long_seq = make_seq(page, hdr, pid, "Long", av(L1, 0, 600))
            wait_seq = make_seq(page, hdr, pid, "Wait", av(L2, 0, 600))

            # ── 1. Cancel while processing, then analyse again ──
            open_seq(page, pid, long_seq)
            analyze_tab(page)
            page.get_by_role("button", name="Analyse", exact=True).click()
            page.wait_for_selector("button:has-text('Cancel analysis')", timeout=15000)
            j = wait_job(page, L1, ("processing",))
            chk["cancel_button_shown_with_progress"] = page.locator(".analysis-running").count() == 1
            page.get_by_role("button", name="Cancel analysis").click()
            cancelling = page.evaluate("() => document.querySelector('.analysis-running')?.textContent ?? ''")
            results["cancelling_text"] = cancelling
            chk["cancelling_state_shown"] = "Cancelling" in cancelling
            page.wait_for_selector(".analysis-cancelled", timeout=60000)
            st = state(page, L1)
            chk["cancelled_while_processing_nothing_stored"] = (j["status"] == "processing" and st["job"]["id"] == j["id"]
                and st["job"]["status"] == "cancelled" and st["analysis"] is None)
            text = page.locator(".analysis-panel").inner_text()
            chk["cancelled_status_and_analyse_offered"] = ("Analysis cancelled" in text
                and page.get_by_role("button", name="Analyse", exact=True).is_enabled())
            page.screenshot(path=str(OUT / "37-analysis-cancelled.png"))
            page.get_by_role("button", name="Analyse", exact=True).click()
            page.wait_for_selector(".analysis-summary", timeout=180000)
            chk["analyse_again_completes"] = state(page, L1)["job"]["status"] == "completed" and state(page, L1)["analysis"] is not None

            # ── 3. Marks hidden by default; Show draws them ──
            open_seq(page, pid, dead_seq)
            analyze_tab(page)
            page.get_by_role("button", name="Analyse", exact=True).click()
            page.wait_for_selector(".analysis-summary", timeout=120000)
            analyze_tab(page, "c_s")
            page.get_by_role("button", name="Analyse", exact=True).click()
            page.wait_for_selector(".analysis-summary", timeout=120000)
            page.wait_for_timeout(300)
            # A long file name (like a screen recording's) must not squeeze the Analyse again button
            fit = page.evaluate("""() => {
              document.querySelector('.analysis-head .meta-title').lastChild.textContent = ' Screen_Recording_2026-01-10_125423.mp4'
              const b = [...document.querySelectorAll('.analysis-head > .btn')].find((x) => x.textContent.includes('Analyse again'))
              return b ? { scroll: b.scrollWidth, client: b.clientWidth } : null }""")
            results["analyse_again_button"] = fit
            chk["analyse_again_text_fits_with_a_long_name"] = bool(fit) and fit["scroll"] <= fit["client"] + 1
            page.locator(".analysis-head").screenshot(path=str(OUT / "47-analyse-again-long-name.png"))
            chk["marks_hidden_by_default"] = (page.evaluate(MARKS) == 0
                and page.get_by_role("button", name="Show analysis marks").count() == 1)
            rev0 = page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}").json()["sequence"]["revision"]
            page.get_by_role("button", name="Show analysis marks").click()
            page.wait_for_function(f"() => {MARKS} >= 2")
            chk["show_toggle_draws_marks"] = (page.locator(".tl-clip .clip-mark.sev-major").count() >= 2
                and page.get_by_role("button", name="Hide analysis marks").get_attribute("aria-pressed") == "true")
            page.locator(".tl-panel").screenshot(path=str(OUT / "38-analysis-marks-shown.png"))

            # ── 4. Hide: marks gone, findings kept; remembered per sequence, no revision ──
            page.get_by_role("button", name="Hide analysis marks").click()
            page.wait_for_timeout(200)
            chk["hide_toggle_keeps_findings"] = (page.evaluate(MARKS) == 0 and page.locator(".finding").count() > 0
                and state(page, D)["analysis"] is not None)
            page.get_by_role("button", name="Show analysis marks").click()
            page.reload()
            page.wait_for_selector(".tl-clip[data-clip=c_v]", timeout=30000)
            page.wait_for_function(f"() => {MARKS} >= 2", timeout=15000)
            shown_after_reload = page.get_by_role("button", name="Hide analysis marks").count() == 1
            open_seq(page, pid, long_seq)
            other_seq_hidden = page.get_by_role("button", name="Show analysis marks").count() == 1 and page.evaluate(MARKS) == 0
            rev1 = page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}").json()["sequence"]["revision"]
            chk["setting_remembered_per_sequence_without_revision"] = shown_after_reload and other_seq_hidden and rev0 == rev1

            # ── 5. Marks shown: they stay visible and move with the clip during drag and trim ──
            open_seq(page, pid, dead_seq)
            page.wait_for_function(f"() => {MARKS} >= 2", timeout=15000)
            page.wait_for_timeout(500)
            ph0 = page.evaluate(PLAYHEAD)
            # (a) move the linked dead-air pair 100 px to the right
            g0 = {c: page.evaluate(GEO, c) for c in ("c_v", "c_a")}
            box = page.locator(".tl-clip[data-clip=c_v]").bounding_box()
            during = drag(page, box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, 100,
                          hold=lambda: {"geo": {c: page.evaluate(GEO, c) for c in ("c_v", "c_a")}, "ph": page.evaluate(PLAYHEAD)})
            shift = during["geo"]["c_v"]["x"] - g0["c_v"]["x"]
            results["drag_move"] = {"shift_px": shift, "before": g0, "during": during["geo"]}
            gv = during["geo"]["c_v"]
            chk["marks_visible_and_move_with_linked_clips_while_dragging"] = (shift > 50
                and moved_with(g0["c_v"], gv, shift) and moved_with(g0["c_a"], during["geo"]["c_a"], shift))
            chk["thumbnails_waveform_outline_handles_unaffected_while_dragging"] = (gv["tiles"] > 0 and during["geo"]["c_a"]["wave"]
                and gv["selected"] and gv["outline"] == "solid" and gv["edges"] == 2)
            page.wait_for_timeout(2500)                        # autosave
            seq_doc = page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}").json()["timeline"]
            v1 = {i["id"]: i for i in next(t for t in seq_doc["tracks"] if t["id"] == "t_v1")["items"]}
            after = page.evaluate(GEO, "c_v")
            chk["marks_stay_with_the_clip_after_release"] = (v1["c_v"]["start_us"] > 0
                and moved_with(g0["c_v"], after, after["x"] - g0["c_v"]["x"]))
            # (b) multi-selection: c_v selected, Ctrl+click the scenes clip, drag the scenes clip 60 px
            page.locator(".tl-clip[data-clip=c_s]").click(position={"x": 60, "y": 15}, modifiers=["Control"])
            m0 = {c: page.evaluate(GEO, c) for c in ("c_v", "c_s")}
            box = page.locator(".tl-clip[data-clip=c_s]").bounding_box()

            def hold_multi():
                page.locator(".tl-panel").screenshot(path=str(OUT / "39-drag-with-marks.png"))
                b = page.locator(".tl-clip[data-clip=c_s]").bounding_box()      # close-up: the cut line behind the label
                page.screenshot(path=str(OUT / "39b-drag-with-marks-detail.png"),
                                clip={"x": b["x"] - 6, "y": b["y"] - 4, "width": 150, "height": b["height"] + 8})
                return {c: page.evaluate(GEO, c) for c in ("c_v", "c_a", "c_s")}
            md = drag(page, box["x"] + 60, box["y"] + box["height"] / 2, 60, hold=hold_multi)   # the clip runs past the window edge
            ms = md["c_s"]["x"] - m0["c_s"]["x"]
            results["drag_multi"] = {"shift_px": ms, "before": m0, "during": md}
            chk["multi_selection_marks_move_together"] = (ms > 30 and abs((md["c_v"]["x"] - m0["c_v"]["x"]) - ms) <= 1
                and moved_with(m0["c_s"], md["c_s"], ms) and moved_with(m0["c_v"], md["c_v"], ms))
            gs = md["c_s"]
            chk["marks_behind_the_filename_label"] = (any(m["under_label"] for m in gs["marks"])
                and gs["isolation"] == "isolate" and int(gs["z_mark"]) < int(gs["z_label"]) < int(gs["z_edge"]))
            page.wait_for_timeout(2500)
            # (c) trim the START of c_v by 40 px (1 s at 40 px/s): marks keep their timeline (source-time) position
            page.locator(".tl-clip[data-clip=c_v]").click(position={"x": 200, "y": 15})
            t0 = page.evaluate(GEO, "c_v")
            box = page.locator(".tl-clip[data-clip=c_v]").bounding_box()
            td = drag(page, box["x"] + 2, box["y"] + box["height"] / 2, 40, steps=4, hold=lambda: page.evaluate(GEO, "c_v"))
            kept = [(a, b) for a, b in zip(sorted(t0["marks"], key=lambda m: m["x"]), sorted(td["marks"], key=lambda m: m["x"]))]
            results["trim_start"] = {"before": t0, "during": td}
            trimmed_px = td["x"] - t0["x"]
            chk["marks_visible_while_trimming_and_keep_source_time"] = (trimmed_px > 20 and len(td["marks"]) == len(t0["marks"]) > 0
                and all(abs(a["x"] - b["x"]) <= 1.5 and abs((a["rel"] - b["rel"]) - trimmed_px) <= 1.5 for a, b in kept))
            page.wait_for_timeout(2500)
            seq_doc = page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}").json()["timeline"]
            v1 = {i["id"]: i for i in next(t for t in seq_doc["tracks"] if t["id"] == "t_v1")["items"]}
            chk["trim_saved_in_point_moved"] = v1["c_v"]["in_us"] > 2 * S
            # (d) hidden: none during or after a drag
            page.get_by_role("button", name="Hide analysis marks").click()
            box = page.locator(".tl-clip[data-clip=c_v]").bounding_box()
            hidden_during = drag(page, box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, -40, steps=3,
                                 hold=lambda: page.evaluate(MARKS))
            page.wait_for_timeout(500)
            chk["hidden_marks_stay_hidden_during_and_after_drag"] = hidden_during == 0 and page.evaluate(MARKS) == 0
            ph1 = page.evaluate(PLAYHEAD)
            results["playhead"] = {"before": ph0, "during_drag": during["ph"], "after": ph1}
            chk["playhead_unchanged"] = ph0 == during["ph"] == ph1
            page.wait_for_timeout(2500)                        # autosave
            # Scrolled sideways, the playhead (at 0:00, now left of the view) must not be drawn over the track names
            page.evaluate("() => { document.querySelector('.tl-scroll').scrollLeft = 100 }")   # 0:00 now lies 76 px into the 176 px name column
            page.wait_for_timeout(300)
            pr = page.evaluate("""() => { const p = document.querySelector('.tl-playhead').getBoundingClientRect()
              const h = document.querySelector('.tl-track-head').getBoundingClientRect()
              return { x: p.left + p.width / 2, head_left: h.left, head_right: h.right, top: h.top, bottom: h.bottom,
                colour: getComputedStyle(document.querySelector('.tl-playhead')).backgroundColor } }""")
            under_head = pr["head_left"] + 4 < pr["x"] < pr["head_right"] - 4
            shot = page.screenshot(clip={"x": pr["x"] - 3, "y": pr["top"] + 4, "width": 6, "height": pr["bottom"] - pr["top"] - 8})
            from io import BytesIO
            from PIL import Image
            px = list(Image.open(BytesIO(shot)).convert("RGB").getdata())
            rgb = tuple(int(v) for v in pr["colour"].split("(")[1].split(")")[0].split(",")[:3])
            red = sum(1 for c in px if sum(abs(c[k] - rgb[k]) for k in range(3)) < 60)
            results["playhead_under_track_names"] = {**pr, "under_head": under_head, "playhead_coloured_pixels": red, "pixels": len(px)}
            page.locator(".tl-panel").screenshot(path=str(OUT / "42-playhead-behind-track-names.png"))
            chk["playhead_not_drawn_over_track_names"] = under_head and red == 0
            page.evaluate("() => { document.querySelector('.tl-scroll').scrollLeft = 0 }")
            page.wait_for_timeout(300)
            # ── Playhead: knob, the line over empty tracks, Alt over a clip; clip edits keep priority ──
            page.wait_for_timeout(2500)

            def seq_now():
                return page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}").json()

            def items_of(d, tid):
                return {i["id"]: i for i in next(t for t in d["timeline"]["tracks"] if t["id"] == tid)["items"]}

            def tc_s():
                h, m, sec, f = (int(v) for v in page.evaluate(PLAYHEAD)[1].split(":"))
                return h * 3600 + m * 60 + sec + f / 30

            def ph_x():
                return page.locator(".tl-playhead").bounding_box()["x"] + 1

            def selected():
                return sorted(page.evaluate("() => [...document.querySelectorAll('.tl-clip.selected')].map((c) => c.dataset.clip)"))

            def mid(tid):
                b = page.locator(f".tl-lane[data-track={tid}]").bounding_box()
                return b["y"] + b["height"] / 2

            seq0 = seq_now()
            sel0 = selected()
            ph = {}
            # (1) the knob in the ruler: 200 px at 40 px/s = 5 s
            knob = page.locator(".tl-playhead-knob").bounding_box()
            drag(page, knob["x"] + knob["width"] / 2, knob["y"] + knob["height"] / 2, 200, steps=8)
            ph["knob"] = tc_s()
            # (2)+(8) the line over the empty Music track, timecode sampled while the pointer is down
            x, y = ph_x(), mid("t_a2")
            samples = []
            page.mouse.move(x, y); page.mouse.down()
            for k in range(1, 7):
                page.mouse.move(x + 20 * k, y)
                page.wait_for_timeout(40)
                samples.append(tc_s())
                if k == 3:
                    page.locator(".tl-panel").screenshot(path=str(OUT / "44-playhead-drag-empty-track.png"))
            page.mouse.up()
            ph["empty_track"] = tc_s()
            ph["samples"] = samples
            # (3) Alt + drag on the line where it crosses the dead-air clip: the playhead moves, the clip does not
            v_before = items_of(seq_now(), "t_v1")
            x, y = ph_x(), mid("t_v1")
            under = page.evaluate("([x, y]) => document.elementFromPoint(x, y)?.closest('.tl-clip')?.dataset.clip ?? null", [x, y])
            page.keyboard.down("Alt")
            drag(page, x, y, 80, steps=4,
                 hold=lambda: page.locator(".tl-panel").screenshot(path=str(OUT / "45-playhead-alt-drag-over-clip.png")))
            page.keyboard.up("Alt")
            ph["alt_over_clip"] = tc_s()
            ph["alt_under"] = under
            # (7) after scrolling 200 px: the line over the empty track still drags (40 px = 1 s)
            page.evaluate("() => { document.querySelector('.tl-scroll').scrollLeft = 200 }")
            page.wait_for_timeout(300)
            x, y = ph_x(), mid("t_a2")
            drag(page, x, y, 40, steps=4)
            ph["scrolled"] = tc_s()
            page.evaluate("() => { document.querySelector('.tl-scroll').scrollLeft = 0 }")
            page.wait_for_timeout(300)
            # (9) none of that edited anything: same document, same revision, same selection, no autosave
            page.wait_for_timeout(2500)
            seq1 = seq_now()
            results["playhead_drag"] = {**ph, "under_line_at_alt_drag": under}
            chk["playhead_knob_drag"] = abs(ph["knob"] - 5.0) < 0.04
            chk["playhead_line_drag_over_empty_track"] = abs(ph["empty_track"] - 8.0) < 0.04
            chk["playhead_timecode_updates_while_dragging"] = (len(set(samples)) == len(samples)
                and all(b > a for a, b in zip(samples, samples[1:])))
            chk["playhead_alt_drag_over_clip"] = (under == "c_v" and abs(ph["alt_over_clip"] - 10.0) < 0.04
                and items_of(seq1, "t_v1") == v_before)
            chk["playhead_drag_after_horizontal_scroll"] = abs(ph["scrolled"] - 11.0) < 0.04
            chk["playhead_drag_is_a_view_action"] = (seq1["sequence"]["revision"] == seq0["sequence"]["revision"]
                and seq1["timeline"] == seq0["timeline"] and selected() == sel0)
            # (4) the same clip WITHOUT Alt, pressed on the line: the clip moves as usual, the playhead does not
            c0 = items_of(seq_now(), "t_v1")["c_v"]
            x, y = ph_x(), mid("t_v1")
            drag(page, x, y, 40, steps=4,
                 hold=lambda: page.locator(".tl-panel").screenshot(path=str(OUT / "46-clip-drag-normal.png")))
            page.wait_for_timeout(2500)
            c1 = items_of(seq_now(), "t_v1")["c_v"]
            chk["clip_drag_without_alt_moves_the_clip"] = (c1["start_us"] - c0["start_us"] >= 0.9 * S
                and abs(tc_s() - 11.0) < 0.04)
            # (5) trim the clip's end edge with the playhead exactly on it
            box = page.locator(".tl-clip[data-clip=c_v]").bounding_box()
            edge_x = box["x"] + box["width"] - 1
            ruler = page.locator(".tl-ruler").bounding_box()
            page.mouse.click(edge_x, ruler["y"] + ruler["height"] / 2)
            page.wait_for_timeout(200)
            on_edge = abs(ph_x() - edge_x) <= 2
            drag(page, edge_x - 1, mid("t_v1"), -40, steps=4)
            page.wait_for_timeout(2500)
            c2 = items_of(seq_now(), "t_v1")["c_v"]
            chk["trim_edge_under_the_playhead"] = on_edge and c1["out_us"] - c2["out_us"] >= 0.9 * S and c2["start_us"] == c1["start_us"]
            # (6) drop a file from the media bin exactly at the playhead line (empty Music track, playhead at 2 s)
            page.mouse.click(ruler["x"] + 80, ruler["y"] + ruler["height"] / 2)
            page.wait_for_timeout(200)
            ph_us = tc_s() * S
            lane = page.locator(".tl-lane[data-track=t_a2]").bounding_box()
            page.get_by_role("button", name="Select tone_wav.wav").drag_to(page.locator(".tl-lane[data-track=t_a2]"),
                target_position={"x": ph_x() - lane["x"], "y": lane["height"] / 2})
            page.wait_for_function("() => document.querySelectorAll('.tl-lane[data-track=t_a2] .tl-clip').length === 1", timeout=10000)
            page.wait_for_timeout(2500)
            dropped = list(items_of(seq_now(), "t_a2").values())
            results["drop_at_playhead"] = {"playhead_us": ph_us, "dropped": dropped}
            chk["drop_from_bin_at_the_playhead"] = len(dropped) == 1 and abs(dropped[0]["start_us"] - ph_us) <= 34_000
            # Auto Edit plan shading is the same with the marks hidden or shown
            page.get_by_role("tab", name="Auto Edit").click()
            page.wait_for_selector(".auto-edit")
            page.locator(".ae-goal", has_text="Remove silences").locator("input").check()
            page.get_by_role("button", name="Plan", exact=True).click()
            page.wait_for_function("() => document.querySelector('.ae-plan') && !document.querySelector('.auto-edit .spin')",
                                   timeout=120000)
            page.wait_for_timeout(400)
            shade_hidden = page.locator(".tl-plan-cut").count()
            page.get_by_role("button", name="Show analysis marks").click()
            page.wait_for_timeout(300)
            shade_shown = page.locator(".tl-plan-cut").count()
            results["plan_shading"] = {"marks_hidden": shade_hidden, "marks_shown": shade_shown}
            chk["plan_shading_unaffected_by_marks"] = shade_hidden > 0 and shade_hidden == shade_shown and page.evaluate(MARKS) >= 2
            plans_before = [(p["id"], p["status"]) for p in
                            page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}/plans").json()["plans"]]

            # ── 2. Clear analysis → reload → still cleared; nothing else removed ──
            analyze_tab(page)
            page.get_by_role("button", name="Clear analysis").click()
            dialog = page.locator(".dialog, [role=dialog]").first.inner_text()
            results["clear_dialog"] = dialog
            chk["clear_confirmation_explains"] = ("original video is not touched" in dialog
                                                  and "Analyse again" in dialog)
            page.screenshot(path=str(OUT / "40-clear-analysis-confirm.png"))
            page.locator(".dialog-actions").get_by_role("button", name="Clear analysis").click()
            page.wait_for_function("() => !document.querySelector('.analysis-summary')", timeout=10000)
            chk["clear_removes_findings_and_marks"] = (page.locator(".finding").count() == 0
                and clip_marks(page, "c_v") == 0 and clip_marks(page, "c_a") == 0 and clip_marks(page, "c_s") > 0
                and page.get_by_role("button", name="Analyse", exact=True).count() == 1)
            page.reload()
            page.wait_for_selector(".tl-clip[data-clip=c_v]", timeout=30000)
            analyze_tab(page)
            page.wait_for_timeout(1000)
            plans_after = [(p["id"], p["status"]) for p in
                           page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}/plans").json()["plans"]]
            chk["cleared_after_reload"] = (state(page, D)["analysis"] is None and page.locator(".analysis-summary").count() == 0
                and clip_marks(page, "c_v") == 0 and clip_marks(page, "c_a") == 0 and clip_marks(page, "c_s") > 0)
            chk["clear_keeps_file_preview_and_plans"] = (
                page.request.get(f"{BASE}/api/v2/media/{D}/file").status == 200
                and page.request.get(f"{BASE}/api/v2/media/{D}/derivatives/proxy").status in (200, 206)
                and plans_after == plans_before and len(plans_before) == 1)

            # ── 6. Auto Edit: the analysis it waits for is cancelled → reported, no plan, retry works ──
            open_seq(page, pid, wait_seq)
            page.get_by_role("tab", name="Auto Edit").click()
            page.wait_for_selector(".auto-edit")
            page.locator(".ae-goal", has_text="Remove silences").locator("input").check()
            page.get_by_role("button", name="Plan", exact=True).click()
            page.wait_for_function("() => document.querySelector('.auto-edit')?.textContent.includes('first…')", timeout=15000)
            j = wait_job(page, L2, ("processing",))
            analyze_tab(page)
            same_job_shown = page.get_by_role("button", name="Cancel analysis").count() == 1
            page.get_by_role("button", name="Cancel analysis").click()
            page.wait_for_selector(".analysis-cancelled", timeout=60000)
            page.get_by_role("tab", name="Auto Edit").click()
            page.wait_for_function("() => document.querySelector('.auto-edit .form-error')", timeout=10000)
            ae_text = page.locator(".auto-edit").inner_text()
            results["auto_edit_after_cancel"] = ae_text[:600]
            page.locator(".auto-edit .form-error").scroll_into_view_if_needed()
            page.screenshot(path=str(OUT / "41-auto-edit-analysis-cancelled.png"))
            no_plan = page.request.get(f"{BASE}/api/v2/sequences/{wait_seq}/plans").json()["plans"] == []
            chk["auto_edit_reports_cancellation_not_stuck"] = (same_job_shown and "was cancelled" in ae_text
                and "No plan was made" in ae_text and "first…" not in ae_text and no_plan
                and state(page, L2)["job"]["id"] == j["id"])
            plan_btn = page.get_by_role("button", name="Plan", exact=True)
            plan_enabled = plan_btn.is_enabled()
            plan_btn.click()
            page.wait_for_function("() => document.querySelector('.ae-plan') && !document.querySelector('.auto-edit .spin')",
                                   timeout=240000)
            plans = page.request.get(f"{BASE}/api/v2/sequences/{wait_seq}/plans").json()["plans"]
            chk["auto_edit_retry_plans_after_new_analysis"] = (plan_enabled and len(plans) == 1
                and state(page, L2)["job"]["status"] == "completed" and state(page, L2)["analysis"] is not None)

            # ── Another user cannot clear ──
            other = browser.new_context().new_page()
            ohdr = register(other, "ivan")
            chk["other_user_cannot_clear"] = (other.request.delete(f"{BASE}/api/v2/media/{L1}/video-analysis",
                                                                   headers=ohdr).status == 404
                                              and state(page, L1)["analysis"] is not None)
            other.context.close()
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except Exception:
            server.kill()
    results["passed"] = sum(1 for v in chk.values() if v)
    results["total"] = len(chk)
    (OUT / "e2e-m5-ux-results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{results['passed']}/{results['total']}  console errors: {len(results['console_errors'])}")
    return 0 if all(chk.values()) and not results["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
