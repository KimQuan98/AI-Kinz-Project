"""
Phase 3 M6 S3, e2e step 7: the Audio tab in a real Edge browser against a real server (PHASE3_M6_PLAN §10.4).

  1. Mixer and meters: one strip per audio track (role, volume, mute, solo, meter) and a master meter; every meter is
     role="meter" and updates at most 4 times a second while playing.
  2. Master volume in Quick preview: −6 dB on the master fader (keyboard) lowers the measured master level by 6 ±1 dB.
  3. Ducking: "Lower Music under Dialogue" with the dialogue not analysed shows needs_analysis (nothing lowered);
     muting the dialogue clears it (unheard dialogue never blocks), unmuting brings it back; "Analyse" runs the real
     M4 analysis and the status becomes ready. The browser's envelope equals GET /sequences/<sid>/duck-envelope.
  4. Loop to fill: the 10 s music clip loops to the end of the sequence (23 s): "plays 2.3 times", pass markers on the
     timeline, a waveform per pass.
  5. Playback through both loop seams with ducking: the music track (its own meter, after the ducking gain) is 12 ±1.5 dB
     lower inside the speech ranges than outside them; the two-element swap at each wrap is measured (timer lateness
     and the new element's offset from the clock) and reported.
  6. Extract audio: the video's sound becomes "<name> (audio).m4a" in the same project (AAC copy), linked to its source;
     the original's bytes are unchanged; it is prepared like an upload.
  7. Denoise, loudness and limiter say they are heard from M7.

Writes e2e-m6-audio-results.json and screenshots to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_audio_flow.py
"""
import hashlib
import json
import math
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
PORT = 5073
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
    page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")
    token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
    return {"X-CSRFToken": token, "Origin": BASE}


def make_files(d: Path):
    from processors import FFMPEG

    def ff(*a):
        subprocess.run([FFMPEG, "-v", "error", "-y", *a], check=True)
    f = {}
    f["speech"] = d / "speech.wav"
    ff("-i", str(ROOT / "tests" / "fixtures" / "audio" / "speech_tts.wav"), "-ar", "48000", "-ac", "1", str(f["speech"]))
    f["bed"] = d / "bed.wav"                       # 10 s, 300 Hz at −12 dBFS, stereo
    ff("-f", "lavfi", "-i", "sine=frequency=300:sample_rate=48000:duration=10", "-af", "volume=-12dB", "-ac", "2", str(f["bed"]))
    f["av"] = d / "interview.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=4", "-f", "lavfi", "-i", "sine=frequency=500:duration=4",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f["av"]))
    return f


def db(x):
    return 20 * math.log10(x) if x and x > 0 else -100.0


def main() -> int:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m6audio_"))
    files = make_files(tmp)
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
            hdr = register(page, "mixer")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Mix", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(p) for p in files.values()])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 3", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=240000)
            media = {m["filename"]: m for m in page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]}
            SP, BED, AV = media["speech.wav"]["id"], media["bed.wav"]["id"], media["interview.mp4"]["id"]
            notes["channels"] = {k: v.get("audio_channels") for k, v in media.items()}
            chk["media_reports_channels"] = media["bed.wav"].get("audio_channels") == 2 and media["speech.wav"].get("audio_channels") == 1

            s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": "Interview mix"}).json()
            sid = s["sequence"]["id"]
            tl = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]
            tr = {t["id"]: t for t in tl["tracks"]}
            tr["t_a1"]["items"] = [{"id": "c_d", "media_id": SP, "start_us": 1 * S, "in_us": 0, "out_us": 22 * S}]
            tr["t_a2"]["items"] = [{"id": "c_m", "media_id": BED, "start_us": 0, "in_us": 0, "out_us": 10 * S}]
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": tl, "reason": "manual", "label": "setup"})
            assert r.ok, r.text()[:300]

            probe = lambda: page.evaluate("() => window.__aikinzAudio()")  # noqa: E731

            def server_doc():
                return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()

            def saved():
                page.wait_for_timeout(1500)
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)

            def go_start():
                page.get_by_role("button", name="Go to start").click(); page.wait_for_timeout(200)

            def play():
                page.get_by_role("button", name="Play", exact=True).click()

            def pause():
                b = page.get_by_role("button", name="Pause", exact=True)
                if b.count():
                    b.click()
                page.wait_for_timeout(200)

            def master_level(seconds=1.5):
                """Mean RMS of the master analyser while playing (sampled every 50 ms after 0.4 s)."""
                return page.evaluate(f"""async () => {{
                    await new Promise((r) => setTimeout(r, 400)); const v = []
                    const t0 = performance.now()
                    while (performance.now() - t0 < {seconds * 1000}) {{ v.push(window.__aikinzAudio().level); await new Promise((r) => setTimeout(r, 50)) }}
                    return v.reduce((a, b) => a + b, 0) / v.length }}""")

            page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            page.wait_for_selector(".tl-clip.audio")
            page.get_by_role("tab", name="Audio").click()
            page.wait_for_selector(".mixer")

            # ── 1. mixer and meters ──
            strips = page.locator(".mx-strip")
            meters = page.locator("[role=meter]")
            chk["mixer_strip_per_track"] = strips.count() == 2 and meters.count() == 3
            chk["meters_have_aria"] = all(meters.nth(i).get_attribute("aria-valuemin") == "-60" and meters.nth(i).get_attribute("aria-valuemax") == "0"
                                          for i in range(meters.count()))
            page.screenshot(path=str(OUT / "m6-audio-mixer.png"))

            # ── 2. master volume, measured (the dialogue muted so the steady tone is measured) ──
            page.locator(".mixer").get_by_role("button", name="Mute Dialogue").click(); saved()
            go_start()
            page.evaluate("""() => { window.__meterChanges = 0; const m = document.querySelector('[aria-label="Music level"]')
                new MutationObserver((l) => { window.__meterChanges += l.length }).observe(m, { attributes: true, attributeFilter: ['aria-valuenow'] }) }""")
            play()
            l0 = master_level()
            music_now = page.locator('[aria-label="Music level"]').get_attribute("aria-valuenow")
            changes_2s = page.evaluate("() => window.__meterChanges")
            pause()
            notes["meters"] = {"music_meter_valuenow": music_now, "music_meter_changes_during_play": changes_2s}
            chk["meters_move_while_playing"] = music_now is not None and int(music_now) > -40
            fader = page.get_by_label("Master volume")
            fader.focus()
            for _ in range(12):
                page.keyboard.press("ArrowLeft")
            page.wait_for_timeout(300); saved()
            m_after = server_doc()["timeline"]["master"]["gain_db"]
            go_start(); play()
            l1 = master_level()
            pause()
            notes["master"] = {"level_0db": l0, "level_minus6": l1, "diff_db": db(l1) - db(l0), "saved_gain_db": m_after,
                               "probe_master_gain_db": probe().get("master_gain_db")}
            chk["master_gain_minus6_measured_within_1db"] = m_after == -6.0 and abs((db(l1) - db(l0)) - (-6.0)) <= 1.0
            fader.focus()
            for _ in range(12):
                page.keyboard.press("ArrowRight")
            page.wait_for_timeout(300); saved()
            chk["master_back_to_0"] = server_doc()["timeline"]["master"]["gain_db"] == 0.0
            page.locator(".mixer").get_by_role("button", name="Mute Dialogue").click(); saved()

            # ── 3. ducking: needs_analysis, mute clears it, analyse → ready ──
            page.get_by_label("Lower “Music”").check(); saved()
            st = page.locator("[data-testid=duck-status]")
            chk["needs_analysis_shown"] = st.get_attribute("data-status") == "needs_analysis" and "speech.wav" in st.text_content()
            chk["needs_analysis_no_envelope_in_preview"] = probe()["envelope"]["tracks"] == {}
            st.scroll_into_view_if_needed()
            page.screenshot(path=str(OUT / "m6-audio-needs-analysis.png"))
            g = page.request.get(f"{BASE}/api/v2/sequences/{sid}/duck-envelope").json()
            chk["server_also_needs_analysis"] = g["status"] == "needs_analysis" and g["missing"] == [SP] and g["tracks"] == {}
            page.locator(".mixer").get_by_role("button", name="Mute Dialogue").click(); saved()
            chk["muted_dialogue_clears_needs_analysis"] = page.locator("[data-testid=duck-status]").get_attribute("data-status") == "ready"
            page.locator(".mixer").get_by_role("button", name="Mute Dialogue").click(); saved()
            chk["unmute_brings_it_back"] = page.locator("[data-testid=duck-status]").get_attribute("data-status") == "needs_analysis"
            page.locator("[data-testid=duck-status]").get_by_role("button", name="Analyse it").click()
            page.wait_for_function("() => document.querySelector('[data-testid=duck-status]')?.dataset.status === 'ready'", timeout=180000)
            page.locator("[data-testid=duck-status]").scroll_into_view_if_needed()
            page.screenshot(path=str(OUT / "m6-audio-duck-ready.png"))

            def ts_equals_server():
                saved()
                mine = probe()["envelope"]
                theirs = page.request.get(f"{BASE}/api/v2/sequences/{sid}/duck-envelope").json()
                theirs.pop("revision", None)
                return mine == theirs, mine, theirs
            same, mine, theirs = ts_equals_server()
            notes["envelope_ready"] = {"kind": mine["kind"], "ranges": mine["tracks"].get("t_a2", {}).get("ranges")}
            chk["ts_envelope_equals_server"] = same and mine["status"] == "ready" and len(mine["tracks"]["t_a2"]["ranges"]) >= 2

            # ── 4. loop to fill ──
            page.locator(".tl-clip[data-clip=c_m]").click()
            page.get_by_role("button", name="Loop to fill").click(); saved()
            banner = page.locator(".tl-banner").first.text_content() or ""
            item = next(t for t in server_doc()["timeline"]["tracks"] if t["id"] == "t_a2")["items"][0]
            notes["loop_to_fill"] = {"banner": banner, "item": item}
            chk["loop_to_fill_note"] = "end of the sequence" in banner and "plays 2.3 times" in banner
            chk["loop_saved_exactly"] = item.get("loop") == {"length_us": 23 * S, "phase_us": 0} and item["out_us"] == 10 * S
            page.locator(".tl-tbtn", has_text="Fit").first.click() if page.locator(".tl-tbtn", has_text="Fit").count() else None
            page.wait_for_timeout(400)
            marks = page.locator(".tl-clip[data-clip=c_m] [data-loop-boundary]")
            notes["loop_markers"] = [marks.nth(i).get_attribute("data-loop-boundary") for i in range(marks.count())]
            chk["loop_pass_markers"] = notes["loop_markers"] == [str(10 * S), str(20 * S)]
            chk["loop_waveform_per_pass"] = page.locator(".tl-clip[data-clip=c_m] .loop-seg canvas").count() == 3
            chk["loop_label"] = "loops ×2.3" in (page.locator(".tl-clip[data-clip=c_m] .clip-label").text_content() or "")
            page.screenshot(path=str(OUT / "m6-audio-loop.png"))
            same, mine, theirs = ts_equals_server()
            env = mine["tracks"]["t_a2"]
            chk["ts_envelope_equals_server_after_loop"] = same

            # ── 5. play through both seams with ducking; measure the music track's own level ──
            go_start(); play()
            samples = page.evaluate("""async () => {
                const out = []; const t0 = performance.now()
                while (performance.now() - t0 < 24500) {
                  const p = window.__aikinzAudio(); const d = p.clips['c_d']; const m = p.clips['c_m']
                  out.push({ d: d && !d.paused ? d.time : null, m: m && !m.paused ? m.time : null, lvl: p.tracks.t_a2?.level ?? null, duck: p.tracks.t_a2?.duck_db ?? null,
                             pass: m?.loop?.pass ?? null, el: m?.loop?.element ?? null, playing: m?.loop?.playing ?? null })
                  await new Promise((r) => setTimeout(r, 40))
                }
                return { out, seams: window.__aikinzAudio().seams } }""")
            pause()
            steps = env["steps"]

            def value_at(t_us):
                v = 0.0
                for t, x in steps:
                    if t <= t_us:
                        v = x
                    else:
                        break
                return v
            rng = env["ranges"]
            inside, outside, mism = [], [], 0
            for smp in samples["out"]:
                if smp["m"] is None or smp["lvl"] is None or smp["pass"] is None:
                    continue
                t = int((smp["pass"] * 10 + smp["m"]) * S)       # c_m: start 0, in 0, body 10 s, φ 0: the timeline clock
                deep_in = any(a + 250_000 <= t <= b - 100_000 for a, b in rng)
                far_out = all(t < a - 100_000 or t > b + 500_000 for a, b in rng)   # 20 ms attack, 400 ms release, 43 ms meter window
                if deep_in:
                    inside.append(db(smp["lvl"]))
                elif far_out:
                    outside.append(db(smp["lvl"]))
                if abs((smp["duck"] or 0) - value_at(t)) > 0.5 and not any(a - 60_000 <= t <= b + 460_000 for a, b in rng):
                    mism += 1
            med = lambda v: sorted(v)[len(v) // 2] if v else None  # noqa: E731
            depth = (med(outside) - med(inside)) if inside and outside else None
            passes = sorted({x["pass"] for x in samples["out"] if x["pass"] is not None})
            notes["ducking_measured"] = {"inside_n": len(inside), "outside_n": len(outside), "inside_median_db": med(inside),
                                         "outside_median_db": med(outside), "depth_db": depth, "step_mismatches": mism}
            notes["seams"] = {**samples["seams"], "passes_seen": passes}
            chk["ducking_12db_within_1_5"] = depth is not None and abs(depth - 12.0) <= 1.5
            chk["duck_steps_follow_envelope"] = mism == 0
            sm = samples["seams"]
            chk["loop_seams_swapped_and_measured"] = (sm["count"] == 2 and passes[:3] == [0, 1, 2] and sm["measured"] >= 2
                                                      and sm["offset_ms_max"] <= 60 and sm["late_ms_max"] <= 50)

            # ── 6. extract audio ──
            orig_before = hashlib.sha256(page.request.get(f"{BASE}/api/v2/media/{AV}/file").body()).hexdigest()
            page.keyboard.press("Escape")
            page.locator(".rail-list .thumb", has_text="interview.mp4").click()
            page.get_by_role("tab", name="Audio").click()
            page.get_by_role("button", name="Extract audio").click()
            page.wait_for_function("() => document.querySelector('[data-testid=extract-status]')?.textContent.includes('Added')", timeout=120000)
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 4", timeout=30000)
            page.locator("[data-testid=extract-status]").scroll_into_view_if_needed()
            page.screenshot(path=str(OUT / "m6-audio-extract.png"))
            ms = page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]
            new = [m for m in ms if m["filename"] == "interview (audio).m4a"]
            orig_after = hashlib.sha256(page.request.get(f"{BASE}/api/v2/media/{AV}/file").body()).hexdigest()
            notes["extract"] = {"new": new[0] if new else None, "sha_before": orig_before, "sha_after": orig_after}
            chk["extract_new_file_in_project"] = bool(new) and new[0]["media_type"] == "audio"
            chk["extract_original_unchanged"] = orig_before == orig_after
            if new:
                page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=120000)
                d = page.request.get(f"{BASE}/api/v2/media/{new[0]['id']}/derivatives").json()
                chk["extract_prepared"] = d["state"] == "ready"

            # ── 7. M7 labels ──
            page.locator(".tl-clip[data-clip=c_d]").click()
            page.get_by_role("tab", name="Audio").click()
            labels = page.locator(".m7-label").all_text_contents()
            notes["m7_labels"] = labels
            chk["m7_labels_for_denoise_loudness_limiter"] = (any("Noise reduction" in x and "M7" in x for x in labels)
                                                            and any("Loudness and limiter" in x and "M7" in x for x in labels))
            page.screenshot(path=str(OUT / "m6-audio-clip.png"))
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
    (OUT / "e2e-m6-audio-results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    for k, v in results["checks"].items():
        print("PASS" if v else "FAIL", k)
    print(json.dumps(results["notes"].get("ducking_measured")), json.dumps(results["notes"].get("seams")),
          json.dumps(results["notes"].get("master")))
    print(f"{sum(map(bool, results['checks'].values()))}/{len(results['checks'])}  console errors: {len(results['console_errors'])}")
    bad = results.get("error") or results["console_errors"] or not all(results["checks"].values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
