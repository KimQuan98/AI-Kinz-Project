"""
M8 S5: the whole Video Studio flow in one browser run (PHASE3_M8_PLAN §7.1; checklist A1–A9). Real Edge, the real
server, real jobs. Generated fixtures only (Testing123.mp4 is never read). Not part of pytest.

Fixtures (generated in a temporary folder):
  clip_a.mp4, clip_b.mp4  frame-numbered pattern clips (renderlib), 50 s at 30 fps, 320 × 180; their sound is a
                          20 ms 1 kHz beep at the start of every source second (the sync marker, "a tone")
  speech.wav              a speech clip made with speechlib (Windows SAPI)
  music.wav               a music bed: a steady 5 kHz tone, 20 s, stereo (measured narrow-band, so speech and the
                          beeps do not disturb the ducking measurement)
  captions.vtt            three cues

The sequence is 640 × 360 at 30 fps and ends at 90 s, so the export has three 60 s-limited segments
([0, 20 s) up to the split, [20 s, 80 s), [80 s, 90 s)) and step 8 can show that only one is rendered again.

  1. Upload the four files through the file chooser. Checks: the upload progress bar reaches 100 % for every file;
     the preview copy, filmstrip and waveform are made; the probed metadata is right.
  2. Arrange: drag A and B from the bin onto V1 (B is moved until it snaps to A's end); trim A's end, B's start and
     B's end (typed in the clip's time fields); split at 20 s (playhead keys, S); a 10-frame cross dissolve into
     B; a black-and-white look on A's first part; B's scale 0.8 and left/right 0.1 (slider keys). Check: the saved
     document equals the expected fixture (normalised by the server's own validator, compared as canonical
     JSON after the UI-made ids are renamed by position), and one revision per edit.
  3. Captions: import the VTT, edit one cue's text and start time, set the size and a position preset. Check: the
     saved cues, style and position are as expected.
  4. Audio: the music on A2 with Loop to fill and ducking (analysed in the browser); the speech on an added
     dialogue track; the Dialogue track's gain −3 dB; B's sound muted. Checks: the saved settings; the browser's
     duck envelope equals the server's.
  5. Render an MP4 (captions burned in) and a WAV (−16 LUFS). Checks: frame count; frame numbers at the cut and
     around the transition span, which mixes A into B; the look; caption pixels on their frames only; loudness
     ±1 LU; beep-to-frame sync within one frame; the music lowered under the speech; the full decode and the
     §10.2 stream checks; the pinned revision N.
  6. Reload; then a new browser context (this browser's stored view preferences kept, no cookies) and sign-in.
     Check: no unsaved-changes state.
  7. Reopen. Checks: the loaded timeline equals revision N; the view (zoom and scroll) is restored; Quick preview
     plays (time advances, the caption overlay, the master meter); the render history lists both exports and their
     download links give the same bytes.
  8. Render again after a caption edit in the first segment. Checks: revision N+1 pinned; one segment rendered and
     two reused (and the audio reused); the edit measured in the caption band of its cue's frames; every other
     frame shows the same source frame, and the reused segments are pixel-identical; the first export's SHA-256 is
     unchanged.
  9. Isolation: a second user gets 404 for every id.

Every run records console errors (none allowed), requests to other hosts (none allowed), timings, screenshots and
the JSON. `--runs 3` runs the flow three times in a row, each with its own server and data folder.

Writes docs/screenshots/phase3/e2e-m8-flow-results.json and m8-s5-*.png.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m8_full_flow.py [--runs 3] [--headed]
"""
import hashlib
import json
import math
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5087
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
FPS = 30
W, H = 640, 360
CLIP_S = 50
MUSIC_HZ = 5000
BEEP_HZ = 1000
B_RECT = (128, 36, 640, 324)          # B's picture at scale 0.8, x 0.1 (compiler.geometry): x0, y0, x1, y1
CUT_F = 45 * FPS                       # the A | B cut (frame 1350); the 10-frame dissolve spans [1345, 1355)
SPAN = (CUT_F - 5, CUT_F + 5)
SPLIT_F = 20 * FPS
TOTAL_F = 90 * FPS
VTT = ("WEBVTT\n\n"
       "00:00:02.000 --> 00:00:05.000\nFirst caption\n\n"
       "00:00:25.000 --> 00:00:28.000\nSecond caption\n\n"
       "00:01:05.000 --> 00:01:08.000\nThird caption\n")


def wait_up(url, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url + "/login", timeout=2)
            return
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    raise RuntimeError("server did not start")


def sign_in(page, name):
    page.goto(f"{BASE}/login"); page.wait_for_selector("input[name=identifier]")
    page.fill("input[name=identifier]", name); page.fill("input[name=password]", "secret123")
    page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")
    token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
    return {"X-CSRFToken": token, "Origin": BASE}


def register(page, name):
    page.goto(f"{BASE}/register"); page.wait_for_selector("input[name=username]")
    page.fill("input[name=username]", name); page.fill("input[name=email]", f"{name}@example.test")
    page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
    page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(800)
    return sign_in(page, name)


def beeps(seconds, hz, sr=48000):
    x = np.zeros(seconds * sr)
    t = np.arange(int(0.02 * sr)) / sr
    for s in range(seconds):
        x[s * sr:s * sr + len(t)] = 0.5 * np.sin(2 * np.pi * hz * t)
    return np.stack([x, x], 1)


def make_files(d: Path) -> dict:
    import renderlib as rl
    import speechlib
    from processors import FFMPEG
    f = {}
    for name, sid, colour in (("clip_a.mp4", 1, (200, 40, 40)), ("clip_b.mp4", 2, (40, 40, 200))):
        wav = rl.write_wav(d / (name + ".wav"), beeps(CLIP_S, BEEP_HZ))
        f[name] = rl.encode_frames(d / name, (rl.pattern_frame(i, sid, colour=colour) for i in range(CLIP_S * FPS)),
                                   rl.PW, rl.PH, "30/1", audio=wav)
    text = " ".join(speechlib.sentences(3, seed=8))
    wav, words = speechlib.synthesize(speechlib.ssml(text))
    f["speech.wav"] = d / "speech.wav"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(wav), "-ar", "48000", "-ac", "1", str(f["speech.wav"])],
                   check=True)
    sr = 48000
    t = np.arange(20 * sr) / sr
    x = 10 ** (-14 / 20) * np.sin(2 * np.pi * MUSIC_HZ * t)
    f["music.wav"] = rl.write_wav(d / "music.wav", np.stack([x, x], 1), sr)
    (d / "captions.vtt").write_text(VTT, encoding="utf-8")
    return f, {"speech_text": text, "speech_words": len(words)}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def frames_of(s_us, e_us):
    """The frames a cue [s, e) is drawn on (a frame shows what covers its start time)."""
    return set(range(math.ceil(s_us * FPS / S - 1e-9), math.ceil(e_us * FPS / S - 1e-9)))


def tone_db(x, sr, hz):
    """Level (dBFS) of one steady tone in a window, narrow-band (Hann-windowed DFT at hz)."""
    n = len(x)
    w = np.hanning(n)
    k = np.exp(-2j * np.pi * hz * np.arange(n) / sr)
    a = abs(np.sum(x * w * k)) * 2 / np.sum(w)
    return 20 * math.log10(max(a, 1e-9))


def band_audio(path: Path, lo, hi, sr=48000):
    from processors import FFMPEG
    r = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", str(sr), "-af",
                        f"highpass=f={lo},highpass=f={lo},lowpass=f={hi},lowpass=f={hi}", "-f", "f32le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32)


def run_once(run_no: int, headed: bool) -> dict:
    from playwright.sync_api import sync_playwright
    import renderlib as rl
    from studio_api.video import timeline as TL
    tmp = Path(tempfile.mkdtemp(prefix=f"aikinz_m8flow{run_no}_"))
    t_start = time.time()
    files, fixture_notes = make_files(tmp)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    res = {"run": run_no, "console_errors": [], "foreign_requests": [], "checks": {}, "notes": {"fixtures": fixture_notes},
           "timings_s": {}}
    chk, notes, tim = res["checks"], res["notes"], res["timings_s"]
    step_t = [time.time()]

    def lap(name):
        now = time.time()
        tim[name] = round(now - step_t[0], 1)
        step_t[0] = now

    def shot(target, name):
        if run_no == 1:
            target.screenshot(path=str(OUT / f"m8-s5-{name}.png"))

    browser = None
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=not headed)
            res["browser"] = f"Microsoft Edge {browser.version} ({'headed' if headed else 'headless'})"

            def watch(p):
                p.on("console", lambda m: m.type == "error" and res["console_errors"].append(m.text))
                p.on("pageerror", lambda e: res["console_errors"].append(f"pageerror: {e}"))
                p.on("request", lambda rq: (not rq.url.startswith(BASE) and not rq.url.startswith(("data:", "blob:")))
                     and res["foreign_requests"].append({"url": rq.url, "page": rq.frame.url.split("?")[0]}))

            ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, accept_downloads=True)
            page = ctx.new_page()
            watch(page)
            puts = []
            page.on("request", lambda rq: rq.method == "PUT" and rq.url.endswith("/timeline") and puts.append(rq.url))
            hdr = register(page, "flow")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Full flow", "kind": "video"}).json()["project"]["id"]
            seq = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr,
                                    data={"name": "Flow cut", "settings": {"width": W, "height": H}}).json()
            sid = seq["sequence"]["id"]
            rev0 = seq["sequence"]["revision"]

            def server_doc():
                return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()

            def saved():
                page.wait_for_timeout(1200)
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')",
                                       timeout=20000)

            def tracks(doc):
                return {t["id"]: t for t in doc["timeline"]["tracks"]}

            def blur():
                page.evaluate("() => document.activeElement?.blur()")

            lap("setup")

            # ═══ 1. Upload through the file chooser ═══
            page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            page.wait_for_selector(".dropzone")
            page.wait_for_selector(".tl-lane[data-track=t_v1]")
            cdp = ctx.new_cdp_session(page)
            cdp.send("Network.enable")
            cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 5, "downloadThroughput": -1,
                                                          "uploadThroughput": 1_000_000})
            page.evaluate("""() => { window.__up = []; const read = () => {
                const u = document.querySelector('.upload-progress'); if (!u) return
                const b = u.querySelector('[role=progressbar]'); const f = [...u.querySelectorAll('span')]
                    .map((s) => s.textContent).find((t) => /^File \\d+ of \\d+$/.test(t || '')) || 'File 1 of 1'
                window.__up.push([f, Number(b?.getAttribute('aria-valuenow')), u.textContent.includes('Checking')]) }
                window.__upObs = new MutationObserver(read)
                window.__upObs.observe(document.body, { subtree: true, childList: true, attributes: true,
                                                        attributeFilter: ['aria-valuenow'], characterData: true })
                window.__upTimer = setInterval(read, 15) }""")
            page.set_input_files("input[type=file]", [str(files[k]) for k in ("clip_a.mp4", "clip_b.mp4", "speech.wav",
                                                                               "music.wav")])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 4", timeout=120000)
            page.evaluate("() => { clearInterval(window.__upTimer); window.__upObs.disconnect() }")
            cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1,
                                                          "uploadThroughput": -1})
            up = page.evaluate("() => window.__up")
            per_file = {}
            for fname, v, checking in up:
                per_file.setdefault(fname, []).append((v, checking))
            notes["upload_progress"] = {k: {"samples": len(v), "first": v[0][0], "max": max(x[0] for x in v),
                                            "checking_seen": any(x[1] for x in v),
                                            "non_decreasing": all(a[0] <= b[0] for a, b in zip(v, v[1:]))}
                                        for k, v in per_file.items()}
            chk["A1_upload_progress_reaches_100_for_every_file"] = (
                len(per_file) == 4 and all(v["max"] == 100 and v["non_decreasing"] for v in notes["upload_progress"].values()))
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
            page.wait_for_function("() => document.querySelectorAll('.rail-list .filmstrip-frame').length === 2",
                                   timeout=60000)
            proj = page.request.get(f"{BASE}/api/v2/projects/{pid}").json()
            media = {m["filename"]: m for m in proj["media"]}
            A, B, SP, MU = (media[k]["id"] for k in ("clip_a.mp4", "clip_b.mp4", "speech.wav", "music.wav"))
            notes["media"] = {k: {x: v.get(x) for x in v if x not in ("thumbnail_url",)} for k, v in media.items()}
            der = {}
            for k, m in media.items():
                kinds = {"video": ("proxy", "filmstrip", "waveform"), "audio": ("waveform",)}[m["media_type"]]
                der[k] = {kind: page.request.get(f"{BASE}/api/v2/media/{m['id']}/derivatives/{kind}").status
                          for kind in kinds}
            notes["derivatives_http"] = der
            chk["A1_preview_copy_filmstrip_waveform_ready"] = all(s == 200 for d in der.values() for s in d.values())
            sp_dur = None
            meta_ok = []
            for k in ("clip_a.mp4", "clip_b.mp4"):
                m = media[k]
                meta_ok.append(m["media_type"] == "video" and m.get("width") == 320 and m.get("height") == 180
                               and abs((m.get("duration_s") or 0) - CLIP_S) <= 1 / FPS
                               and m.get("audio_channels") == 2)
            m = media["music.wav"]
            meta_ok.append(m["media_type"] == "audio" and abs((m.get("duration_s") or 0) - 20) <= 0.01
                           and m.get("audio_channels") == 2)
            m = media["speech.wav"]
            sp_dur = m.get("duration_s")
            meta_ok.append(m["media_type"] == "audio" and m.get("audio_channels") == 1 and bool(sp_dur) and sp_dur > 3
                           and m.get("has_video") is False)
            notes["metadata_ok"] = meta_ok
            chk["A1_metadata_correct"] = all(meta_ok)
            shot(page, "01-uploaded")
            lap("1_upload")

            # ═══ 2. Arrange ═══
            commits = {"n": 0}

            def commit():
                commits["n"] += 1
                saved()

            lane = lambda tr: page.locator(f".tl-lane[data-track={tr}]").bounding_box()  # noqa: E731

            def pps_now():
                return page.evaluate("() => { const v = JSON.parse(localStorage.getItem('aikinz.video.view.' + "
                                     f"'{sid}') || 'null'); return v ? v.pps : 40 }}")

            def drop(fname, track, seconds):
                box = lane(track)
                sl = page.evaluate("() => document.querySelector('.tl-scroll').scrollLeft")
                x = seconds * pps_now() - sl
                page.get_by_role("button", name=f"Select {fname}").drag_to(
                    page.locator(f".tl-lane[data-track={track}]"), target_position={"x": x, "y": box["height"] / 2})

            blur()
            page.keyboard.press("Escape")
            for _ in range(3):                                   # zoom out: 90 s fits the window
                page.keyboard.press("-")
                page.wait_for_timeout(150)
            page.wait_for_timeout(600)
            notes["pps_after_zoom_out"] = pps_now()
            drop("clip_a.mp4", "t_v1", 0)
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 2", timeout=10000)
            commit()

            def item(doc, iid):
                return next(i for t in doc["timeline"]["tracks"] if t["kind"] != "caption" for i in t["items"]
                            if i["id"] == iid)

            def clip_ids(track):
                return [i["id"] for i in tracks(server_doc())[track]["items"]]

            def pick(iid):
                page.locator(f".tl-clip[data-clip='{iid}']").click(position={"x": 12, "y": 10})
                page.wait_for_timeout(150)

            def set_time(label, value):
                page.get_by_role("tab", name="Inspector").click()
                f = page.locator(f".clip-inspector label.ci-field:has(> span:text-is('{label}')) input")
                f.fill(value); f.press("Enter")
                commit()

            a_v = clip_ids("t_v1")[0]
            pick(a_v)
            set_time("Out (time in the file)", "45")
            drop("clip_b.mp4", "t_v1", 52)
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 4", timeout=10000)
            commit()
            b_v = [i for i in clip_ids("t_v1") if i != a_v][0]
            d = server_doc()
            notes["b_drop_start_us"] = item(d, b_v)["start_us"]
            bb = page.locator(f".tl-clip[data-clip='{b_v}']").bounding_box()
            dx = (45 * S - item(d, b_v)["start_us"]) / S * pps_now() + 3        # 3 px past: snapping lands it
            page.mouse.move(bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2)
            page.mouse.down()
            for k in range(1, 13):
                page.mouse.move(bb["x"] + bb["width"] / 2 + dx * k / 12, bb["y"] + bb["height"] / 2)
                page.wait_for_timeout(20)
            page.mouse.up()
            commit()
            chk["A2_drag_move_snaps_to_the_clip_end"] = item(server_doc(), b_v)["start_us"] == 45 * S
            pick(b_v)
            set_time("In (time in the file)", "2")
            set_time("Out (time in the file)", "47")
            # split at 20 s: nothing selected, the playhead moved by keys, S
            blur(); page.keyboard.press("Escape")
            page.keyboard.press("Home")
            for _ in range(20):
                page.keyboard.press("Shift+ArrowRight")
            page.keyboard.press("s")
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 6", timeout=10000)
            commit()
            v_ids = clip_ids("t_v1")
            a1_v, a2_v = v_ids[0], v_ids[1]
            # transition into B: Cross dissolve, 10 frames
            pick(b_v)
            page.get_by_role("tab", name="Inspector").click()
            page.wait_for_selector(".tr-inspector select")
            page.locator(".tr-inspector select").select_option("fade")
            commit()
            num = page.locator(".tr-inspector input[type=number]")
            num.fill("10"); num.press("Enter")
            commit()
            page.locator(".tr-inspector").screenshot(path=str(OUT / "m8-s5-02-transition.png")) if run_no == 1 else None
            # look: A's first part in black and white
            pick(a1_v)
            page.locator("fieldset[aria-label='Look and colour'] select").select_option("bw")
            commit()
            # position: B at scale 0.8, left / right 0.1 (one key-up each: one command each)
            pick(b_v)
            pos = page.locator("fieldset[aria-label='Position and size']")
            pos.scroll_into_view_if_needed()
            for label, key, n in (("Scale", "ArrowLeft", 4), ("Left / right", "ArrowRight", 10)):
                sl = pos.get_by_label(label)
                sl.focus()
                for _ in range(n):
                    page.keyboard.down(key)
                page.keyboard.up(key)
                commit()
            shot(pos, "02-position")
            d2 = server_doc()
            rev_after_arrange = d2["sequence"]["revision"]
            tl2 = tracks(d2)
            # The expected fixture: hand-written items, normalised by the server's own validator.
            facts = {A: TL.MediaFacts("video", CLIP_S * S, True, True, 2), B: TL.MediaFacts("video", CLIP_S * S, True, True, 2)}
            fr = 333334
            exp_items = {
                "t_v1": [
                    {"id": "c_v1", "media_id": A, "start_us": 0, "in_us": 0, "out_us": 20 * S, "link": "l_1",
                     "effects": [{"op": "look", "params": {"preset": "bw"}}]},
                    {"id": "c_v2", "media_id": A, "start_us": 20 * S, "in_us": 20 * S, "out_us": 45 * S, "link": "l_2"},
                    {"id": "c_v3", "media_id": B, "start_us": 45 * S, "in_us": 2 * S, "out_us": 47 * S, "link": "l_3",
                     "transition_in": {"type": "fade", "duration_us": fr},
                     "transform": {"scale": 0.8, "x": 0.1, "y": 0.0, "rotate": 0}}],
                "t_a1": [
                    {"id": "c_s1", "media_id": A, "start_us": 0, "in_us": 0, "out_us": 20 * S, "link": "l_1"},
                    {"id": "c_s2", "media_id": A, "start_us": 20 * S, "in_us": 20 * S, "out_us": 45 * S, "link": "l_2"},
                    {"id": "c_s3", "media_id": B, "start_us": 45 * S, "in_us": 2 * S, "out_us": 47 * S, "link": "l_3",
                     "transition_in": {"type": "crossfade", "duration_us": fr}}]}
            exp_raw = json.loads(json.dumps(d2["timeline"]))
            for t in exp_raw["tracks"]:
                if t["id"] in exp_items:
                    t["items"] = exp_items[t["id"]]
            exp_doc, _, _ = TL.validate_timeline(exp_raw, lambda mid: facts.get(mid))

            def renamed(doc):
                """Ids made by the UI renamed by position: clips c_v1… / c_s1…, links l_1…"""
                doc = json.loads(json.dumps(doc))
                links = {}
                for t in doc["tracks"]:
                    for k, it in enumerate(t.get("items", [])):
                        it["id"] = f"c_{'v' if t['kind'] == 'video' else 's'}{k + 1}" if t["id"] in ("t_v1", "t_a1") else it["id"]
                        if it.get("link"):
                            it["link"] = links.setdefault(it["link"], f"l_{len(links) + 1}")
                return doc
            got_c, exp_c = TL.canonical_json(renamed(d2["timeline"])), TL.canonical_json(renamed(exp_doc))
            notes["arrange_saved"] = {t: tl2[t]["items"] for t in ("t_v1", "t_a1")}
            notes["arrange_equal_detail"] = None if got_c == exp_c else {"got": json.loads(got_c)["tracks"][:2],
                                                                          "expected": json.loads(exp_c)["tracks"][:2]}
            chk["A2_saved_document_equals_the_expected_fixture"] = got_c == exp_c
            notes["arrange_revisions"] = {"before": rev0, "after": rev_after_arrange, "commands": commits["n"],
                                          "timeline_puts": len(puts)}
            chk["A2_one_revision_per_edit"] = rev_after_arrange - rev0 == commits["n"] == len(puts) == 12
            lap("2_arrange")

            # ═══ 3. Captions ═══
            c_before = commits["n"]
            page.get_by_role("tab", name="Captions").click()
            page.set_input_files("input[aria-label='Upload a subtitle file']", str(tmp / "captions.vtt"))
            page.wait_for_selector("[data-testid=import-report]", timeout=20000)
            btn = page.get_by_role("button", name="Replace track")
            (btn if btn.count() else page.get_by_role("button", name="Add captions")).click()
            page.wait_for_function("() => document.querySelectorAll('.tl-cue').length === 3", timeout=10000)
            commit()
            cues = tracks(server_doc())["t_c1"]["cues"]
            q = [c["id"] for c in cues]
            row = page.locator(f"[data-cue-row='{q[1]}']")
            ta = row.locator("textarea")
            ta.fill("Second caption, edited"); ta.press("Control+Enter")
            commit()
            st = row.get_by_label("Start time")
            st.fill("24.5"); st.press("Enter")
            commit()
            size = page.get_by_label("Size (at the sequence height)", exact=True)
            size.fill("24"); size.press("Enter")
            commit()
            page.get_by_role("button", name="Bottom left").click()
            commit()
            d3 = server_doc()
            ct = tracks(d3)["t_c1"]
            exp_cues = [(2 * S, 5 * S, "First caption"), (24_500_000, 28 * S, "Second caption, edited"),
                        (65 * S, 68 * S, "Third caption")]
            notes["captions_saved"] = {"cues": ct["cues"], "style": ct.get("style")}
            chk["A3_saved_cues_as_expected"] = [(c["start_us"], c["end_us"], c["text"]) for c in ct["cues"]] == exp_cues \
                and [c["id"] for c in ct["cues"]] == q
            mv = ct["style"]["margin_v"]
            cpos = ct["style"].get("pos") or {}
            chk["A3_size_and_position_saved"] = ct["style"]["size"] == 24 and cpos.get("anchor") == 1 \
                and abs(cpos.get("x", -1) - 0.05) < 1e-9 and abs(cpos.get("y", -1) - round(1 - mv / H, 4)) < 1e-9
            chk["A3_one_revision_per_edit"] = d3["sequence"]["revision"] - rev_after_arrange == commits["n"] - c_before == 5
            shot(page, "03-captions")
            lap("3_captions")

            # ═══ 4. Audio ═══
            c_before, rev_before = commits["n"], d3["sequence"]["revision"]
            drop("music.wav", "t_a2", 0)
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 7", timeout=10000)
            commit()
            page.get_by_role("button", name="+ Audio").click()
            commit()
            new_tr = [t for t in server_doc()["timeline"]["tracks"] if t["kind"] == "audio" and t["id"] not in ("t_a1", "t_a2")][0]
            page.wait_for_selector(f".tl-lane[data-track={new_tr['id']}]")
            drop("speech.wav", new_tr["id"], 60)
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 8", timeout=10000)
            commit()
            page.get_by_role("tab", name="Audio").click()
            page.wait_for_selector(".mixer")
            page.get_by_label(f"Role of {new_tr['name']}").select_option("dialogue")
            commit()
            # B's own sound muted
            b_s = tracks(server_doc())["t_a1"]["items"][2]["id"]
            pick(b_s)
            page.get_by_role("tab", name="Audio").click()
            page.get_by_label("Mute this clip").check()
            commit()
            # the music loops to fill and is lowered under the dialogue
            mu = tracks(server_doc())["t_a2"]["items"][0]["id"]
            pick(mu)
            page.get_by_role("tab", name="Audio").click()
            page.get_by_role("button", name="Loop to fill").click()
            commit()
            page.get_by_label("Lower “Music”").check()
            commit()
            stat = page.locator("[data-testid=duck-status]")
            notes["duck_status_before_analysis"] = stat.get_attribute("data-status")
            if notes["duck_status_before_analysis"] == "needs_analysis":
                notes["duck_needs"] = stat.inner_text()
                stat.get_by_role("button", name=re.compile(r"^Analyse ")).click()
                page.wait_for_function("() => document.querySelector('[data-testid=duck-status]')?.dataset.status === 'ready'",
                                       timeout=300000)
            # the Dialogue track's gain: −3 dB (six 0.5 dB key steps, one key-up)
            fader = page.locator(".mx-strip[data-track=t_a1]").get_by_label("Volume")
            fader.focus()
            for _ in range(6):
                page.keyboard.down("ArrowLeft")
            page.keyboard.up("ArrowLeft")
            commit()
            d4 = server_doc()
            t4 = tracks(d4)
            musi = t4["t_a2"]["items"][0]
            spi = t4[new_tr["id"]]["items"][0]
            notes["audio_saved"] = {"music_item": musi, "music_track_duck": t4["t_a2"].get("duck"),
                                    "dialogue_gain_db": t4["t_a1"]["gain_db"], "b_sound": t4["t_a1"]["items"][2],
                                    "speech_track": {k: v for k, v in t4[new_tr["id"]].items() if k != "items"},
                                    "speech_item": spi}
            chk["A4_saved_settings"] = (
                musi["start_us"] == 0 and musi.get("loop") == {"length_us": 90 * S, "phase_us": 0}
                and (t4["t_a2"].get("duck") or {}).get("under") == "dialogue"
                and t4["t_a1"]["gain_db"] == -3.0 and t4["t_a1"]["items"][2]["muted"] is True
                and all(not i["muted"] for i in t4["t_a1"]["items"][:2])
                and t4[new_tr["id"]]["role"] == "dialogue" and spi["media_id"] == SP and spi["start_us"] == 60 * S)
            chk["A4_one_revision_per_edit"] = d4["sequence"]["revision"] - rev_before == commits["n"] - c_before == 8
            page.wait_for_timeout(500)
            mine = page.evaluate("() => window.__aikinzAudio().envelope")
            theirs = page.request.get(f"{BASE}/api/v2/sequences/{sid}/duck-envelope").json()
            theirs.pop("revision", None)
            env_tr = theirs.get("tracks", {}).get("t_a2", {})
            notes["duck_envelope"] = {"status": theirs.get("status"), "kind": theirs.get("kind"),
                                      "ranges_after_45s": [r for r in env_tr.get("ranges", []) if r[0] >= 45 * S]}
            chk["A4_browser_duck_envelope_equals_the_server"] = mine == theirs and theirs.get("status") == "ready" \
                and len(notes["duck_envelope"]["ranges_after_45s"]) >= 1
            shot(page, "04-audio")
            lap("4_audio")

            # ═══ 5. Render an MP4 (captions burned in) and a WAV ═══
            N = d4["sequence"]["revision"]
            page.locator(".rail-list .thumb").first.click()
            bar = page.locator(".stage-bar .stage-actions")
            bar.get_by_role("button", name="Export", exact=True).click()
            dlg = page.get_by_role("dialog", name="Export")
            dlg.wait_for()
            dlg.locator(".render-new select").first.select_option("mp4_h264")
            notes["export_captions_choice"] = dlg.locator(".render-new label:has-text('Captions') select").input_value()
            dlg.get_by_role("button", name="Render", exact=True).click()
            page.wait_for_selector(".render-row[data-status='completed'] a.btn", timeout=600000)
            dlg.locator(".render-new select").first.select_option("wav")
            dlg.locator(".render-new label:has-text('Loudness') select").select_option("-16")
            dlg.get_by_role("button", name="Render", exact=True).click()
            page.wait_for_function("() => document.querySelectorAll(\".render-row[data-status='completed'] a.btn\").length >= 2",
                                   timeout=600000)
            shot(dlg, "05-export-history")
            hist = page.request.get(f"{BASE}/api/v2/sequences/{sid}/renders").json()["renders"]
            e_mp4 = next(e for e in hist if e["output"] and e["output"]["filename"].endswith(".mp4"))
            e_wav = next(e for e in hist if e["output"] and e["output"]["filename"].endswith(".wav"))
            mp4, wavp = tmp / "export1.mp4", tmp / "export1.wav"
            mp4.write_bytes(page.request.get(BASE + e_mp4["output"]["url"]).body())
            wavp.write_bytes(page.request.get(BASE + e_wav["output"]["url"]).body())
            sha_mp4, sha_wav = sha(mp4.read_bytes()), sha(wavp.read_bytes())
            notes["export1"] = {"mp4": {"settings": e_mp4.get("settings"), "revision": e_mp4["revision"],
                                        "filename": e_mp4["output"]["filename"], "sha256": sha_mp4,
                                        "result": e_mp4.get("result")},
                                "wav": {"settings": e_wav.get("settings"), "revision": e_wav["revision"],
                                        "filename": e_wav["output"]["filename"], "sha256": sha_wav,
                                        "result": e_wav.get("result")}}
            chk["A5_pinned_revision_N"] = e_mp4["revision"] == e_wav["revision"] == N \
                and e_mp4["output"]["filename"] == f"Flow cut (rev {N}).mp4" \
                and (e_mp4.get("settings") or {}).get("captions") == "burn"
            g = rl.read_rgb(mp4, W, H)
            gray = g.mean(axis=3)
            chk["A5_frame_count"] = len(g) == TOTAL_F

            def dec(k):
                if k < CUT_F:
                    return rl.decode(gray[k])
                x0, y0, x1, y1 = B_RECT
                return rl.decode(gray[k, y0:y1, x0:x1])
            decs = [dec(k) for k in range(len(g))]
            a_ok = [k for k in range(SPAN[0]) if decs[k] != (1, k)]
            b_ok = [k for k in range(SPAN[1], len(g)) if decs[k] != (2, 2 * FPS + (k - CUT_F))]
            notes["frame_numbers"] = {"at_split": decs[SPLIT_F - 2:SPLIT_F + 2], "before_span": decs[SPAN[0] - 2:SPAN[0]],
                                      "after_span": decs[SPAN[1]:SPAN[1] + 2], "a_mismatches": a_ok[:10],
                                      "b_mismatches": b_ok[:10]}
            chk["A5_frame_numbers_at_the_cut_and_around_the_transition_span"] = not a_ok and not b_ok \
                and decs[SPLIT_F - 1] == (1, SPLIT_F - 1) and decs[SPLIT_F] == (1, SPLIT_F)
            # the dissolve: in a patch where A (red) and B (blue) both show, red − blue falls step by step
            patch = g[:, 200:300, 400:600].astype(float)
            rb = (patch[..., 0] - patch[..., 2]).mean(axis=(1, 2))
            inside = [round(float(v), 1) for v in rb[SPAN[0] - 1:SPAN[1] + 1]]
            a_ref, b_ref = inside[0], inside[-1]
            mixed = [v for v in inside[1:-1] if abs(v - a_ref) > 8 and abs(v - b_ref) > 8]
            notes["dissolve_red_minus_blue"] = {"frames": [SPAN[0] - 1, SPAN[1]], "values": inside,
                                                "span_frames_differing_from_both": len(mixed)}
            # R3's criterion for a dissolve (§10.1 R3): ≥ 8 of the 10 frames differ from both; progress never falls
            chk["A5_transition_mixes_A_into_B_inside_the_span"] = (
                a_ref > 100 and b_ref < -100 and len(mixed) >= 8 and all(a >= b for a, b in zip(inside, inside[1:])))
            # the look: A's first part grey, its second part red
            lk1, lk2 = g[300, 300, 50].astype(int), g[900, 300, 50].astype(int)
            notes["look_pixels"] = {"a_part1": lk1.tolist(), "a_part2": lk2.tolist()}
            chk["A5_look_on_the_first_part_only"] = max(lk1) - min(lk1) < 25 and lk2[0] - lk2[2] > 100
            # caption pixels: white ink in the bottom band, on the cues' frames only
            band = g[:, 200:H, :, :].min(axis=3)
            ink = (band > 235).sum(axis=(1, 2))
            on = {k for k in range(len(ink)) if ink[k] > 20}
            want = set().union(*(frames_of(s, e) for s, e, _ in exp_cues))
            notes["caption_frames"] = {"on": len(on), "expected": len(want), "extra": sorted(on - want)[:10],
                                       "missing": sorted(want - on)[:10]}
            chk["A5_caption_pixels_on_their_frames_only"] = on == want
            # left placement: the ink sits in the left part of the frame
            cols = np.flatnonzero((band[90] > 235).any(axis=0))
            notes["caption_ink_x"] = [int(cols.min()), int(cols.max())] if len(cols) else None
            chk["A5_caption_placed_bottom_left"] = bool(len(cols)) and cols.min() >= int(0.05 * W) - 2 and cols.max() < W / 2
            # sync: each beep against the frame that shows the source second it marks (A, before the span)
            x = band_audio(mp4, 700, 1400)
            ons = rl.onsets(x, thresh=0.02, min_gap_s=0.5)
            pairs = []
            for t_on in ons:
                if t_on > (SPAN[0] - FPS) / FPS:
                    break
                f_marks = [k for k in range(SPAN[0]) if decs[k][0] == 1 and decs[k][1] % FPS == 0]
                f = min(f_marks, key=lambda k: abs(k / FPS - t_on))
                pairs.append(round((t_on - f / FPS) * 1000, 2))
            notes["sync_offsets_ms"] = {"n": len(pairs), "min": min(pairs) if pairs else None,
                                        "max": max(pairs) if pairs else None}
            chk["A5_sync_within_one_frame"] = len(pairs) >= 40 and all(abs(p) <= 1000 / FPS for p in pairs)
            # loudness of the WAV (−16 LUFS chosen in the manager)
            loud = rl.ebur128(wavp)
            notes["wav_loudness"] = loud
            chk["A5_wav_loudness_within_1_lu"] = abs(loud["integrated_lufs"] + 16) <= 1.0
            # ducking measured in the WAV: the 5 kHz music under the speech against the music alone (B muted)
            y = rl.read_audio(wavp)
            sr = 48000
            rng = [(a / S, b / S) for a, b in notes["duck_envelope"]["ranges_after_45s"]]
            duck = t4["t_a2"]["duck"]
            ma = (duck["attack_ms"] + duck["release_ms"]) / 1000 + 0.1
            win = 0.25
            ins, outs = [], []
            for t0 in np.arange(46.0, 89.5, win):
                seg = y[int(t0 * sr):int((t0 + win) * sr)]
                lvl = tone_db(seg, sr, MUSIC_HZ)
                if any(a + ma <= t0 and t0 + win <= b - ma for a, b in rng):
                    ins.append(lvl)
                elif all(t0 + win < a - ma or t0 > b + ma for a, b in rng):
                    outs.append(lvl)
            depth = float(np.median(outs) - np.median(ins)) if ins and outs else None
            notes["ducking_in_render"] = {"inside_windows": len(ins), "outside_windows": len(outs),
                                          "depth_db": round(depth, 2) if depth is not None else None,
                                          "amount_db": duck["amount_db"]}
            chk["A5_music_lowered_under_the_speech"] = depth is not None and abs(depth - duck["amount_db"]) <= 1.5
            # full decode and the §10.2 stream checks
            integ = {}
            for name, p in (("mp4", mp4), ("wav", wavp)):
                rc, txt = rl.full_decode(p)
                integ[name] = {"full_decode_rc": rc, "full_decode_output": txt[:300],
                               "streams": [(s["kind"], s["codec"], s.get("width"), s.get("height"), s.get("rate"))
                                           for s in rl.streams(p)]}
            atoms = rl.top_atoms(mp4)
            integ["mp4"]["top_atoms"] = atoms
            integ["wav"]["header"] = rl.wav_header(wavp)
            notes["integrity"] = integ
            sm = integ["mp4"]["streams"]
            chk["A5_full_decode_and_streams"] = (
                integ["mp4"]["full_decode_rc"] == 0 and not integ["mp4"]["full_decode_output"]
                and integ["wav"]["full_decode_rc"] == 0 and not integ["wav"]["full_decode_output"]
                and [s[0] for s in sm] == ["video", "audio"] and sm[0][1] == "h264" and sm[0][2:4] == (W, H)
                and sm[1][1] == "aac" and atoms.index("moov") < atoms.index("mdat")
                and [s[0] for s in integ["wav"]["streams"]] == ["audio"] and integ["wav"]["streams"][0][1] == "pcm_s16le")
            lap("5_render")

            # ═══ 6. Reload, then a new context and a new sign-in ═══
            dlg.get_by_role("button", name="Close export").click()
            page.keyboard.press("Escape")
            page.evaluate("() => { const s = document.querySelector('.tl-scroll'); s.scrollLeft = 180;"
                          " s.dispatchEvent(new Event('scroll')) }")
            page.wait_for_timeout(1200)
            view_before = page.evaluate(f"() => JSON.parse(localStorage.getItem('aikinz.video.view.{sid}'))")
            unload_dialogs = []
            page.on("dialog", lambda dl: (unload_dialogs.append(dl.type), dl.accept()))
            page.reload()
            page.wait_for_selector(".tl-clip")
            page.wait_for_timeout(1500)
            ss1 = page.locator(".save-state").inner_text()
            view_reload = page.evaluate(f"() => JSON.parse(localStorage.getItem('aikinz.video.view.{sid}'))")
            sl_reload = page.evaluate("() => document.querySelector('.tl-scroll').scrollLeft")
            state = ctx.storage_state()
            ctx.close()
            ctx2 = browser.new_context(viewport={"width": 1600, "height": 1000}, accept_downloads=True,
                                       storage_state={"cookies": [], "origins": state["origins"]})
            page = ctx2.new_page()
            watch(page)
            loaded = {}

            def keep_doc(r):
                if r.request.method == "GET" and r.url.split("?")[0].endswith(f"/api/v2/sequences/{sid}") and r.ok:
                    loaded.setdefault("doc", r.json())
            page.on("response", keep_doc)
            page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            page.wait_for_url(f"{BASE}/login**")
            redirected = "/login" in page.url
            hdr = sign_in(page, "flow")
            page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            page.wait_for_selector(".tl-clip")
            page.wait_for_timeout(1500)
            ss2 = page.locator(".save-state").inner_text()
            notes["persistence"] = {"save_state_after_reload": ss1, "save_state_after_sign_in": ss2,
                                    "unload_dialogs": unload_dialogs, "signed_out_redirect": redirected,
                                    "view_before": view_before, "view_after_reload": view_reload,
                                    "scroll_after_reload": sl_reload}
            chk["A6_no_unsaved_changes_after_reload_and_sign_in"] = (
                "Saved" in ss1 and "Saved" in ss2 and not unload_dialogs and redirected
                and page.locator(".save-state.dirty, .save-state.err").count() == 0)
            lap("6_reload_sign_in")

            # ═══ 7. Reopen ═══
            revN = page.request.get(f"{BASE}/api/v2/sequences/{sid}/revisions/{N}").json()
            ld = loaded.get("doc") or {}
            chk["A6_timeline_equals_revision_N"] = (
                ld.get("sequence", {}).get("revision") == N
                and TL.canonical_json(ld.get("timeline")) == TL.canonical_json(revN.get("timeline"))
                and TL.canonical_json(revN.get("timeline")) == TL.canonical_json(d4["timeline"]))
            view_after = page.evaluate(f"() => JSON.parse(localStorage.getItem('aikinz.video.view.{sid}'))")
            sl_after = page.evaluate("() => document.querySelector('.tl-scroll').scrollLeft")
            bwid = page.locator(f".tl-clip[data-clip='{b_v}']").bounding_box()["width"]
            notes["view_restored"] = {"stored": view_after, "scroll_left": sl_after, "b_clip_px": bwid,
                                      "b_clip_px_expected": round(45 * view_before["pps"], 1)}
            chk["A6_view_state_restored"] = (
                view_after == view_before and abs(sl_after - view_before["scrollLeft"]) <= 1
                and abs(bwid - 45 * view_before["pps"]) <= 2 and view_reload == view_before
                and abs(sl_reload - view_before["scrollLeft"]) <= 1)
            # Quick preview plays from 2 s (the first cue), with the Audio tab's master meter
            page.get_by_role("tab", name="Audio").click()
            page.wait_for_selector(".mixer")
            page.get_by_role("tab", name="Quick preview").click()
            blur(); page.keyboard.press("Escape"); page.keyboard.press("Home")
            page.keyboard.press("Shift+ArrowRight"); page.keyboard.press("Shift+ArrowRight")
            tc0 = page.locator(".qp-bar .tl-timecode").inner_text()
            page.get_by_role("button", name="Play", exact=True).click()
            page.wait_for_timeout(1200)
            meter = page.get_by_label("Master level").get_attribute("aria-valuenow")
            cap_txt = page.locator("[data-testid=caption-overlay] .qp-caption-text").all_inner_texts()
            page.wait_for_timeout(400)
            tc1 = page.locator(".qp-bar .tl-timecode").inner_text()
            shot(page, "07-reopened-playing")
            page.get_by_role("button", name="Pause", exact=True).click()
            notes["quick_preview"] = {"timecode_before": tc0, "timecode_after": tc1, "master_meter": meter,
                                      "caption_overlay": cap_txt}
            chk["A7_quick_preview_plays"] = (tc1 != tc0 and tc0.startswith("0:00:02") and meter is not None
                                             and float(meter) > -60 and any("First caption" in c for c in cap_txt))
            # the render history lists both exports; their downloads give the same bytes
            page.locator(".rail-list .thumb").first.click()
            page.locator(".stage-bar .stage-actions").get_by_role("button", name="Export", exact=True).click()
            dlg = page.get_by_role("dialog", name="Export")
            dlg.wait_for()
            page.wait_for_selector(".render-row[data-status='completed'] a.btn")
            links = dlg.locator(".render-row[data-status='completed'] a.btn")
            got = {}
            for i in range(links.count()):
                with page.expect_download() as dl:
                    links.nth(i).click()
                p = tmp / f"download_{i}"
                dl.value.save_as(p)
                got[dl.value.suggested_filename] = sha(p.read_bytes())
            notes["history_downloads"] = got
            chk["A7_render_history_lists_both_exports_and_downloads_work"] = (
                links.count() == 2 and got.get(e_mp4["output"]["filename"]) == sha_mp4
                and got.get(e_wav["output"]["filename"]) == sha_wav)
            dlg.get_by_role("button", name="Close export").click()
            lap("7_reopen")

            # ═══ 8. Render again after a small edit (a caption in the first segment) ═══
            page.get_by_role("tab", name="Captions").click()
            r1 = page.locator(f"[data-cue-row='{q[0]}']")
            r1.wait_for()
            t1 = r1.locator("textarea")
            t1.fill("First caption, again"); t1.press("Control+Enter")
            saved()
            d8 = server_doc()
            chk["A8_edit_saved_as_revision_N_plus_1"] = d8["sequence"]["revision"] == N + 1
            page.locator(".rail-list .thumb").first.click()
            page.locator(".stage-bar .stage-actions").get_by_role("button", name="Export", exact=True).click()
            dlg = page.get_by_role("dialog", name="Export")
            dlg.wait_for()
            dlg.locator(".render-new select").first.select_option("mp4_h264")
            dlg.get_by_role("button", name="Render", exact=True).click()
            page.wait_for_function("() => document.querySelectorAll(\".render-row[data-status='completed'] a.btn\").length >= 3",
                                   timeout=600000)
            hist = page.request.get(f"{BASE}/api/v2/sequences/{sid}/renders").json()["renders"]
            e2 = next(e for e in hist if e["output"] and e["revision"] == N + 1)
            mp4b = tmp / "export2.mp4"
            mp4b.write_bytes(page.request.get(BASE + e2["output"]["url"]).body())
            stats = (e2.get("result") or {})
            notes["export2"] = {"revision": e2["revision"], "filename": e2["output"]["filename"], "result": stats}
            chk["A8_second_render_pins_revision_N_plus_1"] = e2["revision"] == N + 1 \
                and e2["output"]["filename"] == f"Flow cut (rev {N + 1}).mp4"
            seg_stats = stats.get("stats", stats)
            chk["A8_only_the_changed_segment_rendered"] = (
                seg_stats.get("segments") == 3 and seg_stats.get("rendered") == 1 and seg_stats.get("reused") == 2
                and (seg_stats.get("audio") or {}).get("reused") is True)
            g2 = rl.read_rgb(mp4b, W, H)
            gray2 = g2.mean(axis=3)
            same_frames = len(g2) == len(g)
            decs2 = [rl.decode(gray2[k]) if k < CUT_F else rl.decode(gray2[k, B_RECT[1]:B_RECT[3], B_RECT[0]:B_RECT[2]])
                     for k in range(len(g2))]
            cue1 = frames_of(2 * S, 5 * S)
            diff = np.abs(g2.astype(np.int16) - g.astype(np.int16)).max(axis=(1, 2, 3)) if same_frames else None
            seg0 = range(0, SPLIT_F)
            differing = [k for k in range(len(g2)) if diff[k] > 0] if same_frames else None
            band2 = g2[:, 200:H, :, :].min(axis=3) > 235
            band1 = band > 235
            xor = (band1 ^ band2).sum(axis=(1, 2)) if same_frames else None
            edit_frames = sorted(k for k in range(len(g2)) if xor[k] > 20) if same_frames else []
            outside_seg0 = [k for k in (differing or []) if k not in seg0]
            psnr_seg0_rest = []
            for k in seg0:
                if k in cue1 or not same_frames:
                    continue
                mse = float(((g2[k].astype(float) - g[k].astype(float)) ** 2).mean())
                psnr_seg0_rest.append(99.0 if mse == 0 else 10 * math.log10(255 ** 2 / mse))
            notes["rerender_compare"] = {
                "frames": [len(g), len(g2)], "differing_frames": len(differing or []),
                "differing_outside_segment_0": outside_seg0[:10],
                "caption_band_changed_frames": [edit_frames[0], edit_frames[-1], len(edit_frames)] if edit_frames else None,
                "cue_frames": [min(cue1), max(cue1), len(cue1)],
                "segment_0_rest_min_psnr_db": round(min(psnr_seg0_rest), 2) if psnr_seg0_rest else None}
            chk["A8_edit_measured_on_its_cue_frames_only"] = same_frames and set(edit_frames) == cue1
            chk["A8_otherwise_the_same_frames_and_reused_segments_pixel_identical"] = (
                same_frames and decs2 == decs and not outside_seg0)
            again = sha(page.request.get(BASE + e_mp4["output"]["url"]).body())
            notes["first_export_sha256_after"] = again
            chk["A8_first_export_unchanged_sha256"] = again == sha_mp4
            dlg.get_by_role("button", name="Close export").click()
            shot(page, "08-rerendered")
            lap("8_render_again")

            # ═══ 9. Isolation spot check ═══
            ctx3 = browser.new_context()
            other = ctx3.new_page()
            watch(other)
            register(other, "intruder")
            jobs = [e["job"]["id"] for e in hist]
            urls = [f"/api/v2/projects/{pid}", f"/api/v2/sequences/{sid}", f"/api/v2/sequences/{sid}/revisions",
                    f"/api/v2/sequences/{sid}/revisions/{N}", f"/api/v2/sequences/{sid}/renders",
                    f"/api/v2/sequences/{sid}/duck-envelope"]
            urls += [f"/api/v2/media/{m}/file" for m in (A, B, SP, MU)]
            urls += [f"/api/v2/media/{m}/derivatives/waveform" for m in (A, B, SP, MU)]
            urls += [f"/api/v2/jobs/{j}" for j in jobs]
            urls += [e["output"]["url"] for e in hist if e["output"]]
            iso = {u: other.request.get(BASE + u).status for u in urls}
            notes["isolation"] = iso
            chk["A9_isolation_second_user_gets_404_for_every_id"] = all(s == 404 for s in iso.values())
            ctx3.close()
            lap("9_isolation")
            chk["A9_no_console_errors"] = not res["console_errors"]
            chk["A9_no_requests_to_other_hosts"] = not res["foreign_requests"]
            browser.close()
            browser = None
    except Exception as exc:  # noqa: BLE001 — recorded, so a failing step names itself
        import traceback
        res["error"] = f"{type(exc).__name__}: {exc}"[:2000]
        res["traceback"] = traceback.format_exc()[-3000:]
        chk["completed_all_steps"] = False
    finally:
        if browser:
            try:
                browser.close()
            except Exception:  # noqa: BLE001
                pass
        server.terminate()
        try:
            server.wait(10)
        except Exception:  # noqa: BLE001
            server.kill()
    res["checks"] = {k: bool(v) for k, v in chk.items()}
    res["passed"] = sum(res["checks"].values())
    res["total"] = len(res["checks"])
    res["ok"] = res["passed"] == res["total"] and "error" not in res
    res["run_time_s"] = round(time.time() - t_start, 1)
    return res


def main() -> int:
    runs = int(sys.argv[sys.argv.index("--runs") + 1]) if "--runs" in sys.argv else 1
    headed = "--headed" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "studio_api", "frontend/src", "web_server.py"],
                                cwd=ROOT, capture_output=True, text=True).stdout.strip())
    out = {"suite": "phase3_m8_full_flow", "plan": "PHASE3_M8_PLAN revision 7 §7.1, A1–A9", "commit": commit,
           "app_code_dirty": dirty, "machine": {"os": platform.platform(), "cpu": platform.processor(),
                                                "python": platform.python_version()},
           "procedure": "tests/e2e/phase3_m8_full_flow.py" + (f" --runs {runs}" if runs > 1 else ""), "runs": []}
    for k in range(1, runs + 1):
        r = run_once(k, headed)
        out["runs"].append(r)
        print(f"run {k}: {r['passed']}/{r['total']} {'OK' if r['ok'] else 'FAILED'} in {r['run_time_s']} s"
              + (f" — {r['error']}" if r.get("error") else ""))
        for name, v in r["checks"].items():
            if not v:
                print("  FAIL", name)
    out["consecutive_passing_runs"] = next((i for i, r in enumerate(out["runs"]) if not r["ok"]), len(out["runs"]))
    out["all_runs_passed"] = all(r["ok"] for r in out["runs"])
    (OUT / "e2e-m8-flow-results.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    return 0 if out["all_runs_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
