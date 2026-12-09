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
 UX (S2 owner follow-up):
     - caption resize handles on a cue narrower than the old 21 px threshold (fit zoom on a 90 s sequence): the left
       handle changes the start, the right handle the end, the body moves without changing the duration; frame grid,
       neighbour clamp, saving, locked track (no handles, no change); the handles are named sliders, reached with Tab,
       and ←/→ trim one frame; a narrow cue's handles are tabs below its body;
     - S2 UX review: three touching 1 s cues and three touching 0.2 s cues (under the 4 px floor) at fit zoom: with a
       neighbour selected and hovered, every pixel of each body hits that body and no active handle overlaps another
       body; a press on the middle body selects and drags the middle cue (boxed in: nothing changes; with room: it
       moves keeping its duration, neighbours unchanged); its start and end handles then work; the saved timeline
       matches the expected values; the floor only widens a cue into free space;
     - the Language dropdown: listed languages store their code, Other… reveals the code field, an invalid code is
       refused, an old custom value shows as Other with its code; the regional warning for ja, ko and zh-Hant;
     - fonts: the overlay is within ±3% of libass for all 12 families, Regular and Bold; a fresh page fetches only the
       faces its captions use (Noto Sans SC only for Chinese text), and a font change fetches the new family.
  6. Transcription (only with AIKINZ_TEST_ASR=<model>, copied from ~/.aikinz/models into the run's data folder):
     real progress, then the transcript; Generate captions → report → Add: every cue inside its clip and within
     the rules, one undoable edit, a pinned "Captions from transcript" checkpoint; Cancel mid-run stops the
     transcription child process and saves nothing; Clear transcript during a run leaves nothing afterwards.
     S4 review: low-confidence words are underlined; the Generate dialog warns, before Add, that captions do not
     follow clips moved or trimmed later; the "Spoken language" label says it is not a translation; choosing
     Chinese for English speech shows the mismatch warning (zh still used as chosen) and "Use detected language"
     transcribes again as English (a new request key, status match).
  9. Tracks: rename and reorder (video and audio) in the TrackInspector; reordering a locked track is
     refused with a message and changes nothing; a reload restores names, order and the lock.
 10. Revisions (S5): two tabs on the same sequence. Tab A edits a caption's text and saves; tab B is told
     the sequence changed, then edits the same caption differently. B's save is refused (409) and the conflict
     dialog opens; "Keep mine" saves B's text as a new revision with the reason keep_mine. The one expected 409
     console line is recorded separately, not hidden.
 11. Another user cannot read the sequence (404); 0 console errors; screenshots.
Step 7 (audio) is in phase3_m6_audio_flow.py and phase3_m6_audio_review.py.

Writes screenshots 53–55, 57–61, 63–66, (step 6) 67–69 and (step 10) 109 + e2e-m6-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_flow.py
"""
import json
import os
import re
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
    from phase3_m6_keyboard_a11y import axe     # the same axe-core 4.14.1 scan and gate (S5)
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
    results = {"console_errors": [], "checks": {}, "notes": {}, "axe": {}}
    chk = results["checks"]
    ax_block = []
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            conflict = {"on": False}

            def on_console(m):
                if m.type != "error":
                    return
                # Step 10 provokes exactly one 409 on purpose (browsers log every 4xx): recorded, not hidden.
                if conflict["on"] and "409" in m.text:
                    results.setdefault("expected_console", []).append(m.text)
                else:
                    results["console_errors"].append(m.text)
            page.on("console", on_console)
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
                                                    and capmap.get("captions", {}).get("status") == "available"
                                                    and capmap.get("transcription", {}).get("status") == "missing")   # S5 capability report
            chk["s1_graphemes_python_equals_browser"] = same
            page.screenshot(path=str(OUT / "57-m6-captions-no-engine.png"))
            ax_block += axe(page, "Captions tab, speech-to-text unavailable", results["axe"])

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

            # Owner request: tick several captions (Shift+click ticks a range, Select all) and delete them in one undo step
            boxes = page.locator("[data-testid=cue-check]")
            boxes.nth(0).click(); boxes.nth(2).click(modifiers=["Shift"])
            range_ticked = page.evaluate("() => [...document.querySelectorAll('[data-testid=cue-check]')].map((b) => b.checked)")
            mixed = page.evaluate("() => document.querySelector('[data-testid=cue-check-all]').indeterminate")
            page.locator("[data-testid=cue-check-all]").click()
            all_label = page.locator("[data-testid=delete-checked]").text_content()
            page.locator("[data-testid=cue-check-all]").click()
            none_left = page.locator("[data-testid=delete-checked]").count() == 0
            boxes.nth(0).click(); boxes.nth(2).click(modifiers=["Shift"])
            page.locator("[data-testid=delete-checked]").click()
            page.wait_for_function("() => document.querySelectorAll('.tl-cue').length === 1", timeout=10000)
            kept = page.evaluate("() => [...document.querySelectorAll('.cue-text')].map((t) => t.value)")
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Control+z"); page.wait_for_timeout(300)
            bulk_undo = page.locator(".tl-cue").count()
            page.keyboard.press("Control+Shift+z"); page.wait_for_timeout(300)
            bulk_redo = page.locator(".tl-cue").count()
            page.keyboard.press("Control+z"); page.wait_for_timeout(300)                  # restore the 4 captions for section 3
            restored = page.locator(".tl-cue").count()
            results["notes"]["bulk_delete"] = {"range": range_ticked, "mixed": mixed, "all": all_label, "kept": kept,
                                               "undo": bulk_undo, "redo": bulk_redo}
            chk["caption_bulk_delete_ticked_one_undo"] = (
                range_ticked == [True, True, True, False] and mixed and "(4)" in (all_label or "") and none_left
                and kept == ["The last one"] and bulk_undo == 4 and bulk_redo == 1 and restored == 4)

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
            def style_doc(font, text, size=200, bold=False):
                return [{"id": "q_h", "start_us": 0, "end_us": 5 * S, "text": text}], {
                    "font": font, "size": size, "color": "#FFFFFF", "outline": "#000000", "outline_px": 0, "bold": bold,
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
            from studio_api.video.timeline import FONTS as ALL_FONTS
            ov_cases = ([("Inter", "HHHH", False), ("Noto Sans", "HHHH", False), ("Noto Sans SC", "HHHH", False), ("Inter", "Hi 中文", False)]
                        + [(f, "HHHH", b) for f in ALL_FONTS for b in (False, True) if (b or f not in ("Inter", "Noto Sans", "Noto Sans SC"))])
            for i, (font, text, bold) in enumerate(ov_cases):
                cues, style = style_doc(font, text, bold=bold)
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
                hp.wait_for_selector("[data-testid=caption-overlay][data-fonts=ready] .qp-caption-text", timeout=20000)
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
                ov[f"{font}|{text}" + ("|bold" if bold else "")] = {"browser_h": round(br_h, 2), "libass_h": lib_h, "ratio_h": round(br_h / lib_h, 4),
                                        "browser_w": round(br_w, 2), "libass_w": lib_w, "ratio_w": round(br_w / lib_w, 4),
                                        "frame_px": list(g.shape), "data_font": hp.locator(".qp-caption").first.get_attribute("data-font")}
                if i == 0:
                    hp.screenshot(path=str(OUT / "59-m6-caption-overlay.png"))
                if i == 3:
                    Image.fromarray(lib).save(tmp / "libass_mixed.png")
                    hp.screenshot(path=str(OUT / "60-m6-caption-mixed-script.png"))
                    # fonts load on demand (S2 UX follow-up): check while this page shows the mixed cue
                    mixed_fonts = hp.evaluate("""() => [document.fonts.check('32px "AIKinz Caption Inter"', 'H'),
                                                        document.fonts.check('32px "AIKinz Caption Noto Sans SC"', '中')]""")
            hi.close()
            results["notes"]["overlay"] = ov
            chk["s4_overlay_cap_height_within_3pct_per_family"] = all(abs(ov[f"{f}|HHHH"]["ratio_h"] - 1) <= 0.03
                                                                      for f in ("Inter", "Noto Sans", "Noto Sans SC"))
            chk["ux_overlay_within_3pct_all_12_families_regular_and_bold"] = (
                len(ALL_FONTS) == 12 and all(abs(ov[f"{f}|HHHH{sfx}"]["ratio_h"] - 1) <= 0.03 and ov[f"{f}|HHHH{sfx}"]["data_font"] == f
                                             for f in ALL_FONTS for sfx in ("", "|bold")))
            chk["s4_mixed_latin_and_chinese_cue"] = (mixed_fonts == [True, True] and abs(ov["Inter|Hi 中文"]["ratio_h"] - 1) <= 0.03
                                                     and abs(ov["Inter|Hi 中文"]["ratio_w"] - 1) <= 0.05)
            # style panel change through the UI + regional warning on a ja track + per-line counts
            page.locator(".cap-style .cs-wide select").select_option("Noto Sans SC"); page.wait_for_timeout(200)
            lang = page.locator("[data-testid=caption-language]")
            lang.select_option("ja"); page.wait_for_timeout(300)
            regional = page.locator("[data-testid=regional-warning]").count() == 1
            page.screenshot(path=str(OUT / "61-m6-captions-style-regional.png"))
            lang.select_option("en"); page.wait_for_timeout(300)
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

            # ═══ UX (S2 owner follow-up): caption resize handles, language dropdown, fonts on demand ═══
            # ── handles: a 1 s cue at fit zoom on a 90 s sequence is narrower than the old 21 px threshold ──
            def cue_track(cid, cues, locked=False, name="Captions"):
                return {"id": cid, "kind": "caption", "name": name, "language": "en", "hidden": False, "locked": locked, "style": {}, "cues": cues}

            hs = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": "Caption handles"}).json()
            htl = hs["timeline"]
            hsid = hs["sequence"]["id"]
            for t in htl["tracks"]:
                if t["id"] == "t_v1":
                    t["items"] = [clip("c_h1", C, 0, 0, 10), clip("c_h2", C, 80, 0, 10)]
            ct0 = next(t for t in htl["tracks"] if t["kind"] == "caption")
            ct0["cues"] = [{"id": "q_a", "start_us": 20 * S, "end_us": 21 * S, "text": "Neighbour"},
                           {"id": "q_b", "start_us": 30 * S, "end_us": 31 * S, "text": "Short one"},
                           {"id": "q_c", "start_us": 40 * S, "end_us": 41 * S, "text": "After"}]
            htl["tracks"].append(cue_track("t_c9", [{"id": "q_l", "start_us": 50 * S, "end_us": 51 * S, "text": "Locked cue"}],
                                           locked=True, name="Locked captions"))
            r = page.request.put(f"{BASE}/api/v2/sequences/{hsid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": htl, "reason": "manual"})
            assert r.ok, r.text()[:400]
            page.goto(f"{BASE}/studio/video?project={pid}&seq={hsid}")
            page.wait_for_selector(".tl-cue[data-cue=q_b]")
            page.get_by_role("button", name="Zoom to fit").click(); page.wait_for_timeout(400)
            fps_h = htl["settings"]["fps"]
            frame_t = lambda f: -(-f * fps_h["den"] * S // fps_h["num"])                      # frame times round up to a whole µs
            on_grid = lambda us: frame_t(round(us * fps_h["num"] / (fps_h["den"] * S))) == us

            def hcues(track="t_c1"):
                page.wait_for_timeout(1800)
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
                t = page.request.get(f"{BASE}/api/v2/sequences/{hsid}").json()["timeline"]
                return {c["id"]: (c["start_us"], c["end_us"]) for c in next(x for x in t["tracks"] if x["id"] == track)["cues"]}

            bb = page.locator(".tl-cue[data-cue=q_b]").bounding_box()
            pps = (page.locator(".tl-cue[data-cue=q_c]").bounding_box()["x"] - page.locator(".tl-cue[data-cue=q_a]").bounding_box()["x"]) / 20
            narrow_px = bb["width"]
            page.locator(".tl-cue[data-cue=q_b]").click(); page.wait_for_timeout(200)          # select: the handles show

            def drag_handle(sel, dx_s, steps=6):
                hb = page.locator(sel).bounding_box()
                x, y = hb["x"] + hb["width"] / 2, hb["y"] + hb["height"] / 2
                page.mouse.move(x, y); page.mouse.down()
                for k in range(1, steps + 1):
                    page.mouse.move(x + dx_s * pps * k / steps, y); page.wait_for_timeout(30)
                page.mouse.up(); page.wait_for_timeout(250)

            handles_shown = page.evaluate("""() => [...document.querySelectorAll('[data-cue-wrap=q_b] .cue-handle')].map((h) => {
                const r = h.getBoundingClientRect(), b = h.parentElement.querySelector('.tl-cue').getBoundingClientRect()
                return { edge: h.dataset.cueHandle, opacity: getComputedStyle(h).opacity, cursor: getComputedStyle(h).cursor,
                         below: r.top >= b.bottom - 0.5, side: h.dataset.cueHandle === 'start' ? r.right <= (b.left + b.right) / 2 + 0.5
                         : r.left >= (b.left + b.right) / 2 - 0.5, w: r.width } })""")
            page.screenshot(path=str(OUT / "63-m6-caption-handles-narrow.png"), clip={"x": 0, "y": bb["y"] - 60, "width": 1600, "height": 140})
            h0 = hcues()
            drag_handle("[data-cue-wrap=q_b] .cue-handle.r", 2)                                  # 1. right handle: end +2 s
            h1 = hcues()
            drag_handle("[data-cue-wrap=q_b] .cue-handle.l", -3)                                 # 2. left handle: start −3 s
            h2 = hcues()
            b2 = page.locator(".tl-cue[data-cue=q_b]").bounding_box()                           # 3. body: move +1 s
            page.mouse.move(b2["x"] + b2["width"] / 2, b2["y"] + b2["height"] / 2); page.mouse.down()
            for k in range(1, 7):
                page.mouse.move(b2["x"] + b2["width"] / 2 + pps * k / 6, b2["y"] + b2["height"] / 2); page.wait_for_timeout(30)
            page.mouse.up(); page.wait_for_timeout(250)
            h3 = hcues()
            page.locator(".tl-cue[data-cue=q_b]").click(); page.wait_for_timeout(150)
            drag_handle("[data-cue-wrap=q_b] .cue-handle.l", -15)                                # 4. far left: clamps at the neighbour
            h4 = hcues()
            # 5. keyboard: Tab from the focused cue reaches its start handle (a named slider); → one frame, Shift+← one second
            page.locator(".tl-cue[data-cue=q_b]").focus(); page.keyboard.press("Tab")
            kb_focus = page.evaluate("() => ({ role: document.activeElement.getAttribute('role'), edge: document.activeElement.dataset.cueHandle, "
                                     "label: document.activeElement.getAttribute('aria-label'), text: document.activeElement.getAttribute('aria-valuetext') })")
            page.keyboard.press("ArrowRight"); page.wait_for_timeout(150)
            page.keyboard.press("Shift+ArrowRight"); page.wait_for_timeout(150)
            h5 = hcues()
            names = page.evaluate("() => [...document.querySelectorAll('[data-cue-wrap=q_b] [role=slider]')].map((h) => h.getAttribute('aria-label'))")
            # 6. locked track: no handles; dragging the body changes nothing
            locked_handles = page.locator("[data-cue-wrap=q_l] .cue-handle").count()
            lb0 = page.locator(".tl-cue[data-cue=q_l]").bounding_box()
            page.mouse.move(lb0["x"] + lb0["width"] / 2, lb0["y"] + lb0["height"] / 2); page.mouse.down()
            for k in range(1, 7):
                page.mouse.move(lb0["x"] + lb0["width"] / 2 + 2 * pps * k / 6, lb0["y"] + lb0["height"] / 2); page.wait_for_timeout(30)
            page.mouse.up(); page.wait_for_timeout(300)
            locked_after = hcues("t_c9")
            frame1 = frame_t(1)
            dur = lambda h: h["q_b"][1] - h["q_b"][0]
            results["notes"]["caption_handles"] = {"narrow_px": narrow_px, "pps": pps, "handles": handles_shown, "h0": h0["q_b"], "h1": h1["q_b"],
                                                   "h2": h2["q_b"], "h3": h3["q_b"], "h4": h4["q_b"], "h5": h5["q_b"], "kb_focus": kb_focus,
                                                   "names": names, "locked_handles": locked_handles, "locked_after": locked_after}
            chk["ux_handles_cue_below_old_threshold"] = narrow_px < 21 and abs(narrow_px - pps) <= 1 and h0["q_b"] == (30 * S, 31 * S)   # drawn at its true width
            chk["ux_handles_visible_below_body_with_resize_cursor"] = (     # S2 UX review: tabs below the body, start left of its middle
                len(handles_shown) == 2 and all(h["opacity"] == "1" and h["cursor"] == "ew-resize" and h["below"] and h["side"] and h["w"] >= 7
                                                for h in handles_shown))
            chk["ux_handle_right_changes_end"] = h1["q_b"][0] == 30 * S and abs(h1["q_b"][1] - 33 * S) <= 0.2 * S
            chk["ux_handle_left_changes_start"] = h2["q_b"][1] == h1["q_b"][1] and abs(h2["q_b"][0] - 27 * S) <= 0.2 * S
            chk["ux_body_moves_keeping_duration"] = dur(h3) == dur(h2) and abs(h3["q_b"][0] - (h2["q_b"][0] + S)) <= 0.2 * S
            chk["ux_frame_grid_and_neighbour_clamp"] = (h4["q_b"][0] == 21 * S and h4["q_b"][1] == h3["q_b"][1]
                                                        and all(on_grid(t) for h in (h1, h2, h3, h4, h5) for t in h["q_b"])
                                                        and h4["q_a"] == (20 * S, 21 * S) and h4["q_c"] == (40 * S, 41 * S))
            chk["ux_handles_keyboard_named_slider"] = (
                kb_focus["role"] == "slider" and kb_focus["edge"] == "start" and kb_focus["label"] == "Start of caption “Short one”"
                and h5["q_b"] == (frame_t(round((h4["q_b"][0] + S) * fps_h["num"] / (fps_h["den"] * S)) + 1), h4["q_b"][1])
                and names == ["Start of caption “Short one”", "End of caption “Short one”"] and frame1 > 0)
            chk["ux_handles_saved"] = h5["q_b"] != (30 * S, 31 * S)          # every step above read the saved document from the server
            chk["ux_locked_track_not_editable"] = locked_handles == 0 and locked_after == {"q_l": (50 * S, 51 * S)}

            # ── S2 UX review: touching narrow cues at low zoom; no handle may take a press on a neighbour's body ──
            # Trio 1: three touching 1 s cues (~15 px, under the 21 px threshold). Trio 2: three touching 0.2 s cues
            # (the 0.2 s minimum, ~3 px, under the 4 px display floor). Edge snapping is off so each expected value is
            # just the drag distance on the frame grid; the frame grid and neighbour clamp still apply.
            T_ = lambda sec: frame_t(round(sec * fps_h["num"] / fps_h["den"]))              # seconds → µs on the frame grid
            tcue = lambda i, a, b, txt: {"id": i, "start_us": T_(a), "end_us": T_(b), "text": txt}
            ts = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": "Touching captions"}).json()
            ttl, tsid = ts["timeline"], ts["sequence"]["id"]
            for t in ttl["tracks"]:
                if t["id"] == "t_v1":
                    t["items"] = [clip("c_t1", C, 0, 0, 10), clip("c_t2", C, 80, 0, 10)]
            next(t for t in ttl["tracks"] if t["kind"] == "caption")["cues"] = [
                tcue("t_a", 60, 61, "Alpha"), tcue("t_b", 61, 62, "Bravo"), tcue("t_c", 62, 63, "Charlie"),
                tcue("n_d", 70, 70.2, "D"), tcue("n_e", 70.2, 70.4, "E"), tcue("n_f", 70.4, 70.6, "F")]
            r = page.request.put(f"{BASE}/api/v2/sequences/{tsid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": ttl, "reason": "manual"})
            assert r.ok, r.text()[:400]
            page.evaluate("() => localStorage.setItem('aikinz.video.snap', '0')")
            page.goto(f"{BASE}/studio/video?project={pid}&seq={tsid}")
            page.wait_for_selector(".tl-lane")                                              # the cues are off-screen until fit
            page.get_by_role("button", name="Zoom to fit").click(); page.wait_for_selector(".tl-cue[data-cue=t_b]"); page.wait_for_timeout(400)
            tpps = (page.locator(".tl-cue[data-cue=n_d]").bounding_box()["x"] - page.locator(".tl-cue[data-cue=t_a]").bounding_box()["x"]) / 10
            box = lambda cid: page.locator(f".tl-cue[data-cue={cid}]").bounding_box()
            selected = lambda cid: page.locator(f".tl-cue[data-cue={cid}]").get_attribute("aria-pressed") == "true"

            def tcues():
                page.wait_for_timeout(1800)
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
                t = page.request.get(f"{BASE}/api/v2/sequences/{tsid}").json()["timeline"]
                return {c["id"]: (c["start_us"], c["end_us"]) for c in next(x for x in t["tracks"] if x["kind"] == "caption")["cues"]}

            def press_drag(x, y, dx_s, steps=8):
                page.mouse.move(x, y); page.mouse.down()
                for k in range(1, steps + 1):
                    page.mouse.move(x + dx_s * tpps * k / steps, y); page.wait_for_timeout(30)
                page.mouse.up(); page.wait_for_timeout(250)

            def body_drag(cid, dx_s, at=None):                        # at: px from the body's left edge (default: its middle)
                b = box(cid)
                press_drag(b["x"] + (b["width"] / 2 if at is None else at), b["y"] + b["height"] / 2, dx_s)

            def tab_drag(cid, edge, dx_s):
                hb = page.locator(f"[data-cue-wrap={cid}] .cue-handle.{edge}").bounding_box()
                press_drag(hb["x"] + hb["width"] / 2, hb["y"] + hb["height"] / 2, dx_s)

            def click_body(cid):
                b = box(cid); page.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2); page.wait_for_timeout(200)

            # Every pixel column of each body (top, middle, bottom row) hits that body, never a handle; and no handle
            # that takes the pointer overlaps any other cue's body.
            # Hit-testing every pixel column of each body (rows clear of the rounded corners):
            #  - handle_hits: a press inside a body that reaches ANY other cue's handle (must be none);
            #  - foreign: columns taken by another cue's body. Edges are on whole pixels, but Chromium's hit test can
            #    still give one boundary column of an un-raised cue to the touching neighbour (a sub-pixel tie between
            #    two bodies, never a handle); at most one per touching boundary is allowed and recorded;
            #  - centre: the body's centre always hits that cue, however narrow;
            #  - overlaps: any handle that takes the pointer and overlaps another cue's body rect (must be none).
            HIT_JS = """(ids) => {
                const owner = (el) => el?.closest('[data-cue-wrap]')?.dataset.cueWrap ?? null
                const out = {}, overlaps = []
                for (const id of ids) {
                  const b = document.querySelector(`.tl-cue[data-cue=${id}]`).getBoundingClientRect()
                  const rows = [b.top + 4, (b.top + b.bottom) / 2, b.bottom - 4], handle_hits = [], foreign = new Set()
                  let cols = 0
                  for (let k = Math.ceil(b.left); k < Math.floor(b.right); k++) {
                    cols++
                    for (const y of rows) {
                      const el = document.elementFromPoint(k + 0.5, y), o = owner(el)
                      if (el?.closest('.cue-handle') && o !== id) handle_hits.push({ x: k + 0.5, y, handle: `${o}:${el.closest('.cue-handle').dataset.cueHandle}` })
                      else if (o !== id) foreign.add(`${k}:${o}`)
                    }
                  }
                  const c = document.elementFromPoint((b.left + b.right) / 2, (b.top + b.bottom) / 2)
                  out[id] = { cols, handle_hits, foreign: [...foreign], centre: owner(c) === id && !c.closest('.cue-handle') }
                }
                for (const h of document.querySelectorAll('.cue-handle')) {
                  if (getComputedStyle(h).pointerEvents === 'none') continue
                  const r = h.getBoundingClientRect(), own = h.parentElement.dataset.cueWrap
                  for (const c of document.querySelectorAll('.tl-cue[data-cue]')) {
                    if (c.dataset.cue === own) continue
                    const q = c.getBoundingClientRect()
                    if (r.left < q.right - 0.01 && r.right > q.left + 0.01 && r.top < q.bottom - 0.01 && r.bottom > q.top + 0.01)
                      overlaps.push({ handle: `${own}:${h.dataset.cueHandle}`, body: c.dataset.cue })
                  }
                }
                return { cues: out, overlaps } }"""
            ALL = ["t_a", "t_b", "t_c", "n_d", "n_e", "n_f"]
            tc0 = tcues()
            widths = {c: box(c)["width"] for c in ALL}
            # Trio 1. 1. Select A (hover it too, the worst case): its handles are active.
            click_body("t_a"); ab = box("t_a"); page.mouse.move(ab["x"] + ab["width"] / 2, ab["y"] + ab["height"] / 2)
            hit_a = page.evaluate(HIT_JS, ALL)
            a_handles_active = page.evaluate("() => [...document.querySelectorAll('[data-cue-wrap=t_a] .cue-handle')].map((h) => getComputedStyle(h).pointerEvents)")
            page.screenshot(path=str(OUT / "66-m6-caption-handles-touching.png"), clip={"x": 0, "y": ab["y"] - 60, "width": 1600, "height": 140})
            # 2. Press B in its first 3 px, the strip A's old outside handle covered, and drag left: B is boxed in, so the
            #    neighbour clamp keeps every time; with the old layout this trimmed A's end instead.
            body_drag("t_b", -1, at=min(3, widths["t_b"] / 2))
            tc1 = tcues(); b_sel1, a_sel1 = selected("t_b"), selected("t_a")
            # 3. With B selected, C's body still moves C (+2 s), making room after B.
            body_drag("t_c", 2)
            tc2 = tcues()
            # 4. Select A again, then drag B by the same strip: B moves +1 s keeping its duration; A and C stay.
            click_body("t_a")
            hit_a2 = page.evaluate(HIT_JS, ALL)
            body_drag("t_b", 1, at=min(3, widths["t_b"] / 2))
            tc3 = tcues(); b_sel3 = selected("t_b")
            # 5. B is selected: its start tab −0.5 s, its end tab +0.5 s.
            hit_b = page.evaluate(HIT_JS, ALL)
            tab_drag("t_b", "l", -0.5); tc4 = tcues()
            tab_drag("t_b", "r", 0.5); tc5 = tcues()
            # Trio 2 (0.2 s cues). 6. Select D; press E's body and drag left: E is pressed (selected), nothing moves.
            click_body("n_d"); db = box("n_d"); page.mouse.move(db["x"] + db["width"] / 2, db["y"] + db["height"] / 2)
            hit_d = page.evaluate(HIT_JS, ALL)
            body_drag("n_e", -1)
            tc6 = tcues(); e_sel6 = selected("n_e")
            # 7. F moves away by its body (+1 s); 8. with D selected, E's body moves E +0.5 s.
            body_drag("n_f", 1); tc7 = tcues()
            click_body("n_d")
            body_drag("n_e", 0.5); tc8 = tcues(); e_sel8 = selected("n_e")
            # 9. E selected: end tab +0.4 s, start tab −0.4 s.
            hit_e = page.evaluate(HIT_JS, ALL)
            tab_drag("n_e", "r", 0.4); tc9 = tcues()
            tab_drag("n_e", "l", -0.4); tc10 = tcues()
            page.evaluate("() => localStorage.setItem('aikinz.video.snap', '1')")
            page.goto(f"{BASE}/studio/video?project={pid}&seq={hsid}")                     # back to "Caption handles" for the steps below
            page.wait_for_selector(".tl-cue[data-cue=q_b]")
            # Expected saved values: the drag distance on the frame grid (±1 px of pointer rounding + one frame).
            tol = S / tpps + frame_t(1)
            near = lambda got, exp: abs(got[0] - exp[0]) <= tol and abs(got[1] - exp[1]) <= tol
            A0, B0, C0, D0, E0, F0 = (tc0[k] for k in ("t_a", "t_b", "t_c", "n_d", "n_e", "n_f"))
            expected = {"t_a": A0, "t_b": (T_(61.5), T_(63.5)), "t_c": (T_(64), T_(65)),
                        "n_d": D0, "n_e": (T_(70.3), T_(71.3)), "n_f": (T_(71.4), T_(71.6))}
            results["notes"]["caption_handles_touching"] = {
                "pps": tpps, "drawn_widths": widths, "hit_with_a": hit_a, "hit_with_a_again": hit_a2, "hit_with_b": hit_b,
                "hit_with_d": hit_d, "hit_with_e": hit_e, "a_handles_pointer_events": a_handles_active,
                "steps": {"0": tc0, "1_b_boxed": tc1, "2_c_moved": tc2, "3_b_moved": tc3, "4_b_start": tc4, "5_b_end": tc5,
                          "6_e_boxed": tc6, "7_f_moved": tc7, "8_e_moved": tc8, "9_e_end": tc9, "10_e_start": tc10},
                "expected_final": expected, "tolerance_us": tol}
            def no_steal(h):                                           # see HIT_JS above
                return not h["overlaps"] and all(
                    not c["handle_hits"] and c["centre"] and c["cols"] >= 1 and len(c["foreign"]) <= 1
                    and all(f.split(":")[1] in ALL for f in c["foreign"]) for c in h["cues"].values())
            chk["ux_touching_setup_low_zoom"] = (
                tc0 == {c["id"]: (c["start_us"], c["end_us"]) for c in next(t for t in ttl["tracks"] if t["kind"] == "caption")["cues"]}
                and all(abs(widths[c] - 1 * tpps) <= 1 and widths[c] < 21 for c in ("t_a", "t_b", "t_c")))
            chk["ux_touching_no_handle_over_a_neighbour_body"] = all(no_steal(h) for h in (hit_a, hit_a2, hit_b, hit_d, hit_e)) and a_handles_active == ["auto", "auto"]
            chk["ux_touching_press_on_b_is_b"] = tc1 == tc0 and b_sel1 and not a_sel1
            chk["ux_touching_c_moves_with_b_selected"] = tc2["t_c"] == (T_(64), T_(65)) and {k: v for k, v in tc2.items() if k != "t_c"} == {k: v for k, v in tc0.items() if k != "t_c"}
            chk["ux_touching_b_moves_keeping_duration"] = (
                b_sel3 and near(tc3["t_b"], (T_(62), T_(63))) and tc3["t_b"][1] - tc3["t_b"][0] == B0[1] - B0[0]
                and tc3["t_a"] == A0 and tc3["t_c"] == tc2["t_c"])
            chk["ux_touching_b_handles_work"] = (
                near(tc4["t_b"], (T_(61.5), tc3["t_b"][1])) and tc4["t_b"][1] == tc3["t_b"][1]
                and near(tc5["t_b"], (tc4["t_b"][0], T_(63.5))) and tc5["t_b"][0] == tc4["t_b"][0]
                and all(tc5[k] == tc3[k] for k in ("t_a", "t_c")))
            chk["ux_very_narrow_floor_only_into_free_space"] = (
                all(abs(widths[c] - 0.2 * tpps) <= 1 and widths[c] < 4 for c in ("n_d", "n_e")) and abs(widths["n_f"] - 4) <= 0.5)   # edges on whole px: ±1 px
            chk["ux_very_narrow_press_on_e_is_e"] = tc6 == tc5 and e_sel6
            chk["ux_very_narrow_e_moves_and_handles_work"] = (
                near(tc7["n_f"], (T_(71.4), T_(71.6))) and tc7["n_f"][1] - tc7["n_f"][0] == F0[1] - F0[0]
                and e_sel8 and near(tc8["n_e"], (T_(70.7), T_(70.9))) and tc8["n_e"][1] - tc8["n_e"][0] == E0[1] - E0[0] and tc8["n_d"] == D0
                and near(tc9["n_e"], (tc8["n_e"][0], T_(71.3))) and tc9["n_e"][0] == tc8["n_e"][0]
                and near(tc10["n_e"], (T_(70.3), tc9["n_e"][1])) and tc10["n_e"][1] == tc9["n_e"][1] and tc10["n_d"] == D0 and tc10["n_f"] == tc7["n_f"])
            chk["ux_touching_saved_timeline_as_expected"] = (
                set(tc10) == set(expected) and all(near(tc10[k], expected[k]) for k in expected)
                and all(on_grid(t) for v in tc10.values() for t in v))

            # ── language dropdown ──
            page.get_by_role("tab", name="Captions").click()
            page.wait_for_selector("[data-testid=caption-language]")
            lsel = page.locator("[data-testid=caption-language]")
            opts = lsel.locator("option").all_text_contents()

            def lang_now():
                page.wait_for_timeout(1800)
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
                t = page.request.get(f"{BASE}/api/v2/sequences/{hsid}").json()["timeline"]
                return next(x for x in t["tracks"] if x["id"] == "t_c1")["language"]

            lang_steps = {}
            lsel.select_option("zh-Hant"); lang_steps["zh-Hant"] = (lang_now(), page.locator("[data-testid=regional-warning]").count())
            lsel.select_option("ko"); lang_steps["ko"] = (lang_now(), page.locator("[data-testid=regional-warning]").count())
            lsel.select_option("ms"); lang_steps["ms"] = (lang_now(), page.locator("[data-testid=regional-warning]").count())
            no_custom_before = page.locator("[data-testid=caption-language-code]").count() == 0
            lsel.select_option("__other__"); page.wait_for_timeout(150)
            custom_shown = page.locator("[data-testid=caption-language-code]").count() == 1
            unchanged_on_other = lang_now() == "ms"                                             # choosing Other alone replaces nothing
            code = page.locator("[data-testid=caption-language-code]")
            code.fill("english"); code.press("Enter"); page.wait_for_timeout(200)
            invalid_msg = page.locator("[data-testid=caption-language-error]").text_content() if page.locator("[data-testid=caption-language-error]").count() else ""
            invalid_kept = lang_now() == "ms"
            code.fill("FIL"); code.press("Enter")
            custom_saved = lang_now()
            page.screenshot(path=str(OUT / "64-m6-caption-language-other.png"))
            page.reload(); page.wait_for_selector(".tl-cue")                                       # an existing custom value reopens as Other
            page.get_by_role("tab", name="Captions").click(); page.wait_for_selector("[data-testid=caption-language]")
            reopened = (page.locator("[data-testid=caption-language]").input_value(), page.locator("[data-testid=caption-language-code]").input_value())
            page.locator("[data-testid=caption-language]").select_option("en")
            hidden_again = page.locator("[data-testid=caption-language-code]").count() == 0
            back_en = lang_now()
            locked_lang = None
            page.locator("select[aria-label='Caption track']").select_option("t_c9"); page.wait_for_timeout(200)
            locked_lang = page.locator("[data-testid=caption-language]").is_disabled()
            page.locator("select[aria-label='Caption track']").select_option("t_c1"); page.wait_for_timeout(200)
            results["notes"]["language"] = {"options": opts, "steps": lang_steps, "invalid_msg": invalid_msg, "custom_saved": custom_saved,
                                            "reopened": reopened}
            chk["ux_language_dropdown_names_and_other_last"] = (opts[0] == "English" and opts[-1] == "Other…" and "Bahasa Melayu" in opts
                                                                and "Chinese (Traditional)" in opts and len(opts) == 18)
            chk["ux_language_listed_stores_code_and_regional_warning"] = (
                lang_steps == {"zh-Hant": ("zh-Hant", 1), "ko": ("ko", 1), "ms": ("ms", 0)})
            chk["ux_language_other_custom_code"] = (no_custom_before and custom_shown and unchanged_on_other and invalid_kept
                                                    and "not a standard language code" in invalid_msg and custom_saved == "fil"
                                                    and reopened == ("__other__", "fil") and hidden_again and back_en == "en")
            chk["ux_language_disabled_on_locked_track"] = locked_lang is True

            # ── fonts: a fresh page fetches only the faces its captions use ──
            fs = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": "Fonts on demand"}).json()
            ftl = fs["timeline"]
            fct = next(t for t in ftl["tracks"] if t["kind"] == "caption")
            fct["cues"] = [{"id": "q_f1", "start_us": 0, "end_us": 2 * S, "text": "Roboto words"},
                           {"id": "q_f2", "start_us": 3 * S, "end_us": 5 * S, "text": "Hi 中文"}]
            fct["style"] = {"font": "Roboto"}
            r = page.request.put(f"{BASE}/api/v2/sequences/{fs['sequence']['id']}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": ftl, "reason": "manual"})
            assert r.ok, r.text()[:300]
            fc = browser.new_context(viewport={"width": 1600, "height": 1000})
            fp = fc.new_page()
            fp.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            fetched = []
            fp.on("request", lambda rq: "/studio-assets/fonts/" in rq.url and fetched.append(rq.url.rsplit("/", 1)[-1]))
            fp.goto(f"{BASE}/login"); fp.wait_for_timeout(800)
            fp.fill("input[name=identifier]", "mara"); fp.fill("input[name=password]", "secret123")
            fp.press("input[name=password]", "Enter"); fp.wait_for_url(f"{BASE}/studio**")
            fp.goto(f"{BASE}/studio/video?project={pid}&seq={fs['sequence']['id']}")
            fp.wait_for_selector(".tl-cue")
            fp.get_by_role("tab", name="Quick preview").click()
            fp.wait_for_selector("[data-testid=caption-overlay][data-fonts=ready] .qp-caption-text", timeout=20000)
            fp.wait_for_timeout(500)
            first = sorted(set(fetched))
            # move the playhead into the Chinese cue: the fallback is needed now
            r_box = fp.locator(".tl-cue[data-cue=q_f2]").bounding_box(); ruler = fp.locator(".tl-ruler").bounding_box()
            fp.mouse.click(r_box["x"] + r_box["width"] / 2, ruler["y"] + ruler["height"] / 2); fp.wait_for_timeout(300)
            fp.wait_for_selector("[data-testid=caption-overlay][data-fonts=ready] .qp-caption-text", timeout=20000)
            fp.wait_for_timeout(500)
            second = sorted(set(fetched))
            fp.get_by_role("tab", name="Captions").click()
            fp.locator("[data-testid=caption-font]").select_option("Oswald")
            fp.wait_for_selector("[data-testid=font-sample][data-fonts=ready][data-font=Oswald]", timeout=20000)
            fp.locator("[data-testid=font-sample]").scroll_into_view_if_needed(); fp.wait_for_timeout(200)
            fp.screenshot(path=str(OUT / "65-m6-caption-fonts-menu.png"))
            third = sorted(set(fetched))
            sample_text = fp.locator("[data-testid=font-sample] [role=status]").text_content()
            groups = fp.evaluate("() => [...document.querySelectorAll('[data-testid=caption-font] optgroup')].map((g) => [g.label, g.children.length])")
            fp.locator("[data-testid=caption-font]").select_option("Roboto"); fp.wait_for_timeout(300)
            fc.close()
            results["notes"]["fonts_on_demand"] = {"first": first, "second": second, "third": third, "groups": groups, "sample": sample_text}
            chk["ux_fonts_only_needed_faces_are_fetched"] = (
                first == ["Roboto-Regular.ttf"] and second == ["NotoSansSC-Regular.otf", "Roboto-Regular.ttf"]
                and third == ["NotoSansSC-Regular.otf", "Oswald-Regular.ttf", "Roboto-Regular.ttf"] and sample_text == "Oswald loaded")
            chk["ux_font_menu_12_families_in_4_groups"] = groups == [["Sans-serif", 8], ["Condensed / display", 1], ["Serif", 2], ["CJK", 1]]

            # ── 6. Transcription (only with AIKINZ_TEST_ASR; a separate project) ──
            asr_model = os.environ.get("AIKINZ_TEST_ASR")
            if asr_model:
                import shutil
                import speechlib
                from studio_api import models as mdl
                folder = f"{asr_model}@{mdl.bundle_digest(mdl.BUNDLES[asr_model])[:16]}"
                real = Path(os.environ.get("AIKINZ_TEST_ASR_MODELS") or (Path.home() / ".aikinz" / "models")) / folder
                shutil.copytree(real, tmp / "data" / "models" / folder)          # read-only source; the copy is verified by the server
                short_wav, _ = speechlib.synthesize(speechlib.script_with_pauses(1, seed=3))
                long_wav, _ = speechlib.synthesize(speechlib.script_with_pauses(10, seed=1))
                apid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Transcribe", "kind": "video"}).json()["project"]["id"]
                ids = {}
                for nm, f in (("speech_short.wav", short_wav), ("speech_long.wav", long_wav)):
                    r = page.request.post(f"{BASE}/api/v2/projects/{apid}/media", headers=hdr,
                                          multipart={"file": {"name": nm, "mimeType": "audio/wav", "buffer": f.read_bytes()}})
                    assert r.ok, r.text()[:300]
                    ids[nm] = r.json()["media"]["id"]
                # short file: 2 s on the timeline, source 0–40 s (words after 40 s are outside the clip); long file at 60 s
                asid = make_seq(page, hdr, apid, "Transcribe", {"t_a1": [clip("c_s", ids["speech_short.wav"], 2, 0, 40),
                                                                         clip("c_l", ids["speech_long.wav"], 60, 0, 600)]})
                page.goto(f"{BASE}/studio/video?project={apid}&seq={asid}")
                page.wait_for_selector(".tl-clip[data-clip=c_s]")
                page.get_by_role("tab", name="Captions").click()
                page.wait_for_function("() => document.querySelector('[data-testid=asr-status]')?.textContent.includes('Speech-to-text: Available')", timeout=120000)
                page.evaluate("""() => { window.__tp = []; new MutationObserver(() => { const el = document.querySelector('[data-testid=transcribe-progress]')
                  if (el) window.__tp.push(el.textContent.trim()) }).observe(document.body, { childList: true, characterData: true, subtree: true }) }""")
                src_opts = page.locator("select[aria-label='File to transcribe'] option").all_text_contents()
                short_opt = next(o for o in src_opts if o.startswith("speech_short.wav"))
                long_opt = next(o for o in src_opts if o.startswith("speech_long.wav"))
                page.locator("select[aria-label='File to transcribe']").select_option(label=short_opt)
                page.locator("[data-testid=transcribe-start]").click()
                page.wait_for_selector("[data-testid=transcript]", timeout=300000)
                tp = page.evaluate("() => window.__tp")
                pcts = sorted({int(m.group(1)) for x in tp for m in [re.search(r"(\d+)%", x)] if m})
                words = page.locator("[data-testid=transcript] .tw").count()
                page.screenshot(path=str(OUT / "67-m6-transcript.png"))
                ax_block += axe(page, "transcription panel with a transcript", results["axe"])
                chk["s4_real_progress_then_transcript"] = any(0 < p < 100 for p in pcts) and words > 20
                # S4 review §4: the underlined (low-confidence) words are exactly those with p < 0.5, in order
                api_words = [w for s in page.request.get(f"{BASE}/api/v2/media/{ids['speech_short.wav']}/transcript").json()
                             ["transcript"]["result"]["segments"] for w in s["words"]]
                ui_low = page.locator("[data-testid=transcript] .tw.low").all_text_contents()
                chk["s4r_low_confidence_words_underlined"] = (
                    words == len(api_words) and ui_low == [w["word"] for w in api_words if w["p"] < 0.5])
                results["notes"]["low_confidence"] = {"words": len(api_words), "underlined": len(ui_low)}
                results["notes"]["transcribe_progress"] = {"percent_seen": pcts, "words": words}
                # generate captions → report → confirmed apply (one edit) → pinned checkpoint
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
                page.locator("[data-testid=generate-captions]").click()
                page.wait_for_selector("[data-testid=generate-summary]")
                gen_summary = page.locator("[data-testid=generate-summary]").text_content()
                # S4 review §5: the clip-movement warning is visible BEFORE the captions are applied
                clip_warn = page.locator("[data-testid=generate-clip-warning]")
                apply_btn = page.get_by_role("button", name="Add captions", exact=True)
                chk["s4r_generate_dialog_warns_clips_do_not_follow"] = (
                    clip_warn.is_visible() and apply_btn.is_visible() and page.locator(".tl-cue").count() == 0
                    and clip_warn.text_content().strip() == (
                        "Generated captions are placed at their current timeline positions. If you move or trim the source clips "
                        "afterwards, the captions will not automatically follow them. Arrange your clips before generating captions."))
                page.screenshot(path=str(OUT / "68-m6-captions-from-transcript.png"))
                ax_block += axe(page, "generate-captions dialog", results["axe"])
                page.get_by_role("button", name="Add captions", exact=True).click()
                page.wait_for_function("() => document.querySelectorAll('.tl-cue').length > 0", timeout=15000)
                n_cues_ui = page.locator(".tl-cue").count()
                page.evaluate("() => document.activeElement?.blur()")
                page.keyboard.press("Control+z"); page.wait_for_timeout(300)
                after_undo = page.locator(".tl-cue").count()
                page.keyboard.press("Control+Shift+z"); page.wait_for_timeout(300)
                after_redo = page.locator(".tl-cue").count()
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
                page.wait_for_timeout(1500)
                tl = page.request.get(f"{BASE}/api/v2/sequences/{asid}").json()["timeline"]
                cues = next(t for t in tl["tracks"] if t["id"] == "t_c1")["cues"]
                inside = all(2 * S <= c["start_us"] < c["end_us"] <= 42 * S for c in cues)
                rules_ok = all(c["end_us"] - c["start_us"] >= 200_000 and len(c["text"].split("\n")) <= 2
                               and all(len(line) <= 42 for line in c["text"].split("\n")) for c in cues)
                ordered = all(a["end_us"] <= b["start_us"] for a, b in zip(cues, cues[1:]))
                revs = page.request.get(f"{BASE}/api/v2/sequences/{asid}/revisions").json()["revisions"]
                chk["s4_generated_captions_inside_clip_within_rules"] = bool(cues) and inside and rules_ok and ordered
                chk["s4_generate_is_one_undoable_edit"] = after_undo == 0 and after_redo == n_cues_ui == len(cues)
                chk["s4_generate_checkpoint"] = any(r["pinned"] and r["label"] == "Captions from transcript" for r in revs)
                results["notes"]["generate"] = {"summary": gen_summary, "cues": len(cues), "first": cues[:3]}

                # S4 review §1–§2: spoken language (not translation); a wrong choice is warned about and
                # "Use detected language" starts a fresh, distinct transcription
                label_ok = (page.locator("[data-testid=row-spoken-language] .field-row-label").text_content().strip() == "Spoken language"
                            and "not a translation" in page.locator("[data-testid=asr-language-hint]").text_content())
                short_id = ids["speech_short.wav"]
                page.locator("[data-testid=asr-language]").select_option("zh")
                page.locator("[data-testid=transcribe-start]").click()
                page.wait_for_selector("[data-testid=language-mismatch]", timeout=300000)
                mm = page.locator("[data-testid=language-mismatch]").text_content()
                zh_t = page.request.get(f"{BASE}/api/v2/media/{short_id}/transcript").json()["transcript"]
                page.screenshot(path=str(OUT / "69-m6-language-mismatch.png"))
                ax_block += axe(page, "spoken-language mismatch warning", results["axe"])
                chk["s4r_spoken_language_label_and_hint"] = label_ok
                chk["s4r_wrong_language_is_warned"] = (
                    mm.startswith("You selected Chinese, but the speech appears to be English (en, ")
                    and "unreliable word timings" in mm and zh_t["result"]["language"] == "zh"           # used as given
                    and zh_t["result"]["language_check"]["status"] == "mismatch")
                page.locator("[data-testid=use-detected-language]").click()
                page.wait_for_function("""() => !document.querySelector('[data-testid=language-mismatch]')
                  && document.querySelector('[data-testid=transcript]') && !document.querySelector('[data-testid=transcribe-progress]')""",
                                       timeout=300000)
                en_t = page.request.get(f"{BASE}/api/v2/media/{short_id}/transcript").json()["transcript"]
                chk["s4r_use_detected_language_retranscribes"] = (
                    page.locator("[data-testid=asr-language]").input_value() == "en"
                    and en_t["result"]["language"] == "en" and en_t["result"]["language_check"]["status"] == "match"
                    and en_t["request_key"] != zh_t["request_key"] and en_t["id"] != zh_t["id"])
                results["notes"]["language_check"] = {"mismatch_text": mm, "zh": zh_t["result"]["language_check"],
                                                      "en": en_t["result"]["language_check"]}

                def worker_pids():
                    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                          "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*asr_worker.py*' } | ForEach-Object { $_.ProcessId }"],
                                         capture_output=True, text=True).stdout
                    return {int(x) for x in out.split()}

                def run_until(pct):
                    before = worker_pids()
                    page.locator("select[aria-label='File to transcribe']").select_option(label=long_opt)
                    page.locator("[data-testid=transcribe-start]").click()
                    page.wait_for_function(f"""() => {{ const t = document.querySelector('[data-testid=transcribe-progress]')?.textContent ?? ''
                      const m = t.match(/(\\d+)%/); return t.includes('Transcribing') && m && +m[1] >= {pct} }}""", timeout=300000)
                    return worker_pids() - before

                def gone(pids, timeout=15):
                    end = time.time() + timeout
                    while time.time() < end:
                        if not (pids & worker_pids()):
                            return True
                        time.sleep(0.5)
                    return False

                # cancel mid-run: the child process is gone
                running = run_until(15)
                page.get_by_role("button", name="Cancel transcription").click()
                page.wait_for_selector("text=Transcription cancelled", timeout=30000)
                chk["s4_cancel_stops_child"] = bool(running) and gone(running)
                long_id = ids["speech_long.wav"]
                chk["s4_cancel_saves_nothing"] = page.request.get(f"{BASE}/api/v2/media/{long_id}/transcript").json()["transcript"] is None
                # Clear transcript during a run: nothing appears afterwards
                running2 = run_until(15)
                page.locator("[data-testid=transcript-clear]").click()
                page.wait_for_selector("[role=alertdialog], [aria-modal=true]")
                ax_block += axe(page, "clear-transcript confirm during a run", results["axe"])
                page.locator(".modal, [role=dialog]").get_by_role("button", name="Clear transcript", exact=True).click()
                page.wait_for_function("() => !document.querySelector('[data-testid=transcribe-progress]')", timeout=30000)
                stopped = gone(running2)
                page.wait_for_timeout(5000)
                after = page.request.get(f"{BASE}/api/v2/media/{long_id}/transcript").json()
                chk["s4_clear_during_run_leaves_nothing"] = (stopped and after["transcript"] is None
                                                             and after["job"]["status"] == "cancelled"
                                                             and page.locator("[data-testid=transcript]").count() == 0)
                results["notes"]["transcribe_cancel"] = {"children": sorted(running), "clear_children": sorted(running2),
                                                         "after_clear_job": after["job"]}
            else:
                results["notes"]["transcription"] = "skipped: AIKINZ_TEST_ASR is not set"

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

            # ── 10. Revisions: two tabs, the same caption edited in both → 409 → Keep mine ──
            def cur_rev():
                return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["sequence"]["revision"]
            # A known caption on the first caption track (earlier steps may leave the chosen track empty).
            page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
            tl = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]
            ctrack = next(t for t in tl["tracks"] if t["kind"] == "caption" and not t.get("locked"))
            last_end = max([c["end_us"] for t in tl["tracks"] if t["kind"] == "caption" for c in t["cues"]] + [0])
            cue_id = "q_conflict"
            ctrack["cues"].append({"id": cue_id, "start_us": last_end + S, "end_us": last_end + 3 * S, "text": "Before the conflict"})
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": cur_rev(), "timeline": tl, "reason": "manual"})
            assert r.ok, r.text()[:300]

            def open_conflict_cue(pg):
                pg.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
                pg.wait_for_selector(".tl-clip[data-clip=c_v1]", timeout=20000)
                pg.get_by_role("tab", name="Captions").click()
                pg.locator("[data-testid=caption-track-select]").select_option(ctrack["id"])
                pg.wait_for_selector(f"[data-cue-row={cue_id}] textarea", timeout=15000)
                pg.evaluate("(id) => document.querySelector(`[data-cue-row=${id}]`).scrollIntoView({ block: 'center' })", cue_id)
            open_conflict_cue(page)
            page_b = ctx.new_page()
            page_b.on("console", on_console)
            open_conflict_cue(page_b)
            rev0 = cur_rev()
            ta = page.locator(f"[data-cue-row={cue_id}] textarea")
            ta.fill("Edited in tab A"); page.locator(f"[data-cue-row={cue_id}] .cue-num").focus()
            page.wait_for_function(f"() => document.querySelector('.save-state')?.textContent.includes('rev {rev0 + 1}')", timeout=15000)
            b_notified = True
            try:
                page_b.wait_for_selector("text=This sequence was changed in another tab", timeout=10000)
            except Exception:
                b_notified = False
            conflict["on"] = True
            tb = page_b.locator(f"[data-cue-row={cue_id}] textarea")
            b_before = tb.input_value()
            tb.fill("Edited in tab B"); page_b.locator(f"[data-cue-row={cue_id}] .cue-num").focus()
            page_b.wait_for_selector("role=alertdialog", timeout=15000)
            page_b.wait_for_timeout(400)
            dialog_text = page_b.locator("[role=alertdialog]").inner_text()
            rev_at_409 = cur_rev()
            page_b.screenshot(path=str(OUT / "109-m6-caption-conflict-dialog.png"))
            page_b.get_by_role("button", name="Keep mine").click()
            page_b.wait_for_function(f"() => document.querySelector('.save-state')?.textContent.includes('rev {rev0 + 2}')", timeout=15000)
            conflict["on"] = False
            revs = page.request.get(f"{BASE}/api/v2/sequences/{sid}/revisions").json()
            tl = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]
            saved = next(c["text"] for t in tl["tracks"] if t["kind"] == "caption" for c in t["cues"] if c["id"] == cue_id)
            results["notes"]["caption_conflict"] = {"cue": cue_id, "rev_before": rev0, "rev_at_409": rev_at_409,
                                                    "b_text_before_edit": b_before, "dialog": dialog_text,
                                                    "revisions": [(r["revision"], r["reason"]) for r in revs["revisions"][:3]],
                                                    "saved_text": saved, "expected_console": results.get("expected_console", [])}
            chk["caption_conflict_other_tab_notified"] = b_notified
            chk["caption_conflict_409_opens_dialog"] = (rev_at_409 == rev0 + 1 and "another tab" in dialog_text.lower()
                                                        and len(results.get("expected_console", [])) == 1)
            chk["caption_conflict_keep_mine_saves_b"] = (revs["current"] == rev0 + 2 and revs["revisions"][0]["reason"] == "keep_mine"
                                                        and saved == "Edited in tab B")
            page_b.close()

            chk["axe_m6_flow_states_no_serious_or_critical"] = not ax_block
            results["axe_blocking"] = ax_block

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
