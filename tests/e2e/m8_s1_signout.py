"""
M8 S1: sign-out in a real browser, by keyboard only (not part of pytest).

/logout became a CSRF-protected POST in M8 S1. The two sign-out controls (the
user menu in the header and the Account card in Settings) are now buttons
that POST with the CSRF token. This suite checks, in the installed Microsoft
Edge, on a throwaway server:

  * the header menu: Tab to the user button, Enter opens the menu, Tab to
    "Sign out", Enter → /login, and /api/v2/me answers 401;
  * Settings: Tab to "Sign out", Enter → /login, and /api/v2/me answers 401;
  * a GET /logout (what a cross-site link would do) answers 405 and leaves the
    user signed in;
  * 0 browser console errors, 0 requests to other hosts from Studio pages.

Writes docs/screenshots/phase3/m8-s1-signout.json.
Usage:  .venv\\Scripts\\python tests\\e2e\\m8_s1_signout.py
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
PORT = 5081
BASE = f"http://127.0.0.1:{PORT}"


def wait_up(url, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url + "/login", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("server did not start")


def tab_to(page, name: str, limit: int = 60) -> bool:
    """Press Tab until the focused element's text is `name` (or, for name=None, the user menu button)."""
    for _ in range(limit):
        page.keyboard.press("Tab")
        hit = page.evaluate("""(name) => { const e = document.activeElement; if (!e) return false;
            return name === null ? e.getAttribute('aria-haspopup') === 'menu'
                                 : (e.innerText || '').trim() === name }""", name)
        if hit:
            return True
    return False


def main() -> int:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_e2e_m8s1_"))
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "external_requests": [], "checks": {}}
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(
                f"{page.url}: {m.text}"))
            page.on("request", lambda r: not r.url.startswith(("blob:", "data:"))
                    and (urlsplit(r.url).hostname or "") not in ("127.0.0.1", "localhost")
                    and "/studio" in page.url and results["external_requests"].append(r.url))

            def me_status():
                # through the context's cookies, not page fetch(): a deliberate 401 would be logged
                # to the page console and counted as a console error
                return page.request.get(f"{BASE}/api/v2/me").status

            def sign_in():
                page.goto(f"{BASE}/login")
                page.fill("input[name=identifier]", "sam"); page.fill("input[name=password]", "secret123")
                page.press("input[name=password]", "Enter")
                page.wait_for_url(f"{BASE}/studio**")

            page.goto(f"{BASE}/register")
            page.fill("input[name=username]", "sam"); page.fill("input[name=email]", "sam@example.test")
            page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
            page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(800)
            sign_in()

            # a GET to /logout (a link or image on another site) does not sign out
            r = page.request.get(f"{BASE}/logout", max_redirects=0)
            results["checks"]["get_logout_405"] = r.status == 405
            results["checks"]["still_signed_in_after_get"] = me_status() == 200

            # 1. the header user menu, keyboard only
            page.goto(f"{BASE}/studio"); page.wait_for_selector("[aria-haspopup=menu]")
            page.locator("body").focus()
            results["checks"]["menu_button_reached_by_tab"] = tab_to(page, None)
            page.keyboard.press("Enter")
            page.wait_for_selector("[role=menu]")
            results["checks"]["menu_sign_out_reached_by_tab"] = tab_to(page, "Sign out", 5)
            results["checks"]["menu_sign_out_is_a_button"] = page.evaluate(
                "() => document.activeElement.tagName === 'BUTTON' && "
                "document.activeElement.getAttribute('role') === 'menuitem'")
            page.screenshot(path=str(OUT / "m8-s1-signout-menu.png"))
            page.keyboard.press("Enter")
            page.wait_for_url(f"{BASE}/login**")
            results["checks"]["menu_sign_out_lands_on_login"] = urlsplit(page.url).path == "/login"
            results["checks"]["menu_sign_out_session_ended"] = me_status() == 401

            # 2. Settings → Account → Sign out, keyboard only
            sign_in()
            page.goto(f"{BASE}/studio/settings"); page.wait_for_selector("#account", state="attached")
            page.locator("body").focus()
            results["checks"]["settings_sign_out_reached_by_tab"] = tab_to(page, "Sign out", 120)
            results["checks"]["settings_sign_out_is_a_button"] = page.evaluate(
                "() => document.activeElement.tagName === 'BUTTON'")
            page.screenshot(path=str(OUT / "m8-s1-signout-settings.png"))
            page.keyboard.press("Enter")
            page.wait_for_url(f"{BASE}/login**")
            results["checks"]["settings_sign_out_lands_on_login"] = urlsplit(page.url).path == "/login"
            results["checks"]["settings_sign_out_session_ended"] = me_status() == 401
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            server.kill()
    ok = all(results["checks"].values()) and not results["console_errors"] and not results["external_requests"]
    results["ok"] = ok
    (OUT / "m8-s1-signout.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
