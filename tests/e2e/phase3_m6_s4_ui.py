"""
M6 S4 owner UI follow-up in a real browser, with the real worker and the real speech-to-text engine (not part of
pytest). Needs AIKINZ_TEST_ASR=<model> (copied from ~/.aikinz/models) and the pinned FLEURS subset
(tools/fetch_fleurs.py); without them it stops at once.

Material: 3 real Mandarin FLEURS clips (tests/asr_eval.py "normal") as one clip on the Dialogue track. The first
caption track is renamed "Captions 1"; "Captions 2" and "Captions 3" are made with "+ Track", and Captions 3 is
renamed "Captions 126" in the track settings.

  H. Heading: the caption list heading is the selected track's name and count. It is checked against the track
     selector and the saved document after every switch, after creating a track, generating captions, deleting
     a caption, undo and reload.
  F. A fresh transcription per caption track: transcribe into Captions 1 and generate; create Captions 2. It
     shows no transcript, no job and "Transcribe". Nothing is sent to /transcribe until Transcribe is clicked.
     The server has no transcript or job for that track. Transcribe for Captions 2: the request names Captions 2
     and is a new job (not Captions 1's cached result). Its captions go only into Captions 2, and Captions 1 is
     unchanged. Back on Captions 1 its own transcript is shown. After a reload the choice, the contents and each
     track's own transcript are kept.
  I. Information icons: every field's help is available from its icon on hover, on keyboard focus (Tab), and on
     click (it stays open until a click elsewhere or Escape). The text equals the hidden description the control
     points to. The tooltip lies inside the viewport and nothing covers it, so neither the panel nor the window
     clips it.
  A. Alignment: in every field row the label, the icon slot and the control start at the same x, and all selects
     and inputs have the same width. Hiding a row's icon moves nothing, because the slot stays reserved.

Writes screenshots 85–88 and e2e-m6-s4-ui-results.json to docs/screenshots/phase3/.
Usage:  set AIKINZ_TEST_ASR=whisper_base && .venv\\Scripts\\python tests\\e2e\\phase3_m6_s4_ui.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5076
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
HELP_IDS = ["help-caption-track", "help-track-language", "help-file", "asr-language-hint", "help-model", "help-quality",
            "help-vad", "asr-quiet-hint"]

MEASURE_ROWS = """() => [...document.querySelectorAll('.cap-editor .field-row')].filter((r) => r.offsetParent).map((r) => {
  const R = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return { l: +b.left.toFixed(2), w: +b.width.toFixed(2), r: +b.right.toFixed(2) } }
  const input = r.querySelector('.field-row-control > select, .field-row-control > input')
  return { row: r.dataset.testid ?? null, label: r.querySelector('.field-row-label').textContent.trim(), icon: !!r.querySelector('.info-tip'),
    labelBox: R(r.querySelector('.field-row-label')), slot: R(r.querySelector('.field-row-info')), control: R(r.querySelector('.field-row-control')),
    input: R(input), inputKind: input ? (input.tagName === 'SELECT' ? 'select' : input.type) : (r.querySelector('[role=radiogroup]') ? 'radiogroup' : null) }
})"""

TIP_STATE = """(tid) => {
  const pop = document.querySelector(`[data-testid="${tid}-pop"]`), sr = document.querySelector(`[data-testid="${tid}"]`)
  const icon = document.querySelector(`[data-testid="${tid}-icon"]`)
  if (!pop) return { open: false, expanded: icon?.getAttribute('aria-expanded') }
  const b = pop.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight
  const pts = [[b.left + 3, b.top + 3], [b.right - 3, b.top + 3], [b.left + 3, b.bottom - 3], [b.right - 3, b.bottom - 3], [(b.left + b.right) / 2, (b.top + b.bottom) / 2]]
  const onTop = pts.every(([x, y]) => pop.contains(document.elementFromPoint(x, y)))
  const ctl = document.querySelector(`[aria-describedby~="${sr?.id}"]:not(.info-tip)`)
  return { open: getComputedStyle(pop).visibility === 'visible', text: pop.textContent, sr: sr?.textContent, expanded: icon?.getAttribute('aria-expanded'),
    inside: b.left >= 0 && b.top >= 0 && b.right <= vw && b.bottom <= vh, onTop, box: [Math.round(b.left), Math.round(b.top), Math.round(b.width), Math.round(b.height)],
    controlDescribed: !!ctl, iconDescribed: icon?.getAttribute('aria-describedby') === sr?.id }
}"""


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


def same(xs, tol=0.6):
    xs = [x for x in xs if x is not None]
    return bool(xs) and max(xs) - min(xs) <= tol


def main() -> int:
    asr_model = os.environ.get("AIKINZ_TEST_ASR")
    if not asr_model:
        print("AIKINZ_TEST_ASR is not set: nothing to do"); return 2
    import asr_eval as ev
    from playwright.sync_api import sync_playwright
    from studio_api import models as mdl
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_s4ui_"))
    m = ev.fleurs("cmn_hans_cn", 3, "zh")
    fx = ev.build(m, "normal", "s4ui")
    wav = tmp / "fleurs_zh_three.wav"
    shutil.copy(fx["wav"], wav)
    dur = fx["duration_s"]
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    folder = f"{asr_model}@{mdl.bundle_digest(mdl.BUNDLES[asr_model])[:16]}"
    real = Path(os.environ.get("AIKINZ_TEST_ASR_MODELS") or (Path.home() / ".aikinz" / "models")) / folder
    shutil.copytree(real, tmp / "data" / "models" / folder)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}, "notes": {"material": {"fleurs_clips": [u["id"] for u in m.units],
               "condition": "normal", "duration_s": round(dur, 3), "model": asr_model}}}
    chk, notes = results["checks"], results["notes"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda msg: msg.type == "error" and results["console_errors"].append(msg.text))
            sent = []                                                 # every transcription request the page makes

            def on_request(r):
                if "/transcri" in r.url and "/video/transcription" not in r.url:
                    sent.append({"method": r.method, "url": r.url.replace(BASE, ""), "body": r.post_data_json if r.method == "POST" else None})
            page.on("request", on_request)
            hdr = register(page, "nora")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "S4 UI", "kind": "video"}).json()["project"]["id"]
            r = page.request.post(f"{BASE}/api/v2/projects/{pid}/media", headers=hdr,
                                  multipart={"file": {"name": wav.name, "mimeType": "audio/wav", "buffer": wav.read_bytes()}})
            assert r.ok, r.text()[:300]
            mid = r.json()["media"]["id"]
            s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": "Tracks"}).json()
            sid, tl = s["sequence"]["id"], s["timeline"]
            for t in tl["tracks"]:
                if t["id"] == "t_a1":
                    t["items"] = [{"id": "c_a", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": round(dur * S)}]
                if t["id"] == "t_c1":
                    t["language"], t["name"] = "zh-Hans", "Captions 1"
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": tl, "reason": "manual"})
            assert r.ok, r.text()[:300]
            page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            page.wait_for_selector(".tl-clip[data-clip=c_a]")
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
            page.get_by_role("tab", name="Captions").click()
            page.wait_for_function("() => document.querySelector('[data-testid=asr-status]')?.textContent.includes('Speech-to-text: Available')", timeout=120000)

            def saved():
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=20000)

            def server_tracks():
                t = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]
                return {x["id"]: x for x in t["tracks"] if x["kind"] == "caption"}

            def heading():
                return page.locator("[data-testid=caption-list-heading]").text_content()

            def view():
                """The heading, the selected option and the panel's transcription state, read together."""
                return page.evaluate("""() => {
                  const sel = document.querySelector('[data-testid=caption-track-select]')
                  return { heading: document.querySelector('[data-testid=caption-list-heading]')?.textContent,
                    value: sel.value, option: sel.selectedOptions[0]?.textContent,
                    transcript: !!document.querySelector('[data-testid=transcript]'),
                    fresh: !!document.querySelector('[data-testid=transcribe-fresh]'),
                    progress: !!document.querySelector('[data-testid=transcribe-progress]'),
                    start: document.querySelector('[data-testid=transcribe-start]')?.textContent.trim() ?? null,
                    dest: document.querySelector('[data-testid=generate-destination]')?.textContent ?? null }
                }""")

            def heading_matches(v, tracks=None):
                """The heading is "<name> (<count>)" of the selected option's track (and of the saved document)."""
                name, count = v["option"].rsplit(" (", 1)
                ok = v["heading"] == f"{name} ({count.split(')')[0]})"
                if tracks is not None:
                    t = tracks.get(v["value"])
                    ok = ok and t is not None and v["heading"] == f"{t['name']} ({len(t['cues'])})"
                return ok

            def select_track(tid):
                page.locator("[data-testid=caption-track-select]").select_option(tid); page.wait_for_timeout(400)
                return view()

            def session(tid):
                return page.request.get(f"{BASE}/api/v2/media/{mid}/transcript?sequence_id={sid}&caption_track_id={tid}").json()

            def generate():
                page.locator("[data-testid=generate-captions]").click()
                page.wait_for_selector("[data-testid=generate-summary]")
                dlg = page.locator("[data-testid=generate-destination-dialog]").text_content()
                page.get_by_role("button", name="Add captions", exact=True).click()
                page.wait_for_function("() => !document.querySelector('[data-testid=generate-summary]')")
                saved(); page.wait_for_timeout(1200); saved()
                return dlg

            # ── H/F start: Captions 1, nothing transcribed ──
            v0 = view()
            chk["H_heading_is_the_selected_track_name_and_count"] = v0["heading"] == "Captions 1 (0)" and heading_matches(v0, server_tracks())
            chk["F_first_track_starts_untranscribed"] = not v0["transcript"] and v0["fresh"] and v0["start"] == "Transcribe"

            # ── I. information icons: hover ──
            page.locator("[data-testid=caption-language]").select_option("__other__"); page.wait_for_timeout(250)
            help_ids = HELP_IDS + ["help-language-code"]
            hover = {}
            for tid in help_ids:
                icon = page.locator(f"[data-testid='{tid}-icon']")
                icon.scroll_into_view_if_needed(); icon.hover(); page.wait_for_timeout(250)
                st = page.evaluate(TIP_STATE, tid)
                page.mouse.move(5, 995); page.wait_for_timeout(350)
                st["closes_on_leave"] = not page.evaluate(TIP_STATE, tid)["open"]
                hover[tid] = st
            notes["hover"] = hover
            chk["I_every_help_text_shows_on_hover"] = all(h["open"] and h["text"] == h["sr"] and len(h["text"]) > 20 for h in hover.values())
            chk["I_tooltips_inside_the_viewport_and_not_covered"] = all(h["inside"] and h["onTop"] for h in hover.values())
            chk["I_tooltips_close_when_the_pointer_leaves"] = all(h["closes_on_leave"] for h in hover.values())
            chk["I_controls_and_icons_point_to_the_help_text"] = all(h["controlDescribed"] and h["iconDescribed"] for h in hover.values())

            # ── A. alignment (with the language-code row open) ──
            rows = page.evaluate(MEASURE_ROWS)
            boxes = [x for x in rows if x["input"]]
            notes["rows"] = rows
            fields = [x for x in rows if x["inputKind"] in ("select", "text")]
            chk["A_labels_icon_slots_and_controls_share_their_x"] = (
                same([x["labelBox"]["l"] for x in rows]) and same([x["slot"]["l"] for x in rows])
                and same([x["control"]["l"] for x in rows]) and all(abs(x["slot"]["w"] - 18) < 0.6 for x in rows))
            chk["A_every_select_and_input_has_the_same_width"] = (
                len(fields) >= 6 and same([x["input"]["w"] for x in fields]) and same([x["input"]["l"] for x in fields])
                and same([x["control"]["w"] for x in rows]) and all(abs(x["input"]["w"] - x["control"]["w"]) < 0.6 for x in fields))
            chk["A_checkboxes_start_at_the_control_column"] = all(abs(x["input"]["l"] - x["control"]["l"]) < 0.6 for x in boxes)
            # a row without an icon keeps its slot: hide the Model icon and measure again
            page.evaluate("() => { document.querySelector('[data-testid=help-model-icon]').style.display = 'none' }")
            rows2 = page.evaluate(MEASURE_ROWS)
            page.evaluate("() => { document.querySelector('[data-testid=help-model-icon]').style.display = '' }")
            before_m = next(x for x in rows if x["row"] == "row-model")
            after_m = next(x for x in rows2 if x["row"] == "row-model")
            chk["A_a_row_without_an_icon_keeps_the_same_control_box"] = (
                after_m["input"] == before_m["input"] and after_m["control"] == before_m["control"] and after_m["slot"] == before_m["slot"])
            page.locator("[data-testid=help-track-language-icon]").scroll_into_view_if_needed()
            page.locator("[data-testid=help-file-icon]").hover(); page.wait_for_timeout(250)
            page.screenshot(path=str(OUT / "85-m6-captions-fields-info-icons.png"))
            page.mouse.move(5, 995); page.wait_for_timeout(350)
            page.locator("[data-testid=caption-language]").select_option("zh-Hans"); page.wait_for_timeout(250)

            # ── I. keyboard: Tab through the form; each icon opens its help while focused ──
            page.locator("[data-testid=caption-track-select]").focus()
            page.keyboard.press("Shift+Tab"); page.wait_for_timeout(150)
            kb, seen = {}, []
            for _ in range(90):                     # Caption style and Caption position now come before speech-to-text
                f = page.evaluate("() => { const e = document.activeElement; return { tid: e?.dataset?.testid ?? null, info: !!e?.classList.contains('info-tip') } }")
                if f["info"] and f["tid"]:
                    tid = f["tid"][:-len("-icon")]
                    page.wait_for_timeout(120)
                    kb[tid] = page.evaluate(TIP_STATE, tid)
                    seen.append(tid)
                if f["tid"] == "transcribe-start":
                    break
                page.keyboard.press("Tab"); page.wait_for_timeout(80)
            notes["keyboard_icons_in_tab_order"] = seen
            chk["I_every_help_text_shows_on_keyboard_focus"] = (seen == HELP_IDS and all(
                k["open"] and k["text"] == k["sr"] and k["inside"] and k["expanded"] == "true" for k in kb.values()))
            page.locator("[data-testid=help-quality-icon]").focus(); page.wait_for_timeout(150)
            page.screenshot(path=str(OUT / "86-m6-captions-help-on-keyboard-focus.png"))
            page.keyboard.press("Escape"); page.wait_for_timeout(150)
            esc = page.evaluate(TIP_STATE, "help-quality")
            focused_still = page.evaluate("() => document.activeElement?.dataset.testid") == "help-quality-icon"
            chk["I_escape_closes_the_help_and_keeps_focus"] = not esc["open"] and focused_still
            page.evaluate("() => document.activeElement?.blur()")
            # click: stays open after the pointer leaves, closes on a click elsewhere
            page.locator("[data-testid=help-vad-icon]").click(); page.mouse.move(5, 995); page.wait_for_timeout(400)
            pinned = page.evaluate(TIP_STATE, "help-vad")["open"]
            page.locator("[data-testid=caption-list-heading]").click(); page.wait_for_timeout(200)
            chk["I_click_keeps_the_help_open_until_a_click_elsewhere"] = pinned and not page.evaluate(TIP_STATE, "help-vad")["open"]

            # ── F. transcribe into Captions 1 and generate ──
            page.locator("select[aria-label='Spoken language']").select_option("zh")
            n_sent = len(sent)
            page.locator("[data-testid=transcribe-start]").click()
            page.wait_for_selector("[data-testid=transcript]", timeout=600000)
            post1 = [x for x in sent[n_sent:] if x["method"] == "POST"]
            chk["F_transcribe_names_captions_1"] = (len(post1) == 1 and post1[0]["body"]["sequence_id"] == sid
                                                    and post1[0]["body"]["caption_track_id"] == "t_c1")
            saved()
            g1 = generate()
            t_after1 = server_tracks()
            c1_cues = t_after1["t_c1"]["cues"]
            v1 = view()
            chk["H_heading_after_generating"] = (len(c1_cues) > 0 and v1["heading"] == f"Captions 1 ({len(c1_cues)})"
                                                 and heading_matches(v1, t_after1) and "Destination: Captions 1" in g1)
            tr1 = session("t_c1")["transcript"]

            # ── F. create Captions 2: a fresh state, nothing starts ──
            n_sent = len(sent)
            page.locator("[data-testid=add-caption-track]").click(); page.wait_for_timeout(300)
            v2 = view()
            t2_id = v2["value"]
            page.wait_for_timeout(3000)                                      # anything automatic would have started by now
            v2b = view()
            after_create = sent[n_sent:]
            s2 = session(t2_id)
            notes["requests_after_creating_captions_2"] = after_create
            chk["H_new_track_heading_shows_zero"] = v2["heading"] == "Captions 2 (0)" and heading_matches(v2)
            chk["F_new_track_shows_a_clean_state"] = (not v2["transcript"] and not v2b["transcript"] and v2b["fresh"]
                                                      and not v2b["progress"] and v2b["start"] == "Transcribe" and v2b["dest"] is None)
            chk["F_creating_a_track_starts_no_transcription"] = (not any(x["method"] == "POST" for x in after_create)
                                                                 and s2 == {"transcript": None, "job": None})
            chk["F_the_panel_asked_only_for_captions_2s_own_transcript"] = bool(after_create) and all(
                f"caption_track_id={t2_id}" in x["url"] for x in after_create if x["method"] == "GET")
            page.locator("[data-testid=transcribe-start]").scroll_into_view_if_needed()
            page.screenshot(path=str(OUT / "87-m6-new-track-fresh-transcription.png"))

            # back to Captions 1: its own transcript; then Captions 2 again: still clean
            v = select_track("t_c1")
            back1 = v["transcript"] and v["start"] == "Transcribe again" and v["heading"] == f"Captions 1 ({len(c1_cues)})"
            v = select_track(t2_id)
            chk["F_switching_shows_each_tracks_own_state"] = back1 and not v["transcript"] and v["fresh"] and v["heading"] == "Captions 2 (0)"

            # ── F. transcribe for Captions 2: a new job for that track ──
            n_sent = len(sent)
            with page.expect_response(lambda r: r.request.method == "POST" and "/transcribe" in r.url) as resp:
                page.locator("[data-testid=transcribe-start]").click()
            first = resp.value
            post2 = [x for x in sent[n_sent:] if x["method"] == "POST"]
            chk["F_transcribe_names_captions_2_and_is_a_new_job"] = (
                len(post2) == 1 and post2[0]["body"]["caption_track_id"] == t2_id and post2[0]["body"]["sequence_id"] == sid
                and post2[0]["body"]["language"] == "zh" and first.status == 202 and first.json()["cached"] is False)
            # Owner report after this follow-up: the request was refused as a schema error by an older server.
            # The body is exactly the five ASR fields, the two session fields and (optionally) quiet_speech, and
            # this server accepts it: no "Expected exactly …" anywhere in the panel.
            asr_keys = {"engine", "model", "language", "quality", "vad_filter"}
            keys = [set(x["body"]) for x in post1 + post2]
            chk["F_request_body_is_the_session_schema_and_accepted"] = (
                all(asr_keys | {"sequence_id", "caption_track_id"} <= k <= asr_keys | {"sequence_id", "caption_track_id", "quiet_speech"}
                    for k in keys) and first.status == 202
                and "Expected exactly" not in page.locator("section.cap-transcribe").inner_text())
            notes["transcribe_request_keys"] = sorted(keys[-1])
            page.wait_for_selector("[data-testid=transcript]", timeout=600000)
            saved()
            g2 = generate()
            t_after2 = server_tracks()
            c2_cues = t_after2[t2_id]["cues"]
            tr2 = session(t2_id)["transcript"]
            v = view()
            notes["transcripts"] = {"captions_1": {"id": tr1["id"], "session": tr1["session"]},
                                    "captions_2": {"id": tr2["id"], "session": tr2["session"]}}
            chk["F_generated_only_into_captions_2_captions_1_unchanged"] = (
                len(c2_cues) > 0 and "Destination: Captions 2" in g2 and t_after2["t_c1"]["cues"] == c1_cues
                and tr2["id"] != tr1["id"] and tr2["session"]["caption_track_id"] == t2_id)
            chk["H_heading_after_generating_into_captions_2"] = v["heading"] == f"Captions 2 ({len(c2_cues)})" and heading_matches(v, t_after2)
            page.locator("[data-testid=caption-list-heading]").scroll_into_view_if_needed()
            page.screenshot(path=str(OUT / "88-m6-captions-2-heading-and-list.png"))

            # ── H. a third track, renamed "Captions 126"; switch between all three ──
            page.locator("[data-testid=add-caption-track]").click(); page.wait_for_timeout(300)
            t3_id = view()["value"]
            page.get_by_role("button", name="Track settings: Captions 3").click(); page.wait_for_timeout(300)
            name_in = page.locator(".track-inspector input.input")
            name_in.fill("Captions 126"); name_in.press("Enter"); page.wait_for_timeout(300)
            page.get_by_role("tab", name="Captions").click(); page.wait_for_timeout(300)
            saved(); page.wait_for_timeout(1200); saved()
            tracks = server_tracks()
            sw = {}
            for tid, want in ((t3_id, "Captions 126 (0)"), ("t_c1", f"Captions 1 ({len(c1_cues)})"),
                              (t2_id, f"Captions 2 ({len(c2_cues)})"), (t3_id, "Captions 126 (0)")):
                v = select_track(tid)
                sw[f"{tid}:{len(sw)}"] = {"heading": v["heading"], "ok": v["heading"] == want and heading_matches(v, tracks)}
            notes["switches"] = sw
            chk["H_switching_between_three_tracks"] = all(x["ok"] for x in sw.values())
            chk["F_renamed_third_track_is_fresh_too"] = (not view()["transcript"] and view()["fresh"]
                                                         and session(t3_id) == {"transcript": None, "job": None})

            # ── H. delete a caption and undo ──
            select_track(t2_id)
            first_row = page.locator(".cue-list [data-cue-row]").first
            first_row.get_by_role("button", name="Delete").click(); page.wait_for_timeout(300)
            after_del = heading()
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Control+z"); page.wait_for_timeout(400)
            after_undo = heading()
            chk["H_heading_after_delete_and_undo"] = (after_del == f"Captions 2 ({len(c2_cues) - 1})"
                                                      and after_undo == f"Captions 2 ({len(c2_cues)})")
            saved(); page.wait_for_timeout(1200); saved()

            # ── reload: choice, contents and each track's own transcript ──
            page.reload(); page.wait_for_selector(".tl-clip[data-clip=c_a]")
            page.get_by_role("tab", name="Captions").click(); page.wait_for_selector("[data-testid=caption-track-select]")
            page.wait_for_selector("[data-testid=transcript]", timeout=20000)
            tracks = server_tracks()
            v = view()
            ok_reload = (v["value"] == t2_id and v["heading"] == f"Captions 2 ({len(c2_cues)})" and heading_matches(v, tracks)
                         and v["transcript"] and (v["dest"] or "").startswith("Into “Captions 2”")
                         and tracks[t2_id]["cues"] == c2_cues and tracks["t_c1"]["cues"] == c1_cues)
            v3 = select_track(t3_id)
            v1r = select_track("t_c1")
            chk["F_H_reload_keeps_the_choice_contents_and_each_tracks_transcript"] = (
                ok_reload and not v3["transcript"] and v3["fresh"] and v3["heading"] == "Captions 126 (0)"
                and v1r["transcript"] and v1r["heading"] == f"Captions 1 ({len(c1_cues)})")
            notes["cues"] = {"Captions 1": len(c1_cues), "Captions 2": len(c2_cues), "Captions 126": 0}
            ctx.close(); browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except Exception:
            server.kill()
    results["passed"] = sum(1 for v in chk.values() if v)
    results["total"] = len(chk)
    (OUT / "e2e-m6-s4-ui-results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    for k, v in chk.items():
        print("PASS" if v else "FAIL", k)
    print(f"{results['passed']}/{results['total']}  console errors: {len(results['console_errors'])}")
    return 0 if results["passed"] == results["total"] and not results["console_errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
