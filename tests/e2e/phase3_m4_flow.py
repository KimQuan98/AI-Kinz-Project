"""
Phase 3 / M4 in a real browser with the real worker (not part of pytest).

  * upload a clip with dead air (black + silence 8–11.5 s) and a clean clip;
    both get preview copies
  * Analyze tab: run the analysis, see findings with severity, measured
    value and threshold, a heuristic confidence (worded as not a
    probability), and "speech is not detected" without Silero VAD
  * the findings are drawn on the timeline clip
  * a finding's time moves the playhead to that moment on the clip (source
    time mapped through the clip's in point); for a file not on the timeline it
    seeks the Source viewer
  * the clean clip: "Nothing to fix"
  * reload: the cached result is shown, no new analysis job
  * another user cannot read the analysis (404); the Model Center lists
    Silero VAD as a downloadable, verified model

Writes screenshots + e2e-m4-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m4_flow.py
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
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5065
BASE = f"http://127.0.0.1:{PORT}"
SEC = 1_000_000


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
    page.goto(f"{BASE}/register"); page.wait_for_timeout(2000)
    page.fill("input[name=username]", name); page.fill("input[name=email]", f"{name}@example.test")
    page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
    page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(1000)
    page.goto(f"{BASE}/login"); page.wait_for_timeout(2000)
    page.fill("input[name=identifier]", name); page.fill("input[name=password]", "secret123")
    page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")   # / now forwards to the Studio
    token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
    return {"X-CSRFToken": token, "Origin": BASE}


def main() -> int:
    import videolib
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m4_"))
    files = {n: videolib.build(n, tmp) for n in ("dead_air", "clean")}
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}}
    chk = results["checks"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hdr = register(page, "maya")
            proj = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                     data={"name": "Analysis", "kind": "video"}).json()["project"]
            page.goto(f"{BASE}/studio/video?project={proj['id']}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(p) for p in files.values()])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 2", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=180000)
            media = {m["filename"]: m for m in page.request.get(f"{BASE}/api/v2/projects/{proj['id']}").json()["media"]}
            dead = media["dead_air.mp4"]["id"]
            clean = media["clean.mp4"]["id"]

            # a sequence with the dead-air clip from its 2 s point at 0 s (picture + linked sound)
            s = page.request.post(f"{BASE}/api/v2/projects/{proj['id']}/sequences", headers=hdr,
                                  data={"name": "Cut"}).json()
            sid = s["sequence"]["id"]
            doc = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()
            tl = doc["timeline"]
            common = {"media_id": dead, "link": "l_1", "start_us": 0, "in_us": 2 * SEC, "out_us": 20 * SEC,
                      "speed": 1, "effects": [], "transition_in": None}
            next(t for t in tl["tracks"] if t["id"] == "t_v1")["items"] = [
                {**common, "id": "c_v", "fit": "contain", "transform": {"scale": 1, "x": 0, "y": 0, "rotate": 0},
                 "crop": {"l": 0, "t": 0, "r": 0, "b": 0}, "opacity": 1}]
            next(t for t in tl["tracks"] if t["id"] == "t_a1")["items"] = [
                {**common, "id": "c_a", "gain_db": 0, "muted": False, "fade_in_us": 0, "fade_out_us": 0}]
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": doc["sequence"]["revision"], "timeline": tl,
                                       "reason": "manual", "label": "setup", "tab": "e2e"})
            assert r.ok, r.text()

            page.goto(f"{BASE}/studio/video?project={proj['id']}&seq={sid}")
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 2", timeout=15000)
            page.get_by_role("tab", name="Analyze").click()
            body = page.locator(".assist-body").inner_text()
            chk["analyze_tab_is_live_not_a_placeholder"] = ("not built yet" not in body
                                                           and page.get_by_role("button", name="Analyse", exact=True).count() == 1)

            # 1. Analyse the dead-air clip (selected on the timeline).
            page.locator(".tl-clip[data-clip=c_v]").click(position={"x": 30, "y": 15})
            page.get_by_role("button", name="Analyse", exact=True).click()
            page.wait_for_selector(".analysis-summary", timeout=120000)
            panel = page.locator(".analysis-panel").inner_text()
            results["panel_text"] = panel[:1500]
            chk["findings_shown_with_severity"] = ("Dead air" in panel and "Black picture" in panel
                                                   and page.locator(".finding.sev-major").count() >= 2)
            chk["measured_value_and_threshold_shown"] = "Measured" in panel and "threshold" in panel
            chk["confidence_is_called_heuristic"] = "Heuristic confidence" in panel and "not a probability" in panel
            chk["no_speech_claim_without_vad"] = ("Speech is not detected" in panel and "energy-based" in panel
                                                  and "Speech in" not in panel)
            chk["ran_on_preview_copy"] = "measured on the preview copy" in panel
            page.screenshot(path=str(OUT / "27-analysis-panel.png"))

            # 2. Findings on the timeline clip. Since the M5 UX corrections the marks are hidden
            #    until "Show analysis marks" is chosen (remembered per sequence, so also after reload).
            assert page.locator(".tl-clip .clip-mark").count() == 0
            page.get_by_role("button", name="Show analysis marks").click()
            page.wait_for_function("() => document.querySelectorAll('.tl-clip .clip-mark.sev-major').length >= 2")
            marks = page.evaluate("""() => [...document.querySelectorAll('.tl-clip[data-clip=c_v] .clip-mark.sev-major')]
                .map((m) => ({ left: parseFloat(m.style.left), width: parseFloat(m.style.width) }))""")
            results["marks"] = marks
            # dead air 8–11.5 s in the file = 6–9.5 s on the clip (in point 2 s) at 40 px/s → 240 px, 140 px wide
            chk["timeline_marks_at_mapped_time"] = any(abs(m["left"] - 240) <= 12 and abs(m["width"] - 140) <= 14 for m in marks)
            page.locator(".tl-panel").screenshot(path=str(OUT / "28-analysis-on-timeline.png"))

            # 3. A finding's time moves the playhead to that moment on the clip.
            dead_row = page.locator(".finding", has_text="Dead air")
            dead_row.locator(".range-chip").first.click()
            page.wait_for_timeout(300)
            tc = page.locator(".tl-toolbar .tl-timecode, .tl-tools .tl-timecode").first.inner_text()
            results["playhead_after_seek"] = tc
            chk["range_click_moves_playhead_on_clip"] = tc.startswith("0:00:06") or tc.startswith("00:00:06")

            # 4. The clean file (not on the timeline): Nothing to fix; a time seeks the Source viewer.
            page.keyboard.press("Escape")
            page.get_by_role("button", name="Select clean.mp4").click()
            page.get_by_role("button", name="Analyse", exact=True).click()
            page.wait_for_function("() => document.querySelector('.analysis-summary')?.textContent.includes('Nothing to fix')",
                                   timeout=120000)
            chk["clean_clip_nothing_to_fix"] = page.locator(".finding.sev-major, .finding.sev-minor").count() == 0
            chip = page.locator(".finding", has_text="pause").locator(".range-chip").first
            target = float(chip.inner_text().split("–")[0].split(":")[1]) + 60 * int(chip.inner_text().split(":")[0])
            chip.click()
            page.wait_for_timeout(800)
            src_t = page.evaluate("() => document.querySelector('.viewer-col video')?.currentTime ?? -1")
            results["source_seek"] = {"target": target, "currentTime": src_t}
            chk["range_click_seeks_source_viewer"] = abs(src_t - target) < 0.25
            page.screenshot(path=str(OUT / "29-analysis-clean.png"))

            # 5. Reload: cached result, no new job.
            jobs_before = len([j for j in page.request.get(f"{BASE}/api/v2/jobs").json()["jobs"] if j["type"] == "video.analyze"])
            page.reload()
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 2", timeout=15000)
            page.get_by_role("tab", name="Analyze").click()
            page.locator(".tl-clip[data-clip=c_v]").click(position={"x": 30, "y": 15})
            page.wait_for_selector(".analysis-summary", timeout=10000)
            jobs_after = len([j for j in page.request.get(f"{BASE}/api/v2/jobs").json()["jobs"] if j["type"] == "video.analyze"])
            chk["reload_shows_cached_result_without_a_job"] = (jobs_before == jobs_after == 2
                                                               and page.get_by_role("button", name="Analyse again").count() == 1)
            chk["marks_after_reload"] = page.locator(".tl-clip .clip-mark.sev-major").count() >= 2

            # 6. Another user: 404. Model Center lists Silero VAD.
            other = browser.new_context().new_page()
            register(other, "sam")
            r = other.request.get(f"{BASE}/api/v2/media/{dead}/video-analysis")
            chk["other_user_gets_404"] = r.status == 404
            other.context.close()
            page.goto(f"{BASE}/studio/models")
            page.wait_for_timeout(1500)
            mc = page.locator("body").inner_text()
            chk["model_center_lists_silero"] = "Silero VAD speech detector" in mc and "MIT" in mc
            page.screenshot(path=str(OUT / "30-model-center-silero.png"))
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except Exception:
            server.kill()
    results["passed"] = sum(1 for v in chk.values() if v)
    results["total"] = len(chk)
    (OUT / "e2e-m4-results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{results['passed']}/{results['total']}  console errors: {len(results['console_errors'])}")
    return 0 if all(chk.values()) and not results["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
