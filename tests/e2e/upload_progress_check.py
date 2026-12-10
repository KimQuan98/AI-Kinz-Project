"""
Upload progress in a real browser (not part of pytest).

Local uploads finish almost instantly, so the browser's upload speed is
throttled (Chrome DevTools Protocol) to make the progress observable:

  * the bar shows real, increasing percentages and bytes while sending;
  * after the last byte, a separate "Checking the file…" step appears;
  * the file is then added to the media bin;
  * Cancel stops an upload part-way: nothing is added, the reason is shown.

Writes screenshots + upload-progress-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\upload_progress_check.py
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
PORT = 5058
BASE = f"http://127.0.0.1:{PORT}"


def make_video(tmp: Path) -> Path:
    sys.path.insert(0, str(ROOT))
    from processors import FFMPEG
    out = tmp / "long take.mp4"                  # ~25 MB: noisy content compresses badly on purpose
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "nullsrc=s=1280x720:r=30:d=20,geq=random(1)*255:128:128",
                    "-f", "lavfi", "-i", "sine=frequency=330:duration=20", "-shortest",
                    "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "10M", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(out)], check=True)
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
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_up_"))
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    video = make_video(tmp)
    log_path = tmp / "server.log"
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(log_path, "w"), stderr=subprocess.STDOUT)
    results = {"file_mb": round(video.stat().st_size / 1e6, 1), "console_errors": [], "checks": {}}
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            page.goto(f"{BASE}/register"); page.wait_for_timeout(2500)
            page.fill("input[name=username]", "maya"); page.fill("input[name=email]", "maya@example.test")
            page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
            page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(1200)
            page.goto(f"{BASE}/login"); page.wait_for_timeout(2500)
            page.fill("input[name=identifier]", "maya"); page.fill("input[name=password]", "secret123")
            page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")   # / now forwards to the Studio
            token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
            proj = page.request.post(f"{BASE}/api/v2/projects", headers={"X-CSRFToken": token, "Origin": BASE},
                                     data={"name": "Uploads", "kind": "video"}).json()["project"]
            page.goto(f"{BASE}/studio/video?project={proj['id']}")
            page.wait_for_selector(".dropzone")

            cdp = page.context.new_cdp_session(page)
            cdp.send("Network.enable")
            cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 20,
                                                          "downloadThroughput": -1, "uploadThroughput": 4_000_000})

            # 1. A full upload: percentages rise, then "checking", then the file appears.
            page.set_input_files("input[type=file]", str(video))
            page.wait_for_selector(".upload-progress", timeout=10000)
            seen, shot = [], False
            for _ in range(400):
                line = ""
                if page.locator(".upload-progress").count():
                    try:    # the bar can close between the count and the read: skip that sample
                        line = page.locator(".upload-progress-line").inner_text(timeout=1000)
                    except Exception:
                        line = ""
                if line:
                    seen.append(line)
                if not shot and "%" in line and 30 <= int(line.split("%")[0] or 0) <= 70:
                    page.screenshot(path=str(OUT / "07-upload-progress.png"))
                    shot = True
                if "Checking" in line and not any("Checking" in s for s in seen[:-1]):
                    page.screenshot(path=str(OUT / "08-upload-checking.png"))
                if page.locator(".upload-progress").count() == 0 and seen:
                    break
                page.wait_for_timeout(50)
            pcts = [int(s.split("%")[0]) for s in seen if "%" in s and s.split("%")[0].isdigit()]
            results["percent_samples"] = sorted(set(pcts))[:40]
            results["sample_lines"] = seen[:3] + seen[-3:]
            results["checks"]["progress_increases"] = len(set(pcts)) >= 5 and pcts == sorted(pcts)
            results["checks"]["shows_bytes_and_speed"] = any(" of " in s and "/s" in s for s in seen)
            results["checks"]["checking_step_shown"] = any("Checking the file" in s for s in seen)
            page.wait_for_selector(".rail-list .thumb video", timeout=30000)
            results["checks"]["file_added_after_upload"] = page.locator(".rail-list .thumb").count() == 1

            # 2. Cancel part-way: nothing added, reason shown.
            page.set_input_files("input[type=file]", str(video))
            page.wait_for_function("() => { const l = document.querySelector('.upload-progress-line');"
                                   " return l && parseInt(l.textContent) >= 20 }", timeout=30000)
            page.get_by_role("button", name="Cancel upload").click()
            page.wait_for_selector(".form-error", timeout=10000)
            page.wait_for_timeout(800)
            results["cancel_message"] = page.locator(".form-error").inner_text()
            results["checks"]["cancel_stops_upload"] = ("cancelled" in results["cancel_message"].lower()
                                                        and page.locator(".rail-list .thumb").count() == 1)
            media = page.request.get(f"{BASE}/api/v2/projects/{proj['id']}").json()["media"]
            results["checks"]["server_has_one_file"] = len(media) == 1
            page.screenshot(path=str(OUT / "09-upload-cancelled.png"))
            browser.close()
    except Exception as exc:
        results["error"] = f"{type(exc).__name__}: {str(exc)[:500]}"
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            pass
        results["server_log_tail"] = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
    (OUT / "upload-progress-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in results.items() if k != "server_log_tail"}, indent=2))
    bad = results.get("error") or results["console_errors"] or not all(results["checks"].values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
