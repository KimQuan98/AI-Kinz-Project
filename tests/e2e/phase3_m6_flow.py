"""
Phase 3 / M6 editor flow in a real browser with the real worker (not part of pytest). PHASE3_M6_PLAN §10.5.

The plan's steps are filled in stage by stage; this file holds the ones whose code exists:
  1. No engine: "Speech-to-text: Unavailable", captions still available; Python regex X-clusters and the
     page's Intl.Segmenter give the same grapheme counts.
  2. VTT import through the Captions tab: the report lists every fix; Replace; undo and redo; the import is a
     pinned checkpoint.
     2b (S2 review): with the first save held in flight at the network layer, an import's checkpoint still
     follows as a pinned manual revision with its label and the imported cues.
  3. Lane and list editing: drag (move, trim), typed and nudged time fields, text, split, merge, delete, add.
  4. Styles: the overlay's cap height is within ±3% of libass's for each bundled family (same ASS the writer
     makes, device scale 2); a mixed Latin + 中文 cue; a style change in the panel; the regional warning on a
     `ja` track; per-line counts equal Python's.
  5. Export: the SRT and VTT downloads equal the server's writer output and parse back to the same cues.
  8. Box selection: Shift+drag from an empty spot selects 3 clips on 2 tracks (and the announcement says so);
     Ctrl+Shift+drag adds to the selection; Escape during a drag cancels it. A plain drag over an empty
     track still moves the playhead, and a file dropped from the bin at the playhead is still added there.
  9. Tracks: rename and reorder (video and audio) in the TrackInspector; reordering a locked track is
     refused with a message and changes nothing; a reload restores names, order and the lock.
 11. Another user cannot read the sequence (404); 0 console errors; screenshots.
Added later: 6, 7 and 10 (S3–S5).

Writes screenshots 53–55 and 57–61 + e2e-m6-results.json to docs/screenshots/phase3/.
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
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]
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
            # ═══ Captions (S2): steps 1–5 ═══
            from studio_api.video import graphemes, subtitles
            import libass_render as LR
            from studio_api.video.captions import write_ass
            corpus = json.loads((ROOT / "tests" / "fixtures" / "captions" / "grapheme_corpus.json").read_text(encoding="utf-8"))["cases"]
            texts = [c["text"] for c in corpus] + ["Hi 中文", "नमस्ते", "é̂x", "🇯🇵🇰🇷", "a\nbc"]

            def grapheme_crosscheck():
                js = page.evaluate("""(ts) => { const s = new Intl.Segmenter(undefined, { granularity: 'grapheme' })
                  return ts.map((t) => [...s.segment(t)].filter((x) => !['\\n', '\\r\\n', '\\r'].includes(x.segment)).length) }""", texts)
                py = [graphemes.count(t) for t in texts]
                return js == py, {"js": js, "py": py}

            cap_sid = make_seq(page, hdr, pid, "Captions", {"t_v1": [clip("c_cv", C, 0, 0, 10)]})
            page.goto(f"{BASE}/studio/video?project={pid}&seq={cap_sid}")
            page.wait_for_selector(".tl-clip[data-clip=c_cv]")
            page.get_by_role("tab", name="Captions").click()
            page.wait_for_selector("[data-testid=asr-status]")

            # ── 1. No engine: Unavailable; captions still available; graphemes agree ──
            capj = page.request.get(f"{BASE}/api/v2/capabilities").json()
            caplist = capj.get("capabilities", capj) if isinstance(capj, dict) else capj
            capmap = {c["id"]: c for c in caplist}
            same, gnotes = grapheme_crosscheck()
            results["notes"]["graphemes"] = gnotes
            chk["s1_no_engine_shows_unavailable"] = ("Speech-to-text: Unavailable" in page.locator("[data-testid=asr-status]").text_content()
                                                    and capmap.get("captions", {}).get("status") == "available")
            chk["s1_graphemes_python_equals_browser"] = same
            page.screenshot(path=str(OUT / "57-m6-captions-no-engine.png"))

            # ── 2. VTT import with report; undo/redo; checkpoint ──
            vtt = tmp / "lines.vtt"
            vtt.write_text("﻿WEBVTT\n\nNOTE made for the test\n\n"
                           "00:00:00.500 --> 00:00:02.010 align:start\n<b>Hello</b> there &amp; welcome\n\n"
                           "intro\n00:00:02.000 --> 00:00:04.000\nSecond line\nand more\n\n"
                           "00:00:04.500 --> 00:00:06.500\n中文 caption\n\n"
                           "00:00:07.000 --> 00:00:09.000\nThe last one\n", encoding="utf-8")
            page.set_input_files("input[aria-label='Upload a subtitle file']", str(vtt))
            page.wait_for_selector("[data-testid=import-report]", timeout=20000)
            report = page.locator("[data-testid=import-report]").text_content()
            page.get_by_role("button", name="Replace track").click()
            page.wait_for_function("() => document.querySelectorAll('.tl-cue').length === 4", timeout=10000)
            imported = page.evaluate("() => [...document.querySelectorAll('.cue-text')].map((t) => t.value)")
            page.screenshot(path=str(OUT / "58-m6-captions-imported.png"))
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Control+z"); page.wait_for_timeout(300)
            after_undo = page.locator(".tl-cue").count()
            page.keyboard.press("Control+Shift+z"); page.wait_for_timeout(300)
            after_redo = page.locator(".tl-cue").count()
            page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
            page.wait_for_timeout(1500)
            revs = page.request.get(f"{BASE}/api/v2/sequences/{cap_sid}/revisions").json()["revisions"]
            results["notes"]["import"] = {"report": report, "texts": imported, "undo": after_undo, "redo": after_redo,
                                          "labels": [(r["revision"], r["reason"], r["label"], r["pinned"]) for r in revs]}
            chk["s2_vtt_import_with_report"] = all(w in report for w in ("NOTE, STYLE", "Cue settings", "Formatting tags", "frame grid")) and imported == [
                "Hello there & welcome", "Second line\nand more", "中文 caption", "The last one"]
            chk["s2_import_undo_redo"] = after_undo == 0 and after_redo == 4
            chk["s2_import_checkpoint"] = any(r["pinned"] and (r["label"] or "").startswith("Captions imported from lines.vtt") for r in revs)

            # ── 3. Lane and list editing ──
            def server_cues():
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
                page.wait_for_timeout(1800)
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
                t = page.request.get(f"{BASE}/api/v2/sequences/{cap_sid}").json()["timeline"]
                return next(x for x in t["tracks"] if x["kind"] == "caption")["cues"]

            q = server_cues()
            ids = [c["id"] for c in q]
            cue_box = lambda cid: page.locator(f".tl-cue[data-cue='{cid}']").bounding_box()
            px_s = page.locator(".tl-clip[data-clip=c_cv]").bounding_box()["width"] / 10
            # drag the 4th cue right by 0.5 s (move)
            b = cue_box(ids[3])
            page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2); page.mouse.down()
            for k in range(1, 6):
                page.mouse.move(b["x"] + b["width"] / 2 + 0.5 * px_s * k / 5, b["y"] + b["height"] / 2); page.wait_for_timeout(30)
            page.mouse.up(); page.wait_for_timeout(200)
            # trim the end of the 3rd cue left by ~0.5 s (edge)
            b = cue_box(ids[2])
            page.mouse.move(b["x"] + b["width"] - 2, b["y"] + b["height"] / 2); page.mouse.down()
            for k in range(1, 6):
                page.mouse.move(b["x"] + b["width"] - 2 - 0.5 * px_s * k / 5, b["y"] + b["height"] / 2); page.wait_for_timeout(30)
            page.mouse.up(); page.wait_for_timeout(200)
            q1 = server_cues()
            moved_ok = abs(q1[3]["start_us"] - 7_500_000) <= 34_000 and q1[3]["end_us"] - q1[3]["start_us"] == 2_000_000
            trim_ok = abs(q1[2]["end_us"] - 6_000_000) <= 67_000 and q1[2]["start_us"] == q[2]["start_us"]
            # time fields: type the start of cue 2, then nudge it one frame with ↑
            row2 = page.locator(f"[data-cue-row='{ids[1]}']")
            st = row2.get_by_label("Start time")
            st.fill("2.5"); st.press("Enter"); page.wait_for_timeout(150)
            st.press("ArrowUp"); page.wait_for_timeout(150)
            # edit text of cue 1 (Ctrl+Enter commits)
            t1 = page.locator(f"[data-cue-row='{ids[0]}'] textarea")
            t1.fill("Hello there and welcome"); t1.press("Control+Enter"); page.wait_for_timeout(150)
            q2 = server_cues()
            field_ok = q2[1]["start_us"] == 2_533_334 and q2[0]["text"] == "Hello there and welcome"   # frame 76 at 30 fps (frame times round up to a whole µs)
            # split cue 1 (middle; nearest word), merge it back, delete the last cue, add one at the playhead
            page.locator(f"[data-cue-row='{ids[0]}']").get_by_role("button", name="Split").click(); page.wait_for_timeout(200)
            after_split = page.locator(".tl-cue").count()
            page.locator(f"[data-cue-row='{ids[0]}']").get_by_role("button", name="Merge with next").click(); page.wait_for_timeout(200)
            after_merge = page.locator(".tl-cue").count()
            page.locator(f"[data-cue-row='{ids[3]}']").get_by_role("button", name="Delete").click(); page.wait_for_timeout(200)
            page.locator(f"[data-cue-row='{ids[2]}'] .cue-num").click(); page.wait_for_timeout(150)   # playhead to cue 3's start
            page.locator(f"[data-cue-row='{ids[2]}']").get_by_label("Start time").press("Shift+ArrowUp"); page.wait_for_timeout(150)
            ph = page.locator(".tl-tools .tl-timecode").text_content()
            page.get_by_role("button", name="Add caption at playhead").click(); page.wait_for_timeout(150)  # refused? cue 3 moved +1 s
            q3 = server_cues()
            results["notes"]["editing"] = {"after_drag": q1, "after_fields": q2, "split": after_split, "merge": after_merge,
                                           "playhead": ph, "final": q3}
            chk["s3_lane_drag_move_and_trim"] = moved_ok and trim_ok
            chk["s3_time_fields_type_and_nudge"] = field_ok
            chk["s3_split_merge_delete_add"] = (after_split == 5 and after_merge == 4 and len(q3) == 4
                and q3[0]["text"].replace("\n", " ") == "Hello there and welcome"
                and next(c for c in q3 if c["id"] == ids[2])["start_us"] == q2[2]["start_us"] + 1_000_000
                and any(c["text"] == "New caption" for c in q3) and not any(c["id"] == ids[3] for c in q3))

            # ── 4. Styles: overlay cap height vs libass per family; mixed Latin + 中文; regional warning ──
            def style_doc(font, text, size=200):
                return [{"id": "q_h", "start_us": 0, "end_us": 5 * S, "text": text}], {
                    "font": font, "size": size, "color": "#FFFFFF", "outline": "#000000", "outline_px": 0, "bold": False,
                    "box": False, "box_color": "#000000", "box_opacity": 0.6, "position": "middle", "margin_v": 60,
                    "max_chars_per_line": 42}

            hi = browser.new_context(viewport={"width": 1600, "height": 1000}, device_scale_factor=2)
            hp = hi.new_page()
            hp.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hp.goto(f"{BASE}/login"); hp.wait_for_timeout(800)
            hp.fill("input[name=identifier]", "mara"); hp.fill("input[name=password]", "secret123")
            hp.press("input[name=password]", "Enter"); hp.wait_for_url(f"{BASE}/studio**")
            fontsdir = str(ROOT / "assets" / "fonts")
            ov = {}
            import numpy as np
            for i, (font, text) in enumerate([("Inter", "HHHH"), ("Noto Sans", "HHHH"), ("Noto Sans SC", "HHHH"), ("Inter", "Hi 中文")]):
                cues, style = style_doc(font, text)
                s2 = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": f"Overlay {i}"}).json()
                tl = s2["timeline"]
                ct = next(t for t in tl["tracks"] if t["kind"] == "caption")
                ct["cues"], ct["style"] = cues, style
                r = page.request.put(f"{BASE}/api/v2/sequences/{s2['sequence']['id']}/timeline", headers=hdr,
                                     data={"base_revision": 1, "timeline": tl, "reason": "manual"})
                assert r.ok, r.text()[:300]
                hp.goto(f"{BASE}/studio/video?project={pid}&seq={s2['sequence']['id']}")
                hp.wait_for_selector(".tl-cue")
                hp.get_by_role("tab", name="Quick preview").click()
                hp.wait_for_selector("[data-testid=caption-overlay] .qp-caption-text")
                hp.wait_for_function("() => document.fonts.status === 'loaded'"); hp.wait_for_timeout(400)
                frame = hp.locator(".qp-frame")
                png = frame.screenshot(path=str(tmp / f"ov{i}.png"))
                from PIL import Image
                import io
                g = np.asarray(Image.open(io.BytesIO(png)).convert("L"))
                bb = LR.ink_box(g)
                lib, _ = LR.render(write_ass({"style": style, "cues": cues}, 1920, 1080), 1920, 1080, 1.0, fontsdir)
                lb = LR.ink_box(lib)
                br_h = (bb[1] - bb[0] + 1) * 1080 / g.shape[0]
                lib_h = lb[1] - lb[0] + 1
                br_w = (bb[3] - bb[2] + 1) * 1080 / g.shape[0]
                lib_w = lb[3] - lb[2] + 1
                ov[f"{font}|{text}"] = {"browser_h": round(br_h, 2), "libass_h": lib_h, "ratio_h": round(br_h / lib_h, 4),
                                        "browser_w": round(br_w, 2), "libass_w": lib_w, "ratio_w": round(br_w / lib_w, 4),
                                        "frame_px": list(g.shape), "data_font": hp.locator(".qp-caption").first.get_attribute("data-font")}
                if i == 0:
                    hp.screenshot(path=str(OUT / "59-m6-caption-overlay.png"))
                if i == 3:
                    Image.fromarray(lib).save(tmp / "libass_mixed.png")
                    hp.screenshot(path=str(OUT / "60-m6-caption-mixed-script.png"))
            mixed_fonts = hp.evaluate("""() => [document.fonts.check('32px "AIKinz Caption Inter"', 'H'),
                                                document.fonts.check('32px "AIKinz Caption Noto Sans SC"', '中')]""")
            hi.close()
            results["notes"]["overlay"] = ov
            chk["s4_overlay_cap_height_within_3pct_per_family"] = all(abs(ov[f"{f}|HHHH"]["ratio_h"] - 1) <= 0.03
                                                                      for f in ("Inter", "Noto Sans", "Noto Sans SC"))
            chk["s4_mixed_latin_and_chinese_cue"] = (mixed_fonts == [True, True] and abs(ov["Inter|Hi 中文"]["ratio_h"] - 1) <= 0.03
                                                     and abs(ov["Inter|Hi 中文"]["ratio_w"] - 1) <= 0.05)
            # style panel change through the UI + regional warning on a ja track + per-line counts
            page.locator(".cap-style .cs-wide select").select_option("Noto Sans SC"); page.wait_for_timeout(200)
            lang = page.locator(".cap-lang input")
            lang.fill("ja"); lang.press("Enter"); page.wait_for_timeout(300)
            regional = page.locator("[data-testid=regional-warning]").count() == 1
            page.screenshot(path=str(OUT / "61-m6-captions-style-regional.png"))
            lang.fill("en"); lang.press("Enter"); page.wait_for_timeout(300)
            regional_gone = page.locator("[data-testid=regional-warning]").count() == 0
            meta = page.locator(f"[data-cue-row='{ids[0]}'] .cue-meta").text_content()
            same2, g2 = grapheme_crosscheck()
            q4 = server_cues()
            t4 = page.request.get(f"{BASE}/api/v2/sequences/{cap_sid}").json()["timeline"]
            ct4 = next(x for x in t4["tracks"] if x["kind"] == "caption")
            exp_meta = [graphemes.count(ln) for ln in q4[0]["text"].split("\n")]
            chk["s4_style_panel_and_regional_warning"] = (ct4["style"]["font"] == "Noto Sans SC" and regional and regional_gone
                                                          and ct4["language"] == "en")
            chk["s4_line_counts_match_python"] = same2 and all(f"Line {i + 1}: {n}/" in meta for i, n in enumerate(exp_meta))

            # ── 5. Export: SRT and VTT equal the server's round trip ──
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Control+s"); page.wait_for_timeout(1500)
            page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
            ex = {}
            cues_now = next(x for x in page.request.get(f"{BASE}/api/v2/sequences/{cap_sid}").json()["timeline"]["tracks"]
                            if x["kind"] == "caption")["cues"]
            for fmt in ("srt", "vtt"):
                href = page.locator(f"[data-testid=export-{fmt}]").get_attribute("href")
                r = page.request.get(BASE + href)
                body = r.body().decode("utf-8")
                expect = subtitles.export_srt(cues_now)[0] if fmt == "srt" else subtitles.export_vtt(cues_now)
                back = subtitles.parse(r.body(), (30, 1))["cues"]
                ex[fmt] = {"status": r.status, "rev": r.headers.get("x-caption-revision"), "disp": r.headers.get("content-disposition"),
                           "equal": body == expect,
                           "round_trip": [(c["start_us"], c["end_us"], c["text"]) for c in back] == [
                               (c["start_us"], c["end_us"], c["text"]) for c in cues_now]}
            results["notes"]["export"] = ex
            chk["s5_export_srt_vtt_round_trip"] = all(v["status"] == 200 and v["equal"] and v["round_trip"] for v in ex.values())

            # ── 2b. S2 review: an import's pinned checkpoint while another save is in flight ──
            # The first save of this sequence is held at the network layer; the import is applied
            # meanwhile; then the save is released. The checkpoint must follow as a pinned manual
            # revision with its label and the imported cues (not only a later unpinned autosave).
            race_sid = make_seq(page, hdr, pid, "Checkpoint race", {"t_v1": [clip("c_rv", C, 0, 0, 10)]})
            hold = {"on": True, "routes": [], "puts": []}

            def on_timeline(route, request):
                if request.method == "PUT":
                    body = json.loads(request.post_data or "{}")
                    hold["puts"].append((body.get("reason"), body.get("label")))
                    if hold["on"] and not hold["routes"]:
                        hold["routes"].append(route)                     # kept in flight until released below
                        return
                route.continue_()

            race_url = f"**/api/v2/sequences/{race_sid}/timeline"
            page.route(race_url, on_timeline)
            page.goto(f"{BASE}/studio/video?project={pid}&seq={race_sid}")
            page.wait_for_selector(".tl-clip[data-clip=c_rv]")
            page.get_by_role("tab", name="Captions").click()
            page.wait_for_selector("[data-testid=add-caption]")
            page.locator("[data-testid=add-caption]").click()                # 1. an edit; its autosave is held
            for _ in range(100):
                if hold["routes"]:
                    break
                page.wait_for_timeout(100)
            save_held = bool(hold["routes"])
            race = tmp / "race.vtt"
            race.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nRace one\n\n00:00:03.000 --> 00:00:04.000\nRace two\n", encoding="utf-8")
            page.set_input_files("input[aria-label='Upload a subtitle file']", str(race))
            page.wait_for_selector("[data-testid=import-report]", timeout=20000)
            page.locator("input[name=cap-mode]").first.check()               # 2. import (Replace) while the save is held
            page.get_by_role("button", name="Replace track").click()
            page.wait_for_function("() => document.querySelectorAll('.tl-cue').length === 2", timeout=10000)
            page.wait_for_timeout(1000)
            puts_while_held = list(hold["puts"])
            hold["on"] = False
            if hold["routes"]:
                hold["routes"].pop().continue_()                             # 3. release the first save
            page.wait_for_timeout(500)
            page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
            page.wait_for_timeout(500)
            page.unroute(race_url)
            rrevs = page.request.get(f"{BASE}/api/v2/sequences/{race_sid}/revisions").json()["revisions"]
            marks = [r for r in rrevs if r["pinned"] and r["reason"] == "manual" and r["label"] == "Captions imported from race.vtt"]
            race_cues = []
            if marks:                                                        # 4. the pinned revision holds the imported cues
                rt = page.request.get(f"{BASE}/api/v2/sequences/{race_sid}/revisions/{marks[0]['revision']}").json()["timeline"]
                race_cues = [(c["start_us"], c["end_us"], c["text"]) for c in next(x for x in rt["tracks"] if x["kind"] == "caption")["cues"]]
            results["notes"]["checkpoint_race"] = {
                "save_held": save_held, "puts_while_held": puts_while_held, "puts": hold["puts"],
                "revisions": [(r["revision"], r["reason"], r["label"], r["pinned"]) for r in rrevs], "cues": race_cues}
            chk["s2_import_checkpoint_while_save_in_flight"] = (
                save_held and puts_while_held == [("autosave", None)]
                and ("manual", "Captions imported from race.vtt") in hold["puts"]
                and len(marks) == 1 and race_cues == [(1 * S, 2 * S, "Race one"), (3 * S, 4 * S, "Race two")])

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
