"""
Phase 3 / M5 UX corrections in a real browser with the real worker (not part of pytest).

  1. Analyse a long video → Cancel analysis while it is processing → "Cancelling…",
     then a cancelled status, nothing stored → Analyse again completes
  2. Clear analysis (with a confirmation) → findings and timeline marks gone →
     page reload → still cleared; the file, its preview copy and plans are kept
  3. Timeline marks are hidden by default; "Show analysis marks" draws them
  4. "Hide analysis marks" removes them; the findings stay in the Analyze tab;
     the setting is remembered per sequence (reload; another sequence differs)
  5. With marks shown, dragging or trimming a clip draws no marks on it while the
     pointer is down; after release they return (and stay hidden when hidden).
     Auto Edit plan shading is the same with marks shown or hidden.
  6. Auto Edit starts the analysis it needs → that analysis is cancelled from
     the Analyze tab → Auto Edit reports it, makes no plan, and Plan works again
  + another user cannot clear the analysis (404); 0 console errors

Writes screenshots 37–41 + e2e-m5-ux-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m5_ux_flow.py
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
PORT = 5068
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
MARKS = "document.querySelectorAll('.tl-clip .clip-mark').length"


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
    page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/")
    token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
    return {"X-CSRFToken": token, "Origin": BASE}


def av(mid, a, b, link="l_1"):
    v = {"id": "c_v", "media_id": mid, "link": link, "start_us": 0, "in_us": int(a * S), "out_us": int(b * S), "speed": 1}
    return {"t_v1": [v], "t_a1": [{**v, "id": "c_a"}]}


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


def open_seq(page, pid, sid):
    page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
    page.wait_for_selector(".tl-clip[data-clip=c_v]", timeout=30000)


def analyze_tab(page):
    page.get_by_role("tab", name="Analyze").click()
    page.locator(".tl-clip[data-clip=c_v]").click(position={"x": 60, "y": 15})
    page.wait_for_selector(".analysis-panel")


def state(page, mid):
    return page.request.get(f"{BASE}/api/v2/media/{mid}/video-analysis").json()


def wait_job(page, mid, statuses, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        j = state(page, mid)["job"]
        if j and j["status"] in statuses:
            return j
        time.sleep(0.1)
    raise RuntimeError(f"job never reached {statuses}")


def clip_marks(page, cid):
    return page.locator(f".tl-clip[data-clip={cid}] .clip-mark").count()


def main() -> int:
    import videolib
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m5ux_"))
    dead = videolib.build("dead_air", tmp)
    longs = []
    for k, f in enumerate((300, 520)):         # two different 10-minute files: analysis runs for several seconds
        p = tmp / f"long{k + 1}.mp4"
        videolib.ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=600", "-f", "lavfi", "-i", f"sine=f={f}:d=600",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p))
        longs.append(p)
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
            hdr = register(page, "rosa")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Analyse controls", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(dead), *map(str, longs)])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 3", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
            media = {m["filename"]: m["id"] for m in page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]}
            D, L1, L2 = media["dead_air.mp4"], media["long1.mp4"], media["long2.mp4"]
            dead_seq = make_seq(page, hdr, pid, "Dead air", av(D, 2, 20))
            long_seq = make_seq(page, hdr, pid, "Long", av(L1, 0, 600))
            wait_seq = make_seq(page, hdr, pid, "Wait", av(L2, 0, 600))

            # ── 1. Cancel while processing, then analyse again ──
            open_seq(page, pid, long_seq)
            analyze_tab(page)
            page.get_by_role("button", name="Analyse", exact=True).click()
            page.wait_for_selector("button:has-text('Cancel analysis')", timeout=15000)
            j = wait_job(page, L1, ("processing",))
            chk["cancel_button_shown_with_progress"] = page.locator(".analysis-running").count() == 1
            page.get_by_role("button", name="Cancel analysis").click()
            cancelling = page.evaluate("() => document.querySelector('.analysis-running')?.textContent ?? ''")
            results["cancelling_text"] = cancelling
            chk["cancelling_state_shown"] = "Cancelling" in cancelling
            page.wait_for_selector(".analysis-cancelled", timeout=60000)
            st = state(page, L1)
            chk["cancelled_while_processing_nothing_stored"] = (j["status"] == "processing" and st["job"]["id"] == j["id"]
                and st["job"]["status"] == "cancelled" and st["analysis"] is None)
            text = page.locator(".analysis-panel").inner_text()
            chk["cancelled_status_and_analyse_offered"] = ("Analysis cancelled" in text
                and page.get_by_role("button", name="Analyse", exact=True).is_enabled())
            page.screenshot(path=str(OUT / "37-analysis-cancelled.png"))
            page.get_by_role("button", name="Analyse", exact=True).click()
            page.wait_for_selector(".analysis-summary", timeout=180000)
            chk["analyse_again_completes"] = state(page, L1)["job"]["status"] == "completed" and state(page, L1)["analysis"] is not None

            # ── 3. Marks hidden by default; Show draws them ──
            open_seq(page, pid, dead_seq)
            analyze_tab(page)
            page.get_by_role("button", name="Analyse", exact=True).click()
            page.wait_for_selector(".analysis-summary", timeout=120000)
            page.wait_for_timeout(300)
            chk["marks_hidden_by_default"] = (page.evaluate(MARKS) == 0
                and page.get_by_role("button", name="Show analysis marks").count() == 1)
            rev0 = page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}").json()["sequence"]["revision"]
            page.get_by_role("button", name="Show analysis marks").click()
            page.wait_for_function(f"() => {MARKS} >= 2")
            chk["show_toggle_draws_marks"] = (page.locator(".tl-clip .clip-mark.sev-major").count() >= 2
                and page.get_by_role("button", name="Hide analysis marks").get_attribute("aria-pressed") == "true")
            page.locator(".tl-panel").screenshot(path=str(OUT / "38-analysis-marks-shown.png"))

            # ── 4. Hide: marks gone, findings kept; remembered per sequence, no revision ──
            page.get_by_role("button", name="Hide analysis marks").click()
            page.wait_for_timeout(200)
            chk["hide_toggle_keeps_findings"] = (page.evaluate(MARKS) == 0 and page.locator(".finding").count() > 0
                and state(page, D)["analysis"] is not None)
            page.get_by_role("button", name="Show analysis marks").click()
            page.reload()
            page.wait_for_selector(".tl-clip[data-clip=c_v]", timeout=30000)
            page.wait_for_function(f"() => {MARKS} >= 2", timeout=15000)
            shown_after_reload = page.get_by_role("button", name="Hide analysis marks").count() == 1
            open_seq(page, pid, long_seq)
            other_seq_hidden = page.get_by_role("button", name="Show analysis marks").count() == 1 and page.evaluate(MARKS) == 0
            rev1 = page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}").json()["sequence"]["revision"]
            chk["setting_remembered_per_sequence_without_revision"] = shown_after_reload and other_seq_hidden and rev0 == rev1

            # ── 5. Drag and trim: no marks on the dragged clip; back after release ──
            open_seq(page, pid, dead_seq)
            page.wait_for_function(f"() => {MARKS} >= 2", timeout=15000)
            box = page.locator(".tl-clip[data-clip=c_v]").bounding_box()
            x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            page.mouse.move(x, y); page.mouse.down()
            for k in range(1, 6):
                page.mouse.move(x + 20 * k, y)
                page.wait_for_timeout(30)
            during = {"c_v": clip_marks(page, "c_v"), "c_a": clip_marks(page, "c_a")}
            page.locator(".tl-panel").screenshot(path=str(OUT / "39-drag-without-marks.png"))
            page.mouse.up()
            page.wait_for_function(f"() => document.querySelectorAll('.tl-clip[data-clip=c_v] .clip-mark').length >= 1", timeout=10000)
            page.wait_for_timeout(2500)                        # autosave
            moved_start = next(t for t in page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}").json()["timeline"]["tracks"]
                               if t["id"] == "t_v1")["items"][0]["start_us"]
            results["drag"] = {"during": during, "moved_start_us": moved_start}
            chk["no_marks_while_dragging"] = during == {"c_v": 0, "c_a": 0} and moved_start > 0
            chk["marks_return_after_release_when_shown"] = clip_marks(page, "c_v") >= 1
            # trim the right edge with marks shown
            box = page.locator(".tl-clip[data-clip=c_v]").bounding_box()
            ex, ey = box["x"] + box["width"] - 2, box["y"] + box["height"] / 2
            page.mouse.move(ex, ey); page.mouse.down()
            for k in range(1, 5):
                page.mouse.move(ex - 15 * k, ey)
                page.wait_for_timeout(30)
            trim_during = clip_marks(page, "c_v")
            page.mouse.up()
            page.wait_for_function(f"() => document.querySelectorAll('.tl-clip[data-clip=c_v] .clip-mark').length >= 1", timeout=10000)
            chk["no_marks_while_trimming"] = trim_during == 0
            # hidden: none during or after a drag
            page.get_by_role("button", name="Hide analysis marks").click()
            box = page.locator(".tl-clip[data-clip=c_v]").bounding_box()
            x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            page.mouse.move(x, y); page.mouse.down()
            for k in range(1, 4):
                page.mouse.move(x - 20 * k, y)
                page.wait_for_timeout(30)
            hidden_during = page.evaluate(MARKS)
            page.mouse.up()
            page.wait_for_timeout(500)
            chk["hidden_marks_stay_hidden_after_drop"] = hidden_during == 0 and page.evaluate(MARKS) == 0
            page.wait_for_timeout(2500)                        # autosave
            # Auto Edit plan shading is the same with the marks hidden or shown
            page.get_by_role("tab", name="Auto Edit").click()
            page.wait_for_selector(".auto-edit")
            page.locator(".ae-goal", has_text="Remove silences").locator("input").check()
            page.get_by_role("button", name="Plan", exact=True).click()
            page.wait_for_function("() => document.querySelector('.ae-plan') && !document.querySelector('.auto-edit .spin')",
                                   timeout=120000)
            page.wait_for_timeout(400)
            shade_hidden = page.locator(".tl-plan-cut").count()
            page.get_by_role("button", name="Show analysis marks").click()
            page.wait_for_timeout(300)
            shade_shown = page.locator(".tl-plan-cut").count()
            results["plan_shading"] = {"marks_hidden": shade_hidden, "marks_shown": shade_shown}
            chk["plan_shading_unaffected_by_marks"] = shade_hidden > 0 and shade_hidden == shade_shown and page.evaluate(MARKS) >= 2
            plans_before = [(p["id"], p["status"]) for p in
                            page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}/plans").json()["plans"]]

            # ── 2. Clear analysis → reload → still cleared; nothing else removed ──
            analyze_tab(page)
            page.get_by_role("button", name="Clear analysis").click()
            dialog = page.locator(".dialog, [role=dialog]").first.inner_text()
            results["clear_dialog"] = dialog
            chk["clear_confirmation_explains"] = ("original video is not touched" in dialog
                                                  and "Analyse again" in dialog)
            page.screenshot(path=str(OUT / "40-clear-analysis-confirm.png"))
            page.locator(".dialog-actions").get_by_role("button", name="Clear analysis").click()
            page.wait_for_function("() => !document.querySelector('.analysis-summary')", timeout=10000)
            chk["clear_removes_findings_and_marks"] = (page.locator(".finding").count() == 0 and page.evaluate(MARKS) == 0
                and page.get_by_role("button", name="Analyse", exact=True).count() == 1)
            page.reload()
            page.wait_for_selector(".tl-clip[data-clip=c_v]", timeout=30000)
            analyze_tab(page)
            page.wait_for_timeout(1000)
            plans_after = [(p["id"], p["status"]) for p in
                           page.request.get(f"{BASE}/api/v2/sequences/{dead_seq}/plans").json()["plans"]]
            chk["cleared_after_reload"] = (state(page, D)["analysis"] is None and page.locator(".analysis-summary").count() == 0
                and page.evaluate(MARKS) == 0)
            chk["clear_keeps_file_preview_and_plans"] = (
                page.request.get(f"{BASE}/api/v2/media/{D}/file").status == 200
                and page.request.get(f"{BASE}/api/v2/media/{D}/derivatives/proxy").status in (200, 206)
                and plans_after == plans_before and len(plans_before) == 1)

            # ── 6. Auto Edit: the analysis it waits for is cancelled → reported, no plan, retry works ──
            open_seq(page, pid, wait_seq)
            page.get_by_role("tab", name="Auto Edit").click()
            page.wait_for_selector(".auto-edit")
            page.locator(".ae-goal", has_text="Remove silences").locator("input").check()
            page.get_by_role("button", name="Plan", exact=True).click()
            page.wait_for_function("() => document.querySelector('.auto-edit')?.textContent.includes('first…')", timeout=15000)
            j = wait_job(page, L2, ("processing",))
            analyze_tab(page)
            same_job_shown = page.get_by_role("button", name="Cancel analysis").count() == 1
            page.get_by_role("button", name="Cancel analysis").click()
            page.wait_for_selector(".analysis-cancelled", timeout=60000)
            page.get_by_role("tab", name="Auto Edit").click()
            page.wait_for_function("() => document.querySelector('.auto-edit .form-error')", timeout=10000)
            ae_text = page.locator(".auto-edit").inner_text()
            results["auto_edit_after_cancel"] = ae_text[:600]
            page.locator(".auto-edit .form-error").scroll_into_view_if_needed()
            page.screenshot(path=str(OUT / "41-auto-edit-analysis-cancelled.png"))
            no_plan = page.request.get(f"{BASE}/api/v2/sequences/{wait_seq}/plans").json()["plans"] == []
            chk["auto_edit_reports_cancellation_not_stuck"] = (same_job_shown and "was cancelled" in ae_text
                and "No plan was made" in ae_text and "first…" not in ae_text and no_plan
                and state(page, L2)["job"]["id"] == j["id"])
            plan_btn = page.get_by_role("button", name="Plan", exact=True)
            plan_enabled = plan_btn.is_enabled()
            plan_btn.click()
            page.wait_for_function("() => document.querySelector('.ae-plan') && !document.querySelector('.auto-edit .spin')",
                                   timeout=240000)
            plans = page.request.get(f"{BASE}/api/v2/sequences/{wait_seq}/plans").json()["plans"]
            chk["auto_edit_retry_plans_after_new_analysis"] = (plan_enabled and len(plans) == 1
                and state(page, L2)["job"]["status"] == "completed" and state(page, L2)["analysis"] is not None)

            # ── Another user cannot clear ──
            other = browser.new_context().new_page()
            ohdr = register(other, "ivan")
            chk["other_user_cannot_clear"] = (other.request.delete(f"{BASE}/api/v2/media/{L1}/video-analysis",
                                                                   headers=ohdr).status == 404
                                              and state(page, L1)["analysis"] is not None)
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
    (OUT / "e2e-m5-ux-results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{results['passed']}/{results['total']}  console errors: {len(results['console_errors'])}")
    return 0 if all(chk.values()) and not results["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
