"""
Clip moving and reordering on the timeline (owner request after M6 S4), in a real Edge browser with real
pointer events (page.mouse: pointerdown / pointermove / pointerup), the real server and autosave.
Not part of pytest. No speech-to-text engine is needed.

  A. Ordinary move: two clips on Video 1; Clip 2 is dragged by the middle of its body into the empty
     space before it. The clip follows the pointer during the drag, the drop changes the document, the
     autosave stores it, and after a reload it is still there. Its duration and source in/out are kept.
  B. Insert / reorder: Clip 1 (talk.mp4, picture linked to its sound on Dialogue) 0–10 s, Clip 2 (b-roll)
     10–16 s. Clip 2 dropped at 0 s: during the drag an insertion line and "Insert before “talk.mp4” …"
     are shown and the preview has Clip 1 (and its sound) moved later; after the drop Clip 2 is at 0 and
     Clip 1 with its sound at 6 s, nothing deleted or shortened. Undo restores, Redo repeats, saved,
     reload keeps it.
  C. Linked clip: the talk clip (picture + sound) dragged back before the b-roll: both parts move together.
  D. Refusals with a reason that stays after the release: the sound track locked, so the clips that would
     have to move later cannot (the clip's outline is shown where the pointer is, red); a clip on a locked
     track; nothing changes, no revision.
  E. Another track: a clip dragged down onto a new video track and released there is committed (the
     clip's element is replaced when it changes track; the drag must still finish).
  F. Narrow clips at low zoom: 0.3 s clips, 12 px and then 8 px wide; pressing the middle moves them (it
     used to trim: the 7 px trim zones covered the whole clip); their length is unchanged.
  G. Read-only Auto Edit preview ("Show result"): dragging a clip says why it cannot move; nothing changes.
  H. No edit without a change (review after 6ec8554): a clip dragged onto its neighbour (insert preview)
     and back, or into free space and back, and released where it started; a drag cancelled
     (pointercancel). Each time: the same timeline, the same revision, no request that writes, Undo still
     unavailable, no notice. Then one real move: exactly one new revision, and Undo available.

Writes screenshots 89–92, 97 and e2e-m6-clip-move-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m6_clip_move.py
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
PORT = 5077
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


def make_media(tmp: Path) -> dict:
    from processors import FFMPEG

    def ff(*a):
        subprocess.run([FFMPEG, "-v", "error", "-y", *a], check=True)
    out = {"talk": tmp / "talk.mp4", "broll": tmp / "broll.mp4"}
    ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=10", "-f", "lavfi", "-i", "sine=frequency=330:duration=10",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out["talk"]))
    ff("-f", "lavfi", "-i", "smptehdbars=s=640x360:r=30:d=6", "-c:v", "libx264", "-preset", "ultrafast",
       "-pix_fmt", "yuv420p", str(out["broll"]))
    return out


def item(iid, mid, start, a, b, link=None):
    return {"id": iid, "media_id": mid, "link": link, "start_us": int(round(start * S)), "in_us": int(round(a * S)),
            "out_us": int(round(b * S)), "speed": 1}


def main() -> int:
    import videolib
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_clipmove_"))
    files = make_media(tmp)
    files["long_silence"] = videolib.build("long_silence", tmp)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    env.pop("AIKINZ_AUTO_PREPARE", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}, "notes": {}}
    chk, notes = results["checks"], results["notes"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            hdr = register(page, "rosa")
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr, data={"name": "Clips", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(p) for p in files.values()])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 3", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=240000)
            media = {m["filename"].rsplit(".", 1)[0]: m["id"] for m in page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"]}
            TALK, BROLL, LONG = media["talk"], media["broll"], media["long_silence"]

            def make_seq(name, tracks):
                s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr, data={"name": name}).json()
                tl = s["timeline"]
                for t in tl["tracks"]:
                    if t["id"] in tracks:
                        t["items"] = tracks[t["id"]]
                r = page.request.put(f"{BASE}/api/v2/sequences/{s['sequence']['id']}/timeline", headers=hdr,
                                     data={"base_revision": 1, "timeline": tl, "reason": "manual"})
                assert r.ok, r.text()[:400]
                return s["sequence"]["id"]

            def saved(sid):
                return page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()

            def items_of(doc, tid):
                return {i["id"]: i for t in doc["timeline"]["tracks"] if t["id"] == tid for i in t["items"]}

            def all_items(doc):
                return {i["id"]: (t["id"], i) for t in doc["timeline"]["tracks"] if t["kind"] != "caption" for i in t["items"]}

            def wait_saved(sid, pred, timeout=12):
                end = time.time() + timeout
                while time.time() < end:
                    d = saved(sid)
                    if pred(d):
                        return d
                    time.sleep(0.4)
                return saved(sid)

            def open_seq(sid):
                page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
                page.wait_for_selector(".tl-clip", timeout=30000)
                page.wait_for_timeout(500)

            def box(cid):
                return page.locator(f".tl-clip[data-clip={cid}]").bounding_box()

            def pps_of(cid, seconds):
                return box(cid)["width"] / seconds

            def drag(cid, dx, dy=0, steps=12, at=0.5, during=None):
                """Real pointer drag from a point of the clip (at: fraction of its width) by dx, dy pixels."""
                b = box(cid)
                x0, y0 = b["x"] + b["width"] * at, b["y"] + b["height"] / 2
                page.mouse.move(x0, y0)
                page.mouse.down()
                trail = []
                for k in range(1, steps + 1):
                    page.mouse.move(x0 + dx * k / steps, y0 + dy * k / steps)
                    page.wait_for_timeout(25)
                    bb = page.locator(f".tl-clip[data-clip={cid}]").bounding_box()
                    trail.append(round(bb["x"] - b["x"], 1) if bb else None)
                page.wait_for_timeout(150)
                seen = during() if during else None
                page.mouse.up()
                page.wait_for_timeout(250)
                return trail, seen

            def status_text():
                s = page.locator("[data-testid=tl-drag-status]")
                return s.inner_text() if s.count() else ""

            def notice_text():
                s = page.locator("[data-testid=tl-edit-notice]")
                return s.inner_text() if s.count() else ""

            # ── A. Ordinary move into empty space ──────────────────────────────────────────────
            sid_a = make_seq("Move", {"t_v1": [item("c_1", BROLL, 0, 0, 4), item("c_2", BROLL, 10, 1, 5)]})
            open_seq(sid_a)
            pps = pps_of("c_2", 4)
            rev0 = saved(sid_a)["sequence"]["revision"]
            trail, _ = drag("c_2", -4 * pps)                                      # 10 s → 6 s: free space
            follows = [t for t in trail if t is not None]
            chk["A_clip_follows_the_pointer"] = len(follows) >= 10 and follows[-1] < -3.5 * pps and all(
                b <= a + 0.5 for a, b in zip(follows, follows[1:]))
            d = wait_saved(sid_a, lambda d: items_of(d, "t_v1")["c_2"]["start_us"] != 10 * S)
            c2 = items_of(d, "t_v1")["c_2"]
            chk["A_moved_and_saved"] = c2["start_us"] == 6 * S and d["sequence"]["revision"] > rev0
            chk["A_duration_and_source_kept"] = (c2["in_us"], c2["out_us"], c2["speed"]) == (1 * S, 5 * S, 1)
            chk["A_no_notice_for_a_plain_move"] = notice_text() == ""
            page.screenshot(path=str(OUT / "89-m6-clip-moved-to-empty-space.png"))
            open_seq(sid_a)
            x_after = box("c_2")["x"] - box("c_1")["x"]
            chk["A_after_reload"] = abs(x_after - 6 * pps) < 2 and items_of(saved(sid_a), "t_v1")["c_2"]["start_us"] == 6 * S
            notes["A"] = {"pps": round(pps, 2), "trail_px": follows, "saved_start_us": c2["start_us"]}

            # ── B. Insert Clip 2 before Clip 1 ─────────────────────────────────────────────────
            sid_b = make_seq("Reorder", {"t_v1": [item("c_t", TALK, 0, 0, 10, "l_t"), item("c_b", BROLL, 10, 0, 6)],
                                         "t_a1": [item("c_ta", TALK, 0, 0, 10, "l_t")]})
            before = saved(sid_b)
            open_seq(sid_b)
            pps = pps_of("c_b", 6)

            def during_insert():
                return {"status": status_text(), "line": page.locator("[data-testid=tl-insert-line]").count(),
                        "talk_x": round(box("c_t")["x"] - box("c_b")["x"], 1),
                        "sound_x": round(box("c_ta")["x"] - box("c_b")["x"], 1),
                        "ghost": page.locator("[data-testid=tl-drag-ghost]").count()}
            b0 = box("c_b")
            page.mouse.move(b0["x"] + b0["width"] / 2, b0["y"] + b0["height"] / 2)
            page.mouse.down()
            for k in range(1, 15):
                page.mouse.move(b0["x"] + b0["width"] / 2 - 10 * pps * k / 14, b0["y"] + b0["height"] / 2)
                page.wait_for_timeout(25)
            page.wait_for_timeout(200)
            seen = during_insert()
            page.screenshot(path=str(OUT / "90-m6-clip-insert-preview.png"))
            page.mouse.up()
            page.wait_for_timeout(300)
            chk["B_insert_preview_line_and_text"] = (seen["line"] == 1 and seen["ghost"] == 0
                                                    and "Insert before “talk.mp4”" in seen["status"]
                                                    and "move 6.00 s later" in seen["status"]
                                                    and "Other tracks, captions and markers stay where they are." in seen["status"])
            chk["B_preview_shows_clip1_and_sound_moved_later"] = abs(seen["talk_x"] - 6 * pps) < 2 and abs(seen["sound_x"] - 6 * pps) < 2
            info = notice_text()
            chk["B_insert_reported_after_release"] = ("Insert before “talk.mp4”" in info and "Undo" in info
                                                     and "Other tracks, captions and markers stay where they are." in info)
            d = wait_saved(sid_b, lambda d: items_of(d, "t_v1")["c_b"]["start_us"] == 0)
            page.wait_for_timeout(2000)
            chk["B_insert_is_one_revision"] = saved(sid_b)["sequence"]["revision"] == before["sequence"]["revision"] + 1
            v, a = items_of(d, "t_v1"), items_of(d, "t_a1")
            chk["B_clip2_before_clip1_nothing_lost"] = (v["c_b"]["start_us"] == 0 and v["c_t"]["start_us"] == 6 * S
                                                       and a["c_ta"]["start_us"] == 6 * S and len(all_items(d)) == 3)

            def src(doc):
                return {k: (t, i["media_id"], i["in_us"], i["out_us"], i["speed"], i.get("link")) for k, (t, i) in all_items(doc).items()}
            chk["B_durations_sources_links_kept"] = src(d) == src(before)
            page.screenshot(path=str(OUT / "91-m6-clip-inserted-before-clip1.png"))
            notes["B"] = {"during": seen, "notice": info,
                          "after": {k: (t, i["start_us"]) for k, (t, i) in all_items(d).items()}}
            # undo / redo
            page.get_by_role("button", name="Undo").click()
            page.wait_for_timeout(300)
            undone = round(box("c_b")["x"] - box("c_t")["x"], 1)
            page.get_by_role("button", name="Redo").click()
            page.wait_for_timeout(300)
            redone = round(box("c_t")["x"] - box("c_b")["x"], 1)
            chk["B_undo_restores_redo_repeats"] = abs(undone - 10 * pps) < 2 and abs(redone - 6 * pps) < 2
            d = wait_saved(sid_b, lambda d: items_of(d, "t_v1")["c_b"]["start_us"] == 0 and items_of(d, "t_v1")["c_t"]["start_us"] == 6 * S)
            page.wait_for_timeout(2500)
            open_seq(sid_b)
            chk["B_after_reload"] = (abs(box("c_t")["x"] - box("c_b")["x"] - 6 * pps) < 2
                                     and abs(box("c_ta")["x"] - box("c_b")["x"] - 6 * pps) < 2)
            notes["B"]["undo_px"], notes["B"]["redo_px"] = undone, redone

            # ── C. The linked clip back before the b-roll: picture and sound together ──────────
            pps = pps_of("c_t", 10)
            drag("c_t", -6 * pps)
            d = wait_saved(sid_b, lambda d: items_of(d, "t_v1")["c_t"]["start_us"] == 0)
            v, a = items_of(d, "t_v1"), items_of(d, "t_a1")
            chk["C_linked_clip_inserted_with_its_sound"] = (v["c_t"]["start_us"] == 0 and a["c_ta"]["start_us"] == 0
                                                           and v["c_b"]["start_us"] == 10 * S and v["c_t"]["link"] == a["c_ta"]["link"] == "l_t")
            notes["C"] = {k: (t, i["start_us"]) for k, (t, i) in all_items(d).items()}

            # ── D. Refusals with a reason that stays ──────────────────────────────────────────
            page.wait_for_timeout(2000)
            page.get_by_role("button", name="Lock Dialogue").click()
            page.wait_for_timeout(2500)
            rev_d = saved(sid_b)["sequence"]["revision"]
            pps = pps_of("c_b", 6)

            def during_refusal():
                return {"status": status_text(), "ghost": page.locator("[data-testid=tl-drag-ghost]").count()}
            _, seen = drag("c_b", -10 * pps, steps=14, during=during_refusal)
            page.wait_for_timeout(200)
            chk["D_refused_shows_outline_and_reason_while_dragging"] = seen["ghost"] == 1 and "“Dialogue” is locked" in seen["status"]
            page.wait_for_timeout(1500)
            n1 = notice_text()
            chk["D_reason_stays_after_release"] = n1.startswith("Not moved.") and "“Dialogue” is locked" in n1
            page.screenshot(path=str(OUT / "92-m6-clip-move-refused-reason.png"))
            page.wait_for_timeout(2500)
            d = saved(sid_b)
            chk["D_nothing_changed"] = (d["sequence"]["revision"] == rev_d and items_of(d, "t_v1")["c_b"]["start_us"] == 10 * S)
            drag("c_ta", 2 * pps)                                                   # a clip on the locked track itself
            n2 = notice_text()
            chk["D_locked_track_clip_says_why"] = "“Dialogue” is locked" in n2 and saved(sid_b)["sequence"]["revision"] == rev_d
            page.locator("[data-testid=tl-edit-notice] button").click()
            chk["D_notice_can_be_dismissed"] = notice_text() == ""
            notes["D"] = {"while": seen, "after_release": n1, "locked_track": n2}
            page.get_by_role("button", name="Unlock Dialogue").click() if page.get_by_role("button", name="Unlock Dialogue").count() else page.get_by_role("button", name="Lock Dialogue").click()
            page.wait_for_timeout(2500)

            # ── E. Onto another track ─────────────────────────────────────────────────────────
            page.locator(".tl-add", has_text="+ Video").click()
            page.wait_for_timeout(2500)
            d0 = saved(sid_b)
            new_v = [t["id"] for t in d0["timeline"]["tracks"] if t["kind"] == "video" and t["id"] != "t_v1"][0]
            lane_new = page.locator(f".tl-lane[data-track={new_v}]").bounding_box()
            b = box("c_b")
            drag("c_b", 0, lane_new["y"] + lane_new["height"] / 2 - (b["y"] + b["height"] / 2))
            d = wait_saved(sid_b, lambda d: "c_b" in items_of(d, new_v))
            chk["E_drag_to_another_track_commits"] = "c_b" in items_of(d, new_v) and "c_b" not in items_of(d, "t_v1")
            chk["E_no_drag_left_hanging"] = page.locator("[data-testid=tl-drag-status]").count() == 0

            # ── F. Narrow clips at low zoom ───────────────────────────────────────────────────
            sid_f = make_seq("Narrow", {"t_v1": [item("c_n1", BROLL, 0, 0, 0.3), item("c_n2", BROLL, 5, 1, 1.3)]})
            open_seq(sid_f)
            w1 = box("c_n2")["width"]
            pps = w1 / 0.3
            drag("c_n2", -2 * pps)                                                  # 5 s → 3 s
            d = wait_saved(sid_f, lambda d: items_of(d, "t_v1")["c_n2"]["start_us"] != 5 * S)
            n2i = items_of(d, "t_v1")["c_n2"]
            chk["F_narrow_clip_moves_not_trims"] = abs(n2i["start_us"] - 3 * S) <= S // 30 and (n2i["in_us"], n2i["out_us"]) == (1 * S, int(1.3 * S))
            page.get_by_role("button", name="Zoom out").click()
            page.wait_for_timeout(300)
            w2 = box("c_n2")["width"]
            pps2 = w2 / 0.3
            drag("c_n2", 1 * pps2)
            d = wait_saved(sid_f, lambda d: items_of(d, "t_v1")["c_n2"]["start_us"] != n2i["start_us"])
            n2j = items_of(d, "t_v1")["c_n2"]
            chk["F_narrower_clip_moves_too"] = n2j["start_us"] > n2i["start_us"] and (n2j["in_us"], n2j["out_us"]) == (1 * S, int(1.3 * S))
            notes["F"] = {"width_px": [round(w1, 1), round(w2, 1)], "starts_us": [n2i["start_us"], n2j["start_us"]]}

            # ── H. Released where it started, or cancelled: no edit ────────────────────────────
            sid_h = make_seq("Back", {"t_v1": [item("c_ht", TALK, 0, 0, 10, "l_h"), item("c_hb", BROLL, 10, 0, 6)],
                                      "t_a1": [item("c_hta", TALK, 0, 0, 10, "l_h")]})
            open_seq(sid_h)
            pps = pps_of("c_hb", 6)
            writes = []
            page.on("request", lambda r: r.method != "GET" and f"/sequences/{sid_h}" in r.url and writes.append(f"{r.method} {r.url}"))
            undo_btn = page.get_by_role("button", name="Undo", exact=True).first

            def content(doc):
                return {k: (t, i["start_us"], i["in_us"], i["out_us"], i["speed"], i.get("link")) for k, (t, i) in all_items(doc).items()}

            def away_and_back(cid, dx, cancel=False):
                """Press the clip's middle, move dx pixels (preview shown), then back to the press point or cancel."""
                b0 = box(cid)
                x0, y0 = b0["x"] + b0["width"] / 2, b0["y"] + b0["height"] / 2
                page.mouse.move(x0, y0); page.mouse.down()
                for k in range(1, 13):
                    page.mouse.move(x0 + dx * k / 12, y0); page.wait_for_timeout(25)
                page.wait_for_timeout(150)
                seen = {"insert_line": page.locator("[data-testid=tl-insert-line]").count(), "status": status_text(),
                        "moved_px": round(box(cid)["x"] - b0["x"], 1)}
                if cancel:
                    page.evaluate("() => window.dispatchEvent(new PointerEvent('pointercancel', {bubbles: true}))")
                else:
                    for k in range(11, -1, -1):
                        page.mouse.move(x0 + dx * k / 12, y0); page.wait_for_timeout(25)
                page.mouse.up()
                page.wait_for_timeout(2500)                                       # longer than the autosave delay
                seen["back_px"] = round(box(cid)["x"] - b0["x"], 1)
                return seen

            h0 = saved(sid_h)
            notes["H"] = {"revision_start": h0["sequence"]["revision"], "undo_enabled_start": undo_btn.is_enabled()}
            for name, cid, dx, cancel in (("insert_preview_and_back", "c_hb", -10 * pps, False),
                                          ("free_space_and_back", "c_hb", 5 * pps, False),
                                          ("linked_clip_and_back", "c_ht", 3 * pps, False),
                                          ("cancelled", "c_hb", -10 * pps, True)):
                seen = away_and_back(cid, dx, cancel)
                now = saved(sid_h)
                seen.update({"revision": now["sequence"]["revision"], "writes": list(writes),
                             "undo_enabled": undo_btn.is_enabled(), "notice": notice_text()})
                notes["H"][name] = seen
                chk[f"H_{name}_no_edit"] = (abs(seen["moved_px"]) > 2 * pps or seen["insert_line"] == 1) and abs(seen["back_px"]) < 1 and (
                    content(now) == content(h0) and now["sequence"]["revision"] == h0["sequence"]["revision"]
                    and not writes and not seen["undo_enabled"] and seen["notice"] == "")
            chk["H_insert_preview_was_shown_before_returning"] = notes["H"]["insert_preview_and_back"]["insert_line"] == 1
            drag("c_hb", 5 * pps)                                                   # a real move: one edit
            d = wait_saved(sid_h, lambda d: items_of(d, "t_v1")["c_hb"]["start_us"] != 10 * S)
            page.wait_for_timeout(2000)
            d = saved(sid_h)
            notes["H"]["real_move"] = {"start_us": items_of(d, "t_v1")["c_hb"]["start_us"], "revision": d["sequence"]["revision"],
                                       "writes": len(writes), "undo_enabled": undo_btn.is_enabled()}
            chk["H_real_move_is_one_revision_and_undoable"] = (items_of(d, "t_v1")["c_hb"]["start_us"] == 15 * S
                                                               and d["sequence"]["revision"] == h0["sequence"]["revision"] + 1
                                                               and undo_btn.is_enabled())
            page.screenshot(path=str(OUT / "97-m6-clip-drag-back-no-edit.png"))

            # ── G. Read-only Auto Edit preview ────────────────────────────────────────────────
            sid_g = make_seq("Auto", {"t_v1": [item("c_g", LONG, 0, 0, 20, "l_g")], "t_a1": [item("c_ga", LONG, 0, 0, 20, "l_g")]})
            open_seq(sid_g)
            page.get_by_role("tab", name="Auto Edit").click()
            page.wait_for_selector(".auto-edit")
            page.locator(".ae-goal", has_text="Remove silences").locator("input").check()
            page.get_by_role("button", name="Plan", exact=True).click()
            page.wait_for_function("() => document.querySelector('.ae-plan') && !document.querySelector('.auto-edit .spin')", timeout=240000)
            page.get_by_role("button", name="Show result").click()
            page.wait_for_timeout(800)
            rev_g = saved(sid_g)["sequence"]["revision"]
            first = page.locator(".tl-lane[data-track=t_v1] .tl-clip").first
            cid = first.get_attribute("data-clip")
            drag(cid, 80)
            n3 = notice_text()
            chk["G_read_only_preview_says_why"] = "preview of an Auto Edit plan" in n3
            page.wait_for_timeout(2000)
            chk["G_nothing_changed"] = saved(sid_g)["sequence"]["revision"] == rev_g
            notes["G"] = {"notice": n3}
            page.get_by_role("button", name="Back to plan").first.click()
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except Exception:
            server.kill()
    (OUT / "e2e-m6-clip-move-results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    for k, v in chk.items():
        print(("PASS " if v else "FAIL ") + k)
    print(f"{sum(1 for v in chk.values() if v)}/{len(chk)}  console errors: {len(results['console_errors'])}")
    return 0 if chk and all(chk.values()) and not results["console_errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
