"""
M8 S7, S7-F3: keyboard and accessibility of "Removed versions" in Image Studio (the S6 standard, K4, K5, K7, K8).
Written before the implementation, with the owner's approval of the S7-F3 proposal. Real Edge, the real server and
job worker, a generated image only. Not part of pytest. The S6 suite (phase3_m8_keyboard_a11y.py) is not changed:
its helpers are imported from it.

Set-up (pointer and API allowed): an image project, one uploaded image, one version V1 made by the job worker
(exposure +0.6), and V1 removed with the version panel's Remove dialog (its text is recorded).

Then keyboard only (a pointer call from the test raises; the page counts trusted pointer events, none allowed):
  KR1  Tab reaches the "Removed versions (1)" toggle; it is a button with aria-expanded="false"; Enter opens it
       (aria-expanded="true") and the list shows "V1 · <label>" with a "Restore V1" button; the focus stays on
       the toggle.
  KR2  with the list open: axe-core 0 serious and 0 critical; every interactive element named; the Tab walk of the
       page shows a focus ring at every stop, none cut off (K4, K5, K7).
  KR3  Tab to "Restore V1", Enter: V1 is back in the strip and shown (aria-selected), the focus is on it (not lost
       to the page), and "Restored “V1 · <label>”." is said in a polite live region that was already in the page
       (K8: a region inserted with its text does not count). The disclosure is gone (nothing left to restore).
  KR4  the Remove dialog says the version can be restored from "Removed versions".
  and: 0 console errors, 0 trusted pointer events in the keyboard part.

Writes docs/screenshots/phase3/e2e-m8-s7-version-restore-keyboard-results.json.
Usage:  .venv\\Scripts\\python tests\\e2e\\m8_s7_version_restore_keyboard.py [--headed]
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

ROOT, OUT, BASE = s6.ROOT, s6.OUT, s6.BASE
PLAN = {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 0.6}}]}
RESULTS = OUT / "e2e-m8-s7-version-restore-keyboard-results.json"


def make_photo(tmp: Path) -> Path:
    from PIL import Image
    import numpy as np
    rng = np.random.default_rng(7)
    y, x = np.mgrid[0:600, 0:800]
    arr = np.stack([(x * 255 // 800), (y * 255 // 600), ((x + y) * 255 // 1400)], -1).astype("uint8")
    arr = np.clip(arr.astype(int) + rng.integers(-12, 12, arr.shape), 0, 255).astype("uint8")
    p = tmp / "harbour.png"
    Image.fromarray(arr).save(p)
    return p


def run(pw, tmp, results, headed):
    chk, notes = results["checks"], results["notes"]
    browser = pw.chromium.launch(channel="msedge", headless=not headed)
    results["browser"] = browser.version
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    page = ctx.new_page()
    page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
    page.on("response", lambda r: r.status >= 400 and results.setdefault("http_errors", []).append([r.status, r.url]))
    cdp = ctx.new_cdp_session(page)
    cdp.send("Accessibility.enable"); cdp.send("DOM.enable")

    # ── set-up ──
    hdr = s6.register(page, "rowan")
    proj = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Harbour", "kind": "image"}).json()["project"]
    page.goto(f"{BASE}/studio/image?project={proj['id']}")
    page.wait_for_selector("input[type=file]", state="attached")
    page.set_input_files("input[type=file]", str(make_photo(tmp)))
    page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 1", timeout=60000)
    orig = page.request.get(f"{BASE}/api/v2/projects/{proj['id']}").json()["media"][0]
    r = page.request.post(f"{BASE}/api/v2/media/{orig['id']}/edits", headers=hdr, data={"plan": PLAN, "label": "Brighter"})
    notes["edit_started"] = r.status
    t0 = time.time()
    while time.time() - t0 < 180:
        vs = page.request.get(f"{BASE}/api/v2/media/{orig['id']}/versions").json()["versions"]
        if vs:
            break
        time.sleep(0.5)
    notes["version_made"] = [v["label"] for v in vs]
    page.reload(); page.wait_for_load_state("networkidle")
    page.locator(".rail-list .thumb").first.click()
    page.wait_for_selector("role=option[name=/^V1/]", timeout=30000)
    page.get_by_role("option", name="V1").click()
    page.locator(".version-actions").get_by_role("button", name="Remove").click()
    dlg = page.get_by_role("dialog")
    notes["remove_dialog_text"] = dlg.inner_text()
    dlg.get_by_role("button", name="Remove").click()
    page.wait_for_function("() => ![...document.querySelectorAll('[role=option]')].some(o => /^V1/.test(o.textContent.trim()))",
                           timeout=15000)
    page.wait_for_timeout(500)
    chk["KR4_remove_dialog_names_removed_versions"] = "You can restore it from “Removed versions”." in notes["remove_dialog_text"]

    # ── keyboard only ──
    page.evaluate(s6.POINTER_COUNT)
    page.evaluate(s6.LIVE)
    s6.guard_mouse(page, True)
    try:
        page.evaluate("() => document.activeElement && document.activeElement.blur()")
        kr1 = {}
        try:
            s6.tab_to(page, "el.textContent.trim().startsWith('Removed versions')", limit=200)
            kr1["toggle"] = page.evaluate("""() => { const el = document.activeElement
              return { tag: el.tagName, role: el.getAttribute('role'), text: el.textContent.trim(),
                       expanded: el.getAttribute('aria-expanded') } }""")
            page.keyboard.press("Enter"); page.wait_for_timeout(300)
            kr1["after_enter"] = page.evaluate("""() => { const el = document.activeElement
              return { text: el.textContent.trim(), expanded: el.getAttribute('aria-expanded'),
                       rows: [...document.querySelectorAll('.removed-versions li')].map((li) => li.textContent.trim()),
                       restore: [...document.querySelectorAll('.removed-versions li button')].map((b) => b.getAttribute('aria-label')) } }""")
        except Exception as exc:
            kr1["exception"] = f"{type(exc).__name__}: {str(exc)[:400]}"
        notes["KR1"] = kr1
        t, a = kr1.get("toggle") or {}, kr1.get("after_enter") or {}
        chk["KR1_toggle_is_a_button_that_opens_by_keyboard"] = (
            t.get("tag") == "BUTTON" and t.get("text", "").startswith("Removed versions (1)") and t.get("expanded") == "false"
            and a.get("expanded") == "true" and a.get("text", "").startswith("Removed versions (1)")
            and len(a.get("rows", [])) == 1 and a["rows"][0].startswith("V1 · Brighter") and a.get("restore") == ["Restore V1"])

        kr2 = {}
        if a.get("expanded") == "true":
            s6.settle(page)
            axe_r = {}
            kr2["blocking"] = s6.axe(page, "Image Studio: Removed versions open", axe_r)
            kr2["axe"] = axe_r
            kr2["names"] = s6.names_check(page, cdp)
            kr2["focus"] = s6.focus_walk(page)
        notes["KR2"] = kr2
        chk["KR2_axe_names_and_focus_rings_with_the_list_open"] = bool(kr2) and not kr2["blocking"] and \
            not kr2["names"]["missing_name"] and not kr2["names"]["icon_only_without_aria_label"] and \
            kr2["focus"]["stops"] > 0 and not kr2["focus"]["bad"]

        kr3 = {}
        try:
            n = len(s6.live(page))
            s6.tab_to(page, "el.getAttribute('aria-label') === 'Restore V1'", limit=400)
            page.keyboard.press("Enter")
            page.wait_for_selector("role=option[name=/^V1/]", timeout=15000)
            page.wait_for_timeout(800)
            kr3["focus"] = page.evaluate("""() => { const el = document.activeElement
              return { role: el.getAttribute('role'), selected: el.getAttribute('aria-selected'), text: el.textContent.trim() } }""")
            kr3["said"] = s6.said_since_by_region(page, n)
            kr3["inserted"] = page.evaluate("() => window.__inserted.slice()")
            kr3["disclosure_left"] = page.locator(".removed-versions").count()
            kr3["versions"] = [v["label"] for v in page.request.get(f"{BASE}/api/v2/media/{orig['id']}/versions").json()["versions"]]
        except Exception as exc:
            kr3["exception"] = f"{type(exc).__name__}: {str(exc)[:400]}"
        notes["KR3"] = kr3
        f = kr3.get("focus") or {}
        chk["KR3_restore_by_keyboard_focus_kept_and_announced_politely"] = (
            kr3.get("versions") == ["Brighter"] and f.get("role") == "option" and f.get("selected") == "true"
            and f.get("text", "").startswith("V1") and kr3.get("disclosure_left") == 0
            and ["polite", "Restored “V1 · Brighter”."] in kr3.get("said", []))
    finally:
        s6.guard_mouse(page, False)
    notes["trusted_pointer_events"] = page.evaluate("() => window.__ptr.slice()")
    chk["KR_no_pointer_events_in_the_keyboard_part"] = notes["trusted_pointer_events"] == []
    page.screenshot(path=str(tmp / "kr-after-restore.png"))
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
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_s7f3_kb_"))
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
