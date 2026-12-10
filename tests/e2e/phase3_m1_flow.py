"""
Phase 3 / M1 end-to-end check in a real browser (not part of pytest).

Starts web_server.py on a spare port against THROWAWAY data and drives the
installed Microsoft Edge with Playwright through the Video Studio skeleton:

  upload a video → create a sequence in the UI → timeline panel (ruler,
  playhead, tracks) → a saved edit is restored after reload → track toggles
  autosave (Unsaved → Saving → Saved · rev N) and survive reload → two tabs
  produce a conflict dialog and "Keep mine" resolves it → restore from
  history → resizable timeline remembered → Quick vs Rendered preview labels
  → Image Studio still loads.

Checks: 0 browser console errors, 0 requests to other hosts.
Writes screenshots + e2e-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m1_flow.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5057
BASE = f"http://127.0.0.1:{PORT}"


def make_video(tmp: Path) -> Path:
    sys.path.insert(0, str(ROOT))
    from processors import FFMPEG
    out = tmp / "interview take 1.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=6",
                    "-f", "lavfi", "-i", "sine=frequency=330:duration=6", "-shortest",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)], check=True)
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
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_e2e3_"))
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    video = make_video(tmp)
    log_path = tmp / "server.log"
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(log_path, "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "external_requests": [], "checks": {}}
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})

            def on_console(page, name, m):
                if m.type != "error":
                    return
                where = (m.location or {}).get("url", "?")
                line = f"{name} {page.url}: {m.text} [resource: {where}]"
                # The two-tab test provokes exactly one 409 on purpose; browsers log every 4xx.
                if "409" in m.text and where.endswith("/timeline") and results.get("conflict_step"):
                    results.setdefault("expected_console", []).append(line)
                else:
                    results["console_errors"].append(line)

            def watch(page, name):
                page.on("console", lambda m: on_console(page, name, m))
                # Studio pages only (the old login/register pages load Bootstrap from a CDN,
                # unchanged since before Phase 3 — see PHASE1_REPORT known risks).
                page.on("request", lambda r: not r.url.startswith(("blob:", "data:"))
                        and (urlsplit(r.url).hostname or "") not in ("127.0.0.1", "localhost")
                        and "/studio" in page.url and results["external_requests"].append(r.url))
            page = ctx.new_page()
            watch(page, "A")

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
                                     data={"name": "Interview", "kind": "video"}).json()["project"]

            # upload through the UI
            page.goto(f"{BASE}/studio/video?project={proj['id']}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", str(video))
            page.wait_for_selector(".rail-list .thumb video", timeout=60000)
            results["checks"]["upload_via_ui"] = True

            # create a sequence through the UI
            page.get_by_role("button", name="New", exact=True).click()
            page.fill("#seq-name", "Main edit")
            page.select_option("#seq-format", "1080p2997")
            page.locator(".dialog button[type=submit]").click()
            page.wait_for_selector(".tl-panel .tl-ruler", timeout=15000)
            page.wait_for_timeout(600)
            results["checks"]["sequence_created_in_ui"] = page.locator(".seq-item[aria-pressed=true]").inner_text().strip() == "Main edit"
            results["checks"]["timeline_has_ruler_playhead_4_tracks"] = (
                page.locator(".tl-tick").count() > 3 and page.locator(".tl-playhead").count() == 1
                and page.locator(".tl-track-head").count() == 4)
            results["checks"]["saved_rev1_shown"] = "Saved · rev 1" in page.locator(".save-state").inner_text()
            results["checks"]["quick_vs_rendered_labelled"] = (
                page.get_by_role("tab", name="Quick preview").count() == 1
                and page.get_by_role("tab", name="Rendered preview").count() == 1)
            page.screenshot(path=str(OUT / "01-video-studio-new-sequence.png"))
            sid = page.evaluate("() => new URLSearchParams(location.search).get('seq')")

            # An edit saved through the API (the clip editor is M3) is restored after a reload.
            seq = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()
            media_id = page.request.get(f"{BASE}/api/v2/projects/{proj['id']}").json()["media"][0]["id"]
            t = seq["timeline"]
            t["tracks"][0]["items"] = [{"id": "c_v1", "media_id": media_id, "link": "l_1", "start_us": 0,
                                        "in_us": 500_000, "out_us": 5_505_500}]
            t["tracks"][1]["items"] = [{"id": "c_a1", "media_id": media_id, "link": "l_1", "start_us": 0,
                                        "in_us": 500_000, "out_us": 5_505_500, "fade_out_us": 300_000}]
            t["tracks"][3]["cues"] = [{"id": "q_1", "start_us": 300_000, "end_us": 2_400_000, "text": "Welcome to the interview."},
                                      {"id": "q_2", "start_us": 2_600_000, "end_us": 4_800_000, "text": "Let's begin."}]
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": t, "reason": "manual", "label": "Rough cut"})
            results["api_save_status"] = r.status
            page.reload()
            page.wait_for_selector(".tl-clip.video", timeout=15000)
            page.wait_for_timeout(500)
            results["checks"]["edit_restored_after_reload"] = (
                page.locator(".tl-clip.video").count() == 1 and page.locator(".tl-clip.audio").count() == 1
                and page.locator(".tl-cue").count() == 2 and "rev 2" in page.locator(".save-state").inner_text())
            for _ in range(5):
                page.get_by_role("button", name="Zoom in").click()
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "02-timeline-clips-captions.png"))

            # Track toggle → autosave → survives reload
            page.get_by_role("button", name="Mute Dialogue").click()
            states = []
            for _ in range(40):
                states.append(page.locator(".save-state").inner_text().strip())
                if states[-1].startswith("Saved · rev 3"):
                    break
                page.wait_for_timeout(150)
            results["autosave_states_seen"] = sorted(set(states))
            results["checks"]["autosave_unsaved_then_saved"] = "Unsaved changes" in states and states[-1].startswith("Saved · rev 3")
            page.reload()
            page.wait_for_selector(".tl-clip.video", timeout=15000)
            results["checks"]["toggle_persisted"] = page.get_by_role("button", name="Mute Dialogue").get_attribute("aria-pressed") == "true"

            # Resize the timeline with the keyboard; the height is remembered after reload.
            h0 = page.locator(".tl-panel").bounding_box()["height"]
            sep = page.get_by_role("separator", name="Resize timeline")
            sep.focus()
            for _ in range(4):
                sep.press("ArrowUp")
            h1 = page.locator(".tl-panel").bounding_box()["height"]
            page.reload()
            page.wait_for_selector(".tl-clip.video", timeout=15000)
            h2 = page.locator(".tl-panel").bounding_box()["height"]
            results["timeline_heights"] = [h0, h1, h2]
            results["checks"]["timeline_resizable_and_remembered"] = h1 >= h0 + 90 and abs(h2 - h1) < 2
            page.screenshot(path=str(OUT / "03-timeline-resized.png"))

            # Two tabs: B saves after A → conflict dialog; "Keep mine" resolves it.
            page_b = ctx.new_page()
            watch(page_b, "B")
            page_b.goto(page.url)
            page_b.wait_for_selector(".tl-clip.video", timeout=15000)
            page.get_by_role("button", name="Lock Video 1").click()          # A saves rev 4
            page.wait_for_function("() => document.querySelector('.save-state').textContent.includes('rev 4')", timeout=10000)
            page_b.wait_for_selector("text=This sequence was changed in another tab", timeout=10000)
            results["checks"]["other_tab_notified_live"] = True
            results["conflict_step"] = True
            page_b.get_by_role("button", name="Hide Captions").click()     # B is still on rev 3 → 409
            page_b.wait_for_selector("role=alertdialog", timeout=10000)
            page_b.wait_for_timeout(400)
            page_b.screenshot(path=str(OUT / "04-conflict-dialog.png"))
            page_b.get_by_role("button", name="Keep mine").click()
            page_b.wait_for_function("() => document.querySelector('.save-state').textContent.includes('rev 5')", timeout=10000)
            revs = page.request.get(f"{BASE}/api/v2/sequences/{sid}/revisions").json()
            results["revisions"] = [(r["revision"], r["reason"], r["pinned"]) for r in revs["revisions"]]
            results["checks"]["conflict_resolved_keep_mine"] = revs["current"] == 5 and revs["revisions"][0]["reason"] == "keep_mine"
            page_b.close()
            results["conflict_step"] = False

            # Restore revision 2 ("Rough cut") from the history in the Inspector.
            page.reload()
            page.wait_for_selector(".rev-list li", timeout=15000)
            row = page.locator(".rev-list li", has_text="Rough cut")
            row.get_by_role("button", name="Restore").click()
            page.wait_for_function("() => document.querySelector('.save-state').textContent.includes('rev 6')", timeout=10000)
            page.wait_for_timeout(500)
            results["checks"]["restore_from_history"] = (
                page.get_by_role("button", name="Mute Dialogue").get_attribute("aria-pressed") == "false"
                and page.get_by_role("button", name="Lock Video 1").get_attribute("aria-pressed") == "false")
            page.screenshot(path=str(OUT / "05-history-restored.png"))

            page.get_by_role("tab", name="Rendered preview").click()
            page.wait_for_timeout(300)
            # M1 showed an honest placeholder here; M7 built the real Rendered preview. It must now offer to
            # render the saved revision (nothing is rendered until asked) and the old placeholder must be gone.
            results["checks"]["rendered_preview_honest"] = (
                page.locator("[data-testid=rendered-preview]").count() == 1
                and page.locator("text=See the exact result").count() == 1
                and page.get_by_role("button", name="Render preview").count() == 1
                and page.locator("text=Rendered preview is not built yet").count() == 0)
            page.get_by_role("tab", name="Captions").click()
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "06-rendered-preview-not-built.png"))

            # Image Studio still loads in the same session.
            page.goto(f"{BASE}/studio/image")
            page.wait_for_selector(".rail", timeout=15000)
            page.wait_for_timeout(1200)
            results["checks"]["image_studio_still_loads"] = page.locator(".studio").count() == 1
            browser.close()
    except Exception as exc:
        results["error"] = f"{type(exc).__name__}: {str(exc)[:500]}"
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            pass
        results["server_log_tail"] = log_path.read_text(encoding="utf-8", errors="replace")[-2500:]
    (OUT / "e2e-m1-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in results.items() if k != "server_log_tail"}, indent=2))
    bad = results.get("error") or results["console_errors"] or results["external_requests"] or \
        not all(results["checks"].values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
