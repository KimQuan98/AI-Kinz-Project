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
  I. Caption position section (owner amendment A3), directly below Style: empty fields at first; typing
     Horizontal and then Vertical moves every caption (one revision each, autosaved), and q_1's own dragged
     place is replaced so it moves too; text, times, clips unchanged. Dragging q_2 afterwards moves only q_2.
     Undo / Redo for the drag and for the position. A new value brings q_2 back with the others. Reload keeps
     it. Preview at two window sizes and libass at 1920×1080 and 1280×720 agree. "Reset to default" puts
     every caption back at the style place in one revision, and Undo brings the position back.
  J. Layout: Style has no position fields; Caption position is a separate section directly below it; at
     windows 1400×900, 1600×1000 and 2200×1400 its fields and button fit inside it without overlapping.

Writes screenshots 98–102 and e2e-m6-caption-position-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_caption_position.py
"""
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
            chk["I_fields_empty_while_unset"] = (px.input_value() == "" and py.input_value() == "" and "pos" not in track_of(d0)["style"]
                                                 and px.get_attribute("placeholder") == "50")
            I["placeholder_y"] = py.get_attribute("placeholder")
            r0 = d0["sequence"]["revision"]
            had_own = cues_of(d0)["q_1"].get("pos")
            type_into(px, "50")
            d1 = wait_saved(lambda d: "pos" in track_of(d)["style"])
            page.wait_for_timeout(1200)
            d1 = saved()
            I["after_x"] = {"style_pos": track_of(d1)["style"].get("pos"), "revision": d1["sequence"]["revision"]}
            type_into(py, "20")
            d2 = wait_saved(lambda d: track_of(d)["style"].get("pos") == {"x": 0.5, "y": 0.2})
            page.wait_for_timeout(1200)
            d2 = saved()
            want = (0.5, 0.2)
            each, all_on = at_each(want)
            I["after_xy"] = {"style_pos": track_of(d2)["style"].get("pos"), "revision": d2["sequence"]["revision"], "each": each}
            strip = lambda d: {k: {x: y for x, y in v.items() if x != "pos"} for k, v in cues_of(d).items()}
            chk["I_global_xy_moves_every_caption_one_revision_each"] = (
                all_on and track_of(d1)["style"]["pos"] == {"x": 0.5, "y": round(993 / 1080, 4)} and I["placeholder_y"] == "91.9"
                and d1["sequence"]["revision"] == r0 + 1 and d2["sequence"]["revision"] == r0 + 2)
            chk["I_individually_moved_caption_adopts_the_global_position"] = (
                had_own is not None and all("pos" not in c for c in cues_of(d1).values()) and each["q_1"][0] == "track")
            chk["I_only_positions_changed"] = (strip(d2) == strip(d0) and clips_of(d2) == clips_of(d0)
                                               and [t["id"] for t in d2["timeline"]["tracks"]] == [t["id"] for t in d0["timeline"]["tracks"]]
                                               and {k: v for k, v in track_of(d2)["style"].items() if k != "pos"} == track_of(d0)["style"])
            page.evaluate("() => document.querySelector('[data-testid=caption-position]').scrollIntoView({ block: 'center' })"); page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "101-m6-caption-position-section.png"))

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
                and y_field_u2 == str(round(y_only["y"] * 1000) / 10)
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
            fields_empty = px.input_value() == "" and py.input_value() == ""
            undo.click(); page.wait_for_timeout(300)
            d7 = wait_saved(lambda d: track_of(d)["style"].get("pos") == {"x": 0.5, "y": 0.8})
            I["default"] = {"back": back, "revision": d6["sequence"]["revision"]}
            chk["I_default_position_restores_the_style_place_then_undo"] = (
                all(sv == "style" and close(r_, default_q1, 0.006) for sv, r_ in back.values()) and fields_empty
                and all("pos" not in c for c in cues_of(d6).values()) and d6["sequence"]["revision"] == rb + 1
                and src("q_2") == "track" and close(rel("q_2"), want, 0.003) and track_of(d7)["style"]["pos"] == {"x": 0.5, "y": 0.8})
            notes["I"] = I
            page.wait_for_timeout(2500)
            # ── J. Layout: Style and Caption position are separate; the section fits ──────────
            J = {}
            J["structure"] = page.evaluate("""() => {
                const st = document.querySelector('.cap-style'), cp = document.querySelector('[data-testid=caption-position]')
                return { next_is_position: !!st && st.nextElementSibling === cp,
                         pos_fields_in_style: st ? st.querySelectorAll('[data-testid^=caption-pos], [data-testid^=track-pos]').length : -1,
                         style_heading: st && st.querySelector('summary').textContent, position_heading: cp && cp.querySelector('summary').textContent }
            }""")
            layout_ok = True
            for vw, vh in ((1400, 900), (1600, 1000), (2200, 1400)):
                page.set_viewport_size({"width": vw, "height": vh}); page.wait_for_timeout(600)
                page.locator("[data-testid=caption-pos-reset]").scroll_into_view_if_needed(); page.wait_for_timeout(200)
                sec = page.locator("[data-testid=caption-position]").bounding_box()
                sty = page.locator(".cap-style").bounding_box()
                parts = {k: page.locator(f"[data-testid={k}]").bounding_box() for k in ("caption-pos-x", "caption-pos-y", "caption-pos-reset", "caption-pos-status")}
                inside = all(b_["x"] >= sec["x"] - 0.5 and b_["x"] + b_["width"] <= sec["x"] + sec["width"] + 0.5 and b_["y"] >= sec["y"] - 0.5
                             and b_["y"] + b_["height"] <= sec["y"] + sec["height"] + 0.5 for b_ in parts.values())
                xs, ys = parts["caption-pos-x"], parts["caption-pos-y"]
                level = abs(xs["y"] - ys["y"]) < 1
                apart = xs["x"] + xs["width"] <= ys["x"] or xs["y"] + xs["height"] <= ys["y"]
                below = sec["y"] >= sty["y"] + sty["height"] - 0.5 and sec["y"] - (sty["y"] + sty["height"]) < 40
                wide = xs["width"] >= 60 and ys["width"] >= 60
                J[f"{vw}x{vh}"] = {"style": sty, "section": sec, "parts": parts, "inside": inside, "apart": apart, "below": below, "wide": wide, "level": level}
                layout_ok = layout_ok and inside and apart and below and wide and level
                if (vw, vh) == (1400, 900):
                    page.screenshot(path=str(OUT / "102-m6-caption-position-small-window.png"))
            page.set_viewport_size({"width": 1600, "height": 1000}); page.wait_for_timeout(600)
            notes["J"] = J
            chk["J_style_has_no_position_fields_position_section_directly_below"] = (
                J["structure"]["next_is_position"] and J["structure"]["pos_fields_in_style"] == 0
                and J["structure"]["position_heading"] == "Caption position")
            chk["J_section_fits_at_three_window_sizes"] = layout_ok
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
