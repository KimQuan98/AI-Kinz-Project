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

Writes docs/screenshots/phase3/e2e-m8-s6-<part>-results.json.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m8_keyboard_a11y.py [--part pages] [--headed]
"""
import argparse
import json
import os
import platform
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


PARTS = {"pages": part_pages}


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
