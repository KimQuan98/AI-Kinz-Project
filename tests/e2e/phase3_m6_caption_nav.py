"""
M6 S4 owner follow-up (sync report + caption workflow) in a real browser with the real worker and the real
speech-to-text engine (not part of pytest). Needs AIKINZ_TEST_ASR=<model> (copied from ~/.aikinz/models) and
the pinned FLEURS subset (tools/fetch_fleurs.py); without them it stops at once.

Material: 6 real Mandarin FLEURS clips over a music bed (tests/asr_eval.py "music"), each clip's speech onset
measured from its own audio. On the Dialogue track as TWO clips: A (source 0 → split, at 1 s, speed 1) and B
(source split → end, a non-zero in-point, 2 s after A, speed 1.25).

  B. Layout: the Caption track and its Language come first, then File, Spoken language, Model, Quality, Skip parts
     without speech, Include quiet speech; the track selector is visible without scrolling.
  C. Destination: with "Captions 2" chosen, Generate captions adds to Captions 2 only (the dialog says so) and
     Captions 2 stays chosen; then Captions 3 the same (since the S4 UI follow-up each caption track has its own
     transcription, so Captions 3 starts without a transcript and is transcribed first); counts survive save and
     reload, and so does the choice.
  D. Double-click on a timeline caption of another track (Captions 3 open) opens the Captions tab on ITS track,
     scrolled to it (a row outside the virtualised list's first screen), selected, its text focused; at low zoom a
     caption group zooms in first. E does the same for the selected caption from another tab, and from the
     keyboard alone (focus, Ctrl+→, Enter, E); E with nothing selected only announces; E typed in a caption's text
     stays text. A caption selected on another track than the open one is named with "Show it".
  E. Delete a selected caption and undo it; tabs Inspector → Audio → Captions keep the track.
  Timing. Quick Preview plays the sequence: every animation frame the audio clock, the source time each audio
     element plays and the overlay's caption are sampled. The audio heard is mapped to the timeline with
     timeline = start + (source − in) / speed; the overlay must show the cue the saved timeline has there; each
     caption's appearance is measured against its cue start and against the speech onset of its clip.

Writes screenshots 80–84 and e2e-m6-caption-nav-results.json to docs/screenshots/phase3/.
Usage:  set AIKINZ_TEST_ASR=whisper_base && .venv\\Scripts\\python tests\\e2e\\phase3_m6_caption_nav.py
"""
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5075
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
SPEED_B = 1.25
GAP_S = 2.0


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


def stat(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return {"n": 0}
    a = sorted(abs(x) for x in xs)
    return {"n": len(a), "median_ms": round(statistics.median(a) * 1000), "p95_ms": round(a[min(len(a) - 1, int(0.95 * (len(a) - 1) + 0.5))] * 1000),
            "max_ms": round(a[-1] * 1000), "signed_median_ms": round(statistics.median(xs) * 1000)}


def main() -> int:
    asr_model = os.environ.get("AIKINZ_TEST_ASR")
    if not asr_model:
        print("AIKINZ_TEST_ASR is not set: nothing to do"); return 2
    import asr_eval as ev
    import sync_eval as se
    from playwright.sync_api import sync_playwright
    from studio_api import models as mdl
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_capnav_"))
    m = ev.fleurs("cmn_hans_cn", 6, "zh")
    fx = ev.build(m, "music", "capnav")
    wav = tmp / "fleurs_zh_music.wav"
    shutil.copy(fx["wav"], wav)
    onsets = [sp["start"] / 1000 + se.onset_offset(u["audio"])[0] for sp, u in zip(fx["spans"], m.units)]
    split = (fx["spans"][2]["end"] + fx["spans"][3]["start"]) / 2000          # in the pause after clip 3
    dur = fx["duration_s"]
    clips = [{"id": "c_a", "start": 1.0, "in": 0.0, "out": split, "speed": 1.0},
             {"id": "c_b", "start": 1.0 + split + GAP_S, "in": split, "out": dur, "speed": SPEED_B}]

    def tl_of(src):
        for c in clips:
            if c["in"] <= src < c["out"]:
                return c["start"] + (src - c["in"]) / c["speed"]
        return None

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
               "condition": "music", "split_s": round(split, 3), "duration_s": round(dur, 3), "clips": clips}}}
    chk, notes = results["checks"], results["notes"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda msg: msg.type == "error" and results["console_errors"].append(msg.text))
            hdr = register(page, "nora")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Caption nav", "kind": "video"}).json()["project"]["id"]
            r = page.request.post(f"{BASE}/api/v2/projects/{pid}/media", headers=hdr,
                                  multipart={"file": {"name": wav.name, "mimeType": "audio/wav", "buffer": wav.read_bytes()}})
            assert r.ok, r.text()[:300]
            mid = r.json()["media"]["id"]
            s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": "Sync"}).json()
            sid, tl = s["sequence"]["id"], s["timeline"]
            for t in tl["tracks"]:
                if t["id"] == "t_a1":
                    t["items"] = [{"id": c["id"], "media_id": mid, "start_us": round(c["start"] * S), "in_us": round(c["in"] * S),
                                   "out_us": round(c["out"] * S), "speed": c["speed"]} for c in clips]
                if t["id"] == "t_c1":
                    t["language"] = "zh-Hans"
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": tl, "reason": "manual"})
            assert r.ok, r.text()[:300]
            page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            page.wait_for_selector(".tl-clip[data-clip=c_b]")
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
            page.get_by_role("tab", name="Captions").click()
            page.wait_for_function("() => document.querySelector('[data-testid=asr-status]')?.textContent.includes('Speech-to-text: Available')", timeout=120000)

            def saved():
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=20000)

            def server_tracks():
                t = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]
                return {x["name"]: x for x in t["tracks"] if x["kind"] == "caption"}

            def track_value():
                return page.locator("[data-testid=caption-track-select]").input_value()

            # ── B. layout ──
            for _ in range(2):
                page.get_by_role("button", name="Track", exact=True).click(); page.wait_for_timeout(300)
            lay = page.evaluate("""() => {
              const q = (s) => document.querySelector(s)
              const els = { track: q('[data-testid=caption-track-select]'), language: q('[data-testid=caption-language]'),
                file: q("select[aria-label='File to transcribe']"), spoken: q("select[aria-label='Spoken language']"),
                model: q("select[aria-label='Whisper model']"), quality: q('input[name=asr-quality]'),
                skip: q('[data-testid=asr-vad]'), quiet: q('[data-testid=asr-quiet]') }
              const top = Object.fromEntries(Object.entries(els).map(([k, e]) => [k, e ? Math.round(e.getBoundingClientRect().top) : null]))
              const order = Object.keys(els).sort((a, b) => top[a] - top[b] || Object.keys(els).indexOf(a) - Object.keys(els).indexOf(b))
              const head = q('[data-testid=caption-track-head]'), tr = q('section[aria-label=Transcription]')
              const r = els.track.getBoundingClientRect()
              return { top, order, headFirst: !!(head.compareDocumentPosition(tr) & Node.DOCUMENT_POSITION_FOLLOWING),
                trackVisible: r.top >= 0 && r.bottom <= window.innerHeight,
                langHelp: q('[data-testid=help-track-language]')?.textContent ?? '', langLabel: q('[data-testid=row-track-language] .field-row-label')?.textContent ?? '',
                spokenHint: (q('[data-testid=asr-language-hint]')?.textContent ?? '').includes('not a translation') }
            }""")
            notes["layout"] = lay
            chk["B_track_and_language_first_then_transcription_in_order"] = (
                lay["headFirst"] and lay["order"] == ["track", "language", "file", "spoken", "model", "quality", "skip", "quiet"])
            chk["B_track_selector_visible_without_scrolling"] = lay["trackVisible"]
            chk["B_labels_distinguish_track_language_from_spoken_language"] = (
                "does not translate" in lay["langHelp"] and lay["spokenHint"] and lay["langLabel"] == "Track language")
            page.screenshot(path=str(OUT / "80-m6-captions-track-first.png"))

            # ── C. destination: Captions 2, then Captions 3 ──
            opts = page.evaluate("() => [...document.querySelectorAll('[data-testid=caption-track-select] option')].map((o) => [o.value, o.textContent])")
            ids = {label.split(" (")[0]: v for v, label in opts}
            notes["caption_tracks"] = ids
            page.locator("[data-testid=caption-track-select]").select_option(ids["Captions 2"])
            page.locator("select[aria-label='Spoken language']").select_option("zh")
            page.locator("[data-testid=transcribe-start]").click()
            page.wait_for_selector("[data-testid=transcript]", timeout=600000)
            saved()

            def generate(name):
                dest = page.locator("[data-testid=generate-destination]").text_content()
                page.locator("[data-testid=generate-captions]").click()
                page.wait_for_selector("[data-testid=generate-summary]")
                dlg = page.locator("[data-testid=generate-destination-dialog]").text_content()
                page.get_by_role("button", name="Add captions", exact=True).click()
                page.wait_for_function("(n) => !document.querySelector('[data-testid=generate-summary]')", arg=0)
                saved(); page.wait_for_timeout(1200); saved()
                return dest, dlg

            d2, g2 = generate("Captions 2")
            t2 = server_tracks()
            n2 = len(t2["Captions 2"]["cues"])
            chk["C_generated_into_captions_2_only"] = (n2 > 0 and len(t2["Captions"]["cues"]) == 0 and len(t2["Captions 3"]["cues"]) == 0
                                                       and d2.startswith("Into “Captions 2”") and "Destination: Captions 2" in g2)
            chk["C_captions_2_stays_selected"] = track_value() == ids["Captions 2"]
            page.screenshot(path=str(OUT / "81-m6-generated-into-captions-2.png"))
            page.locator("[data-testid=caption-track-select]").select_option(ids["Captions 3"])
            page.wait_for_timeout(500)
            fresh3 = page.locator("[data-testid=transcript]").count() == 0 and page.locator("[data-testid=transcribe-fresh]").count() == 1
            page.locator("[data-testid=transcribe-start]").click()
            page.wait_for_selector("[data-testid=transcript]", timeout=600000)
            saved()
            d3, g3 = generate("Captions 3")
            t3 = server_tracks()
            n3 = len(t3["Captions 3"]["cues"])
            chk["C_generated_into_captions_3_captions_2_unchanged"] = (
                n3 == n2 and t3["Captions 2"]["cues"] == t2["Captions 2"]["cues"] and len(t3["Captions"]["cues"]) == 0
                and "Destination: Captions 3" in g3 and track_value() == ids["Captions 3"] and fresh3)
            page.reload(); page.wait_for_selector(".tl-clip[data-clip=c_b]")
            page.get_by_role("tab", name="Captions").click(); page.wait_for_selector("[data-testid=caption-track-select]")
            labels = page.evaluate("() => [...document.querySelectorAll('[data-testid=caption-track-select] option')].map((o) => o.textContent)")
            chk["C_counts_and_choice_survive_reload"] = (track_value() == ids["Captions 3"]
                                                         and f"Captions 2 ({n2})" in labels and f"Captions 3 ({n3})" in labels)
            for tab in ("Inspector", "Audio", "Captions"):
                page.get_by_role("tab", name=tab).click(); page.wait_for_timeout(250)
            chk["E_tabs_keep_the_caption_track"] = track_value() == ids["Captions 3"]
            notes["cues_per_track"] = {"Captions 2": n2, "Captions 3": n3}

            # ── D. open a caption from the timeline ──
            cues2 = server_tracks()["Captions 2"]["cues"]
            far = cues2[min(len(cues2) - 1, 7)]                       # beyond the list's first screen (about 2.5 rows)

            def opened(cid, track_id):
                return page.evaluate("""([id, tid]) => {
                  const row = document.querySelector(`[data-cue-row="${id}"]`), list = document.querySelector('.cue-list')
                  const ta = row?.querySelector('textarea'), sel = document.querySelector('[data-testid=caption-track-select]')
                  const side = [...document.querySelectorAll('[role=tablist]')].find((l) => [...l.children].some((t) => t.textContent.trim() === 'Captions')); const tab = [...(side?.children ?? [])].find((t) => t.getAttribute('aria-selected') === 'true')
                  const rr = row?.getBoundingClientRect(), lr = list?.getBoundingClientRect()
                  return { tab: tab?.textContent.trim(), track: sel?.value === tid, selected: !!row?.classList.contains('selected'),
                    focused: !!ta && document.activeElement === ta,
                    inView: !!rr && !!lr && rr.top >= lr.top - 1 && rr.bottom <= lr.bottom + 1 && rr.bottom <= window.innerHeight,
                    timelineSel: [...document.querySelectorAll('.tl-cue.selected')].map((c) => c.dataset.cue) } }""", [cid, track_id])

            def show_on_timeline(cid, low=False):
                """Zoom to fit; a caption group (low zoom) is clicked to zoom in first. Returns whether it was grouped."""
                page.get_by_role("button", name="Zoom to fit").click(); page.wait_for_timeout(400)
                if low:
                    for _ in range(10):
                        if page.locator(f"[data-cue-cluster~='{cid}']").count():
                            break
                        page.get_by_role("button", name="Zoom out").click(); page.wait_for_timeout(250)
                grouped = page.locator(f"[data-cue-cluster~='{cid}']").count() > 0
                if grouped:
                    page.locator(f"[data-cue-cluster~='{cid}']").first.click(); page.wait_for_timeout(600)
                    if page.locator(f"[data-cue='{cid}']").count() == 0:          # still grouped: click again
                        page.locator(f"[data-cue-cluster~='{cid}']").first.click(); page.wait_for_timeout(600)
                page.wait_for_selector(f"[data-cue='{cid}']")
                return grouped

            grouped = show_on_timeline(far["id"], low=True)
            page.locator(f"[data-cue='{far['id']}']").dblclick(); page.wait_for_timeout(500)
            o = opened(far["id"], ids["Captions 2"])
            notes["double_click"] = {**o, "cue_index": cues2.index(far), "grouped_at_fit_zoom": grouped}
            chk["D_double_click_opens_its_track_scrolled_selected_and_focused"] = (
                o["tab"] == "Captions" and o["track"] and o["selected"] and o["focused"] and o["inView"] and o["timelineSel"] == [far["id"]])
            chk["D_low_zoom_group_zooms_in_first"] = grouped
            page.screenshot(path=str(OUT / "82-m6-caption-opened-from-timeline.png"))
            page.keyboard.type(" OK"); page.keyboard.press("Control+Enter"); page.wait_for_timeout(300)
            chk["D_text_edited_at_once"] = page.locator(f"[data-cue='{far['id']}']").text_content().endswith(" OK")
            page.evaluate("() => document.activeElement?.blur()"); page.keyboard.press("Control+z"); page.wait_for_timeout(300)
            chk["D_edit_undone"] = page.locator(f"[data-cue='{far['id']}']").text_content() == far["text"].replace("\n", " ") or \
                not page.locator(f"[data-cue='{far['id']}']").text_content().endswith(" OK")

            # E from the Inspector, on a Captions 3 caption (single click selects; E opens)
            cues3 = server_tracks()["Captions 3"]["cues"]
            c3 = cues3[min(len(cues3) - 1, 5)]
            page.get_by_role("tab", name="Inspector").click(); page.wait_for_timeout(200)
            show_on_timeline(c3["id"])
            page.locator(f"[data-cue='{c3['id']}']").click(); page.wait_for_timeout(200)
            page.keyboard.press("e"); page.wait_for_timeout(500)
            o = opened(c3["id"], ids["Captions 3"])
            chk["D_E_opens_the_selected_caption_from_another_tab"] = (o["tab"] == "Captions" and o["track"] and o["selected"]
                                                                       and o["focused"] and o["inView"])
            # E typed inside the caption's text stays text
            before = page.evaluate("() => document.activeElement.value")
            page.keyboard.type("e"); page.wait_for_timeout(200)
            after = page.evaluate("() => document.activeElement.value")
            chk["D_E_in_a_text_field_is_text"] = after == before + "e" and opened(c3["id"], ids["Captions 3"])["focused"]
            page.keyboard.press("Escape")                                     # discards the draft
            # keyboard only: focus a caption on the timeline, Ctrl+→ to the next caption, Enter selects, E opens
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Escape"); page.wait_for_timeout(200)
            prev3 = cues3[0]
            show_on_timeline(prev3["id"])
            page.evaluate(f"() => document.querySelector(\"[data-cue='{prev3['id']}']\").focus()")
            page.keyboard.press("Control+ArrowRight"); page.wait_for_timeout(250)
            kb_id = page.evaluate("() => document.activeElement?.dataset.cue ?? null")
            page.keyboard.press("Enter"); page.wait_for_timeout(200)
            page.keyboard.press("e"); page.wait_for_timeout(500)
            o = opened(kb_id, ids["Captions 3"]) if kb_id else {}
            chk["D_keyboard_only_focus_next_enter_E"] = bool(kb_id) and kb_id == cues3[1]["id"] and o.get("focused") and o.get("selected")
            # E with nothing selected: an announcement only
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Escape"); page.wait_for_timeout(200)
            page.get_by_role("tab", name="Audio").click(); page.wait_for_timeout(200)
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("e"); page.wait_for_timeout(300)
            said = page.locator("[data-testid=announce-assertive]").text_content()
            tab_now = page.evaluate("() => { const side = [...document.querySelectorAll('[role=tablist]')].find((l) => [...l.children].some((t) => t.textContent.trim() === 'Captions')); const tab = [...(side?.children ?? [])].find((t) => t.getAttribute('aria-selected') === 'true'); return tab?.textContent.trim() }")
            chk["D_E_without_a_selected_caption_only_announces"] = "Select a caption to edit it." in said and tab_now == "Audio"

            # a caption of "Captions" (t_c1) selected while Captions 3 is shown → named, "Show it" opens it
            page.get_by_role("tab", name="Captions").click(); page.wait_for_timeout(200)
            page.locator("[data-testid=caption-track-select]").select_option(ids["Captions"])
            page.locator("[data-testid=add-caption]").click(); page.wait_for_timeout(300)
            c1_id = page.evaluate("() => document.querySelector('.cue-list [data-cue-row]')?.dataset.cueRow")
            page.locator("[data-testid=caption-track-select]").select_option(ids["Captions 3"])
            show_on_timeline(c1_id)
            page.locator(f"[data-cue='{c1_id}']").click(); page.wait_for_timeout(300)
            note = page.locator("[data-testid=cue-on-other-track]")
            named = note.count() == 1 and "“Captions”" in note.text_content() and track_value() == ids["Captions 3"]
            page.locator("[data-testid=caption-track-head]").scroll_into_view_if_needed()
            page.screenshot(path=str(OUT / "83-m6-caption-on-other-track.png"))
            note.get_by_role("button", name="Show it").click(); page.wait_for_timeout(500)
            o = opened(c1_id, ids["Captions"])
            chk["E_cue_on_another_track_is_named_and_shown_on_request"] = named and o["track"] and o["focused"] and o["selected"]

            # Delete a selected caption, undo, and open it again
            page.evaluate("() => document.activeElement?.blur()")
            target = cues2[2]
            show_on_timeline(target["id"])
            page.locator(f"[data-cue='{target['id']}']").click(); page.wait_for_timeout(200)
            page.keyboard.press("Delete"); page.wait_for_timeout(300)
            gone = page.locator(f"[data-cue='{target['id']}']").count() == 0
            page.keyboard.press("Control+z"); page.wait_for_timeout(400)
            back = page.locator(f"[data-cue='{target['id']}']").count() == 1
            page.locator(f"[data-cue='{target['id']}']").dblclick(); page.wait_for_timeout(500)
            o = opened(target["id"], ids["Captions 2"])
            chk["E_delete_undo_then_open_again"] = gone and back and o["focused"] and o["track"]
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Escape")
            saved(); page.wait_for_timeout(1200); saved()

            # ── Timing: the audio heard, the transcript and the overlay during playback ──
            final = server_tracks()
            c2 = final["Captions 2"]["cues"]
            ids2 = {c["id"] for c in c2}
            page.get_by_role("button", name="Zoom to fit").click()
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Home"); page.wait_for_timeout(300)
            notes["playhead_before_play"] = page.locator("[aria-label='Playhead position']").text_content()
            page.wait_for_selector("[data-testid=caption-overlay]", state="attached", timeout=20000)
            play_s = 1.0 + split + GAP_S + (dur - split) / SPEED_B + 1.0
            page.get_by_role("button", name="Play", exact=True).click()
            samples = page.evaluate("""(ms) => new Promise((res) => {
              const out = [], t0 = performance.now()
              const step = () => {
                const p = window.__aikinzAudio?.()
                if (p) {
                  const a = p.clips['c_a'], b = p.clips['c_b']
                  out.push({ clock: p.clock_us, a: a && !a.paused ? a.time : null, b: b && !b.paused ? b.time : null,
                    ov: [...document.querySelectorAll('[data-cue-overlay]')].map((e) => e.dataset.cueOverlay) })
                }
                if (performance.now() - t0 < ms) requestAnimationFrame(step); else res(out)
              }
              requestAnimationFrame(step)
            })""", int(play_s * 1000))
            if page.get_by_role("button", name="Pause", exact=True).count():          # it stops by itself at the end
                page.get_by_role("button", name="Pause", exact=True).click()
            notes["playback_samples"] = len(samples)
            # audio heard → timeline (formula); overlay must show the cue the saved timeline has there
            frame = 1 / 30
            mism, checked, audio_off, outliers, unseeked = 0, 0, [], [], 0
            first_seen = {}
            for smp in samples:
                k = 0 if smp["a"] is not None else 1 if smp["b"] is not None else None
                if k is None:
                    continue
                src = smp["a"] if k == 0 else smp["b"]
                if not clips[k]["in"] - 0.05 <= src <= clips[k]["out"] + 0.05:
                    unseeked += 1                                          # an element not yet at (or past) its clip: one frame
                    continue
                t = clips[k]["start"] + (src - clips[k]["in"]) / clips[k]["speed"]
                if smp["clock"] is None:                                   # stopped (the probe's clock is null when not playing)
                    continue
                audio_off.append(smp["clock"] / S - t)
                if abs(audio_off[-1]) > 0.2:
                    outliers.append({"clock_s": smp["clock"] / S, "heard_s": round(t, 3), "a": smp["a"], "b": smp["b"]})
                want = [c["id"] for c in c2 if c["start_us"] / S <= t < c["end_us"] / S]
                shown = [x for x in smp["ov"] if x in ids2]
                near = any(abs(t - c["start_us"] / S) < 2 * frame + 0.05 or abs(t - c["end_us"] / S) < 2 * frame + 0.05 for c in c2)
                for x in shown:
                    first_seen.setdefault(x, t)
                if not near:
                    checked += 1
                    mism += shown != want
            appear = [first_seen[c["id"]] - c["start_us"] / S for c in c2 if c["id"] in first_seen]
            # speech onset of each FLEURS clip vs the first caption showing its words
            chars = [set(ev.tokens_of(u["raw"], "zh")) for u in m.units]
            spoken, per_unit = [], []
            for k, on in enumerate(onsets):
                on_t = tl_of(on)
                if on_t is None:
                    continue
                mine = [c for c in c2 if len(set(ev.tokens_of(c["text"], "zh")) & chars[k]) >= 2
                        and abs(c["start_us"] / S - on_t) < 6]
                if mine:
                    c = min(mine, key=lambda c: c["start_us"])
                    spoken.append((first_seen.get(c["id"], c["start_us"] / S) - on_t) * (1.0 if k < 3 else SPEED_B))
                    per_unit.append({"unit": k, "onset_timeline_s": round(on_t, 3), "cue_start_s": c["start_us"] / S,
                                     "shown_s": round(first_seen.get(c["id"], -1), 3), "text": c["text"],
                                     "reference": m.units[k]["raw"][:40],
                                     "previous_cue": next(([round(p["start_us"] / S, 2), round(p["end_us"] / S, 2), p["text"]]
                                                           for p in reversed(c2) if p["start_us"] < c["start_us"]), None)})
            notes["timing"] = {"samples_checked": checked, "overlay_mismatches": mism,
                               "audio_clock_minus_heard": stat(audio_off),
                               "overlay_appearance_minus_cue_start": stat(appear),
                               "caption_appearance_minus_speech_onset_source_s": stat(spoken),
                               "cues": len(c2), "cues_seen": len(first_seen),
                               "audio_outliers": outliers[:10], "audio_outliers_n": len(outliers), "samples_outside_clip_range": unseeked, "per_unit_onset": per_unit}
            chk["T_overlay_shows_the_cue_at_the_audio_heard"] = checked > 100 and mism <= max(2, checked // 200)
            chk["T_every_cue_appears_within_two_frames_of_its_start"] = (
                len(first_seen) >= len(c2) - 1 and all(abs(x) <= 2 * frame + 0.02 for x in appear))
            chk["T_audio_clock_matches_heard_audio"] = bool(audio_off) and stat(audio_off)["p95_ms"] <= 80
            # a frame with a caption on screen during playback, for the record
            mid_cue = c2[len(c2) // 2]
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Home"); page.wait_for_timeout(200)
            page.get_by_role("button", name="Play", exact=True).click()
            page.wait_for_function(f"() => !!document.querySelector(\"[data-cue-overlay='{mid_cue['id']}']\")", timeout=120000)
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "84-m6-caption-during-playback.png"))
            if page.get_by_role("button", name="Pause", exact=True).count():
                page.get_by_role("button", name="Pause", exact=True).click()
            ctx.close(); browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except Exception:
            server.kill()
    results["passed"] = sum(1 for v in chk.values() if v)
    results["total"] = len(chk)
    (OUT / "e2e-m6-caption-nav-results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    for k, v in chk.items():
        print("PASS" if v else "FAIL", k)
    print(f"{results['passed']}/{results['total']}  console errors: {len(results['console_errors'])}")
    print(json.dumps(notes.get("timing"), ensure_ascii=False))
    return 0 if results["passed"] == results["total"] and not results["console_errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
