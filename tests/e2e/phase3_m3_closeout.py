"""
Phase 3 / M3 closeout checks in a real Edge browser (not part of pytest).

A. Quick preview audio, measured, not assumed. A fresh page (no earlier user
   gesture) opens a sequence with three audio clips playing together:
     * the first interaction is the Play click → the AudioContext is running
     * every clip plays from its non-zero in-point and advances, in sync with
       the others and with the picture
     * the output levels come from Web Audio analysers on each clip and on the
       master bus (window.__aikinzAudio), so "audible" means a measured signal
     * track mute, solo, clip mute, a fade-in, seeking while playing, and a cut
       to the next picture and sound clips
     * the Space key as the first interaction also starts the sound
B. Zoom to Fit on long sequences: a 16 min 13 s recording and a 4-hour
   sequence (720 clips). The first and last clips are on screen, the wheel
   still zooms around the pointer afterwards, and nothing creates a revision.

Writes e2e-m3-closeout-results.json (+ screenshots) to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m3_closeout.py

Autoplay: Edge (and Chrome) driven by Playwright start an AudioContext as
"running" with no gesture at all, even with --autoplay-policy=user-gesture-
required, so the real policy cannot be switched on here. The audio pages
therefore get STRICT_AUTOPLAY (an init script) that is stricter than the
browser: an AudioContext created outside a user gesture starts suspended,
resume() is honoured only inside the task of a trusted input event, and an
unmuted media element cannot play before the page's first gesture.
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
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5064
BASE = f"http://127.0.0.1:{PORT}"
SEC = 1_000_000
LONG_S = 16 * 60 + 13            # the user's real recording length


def make_media(tmp: Path) -> dict:
    sys.path.insert(0, str(ROOT))
    from processors import FFMPEG

    def ff(*a):
        subprocess.run([FFMPEG, "-v", "error", "-y", *a], check=True)
    out = {"talk": tmp / "talk.mp4", "broll": tmp / "broll.mp4", "tone440": tmp / "tone440.wav",
           "tone660": tmp / "tone660.wav", "long": tmp / "long.mp3"}
    ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=10", "-f", "lavfi", "-i", "sine=frequency=330:duration=10",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out["talk"]))
    ff("-f", "lavfi", "-i", "smptehdbars=s=1280x720:r=30:d=6", "-c:v", "libx264", "-preset", "ultrafast",
       "-pix_fmt", "yuv420p", str(out["broll"]))
    ff("-f", "lavfi", "-i", "sine=frequency=440:duration=20", str(out["tone440"]))
    ff("-f", "lavfi", "-i", "sine=frequency=660:duration=20", str(out["tone660"]))
    ff("-f", "lavfi", "-i", f"sine=frequency=200:duration={LONG_S}", "-ac", "1", "-b:a", "32k", str(out["long"]))
    return out


def wait_up(url, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url + "/login", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("server did not start")


STRICT_AUTOPLAY = """
(() => {
  let inGesture = false
  const mark = (e) => { if (e.isTrusted) { inGesture = true; setTimeout(() => { inGesture = false }, 0) } }
  for (const t of ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'click', 'keydown', 'keyup'])
    window.addEventListener(t, mark, true)
  const Orig = window.AudioContext
  window.__autoplayDenied = 0
  class StrictAudioContext extends Orig {
    constructor(...a) { super(...a); if (!inGesture) Orig.prototype.suspend.call(this) }
    resume() {
      if (!inGesture) { window.__autoplayDenied += 1; return Promise.resolve() }
      return Orig.prototype.resume.call(this)
    }
  }
  window.AudioContext = StrictAudioContext
  const play = HTMLMediaElement.prototype.play
  HTMLMediaElement.prototype.play = function () {
    if (!this.muted && !navigator.userActivation.hasBeenActive) {
      window.__autoplayDenied += 1
      return Promise.reject(new DOMException('blocked by the test autoplay policy', 'NotAllowedError'))
    }
    return play.call(this)
  }
})()
"""


def vclip(cid, mid, start, inp, out, link=None):
    return {"id": cid, "media_id": mid, "link": link, "start_us": start, "in_us": inp, "out_us": out, "speed": 1,
            "effects": [], "transition_in": None, "fit": "contain",
            "transform": {"scale": 1, "x": 0, "y": 0, "rotate": 0}, "crop": {"l": 0, "t": 0, "r": 0, "b": 0}, "opacity": 1}


def aclip(cid, mid, start, inp, out, link=None, fade_in=0):
    return {"id": cid, "media_id": mid, "link": link, "start_us": start, "in_us": inp, "out_us": out, "speed": 1,
            "effects": [], "transition_in": None, "gain_db": 0, "muted": False, "fade_in_us": fade_in, "fade_out_us": 0}


def main() -> int:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m3c_"))
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    files = make_media(tmp)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}, "samples": {}}
    chk, smp = results["checks"], results["samples"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            page.goto(f"{BASE}/register"); page.wait_for_timeout(2500)
            page.fill("input[name=username]", "maya"); page.fill("input[name=email]", "maya@example.test")
            page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
            page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(1200)
            page.goto(f"{BASE}/login"); page.wait_for_timeout(2500)
            page.fill("input[name=identifier]", "maya"); page.fill("input[name=password]", "secret123")
            page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")   # / now forwards to the Studio
            token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
            hdr = {"X-CSRFToken": token, "Origin": BASE}
            proj = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                     data={"name": "Closeout", "kind": "video"}).json()["project"]

            page.goto(f"{BASE}/studio/video?project={proj['id']}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(p) for p in files.values()])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 5", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
            media = page.request.get(f"{BASE}/api/v2/projects/{proj['id']}").json()["media"]
            mid = {m["filename"].rsplit(".", 1)[0]: m["id"] for m in media}

            def new_sequence(name, build):
                s = page.request.post(f"{BASE}/api/v2/projects/{proj['id']}/sequences", headers=hdr,
                                      data={"name": name}).json()
                sid = s["sequence"]["id"]
                doc = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()
                tl = doc["timeline"]
                build(tl)
                r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                     data={"base_revision": doc["sequence"]["revision"], "timeline": tl,
                                           "reason": "manual", "label": "test setup", "tab": "e2e"})
                assert r.ok, r.text()
                return sid

            def track(tl, tid):
                return next(t for t in tl["tracks"] if t["id"] == tid)

            def revision(sid):
                return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["sequence"]["revision"]

            # ── A. Quick preview audio ─────────────────────────────────────
            def build_audio(tl):
                track(tl, "t_v1")["items"] = [vclip("c_v1", mid["talk"], 0, 2 * SEC, 10 * SEC, "l_1"),
                                              vclip("c_v2", mid["broll"], 8 * SEC, 0, 6 * SEC)]
                track(tl, "t_a1")["items"] = [aclip("c_a1", mid["talk"], 0, 2 * SEC, 10 * SEC, "l_1"),
                                              aclip("c_a4", mid["tone660"], 8 * SEC, 1 * SEC, 7 * SEC)]
                track(tl, "t_a2")["items"] = [aclip("c_a2", mid["tone660"], 0, 5 * SEC, 15 * SEC)]
                a3 = {**track(tl, "t_a2"), "id": "t_a3", "name": "Tone", "role": "other", "solo": False, "muted": False,
                      "items": [aclip("c_a3", mid["tone440"], 0, 0, 12 * SEC, fade_in=4 * SEC)]}
                idx = tl["tracks"].index(track(tl, "t_a2"))
                tl["tracks"].insert(idx + 1, a3)
            sid_a = new_sequence("Audio check", build_audio)

            probe = lambda: page.evaluate("() => window.__aikinzAudio()")  # noqa: E731

            def clip(p, cid):
                return p["clips"].get(cid) or {"paused": True, "level": 0, "time": -1, "gain": 0}

            def wait_clock(seconds, timeout=15000):
                # c_a3 starts at 0 with in-point 0, so its source time is the timeline time
                page.wait_for_function(f"() => {{ const c = window.__aikinzAudio().clips['c_a3'];"
                                       f" return c && !c.paused && c.time >= {seconds} }}", timeout=timeout)

            def silent(c):
                return c["paused"] or c["level"] < 0.003

            def loud(c, thr=0.02):
                return (not c["paused"]) and c["level"] > thr

            def synced(p, pairs, tol=0.2):
                t = clip(p, "c_a3")["time"]
                return all(abs((clip(p, cid)["time"] - off) - t) < tol for cid, off in pairs)

            # A new browser context (sharing only the sign-in cookies) so the page
            # has never seen a user gesture: Chromium remembers an interaction
            # with the site across same-origin navigations in the same tab.
            setup_page = page

            def fresh_page():
                c = browser.new_context(viewport={"width": 1600, "height": 1000}, storage_state=ctx.storage_state())
                c.add_init_script(STRICT_AUTOPLAY)
                pg = c.new_page()
                pg.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
                pg.goto(f"{BASE}/studio/video?project={proj['id']}&seq={sid_a}")
                pg.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 6", timeout=15000)
                pg.wait_for_selector(".qp")
                pg.wait_for_timeout(800)
                return pg
            page = fresh_page()
            before = probe()
            smp["before_play"] = {"state": before["state"]}
            chk["audio_locked_before_gesture"] = before["state"] in ("none", "suspended")

            page.get_by_role("button", name="Play", exact=True).click()       # the first user gesture
            page.wait_for_timeout(300)
            chk["audio_context_running_after_play"] = probe()["state"] == "running"
            smp["autoplay_denials_before_play"] = page.evaluate("() => window.__autoplayDenied")
            wait_clock(1.0)
            s1 = probe()
            wait_clock(1.6)
            s2 = probe()
            smp["playing_1"], smp["playing_2"] = s1, s2
            chk["multiple_clips_audible_together"] = (loud(clip(s2, "c_a1")) and loud(clip(s2, "c_a2"))
                                                      and loud(clip(s2, "c_a3"), 0.005) and s2["level"] > 0.03)
            chk["plays_from_nonzero_in_point_and_advances"] = (
                clip(s1, "c_a1")["time"] >= 2.9 and clip(s1, "c_a2")["time"] >= 5.9
                and clip(s2, "c_a1")["time"] - clip(s1, "c_a1")["time"] > 0.3
                and clip(s2, "c_a2")["time"] - clip(s1, "c_a2")["time"] > 0.3)
            chk["audio_clips_in_sync"] = synced(s1, [("c_a1", 2), ("c_a2", 5)]) and synced(s2, [("c_a1", 2), ("c_a2", 5)])
            chk["picture_in_sync_with_sound"] = abs(s2["picture"]["time"] - clip(s2, "c_a1")["time"]) < 0.3
            early = clip(s1, "c_a3")
            chk["fade_in_gain_follows_time"] = abs(early["gain"] - early["time"] / 4) < 0.08

            # Track mute
            page.get_by_role("button", name="Mute Music").click()
            page.wait_for_timeout(400)
            p = probe()
            muted_ok = silent(clip(p, "c_a2")) and loud(clip(p, "c_a1"))
            page.get_by_role("button", name="Mute Music").click()
            page.wait_for_timeout(600)
            p2 = probe()
            chk["track_mute"] = muted_ok and loud(clip(p2, "c_a2")) and synced(p2, [("c_a2", 5)], 0.25)
            smp["track_mute"] = {"muted": clip(p, "c_a2"), "unmuted": clip(p2, "c_a2")}

            # Solo
            page.get_by_role("button", name="Solo Tone").click()
            page.wait_for_timeout(400)
            p = probe()
            solo_ok = silent(clip(p, "c_a1")) and silent(clip(p, "c_a2")) and loud(clip(p, "c_a3"))
            page.get_by_role("button", name="Solo Tone").click()
            page.wait_for_timeout(600)
            p2 = probe()
            chk["track_solo"] = solo_ok and loud(clip(p2, "c_a1")) and loud(clip(p2, "c_a2"))
            smp["solo"] = {"soloed": {k: clip(p, k) for k in ("c_a1", "c_a2", "c_a3")}}

            # Clip mute (Inspector)
            page.locator(".tl-clip[data-clip=c_a1]").click(position={"x": 30, "y": 15})
            box = page.locator(".clip-inspector label:has-text('Mute this clip') input")
            box.check()
            page.wait_for_timeout(400)
            p = probe()
            cm_ok = silent(clip(p, "c_a1")) and loud(clip(p, "c_a3"))
            box.uncheck()
            page.wait_for_timeout(600)
            p2 = probe()
            chk["clip_mute"] = cm_ok and loud(clip(p2, "c_a1")) and synced(p2, [("c_a1", 2)], 0.25)

            # Fade: after 4 s the tone is at full gain; earlier it was quieter.
            wait_clock(4.4)
            late = clip(probe(), "c_a3")
            smp["fade"] = {"early": early, "late": late}
            chk["fade_in_audible_ramp"] = (abs(late["gain"] - 1) < 0.01 and late["level"] > 0.04
                                           and early["level"] < 0.6 * late["level"])

            # Seek while playing → every clip and the picture re-seek.
            ruler = page.locator(".tl-ruler").bounding_box()
            pps = 40
            page.mouse.click(ruler["x"] + 7 * pps, ruler["y"] + 10)
            page.wait_for_timeout(500)
            p = probe()
            smp["after_seek_7s"] = p
            chk["seek_while_playing_stays_in_sync"] = (6.9 <= clip(p, "c_a3")["time"] <= 8.0
                                                       and synced(p, [("c_a1", 2), ("c_a2", 5)], 0.25)
                                                       and abs(p["picture"]["time"] - clip(p, "c_a1")["time"]) < 0.3)

            # Cut at 8 s: picture → b-roll, dialogue track → the next audio clip.
            wait_clock(9.0)
            p = probe()
            smp["after_cut"] = p
            t = clip(p, "c_a3")["time"]
            chk["cut_switches_picture_and_sound"] = (
                mid["broll"] in (p["picture"]["src"] or "") and "/derivatives/proxy" in p["picture"]["src"]
                and abs(p["picture"]["time"] - (t - 8)) < 0.3
                and loud(clip(p, "c_a4")) and abs((clip(p, "c_a4")["time"] - 1) - (t - 8)) < 0.2
                and clip(p, "c_a1")["paused"])

            # Seek back into the first clip.
            page.mouse.click(ruler["x"] + 0.5 * pps, ruler["y"] + 10)
            page.wait_for_timeout(600)
            p = probe()
            chk["seek_back_resumes_first_clips"] = (loud(clip(p, "c_a1")) and clip(p, "c_a4")["paused"]
                                                    and mid["talk"] in (p["picture"]["src"] or "")
                                                    and synced(p, [("c_a1", 2), ("c_a2", 5)], 0.25))
            page.screenshot(path=str(OUT / "25-quick-preview-audio.png"))
            page.get_by_role("button", name="Pause", exact=True).click()
            page.wait_for_timeout(300)
            p = probe()
            chk["pause_stops_all_audio"] = all(c["paused"] for c in p["clips"].values())

            # Space as the first gesture in a fresh page.
            page.context.close()
            page = fresh_page()
            st0 = probe()["state"]
            page.keyboard.press("Space")
            page.wait_for_timeout(1200)
            p = probe()
            smp["space_start"] = {"before": st0, "after": p}
            chk["space_key_starts_sound"] = (st0 in ("none", "suspended") and p["state"] == "running"
                                             and loud(clip(p, "c_a1")) and p["level"] > 0.03)
            page.keyboard.press("Space")
            page.context.close()
            page = setup_page

            # ── B. Zoom to Fit on long sequences ───────────────────────────
            def fit_check(sid, n_clips, label):
                page.goto(f"{BASE}/studio/video?project={proj['id']}&seq={sid}")
                # M5 virtualisation: before fitting, only the clips near the view are drawn.
                page.wait_for_function("() => document.querySelectorAll('.tl-clip').length > 0", timeout=30000)
                rev0 = revision(sid)
                page.get_by_role("button", name="Zoom to fit").click()
                page.wait_for_function(f"() => document.querySelectorAll('.tl-clip').length === {n_clips}", timeout=30000)
                page.wait_for_timeout(500)
                geo = page.evaluate("""() => {
                  const sc = document.querySelector('.tl-scroll').getBoundingClientRect()
                  const head = parseFloat(getComputedStyle(document.querySelector('.tl-grid')).getPropertyValue('--tl-head-w')) || 0
                  const lane = document.querySelector('.tl-lane').getBoundingClientRect()
                  const rects = [...document.querySelectorAll('.tl-clip')].map((c) => c.getBoundingClientRect())
                  const first = Math.min(...rects.map((r) => r.left)), last = Math.max(...rects.map((r) => r.right))
                  const ticks = [...document.querySelectorAll('.tl-tick')].map((t) => t.textContent)
                  return { viewLeft: sc.left + head, viewRight: sc.right, laneLeft: lane.left, first, last, ticks }
                }""")
                visible = geo["first"] >= geo["viewLeft"] - 1 and geo["last"] <= geo["viewRight"] + 1
                not_too_small = (geo["last"] - geo["laneLeft"]) >= 0.8 * (geo["viewRight"] - geo["viewLeft"])
                page.screenshot(path=str(OUT / f"26-zoom-fit-{label}.png"))
                # The wheel still zooms around the pointer after fitting.
                mx = (geo["laneLeft"] + geo["last"]) / 2
                sb = page.locator(".tl-scroll").bounding_box()
                long_clip = page.locator(".tl-lane[data-track=t_a2] .tl-clip").last
                w0 = long_clip.bounding_box()["width"]
                page.mouse.move(mx, sb["y"] + 80)
                t_under = (mx - geo["laneLeft"])      # px from 0:00 at the fitted scale
                for _ in range(3):
                    page.keyboard.down("Control"); page.mouse.wheel(0, -100); page.keyboard.up("Control")
                    page.wait_for_timeout(120)
                page.wait_for_timeout(400)
                lane_left2 = page.locator(".tl-lane").first.bounding_box()["x"]
                w1 = long_clip.bounding_box()["width"]
                ratio = w1 / w0 if w0 >= 8 else None
                drift = abs((lane_left2 + t_under * (1.15 ** 3)) - mx)
                rev1 = revision(sid)
                return {"geo": geo, "visible": visible, "not_too_small": not_too_small, "wheel_ratio": ratio,
                        "anchor_drift_px": drift, "rev_before": rev0, "rev_after": rev1}

            def build_long(tl):
                track(tl, "t_v1")["items"] = [vclip("c_b", mid["broll"], 0, 0, 6 * SEC)]
                track(tl, "t_a2")["items"] = [aclip("c_long", mid["long"], 0, 0, LONG_S * SEC)]
            sid_l = new_sequence("16-minute recording", build_long)
            r16 = fit_check(sid_l, 2, "16min")
            results["fit_16min"] = r16
            chk["fit_16min_first_and_last_visible"] = r16["visible"] and r16["not_too_small"]
            chk["fit_16min_wheel_zoom_anchored"] = (r16["wheel_ratio"] is not None and abs(r16["wheel_ratio"] - 1.15 ** 3) < 0.03
                                                    and r16["anchor_drift_px"] <= 2)
            chk["fit_16min_no_revision"] = r16["rev_before"] == r16["rev_after"]

            def build_4h(tl):
                track(tl, "t_v1")["items"] = [vclip("c_b", mid["broll"], 0, 0, 6 * SEC)]
                track(tl, "t_a2")["items"] = [aclip(f"c_{i}", mid["tone440"], i * 20 * SEC, 0, 20 * SEC) for i in range(720)]
            sid_4 = new_sequence("Four hours", build_4h)
            r4 = fit_check(sid_4, 721, "4h")
            results["fit_4h"] = {k: v for k, v in r4.items() if k != "geo"} | {"geo": {k: v for k, v in r4["geo"].items()}}
            chk["fit_4h_first_and_last_visible"] = r4["visible"] and r4["not_too_small"] and "4:00:00" in r4["geo"]["ticks"]
            chk["fit_4h_wheel_zoom_anchored"] = r4["anchor_drift_px"] <= 2
            chk["fit_4h_no_revision"] = r4["rev_before"] == r4["rev_after"]
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except Exception:
            server.kill()
    results["passed"] = sum(1 for v in chk.values() if v)
    results["total"] = len(chk)
    (OUT / "e2e-m3-closeout-results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{results['passed']}/{results['total']}  console errors: {len(results['console_errors'])}")
    return 0 if all(chk.values()) and not results["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
