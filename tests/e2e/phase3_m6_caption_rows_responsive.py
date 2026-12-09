"""
Caption list rows at five window widths (owner review, after the row fixes bd5cbe5 and 0e01e3a), in a real
Edge browser against the real server. Not part of pytest. No speech-to-text engine is needed.

Rows: q_1 a normal one-line caption; q_2 a caption moved on its own (so it has the extra Default position
button); q_3 a two-line caption with several warnings (a line over the limit, too many characters per second);
q_4 a last caption.

At windows 1100×800, 1280×800, 1400×900, 1600×1000 and 2200×1400 (side panel 290 px below 1200 px, 330 px
above), for q_1, q_2 and q_3, from the elements' real bounds:
  - buttons: none overlaps another, none leaves the row, none is narrower than its content (every child of
    a button lies inside it, and nothing scrolls inside it);
  - icons: every labelled button shows its icon (an svg of non-zero size), except at the one intended
    breakpoint (row content 248 px or narrower, and only in a row with the Default position button);
  - the merge button's accessible name is "Merge with next" (exactly one such button in each row) whatever
    its visible text, which is "Merge" when the row is narrow;
  - the caption number is centred on the time fields (±1 px), the digits centred in the number box (±1 px),
    and the tick box above the number, centred on it and level with the Start / End labels (±3 px);
  - the line-count line and the warning line are at least 14 px tall, inside the row, above the buttons,
    show their text (the line counts, and for q_3 the first warning), and are the topmost element at their
    first text pixel (not covered);
  - neither time field clips its timecode (the text, measured in the field's font, fits its content box);
  - every child of the row lies inside the row.
Boundary timecodes (owner review of a51b0a0): the sequence is set to 30 fps (default) and then 240 fps (the
highest rate the timeline accepts; three frame digits above 99 fps), and a caption q_5 at the end of the
timeline ends on (a) the last frame before 4 h, (b) exactly 4 h, (c) the valid timecode below 4 h that is
widest in the field's font (from its measured digit widths). At all five widths both of q_5's time fields
must show exactly the expected timecode and fit it. A synthetic digit-width probe (e.g. 4:44:44:444; not a
valid timecode) is recorded as a note only.
And, at 1280 and 1100: typing in q_1 a text that brings up warnings and a second line (not yet committed),
then committing it, moves none of the row's parts within the row (head, text box, line counts, warnings,
buttons: ±0.5 px; measured from the row's own top-left, since selecting the row may scroll the list).

Writes 108-m6-caption-rows-responsive.png (the three rows at each width) and
e2e-m6-caption-rows-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_caption_rows_responsive.py
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5080
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
WIDTHS = [(1100, 800), (1280, 800), (1400, 900), (1600, 1000), (2200, 1400)]
ICONLESS_AT = 248   # row content width at or below which a row with Default position drops the button icons

MEASURE = r"""(rowId) => {
  const row = document.querySelector(`[data-cue-row="${rowId}"]`)
  const R = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height } }
  const textBox = (e) => { const g = document.createRange(); g.selectNodeContents(e); const r = g.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height } }
  const rb = R(row), cs = getComputedStyle(row)
  const inner = { l: rb.l + parseFloat(cs.borderLeftWidth) + parseFloat(cs.paddingLeft), r: rb.r - parseFloat(cs.borderRightWidth) - parseFloat(cs.paddingRight),
                  t: rb.t + parseFloat(cs.borderTopWidth), b: rb.b - parseFloat(cs.borderBottomWidth) }
  const btns = [...row.querySelectorAll('.cue-actions > button')].map((b) => {
    const kids = [...b.children].filter((k) => getComputedStyle(k).display !== 'none').map(R)
    const svg = b.querySelector('svg'); const sv = svg ? getComputedStyle(svg) : null
    return { name: b.getAttribute('aria-label') || b.textContent.trim(), text: b.innerText.trim(), box: R(b), content: textBox(b), kids,
             scroll: b.scrollWidth - b.clientWidth, icon: !!svg && sv.display !== 'none' && svg.getBoundingClientRect().width > 0 && svg.getBoundingClientRect().height > 0,
             isIcon: b.classList.contains('icon') }
  })
  const num = row.querySelector('.cue-num'), chk = row.querySelector('.cue-check')
  const times = [...row.querySelectorAll('.cue-time')].map((lab) => {
    const i = lab.querySelector('input'), c = getComputedStyle(i), cx = document.createElement('canvas').getContext('2d')
    cx.font = `${c.fontStyle} ${c.fontWeight} ${c.fontSize} ${c.fontFamily}`
    // Conservative digit-width probe (NOT a valid timecode): H:MM:SS:FF with the widest digit the font has
    // in each place (hours 0-4, tens of minutes/seconds 0-5, frames 0-9), with as many frame digits as the
    // field shows (3 when the nominal rate is over 99 fps). The real boundary timecodes are tested separately.
    const widest = (hi) => [...'0123456789'.slice(0, hi + 1)].reduce((a, d) => cx.measureText(d).width > cx.measureText(a).width ? d : a, '0')
    const fd = (i.value.split(':')[3] || '00').length
    const probeText = `${widest(4)}:${widest(5)}${widest(9)}:${widest(5)}${widest(9)}:${widest(9).repeat(fd)}`
    const room = i.clientWidth - parseFloat(c.paddingLeft) - parseFloat(c.paddingRight)
    const digitW = Object.fromEntries([...'0123456789:'].map((d) => [d, cx.measureText(d).width]))
    return { value: i.value, box: R(i), label: R(lab.querySelector('span')), probeText, digitW,
             spare: room - cx.measureText(i.value).width, spareProbe: room - cx.measureText(probeText).width }
  })
  const line = (sel) => {
    const e = row.querySelector(sel), b = R(e), tb = textBox(e)
    const hit = tb.w > 0 ? document.elementFromPoint(Math.min(tb.l + 3, b.r - 1), tb.t + tb.h / 2) : null
    return { box: b, text: e.innerText.trim(), textW: tb.w, uncovered: !!hit && (hit === e || e.contains(hit)), overflowing: e.scrollWidth > e.clientWidth + 1 }
  }
  const parts = ['.cue-row-head', 'textarea', '.cue-meta', '.cue-warn', '.cue-actions'].map((q) => [q, R(row.querySelector(q))])
  return { row: rb, inner, contentW: inner.r - inner.l, btns, num: { box: R(num), text: textBox(num) }, chk: R(chk), times,
           meta: line('.cue-meta'), warn: line('.cue-warn'), parts: Object.fromEntries(parts),
           mergeNamed: [...row.querySelectorAll('button')].filter((b) => (b.getAttribute('aria-label') || b.textContent.trim()) === 'Merge with next').length }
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


def judge(m, cid, w):
    """Per-row verdicts from one measurement."""
    E = 0.5
    inner, btns = m["inner"], m["btns"]
    v = {}
    v["buttons_do_not_overlap"] = all(btns[i]["box"]["l"] >= btns[i - 1]["box"]["r"] - E for i in range(1, len(btns)))
    v["buttons_inside_row"] = all(b["box"]["l"] >= inner["l"] - E and b["box"]["r"] <= inner["r"] + E for b in btns)
    v["buttons_not_below_content"] = all(
        b["scroll"] <= 0 and all(k["l"] >= b["box"]["l"] - E and k["r"] <= b["box"]["r"] + E for k in b["kids"])
        and b["content"]["l"] >= b["box"]["l"] - E and b["content"]["r"] <= b["box"]["r"] + E for b in btns)
    has_default = any(b["name"] == "Default position" for b in btns)
    iconless = has_default and m["contentW"] <= ICONLESS_AT + E
    labelled = [b for b in btns if not b["isIcon"]]
    v["icons_as_intended"] = (all(not b["icon"] for b in labelled) if iconless else all(b["icon"] for b in labelled)) \
        and all(b["icon"] for b in btns if b["isIcon"])
    merge = next(b for b in btns if b["name"] == "Merge with next")
    v["merge_named_merge_with_next"] = m["mergeNamed"] == 1 and merge["text"] in ("Merge", "Merge with next")
    t0 = m["times"][0]
    in_mid = (t0["box"]["t"] + t0["box"]["b"]) / 2
    nb, nt = m["num"]["box"], m["num"]["text"]
    lab_mid = (t0["label"]["t"] + t0["label"]["b"]) / 2
    chk = m["chk"]
    v["number_and_tick_aligned"] = (abs((nb["t"] + nb["b"]) / 2 - in_mid) <= 1 and abs((nt["l"] + nt["r"]) / 2 - (nb["l"] + nb["r"]) / 2) <= 1
                                    and abs((nt["t"] + nt["b"]) / 2 - (nb["t"] + nb["b"]) / 2) <= 1.5
                                    and chk["b"] <= nb["t"] and abs((chk["l"] + chk["r"]) / 2 - (nb["l"] + nb["r"]) / 2) <= 1
                                    and abs((chk["t"] + chk["b"]) / 2 - lab_mid) <= 3)
    acts = m["parts"][".cue-actions"]
    ok_line = lambda L: L["box"]["h"] >= 14 and L["box"]["t"] >= inner["t"] - E and L["box"]["b"] <= acts["t"] + E and L["uncovered"] and L["textW"] > 0
    v["line_counts_visible"] = ok_line(m["meta"]) and m["meta"]["text"].startswith("Line 1:")
    v["warning_line_visible"] = (m["warn"]["box"]["h"] >= 14 and m["warn"]["box"]["b"] <= acts["t"] + E
                                 and (ok_line(m["warn"]) and "line 1:" in m["warn"]["text"] if cid == "q_3" else True))
    v["timecodes_not_clipped"] = all(t["spare"] >= 0 for t in m["times"])
    v["parts_inside_row"] = all(p["t"] >= inner["t"] - E and p["b"] <= inner["b"] + E and p["l"] >= inner["l"] - E and p["r"] <= inner["r"] + E
                                for p in m["parts"].values())
    return v


def main() -> int:
    from PIL import Image
    from playwright.sync_api import sync_playwright
    from processors import FFMPEG
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_caprows_"))
    black = tmp / "black.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=1280x720:r=30:d=8", "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(black)], check=True)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    results = {"console_errors": [], "checks": {}, "notes": {}}
    chk, notes = results["checks"], results["notes"]
    shots = {}
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hdr = register(page, "rowan")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Caption rows", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(black)])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 1", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=240000)
            mid = page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"][0]["id"]
            s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": "Rows"}).json()
            sid, tl = s["sequence"]["id"], s["timeline"]
            for t in tl["tracks"]:
                if t["id"] == "t_v1":
                    t["items"] = [{"id": "c_k", "media_id": mid, "link": None, "start_us": 0, "in_us": 0, "out_us": 8 * S, "speed": 1}]
                if t["kind"] == "caption":
                    t["cues"] = [{"id": "q_1", "start_us": 0, "end_us": 2 * S, "text": "Hello there"},
                                 {"id": "q_2", "start_us": 2 * S, "end_us": 4 * S, "text": "Moved on its own", "pos": {"x": 0.3, "y": 0.4}},
                                 {"id": "q_3", "start_us": 4 * S, "end_us": 5 * S,
                                  "text": "This caption line is far too long for the limit of characters\nand a second line"},
                                 {"id": "q_4", "start_us": 6 * S, "end_us": 7 * S, "text": "Last"}]
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": tl, "reason": "manual"})
            assert r.ok, r.text()[:400]

            def open_at(w, h):
                page.set_viewport_size({"width": w, "height": h})
                page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
                page.wait_for_selector(".tl-cue", timeout=30000)
                page.get_by_role("tab", name="Captions").click()
                page.wait_for_selector("[data-cue-row=q_1]")
                page.wait_for_function("() => document.fonts.status === 'loaded'")
                page.wait_for_timeout(400)

            def show(cid):
                page.evaluate("(id) => document.querySelector(`[data-cue-row=${id}]`).scrollIntoView({ block: 'center' })", cid)
                page.mouse.move(2, 2); page.wait_for_timeout(250)

            per = {}
            for w, h in WIDTHS:
                open_at(w, h)
                key = f"{w}x{h}"
                per[key] = {}
                shots[key] = []
                for cid in ("q_1", "q_2", "q_3"):
                    show(cid)
                    m = page.evaluate(MEASURE, cid)
                    per[key][cid] = {"verdicts": judge(m, cid, w), "contentW": round(m["contentW"], 1),
                                     "buttons": [(b["name"], b["text"], round(b["box"]["w"], 1), b["icon"]) for b in m["btns"]],
                                     "time_spare": [round(t["spare"], 1) for t in m["times"]],
                                     "digit_probe_spare": [round(t["spareProbe"], 1) for t in m["times"]], "digit_probe_text": m["times"][0]["probeText"],
                                     "digit_w": m["times"][0]["digitW"],
                                     "meta": [round(m["meta"]["box"]["h"], 1), m["meta"]["text"]], "warn": [round(m["warn"]["box"]["h"], 1), m["warn"]["text"]]}
                    shots[key].append(Image.open(io.BytesIO(page.locator(f"[data-cue-row={cid}]").screenshot())).convert("RGB"))
                if (w, h) in ((1100, 800), (1280, 800)):
                    # No jump while editing: type a long two-line text into q_1 (warnings appear), then commit it.
                    show("q_1")
                    before = page.evaluate(MEASURE, "q_1")
                    ta = page.locator("[data-cue-row=q_1] textarea")
                    ta.click(); ta.press("End")
                    ta.type(" and much more text so that this line goes past the limit", delay=0)
                    ta.press("Shift+Enter"); ta.type("second", delay=0)
                    page.wait_for_timeout(250)
                    typing = page.evaluate(MEASURE, "q_1")
                    page.locator("[data-cue-row=q_1] .cue-num").focus(); page.wait_for_timeout(600)
                    after = page.evaluate(MEASURE, "q_1")
                    # Relative to the row's own box: selecting the row may scroll the list, which moves the whole row.
                    def same(a, b):
                        origin = {"l": "l", "r": "l", "t": "t", "b": "t"}   # x edges from the row's left, y edges from its top
                        return all(abs((a["parts"][k][e] - a["row"][origin[e]]) - (b["parts"][k][e] - b["row"][origin[e]])) <= 0.5
                                   for k in a["parts"] for e in origin)
                    per[key]["edit"] = {"warn_while_typing": typing["warn"]["text"], "meta_while_typing": typing["meta"]["text"],
                                        "no_jump_typing": same(before, typing), "no_jump_commit": same(before, after),
                                        "row_moved_by_scroll": round(after["row"]["t"] - before["row"]["t"], 1),
                                        "committed_text": page.locator("[data-cue-row=q_1] textarea").input_value()}
                    # Put q_1 back for the next width (after the edit's autosave).
                    page.wait_for_function("() => !/unsaved|saving/i.test(document.querySelector('.save-state')?.textContent || '')", timeout=15000)
                    page.wait_for_timeout(500)
                    page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                     data={"base_revision": page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["sequence"]["revision"],
                                           "timeline": {**tl, "tracks": tl["tracks"]}, "reason": "manual"})
            # Real timecodes at the four-hour boundary, at the default 30 fps and at 240 fps (the highest rate the
            # timeline accepts; time.ts shows three frame digits above 99 fps). A caption q_5 is added at the end of
            # the timeline, in two variants (a cue's end may be exactly 4 h; its start is at least 0.2 s earlier):
            #   last_frame: ends on the last frame before 4 h, e.g. 3:59:59:29 / 3:59:59:239
            #   four_hours: ends at 4 h exactly, 4:00:00:00 / 4:00:00:000
            #   widest_valid: ends on the valid timecode below 4 h that is widest in the field's font, found from
            #     the font's measured digit widths (hours 0-3, minutes and seconds 00-59, every frame 0..n-1)
            # Its start is the latest frame that keeps the cue at least 0.2 s long (a high frame number).
            # At every width, both time fields of q_5 must show exactly the expected text and fit it.
            def tc(frame, n):
                secs, ff = divmod(frame, n)
                return f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}:{ff:0{3 if n > 99 else 2}d}"
            four_h = 4 * 3600
            bound = {}
            for n in (30, 240):
                dw = per["1100x800"]["q_1"]["digit_w"]
                W = lambda txt: sum(dw[ch] for ch in txt)
                h_best = max("0123", key=W)
                mm_best = max((f"{x:02d}" for x in range(60)), key=W)
                ff_best = max(range(n), key=lambda f: W(f"{f:0{3 if n > 99 else 2}d}"))
                widest_f = (int(h_best) * 3600 + int(mm_best) * 60 + int(mm_best)) * n + ff_best
                for variant in ("last_frame", "four_hours", "widest_valid"):
                    end_f = widest_f if variant == "widest_valid" else four_h * n - (1 if variant == "last_frame" else 0)
                    start_f = end_f - (-(-n // 5)) - 1          # ceil(0.2 s in frames) + 1 frame
                    us = lambda f: round(f * S / n)            # frameOf rounds to the nearest frame
                    doc = json.loads(json.dumps(tl))
                    doc["settings"]["fps"] = {"num": n, "den": 1}
                    for t in doc["tracks"]:
                        if t["kind"] == "caption":
                            t["cues"].append({"id": "q_5", "start_us": us(start_f), "end_us": min(us(end_f), four_h * S),
                                              "text": "At the end"})
                    rev = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["sequence"]["revision"]
                    r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                         data={"base_revision": rev, "timeline": doc, "reason": "manual"})
                    assert r.ok, r.text()[:400]
                    want = [tc(start_f, n), tc(end_f, n)]
                    for w, h in WIDTHS:
                        open_at(w, h)
                        show("q_5")
                        m = page.evaluate(MEASURE, "q_5")
                        bound[f"{n}fps {variant} {w}x{h}"] = {
                            "expected": want, "shown": [t["value"] for t in m["times"]],
                            "spare": [round(t["spare"], 1) for t in m["times"]],
                            "digit_probe_text": m["times"][0]["probeText"], "digit_probe_spare": [round(t["spareProbe"], 1) for t in m["times"]],
                            "ok": [t["value"] for t in m["times"]] == want and all(t["spare"] >= 0 for t in m["times"]),
                            "probe_ok": all(t["spareProbe"] >= 0 for t in m["times"])}
            notes["boundary_timecodes"] = bound
            notes["per_width"] = per
            names = sorted({k for wv in per.values() for c, r in wv.items() if c != "edit" for k in r["verdicts"]})
            for n in names:
                chk[f"{n}_at_5_widths_3_rows"] = all(per[k][c]["verdicts"][n] for k in per for c in ("q_1", "q_2", "q_3"))
            chk["icons_dropped_only_at_narrow_breakpoint_with_default_position"] = (
                not any(b[3] for b in per["1100x800"]["q_2"]["buttons"][:3])
                and all(b[3] for k in per for c in ("q_1", "q_3") for b in per[k][c]["buttons"])
                and all(b[3] for k in per if k != "1100x800" for b in per[k]["q_2"]["buttons"]))
            chk["merge_visible_text_short_in_narrow_rows"] = all(
                next(b for b in per[k][c]["buttons"] if b[0] == "Merge with next")[1] == "Merge" for k in per for c in ("q_1", "q_2", "q_3"))
            chk["warnings_shown_for_two_line_caption"] = all("(+" in per[k]["q_3"]["warn"][1] and "Line 2:" in per[k]["q_3"]["meta"][1] for k in per)
            ed = [per[k]["edit"] for k in ("1100x800", "1280x800")]
            chk["row_does_not_jump_while_editing"] = all(
                e["no_jump_typing"] and e["no_jump_commit"] and e["warn_while_typing"] and "Line 2:" in e["meta_while_typing"]
                and e["committed_text"].endswith("second") for e in ed)
            chk["boundary_timecodes_shown_and_fit_30fps"] = all(v["ok"] for k, v in bound.items() if k.startswith("30fps"))
            chk["boundary_timecodes_shown_and_fit_240fps_three_frame_digits"] = all(
                v["ok"] and len(v["shown"][1].split(":")[3]) == 3 for k, v in bound.items() if k.startswith("240fps"))
            chk["no_console_errors"] = not results["console_errors"]
            browser.close()
        # Contact sheet: one column per width, the three rows stacked.
        cols = [(k, shots[k]) for k in shots]
        cw = max(im.width for _, ims in cols for im in ims) + 20
        chh = max(sum(im.height for im in ims) + 10 * (len(ims) + 1) for _, ims in cols)
        sheet = Image.new("RGB", (cw * len(cols) + 10, chh + 10), (11, 13, 18))
        for i, (_, ims) in enumerate(cols):
            y = 10
            for im in ims:
                sheet.paste(im, (10 + i * cw, y)); y += im.height + 10
        sheet.save(OUT / "108-m6-caption-rows-responsive.png")
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            server.kill()
    (OUT / "e2e-m6-caption-rows-results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{sum(1 for v in chk.values() if v)}/{len(chk)}  console errors: {len(results['console_errors'])}")
    return 0 if chk and all(chk.values()) and not results["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
