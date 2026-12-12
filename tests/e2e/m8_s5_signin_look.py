"""
The sign-in pages look the same with local Bootstrap as with the CDN (M8 S5, Q-S5-1).

Starts two servers: one from a git worktree of the commit before the change
(Bootstrap from cdn.jsdelivr.net) and one from this working tree (Bootstrap
from /static/vendor/). For /login, /register and /forgot-password it records
every request, waits for the icon font, takes a full-page screenshot in each,
and compares them pixel by pixel.

Pass: the new pages make no request to another host, the icon font is loaded,
and every screenshot is pixel-identical to the CDN one.

The "before" server needs internet access (it is the CDN version).
Writes docs/screenshots/phase3/m8-s5-signin-look-results.json and
m8-s5-signin-{login,register,forgot-password}.png (the local version).

Usage: .venv\\Scripts\\python tests\\e2e\\m8_s5_signin_look.py [--before 4ce409b]
"""
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PAGES = ["/login", "/register", "/forgot-password"]
PORTS = {"before": 5091, "after": 5092}


def wait_up(base: str) -> None:
    for _ in range(120):
        try:
            urllib.request.urlopen(base + "/login", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError(f"server at {base} did not start")


def start(root: Path, port: int, tmp: Path):
    d = tmp / f"run{port}"
    env = {**os.environ, "AIKINZ_PORT": str(port), "AIKINZ_DATA_DIR": str(d / "data"),
           "AIKINZ_USERS_DB": str(d / "users.db"), "AIKINZ_UPLOAD_DIR": str(d / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(d / "output"), "AIKINZ_GEN_DIR": str(d / "gen")}
    d.mkdir(parents=True)
    return subprocess.Popen([sys.executable, str(root / "web_server.py")], cwd=str(root), env=env,
                            stdout=open(d / "server.log", "w"), stderr=subprocess.STDOUT)


def shoot(browser, base: str, path: str):
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, reduced_motion="reduce",
                              device_scale_factor=1)
    page = ctx.new_page()
    requests, errors, failed = [], [], []
    page.on("request", lambda r: requests.append(r.url))
    page.on("requestfailed", lambda r: failed.append(r.url))
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.goto(base + path, wait_until="networkidle")
    page.evaluate("document.fonts.ready")
    font = page.evaluate("""() => { const i = document.querySelector('.bi');
        if (!i) return {icons: 0};
        return {icons: document.querySelectorAll('.bi').length,
                loaded: document.fonts.check('16px "bootstrap-icons"'),
                family: getComputedStyle(i, '::before').fontFamily}; }""")
    # The pages fade in; wait for any transition/animation to finish.
    page.wait_for_timeout(1500)
    png = page.screenshot(full_page=True, animations="disabled")
    ctx.close()
    host = urlparse(base).netloc
    foreign = sorted({u for u in requests if urlparse(u).netloc not in (host, "")
                      and not u.startswith("data:")})
    return png, {"requests": len(requests), "foreign": foreign, "failed": failed,
                 "console_errors": errors, "font": font}


def compare(a: bytes, b: bytes):
    from PIL import Image, ImageChops
    ia, ib = Image.open(io.BytesIO(a)).convert("RGB"), Image.open(io.BytesIO(b)).convert("RGB")
    if ia.size != ib.size:
        return {"same_size": False, "size_before": ia.size, "size_after": ib.size}
    diff = ImageChops.difference(ia, ib)
    r, g, b = diff.split()
    m = ImageChops.lighter(ImageChops.lighter(r, g), b)   # per-pixel max channel difference
    n = sum(m.histogram()[1:])
    return {"same_size": True, "size": list(ia.size), "differing_pixels": n, "bbox": diff.getbbox()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", default="4ce409b")
    args = ap.parse_args()
    from playwright.sync_api import sync_playwright
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_signin_"))
    wt = tmp / "before"
    subprocess.run(["git", "worktree", "add", "--detach", str(wt), args.before], cwd=str(ROOT),
                   check=True, capture_output=True)
    servers = []
    res = {"before": args.before, "pages": {}, "checks": {}}
    try:
        servers.append(start(wt, PORTS["before"], tmp))
        servers.append(start(ROOT, PORTS["after"], tmp))
        for p in PORTS.values():
            wait_up(f"http://127.0.0.1:{p}")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            res["browser"] = browser.version
            for path in PAGES:
                pb, rb = shoot(browser, f"http://127.0.0.1:{PORTS['before']}", path)
                pa, ra = shoot(browser, f"http://127.0.0.1:{PORTS['after']}", path)
                name = path.strip("/")
                (OUT / f"m8-s5-signin-{name}.png").write_bytes(pa)
                cmp_ = compare(pb, pa)
                res["pages"][path] = {"before": rb, "after": ra, "compare": cmp_}
                c = res["checks"]
                c[f"{name}_before_used_cdn"] = any("cdn.jsdelivr.net" in u for u in rb["foreign"])
                c[f"{name}_after_no_foreign_requests"] = ra["foreign"] == []
                c[f"{name}_after_no_failed_requests"] = ra["failed"] == []
                c[f"{name}_after_no_console_errors"] = ra["console_errors"] == []
                c[f"{name}_after_icon_font_loaded"] = (ra["font"].get("icons", 0) == 0
                                                       or ra["font"].get("loaded") is True)
                c[f"{name}_pixel_identical"] = cmp_.get("same_size") and cmp_.get("differing_pixels") == 0
            browser.close()
    finally:
        for s in servers:
            s.terminate()
            try:
                s.wait(timeout=10)
            except Exception:
                s.kill()
        subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=str(ROOT),
                       capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)
    ok = all(res["checks"].values())
    res["passed"] = sum(1 for v in res["checks"].values() if v)
    res["total"] = len(res["checks"])
    (OUT / "m8-s5-signin-look-results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    for k, v in res["checks"].items():
        print(("PASS " if v else "FAIL ") + k)
    for path, d in res["pages"].items():
        print(path, "font:", d["after"]["font"], "compare:", d["compare"])
    print(f"{res['passed']}/{res['total']} {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
