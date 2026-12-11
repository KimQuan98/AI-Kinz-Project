"""
M8 S2: browser scan of the scope labels (K1, K2, K5; not part of pytest).

PHASE3_M8_PLAN.md §4 S2: no enabled control offers an item that is not built.
In the installed Microsoft Edge, on a throwaway server (port 5082), with a
sequence holding a video clip, its linked sound and a caption cue:

  * Video Studio: every tab of every panel is opened, with nothing selected,
    then with the video clip, the audio clip and the caption cue selected;
    every button that opens a menu or dialog is opened and scanned, then
    closed with Escape. In each state the accessible name of every visible,
    enabled control (buttons, tabs, menu items, options of enabled selects,
    inputs, links) is collected;
  * Image Studio: every tab (Analyze, Auto Edit, Manual, Generative), with an image;
  * no collected name may match a PHASE3_PLAN.md §11 term (keyframes, motion
    tracking, multicam, colour wheels/curves/LUTs, speed ramps, generative
    video / B-roll, diarisation, caption translation, GPU encoding,
    collaborative editing, sync lock, insert/overwrite edit modes, persistent
    undo history, Quick preview compositing) or a not-built image feature
    (text detection/OCR, text removal, object removal/inpainting, generative
    fill, background generation);
  * Generator: the prompt and Generate are disabled (K1);
  * Model Center: the subtitles, text_to_video and image_to_image rows show
    the badge the API reports (subtitles current, no "arrives in M7"; the two
    generation rows "Not implemented · Phase 4"), with screenshots;
  * a positive control: an injected enabled "Add keyframe" button is caught
    (then removed), so a pass is not an empty scan;
  * 0 browser console errors.

Writes docs/screenshots/phase3/m8-s2-scope-scan.json (every name collected,
per state, so the review can read what was scanned).
Usage:  .venv\\Scripts\\python tests\\e2e\\m8_s2_scope_scan.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5082
BASE = f"http://127.0.0.1:{PORT}"
S = 1_000_000

# The same terms as frontend/src/features/scopeLabels.test.ts.
TERMS = {
    "keyframes": r"keyframe",
    "motion_tracking": r"motion.?track|subject.?track",
    "multicam": r"multi.?cam",
    "colour_wheels_curves_luts": r"colou?r.?wheel|\bcurves\b|\bLUTs?\b",
    "speed_ramps": r"speed.?ramp",
    "generative_video": r"generative.?video|\bb-?roll\b",
    "diarisation": r"diari[sz]|speaker.?(label|identif)",
    "translation": r"translat",
    "gpu_encoding": r"nvenc|\bqsv\b|\bamf\b|gpu.?encod|hardware.?encod",
    "collaborative_editing": r"collaborat|co-?edit",
    "sync_lock": r"sync.?lock",
    "edit_modes": r"overwrite|insert.?(and.?push|mode)|edit.?mode",
    "persistent_undo": r"undo.?history|persistent.?undo",
    "quick_preview_compositing": r"composit",
    "image_not_built": r"text.?detection|\bocr\b|text.?removal|object.?removal|inpaint|generative.?fill|"
                       r"background.?generation",
}

SCAN_JS = r"""() => {
  const sel = 'button,[role=button],[role=menuitem],[role=menuitemradio],[role=menuitemcheckbox],[role=tab],' +
              '[role=option],[role=switch],[role=checkbox],[role=radio],a[href],input,select,textarea,summary';
  const vis = (e) => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
    return (r.width > 0 || r.height > 0) && cs.visibility !== 'hidden' && cs.display !== 'none' };
  const enabled = (e) => !e.disabled && e.getAttribute('aria-disabled') !== 'true' &&
    !e.closest('fieldset[disabled]') && !e.closest('[inert]');
  const name = (e) => {
    let n = e.getAttribute('aria-label');
    if (!n && e.getAttribute('aria-labelledby'))
      n = e.getAttribute('aria-labelledby').split(/\s+/).map((id) => document.getElementById(id)?.innerText || '').join(' ');
    if (!n && e.labels && e.labels.length) n = [...e.labels].map((l) => l.innerText).join(' ');
    if (!n) n = (e.innerText || '').trim();
    if (!n) n = e.getAttribute('title') || e.getAttribute('placeholder') || (e.type === 'file' ? 'file input' : e.value) || '';
    return n.replace(/\s+/g, ' ').trim();
  };
  const out = [];
  for (const e of document.querySelectorAll(sel)) {
    if (!enabled(e)) continue;
    if (!vis(e) && !(e.tagName === 'INPUT' && e.type === 'file')) continue;
    out.push(`${e.tagName.toLowerCase()}${e.getAttribute('role') ? '[' + e.getAttribute('role') + ']' : ''}: ${name(e)}`);
    if (e.tagName === 'SELECT') for (const o of e.options) if (!o.disabled) out.push(`option: ${o.text.trim()}`);
  }
  return out;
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


def make_files(d: Path):
    from processors import FFMPEG
    clip, img = d / "scan_clip.mp4", d / "scan_image.png"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=4", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=4", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(clip)], check=True)
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x480", "-frames:v", "1", str(img)],
                   check=True)
    return clip, img


def main() -> int:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_e2e_m8s2_"))
    clip, img = make_files(tmp)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(tmp / "data"),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}, "scanned": {}, "matches": [], "terms": TERMS}
    chk, scanned = results["checks"], results["scanned"]
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            results["browser"] = f"Microsoft Edge {browser.version}"
            ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(f"{page.url}: {m.text}"))
            hdr = register(page, "scanner")

            def scan(state):
                page.wait_for_timeout(250)
                scanned.setdefault(state, [])
                for n in page.evaluate(SCAN_JS):
                    if n not in scanned[state]:
                        scanned[state].append(n)

            def scan_tabs(state):
                scan(state)
                seen = set()
                for _ in range(40):
                    tabs = page.locator("[role=tab]:visible:not([disabled])")
                    todo = [i for i in range(tabs.count()) if tabs.nth(i).inner_text().strip() not in seen]
                    if not todo:
                        break
                    t = tabs.nth(todo[0])
                    label = t.inner_text().strip()
                    seen.add(label)
                    t.click()
                    scan(state)
                return sorted(seen)

            def scan_popups(state):
                opened = []
                btns = page.locator("[aria-haspopup]:visible:not([disabled])")
                for i in range(btns.count()):
                    b = btns.nth(i)
                    label = (b.get_attribute("aria-label") or b.inner_text()).strip()
                    if "sign out" in label.lower():
                        continue
                    b.click()
                    page.wait_for_timeout(400)
                    scan(state)
                    opened.append(label)
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(200)
                return opened

            # ── Video Studio ──
            pid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                    data={"name": "Scope scan", "kind": "video"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/video?project={pid}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(clip)])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 1", timeout=60000)
            page.wait_for_function("() => !document.querySelector('.prep-badge')", timeout=240000)
            mid = page.request.get(f"{BASE}/api/v2/projects/{pid}").json()["media"][0]["id"]
            s = page.request.post(f"{BASE}/api/v2/projects/{pid}/sequences", headers=hdr,
                                  data={"name": "Scan", "settings": {"width": 640, "height": 360}}).json()
            sid = s["sequence"]["id"]
            tl = page.request.get(f"{BASE}/api/v2/sequences/{sid}").json()["timeline"]
            tr = {t["id"]: t for t in tl["tracks"]}
            tr["t_v1"]["items"] = [{"id": "c_v", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": 3 * S, "link": "l_1"}]
            tr["t_a1"]["items"] = [{"id": "c_a", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": 3 * S, "link": "l_1"}]
            cap = next(t for t in tl["tracks"] if t["kind"] == "caption")
            cap["cues"] = [{"id": "q_1", "start_us": 1 * S, "end_us": 2 * S, "text": "SCAN"}]
            r = page.request.put(f"{BASE}/api/v2/sequences/{sid}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": tl, "reason": "manual", "label": "setup"})
            assert r.ok, r.text()[:400]
            page.goto(f"{BASE}/studio/video?project={pid}&seq={sid}")
            page.wait_for_selector("[data-clip='c_v']")
            page.get_by_role("button", name="Zoom to fit").click()
            results["video_tabs"] = {"nothing_selected": scan_tabs("video: nothing selected")}
            results["video_popups"] = scan_popups("video: menus and dialogs")
            for state, selector in (("video clip selected", "[data-clip='c_v']"),
                                    ("audio clip selected", "[data-clip='c_a']"),
                                    ("caption cue selected", "[data-cue='q_1']")):
                page.locator(selector).first.click()
                results["video_tabs"][state] = scan_tabs(f"video: {state}")
            page.screenshot(path=str(OUT / "m8-s2-scope-video.png"))
            # Positive control: an injected enabled control naming a §11 item must be caught.
            page.evaluate("""() => { const b = document.createElement('button'); b.id = 'm8-probe';
                b.textContent = 'Add keyframe'; document.querySelector('main, body').appendChild(b) }""")
            scan("probe: injected control")
            page.evaluate("() => document.getElementById('m8-probe').remove()")

            # ── Image Studio ──
            ipid = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                     data={"name": "Scope scan images", "kind": "image"}).json()["project"]["id"]
            page.goto(f"{BASE}/studio/image?project={ipid}")
            page.wait_for_selector("input[type=file]", state="attached")
            page.set_input_files("input[type=file]", [str(img)])
            page.wait_for_selector(".rail-list .thumb", timeout=60000)
            page.locator(".rail-list .thumb").first.click()
            page.wait_for_timeout(800)
            results["image_tabs"] = scan_tabs("image: an image open")
            page.screenshot(path=str(OUT / "m8-s2-scope-image.png"))

            # ── Generator ──
            page.goto(f"{BASE}/studio/generate")
            page.wait_for_selector("#gen-prompt")
            chk["generator_prompt_disabled"] = page.locator("#gen-prompt").is_disabled()
            gen = page.get_by_role("button", name=re.compile(r"Generate"))
            chk["generator_generate_disabled"] = gen.count() == 1 and gen.is_disabled()

            # ── Model Center: the corrected rows as the owner sees them ──
            api_caps = {c["id"]: c for c in page.request.get(f"{BASE}/api/v2/capabilities").json()["capabilities"]}
            badge = {"available": "Available", "missing": "Not installed", "not_implemented": "Not implemented",
                     "disabled": "Disabled", "untested": "Untested combination"}
            page.goto(f"{BASE}/studio/models")
            page.wait_for_selector("table.table tbody tr")
            rows = {}
            for cid in ("subtitles", "text_to_video", "image_to_image"):
                c = api_caps[cid]
                row = page.locator("table.table tbody tr", has=page.locator("strong", has_text=c["name"]))
                cells = [row.locator("td").nth(i).inner_text().strip() for i in range(3)] if row.count() == 1 else []
                rows[cid] = cells
                want = badge[c["status"]] + (f" · Phase {c['phase']}" if c["status"] != "available" and c["phase"] else "")
                chk[f"model_center_{cid}_badge"] = bool(cells) and cells[1] == want
            results["model_center_rows"] = rows
            chk["model_center_subtitles_current"] = bool(rows["subtitles"]) and "arrives in M7" not in rows["subtitles"][2]
            chk["model_center_phase4_labels"] = all(rows[c] and rows[c][1] == "Not implemented · Phase 4"
                                                    for c in ("text_to_video", "image_to_image"))
            page.get_by_role("tab", name="Generation").click()
            page.wait_for_timeout(300)
            page.locator("table.table").screenshot(path=str(OUT / "m8-s2-model-center-generation.png"))
            page.get_by_role("tab", name="Video").click()
            page.wait_for_timeout(300)
            page.locator("table.table").screenshot(path=str(OUT / "m8-s2-model-center-video.png"))
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            server.kill()

    probe_hits = []
    for state, names in scanned.items():
        for n in names:
            for term, pat in TERMS.items():
                if re.search(pat, n, re.I):
                    hit = {"state": state, "term": term, "control": n}
                    (probe_hits if state.startswith("probe:") else results["matches"]).append(hit)
    results["probe_hits"] = probe_hits
    chk["scanner_catches_an_injected_keyframe_button"] = any(
        h["control"] == "button: Add keyframe" and h["term"] == "keyframes" for h in probe_hits)
    counts = {k: len(v) for k, v in scanned.items()}
    results["counts"] = counts
    chk["video_states_scanned"] = sum(1 for k in counts if k.startswith("video:")) == 5
    chk["probe_removed_before_later_scans"] = all("Add keyframe" not in n for k, v in scanned.items()
                                                  if not k.startswith("probe:") for n in v)
    chk["video_tabs_opened"] = len(results.get("video_tabs", {}).get("nothing_selected", [])) >= 3
    chk["image_tabs_opened"] = {"Analyze", "Auto Edit", "Manual", "Generative"} <= set(results.get("image_tabs", []))
    chk["every_state_has_controls"] = all(v > 5 for k, v in counts.items() if not k.startswith("probe:"))
    chk["no_enabled_control_offers_a_not_built_item"] = results["matches"] == []
    ok = all(chk.values()) and not results["console_errors"]
    results["ok"] = ok
    (OUT / "m8-s2-scope-scan.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"checks": chk, "counts": counts, "matches": results["matches"],
                      "console_errors": results["console_errors"], "ok": ok}, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
