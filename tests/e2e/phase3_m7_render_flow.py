"""
Phase 3 M7: rendering and export in a real Edge browser against a real server (PHASE3_PLAN §4, §10 M7).

Generated fixtures only (frame-numbered pattern clips with a tone; a jittering test card). Testing123.mp4 is never read.

  1. Transition inspector: select the second clip, choose "Cross dissolve", 10 frames → saved; the linked sound gets a
     crossfade of the same length; Remove and add again (undo-able commands).
  2. Picture controls: the first clip's look "Black and white" → saved as an allow-listed effect.
  3. Rendered preview (light lane): renders the saved revision; the file the browser plays is decoded frame by frame —
     pure A before the transition span [C−L, C+R), pure B after it, the dissolve inside, A in black and white, the
     frame count of the sequence; "Render again" after an edit says the preview is out of date and reuses parts.
  4. Export (stage bar, beside Original; no longer an AI Assistant tab, whose tabs are Inspector, Analyze, Auto Edit,
     Captions, Audio) → Export manager → MP4 H.264 Standard with captions burned in → history row (progress, Done,
     download link); the exported file: frame count, caption pixels on the cue's frames only, revision pinned, named
     "<seq> (rev N).mp4".
  5. A WAV export of the same revision; −16 LUFS loudness measured within ±1 LU.
  5b. Retry: a render cancelled at once → Retry clicked three times in one go → one request, the same entry (same job,
     attempt 2) goes back to rendering and becomes Done with its download; no new entry, one export file per render.
  5c. Delete: a done WAV render and a cancelled one ticked → Delete selected → the confirmation warns that the
     file is deleted for good → Cancel keeps both → Delete permanently: one request, both entries gone, the WAV
     export gone from the project (404, not among removed items), the other renders and their files kept.
  5d. A ticked, cancelled render with the delete confirmation open → Retry: unticked, confirmation closed; it runs
     and ends unticked with no confirmation; a new tick selects it again.
     The AI Assistant's five tabs share one row at 1280, 1400, 1600 and 1920 px wide windows.
     The manager on a narrow window: one column, full screen, the history still reachable.
  6. Stabilise: the jittering clip → "Use the stabilised version" swaps the clip and its linked sound to the new file;
     the original's bytes are unchanged.
  7. Quick preview still plays (unchanged), no console errors.

Writes e2e-m7-render-results.json and screenshots to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m7_render_flow.py
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5077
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


def make_files(d: Path):
    import renderlib as rl
    from processors import FFMPEG
    sr = 48000
    t = np.arange(4 * sr) / sr
    f = {}
    for name, sid, colour, hz in (("clip_a.mp4", 1, (200, 40, 40), 440), ("clip_b.mp4", 2, (40, 40, 200), 660)):
        x = 0.2 * np.sin(2 * np.pi * hz * t) * (0.8 + 0.2 * np.sin(2 * np.pi * 2 * t))
        wav = rl.write_wav(d / (name + ".wav"), np.stack([x, x], 1), sr)
        f[name] = rl.encode_frames(d / name, (rl.pattern_frame(i, sid, colour=colour) for i in range(120)), rl.PW, rl.PH,
                                   "30/1", audio=wav)
    f["shaky.mp4"] = d / "shaky.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=480x360:r=30:d=3", "-f", "lavfi", "-i",
                    "sine=frequency=330:duration=3", "-shortest", "-vf", "crop=320:240:80+40*sin(n*1.7):60+30*cos(n*2.3)",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f["shaky.mp4"])],
                   check=True)
    return f


def main() -> int:
    from playwright.sync_api import sync_playwright
    import renderlib as rl
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m7render_"))
    files = make_files(tmp)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}, "notes": {}}
    chk, notes = results["checks"], results["notes"]
    browser = None
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, accept_downloads=True)
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hdr = register(page, "renderer")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Render", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(p) for p in files.values()])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 3", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=240000)
            media = {m["filename"]: m for m in page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]}
            A, B, SH = media["clip_a.mp4"]["id"], media["clip_b.mp4"]["id"], media["shaky.mp4"]["id"]

            # A [0, 2 s) and B [2 s, 4 s), picture + sound linked; a caption on frames [30, 60); the shaky clip after a gap
            s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr,
                                  data={"name": "Launch cut", "settings": {"width": 640, "height": 360}}).json()
            sid = s["sequence"]["id"]
            tl = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]
            tr = {t["id"]: t for t in tl["tracks"]}
            tr["t_v1"]["items"] = [
                {"id": "c_a", "media_id": A, "start_us": 0, "in_us": 0, "out_us": 2 * S, "link": "l_a"},
                {"id": "c_b", "media_id": B, "start_us": 2 * S, "in_us": 1 * S, "out_us": 3 * S, "link": "l_b"},
                {"id": "c_s", "media_id": SH, "start_us": 5 * S, "in_us": 0, "out_us": 2 * S, "link": "l_s"}]
            tr["t_a1"]["items"] = [
                {"id": "c_aa", "media_id": A, "start_us": 0, "in_us": 0, "out_us": 2 * S, "link": "l_a"},
                {"id": "c_ba", "media_id": B, "start_us": 2 * S, "in_us": 1 * S, "out_us": 3 * S, "link": "l_b"},
                {"id": "c_sa", "media_id": SH, "start_us": 5 * S, "in_us": 0, "out_us": 2 * S, "link": "l_s"}]
            cap = next(t for t in tl["tracks"] if t["kind"] == "caption")
            cap["cues"] = [{"id": "q_1", "start_us": 1 * S, "end_us": 2 * S, "text": "LAUNCH"}]
            cap["style"] = {**cap["style"], "size": 64, "outline_px": 0, "color": "#FFFFFF", "position": "bottom", "margin_v": 30}
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": tl, "reason": "manual", "label": "setup"})
            assert r.ok, r.text()[:400]
            page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            page.wait_for_selector("[data-clip='c_b']")

            def server_doc():
                return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()

            def saved():
                page.wait_for_timeout(1200)
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=20000)

            def item(doc, iid):
                return next(i for t in doc["timeline"]["tracks"] if t["kind"] != "caption" for i in t["items"] if i["id"] == iid)

            # 1. transition inspector
            page.click("[data-clip='c_b']")
            page.get_by_role("tab", name="Inspector").click()
            page.wait_for_selector(".tr-inspector select")
            page.locator(".tr-inspector select").select_option("fade")
            saved()
            num = page.locator(".tr-inspector input[type=number]")
            num.fill("10"); num.press("Enter")
            saved()
            d = server_doc()
            chk["transition_saved"] = item(d, "c_b")["transition_in"] == {"type": "fade", "duration_us": 333334}
            chk["linked_crossfade_saved"] = item(d, "c_ba")["transition_in"] == {"type": "crossfade", "duration_us": 333334}
            notes["transition"] = [item(d, "c_b")["transition_in"], item(d, "c_ba")["transition_in"]]
            page.locator(".tr-inspector").screenshot(path=str(OUT / "m7-transition-inspector.png"))

            # 2. picture controls: A in black and white
            page.click("[data-clip='c_a']")
            page.locator("fieldset[aria-label='Look and colour'] select").select_option("bw")
            saved()
            d = server_doc()
            chk["look_saved"] = item(d, "c_a")["effects"] == [{"op": "look", "params": {"preset": "bw"}}]
            look = page.locator("fieldset[aria-label='Look and colour']")
            look.scroll_into_view_if_needed()
            look.screenshot(path=str(OUT / "m7-picture-controls.png"))
            rev = d["sequence"]["revision"]

            # 3. Rendered preview
            page.get_by_role("tab", name="Rendered preview").click()
            page.get_by_role("button", name="Render preview").click()
            page.wait_for_selector("[data-testid=rendered-video]", timeout=240000)
            src = page.get_attribute("[data-testid=rendered-video]", "src")
            pv = tmp / "preview.mp4"
            pv.write_bytes(page.request.get(BASE + src).body())
            got = rl.decode_all(pv)
            total = 7 * 30
            # cut at frame 60, d = 10 → span [55, 65); A from source 0, B from source frame 30
            chk["preview_frame_count"] = len(got) == total
            chk["preview_a_exact_before_span"] = got[:55] == [(1, k) for k in range(55)]
            chk["preview_b_exact_after_span"] = got[65:120] == [(2, 30 + 5 + k) for k in range(55)]
            g = rl.read_rgb(pv, 64, 36)
            # A's background (red) is grey in black and white; B's (blue) keeps its colour
            a_px, b_px = g[20, 30, 10].astype(int), g[100, 30, 10].astype(int)
            chk["preview_look_applied"] = max(a_px) - min(a_px) < 25 and b_px[2] - b_px[0] > 60
            mix = [g[k, 30, 10].astype(int) for k in range(54, 66)]
            chk["preview_dissolve_inside_span"] = all(m[2] - m[0] < 60 for m in mix[:2]) and mix[-1][2] - mix[-1][0] > 60
            notes["preview_text"] = page.locator(".rp-bar").inner_text()
            page.evaluate("""() => new Promise((ok) => { const v = document.querySelector('[data-testid=rendered-video]');
                v.addEventListener('seeked', () => ok(), { once: true }); v.currentTime = 1.5 })""")
            page.wait_for_function("() => document.querySelector('[data-testid=rendered-video]').readyState >= 2")
            page.locator(".stage-canvas").screenshot(path=str(OUT / "m7-rendered-preview.png"))

            # stale after an edit, then reuse
            page.get_by_role("tab", name="Quick preview").click()
            # a sound-only edit (the shaky clip's volume): the picture parts are reused, only the mix is redone
            page.click("[data-clip='c_sa']")
            sl = page.locator(".clip-inspector input[type=range]").first      # clip volume
            sl.focus(); page.keyboard.press("ArrowLeft"); page.keyboard.up("ArrowLeft")
            saved()
            rev2 = server_doc()["sequence"]["revision"]
            page.get_by_role("tab", name="Rendered preview").click()
            page.wait_for_selector("text=The timeline changed after this preview")
            chk["preview_marked_stale"] = rev2 > rev
            page.get_by_role("button", name="Render again").click()
            page.wait_for_function(f"() => !document.querySelector('.rp-progress') && document.querySelector('.rp-bar')?.textContent.includes('Revision {rev2} ')",
                                   timeout=240000)
            txt = page.locator(".rp-bar").inner_text()
            notes["preview_again_text"] = txt
            chk["preview_reuses_parts"] = "0 of 1 part rendered, 1 reused" in txt
            chk["quick_preview_present"] = page.get_by_role("tab", name="Quick preview").count() == 1

            # 4. Export manager (stage bar): MP4 H.264 standard, captions burned in
            tabs = page.locator(".assist-head [role=tab]").all_inner_texts()
            notes["assistant_tabs"] = tabs
            chk["assistant_has_no_export_tab"] = [t.strip() for t in tabs] == ["Inspector", "Analyze", "Auto Edit", "Captions", "Audio"]
            page.locator(".rail-list .thumb").first.click()
            bar = page.locator(".stage-bar .stage-actions")
            bar.get_by_role("link", name="Original").wait_for(timeout=10000)
            chk["export_button_beside_original"] = [t.strip() for t in bar.locator("> *").all_inner_texts()] == ["Original", "Export"]
            page.locator(".stage-bar").screenshot(path=str(OUT / "m7-export-button.png"))
            # A smaller window: the stage bar stays one row (the preview keeps its height); Original and
            # Export show their icons and keep their names.
            one_row_h = page.locator(".stage-bar").bounding_box()["height"]
            page.set_viewport_size({"width": 1400, "height": 900})
            page.wait_for_timeout(400)
            small_h = page.locator(".stage-bar").bounding_box()["height"]
            notes["stage_bar_height"] = {"1600": one_row_h, "1400": small_h}
            chk["stage_bar_one_row_in_smaller_window"] = (
                small_h <= one_row_h + 1 and bar.get_by_role("link", name="Original").is_visible()
                and bar.get_by_role("button", name="Export", exact=True).is_visible())
            page.locator(".stage-bar").screenshot(path=str(OUT / "m7-export-button-compact.png"))
            # the five AI Assistant tabs share one row (no second row, nothing scrolled out of view)
            tabs_js = """() => { const l = document.querySelector('.assist-head [role=tablist]') ?? document.querySelector('.assist-head .tabs');
                const t = [...document.querySelectorAll('.assist-head [role=tab]')].map((e) => e.getBoundingClientRect());
                return { tops: t.map((r) => Math.round(r.top)), overflow: l.scrollWidth - l.clientWidth,
                         right: Math.round(Math.max(...t.map((r) => r.right))), box: Math.round(l.getBoundingClientRect().right) } }"""
            tab_rows = {}
            for vw, vh in ((1400, 900), (1280, 800), (1600, 1000), (1920, 1080)):
                page.set_viewport_size({"width": vw, "height": vh})
                page.wait_for_timeout(300)
                tab_rows[f"{vw}x{vh}"] = page.evaluate(tabs_js)
            notes["assistant_tab_rows"] = tab_rows
            chk["assistant_tabs_one_row"] = all(len(set(v["tops"])) == 1 and v["overflow"] <= 0 and v["right"] <= v["box"]
                                                for v in tab_rows.values())
            page.set_viewport_size({"width": 1280, "height": 800})
            page.wait_for_timeout(300)
            page.locator(".assist-head").screenshot(path=str(OUT / "m7-assistant-tabs-one-row.png"))
            page.set_viewport_size({"width": 1600, "height": 1000})
            page.wait_for_timeout(400)
            bar.get_by_role("button", name="Export", exact=True).click()
            dlg = page.get_by_role("dialog", name="Export")
            dlg.wait_for()
            dlg.locator(".render-new select").first.wait_for()
            dlg.locator(".render-new select").first.select_option("mp4_h264")
            page.wait_for_timeout(200)
            box = dlg.bounding_box()
            notes["manager_box"] = box
            chk["manager_is_wide"] = box["width"] >= 1000
            chk["history_scrolls"] = page.evaluate(
                "() => getComputedStyle(document.querySelector('.em-history .render-list')).overflowY") == "auto"
            dlg.screenshot(path=str(OUT / "m7-render-dialog.png"))
            dlg.get_by_role("button", name="Render", exact=True).click()
            page.wait_for_selector(".render-row[data-status='completed'] a.btn", timeout=300000)
            dlg.screenshot(path=str(OUT / "m7-render-history.png"))
            hist = page.request.get(f"{BASE}/api/v2/sequences/{sid}/renders").json()["renders"]
            h = hist[0]
            rev_now = server_doc()["sequence"]["revision"]
            chk["export_named_after_revision"] = h["output"]["filename"] == f"Launch cut (rev {rev_now}).mp4"
            chk["export_pinned_revision"] = h["revision"] == rev_now
            ex = tmp / "export.mp4"
            ex.write_bytes(page.request.get(BASE + h["output"]["url"]).body())
            gg = rl.read_gray(ex, 320, 180)
            chk["export_frame_count"] = len(gg) == total
            band = slice(110, 175)
            textish = [int((gg[k][band] > 235).sum()) for k in range(len(gg))]
            on = [k for k, v in enumerate(textish) if v > 40]
            notes["caption_frames"] = [on[0], on[-1]] if on else None
            chk["caption_burned_on_cue_frames_only"] = bool(on) and on[0] == 30 and on[-1] == 59 and len(on) == 30
            notes["export_result"] = h["result"]

            # 5. WAV of the same revision at −16 LUFS (the manager stays open)
            dlg.locator(".render-new select").first.select_option("wav")
            dlg.locator(".render-new label:has-text('Loudness') select").select_option("-16")
            dlg.get_by_role("button", name="Render", exact=True).click()
            page.wait_for_function("() => document.querySelectorAll(\".render-row[data-status='completed'] a.btn\").length >= 2",
                                   timeout=300000)
            w = page.request.get(f"{BASE}/api/v2/sequences/{sid}/renders").json()["renders"][0]
            wav = tmp / "export.wav"
            wav.write_bytes(page.request.get(BASE + w["output"]["url"]).body())
            loud = rl.ebur128(wav)
            notes["wav_loudness"] = loud
            chk["wav_loudness_within_1lu"] = abs(loud["integrated_lufs"] + 16) <= 1.0

            # 5b. Retry: cancel a render at once, then Retry clicked three times in one go
            retry_posts = []
            page.on("request", lambda rq: rq.method == "POST" and rq.url.endswith("/retry") and retry_posts.append(rq.url))
            dlg.locator(".render-new select").first.select_option("mov_prores")
            n_before = len(page.request.get(f"{BASE}/api/v2/sequences/{sid}/renders").json()["renders"])
            dlg.get_by_role("button", name="Render", exact=True).click()
            page.wait_for_function(f"() => document.querySelectorAll('.render-row').length === {n_before + 1}", timeout=20000)
            top = dlg.locator(".render-row").first
            rjid = top.get_attribute("data-job")
            row = dlg.locator(f".render-row[data-job='{rjid}']")
            row.get_by_role("button", name="Cancel").click()
            page.wait_for_selector(f".render-row[data-job='{rjid}'][data-status='cancelled']", timeout=60000)
            chk["cancelled_shows_retry"] = row.get_by_role("button", name="Retry").count() == 1
            page.evaluate(f"""() => {{ const b = [...document.querySelectorAll(".render-row[data-job='{rjid}'] button")]
                .find((x) => x.textContent.includes('Retry')); b.click(); b.click(); b.click() }}""")
            page.wait_for_function(f"() => !['cancelled', 'failed'].includes(document.querySelector(\".render-row[data-job='{rjid}']\")?.dataset.status)",
                                   timeout=20000)
            mid_hist = page.request.get(f"{BASE}/api/v2/sequences/{sid}/renders").json()["renders"]
            notes["retry_status_after_click"] = row.get_attribute("data-status")
            page.wait_for_selector(f".render-row[data-job='{rjid}'][data-status='completed'] a.btn", timeout=300000)
            dlg.screenshot(path=str(OUT / "m7-export-retry.png"))
            hist = page.request.get(f"{BASE}/api/v2/sequences/{sid}/renders").json()["renders"]
            mine = [e for e in hist if e["job"]["id"] == rjid]
            notes["retry_posts"] = len(retry_posts)
            notes["retry_entry"] = mine[0]["job"] if mine else None
            chk["retry_one_request_for_three_clicks"] = len(retry_posts) == 1
            chk["retry_same_entry_no_new_one"] = len(mid_hist) == n_before + 1 and len(hist) == n_before + 1 and len(mine) == 1
            chk["retry_completed_same_job_attempt_2"] = bool(mine) and mine[0]["job"]["status"] == "completed" \
                and mine[0]["job"]["attempt"] == 2 and bool(mine[0]["output"]) and mine[0]["output"]["filename"].endswith(".mov")
            chk["retry_no_error_shown"] = dlg.locator("[role=alert]").count() == 0
            pm = page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]
            outs = [e["output"]["media_id"] for e in hist if e["output"]]
            notes["exports_in_project"] = len([m for m in pm if m["id"] in outs])
            chk["one_export_per_render"] = len(outs) == len(set(outs)) == n_before + 1

            # 5c. Delete renders: tick a done render (WAV, with its file) and a cancelled one, confirm
            dlg.locator(".render-new select").first.select_option("mov_prores")
            n_rows = dlg.locator(".render-row").count()
            dlg.get_by_role("button", name="Render", exact=True).click()
            page.wait_for_function(f"() => document.querySelectorAll('.render-row').length === {n_rows + 1}", timeout=20000)
            cjid = dlg.locator(".render-row").first.get_attribute("data-job")
            crow = dlg.locator(f".render-row[data-job='{cjid}']")
            chk["delete_running_render_not_selectable"] = crow.locator(".rr-check").is_disabled() or \
                crow.get_attribute("data-status") in ("completed", "failed", "cancelled")
            crow.get_by_role("button", name="Cancel").click()
            page.wait_for_selector(f".render-row[data-job='{cjid}'][data-status='cancelled']", timeout=60000)
            hist = page.request.get(f"{BASE}/api/v2/sequences/{sid}/renders").json()["renders"]
            wav_e = next(e for e in hist if e["output"] and e["output"]["filename"].endswith(".wav"))
            wjid, wmid = wav_e["job"]["id"], wav_e["output"]["media_id"]
            chk["delete_nothing_ticked_no_button"] = dlg.get_by_role("button", name=re.compile("Delete selected")).count() == 0
            wrow = dlg.locator(f".render-row[data-job='{wjid}']")
            chk["delete_rows_say_which_has_a_file"] = \
                f"File in the Project column: {wav_e['output']['filename']}" in wrow.inner_text() \
                and "No file was produced." in crow.inner_text() and "File in the Project column" not in crow.inner_text()
            # A render without a file: the confirmation says nothing in the Project column is deleted
            crow.locator(".rr-check").check()
            dlg.get_by_role("button", name="Delete selected (1)").click()
            ntext = dlg.get_by_role("group", name="Confirm delete").inner_text()
            notes["delete_confirm_no_file_text"] = ntext
            chk["delete_confirm_no_file_says_project_kept"] = \
                "never produced a file, so nothing in the Project column is deleted" in ntext \
                and dlg.get_by_role("button", name="Delete", exact=True).count() == 1
            dlg.get_by_role("group", name="Confirm delete").get_by_role("button", name="Cancel").click()
            wrow.locator(".rr-check").check()
            chk["delete_two_selected"] = "2 selected" in dlg.locator(".rh-tools").inner_text() and \
                dlg.get_by_role("checkbox", name="Select all finished renders").evaluate("e => e.indeterminate")
            dlg.get_by_role("button", name="Delete selected (2)").click()
            confirm = dlg.get_by_role("group", name="Confirm delete")
            ctext = confirm.inner_text()
            notes["delete_confirm_text"] = ctext
            chk["delete_confirm_warns_permanent"] = "Delete 2 renders" in ctext and "1 exported file" in ctext \
                and "cannot be undone" in ctext
            chk["delete_confirm_names_the_file"] = \
                confirm.get_by_role("list", name="Files to delete").inner_text().strip() == wav_e["output"]["filename"]
            chk["delete_confirm_focused"] = page.evaluate("() => document.activeElement?.textContent?.includes('Delete permanently')")
            dlg.screenshot(path=str(OUT / "m7-export-delete-confirm.png"))
            # Cancel keeps everything
            confirm.get_by_role("button", name="Cancel").click()
            chk["delete_cancel_keeps_all"] = dlg.locator(".render-row").count() == n_rows + 1 and confirm.count() == 0
            dlg.get_by_role("button", name="Delete selected (2)").click()
            del_posts = []
            page.on("request", lambda rq: rq.method == "POST" and rq.url.endswith("/renders/delete") and del_posts.append(rq.url))
            confirm.get_by_role("button", name="Delete permanently").click()
            page.wait_for_function(f"() => document.querySelectorAll('.render-row').length === {n_rows - 1}", timeout=20000)
            page.wait_for_timeout(500)
            hist2 = page.request.get(f"{BASE}/api/v2/sequences/{sid}/renders").json()["renders"]
            ids2 = {e["job"]["id"] for e in hist2}
            pm2 = page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]
            notes["delete_posts"] = len(del_posts)
            chk["delete_removes_both_entries"] = wjid not in ids2 and cjid not in ids2 and len(hist2) == n_rows - 1
            chk["delete_file_gone_for_good"] = wmid not in {m["id"] for m in pm2} \
                and page.request.get(f"{BASE}/api/v2/media/{wmid}/file").status == 404 \
                and wmid not in {m["id"] for m in page.request.get(f"{BASE}/api/v2/projects/{pid}/removed").json()["media"]}
            chk["delete_other_renders_kept"] = all(e["output"] and page.request.get(BASE + e["output"]["url"]).ok
                                                   for e in hist2 if e["job"]["status"] == "completed")
            chk["delete_one_request_no_error"] = len(del_posts) == 1 and dlg.locator("[role=alert]").count() == 0 \
                and dlg.locator(".rh-tools").inner_text().find("selected") < 0
            dlg.screenshot(path=str(OUT / "m7-export-after-delete.png"))

            # 5d. A ticked render that is retried leaves the selection for good (review of 9ed0524)
            dlg.locator(".render-new select").first.select_option("mov_prores")
            n3 = dlg.locator(".render-row").count()
            dlg.get_by_role("button", name="Render", exact=True).click()
            page.wait_for_function(f"() => document.querySelectorAll('.render-row').length === {n3 + 1}", timeout=20000)
            sjid = dlg.locator(".render-row").first.get_attribute("data-job")
            srow = dlg.locator(f".render-row[data-job='{sjid}']")
            srow.get_by_role("button", name="Cancel").click()
            page.wait_for_selector(f".render-row[data-job='{sjid}'][data-status='cancelled']", timeout=60000)
            srow.locator(".rr-check").check()
            dlg.get_by_role("button", name="Delete selected (1)").click()
            sconfirm = dlg.get_by_role("group", name="Confirm delete")
            chk["retry_selected_confirmation_open"] = sconfirm.count() == 1
            srow.get_by_role("button", name="Retry").click()
            chk["retry_unticks_and_closes_confirmation"] = sconfirm.count() == 0 \
                and not srow.locator(".rr-check").is_checked() \
                and dlg.get_by_role("button", name=re.compile("Delete selected")).count() == 0
            seen = set()
            for _ in range(600):                                 # follow it through queued/rendering to its end
                st = srow.get_attribute("data-status")
                seen.add(st)
                if st == "processing" or st == "queued":
                    if srow.locator(".rr-check").is_checked() or sconfirm.count():
                        seen.add("TICKED_WHILE_RUNNING")
                if st in ("completed", "failed"):
                    break
                page.wait_for_timeout(100)
            notes["retry_selected_states_seen"] = sorted(s or "" for s in seen)
            page.wait_for_timeout(800)                           # the reload after its end
            chk["retry_selected_ended_not_reselected"] = srow.get_attribute("data-status") in ("completed", "failed") \
                and "TICKED_WHILE_RUNNING" not in seen \
                and srow.locator(".rr-check").is_enabled() and not srow.locator(".rr-check").is_checked() \
                and sconfirm.count() == 0 and dlg.get_by_role("button", name=re.compile("Delete selected")).count() == 0 \
                and "selected" not in dlg.locator(".rh-tools").inner_text()
            srow.locator(".rr-check").check()                    # a new tick is needed, and works
            chk["retry_selected_new_tick_works"] = "1 selected" in dlg.locator(".rh-tools").inner_text() \
                and dlg.get_by_role("button", name="Delete selected (1)").count() == 1
            dlg.locator(".rh-tools").get_by_role("button", name="Clear").click()

            # the manager on a narrow window
            page.set_viewport_size({"width": 700, "height": 900})
            page.wait_for_timeout(300)
            nb = dlg.bounding_box()
            notes["manager_narrow_box"] = nb
            cols = page.evaluate("() => getComputedStyle(document.querySelector('.em-body')).gridTemplateColumns")
            notes["manager_narrow_columns"] = cols
            chk["manager_narrow_full_width_one_column"] = nb["width"] >= 690 and len(cols.split()) == 1
            fb, hb = dlg.locator(".em-new").bounding_box(), dlg.locator(".em-history").bounding_box()
            notes["manager_narrow_sections"] = [fb, hb]
            chk["manager_narrow_sections_do_not_overlap"] = fb["y"] + fb["height"] <= hb["y"] + 1
            dlg.locator(".em-history").scroll_into_view_if_needed()
            dlg.locator(".render-row").first.scroll_into_view_if_needed()
            chk["manager_narrow_history_reachable"] = dlg.locator(".render-row").first.is_visible()
            dlg.screenshot(path=str(OUT / "m7-export-narrow.png"))
            page.set_viewport_size({"width": 1600, "height": 1000})
            dlg.get_by_role("button", name="Close export").click()
            chk["manager_closes"] = page.get_by_role("dialog", name="Export").count() == 0

            # 6. Stabilise
            orig = page.request.get(f"{BASE}/api/v2/media/{SH}/file").body()
            page.get_by_role("tab", name="Inspector").click()
            page.click("[data-clip='c_s']")
            page.get_by_role("button", name="Stabilise", exact=True).click()
            page.wait_for_selector("text=Use the stabilised version", timeout=300000)
            page.locator("fieldset[aria-label='Stabilise']").screenshot(path=str(OUT / "m7-stabilise.png"))
            page.get_by_role("button", name="Use the stabilised version").click()
            saved()
            d = server_doc()
            new_mid = item(d, "c_s")["media_id"]
            chk["stabilised_swapped_both"] = new_mid != SH and item(d, "c_sa")["media_id"] == new_mid
            chk["original_unchanged"] = hashlib.sha256(page.request.get(f"{BASE}/api/v2/media/{SH}/file").body()).hexdigest() \
                == hashlib.sha256(orig).hexdigest()

            # 7. Quick preview still there and playing
            page.get_by_role("tab", name="Quick preview").click()
            page.wait_for_selector(".qp")
            chk["quick_preview_renders"] = page.locator(".qp").count() == 1
            page.screenshot(path=str(OUT / "m7-studio.png"))
            chk["no_console_errors"] = not results["console_errors"]
    except Exception as exc:                                   # recorded, so a failing step names itself
        results["error"] = f"{type(exc).__name__}: {exc}"[:2000]
        chk["completed_all_steps"] = False
    finally:
        if browser:
            try:
                browser.close()
            except Exception:
                pass
        server.terminate()
        try:
            server.wait(10)
        except Exception:
            server.kill()
    results["checks"] = {k: bool(v) for k, v in results["checks"].items()}
    results["passed"] = sum(1 for v in results["checks"].values() if v)
    results["total"] = len(results["checks"])
    (OUT / "e2e-m7-render-results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    print(json.dumps(results, indent=2, default=str))
    return 0 if results["passed"] == results["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
