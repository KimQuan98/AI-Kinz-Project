"""
Phase 3 M6 S2 UX review 2: captions at low zoom (browser check).

Every caption must stay visible and selectable at any zoom, and one caption's resize handles must never take another
caption's body press. Three caption-only sequences of 30 minutes, 1 hour and 3 hours are opened at Zoom to fit
(about 0.6, 0.3 and 0.1 px per second); the 3-hour one is also shown at exactly 0.1, 0.3 and 0.6 px/s. Each holds
touching 0.2 s and 1 s trios, a run of 60 touching 2 s captions (like an imported subtitle file), a 0.2 s caption
touching a 20 s one on either side, and an isolated 0.2 s caption.

Checks, at every zoom:
  - every caption is drawn exactly once: on its own, or inside one caption group;
  - no body or group is narrower than 2 px; each body stays inside its box; no two bodies or groups overlap;
  - the centre of every body and group hits that body or group (never a handle, never a neighbour);
  - each box starts within 4 px of its first caption's true position;
  - with a narrow caption selected and hovered, no active handle overlaps any other body or group.
Interaction (30-minute sequence at fit zoom):
  - pressing a group zooms in around it (no edit, no revision) until the wanted caption is drawn on its own,
    then pressing it selects it; Enter on a focused group zooms in and moves focus to its first caption;
  - body drag, start/end trim of a narrow caption, box selection over groups, playhead drag on the lane and
    Alt+drag over a group (moves the playhead, no zoom) still work; the saved timeline matches the expected values.

Usage:
  .venv\\Scripts\\python tests\\e2e\\phase3_m6_caption_lowzoom.py            (writes screenshots 67, 68 "after" + results)
  .venv\\Scripts\\python tests\\e2e\\phase3_m6_caption_lowzoom.py --before   (geometry + "before" screenshots only)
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
PORT = 5071
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
MIN_PX = 2           # the smallest body: its two 1 px borders
FLOOR_PX = 4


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


def cue(cid, a, b, text=None):
    return {"id": "q_" + cid, "start_us": round(a * S), "end_us": round(b * S), "text": text or cid.upper()}


def cue_set(total_s):
    """Every time is a multiple of 0.2 s, so it is on the 30 fps frame grid."""
    cues = [cue(f"z{i}", 100 + 0.2 * (i - 1), 100 + 0.2 * i) for i in (1, 2, 3)]            # touching 0.2 s trio
    cues += [cue(f"o{i}", 199 + i, 200 + i) for i in (1, 2, 3)]                             # touching 1 s trio
    cues += [cue(f"r{i:03d}", 400 + 2 * i, 402 + 2 * i) for i in range(60)]                 # 60 touching 2 s cues
    cues += [cue("m1", 700, 700.2), cue("m2", 700.2, 720.2),                               # 0.2 s before a 20 s cue
             cue("m3", 760, 780), cue("m4", 780, 780.2),                                   # 0.2 s after a 20 s cue
             cue("i1", 900, 900.2),                                                        # isolated 0.2 s
             cue("end", total_s - 1, total_s)]
    return cues


GEOM_JS = """() => {
  const lane = document.querySelector('.tl-lane.caption'), L = lane.getBoundingClientRect().left
  const els = [...lane.querySelectorAll('[data-cue-wrap], [data-cue-cluster]')]
  const boxes = els.map((el) => {
    const single = el.matches('[data-cue-wrap]')
    const body = single ? el.querySelector('.tl-cue') : el
    const r = body.getBoundingClientRect(), w = el.getBoundingClientRect()
    const hit = document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2)
    const owner = hit?.closest('[data-cue-wrap], [data-cue-cluster]')
    return { ids: single ? [el.dataset.cueWrap] : el.dataset.cueCluster.split(' '), kind: single ? 'cue' : 'group',
             l: r.left - L, r: r.right - L, wl: w.left - L, wr: w.right - L,
             centre_hit: owner === el && !hit.closest('.cue-handle') }
  })
  const overlaps = []
  const bodies = [...lane.querySelectorAll('.tl-cue[data-cue], [data-cue-cluster]')]
  for (const h of lane.querySelectorAll('.cue-handle')) {
    if (getComputedStyle(h).pointerEvents === 'none') continue
    const r = h.getBoundingClientRect(), own = h.parentElement.dataset.cueWrap
    for (const b of bodies) {
      if (b.dataset.cue === own) continue
      const q = b.getBoundingClientRect()
      if (r.left < q.right - 0.01 && r.right > q.left + 0.01 && r.top < q.bottom - 0.01 && r.bottom > q.top + 0.01)
        overlaps.push(`${own}:${h.dataset.cueHandle} over ${b.dataset.cue ?? 'group'}`)
    }
  }
  return { boxes, overlaps }
}"""


def view_pps(page, sid):
    page.wait_for_timeout(500)                         # the view is saved 250 ms after a zoom
    return json.loads(page.evaluate(f"() => localStorage.getItem('aikinz.video.view.{sid}')"))["pps"]


def check_geometry(g, cues, pps):
    """The geometry rules above; returns (ok, problems)."""
    # Every caption that starts in the first 1000 px is in view at these zooms (rendering is virtualised, so a caption
    # far to the right may be absent); each must be drawn exactly once.
    start = {c["id"]: c["start_us"] for c in cues}
    want = sorted(c["id"] for c in cues if c["start_us"] / S * pps < 1000)
    got = [i for b in g["boxes"] for i in b["ids"]]
    probs = []
    missing, twice = sorted(set(want) - set(got)), sorted({i for i in got if got.count(i) > 1})
    if missing or twice:
        probs.append({"represented": {"missing": missing, "twice": twice}})
    for b in g["boxes"]:
        if b["wr"] - b["wl"] < MIN_PX - 0.01 or b["r"] - b["l"] < MIN_PX - 0.01:
            probs.append({"narrow": b["ids"][:3], "box": round(b["wr"] - b["wl"], 2), "body": round(b["r"] - b["l"], 2)})
        if b["l"] < b["wl"] - 0.5 or b["r"] > b["wr"] + 0.5:
            probs.append({"body_outside_box": b["ids"][:3], "body": [b["l"], b["r"]], "box": [b["wl"], b["wr"]]})
        if not b["centre_hit"]:
            probs.append({"centre_miss": b["ids"][:3]})
        true_l = start.get(b["ids"][0], 0) / S * pps
        if abs(b["wl"] - true_l) > FLOOR_PX + 0.5:
            probs.append({"position": b["ids"][:3], "drawn": b["wl"], "true": round(true_l, 2)})
    srt = sorted(g["boxes"], key=lambda b: b["l"])
    for a, b in zip(srt, srt[1:]):
        if b["l"] < a["r"] - 0.01:
            probs.append({"overlap": [a["ids"][:3], b["ids"][:3]], "at": [a["r"], b["l"]]})
    if g["overlaps"]:
        probs.append({"handle_over_body": g["overlaps"]})
    return not probs, probs


def kinds(probs):
    out = {}
    for p in probs:
        k = next(iter(p))
        out[k] = out.get(k, 0) + 1
    return out


def stats(g):
    groups = [b for b in g["boxes"] if b["kind"] == "group"]
    widths = [round(b["wr"] - b["wl"], 2) for b in g["boxes"]]
    return {"bodies": len(g["boxes"]) - len(groups), "groups": len(groups),
            "captions_in_groups": sum(len(b["ids"]) for b in groups), "min_width": min(widths) if widths else None,
            "zero_width": sum(1 for w in widths if w < 0.5)}


def enlarge(src, dst, box, scale=5):
    from PIL import Image
    im = Image.open(src).crop(box)
    im.resize((im.width * scale, im.height * scale), Image.NEAREST).save(dst)


def main() -> int:
    before = "--before" in sys.argv
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_m6lz_"))
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"mode": "before" if before else "after", "console_errors": [], "checks": {}, "notes": {}}
    chk, notes = results["checks"], results["notes"]
    tag = "before" if before else "after"
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hdr = register(page, "lowzoom")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Low zoom", "kind": "video"}).json()["project"]["id"]
            seqs = {}
            for label, total in (("30 min", 1800), ("1 h", 3600), ("3 h", 10800)):
                s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": f"Captions {label}"}).json()
                tl = s["timeline"]
                cap = next((t for t in tl["tracks"] if t["kind"] == "caption"), None)
                if cap is None:
                    cap = {"id": "t_c1", "kind": "caption", "name": "Captions", "language": "en", "hidden": False, "locked": False,
                           "style": {}, "cues": []}
                    tl["tracks"].append(cap)
                cap["cues"] = cue_set(total)
                r = page.request.put(f"{BASE}/api/v2/sequences/{s['sequence']['id']}/timeline", headers=hdr,
                                     data={"base_revision": 1, "timeline": tl, "reason": "manual"})
                assert r.ok, r.text()[:400]
                seqs[label] = (s["sequence"]["id"], total)

            def open_seq(sid, pps=None):
                if pps is not None:
                    page.evaluate(f"() => localStorage.setItem('aikinz.video.view.{sid}', JSON.stringify({{ pps: {pps}, scrollLeft: 0, scrollTop: 0 }}))")
                page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
                page.wait_for_selector(".tl-lane.caption")
                if pps is None:
                    page.get_by_role("button", name="Zoom to fit").click()
                page.wait_for_timeout(700)
                return view_pps(page, sid)

            def saved(sid):
                t = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()
                cap = next(x for x in t["timeline"]["tracks"] if x["kind"] == "caption")
                return {c["id"]: (c["start_us"], c["end_us"]) for c in cap["cues"]}, t["sequence"].get("revision")

            def lane_shot(name, width=760):
                lane = page.locator(".tl-lane.caption").bounding_box()
                path = OUT / name
                page.screenshot(path=str(path), clip={"x": 0, "y": lane["y"] - 30, "width": 1600, "height": lane["height"] + 40})
                return lane

            # ── geometry at fit zoom (30 min, 1 h, 3 h) and at exactly 0.1 / 0.3 / 0.6 px/s ──
            geo = {}
            for label, (sid, total) in seqs.items():
                pps = open_seq(sid)
                g = page.evaluate(GEOM_JS)
                ok, probs = check_geometry(g, cue_set(total), pps)
                geo[f"fit {label}"] = {"pps": round(pps, 4), "ok": ok, "stats": stats(g), "problems": probs[:12], "n_problems": len(probs), "problem_kinds": kinds(probs)}
                if label in ("30 min", "3 h"):
                    lane = lane_shot(f"tmp-lane-{tag}.png")
                    n = "67" if label == "30 min" else "68"
                    x0 = int(page.evaluate("() => document.querySelector('.tl-lane.caption').getBoundingClientRect().left"))
                    span = int(1000 * pps) + 24                                   # the groups lie in the first 1000 s
                    enlarge(OUT / f"tmp-lane-{tag}.png", OUT / f"{n}-m6-caption-lowzoom-{label.replace(' ', '')}-{tag}.png",
                            (max(0, x0 - 4), 20, min(1600, x0 + max(span, 120)), int(lane["height"]) + 40), scale=5 if label == "3 h" else 2)
                    (OUT / f"tmp-lane-{tag}.png").unlink()
            sid3, total3 = seqs["3 h"]
            for pps in (0.1, 0.3, 0.6):
                got = open_seq(sid3, pps)
                g = page.evaluate(GEOM_JS)
                ok, probs = check_geometry(g, cue_set(total3), got)
                geo[f"{pps} px/s"] = {"pps": got, "ok": ok, "stats": stats(g), "problems": probs[:12], "n_problems": len(probs), "problem_kinds": kinds(probs)}
            notes["geometry"] = geo
            chk["fit_30min_1h_3h_every_caption_visible_no_overlap"] = all(geo[f"fit {k}"]["ok"] for k in seqs)
            chk["fixed_0.1_0.3_0.6_every_caption_visible_no_overlap"] = all(geo[f"{p} px/s"]["ok"] for p in (0.1, 0.3, 0.6))
            chk["fit_zooms_are_low"] = (abs(geo["fit 30 min"]["pps"] - 0.6) < 0.1 and abs(geo["fit 1 h"]["pps"] - 0.3) < 0.05
                                        and abs(geo["fit 3 h"]["pps"] - 0.1) < 0.02)
            if before:
                return finish(results, before, server, browser)

            # ── interaction on the 30-minute sequence at fit zoom ──
            sid, total = seqs["30 min"]
            # Edge snapping off: at fit zoom its 8 px reach is ~13 s, so each expected value would depend on it. The
            # frame grid and the neighbour clamp still apply.
            page.evaluate("() => localStorage.setItem('aikinz.video.snap', '0')")
            pps0 = open_seq(sid)
            cues0, rev0 = saved(sid)

            # 1. Every target caption becomes selectable: press its group (zooms in) until it is drawn on its own, then press it.
            def select_via_groups(cid, limit=8):
                presses, ppss = 0, [view_pps(page, sid)]
                for _ in range(limit):
                    single = page.locator(f".tl-cue[data-cue={cid}]")
                    if single.count():
                        single.scroll_into_view_if_needed()
                        b = single.bounding_box()
                        page.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2); page.wait_for_timeout(250)
                        return {"group_presses": presses, "pps": ppss, "width": b["width"],
                                "selected": single.get_attribute("aria-pressed") == "true"}
                    grp = page.locator(f"[data-cue-cluster~={cid}]")
                    if not grp.count():
                        return {"error": "not drawn", "group_presses": presses}
                    grp.scroll_into_view_if_needed()
                    b = grp.bounding_box()
                    page.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2); presses += 1
                    ppss.append(view_pps(page, sid))
                return {"error": "still grouped", "group_presses": presses, "pps": ppss}

            sel = {}
            for cid in ("q_z2", "q_o2", "q_r030", "q_m1", "q_m4"):
                page.get_by_role("button", name="Zoom to fit").click(); page.wait_for_timeout(500)
                sel[cid] = select_via_groups(cid)
            notes["select_via_groups"] = sel
            cues1, rev1 = saved(sid)
            chk["every_target_selectable_group_press_zooms_in"] = (
                all(v.get("selected") for v in sel.values()) and any(v["group_presses"] for v in sel.values())
                and all(all(b > a for a, b in zip(v["pps"], v["pps"][1:])) for v in sel.values()))
            chk["group_press_is_a_view_action_no_edit"] = cues1 == cues0 and rev1 == rev0

            # 2. Keyboard: Enter on a focused group zooms in and focuses its first caption.
            page.get_by_role("button", name="Zoom to fit").click(); page.wait_for_timeout(500)
            grp = page.locator("[data-cue-cluster~=q_z2]")
            kb = {"group_before": grp.count()}
            if grp.count():
                first = grp.get_attribute("data-cue-cluster").split(" ")[0]
                active = "() => document.activeElement?.dataset.cue ?? document.activeElement?.dataset.cueCluster ?? null"
                grp.focus(); kb["label"] = grp.get_attribute("aria-label")
                page.keyboard.press("Control+ArrowRight"); page.wait_for_timeout(300)   # focus moves on past the whole group
                kb["after_ctrl_right"] = page.evaluate(active)
                page.keyboard.press("Control+ArrowLeft"); page.wait_for_timeout(300)    # and back to it
                kb["after_ctrl_left"] = page.evaluate(active)
                grp.focus()
                p_before = view_pps(page, sid)
                page.keyboard.press("Enter"); page.wait_for_timeout(600)
                kb.update(pps=[p_before, view_pps(page, sid)], focused=page.evaluate(
                    "() => document.activeElement?.dataset.cue ?? document.activeElement?.dataset.cueCluster ?? null"), first=first)
            notes["keyboard_group"] = kb
            chk["ctrl_arrows_move_focus_from_and_to_a_group"] = (
                kb.get("after_ctrl_right") is not None and "q_o1" in kb["after_ctrl_right"].split(" ")
                and kb.get("after_ctrl_left") is not None and "q_z1" in kb["after_ctrl_left"].split(" "))
            chk["enter_on_group_zooms_in_and_focuses_first_caption"] = (
                kb["group_before"] == 1 and kb["pps"][1] > kb["pps"][0] and kb["focused"] is not None and kb["focused"].split(" ")[0] == kb["first"]
                and "captions" in kb["label"] and "zoom in" in kb["label"].lower())

            # 3. Body drag of the isolated 0.2 s caption at fit zoom (drawn 4 px, the floor into free space): +20 px.
            page.get_by_role("button", name="Zoom to fit").click(); page.wait_for_timeout(500)
            pps = view_pps(page, sid)
            b = page.locator(".tl-cue[data-cue=q_i1]").bounding_box()
            page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2); page.mouse.down()
            for k in range(1, 9):
                page.mouse.move(b["x"] + b["width"] / 2 + 20 * k / 8, b["y"] + b["height"] / 2); page.wait_for_timeout(30)
            page.mouse.up(); page.wait_for_timeout(2200)
            page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
            cues2, _ = saved(sid)
            frame = S / 30
            tol = S / pps + frame
            i1 = cues2["q_i1"]
            notes["drag_i1"] = {"pps": pps, "box": b, "before": cues0["q_i1"], "after": i1, "expected_start": 900 * S + 20 / pps * S}
            on_grid = lambda t: -(-round(t * 30 / S) * S // 30) == t           # a frame time, rounded up to a whole µs (timeOf)
            chk["low_zoom_body_drag_moves_keeping_duration"] = (
                abs(i1[0] - (900 * S + 20 / pps * S)) <= tol and i1[1] - i1[0] == 200_000 and on_grid(i1[0]))
            chk["low_zoom_body_drag_neighbours_unchanged"] = all(cues2[k] == cues0[k] for k in cues0 if k != "q_i1")

            # 4. Trim the 20 s caption m2 (narrow at this zoom: tabs below its body): end tab −5 px, start tab +3 px.
            b = page.locator(".tl-cue[data-cue=q_m2]").bounding_box()
            page.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2); page.wait_for_timeout(250)
            page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
            g_sel = page.evaluate(GEOM_JS)
            ok_sel, probs_sel = check_geometry(g_sel, [{"id": k, "start_us": v[0], "end_us": v[1]} for k, v in cues2.items()], pps)

            def tab_drag(cid, edge, dx):
                hb = page.locator(f"[data-cue-wrap={cid}] .cue-handle.{edge}").bounding_box()
                x, y = hb["x"] + hb["width"] / 2, hb["y"] + hb["height"] / 2
                page.mouse.move(x, y); page.mouse.down()
                for k in range(1, 9):
                    page.mouse.move(x + dx * k / 8, y); page.wait_for_timeout(30)
                page.mouse.up(); page.wait_for_timeout(2200)
                page.wait_for_function("() => document.querySelector('.save-state')?.textContent.includes('Saved')", timeout=15000)
                return saved(sid)[0]

            narrow = page.locator("[data-cue-wrap=q_m2]").get_attribute("class")
            notes["trim_m2_start"] = {"box": b, "class": narrow, "m2": cues2["q_m2"]}
            cues3 = tab_drag("q_m2", "r", -5)
            notes["trim_m2_start"]["after_end"] = cues3["q_m2"]
            notes["trim_m2_start"]["drawn"] = page.evaluate("""() => [...document.querySelectorAll('.tl-lane.caption [data-cue-wrap], .tl-lane.caption [data-cue-cluster]')]
              .filter((e) => (e.dataset.cueWrap ?? e.dataset.cueCluster).match(/q_m/)).map((e) => [e.dataset.cueWrap ?? e.dataset.cueCluster, e.className, e.style.left, e.style.width])""")
            cues4 = tab_drag("q_m2", "l", 3)
            notes["trim_m2"] = {"class": narrow, "after_end": cues3["q_m2"], "after_start": cues4["q_m2"], "pps": pps,
                                "selected_geometry_problems": probs_sel[:6]}
            chk["low_zoom_selected_narrow_caption_handles_over_no_body"] = ok_sel and "narrow" in narrow
            chk["low_zoom_trim_end_and_start"] = (
                cues3["q_m2"][0] == cues2["q_m2"][0] and abs(cues3["q_m2"][1] - (cues2["q_m2"][1] - 5 / pps * S)) <= tol
                and cues4["q_m2"][1] == cues3["q_m2"][1] and abs(cues4["q_m2"][0] - (cues3["q_m2"][0] + 3 / pps * S)) <= tol
                and all(cues4[k] == cues2[k] for k in cues2 if k != "q_m2"))

            # 5. Box selection over groups: Shift+drag along the lane's empty top strip from 95 s to 210 s selects the two trios.
            page.keyboard.press("Escape"); page.wait_for_timeout(100)
            lane = page.locator(".tl-lane.caption").bounding_box()
            y = lane["y"] + 4
            page.keyboard.down("Shift")
            page.mouse.move(lane["x"] + 95 * pps, y); page.mouse.down()
            for k in range(1, 9):
                page.mouse.move(lane["x"] + (95 + (210 - 95) * k / 8) * pps, y); page.wait_for_timeout(30)
            page.mouse.up(); page.keyboard.up("Shift"); page.wait_for_timeout(300)
            selected = page.evaluate("""() => {
              const out = []
              for (const el of document.querySelectorAll('.tl-lane.caption .tl-cue[aria-pressed=true]')) out.push(el.dataset.cue)
              for (const g of document.querySelectorAll('.tl-lane.caption [data-cue-cluster]'))
                out.push(...(g.dataset.selected ?? '').split(' ').filter(Boolean))
              return out.sort() }""")
            notes["box_selection"] = selected
            chk["low_zoom_box_selection_includes_grouped_captions"] = selected == sorted(["q_z1", "q_z2", "q_z3", "q_o1", "q_o2", "q_o3"])

            # 6. Playhead: a plain drag on the empty strip moves it; Alt+drag over a group moves it without zooming.
            def playhead_s():
                return page.evaluate("""() => { const p = document.querySelector('.tl-playhead').getBoundingClientRect()
                  const l = document.querySelector('.tl-lane.caption').getBoundingClientRect(); return (p.left - l.left) }""") / pps
            page.mouse.move(lane["x"] + 300 * pps, y); page.mouse.down()
            for k in range(1, 9):
                page.mouse.move(lane["x"] + (300 + 50 * k / 8) * pps, y); page.wait_for_timeout(30)
            page.mouse.up(); page.wait_for_timeout(200)
            ph1 = playhead_s()
            gb = page.locator("[data-cue-cluster~=q_r030]").bounding_box()
            p_before = view_pps(page, sid)
            page.keyboard.down("Alt")
            page.mouse.move(gb["x"] + gb["width"] / 2, gb["y"] + gb["height"] / 2); page.mouse.down()
            for k in range(1, 9):
                page.mouse.move(gb["x"] + gb["width"] / 2 + 30 * k / 8, gb["y"] + gb["height"] / 2); page.wait_for_timeout(30)
            page.mouse.up(); page.keyboard.up("Alt"); page.wait_for_timeout(300)
            ph2 = playhead_s()
            want2 = (gb["x"] + gb["width"] / 2 + 30 - lane["x"]) / pps
            notes["playhead"] = {"lane_drag_s": ph1, "alt_drag_s": ph2, "alt_expected_s": want2, "pps": [p_before, view_pps(page, sid)]}
            chk["low_zoom_playhead_lane_drag"] = abs(ph1 - 350) <= 2 / pps
            chk["low_zoom_alt_drag_over_group_moves_playhead_no_zoom"] = abs(ph2 - want2) <= 2 / pps and notes["playhead"]["pps"][0] == notes["playhead"]["pps"][1]

            # 7. Saved timeline: only i1 and m2 changed, to the expected values, on the frame grid.
            final, _ = saved(sid)
            notes["final"] = {k: final[k] for k in ("q_i1", "q_m2")}
            chk["low_zoom_saved_timeline_as_expected"] = (
                all(final[k] == cues0[k] for k in cues0 if k not in ("q_i1", "q_m2"))
                and all(on_grid(t) for k in ("q_i1", "q_m2") for t in final[k]))

            # After-zoom screenshot: one press on the 0.2 s trio's group (selection cleared first).
            page.get_by_role("button", name="Zoom to fit").click(); page.wait_for_timeout(500)
            page.keyboard.press("Escape"); page.wait_for_timeout(200)
            g = page.locator("[data-cue-cluster~=q_z2]")
            if g.count():
                bb = g.bounding_box(); page.mouse.click(bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2); page.wait_for_timeout(600)
                lane = page.locator(".tl-lane.caption").bounding_box()
                page.screenshot(path=str(OUT / "69-m6-caption-group-zoomed-in.png"),
                                clip={"x": 0, "y": lane["y"] - 30, "width": 1600, "height": lane["height"] + 40})
            return finish(results, before, server, browser)
    except Exception as e:  # noqa: BLE001
        results["error"] = repr(e)
        print("ERROR", repr(e))
        return finish(results, before, server, None)


def finish(results, before, server, browser):
    try:
        if browser:
            browser.close()
    except Exception:  # noqa: BLE001
        pass
    server.terminate()
    name = "e2e-m6-lowzoom-before.json" if before else "e2e-m6-lowzoom-results.json"
    (OUT / name).write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    for k, v in results["checks"].items():
        print("PASS" if v else "FAIL", k)
    for k, v in results["notes"].get("geometry", {}).items():
        print(f"  {k}: pps {v['pps']}  {v['stats']}  problems {v['n_problems']} {v['problem_kinds']}")
    print(f"{sum(map(bool, results['checks'].values()))}/{len(results['checks'])}  console errors: {len(results['console_errors'])}")
    bad = results.get("error") or results["console_errors"] or not all(results["checks"].values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
