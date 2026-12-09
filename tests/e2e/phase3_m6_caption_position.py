"""
Caption position in the video frame (owner request before M6 S5), in a real Edge browser with real
pointer events, the real server and autosave. Not part of pytest. No speech-to-text engine is needed.

Sequence: a black video clip 0–8 s on Video 1; captions q_1 "Move me" 0–2 s, q_2 "Second caption" 2–4 s,
q_3 "Third one" 4–6 s (track style: bottom, margin 60, Inter 54).

  A. Default place: captions that were never moved sit where the style puts them (bottom centre); an
     unselected caption cannot be dragged (a drag on it changes nothing).
  B. Drag: q_1 selected and dragged up and left. It follows the pointer; on release one revision is saved
     with q_1.pos = the new centre as frame fractions; text, times, track, the other captions, the clip and
     the playhead are unchanged.
  C. Edges: dragged far past the top-left and then the bottom-right corner: the caption stops at the frame
     edge (its box touches it, never crosses it), and the stored position is the clamped one.
  D. Switching captions: q_2 shows at its default place; back on q_1 it is where it was moved.
  E. Undo / Redo restore the previous / next position (preview and saved); "Default position" in the
     caption list puts it back at the style place, and Undo brings the moved position back.
  F. Reload: the position is still there.
  G. Other preview sizes (windows 1400×900 and 2200×1400): the same place relative to the frame.
  H. Export path: the saved timeline's ASS file (captions.write_ass at the sequence size, the file M7 burns
     in) rendered with libass onto 1920×1080 and 1280×720 frames puts the caption's ink at the same
     frame-relative place as the preview (moved q_1 and default q_2).
  I. Caption position section (owner amendment A3), directly below Caption style: before anything is set it
     shows the default (bottom centre, 50 % / 94.4 %). The Centre preset and then Vertical 20 move every
     caption (one revision each, autosaved), and q_1's own dragged place is replaced so it moves too; text,
     times, clips unchanged. Dragging q_2 afterwards moves only q_2. Undo / Redo for the drag and for the
     position. A new value brings q_2 back with the others. Reload keeps it. Preview at two window sizes and
     libass at 1920×1080 and 1280×720 agree. "Reset position" puts every caption back at the style place in
     one revision, and Undo brings the position back.
  J. Layout: the editor's sections are the caption track, Caption style, Caption position, then the rest;
     Caption style has no position controls; at windows 1400×900, 1600×1000 and 2200×1400 the presets,
     sliders, number fields, status and button fit inside the section, each slider level with its field.
  K. Presets and fine adjustment: each of the nine presets is one revision, is shown as the current one, and
     puts the caption's text box at the expected margins inside the frame; libass agrees with the preview
     (presets 7, 6 and 3) and keeps a long two-line caption inside the margins for the four corners at two
     output sizes. Four arrow-key steps on the X slider are one Undo step; the Y number field is one edit.
     Reset position returns to the default.
  L. Caption numbers in the caption list: text / background contrast at least 4.5 : 1 when normal, hovered,
     focused, pressed and selected (also selected and hovered); numbering and selection unchanged.

  M. Default placement (owner correction): Position and Vertical margin are only in Caption position's
     Default placement subsection (none in Caption style). With no position set they place the captions:
     Top, then margin 100, each one revision, the preview's text box top at 60 / 1080 then 100 / 1080 of the
     frame, the Top-centre preset shown as current; Middle disables the margin. A preset makes the subsection
     visibly not in use (fields disabled, "Not in use" note); Undo / Redo switch it back and forth; Reset
     position brings the captions back to the default placement (Top, margin 100) in one revision, the
     style itself unchanged.

Writes screenshots 98–107 and e2e-m6-caption-position-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_caption_position.py
"""
import copy
import io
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
PORT = 5079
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


def ink_rgb(png: bytes):
    """Ink box of white caption text in an RGB screenshot: pixels bright in all channels (the selection
    outline is the primary colour and is not counted)."""
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(io.BytesIO(png)).convert("RGB")).astype(int)
    m = a.min(axis=2) > 160
    ys, xs = np.nonzero(m)
    if not len(ys):
        return None, a.shape
    return (int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())), a.shape


def main() -> int:
    import numpy as np
    from PIL import Image
    from playwright.sync_api import sync_playwright
    import libass_render as LR
    from processors import FFMPEG
    from studio_api.video.captions import write_ass
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_cappos_"))
    black = tmp / "black.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=1280x720:r=30:d=8", "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(black)], check=True)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    results = {"console_errors": [], "checks": {}, "notes": {}}
    chk, notes = results["checks"], results["notes"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hdr = register(page, "nadia")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Caption place", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(black)])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 1", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=240000)
            mid = page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"][0]["id"]

            s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": "Place"}).json()
            sid = s["sequence"]["id"]
            tl = s["timeline"]
            for t in tl["tracks"]:
                if t["id"] == "t_v1":
                    t["items"] = [{"id": "c_k", "media_id": mid, "link": None, "start_us": 0, "in_us": 0, "out_us": 8 * S, "speed": 1}]
                if t["kind"] == "caption":
                    t["cues"] = [{"id": "q_1", "start_us": 0, "end_us": 2 * S, "text": "Move me"},
                                 {"id": "q_2", "start_us": 2 * S, "end_us": 4 * S, "text": "Second caption"},
                                 {"id": "q_3", "start_us": 4 * S, "end_us": 6 * S, "text": "Third one"}]
                    cap_id = t["id"]
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": tl, "reason": "manual"})
            assert r.ok, r.text()[:400]

            def saved():
                return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()

            def cues_of(d):
                return {c["id"]: c for t in d["timeline"]["tracks"] if t["kind"] == "caption" for c in t["cues"]}

            def clips_of(d):
                return [(t["id"], i) for t in d["timeline"]["tracks"] if t["kind"] != "caption" for i in t["items"]]

            def wait_saved(pred, timeout=12):
                end = time.time() + timeout
                while time.time() < end:
                    d = saved()
                    if pred(d):
                        return d
                    time.sleep(0.4)
                return saved()

            def open_seq():
                page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
                page.wait_for_selector(".tl-cue", timeout=30000)
                page.get_by_role("tab", name="Captions").click()
                page.wait_for_selector("[data-cue-row=q_1]")
                page.wait_for_timeout(400)

            def select_cue(cid):
                num = page.locator(f"[data-cue-row={cid}] .cue-num")
                num.click()
                try:
                    page.wait_for_selector(f"[data-cue-overlay={cid}] .qp-caption-text", timeout=2000)
                except Exception:
                    # Existing list behaviour (not part of this change): on a partly visible row, mouse-down
                    # focuses the row, which selects it and scrolls the list before mouse-up, so the click
                    # (and its seek) is lost. The row is now in place; the second click seeks.
                    notes.setdefault("second_click_needed", []).append(cid)
                    num.click()
                page.wait_for_selector(f"[data-testid=caption-overlay][data-fonts=ready] [data-cue-overlay={cid}] .qp-caption-text", timeout=20000)
                page.wait_for_function("() => document.fonts.status === 'loaded'")
                page.wait_for_timeout(300)

            def frame():
                return page.locator("[data-testid=caption-overlay]").bounding_box()

            def text_box(cid):
                return page.locator(f"[data-cue-overlay={cid}] .qp-caption-text").bounding_box()

            def rel(cid):
                f, b = frame(), text_box(cid)
                return ((b["x"] + b["width"] / 2 - f["x"]) / f["width"], (b["y"] + b["height"] / 2 - f["y"]) / f["height"])

            def data_pos(cid):
                return page.locator(f"[data-cue-overlay={cid}]").get_attribute("data-pos")

            def timecode():
                return page.locator(".qp-bar .tl-timecode").inner_text()

            def drag_caption(cid, dx, dy, steps=12, during=None):
                b = text_box(cid)
                x0, y0 = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
                page.mouse.move(x0, y0); page.mouse.down()
                trail = []
                for k in range(1, steps + 1):
                    page.mouse.move(x0 + dx * k / steps, y0 + dy * k / steps); page.wait_for_timeout(25)
                    trail.append(data_pos(cid))
                page.wait_for_timeout(120)
                seen = during() if during else None
                page.mouse.up()
                page.wait_for_timeout(300)
                return trail, seen

            def close(a, b, tol):
                return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol

            open_seq()
            page.wait_for_selector("[data-testid=caption-overlay][data-fonts=ready] [data-cue-overlay=q_1]", timeout=20000)
            page.wait_for_timeout(400)

            # ── A. Default place; an unselected caption is not draggable ─────────────────────
            f = frame()
            scale = f["height"] / 1080
            b = text_box("q_1")
            default_q1 = rel("q_1")
            notes["A"] = {"frame": f, "q1_box": b, "q1_rel": default_q1, "data_pos": data_pos("q_1")}
            chk["A_default_place_bottom_centre"] = (data_pos("q_1") == "style" and abs(default_q1[0] - 0.5) < 0.01
                                                   and abs((f["y"] + f["height"]) - (b["y"] + b["height"]) - 60 * scale) < 3)
            rev0 = saved()["sequence"]["revision"]
            movable_before = page.locator("[data-cue-overlay=q_1].qp-caption-movable").count()
            page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2); page.mouse.down()
            page.mouse.move(b["x"] + b["width"] / 2 - 150, b["y"] - 150, steps=8); page.mouse.up()
            page.wait_for_timeout(2500)
            chk["A_unselected_caption_cannot_be_dragged"] = (movable_before == 0 and data_pos("q_1") == "style"
                                                            and saved()["sequence"]["revision"] == rev0)

            # ── B. Drag the selected caption ─────────────────────────────────────────────────
            select_cue("q_1")
            before = saved()
            tc0 = timecode()
            start = rel("q_1")
            f = frame()
            dx, dy = -0.25 * f["width"], -0.45 * f["height"]
            trail, mid_rev = drag_caption("q_1", dx, dy, during=lambda: saved()["sequence"]["revision"])
            want = (start[0] - 0.25, start[1] - 0.45)
            d = wait_saved(lambda d: "pos" in cues_of(d)["q_1"])
            page.wait_for_timeout(1500)
            d = saved()
            p1 = cues_of(d)["q_1"].get("pos")
            moved_rel = rel("q_1")
            cb, ca = cues_of(before), cues_of(d)
            notes["B"] = {"start_rel": start, "want": want, "stored": p1, "preview_rel": moved_rel, "trail": trail,
                          "revision": [before["sequence"]["revision"], mid_rev, d["sequence"]["revision"]]}
            chk["B_movable_when_selected"] = page.locator("[data-cue-overlay=q_1].qp-caption-movable").count() == 1
            chk["B_follows_the_pointer_live_saved_on_release"] = (len({t for t in trail if t}) >= 8 and trail[-1] != "style"
                                                                 and mid_rev == before["sequence"]["revision"])
            chk["B_stored_as_frame_fractions_one_revision"] = (p1 is not None and close((p1["x"], p1["y"]), want, 0.004)
                                                               and d["sequence"]["revision"] == before["sequence"]["revision"] + 1)
            chk["B_preview_centred_on_the_stored_point"] = p1 is not None and close(moved_rel, (p1["x"], p1["y"]), 0.003)
            chk["B_only_the_position_changed"] = (
                {k: {x: y for x, y in v.items() if x != "pos"} for k, v in ca.items()} == cb
                and "pos" not in ca["q_2"] and "pos" not in ca["q_3"] and clips_of(d) == clips_of(before)
                and [t["id"] for t in d["timeline"]["tracks"]] == [t["id"] for t in before["timeline"]["tracks"]]
                and timecode() == tc0)
            page.screenshot(path=str(OUT / "98-m6-caption-moved-in-frame.png"))

            # ── C. Edges ─────────────────────────────────────────────────────────────────────
            edge = {}
            for name, (ex, ey) in (("top_left", (-3000, -3000)), ("bottom_right", (3000, 3000))):
                r0 = saved()["sequence"]["revision"]
                drag_caption("q_1", ex, ey)
                f, b = frame(), text_box("q_1")
                d = wait_saved(lambda d: d["sequence"]["revision"] > r0)
                page.wait_for_timeout(1200)
                d = saved()
                p = cues_of(d)["q_1"]["pos"]
                gaps = {"left": b["x"] - f["x"], "top": b["y"] - f["y"],
                        "right": f["x"] + f["width"] - (b["x"] + b["width"]), "bottom": f["y"] + f["height"] - (b["y"] + b["height"])}
                edge[name] = {"gaps_px": {k: round(v, 2) for k, v in gaps.items()}, "stored": p, "preview_rel": rel("q_1"),
                              "revisions": [r0, d["sequence"]["revision"]]}
                inside = all(v >= -0.75 for v in gaps.values())
                touching = (gaps["left"] < 1.5 and gaps["top"] < 1.5) if name == "top_left" else (gaps["right"] < 1.5 and gaps["bottom"] < 1.5)
                chk[f"C_{name}_stops_at_the_frame_edge"] = (inside and touching and close(rel("q_1"), (p["x"], p["y"]), 0.003)
                                                            and d["sequence"]["revision"] == r0 + 1)
                if name == "top_left":
                    page.screenshot(path=str(OUT / "99-m6-caption-at-frame-edge.png"))
            notes["C"] = edge
            # a place in the middle of the frame for the rest
            cur = rel("q_1"); f = frame()
            r0 = saved()["sequence"]["revision"]
            prev_pos = cues_of(saved())["q_1"]["pos"]
            drag_caption("q_1", (0.3 - cur[0]) * f["width"], (0.35 - cur[1]) * f["height"])
            d = wait_saved(lambda d: d["sequence"]["revision"] > r0)
            page.wait_for_timeout(1200)
            placed = cues_of(saved())["q_1"]["pos"]
            notes["placed"] = placed

            # ── D. Switching captions ────────────────────────────────────────────────────────
            select_cue("q_2")
            q2_rel = rel("q_2"); q2_pos = data_pos("q_2")
            select_cue("q_1")
            back_rel = rel("q_1")
            notes["D"] = {"q2_rel": q2_rel, "q2_data_pos": q2_pos, "q1_back_rel": back_rel}
            chk["D_other_caption_at_default_place"] = q2_pos == "style" and abs(q2_rel[0] - 0.5) < 0.01 and abs(q2_rel[1] - default_q1[1]) < 0.01
            chk["D_back_on_the_moved_caption_it_is_where_it_was"] = (data_pos("q_1") == f"{placed['x']:.4f},{placed['y']:.4f}"
                                                                    and close(back_rel, (placed["x"], placed["y"]), 0.003))

            # ── E. Undo / Redo / Default position ────────────────────────────────────────────
            undo = page.get_by_role("button", name="Undo", exact=True).first
            redo = page.get_by_role("button", name="Redo", exact=True).first
            undo.click(); page.wait_for_timeout(300)
            u_rel = rel("q_1")
            d = wait_saved(lambda d: cues_of(d)["q_1"].get("pos") == prev_pos)
            u_saved = cues_of(d)["q_1"].get("pos")
            redo.click(); page.wait_for_timeout(300)
            r_rel = rel("q_1")
            d = wait_saved(lambda d: cues_of(d)["q_1"].get("pos") == placed)
            r_saved = cues_of(d)["q_1"].get("pos")
            chk["E_undo_restores_the_previous_position"] = close(u_rel, (prev_pos["x"], prev_pos["y"]), 0.003) and u_saved == prev_pos
            chk["E_redo_repeats_the_move"] = close(r_rel, (placed["x"], placed["y"]), 0.003) and r_saved == placed
            page.locator("[data-cue-row=q_1] [data-testid=cue-default-position]").click()
            page.wait_for_timeout(300)
            dp_rel = rel("q_1"); dp_attr = data_pos("q_1")
            d = wait_saved(lambda d: "pos" not in cues_of(d)["q_1"])
            dp_saved = "pos" in cues_of(d)["q_1"]
            no_button = page.locator("[data-cue-row=q_1] [data-testid=cue-default-position]").count() == 0
            undo.click(); page.wait_for_timeout(300)
            d = wait_saved(lambda d: cues_of(d)["q_1"].get("pos") == placed)
            notes["E"] = {"undo_rel": u_rel, "undo_saved": u_saved, "redo_rel": r_rel, "redo_saved": r_saved,
                          "default_rel": dp_rel, "default_attr": dp_attr}
            chk["E_default_position_button_then_undo"] = (dp_attr == "style" and close(dp_rel, default_q1, 0.006) and not dp_saved
                                                         and no_button and cues_of(d)["q_1"].get("pos") == placed
                                                         and data_pos("q_1") == f"{placed['x']:.4f},{placed['y']:.4f}")
            page.wait_for_timeout(2500)

            # ── F. Reload ────────────────────────────────────────────────────────────────────
            open_seq()
            select_cue("q_1")
            reload_rel = rel("q_1")
            notes["F"] = {"rel": reload_rel}
            chk["F_position_kept_after_reload"] = close(reload_rel, (placed["x"], placed["y"]), 0.003)

            # ── G. Another preview size ──────────────────────────────────────────────────────
            def ink_rel():
                box, shape = ink_rgb(page.locator(".qp-frame").screenshot())
                return ((box[2] + box[3]) / 2 / shape[1], (box[0] + box[1]) / 2 / shape[0])
            sizes = {"1600x1000": (frame(), rel("q_1"), ink_rel())}
            for vw, vh in ((1400, 900), (2200, 1400)):
                page.set_viewport_size({"width": vw, "height": vh})
                page.wait_for_timeout(800)
                sizes[f"{vw}x{vh}"] = (frame(), rel("q_1"), ink_rel())
            notes["G"] = {k: {"frame": f_, "box_rel": r_, "ink_rel": i_} for k, (f_, r_, i_) in sizes.items()}
            widths = [f_["width"] for f_, _, _ in sizes.values()]
            ref = sizes["1600x1000"][2]
            # The drawn text (its ink) is at the same frame-relative place at every size (as libass places it
            # at every output size, H); the text box's own centre can differ by about a pixel at small sizes.
            chk["G_same_place_at_other_preview_sizes"] = (max(widths) - min(widths) > 150 and all(
                abs(i_[0] - ref[0]) <= 0.006 and abs(i_[1] - ref[1]) <= 0.008 and abs(r_[0] - placed["x"]) <= 0.003
                and abs(r_[1] - placed["y"]) <= 0.008 for _, r_, i_ in sizes.values()))
            page.set_viewport_size({"width": 1600, "height": 1000})
            page.wait_for_timeout(800)

            # ── H. Export path: libass with the saved timeline's ASS file ────────────────────
            d = saved()
            track = next(t for t in d["timeline"]["tracks"] if t["kind"] == "caption")
            fontsdir = ROOT / "assets" / "fonts"
            export = {}
            shots = {}
            for cid, at_us in (("q_1", 1 * S), ("q_2", 3 * S)):
                select_cue(cid)
                page.wait_for_timeout(300)
                png = page.locator(".qp-frame").screenshot()
                box, shape = ink_rgb(png)
                prev = ((box[2] + box[3]) / 2 / shape[1], (box[0] + box[1]) / 2 / shape[0])
                export[cid] = {"preview_ink_rel": prev, "preview_px": list(shape[:2])}
                for w, h in ((1920, 1080), (1280, 720)):
                    # The ASS file is written at the sequence size (PlayRes, as the overlay assumes); libass
                    # scales the whole script to the output frame, here 1920x1080 or 1280x720.
                    img, _ = LR.render(write_ass(track, 1920, 1080), w, h, at_us / S, fontsdir)
                    t_, b_, l_, r_ = LR.ink_box(img)
                    lib = ((l_ + r_) / 2 / w, (t_ + b_) / 2 / h)
                    export[cid][f"libass_{w}x{h}_rel"] = lib
                    export[cid][f"diff_{w}x{h}"] = (round(abs(lib[0] - prev[0]), 4), round(abs(lib[1] - prev[1]), 4))
                    if w == 1920:
                        shots[cid] = (png, img)
            notes["H"] = export
            chk["H_rendered_caption_matches_the_preview_position"] = all(
                export[c][f"diff_{w}x{h}"][0] <= 0.006 and export[c][f"diff_{w}x{h}"][1] <= 0.008
                for c in ("q_1", "q_2") for (w, h) in ((1920, 1080), (1280, 720)))
            # side by side: preview (left) and libass at 1920×1080 (right) for the moved caption
            pv = Image.open(io.BytesIO(shots["q_1"][0])).convert("RGB").resize((960, 540))
            lb = Image.fromarray(shots["q_1"][1]).convert("RGB").resize((960, 540))
            canvas = Image.new("RGB", (1940, 560), (40, 40, 48))
            canvas.paste(pv, (10, 10)); canvas.paste(lb, (970, 10))
            canvas.save(OUT / "100-m6-caption-position-preview-vs-libass.png")
            # ── I. Caption position section (owner amendment A3) ─────────────────────────────
            px, py = page.locator("[data-testid=caption-pos-x]"), page.locator("[data-testid=caption-pos-y]")

            def src(cid):
                return page.locator(f"[data-cue-overlay={cid}]").get_attribute("data-pos-source")

            def track_of(d):
                return next(t for t in d["timeline"]["tracks"] if t["kind"] == "caption")

            def at_each(want):
                """Select every caption in turn: (data-pos-source, preview centre) and whether it is on `want`."""
                out = {}
                for cid in ("q_1", "q_2", "q_3"):
                    select_cue(cid)
                    out[cid] = (src(cid), rel(cid))
                return out, all(sv == "track" and close(r_, want, 0.003) for sv, r_ in out.values())

            def type_into(loc, value):
                loc.fill(value); loc.press("Enter"); page.wait_for_timeout(300)

            I = {}
            d0 = saved()
            def pressed():
                return [a for a in range(1, 10) if page.locator(f"[data-testid=caption-preset-{a}]").get_attribute("aria-pressed") == "true"]

            def status():
                return page.locator("[data-testid=caption-pos-status]").inner_text()

            I["default_view"] = {"x": px.input_value(), "y": py.input_value(), "pressed": pressed(), "status": status()}
            chk["I_default_shown_while_unset"] = (px.input_value() == "50" and py.input_value() == "94.4" and pressed() == [2]
                                                  and status().startswith("Default") and "pos" not in track_of(d0)["style"])
            r0 = d0["sequence"]["revision"]
            had_own = cues_of(d0)["q_1"].get("pos")
            page.locator("[data-testid=caption-preset-5]").click(); page.wait_for_timeout(300)
            d1 = wait_saved(lambda d: "pos" in track_of(d)["style"])
            page.wait_for_timeout(1200)
            d1 = saved()
            I["after_preset"] = {"style_pos": track_of(d1)["style"].get("pos"), "revision": d1["sequence"]["revision"]}
            type_into(py, "20")
            d2 = wait_saved(lambda d: track_of(d)["style"].get("pos") == {"x": 0.5, "y": 0.2})
            page.wait_for_timeout(1200)
            d2 = saved()
            want = (0.5, 0.2)
            each, all_on = at_each(want)
            I["after_xy"] = {"style_pos": track_of(d2)["style"].get("pos"), "revision": d2["sequence"]["revision"], "each": each}
            strip = lambda d: {k: {x: y for x, y in v.items() if x != "pos"} for k, v in cues_of(d).items()}
            chk["I_preset_then_y_moves_every_caption_one_revision_each"] = (
                all_on and track_of(d1)["style"]["pos"] == {"x": 0.5, "y": 0.5}
                and d1["sequence"]["revision"] == r0 + 1 and d2["sequence"]["revision"] == r0 + 2)
            chk["I_individually_moved_caption_adopts_the_global_position"] = (
                had_own is not None and all("pos" not in c for c in cues_of(d1).values()) and each["q_1"][0] == "track")
            chk["I_only_positions_changed"] = (strip(d2) == strip(d0) and clips_of(d2) == clips_of(d0)
                                               and [t["id"] for t in d2["timeline"]["tracks"]] == [t["id"] for t in d0["timeline"]["tracks"]]
                                               and {k: v for k, v in track_of(d2)["style"].items() if k != "pos"} == track_of(d0)["style"])
            page.evaluate("() => document.querySelector('[data-testid=caption-position]').scrollIntoView({ block: 'center' })"); page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "103-m6-caption-position-all-captions.png"))

            # drag one caption afterwards: only it moves
            select_cue("q_2")
            rq = saved()["sequence"]["revision"]
            drag_caption("q_2", 0.2 * frame()["width"], 0.4 * frame()["height"])
            d3 = wait_saved(lambda d: "pos" in cues_of(d)["q_2"])
            page.wait_for_timeout(1200)
            d3 = saved()
            q2_own = cues_of(d3)["q_2"].get("pos")
            q2_rel = rel("q_2"); q2_src = src("q_2")
            others = {}
            for cid in ("q_1", "q_3"):
                select_cue(cid); others[cid] = (src(cid), rel(cid))
            I["drag_q2"] = {"own": q2_own, "rel": q2_rel, "others": others, "revision": d3["sequence"]["revision"]}
            chk["I_drag_after_global_moves_only_that_caption"] = (
                q2_own is not None and q2_src == "cue" and close(q2_rel, (q2_own["x"], q2_own["y"]), 0.003)
                and close((q2_own["x"], q2_own["y"]), (0.7, 0.6), 0.01)
                and all(sv == "track" and close(r_, want, 0.003) for sv, r_ in others.values())
                and track_of(d3)["style"]["pos"] == {"x": 0.5, "y": 0.2} and d3["sequence"]["revision"] == rq + 1
                and sum(1 for c in cues_of(d3).values() if "pos" in c) == 1)

            # Undo / Redo: the drag, then the track position (Y), then forward again
            undo.click(); page.wait_for_timeout(300)
            u1 = wait_saved(lambda d: "pos" not in cues_of(d)["q_2"])
            select_cue("q_2"); u1_view = (src("q_2"), rel("q_2"))
            undo.click(); page.wait_for_timeout(300)
            u2 = wait_saved(lambda d: track_of(d)["style"].get("pos") == track_of(d1)["style"]["pos"])
            u2_view = (src("q_2"), rel("q_2")); y_field_u2 = py.input_value()
            redo.click(); page.wait_for_timeout(300)
            r1 = wait_saved(lambda d: track_of(d)["style"].get("pos") == {"x": 0.5, "y": 0.2})
            r1_view = (src("q_2"), rel("q_2"))
            redo.click(); page.wait_for_timeout(300)
            r2 = wait_saved(lambda d: cues_of(d)["q_2"].get("pos") == q2_own)
            r2_view = (src("q_2"), rel("q_2"))
            y_only = track_of(d1)["style"]["pos"]
            I["undo_redo"] = {"u1": u1_view, "u2": u2_view, "r1": r1_view, "r2": r2_view, "y_field_after_undo": y_field_u2, "saved": [track_of(u2)["style"].get("pos"), track_of(r1)["style"].get("pos"), cues_of(r2)["q_2"].get("pos")]}
            chk["I_undo_redo_drag_and_global"] = (
                "pos" not in cues_of(u1)["q_2"] and u1_view[0] == "track" and close(u1_view[1], want, 0.003)
                and track_of(u2)["style"]["pos"] == y_only and close(u2_view[1], (y_only["x"], y_only["y"]), 0.003)
                and y_field_u2 == "50"
                and track_of(r1)["style"]["pos"] == {"x": 0.5, "y": 0.2} and close(r1_view[1], want, 0.003) and r1_view[0] == "track"
                and cues_of(r2)["q_2"].get("pos") == q2_own and r2_view[0] == "cue" and close(r2_view[1], (q2_own["x"], q2_own["y"]), 0.003))
            page.wait_for_timeout(1500)

            # applying X / Y again brings the dragged caption back with the others
            ra = saved()["sequence"]["revision"]
            type_into(py, "80")
            d4 = wait_saved(lambda d: track_of(d)["style"].get("pos") == {"x": 0.5, "y": 0.8})
            page.wait_for_timeout(1200)
            d4 = saved()
            want = (0.5, 0.8)
            each4, all_on4 = at_each(want)
            I["reapply"] = {"each": each4, "revision": d4["sequence"]["revision"]}
            chk["I_reapplying_clears_later_drags"] = (all_on4 and all("pos" not in c for c in cues_of(d4).values())
                                                      and d4["sequence"]["revision"] == ra + 1)

            # reload
            open_seq()
            each5, all_on5 = at_each(want)
            I["reload"] = each5
            chk["I_kept_after_reload"] = (all_on5 and px.input_value() == "50" and py.input_value() == "80")

            # preview at two window sizes and libass at two output sizes
            trk = track_of(saved())
            cmp_ = {}
            for cid, at_us in (("q_1", 1 * S), ("q_3", 5 * S)):
                select_cue(cid)
                views = {}
                for vw, vh in ((1600, 1000), (2200, 1400)):
                    page.set_viewport_size({"width": vw, "height": vh}); page.wait_for_timeout(800)
                    views[f"{vw}x{vh}"] = ink_rel()
                page.set_viewport_size({"width": 1600, "height": 1000}); page.wait_for_timeout(800)
                cmp_[cid] = {"preview_ink_rel": views}
                for w, h in ((1920, 1080), (1280, 720)):
                    img, _ = LR.render(write_ass(trk, 1920, 1080), w, h, at_us / S, fontsdir)
                    t_, b_, l_, r_ = LR.ink_box(img)
                    lib = ((l_ + r_) / 2 / w, (t_ + b_) / 2 / h)
                    cmp_[cid][f"libass_{w}x{h}_rel"] = lib
                    cmp_[cid][f"max_diff_{w}x{h}"] = (round(max(abs(lib[0] - v[0]) for v in views.values()), 4),
                                                       round(max(abs(lib[1] - v[1]) for v in views.values()), 4))
            I["export"] = cmp_
            chk["I_preview_and_libass_match_at_several_sizes"] = all(
                cmp_[c][f"max_diff_{w}x{h}"][0] <= 0.006 and cmp_[c][f"max_diff_{w}x{h}"][1] <= 0.008
                for c in ("q_1", "q_3") for (w, h) in ((1920, 1080), (1280, 720)))

            # Reset to default: every caption back at the style place, one revision; Undo restores
            rb = saved()["sequence"]["revision"]
            page.locator("[data-testid=caption-pos-reset]").click(); page.wait_for_timeout(300)
            d6 = wait_saved(lambda d: "pos" not in track_of(d)["style"])
            page.wait_for_timeout(1200)
            d6 = saved()
            back = {}
            for cid in ("q_1", "q_2"):
                select_cue(cid); back[cid] = (src(cid), rel(cid))
            fields_default = px.input_value() == "50" and py.input_value() == "94.4" and pressed() == [2]
            undo.click(); page.wait_for_timeout(300)
            d7 = wait_saved(lambda d: track_of(d)["style"].get("pos") == {"x": 0.5, "y": 0.8})
            I["default"] = {"back": back, "revision": d6["sequence"]["revision"]}
            chk["I_reset_position_restores_the_style_place_then_undo"] = (
                all(sv == "style" and close(r_, default_q1, 0.006) for sv, r_ in back.values()) and fields_default
                and all("pos" not in c for c in cues_of(d6).values()) and d6["sequence"]["revision"] == rb + 1
                and src("q_2") == "track" and close(rel("q_2"), want, 0.003) and track_of(d7)["style"]["pos"] == {"x": 0.5, "y": 0.8})
            notes["I"] = I
            page.wait_for_timeout(2500)
            # ── J. Layout: Style and Caption position are separate; the section fits ──────────
            J = {}
            J["structure"] = page.evaluate("""() => {
                const st = document.querySelector('.cap-style'), cp = document.querySelector('[data-testid=caption-position]')
                const secs = [...document.querySelector('.cap-editor').children].filter((e) => e.classList.contains('cap-section'))
                const name = (e) => e.dataset.testid || e.getAttribute('aria-label') || [...e.classList].join('.')
                return { next_is_position: !!st && st.nextElementSibling === cp, order: secs.map(name),
                         pos_fields_in_style: st ? st.querySelectorAll('[data-testid^=caption-pos], [data-testid^=track-pos], [data-testid^=caption-default], select option[value=middle]').length
                           + [...st.querySelectorAll('label span')].filter((e) => /^(Position|Vertical margin)/.test(e.textContent.trim())).length : -1,
                         default_first: !!cp && !!cp.querySelector('[data-testid=caption-default-placement]')
                           && !!(cp.querySelector('[data-testid=caption-default-placement]').compareDocumentPosition(cp.querySelector('[data-testid=caption-presets]')) & Node.DOCUMENT_POSITION_FOLLOWING),
                         style_heading: st && st.querySelector('summary').textContent, position_heading: cp && cp.querySelector('summary').textContent }
            }""")
            layout_ok = True
            for vw, vh in ((1400, 900), (1600, 1000), (2200, 1400)):
                page.set_viewport_size({"width": vw, "height": vh}); page.wait_for_timeout(600)
                page.locator("[data-testid=caption-pos-reset]").scroll_into_view_if_needed(); page.wait_for_timeout(200)
                sec = page.locator("[data-testid=caption-position]").bounding_box()
                sty = page.locator(".cap-style").bounding_box()
                parts = {k: page.locator(f"[data-testid={k}]").bounding_box() for k in (
                    "caption-default-position", "caption-default-margin", "caption-presets", "caption-pos-x-slider", "caption-pos-x", "caption-pos-y-slider", "caption-pos-y", "caption-pos-reset", "caption-pos-status")}
                inside = all(b_["x"] >= sec["x"] - 0.5 and b_["x"] + b_["width"] <= sec["x"] + sec["width"] + 0.5 and b_["y"] >= sec["y"] - 0.5
                             and b_["y"] + b_["height"] <= sec["y"] + sec["height"] + 0.5 for b_ in parts.values())
                xs, ys = parts["caption-pos-x"], parts["caption-pos-y"]
                mid = lambda b_: b_["y"] + b_["height"] / 2
                xsl, ysl = parts["caption-pos-x-slider"], parts["caption-pos-y-slider"]
                level = abs(mid(xsl) - mid(xs)) < 3 and abs(mid(ysl) - mid(ys)) < 3 and xsl["x"] + xsl["width"] <= xs["x"]
                apart = xs["y"] + xs["height"] <= ys["y"] and parts["caption-presets"]["y"] + parts["caption-presets"]["height"] <= xsl["y"]
                below = sec["y"] >= sty["y"] + sty["height"] - 0.5 and sec["y"] - (sty["y"] + sty["height"]) < 40
                wide = xsl["width"] >= 60 and ysl["width"] >= 60 and xs["width"] >= 45 and parts["caption-presets"]["width"] >= 90
                J[f"{vw}x{vh}"] = {"style": sty, "section": sec, "parts": parts, "inside": inside, "apart": apart, "below": below, "wide": wide, "level": level}
                layout_ok = layout_ok and inside and apart and below and wide and level
                if (vw, vh) == (1400, 900):
                    page.screenshot(path=str(OUT / "102-m6-caption-position-small-window.png"))
            # Caption style and Caption position side by side as they are stacked in the panel (tall window)
            page.set_viewport_size({"width": 1600, "height": 2000}); page.wait_for_timeout(600)
            page.evaluate("() => document.querySelector('.cap-style').scrollIntoView({ block: 'start' })"); page.wait_for_timeout(300)
            both = [Image.open(io.BytesIO(page.locator(sel).screenshot())).convert("RGB") for sel in (".cap-style", "[data-testid=caption-position]")]
            sheet = Image.new("RGB", (max(im.width for im in both) + 20, sum(im.height for im in both) + 30), (11, 13, 18))
            y_ = 10
            for im in both:
                sheet.paste(im, (10, y_)); y_ += im.height + 10
            sheet.save(OUT / "101-m6-caption-style-and-position.png")
            page.set_viewport_size({"width": 1600, "height": 1000}); page.wait_for_timeout(600)
            notes["J"] = J
            order = J["structure"]["order"]
            chk["J_style_has_no_position_fields_position_section_directly_below"] = (
                J["structure"]["next_is_position"] and J["structure"]["pos_fields_in_style"] == 0 and J["structure"]["default_first"]
                and J["structure"]["style_heading"] == "Caption style" and J["structure"]["position_heading"] == "Caption position"
                and order[:3] == ["caption-track-head", "cap-section.cap-style", "caption-position"]
                and order[-1] == "Caption list" and len(order) > 4)
            chk["J_section_fits_at_three_window_sizes"] = layout_ok
            # ── K. Presets and fine adjustment ───────────────────────────────────────────────
            K = {}
            mv = round(60 / 1080, 4)
            expect = {7: (0.05, mv), 8: (0.5, mv), 9: (0.95, mv), 4: (0.05, 0.5), 5: (0.5, 0.5), 6: (0.95, 0.5),
                      1: (0.05, round(1 - 60 / 1080, 4)), 2: (0.5, round(1 - 60 / 1080, 4)), 3: (0.95, round(1 - 60 / 1080, 4))}
            select_cue("q_1")
            presets_ok, match_ok = True, True
            fontsdir = ROOT / "assets" / "fonts"
            for a, (ex, ey) in expect.items():
                r_ = saved()["sequence"]["revision"]
                page.locator(f"[data-testid=caption-preset-{a}]").click(); page.wait_for_timeout(300)
                want_pos = {"x": ex, "y": ey, **({"anchor": a} if a != 5 else {})}
                d = wait_saved(lambda d: track_of(d)["style"].get("pos") == want_pos)
                page.wait_for_timeout(900)
                d = saved()
                f, b_ = frame(), text_box("q_1")
                gaps = {"left": b_["x"] - f["x"], "top": b_["y"] - f["y"],
                        "right": f["x"] + f["width"] - (b_["x"] + b_["width"]), "bottom": f["y"] + f["height"] - (b_["y"] + b_["height"])}
                col, row = (a - 1) % 3, (0 if a >= 7 else 1 if a >= 4 else 2)
                cx, cy = rel("q_1")
                at_x = (abs(gaps["left"] - 0.05 * f["width"]) <= 2 if col == 0 else abs(gaps["right"] - 0.05 * f["width"]) <= 2 if col == 2
                        else abs(cx - 0.5) <= 0.003)
                at_y = (abs(gaps["top"] - mv * f["height"]) <= 3 if row == 0 else abs(gaps["bottom"] - mv * f["height"]) <= 3 if row == 2
                        else abs(cy - 0.5) <= 0.003)
                inside = all(v >= -0.75 for v in gaps.values())
                one = d["sequence"]["revision"] == r_ + 1 and all("pos" not in c for c in cues_of(d).values())
                shown_ok = pressed() == [a] and page.locator("[data-cue-overlay=q_1]").get_attribute("data-anchor") == str(a)
                K[str(a)] = {"saved": track_of(d)["style"].get("pos"), "gaps_px": {k: round(v, 2) for k, v in gaps.items()}, "rel": (cx, cy),
                             "at_x": at_x, "at_y": at_y, "inside": inside, "one_revision": one, "shown": shown_ok}
                presets_ok = presets_ok and at_x and at_y and inside and one and shown_ok
                if a == 7:
                    page.evaluate("() => document.querySelector('[data-testid=caption-position]').scrollIntoView({ block: 'center' })")
                    page.wait_for_timeout(200)
                    page.mouse.move(5, 5); page.wait_for_timeout(150)
                    page.screenshot(path=str(OUT / "104-m6-caption-preset-top-left.png"))
                if a in (7, 6, 3):
                    box, shape = ink_rgb(page.locator(".qp-frame").screenshot())
                    prev = ((box[2] + box[3]) / 2 / shape[1], (box[0] + box[1]) / 2 / shape[0])
                    trk = track_of(d)
                    for w, h in ((1920, 1080), (1280, 720)):
                        img, _ = LR.render(write_ass(trk, 1920, 1080), w, h, 1.0, fontsdir)
                        t_, bb, l_, r2 = LR.ink_box(img)
                        lib = ((l_ + r2) / 2 / w, (t_ + bb) / 2 / h)
                        dif = (round(abs(lib[0] - prev[0]), 4), round(abs(lib[1] - prev[1]), 4))
                        K[str(a)][f"preview_vs_libass_{w}x{h}"] = dif
                        match_ok = match_ok and dif[0] <= 0.006 and dif[1] <= 0.008
            chk["K_nine_presets_each_one_edit_shown_and_inside_the_frame"] = presets_ok
            chk["K_presets_preview_matches_libass"] = match_ok
            # a long two-line caption at the four corners stays inside the margins (libass, two output sizes)
            long_ok = True
            trk = copy.deepcopy(track_of(saved()))
            trk["cues"] = [{"id": "q_l", "start_us": 0, "end_us": 2 * S, "text": "A much longer caption line near the edge\nand a second line"}]
            for a in (7, 9, 1, 3):
                trk["style"]["pos"] = {"x": expect[a][0], "y": expect[a][1], "anchor": a}
                for w, h in ((1920, 1080), (1280, 720)):
                    img, _ = LR.render(write_ass(trk, 1920, 1080), w, h, 1.0, fontsdir)
                    t_, bb, l_, r2 = LR.ink_box(img)
                    col, row = (a - 1) % 3, (0 if a >= 7 else 2)
                    ok_x = (l_ >= 0.05 * w - 3 and l_ <= 0.05 * w + 12) if col == 0 else (r2 <= 0.95 * w + 3 and r2 >= 0.95 * w - 12)
                    ok_y = (t_ >= mv * h - 3) if row == 0 else (bb <= (1 - mv) * h + 3)
                    K[f"long_{a}_{w}x{h}"] = {"ink": [t_, bb, l_, r2], "ok": ok_x and ok_y and l_ >= 0 and r2 < w and t_ >= 0 and bb < h}
                    long_ok = long_ok and K[f"long_{a}_{w}x{h}"]["ok"]
            chk["K_long_caption_stays_inside_at_the_corners"] = long_ok
            # fine adjustment: four arrow-key steps on the X slider = one Undo step; the Y field = one edit
            page.locator("[data-testid=caption-preset-5]").click(); page.wait_for_timeout(300)
            wait_saved(lambda d: track_of(d)["style"].get("pos") == {"x": 0.5, "y": 0.5}); page.wait_for_timeout(900)
            sl = page.locator("[data-testid=caption-pos-x-slider]")
            sl.focus()
            for _ in range(4):
                page.keyboard.press("ArrowRight"); page.wait_for_timeout(120)
            d = wait_saved(lambda d: track_of(d)["style"].get("pos") == {"x": 0.52, "y": 0.5}); page.wait_for_timeout(900)
            slid = (track_of(saved())["style"].get("pos"), rel("q_1"), px.input_value(), pressed(), status())
            undo.click(); page.wait_for_timeout(300)
            du = wait_saved(lambda d: track_of(d)["style"].get("pos") == {"x": 0.5, "y": 0.5})
            undone = (track_of(du)["style"].get("pos"), rel("q_1"))
            redo.click(); page.wait_for_timeout(300)
            wait_saved(lambda d: track_of(d)["style"].get("pos") == {"x": 0.52, "y": 0.5}); page.wait_for_timeout(900)
            rf = saved()["sequence"]["revision"]
            type_into(py, "30")
            dy = wait_saved(lambda d: track_of(d)["style"].get("pos") == {"x": 0.52, "y": 0.3}); page.wait_for_timeout(900)
            dy = saved()
            K["fine"] = {"slid": slid, "undone": undone, "after_y": (track_of(dy)["style"].get("pos"), rel("q_1"), dy["sequence"]["revision"] - rf)}
            chk["K_fine_adjustment_slider_one_undo_step_and_number_field"] = (
                slid[0] == {"x": 0.52, "y": 0.5} and close(slid[1], (0.52, 0.5), 0.003) and slid[2] == "52" and slid[3] == [5] and "adjusted" in slid[4]
                and undone[0] == {"x": 0.5, "y": 0.5} and close(undone[1], (0.5, 0.5), 0.003)
                and track_of(dy)["style"]["pos"] == {"x": 0.52, "y": 0.3} and close(rel("q_1"), (0.52, 0.3), 0.003) and dy["sequence"]["revision"] == rf + 1)
            page.locator("[data-testid=caption-pos-reset]").click(); page.wait_for_timeout(300)
            dr = wait_saved(lambda d: "pos" not in track_of(d)["style"]); page.wait_for_timeout(900)
            chk["K_reset_position_returns_to_the_default"] = ("pos" not in track_of(dr)["style"] and pressed() == [2]
                                                              and px.input_value() == "50" and py.input_value() == "94.4"
                                                              and src("q_1") == "style" and close(rel("q_1"), default_q1, 0.006))
            notes["K"] = K

            # ── L. Caption numbers readable in every state ───────────────────────────────────
            def rgb(c):
                v = [float(t) for t in c[c.index("(") + 1:c.index(")")].split(",")]
                return v[:3], (v[3] if len(v) > 3 else 1.0)

            def lum(c):
                ch = [x / 255 for x in c]
                ch = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in ch]
                return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]

            def contrast(fg, bg):
                (f_, fa), (b2, ba) = rgb(fg), rgb(bg)
                la, lb = lum(f_), lum(b2)
                return round((max(la, lb) + 0.05) / (min(la, lb) + 0.05), 2), fa, ba

            def num_colors(cid):
                return page.evaluate("""(id) => { const e = document.querySelector(`[data-cue-row=${id}] .cue-num`); const s = getComputedStyle(e)
                    return [s.color, s.backgroundColor, e.textContent, e.getAttribute('aria-pressed')] }""", cid)

            select_cue("q_1")
            page.mouse.move(5, 5)
            L = {}
            L["selected"] = num_colors("q_1")
            L["normal"] = num_colors("q_2")
            n2 = page.locator("[data-cue-row=q_2] .cue-num")
            n2.hover(); page.wait_for_timeout(200)
            L["hover"] = num_colors("q_2")
            page.mouse.move(5, 5); page.wait_for_timeout(100)
            page.keyboard.press("Tab"); page.keyboard.press("Shift+Tab")
            n2.focus(); page.wait_for_timeout(100)
            L["focus"] = num_colors("q_2") + [page.evaluate("() => getComputedStyle(document.activeElement).outlineStyle")]
            bx = n2.bounding_box()
            page.mouse.move(bx["x"] + bx["width"] / 2, bx["y"] + bx["height"] / 2); page.mouse.down(); page.wait_for_timeout(150)
            L["pressed"] = num_colors("q_2")
            page.mouse.up(); page.wait_for_timeout(400)
            L["selected_hover"] = num_colors("q_2")
            ratios = {k: contrast(v[0], v[1]) for k, v in L.items()}
            L["ratios"] = ratios
            L["numbers"] = [page.locator(f"[data-cue-row={c}] .cue-num").inner_text() for c in ("q_1", "q_2", "q_3")]
            notes["L"] = L
            chk["L_caption_numbers_readable_in_every_state"] = (all(r[0] >= 4.5 and r[1] == 1.0 and r[2] == 1.0 for r in ratios.values())
                                                                and L["selected"][3] == "true" and L["normal"][3] == "false")
            chk["L_numbering_and_selection_unchanged"] = (L["numbers"] == ["1", "2", "3"] and L["selected_hover"][3] == "true"
                                                         and page.locator("[data-cue-row=q_1] .cue-num").get_attribute("aria-pressed") == "false")
            page.locator(".cue-list").screenshot(path=str(OUT / "105-m6-caption-numbers-readable.png"))

            # ── M. Default placement in Caption position ─────────────────────────────────────
            M = {}
            dsel, dmar = page.locator("[data-testid=caption-default-position]"), page.locator("[data-testid=caption-default-margin]")
            dbox, dnote = page.locator("[data-testid=caption-default-placement]"), page.locator("[data-testid=caption-default-note]")

            def dstate():
                return {"active": dbox.get_attribute("data-active"), "sel_off": dsel.is_disabled(), "mar_off": dmar.is_disabled(),
                        "note": dnote.inner_text()}

            def top_frac(cid):
                f, b = frame(), text_box(cid)
                return (b["y"] - f["y"]) / f["height"]

            def rev():
                return saved()["sequence"]["revision"]

            select_cue("q_1")
            page.locator("[data-testid=caption-default-placement]").scroll_into_view_if_needed()
            M["start"] = dstate()
            r0 = rev()
            dsel.select_option("top")
            d = wait_saved(lambda d: track_of(d)["style"].get("position") == "top")
            page.wait_for_timeout(700)
            M["top"] = {"style": {k: track_of(d)["style"].get(k) for k in ("position", "margin_v", "pos")}, "revs": d["sequence"]["revision"] - r0,
                        "top_frac": top_frac("q_1"), "want": 60 / 1080, "pressed": pressed(), "src": src("q_1")}
            r0 = rev()
            dmar.fill("100"); dmar.press("Enter")
            d = wait_saved(lambda d: track_of(d)["style"].get("margin_v") == 100)
            page.wait_for_timeout(700)
            M["margin"] = {"revs": d["sequence"]["revision"] - r0, "top_frac": top_frac("q_1"), "want": 100 / 1080}
            dsel.select_option("middle"); wait_saved(lambda d: track_of(d)["style"].get("position") == "middle"); page.wait_for_timeout(300)
            M["middle"] = {"mar_off": dmar.is_disabled(), "pressed": pressed()}
            dsel.select_option("top"); wait_saved(lambda d: track_of(d)["style"].get("position") == "top"); page.wait_for_timeout(300)
            page.evaluate("() => document.querySelector('[data-testid=caption-position]').scrollIntoView({ block: 'start' })"); page.wait_for_timeout(200)
            page.locator("[data-testid=caption-position]").screenshot(path=str(OUT / "106-m6-caption-default-placement-in-use.png"))
            page.locator("[data-testid=caption-preset-3]").click()
            d = wait_saved(lambda d: (track_of(d)["style"].get("pos") or {}).get("anchor") == 3)
            page.wait_for_timeout(500)
            M["preset"] = dstate()
            page.mouse.move(5, 5)
            page.locator("[data-testid=caption-position]").screenshot(path=str(OUT / "107-m6-caption-default-placement-not-in-use.png"))
            undo.click(); wait_saved(lambda d: "pos" not in track_of(d)["style"]); page.wait_for_timeout(400)
            M["undo"] = dstate()
            redo.click(); wait_saved(lambda d: "pos" in track_of(d)["style"]); page.wait_for_timeout(400)
            M["redo"] = dstate()
            r0 = rev()
            page.locator("[data-testid=caption-pos-reset]").click()
            d = wait_saved(lambda d: "pos" not in track_of(d)["style"])
            page.wait_for_timeout(700)
            M["reset"] = {**dstate(), "revs": d["sequence"]["revision"] - r0, "style": {k: track_of(d)["style"].get(k) for k in ("position", "margin_v")},
                          "top_frac": top_frac("q_1"), "src": src("q_1"), "pressed": pressed()}
            notes["M"] = M
            tol = 0.006
            chk["M_default_placement_only_in_caption_position_and_in_use"] = (
                M["start"]["active"] == "true" and not M["start"]["sel_off"] and not M["start"]["mar_off"] and "Not in use" not in M["start"]["note"])
            chk["M_default_placement_places_captions"] = (
                M["top"]["style"] == {"position": "top", "margin_v": 60, "pos": None} and M["top"]["revs"] == 1 and M["top"]["src"] == "style"
                and abs(M["top"]["top_frac"] - M["top"]["want"]) < tol and M["top"]["pressed"] == [8]
                and M["margin"]["revs"] == 1 and abs(M["margin"]["top_frac"] - M["margin"]["want"]) < tol
                and M["middle"]["mar_off"] and M["middle"]["pressed"] == [5])
            not_used = lambda st_: st_["active"] == "false" and st_["sel_off"] and st_["mar_off"] and "Not in use" in st_["note"]
            used = lambda st_: st_["active"] == "true" and not st_["sel_off"] and not st_["mar_off"] and "Not in use" not in st_["note"]
            chk["M_position_set_shows_default_placement_not_in_use"] = not_used(M["preset"]) and used(M["undo"]) and not_used(M["redo"])
            chk["M_reset_position_restores_default_placement"] = (
                used(M["reset"]) and M["reset"]["revs"] == 1 and M["reset"]["style"] == {"position": "top", "margin_v": 100}
                and M["reset"]["src"] == "style" and abs(M["reset"]["top_frac"] - 100 / 1080) < tol and M["reset"]["pressed"] == [8])
            chk["no_console_errors"] = not results["console_errors"]
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            server.kill()
    (OUT / "e2e-m6-caption-position-results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{sum(1 for v in chk.values() if v)}/{len(chk)}  console errors: {len(results['console_errors'])}")
    return 0 if chk and all(chk.values()) and not results["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
