"""
Phase 3 M6: the owner's exact workflow, run against an ALREADY RUNNING app server (by default the normal one on
http://127.0.0.1:5000), not a server started by this script.

  1. A disposable account and project, and a fresh sequence.
  2. "Add caption at playhead": a new 2 s caption at 0:00.
  3. Select the yellow caption on the timeline and drag its RIGHT resize handle with the mouse until it lasts about
     40 s. Release; wait for autosave.
  4. No red error banner, the status becomes "Saved", and the PUT /timeline answer is 200 (status and message recorded).
  5. Reload: the saved end time and the End field are the same as before the reload.
  6. Drag the same handle again, at a lower zoom, to more than one minute (about 70 s); same checks.
  7. The disposable project is deleted (soft delete). The disposable account remains (there is no account-delete route).

Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_caption_drag_live.py [--base http://127.0.0.1:5000] [--label after]
Writes docs/screenshots/phase3/e2e-m6-caption-drag-live-<label>.json and 71-m6-caption-drag-live-<label>-*.png.
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "screenshots" / "phase3"
S = 1_000_000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:5000")
    ap.add_argument("--label", default="after")
    args = ap.parse_args()
    base, label = args.base.rstrip("/"), args.label
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    results = {"base": base, "label": label, "console_errors": [], "checks": {}, "notes": {}, "puts": []}
    chk, notes = results["checks"], results["notes"]
    browser = None
    page = hdr = pid = None
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))

            def on_response(r):
                if r.request.method == "PUT" and r.url.endswith("/timeline"):
                    try:
                        body = r.json()
                    except Exception:  # noqa: BLE001
                        body = {}
                    results["puts"].append({"status": r.status, "error": body.get("error"),
                                            "revision": body.get("revision")})
            page.on("response", on_response)

            # ── 1. disposable account, project and sequence on the running server ──
            name = f"zzcapcheck{int(time.time())}"
            page.goto(f"{base}/register"); page.wait_for_timeout(1500)
            page.fill("input[name=username]", name); page.fill("input[name=email]", f"{name}@example.test")
            page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
            page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(800)
            page.goto(f"{base}/login"); page.wait_for_timeout(1500)
            page.fill("input[name=identifier]", name); page.fill("input[name=password]", "secret123")
            page.press("input[name=password]", "Enter"); page.wait_for_url(f"{base}/studio**")
            token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
            hdr = {"X-CSRFToken": token, "Origin": base}
            notes["account"] = name
            pid = page.request.post(f"{base}/api/v2/projects", headers=hdr,
                                    data={"name": "Disposable caption check", "kind": "video"}).json()["project"]["id"]
            sid = page.request.post(f"{base}/api/v2/projects/{pid}/sequences", headers=hdr,
                                    data={"name": "Caption drag check"}).json()["sequence"]["id"]
            notes["project"], notes["sequence"] = pid, sid
            assets = page.evaluate("() => [...document.scripts].map((s) => s.src).filter(Boolean)")

            def server_cues():
                d = page.request.get(f"{base}/api/v2/sequences/{sid}").json()
                return [(c["id"], c["start_us"], c["end_us"])
                        for c in next(t for t in d["timeline"]["tracks"] if t["kind"] == "caption")["cues"]]

            def open_seq(pps):
                page.evaluate(f"() => localStorage.setItem('aikinz.video.view.{sid}', JSON.stringify({{ pps: {pps}, scrollLeft: 0, scrollTop: 0 }}))")
                page.goto(f"{base}/studio/video?project={pid}&seq={sid}")
                page.wait_for_selector(".tl-lane.caption")
                page.get_by_role("tab", name="Captions").click()
                page.wait_for_selector("[data-testid=add-caption]")
                page.wait_for_timeout(400)

            def settle():
                """Wait for autosave to finish one way or the other; return (state text, red banner text or None)."""
                page.wait_for_timeout(2000)
                try:
                    page.wait_for_function("() => /Saved|Not saved/.test(document.querySelector('.save-state')?.textContent || '')",
                                           timeout=15000)
                except Exception:  # noqa: BLE001
                    pass
                st = page.locator(".save-state").first.text_content() or ""
                b = page.locator(".tl-banner.err")
                return st.strip(), (b.first.text_content().strip() if b.count() else None)

            def drag_right_handle(cid, dx):
                body = page.locator(f".tl-cue[data-cue='{cid}']")
                bb = body.bounding_box()
                page.mouse.click(bb["x"] + min(10, bb["width"] / 2), bb["y"] + bb["height"] / 2)   # select: handles show
                page.wait_for_timeout(250)
                h = page.locator(f"[data-cue-wrap='{cid}'] .cue-handle.r").bounding_box()
                x, y = h["x"] + h["width"] / 2, h["y"] + h["height"] / 2
                page.mouse.move(x, y); page.mouse.down()
                for k in range(1, 21):
                    page.mouse.move(x + dx * k / 20, y); page.wait_for_timeout(25)
                page.mouse.up()

            def end_field(cid):
                return page.locator(f"[data-cue-row='{cid}']").get_by_label("End time").input_value()

            # ── 2. add a caption at the playhead (0:00), 2 s ──
            open_seq(20)                                                       # 20 px per second
            page.get_by_test_id("add-caption").click()
            st0, ban0 = settle()
            cues0 = server_cues()
            cid = cues0[0][0] if len(cues0) == 1 else None
            chk["new_caption_is_2s"] = cid is not None and cues0[0][2] - cues0[0][1] == 2 * S and st0.startswith("Saved")

            # ── 3–5. drag the right handle to about 40 s; saved; reload keeps it exactly ──
            n_put = len(results["puts"])
            drag_right_handle(cid, 760)                                        # +38 s at 20 px/s
            st1, ban1 = settle()
            puts1 = results["puts"][n_put:]
            c1 = server_cues()[0]
            field1 = end_field(cid)
            page.screenshot(path=str(OUT / f"71-m6-caption-drag-live-{label}-40s.png"))
            page.reload(); page.wait_for_selector(".tl-lane.caption")
            page.get_by_role("tab", name="Captions").click(); page.wait_for_selector(f"[data-cue-row='{cid}']")
            c1r, field1r = server_cues()[0], end_field(cid)
            notes["drag_40s"] = {"state": st1, "banner": ban1, "puts": puts1, "saved": c1, "end_field": field1,
                                 "after_reload": c1r, "end_field_after_reload": field1r,
                                 "duration_s": (c1[2] - c1[1]) / S}
            chk["drag_past_20s_no_error_banner"] = ban1 is None
            chk["drag_past_20s_saved_200"] = st1.startswith("Saved") and bool(puts1) and all(p["status"] == 200 for p in puts1)
            chk["drag_past_20s_duration_30_to_60s"] = 30 * S <= c1[2] - c1[1] <= 60 * S
            chk["drag_past_20s_reload_exact"] = c1r == c1 and field1r == field1

            # ── 6. lower zoom, drag again past one minute ──
            open_seq(8)                                                        # 8 px per second
            n_put = len(results["puts"])
            drag_right_handle(cid, 240)                                        # +30 s
            st2, ban2 = settle()
            puts2 = results["puts"][n_put:]
            c2 = server_cues()[0]
            field2 = end_field(cid)
            page.screenshot(path=str(OUT / f"71-m6-caption-drag-live-{label}-over-1min.png"))
            page.reload(); page.wait_for_selector(".tl-lane.caption")
            page.get_by_role("tab", name="Captions").click(); page.wait_for_selector(f"[data-cue-row='{cid}']")
            c2r, field2r = server_cues()[0], end_field(cid)
            notes["drag_over_1min"] = {"state": st2, "banner": ban2, "puts": puts2, "saved": c2, "end_field": field2,
                                       "after_reload": c2r, "end_field_after_reload": field2r,
                                       "duration_s": (c2[2] - c2[1]) / S}
            chk["drag_over_1min_no_error_banner"] = ban2 is None
            chk["drag_over_1min_saved_200"] = st2.startswith("Saved") and bool(puts2) and all(p["status"] == 200 for p in puts2)
            chk["drag_over_1min_duration_over_60s"] = c2[2] - c2[1] > 60 * S
            chk["drag_over_1min_reload_exact"] = c2r == c2 and field2r == field2
            notes["frontend_scripts"] = assets
            # ── 7. remove the disposable project (inside the browser session, while its request context is alive) ──
            notes["project_deleted"] = page.request.delete(f"{base}/api/v2/projects/{pid}", headers=hdr).status
    except Exception as e:  # noqa: BLE001
        results["error"] = repr(e)
        print("ERROR", repr(e))
    finally:
        try:
            if browser:
                browser.close()
        except Exception:  # noqa: BLE001
            pass
    (OUT / f"e2e-m6-caption-drag-live-{label}.json").write_text(json.dumps(results, indent=1, ensure_ascii=False),
                                                                 encoding="utf-8")
    for k, v in chk.items():
        print("PASS" if v else "FAIL", k)
    for k in ("drag_40s", "drag_over_1min"):
        if k in notes:
            n = notes[k]
            print(k, "| state:", n["state"], "| banner:", n["banner"], "| PUTs:", n["puts"], "| saved:", n["saved"],
                  "| duration s:", n["duration_s"])
    print(f"{sum(map(bool, chk.values()))}/{len(chk)}  console errors: {len(results['console_errors'])}")
    bad = results.get("error") or results["console_errors"] or not chk or not all(chk.values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
