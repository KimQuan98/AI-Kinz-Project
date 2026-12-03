"""
Phase 3 / M2 in a real browser with the real worker (not part of pytest).

  * uploads queue video.prepare; the media bin shows progress, then a
    filmstrip thumbnail
  * the player uses the 540p preview copy (not the original) and seeks with
    Range requests (206)
  * the metadata panel shows resolution, frame rate (measured), HDR, audio
  * Remove warns when a sequence uses the file

Writes screenshots + e2e-m2-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m2_flow.py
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
PORT = 5062
BASE = f"http://127.0.0.1:{PORT}"


def make_media(tmp: Path) -> dict:
    sys.path.insert(0, str(ROOT))
    from processors import FFMPEG

    def ff(*a):
        subprocess.run([FFMPEG, "-v", "error", "-y", *a], check=True)
    out = {"qhd": tmp / "talk 1440p.mp4", "portrait": tmp / "phone clip.mp4", "music": tmp / "music.mp3"}
    ff("-f", "lavfi", "-i", "testsrc2=s=2560x1440:r=30:d=30", "-f", "lavfi", "-i", "sine=frequency=330:duration=30",
       "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out["qhd"]))
    ff("-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=30:d=6", "-f", "lavfi", "-i", "sine=frequency=550:duration=6",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out["portrait"]))
    ff("-f", "lavfi", "-i", "sine=frequency=220:duration=8", "-c:a", "libmp3lame", str(out["music"]))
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
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m2_"))
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    files = make_media(tmp)
    log_path = tmp / "server.log"
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(log_path, "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "external_requests": [], "checks": {}}
    chk = results["checks"]
    responses = []
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            page.on("response", lambda r: responses.append((r.url, r.status)))
            page.on("request", lambda r: (not r.url.startswith(BASE) and not r.url.startswith("data:")
                                          and "/studio" in page.url and results["external_requests"].append(r.url)))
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

            page.goto(f"{BASE}/studio/video?project={proj['id']}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(files["qhd"]), str(files["portrait"]), str(files["music"])])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 3", timeout=60000)

            # 1. Preparing badge with progress, then filmstrip thumbnails.
            seen_badge = False
            for _ in range(200):
                txt = " ".join(page.locator(".prep-badge").all_inner_texts())
                if txt:
                    seen_badge = True
                    if "%" in txt and not (OUT / "15-preparing.png").exists():
                        page.screenshot(path=str(OUT / "15-preparing.png"))
                if page.locator(".rail-list .filmstrip-frame").count() == 2 and page.locator(".prep-badge").count() == 0:
                    break
                page.wait_for_timeout(250)
            if not (OUT / "15-preparing.png").exists():
                page.screenshot(path=str(OUT / "15-preparing.png"))
            chk["badge_shown_while_preparing"] = seen_badge
            chk["filmstrip_thumbnails"] = page.locator(".rail-list .filmstrip-frame").count() == 2
            chk["all_prepared"] = page.locator(".prep-badge").count() == 0

            # 2. Player on the preview copy, seeking with Range requests.
            page.get_by_role("button", name="Select talk_1440p.mp4").click()
            page.wait_for_selector(".viewer-label >> text=preview copy 960×540", timeout=15000)
            src = page.locator(".viewer-col video").get_attribute("src") or ""
            chk["player_uses_proxy"] = "/derivatives/proxy" in src
            responses.clear()
            seek_ms = page.evaluate("""async () => {
                const v = document.querySelector('.viewer-col video');
                if (v.readyState < 1) await new Promise(r => v.addEventListener('loadedmetadata', r, {once: true}));
                const out = [];
                for (const t of [20, 5, 27.5, 12]) {
                    const t0 = performance.now();
                    v.currentTime = t;
                    await new Promise(r => v.addEventListener('seeked', r, {once: true}));
                    out.push(Math.round(performance.now() - t0));
                }
                return out;
            }""")
            results["seek_ms"] = seek_ms
            proxy_resp = [s for u, s in responses if "/derivatives/proxy" in u]
            results["proxy_statuses"] = sorted(set(proxy_resp))
            chk["range_206_used"] = 206 in proxy_resp
            chk["original_not_fetched"] = not any(f"/media/" in u and u.split("?")[0].endswith("/file") for u, _ in responses)
            chk["seeks_fast"] = max(seek_ms) < 1500
            page.screenshot(path=str(OUT / "16-preview-copy-player.png"))

            # 3. Metadata panel.
            page.wait_for_selector(".meta-block dd >> text=constant", timeout=15000)
            meta = page.locator(".meta-block").inner_text()
            results["metadata_text"] = meta
            chk["metadata_panel"] = all(s in meta for s in ("2560 × 1440", "30 fps · constant", "No (SDR)", "960 × 540"))
            page.locator(".assist").screenshot(path=str(OUT / "17-metadata.png"))

            # 4. Original one click away.
            page.get_by_role("button", name="Play the original instead").click()
            src2 = page.locator(".viewer-col video").get_attribute("src") or ""
            chk["original_toggle"] = src2.endswith("/file") and "original 2560×1440" in page.locator(".viewer-label").inner_text()

            # 5. Portrait preview copy.
            page.get_by_role("button", name="Select phone_clip.mp4").click()
            page.wait_for_selector(".viewer-label >> text=preview copy 304×540", timeout=15000)
            chk["portrait_proxy"] = True
            page.screenshot(path=str(OUT / "18-portrait-preview.png"))

            # 6. Remove warns when a sequence uses the file.
            media = page.request.get(f"{BASE}/api/v2/projects/{proj['id']}").json()["media"]
            qhd = next(m for m in media if m["filename"] == "talk_1440p.mp4" or m["filename"].startswith("talk"))
            seq = page.request.post(f"{BASE}/api/v2/projects/{proj['id']}/sequences", headers=hdr,
                                    data={"name": "Rough cut"}).json()
            t = seq["timeline"]
            t["tracks"][0]["items"].append({"id": "c_a", "media_id": qhd["id"], "start_us": 0, "in_us": 0, "out_us": 2_000_000})
            page.request.put(f"{BASE}/api/v2/sequences/{seq['sequence']['id']}/timeline", headers=hdr,
                             data={"base_revision": 1, "timeline": t})
            page.get_by_role("button", name="Select talk_1440p.mp4").click()
            page.get_by_role("button", name="Delete selected…").click()
            page.wait_for_selector(".delete-choice >> text=Used in 1 sequence")
            chk["used_in_sequence_warning"] = "Rough cut" in page.locator(".delete-choice").first.inner_text()
            page.screenshot(path=str(OUT / "19-used-in-sequence-warning.png"))
            page.get_by_role("button", name="Cancel").click()

            # 7. Derivatives are not in the media list.
            chk["derivatives_not_media"] = len(media) == 3
            jobs = page.request.get(f"{BASE}/api/v2/jobs?project_id={proj['id']}").json()["jobs"]
            results["prepare_jobs"] = [(j["type"], j["status"]) for j in jobs]
            chk["prepare_jobs_completed"] = sorted(j["status"] for j in jobs if j["type"] == "video.prepare") == ["completed"] * 3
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
    (OUT / "e2e-m2-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in results.items() if k not in ("server_log_tail", "metadata_text")}, indent=2))
    bad = (results.get("error") or results["console_errors"] or results["external_requests"]
           or not all(results["checks"].values()))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
