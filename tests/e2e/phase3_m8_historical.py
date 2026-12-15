"""
M8 S8, browser part of §7.2 (PHASE3_M8_PLAN.md; checklist rows M1–M3): each historical project, written by
its own milestone's code (tests/fixtures/historical/<m>/), opened by today's server in the Video Studio.

For each of M3, M5, M6 and M7, on a fresh copy of its fixture:
  H1 the Studio opens the sequence with no error: every clip of the stored document is on the timeline, every
     caption is listed, and the save state reads "Saved · rev N";
  H2 it stays editable in the browser: a clip's sound is muted in the Audio tab and autosaved as N+1; the
     saved document differs from the stored one in exactly that field;
  H3 after a reload the editor shows revision N+1 with no unsaved-changes state, and the server document
     equals the one saved;
  H4 (M7) the Export manager lists M7's own render as completed, and its download is the fixture's export;
  H5 no console error and no request to another host on any page.

Results: docs/screenshots/phase3/m8-s8-historical-results.json; screenshots m8-s8-hist-<m>-*.png.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m8_historical.py [--headed]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import s8lib  # noqa: E402
from s8lib import canonical, doc_diff  # noqa: E402

OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5098
BASE = f"http://127.0.0.1:{PORT}"


def one(name: str, browser, res: dict):
    fx = s8lib.HistoricalFixture(name)
    bad = fx.verify()
    chk = res.setdefault("checks", {})
    notes = res.setdefault("notes", {})
    chk[f"{name}_fixture_intact"] = not bad
    root = fx.copy_to(Path(tempfile.mkdtemp(prefix=f"aikinz_s8hist_{name}_")))
    srv = s8lib.TodayServer(root, PORT).start()
    api = s8lib.Api(srv.base).sign_in(fx.manifest["user"]["username"], fx.manifest["user"]["password"])
    m = fx.manifest
    sid, pid = m["sequence_id"], m["project_id"]
    errors, foreign = [], []
    try:
        ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, accept_downloads=True)
        page = ctx.new_page()
        page.on("console", lambda msg: msg.type == "error" and errors.append(msg.text))
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("request", lambda rq: (not rq.url.startswith(BASE) and not rq.url.startswith(("data:", "blob:")))
                and foreign.append(rq.url))
        page.goto(f"{BASE}/login")
        page.fill("input[name=identifier]", m["user"]["username"])
        page.fill("input[name=password]", m["user"]["password"])
        page.press("input[name=password]", "Enter")
        page.wait_for_url(f"{BASE}/studio**")

        stored = api.get(f"/sequences/{sid}")
        n = stored["sequence"]["revision"]
        doc = stored["timeline"]
        clips = sum(len(t.get("items", [])) for t in doc["tracks"] if t["kind"] != "caption")
        cues = sum(len(t.get("cues", [])) for t in doc["tracks"] if t["kind"] == "caption")

        # H1: opens with every clip, and the saved state
        page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
        page.wait_for_selector(".tl-lane[data-track=t_v1]")
        page.wait_for_function(f"() => document.querySelectorAll('.tl-clip').length === {clips}", timeout=20000)
        page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')",
                               timeout=20000)
        state = page.locator(".save-state").inner_text()
        on_tl = page.evaluate("() => [...document.querySelectorAll('.tl-clip')].map((e) => e.dataset.clip).sort()")
        want = sorted(i["id"] for t in doc["tracks"] if t["kind"] != "caption" for i in t["items"])
        listed = None
        want_cues = {c["id"]: c["text"] for t in doc["tracks"] if t["kind"] == "caption" for c in t.get("cues", [])}
        if cues:
            page.get_by_role("tab", name="Captions").click()
            page.wait_for_selector("[data-cue-row]", timeout=10000)
            listed = page.evaluate("() => Object.fromEntries([...document.querySelectorAll('[data-cue-row]')].map("
                                   "(r) => [r.dataset.cueRow, r.querySelector('textarea')?.value ?? null]))")
        page.screenshot(path=str(OUT / f"m8-s8-hist-{name}-open.png"))
        notes[name] = {"revision": n, "clips_on_timeline": on_tl, "save_state": state, "cues": cues,
                       "cue_rows": listed}
        chk[f"{name}_H1_opens_with_every_clip"] = on_tl == want and f"rev {n}" in state
        chk[f"{name}_H1_captions_listed"] = (listed is None and cues == 0) or listed == want_cues

        # H2: mute the first dialogue clip in the Audio tab
        a1 = {t["id"]: t for t in doc["tracks"]}["t_a1"]["items"][0]["id"]
        page.locator(f".tl-clip[data-clip='{a1}']").click(position={"x": 12, "y": 10})
        page.wait_for_timeout(200)
        page.get_by_role("tab", name="Audio").click()
        page.get_by_label("Mute this clip").check()
        page.wait_for_timeout(1500)
        page.wait_for_function(f"() => document.querySelector('.save-state')?.textContent.includes('rev {n + 1}')",
                               timeout=20000)
        after = api.get(f"/sequences/{sid}")
        d = doc_diff(doc, after["timeline"])
        notes[name]["edit_diff"] = d
        chk[f"{name}_H2_saved_as_n_plus_1"] = after["sequence"]["revision"] == n + 1
        chk[f"{name}_H2_only_the_edited_field_changed"] = (
            d == {"removed": [], "added": [], "changed": [f"tracks[t_a1].items[{a1}].muted"]})

        # H3: reload
        dialogs = []
        page.on("dialog", lambda dl: (dialogs.append(dl.type), dl.accept()))
        page.reload()
        page.wait_for_function(f"() => document.querySelectorAll('.tl-clip').length === {clips}", timeout=20000)
        page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')",
                               timeout=20000)
        state2 = page.locator(".save-state").inner_text()
        again = api.get(f"/sequences/{sid}")
        chk[f"{name}_H3_reload_shows_n_plus_1"] = (f"rev {n + 1}" in state2 and not dialogs
                                                   and canonical(again["timeline"]) == canonical(after["timeline"]))
        page.screenshot(path=str(OUT / f"m8-s8-hist-{name}-edited.png"))

        # H4: M7's own render in the Export manager
        if name == "m7":
            page.locator(".stage-bar .stage-actions").get_by_role("button", name="Export", exact=True).click()
            dlg = page.get_by_role("dialog", name="Export")
            dlg.wait_for()
            page.wait_for_selector(".render-row[data-status='completed'] a.btn", timeout=20000)
            rows = page.evaluate("() => [...document.querySelectorAll('.render-row')].map((r) => r.dataset.status)")
            hist = api.get(f"/sequences/{sid}/renders")["renders"]
            e = next(x for x in hist if x.get("output"))
            body = page.request.get(BASE + e["output"]["url"]).body()
            want_sha = next(v["sha256"] for k, v in m["files"].items() if "/exports/" in k)
            got_sha = s8lib.sha256_bytes(body)
            notes[name]["export_rows"] = rows
            notes[name]["export_download_sha256"] = got_sha
            chk[f"{name}_H4_m7_render_listed_and_downloads"] = rows == ["completed"] and got_sha == want_sha
            dlg.screenshot(path=str(OUT / f"m8-s8-hist-{name}-export.png"))
            dlg.get_by_role("button", name="Close export").click()
        ctx.close()
    finally:
        srv.stop()
    notes[name]["console_errors"] = errors
    notes[name]["foreign_requests"] = foreign
    chk[f"{name}_H5_no_console_error_no_foreign_request"] = not errors and not foreign


def main() -> int:
    from playwright.sync_api import sync_playwright
    ap = argparse.ArgumentParser()
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--only", default=",".join(s8lib.NAMES))
    a = ap.parse_args()
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "studio_api", "frontend/src",
                            "web_server.py", "auth.py", "templates", "static"], capture_output=True, text=True).stdout
    res = {"suite": "phase3_m8_historical", "commit": head, "app_code_dirty": bool(dirty.strip()),
           "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "fixtures": s8lib.fixture_status()}
    t0 = time.time()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=not a.headed)
        res["browser"] = f"Microsoft Edge {browser.version} ({'headed' if a.headed else 'headless'})"
        for name in a.only.split(","):
            try:
                one(name, browser, res)
            except Exception as exc:                       # noqa: BLE001  (recorded as a failed check)
                res.setdefault("checks", {})[f"{name}_ran_to_the_end"] = False
                res.setdefault("notes", {}).setdefault(name, {})["error"] = repr(exc)[:2000]
        browser.close()
    res["seconds"] = round(time.time() - t0, 1)
    res["passed"] = sum(1 for v in res["checks"].values() if v)
    res["total"] = len(res["checks"])
    (OUT / "m8-s8-historical-results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    for k, v in res["checks"].items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{res['passed']}/{res['total']} in {res['seconds']} s")
    return 0 if res["passed"] == res["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
