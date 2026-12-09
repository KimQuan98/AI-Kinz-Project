"""
Phase 3 / M5 (Auto Edit) in a real browser with the real worker (not part of pytest).

  * Remove silences: the files are analysed first automatically, the plan
    shades its cuts on the picture and dialogue tracks, the music lane is
    "not affected", a pause blocked by a second dialogue track is reported;
    a changed threshold runs the extra measurement pass; one op is switched off
  * Show result: read-only timeline + Quick Preview of the shorter edit; while
    it plays, exactly one picture element is visible, picture elements are
    muted, and the audio elements keep running
  * Music tail: a 60 s edit with 60 s of music keeps its duration (audio-only
    tail reported); "Also cut music" shortens it
  * Apply → a new "Auto Edit applied" revision → Undo restores the original
  * Dead air at the start trimmed; scene markers drawn on the ruler
  * Short-form: two suggestions become new 9:16 sequences; the source is unchanged
  * Another user gets 404; 0 console errors

Writes screenshots 31–36 + e2e-m5-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m5_flow.py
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
PORT = 5066
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000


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


def item(iid, mid, start, a, b, link=None):
    return {"id": iid, "media_id": mid, "link": link, "start_us": int(start * S), "in_us": int(a * S),
            "out_us": int(b * S), "speed": 1}


def make_seq(page, hdr, pid, name, tracks, extra_tracks=()):
    s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": name}).json()
    tl = s["timeline"]
    tl["tracks"][3:3] = list(extra_tracks)
    for t in tl["tracks"]:
        if t["id"] in tracks:
            t["items"] = tracks[t["id"]]
    r = page.request.put(f"{BASE}/api/v2/sequences/{s['sequence']['id']}/timeline", headers=hdr,
                         data={"base_revision": 1, "timeline": tl, "reason": "manual"})
    assert r.ok, r.text()[:400]
    return s["sequence"]["id"]


def open_seq(page, pid, sid):
    page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
    page.wait_for_selector(".tl-clip", timeout=30000)
    page.get_by_role("tab", name="Auto Edit").click()
    page.wait_for_selector(".auto-edit")


def plan(page, goal_title, timeout=180000):
    page.locator(".ae-goal", has_text=goal_title).locator("input").check()
    page.get_by_role("button", name="Plan", exact=True).click()
    page.wait_for_function("() => document.querySelector('.ae-plan') && !document.querySelector('.auto-edit .spin')",
                           timeout=timeout)
    page.wait_for_timeout(400)


def main() -> int:
    import videolib
    from phase3_m6_keyboard_a11y import axe     # M6 S5: the editor's Apply Auto Edit confirm is scanned too
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m5_"))
    names = ("long_silence", "clean", "dead_air", "scenes", "tone_wav")
    files = {n: videolib.build(n, tmp) for n in names}
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}, "axe": {}}
    chk = results["checks"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hdr = register(page, "noor")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Auto Edit", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(p) for p in files.values()])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 5", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=240000)
            media = {m["filename"]: m["id"] for m in page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]}
            L, C, D, SC, T = (media[f] for f in ("long_silence.mp4", "clean.mp4", "dead_air.mp4", "scenes.mp4",
                                                  "tone_wav.wav"))

            # ── 1. Remove silences: 60 s of talk, 60 s of music, a second dialogue track ──
            dlg2 = {"id": "t_a3", "kind": "audio", "name": "Dialogue 2", "role": "dialogue", "items": []}
            v = [item(f"c_v{k}", L, 20 * k, 0, 20, f"l_{k}") for k in range(3)]
            a = [item(f"c_a{k}", L, 20 * k, 0, 20, f"l_{k}") for k in range(3)]
            music = [item(f"c_m{k}", T, 20 * k, 0, 20) for k in range(3)]
            talk = make_seq(page, hdr, pid, "Talk", {"t_v1": v, "t_a1": a, "t_a2": music,
                                                     "t_a3": [item("c_d2", C, 55, 2.9, 3.96)]}, [dlg2])
            original = page.request.get(f"{BASE}/api/v2/sequences/{talk}").json()
            open_seq(page, pid, talk)
            page.locator(".ae-field", has_text="Minimum pause").locator("input").fill("0.5")
            page.locator(".ae-field", has_text="Keep each side").locator("input").fill("0.1")
            plan(page, "Remove silences")
            jobs = [j for j in page.request.get(f"{BASE}/api/v2/jobs").json()["jobs"] if j["type"] == "video.analyze"]
            chk["analysed_automatically_before_planning"] = len(jobs) >= 2
            panel = page.locator(".auto-edit").inner_text()
            results["silence_panel"] = panel[:1500]
            n_ops = page.locator(".ae-op").count()
            chk["plan_ops_with_reasons_and_evidence"] = n_ops >= 6 and "Evidence:" in panel and "silence on every" in panel
            chk["blocked_by_second_dialogue_reported"] = "“Dialogue 2” has sound there" in panel
            chk["cuts_shaded_on_rippled_tracks"] = (
                page.locator(".tl-lane[data-track=t_v1] .tl-plan-cut").count() > 0
                and page.locator(".tl-lane[data-track=t_a1] .tl-plan-cut").count() > 0
                and page.locator(".tl-lane[data-track=t_a2] .tl-plan-cut").count() == 0)
            chk["music_lane_not_affected"] = page.locator(".tl-lane[data-track=t_a2] .tl-plan-note").count() == 1
            page.screenshot(path=str(OUT / "31-auto-edit-plan.png"))
            # one op off: the totals follow
            before_tot = page.locator(".ae-toggles [role=status]").inner_text()
            page.locator(".ae-op").first.locator("input[type=checkbox]").uncheck()
            after_tot = page.locator(".ae-toggles [role=status]").inner_text()
            chk["toggle_updates_totals"] = before_tot != after_tot and after_tot.startswith(f"{n_ops - 1} of {n_ops}")

            # ── 2. Show result: read-only, Quick Preview plays the shorter edit; two-player invariants ──
            page.get_by_role("button", name="Show result").click()
            page.wait_for_selector(".ae-banner")
            prev_text = page.locator(".ae-preview").inner_text()
            results["preview_text"] = prev_text
            chk["music_tail_explained_not_called_shorter"] = ("sequence stays" in prev_text and "music runs on" in prev_text
                                                             and "1:00.0 → 1:00.0" in prev_text)
            chk["result_is_read_only"] = (page.get_by_role("button", name="Split at playhead").is_disabled()
                                          and page.get_by_role("button", name="Save").is_disabled())
            page.screenshot(path=str(OUT / "32-auto-edit-result.png"))
            page.locator(".qp-bar button[aria-label=Play]").click()
            samples = []
            for _ in range(60):
                samples.append(page.evaluate("() => window.__aikinzAudio()"))
                page.wait_for_timeout(100)
            page.locator(".qp-bar button[aria-label=Pause]").click()
            vis = [sum(1 for p in s.get("pictures", []) if p["visible"]) for s in samples]
            chk["one_picture_element_visible_at_a_time"] = max(vis) <= 1 and sum(vis) > 30
            chk["picture_elements_muted"] = all(p["muted"] for s in samples for p in s.get("pictures", []))
            clip_times = {}
            restarts = 0
            for s in samples:
                for cid, c in s.get("clips", {}).items():
                    if not c["paused"] and cid in clip_times and c["time"] + 0.05 < clip_times[cid]:
                        restarts += 1
                    clip_times[cid] = c["time"]
            chk["audio_not_restarted_during_swaps"] = restarts == 0 and any(c for s in samples for c in s.get("clips", {}))
            results["swaps"] = samples[-1].get("swaps")
            page.get_by_role("button", name="Back to plan").first.click()

            # ── 3. Apply (explicit confirmation) → new revision → Undo ──
            page.get_by_role("button", name="Apply…").click()
            dialog = page.get_by_role("alertdialog", name="Apply Auto Edit")
            chk["apply_needs_confirmation"] = dialog.is_visible() and "not affected" in dialog.inner_text()
            page.screenshot(path=str(OUT / "33-auto-edit-confirm.png"))
            chk["axe_apply_confirm_no_serious_or_critical"] = not axe(page, "Apply Auto Edit confirm", results["axe"])
            dialog.get_by_role("button", name="Apply").click()
            page.wait_for_selector(".ae-applied", timeout=30000)
            revs = page.request.get(f"{BASE}/api/v2/sequences/{talk}/revisions").json()["revisions"]
            after = page.request.get(f"{BASE}/api/v2/sequences/{talk}").json()
            chk["applied_as_pinned_plan_revision"] = revs[0]["reason"] == "plan" and revs[0]["pinned"]
            chk["music_unchanged_duration_kept"] = (after["sequence"]["duration_us"] == original["sequence"]["duration_us"]
                and next(t for t in after["timeline"]["tracks"] if t["id"] == "t_a2")["items"]
                == next(t for t in original["timeline"]["tracks"] if t["id"] == "t_a2")["items"])
            page.locator(".ae-applied").get_by_role("button", name="Undo").click()
            page.wait_for_function("() => !document.querySelector('.ae-applied')", timeout=20000)
            restored = page.request.get(f"{BASE}/api/v2/sequences/{talk}").json()
            chk["undo_restores_the_original"] = restored["timeline"] == original["timeline"]
            # "Also cut music": the edit gets shorter
            page.locator(".ae-check", has_text="Also cut music").locator("input").check()
            plan(page, "Remove silences")
            page.get_by_role("button", name="Show result").click()
            page.wait_for_selector(".ae-banner")
            cut_music = page.locator(".ae-preview").inner_text()
            chk["also_cut_music_shortens"] = "1:00.0 → 0:" in cut_music and "music runs on" not in cut_music
            page.get_by_role("button", name="Back to plan").first.click()

            # ── 4. Dead air at the start; scene markers ──
            dead = make_seq(page, hdr, pid, "Dead air", {"t_v1": [item("c_v", D, 0, 8, 20, "l_1")],
                                                         "t_a1": [item("c_a", D, 0, 8, 20, "l_1")]})
            open_seq(page, pid, dead)
            plan(page, "Trim dead air")
            ops = page.locator(".ae-op").count()
            page.get_by_role("button", name="Apply…").click()
            page.get_by_role("alertdialog", name="Apply Auto Edit").get_by_role("button", name="Apply").click()
            page.wait_for_selector(".ae-applied", timeout=30000)
            d = page.request.get(f"{BASE}/api/v2/sequences/{dead}").json()
            chk["dead_air_trimmed_at_start"] = ops == 1 and 8.0 * S <= d["sequence"]["duration_us"] <= 8.8 * S
            scenes = make_seq(page, hdr, pid, "Scenes", {"t_v1": [item("c_v", SC, 0, 0, 20, "l_1")],
                                                         "t_a1": [item("c_a", SC, 0, 0, 20, "l_1")]})
            open_seq(page, pid, scenes)
            plan(page, "Mark scene changes")
            page.get_by_role("button", name="Apply…").click()
            page.get_by_role("alertdialog", name="Apply Auto Edit").get_by_role("button", name="Apply").click()
            page.wait_for_selector(".ae-applied", timeout=30000)
            page.wait_for_timeout(800)
            chk["scene_markers_on_the_ruler"] = page.locator(".tl-marker").count() == 3
            page.screenshot(path=str(OUT / "34-scene-markers.png"))

            # ── 5. Short-form → new 9:16 sequences, source unchanged ──
            src = make_seq(page, hdr, pid, "Long talk", {"t_v1": [item("c_v1", L, 0, 0, 20, "l_1"), item("c_v2", C, 20, 0, 20, "l_2")],
                                                         "t_a1": [item("c_a1", L, 0, 0, 20, "l_1"), item("c_a2", C, 20, 0, 20, "l_2")]})
            src_before = page.request.get(f"{BASE}/api/v2/sequences/{src}").json()
            open_seq(page, pid, src)
            page.locator(".ae-goal", has_text="Suggest short clips").locator("input").check()
            page.locator(".ae-field", has_text="Clip length").locator("input").fill("15")
            page.locator(".ae-field", has_text="Suggestions").locator("input").fill("2")
            page.get_by_label("Shape").select_option("9:16")
            plan(page, "Suggest short clips")
            sf = page.locator(".auto-edit").inner_text()
            chk["short_form_heuristic_wording"] = "not an understanding of what is said" in sf and "centred" in sf
            page.screenshot(path=str(OUT / "35-short-form.png"))
            page.get_by_role("button", name="Create 2 new sequences").click()
            page.wait_for_selector(".ae-created li", timeout=30000)
            made = page.locator(".ae-created li").count()
            src_after = page.request.get(f"{BASE}/api/v2/sequences/{src}").json()
            seqs = page.request.get(f"{BASE}/api/v2/projects/{pid}/sequences").json()["sequences"]
            clip = next(s for s in seqs if s["name"].startswith("Long talk – clip"))
            ctl = page.request.get(f"{BASE}/api/v2/sequences/{clip['id']}").json()["timeline"]
            chk["short_form_new_sequences_source_unchanged"] = (made == 2 and src_after["sequence"]["revision"]
                == src_before["sequence"]["revision"] and src_after["timeline"] == src_before["timeline"])
            chk["short_form_is_vertical_cover"] = (ctl["settings"]["width"] == 1080 and ctl["settings"]["height"] == 1920
                and all(i["fit"] == "cover" for t in ctl["tracks"] if t["kind"] == "video" for i in t["items"]))
            page.locator(".ae-created .link-btn").first.click()
            page.wait_for_timeout(1500)
            page.screenshot(path=str(OUT / "36-short-form-sequence.png"))

            # ── 6. Another user: 404 ──
            plans = page.request.get(f"{BASE}/api/v2/sequences/{talk}/plans").json()["plans"]
            other = browser.new_context().new_page()
            ohdr = register(other, "omar")
            chk["other_user_gets_404"] = (other.request.get(f"{BASE}/api/v2/plans/{plans[0]['id']}").status == 404
                and other.request.post(f"{BASE}/api/v2/plans/{plans[0]['id']}/preview", headers=ohdr,
                                       data={"enabled": ["o_1"]}).status == 404)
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
    (OUT / "e2e-m5-results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{results['passed']}/{results['total']}  console errors: {len(results['console_errors'])}")
    return 0 if all(chk.values()) and not results["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
