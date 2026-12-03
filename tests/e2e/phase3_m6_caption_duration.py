"""
Phase 3 M6: caption duration policy (owner amendment, S2 UX review 2): no 20-second maximum per caption.

A caption lasts at least 0.2 s and may last as long as the sequence allows (it must end by 4 hours). The 1–7 s and
17 characters-per-second reading guidance stays a warning, never a refusal. Real Edge, real server, mouse and keyboard.

  1. Manual: "Add caption at playhead", then the End field, makes captions of 20.1 s, 30 s, 2 min and 1 h; each is
     saved exactly (read back from the server) and shows the "at most 7 s" reading warning without being refused.
  2. Edit a long caption: its end handle drag shortens the 2-minute caption to ~110 s, then a longer drag lengthens it
     until the next caption (the neighbour clamp, not a 20 s cap); Shift+→ on the 1-hour caption's end handle adds 1 s;
     typing its End field moves it further.
  3. Merge: 15 s + 6 s gives one 21 s caption.
  4. Import: an SRT (25 s and 3 min 0.5 s) and a VTT (60 s and 1 h 30 min) keep their exact times.
  5. Limits still hold: a 0.1 s caption and an end past 4:00:00 are refused in the browser (message shown, nothing
     saved) and by the server (422); a caption ending exactly at 4:00:00 is accepted.
  6. Save, reload, restore and export: the reloaded page, a restored revision and the SRT/VTT downloads all have the
     exact times.

Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_caption_duration.py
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
PORT = 5072
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
H4 = 4 * 3600 * S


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
    page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")
    token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
    return {"X-CSRFToken": token, "Origin": BASE}


def tc(us, nominal=30):
    """The editor's timecode (time.ts timecode at 30 fps): h:mm:ss:ff."""
    f = (2 * us * nominal + S) // (2 * S)
    secs, ff = divmod(f, nominal)
    return f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}:{ff:02d}"


def main() -> int:
    from playwright.sync_api import sync_playwright
    from studio_api.video import subtitles
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m6dur_"))
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}, "notes": {}}
    chk, notes = results["checks"], results["notes"]
    browser = None
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hdr = register(page, "duration")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Long captions", "kind": "video"}).json()["project"]["id"]

            def new_seq(name, cues=None):
                s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": name}).json()
                if cues is not None:
                    tl = s["timeline"]
                    next(t for t in tl["tracks"] if t["kind"] == "caption")["cues"] = cues
                    r = page.request.put(f"{BASE}/api/v2/sequences/{s['sequence']['id']}/timeline", headers=hdr,
                                         data={"base_revision": 1, "timeline": tl, "reason": "manual"})
                    assert r.ok, r.text()[:400]
                return s["sequence"]["id"]

            def server_doc(sid):
                return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()

            def server_cues(sid):
                d = server_doc(sid)
                return [(c["start_us"], c["end_us"]) for c in next(t for t in d["timeline"]["tracks"] if t["kind"] == "caption")["cues"]]

            def saved():
                page.wait_for_timeout(1800)
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)

            def open_seq(sid, pps=None):
                if pps is not None:
                    page.evaluate(f"() => localStorage.setItem('aikinz.video.view.{sid}', JSON.stringify({{ pps: {pps}, scrollLeft: 0, scrollTop: 0 }}))")
                page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
                page.wait_for_selector(".tl-lane.caption")
                page.get_by_role("tab", name="Captions").click()
                page.wait_for_selector("[data-testid=add-caption]")

            def ids_now(sid):
                d = server_doc(sid)
                return [c["id"] for c in next(t for t in d["timeline"]["tracks"] if t["kind"] == "caption")["cues"]]

            def set_field(cid, label, text):
                f = page.locator(f"[data-cue-row='{cid}']").get_by_label(f"{label} time")
                f.scroll_into_view_if_needed()
                f.fill(text); f.press("Enter"); page.wait_for_timeout(250)

            def banner():
                b = page.locator(".tl-banner.err")
                return b.text_content() if b.count() else None

            # ── 1. Manual: four captions made in the editor, each lengthened with its End field ──
            page.evaluate("() => localStorage.setItem('aikinz.video.snap', '0')")
            sid = new_seq("Manual long captions")
            open_seq(sid, pps=4)
            made, warns = [], {}
            for end_text in ("20.1", "50.1", "170.1", "1:02:50.1"):        # 20.1 s, 30 s, 2 min, 1 h
                page.evaluate("() => document.activeElement?.blur()")
                page.keyboard.press("End"); page.wait_for_timeout(150)          # playhead to the end of the last caption
                before_ids = set(ids_now(sid))
                page.get_by_test_id("add-caption").click(); saved()
                new = [i for i in ids_now(sid) if i not in before_ids]
                assert len(new) == 1, new
                set_field(new[0], "End", end_text); saved()
                made.append(new[0])
                w = page.locator(f"[data-cue-row='{new[0]}'] .cue-warn")
                warns[new[0]] = w.text_content() if w.count() else ""
            c1 = server_cues(sid)
            want1 = [(0, 20_100_000), (20_100_000, 50_100_000), (50_100_000, 170_100_000), (170_100_000, 3_770_100_000)]
            notes["manual"] = {"ids": made, "saved": c1, "expected": want1, "warnings": warns, "banner": banner()}
            chk["manual_20_1s_30s_2min_1h_saved_exactly"] = c1 == want1
            chk["long_captions_warn_but_are_not_refused"] = all("at most 7 s" in w for w in warns.values()) and banner() is None
            page.screenshot(path=str(OUT / "70-m6-caption-long-durations.png"))

            # ── 2. Edit a long caption ──
            a, b, c, d = made
            def handle_drag(cid, edge, dx):
                hb = page.locator(f"[data-cue-wrap={cid}] .cue-handle.{edge}")
                body = page.locator(f".tl-cue[data-cue={cid}]")
                body.scroll_into_view_if_needed()
                bb = body.bounding_box()
                page.mouse.click(bb["x"] + 20, bb["y"] + bb["height"] / 2); page.wait_for_timeout(200)   # select: handles show
                h = hb.bounding_box()
                x, y = h["x"] + h["width"] / 2, h["y"] + h["height"] / 2
                page.mouse.move(x, y); page.mouse.down()
                for k in range(1, 11):
                    page.mouse.move(x + dx * k / 10, y); page.wait_for_timeout(30)
                page.mouse.up(); saved()
            # the 2-min caption's end handle: −40 px at 4 px/s = −10 s, then +120 px (+30 s) runs into the 1-hour caption
            handle_drag(c, "r", -40)
            e1 = server_cues(sid)[2]
            handle_drag(c, "r", 120)
            e2 = server_cues(sid)[2]
            # Shift+→ on the 1-hour caption's end handle: +1 s; then its End field typed further out
            page.locator(f"[data-cue-wrap={d}] .cue-handle.r").focus(); page.keyboard.press("Shift+ArrowRight"); saved()
            e3 = server_cues(sid)[3]
            set_field(d, "End", "2:00:00"); saved()
            e4 = server_cues(sid)[3]
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Control+s"); saved()                       # keep this point in the history (step 6 restores it)
            notes["edit_long"] = {"shorter": e1, "longer_to_neighbour": e2, "shift_right": e3, "typed": e4, "banner": banner()}
            chk["resize_long_caption_by_handles"] = (
                e1[0] == 50_100_000 and abs(e1[1] - 160_100_000) <= S / 4 + 34_000
                and e2 == (50_100_000, 170_100_000))                             # 120 s, stopped by the next caption only
            chk["long_caption_keyboard_and_time_field"] = e3 == (170_100_000, 3_771_100_000) and e4 == (170_100_000, 7200 * S)

            # ── 3. Merge into one 21 s caption ──
            msid = new_seq("Merge", [{"id": "q_a", "start_us": 0, "end_us": 15 * S, "text": "Fifteen seconds"},
                                     {"id": "q_b", "start_us": 15 * S, "end_us": 21 * S, "text": "six more"}])
            open_seq(msid, pps=20)
            page.locator("[data-cue-row='q_a']").get_by_role("button", name="Merge with next").click(); saved()
            merged = server_doc(msid)
            mc = next(t for t in merged["timeline"]["tracks"] if t["kind"] == "caption")["cues"]
            notes["merge"] = {"cues": mc, "banner": banner()}
            chk["merge_over_20s"] = len(mc) == 1 and (mc[0]["start_us"], mc[0]["end_us"]) == (0, 21 * S) and banner() is None

            # ── 4. Import SRT and VTT with long cues ──
            isid = new_seq("Import")
            open_seq(isid, pps=2)
            srt = tmp / "long.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:25,000\nTwenty-five seconds\n\n"
                           "2\n00:00:25,000 --> 00:03:25,500\nThree minutes and a half second\n", encoding="utf-8")
            vtt = tmp / "long.vtt"
            vtt.write_text("WEBVTT\n\n00:00:00.000 --> 00:01:00.000\nOne minute\n\n"
                           "01:00:00.000 --> 02:30:00.000\nNinety minutes\n", encoding="utf-8")
            imports = {}
            for f, want in ((srt, [(0, 25 * S), (25 * S, 205_500_000)]), (vtt, [(0, 60 * S), (3600 * S, 9000 * S)])):
                page.set_input_files("input[aria-label='Upload a subtitle file']", str(f))
                page.wait_for_selector("[data-testid=import-report], [data-testid=import-error]", timeout=20000)
                err = page.locator("[data-testid=import-error]")
                if err.count():
                    imports[f.suffix] = {"error": err.text_content()}
                    continue
                page.locator(".cap-import input[name=cap-mode]").first.check()   # "Replace the track's captions"
                page.get_by_role("button", name="Replace track").click(); saved()
                imports[f.suffix] = {"saved": server_cues(isid), "expected": want}
            notes["import"] = imports
            chk["import_srt_and_vtt_long_cues_exact"] = all(v.get("saved") == v.get("expected") for v in imports.values()) and len(imports) == 2

            # ── 5. Limits: 0.2 s minimum and the 4-hour end ──
            open_seq(sid, pps=4)
            before5 = server_cues(sid)
            set_field(a, "End", "0.1")                                      # a 0.1 s caption
            msg_min = banner()
            page.wait_for_timeout(1500)
            after_min = server_cues(sid)
            set_field(d, "End", "4:00:00.1")                                # past 4 hours
            msg_4h = banner()
            page.wait_for_timeout(1500)
            after_4h = server_cues(sid)
            set_field(d, "End", "4:00:00"); saved()                          # exactly 4 hours: allowed
            at_4h = server_cues(sid)[3]
            # the server refuses the same, whatever the browser does
            doc = server_doc(sid)
            tl, rev = doc["timeline"], doc["sequence"]["revision"]
            def put(mod):
                t2 = json.loads(json.dumps(tl))
                mod(next(t for t in t2["tracks"] if t["kind"] == "caption")["cues"])
                r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                     data={"base_revision": rev, "timeline": t2, "reason": "manual"})
                return r.status, (r.json().get("error") if r.status != 200 else None)
            srv_min = put(lambda cs: cs[0].update(end_us=cs[0]["start_us"] + 100_000))
            srv_4h = put(lambda cs: cs[-1].update(end_us=H4 + 33_334))
            notes["limits"] = {"browser_min": msg_min, "browser_4h": msg_4h, "at_4h": at_4h, "server_min": srv_min, "server_4h": srv_4h}
            chk["min_0_2s_still_enforced"] = (msg_min is not None and "0.2 s" in msg_min and after_min == before5
                                              and srv_min[0] == 422 and "0.2 s" in (srv_min[1] or ""))
            chk["four_hour_end_still_enforced"] = (msg_4h is not None and "4 hours" in msg_4h and after_4h == before5
                                                   and at_4h == (170_100_000, H4) and srv_4h[0] == 422)

            # ── 6. Save, reload, restore, export ──
            final = server_cues(sid)
            page.reload(); page.wait_for_selector(".tl-lane.caption")
            page.get_by_role("tab", name="Captions").click(); page.wait_for_selector("[data-testid=add-caption]")
            shown = page.evaluate("""() => [...document.querySelectorAll('[data-cue-row]')].map((r) => [
                r.querySelector('[aria-label="Start time"]').value, r.querySelector('[aria-label="End time"]').value])""")
            chk["reload_shows_exact_times"] = shown == [[tc(a_), tc(b_)] for a_, b_ in final] and server_cues(sid) == final
            # restore the revision that had the 2-hour caption (before the 4:00:00 edit)
            revs = page.request.get(f"{BASE}/api/v2/sequences/{sid}/revisions").json()["revisions"]
            two_h = None
            for r in sorted(revs, key=lambda r: -r["revision"]):
                t = page.request.get(f"{BASE}/api/v2/sequences/{sid}/revisions/{r['revision']}").json()
                tl_r = t.get("timeline", t)
                cs = next(x for x in tl_r["tracks"] if x["kind"] == "caption")["cues"]
                if cs and cs[-1]["end_us"] == 7200 * S:
                    two_h = (r["revision"], [(c["start_us"], c["end_us"]) for c in cs]); break
            cur = server_doc(sid)["sequence"]["revision"]
            rr = page.request.post(f"{BASE}/api/v2/sequences/{sid}/restore", headers=hdr,
                                   data={"revision": two_h[0] if two_h else 1, "base_revision": cur})
            restored = server_cues(sid)
            notes["save_reload_restore"] = {"final": final, "shown": shown, "restore_from": two_h, "restore_status": rr.status, "restored": restored}
            chk["restore_keeps_long_caption_exact"] = rr.status == 200 and two_h is not None and restored == two_h[1] and restored[-1] == (170_100_000, 7200 * S)
            # export the restored track: SRT and VTT equal the server's writer and parse back to the exact times
            page.reload(); page.wait_for_selector(".tl-lane.caption")
            page.get_by_role("tab", name="Captions").click(); page.wait_for_selector("[data-testid=add-caption]")
            cues_now = next(x for x in server_doc(sid)["timeline"]["tracks"] if x["kind"] == "caption")["cues"]
            ex = {}
            for fmt in ("srt", "vtt"):
                href = page.locator(f"[data-testid=export-{fmt}]").get_attribute("href")
                r = page.request.get(BASE + href)
                body = r.body().decode("utf-8")
                expect = subtitles.export_srt(cues_now)[0] if fmt == "srt" else subtitles.export_vtt(cues_now)
                back = subtitles.parse(r.body(), (30, 1))["cues"]
                ex[fmt] = {"status": r.status, "equal": body == expect,
                           "round_trip": [(c["start_us"], c["end_us"]) for c in back] == [(c["start_us"], c["end_us"]) for c in cues_now]}
            notes["export"] = ex
            chk["export_srt_vtt_exact_long_times"] = all(v["status"] == 200 and v["equal"] and v["round_trip"] for v in ex.values())
    except Exception as e:  # noqa: BLE001
        results["error"] = repr(e)
        print("ERROR", repr(e))
    return finish(results, server, browser)


def finish(results, server, browser):
    try:
        if browser:
            browser.close()
    except Exception:  # noqa: BLE001
        pass
    server.terminate()
    (OUT / "e2e-m6-duration-results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    for k, v in results["checks"].items():
        print("PASS" if v else "FAIL", k)
    print(f"{sum(map(bool, results['checks'].values()))}/{len(results['checks'])}  console errors: {len(results['console_errors'])}")
    bad = results.get("error") or results["console_errors"] or not all(results["checks"].values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
