"""
Phase 3 M6 S3 review follow-up: Quick preview audio in a real Edge browser against a real server (PHASE3_M6_PLAN §10.5).
The zero-phase Loop-to-fill scenario stays in phase3_m6_audio_flow.py as its own regression case.

  A. A loop with a non-zero phase (φ = 3 s): a 10 s body whose level rises 3 dB a second (−36 → −6 dBFS) loops to
     23 s starting 3 s into the body. Checked independently of the app's own loop maths, from the playback clock
     (window.__aikinzAudio().clock_us) and the formula source = in + ((φ + t − start) mod B):
       - the initial partial pass (source 3 → 10 s, 7 s long), then swaps at 7 s and 17 s (pass markers too);
       - each swap: timer lateness and the new element's source position against the expected clock (seam log);
       - between seams, the playing element's currentTime against the expected source position;
       - what is heard: the track meter follows the ramp of the expected source position (so the first pass really
         starts at 3 s and each later pass at 0 s), with no gap at the seams, one element playing between seams.
  B. Track fader and Solo through the Web Audio path (the track meters are after each track's gain):
       - Music volume −6 dB (keyboard) lowers the Music meter by 6 ±1 dB; Dialogue is unchanged (±1 dB);
       - Solo Music: Dialogue is silent, Music unchanged; Solo Dialogue instead: Music silent, Dialogue back;
       - reload: the saved gain and solo are shown and heard (Music silent while Dialogue is soloed; −6 dB after
         unsoloing).

Writes e2e-m6-audio-review-results.json and screenshots to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_audio_review.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tests" / "e2e")]
from phase3_m6_audio_flow import db, wait_up  # noqa: E402

OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5074
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
PHI = 3 * S                 # the loop's phase
BODY = 10 * S
LOOP_LEN = 23 * S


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
    f["ramp"] = d / "ramp.wav"                     # 10 s, 300 Hz (lavfi sine: peak 1/8), rising 3 dB a second
    ff("-f", "lavfi", "-i", "sine=frequency=300:sample_rate=48000:duration=10",
       "-af", "volume='pow(10,(-36+3*t)/20)':eval=frame,aformat=sample_fmts=flt", "-ac", "2", "-c:a", "pcm_f32le", str(f["ramp"]))
    return f


class Ramp:
    """The ramp's own level, measured from the decoded file: the RMS of the 2048 samples (the browser meter's window)
    ending at a source time."""
    def __init__(self, path: Path):
        import numpy as np
        from processors import FFMPEG
        raw = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-ar", "48000", "-f", "f32le", "-"],
                             check=True, capture_output=True).stdout
        x = np.frombuffer(raw, dtype=np.float32).astype(np.float64)[0::2]      # left (L = R; no FFmpeg downmix gain)
        c = np.concatenate([[0.0], np.cumsum(x * x)])
        self.c, self.n = c, len(x)

    def db(self, source_s):
        b = max(2048, min(self.n, int(round(source_s * 48000))))
        return db(((self.c[b] - self.c[b - 2048]) / 2048) ** 0.5)


def expected_source(t_us):
    """in + ((φ + t − start) mod B) and the pass, for c_r (start 0, in 0)."""
    k = PHI + max(0, min(LOOP_LEN - 1, t_us))
    return (k % BODY) / S, k // BODY


def main() -> int:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m6review_"))
    files = make_files(tmp)
    ramp = Ramp(files["ramp"])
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
            hdr = register(page, "reviewer")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Review", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(p) for p in files.values()])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 3", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=240000)
            media = {m["filename"]: m for m in page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]}
            SP, BED, RAMP = media["speech.wav"]["id"], media["bed.wav"]["id"], media["ramp.wav"]["id"]

            def new_sequence(name, a1_items, a2_items):
                s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": name}).json()
                sid = s["sequence"]["id"]
                tl = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]
                tr = {t["id"]: t for t in tl["tracks"]}
                tr["t_a1"]["items"], tr["t_a2"]["items"] = a1_items, a2_items
                r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                     data={"base_revision": 1, "timeline": tl, "reason": "manual", "label": "setup"})
                assert r.ok, r.text()[:300]
                return sid

            def server_doc(sid):
                return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()

            def saved():
                page.wait_for_timeout(1500)
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)

            def open_seq(sid):
                page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
                page.wait_for_selector(".tl-clip.audio")
                page.get_by_role("tab", name="Audio").click()
                page.wait_for_selector(".mixer")

            def go_start():
                page.get_by_role("button", name="Go to start").click(); page.wait_for_timeout(200)

            def play():
                page.get_by_role("button", name="Play", exact=True).click()

            def pause():
                b = page.get_by_role("button", name="Pause", exact=True)
                if b.count():
                    b.click()
                page.wait_for_timeout(200)

            # ═══ A. loop with φ = 3 s ═══
            sid_a = new_sequence("Phase loop", [], [{"id": "c_r", "media_id": RAMP, "start_us": 0, "in_us": 0, "out_us": BODY,
                                                     "loop": {"length_us": LOOP_LEN, "phase_us": PHI}}])
            item = next(t for t in server_doc(sid_a)["timeline"]["tracks"] if t["id"] == "t_a2")["items"][0]
            chk["A_loop_saved_with_phase"] = item.get("loop") == {"length_us": LOOP_LEN, "phase_us": PHI}
            open_seq(sid_a)
            page.locator(".tl-tbtn", has_text="Fit").first.click() if page.locator(".tl-tbtn", has_text="Fit").count() else None
            page.wait_for_timeout(400)
            marks = page.locator(".tl-clip[data-clip=c_r] [data-loop-boundary]")
            notes["A_loop_markers"] = [marks.nth(i).get_attribute("data-loop-boundary") for i in range(marks.count())]
            chk["A_pass_markers_at_7s_17s"] = notes["A_loop_markers"] == [str(BODY - PHI), str(2 * BODY - PHI)]
            page.screenshot(path=str(OUT / "m6-audio-phase-loop.png"))
            go_start(); play()
            run = page.evaluate("""async () => {
                const out = []; const t0 = performance.now()
                while (performance.now() - t0 < 23800) {
                  const p = window.__aikinzAudio(); const m = p.clips['c_r']
                  out.push({ clock: p.clock_us, src: m && !m.paused ? m.time : null, pass: m?.loop?.pass ?? null,
                             el: m?.loop?.element ?? null, playing: m?.loop?.playing ?? null, lvl: p.tracks.t_a2?.level ?? null })
                  await new Promise((r) => setTimeout(r, 20))
                }
                return { out, seams: window.__aikinzAudio().seams } }""")
            pause()
            out, seams = run["out"], run["seams"]
            wraps = [BODY - PHI, 2 * BODY - PHI]                           # 7 s, 17 s
            near = lambda t, w: any(abs(t - x) <= w for x in wraps)        # noqa: E731
            live = [x for x in out if x["src"] is not None and x["clock"] is not None and 300_000 <= x["clock"] <= LOOP_LEN - 300_000]

            # the initial partial pass: source 3 s → 10 s while the clock goes 0 → 7 s
            first = [x for x in live if x["clock"] < wraps[0] - 150_000]
            first_err = [abs(x["src"] - expected_source(x["clock"])[0]) for x in first]
            notes["A_first_pass"] = {"samples": len(first), "first_source_s": first[0]["src"] if first else None,
                                     "first_clock_us": first[0]["clock"] if first else None,
                                     "last_source_s": first[-1]["src"] if first else None,
                                     "err_ms_max": round(max(first_err) * 1000, 1) if first_err else None}
            chk["A_initial_partial_pass_starts_at_phase"] = (bool(first) and all(x["pass"] == 0 for x in first)
                                                            and abs(first[0]["src"] - (PHI + first[0]["clock"]) / S) <= 0.1
                                                            and first[-1]["src"] > 9.5)

            # every sample away from the seams: the playing element is at the expected source position
            steady = [x for x in live if not near(x["clock"], 150_000)]
            errs = sorted(abs(x["src"] - expected_source(x["clock"])[0]) * 1000 for x in steady)
            pass_ok = all(x["pass"] == expected_source(x["clock"])[1] for x in steady)
            one_playing = all(x["playing"] == 1 for x in steady)
            notes["A_position"] = {"samples": len(steady), "err_ms_median": round(errs[len(errs) // 2], 1) if errs else None,
                                   "err_ms_p95": round(errs[int(len(errs) * 0.95)], 1) if errs else None,
                                   "err_ms_max": round(errs[-1], 1) if errs else None, "pass_matches_formula": pass_ok,
                                   "one_element_playing": one_playing}
            chk["A_position_follows_expected_clock"] = bool(errs) and errs[len(errs) // 2] <= 50 and errs[-1] <= 150 and pass_ok
            chk["A_one_element_between_seams"] = one_playing
            passes = sorted({x["pass"] for x in out if x["pass"] is not None})
            elements = [x["el"] for x in steady]
            el_by_pass = {p: sorted({x["el"] for x in steady if x["pass"] == p}) for p in (0, 1, 2)}
            notes["A_passes"] = {"passes_seen": passes, "element_by_pass": el_by_pass}
            chk["A_passes_0_1_2_alternate_elements"] = (passes == [0, 1, 2] and all(len(v) == 1 for v in el_by_pass.values())
                                                        and el_by_pass[0] != el_by_pass[1] and el_by_pass[1] != el_by_pass[2]
                                                        and len(elements) > 0)

            # the seam log: two timer swaps at 7 s and 17 s, each measured
            log = [e for e in seams.get("log", []) if e["clip"] == "c_r"]
            notes["A_seams"] = {k: v for k, v in seams.items() if k != "log"} | {"log": log}
            chk["A_two_swaps_at_the_phase_shifted_wraps"] = ([e["pass"] for e in log] == [1, 2]
                                                            and [e["wrap_us"] for e in log] == wraps)
            chk["A_swap_lateness_within_50ms"] = len(log) == 2 and all(e["late_ms"] <= 50 for e in log)
            chk["A_new_element_offset_within_60ms"] = len(log) == 2 and all(e["offset_ms"] is not None and e["offset_ms"] <= 60 for e in log)
            chk["A_new_pass_starts_at_body_start"] = len(log) == 2 and all(e["source_s"] is not None and e["source_s"] < 0.2 for e in log)

            # what is heard: the meter follows the ramp of the expected source position
            heard = [x for x in live if x["lvl"] and not near(x["clock"], 100_000)]
            res = sorted(db(x["lvl"]) - ramp.db(expected_source(x["clock"])[0]) for x in heard)
            med = res[len(res) // 2] if res else None
            within = sum(1 for r in res if abs(r - med) <= 1.5) / len(res) if res else 0
            floor_db = ramp.db(0) - 6                                       # quieter than the body start = a gap
            gaps = {}
            for w in wraps:
                around = [db(x["lvl"]) for x in out if x["clock"] is not None and abs(x["clock"] - w) <= 150_000]
                gaps[str(w)] = round(min(around), 1) if around else None
            jump = {}
            for w in wraps:
                before = [db(x["lvl"]) for x in out if x["clock"] is not None and w - 300_000 <= x["clock"] <= w - 120_000 and x["lvl"]]
                after = [db(x["lvl"]) for x in out if x["clock"] is not None and w + 120_000 <= x["clock"] <= w + 300_000 and x["lvl"]]
                jump[str(w)] = {"before_db": round(sum(before) / len(before), 1) if before else None,
                                "after_db": round(sum(after) / len(after), 1) if after else None}
            notes["A_heard"] = {"samples": len(res), "residual_median_db": round(med, 2) if med is not None else None,
                                "within_1_5db": round(within, 3), "file_db_at_0s_and_10s": [round(ramp.db(0), 1), round(ramp.db(10), 1)],
                                "gap_floor_db": round(floor_db, 1), "min_level_db_within_150ms_of_seam": gaps, "levels_at_seams": jump}
            chk["A_heard_level_follows_expected_source"] = med is not None and abs(med) <= 1.5 and within >= 0.95
            chk["A_no_gap_at_seams"] = all(v is not None and v > floor_db for v in gaps.values())
            chk["A_heard_jump_end_to_start_at_each_seam"] = all(
                v["before_db"] is not None and v["after_db"] is not None and v["before_db"] - v["after_db"] >= 24 for v in jump.values())

            # ═══ B. track fader and Solo ═══
            sid_b = new_sequence("Fader and solo", [{"id": "c_d", "media_id": SP, "start_us": 1 * S, "in_us": 0, "out_us": 22 * S}],
                                 [{"id": "c_m", "media_id": BED, "start_us": 0, "in_us": 0, "out_us": 10 * S}])
            open_seq(sid_b)

            def levels():
                """Mean RMS of each track meter and the master, 1.5 → 7.5 s from the start (same audio every run)."""
                go_start(); play()
                r = page.evaluate("""async () => {
                    const v = { d: [], m: [], master: [], dm: [] }; const t0 = performance.now()
                    while (performance.now() - t0 < 7600) {
                      const p = window.__aikinzAudio()
                      if (p.clock_us >= 1500000 && p.clock_us <= 7500000) {
                        v.d.push(p.tracks.t_a1?.level ?? 0); v.m.push(p.tracks.t_a2?.level ?? 0); v.master.push(p.level)
                        v.dm.push(Number(document.querySelector('[aria-label="Dialogue level"]')?.getAttribute('aria-valuenow')))
                      }
                      await new Promise((r) => setTimeout(r, 25))
                    }
                    const mean = (a) => a.length ? a.reduce((x, y) => x + y, 0) / a.length : 0
                    return { d: mean(v.d), m: mean(v.m), master: mean(v.master), n: v.d.length, dialogue_meter_max: Math.max(...v.dm) } }""")
                pause()
                return {"dialogue_db": round(db(r["d"]), 2), "music_db": round(db(r["m"]), 2), "master_db": round(db(r["master"]), 2),
                        "n": r["n"], "dialogue_meter_max": r["dialogue_meter_max"]}

            strip = lambda name: page.get_by_role("group", name=f"Track {name}")  # noqa: E731

            def track_state(sid):
                return {t["id"]: {"gain_db": t["gain_db"], "solo": t["solo"], "muted": t["muted"]}
                        for t in server_doc(sid)["timeline"]["tracks"] if t["kind"] == "audio"}

            base = levels()
            fader = strip("Music").get_by_label("Volume")
            fader.focus()
            for _ in range(12):
                page.keyboard.press("ArrowLeft")
            page.wait_for_timeout(300); saved()
            after_fader = levels()
            st = track_state(sid_b)
            notes["B_fader"] = {"base": base, "music_minus6": after_fader, "saved": st,
                                "music_diff_db": round(after_fader["music_db"] - base["music_db"], 2),
                                "dialogue_diff_db": round(after_fader["dialogue_db"] - base["dialogue_db"], 2)}
            chk["B_fader_saved_minus6"] = st["t_a2"]["gain_db"] == -6.0 and st["t_a1"]["gain_db"] == 0.0
            chk["B_music_meter_minus6_within_1db"] = abs(after_fader["music_db"] - base["music_db"] + 6.0) <= 1.0
            chk["B_dialogue_unchanged_by_music_fader"] = abs(after_fader["dialogue_db"] - base["dialogue_db"]) <= 1.0

            strip("Music").get_by_role("button", name="Solo Music").click(); saved()
            solo_m = levels()
            notes["B_solo_music"] = solo_m
            chk["B_solo_music_silences_dialogue"] = solo_m["dialogue_db"] < -80 and solo_m["dialogue_meter_max"] == -60
            chk["B_solo_music_keeps_music"] = abs(solo_m["music_db"] - after_fader["music_db"]) <= 1.0
            page.screenshot(path=str(OUT / "m6-audio-solo.png"))

            strip("Music").get_by_role("button", name="Solo Music").click(); saved()
            strip("Dialogue").get_by_role("button", name="Solo Dialogue").click(); saved()
            solo_d = levels()
            notes["B_solo_dialogue"] = solo_d
            chk["B_solo_dialogue_silences_music"] = solo_d["music_db"] < -80
            chk["B_solo_dialogue_dialogue_back"] = abs(solo_d["dialogue_db"] - base["dialogue_db"]) <= 1.0

            # reload: the saved state is shown and heard
            page.reload(); page.wait_for_selector(".tl-clip.audio")
            page.get_by_role("tab", name="Audio").click(); page.wait_for_selector(".mixer")
            st = track_state(sid_b)
            ui = {"solo_dialogue": strip("Dialogue").get_by_role("button", name="Solo Dialogue").get_attribute("aria-pressed"),
                  "solo_music": strip("Music").get_by_role("button", name="Solo Music").get_attribute("aria-pressed"),
                  "music_volume": strip("Music").get_by_label("Volume").input_value(),
                  "dialogue_volume": strip("Dialogue").get_by_label("Volume").input_value()}
            reload_solo = levels()
            strip("Dialogue").get_by_role("button", name="Solo Dialogue").click(); saved()
            reload_unsolo = levels()
            notes["B_reload"] = {"saved": st, "ui": ui, "levels_solo_dialogue": reload_solo, "levels_after_unsolo": reload_unsolo,
                                 "music_vs_base_db": round(reload_unsolo["music_db"] - base["music_db"], 2)}
            chk["B_reload_saved_state"] = st["t_a1"]["solo"] is True and st["t_a2"]["solo"] is False and st["t_a2"]["gain_db"] == -6.0
            chk["B_reload_ui_shows_state"] = (ui["solo_dialogue"] == "true" and ui["solo_music"] == "false"
                                              and float(ui["music_volume"]) == -6.0 and float(ui["dialogue_volume"]) == 0.0)
            chk["B_reload_solo_heard"] = reload_solo["music_db"] < -80 and abs(reload_solo["dialogue_db"] - base["dialogue_db"]) <= 1.0
            chk["B_reload_fader_heard_minus6"] = abs(reload_unsolo["music_db"] - base["music_db"] + 6.0) <= 1.0
            page.screenshot(path=str(OUT / "m6-audio-after-reload.png"))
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
    (OUT / "e2e-m6-audio-review-results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    for k, v in results["checks"].items():
        print("PASS" if v else "FAIL", k)
    for k in ("A_first_pass", "A_position", "A_seams", "A_heard", "B_fader", "B_solo_music", "B_solo_dialogue", "B_reload"):
        print(k, json.dumps(results["notes"].get(k)))
    print(f"{sum(map(bool, results['checks'].values()))}/{len(results['checks'])}  console errors: {len(results['console_errors'])}")
    bad = results.get("error") or results["console_errors"] or not all(results["checks"].values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
