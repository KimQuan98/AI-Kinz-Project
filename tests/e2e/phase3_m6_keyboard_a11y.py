"""
Phase 3 / M6 keyboard and accessibility checks in a real browser (not part of pytest). PHASE3_M6_PLAN §10.5.

Keyboard only: after the set-up (sign-in, file upload and an empty sequence made through the API), the
editing flow uses only key presses, with no mouse calls:
  1. add a file from the media bin at the playhead and another at the end;
  2. the arrows, Shift+arrows, Home/End; J/K/L (K held + L steps one frame forward, K held + J one frame back);
     = and − zoom;
  3. Tab to a clip, Ctrl+arrows between clips and tracks, Enter selects;
  4. nudge with . , > and undo/redo the group in one step (Ctrl+Z / Ctrl+Y);
  5. trim with the Clip inspector time fields (Out, then Start); Ctrl+S while typing in a time field does not save
     and keeps the draft;
  6. add a track, rename it, move it, lock it (moving refused), unlock it; change a track fader;
  7. Ctrl+A; the ? help dialog keeps Tab inside and Escape returns focus; Ctrl+S inside the dialog does not save;
     the visible "Keyboard shortcuts (?)" button opens the same dialog (accessible name, focus trap, focus returns
     to the button after Escape or Close); the guide's groups, rows, conditions and notes equal
     tests/fixtures/e2e/m6_keyboard_help.json, which vitest checks against keymap.ts; Ctrl+S from the
     timeline saves a new revision and announces it.
  The saved document is compared with tests/fixtures/e2e/m6_keyboard_expected.json.
  8. Space on focused controls (S1 follow-up 2; one caption is added through the API after the fixture check):
     Space on a focused clip or caption selects or deselects it and never plays; Enter does the same; Space on the
     page or the ruler plays and pauses; Space still presses a toolbar button, ticks a checkbox and opens the
     upload area's file chooser, without playing.
  9. Captions (S2): Home, "Add caption at playhead", type its text (Ctrl+Enter), End time one frame earlier with
     the down arrow, caption size 60 in the style panel, then Upload… (Enter opens the file chooser) a VTT file:
     the import report dialog keeps focus inside, offset 10 s, "Add captions". The saved cues and size are checked.
Focus: every Tab stop of the page shows a ring (outline or box-shadow) that no scrolling or clipping
ancestor cuts off (inset rings are inside the element).
 10. S2 UX follow-up: Tab from a selected caption reaches its start handle (a named slider with a focus ring);
     the Language menu's "Other…" code field is reached with Tab.
axe-core 4.14.1 on each editor state (S2 adds the caption import dialog and the Captions tab with cues; the S2 UX
follow-up adds the caption resize handles and the Language menu with "Other…" open; S5 adds, in section 11, Caption
position with Default placement not in use and in use, the delete-sequence confirm, the delete-file dialog and the
conflict dialog). Gate: 0 serious and 0 critical; the rest is listed.
Announcements: the live-region text after a nudge, a save and analysis progress.

Writes screenshots 48–52, 56 and 62 + e2e-m6-keyboard-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_keyboard_a11y.py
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
EXPECTED = ROOT / "tests" / "fixtures" / "e2e" / "m6_keyboard_expected.json"
HELP_FIXTURE = ROOT / "tests" / "fixtures" / "e2e" / "m6_keyboard_help.json"   # written by vitest from keymap.ts
AXE = ROOT / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
PORT = 5070
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000

WATCH = """() => {
  window.__ann = []
  for (const sel of ['[data-testid=announce-polite]', '[data-testid=announce-assertive]']) {
    const el = document.querySelector(sel)
    new MutationObserver(() => { if (el.textContent) window.__ann.push([sel.includes('polite') ? 'polite' : 'assertive', el.textContent]) })
      .observe(el, { childList: true, characterData: true, subtree: true })
  }
}"""

# The focused element: does it draw a ring, and does an ancestor that clips cut it off?
RING = """() => {
  const el = document.activeElement
  if (!el || el === document.body) return null
  const cs = getComputedStyle(el)
  const ow = cs.outlineStyle !== 'none' ? parseFloat(cs.outlineWidth) || 0 : 0
  const shadows = cs.boxShadow === 'none' ? [] : cs.boxShadow.split(/,(?![^(]*\\))/)
  let ext = ow > 0 ? ow + Math.max(0, parseFloat(cs.outlineOffset) || 0) : 0
  let inset = false
  for (const s of shadows) {
    const px = (s.match(/-?[\\d.]+px/g) || []).map(parseFloat)
    if (s.includes('inset')) { inset = true; continue }
    const [ox = 0, oy = 0, blur = 0, spread = 0] = px
    ext = Math.max(ext, Math.max(Math.abs(ox), Math.abs(oy)) + spread + blur / 2)
  }
  const ring = ow > 0 || shadows.length > 0
  const r = el.getBoundingClientRect()
  const cut = []
  if (ring && ext > 0) {
    for (let a = el.parentElement; a && a !== document.documentElement; a = a.parentElement) {
      const as = getComputedStyle(a)
      if (as.overflowX === 'visible' && as.overflowY === 'visible') continue
      const ar = a.getBoundingClientRect()
      const L = ar.left + a.clientLeft, T = ar.top + a.clientTop, R = L + a.clientWidth, B = T + a.clientHeight
      if (r.left - ext < L - 0.5 || r.top - ext < T - 0.5 || r.right + ext > R + 0.5 || r.bottom + ext > B + 0.5)
        cut.push((a.className && String(a.className).split(' ')[0]) || a.tagName)
    }
  }
  const name = el.getAttribute('aria-label') || el.textContent.trim().slice(0, 40) || el.tagName
  return { name, tag: el.tagName, ring, inset, ext, cut, visible: r.width > 0 && r.height > 0 }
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
    page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")   # / now forwards to the Studio
    token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
    return {"X-CSRFToken": token, "Origin": BASE}


def tab_to(page, pred, limit=300, back=False):
    """Press Tab (or Shift+Tab) until the focused element matches the JS expression `pred` (on `el`)."""
    seen = []
    for _ in range(limit):
        page.keyboard.press("Shift+Tab" if back else "Tab")
        if page.evaluate(f"() => {{ const el = document.activeElement; return !!el && !!({pred}) }}"):
            return
        seen.append(page.evaluate("() => { const e = document.activeElement; return e ? e.tagName + ':' + (e.getAttribute('aria-label') || e.textContent.trim().slice(0, 25)) : '-' }"))
    raise AssertionError(f"Tab never reached: {pred}\nvisited: {list(dict.fromkeys(seen))}")


def tc(us, fps):
    nominal = max(1, round(fps["num"] / fps["den"]))
    f = (us * fps["num"]) // (fps["den"] * S)
    secs, ff = divmod(f, nominal)
    return f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}:{ff:02d}"


def timecode(page):
    return page.locator(".tl-tools .tl-timecode").text_content()


def clip_label(page, cid):
    return page.locator(f".tl-clip[data-clip={cid}]").get_attribute("aria-label") or ""


def revision(page, sid):
    return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["sequence"]["revision"]


def saved_announcements(page):
    return [t for _, t in announced(page) if t.startswith("Saved, revision")]


# The shortcut guide as the user sees it, in the fixture's shape.
READ_GUIDE = """() => {
  const d = document.querySelector('.kbd-help')
  const items = (id) => [...d.querySelectorAll(`[data-testid=${id}] li`)].map((li) => li.textContent.trim())
  const groups = [...d.querySelectorAll('[data-testid=kbd-table] tbody')].map((tb) => ({
    group: tb.querySelector('th').textContent.trim(),
    rows: [...tb.querySelectorAll('tr')].slice(1).map((tr) => ({
      keys: [...tr.querySelectorAll('kbd')].map((k) => k.textContent),
      help: tr.cells[1].textContent.trim(),
      mouse: tr.dataset.mouse === 'true',
    })),
  }))
  return { conditions: items('kbd-conditions'), notes: items('kbd-notes'), groups }
}"""


def announced(page):
    return [[k, t.strip()] for k, t in page.evaluate("() => window.__ann.slice()")]


def axe(page, state, report):
    if not page.evaluate("() => !!window.axe"):
        page.add_script_tag(path=str(AXE))
    res = page.evaluate("async () => (await axe.run(document, { resultTypes: ['violations'] })).violations"
                        ".map((v) => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length,"
                        " targets: v.nodes.slice(0, 5).map((n) => n.target.join(' ')),"
                        " data: v.nodes.slice(0, 5).map((n) => n.any[0]?.data ?? null) }))")
    report[state] = res
    return [v for v in res if v["impact"] in ("serious", "critical")]


def normalise(tl, names):
    out = []
    for t in tl["tracks"]:
        row = {"kind": t["kind"], "name": t["name"], "locked": t["locked"]}
        if t["kind"] == "audio":
            row["gain_db"] = t["gain_db"]
        if t["kind"] != "caption":
            row["items"] = [{"file": names[i["media_id"]], "start_us": i["start_us"], "in_us": i["in_us"],
                             "out_us": i["out_us"], "linked": bool(i.get("link"))}
                            for i in sorted(t["items"], key=lambda i: i["start_us"])]
        out.append(row)
    return out


def main() -> int:
    import videolib
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m6kb_"))
    clean = videolib.build("clean", tmp)            # 20 s, picture and speech
    tone = videolib.build("tone_wav", tmp)          # 20 s audio file
    long = tmp / "long.mp4"                          # 10 minutes: analysis runs long enough to report progress
    videolib.ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=600", "-f", "lavfi", "-i", "sine=f=300:d=600",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(long))
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}, "axe": {}, "focus": [], "announcements": [], "notes": {}}
    chk = results["checks"]
    blocking = []
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("filechooser", lambda _fc: None)   # keep file-chooser interception on from the start: expect_file_chooser turns it on without waiting, so a key press right after can race it
            conflict = {"on": False}

            def on_console(m):
                if m.type != "error":
                    return
                # Section 11 provokes exactly one 409 on purpose to open the conflict dialog: recorded, not hidden.
                if conflict["on"] and "409" in m.text:
                    results.setdefault("expected_console", []).append(m.text)
                else:
                    results["console_errors"].append(m.text)
            page.on("console", on_console)
            hdr = register(page, "kira")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Keyboard only", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(clean), str(tone), str(long)])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 3", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
            media = page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]
            names = {m["id"]: m["filename"] for m in media}
            seq = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": "Keys"}).json()
            sid = seq["sequence"]["id"]
            fps = seq["timeline"]["settings"]["fps"]
            frame = -(-fps["den"] * S // fps["num"])         # one frame in µs, rounded up like the editor
            page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            page.wait_for_selector(".tl-lane")
            page.evaluate(WATCH)
            blocking += axe(page, "empty sequence", results["axe"])

            # ── 1. Add from the bin, keyboard only: the tone at the end (0 s), End, the video at the playhead (20 s) ──
            tab_to(page, "el.classList.contains('thumb') && el.textContent.startsWith('Select tone_wav.wav')")
            page.keyboard.press("Enter")
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.includes('At the end')")
            page.keyboard.press("Enter")
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 1")
            page.keyboard.press("End")
            tab_to(page, "el.classList.contains('thumb') && el.textContent.startsWith('Select clean.mp4')", back=True)
            page.keyboard.press("Enter")
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.includes('At the playhead')")
            page.keyboard.press("Enter")
            page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 3")
            clips = page.evaluate("() => [...document.querySelectorAll('.tl-clip')].map((c) => [c.dataset.clip, c.closest('.tl-lane').dataset.track, c.getAttribute('aria-label')])")
            vid = next(c for c in clips if c[2].startswith("Clip clean.mp4") and c[1].startswith("t_v"))[0]
            aud = next(c for c in clips if c[2].startswith("Clip clean.mp4") and c[1].startswith("t_a"))[0]
            ton = next(c for c in clips if c[2].startswith("Clip tone_wav.wav"))[0]
            chk["kb_add_from_bin_at_playhead_and_end"] = (f"{tc(20 * S, fps)} to {tc(40 * S, fps)}" in clip_label(page, vid)
                and f"{tc(0, fps)} to {tc(20 * S, fps)}" in clip_label(page, ton) and "linked" in clip_label(page, aud))
            blocking += axe(page, "with clips", results["axe"])

            # ── 2. Playhead keys, J/K/L, zoom ──
            tab_to(page, "el.dataset.clip")                  # the timeline's first tab stop
            page.keyboard.press("End"); e_tc = timecode(page)
            page.keyboard.press("Home"); h_tc = timecode(page)
            for _ in range(3):
                page.keyboard.press("ArrowRight")
            f3 = timecode(page)
            page.keyboard.press("Shift+ArrowRight"); s1 = timecode(page)
            page.keyboard.press("ArrowLeft"); b1 = timecode(page)
            chk["kb_playhead_keys"] = (e_tc == tc(40 * S, fps) and h_tc == tc(0, fps) and f3 == tc(3 * frame, fps)
                                       and s1 == tc(3 * frame + S, fps) and b1 == tc(2 * frame + S, fps))
            results["notes"]["playhead"] = [e_tc, h_tc, f3, s1, b1]
            t0 = timecode(page)
            page.keyboard.press("l"); page.wait_for_timeout(900)
            playing1 = timecode(page) != t0
            page.keyboard.press("l"); page.wait_for_timeout(300)
            badge = page.evaluate("() => document.querySelector('.shuttle-badge')?.textContent || ''")
            page.keyboard.press("k"); page.wait_for_timeout(300)
            p0 = timecode(page); page.wait_for_timeout(400); still = timecode(page) == p0
            page.keyboard.down("k"); page.keyboard.press("l"); page.keyboard.up("k")
            stepped = timecode(page)
            page.keyboard.down("k"); page.keyboard.press("j"); page.keyboard.up("k")
            stepped_back = timecode(page)
            page.keyboard.press("j"); page.wait_for_timeout(700)
            back = timecode(page)
            page.keyboard.press("k"); page.wait_for_timeout(200)

            def us_of(t):
                h, m, s_, f = map(int, t.split(":"))
                return ((h * 3600 + m * 60 + s_) * round(fps["num"] / fps["den"]) + f)
            chk["kb_jkl_shuttle"] = (playing1 and badge.strip().startswith("2") and still
                                     and us_of(stepped) == us_of(p0) + 1 and us_of(back) < us_of(stepped_back))
            chk["kb_k_held_l_and_j_step_exactly_one_frame"] = (us_of(stepped) == us_of(p0) + 1
                                                               and us_of(stepped_back) == us_of(stepped) - 1)
            results["notes"]["jkl"] = {"badge": badge, "paused_at": p0, "k_plus_l": stepped, "k_plus_j": stepped_back,
                                       "after_j": back}
            w0 = page.locator(f".tl-clip[data-clip={vid}]").bounding_box()["width"]
            page.keyboard.press("="); page.wait_for_timeout(200)
            w1 = page.locator(f".tl-clip[data-clip={vid}]").bounding_box()["width"]
            page.keyboard.press("-"); page.keyboard.press("-"); page.wait_for_timeout(200)
            w2 = page.locator(f".tl-clip[data-clip={vid}]").bounding_box()["width"]
            chk["kb_zoom_keys"] = w1 > w0 * 1.3 and w2 < w0 * 0.8
            page.keyboard.press("Home")

            # ── 3. Roving focus between clips and tracks; Enter selects ──
            focus = lambda: page.evaluate("() => document.activeElement?.dataset?.clip || null")
            seen = [focus()]                                # still on the first clip since step 2
            page.keyboard.press("Control+ArrowDown"); seen.append(focus())
            page.keyboard.press("Control+ArrowLeft"); seen.append(focus())
            page.keyboard.press("Control+ArrowRight"); seen.append(focus())
            page.keyboard.press("Control+ArrowUp"); seen.append(focus())
            tabidx = page.evaluate("() => [...document.querySelectorAll('.tl-clip')].filter((c) => c.tabIndex === 0).length")
            results["notes"]["roving"] = {"seen": seen, "tab_stops": tabidx}
            page.keyboard.press("Escape")                   # clear the selection the last add left
            page.keyboard.press("Enter")
            pressed = page.locator(f".tl-clip[data-clip={vid}]").get_attribute("aria-pressed")
            chk["kb_roving_focus_and_enter_selects"] = (seen[0] == vid and seen[1:] == [aud, ton, aud, vid]
                                                        and pressed == "true" and "selected" in clip_label(page, vid))

            # ── 4. Nudge (two frames and one second later), one undo step for the group ──
            page.keyboard.press("."); page.keyboard.press("."); page.keyboard.press(">")
            page.wait_for_timeout(200)
            moved = clip_label(page, vid); moved_a = clip_label(page, aud)
            page.wait_for_timeout(300)
            ann_nudge = [t for _, t in announced(page) if "later" in t]
            page.keyboard.press("Control+z"); page.wait_for_timeout(200)
            undone = clip_label(page, vid)
            page.keyboard.press("Control+y"); page.wait_for_timeout(200)
            redone = clip_label(page, vid)
            want = f"{tc(21 * S + 2 * frame, fps)} to "
            chk["kb_nudge_frames_and_second_one_undo_step"] = (want in moved and want in moved_a
                and f"{tc(20 * S, fps)} to " in undone and want in redone)
            chk["announce_after_nudge"] = any("moved" in t for t in ann_nudge)
            results["notes"]["nudge"] = {"moved": moved, "undone": undone, "redone": redone, "said": ann_nudge}
            page.keyboard.press("Control+z"); page.wait_for_timeout(200)   # back to 20 s for the time fields
            results["notes"]["after_second_undo"] = clip_label(page, vid)

            # ── 5. Trim with the time fields ──
            tab_to(page, "el.tagName === 'INPUT' && el.closest('label')?.textContent.startsWith('Out (time in the file)')")
            page.keyboard.press("Control+a"); page.keyboard.type("5"); page.keyboard.press("Enter")
            page.wait_for_timeout(200)
            after_out = clip_label(page, vid)
            tab_to(page, "el.tagName === 'INPUT' && el.closest('label')?.textContent.startsWith('Start on the timeline')", back=True)
            page.keyboard.press("Control+a"); page.keyboard.type("0:00:30:00"); page.keyboard.press("Enter")
            page.wait_for_timeout(200)
            after_start = clip_label(page, vid)
            still_in = page.evaluate("() => document.activeElement.closest('label')?.textContent.startsWith('Start on the timeline') ?? false")
            results["notes"]["focus_after_start_enter"] = page.evaluate("() => document.activeElement.outerHTML.slice(0, 120)")
            invalid = None
            typing_save = {}
            if still_in:
                # Ctrl+S while typing in a time field: no save, the draft and the focus stay.
                page.wait_for_timeout(2500)                 # let the autosave of the trims finish
                r0, n0 = revision(page, sid), len(saved_announcements(page))
                page.keyboard.press("Control+a"); page.keyboard.type("0:00:3")
                page.keyboard.press("Control+s"); page.wait_for_timeout(2500)
                typing_save = {"rev_before": r0, "rev_after": revision(page, sid),
                               "new_saved_announcements": saved_announcements(page)[n0:],
                               "draft": page.evaluate("() => document.activeElement.value"),
                               "still_in_field": page.evaluate("() => document.activeElement.closest('label')?.textContent.startsWith('Start on the timeline') ?? false")}
                page.keyboard.press("Escape")               # drop the draft
            chk["ctrl_s_while_typing_does_not_save_or_touch_draft"] = bool(typing_save) and (
                typing_save["rev_after"] == typing_save["rev_before"] and not typing_save["new_saved_announcements"]
                and typing_save["draft"] == "0:00:3" and typing_save["still_in_field"])
            results["notes"]["ctrl_s_typing"] = typing_save
            if still_in:                                    # never type letters into the page itself (S splits)
                page.keyboard.press("Control+a"); page.keyboard.type("nonsense"); page.keyboard.press("Enter")
                invalid = page.evaluate("() => document.activeElement.getAttribute('aria-invalid')")
                page.keyboard.press("Escape")
            chk["kb_time_fields_trim_and_move"] = (f"{tc(20 * S, fps)} to {tc(25 * S, fps)}" in after_out
                and f"{tc(30 * S, fps)} to {tc(35 * S, fps)}" in after_start
                and f"{tc(30 * S, fps)} to {tc(35 * S, fps)}" in clip_label(page, aud) and invalid == "true")

            # ── 6. Tracks: add, rename, move, locked move refused; fader ──
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.trim() === '+ Video'")
            page.keyboard.press("Enter")
            tab_to(page, "el.getAttribute('aria-label') === 'Track settings: Video 2'", back=True)
            page.keyboard.press("Enter")
            page.wait_for_selector(".track-inspector")
            blocking += axe(page, "track inspector", results["axe"])
            tab_to(page, "el.tagName === 'INPUT' && el.type !== 'checkbox' && el.closest('.track-inspector')")
            page.keyboard.press("Control+a"); page.keyboard.type("B-roll"); page.keyboard.press("Enter")
            page.wait_for_timeout(200)
            heads = lambda: page.evaluate("() => [...document.querySelectorAll('.tl-track-head')].map((h) => h.getAttribute('aria-label'))")
            before = heads()
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.includes('Move down')")
            page.keyboard.press("Enter"); page.wait_for_timeout(200)
            after = heads()
            tab_to(page, "el.type === 'checkbox' && el.closest('label')?.textContent.includes('Lock')", back=True)
            page.keyboard.press("Space"); page.wait_for_timeout(200)
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.includes('Move up')")
            page.keyboard.press("Enter"); page.wait_for_timeout(200)
            refused = page.evaluate("() => document.querySelector('.tl-banner.err')?.textContent || ''")
            locked_heads = heads()
            tab_to(page, "el.type === 'checkbox' && el.closest('label')?.textContent.includes('Lock')", back=True)
            page.keyboard.press("Space"); page.wait_for_timeout(200)
            chk["kb_track_rename_move_locked_refused"] = (before[0].startswith("B-roll, video track")
                and after[1].startswith("B-roll, video track") and after[0].startswith("Video 1")
                and "is locked" in refused and locked_heads[1].startswith("B-roll, video track, locked")
                and not heads()[1].endswith("locked"))
            results["notes"]["tracks"] = {"before": before, "after": after, "refused": refused, "locked": locked_heads,
                                          "final": heads()}
            results["notes"]["time_fields"] = {"after_out": after_out, "after_start": after_start, "invalid": invalid}
            page.screenshot(path=str(OUT / "48-m6-track-inspector-keyboard.png"))
            tab_to(page, "el.getAttribute('aria-label') === 'Track settings: Dialogue'", back=True)
            page.keyboard.press("Enter")
            tab_to(page, "el.type === 'range' && el.closest('.track-inspector')")
            for _ in range(4):
                page.keyboard.press("ArrowLeft")
            page.wait_for_timeout(200)
            fader = page.evaluate("() => document.activeElement.getAttribute('aria-valuetext')")
            chk["kb_track_fader"] = fader == "-2.0 decibels"

            # ── 7. Ctrl+A, help dialog, save ──
            tab_to(page, "el.dataset.clip")
            page.keyboard.press("Control+a"); page.wait_for_timeout(500)
            all_sel = page.evaluate("() => [...document.querySelectorAll('.tl-clip')].every((c) => c.getAttribute('aria-pressed') === 'true')")
            chk["kb_select_all"] = all_sel and any("3 clips selected" in t for _, t in announced(page))
            results["announcements_before_reload"] = announced(page)
            opener = focus()
            page.keyboard.press("?")
            page.wait_for_selector(".kbd-help")
            blocking += axe(page, "help dialog", results["axe"])
            page.screenshot(path=str(OUT / "49-m6-keyboard-help.png"))
            inside = []
            for _ in range(6):
                page.keyboard.press("Tab")
                inside.append(page.evaluate("() => !!document.activeElement.closest('[aria-modal=true]')"))
            # Ctrl+S with the dialog open does nothing.
            page.wait_for_timeout(2000)
            r0, n0 = revision(page, sid), len(saved_announcements(page))
            page.keyboard.press("Control+s"); page.wait_for_timeout(2500)
            dialog_save = {"rev_before": r0, "rev_after": revision(page, sid), "new": saved_announcements(page)[n0:],
                           "dialog_still_open": page.locator(".kbd-help").count() == 1}
            chk["ctrl_s_in_open_dialog_does_not_save"] = (dialog_save["rev_after"] == r0 and not dialog_save["new"]
                                                          and dialog_save["dialog_still_open"])
            results["notes"]["ctrl_s_dialog"] = dialog_save
            page.keyboard.press("Escape"); page.wait_for_timeout(200)
            chk["help_dialog_traps_tab_escape_returns_focus"] = (all(inside) and page.locator(".kbd-help").count() == 0
                                                                and focus() == opener)

            # The visible button opens the same guide; focus returns to it.
            by_name = page.get_by_role("button", name="Keyboard shortcuts (?)", exact=True)
            btn_info = {"count": by_name.count(), "title": by_name.first.get_attribute("title") if by_name.count() else None,
                        "in_toolbar": page.evaluate("() => [...document.querySelectorAll('.tl-tools button')].some((b) => b.textContent.trim() === 'Keyboard shortcuts (?)')")}
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.trim() === 'Keyboard shortcuts (?)'")
            on_btn = lambda: page.evaluate("() => document.activeElement.textContent.trim() === 'Keyboard shortcuts (?)'")
            page.keyboard.press("Enter")
            page.wait_for_selector(".kbd-help")
            same = page.evaluate("() => { const d = document.querySelectorAll('[aria-modal=true]'); return d.length === 1 && d[0].classList.contains('kbd-help') && d[0].getAttribute('aria-label') === 'Keyboard shortcuts' }")
            guide = page.evaluate(READ_GUIDE)
            page.screenshot(path=str(OUT / "56-m6-shortcut-guide.png"))
            inside2 = []
            for _ in range(5):
                page.keyboard.press("Shift+Tab")
                inside2.append(page.evaluate("() => !!document.activeElement.closest('[aria-modal=true]')"))
            page.keyboard.press("Escape"); page.wait_for_timeout(200)
            esc_back = page.locator(".kbd-help").count() == 0 and on_btn()
            page.keyboard.press("Enter"); page.wait_for_selector(".kbd-help")   # again, closed with its Close button
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.trim() === 'Close' && el.closest('.kbd-help')")
            page.keyboard.press("Enter"); page.wait_for_timeout(200)
            close_back = page.locator(".kbd-help").count() == 0 and on_btn()
            by_name.click(); page.wait_for_selector(".kbd-help")                 # and with the mouse
            clicked = page.locator(".kbd-help").count() == 1
            page.keyboard.press("Escape"); page.wait_for_timeout(200)
            chk["help_button_named_opens_same_dialog_focus_returns"] = (btn_info["count"] == 1 and btn_info["in_toolbar"]
                and bool(btn_info["title"]) and same and all(inside2) and esc_back and close_back and clicked)
            results["notes"]["help_button"] = {**btn_info, "same_dialog": same, "esc_back": esc_back,
                                               "close_back": close_back, "clicked": clicked}
            want_guide = json.loads(HELP_FIXTURE.read_text(encoding="utf-8"))
            chk["help_guide_matches_keymap_fixture"] = guide == want_guide
            if guide != want_guide:
                results["notes"]["guide_shown"] = guide

            # Ctrl+S from the timeline saves a new revision and announces it.
            tab_to(page, "el.dataset.clip")
            page.wait_for_timeout(2000)
            r0 = revision(page, sid)
            page.keyboard.press("Control+s")
            page.wait_for_function(f"() => window.__ann.some(([, t]) => t.trim() === 'Saved, revision {r0 + 1}')", timeout=15000)
            chk["announce_after_save"] = revision(page, sid) == r0 + 1
            saved = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]
            got = normalise(saved, names)
            results["notes"]["saved_document"] = got
            if os.environ.get("UPDATE_FIXTURES") == "1":
                EXPECTED.parent.mkdir(parents=True, exist_ok=True)
                EXPECTED.write_text(json.dumps(got, indent=2) + "\n", encoding="utf-8")
            chk["kb_saved_document_matches_fixture"] = got == json.loads(EXPECTED.read_text(encoding="utf-8"))
            page.reload(); page.wait_for_selector(".tl-clip")
            page.evaluate(WATCH)
            chk["kb_reload_restores"] = normalise(page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"], names) == got \
                and heads()[1].startswith("B-roll")

            # ── 8. Space on focused controls ──
            cur = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()
            tl = cur["timeline"]
            next(t for t in tl["tracks"] if t["kind"] == "caption")["cues"].append(
                {"id": "q_space1", "start_us": 2 * S, "end_us": 4 * S, "text": "Space test"})
            put = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                   data={"base_revision": cur["sequence"]["revision"], "timeline": tl, "reason": "manual"})
            results["notes"]["space_caption_put"] = put.status
            page.reload(); page.wait_for_selector(".tl-cue")
            page.evaluate(WATCH)
            playing = lambda: page.locator(".qp-bar button[aria-label=Pause]").count() > 0
            pressed = lambda: page.evaluate("() => document.activeElement.getAttribute('aria-pressed')")
            sp = {}
            tab_to(page, "el.dataset.clip")
            t0, p0 = timecode(page), pressed()
            page.keyboard.press("Space"); page.wait_for_timeout(600)
            sp["clip_space"] = [p0, pressed(), playing(), timecode(page) == t0]
            page.keyboard.press("Space"); page.wait_for_timeout(300)
            sp["clip_space_again"] = [pressed(), playing()]
            page.keyboard.press("Enter"); page.wait_for_timeout(300)
            sp["clip_enter"] = [pressed(), playing()]
            page.keyboard.press("Enter"); page.wait_for_timeout(200)
            chk["space_on_focused_clip_toggles_selection_not_playback"] = (
                sp["clip_space"] == ["false", "true", False, True] and sp["clip_space_again"] == ["false", False]
                and sp["clip_enter"] == ["true", False] and pressed() == "false")
            tab_to(page, "el.dataset.cue")
            t0 = timecode(page)
            page.keyboard.press("Space"); page.wait_for_timeout(600)
            sp["cue_space"] = [pressed(), playing(), timecode(page) == t0,
                               "selected" in (page.evaluate("() => document.activeElement.getAttribute('aria-label')") or "")]
            page.keyboard.press("Space"); page.wait_for_timeout(300)
            sp["cue_space_again"] = [pressed(), playing()]
            page.keyboard.press("Enter"); page.wait_for_timeout(300)
            sp["cue_enter"] = [pressed(), playing()]
            page.keyboard.press("Enter"); page.wait_for_timeout(200)
            chk["space_on_focused_caption_toggles_selection_not_playback"] = (
                sp["cue_space"] == ["true", False, True, True] and sp["cue_space_again"] == ["false", False]
                and sp["cue_enter"] == ["true", False] and pressed() == "false")
            page.evaluate("() => document.activeElement?.blur()")
            t0 = timecode(page)
            page.keyboard.press("Space"); page.wait_for_timeout(900)
            sp["page_space"] = [playing(), timecode(page) != t0]
            page.keyboard.press("Space"); page.wait_for_timeout(300)
            sp["page_space_again"] = playing()
            tab_to(page, "el.getAttribute('role') === 'slider' && el.getAttribute('aria-label') === 'Playhead'")
            page.keyboard.press("Space"); page.wait_for_timeout(500)
            sp["ruler_space"] = playing()
            page.keyboard.press("Space"); page.wait_for_timeout(300)
            sp["ruler_space_again"] = playing()
            chk["space_on_page_or_ruler_still_plays_and_pauses"] = (sp["page_space"] == [True, True]
                and sp["page_space_again"] is False and sp["ruler_space"] is True and sp["ruler_space_again"] is False)
            tab_to(page, "el.tagName === 'BUTTON' && el.getAttribute('aria-label') === 'Snapping'")
            s0 = pressed()
            page.keyboard.press("Space"); page.wait_for_timeout(300)
            sp["toolbar_button"] = [s0, pressed(), playing()]
            page.keyboard.press("Space"); page.wait_for_timeout(200)
            sp["toolbar_button_restored"] = pressed() == s0
            tab_to(page, "el.getAttribute('aria-label') === 'Track settings: Dialogue'", back=True)
            page.keyboard.press("Enter"); page.wait_for_selector(".track-inspector")
            tab_to(page, "el.type === 'checkbox' && el.closest('label')?.textContent.includes('Lock')")
            c0 = page.evaluate("() => document.activeElement.checked")
            page.keyboard.press("Space"); page.wait_for_timeout(300)
            sp["checkbox"] = [c0, page.evaluate("() => document.activeElement.checked"), playing()]
            page.keyboard.press("Space"); page.wait_for_timeout(300)
            sp["checkbox_restored"] = page.evaluate("() => document.activeElement.checked") == c0
            tab_to(page, "el.classList.contains('dropzone')", back=True)
            chooser = False
            with page.expect_file_chooser(timeout=5000) as fc:
                page.keyboard.press("Space")
            chooser = fc.value is not None
            page.wait_for_timeout(300)
            sp["dropzone"] = [chooser, playing()]
            chk["space_still_presses_buttons_ticks_boxes_opens_upload"] = (
                sp["toolbar_button"][1] != s0 and sp["toolbar_button"][2] is False and sp["toolbar_button_restored"]
                and sp["checkbox"][1] != c0 and sp["checkbox"][2] is False and sp["checkbox_restored"]
                and sp["dropzone"] == [True, False])
            results["notes"]["space"] = sp
            page.evaluate("() => document.activeElement?.blur()")
            page.keyboard.press("Escape")

            # ── Focus rings on every Tab stop ──
            page.evaluate("() => document.activeElement?.blur()")
            stops, first = [], None
            for _ in range(250):
                page.keyboard.press("Tab")
                info = page.evaluate(RING)
                if not info:
                    continue
                key = page.evaluate("() => { const e = document.activeElement; return e.tagName + '|' + (e.getAttribute('aria-label') || e.textContent.trim().slice(0, 30)) + '|' + Math.round(e.getBoundingClientRect().left) }")
                if key == first:
                    break
                first = first or key
                stops.append(info)
            bad = [s for s in stops if s["visible"] and (not s["ring"] or s["cut"])]
            results["focus"] = {"stops": len(stops), "problems": bad}
            chk["focus_ring_on_every_tab_stop_unclipped"] = len(stops) > 20 and not bad

            # ── Each assistant tab, analysis progress, the confirm dialog ──
            tab_to(page, "el.dataset.clip")
            page.keyboard.press("Enter")                    # select the video clip so Analyze targets it
            for name in ("Inspector", "Analyze", "Auto Edit", "Captions", "Audio"):
                tab_to(page, f"el.getAttribute('role') === 'tab' && el.textContent.trim() === '{name}'")
                page.keyboard.press("Enter"); page.wait_for_timeout(300)
                if name != "Analyze":
                    blocking += axe(page, f"{name} tab", results["axe"])
            page.keyboard.press("Escape")                   # no clip selected: Analyze follows the bin
            tab_to(page, "el.classList.contains('thumb') && el.textContent.startsWith('Select long.mp4')", back=True)
            page.keyboard.press("Enter")
            tab_to(page, "el.getAttribute('role') === 'tab' && el.textContent.trim() === 'Analyze'")
            page.keyboard.press("Enter"); page.wait_for_selector(".analysis-panel")
            blocking += axe(page, "Analyze tab", results["axe"])
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.trim() === 'Analyse'")
            results["notes"]["analyse_button"] = page.evaluate("() => document.activeElement.outerHTML.slice(0, 200)")
            page.keyboard.press("Enter")
            shown, t_start = [], time.time()
            while time.time() - t_start < 240:
                txt = page.evaluate(r"() => document.querySelector('.analysis-panel')?.innerText.match(/\d+%/)?.[0] ?? null")
                if txt and (not shown or shown[-1] != txt):
                    shown.append(txt)
                if page.evaluate("() => window.__ann.some(([, t]) => t.trim().endsWith(': done'))"):
                    break
                page.wait_for_timeout(150)
            results["notes"]["analysis_shown"] = {"percent_seen": shown, "seconds": round(time.time() - t_start, 1)}
            prog = [t for _, t in announced(page) if t.endswith("%") or t.endswith(": done")]
            chk["announce_analysis_progress"] = (any(t.startswith("Analysing long.mp4:") and t.endswith("%") for t in prog)
                                                 and prog[-1] == "Analysing long.mp4: done")
            results["notes"]["progress"] = prog
            page.screenshot(path=str(OUT / "50-m6-analysis-keyboard.png"))
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.trim() === 'Clear analysis'")
            page.keyboard.press("Enter")
            page.wait_for_selector("[role=alertdialog], [aria-modal=true]")
            blocking += axe(page, "clear-analysis confirm", results["axe"])
            page.screenshot(path=str(OUT / "51-m6-confirm-dialog.png"))
            page.keyboard.press("Escape")
            # ── 9. Captions, keyboard only (S2): add, type, nudge, style, import with its report ──
            tab_to(page, "el.getAttribute('role') === 'tab' && el.textContent.trim() === 'Captions'")
            page.keyboard.press("Enter"); page.wait_for_selector("[data-testid=add-caption]")
            page.keyboard.press("Home"); page.wait_for_timeout(200)
            tab_to(page, "el.dataset.testid === 'add-caption'")
            page.keyboard.press("Enter"); page.wait_for_timeout(300)
            tab_to(page, "el.getAttribute('aria-label') === 'Caption 1 text'")
            page.keyboard.press("Control+a"); page.keyboard.type("Typed with keys")
            page.keyboard.press("Control+Enter"); page.wait_for_timeout(200)
            tab_to(page, "el.getAttribute('aria-label') === 'End time'", back=True)
            page.keyboard.press("ArrowDown"); page.wait_for_timeout(200)          # end one frame earlier
            tab_to(page, "el.type === 'number' && el.closest('.cs-field')?.textContent.startsWith('Size')", back=True)
            page.keyboard.press("Control+a"); page.keyboard.type("60"); page.keyboard.press("Enter"); page.wait_for_timeout(200)
            vtt = tmp / "keys.vtt"
            vtt.write_text("WEBVTT\n\n00:00:00.500 --> 00:00:02.000\n<i>One</i>\n\n00:00:03.000 --> 00:00:04.000 line:90%\nTwo\n", encoding="utf-8")
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.trim() === 'Upload…'", back=True)
            with page.expect_file_chooser() as fc:
                page.keyboard.press("Enter")
            fc.value.set_files(str(vtt))
            page.wait_for_selector("[data-testid=import-report]", timeout=20000)
            blocking += axe(page, "caption import dialog", results["axe"])
            page.screenshot(path=str(OUT / "62-m6-caption-import-keyboard.png"))
            in_dialog = page.evaluate("() => { const a = document.activeElement; return !!a.closest('[aria-modal=true]') && a.name === 'cap-mode' && a.checked }")   # focus starts on the chosen option
            tab_to(page, "el.getAttribute('aria-label') === 'Offset'")
            page.keyboard.press("Control+a"); page.keyboard.type("10")
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.trim() === 'Add captions'")
            page.keyboard.press("Enter")
            page.wait_for_function("() => document.querySelectorAll('.tl-cue').length === 4", timeout=10000)
            page.wait_for_timeout(500)
            blocking += axe(page, "Captions tab with cues", results["axe"])
            page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
            page.wait_for_timeout(2500)
            ct = next(t for t in page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]["tracks"] if t["kind"] == "caption")
            cues = [(c["start_us"], c["end_us"], c["text"]) for c in ct["cues"]]
            results["notes"]["keyboard_captions"] = {"cues": cues, "size": ct["style"].get("size"), "focus_in_dialog": in_dialog}
            # end one frame earlier = the time of frame 59 at 30 fps, rounded up to a whole µs (1_966_667)
            chk["kb_captions_add_type_nudge_style_import"] = (
                cues == [(0, -(-(2 * fps["num"] // fps["den"] - 1) * fps["den"] * S // fps["num"]), "Typed with keys"), (2 * S, 4 * S, "Space test"),
                         (10 * S + 500_000, 12 * S, "One"), (13 * S, 14 * S, "Two")]
                and ct["style"].get("size") == 60 and in_dialog)
            results["announcements"] = announced(page)
            # 10. S2 UX follow-up: a selected caption shows its resize handles (named sliders, reached with Tab,
            #     with a visible focus ring); the Language menu with "Other…" open. Both states pass axe.
            page.locator(".tl-cue").first.click(); page.wait_for_timeout(200)
            page.locator(".tl-cue").first.focus(); page.keyboard.press("Tab")
            handle = page.evaluate("""() => { const a = document.activeElement, cs = getComputedStyle(a)
              return { role: a.getAttribute('role'), edge: a.dataset.cueHandle ?? null, label: a.getAttribute('aria-label'),
                       valuetext: a.getAttribute('aria-valuetext'), ring: cs.boxShadow !== 'none' || cs.outlineStyle !== 'none' } }""")
            blocking += axe(page, "caption resize handles", results["axe"])
            page.locator("[data-testid=caption-language]").focus()
            page.locator("[data-testid=caption-language]").select_option("__other__"); page.wait_for_timeout(200)
            tab_to(page, "el.dataset.testid === 'caption-language-code'")
            other_focus = page.evaluate("() => document.activeElement.dataset.testid === 'caption-language-code'")
            blocking += axe(page, "caption language Other", results["axe"])
            page.keyboard.press("Escape")
            page.locator("[data-testid=caption-language]").select_option("en"); page.wait_for_timeout(200)
            results["notes"]["caption_handles_keyboard"] = {"handle": handle, "other_focus": other_focus}
            chk["kb_caption_handles_and_language_other"] = (
                handle["role"] == "slider" and handle["edge"] == "start" and (handle["label"] or "").startswith("Start of caption “")
                and handle["ring"] and other_focus)
            # 11. S5 closeout: axe on the remaining editor states and every confirm dialog of the editor that this
            #     suite can reach (pointer calls are used to open them: these are scans, not the keyboard-only flow).
            #     The transcription dialogs are scanned in phase3_m6_flow step 6, the Auto Edit confirm in phase3_m5_flow.
            s5 = {}
            page.get_by_role("tab", name="Captions").click(); page.wait_for_timeout(300)
            page.locator("[data-testid=caption-preset-3]").click(); page.wait_for_timeout(400)
            s5["default_placement_not_in_use"] = page.locator("[data-testid=caption-default-placement]").get_attribute("data-active") == "false"
            blocking += axe(page, "caption position set (Default placement not in use)", results["axe"])
            page.get_by_role("button", name="Reset position").click(); page.wait_for_timeout(400)
            s5["default_placement_in_use"] = page.locator("[data-testid=caption-default-placement]").get_attribute("data-active") == "true"
            blocking += axe(page, "caption position reset (Default placement in use)", results["axe"])
            page.get_by_role("button", name="Delete Keys").click()
            page.wait_for_selector("[role=alertdialog], [aria-modal=true]")
            blocking += axe(page, "delete-sequence confirm", results["axe"])
            s5["delete_sequence_dialog"] = page.locator("[aria-modal=true]").inner_text()[:120]
            page.get_by_role("button", name="Cancel").click(); page.wait_for_timeout(300)
            page.get_by_role("button", name="Select tone_wav.wav").click()
            page.get_by_role("button", name="Delete selected…").click()
            page.wait_for_selector("[role=alertdialog], [aria-modal=true]")
            blocking += axe(page, "delete-file dialog", results["axe"])
            s5["delete_file_dialog"] = page.locator("[aria-modal=true]").inner_text()[:120]
            page.get_by_role("button", name="Cancel").click(); page.wait_for_timeout(300)
            # the conflict dialog: a new revision saved elsewhere (API), then an edit in this tab is refused (409)
            page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
            cur = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": cur["sequence"]["revision"], "timeline": cur["timeline"], "reason": "manual"})
            s5["saved_elsewhere"] = r.ok
            page.wait_for_selector("text=This sequence was changed in another tab", timeout=10000)
            conflict["on"] = True
            page.locator(".tl-track-head button[aria-label^='Hide ']").first.click()
            page.wait_for_selector("[role=alertdialog]", timeout=15000); page.wait_for_timeout(300)
            blocking += axe(page, "conflict dialog", results["axe"])
            s5["conflict_dialog"] = page.locator("[role=alertdialog]").inner_text()[:120]
            page.get_by_role("button", name="Load the other version").click(); page.wait_for_timeout(800)
            conflict["on"] = False
            results["notes"]["s5_axe_states"] = s5
            chk["axe_s5_states_reached"] = (s5["default_placement_not_in_use"] and s5["default_placement_in_use"] and s5["saved_elsewhere"]
                                            and "Delete sequence?" in s5["delete_sequence_dialog"] and "tone_wav.wav" in s5["delete_file_dialog"]
                                            and "Changed in another tab" in s5["conflict_dialog"]
                                            and len(results.get("expected_console", [])) == 1)
            chk["axe_no_serious_or_critical"] = not blocking
            results["axe_blocking"] = blocking
            page.screenshot(path=str(OUT / "52-m6-keyboard-end.png"))
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except Exception:
            server.kill()
    results["passed"] = sum(1 for v in chk.values() if v)
    results["total"] = len(chk)
    (OUT / "e2e-m6-keyboard-results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    others = sorted({(v["id"], v["impact"]) for vs in results["axe"].values() for v in vs})
    print("axe findings (all states):", others)
    print(f"{results['passed']}/{results['total']}  console errors: {len(results['console_errors'])}")
    return 0 if all(chk.values()) and not results["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
