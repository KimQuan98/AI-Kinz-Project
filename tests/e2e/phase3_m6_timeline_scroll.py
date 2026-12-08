"""
Timeline layers while scrolling (owner review after the S4 owner-testing corrections), in a real Edge browser.
Not part of pytest. No speech-to-text engine is needed.

The owner saw the rows scrolled up under the time ruler drawn over it. Checked here with a sequence of 4 video,
4 audio and 3 caption tracks (vertically and horizontally scrollable), clips with thumbnails and waveforms, and
caption cues:

  1. The timeline scrolls from the top to the middle and the bottom, and back to the top, at two horizontal
     positions. At every position:
       - the ruler and the top-left corner are at the top of the scrolling area, the track names at its left;
       - the ruler looks exactly as it does at the top (a screenshot of it, pixel for pixel): no row, clip,
         thumbnail, waveform, cue or playhead line is drawn over it;
       - the corner looks exactly the same everywhere (above the ruler and the track names);
       - hit tests: every point of the ruler is the ruler, every point of the corner the corner, every point
         of the visible track names a track name.
  2. Horizontal scrolling: the track-name column looks the same (pixel for pixel) at the left and scrolled
     800 px to the right, and stays at the left edge.
  3. Repeated with three clips selected (a selected clip is lifted above the others) and the thumbnails and
     waveforms loaded.
  4. Scrolled to the bottom: the playhead knob is still in the ruler and can be dragged; a clip drag shows its
     preview (and insertion line) without drawing over the ruler or the track names.

Writes screenshots 93–96 and e2e-m6-timeline-scroll-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_timeline_scroll.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5078
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000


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


def make_media(tmp: Path) -> dict:
    from processors import FFMPEG

    def ff(*a):
        subprocess.run([FFMPEG, "-v", "error", "-y", *a], check=True)
    out = {"talk": tmp / "talk.mp4", "broll": tmp / "broll.mp4"}
    ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=12", "-f", "lavfi", "-i", "sine=frequency=330:duration=12",
       "-af", "volume='0.3+0.7*abs(sin(2*PI*t))':eval=frame",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out["talk"]))
    ff("-f", "lavfi", "-i", "smptehdbars=s=640x360:r=30:d=8", "-c:v", "libx264", "-preset", "ultrafast",
       "-pix_fmt", "yuv420p", str(out["broll"]))
    return out


def item(iid, mid, start, a, b, link=None):
    return {"id": iid, "media_id": mid, "link": link, "start_us": int(round(start * S)), "in_us": int(round(a * S)),
            "out_us": int(round(b * S)), "speed": 1}


def cue(cid, a, b):
    return {"id": cid, "start_us": round(a * S), "end_us": round(b * S), "text": cid.upper()}


def diff_pixels(a: bytes, b: bytes) -> int:
    from PIL import Image, ImageChops
    ia, ib = Image.open(BytesIO(a)).convert("RGB"), Image.open(BytesIO(b)).convert("RGB")
    if ia.size != ib.size:
        return -1
    d = ImageChops.difference(ia, ib).convert("L").point(lambda v: 255 if v > 8 else 0)
    return d.histogram()[255]


GEOM = """() => {
  const sc = document.querySelector('.tl-scroll').getBoundingClientRect(), el = document.querySelector('.tl-scroll')
  const r = document.querySelector('.tl-ruler').getBoundingClientRect(), c = document.querySelector('.tl-corner').getBoundingClientRect()
  const heads = [...document.querySelectorAll('.tl-track-head')].map((h) => h.getBoundingClientRect())
  const vis = heads.filter((h) => h.bottom > c.bottom + 2 && h.top < sc.top + el.clientHeight - 2)
  return { scroll: { left: sc.left, top: sc.top, cw: el.clientWidth, ch: el.clientHeight, st: el.scrollTop, sl: el.scrollLeft,
                     sh: el.scrollHeight, sw: el.scrollWidth },
           ruler_top: r.top, ruler_h: r.height, corner: { left: c.left, top: c.top, w: c.width, h: c.height },
           head_lefts: vis.map((h) => h.left), head_w: heads[0].width }
}"""

HITS = """() => {
  const el = document.querySelector('.tl-scroll'), sc = el.getBoundingClientRect()
  const c = document.querySelector('.tl-corner').getBoundingClientRect()
  const bad = []
  const at = (x, y, sel, what) => { const e = document.elementFromPoint(x, y)
    if (!e || !e.closest(sel)) bad.push({ what, x: Math.round(x), y: Math.round(y), got: e ? (e.className || e.tagName) + '' : null }) }
  for (let x = c.right + 6; x < sc.left + el.clientWidth - 8; x += 23) at(x, sc.top + 20, '.tl-ruler', 'ruler')
  for (let x = sc.left + 4; x < c.right - 4; x += 17) at(x, sc.top + 3, '.tl-corner', 'corner')
  for (let y = c.bottom + 4; y < sc.top + el.clientHeight - 4; y += 9) at(sc.left + 3, y, '.tl-track-head', 'track name')
  return bad
}"""


def main() -> int:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_tlscroll_"))
    files = make_media(tmp)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}, "notes": {}}
    chk, notes = results["checks"], results["notes"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hdr = register(page, "rosa")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Scroll", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(p) for p in files.values()])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 2", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=240000)
            media = {m["filename"].rsplit(".", 1)[0]: m["id"] for m in page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]}
            TALK, BROLL = media["talk"], media["broll"]

            # 4 video, 4 audio, 3 caption tracks; clips over 0–70 s (2800 px at 40 px/s)
            s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": "Many tracks"}).json()
            sid, tl = s["sequence"]["id"], s["timeline"]
            base = {t["id"]: t for t in tl["tracks"]}
            tracks = []
            for v in range(1, 5):
                t = dict(base["t_v1"]) if v == 1 else {"id": f"t_v{v}", "kind": "video", "name": f"Video {v}", "items": []}
                t["items"] = [item(f"v_{v}x{k}", TALK if (v + k) % 2 else BROLL, 3 * v + 16 * k, 0, 12 if (v + k) % 2 else 8,
                                   f"l_{v}x{k}" if v == 1 and (v + k) % 2 else None) for k in range(4)]
                tracks.append(t)
            for a in range(1, 5):
                t = dict(base[f"t_a{a}"]) if a <= 2 else {"id": f"t_a{a}", "kind": "audio", "name": f"Audio {a}", "role": "effects", "items": []}
                if a == 1:   # the linked sound of Video 1's talk clips
                    t["items"] = [item(f"a_1x{k}", TALK, 3 + 16 * k, 0, 12, f"l_1x{k}") for k in range(4) if (1 + k) % 2]
                else:
                    t["items"] = [item(f"a_{a}x{k}", TALK, 2 * a + 15 * k, 0, 12) for k in range(4)]
                tracks.append(t)
            for c in range(1, 4):
                t = dict(base["t_c1"]) if c == 1 else {"id": f"t_c{c}", "kind": "caption", "name": f"Captions {c}", "language": "en", "cues": []}
                t["cues"] = [cue(f"q_{c}x{k}", 1 + 2.5 * k + c * 0.3, 2.8 + 2.5 * k + c * 0.3) for k in range(26)]
                tracks.append(t)
            tl["tracks"] = tracks
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": tl, "reason": "manual"})
            assert r.ok, r.text()[:400]
            page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            page.wait_for_selector(".tl-clip", timeout=30000)
            page.wait_for_timeout(800)
            page.mouse.move(5, 5)                                         # no hover state in the timeline

            g0 = page.evaluate(GEOM)
            notes["layout"] = {"tracks": len(tracks), "client_h": g0["scroll"]["ch"], "scroll_h": g0["scroll"]["sh"],
                               "client_w": g0["scroll"]["cw"], "scroll_w": g0["scroll"]["sw"]}
            chk["timeline_is_vertically_and_horizontally_scrollable"] = (
                g0["scroll"]["sh"] > g0["scroll"]["ch"] * 1.5 and g0["scroll"]["sw"] > g0["scroll"]["cw"] + 800)

            def scroll_to(top, left):
                page.evaluate(f"() => {{ const e = document.querySelector('.tl-scroll'); e.scrollTop = {top}; e.scrollLeft = {left} }}")
                page.wait_for_timeout(350)
                return page.evaluate(GEOM)

            def bands(g):
                sc, c = g["scroll"], g["corner"]
                ruler = {"x": c["left"] + c["w"], "y": sc["top"], "width": sc["left"] + sc["cw"] - (c["left"] + c["w"]), "height": c["h"]}   # with its bottom border
                corner = {"x": c["left"], "y": c["top"], "width": c["w"], "height": c["h"]}
                heads = {"x": sc["left"], "y": sc["top"] + c["h"], "width": g["head_w"], "height": sc["ch"] - c["h"]}
                return {k: page.screenshot(clip=v) for k, v in (("ruler", ruler), ("corner", corner), ("heads", heads))}

            def sweep(tag, shots=None):
                """Top → middle → bottom → top at scrollLeft 0 and 800; ruler and corner compared with the top."""
                out, ok = {}, True
                for left in (0, 800):
                    g = scroll_to(0, left)
                    ref = bands(g)
                    if left == 0:
                        ref_corner = ref["corner"]
                    max_top = g["scroll"]["sh"] - g["scroll"]["ch"]
                    for name, top in (("top", 0), ("middle", max_top // 2), ("bottom", max_top), ("back_top", 0)):
                        g = scroll_to(top, left)
                        b = bands(g)
                        hits = page.evaluate(HITS)
                        sc = g["scroll"]
                        row = {
                            "scrollTop": sc["st"], "scrollLeft": sc["sl"],
                            "ruler_at_top": abs(g["ruler_top"] - sc["top"]) < 1,
                            "corner_at_top_left": abs(g["corner"]["top"] - sc["top"]) < 1 and abs(g["corner"]["left"] - sc["left"]) < 1,
                            "names_at_left": bool(g["head_lefts"]) and all(abs(x - sc["left"]) < 1 for x in g["head_lefts"]),
                            "ruler_pixels_changed": diff_pixels(ref["ruler"], b["ruler"]),
                            "corner_pixels_changed": diff_pixels(ref_corner, b["corner"]),
                            "hit_test_failures": hits[:5], "hit_test_failure_count": len(hits),
                        }
                        row["ok"] = (row["ruler_at_top"] and row["corner_at_top_left"] and row["names_at_left"]
                                     and row["ruler_pixels_changed"] == 0 and row["corner_pixels_changed"] == 0 and not hits)
                        ok = ok and row["ok"]
                        out[f"left{left}_{name}"] = row
                        if shots and left == 0 and name in shots:
                            page.locator(".tl-panel").screenshot(path=str(OUT / shots[name]))
                # horizontal: the name column is identical at scrollLeft 0 and 800 (middle of the vertical range)
                g = scroll_to(max_top // 2, 0); h0 = bands(g)["heads"]
                g = scroll_to(max_top // 2, 800); h1 = bands(g)["heads"]
                hits = page.evaluate(HITS)
                out["names_sticky_horizontally"] = {"pixels_changed": diff_pixels(h0, h1),
                                                    "names_at_left": all(abs(x - g["scroll"]["left"]) < 1 for x in g["head_lefts"]),
                                                    "hit_test_failure_count": len(hits)}
                names_ok = out["names_sticky_horizontally"]["pixels_changed"] == 0 and out["names_sticky_horizontally"]["names_at_left"] and not hits
                notes[tag] = out
                scroll_to(0, 0)
                return ok, names_ok

            # ── 1–2. Plain sweep ──────────────────────────────────────────────────────────
            ok, names_ok = sweep("plain")
            chk["plain_ruler_and_corner_stay_on_top_while_scrolling"] = ok
            chk["plain_track_names_sticky_horizontally"] = names_ok

            # ── 3. Selected clips, thumbnails and waveforms ───────────────────────────────
            page.wait_for_function("() => document.querySelectorAll('.tl-clip .clip-tile').length > 4 && document.querySelectorAll('.tl-clip .clip-wave').length > 4",
                                   timeout=120000)
            page.wait_for_timeout(500)
            page.locator(".tl-clip[data-clip=v_2x0]").click()
            page.locator(".tl-clip[data-clip=v_4x1]").click(modifiers=["Shift"])
            page.locator(".tl-clip[data-clip=a_3x0]").click(modifiers=["Shift"])
            page.mouse.move(5, 5)
            sel = page.evaluate("() => [...document.querySelectorAll('.tl-clip.selected')].map((c) => c.dataset.clip).sort()")
            notes["selected"] = sel
            chk["three_clips_selected_with_thumbnails_and_waveforms"] = len(sel) >= 3
            ok, names_ok = sweep("selected", shots={"top": "93-m6-timeline-scroll-top.png", "middle": "94-m6-timeline-scroll-middle.png",
                                                    "bottom": "95-m6-timeline-scroll-bottom.png"})
            chk["selected_ruler_and_corner_stay_on_top_while_scrolling"] = ok
            chk["selected_track_names_sticky_horizontally"] = names_ok

            # ── 4. Scrolled to the bottom: playhead knob and a clip drag preview ──────────
            g = scroll_to(10 ** 6, 0)
            knob = page.locator(".tl-playhead-knob").bounding_box()
            sc = g["scroll"]
            knob_in_ruler = knob is not None and sc["top"] <= knob["y"] and knob["y"] + knob["height"] <= sc["top"] + g["corner"]["h"]
            hit = page.evaluate(f"() => !!document.elementFromPoint({knob['x'] + knob['width'] / 2}, {knob['y'] + knob['height'] / 2})?.closest('.tl-playhead-grip')")
            tc0 = page.locator(".tl-tools .tl-timecode").inner_text()
            page.mouse.move(knob["x"] + knob["width"] / 2, knob["y"] + knob["height"] / 2); page.mouse.down()
            for k in range(1, 9):
                page.mouse.move(knob["x"] + knob["width"] / 2 + 25 * k, knob["y"] + knob["height"] / 2); page.wait_for_timeout(30)
            page.mouse.up(); page.wait_for_timeout(200)
            tc1 = page.locator(".tl-tools .tl-timecode").inner_text()
            knob1 = page.locator(".tl-playhead-knob").bounding_box()
            line = page.locator(".tl-playhead").bounding_box()
            notes["playhead_at_bottom"] = {"knob": knob, "knob_after": knob1, "timecode": [tc0, tc1], "line_x": line["x"] if line else None}
            chk["bottom_playhead_knob_visible_in_ruler_and_draggable"] = (knob_in_ruler and hit and tc1 != tc0
                                                                           and abs(knob1["x"] - knob["x"] - 200) < 3
                                                                           and line is not None and abs((line["x"] + line["width"] / 2) - (knob1["x"] + knob1["width"] / 2)) < 2)
            page.mouse.move(5, 5)
            ref_bands = bands(scroll_to(0, 0))                            # the ruler at the top, playhead at 5 s
            # a clip on the bottom audio track dragged onto its neighbour (an insert preview), then back
            def clips(d):
                return {i["id"]: (t["id"], i["start_us"], i["in_us"], i["out_us"]) for t in d["timeline"]["tracks"] if t["kind"] != "caption" for i in t["items"]}
            before = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()
            g = scroll_to(10 ** 6, 0)
            b = page.locator(".tl-clip[data-clip=a_4x1]").bounding_box()
            x0, y0 = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
            page.mouse.move(x0, y0); page.mouse.down()
            for k in range(1, 11):
                page.mouse.move(x0 - 400 * k / 10, y0); page.wait_for_timeout(30)
            page.wait_for_timeout(200)
            during = bands(page.evaluate(GEOM))
            preview = {"insert_line": page.locator("[data-testid=tl-insert-line]").count(),
                       "status": (page.locator("[data-testid=tl-drag-status]").inner_text() if page.locator("[data-testid=tl-drag-status]").count() else ""),
                       "ruler_pixels_changed_vs_top": diff_pixels(ref_bands["ruler"], during["ruler"]),
                       "corner_pixels_changed": diff_pixels(ref_bands["corner"], during["corner"])}
            page.locator(".tl-panel").screenshot(path=str(OUT / "96-m6-timeline-scroll-drag-preview.png"))
            hits = page.evaluate(HITS)
            for k in range(9, -1, -1):
                page.mouse.move(x0 - 400 * k / 10, y0); page.wait_for_timeout(30)
            page.mouse.up(); page.wait_for_timeout(2200)
            after = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()
            preview.update({"hit_test_failures": hits[:5], "returned_to_start": clips(after) == clips(before),
                            "revision": [before["sequence"]["revision"], after["sequence"]["revision"]]})
            notes["drag_preview_at_bottom"] = preview
            chk["bottom_drag_preview_shown_under_the_ruler"] = (preview["insert_line"] == 1 and "Insert" in preview["status"]
                                                                and preview["ruler_pixels_changed_vs_top"] == 0
                                                                and preview["corner_pixels_changed"] == 0 and not hits)
            chk["bottom_drag_back_to_start_changes_nothing"] = (preview["returned_to_start"]                     # and is no edit:
                                                                 and preview["revision"][0] == preview["revision"][1])  # same revision
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            server.kill()
    chk["no_console_errors"] = not results["console_errors"]
    (OUT / "e2e-m6-timeline-scroll-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    bad = [k for k, v in chk.items() if not v]
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{len(chk) - len(bad)}/{len(chk)}  console errors: {len(results['console_errors'])}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
