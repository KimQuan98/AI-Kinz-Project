"""
M8 S8, browser part of §7.3 (PHASE3_M8_PLAN.md; checklist rows M6–M10): interrupted saves, failed exports and
restart recovery, against today's real server process (killed with TerminateProcess, so no shutdown code runs).

  R1 save lost on the network: Playwright aborts one PUT …/timeline. The save state reads "Not saved: retrying"
     (role status), the edit is kept, the retry saves it as N+1 (no gap), and the stored document is whole.
  R2 server stopped during saves: (a) a burst of API saves; the server is killed in the middle. The database
     passes integrity_check; the stored revision is the last acknowledged one or the next; the sequence row's
     document equals that revision's row. (b) The open editor gets an edit while the server is down; it shows
     "Not saved: retrying"; after the restart it reconnects and saves the edit.
  R3 conflicting save: two tabs. The second save meets the conflict dialog; "Keep mine" saves it; the other
     tab's version stays in the history (nothing lost).
  R4 failed export: (a) the exports folder made read-only (Windows ACL: Everyone denied write); (b) a source file
     removed from disk while its render waits in the queue. Each job ends failed with a readable reason in the
     Export manager; no export is registered or left in the project; the job's tmp folder is swept; Retry in
     the Export manager completes once the cause is removed.
  R5 restart during a render: a 150 s, 3-segment render; the server is killed after segment 1. After the
     restart the job is interrupted and stays so (never re-run silently); Retry in the Export manager reuses
     the finished segment and completes; the output passes the §10.2 video checks.
  R6 restart during prepare: the server is killed while a new upload is prepared; the job is interrupted;
     the media viewer offers "Try again", which completes it. (Analysis and transcription recovery: the
     existing pytest cases, run in the regression.)
  R7 media still referenced: the delete dialog says where the file is used and blocks permanent deletion;
     removing it from the project keeps the sequence open with the clip shown as missing; permanent deletion
     through the API is refused with the usage; restored, the clip is back.
  M10 the export job states seen in the Export manager (data-status), in the owner's Socket.IO events and in
     the API agree for R4 and R5.

Console errors: the failures are induced, so failed requests while the network is cut or the server is down
are expected and listed; any other console error or page error fails the run.

Results: docs/screenshots/phase3/m8-s8-recovery-results.json; screenshots m8-s8-rec-*.png.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase3_m8_recovery.py [--runs 3] [--headed]
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import renderlib as rl  # noqa: E402
import s8lib  # noqa: E402

OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5099
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000
FPS = 30
EXPECTED_CONSOLE = re.compile(r"Failed to load resource|net::ERR_|WebSocket|socket\.io|ERR_CONNECTION|Failed to fetch",
                              re.I)


def tone(seconds, hz, sr=48000, amp=0.3):
    t = np.arange(int(seconds * sr)) / sr
    x = amp * np.sin(2 * np.pi * hz * t)
    return np.stack([x, x], 1).astype(np.float32)


def pattern_clip(path: Path, seconds: int, sid: int, hz: float, w=rl.PW, h=rl.PH):
    wav = path.with_suffix(".wav")
    rl.write_wav(wav, tone(seconds, hz))
    rl.encode_frames(path, (rl.pattern_frame(i, sid, w, h) for i in range(seconds * FPS)), w, h, f"{FPS}/1",
                     audio=wav, codec=("-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"))
    wav.unlink()
    return path


def make_media(d: Path) -> dict:
    d.mkdir(parents=True, exist_ok=True)
    return {"A.mp4": pattern_clip(d / "A.mp4", 6, 1, 1000), "B.mp4": pattern_clip(d / "B.mp4", 4, 2, 440),
            "long.mp4": pattern_clip(d / "long.mp4", 150, 3, 660),
            "big.mp4": pattern_clip(d / "big.mp4", 120, 4, 550, 1280, 720)}


def icacls(*args):
    r = subprocess.run(["icacls", *map(str, args)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"icacls {args}: {r.stdout} {r.stderr}")


def run_once(run_no: int, headed: bool, res: dict) -> dict:
    from playwright.sync_api import sync_playwright
    import socketio
    root = Path(tempfile.mkdtemp(prefix=f"aikinz_s8rec{run_no}_"))
    srv = s8lib.TodayServer(root, PORT).start()
    res.update({"run": run_no, "root": str(root), "checks": {}, "notes": {}, "console_errors": [],
                "expected_console_errors": [], "foreign_requests": [], "timings_s": {}})
    res["_server"] = srv
    chk, notes = res["checks"], res["notes"]
    t_step = [time.time()]

    def lap(name):
        res["timings_s"][name] = round(time.time() - t_step[0], 1)
        t_step[0] = time.time()

    def shot(target, name):
        if run_no == 1:
            target.screenshot(path=str(OUT / f"m8-s8-rec-{name}.png"))

    api = s8lib.Api(BASE).sign_up("rec")
    files = make_media(root / "inputs")
    pid = api.post("/projects", json={"name": "Recovery", "kind": "video"}, expect=(201,))["project"]["id"]
    mids = {}
    for fn in ("A.mp4", "B.mp4", "long.mp4"):
        with open(files[fn], "rb") as fh:
            mids[fn] = api.post(f"/projects/{pid}/media", files={"file": (fn, fh)}, expect=(201,))["media"]["id"]
    api.wait_idle()
    uid = api.get("/me")["id"]

    def new_seq(name, items):
        s = api.post(f"/projects/{pid}/sequences", expect=(201,), json={
            "name": name, "settings": {"width": 640, "height": 360, "fps": {"num": FPS, "den": 1}}})
        sid, t = s["sequence"]["id"], s["timeline"]
        tr = {x["id"]: x for x in t["tracks"]}
        start = 0
        for k, (mid, secs) in enumerate(items):
            for tid, pre in (("t_v1", "c_v"), ("t_a1", "c_a")):
                tr[tid]["items"].append({"id": f"{pre}{k}", "media_id": mid, "link": f"l_{k}", "start_us": start,
                                         "in_us": 0, "out_us": secs * S})
            start += secs * S
        r = api.put(f"/sequences/{sid}/timeline", json={"base_revision": 1, "timeline": t, "reason": "manual"})
        return sid, r["revision"]

    s1, _ = new_seq("Edit", [(mids["A.mp4"], 6), (mids["B.mp4"], 4)])
    s2, _ = new_seq("Burst", [(mids["A.mp4"], 6)])
    s_long, _ = new_seq("Long", [(mids["long.mp4"], 150)])
    lap("setup")

    def doc(sid):
        return api.get(f"/sequences/{sid}")

    def item(d, tid, cid):
        return next(i for t in d["timeline"]["tracks"] if t["id"] == tid for i in t["items"] if i["id"] == cid)

    # Socket.IO events for the owner (M10)
    sock_events = []
    sio = socketio.Client(http_session=api.s, reconnection=True, reconnection_delay=0.5)
    sio.on("studio:job", lambda e: sock_events.append((time.time(), e["id"], e["status"], e.get("type"))))
    sio.connect(BASE, headers={"Origin": BASE}, transports=["polling"], wait_timeout=10)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=not headed)
        res["browser"] = f"Microsoft Edge {browser.version} ({'headed' if headed else 'headless'})"
        ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, accept_downloads=True)

        def watch(p):
            def con(m):
                if m.type == "error":
                    (res["expected_console_errors"] if EXPECTED_CONSOLE.search(m.text) else res["console_errors"]).append(m.text)
            p.on("console", con)
            p.on("pageerror", lambda e: res["console_errors"].append(f"pageerror: {e}"))
            p.on("request", lambda rq: (not rq.url.startswith(BASE) and not rq.url.startswith(("data:", "blob:")))
                 and res["foreign_requests"].append(rq.url))

        page = ctx.new_page()
        watch(page)
        page.goto(f"{BASE}/login")
        page.fill("input[name=identifier]", "rec")
        page.fill("input[name=password]", "secret123")
        page.press("input[name=password]", "Enter")
        page.wait_for_url(f"{BASE}/studio**")

        def state(p=page):
            return p.locator(".save-state").inner_text()

        def wait_state(text, p=page, timeout=30000):
            p.wait_for_function(f"() => document.querySelector('.save-state')?.textContent.includes({json.dumps(text)})",
                                timeout=timeout)

        ui_hist: dict = {}                                   # Export manager row states, kept across page loads

        def harvest():
            try:
                rows = page.evaluate("() => { const r = window.__rows || {}; window.__rows = {}; return r }")
            except Exception:                                # noqa: BLE001  (page navigating)
                return
            for jid, states in rows.items():
                a = ui_hist.setdefault(jid, [])
                for st in states:
                    if not a or a[-1] != st:
                        a.append(st)

        def install_recorder():
            page.evaluate("""() => { window.__rows = window.__rows || {}; const rec = () => {
                for (const r of document.querySelectorAll('.render-row')) { const id = r.dataset.job, s = r.dataset.status
                  const a = (window.__rows[id] = window.__rows[id] || []); if (a[a.length - 1] !== s) a.push(s) } }
                if (window.__rowObs) window.__rowObs.disconnect()
                window.__rowObs = new MutationObserver(rec)
                window.__rowObs.observe(document.body, { subtree: true, childList: true, attributes: true,
                                                         attributeFilter: ['data-status'] }); rec() }""")

        def open_seq(sid, p=page):
            if p is page:
                harvest()
            p.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            p.wait_for_selector(".tl-clip")
            wait_state("Saved", p)

        def mute(cid, on=True, p=page):
            p.locator(f".tl-clip[data-clip='{cid}']").click(position={"x": 12, "y": 10})
            p.wait_for_timeout(200)
            p.get_by_role("tab", name="Audio").click()
            box = p.get_by_label("Mute this clip")
            box.check() if on else box.uncheck()

        # ═══ R1: one save lost on the network ═══
        open_seq(s1)
        n0 = doc(s1)["sequence"]["revision"]
        aborted, puts = [], []

        def lose_one(route):
            if route.request.method == "PUT" and not aborted:
                aborted.append(time.time())
                route.abort("failed")
            else:
                puts.append(route.request.method)
                route.continue_()

        page.route("**/api/v2/sequences/*/timeline", lose_one)
        mute("c_a0", True)
        wait_state("Not saved: retrying")
        role = page.locator(".save-state").get_attribute("role")
        kept = page.get_by_label("Mute this clip").is_checked()
        shot(page, "r1-not-saved-retrying")
        wait_state(f"rev {n0 + 1}", timeout=30000)
        page.unroute("**/api/v2/sequences/*/timeline")
        d1 = doc(s1)
        revs = [r["revision"] for r in api.get(f"/sequences/{s1}/revisions")["revisions"]]
        notes["R1"] = {"aborted": len(aborted), "status_role": role, "revision_before": n0,
                       "revision_after": d1["sequence"]["revision"], "revisions": revs}
        chk["R1_not_saved_state_shown_with_role_status"] = role == "status" and len(aborted) == 1
        chk["R1_edit_kept_while_unsaved"] = kept
        chk["R1_retry_saves_as_n_plus_1_no_gap"] = d1["sequence"]["revision"] == n0 + 1 and n0 + 1 in revs
        chk["R1_document_whole"] = item(d1, "t_a1", "c_a0")["muted"] is True and \
            s8lib.canonical(api.get(f"/sequences/{s1}/revisions/{n0 + 1}")["timeline"]) == s8lib.canonical(d1["timeline"])
        lap("R1")

        # ═══ R2a: server killed during a burst of saves ═══
        burst_api = s8lib.Api(BASE)
        burst_api.s.cookies.update(api.s.cookies)
        burst_api.token = api.token
        base_doc = doc(s2)
        b0 = base_doc["sequence"]["revision"]
        acks, attempts, stop_err = [], [], []

        def burst():
            rev, t = b0, base_doc["timeline"]
            for i in range(1000):
                t = json.loads(json.dumps(t))
                t["markers"] = [{"id": "m_b", "at_us": S, "label": f"burst {i}"}]
                attempts.append(i)
                try:
                    r = burst_api.raw("PUT", f"/sequences/{s2}/timeline", timeout=10,
                                      json={"base_revision": rev, "timeline": t, "reason": "autosave"})
                except Exception as exc:                                 # noqa: BLE001
                    stop_err.append(repr(exc)[:200])
                    return
                if r.status_code != 200:
                    stop_err.append(f"{r.status_code} {r.text[:200]}")
                    return
                rev = r.json()["revision"]
                acks.append((i, rev))

        th = threading.Thread(target=burst)
        th.start()
        t0 = time.time()
        while len(acks) < 25 and time.time() - t0 < 60:
            time.sleep(0.005)
        srv.kill()
        th.join(30)
        db = root / "data" / "studio.db"
        conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        integ = conn.execute("PRAGMA integrity_check").fetchone()[0]
        row = conn.execute("SELECT revision, timeline_json FROM sequences WHERE id=?", (s2,)).fetchone()
        rrow = conn.execute("SELECT timeline_json FROM sequence_revisions WHERE sequence_id=? AND revision=?",
                            (s2, row[0])).fetchone()
        top = conn.execute("SELECT MAX(revision) FROM sequence_revisions WHERE sequence_id=?", (s2,)).fetchone()[0]
        conn.close()
        last_i, last_rev = acks[-1]
        label = json.loads(row[1])["markers"][0]["label"]
        stored_i = int(label.split()[1])
        notes["R2a"] = {"acknowledged": len(acks), "last_ack_revision": last_rev, "attempts": len(attempts),
                        "stopped_by": stop_err, "stored_revision": row[0], "max_revision_row": top,
                        "integrity": integ, "stored_label": label}
        chk["R2a_database_integrity_ok"] = integ == "ok"
        chk["R2a_stored_revision_is_last_ack_or_next"] = row[0] in (last_rev, last_rev + 1) and top == row[0]
        chk["R2a_sequence_document_equals_its_revision_row"] = rrow is not None and rrow[0] == row[1] \
            and row[0] == b0 + 1 + stored_i

        # ═══ R2b: the open editor gets an edit while the server is down ═══
        mute("c_a0", False)
        wait_state("Not saved: retrying", timeout=20000)
        shot(page, "r2-server-down")
        before_restart = state()
        n_before = d1["sequence"]["revision"]
        srv.start()
        wait_state(f"rev {n_before + 1}", timeout=45000)
        d2 = doc(s1)
        notes["R2b"] = {"state_while_down": before_restart, "revision": d2["sequence"]["revision"]}
        chk["R2b_reconnects_and_saves_the_pending_edit"] = (d2["sequence"]["revision"] == n_before + 1
                                                            and item(d2, "t_a1", "c_a0")["muted"] is False)
        lap("R2")

        # ═══ R3: two tabs ═══
        tab2 = ctx.new_page()
        watch(tab2)
        open_seq(s1, tab2)
        k = doc(s1)["sequence"]["revision"]
        mute("c_a1", True, tab2)
        wait_state(f"rev {k + 1}", tab2)
        mute("c_a0", True)                                   # tab 1 has not loaded tab 2's save
        page.get_by_role("alertdialog", name="Sequence changed elsewhere").wait_for(timeout=20000)
        shot(page, "r3-conflict")
        page.get_by_role("button", name="Keep mine").click()
        wait_state(f"rev {k + 2}", timeout=20000)
        d3 = doc(s1)
        theirs = api.get(f"/sequences/{s1}/revisions/{k + 1}")["timeline"]
        hist = {r["revision"]: r["reason"] for r in api.get(f"/sequences/{s1}/revisions")["revisions"]}
        th_a1 = {i["id"]: i for t in theirs["tracks"] if t["id"] == "t_a1" for i in t["items"]}
        notes["R3"] = {"revisions": hist, "kept": d3["sequence"]["revision"]}
        chk["R3_conflict_dialog_and_keep_mine_saves"] = (d3["sequence"]["revision"] == k + 2 and hist.get(k + 2) == "keep_mine"
                                                         and item(d3, "t_a1", "c_a0")["muted"] is True)
        chk["R3_other_tab_version_kept_in_history"] = th_a1["c_a1"]["muted"] is True and hist.get(k + 1) is not None
        tab2.close()
        lap("R3")

        # ═══ M10 recorder for the Export manager rows ═══
        def open_export(sid):
            open_seq(sid)
            page.locator(".stage-bar .stage-actions").get_by_role("button", name="Export", exact=True).click()
            dlg = page.get_by_role("dialog", name="Export")
            dlg.wait_for()
            install_recorder()
            return dlg

        def ui_rows():
            harvest()
            return ui_hist

        def sock_states(jid):
            out = []
            for _t, i, s, _ty in sock_events:
                if i == jid and (not out or out[-1] != s):
                    out.append(s)
            return out

        def render_ui(dlg, quality=None):
            before = {j["id"] for j in api.get("/jobs")["jobs"]}
            dlg.locator(".render-new select").first.select_option("mp4_h264")
            if quality:
                dlg.locator(".render-new label:has-text('Quality') select").select_option(quality)
            dlg.get_by_role("button", name="Render", exact=True).click()
            t0 = time.time()
            while time.time() - t0 < 20:
                new = [j for j in api.get("/jobs")["jobs"] if j["id"] not in before and j["type"] == "video.render"]
                if new:
                    return new[0]["id"]
                time.sleep(0.2)
            raise AssertionError("no render job was queued")

        def no_export_left(jid):
            j = api.job(jid)
            exp = root / "data" / "media" / str(uid) / pid / "exports"
            left = [p.name for p in exp.glob("*")] if exp.exists() else []
            return {"output_media_id": j.get("output_media_id"), "export_files": left,
                    "tmp_exists": (root / "data" / "tmp" / jid).exists()}

        # ═══ R4a: the exports folder is read-only ═══
        exp_dir = root / "data" / "media" / str(uid) / pid / "exports"
        exp_dir.mkdir(parents=True, exist_ok=True)
        icacls(exp_dir, "/deny", "*S-1-1-0:(OI)(CI)(W,D)")
        try:
            dlg = open_export(s1)
            ja = render_ui(dlg)
            page.wait_for_selector(f".render-row[data-job='{ja}'][data-status='failed']", timeout=120000)
            reason_ui = page.locator(f".render-row[data-job='{ja}'] .form-error").inner_text()
            shot(dlg, "r4a-failed-read-only")
            left = no_export_left(ja)
        finally:
            icacls(exp_dir, "/remove:d", "*S-1-1-0")
        jr = api.job(ja)
        notes["R4a"] = {"job": ja, "reason_ui": reason_ui, "reason_api": jr.get("error_summary"), **left}
        chk["R4a_failed_with_a_readable_reason"] = (jr["status"] == "failed" and bool(reason_ui.strip())
                                                    and "Traceback" not in reason_ui and reason_ui.strip() in (jr.get("error_summary") or ""))
        chk["R4a_nothing_registered_or_left"] = (left["output_media_id"] is None and left["export_files"] == []
                                                 and not left["tmp_exists"])
        page.locator(f".render-row[data-job='{ja}']").get_by_role("button", name="Retry").click()
        page.wait_for_selector(f".render-row[data-job='{ja}'][data-status='completed'] a.btn", timeout=300000)
        ja_done = api.job(ja)
        chk["R4a_retry_completes_after_the_cause_is_removed"] = ja_done["status"] == "completed" and bool(
            ja_done.get("output_media_id"))
        dlg.get_by_role("button", name="Close export").click()
        lap("R4a")

        # ═══ R4b: a source file removed while its render waits ═══
        blocker = api.post(f"/sequences/{s_long}/render", expect=(202,), json={
            "revision": doc(s_long)["sequence"]["revision"], "settings": {"format": "mp4_h264", "quality": "small",
                                                                       "captions": "none"}})["job_id"]
        api.wait_job(blocker, until=("processing",), timeout=60)
        dlg = open_export(s1)
        jb = render_ui(dlg, quality="small")
        page.wait_for_selector(f".render-row[data-job='{jb}'][data-status='queued']", timeout=20000)
        conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        rel_b = conn.execute("SELECT storage_relpath FROM media_assets WHERE id=?", (mids["B.mp4"],)).fetchone()[0]
        conn.close()
        src_b = root / "data" / rel_b
        aside = root / "aside_B.mp4"
        shutil.move(src_b, aside)
        api.post(f"/jobs/{blocker}/cancel")
        page.wait_for_selector(f".render-row[data-job='{jb}'][data-status='failed']", timeout=120000)
        reason_b = page.locator(f".render-row[data-job='{jb}'] .form-error").inner_text()
        shot(dlg, "r4b-failed-source-missing")
        left_b = no_export_left(jb)
        jbr = api.job(jb)
        notes["R4b"] = {"job": jb, "blocker": blocker, "reason_ui": reason_b, "reason_api": jbr.get("error_summary"),
                        **left_b}
        chk["R4b_failed_with_a_readable_reason"] = (jbr["status"] == "failed" and bool(reason_b.strip())
                                                    and "Traceback" not in reason_b)
        chk["R4b_nothing_registered_or_left"] = (left_b["output_media_id"] is None and not left_b["tmp_exists"]
                                                 and len(left_b["export_files"]) == 1)     # R4a's export only
        shutil.move(aside, src_b)
        page.locator(f".render-row[data-job='{jb}']").get_by_role("button", name="Retry").click()
        page.wait_for_selector(f".render-row[data-job='{jb}'][data-status='completed'] a.btn", timeout=300000)
        chk["R4b_retry_completes_after_the_cause_is_removed"] = api.job(jb)["status"] == "completed"
        rows = ui_rows()
        notes["M10_R4"] = {j: {"ui": rows.get(j), "socket": sock_states(j), "api": api.job(j)["status"]}
                           for j in (ja, jb)}
        dlg.get_by_role("button", name="Close export").click()
        lap("R4b")

        # ═══ R5: restart during a render ═══
        n_render_jobs = lambda: sum(1 for j in api.get("/jobs")["jobs"] if j["type"] == "video.render")  # noqa: E731
        dlg = open_export(s_long)
        jl = render_ui(dlg)
        t0 = time.time()
        step = ""
        while time.time() - t0 < 300:
            step = api.job(jl).get("current_step") or ""
            if "segment 2 of" in step.lower():          # segment 1 is finished and cached
                break
            time.sleep(0.05)
        cached = sorted(p.name for p in (root / "data" / "cache" / "render" / str(uid)).glob("*.mp4"))
        n_sock_before = len(sock_events)
        srv.kill()
        killed_at_step = step
        srv.start()
        # the Export manager stays open across the restart: does its row show the interruption by itself?
        try:
            page.wait_for_selector(f".render-row[data-job='{jl}'][data-status='interrupted']", timeout=30000)
            open_dialog_updates = True
        except Exception:                                   # noqa: BLE001  (recorded; reload to go on)
            open_dialog_updates = False
        row_status_open = page.evaluate(f"() => document.querySelector(\".render-row[data-job='{jl}']\")?.dataset.status")
        sock_after_restart = [e[2] for e in sock_events[n_sock_before:] if e[1] == jl]
        notes["R5_open_dialog"] = {"row_status_30s_after_restart": row_status_open,
                                   "socket_states_after_restart": sock_after_restart}
        chk["R5_open_export_manager_shows_interrupted_without_reload"] = open_dialog_updates
        if not open_dialog_updates:
            shot(dlg, "r5-open-dialog-after-restart")
            harvest()
            page.reload()
            page.wait_for_selector(".tl-clip")
            page.locator(".stage-bar .stage-actions").get_by_role("button", name="Export", exact=True).click()
            dlg = page.get_by_role("dialog", name="Export")
            dlg.wait_for()
            install_recorder()
            page.wait_for_selector(f".render-row[data-job='{jl}'][data-status='interrupted']", timeout=30000)
        shot(dlg, "r5-interrupted")
        count = n_render_jobs()
        time.sleep(8)
        still = api.job(jl)["status"]
        chk["R5_killed_mid_render_after_segment_1"] = "segment 2 of" in killed_at_step.lower() and len(cached) >= 1
        chk["R5_interrupted_and_never_rerun_silently"] = still == "interrupted" and n_render_jobs() == count
        page.locator(f".render-row[data-job='{jl}']").get_by_role("button", name="Retry").click()
        page.wait_for_selector(f".render-row[data-job='{jl}'][data-status='completed'] a.btn", timeout=600000)
        jdone = api.job(jl)
        result = jdone.get("result") or {}
        hist = api.get(f"/sequences/{s_long}/renders")["renders"]
        e = next(x for x in hist if (x.get("job") or {}).get("id") == jl)
        out = root / "r5.mp4"
        out.write_bytes(page.request.get(BASE + e["output"]["url"]).body())
        integ = s8lib.mp4_integrity(out, 150 * FPS, 150 * S, 640, 360)
        notes["R5"] = {"job": jl, "killed_at_step": killed_at_step, "cached_before_kill": cached,
                       "status_after_restart": still, "result": {k: result.get(k) for k in ("segments", "reused",
                                                                                          "rendered", "frames")},
                       "integrity": integ}
        chk["R5_retry_reuses_the_finished_segment_and_completes"] = (
            jdone["status"] == "completed" and (result.get("reused") or 0) >= 1
            and result.get("rendered") == (result.get("segments") or 0) - (result.get("reused") or 0))
        chk["R5_output_passes_10_2"] = all(integ["checks"].values())
        rows = ui_rows()
        notes["M10_R5"] = {"ui": rows.get(jl), "socket": sock_states(jl), "api": jdone["status"]}
        dlg.get_by_role("button", name="Close export").click()
        lap("R5")

        # M10: the same lifecycle everywhere
        def agrees(ui, so, api_state):
            # the UI sees a subsequence of the socket states (it may miss fast steps), ending at the API state
            it = iter(so)
            return bool(ui) and bool(so) and all(s in it for s in ui) and ui[-1] == so[-1] == api_state
        m10 = {**{k: v for k, v in notes["M10_R4"].items()}, jl: notes["M10_R5"]}
        chk["M10_export_states_agree_ui_socket_api"] = all(agrees(v["ui"], v["socket"], v["api"]) for v in m10.values())
        chk["M10_failed_interrupted_retry_completed_seen"] = (
            "failed" in notes["M10_R4"][ja]["socket"] and "interrupted" in notes["M10_R5"]["socket"]
            and notes["M10_R5"]["socket"][-1] == "completed")

        # ═══ R6: restart during prepare (the Source viewer open on the file) ═══
        known = {j["id"] for j in api.get("/jobs")["jobs"]}
        with open(files["big.mp4"], "rb") as fh:
            big = api.post(f"/projects/{pid}/media", files={"file": ("big.mp4", fh)}, expect=(201,))["media"]["id"]
        open_seq(s1)
        page.get_by_role("button", name="Select big.mp4").click()
        page.get_by_role("tab", name="Source").click()
        prep, prep_state = None, None
        t0 = time.time()
        while time.time() - t0 < 60:
            new = [j for j in api.get("/jobs")["jobs"] if j["id"] not in known and j["type"] == "video.prepare"]
            if new and new[0]["status"] == "processing" and (new[0].get("progress") or 0) > 0:
                prep, prep_state = new[0]["id"], (new[0]["status"], new[0].get("progress"))
                break
            time.sleep(0.05)
        assert prep, "the prepare job of big.mp4 was not seen processing"
        page.wait_for_selector(".prep-inline", timeout=10000)
        showing_before = page.locator(".prep-inline").first.inner_text()
        srv.kill()
        srv.start()
        after = api.job(prep)
        try_again = page.get_by_role("button", name="Try again")
        try:
            try_again.wait_for(timeout=30000)
            open_viewer_updates = True
        except Exception:                                    # noqa: BLE001  (recorded; reload to go on)
            open_viewer_updates = False
            showing_after = page.locator(".viewer-foot").first.inner_text()
            shot(page, "r6-open-viewer-after-restart")
            open_seq(s1)
            page.get_by_role("button", name="Select big.mp4").click()
            page.get_by_role("tab", name="Source").click()
            try_again.wait_for(timeout=20000)
        else:
            showing_after = page.locator(".viewer-foot").first.inner_text()
        shot(page, "r6-prepare-interrupted")
        try_again.click()
        t0 = time.time()
        der = {}
        while time.time() - t0 < 300:
            der = {k: api.raw("GET", f"/media/{big}/derivatives/{k}").status_code for k in ("proxy", "filmstrip", "waveform")}
            if all(v == 200 for v in der.values()):
                break
            time.sleep(0.5)
        notes["R6"] = {"prepare_job": prep, "killed_while": prep_state, "viewer_before_kill": showing_before,
                       "viewer_after_restart": showing_after, "status_after_restart": after["status"],
                       "derivatives": der}
        chk["R6_open_viewer_shows_the_interruption_without_reload"] = open_viewer_updates
        chk["R6_prepare_interrupted_then_try_again_completes"] = after["status"] == "interrupted" and all(
            v == 200 for v in der.values())
        lap("R6")

        # ═══ R7: media still referenced ═══
        open_seq(s1)
        page.get_by_role("button", name="Select A.mp4").click()
        page.get_by_role("button", name="Delete selected…").click()
        dd = page.get_by_role("dialog", name=re.compile("Delete “A.mp4”"))
        dd.wait_for()
        page.wait_for_function("() => [...document.querySelectorAll('.delete-blocked')].some((e) => "
                               "e.textContent.includes('Take it out of the sequence first'))", timeout=10000)
        notes_txt = [t.strip() for t in dd.locator(".delete-blocked").all_inner_texts()]
        purge_disabled = dd.get_by_role("button", name="Delete permanently").is_disabled()
        shot(dd, "r7-delete-dialog")
        dd.get_by_role("button", name="Remove", exact=True).click()
        try:                                                 # the dialog promises "shown as missing"
            page.wait_for_selector(".tl-clip.missing", timeout=10000)
            missing_at_once = True
        except Exception:                                    # noqa: BLE001  (recorded; reload to go on)
            missing_at_once = False
            shot(page, "r7-after-remove-no-reload")
        chk["R7_removed_clip_shown_missing_without_reload"] = missing_at_once
        harvest()
        page.reload()
        page.wait_for_selector(".tl-clip")
        missing = page.evaluate("() => [...document.querySelectorAll('.tl-clip.missing')].map((e) => e.dataset.clip).sort()")
        shot(page, "r7-missing-clip")
        r = api.raw("DELETE", f"/media/{mids['A.mp4']}?permanent=1")
        purge = (r.status_code, r.json().get("usage"))
        api.post(f"/media/{mids['A.mp4']}/restore")
        page.reload()
        page.wait_for_selector(".tl-clip")
        page.wait_for_timeout(500)
        missing_after = page.evaluate("() => document.querySelectorAll('.tl-clip.missing').length")
        d7 = doc(s1)
        refs = [i["media_id"] for t in d7["timeline"]["tracks"] for i in t.get("items", [])]
        notes["R7"] = {"dialog_notes": notes_txt, "purge_disabled": purge_disabled, "missing_clips": missing,
                       "api_permanent_delete": purge[0], "usage": purge[1], "missing_after_restore": missing_after}
        chk["R7_dialog_shows_usage_and_blocks_permanent_delete"] = purge_disabled and any(
            "Edit" in t for t in notes_txt)
        chk["R7_removed_media_keeps_the_sequence_open"] = missing == ["c_a0", "c_v0"] and mids["A.mp4"] in refs
        chk["R7_api_permanent_delete_refused_with_usage"] = purge[0] == 409 and s1 in json.dumps(purge[1])
        chk["R7_restored_clip_no_longer_missing"] = missing_after == 0
        lap("R7")
        ctx.close()
        browser.close()
    sio.disconnect()
    srv.stop()
    chk["no_unexpected_console_errors"] = not res["console_errors"]
    chk["no_requests_to_other_hosts"] = not res["foreign_requests"]
    res["server_log_tail"] = srv.log_tail(1500)
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "studio_api", "frontend/src",
                            "web_server.py", "auth.py", "templates", "static"], capture_output=True, text=True).stdout
    report = {"suite": "phase3_m8_recovery", "commit": head, "app_code_dirty": bool(dirty.strip()),
              "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "runs": []}
    ok = True
    for n in range(1, a.runs + 1):
        t0 = time.time()
        r: dict = {}
        try:
            run_once(n, a.headed, r)
        except Exception as exc:                            # noqa: BLE001  (partial results are kept)
            r.setdefault("checks", {})["ran_to_the_end"] = False
            r["error"] = repr(exc)[:3000]
            srv = r.get("_server")
            if srv is not None:
                r["server_log_tail"] = srv.log_tail(3000)
                srv.stop()
        r.pop("_server", None)
        r["seconds"] = round(time.time() - t0, 1)
        r["passed"] = sum(1 for v in r["checks"].values() if v)
        r["total"] = len(r["checks"])
        report["runs"].append(r)
        for k, v in r["checks"].items():
            print(("PASS " if v else "FAIL ") + k)
        print(f"run {n}: {r['passed']}/{r['total']} in {r['seconds']} s" + (f"  {r.get('error')}" if r.get("error") else ""))
        ok = ok and r["passed"] == r["total"]
    (OUT / "m8-s8-recovery-results.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
