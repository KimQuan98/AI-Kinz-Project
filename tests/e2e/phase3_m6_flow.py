"""
Phase 3 / M6 editor flow in a real browser with the real worker (not part of pytest). PHASE3_M6_PLAN §10.5.

The plan's steps are filled in stage by stage; this file holds the ones whose code exists:
  8. Box selection: Shift+drag from an empty spot selects 3 clips on 2 tracks (and the announcement says so);
     Ctrl+Shift+drag adds to the selection; Escape during a drag cancels it. A plain drag over an empty
     track still moves the playhead, and a file dropped from the bin at the playhead is still added there.
  9. Tracks: rename and reorder (video and audio) in the TrackInspector; reordering a locked track is
     refused with a message and changes nothing; a reload restores names, order and the lock.
 11. Another user cannot read the sequence (404); 0 console errors; screenshots.
Added later: 1–2 and 4–5 (captions, S2), 7 (audio, S3), 3 and 6 (transcription and caption editing, S2/S4),
10 (the two-tab conflict on a caption edit, S2).

Writes screenshots 53–55 + e2e-m6-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_flow.py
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
PORT = 5069
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
SELECTED = "() => [...document.querySelectorAll('.tl-clip.selected')].map((c) => c.dataset.clip).sort()"
HEADS = "() => [...document.querySelectorAll('.tl-track-head')].map((h) => h.getAttribute('aria-label'))"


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


def clip(cid, mid, start, a, b):
    return {"id": cid, "media_id": mid, "start_us": int(start * S), "in_us": int(a * S), "out_us": int(b * S), "speed": 1}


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


def main() -> int:
    import videolib
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m6_"))
    clean = videolib.build("clean", tmp)
    tone = videolib.build("tone_wav", tmp)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}, "notes": {}}
    chk = results["checks"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hdr = register(page, "mara")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "M6 flow", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(clean), str(tone)])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 2", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
            media = {m["filename"]: m["id"] for m in page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]}
            C, T = media["clean.mp4"], media["tone_wav.wav"]
            # Video 1: two pictures (0–5 s, 6–10 s); Dialogue: a tone from 3 s to 8 s, empty before it.
            sid = make_seq(page, hdr, pid, "Boxes", {"t_v1": [clip("c_v1", C, 0, 0, 5), clip("c_v2", C, 6, 0, 4)],
                                                     "t_a1": [clip("c_t", T, 3, 0, 5)]})
            page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            page.wait_for_selector(".tl-clip[data-clip=c_v1]")
            page.evaluate("""() => { window.__ann = []; const el = document.querySelector('[data-testid=announce-polite]')
              new MutationObserver(() => window.__ann.push(el.textContent.trim())).observe(el, { childList: true, characterData: true, subtree: true }) }""")

            def box(cid):
                return page.locator(f".tl-clip[data-clip={cid}]").bounding_box()

            def lane(tid):
                return page.locator(f".tl-lane[data-track={tid}]").bounding_box()

            b1 = box("c_v1")
            pxs = b1["width"] / 5                            # pixels per second
            x_at = lambda s: b1["x"] + s * pxs
            y_v1 = lane("t_v1")["y"] + lane("t_v1")["height"] / 2
            y_a1 = lane("t_a1")["y"] + lane("t_a1")["height"] / 2

            def shift_drag(x0, y0, x1, y1, mods=("Shift",), hold=None):
                for k in mods:
                    page.keyboard.down(k)
                page.mouse.move(x0, y0); page.mouse.down()
                for k in range(1, 7):
                    page.mouse.move(x0 + (x1 - x0) * k / 6, y0 + (y1 - y0) * k / 6); page.wait_for_timeout(30)
                out = hold() if hold else None
                page.mouse.up()
                for k in reversed(mods):
                    page.keyboard.up(k)
                return out

            # ── 8. Box selection ──
            tc0 = page.locator(".tl-tools .tl-timecode").text_content()
            rect = shift_drag(x_at(1), y_a1, x_at(7), y_v1,
                              hold=lambda: page.evaluate("() => !!document.querySelector('.tl-box')"))
            page.wait_for_timeout(500)
            sel = page.evaluate(SELECTED)
            page.screenshot(path=str(OUT / "53-m6-box-selection.png"))
            chk["box_selects_3_clips_on_2_tracks"] = (rect and sel == ["c_t", "c_v1", "c_v2"]
                and page.locator(".tl-tools .tl-timecode").text_content() == tc0
                and any(t == "3 clips selected" for t in page.evaluate("() => window.__ann")))
            page.keyboard.press("Escape")
            shift_drag(x_at(5.3), y_v1, x_at(5.8), y_v1)     # an empty gap: nothing
            shift_drag(x_at(1), y_a1, x_at(2), y_a1)         # empty Dialogue before the tone: nothing
            empty = page.evaluate(SELECTED)
            shift_drag(x_at(5.3), y_v1, x_at(7), y_v1)       # c_v2 only
            shift_drag(x_at(1), y_a1, x_at(4), y_a1, mods=("Control", "Shift"))   # adds c_t
            added = page.evaluate(SELECTED)

            def cancel():
                page.keyboard.press("Escape")
                return page.evaluate("() => !!document.querySelector('.tl-box')")
            still_box = shift_drag(x_at(0.5), y_a1, x_at(9), y_v1, hold=cancel)
            after_cancel = page.evaluate(SELECTED)
            chk["box_add_with_ctrl_shift_and_escape_cancels"] = (empty == [] and added == ["c_t", "c_v2"]
                                                                and still_box is False and after_cancel == added)
            results["notes"]["box"] = {"first": sel, "empty": empty, "added": added, "after_cancel": after_cancel}
            # a plain drag over the empty part of the Dialogue track moves the playhead (no box, no selection change)
            page.mouse.move(x_at(1), y_a1); page.mouse.down()
            for k in range(1, 6):
                page.mouse.move(x_at(1 + k * 0.2), y_a1); page.wait_for_timeout(30)
            page.mouse.up(); page.wait_for_timeout(200)
            tc1 = page.locator(".tl-tools .tl-timecode").text_content()
            h, m_, s_, f = (int(v) for v in tc1.split(":"))
            ph_s = h * 3600 + m_ * 60 + s_ + f / 30
            chk["plain_drag_still_moves_the_playhead"] = abs(ph_s - 2.0) < 0.1 and not page.evaluate("() => !!document.querySelector('.tl-box')")
            # a bin drop at the playhead line on the empty Music track
            ph_x = page.locator(".tl-playhead").bounding_box()["x"] + 1
            ln = lane("t_a2")
            page.get_by_role("button", name="Select tone_wav.wav").drag_to(page.locator(".tl-lane[data-track=t_a2]"),
                target_position={"x": ph_x - ln["x"], "y": ln["height"] / 2})
            page.wait_for_function("() => document.querySelectorAll('.tl-lane[data-track=t_a2] .tl-clip').length === 1", timeout=10000)
            page.wait_for_timeout(2500)
            tl = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]
            dropped = next(t for t in tl["tracks"] if t["id"] == "t_a2")["items"]
            chk["bin_drop_at_the_playhead_still_works"] = len(dropped) == 1 and abs(dropped[0]["start_us"] - ph_s * S) <= 34_000

            # ── 9. Tracks: rename, reorder, locked refused, reload ──
            page.get_by_role("button", name="+ Video").click()
            page.get_by_role("button", name="Track settings: Video 2").click()
            name_in = page.locator(".track-inspector input.input")
            name_in.fill("Overlay"); name_in.press("Enter"); page.wait_for_timeout(200)
            page.locator(".track-inspector").get_by_role("button", name="Move down").click(); page.wait_for_timeout(200)
            page.locator(".track-inspector").get_by_label("Lock (no clip on it can be changed)").check(); page.wait_for_timeout(200)
            before_refused = page.evaluate(HEADS)
            page.locator(".track-inspector").get_by_role("button", name="Move up").click(); page.wait_for_timeout(200)
            refused = page.evaluate("() => document.querySelector('.tl-banner.err')?.textContent || ''")
            after_refused = page.evaluate(HEADS)
            page.get_by_role("button", name="Track settings: Music").click()
            name_in = page.locator(".track-inspector input.input")
            name_in.fill("  Score​  "); name_in.press("Enter"); page.wait_for_timeout(200)   # trimmed, format character removed
            page.locator(".track-inspector").get_by_role("button", name="Move up").click(); page.wait_for_timeout(200)
            page.locator(".track-inspector").get_by_label("Role").select_option("effects")
            page.screenshot(path=str(OUT / "54-m6-tracks.png"))
            heads = page.evaluate(HEADS)
            page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
            page.wait_for_timeout(500)
            page.reload(); page.wait_for_selector(".tl-clip[data-clip=c_v1]")
            heads_reload = page.evaluate(HEADS)
            tl = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]
            names = [(t["kind"], t["name"], t["locked"]) for t in tl["tracks"]]
            results["notes"]["tracks"] = {"before_refused": before_refused, "after_refused": after_refused, "refused": refused,
                                          "heads": heads, "heads_after_reload": heads_reload, "saved": names}
            chk["tracks_rename_and_reorder"] = (names[:4] == [("video", "Video 1", False), ("video", "Overlay", True),
                                                              ("audio", "Score", False), ("audio", "Dialogue", False)]
                                                and next(t for t in tl["tracks"] if t["name"] == "Score")["role"] == "effects")
            chk["locked_reorder_refused"] = "is locked" in refused and after_refused == before_refused
            chk["reload_restores_tracks"] = heads_reload == heads and heads_reload[1].startswith("Overlay, video track, locked")
            page.screenshot(path=str(OUT / "55-m6-tracks-after-reload.png"))

            # ── 11. Another user ──
            other = browser.new_context().new_page()
            register(other, "otto")
            chk["other_user_gets_404"] = other.request.get(f"{BASE}/api/v2/sequences/{sid}").status == 404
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
    (OUT / "e2e-m6-results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{results['passed']}/{results['total']}  console errors: {len(results['console_errors'])}")
    return 0 if all(chk.values()) and not results["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
