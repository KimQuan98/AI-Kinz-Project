"""
M8 S4: caption parity between the browser preview and the rendered file (PHASE3_M8_PLAN §10.1 R10, R11, R12;
checklist H12, H13, H14). Real Edge, the real server and real export jobs (video.render through the API). Not
part of pytest.

  R10  Caption parity: a bold caption at a stored position (x 0.3, y 0.7) in a 1920 × 1080 sequence. The
       preview's text box (its ink) at three window sizes (1400 × 900, 1600 × 1000, 2200 × 1400) against the
       burned-in caption of the exported MP4 (decoded frame): the same frame-relative place, with M6's
       tolerances (|dx| ≤ 0.006, |dy| ≤ 0.008 of the frame, phase3_m6_caption_position H). The M6 suite itself
       is re-run separately.
  R11  Fonts: the browser fetches each caption font from /studio-assets/fonts/ and hashes it in the page
       (crypto.subtle SHA-256): every file has the manifest's SHA-256 and the bytes of assets/fonts (the folder
       libass reads, test_caption_fonts.py); the caption families in document.fonts equal the manifest's. A cue
       of Chinese text in an Inter caption is drawn with the fallback in the overlay (a visible glyph, not tofu:
       its inner half holds strokes) and agrees with the burned-in glyphs (ink compared with ink).
  R12  Narrow captions: a 1080 × 1920 sequence (the vertical preset), the default caption style, a long cue
       wrapped by the existing M6 rule (captions.wrap_text at the track's max_chars_per_line). Neither the
       overlay (white-space: pre) nor libass (WrapStyle 2) adds line breaks of its own: both draw the cue's own
       lines. Pass: the text stays inside the safe margins (5 % of the width each side, margin_v at the
       bottom) in the overlay and in the burn-in, and both have the same number of lines. No wrapping feature
       is added; a mismatch is reported as a defect against the existing behaviour.

Writes docs/screenshots/phase3/e2e-m8-parity-results.json and m8-s4-parity-*.png.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m8_parity.py [--headed]
"""
import hashlib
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
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5086
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
TOL_X, TOL_Y = 0.006, 0.008                       # phase3_m6_caption_position H (preview vs libass)
LONG = "This long caption checks the vertical frame: two lines, inside the safe margins"


def wait_up(url, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url + "/login", timeout=2)
            return
        except Exception:  # noqa: BLE001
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


def make_video(path: Path, seconds: int):
    from processors import FFMPEG
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x202020:s=1280x720:r=30:d={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:d={seconds}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(path)], check=True)
    return path


def frame_at(path: Path, t_s: float, w: int, h: int):
    """One decoded RGB frame of a file at t_s (exact seek)."""
    import numpy as np
    from processors import FFMPEG
    r = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-ss", f"{t_s:.3f}", "-frames:v", "1", "-f", "rawvideo",
                        "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.uint8)[:w * h * 3].reshape(h, w, 3)


def white_ink(a):
    """Caption fill: bright in all three channels (the black outline, the dark clip and the selection outline,
    which is the primary colour, are not counted)."""
    return a.min(axis=2) > 160


def png_rgb(png: bytes):
    import numpy as np
    from PIL import Image
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))


def main() -> int:
    import numpy as np
    from PIL import Image
    from playwright.sync_api import sync_playwright
    import renderlib as rl
    from studio_api.video import captions, fonts
    headed = "--headed" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m8parity_"))
    clip = make_video(tmp / "dark.mp4", 10)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen"),
           "AIKINZ_AUTO_PREPARE": "0"}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"browser": None, "console_errors": [], "checks": {}, "notes": {}}
    chk, notes = results["checks"], results["notes"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=not headed)
            results["browser"] = f"Microsoft Edge {browser.version} ({'headed' if headed else 'headless'})"
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, device_scale_factor=1)
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            page.on("pageerror", lambda e: results["console_errors"].append(f"pageerror: {e}"))
            hdr = register(page, "parity")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Parity", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(clip)])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 1", timeout=60000)
            mid = page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"][0]["id"]

            def new_sequence(name, settings, style, cues, seconds):
                s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr,
                                      data={"name": name, "settings": settings}).json()
                tl = s["timeline"]
                for t in tl["tracks"]:
                    if t["id"] == "t_v1":
                        t["items"] = [{"id": "c_k", "media_id": mid, "link": None, "start_us": 0, "in_us": 0,
                                       "out_us": seconds * S, "speed": 1, "fit": "cover"}]
                    if t["kind"] == "caption":
                        t["style"] = {**t["style"], **style}
                        t["cues"] = cues
                r = page.request.put(f"{BASE}/api/v2/sequences/{s['sequence']['id']}/timeline", headers=hdr,
                                     data={"base_revision": 1, "timeline": tl, "reason": "manual"})
                assert r.ok, r.text()[:400]
                return s["sequence"]["id"], r.json()

            def export(sid, name, settings):
                """A real export job (video.render) of the saved revision; the file downloaded to tmp."""
                rev = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["sequence"]["revision"]
                r = page.request.post(f"{BASE}/api/v2/sequences/{sid}/render", headers=hdr,
                                      data={"revision": rev, "settings": settings})
                assert r.status == 202, r.text()[:400]
                jid = r.json()["job_id"]
                for _ in range(600):
                    j = page.request.get(f"{BASE}/api/v2/jobs/{jid}").json()["job"]
                    if j["status"] in ("completed", "failed", "cancelled", "interrupted"):
                        break
                    time.sleep(0.5)
                assert j["status"] == "completed", j
                e = next(e for e in page.request.get(f"{BASE}/api/v2/sequences/{sid}/renders").json()["renders"]
                         if e["job"]["id"] == jid)
                p = tmp / f"{name}.mp4"
                p.write_bytes(page.request.get(BASE + e["output"]["url"]).body())
                return p, {"job": jid, "revision": rev, "settings": settings, "size_bytes": p.stat().st_size}

            def open_seq(sid, first_cue):
                page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
                page.wait_for_selector(".tl-cue", timeout=30000)
                page.get_by_role("tab", name="Captions").click()
                page.wait_for_selector(f"[data-cue-row={first_cue}]")
                page.wait_for_timeout(400)

            def show_cue(cid):
                num = page.locator(f"[data-cue-row={cid}] .cue-num")
                num.click()
                try:
                    page.wait_for_selector(f"[data-cue-overlay={cid}] .qp-caption-text", timeout=2000)
                except Exception:  # noqa: BLE001 — a partly visible row takes a second click (M6, recorded)
                    num.click()
                page.wait_for_selector(f"[data-testid=caption-overlay][data-fonts=ready] [data-cue-overlay={cid}]"
                                       " .qp-caption-text", timeout=20000)
                page.wait_for_function("() => document.fonts.status === 'loaded'")
                page.keyboard.press("Escape")                      # deselect: no selection outline in the shot
                page.wait_for_timeout(500)

            def preview_ink():
                a = png_rgb(page.locator(".qp-frame").screenshot())
                return a, white_ink(a)

            # ═══ R10 + R11: 1920 × 1080, a bold positioned caption and a Chinese fallback caption ═══
            style10 = {"bold": True, "size": 64, "outline_px": 3}
            cues10 = [{"id": "q_1", "start_us": 0, "end_us": 2 * S, "text": "Parity check", "pos": {"x": 0.3, "y": 0.7}},
                      {"id": "q_2", "start_us": 2 * S, "end_us": 4 * S, "text": "中文字幕"}]
            sid10, _ = new_sequence("Parity 16:9", {"width": 1920, "height": 1080}, style10, cues10, 4)
            open_seq(sid10, "q_1")

            # R11 fonts: fetched and hashed in the page; families in document.fonts
            fonts_check = page.evaluate("""async () => {
                const m = await (await fetch('/api/v2/video/fonts')).json()
                const files = []
                for (const f of m.files) {
                    const buf = await (await fetch('/studio-assets/fonts/' + encodeURIComponent(f.file))).arrayBuffer()
                    const h = [...new Uint8Array(await crypto.subtle.digest('SHA-256', buf))]
                        .map((b) => b.toString(16).padStart(2, '0')).join('')
                    files.push({ file: f.file, manifest: f.sha256, fetched: h, bytes: buf.byteLength })
                }
                const fams = [...new Set([...document.fonts].map((f) => f.family.replace(/^"|"$/g, ''))
                    .filter((n) => n.startsWith('AIKinz Caption ')).map((n) => n.slice('AIKinz Caption '.length)))].sort()
                const faces = [...document.fonts].filter((f) => f.family.includes('AIKinz Caption')).length
                return { files, families: fams, faces, manifest_families: m.families.map((f) => f.family).sort() }
            }""")
            disk = {f["file"]: hashlib.sha256((fonts.FONT_DIR / f["file"]).read_bytes()).hexdigest()
                    for f in fonts_check["files"]}
            notes["R11_fonts"] = {"files": len(fonts_check["files"]), "families": fonts_check["families"],
                                  "faces_in_document_fonts": fonts_check["faces"],
                                  "mismatched": [f["file"] for f in fonts_check["files"]
                                                 if not (f["manifest"] == f["fetched"] == disk[f["file"]])]}
            chk["R11_fetched_fonts_have_the_manifest_hash_and_the_libass_bytes"] = (
                len(fonts_check["files"]) == 24 and not notes["R11_fonts"]["mismatched"])
            chk["R11_document_fonts_families_equal_the_manifest"] = (
                fonts_check["families"] == fonts_check["manifest_families"] and fonts_check["faces"] == 24)

            # R10: the preview at three window sizes against the exported file
            exp10, info10 = export(sid10, "parity16x9", {"format": "mp4_h264", "captions": "burn"})
            notes["R10_export"] = info10
            burn1 = frame_at(exp10, 1.0, 1920, 1080)
            b = rl.ink_box(white_ink(burn1))
            burn_rel = ((b[0] + b[2]) / 2 / 1920, (b[1] + b[3]) / 2 / 1080, (b[2] - b[0]) / 1920, (b[3] - b[1]) / 1080)
            sizes = {}
            for vw, vh in ((1400, 900), (1600, 1000), (2200, 1400)):
                page.set_viewport_size({"width": vw, "height": vh})
                page.wait_for_timeout(800)
                show_cue("q_1")
                a, m = preview_ink()
                pb = rl.ink_box(m)
                h, w = m.shape
                rel = ((pb[0] + pb[2]) / 2 / w, (pb[1] + pb[3]) / 2 / h, (pb[2] - pb[0]) / w, (pb[3] - pb[1]) / h)
                sizes[f"{vw}x{vh}"] = {"frame_px": [w, h], "ink_rel": [round(x, 4) for x in rel],
                                       "dx": round(abs(rel[0] - burn_rel[0]), 4), "dy": round(abs(rel[1] - burn_rel[1]), 4),
                                       "d_width": round(rel[2] - burn_rel[2], 4), "d_height": round(rel[3] - burn_rel[3], 4)}
                if vw == 1600:
                    shot16 = a
            notes["R10"] = {"burn_in_ink_rel": [round(x, 4) for x in burn_rel], "preview": sizes,
                            "tolerance": {"x": TOL_X, "y": TOL_Y}}
            widths = [v["frame_px"][0] for v in sizes.values()]
            chk["R10_preview_matches_the_burn_in_at_three_sizes"] = (max(widths) - min(widths) > 150 and all(
                v["dx"] <= TOL_X and v["dy"] <= TOL_Y for v in sizes.values()))
            page.set_viewport_size({"width": 1600, "height": 1000})
            page.wait_for_timeout(800)
            pv = Image.fromarray(shot16).resize((960, 540))
            canvas = Image.new("RGB", (1940, 560), (40, 40, 48))
            canvas.paste(pv, (10, 10)); canvas.paste(Image.fromarray(burn1).resize((960, 540)), (970, 10))
            canvas.save(OUT / "m8-s4-parity-r10-preview-vs-export.png")

            # R11 fallback: the overlay draws the Chinese run with a real glyph, agreeing with the burn-in
            show_cue("q_2")
            runs = page.evaluate("""() => [...document.querySelectorAll('[data-cue-overlay=q_2] .qp-caption-text span')]
                .map((s) => ({ text: s.textContent, family: getComputedStyle(s).fontFamily }))""")
            loaded = page.evaluate("() => document.fonts.check('700 32px \"AIKinz Caption Noto Sans SC\"', '中')")  # the style is bold
            a, m = preview_ink()
            burn3 = frame_at(exp10, 3.0, 1920, 1080)
            mb = white_ink(burn3)

            def crop(mask):
                x0, y0, x1, y1 = rl.ink_box(mask)
                return mask[y0:y1, x0:x1]
            go, gb = crop(m), crop(mb)
            gb_s = np.array(Image.fromarray(gb).resize((go.shape[1], go.shape[0]))) if gb.shape != go.shape else gb
            iou = float((go & gb_s).sum() / max(1, (go | gb_s).sum()))
            hh, ww = go.shape
            inner = float(go[hh // 4:3 * hh // 4, ww // 8:7 * ww // 8].mean())
            notes["R11_fallback"] = {"runs": runs, "noto_sans_sc_loaded": loaded, "overlay_box": [ww, hh],
                                     "burn_box": list(gb.shape[::-1]), "iou_overlay_vs_burn_in": round(iou, 3),
                                     "overlay_inner_ink_fraction": round(inner, 3)}
            chk["R11_overlay_fallback_is_a_visible_glyph_not_tofu"] = (
                loaded and any("Noto Sans SC" in r["family"] and "中" in r["text"] for r in runs) and inner > 0.1)
            chk["R11_overlay_fallback_agrees_with_the_burn_in"] = iou >= 0.6
            canvas = Image.new("RGB", (1940, 560), (40, 40, 48))
            canvas.paste(Image.fromarray(a).resize((960, 540)), (10, 10))
            canvas.paste(Image.fromarray(burn3).resize((960, 540)), (970, 10))
            canvas.save(OUT / "m8-s4-parity-r11-fallback.png")

            # ═══ R12: vertical 1080 × 1920, the default style, a long cue wrapped by the M6 rule ═══
            lines = captions.wrap_text(LONG, 42, 2)
            assert lines and len(lines) == 2, lines
            text12 = "\n".join(lines)
            sid12, saved12 = new_sequence("Parity 9:16", {"width": 1080, "height": 1920}, {},
                                          [{"id": "q_9", "start_us": 0, "end_us": 2 * S, "text": text12}], 2)
            st12 = next(t for t in saved12["timeline"]["tracks"] if t["kind"] == "caption")["style"]
            open_seq(sid12, "q_9")
            show_cue("q_9")
            a, m = preview_ink()
            ph, pw_ = m.shape
            pbox = rl.ink_box(m)
            p_lines = rl.line_bands(m, min_gap=max(2, ph // 400))
            exp12, info12 = export(sid12, "parity9x16", {"format": "mp4_h264", "captions": "burn"})
            burn12 = frame_at(exp12, 1.0, 1080, 1920)
            mb = white_ink(burn12)
            bbox = rl.ink_box(mb)
            b_lines = rl.line_bands(mb, min_gap=4)
            side, mv = 0.05, st12["margin_v"] / 1920

            def inside(box, w, h):
                return box[0] >= side * w and box[2] <= (1 - side) * w and box[3] <= (1 - mv) * h and box[1] >= mv * h
            notes["R12"] = {"style": st12, "text_lines": lines, "chars_per_line": [len(x) for x in lines],
                            "preview": {"frame_px": [pw_, ph], "ink_box": pbox,
                                        "ink_rel": [round(pbox[0] / pw_, 4), round(pbox[1] / ph, 4),
                                                    round(pbox[2] / pw_, 4), round(pbox[3] / ph, 4)],
                                        "lines": len(p_lines), "inside": inside(pbox, pw_, ph)},
                            "burn_in": {"frame_px": [1080, 1920], "ink_box": bbox,
                                        "ink_rel": [round(bbox[0] / 1080, 4), round(bbox[1] / 1920, 4),
                                                    round(bbox[2] / 1080, 4), round(bbox[3] / 1920, 4)],
                                        "lines": len(b_lines), "inside": inside(bbox, 1080, 1920)},
                            "safe_area_rel": {"x": [side, 1 - side], "y_bottom_max": round(1 - mv, 4)},
                            "export": info12}
            # recorded only (not an R12 condition): the vertical preview against the burn-in at three window sizes
            b_rel = ((bbox[0] + bbox[2]) / 2 / 1080, (bbox[1] + bbox[3]) / 2 / 1920)
            vsizes = {}
            for vw, vh in ((1400, 900), (1600, 1000), (2200, 1400)):
                page.set_viewport_size({"width": vw, "height": vh})
                page.wait_for_timeout(800)
                show_cue("q_9")
                _, mm = preview_ink()
                hb, wb = mm.shape
                q = rl.ink_box(mm)
                r_ = ((q[0] + q[2]) / 2 / wb, (q[1] + q[3]) / 2 / hb)
                vsizes[f"{vw}x{vh}"] = {"frame_px": [wb, hb], "ink_box": q, "dx": round(abs(r_[0] - b_rel[0]), 4),
                                        "dy": round(abs(r_[1] - b_rel[1]), 4), "lines": len(rl.line_bands(mm, max(2, hb // 400)))}
            page.set_viewport_size({"width": 1600, "height": 1000})
            notes["R12"]["preview_vs_burn_in_by_window"] = vsizes
            chk["R12_overlay_inside_the_safe_margins"] = notes["R12"]["preview"]["inside"]
            chk["R12_burn_in_inside_the_safe_margins"] = notes["R12"]["burn_in"]["inside"]
            chk["R12_same_line_count"] = len(p_lines) == len(b_lines) == 2
            canvas = Image.new("RGB", (20 + 2 * 540, 980), (40, 40, 48))
            canvas.paste(Image.fromarray(a).resize((540, 960)), (5, 10))
            canvas.paste(Image.fromarray(burn12).resize((540, 960)), (545 + 10, 10))
            canvas.save(OUT / "m8-s4-parity-r12-vertical.png")
            chk["no_console_errors"] = not results["console_errors"]
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except Exception:  # noqa: BLE001
            server.kill()
    from studio_api.video import render as _r  # noqa: F401  (import check only)
    results["passed"] = sum(1 for v in chk.values() if v)
    results["total"] = len(chk)
    (OUT / "e2e-m8-parity-results.json").write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{results['passed']}/{results['total']}")
    return 0 if results["passed"] == results["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
