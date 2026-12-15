"""
M8 S6: keyboard, accessibility and UI in a real browser (PHASE3_M8_PLAN §8, K2–K12; checklist F2–F13 and U8's
browser part). Real Edge, the real server, real jobs, generated fixtures only (Testing123.mp4 is never read).
Not part of pytest. K1 is phase3_m6_keyboard_a11y.py, re-run unchanged; K11 also re-runs phase3_m3_flow.py and
phase3_m6_clip_move.py.

Parts (``--part``; the default runs all of them, each with its own server and data folder):

  pages   Every page: Home, Projects, Image Studio (each AI Assistant tab), Video Studio, Generator, Queue,
          Model Center, Settings, Not Found, and signed out Login, Register, Forgot password; and the dialogs these
          pages open (New project, Rename project, Delete project, the image Export dialog, Delete file, and Login's
          sign-in window, opened with Enter: a modal dialog that takes the focus and gives it back on Escape).
            K4  every Tab stop of each page and dialog shows a focus ring that no clipping ancestor cuts off
                (the M6 check);
            K5  every interactive element (by its computed accessibility role, read from the browser's
                accessibility tree) has a non-empty computed name; every icon-only button has aria-label;
            K7  axe-core 4.14.1 on each page, tab and dialog: 0 serious and 0 critical, the rest listed;
            K9  each page at 1280 × 720, 1400 × 900, 1920 × 1080 and 2200 × 1400: no horizontal page scroll; no
                visible control outside the viewport's width or cut by an ancestor that hides overflow; no two
                visible controls overlapping; the Video Studio stage bar is one row and shows Original and Export
                as icons only exactly when the bar is 680 px or narrower (its container query), names kept.

  editor  The Video Studio editor (a 1600 x 1000 window):
            K2  a meaningful edit by keyboard only: two clips from the media bin, a trim (In 2 s), a split at 5 s, a
                10-frame cross dissolve, scale 80 % and left/right +10 %, a black-and-white look, a caption added and
                edited, the Dialogue track at -3 dB, Ctrl+S. A pointer call from the test raises, and the page counts
                trusted pointer events (none allowed). The saved document equals the hand-written fixture.
            K3  the Export manager by keyboard: Enter on the stage bar's Export, the focus on the format, focus order
                and trap (the M6 ring check inside the dialog), WAV, Render, followed to Done, Space ticks it, Delete
                selected, Cancel, Delete selected, Delete permanently, Escape, the focus back on Export.
            K8  a MutationObserver on every aria-live / status / alert region records the text after: a save, a render
                start and completion (done; failed, with the exports folder made read-only), and the deletion of a
                render, a file and a sequence. Each must name the object. A region inserted with its text is listed
                but not counted. The failed render must be said in a polite region, not an assertive one (K8's
                "polite live region"). Deleting the open sequence must leave no error (K10).
            K6  every key of the guide (tests/fixtures/e2e/m6_keyboard_help.json) works when its condition holds, and
                does nothing while typing in a time field, while a dialog is open, or (except playback, the playhead,
                zoom and the guide) while an Auto Edit result is shown; every gesture of the guide works.
            K12 locked tracks refuse a drag, a trim, a keyboard nudge and an Auto Edit plan, each with a visible
                reason, and nothing changes.
            K11 a marquee (Shift+drag), Ctrl+Shift+drag, Shift+click and Ctrl+click select as described.
            K4, K5, K7 on the M7 controls (Export manager states, transition inspector and picture controls) and the
                editor's dialogs (shortcut guide, New / Rename / Delete sequence, Delete file, Apply Auto Edit).

  errors  K10, each listed error path in the Video Studio (a 1600 x 1000 window): a failed upload (a file that is
          not a media file), a refused save (another tab saved first), a failed render (the exports folder made
          read-only), a refused delete (Delete permanently of a file a sequence uses), network loss (the browser
          offline during an autosave) and a validation error (an Export range that is not a time). For each:
            a visible role=alert, role=status or role=alertdialog region whose text gives the cause and the next
            step (the words each path accepts are fixed below, before any run: CAUSE and NEXT); and no raw text
            (a stack trace, an OS error, a file path, an exception name, a code_prefix:, "Failed to fetch", or a
            bare HTTP status) in those regions or in the dialog or area that shows the error.

Writes docs/screenshots/phase3/e2e-m8-s6-<part>-results.json.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m8_keyboard_a11y.py [--part pages] [--headed]
"""
import argparse
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
AXE = ROOT / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
PORT = 5091
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
SIZES = [(1280, 720), (1400, 900), (1920, 1080), (2200, 1400)]

# The focused element: does it draw a ring, and does an ancestor that clips cut it off? (as phase3_m6_keyboard_a11y)
RING = """() => {
  const focused = document.activeElement
  if (!focused || focused === document.body) return null
  const opac = (n) => { let o = 1; for (let a = n; a; a = a.parentElement) o *= parseFloat(getComputedStyle(a).opacity); return o }
  // A switch or a custom checkbox: the input is transparent and its ring is drawn on the next sibling (the track).
  const el = focused.matches('input[type=checkbox], input[type=radio]') && opac(focused) < 0.1 && focused.nextElementSibling
    ? focused.nextElementSibling : focused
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
    // A fixed-position element (a dialog) is laid out against the viewport: the ancestors above it do not clip it.
    for (let a = el.parentElement, f = cs.position === 'fixed'; a && a !== document.documentElement && !f; f = getComputedStyle(a).position === 'fixed', a = a.parentElement) {
      const as = getComputedStyle(a)
      if (as.overflowX === 'visible' && as.overflowY === 'visible') continue
      const ar = a.getBoundingClientRect()
      const L = ar.left + a.clientLeft, T = ar.top + a.clientTop, R = L + a.clientWidth, B = T + a.clientHeight
      if (r.left - ext < L - 0.5 || r.top - ext < T - 0.5 || r.right + ext > R + 0.5 || r.bottom + ext > B + 0.5)
        cut.push((a.className && String(a.className).split(' ')[0]) || a.tagName)
    }
  }
  const name = focused.getAttribute('aria-label') || focused.textContent.trim().slice(0, 40) || focused.tagName
  // Is the focused element on screen at all? (transparent or hidden ancestors hide it and its ring)
  const opacity = opac(el)
  const shown = r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && opacity >= 0.1
  return { name, tag: focused.tagName, carrier: el === focused ? null : el.tagName, ring, inset, ext, cut,
           visible: r.width > 0 && r.height > 0, shown, opacity }
}"""

# A stable key for the focused element (to see when Tab has gone all the way round).
FOCUS_KEY = """() => {
  const el = document.activeElement
  if (!el || el === document.body) return null
  if (!el.dataset.s6k) el.dataset.s6k = String(++window.__s6k)
  return el.dataset.s6k
}"""

# Icon-only buttons: no text of their own (an icon only), so they need aria-label.
ICON_ONLY = """() => [...document.querySelectorAll('button, a[href], [role=button]')].filter((el) => {
  const r = el.getBoundingClientRect()
  if (!r.width || !r.height || getComputedStyle(el).visibility === 'hidden') return false
  return !el.textContent.trim() && !el.getAttribute('aria-label')
}).map((el) => el.outerHTML.slice(0, 160))"""

# K9: the page's horizontal scroll, and its visible controls: outside the viewport's width, cut by an ancestor that
# hides overflow (overflow: hidden / clip; a scrolling ancestor is not a cut, the user can scroll), or overlapping
# another control (both must be hit at their own centre, so a control under a sticky header or a dialog is not
# counted twice).
LAYOUT = """() => {
  const vw = document.documentElement.clientWidth
  const se = document.scrollingElement
  const sel = 'button, a[href], input:not([type=hidden]), select, textarea, [role=button], [role=tab], [role=slider], ' +
              '[role=checkbox], [role=switch], [role=link], [tabindex]:not([tabindex="-1"])'
  const isShown = (el) => {
    const r = el.getBoundingClientRect()
    if (r.width < 1 || r.height < 1) return false
    const cs = getComputedStyle(el)
    if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) === 0) return false
    if (el.closest('.sr-only, [aria-hidden=true]')) return false
    // visually hidden helpers (1 px clipped) are not controls on screen
    if (r.width <= 1 && r.height <= 1) return false
    return true
  }
  const label = (el) => (el.getAttribute('aria-label') || el.textContent.trim().slice(0, 30) || el.getAttribute('name')
                         || el.getAttribute('placeholder') || el.tagName).replace(/\\s+/g, ' ')
  const all = [...document.querySelectorAll(sel)].filter(isShown)
  const outside = [], clipped = [], hits = []
  for (const el of all) {
    const r = el.getBoundingClientRect()
    // Walk up to the viewport. A scrolling ancestor (overflow auto / scroll) shows part of the element and the user
    // scrolls to the rest: the visible part is what is checked. An ancestor that hides overflow (hidden / clip) and
    // cuts a partly shown element is a clip. A fixed-position element is laid out against the viewport.
    let v = { left: r.left, top: r.top, right: r.right, bottom: r.bottom }
    let fixed = getComputedStyle(el).position === 'fixed'
    for (let a = el.parentElement; a && a !== document.body && a !== document.documentElement && !fixed; a = a.parentElement) {
      const cs = getComputedStyle(a)
      fixed = cs.position === 'fixed'
      if (cs.overflowX === 'visible' && cs.overflowY === 'visible') continue
      const ar = a.getBoundingClientRect()
      const L = ar.left + a.clientLeft, T = ar.top + a.clientTop, R = L + a.clientWidth, B = T + a.clientHeight
      const anyVisible = v.right > L && v.left < R && v.bottom > T && v.top < B
      if (!anyVisible) { v = null; break }            // scrolled or folded out of view: nothing of it is shown
      const hx = cs.overflowX === 'hidden' || cs.overflowX === 'clip', hy = cs.overflowY === 'hidden' || cs.overflowY === 'clip'
      if ((hx && (v.left < L - 1 || v.right > R + 1)) || (hy && (v.top < T - 1 || v.bottom > B + 1))) {
        clipped.push({ name: label(el), by: (a.className && String(a.className).split(' ')[0]) || a.tagName }); break
      }
      v = { left: Math.max(v.left, L), top: Math.max(v.top, T), right: Math.min(v.right, R), bottom: Math.min(v.bottom, B) }
    }
    if (!v) continue
    if (v.left < -0.5 || v.right > vw + 0.5) outside.push({ name: label(el), left: Math.round(v.left), right: Math.round(v.right) })
    const cx = (v.left + v.right) / 2, cy = (v.top + v.bottom) / 2
    if (cx >= 0 && cy >= 0 && cx <= vw && cy <= window.innerHeight) {
      const top = document.elementFromPoint(cx, cy)
      if (top && (top === el || el.contains(top))) hits.push([el, v])
    }
  }
  const overlaps = []
  for (let i = 0; i < hits.length; i++) for (let j = i + 1; j < hits.length; j++) {
    const [a, ra] = hits[i], [b, rb] = hits[j]
    if (a.contains(b) || b.contains(a)) continue
    const w = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left), h = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top)
    if (w > 2 && h > 2) overlaps.push({ a: label(a), b: label(b), w: Math.round(w), h: Math.round(h) })
  }
  return { hscroll: se.scrollWidth - se.clientWidth, controls: all.length, outside, clipped, overlaps }
}"""

STAGE_BAR = """() => {
  const bar = document.querySelector('.video-stage-bar')
  if (!bar) return null
  const acts = bar.querySelector('.stage-actions')
  const labels = [...bar.querySelectorAll('.sa-label')].map((l) => l.getBoundingClientRect().width)
  const ctrls = [...acts.querySelectorAll('a, button')].map((e) => ({ name: e.getAttribute('aria-label') || e.textContent.trim(),
                                                                       top: Math.round(e.getBoundingClientRect().top) }))
  const kids = [...bar.children].map((e) => Math.round(e.getBoundingClientRect().top + e.getBoundingClientRect().height / 2))
  return { width: Math.round(bar.getBoundingClientRect().width), height: Math.round(bar.getBoundingClientRect().height),
           labels, ctrls, one_row: Math.max(...kids) - Math.min(...kids) <= 4 }
}"""

INTERACTIVE_ROLES = {"button", "link", "checkbox", "radio", "textbox", "searchbox", "combobox", "listbox", "option",
                     "slider", "spinbutton", "switch", "tab", "menuitem", "menuitemcheckbox", "menuitemradio",
                     "treeitem", "ListBoxOption", "MenuListOption", "PopUpButton", "TextField"}


def wait_up(url, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url + "/login", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("server did not start")


def start_server(tmp):
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    wait_up(BASE)
    return server


def stop_server(server):
    server.terminate()
    try:
        server.wait(10)
    except Exception:
        server.kill()


def register(page, name):
    page.goto(f"{BASE}/register"); page.wait_for_timeout(1200)
    page.fill("input[name=username]", name); page.fill("input[name=email]", f"{name}@example.test")
    page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
    page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(800)
    page.goto(f"{BASE}/login"); page.wait_for_timeout(1200)
    page.fill("input[name=identifier]", name); page.fill("input[name=password]", "secret123")
    page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")
    token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
    return {"X-CSRFToken": token, "Origin": BASE}


# Wait for the page's finite CSS animations (the sign-in pages fade their text in) to end, so that axe measures the
# colours the reader sees at rest, not a frame of a fade. Endless animations (spinners) are not waited for.
SETTLE = """async () => {
  const finite = document.getAnimations().filter((a) => a.effect && a.effect.getComputedTiming().endTime !== Infinity)
  await Promise.race([Promise.all(finite.map((a) => a.finished.catch(() => null))), new Promise((r) => setTimeout(r, 5000))])
  return finite.length
}"""


def settle(page):
    return page.evaluate(SETTLE)


def axe(page, state, report, scope=None):
    if not page.evaluate("() => !!window.axe"):
        page.add_script_tag(path=str(AXE))
    ctx = json.dumps(scope) if scope else "document"
    res = page.evaluate(f"async () => (await axe.run({ctx}, {{ resultTypes: ['violations'] }})).violations"
                        ".map((v) => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length,"
                        " targets: v.nodes.slice(0, 5).map((n) => n.target.join(' ')),"
                        " data: v.nodes.slice(0, 5).map((n) => n.any[0]?.data ?? null) }))")
    report[state] = res
    return [dict(v, state=state) for v in res if v["impact"] in ("serious", "critical")]


def focus_walk(page, limit=400, within=None):
    """Tab from the current focus until the first stop comes round again (or `limit`), checking the ring at each."""
    page.evaluate("() => { window.__s6k = window.__s6k || 0 }")
    stops, first, keys = [], None, set()
    for _ in range(limit):
        page.keyboard.press("Tab")
        # let the page react to the focus (scrolling it into view can start a reveal transition), then let it end
        page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
        settle(page)
        k = page.evaluate(FOCUS_KEY)
        if k is None:
            continue
        if within and not page.evaluate(f"() => !!document.activeElement.closest({json.dumps(within)})"):
            stops.append({"name": "(left the dialog)", "ring": False, "cut": [], "escaped": True})
            break
        if k == first or k in keys:
            break
        first = first or k
        keys.add(k)
        r = page.evaluate(RING)
        if r:
            stops.append(r)
    # A Tab stop the reader cannot see (no size, hidden, or transparent) has no visible focus: it fails K4 too.
    bad = [s for s in stops if not s.get("shown", True) or not s["ring"] or s["cut"] or s.get("escaped")]
    return {"stops": len(stops), "bad": bad}


def names_check(page, cdp):
    """K5: every node with an interactive role in the browser's accessibility tree has a non-empty name."""
    tree = cdp.send("Accessibility.getFullAXTree")["nodes"]
    missing = []
    count = 0
    for n in tree:
        if n.get("ignored"):
            continue
        role = (n.get("role") or {}).get("value", "")
        if role not in INTERACTIVE_ROLES:
            continue
        count += 1
        name = ((n.get("name") or {}).get("value") or "").strip()
        if name:
            continue
        html = ""
        if n.get("backendDOMNodeId"):
            try:
                obj = cdp.send("DOM.resolveNode", {"backendNodeId": n["backendDOMNodeId"]})["object"]
                html = cdp.send("Runtime.callFunctionOn", {"objectId": obj["objectId"], "returnByValue": True,
                                "functionDeclaration": "function () { return this.outerHTML ? this.outerHTML.slice(0, 160) : String(this) }"}
                                )["result"].get("value", "")
            except Exception as e:                                    # recorded, not hidden
                html = f"(could not resolve: {e})"
        missing.append({"role": role, "html": html})
    icon_only = page.evaluate(ICON_ONLY)
    return {"interactive": count, "missing_name": missing, "icon_only_without_aria_label": icon_only}


def make_fixtures(tmp):
    import videolib
    clean = videolib.build("clean", tmp)            # 20 s, picture and speech
    photo = tmp / "photo.png"
    videolib.ff("-f", "lavfi", "-i", "testsrc2=s=800x600:d=1", "-frames:v", "1", str(photo))
    return {"clean": clean, "photo": photo}


# ════════════════════════════════════════════════ part: pages ════════════════════════════════════════════════

def part_pages(pw, tmp, results, headed):
    fx = make_fixtures(tmp)
    chk = results["checks"]
    blocking = []
    browser = pw.chromium.launch(channel="msedge", headless=not headed)
    results["browser"] = browser.version
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    page = ctx.new_page()
    page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
    page.on("response", lambda r: r.status >= 400 and results.setdefault("http_errors", []).append([r.status, r.url]))
    page.on("filechooser", lambda _fc: None)
    cdp = ctx.new_cdp_session(page)
    cdp.send("Accessibility.enable"); cdp.send("DOM.enable")

    # signed out first: Login, Register, Forgot password
    signed_out = {"Login": "/login", "Register": "/register", "Forgot password": "/forgot-password"}
    hdr = None
    pages = {}
    for name, path in signed_out.items():
        pages[name] = {"path": path, "signed_in": False}
    hdr = register(page, "sasha")
    img = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Photos", "kind": "image"}).json()["project"]
    vid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Clips", "kind": "video"}).json()["project"]
    # an image and a video file, uploaded through each studio's file chooser
    page.goto(f"{BASE}/studio/image?project={img['id']}")
    page.wait_for_selector("input[type=file]", state="attached")
    page.set_input_files("input[type=file]", str(fx["photo"]))
    page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 1", timeout=60000)
    page.goto(f"{BASE}/studio/video?project={vid['id']}")
    page.wait_for_selector("input[type=file]", state="attached")
    page.set_input_files("input[type=file]", str(fx["clean"]))
    page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 1", timeout=60000)
    page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
    seq = page.request.post(f"{BASE}/api/v2/projects/{vid['id']}/sequences", headers=hdr, data={"name": "Cut one"}).json()
    sid = seq["sequence"]["id"]
    mid = page.request.get(f"{BASE}/api/v2/projects/{vid['id']}").json()["media"][0]["id"]
    tl = seq["timeline"]
    tr = {x["id"]: x for x in tl["tracks"]}
    for tid, pre in (("t_v1", "c_v"), ("t_a1", "c_a")):
        tr[tid]["items"] = [{"id": f"{pre}0", "media_id": mid, "link": "l_0", "start_us": 0, "in_us": 0, "out_us": 10 * S}]
    r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                         data={"base_revision": seq["sequence"]["revision"], "timeline": tl, "reason": "manual"})
    results["notes"]["sequence_set_up"] = r.status

    signed_in = {"Home": "/studio", "Projects": "/studio/projects", "Image Studio": f"/studio/image?project={img['id']}",
                 "Video Studio": f"/studio/video?project={vid['id']}&seq={sid}", "Generator": "/studio/generate",
                 "Queue": "/studio/queue", "Model Center": "/studio/models", "Settings": "/studio/settings",
                 "Not Found": "/studio/no-such-page"}
    results["notes"]["home_path"] = "/studio (the app's own Home link)"
    for name, path in signed_in.items():
        pages[name] = {"path": path, "signed_in": True}
    out_ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    out_page = out_ctx.new_page()
    out_page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
    out_cdp = out_ctx.new_cdp_session(out_page)
    out_cdp.send("Accessibility.enable"); out_cdp.send("DOM.enable")

    def open_page(name):
        info = pages[name]
        p, c = (page, cdp) if info["signed_in"] else (out_page, out_cdp)
        p.goto(BASE + info["path"])
        p.wait_for_load_state("networkidle")
        if name == "Image Studio":
            p.locator(".rail-list .thumb").first.click()
            p.wait_for_selector(".assist-head [role=tab]")
        if name == "Video Studio":
            p.wait_for_selector(".tl-clip")
        p.wait_for_timeout(500)
        settle(p)
        return p, c

    focus, names, axe_r, layout = {}, {}, {}, {}
    # ── K4, K5, K7 on each page (1600 × 1000) ──
    for name in pages:
        p, c = open_page(name)
        blocking += axe(p, name, axe_r)
        names[name] = names_check(p, c)
        p.evaluate("() => document.activeElement && document.activeElement.blur()")
        focus[name] = focus_walk(p)
        if name == "Image Studio":
            for tab in ("Analyze", "Auto Edit", "Manual", "Generative"):
                p.get_by_role("tab", name=tab).click(); p.wait_for_timeout(400)
                blocking += axe(p, f"Image Studio: {tab} tab", axe_r)
                names[f"Image Studio: {tab} tab"] = names_check(p, c)
                p.get_by_role("tab", name=tab).focus()
                focus[f"Image Studio: {tab} tab"] = focus_walk(p)

    # ── the dialogs these pages open ──
    def dialog(state, p, c, opener, close="Escape"):
        opener()
        p.wait_for_selector("[role=dialog], [role=alertdialog]", timeout=10000)
        p.wait_for_timeout(300)
        blocking.extend(axe(p, state, axe_r))
        names[state] = names_check(p, c)
        focus[state] = focus_walk(p, within="[role=dialog], [role=alertdialog]")
        if close == "Escape":
            p.keyboard.press("Escape")
        else:
            p.get_by_role("button", name=close).click()
        p.wait_for_timeout(300)
        results["notes"].setdefault("dialogs_closed", {})[state] = p.locator("[role=dialog], [role=alertdialog]").count() == 0

    p, c = open_page("Projects")
    dialog("dialog: New project", p, c, lambda: p.get_by_role("button", name="New project").first.click())
    dialog("dialog: Rename project", p, c, lambda: p.get_by_role("button", name="Rename Photos").click())
    dialog("dialog: Delete project", p, c, lambda: p.get_by_role("button", name="Delete Photos").click())
    p, c = open_page("Image Studio")
    dialog("dialog: image Export", p, c, lambda: p.get_by_role("button", name="Export").first.click())
    dialog("dialog: Delete file (image)", p, c,
           lambda: (p.get_by_role("button", name="Select photo.png").click(), p.get_by_role("button", name="Delete selected…").click()))
    # Login's sign-in window, opened from the keyboard (Enter on the top bar's "Sign in"): a modal dialog that takes
    # the focus, keeps Tab inside, and gives the focus back on Escape.
    st = "dialog: Sign in (Login)"
    p, c = open_page("Login")
    p.locator(".btn-nav-login").focus()
    p.keyboard.press("Enter")
    p.wait_for_selector("#loginModal.open", timeout=5000)
    p.wait_for_timeout(400); settle(p)
    sign_in = p.evaluate("""() => {
      const d = document.querySelector('#loginModal [role=dialog], #loginModal[role=dialog]')
      const a = document.activeElement
      return { role: !!d, modal: d ? d.getAttribute('aria-modal') : null,
               named: !!d && !!(d.getAttribute('aria-label') || d.getAttribute('aria-labelledby')),
               focus_inside: !!a && !!a.closest('#loginModal') }
    }""")
    blocking += axe(p, st, axe_r)
    names[st] = names_check(p, c)
    focus[st] = focus_walk(p, within="#loginModal")
    sign_in_layout = {}
    for w, h in SIZES:
        p.set_viewport_size({"width": w, "height": h}); p.wait_for_timeout(400)
        sign_in_layout[f"{w}x{h}"] = p.evaluate(LAYOUT)
    p.set_viewport_size({"width": 1600, "height": 1000})
    p.keyboard.press("Escape"); p.wait_for_timeout(300)
    sign_in["closed_by_escape"] = p.locator("#loginModal.open").count() == 0
    sign_in["focus_returned"] = p.evaluate("() => document.activeElement?.classList.contains('btn-nav-login') ?? false")
    results["notes"]["sign_in_window"] = sign_in
    results["notes"]["focus"] = focus
    results["notes"]["names"] = names

    # ── K9: every page at the four sizes ──
    for name in pages:
        p, c = open_page(name)
        layout[name] = {}
        for w, h in SIZES:
            p.set_viewport_size({"width": w, "height": h}); p.wait_for_timeout(500)
            lay = p.evaluate(LAYOUT)
            if name == "Video Studio":
                lay["stage_bar"] = p.evaluate(STAGE_BAR)
            layout[name][f"{w}x{h}"] = lay
            if (w, h) == (1280, 720):
                p.screenshot(path=str(tmp / f"k9-{name.replace(' ', '_')}-1280.png"))
        p.set_viewport_size({"width": 1600, "height": 1000})
    layout["Login (sign-in window open)"] = sign_in_layout
    results["layout"] = layout

    # ── verdicts ──
    chk["K4_sign_in_window_is_a_modal_dialog_that_takes_and_returns_focus"] = all(sign_in[k] for k in (
        "role", "named", "focus_inside", "closed_by_escape", "focus_returned")) and sign_in["modal"] == "true"
    chk["K4_focus_ring_at_every_tab_stop_of_every_page_and_dialog"] = all(v["stops"] > 0 and not v["bad"] for v in focus.values())
    chk["K5_every_interactive_element_has_a_name"] = all(not v["missing_name"] for v in names.values())
    chk["K5_icon_only_buttons_have_aria_label"] = all(not v["icon_only_without_aria_label"] for v in names.values())
    chk["K7_axe_no_serious_or_critical_on_pages_tabs_and_dialogs"] = not blocking
    chk["K7_every_page_scanned"] = all(n in axe_r for n in pages) and all(f"Image Studio: {t} tab" in axe_r for t in ("Analyze", "Auto Edit", "Manual", "Generative"))
    chk["K9_no_horizontal_page_scroll"] = all(l["hscroll"] <= 0 for v in layout.values() for l in v.values())
    chk["K9_no_control_outside_the_viewport_or_clipped"] = all(not l["outside"] and not l["clipped"] for v in layout.values() for l in v.values())
    chk["K9_no_overlapping_controls"] = all(not l["overlaps"] for v in layout.values() for l in v.values())

    def bar_ok(sb):
        icon_only = all(wd <= 1 for wd in sb["labels"])
        named = all(x["name"] for x in sb["ctrls"])
        return sb["one_row"] and named and (icon_only == (sb["width"] <= 680))
    chk["K9_stage_bar_icon_only_where_designed"] = all(bar_ok(l["stage_bar"]) for l in layout["Video Studio"].values())
    results["axe"] = axe_r
    results["axe_blocking"] = blocking
    browser.close()


# ════════════════════════════════════════════════ part: editor ═══════════════════════════════════════════════

# K8: every live region (aria-live, role=status, role=alert). Text is recorded when a region that was already in
# the page changes: a region inserted together with its text is not reliably read by screen readers, so such
# insertions are listed apart and do not count as an announcement.
LIVE = """() => {
  const SEL = '[aria-live]:not([aria-live=off]), [role=status], [role=alert]'
  window.__live = []; window.__inserted = []
  const known = new WeakSet()
  const learn = () => document.querySelectorAll(SEL).forEach((r) => known.add(r))
  learn()
  const t0 = performance.now()
  new MutationObserver((muts) => {
    const seen = new Set()
    for (const m of muts) {
      const node = m.target.nodeType === 1 ? m.target : m.target.parentElement
      const region = node && node.closest(SEL)
      if (region && known.has(region)) seen.add(region)
      for (const n of m.addedNodes) {
        if (n.nodeType !== 1) continue
        const r = n.matches(SEL) ? n : null
        if (r && !known.has(r) && r.textContent.trim()) window.__inserted.push([Math.round(performance.now() - t0), r.textContent.trim().slice(0, 200)])
      }
    }
    for (const r of seen) {
      const t = r.textContent.replace(/\\u00a0/g, ' ').trim()
      if (t) window.__live.push([Math.round(performance.now() - t0), r.getAttribute('aria-live') || r.getAttribute('role'), t.slice(0, 200)])
    }
    learn()
  }).observe(document.body, { subtree: true, childList: true, characterData: true })
}"""

# The pointer guard of the keyboard-only steps: trusted pointer, mouse and wheel events are counted in the page.
POINTER_COUNT = """() => {
  window.__ptr = []
  for (const t of ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'wheel', 'dblclick', 'contextmenu'])
    window.addEventListener(t, (e) => { if (e.isTrusted) window.__ptr.push(t) }, true)
}"""

SNAP = """() => {
  const tc = document.querySelector('.tl-tools .tl-timecode')?.textContent ?? ''
  const items = [...document.querySelectorAll('.tl-clip, .tl-cue')].map((c) => (c.getAttribute('aria-label') || '').replace(/, selected/g, ''))
  const sel = [...document.querySelectorAll('.tl-clip[aria-pressed=true], .tl-cue[aria-pressed=true]')].map((c) => c.dataset.clip || c.dataset.cue).sort()
  const w = document.querySelector('.tl-clip')?.getBoundingClientRect().width ?? 0
  return { tc, items, sel, width: Math.round(w * 10) / 10,
           playing: !!document.querySelector('button[aria-label=Pause]'),
           help: !!document.querySelector('.kbd-help'), save: document.querySelector('.save-state')?.textContent ?? '' }
}"""


class MouseUsed(AssertionError):
    pass


def guard_mouse(page, on):
    """Refuse every pointer call from the test (Python side) while `on`; the page side counts trusted events."""
    from playwright.sync_api import Locator
    names = ("click", "dblclick", "hover", "tap", "drag_to", "check", "uncheck", "set_checked", "select_option", "fill")
    if on:
        def refuse(*_a, **_k):
            raise MouseUsed("a pointer or form call was made in the keyboard-only steps")
        page.__saved = {n: getattr(page.mouse, n) for n in ("click", "dblclick", "down", "up", "move", "wheel")}
        for n in page.__saved:
            setattr(page.mouse, n, refuse)
        Locator.__saved = {n: getattr(Locator, n) for n in names}
        for n in names:
            setattr(Locator, n, refuse)
    else:
        for n, f in page.__saved.items():
            setattr(page.mouse, n, f)
        for n, f in Locator.__saved.items():
            setattr(Locator, n, f)


def tab_to(page, pred, limit=300, back=False):
    """Press Tab (or Shift+Tab) until the focused element matches the JS expression `pred` (on `el`)."""
    seen = []
    for _ in range(limit):
        page.keyboard.press("Shift+Tab" if back else "Tab")
        if page.evaluate(f"() => {{ const el = document.activeElement; return !!el && !!({pred}) }}"):
            return
        seen.append(page.evaluate("() => { const e = document.activeElement; return e ? e.tagName + ':' + (e.getAttribute('aria-label') || e.textContent.trim().slice(0, 25)) : '-' }"))
    raise AssertionError(f"Tab never reached: {pred}\nvisited: {list(dict.fromkeys(seen))[:60]}")


def kb_select(page, value, limit=40):
    """The focused <select>: arrow keys until it shows `value` (each step is a change, as a keyboard user makes it)."""
    for key in ("ArrowDown", "ArrowUp"):
        for _ in range(limit):
            if page.evaluate("() => document.activeElement.value") == value:
                return
            page.keyboard.press(key); page.wait_for_timeout(120)
    raise AssertionError(f"the select never showed {value}")


def tc(us, fps):
    nominal = max(1, round(fps["num"] / fps["den"]))
    f = (us * fps["num"]) // (fps["den"] * S)
    secs, ff = divmod(f, nominal)
    return f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}:{ff:02d}"


def goto_clip(page, cid, limit=20):
    """Keyboard focus to clip `cid`: Tab into the timeline, then Ctrl+arrows (roving focus)."""
    if not page.evaluate("() => !!document.activeElement?.dataset?.clip"):
        tab_to(page, "el.dataset.clip")
    for _ in range(limit):
        where = page.evaluate(f"""() => {{
          const a = document.activeElement, t = document.querySelector('.tl-clip[data-clip="{cid}"]')
          if (!a?.dataset?.clip || !t) return null
          if (a === t) return 'here'
          const la = [...document.querySelectorAll('.tl-lane')].indexOf(a.closest('.tl-lane'))
          const lt = [...document.querySelectorAll('.tl-lane')].indexOf(t.closest('.tl-lane'))
          if (la !== lt) return la < lt ? 'down' : 'up'
          return a.getBoundingClientRect().left < t.getBoundingClientRect().left ? 'right' : 'left'
        }}""")
        if where == "here":
            return
        page.keyboard.press({"down": "Control+ArrowDown", "up": "Control+ArrowUp", "right": "Control+ArrowRight",
                             "left": "Control+ArrowLeft"}[where])
        page.wait_for_timeout(80)
    raise AssertionError(f"keyboard focus never reached clip {cid}")


def live(page):
    return page.evaluate("() => window.__live.slice()")


def said_since(page, n):
    return [t for _, _, t in live(page)[n:]]


def said_since_by_region(page, n):
    """[region, text] since n: region is the region's aria-live value, or its role when it has none."""
    return [[k, t] for _, k, t in live(page)[n:]]


def part_editor(pw, tmp, results, headed):
    import videolib
    chk = results["checks"]
    notes = results["notes"]
    blocking = []
    clean = videolib.build("clean", tmp)
    tone = videolib.build("tone_wav", tmp)
    quiet = videolib.build("long_silence", tmp)
    browser = pw.chromium.launch(channel="msedge", headless=not headed)
    results["browser"] = browser.version
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    page = ctx.new_page()
    expected_console = {"on": False}

    def on_console(m):
        if m.type != "error":
            return
        (results.setdefault("expected_console", []) if expected_console["on"] else results["console_errors"]).append(m.text)
    page.on("console", on_console)
    page.on("response", lambda r: r.status >= 400 and results.setdefault("http_errors", []).append([r.status, r.request.method, r.url]))
    page.on("filechooser", lambda _fc: None)
    cdp = ctx.new_cdp_session(page)
    cdp.send("Accessibility.enable"); cdp.send("DOM.enable")
    axe_r, focus, names = {}, {}, {}
    results["axe"], notes["focus"], notes["names"] = axe_r, focus, names   # kept as they fill, also if a step fails
    hdr = register(page, "kai")
    uid = page.request.get(f"{BASE}/api/v2/me").json()["id"]
    pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Keys", "kind": "video"}).json()["project"]["id"]
    page.goto(f"{BASE}/studio/video?project={pid}")
    page.wait_for_selector(".dropzone")
    page.set_input_files("input[type=file]", [str(clean), str(tone), str(quiet)])
    page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 3", timeout=60000)
    page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
    media = page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]
    mid = {m["filename"]: m["id"] for m in media}
    names_by_id = {v: k for k, v in mid.items()}

    def new_seq(name, items=(), caption=None, locked=()):
        s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": name}).json()
        sid, t = s["sequence"]["id"], s["timeline"]
        if items or caption or locked:
            tr = {x["id"]: x for x in t["tracks"]}
            start = 0
            for k, (fn, secs) in enumerate(items):
                for tid, pre in (("t_v1", "c_v"), ("t_a1", "c_a")):
                    tr[tid]["items"].append({"id": f"{pre}{k}", "media_id": mid[fn], "link": f"l_{k}", "start_us": start,
                                             "in_us": 0, "out_us": secs * S})
                start += secs * S
            if caption:
                ct = next(x for x in t["tracks"] if x["kind"] == "caption")
                ct["cues"] = [{"id": f"q_{i}", "start_us": a, "end_us": b, "text": txt} for i, (a, b, txt) in enumerate(caption)]
            for tid in locked:
                tr[tid]["locked"] = True
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": t, "reason": "manual"})
            assert r.ok, r.text()
        return sid, s["timeline"]["settings"]["fps"]

    def doc(sid):
        return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()

    def open_seq(sid):
        page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
        page.wait_for_selector(".tl-lane")
        page.wait_for_timeout(600)
        page.evaluate(LIVE)

    def wait_saved(timeout=20000):
        page.wait_for_function("() => /Saved/.test(document.querySelector('.save-state')?.textContent ?? '')", timeout=timeout)

    def snap():
        return page.evaluate(SNAP)

    # ═══ K2: a meaningful edit, keyboard only ═══
    sid, fps = new_seq("Keys only")
    frame = -(-fps["den"] * S // fps["num"])
    open_seq(sid)
    page.evaluate(POINTER_COUNT)
    k2 = {}
    guard_mouse(page, True)
    try:
        # 1. add clean.mp4 at the end, twice (A at 0 s, B at 20 s), from the media bin
        for n in (1, 2):
            tab_to(page, "el.classList.contains('thumb') && el.textContent.startsWith('Select clean.mp4')")
            page.keyboard.press("Enter")
            tab_to(page, "el.tagName === 'BUTTON' && el.textContent.includes('At the end')")
            page.keyboard.press("Enter")
            page.wait_for_function(f"() => document.querySelectorAll('.tl-clip').length === {2 * n}", timeout=10000)
        ids = page.evaluate("() => [...document.querySelectorAll('.tl-clip')].map((c) => [c.dataset.clip, c.closest('.tl-lane').dataset.track, c.getBoundingClientRect().left])")
        vids = sorted([c for c in ids if c[1] == "t_v1"], key=lambda c: c[2])
        a_v, b_v = vids[0][0], vids[1][0]
        # 2. trim: B's In to 2 s (the clip's time field)
        goto_clip(page, b_v); page.keyboard.press("Enter")
        tab_to(page, "el.tagName === 'INPUT' && el.closest('label')?.textContent.startsWith('In (time in the file)')")
        page.keyboard.press("Control+a"); page.keyboard.type("2"); page.keyboard.press("Enter"); page.wait_for_timeout(300)
        # 3. split at 5 s: nothing selected, the playhead by keys, S
        goto_clip(page, a_v); page.keyboard.press("Escape"); page.keyboard.press("Home")
        for _ in range(5):
            page.keyboard.press("Shift+ArrowRight")
        page.keyboard.press("s")
        page.wait_for_function("() => document.querySelectorAll('.tl-clip').length === 6", timeout=10000)
        ids = page.evaluate("() => [...document.querySelectorAll('.tl-clip')].map((c) => [c.dataset.clip, c.closest('.tl-lane').dataset.track, c.getBoundingClientRect().left])")
        vids = sorted([c for c in ids if c[1] == "t_v1"], key=lambda c: c[2])
        a1_v = vids[0][0]
        # 4. a 10-frame cross dissolve into B (the transition inspector)
        goto_clip(page, b_v); page.keyboard.press("Escape"); page.keyboard.press("Enter")
        tab_to(page, "el.tagName === 'SELECT' && !!el.closest('.tr-inspector')")
        kb_select(page, "fade"); page.wait_for_timeout(300)
        tab_to(page, "el.tagName === 'INPUT' && !!el.closest('.tr-inspector')")
        page.keyboard.press("Control+a"); page.keyboard.type("10"); page.keyboard.press("Enter"); page.wait_for_timeout(300)
        # 5. position and size of B: scale 80 %, left / right +10 % (one key-up per slider: one command each)
        for label, key, n in (("Scale", "ArrowLeft", 4), ("Left / right", "ArrowRight", 10)):
            tab_to(page, f"el.type === 'range' && el.closest('fieldset')?.getAttribute('aria-label') === 'Position and size' && [...(el.labels || [])].some((l) => l.textContent.trim().startsWith({json.dumps(label)}))")
            for _ in range(n):
                page.keyboard.down(key)
            page.keyboard.up(key); page.wait_for_timeout(250)
        # 6. a look on A's first part: black and white
        goto_clip(page, a1_v); page.keyboard.press("Escape"); page.keyboard.press("Enter")
        tab_to(page, "el.tagName === 'SELECT' && el.closest('fieldset')?.getAttribute('aria-label') === 'Look and colour'")
        kb_select(page, "bw"); page.wait_for_timeout(300)
        # 7. a caption at 0 s: add, type, then edit its text
        tab_to(page, "el.getAttribute('role') === 'tab' && el.textContent.trim() === 'Captions'")
        page.keyboard.press("Enter"); page.wait_for_selector("[data-testid=add-caption]")
        page.keyboard.press("Home"); page.wait_for_timeout(200)
        tab_to(page, "el.dataset.testid === 'add-caption'")
        page.keyboard.press("Enter"); page.wait_for_timeout(300)
        tab_to(page, "el.getAttribute('aria-label') === 'Caption 1 text'")
        page.keyboard.press("Control+a"); page.keyboard.type("Typed with keys"); page.keyboard.press("Control+Enter")
        page.wait_for_timeout(300)
        tab_to(page, "el.getAttribute('aria-label') === 'Caption 1 text'", back=True)
        page.keyboard.press("Control+a"); page.keyboard.type("Edited with keys"); page.keyboard.press("Control+Enter")
        page.wait_for_timeout(300)
        # 8. the Dialogue track's gain: −3 dB (six 0.5 dB steps)
        tab_to(page, "el.getAttribute('aria-label') === 'Track settings: Dialogue'", back=True)
        page.keyboard.press("Enter"); page.wait_for_selector(".track-inspector")
        tab_to(page, "el.type === 'range' && !!el.closest('.track-inspector')")
        for _ in range(6):
            page.keyboard.press("ArrowLeft")
        page.wait_for_timeout(300)
        k2["gain_text"] = page.evaluate("() => document.activeElement.getAttribute('aria-valuetext')")
        # 9. save from the timeline (Ctrl+S)
        goto_clip(page, a1_v)
        n_live = len(live(page))
        rev_before = doc(sid)["sequence"]["revision"]
        page.keyboard.press("Control+s")
        wait_saved()
        page.wait_for_timeout(1500)
        k2["revision"] = [rev_before, doc(sid)["sequence"]["revision"]]
        k2["save_said"] = said_since(page, n_live)
        notes["k2"] = k2

        # ═══ K3: the Export manager, keyboard only ═══
        k3 = {}
        tab_to(page, "!!el.closest('.stage-actions') && (el.getAttribute('aria-label') === 'Export' || el.textContent.trim() === 'Export')")
        page.keyboard.press("Enter")
        page.wait_for_selector("[role=dialog][aria-label=Export]")
        page.wait_for_timeout(500)
        k3["initial_focus"] = page.evaluate("() => { const a = document.activeElement; return a.tagName + ':' + (a.closest('label')?.textContent.trim().slice(0, 20) ?? '') }")
        blocking += axe(page, "Export manager (form, empty history)", axe_r)
        names["Export manager (form)"] = names_check(page, cdp)
        k3["order"] = []
        page.evaluate("() => { window.__s6k = window.__s6k || 0 }")
        focus["Export manager"] = focus_walk(page, within="[role=dialog][aria-label=Export]")
        tab_to(page, "el.tagName === 'SELECT' && el.closest('label')?.textContent.trim().startsWith('Format')")
        kb_select(page, "wav"); page.wait_for_timeout(200)
        n_live = len(live(page))
        tab_to(page, "el.tagName === 'BUTTON' && el.textContent.trim() === 'Render'")
        page.keyboard.press("Enter")
        page.wait_for_selector(".render-row", timeout=20000)
        blocking += axe(page, "Export manager (render running)", axe_r)
        page.wait_for_selector(".render-row[data-status='completed']", timeout=300000)
        page.wait_for_timeout(1500)
        k3["render_said"] = said_since(page, n_live)
        blocking += axe(page, "Export manager (render done)", axe_r)
        names["Export manager (render done)"] = names_check(page, cdp)
        focus["Export manager (render listed)"] = focus_walk(page, within="[role=dialog][aria-label=Export]")
        tab_to(page, "el.classList.contains('rr-check')")
        page.keyboard.press("Space"); page.wait_for_timeout(200)
        k3["ticked"] = page.evaluate("() => document.activeElement.checked")
        tab_to(page, "el.tagName === 'BUTTON' && el.textContent.trim().startsWith('Delete selected')")
        page.keyboard.press("Enter"); page.wait_for_timeout(300)
        k3["confirm_focus"] = page.evaluate("() => document.activeElement.textContent.trim()")
        blocking += axe(page, "Export manager (delete confirmation)", axe_r)
        names["Export manager (delete confirmation)"] = names_check(page, cdp)
        tab_to(page, "el.tagName === 'BUTTON' && el.textContent.trim() === 'Cancel'", back=True)
        page.keyboard.press("Enter"); page.wait_for_timeout(300)
        k3["cancelled"] = page.locator(".rh-confirm").count() == 0 and page.locator(".render-row").count() == 1
        tab_to(page, "el.tagName === 'BUTTON' && el.textContent.trim().startsWith('Delete selected')")
        page.keyboard.press("Enter"); page.wait_for_timeout(300)
        n_live = len(live(page))
        k3["confirm_focus_2"] = page.evaluate("() => document.activeElement.textContent.trim()")
        page.keyboard.press("Enter")
        page.wait_for_function("() => !document.querySelector('.render-row')", timeout=20000)
        page.wait_for_timeout(1500)
        k3["delete_said"] = said_since(page, n_live)
        page.keyboard.press("Escape"); page.wait_for_timeout(400)
        k3["closed"] = page.locator("[role=dialog][aria-label=Export]").count() == 0
        k3["focus_returned"] = page.evaluate("() => { const a = document.activeElement; return !!a.closest('.stage-actions') && (a.getAttribute('aria-label') === 'Export' || a.textContent.trim() === 'Export') }")
        notes["k3"] = k3
    finally:
        guard_mouse(page, False)
        notes["pointer_events_in_keyboard_steps"] = page.evaluate("() => window.__ptr.slice()")

    # the saved document against the fixture (hand-written; ids by position)
    d = doc(sid)
    tl = d["timeline"]
    fr10 = -(-10 * fps["den"] * S // fps["num"])

    def norm_item(i):
        o = {"file": names_by_id[i["media_id"]], "start_us": i["start_us"], "in_us": i["in_us"], "out_us": i["out_us"],
             "linked": bool(i.get("link"))}
        if i.get("transition_in"):
            o["transition_in"] = i["transition_in"]
        if i.get("effects"):
            o["effects"] = i["effects"]
        tf = i.get("transform")
        if tf and (tf.get("scale", 1) != 1 or tf.get("x", 0) != 0 or tf.get("y", 0) != 0 or tf.get("rotate", 0) != 0):
            o["transform"] = tf
        return o
    got = []
    for t in tl["tracks"]:
        row = {"kind": t["kind"], "name": t["name"]}
        if t["kind"] == "audio":
            row["gain_db"] = t["gain_db"]
        if t["kind"] == "caption":
            row["cues"] = [[c["start_us"], c["end_us"], c["text"]] for c in t["cues"]]
        else:
            row["items"] = [norm_item(i) for i in sorted(t["items"], key=lambda i: i["start_us"])]
        got.append(row)
    clip = lambda s, i, o, **kw: {"file": "clean.mp4", "start_us": s * S, "in_us": i * S, "out_us": o * S, "linked": True, **kw}
    expected = [
        {"kind": "video", "name": "Video 1", "items": [
            clip(0, 0, 5, effects=[{"op": "look", "params": {"preset": "bw"}}]),
            clip(5, 5, 20),
            clip(20, 2, 20, transition_in={"type": "fade", "duration_us": fr10},
                 transform={"scale": 0.8, "x": 0.1, "y": 0.0, "rotate": 0})]},
        {"kind": "audio", "name": "Dialogue", "gain_db": -3.0, "items": [
            clip(0, 0, 5), clip(5, 5, 20), clip(20, 2, 20, transition_in={"type": "crossfade", "duration_us": fr10})]},
        {"kind": "audio", "name": "Music", "gain_db": 0.0, "items": []},
        {"kind": "caption", "name": "Captions", "cues": [[0, 2 * S, "Edited with keys"]]},
    ]
    notes["k2_saved"] = got
    notes["k2_expected"] = expected
    chk["K2_keyboard_only_no_pointer_events"] = notes["pointer_events_in_keyboard_steps"] == []
    chk["K2_saved_document_equals_the_fixture"] = got == expected
    chk["K2_ctrl_s_saved_a_new_revision"] = k2["revision"][1] > k2["revision"][0]
    k3 = notes["k3"]
    chk["K3_export_opened_by_keyboard_focus_on_the_format"] = k3["initial_focus"].startswith("SELECT:Format")
    chk["K3_export_focus_order_and_trap"] = all(focus[k]["stops"] > 3 and not focus[k]["bad"]
                                                for k in ("Export manager", "Export manager (render listed)"))
    chk["K3_render_ticked_with_space_and_confirm_focused"] = (k3["ticked"] is True and k3["confirm_focus"].startswith("Delete")
                                                               and k3["confirm_focus_2"].startswith("Delete"))
    chk["K3_cancel_keeps_the_render"] = k3["cancelled"]
    chk["K3_escape_closes_and_focus_returns_to_export"] = k3["closed"] and k3["focus_returned"]

    # ═══ K8 (continued): a failed render, a deleted file, a deleted sequence ═══
    sname = "Keys only"
    k8 = {"save": k2["save_said"], "render": k3["render_said"], "render_delete": k3["delete_said"]}
    exp_dir = tmp / "data" / "media" / str(uid) / pid / "exports"
    exp_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["icacls", str(exp_dir), "/deny", "*S-1-1-0:(OI)(CI)(W,D)"], capture_output=True)
    try:
        page.locator(".stage-bar .stage-actions").get_by_role("button", name="Export", exact=True).click()
        dlg = page.get_by_role("dialog", name="Export")
        dlg.wait_for()
        dlg.locator(".render-new select").first.select_option("mp4_h264")
        n_live = len(live(page))
        dlg.get_by_role("button", name="Render", exact=True).click()
        page.wait_for_selector(".render-row[data-status='failed']", timeout=300000)
        page.wait_for_timeout(1500)
        k8["render_failed"] = said_since(page, n_live)
        k8["render_failed_by_region"] = said_since_by_region(page, n_live)
        blocking += axe(page, "Export manager (render failed)", axe_r)
        dlg.get_by_role("button", name="Close export").click()
    finally:
        subprocess.run(["icacls", str(exp_dir), "/remove:d", "*S-1-1-0"], capture_output=True)
    # a file: tone_wav.wav, deleted permanently from the media bin
    page.get_by_role("button", name="Select tone_wav.wav").click()
    page.get_by_role("button", name="Delete selected…").click()
    page.wait_for_selector("[role=dialog]")
    page.get_by_role("button", name="Delete permanently").click()
    n_live = len(live(page))
    page.get_by_role("button", name="Yes, delete").click()
    page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 2", timeout=20000)
    page.wait_for_timeout(1500)
    k8["media_delete"] = said_since(page, n_live)
    # a sequence: "Old cut"
    old_sid, _ = new_seq("Old cut")
    open_seq(old_sid)                                   # a sequence's actions show when it is the open one
    page.get_by_role("button", name="Delete Old cut").click()
    page.wait_for_selector("[role=alertdialog], [aria-modal=true]")
    n_live = len(live(page))
    page.get_by_role("button", name="Delete", exact=True).click()
    page.wait_for_timeout(2000)
    k8["sequence_delete"] = said_since(page, n_live)
    page.screenshot(path=str(tmp / "after-sequence-delete.png"))
    # an alert that says something (the page's own assertive live region is always there, empty when quiet)
    k8["after_delete_alerts"] = page.evaluate("() => [...document.querySelectorAll('[role=alert]')].filter((e) => e.offsetParent && e.textContent.trim()).map((e) => e.textContent.trim().slice(0, 160))")
    k8["inserted_regions_not_counted"] = page.evaluate("() => window.__inserted.slice(-20)")
    notes["k8"] = k8
    has = lambda said, *words: any(all(w.lower() in s.lower() for w in words) for s in said)
    chk["K8a_save_announced_naming_the_sequence"] = has(k8["save"], "saved", sname)
    chk["K8b_render_start_announced_naming_the_render"] = has(k8["render"], "WAV", "render") and any(
        w in " ".join(k8["render"]).lower() for w in ("start", "queued", "rendering"))
    chk["K8c_render_done_announced_naming_the_render"] = has(k8["render"], "WAV", "done") or has(k8["render"], "WAV", "finished")
    chk["K8c_render_failed_announced_naming_the_render"] = has(k8["render_failed"], "MP4", "failed")
    # K8 asks for a polite live region for a render's completion, done or failed (review of S6: E4 not accepted).
    failed_said = [[k, t] for k, t in k8["render_failed_by_region"] if "mp4" in t.lower() and "failed" in t.lower()]
    chk["K8c_render_failed_announced_in_a_polite_region"] = (any(k in ("polite", "status") for k, _ in failed_said)
                                                             and not any(k in ("assertive", "alert") for k, _ in failed_said))
    chk["K8d_render_deletion_announced_naming_it"] = has(k8["render_delete"], "WAV", "deleted")
    chk["K8d_media_deletion_announced_naming_it"] = has(k8["media_delete"], "tone_wav.wav", "deleted")
    chk["K8d_sequence_deletion_announced_naming_it"] = has(k8["sequence_delete"], "Old cut", "deleted")
    # K10 (clear errors): deleting the open sequence is a success, so it must not end on an error.
    k8["requests_failed_after_delete"] = [e for e in results.get("http_errors", []) if old_sid in e[2]]
    chk["K10_deleting_the_open_sequence_shows_no_error"] = not k8["after_delete_alerts"] and not k8["requests_failed_after_delete"]

    # ═══ K6: every shortcut works when its condition holds and does nothing otherwise ═══
    k6 = {"works": {}, "off_in_text_field": {}, "off_in_dialog": {}, "off_in_auto_edit_result": {}, "on_in_auto_edit_result": {}}
    notes["k6"] = k6
    sc_sid, fps = new_seq("Shortcuts", items=[("clean.mp4", 10), ("clean.mp4", 10)], caption=[(2 * S, 4 * S, "Caption one"),
                                                                                          (4 * S + 200_000, 5 * S, "Caption two")])
    frame = -(-fps["den"] * S // fps["num"])
    open_seq(sc_sid)
    T = lambda us: tc(us, fps)
    clip = lambda cid: page.locator(f".tl-clip[data-clip={cid}]")
    label = lambda cid: clip(cid).get_attribute("aria-label") or ""
    count = lambda: page.locator(".tl-clip").count()

    def ready(cid="c_v0", home=True):
        """Focus on a clip, nothing selected, playhead at 0 (stopped)."""
        if page.locator(".kbd-help").count():
            page.keyboard.press("Escape")
        clip(cid).focus(); page.keyboard.press("k"); page.keyboard.press("Escape")
        if home:
            page.keyboard.press("Home")
        page.wait_for_timeout(150)

    def select(cid):
        clip(cid).focus(); page.keyboard.press("Escape"); page.keyboard.press("Enter"); page.wait_for_timeout(150)

    def moving(ms=700):
        a = snap()["tc"]; page.wait_for_timeout(ms); return snap()["tc"] != a

    def undo_all(n):
        for _ in range(n):
            page.keyboard.press("Control+z")
        page.wait_for_timeout(200)

    W = k6["works"]
    ready(); page.evaluate("() => document.activeElement.blur()")
    page.keyboard.press(" "); W["Space"] = moving(); page.keyboard.press(" "); page.wait_for_timeout(200); W["Space"] = W["Space"] and not moving(400)
    ready(); page.keyboard.press("l"); W["L"] = moving()
    page.keyboard.press("k"); page.wait_for_timeout(200); W["K"] = not moving(400)
    page.keyboard.press("End"); page.keyboard.press("j"); a = snap()["tc"]; page.wait_for_timeout(700); W["J"] = snap()["tc"] < a
    page.keyboard.press("k"); page.keyboard.press("Home"); page.keyboard.down("k"); page.keyboard.press("l"); page.keyboard.up("k")
    st1 = snap()["tc"]; page.keyboard.down("k"); page.keyboard.press("j"); page.keyboard.up("k")
    W["K held + L / J steps one frame"] = st1 == T(frame) and snap()["tc"] == T(0)
    ready(); page.keyboard.press("ArrowRight"); r1 = snap()["tc"]; page.keyboard.press("ArrowLeft")
    W["→ / ←"] = r1 == T(frame) and snap()["tc"] == T(0)
    page.keyboard.press("Shift+ArrowRight"); r1 = snap()["tc"]; page.keyboard.press("Shift+ArrowLeft")
    W["Shift+→ / Shift+←"] = r1 == T(S) and snap()["tc"] == T(0)
    page.keyboard.press("End"); r1 = snap()["tc"]; page.keyboard.press("Home")
    W["End / Home"] = r1 == T(20 * S) and snap()["tc"] == T(0)
    select("c_v1")
    for key, want in ((".", 10 * S + frame), (",", 10 * S), (">", 11 * S), ("<", 10 * S)):
        page.keyboard.press(key); page.wait_for_timeout(150)
        W[f"nudge {key}"] = f"{T(want)} to " in label("c_v1")
    ready(); page.keyboard.press("Escape")
    for _ in range(5):
        page.keyboard.press("Shift+ArrowRight")
    n0 = count(); page.keyboard.press("s"); page.wait_for_timeout(300); W["S"] = count() == n0 + 2; undo_all(1)
    page.locator(".tl-cue[data-cue=q_0]").focus(); page.keyboard.press("Escape"); page.keyboard.press("Enter"); page.keyboard.press("e")
    page.wait_for_timeout(500)
    W["E"] = page.evaluate("() => document.activeElement?.getAttribute('aria-label') === 'Caption 1 text'") and \
        page.get_by_role("tab", name="Captions").get_attribute("aria-selected") == "true"
    for key in ("Delete", "Backspace"):
        select("c_v1"); n0 = count(); page.keyboard.press(key); page.wait_for_timeout(300)
        W[key] = count() == n0 - 2 and f"{T(0)} to {T(10 * S)}" in label("c_v0"); undo_all(1)
    for key in ("Shift+Delete", "Shift+Backspace"):
        select("c_v0"); page.keyboard.press(key); page.wait_for_timeout(300)
        W[key] = clip("c_v0").count() == 0 and f"{T(0)} to {T(10 * S)}" in label("c_v1"); undo_all(1)
    page.wait_for_timeout(300)
    for redo in ("Control+Shift+z", "Control+y"):
        select("c_v1"); page.keyboard.press("."); page.wait_for_timeout(150)
        page.keyboard.press("Control+z"); page.wait_for_timeout(150); u = f"{T(10 * S)} to " in label("c_v1")
        page.keyboard.press(redo); page.wait_for_timeout(150); r = f"{T(10 * S + frame)} to " in label("c_v1")
        W["Ctrl+Z"] = W.get("Ctrl+Z", True) and u
        W[redo.replace("Control", "Ctrl")] = r
        undo_all(1)
    ready(); page.keyboard.press("Control+a"); page.wait_for_timeout(300)
    W["Ctrl+A"] = len(snap()["sel"]) == 6                               # 4 clips and 2 captions
    ready()
    seen = []
    for key in ("Control+ArrowRight", "Control+ArrowLeft", "Control+ArrowDown", "Control+ArrowUp"):
        page.keyboard.press(key); page.wait_for_timeout(100)
        seen.append(page.evaluate("() => document.activeElement?.dataset?.clip ?? null"))
    W["Ctrl+→ ← ↓ ↑ (focus)"] = seen == ["c_v1", "c_v0", "c_a0", "c_v0"] and snap()["sel"] == []
    ready(); page.keyboard.press("Enter"); s1 = snap()["sel"]; page.keyboard.press("Enter"); s2 = snap()["sel"]
    W["Enter"] = s1 == ["c_a0", "c_v0"] or s1 == ["c_v0"]
    W["Enter"] = W["Enter"] and s2 == []
    page.keyboard.press(" "); s3 = snap()["sel"]; page.keyboard.press(" ")
    W["Space on a focused clip selects, never plays"] = bool(s3) and not moving(400)
    select("c_v0"); page.keyboard.press("Escape"); W["Escape"] = snap()["sel"] == []
    for key, bigger in (("=", True), ("+", True), ("-", False)):
        w0 = snap()["width"]; page.keyboard.press(key); page.wait_for_timeout(300); w1 = snap()["width"]
        W[key] = (w1 > w0) if bigger else (w1 < w0)
    page.keyboard.press("-")
    page.keyboard.press("?"); page.wait_for_timeout(300); h = snap()["help"]; page.keyboard.press("Escape"); page.wait_for_timeout(200)
    W["?"] = h and not snap()["help"]
    select("c_v1"); page.keyboard.press("."); page.wait_for_timeout(200)
    r0 = doc(sc_sid)["sequence"]["revision"]; page.keyboard.press("Control+s"); wait_saved(); page.wait_for_timeout(800)
    W["Ctrl+S"] = doc(sc_sid)["sequence"]["revision"] > r0
    page.keyboard.press(","); page.wait_for_timeout(200); page.keyboard.press("Control+s"); wait_saved(); page.wait_for_timeout(500)

    # every binding of the key map, from keymap.ts (the guide's source)
    BINDINGS = [" ", "l", "k", "j", "ArrowLeft", "ArrowRight", "Shift+ArrowLeft", "Shift+ArrowRight", "Home", "End", ",", ".",
                "<", ">", "s", "e", "Delete", "Backspace", "Shift+Delete", "Shift+Backspace", "Control+z", "Control+Shift+z",
                "Control+y", "Control+a", "Control+ArrowLeft", "Control+ArrowRight", "Control+ArrowUp", "Control+ArrowDown",
                "Enter", "Escape", "=", "+", "-", "?", "Control+s"]
    k6["bindings"] = BINDINGS
    # The keys tested are the guide's keys: tests/fixtures/e2e/m6_keyboard_help.json is the guide as the user sees it
    # (phase3_m6_keyboard_a11y compares the two) and vitest checks it against keymap.ts.
    LABEL = {"Space": " ", "L": "l", "K": "k", "J": "j", "←": "ArrowLeft", "→": "ArrowRight", "Shift+←": "Shift+ArrowLeft",
             "Shift+→": "Shift+ArrowRight", "Home": "Home", "End": "End", ",": ",", ".": ".", "Shift+, (<)": "<",
             "Shift+. (>)": ">", "S": "s", "E": "e", "Delete": "Delete", "Backspace": "Backspace", "Shift+Delete": "Shift+Delete",
             "Shift+Backspace": "Shift+Backspace", "Ctrl+Z": "Control+z", "Ctrl+Shift+Z": "Control+Shift+z", "Ctrl+Y": "Control+y",
             "Ctrl+A": "Control+a", "Ctrl+←": "Control+ArrowLeft", "Ctrl+→": "Control+ArrowRight", "Ctrl+↑": "Control+ArrowUp",
             "Ctrl+↓": "Control+ArrowDown", "Enter": "Enter", "Escape": "Escape", "=": "=", "+": "+", "−": "-", "?": "?",
             "Ctrl+S": "Control+s"}
    guide = json.loads((ROOT / "tests" / "fixtures" / "e2e" / "m6_keyboard_help.json").read_text(encoding="utf-8"))
    guide_keys = [k for g in guide["groups"] for r in g["rows"] if not r["mouse"] for k in r["keys"]]
    guide_gestures = [k for g in guide["groups"] for r in g["rows"] if r["mouse"] for k in r["keys"]]
    k6["guide_keys_not_tested"] = [k for k in guide_keys if LABEL.get(k) not in BINDINGS]
    k6["tested_keys_not_in_guide"] = [b for b in BINDINGS if b not in {LABEL.get(k) for k in guide_keys}]
    k6["guide_gestures"] = guide_gestures

    def editor_state():
        s = snap()
        return {k: s[k] for k in ("tc", "items", "sel", "width", "help", "playing")}

    # off while typing in a text, number or time field (the clip's "Start on the timeline" field)
    rev0 = doc(sc_sid)["sequence"]["revision"]
    page.get_by_role("tab", name="Inspector").click(); page.wait_for_timeout(200)
    for key in BINDINGS:
        select("c_v1")
        field = page.locator(".clip-inspector label.ci-field:has(> span:text-is('Start on the timeline')) input")
        field.focus()
        before = editor_state()
        page.keyboard.press(key); page.wait_for_timeout(350)
        after = editor_state()
        k6["off_in_text_field"][key] = {"unchanged": after == before, "diff": None if after == before else
                                        {k: [before[k], after[k]] for k in before if before[k] != after[k]}}
        field.focus(); page.keyboard.press("Escape"); page.wait_for_timeout(100)
    page.wait_for_timeout(2500)
    k6["no_save_from_the_field"] = doc(sc_sid)["sequence"]["revision"] == rev0
    # off while a dialog is open (the shortcut guide)
    for key in BINDINGS:
        ready()
        page.keyboard.press("?"); page.wait_for_selector(".kbd-help")
        before = editor_state()
        page.keyboard.press(key); page.wait_for_timeout(350)
        after = editor_state()
        before.pop("help"); after.pop("help")
        k6["off_in_dialog"][key] = {"unchanged": after == before, "diff": None if after == before else
                                    {k: [before[k], after[k]] for k in before if before[k] != after[k]}}
        if page.locator(".kbd-help").count():
            page.keyboard.press("Escape"); page.wait_for_timeout(150)
    page.wait_for_timeout(2500)
    k6["no_save_from_the_dialog"] = doc(sc_sid)["sequence"]["revision"] == rev0

    # read-only while an Auto Edit result is shown: only playback, the playhead, zoom and the guide
    q_sid, _ = new_seq("Quiet", items=[("long_silence.mp4" if "long_silence.mp4" in mid else next(n for n in mid if n.startswith("long_silence")), 20)])
    open_seq(q_sid)
    page.get_by_role("tab", name="Auto Edit").click()
    page.get_by_role("button", name="Plan").click()
    page.wait_for_selector("text=Show result", timeout=300000)
    page.get_by_role("button", name="Show result").click()
    page.wait_for_selector(".ae-preview", timeout=30000)
    page.wait_for_timeout(500)
    blocking += axe(page, "Auto Edit result shown (read-only timeline)", axe_r)
    ALLOWED = {" ", "l", "k", "j", "ArrowLeft", "ArrowRight", "Shift+ArrowLeft", "Shift+ArrowRight", "Home", "End", "=", "+", "-", "?"}
    for key in BINDINGS:
        page.locator(".tl-clip").first.focus(); page.keyboard.press("k"); page.keyboard.press("Escape")
        page.keyboard.press("End")
        for _ in range(3):
            page.keyboard.press("Shift+ArrowLeft")                      # the playhead in the middle, stopped
        page.wait_for_timeout(150)
        if key in ALLOWED:
            page.evaluate("() => document.activeElement.blur()")       # the page itself has the focus
            if key == "k":
                page.keyboard.press("l"); page.wait_for_timeout(300)
            before = editor_state()
            page.keyboard.press(key)
            if key in (" ", "l", "j"):
                a = snap()["tc"]; page.wait_for_timeout(700); after = editor_state(); works = after["tc"] != a
            elif key == "k":
                page.wait_for_timeout(200); works = not moving(400); after = editor_state()
            else:
                page.wait_for_timeout(300); after = editor_state(); works = after != before
            k6["on_in_auto_edit_result"][key] = works
            if page.locator(".kbd-help").count():
                page.keyboard.press("Escape")
            page.keyboard.press("k")
        else:
            before = editor_state()
            page.keyboard.press(key); page.wait_for_timeout(400)
            after = editor_state()
            k6["off_in_auto_edit_result"][key] = {"unchanged": after["items"] == before["items"] and after["sel"] == before["sel"],
                                                  "diff": None if after == before else {k: [before[k], after[k]] for k in before if before[k] != after[k]}}
    page.keyboard.press("k")
    page.locator(".ae-actions").get_by_role("button", name="Back to plan").click()
    # the Auto Edit apply confirmation (a dialog of the editor)
    page.get_by_role("button", name="Apply…").click()
    page.wait_for_selector("[role=alertdialog]")
    blocking += axe(page, "dialog: Apply Auto Edit", axe_r)
    names["dialog: Apply Auto Edit"] = names_check(page, cdp)
    focus["dialog: Apply Auto Edit"] = focus_walk(page, within="[role=alertdialog]")
    page.keyboard.press("Escape")

    def ok_all(d):
        return all((v["unchanged"] if isinstance(v, dict) else v) for v in d.values())
    chk["K6_every_guide_key_is_tested"] = not k6["guide_keys_not_tested"] and not k6["tested_keys_not_in_guide"]
    chk["K6_every_shortcut_works_when_its_condition_holds"] = all(W.values()) and len(W) >= 30
    chk["K6_no_shortcut_acts_while_typing_in_a_field"] = ok_all(k6["off_in_text_field"]) and k6["no_save_from_the_field"]
    chk["K6_no_shortcut_acts_while_a_dialog_is_open"] = ok_all(k6["off_in_dialog"]) and k6["no_save_from_the_dialog"]
    chk["K6_auto_edit_result_is_read_only_except_playback_playhead_zoom_guide"] = (
        ok_all(k6["off_in_auto_edit_result"]) and all(k6["on_in_auto_edit_result"].get(k) for k in ALLOWED))

    # ═══ K12: a locked track refuses a drag, a trim, a keyboard nudge and an Auto Edit plan, with the reason ═══
    k12 = {}
    notes["k12"] = k12
    lk_sid, _ = new_seq("Locked", items=[(next(n for n in mid if n.startswith("long_silence")), 10), ("clean.mp4", 10)],
                        locked=("t_v1", "t_a1"))
    open_seq(lk_sid)
    base = doc(lk_sid)
    reason = lambda: page.evaluate("""() => [...document.querySelectorAll('.tl-banner, [role=alert], .form-error')]
        .filter((e) => e.offsetParent !== null && /locked/i.test(e.textContent)).map((e) => e.textContent.trim().slice(0, 160))""")
    MOVE_REASON = "is locked: its clips cannot be moved or trimmed"
    bb = clip("c_v1").bounding_box()
    page.mouse.move(bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2); page.mouse.down()
    for i in range(1, 9):
        page.mouse.move(bb["x"] + bb["width"] / 2 + 15 * i, bb["y"] + bb["height"] / 2); page.wait_for_timeout(20)
    k12["drag_reason"] = reason()
    page.mouse.up(); page.wait_for_timeout(300)
    open_seq(lk_sid)                                                   # a fresh page: no reason left from the last step
    bb = clip("c_v1").bounding_box()
    page.mouse.move(bb["x"] + bb["width"] - 2, bb["y"] + bb["height"] / 2); page.mouse.down()
    for i in range(1, 9):
        page.mouse.move(bb["x"] + bb["width"] - 2 - 10 * i, bb["y"] + bb["height"] / 2); page.wait_for_timeout(20)
    k12["trim_reason"] = reason()
    k12["trim_cursor_zone"] = page.evaluate("() => document.querySelector('.tl-clip[data-clip=c_v1]')?.style.cursor || getComputedStyle(document.querySelector('.tl-clip[data-clip=c_v1]')).cursor")
    page.mouse.up(); page.wait_for_timeout(300)
    open_seq(lk_sid)
    select("c_v1"); page.keyboard.press("."); page.wait_for_timeout(300)
    k12["nudge_reason"] = reason()
    page.keyboard.press("Escape")
    page.wait_for_timeout(1500)
    k12["unchanged_after_pointer_and_keys"] = doc(lk_sid)["timeline"] == base["timeline"]
    open_seq(lk_sid)
    page.get_by_role("tab", name="Auto Edit").click()
    page.get_by_role("button", name="Plan").click()
    t_end = time.time() + 300
    while time.time() < t_end:                                         # the plan job ends (failed: the tracks are locked)
        jobs = page.request.get(f"{BASE}/api/v2/sequences/{lk_sid}/plans").json().get("jobs", [])
        if jobs and all(j["status"] in ("completed", "failed", "cancelled", "interrupted") for j in jobs):
            break
        page.wait_for_timeout(500)
    page.wait_for_timeout(1500)
    k12["plan_jobs"] = [{k: j.get(k) for k in ("status", "error")} for j in jobs]
    k12["auto_edit_reason"] = reason()
    page.screenshot(path=str(tmp / "k12-auto-edit.png"))
    after = doc(lk_sid)
    k12["unchanged_after_plan"] = after["timeline"] == base["timeline"] and after["sequence"]["revision"] == base["sequence"]["revision"]
    k12["plans"] = page.request.get(f"{BASE}/api/v2/sequences/{lk_sid}/plans").json().get("plans")
    chk["K12_locked_track_refuses_a_drag_with_a_visible_reason"] = any(MOVE_REASON in r for r in k12["drag_reason"])
    chk["K12_locked_track_refuses_a_trim_with_a_visible_reason"] = any(MOVE_REASON in r for r in k12["trim_reason"])
    chk["K12_locked_track_refuses_a_keyboard_nudge_with_a_visible_reason"] = any("Video 1" in r and "locked" in r for r in k12["nudge_reason"])
    chk["K12_locked_track_refuses_an_auto_edit_plan_with_a_visible_reason"] = bool(k12["auto_edit_reason"]) and k12["plans"] == []
    chk["K12_nothing_changed"] = k12["unchanged_after_pointer_and_keys"] and k12["unchanged_after_plan"]

    # ═══ K11 (new part): marquee, Ctrl+Shift marquee, Shift+click and Ctrl+click ═══
    k11 = {}
    notes["k11"] = k11
    open_seq(sc_sid)
    page.keyboard.press("Escape")
    lane = page.locator(".tl-lane[data-track=t_v1]")
    lb = lane.bounding_box()
    c0, c1 = clip("c_v0").bounding_box(), clip("c_v1").bounding_box()
    music = page.locator(".tl-lane[data-track=t_a2]").bounding_box()
    # Shift+drag from an empty part of the Music track up across V1 and Dialogue, over the first clip only
    page.keyboard.down("Shift")
    page.mouse.move(c0["x"] + 5, music["y"] + music["height"] / 2); page.mouse.down()
    page.mouse.move(c0["x"] + c0["width"] / 2, lb["y"] + 3, steps=8); page.mouse.up()
    page.keyboard.up("Shift"); page.wait_for_timeout(200)
    k11["marquee"] = snap()["sel"]
    page.keyboard.down("Control"); page.keyboard.down("Shift")
    page.mouse.move(c1["x"] + 5, music["y"] + music["height"] / 2); page.mouse.down()
    page.mouse.move(c1["x"] + c1["width"] / 2, lb["y"] + 3, steps=8); page.mouse.up()
    page.keyboard.up("Shift"); page.keyboard.up("Control"); page.wait_for_timeout(200)
    k11["ctrl_shift_marquee_adds"] = snap()["sel"]
    page.keyboard.press("Escape")
    clip("c_v0").click(position={"x": 30, "y": 10}); page.wait_for_timeout(100)
    clip("c_v1").click(position={"x": 30, "y": 10}, modifiers=["Shift"]); page.wait_for_timeout(100)
    k11["shift_click_adds"] = snap()["sel"]
    clip("c_v0").click(position={"x": 30, "y": 10}, modifiers=["Control"]); page.wait_for_timeout(100)
    k11["ctrl_click_removes"] = snap()["sel"]
    page.keyboard.press("Escape")
    chk["K11_marquee_selects_the_clips_in_the_box"] = set(k11["marquee"]) == {"c_v0", "c_a0"}
    chk["K11_ctrl_shift_marquee_adds_to_the_selection"] = set(k11["ctrl_shift_marquee_adds"]) == {"c_v0", "c_a0", "c_v1", "c_a1"}
    chk["K11_shift_click_adds_and_ctrl_click_removes"] = (set(k11["shift_click_adds"]) >= {"c_v0", "c_v1"}
                                                          and "c_v0" not in k11["ctrl_click_removes"] and "c_v1" in k11["ctrl_click_removes"])

    # ═══ K6 (continued): the guide's mouse and trackpad gestures ═══
    G = {}
    k6["gestures"] = G
    open_seq(sc_sid)
    page.keyboard.press("Escape")
    G["Shift+drag"] = chk["K11_marquee_selects_the_clips_in_the_box"]
    G["Ctrl+Shift+drag"] = chk["K11_ctrl_shift_marquee_adds_to_the_selection"]
    G["Shift+click or Ctrl+click"] = chk["K11_shift_click_adds_and_ctrl_click_removes"]
    lab0, tc0 = label("c_v1"), snap()["tc"]
    bb = clip("c_v1").bounding_box()
    page.keyboard.down("Alt")
    page.mouse.move(bb["x"] + 40, bb["y"] + bb["height"] / 2); page.mouse.down()
    page.mouse.move(bb["x"] + 140, bb["y"] + bb["height"] / 2, steps=8); page.mouse.up()
    page.keyboard.up("Alt"); page.wait_for_timeout(300)
    G["Alt+drag on a clip"] = snap()["tc"] != tc0 and label("c_v1") == lab0
    page.locator(".tl-cue[data-cue=q_0]").dblclick(); page.wait_for_timeout(500)
    G["Double-click a caption"] = page.evaluate("() => document.activeElement?.getAttribute('aria-label') === 'Caption 1 text'") and \
        page.get_by_role("tab", name="Captions").get_attribute("aria-selected") == "true"
    lane_box = page.locator(".tl-lane[data-track=t_v1]").bounding_box()
    page.mouse.move(lane_box["x"] + 200, lane_box["y"] + lane_box["height"] / 2)
    w0 = snap()["width"]
    page.keyboard.down("Control"); page.mouse.wheel(0, -300); page.keyboard.up("Control"); page.wait_for_timeout(400)
    G["Ctrl+mouse wheel"] = snap()["width"] > w0
    scroller = """() => { let e = document.querySelector('.tl-lane'); while (e && !(e.scrollWidth > e.clientWidth + 2 && /auto|scroll/.test(getComputedStyle(e).overflowX))) e = e.parentElement; return e ? e.scrollLeft : null }"""
    for _ in range(4):
        page.keyboard.down("Control"); page.mouse.wheel(0, -300); page.keyboard.up("Control"); page.wait_for_timeout(150)
    x0 = page.evaluate(scroller)
    page.keyboard.down("Shift"); page.mouse.wheel(0, 400); page.keyboard.up("Shift"); page.wait_for_timeout(400)
    G["Shift+mouse wheel"] = x0 is not None and page.evaluate(scroller) != x0
    # caption groups: a 30-minute caption-only sequence at the lowest zoom (as phase3_m6_caption_lowzoom), where three
    # touching 0.2 s captions at 100 s are too close to tell apart and are drawn as one group
    g_sid, _ = new_seq("Groups", caption=[(100 * S, 100 * S + 200_000, "One"), (100 * S + 200_000, 100 * S + 400_000, "Two"),
                                          (100 * S + 400_000, 100 * S + 600_000, "Three"), (1798 * S, 1800 * S, "End")])
    open_seq(g_sid)
    cover = """() => { const e = document.querySelector('[data-cue-cluster~=q_0]') || document.querySelector('.tl-cue[data-cue=q_0]')
                       return e ? Math.round(e.getBoundingClientRect().width * 10) / 10 : null }"""

    def lowest_zoom():
        page.evaluate("() => document.activeElement && document.activeElement.blur()")
        for _ in range(25):
            page.keyboard.press("-")
        page.wait_for_timeout(500)
    lowest_zoom()
    k6["caption_group_shown"] = page.locator("[data-cue-cluster~=q_0]").count() == 1
    w0 = page.evaluate(cover)
    if k6["caption_group_shown"]:
        page.locator("[data-cue-cluster~=q_0]").click(); page.wait_for_timeout(500)
        by_click = page.evaluate(cover) > w0
        lowest_zoom()
        w0 = page.evaluate(cover)
        page.locator("[data-cue-cluster~=q_0]").focus(); page.keyboard.press("Enter"); page.wait_for_timeout(500)
        by_enter = page.evaluate(cover) > w0
        k6["caption_group"] = {"by_click": by_click, "by_enter": by_enter}
        G["Click a caption group (or Enter on it)"] = by_click and by_enter
    else:
        G["Click a caption group (or Enter on it)"] = False
    chk["K6_every_guide_gesture_works"] = set(G) == set(guide_gestures) and all(G.values())

    # ═══ K4, K5, K7 on the editor's M7 controls and dialogs ═══
    open_seq(sc_sid)
    select("c_v1")
    page.get_by_role("tab", name="Inspector").click(); page.wait_for_timeout(300)
    blocking += axe(page, "M7 transition inspector and picture controls (clip selected)", axe_r)
    names["M7 clip inspector"] = names_check(page, cdp)
    page.locator(".tl-clip[data-clip=c_v0]").focus()
    page.keyboard.press("?"); page.wait_for_selector(".kbd-help"); page.wait_for_timeout(300)
    focus["dialog: Keyboard shortcuts"] = focus_walk(page, within="[aria-modal=true]")
    page.keyboard.press("Escape")
    for state, opener, within in (
            ("dialog: New sequence", lambda: page.get_by_role("button", name="New", exact=True).click(), "[role=dialog]"),
            ("dialog: Rename sequence", lambda: page.get_by_role("button", name="Rename Shortcuts").click(), "[role=dialog]"),
            ("dialog: Delete sequence", lambda: page.get_by_role("button", name="Delete Shortcuts").click(), "[role=alertdialog], [role=dialog]"),
            ("dialog: Delete file", lambda: (page.get_by_role("button", name="Select clean.mp4").click(),
                                             page.get_by_role("button", name="Delete selected…").click()), "[role=dialog]")):
        opener()
        page.wait_for_selector(within, timeout=10000); page.wait_for_timeout(300)
        blocking += axe(page, state, axe_r)
        names[state] = names_check(page, cdp)
        focus[state] = focus_walk(page, within=within)
        page.keyboard.press("Escape"); page.wait_for_timeout(300)
    editor_focus = {k: v for k, v in focus.items()}
    chk["K4_focus_ring_at_every_tab_stop_of_the_editor_dialogs_and_export"] = all(v["stops"] > 0 and not v["bad"] for v in editor_focus.values())
    chk["K5_every_control_of_the_editor_states_has_a_name"] = all(not v["missing_name"] and not v["icon_only_without_aria_label"]
                                                                  for v in names.values())
    chk["K7_axe_no_serious_or_critical_on_the_editor_and_m7_states"] = not blocking

    results["axe"] = axe_r
    results["axe_blocking"] = blocking
    results["notes"]["focus"] = focus
    results["notes"]["names"] = names
    browser.close()


# ════════════════════════════════════════════════ part: errors ════════════════════════════════════════════════

# K10: the words that show a cause and a next step, per path (fixed before the first run; not tuned to results).
CAUSE = {
    "upload": ("not a ", "could not", "cannot", "can't", "unsupported", "not supported", "damaged", "unreadable",
               "not recognised", "not recognized", "no video", "no audio"),
    "save_conflict": ("saved somewhere else", "another tab", "changed elsewhere", "changed in another"),
    "render": ("denied", "permission", "could not write", "cannot write", "can't write", "read-only", "not writable"),
    "delete": ("used in",),
    "network": ("cannot reach", "can't reach", "offline", "connection", "not connected", "lost"),
    "validation": ("inside the sequence", "after the start", "h:mm:ss:ff", "not a valid time", "invalid time"),
}
NEXT = ("try again", "retry", "choose", "take it out", "check", "restore", "unlock", "reload", "load the", "pick",
        "remove", "wait", "saved again", "convert", "close", "use ", "enter", "keep", "fix")
RAW = re.compile(r"Traceback|File \"|\[WinError|\[Errno|Errno \d|[A-Za-z]:\\|(^|\s)/(tmp|home|usr|var|Users)/"
                 r"|\b[a-z]+_[a-z_]+:|\b(TypeError|ValueError|OSError|PermissionError|KeyError|RuntimeError|Exception)\b"
                 r"|Failed to fetch|NetworkError|^\s*\d{3}\b")
MSGS = """(scope) => {
  const vis = (e) => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e)
    return r.width > 2 && r.height > 2 && cs.visibility !== 'hidden' && cs.display !== 'none' }
  const regions = [...document.querySelectorAll('[role=alert],[role=status],[role=alertdialog]')].filter(vis)
    .map((e) => ({ role: e.getAttribute('role'), text: e.innerText.trim().replace(/\\s+/g, ' ').slice(0, 600) }))
    .filter((x) => x.text)
  const root = scope ? document.querySelector(scope) : null
  return { regions, area: root ? root.innerText.replace(/\\s+/g, ' ').slice(0, 4000) : '' }
}"""


def part_errors(pw, tmp, results, headed):
    import videolib
    chk = results["checks"]
    notes = results["notes"]
    k10 = {}
    notes["k10"] = k10
    clean = videolib.build("clean", tmp)
    broken = tmp / "broken.mp4"
    broken.write_bytes(b"This is a text file, not a video.\n" * 200)
    browser = pw.chromium.launch(channel="msedge", headless=not headed)
    results["browser"] = browser.version
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    page = ctx.new_page()
    expected_console = {"on": False}

    def on_console(m):
        if m.type != "error":
            return
        (results.setdefault("expected_console", []) if expected_console["on"] else results["console_errors"]).append(m.text)
    page.on("console", on_console)
    page.on("response", lambda r: r.status >= 400 and results.setdefault("http_errors", []).append([r.status, r.request.method, r.url]))
    shots = tmp / "k10"                                  # one picture per error path, in the data folder
    shots.mkdir(parents=True, exist_ok=True)

    def collect(path, scope=None):
        m = page.evaluate(MSGS, scope)
        page.screenshot(path=str(shots / f"{path}.png"))
        good = [x["text"] for x in m["regions"]
                if any(w in x["text"].lower() for w in CAUSE[path]) and any(w in x["text"].lower() for w in NEXT)
                and not RAW.search(x["text"])]
        raw = [x["text"] for x in m["regions"] if RAW.search(x["text"])]
        if m["area"] and RAW.search(m["area"]):
            raw.append(m["area"][:600])
        k10[path] = {"regions": m["regions"], "scope": scope, "good": good, "raw": raw}
        chk[f"K10_{path}_message_in_alert_or_status_with_cause_and_next_step"] = bool(good)
        chk[f"K10_{path}_no_raw_or_code_only_text"] = not raw

    hdr = register(page, "erin")
    uid = page.request.get(f"{BASE}/api/v2/me").json()["id"]
    pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Errors", "kind": "video"}).json()["project"]["id"]
    page.goto(f"{BASE}/studio/video?project={pid}")
    page.wait_for_selector(".dropzone")

    # 1. a failed upload: a text file named .mp4, with a real video
    expected_console["on"] = True
    page.set_input_files("input[type=file]", [str(clean), str(broken)])
    page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 1", timeout=60000)
    page.wait_for_function("() => /broken/.test(document.querySelector('.rail .form-error, .form-error')?.textContent ?? '')", timeout=60000)
    page.wait_for_timeout(500)
    expected_console["on"] = False
    collect("upload", ".rail")
    page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=300000)
    mid = {m["filename"]: m["id"] for m in page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]}

    s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": "Errors"}).json()
    sid, t = s["sequence"]["id"], s["timeline"]
    tr = {x["id"]: x for x in t["tracks"]}
    tr["t_v1"]["items"].append({"id": "c_v0", "media_id": mid["clean.mp4"], "link": "l_0", "start_us": 0, "in_us": 0, "out_us": 10 * S})
    tr["t_a1"]["items"].append({"id": "c_a0", "media_id": mid["clean.mp4"], "link": "l_0", "start_us": 0, "in_us": 0, "out_us": 10 * S})
    assert page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                            data={"base_revision": 1, "timeline": t, "reason": "manual"}).ok
    page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
    page.wait_for_selector(".tl-lane")
    page.wait_for_timeout(600)
    export = page.locator(".stage-bar .stage-actions").get_by_role("button", name="Export", exact=True)
    dlg = page.get_by_role("dialog", name="Export")

    # 2. a validation error: an Export range that is not a time
    export.click(); dlg.wait_for()
    dlg.get_by_label("Part of it").check()
    dlg.get_by_role("textbox", name="From", exact=True).fill("abc")
    page.wait_for_timeout(400)
    collect("validation", "[role=dialog][aria-label=Export]")
    dlg.get_by_label("The whole sequence", exact=False).check()

    # 3. a failed render: the exports folder read-only
    exp_dir = tmp / "data" / "media" / str(uid) / pid / "exports"
    exp_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["icacls", str(exp_dir), "/deny", "*S-1-1-0:(OI)(CI)(W,D)"], capture_output=True)
    try:
        dlg.locator(".render-new select").first.select_option("wav")
        dlg.get_by_role("button", name="Render", exact=True).click()
        page.wait_for_selector(".render-row[data-status='failed']", timeout=300000)
        page.wait_for_timeout(1000)
        collect("render", "[role=dialog][aria-label=Export]")
    finally:
        subprocess.run(["icacls", str(exp_dir), "/remove:d", "*S-1-1-0"], capture_output=True)
    dlg.get_by_role("button", name="Close export").click()

    # 4. a refused delete: Delete permanently of a file the sequence uses
    page.get_by_role("button", name="Select clean.mp4").click()
    page.get_by_role("button", name="Delete selected…").click()
    page.wait_for_selector("[role=dialog] .delete-choice")
    page.wait_for_function("() => !/Checking what uses/.test(document.querySelector('[role=dialog]').textContent)", timeout=20000)
    page.wait_for_timeout(300)
    collect("delete", "[role=dialog]")
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()

    # 5. network loss: an edit, then the browser offline when the autosave runs
    clip = page.locator('.tl-clip[data-clip="c_v0"]')
    clip.focus(); page.keyboard.press("Escape"); page.keyboard.press("Enter")
    expected_console["on"] = True
    ctx.set_offline(True)
    page.keyboard.press(".")
    page.wait_for_selector(".tl-banner.err", timeout=30000)
    page.wait_for_timeout(500)
    collect("network", ".save-state")
    ctx.set_offline(False)
    page.wait_for_function("() => /Saved/.test(document.querySelector('.save-state')?.textContent ?? '')", timeout=30000)
    expected_console["on"] = False

    # 6. a refused save: another tab saves first, then this tab saves
    d = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()
    other = d["timeline"]
    next(x for x in other["tracks"] if x["kind"] == "audio")["gain_db"] = -1.0
    assert page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                            data={"base_revision": d["sequence"]["revision"], "timeline": other, "reason": "manual"}).ok
    expected_console["on"] = True
    clip.focus(); page.keyboard.press("Escape"); page.keyboard.press("Enter")
    page.keyboard.press(",")
    page.keyboard.press("Control+s")
    page.wait_for_selector("[role=alertdialog]", timeout=30000)
    page.wait_for_timeout(500)
    expected_console["on"] = False
    collect("save_conflict", "[role=alertdialog]")
    browser.close()


PARTS = {"pages": part_pages, "editor": part_editor, "errors": part_errors}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=sorted(PARTS) + ["all"], default="all")
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "frontend", "studio_api", "web_server.py"],
                                cwd=ROOT, capture_output=True, text=True).stdout.strip())
    worst = 0
    for name in (sorted(PARTS) if a.part == "all" else [a.part]):
        tmp = Path(tempfile.mkdtemp(prefix=f"aikinz_s6_{name}_"))
        results = {"part": name, "commit": commit, "app_code_dirty": dirty, "machine": platform.platform(),
                   "python": platform.python_version(), "console_errors": [], "checks": {}, "notes": {}}
        server = start_server(tmp)
        t0 = time.time()
        try:
            with sync_playwright() as pw:
                PARTS[name](pw, tmp, results, a.headed)
        except Exception as e:                                       # a crash is a failure, recorded
            results["checks"]["part_completed"] = False
            results["error"] = f"{type(e).__name__}: {e}"
        finally:
            stop_server(server)
        results["seconds"] = round(time.time() - t0, 1)
        chk = results["checks"]
        results["passed"] = sum(1 for v in chk.values() if v)
        results["total"] = len(chk)
        (OUT / f"e2e-m8-s6-{name}-results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False, default=str),
                                                             encoding="utf-8")
        for k, v in chk.items():
            print(("PASS " if v else "FAIL ") + k)
        if results.get("error"):
            print("ERROR", results["error"])
        print(f"[{name}] {results['passed']}/{results['total']}  console errors: {len(results['console_errors'])}  "
              f"{results['seconds']} s  data: {tmp}")
        if not all(chk.values()) or results["console_errors"]:
            worst = 1
    return worst


if __name__ == "__main__":
    sys.exit(main())
