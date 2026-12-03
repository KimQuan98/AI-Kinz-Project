"""
Phase 2 end-to-end check in a real browser (not part of pytest).

Starts web_server.py on a spare port against THROWAWAY data, drives the
installed Microsoft Edge with Playwright through the whole Image Studio
workflow using only the UI:

  upload → Analyse → Build plan → Preview (slider + side by side) → Apply →
  new version appears → Compare with original → download → Manual tab →
  Model Center

and verifies: real findings shown, plan steps shown, preview rendered,
version created by the job worker, original file byte-identical, no browser
console errors, no requests to other hosts.

Writes screenshots + e2e-results.json to docs/screenshots/phase2/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase2_image_flow.py
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "screenshots" / "phase2"
PORT = 5056
BASE = f"http://127.0.0.1:{PORT}"


def make_photo(tmp: Path) -> Path:
    """A real photograph with real problems: underexposed and a blue cast."""
    sys.path.insert(0, str(ROOT / "tests"))
    from imagelib import cast, ev, photo, save
    from skimage import data  # noqa: F401  (bundled sample photos)
    import numpy as np
    img = cast(ev(photo("coffee"), -1.2), (0.86, 1.0, 1.2))
    big = np.asarray(__import__("PIL.Image", fromlist=["Image"]).fromarray(img).resize((1500, 1000)))
    return save(big, tmp / "morning-coffee.jpg", quality=92)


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
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_e2e2_"))
    data_dir = tmp / "data"
    yunet = Path.home() / ".aikinz" / "models" / "face_detection_yunet_2023mar.onnx"
    if yunet.exists():
        (data_dir / "models").mkdir(parents=True, exist_ok=True)
        shutil.copy(yunet, data_dir / "models" / yunet.name)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(data_dir),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    photo_path = make_photo(tmp)
    log_path = tmp / "server.log"
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(log_path, "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "external_requests": [], "checks": {}}
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(
                f"page {page.url}: {m.text} [resource: {(m.location or {}).get('url', '?')}]"))
            page.on("request", lambda r: not r.url.startswith(("blob:", "data:"))
                    and (urlsplit(r.url).hostname or "") not in ("127.0.0.1", "localhost")
                    and "/studio" in page.url and results["external_requests"].append(r.url))

            # account
            page.goto(f"{BASE}/register"); page.wait_for_timeout(2500)
            page.fill("input[name=username]", "maya"); page.fill("input[name=email]", "maya@example.test")
            page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
            page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(1200)
            page.goto(f"{BASE}/login"); page.wait_for_timeout(2500)
            page.fill("input[name=identifier]", "maya"); page.fill("input[name=password]", "secret123")
            page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")   # / now forwards to the Studio

            token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
            proj = page.request.post(f"{BASE}/api/v2/projects", headers={"X-CSRFToken": token, "Origin": BASE},
                                     data={"name": "Café Shoot", "kind": "image"}).json()["project"]

            # upload through the UI
            page.goto(f"{BASE}/studio/image?project={proj['id']}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", str(photo_path))
            page.wait_for_selector(".rail-list .thumb img", timeout=30000)
            page.wait_for_timeout(800)
            results["checks"]["upload_via_ui"] = True

            # analyse
            page.get_by_role("button", name="Analyse image").click()
            page.wait_for_selector(".finding", timeout=60000)
            page.wait_for_timeout(600)
            titles = [t for t in page.locator(".finding .finding-head strong").all_inner_texts() if t]
            results["findings_shown"] = titles
            results["checks"]["analysis_findings"] = any("cast" in t.lower() for t in titles) and \
                any(("dark" in t.lower()) or ("underexposed" in t.lower()) for t in titles)
            page.screenshot(path=str(OUT / "20-analysis.png"))

            # plan
            page.get_by_role("button", name="Build an edit plan from this").click()
            page.wait_for_selector(".plan-step", timeout=60000)
            page.wait_for_timeout(500)
            steps = page.locator(".plan-step .plan-step-head strong").all_inner_texts()
            results["plan_steps"] = steps
            results["checks"]["plan_has_wb_and_exposure"] = "White balance" in steps and "Exposure" in steps
            page.screenshot(path=str(OUT / "21-plan.png"))

            # preview
            page.get_by_role("button", name="Preview", exact=True).click()
            page.wait_for_selector(".compare-slider img.compare-after", timeout=60000)
            page.wait_for_timeout(900)
            results["checks"]["preview_rendered"] = page.evaluate(
                "() => { const i = document.querySelector('.compare-after'); return i && i.naturalWidth > 0 }")
            page.screenshot(path=str(OUT / "22-preview-slider.png"))
            page.get_by_role("button", name="Side by side").click()
            page.wait_for_timeout(700)
            page.screenshot(path=str(OUT / "23-preview-side-by-side.png"))
            page.get_by_role("button", name="Slider").click()

            # tweak a parameter → preview refreshes automatically
            slider = page.locator(".plan-step input[type=range]").first
            slider.focus(); slider.press("ArrowRight"); slider.press("ArrowRight")
            page.wait_for_timeout(2500)
            results["checks"]["preview_auto_refresh"] = page.locator("text=The plan changed since this preview").count() == 0

            # apply → job → version
            page.get_by_role("button", name="Apply").click()
            page.wait_for_selector("role=option[name=/^V1/]", timeout=120000)
            page.wait_for_timeout(1200)
            results["checks"]["version_created"] = True
            page.screenshot(path=str(OUT / "24-version-created.png"))
            page.get_by_role("button", name="Compare with original").click()
            page.wait_for_timeout(900)
            page.screenshot(path=str(OUT / "25-compare-with-original.png"))

            # original preserved: download it and compare bytes with what we uploaded
            vs = page.evaluate("""async (pid) => {
                const p = await (await fetch('/api/v2/projects/' + pid)).json();
                const o = p.media.find(m => m.role === 'original');
                const v = await (await fetch('/api/v2/media/' + o.id + '/versions')).json();
                const buf = await (await fetch(o.url)).arrayBuffer();
                const h = await crypto.subtle.digest('SHA-256', buf);
                return {hash: Array.from(new Uint8Array(h)).map(b => b.toString(16).padStart(2, '0')).join(''),
                        versions: v.versions.length, label: v.versions[0] && v.versions[0].label,
                        vsize: v.versions[0] && [v.versions[0].media.width, v.versions[0].media.height]};
            }""", proj["id"])
            results["version_info"] = vs
            results["checks"]["original_unchanged"] = vs["hash"] == hashlib.sha256(photo_path.read_bytes()).hexdigest()
            results["checks"]["version_full_resolution"] = vs["vsize"] == [1500, 1000]

            # rename the version, then export it as a 1080 px JPEG and download it
            page.get_by_role("button", name="Rename").click()
            page.fill("#v-label", "Morning fix")
            page.locator(".dialog button[type=submit]").click()
            page.wait_for_selector("text=Morning fix", timeout=15000)
            results["checks"]["rename_version"] = True
            page.locator(".version-actions").get_by_role("button", name="Export").click()
            page.select_option("#ex-size", "1080")
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "28-export-dialog.png"))
            page.locator(".dialog button[type=submit]").click()
            page.wait_for_selector(".export-row", timeout=120000)
            page.wait_for_timeout(600)
            page.screenshot(path=str(OUT / "29-export-done.png"))
            with page.expect_download() as dl:
                page.locator(".export-row").first.click()
            saved = tmp / "downloaded.jpg"
            dl.value.save_as(saved)
            from PIL import Image
            with Image.open(saved) as im:
                results["export_download"] = [im.format, im.size]
                results["checks"]["export_download"] = im.format == "JPEG" and max(im.size) == 1080

            # Generative: replace the background of the original with U2Net, preview it
            page.get_by_role("option", name="Original").click()
            page.get_by_role("tab", name="Generative").click()
            page.wait_for_selector(".gen-card")
            page.wait_for_timeout(700)
            page.screenshot(path=str(OUT / "30-generative-tab.png"))
            page.locator(".gen-card").nth(1).get_by_role("button", name="Add to plan").click()
            page.wait_for_selector("text=Replace background", timeout=10000)
            page.get_by_role("button", name="Preview", exact=True).click()
            page.wait_for_selector(".compare-slider img.compare-after", timeout=120000)
            page.wait_for_timeout(900)
            results["checks"]["generative_preview"] = True
            page.screenshot(path=str(OUT / "31-replace-background-preview.png"))
            page.get_by_role("button", name="Close preview").click()

            page.get_by_role("tab", name="Manual").click()
            page.wait_for_timeout(500)
            page.screenshot(path=str(OUT / "26-manual-operations.png"))

            page.goto(f"{BASE}/studio/models")
            page.wait_for_selector("text=Downloadable models")
            page.wait_for_timeout(1500)
            page.screenshot(path=str(OUT / "27-model-center.png"))
            browser.close()
    except Exception as exc:
        results["error"] = f"{type(exc).__name__}: {str(exc)[:400]}"
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            pass
        results["server_log_tail"] = log_path.read_text(encoding="utf-8", errors="replace")[-2500:]
    (OUT / "e2e-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in results.items() if k != "server_log_tail"}, indent=2))
    bad = results.get("error") or results["console_errors"] or results["external_requests"] or \
        not all(results["checks"].values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
