"""
End-to-end check + screenshots of the real running app (not part of pytest).

Starts web_server.py on a spare port against THROWAWAY data folders, drives the
installed Microsoft Edge with Playwright, and verifies in a real browser:
  * login works, the old UI at / loads and its CSRF shim works (real upload
    through the old UI's own fetch/XHR code path)
  * all 8 Studio screens render, deep-link refresh works
  * the Studio makes no requests to external hosts (offline assets)
  * real upload of an image and a video in the Studio, then playback
  * no browser console errors
Writes screenshots to docs/screenshots/phase1/ and a JSON summary.

Usage:  .venv\\Scripts\\python tests\\e2e\\capture_screens.py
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
OUT = ROOT / "docs" / "screenshots" / "phase1"
PORT = 5055
BASE = f"http://127.0.0.1:{PORT}"


def make_media(tmp: Path) -> dict:
    sys.path.insert(0, str(ROOT))
    from processors import FFMPEG
    video = tmp / "city-walk.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=size=1280x720:rate=30:duration=6", "-f", "lavfi", "-i",
                    "sine=frequency=330:duration=6", "-shortest", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)], check=True)
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1600, 1000))
    d = ImageDraw.Draw(img)
    for y in range(1000):                       # sky-to-lake gradient "landscape"
        c = (int(40 + y * 0.12), int(60 + y * 0.08), int(140 + y * 0.09)) if y < 560 else \
            (int(20 + (y - 560) * 0.05), int(50 + (y - 560) * 0.08), int(90 + (y - 560) * 0.1))
        d.line([(0, y), (1600, y)], fill=c)
    d.polygon([(0, 600), (380, 260), (640, 470), (900, 210), (1260, 520), (1600, 330), (1600, 600)], fill=(52, 48, 92))
    d.polygon([(0, 600), (260, 420), (520, 560), (820, 380), (1120, 560), (1600, 450), (1600, 600)], fill=(32, 34, 66))
    d.ellipse([1180, 120, 1300, 240], fill=(236, 226, 255))
    image = tmp / "mountain-lake.png"
    img.save(image)
    return {"video": video, "image": image}


def wait_up(url: str, timeout: int = 60) -> None:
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
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_e2e_"))
    env = {**os.environ,
           "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    media = make_media(tmp)
    log_path = tmp / "server.log"
    server = subprocess.Popen([sys.executable, "-X", "faulthandler", str(ROOT / "web_server.py")],
                              cwd=str(ROOT), env=env, stdout=open(log_path, "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "external_requests": [], "checks": {}}
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            page = ctx.new_page()
            # Console errors are checked on Studio pages; the original app's pages
            # are reported separately (e.g. its pre-existing missing favicon).
            results["original_app_console_errors"] = []
            page.on("console", lambda m: m.type == "error" and (
                results["console_errors"] if "/studio" in page.url else results["original_app_console_errors"]
            ).append(f"page {page.url}: {m.text} [resource: {(m.location or {}).get('url', '?')}]"))

            def track(req):
                host = urlsplit(req.url).hostname or ""
                if "/studio" in page.url and host not in ("127.0.0.1", "localhost"):
                    results["external_requests"].append(req.url)
            page.on("request", track)
            pending = {}
            page.on("request", lambda r: pending.__setitem__(r.url, time.time()))
            page.on("requestfinished", lambda r: pending.pop(r.url, None))
            page.on("requestfailed", lambda r: pending.pop(r.url, None))
            results["stuck_requests"] = {}

            # register + login through the real forms
            page.goto(f"{BASE}/register")
            page.wait_for_timeout(2500)            # let the page's entrance animation finish
            page.fill("input[name=username]", "alex")
            page.fill("input[name=email]", "alex@example.test")
            page.fill("input[name=password]", "secret123")
            page.fill("input[name=confirm]", "secret123")
            page.screenshot(path=str(OUT / "00-register.png"))
            # The register page's decorative hero panel overlaps the submit
            # button at some window sizes (pre-existing); submit with Enter.
            results["checks"]["register_button_clickable"] = page.evaluate("""() => {
                const b = document.querySelector('button[type=submit]'); const r = b.getBoundingClientRect();
                const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
                return b === top || b.contains(top); }""")
            page.press("input[name=confirm]", "Enter")
            page.wait_for_load_state("load")
            page.wait_for_timeout(1000)
            page.goto(f"{BASE}/login")
            page.wait_for_timeout(2500)
            page.screenshot(path=str(OUT / "00-login.png"))
            page.fill("input[name=identifier]", "alex")
            page.fill("input[name=password]", "secret123")
            page.press("input[name=password]", "Enter")
            page.wait_for_url(f"{BASE}/")
            page.wait_for_timeout(1500)
            page.screenshot(path=str(OUT / "01-original-app.png"))

            # Old UI CSRF shim: real upload via the page's own fetch (FormData)
            up = page.evaluate("""async () => {
                const blob = await (await fetch('/static/js/i18n.js')).blob();
                const fd = new FormData(); fd.append('files', new File([blob], 'x.txt'));
                const r = await fetch('/api/upload', {method: 'POST', body: fd});
                const j = await fetch('/api/clear-done', {method: 'POST'});
                return [r.status, j.status];
            }""")
            results["checks"]["old_ui_fetch_with_csrf_shim"] = up   # expect [200, 200]

            # Studio: create projects and upload real media via the API (CSRF from /api/v2/csrf)
            token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
            hdr = {"X-CSRFToken": token, "Origin": BASE}
            img_p = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                      data={"name": "Mountain Lake Sunset", "kind": "image"}).json()["project"]
            vid_p = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                      data={"name": "City Night Walk", "kind": "video"}).json()["project"]
            page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Product Showcase", "kind": "mixed"})
            for proj, f, mime in ((img_p, media["image"], "image/png"), (vid_p, media["video"], "video/mp4")):
                r = page.request.post(f"{BASE}/api/v2/projects/{proj['id']}/media", headers=hdr,
                                      multipart={"file": {"name": f.name, "mimeType": mime, "buffer": f.read_bytes()}})
                results["checks"][f"upload_{f.suffix}"] = r.status

            shots = [("02-home", "/studio"), ("03-projects", "/studio/projects"),
                     ("04-image-studio", f"/studio/image?project={img_p['id']}"),
                     ("05-video-studio", f"/studio/video?project={vid_p['id']}"),
                     ("06-generator", "/studio/generate"), ("07-queue", "/studio/queue"),
                     ("08-model-center", "/studio/models"), ("09-settings", "/studio/settings")]
            for name, path in shots:
                page.goto(BASE + path, wait_until="domcontentloaded")   # full load = deep-link refresh
                page.wait_for_selector("#root .shell", timeout=15000)
                page.wait_for_timeout(1800)
                stuck = {u: round(time.time() - t, 1) for u, t in pending.items()
                         if time.time() - t > 5 and "socket.io" not in u}
                if stuck:
                    results["stuck_requests"][name] = stuck
                print(name, "pending:", {u.replace(BASE, ""): round(time.time() - t, 1) for u, t in pending.items()}, flush=True)
                ok = page.locator("#root .shell").count() == 1
                results["checks"][f"render_{name}"] = ok
                page.screenshot(path=str(OUT / f"{name}.png"))

            # video actually plays in the Studio
            page.goto(f"{BASE}/studio/video?project={vid_p['id']}")
            page.wait_for_selector("video[controls]")
            # wait for the preview copy: when it finishes mid-check the player
            # swaps from the original to it, which interrupts play() (a race)
            try:
                page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=120000)
                page.wait_for_timeout(500)
            except Exception:
                pass
            # Phase 3 M2: the Studio plays the 960x540 preview copy once it is
            # prepared, and the 1280x720 original until then. Either is correct.
            played = page.evaluate("""async () => { const v = document.querySelector('video[controls]');
                v.muted = true; await v.play(); await new Promise(r => setTimeout(r, 1200));
                return {t: v.currentTime, w: v.videoWidth}; }""")
            results["video_width_played"] = played["w"]
            results["checks"]["video_playback"] = played["t"] > 0.3 and played["w"] in (1280, 960)

            # new-project dialog flow through the UI
            page.goto(f"{BASE}/studio/projects")
            page.get_by_role("button", name="New project").first.click()
            page.fill("#np-name", "Created from the dialog")
            page.screenshot(path=str(OUT / "10-new-project-dialog.png"))
            page.get_by_role("button", name="Create project").click()
            page.wait_for_url("**/studio/image?project=*")
            results["checks"]["create_project_dialog"] = True

            # narrow window (responsive)
            page.set_viewport_size({"width": 900, "height": 900})
            page.goto(f"{BASE}/studio")
            page.wait_for_timeout(800)
            page.screenshot(path=str(OUT / "11-home-narrow.png"))
            browser.close()
    except Exception as exc:  # keep diagnostics when the browser run fails
        results["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            pass
        results["server_log_tail"] = log_path.read_text(encoding="utf-8", errors="replace")[-3000:]
    (OUT / "e2e-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in results.items() if k != "server_log_tail"}, indent=2))
    bad = (results.get("error") or results["console_errors"] or results["external_requests"] or results.get("stuck_requests")
           or not all(v in (True, 201, [200, 200]) for k, v in results["checks"].items()
                      if k != "register_button_clickable"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
