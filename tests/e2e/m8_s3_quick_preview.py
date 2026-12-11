"""
M8 S3 owner-approved Quick preview corrections (PHASE3_M8_PLAN.md §4.0), in a real Edge browser against a real server.
Not part of pytest.

  A. S3-F1, a paused preview does not seek again and again (one 20 s 640x360 30 fps file with a tone; one linked
     clip, source 5-15 s, at 0 s on the timeline; preparing is off, so the picture plays the original file):
       - the initial seek still happens: the shown picture element is set to the clip's source time (5 s) and
         shows that frame;
       - paused and idle for 3 s: no video seeking event and no currentTime assignment to any media element
         (video or audio);
       - moving the playhead while paused (three ruler clicks and one frame step with the right arrow, from a frame-aligned playhead) still seeks
         the shown element to in + playhead, to 1 ms, and the seek completes; idle again afterwards;
       - playback is unchanged: while playing, the shown picture and the clip's audio element play and advance
         with the clock; after Pause the picture is placed at the paused playhead.
  B. S3-F2, the preview copy that becomes available while Quick preview is open (preparing is off at upload; the
     app's prepare job is started through the API while the sequence stays open, the same clip under the playhead):
       - paused (a 20 s file, clip source 3-13 s, playhead moved to about 4 s): the shown element starts on the
         original file (/file), then switches to the proxy URL that the derivatives API reports, seeked to
         in + playhead (1 ms) with that frame shown; still paused, playhead unchanged, the same two picture
         elements (Quick preview not remounted), the old element hidden;
       - playing (a 60 s file, clip source 0-60 s, Play pressed before the prepare job): the switch happens while
         playing; afterwards still playing, the shown proxy element plays and follows the clock (0.3 s), the
         clip's audio element plays and follows the clock (0.15 s);
       - proxy already available (the paused sequence opened again): the shown element ends on the proxy at the
         playhead's source time; Play then follows the clock. Whether /file was requested first is recorded.

Media currentTime assignments are counted by wrapping the HTMLMediaElement.prototype currentTime setter in an init
script (audio elements of the preview are not in the document); seeking/seeked events of the picture elements by a
capture listener on the document.

Writes e2e-m8-s3-quick-preview-results.json and m8-s3-qp-*.png to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\m8_s3_quick_preview.py [--headed]
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tests" / "e2e")]
from phase3_m6_audio_flow import wait_up  # noqa: E402

OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5085
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
FPS = 30
IN_S = 5.0                     # the clip's source in point (section A)

COUNTERS = r"""
(() => {
  const d = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'currentTime')
  const Q = window.__qp = { sets: {}, seeking: 0, seeked: 0, log: [] }
  Object.defineProperty(HTMLMediaElement.prototype, 'currentTime', {
    configurable: true, get: d.get,
    set(v) {
      Q.sets[this.tagName] = (Q.sets[this.tagName] || 0) + 1
      if (Q.log.length < 400) Q.log.push({ tag: this.tagName, v, t: performance.now(), src: this.dataset.src || null })
      d.set.call(this, v)
    },
  })
  for (const type of ['seeking', 'seeked']) {
    document.addEventListener(type, (e) => { if (e.target instanceof HTMLVideoElement) Q[type] += 1 }, true)
  }
  Q.snap = () => ({ video_sets: Q.sets.VIDEO || 0, audio_sets: Q.sets.AUDIO || 0, seeking: Q.seeking, seeked: Q.seeked })
})()
"""

SHOWN = """() => {
  const v = [...document.querySelectorAll('.qp-frame video')].find((x) => x.style.visibility === 'visible')
  return v ? { src: v.dataset.src || null, time: v.currentTime, paused: v.paused, seeking: v.seeking,
               ready: v.readyState } : null }"""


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


def make_video(path: Path, seconds: int):
    from processors import FFMPEG
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=640x360:r={FPS}:d={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:d={seconds}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", str(FPS), "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def main() -> int:
    from playwright.sync_api import sync_playwright
    headed = "--headed" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m8qp_"))
    clip_a = make_video(tmp / "paused.mp4", 20)
    clip_b = make_video(tmp / "late.mp4", 20)
    clip_c = make_video(tmp / "live.mp4", 60)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen"),
           "AIKINZ_AUTO_PREPARE": "0"}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"browser": None, "console_errors": [], "checks": {}, "notes": {}}
    chk, notes = results["checks"], results["notes"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=not headed)
            results["browser"] = f"Microsoft Edge {browser.version} ({'headed' if headed else 'headless'})"
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, device_scale_factor=1)
            ctx.add_init_script(COUNTERS)
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            page.on("pageerror", lambda e: results["console_errors"].append(f"pageerror: {e}"))
            hdr = register(page, "qpcheck")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "QP", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(clip_a), str(clip_b), str(clip_c)])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 3", timeout=60000)
            media = {m["filename"]: m for m in page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]}
            MA, MB, MC = (media[n]["id"] for n in ("paused.mp4", "late.mp4", "live.mp4"))
            requests = []
            page.on("request", lambda q: requests.append(q.url))

            def new_sequence(name, mid, a, b):
                s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": name}).json()
                tl = s["timeline"]
                common = {"media_id": mid, "link": "l_0", "start_us": 0, "in_us": int(a * S), "out_us": int(b * S),
                          "speed": 1}
                next(t for t in tl["tracks"] if t["id"] == "t_v1")["items"] = [{**common, "id": "c_v"}]
                next(t for t in tl["tracks"] if t["id"] == "t_a1")["items"] = [{**common, "id": "c_a"}]
                r = page.request.put(f"{BASE}/api/v2/sequences/{s['sequence']['id']}/timeline", headers=hdr,
                                     data={"base_revision": 1, "timeline": tl, "reason": "manual"})
                assert r.ok, r.text()[:300]
                return s["sequence"]["id"]

            def open_seq(sid):
                page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
                page.wait_for_selector('[data-clip="c_v"]', timeout=60000)
                page.wait_for_selector(".qp-frame video", state="attached")
                page.get_by_role("button", name="Zoom to fit").click()
                page.wait_for_timeout(300)

            def snap():
                return page.evaluate("() => window.__qp.snap()")

            def idle(ms):
                a = snap(); page.wait_for_timeout(ms); b = snap()
                return {k: b[k] - a[k] for k in a} | {"window_ms": ms}

            def playhead_us():
                return page.evaluate("() => window.__aikinzAudio().clock_us")

            def shown_at(source_s, timeout=10000):
                """Waits until the shown picture element has finished seeking to source_s (1 ms) and has a frame."""
                try:
                    page.wait_for_function(f"""() => {{ const v = ({SHOWN})()
                        return v && !v.seeking && v.ready >= 2 && Math.abs(v.time - {source_s}) <= 0.001 }}""",
                                           timeout=timeout, polling=50)
                    return True
                except Exception:  # noqa: BLE001
                    return False

            def ruler_click(frac):
                ruler = page.locator(".tl-ruler").bounding_box()
                corner = page.locator(".tl-corner").bounding_box()
                x0 = corner["x"] + corner["width"] + 4
                x1 = min(ruler["x"] + ruler["width"], page.viewport_size["width"]) - 4
                page.mouse.click(x0 + frac * (x1 - x0), ruler["y"] + ruler["height"] / 2)

            # ═══ A. S3-F1: paused preview ═══
            sid_a = new_sequence("Paused", MA, IN_S, IN_S + 10)
            open_seq(sid_a)
            chk["A_initial_seek_shows_in_point"] = shown_at(IN_S, 20000)
            log = page.evaluate("() => window.__qp.log.slice(0, 20)")
            first_video = next((e for e in log if e["tag"] == "VIDEO"), None)
            notes["A_initial_first_video_assignment"] = first_video
            chk["A_initial_seek_assigned_in_point"] = first_video is not None and abs(first_video["v"] - IN_S) <= 0.001
            notes["A_shown_after_open"] = page.evaluate(SHOWN)
            page.wait_for_timeout(1000)
            notes["A_idle_after_open"] = rest = idle(3000)
            chk["A_idle_no_video_seeking"] = rest["seeking"] == 0
            chk["A_idle_no_currentTime_assignment"] = rest["video_sets"] == 0 and rest["audio_sets"] == 0
            page.screenshot(path=str(OUT / "m8-s3-qp-paused.png"))

            moves = []
            for frac in (0.25, 0.6, 0.1):
                before = snap()
                ruler_click(frac)
                page.wait_for_timeout(150)
                ph = playhead_us()
                want = IN_S + ph / S
                ok = shown_at(want)
                after = snap()
                moves.append({"how": f"ruler {frac}", "playhead_us": ph, "want_s": round(want, 6), "shown": page.evaluate(SHOWN),
                              "ok": ok, "seeked": after["seeked"] - before["seeked"]})
            page.keyboard.press("ArrowRight")          # a ruler click is off the frame grid: the first step snaps to it
            page.wait_for_timeout(150)
            shown_at(IN_S + playhead_us() / S)
            ph0 = playhead_us()
            before = snap()
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(150)
            ph = playhead_us()
            want = IN_S + ph / S
            ok = shown_at(want)
            after = snap()
            moves.append({"how": "ArrowRight", "playhead_from_us": ph0, "playhead_us": ph, "want_s": round(want, 6),
                          "shown": page.evaluate(SHOWN), "ok": ok, "seeked": after["seeked"] - before["seeked"]})
            notes["A_moves"] = moves
            chk["A_frame_step_moved_one_frame"] = abs((ph - ph0) - S / FPS) <= 1
            chk["A_paused_moves_update_the_frame"] = all(m["ok"] and m["seeked"] >= 1 for m in moves)
            page.wait_for_timeout(1000)
            notes["A_idle_after_moves"] = rest = idle(3000)
            chk["A_idle_after_moves_no_seek"] = rest["seeking"] == 0 and rest["video_sets"] == 0 and rest["audio_sets"] == 0

            # playback is unchanged
            page.get_by_role("button", name="Go to start").click()
            page.wait_for_timeout(300)
            shown_at(IN_S)
            page.get_by_role("button", name="Play", exact=True).click()
            page.wait_for_timeout(1500)
            samples = page.evaluate(f"""async () => {{
                const out = []
                for (let i = 0; i < 3; i++) {{
                  const p = window.__aikinzAudio(), v = ({SHOWN})()
                  out.push({{ clock: p.clock_us, pic: v, audio: p.clips?.c_a ? {{ time: p.clips.c_a.time, paused: p.clips.c_a.paused }} : null }})
                  await new Promise((r) => setTimeout(r, 500))
                }}
                return out }}""")
            notes["A_playing_samples"] = samples
            pic_ok = all(s["pic"] and not s["pic"]["paused"] and abs(s["pic"]["time"] - (IN_S + s["clock"] / S)) <= 0.3
                         for s in samples)
            aud_ok = all(s["audio"] and not s["audio"]["paused"] and abs(s["audio"]["time"] - (IN_S + s["clock"] / S)) <= 0.15
                         for s in samples)
            adv = samples[-1]["pic"]["time"] - samples[0]["pic"]["time"] if all(s["pic"] for s in samples) else 0
            chk["A_playing_picture_follows_clock"] = pic_ok and 0.7 <= adv <= 1.3
            chk["A_playing_audio_follows_clock"] = aud_ok
            page.get_by_role("button", name="Pause", exact=True).click()
            page.wait_for_timeout(400)
            ph = playhead_us()
            chk["A_after_pause_picture_at_playhead"] = shown_at(IN_S + ph / S)
            notes["A_after_pause"] = {"playhead_us": ph, "shown": page.evaluate(SHOWN)}
            page.wait_for_timeout(1000)
            notes["A_idle_after_pause"] = rest = idle(3000)
            chk["A_idle_after_pause_no_seek"] = rest["seeking"] == 0 and rest["video_sets"] == 0 and rest["audio_sets"] == 0

            # ═══ B. S3-F2: the proxy becomes available while Quick preview is open ═══
            def proxy_url(mid):
                d = page.request.get(f"{BASE}/api/v2/projects/{pid}/derivatives").json()["media"].get(mid) or {}
                return ((d.get("derivatives") or {}).get("proxy") or {}).get("url")

            def prepare(mid):
                r = page.request.post(f"{BASE}/api/v2/media/{mid}/prepare", headers=hdr)
                assert r.ok, r.text()[:300]
                for _ in range(360):
                    u = proxy_url(mid)
                    if u:
                        return u
                    page.wait_for_timeout(500)
                raise RuntimeError("the proxy was not made")

            def shows_src(url, timeout=30000):
                try:
                    page.wait_for_function(f"() => ({SHOWN})()?.src === {json.dumps(url)}", timeout=timeout, polling=50)
                    return True
                except Exception:  # noqa: BLE001
                    return False

            tag = "() => document.querySelectorAll('.qp-frame video').forEach((v, i) => { v.__qpTag = 'el' + i })"
            tags = "() => [...document.querySelectorAll('.qp-frame video')].map((v) => v.__qpTag || null)"
            in_b = 3.0
            chk["B_original_has_no_proxy_yet"] = proxy_url(MB) is None
            sid_b = new_sequence("Late proxy", MB, in_b, in_b + 10)
            open_seq(sid_b)
            ruler_click(0.1)
            page.wait_for_timeout(150)
            ph_b = playhead_us()
            want_b = in_b + ph_b / S
            chk["B_paused_starts_on_original_file"] = shown_at(want_b, 20000) and (page.evaluate(SHOWN) or {}).get(
                "src") == f"/api/v2/media/{MB}/file"
            page.evaluate(tag)
            notes["B_paused_before"] = {"playhead_us": ph_b, "want_s": round(want_b, 6), "shown": page.evaluate(SHOWN)}
            purl = prepare(MB)
            notes["B_proxy_url"] = purl
            switched = shows_src(purl)
            chk["B_paused_switches_to_proxy"] = switched
            chk["B_paused_proxy_seeked_to_source_time"] = switched and shown_at(want_b)
            notes["B_paused_after"] = {"playhead_us": playhead_us(), "shown": page.evaluate(SHOWN),
                                       "elements": page.evaluate(tags), "pictures": page.evaluate(
                                           "() => window.__aikinzAudio().pictures")}
            pics = notes["B_paused_after"]["pictures"]
            chk["B_paused_state_kept"] = (page.get_by_role("button", name="Play", exact=True).count() == 1
                                          and abs(playhead_us() - ph_b) < 1
                                          and notes["B_paused_after"]["elements"] == ["el0", "el1"]
                                          and sum(1 for x in pics if x["visible"]) == 1
                                          and all(x["paused"] for x in pics))
            page.screenshot(path=str(OUT / "m8-s3-qp-proxy-switch.png"))
            page.wait_for_timeout(1000)
            notes["B_idle_after_switch"] = rest = idle(2000)
            chk["B_idle_after_switch_no_seek"] = rest["seeking"] == 0 and rest["video_sets"] == 0

            # playing while the proxy arrives
            sid_c = new_sequence("Proxy while playing", MC, 0, 60)
            open_seq(sid_c)
            shown_at(0.0, 20000)
            page.get_by_role("button", name="Play", exact=True).click()
            page.wait_for_timeout(1000)
            notes["B_playing_before"] = page.evaluate(SHOWN)
            chk["B_playing_starts_on_original_file"] = (notes["B_playing_before"] or {}).get("src") == f"/api/v2/media/{MC}/file"
            purl_c = prepare(MC)
            switched = shows_src(purl_c)
            chk["B_playing_switches_to_proxy"] = switched
            page.wait_for_timeout(1000)
            samples = page.evaluate(f"""async () => {{
                const out = []
                for (let i = 0; i < 3; i++) {{
                  const p = window.__aikinzAudio(), v = ({SHOWN})()
                  out.push({{ clock: p.clock_us, pic: v, audio: p.clips?.c_a ? {{ time: p.clips.c_a.time, paused: p.clips.c_a.paused, src: p.clips.c_a.src }} : null }})
                  await new Promise((r) => setTimeout(r, 500))
                }}
                return out }}""")
            notes["B_playing_after"] = samples
            still_playing = page.get_by_role("button", name="Pause", exact=True).count() == 1
            chk["B_playing_state_kept"] = still_playing
            chk["B_playing_proxy_follows_clock"] = switched and all(
                s["pic"] and s["pic"]["src"] == purl_c and not s["pic"]["paused"]
                and abs(s["pic"]["time"] - s["clock"] / S) <= 0.3 for s in samples)
            chk["B_playing_audio_follows_clock"] = all(
                s["audio"] and not s["audio"]["paused"] and abs(s["audio"]["time"] - s["clock"] / S) <= 0.15 for s in samples)
            if still_playing:
                page.get_by_role("button", name="Pause", exact=True).click()
            page.wait_for_timeout(300)

            # proxy already available
            n_req = len(requests)
            open_seq(sid_b)
            page.wait_for_timeout(500)
            ph = playhead_us()
            want = in_b + ph / S
            chk["B_available_shows_proxy_at_source_time"] = shows_src(purl, 20000) and shown_at(want)
            notes["B_available"] = {"playhead_us": ph, "shown": page.evaluate(SHOWN),
                                    "original_file_requested": any(f"/api/v2/media/{MB}/file" in u for u in requests[n_req:])}
            page.get_by_role("button", name="Play", exact=True).click()
            page.wait_for_timeout(1200)
            smp = page.evaluate(f"() => ({{ clock: window.__aikinzAudio().clock_us, pic: ({SHOWN})() }})")
            notes["B_available_playing"] = smp
            chk["B_available_plays_proxy"] = (smp["pic"] and smp["pic"]["src"] == purl and not smp["pic"]["paused"]
                                              and abs(smp["pic"]["time"] - (in_b + smp["clock"] / S)) <= 0.3)
            page.get_by_role("button", name="Pause", exact=True).click()
            page.wait_for_timeout(300)
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except Exception:  # noqa: BLE001
            server.kill()
    results["passed"] = sum(1 for v in results["checks"].values() if v)
    results["total"] = len(results["checks"])
    ok = results["passed"] == results["total"] and not results["console_errors"]
    (OUT / "e2e-m8-s3-quick-preview-results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    print(json.dumps(results, indent=1))
    print(f"{results['passed']}/{results['total']} checks, {len(results['console_errors'])} console errors",
          "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
