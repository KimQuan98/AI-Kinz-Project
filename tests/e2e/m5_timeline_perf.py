"""
M5 measurements (PHASE3_M5_PLAN.md §6), run BEFORE and AFTER the change with
the same script (not part of pytest):

1. Timeline virtualisation: a 4-hour sequence of 2,000 clips (1,000 on V1 and
   1,000 linked on A1 — the timeline's item limit, so no extra music clip),
   generated with a fixed seed through the API: clip k starts at k × 14.4 s,
   lengths uniform 3–11 s, from 4 prepared videolib media (filmstrips ready).
   Edge headless 1600×1000, device scale factor 1. Procedure: zoom to fit,
   then zoom so 60 s spans the view; one warm-up run, then 3 runs of 60
   Shift+wheel steps of 400 px at 16 ms spacing and 20 Ctrl+wheel zoom steps
   with the pointer at x = 800. Recorded: requestAnimationFrame frame-time
   p50/p95/max (median of the 3 runs) and DOM nodes under .tl-grid.
2. Gap at cuts in Quick Preview: a sequence with cuts between different media
   and within the same media; while it plays, requestVideoFrameCallback
   timestamps of every picture element give the gaps between presented frames.

Usage: .venv\\Scripts\\python tests\\e2e\\m5_timeline_perf.py --label before|after
Writes docs/screenshots/phase3/m5-perf-<label>.json.
"""
import argparse
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5067
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
SEED = 5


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
    page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")   # / now forwards to the Studio
    token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
    return {"X-CSRFToken": token, "Origin": BASE}


def machine():
    info = {"os": platform.platform(), "python": platform.python_version()}
    try:
        cpu = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "(Get-CimInstance Win32_Processor | Select-Object -First 1).Name; "
                              "(Get-CimInstance Win32_Processor | Measure-Object NumberOfLogicalProcessors -Sum).Sum; "
                              "[math]::Round((Get-CimInstance Win32_OperatingSystem).TotalVisibleMemorySize/1MB,1)"],
                             capture_output=True, text=True, timeout=30).stdout.split("\n")
        info.update(cpu=cpu[0].strip(), threads=cpu[1].strip(), ram_gb=cpu[2].strip())
    except Exception as exc:  # noqa: BLE001
        info["cpu_error"] = str(exc)
    info["commit"] = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                                    text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "frontend/src"], cwd=ROOT, capture_output=True,
                           text=True).stdout.strip()
    info["frontend_src_changed_since_commit"] = bool(dirty)
    return info


REC = """() => { window.__ft = []; window.__stop = false; let last = performance.now();
  const f = (t) => { window.__ft.push(t - last); last = t; if (!window.__stop) requestAnimationFrame(f) };
  requestAnimationFrame(f) }"""


def frame_stats(ft):
    ft = sorted(ft[1:]) or [0]
    q = lambda p: ft[min(len(ft) - 1, int(p * len(ft)))]   # noqa: E731
    return {"frames": len(ft), "p50_ms": round(q(0.5), 2), "p95_ms": round(q(0.95), 2), "max_ms": round(ft[-1], 2)}


def scroll_zoom_run(page):
    box = page.locator(".tl-scroll").bounding_box()
    page.mouse.move(box["x"] + 800, box["y"] + 120)
    page.evaluate(REC)
    page.keyboard.down("Shift")
    for _ in range(60):
        page.mouse.wheel(0, 400)
        page.wait_for_timeout(16)
    page.keyboard.up("Shift")
    page.evaluate("() => { window.__stop = true }")
    scroll = page.evaluate("() => window.__ft")
    nodes_scrolled = page.evaluate("() => document.querySelectorAll('.tl-grid *').length")
    page.evaluate(REC)
    page.keyboard.down("Control")
    for i in range(20):
        page.mouse.wheel(0, -100 if i < 10 else 100)
        page.wait_for_timeout(16)
    page.keyboard.up("Control")
    page.evaluate("() => { window.__stop = true }")
    zoom = page.evaluate("() => window.__ft")
    return frame_stats(scroll), frame_stats(zoom), nodes_scrolled


GAP = """() => { window.__vf = []; for (const [i, v] of [...document.querySelectorAll('.qp-frame video')].entries()) {
  const tick = (now, md) => { window.__vf.push({ i, now, mt: md.mediaTime, vis: getComputedStyle(v).visibility !== 'hidden'
     && getComputedStyle(v).display !== 'none' && v.style.opacity !== '0' }); v.requestVideoFrameCallback(tick) };
  v.requestVideoFrameCallback(tick) } }"""


def main():
    import videolib
    from playwright.sync_api import sync_playwright
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m5perf_"))
    names = ("clean", "scenes", "long_silence", "shaky")
    files = {n: videolib.build(n, tmp) for n in names}
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    res = {"label": a.label, "machine": machine(), "procedure": __doc__.split("Usage:")[0].strip()}
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            res["browser"] = f"Microsoft Edge {browser.version} (headless)"
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, device_scale_factor=1)
            page = ctx.new_page()
            errors = []
            page.on("console", lambda m: m.type == "error" and errors.append(m.text))
            hdr = register(page, "perf")
            proj = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                     data={"name": "Perf", "kind": "video"}).json()["project"]
            page.goto(f"{BASE}/studio/video?project={proj['id']}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(p) for p in files.values()])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 4", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
            media = [m for m in page.request.get(f"{BASE}/api/v2/projects/{proj['id']}").json()["media"]]
            mids = [m["id"] for m in media]

            # 1. the 4-hour, 2,000-clip sequence
            rng = random.Random(SEED)
            v, au = [], []
            for k in range(1000):
                ln = rng.uniform(3, 11)
                mid = mids[k % 4]
                i0 = rng.uniform(0, 20 - ln)
                start = int(k * 14.4 * S)
                common = {"media_id": mid, "link": f"l_{k}", "start_us": start, "in_us": int(i0 * S),
                          "out_us": int((i0 + ln) * S), "speed": 1}
                v.append({**common, "id": f"c_v{k}"})
                au.append({**common, "id": f"c_a{k}"})
            s = page.request.post(f"{BASE}/api/v2/projects/{proj['id']}/sequences", headers=hdr,
                                  data={"name": "Four hours"}).json()
            tl = s["timeline"]
            next(t for t in tl["tracks"] if t["id"] == "t_v1")["items"] = v
            next(t for t in tl["tracks"] if t["id"] == "t_a1")["items"] = au
            r = page.request.put(f"{BASE}/api/v2/sequences/{s['sequence']['id']}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": tl, "reason": "manual"})
            assert r.ok, r.text()[:300]
            res["sequence"] = {"clips": 2000, "duration_h": round((999 * 14.4 + 11) / 3600, 2), "seed": SEED}
            page.goto(f"{BASE}/studio/video?project={proj['id']}&seq={s['sequence']['id']}")
            page.wait_for_selector(".tl-clip", timeout=60000)
            page.wait_for_timeout(1500)
            page.get_by_role("button", name="Zoom to fit").click()
            page.wait_for_timeout(1500)
            res["dom_nodes_fit"] = page.evaluate("() => document.querySelectorAll('.tl-grid *').length")
            # zoom so 60 s spans the view: pps = view width / 60, via repeated zoom-in steps
            view_w = page.evaluate("() => { const el = document.querySelector('.tl-scroll'); return el.clientWidth - "
                                   "document.querySelector('.tl-corner').offsetWidth }")
            for _ in range(40):
                pps = page.evaluate("() => { const r = document.querySelector('.tl-ruler'); return r.offsetWidth }")
                total_s = 999 * 14.4 + 11 + 20
                if pps / total_s >= view_w / 60:
                    break
                page.get_by_role("button", name="Zoom in").click()
                page.wait_for_timeout(120)
            page.wait_for_timeout(1500)
            res["dom_nodes_60s_view"] = page.evaluate("() => document.querySelectorAll('.tl-grid *').length")
            scroll_zoom_run(page)                                     # warm-up, discarded
            runs = [scroll_zoom_run(page) for _ in range(3)]
            med = lambda key, i: statistics.median(r[i][key] for r in runs)   # noqa: E731
            res["scroll"] = {k: med(k, 0) for k in ("p50_ms", "p95_ms", "max_ms")}
            res["zoom"] = {k: med(k, 1) for k in ("p50_ms", "p95_ms", "max_ms")}
            res["dom_nodes_after_scroll"] = statistics.median(r[2] for r in runs)
            res["runs"] = [{"scroll": r[0], "zoom": r[1], "dom_nodes": r[2]} for r in runs]
            page.screenshot(path=str(OUT / f"m5-perf-{a.label}-timeline.png"))

            # 2. gaps at cuts while Quick Preview plays
            cuts = [(mids[0], 0, 3), (mids[1], 5, 8), (mids[0], 10, 13), (mids[0], 2, 5), (mids[2], 4, 7),
                    (mids[3], 1, 4), (mids[3], 12, 15)]
            items, at = [], 0
            for k, (mid, a0, b0) in enumerate(cuts):
                items.append({"id": f"c_g{k}", "media_id": mid, "link": None, "start_us": at, "in_us": a0 * S,
                              "out_us": b0 * S, "speed": 1})
                at += (b0 - a0) * S
            s2 = page.request.post(f"{BASE}/api/v2/projects/{proj['id']}/sequences", headers=hdr,
                                   data={"name": "Cuts"}).json()
            tl = s2["timeline"]
            next(t for t in tl["tracks"] if t["id"] == "t_v1")["items"] = items
            assert page.request.put(f"{BASE}/api/v2/sequences/{s2['sequence']['id']}/timeline", headers=hdr,
                                    data={"base_revision": 1, "timeline": tl, "reason": "manual"}).ok
            page.goto(f"{BASE}/studio/video?project={proj['id']}&seq={s2['sequence']['id']}")
            page.wait_for_selector(".qp-frame", timeout=30000)
            page.wait_for_timeout(2500)
            page.evaluate(GAP)
            page.locator('.qp-bar button[aria-label="Play"]').click()      # Play
            page.wait_for_timeout(int(at / 1000) + 1500)
            page.evaluate(GAP.replace("window.__vf = [];", ""))          # pick up elements created during play
            vf = page.evaluate("() => window.__vf")
            shown = sorted([f for f in vf if f["vis"]], key=lambda f: f["now"])
            gaps = [b["now"] - a["now"] for a, b in zip(shown, shown[1:])]
            interval = 1000 / 30
            res["gap_at_cuts"] = {
                "cuts": len(cuts) - 1, "frames_presented": len(shown),
                "max_gap_ms": round(max(gaps), 1) if gaps else None,
                "gaps_over_2_frames": [round(g, 1) for g in gaps if g > 2 * interval],
                "p99_gap_ms": round(sorted(gaps)[int(0.99 * len(gaps))], 1) if gaps else None,
                "video_elements": len({f["i"] for f in vf}),
            }
            res["console_errors"] = errors
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except Exception:
            server.kill()
    (OUT / f"m5-perf-{a.label}.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k not in ("procedure", "runs")}, indent=1))


if __name__ == "__main__":
    main()
