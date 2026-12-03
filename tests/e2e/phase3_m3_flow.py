"""
Phase 3 / M3 in a real browser with the real worker (not part of pytest).

Builds an edit with the mouse and keyboard only, then checks what was saved:
  * drag files from the media bin onto tracks (a video with sound → linked
    picture + sound), move with snapping, trim, split, ripple delete,
    undo/redo, clip controls in the Inspector, add a track
  * Quick preview plays the timeline from the preview copies and follows edits
  * reload: the edit, zoom and scroll come back
  * wheel: Ctrl+wheel zooms around the pointer (the clip edge under the
    pointer stays at the same x), at both limits; Shift+wheel scrolls time;
    the plain wheel does not zoom; zooming never creates a revision
  * Zoom to Fit shows the whole sequence

Writes screenshots + e2e-m3-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m3_flow.py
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
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5063
BASE = f"http://127.0.0.1:{PORT}"
SEC = 1_000_000


def make_media(tmp: Path) -> dict:
    sys.path.insert(0, str(ROOT))
    from processors import FFMPEG

    def ff(*a):
        subprocess.run([FFMPEG, "-v", "error", "-y", *a], check=True)
    out = {"talk": tmp / "talk.mp4", "broll": tmp / "broll.mp4", "music": tmp / "music.mp3"}
    ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=10", "-f", "lavfi", "-i", "sine=frequency=330:duration=10",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out["talk"]))
    ff("-f", "lavfi", "-i", "smptehdbars=s=1280x720:r=30:d=6", "-c:v", "libx264", "-preset", "ultrafast",
       "-pix_fmt", "yuv420p", str(out["broll"]))
    ff("-f", "lavfi", "-i", "sine=frequency=220:duration=20", "-c:a", "libmp3lame", str(out["music"]))
    return out


def wait_up(url, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url + "/login", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("server did not start")


def main() -> int:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m3_"))
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    files = make_media(tmp)
    log_path = tmp / "server.log"
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(log_path, "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}}
    chk = results["checks"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            page.goto(f"{BASE}/register"); page.wait_for_timeout(2500)
            page.fill("input[name=username]", "maya"); page.fill("input[name=email]", "maya@example.test")
            page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
            page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(1200)
            page.goto(f"{BASE}/login"); page.wait_for_timeout(2500)
            page.fill("input[name=identifier]", "maya"); page.fill("input[name=password]", "secret123")
            page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")   # / now forwards to the Studio
            token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
            hdr = {"X-CSRFToken": token, "Origin": BASE}
            proj = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                     data={"name": "Trip", "kind": "video"}).json()["project"]
            seq = page.request.post(f"{BASE}/api/v2/projects/{proj['id']}/sequences", headers=hdr,
                                    data={"name": "Rough cut"}).json()
            sid = seq["sequence"]["id"]

            def server_doc():
                return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()

            def items(doc, track):
                return next(t for t in doc["timeline"]["tracks"] if t["id"] == track)["items"]

            def wait_saved():
                page.wait_for_selector(".save-state.ok", timeout=15000)

            page.goto(f"{BASE}/studio/video?project={proj['id']}&seq={sid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(files["talk"]), str(files["broll"]), str(files["music"])])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 3", timeout=60000)
            page.wait_for_function("() => document.querySelectorAll('.rail-list .filmstrip-frame').length === 2"
                                   " && !document.querySelector('.prep-badge')", timeout=120000)
            page.wait_for_selector(".tl-lane[data-track=t_v1]")

            PPS0 = 40                                      # default zoom: 40 px per second

            def lane_x(track, seconds):
                box = page.locator(f".tl-lane[data-track={track}]").bounding_box()
                return box["x"] + seconds * PPS0, box["y"] + box["height"] / 2

            def drop(thumb_name, track, seconds):
                src = page.get_by_role("button", name=f"Select {thumb_name}")
                x, y = lane_x(track, seconds)
                box = page.locator(f".tl-lane[data-track={track}]").bounding_box()
                src.drag_to(page.locator(f".tl-lane[data-track={track}]"),
                            target_position={"x": x - box["x"], "y": box["height"] / 2})

            # 1. Drag from the bin onto the tracks.
            drop("talk.mp4", "t_v1", 0)
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 2", timeout=10000)
            drop("broll.mp4", "t_v1", 13)
            drop("music.mp3", "t_a2", 0)
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 4", timeout=10000)
            wait_saved()
            d = server_doc()
            v = items(d, "t_v1")
            chk["drag_from_bin_linked"] = (len(v) == 2 and len(items(d, "t_a1")) == 1 and v[0]["link"]
                                          and v[0]["link"] == items(d, "t_a1")[0]["link"] and len(items(d, "t_a2")) == 1)
            results["broll_drop_start"] = v[1]["start_us"]

            # 2. Move the b-roll left until it snaps to the end of the talk clip (10 s).
            broll = page.locator(f".tl-clip[data-clip={v[1]['id']}]")
            bb = broll.bounding_box()
            pps = bb["width"] / 6
            page.mouse.move(bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2)
            page.mouse.down()
            target_dx = (10 * SEC - v[1]["start_us"]) / SEC * pps + 4       # 4 px off: snapping fixes it
            for k in range(1, 11):
                page.mouse.move(bb["x"] + bb["width"] / 2 + target_dx * k / 10, bb["y"] + bb["height"] / 2)
            page.mouse.up()
            wait_saved()
            d = server_doc()
            chk["move_snaps_to_edge"] = items(d, "t_v1")[1]["start_us"] == 10 * SEC

            # 3. Trim the end of the talk clip by ~2 s (its sound follows).
            talk = page.locator(f".tl-clip[data-clip={v[0]['id']}]")
            tb = talk.bounding_box()
            page.mouse.move(tb["x"] + tb["width"] - 2, tb["y"] + tb["height"] / 2)
            page.mouse.down()
            for k in range(1, 9):
                page.mouse.move(tb["x"] + tb["width"] - 2 - 2 * pps * k / 8, tb["y"] + tb["height"] / 2)
            page.mouse.up()
            wait_saved()
            d = server_doc()
            tv, ta = items(d, "t_v1")[0], items(d, "t_a1")[0]
            results["trimmed_out"] = tv["out_us"]
            chk["trim_end_with_linked_sound"] = (7_500_000 <= tv["out_us"] <= 8_500_000 and tv["out_us"] == ta["out_us"])
            page.screenshot(path=str(OUT / "20-timeline-edit.png"))

            # 4. Split at 4 s (click the ruler, press S).
            ruler = page.locator(".tl-ruler").bounding_box()
            page.mouse.click(ruler["x"] + 4 * pps, ruler["y"] + 10)
            page.keyboard.press("Escape")
            page.keyboard.press("s")
            # nothing selected: every clip under the playhead is split (talk picture + sound, and the music)
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 7", timeout=5000)
            wait_saved()
            d = server_doc()
            v = items(d, "t_v1")
            chk["split_at_playhead"] = (len(v) == 3 and len(items(d, "t_a1")) == 2 and len(items(d, "t_a2")) == 2
                                        and v[0]["out_us"] == v[1]["in_us"] and abs(v[1]["start_us"] - 4 * SEC) <= 34_000)

            # 5. Ripple delete the first half; then undo and redo.
            page.locator(f".tl-clip[data-clip={v[0]['id']}]").click(position={"x": 30, "y": 15})
            page.keyboard.press("Shift+Delete")
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 5", timeout=5000)
            wait_saved()
            d = server_doc()
            after_ripple = items(d, "t_v1")
            chk["ripple_delete_closes_gap"] = after_ripple[0]["start_us"] == 0 and len(after_ripple) == 2
            page.keyboard.press("Control+z")
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 7", timeout=5000)
            wait_saved()
            chk["undo"] = len(items(server_doc(), "t_v1")) == 3
            page.keyboard.press("Control+Shift+z")
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 5", timeout=5000)
            wait_saved()
            chk["redo"] = len(items(server_doc(), "t_v1")) == 2

            # 6. Clip controls: fade in on the dialogue clip; speed 2 on the b-roll.
            d = server_doc()
            a0 = items(d, "t_a1")[0]
            page.locator(f".tl-clip[data-clip={a0['id']}]").click(position={"x": 30, "y": 15})
            page.wait_for_selector(".clip-inspector")
            fade = page.locator(".clip-inspector label:has-text('Fade in') input")
            fade.fill("1"); fade.press("Enter")
            wait_saved()
            chk["clip_fade_in"] = items(server_doc(), "t_a1")[0]["fade_in_us"] == SEC
            b = items(server_doc(), "t_v1")[-1]
            page.locator(f".tl-clip[data-clip={b['id']}]").click(position={"x": 30, "y": 15})
            sp = page.locator(".clip-inspector label:has-text('Speed') input")
            sp.fill("2"); sp.press("Enter")
            wait_saved()
            b2 = items(server_doc(), "t_v1")[-1]
            chk["clip_speed"] = b2["speed"] == 2 and (b2["out_us"] - b2["in_us"]) / 2 == 3 * SEC
            page.locator(".assist").screenshot(path=str(OUT / "21-clip-inspector.png"))

            # 7. Add a video track.
            page.get_by_role("button", name="+ Video").click()
            wait_saved()
            chk["add_track"] = sum(1 for t in server_doc()["timeline"]["tracks"] if t["kind"] == "video") == 2

            # 8. Quick preview plays the timeline from the proxies and follows edits.
            page.keyboard.press("Escape")
            page.get_by_role("tab", name="Quick preview").click()
            page.get_by_role("button", name="Go to start").click()
            page.get_by_role("button", name="Play", exact=True).click()
            page.wait_for_timeout(1800)
            qp = page.evaluate("() => { const v = [...document.querySelectorAll('.qp video')].find((e) => e.style.visibility !== 'hidden') || document.querySelector('.qp video'); return {src: v.currentSrc || v.src,"
                               " t: v.currentTime, paused: v.paused} }")
            tc = page.locator(".qp-bar .tl-timecode").inner_text()
            page.get_by_role("button", name="Pause", exact=True).click()
            results["quick_preview"] = {**qp, "timecode": tc}
            chk["quick_preview_plays_proxy"] = "/derivatives/proxy" in qp["src"] and qp["t"] > 1.0 and not tc.startswith("0:00:00:")
            # jump to the b-roll part (after the talk) → the picture switches to the b-roll proxy at the right time
            d = server_doc()
            b = items(d, "t_v1")[-1]
            target_s = (b["start_us"] + SEC) / SEC
            page.mouse.click(ruler["x"] + target_s * pps, ruler["y"] + 10)
            page.wait_for_timeout(700)
            qp2 = page.evaluate("() => { const v = [...document.querySelectorAll('.qp video')].find((e) => e.style.visibility !== 'hidden') || document.querySelector('.qp video'); return {src: v.currentSrc || v.src, t: v.currentTime} }")
            results["quick_preview_seek"] = qp2
            media = page.request.get(f"{BASE}/api/v2/projects/{proj['id']}").json()["media"]
            broll_id = next(m["id"] for m in media if m["filename"] == "broll.mp4")
            chk["quick_preview_follows_edit"] = broll_id in qp2["src"] and abs(qp2["t"] - (b["in_us"] / SEC + 2.0)) < 0.25
            page.screenshot(path=str(OUT / "22-quick-preview.png"))

            # 9. Wheel: Ctrl+wheel zooms around the pointer; no revision is created.
            rev_before = server_doc()["sequence"]["revision"]
            scroll = page.locator(".tl-scroll")
            edge_clip = page.locator(f".tl-clip[data-clip={b['id']}]")

            def clip_left():
                return edge_clip.bounding_box()["x"]
            x0 = clip_left()                 # the pointer exactly on the clip's left edge
            sb = scroll.bounding_box()
            page.mouse.move(x0, sb["y"] + 60)
            widths = []
            # in 4 notches, out 3: the view stays scrolled away from 0:00, so the anchor can always hold
            # (zooming out with 0:00 at the left edge keeps 0:00 there instead; see zoom.test.ts)
            for direction, count in ((-100, 4), (100, 3)):
                page.keyboard.down("Control")
                for _ in range(count):
                    page.mouse.wheel(0, direction)
                    page.wait_for_timeout(60)
                page.keyboard.up("Control")
                page.wait_for_timeout(200)
                widths.append(edge_clip.bounding_box()["width"])
            drift = abs(clip_left() - x0)
            results["zoom_anchor_drift_px"] = round(drift, 2)
            results["zoom_widths"] = widths
            chk["ctrl_wheel_zooms_around_pointer"] = drift <= 1.5 and widths[1] < widths[0]
            # a fast spin: 8 notches without waiting between them
            page.keyboard.down("Control")
            for _ in range(8):
                page.mouse.wheel(0, -100)
            page.keyboard.up("Control")
            page.wait_for_timeout(300)
            results["fast_spin_drift_px"] = round(abs(clip_left() - x0), 2)
            chk["fast_wheel_spin_stays_anchored"] = abs(clip_left() - x0) <= 1.5
            # limits: many notches in; still anchored at the max scale
            page.keyboard.down("Control")
            for _ in range(40):
                page.mouse.wheel(0, -100)
            page.keyboard.up("Control")
            # 3 s at the 400 px/s maximum = 1200 px; wait for the last render instead of a fixed delay
            page.wait_for_function(f"() => Math.abs(document.querySelector('[data-clip={b['id']}]')"
                                   f".getBoundingClientRect().width - 1200) < 1", timeout=10000)
            page.wait_for_timeout(200)
            w_max = edge_clip.bounding_box()["width"]
            results["limit_drift_px"] = round(abs(clip_left() - x0), 2)
            page.keyboard.down("Control")
            page.mouse.wheel(0, -100)
            page.keyboard.up("Control")
            page.wait_for_timeout(200)
            chk["zoom_stops_at_limit"] = abs(edge_clip.bounding_box()["width"] - w_max) < 0.5 and abs(clip_left() - x0) <= 1.5
            # Shift+wheel scrolls along the timeline; the plain wheel never zooms
            sl0 = page.evaluate("() => document.querySelector('.tl-scroll').scrollLeft")
            page.keyboard.down("Shift"); page.mouse.wheel(0, 300); page.keyboard.up("Shift")
            page.wait_for_timeout(200)
            sl1 = page.evaluate("() => document.querySelector('.tl-scroll').scrollLeft")
            w_before = edge_clip.bounding_box()["width"]
            page.mouse.wheel(0, 200)
            page.wait_for_timeout(200)
            chk["shift_wheel_scrolls_time"] = sl1 > sl0
            chk["plain_wheel_does_not_zoom"] = abs(edge_clip.bounding_box()["width"] - w_before) < 0.5
            page.wait_for_timeout(600)
            d = server_doc()
            chk["zoom_creates_no_revision"] = d["sequence"]["revision"] == rev_before
            # Zoom to Fit: everything visible
            page.get_by_role("button", name="Zoom to fit").click()
            page.wait_for_timeout(300)
            last = page.locator(".tl-clip").last.bounding_box()
            chk["zoom_to_fit"] = last["x"] + last["width"] <= sb["x"] + sb["width"] and page.locator(".tl-clip").first.bounding_box()["x"] >= sb["x"]
            page.screenshot(path=str(OUT / "23-zoom-to-fit.png"))
            fit_width = edge_clip.bounding_box()["width"]
            page.wait_for_timeout(500)
            chk["fit_creates_no_revision"] = server_doc()["sequence"]["revision"] == rev_before

            # 10. Reload: the edit and the view come back.
            before = server_doc()["timeline"]
            page.reload()
            page.wait_for_selector(".tl-clip", timeout=20000)
            page.wait_for_timeout(800)
            after = server_doc()["timeline"]
            chk["reload_restores_edit"] = before == after and page.locator(".tl-clip").count() == 5
            chk["reload_restores_zoom"] = abs(page.locator(f".tl-clip[data-clip={b['id']}]").bounding_box()["width"] - fit_width) < 1
            chk["reload_creates_no_revision"] = server_doc()["sequence"]["revision"] == rev_before
            # keep working after reload: a new split saves on top
            page.mouse.click(ruler["x"] + 20, ruler["y"] + 10)
            page.keyboard.press("s")
            wait_saved()
            chk["keeps_working_after_reload"] = server_doc()["sequence"]["revision"] == rev_before + 1
            page.screenshot(path=str(OUT / "24-after-reload.png"))
            browser.close()
    except Exception as exc:
        results["error"] = f"{type(exc).__name__}: {str(exc)[:600]}"
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            pass
        results["server_log_tail"] = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
    (OUT / "e2e-m3-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in results.items() if k != "server_log_tail"}, indent=2))
    bad = results.get("error") or results["console_errors"] or not all(results["checks"].values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
