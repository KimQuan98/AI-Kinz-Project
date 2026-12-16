"""
M8 S7, S7-F3 review correction 1: one version-numbering rule in Image Studio. Written before the fix.

The rule: a version's number is its place, by creation, among every version of the image that is not deleted for
good (live and removed). Removing a version does not renumber the others, and restoring it brings back its number.
The strip, the selected-version display ("Showing", the stage bar, the version panel), the comparison label, the
"Removed versions" list and the restore announcement all use it.

Real Edge, the real server and job worker, a generated image only. Not part of pytest.
Set-up (API): an image project, one image, three versions made by the job worker one after another, labelled
"One", "Two" and "Three" (V1, V2, V3); V1 then V2 removed (DELETE /api/v2/versions/<id>).

  N1  with V1 and V2 removed, the strip shows Original and V3 (not V1).
  N2  V3 selected: "Showing", the stage bar and the version panel say Version 3 · Three / Version 3, and
      "Compare with original" labels it "Version 3".
  N3  "Removed versions (2)" lists "V2 · Two" then "V1 · One" (newest removal first), buttons "Restore V2", "Restore V1".
  N4  Restore V2: "Restored “V2 · Two”." is said in the polite live region; the strip shows Original, V2, V3;
      V2 is selected and shown as "Version 2 · Two"; the removed list keeps only "V1 · One" with "Restore V1".
  and: 0 console errors.

Writes docs/screenshots/phase3/e2e-m8-s7-version-numbering-results.json.
Usage:  .venv\\Scripts\\python tests\\e2e\\m8_s7_version_numbering.py [--headed]
"""
import argparse
import json
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import phase3_m8_keyboard_a11y as s6  # noqa: E402  (helpers only; its main() is not run)
from m8_s7_version_restore_keyboard import PLAN, make_photo  # noqa: E402

ROOT, OUT, BASE = s6.ROOT, s6.OUT, s6.BASE
RESULTS = OUT / "e2e-m8-s7-version-numbering-results.json"

STATE = """() => {
  const txt = (s) => { const el = document.querySelector(s); return el ? el.textContent.trim() : null }
  const dd = [...document.querySelectorAll('dt')].find((d) => d.textContent.trim() === 'Showing')
  return {
    strip: [...document.querySelectorAll('.versions [role=option]')].map((o) => o.textContent.trim()),
    selected: [...document.querySelectorAll('.versions [role=option][aria-selected=true]')].map((o) => o.textContent.trim()),
    showing: dd && dd.nextElementSibling ? dd.nextElementSibling.textContent.trim() : null,
    stage_bar: txt('.stage-bar .small.muted'),
    panel: txt('.version-panel-head strong'),
    removed_rows: [...document.querySelectorAll('.removed-versions li .removed-name')].map((s) => s.textContent.trim()),
    removed_buttons: [...document.querySelectorAll('.removed-versions li button')].map((b) => b.getAttribute('aria-label')),
    toggle: txt('.removed-versions .removed-toggle'),
  } }"""


def run(pw, tmp, results, headed):
    chk, notes = results["checks"], results["notes"]
    browser = pw.chromium.launch(channel="msedge", headless=not headed)
    results["browser"] = browser.version
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    page = ctx.new_page()
    page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
    page.on("response", lambda r: r.status >= 400 and results.setdefault("http_errors", []).append([r.status, r.url]))

    # ── set-up: three versions, V1 and V2 removed ──
    hdr = s6.register(page, "nadia")
    proj = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Quay", "kind": "image"}).json()["project"]
    page.goto(f"{BASE}/studio/image?project={proj['id']}")
    page.wait_for_selector("input[type=file]", state="attached")
    page.set_input_files("input[type=file]", str(make_photo(tmp)))
    page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 1", timeout=60000)
    orig = page.request.get(f"{BASE}/api/v2/projects/{proj['id']}").json()["media"][0]
    vs = []
    for n, label in enumerate(("One", "Two", "Three"), 1):
        r = page.request.post(f"{BASE}/api/v2/media/{orig['id']}/edits", headers=hdr, data={"plan": PLAN, "label": label})
        assert r.status == 202, (label, r.status)
        t0 = time.time()
        while time.time() - t0 < 180:
            vs = page.request.get(f"{BASE}/api/v2/media/{orig['id']}/versions").json()["versions"]
            if len(vs) == n:
                break
            time.sleep(0.5)
        time.sleep(1.1)                      # distinct creation times
    notes["made"] = [[v["id"], v["label"], v["created_at"]] for v in vs]
    assert [v["label"] for v in vs] == ["One", "Two", "Three"], notes["made"]
    by = {v["label"]: v for v in vs}
    for label in ("One", "Two"):
        r = page.request.delete(f"{BASE}/api/v2/versions/{by[label]['id']}", headers=hdr)
        assert r.status == 200, (label, r.status)
        time.sleep(1.1)                      # distinct removal times
    page.reload(); page.wait_for_load_state("networkidle")
    page.locator(".rail-list .thumb").first.click()
    page.wait_for_selector(".versions [role=option] >> nth=1", timeout=30000)
    page.wait_for_timeout(500)

    # N1, N2
    page.locator(".versions [role=option]").nth(1).click()
    page.wait_for_timeout(500)
    n1 = page.evaluate(STATE)
    notes["N1_N2_state"] = n1
    chk["N1_strip_keeps_V3_after_V1_and_V2_removed"] = n1["strip"] == ["Original", "V3"]
    page.get_by_role("button", name="Compare with original").click()
    page.wait_for_timeout(500)
    compare = page.evaluate("() => [...document.querySelectorAll('.compare-tag, figcaption')].map((e) => e.textContent.trim())")
    notes["N2_compare_labels"] = compare
    page.get_by_role("button", name="Compare with original").click()
    page.wait_for_timeout(300)
    chk["N2_selected_display_and_compare_say_version_3"] = (
        n1["selected"] == ["V3"] and n1["showing"] == "Version 3 · Three" and n1["panel"] == "Version 3"
        and (n1["stage_bar"] or "").endswith("· Version 3 · Three") and "Version 3" in compare and len(compare) >= 2)

    # N3
    page.locator(".removed-versions .removed-toggle").click()
    page.wait_for_timeout(300)
    n3 = page.evaluate(STATE)
    notes["N3_state"] = n3
    chk["N3_removed_list_numbers_V2_and_V1"] = (
        (n3["toggle"] or "").startswith("Removed versions (2)") and n3["removed_rows"] == ["V2 · Two", "V1 · One"]
        and n3["removed_buttons"] == ["Restore V2", "Restore V1"])

    # N4
    page.evaluate(s6.LIVE)
    n = len(s6.live(page))
    page.get_by_role("button", name="Restore V2").click()
    page.wait_for_function("() => document.querySelectorAll('.versions [role=option]').length === 3", timeout=15000)
    page.wait_for_timeout(800)
    n4 = page.evaluate(STATE)
    n4["said"] = s6.said_since_by_region(page, n)
    n4["api_versions"] = [v["label"] for v in page.request.get(f"{BASE}/api/v2/media/{orig['id']}/versions").json()["versions"]]
    notes["N4_state"] = n4
    page.screenshot(path=str(tmp / "numbering-after-restore.png"))
    chk["N4_restore_V2_strip_display_list_and_announcement_agree"] = (
        n4["api_versions"] == ["Two", "Three"] and n4["strip"] == ["Original", "V2", "V3"] and n4["selected"] == ["V2"]
        and n4["showing"] == "Version 2 · Two" and n4["panel"] == "Version 2"
        and n4["removed_rows"] == ["V1 · One"] and n4["removed_buttons"] == ["Restore V1"]
        and ["polite", "Restored “V2 · Two”."] in n4["said"])
    browser.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "frontend", "studio_api", "web_server.py"],
                                cwd=ROOT, capture_output=True, text=True).stdout.strip())
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_s7f3_num_"))
    results = {"commit": commit, "app_code_dirty": dirty, "machine": platform.platform(),
               "python": platform.python_version(), "console_errors": [], "checks": {}, "notes": {}}
    server = s6.start_server(tmp)
    t0 = time.time()
    try:
        with sync_playwright() as pw:
            run(pw, tmp, results, a.headed)
    except Exception as e:                                           # a crash is a failure, recorded
        results["checks"]["completed"] = False
        results["error"] = f"{type(e).__name__}: {e}"
    finally:
        s6.stop_server(server)
    results["seconds"] = round(time.time() - t0, 1)
    chk = results["checks"]
    results["passed"] = sum(1 for v in chk.values() if v)
    results["total"] = len(chk)
    RESULTS.write_text(json.dumps(results, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    if results.get("error"):
        print("ERROR", results["error"])
    print(f"{results['passed']}/{results['total']}  console errors: {len(results['console_errors'])}  "
          f"{results['seconds']} s  data: {tmp}")
    return 0 if all(chk.values()) and not results["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
