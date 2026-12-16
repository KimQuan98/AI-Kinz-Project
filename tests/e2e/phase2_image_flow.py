"""
Phase 2 end-to-end check in a real browser (not part of pytest).

Starts web_server.py on a spare port against THROWAWAY data, drives the
installed Microsoft Edge with Playwright through the whole Image Studio
workflow using only the UI:

  upload → Analyse → Build plan → Preview (slider + side by side) → Apply →
  new version appears → Compare with original → download → Manual tab →
  Model Center

and verifies: real findings shown, plan steps shown, preview rendered,
version created by the job worker, original file byte-identical, no browser
console errors, no requests to other hosts.

M8 S7 (plan §11.1, checklist C2) extends it; the checks above are unchanged.
The new checks (all named c2_*) run after the Manual tab:

  - c2_manual_lists_every_operation: the Manual tab lists every operation of
    GET /api/v2/image/operations once; an available one has its "Add" button,
    an unavailable one shows "Unavailable" and the registry's reason.
  - c2_every_available_operation_previews: each operation available on this
    machine, alone in an otherwise empty plan, is added from the Manual tab and
    previewed (a new, loaded preview image; no preview error).
  - c2_version_removed_file_kept: a further version (V2, Sharpen) is applied,
    then removed in the UI. It leaves the strip and the versions list; V1 stays;
    no file is deleted from the project's folder.
  - c2_image_removed_and_restored_with_its_versions: the image is removed from
    the project ("Delete selected…" → Remove) and restored from "Removed files";
    it comes back with V1 ("Morning fix"), and the original is byte-identical.
    (When this check was written, Image Studio had no restore for a single
    removed version; that restore is now checked by c2_removed_version_restored.)
  - c2_removed_version_restored (S7-F3, added before its implementation):
    V2, removed in c2_version_removed_file_kept, is listed under "Removed
    versions" and restored with its Restore button. It is back in the strip
    and the versions list with its id and label, after V1; it is shown; the
    note "Restored “V2 · <label>”." is said in the rail's polite live region;
    the list is empty; the project's files are the same, byte for byte. It
    runs after the image restore, so that the image-restore check above still
    sees V1 alone, as before.
  - c2_permanent_delete_of_an_image_with_versions: "Delete permanently" names
    its versions; afterwards the project has no media and nothing removed, the
    original's versions answer 404, its file answers 404, and the project's
    folder holds no file.

Writes screenshots + e2e-results.json to docs/screenshots/phase2/.
Usage:  .venv\\Scripts\\python tests\\e2e\\phase2_image_flow.py
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "screenshots" / "phase2"
PORT = 5056
BASE = f"http://127.0.0.1:{PORT}"


def make_photo(tmp: Path) -> Path:
    """A real photograph with real problems: underexposed and a blue cast."""
    sys.path.insert(0, str(ROOT / "tests"))
    from imagelib import cast, ev, photo, save
    from skimage import data  # noqa: F401  (bundled sample photos)
    import numpy as np
    img = cast(ev(photo("coffee"), -1.2), (0.86, 1.0, 1.2))
    big = np.asarray(__import__("PIL.Image", fromlist=["Image"]).fromarray(img).resize((1500, 1000)))
    return save(big, tmp / "morning-coffee.jpg", quality=92)


def wait_up(url, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url + "/login", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("server did not start")


C2_CHECKS = ("c2_manual_lists_every_operation", "c2_every_available_operation_previews",
             "c2_version_removed_file_kept", "c2_image_removed_and_restored_with_its_versions",
             "c2_permanent_delete_of_an_image_with_versions", "c2_removed_version_restored")


def project_files(data_dir: Path, pid: str) -> list:
    """Every file in the project's folder (data/media/<owner>/<project>), relative to it."""
    out = []
    for d in (data_dir / "media").glob(f"*/{pid}"):
        out += sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file())
    return out


def c2_steps(page, proj, photo_path: Path, data_dir: Path, results: dict) -> None:
    """M8 S7 (C2): the checks named in the docstring. Each starts False and is set once proven."""
    import re
    chk = results["checks"]
    for k in C2_CHECKS:
        chk[k] = False
    notes = results.setdefault("c2", {})
    pid = proj["id"]
    api = lambda path: page.evaluate("async (p) => { const r = await fetch(p); "  # noqa: E731
                                     "return {status: r.status, body: r.ok ? await r.json() : null} }", path)
    original_hash = hashlib.sha256(photo_path.read_bytes()).hexdigest()
    auto_tab = page.get_by_role("tab", name=re.compile(r"^Auto Edit"))
    manual_tab = page.get_by_role("tab", name="Manual")

    # 1. The Manual tab against the registry.
    registry = api("/api/v2/image/operations")["body"]["operations"]
    manual_tab.click()
    page.wait_for_selector(".op-row")
    rows = page.evaluate("""() => [...document.querySelectorAll('.op-row')].map(r => ({
        label: r.querySelector('strong')?.textContent.trim(),
        add: [...r.querySelectorAll('button')].map(b => b.getAttribute('aria-label')),
        unavailable: !!r.querySelector('.badge.warn') && r.querySelector('.badge.warn').textContent.trim() === 'Unavailable',
        text: [...r.querySelectorAll('p')].map(p => p.textContent.trim())}))""")
    by_label = {}
    for r in rows:
        by_label.setdefault(r["label"], []).append(r)
    listing = []
    for op in registry:
        found = by_label.get(op["label"], [])
        row = found[0] if len(found) == 1 else None
        if op["available"]:
            ok = bool(row) and row["add"] == [f"Add {op['label']}"] and not row["unavailable"]
        else:
            ok = bool(row) and row["add"] == [] and row["unavailable"] and op["unavailable_reason"] in row["text"]
        listing.append({"id": op["id"], "label": op["label"], "available": op["available"],
                        "reason": op.get("unavailable_reason"), "rows_found": len(found), "ok": ok})
    notes["manual_listing"] = listing
    notes["rows_not_in_registry"] = sorted(set(by_label) - {op["label"] for op in registry})
    chk["c2_manual_lists_every_operation"] = (len(rows) == len(registry) and all(x["ok"] for x in listing)
                                             and not notes["rows_not_in_registry"])

    # 2. Each available operation alone: empty the plan, add it, preview it.
    def plan_labels():
        return page.locator(".plan-step .plan-step-head strong").all_inner_texts()

    auto_tab.click()
    page.wait_for_timeout(300)
    for _ in range(40):
        btn = page.locator('.plan-step button[aria-label^="Remove "]')
        if btn.count() == 0:
            break
        btn.first.click()
        page.wait_for_timeout(150)
    notes["plan_emptied"] = plan_labels() == []
    previews, last_src = [], None
    for op in [o for o in registry if o["available"]]:
        rec = {"id": op["id"], "label": op["label"], "ok": False}
        try:
            manual_tab.click()
            page.get_by_role("button", name=f"Add {op['label']}", exact=True).click()
            page.wait_for_timeout(300)                      # adding switches to Auto Edit
            rec["plan"] = plan_labels()
            page.get_by_role("button", name="Preview", exact=True).click()
            t0 = time.time()
            page.wait_for_function(
                """(prev) => {
                    if (document.querySelector('.preview-status .form-error')) return true;
                    const i = document.querySelector('.compare-slider img.compare-after');
                    return !!i && i.complete && i.naturalWidth > 0 && i.src !== prev &&
                           !document.querySelector('.preview-status');
                }""", arg=last_src, timeout=180000)
            rec["seconds"] = round(time.time() - t0, 2)
            err_el = page.locator(".preview-status .form-error")
            rec["error"] = err_el.inner_text() if err_el.count() else None
            src = page.evaluate("() => document.querySelector('.compare-slider img.compare-after')?.src ?? null")
            rec["new_image"] = bool(src) and src != last_src
            last_src = src or last_src
            rec["ok"] = rec["plan"] == [op["label"]] and rec["error"] is None and rec["new_image"]
            page.get_by_role("button", name="Close preview").click()
            page.get_by_role("button", name=f"Remove {op['label']}", exact=True).click()
            page.wait_for_timeout(200)
        except Exception as exc:                            # recorded; the check stays False
            rec["exception"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        previews.append(rec)
    notes["previews"] = previews
    chk["c2_every_available_operation_previews"] = bool(previews) and all(p["ok"] for p in previews)
    page.screenshot(path=str(OUT / "32-m8-manual-previews-done.png"))

    # 3. A further version, then remove it: the file stays.
    manual_tab.click()
    page.get_by_role("button", name="Add Sharpen", exact=True).click()
    page.get_by_role("button", name=re.compile(r"^Apply 1 step$")).click()
    page.wait_for_selector("role=option[name=/^V2/]", timeout=120000)
    page.wait_for_timeout(800)
    orig = next(m for m in api(f"/api/v2/projects/{pid}")["body"]["media"] if m["role"] == "original")
    before = api(f"/api/v2/media/{orig['id']}/versions")["body"]["versions"]
    files_before = project_files(data_dir, pid)
    page.get_by_role("option", name=re.compile(r"^V2")).click()
    page.locator(".version-actions").get_by_role("button", name="Remove").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    page.wait_for_function("() => ![...document.querySelectorAll('[role=option]')].some(o => /^V2/.test(o.textContent.trim()))",
                           timeout=15000)
    after = api(f"/api/v2/media/{orig['id']}/versions")["body"]["versions"]
    files_after = project_files(data_dir, pid)
    notes["version_remove"] = {"versions_before": [v.get("label") for v in before],
                               "versions_after": [v.get("label") for v in after],
                               "files_before": len(files_before), "files_after": len(files_after),
                               "files_gone": sorted(set(files_before) - set(files_after))}
    chk["c2_version_removed_file_kept"] = (len(before) == 2 and [v.get("label") for v in after] == ["Morning fix"]
                                          and set(files_before) <= set(files_after))

    # 4. Remove the image from the project, then restore it.
    page.get_by_role("option", name="Original").click()
    page.get_by_role("button", name="Delete selected…").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove", exact=True).click()
    page.wait_for_selector("text=No images in this project yet.", timeout=15000)
    removed_listed = api(f"/api/v2/projects/{pid}")["body"]["media"]
    page.get_by_role("button", name=re.compile(r"^Removed files \(1")).click()
    page.get_by_role("button", name="Restore").click()
    page.wait_for_selector(".rail-list .thumb img", timeout=15000)
    page.wait_for_selector("role=option[name=/^V1/]", timeout=15000)
    restored = api(f"/api/v2/projects/{pid}")["body"]["media"]
    vr = api(f"/api/v2/media/{orig['id']}/versions")["body"]["versions"]
    rhash = page.evaluate("""async (url) => { const b = await (await fetch(url)).arrayBuffer();
        const h = await crypto.subtle.digest('SHA-256', b);
        return Array.from(new Uint8Array(h)).map(x => x.toString(16).padStart(2, '0')).join('') }""", orig["url"])
    notes["image_remove_restore"] = {"originals_while_removed": [m["id"] for m in removed_listed if m["role"] == "original"],
                                     "originals_after_restore": [m["id"] for m in restored if m["role"] == "original"],
                                     "versions_after_restore": [v.get("label") for v in vr],
                                     "original_hash_equal": rhash == original_hash}
    chk["c2_image_removed_and_restored_with_its_versions"] = (
        notes["image_remove_restore"]["originals_while_removed"] == []
        and notes["image_remove_restore"]["originals_after_restore"] == [orig["id"]]
        and [v.get("label") for v in vr] == ["Morning fix"] and rhash == original_hash)

    # 4b. S7-F3: restore V2 (removed in step 3) from "Removed versions".
    def file_hashes():
        out = {}
        for d in (data_dir / "media").glob(f"*/{pid}"):
            for f in d.rglob("*"):
                if f.is_file():
                    out[f.relative_to(d).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
        return out
    v2 = before[1] if len(before) == 2 else {}
    rec = {"v2": {"id": v2.get("id"), "label": v2.get("label")}}
    try:
        hashes_before = file_hashes()
        listed = api(f"/api/v2/media/{orig['id']}/versions")["body"].get("removed_versions")
        rec["removed_listed"] = [v.get("id") for v in listed] if listed is not None else None
        page.get_by_role("button", name=re.compile(r"^Removed versions \(1\)")).click(timeout=10000)
        page.get_by_role("button", name="Restore V2", exact=True).click(timeout=10000)
        page.wait_for_selector("role=option[name=/^V2/]", timeout=15000)
        page.wait_for_timeout(600)
        body = api(f"/api/v2/media/{orig['id']}/versions")["body"]
        rec["versions_after"] = [(v.get("id"), v.get("label")) for v in body["versions"]]
        rec["removed_after"] = body.get("removed_versions")
        rec["selected"] = page.evaluate("() => document.querySelector('.versions [role=option][aria-selected=true]')"
                                        "?.textContent.trim() ?? null")
        rec["note"] = page.locator(".rail-note span").first.inner_text() if page.locator(".rail-note span").count() else None
        rec["live"] = page.locator("[data-testid=rail-note-live]").inner_text()
        rec["v2_file_status"] = page.evaluate("async (u) => (await fetch(u)).status", v2.get("media", {}).get("url"))
        rec["files_same"] = file_hashes() == hashes_before
        want_note = f"Restored “V2 · {v2.get('label')}”." if v2.get("label") else "Restored “V2”."
        rec["ok"] = (rec["removed_listed"] == [v2.get("id")]
                     and rec["versions_after"] == [(before[0]["id"], "Morning fix"), (v2.get("id"), v2.get("label"))]
                     and rec["removed_after"] == [] and (rec["selected"] or "").startswith("V2")
                     and rec["note"] == want_note and rec["live"] == want_note
                     and rec["v2_file_status"] == 200 and rec["files_same"])
    except Exception as exc:                            # recorded; the check stays False
        rec["exception"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        rec["ok"] = False
    notes["version_restore"] = rec
    chk["c2_removed_version_restored"] = rec["ok"]
    page.screenshot(path=str(OUT / "34-m8-version-restored.png"))

    # 5. Delete the image permanently, with its versions.
    page.get_by_role("button", name="Delete selected…").click()
    dlg = page.get_by_role("dialog")
    page.wait_for_function("() => /edited version/.test(document.querySelector('[role=dialog] .delete-choice.danger')?.textContent || '')",
                           timeout=15000)
    offer = dlg.locator(".delete-choice.danger").inner_text()
    dlg.get_by_role("button", name="Delete permanently").click()
    dlg.get_by_role("button", name="Yes, delete").click()
    page.wait_for_selector(".rail-note >> text=/^Deleted “morning-coffee.jpg”/", timeout=30000)
    note = page.locator(".rail-note span").first.inner_text()
    proj_after = api(f"/api/v2/projects/{pid}")["body"]["media"]
    removed_after = api(f"/api/v2/projects/{pid}/removed")
    # The two expected 404s are asked outside the page (same session), so that the
    # browser does not log them as console errors of the page (first run, 110).
    versions_status = page.request.get(f"{BASE}/api/v2/media/{orig['id']}/versions").status
    file_status = page.request.get(BASE + orig["url"] if orig["url"].startswith("/") else orig["url"]).status
    left = project_files(data_dir, pid)
    notes["permanent_delete"] = {"offer": offer, "note": note, "media_after": len(proj_after),
                                 "removed_after": removed_after, "versions_status": versions_status,
                                 "original_file_status": file_status, "files_left": left}
    chk["c2_permanent_delete_of_an_image_with_versions"] = (
        "edited version" in offer and note.startswith("Deleted “morning-coffee.jpg” and ")
        and proj_after == [] and versions_status == 404 and file_status == 404 and left == []
        and removed_after["status"] == 200 and (removed_after["body"] or {}).get("media") == [])
    page.screenshot(path=str(OUT / "33-m8-permanently-deleted.png"))


def main() -> int:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_e2e2_"))
    data_dir = tmp / "data"
    yunet = Path.home() / ".aikinz" / "models" / "face_detection_yunet_2023mar.onnx"
    if yunet.exists():
        (data_dir / "models").mkdir(parents=True, exist_ok=True)
        shutil.copy(yunet, data_dir / "models" / yunet.name)
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(data_dir),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    env.pop("AIKINZ_DISABLE_WORKER", None)
    photo_path = make_photo(tmp)
    log_path = tmp / "server.log"
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(log_path, "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "external_requests": [], "checks": {}}
    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
            page = ctx.new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(
                f"page {page.url}: {m.text} [resource: {(m.location or {}).get('url', '?')}]"))
            page.on("request", lambda r: not r.url.startswith(("blob:", "data:"))
                    and (urlsplit(r.url).hostname or "") not in ("127.0.0.1", "localhost")
                    and "/studio" in page.url and results["external_requests"].append(r.url))

            # account
            page.goto(f"{BASE}/register"); page.wait_for_timeout(2500)
            page.fill("input[name=username]", "maya"); page.fill("input[name=email]", "maya@example.test")
            page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
            page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(1200)
            page.goto(f"{BASE}/login"); page.wait_for_timeout(2500)
            page.fill("input[name=identifier]", "maya"); page.fill("input[name=password]", "secret123")
            page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")   # / now forwards to the Studio

            token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
            proj = page.request.post(f"{BASE}/api/v2/projects", headers={"X-CSRFToken": token, "Origin": BASE},
                                     data={"name": "Café Shoot", "kind": "image"}).json()["project"]

            # upload through the UI
            page.goto(f"{BASE}/studio/image?project={proj['id']}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", str(photo_path))
            page.wait_for_selector(".rail-list .thumb img", timeout=30000)
            page.wait_for_timeout(800)
            results["checks"]["upload_via_ui"] = True

            # analyse
            page.get_by_role("button", name="Analyse image").click()
            page.wait_for_selector(".finding", timeout=60000)
            page.wait_for_timeout(600)
            titles = [t for t in page.locator(".finding .finding-head strong").all_inner_texts() if t]
            results["findings_shown"] = titles
            results["checks"]["analysis_findings"] = any("cast" in t.lower() for t in titles) and \
                any(("dark" in t.lower()) or ("underexposed" in t.lower()) for t in titles)
            page.screenshot(path=str(OUT / "20-analysis.png"))

            # plan
            page.get_by_role("button", name="Build an edit plan from this").click()
            page.wait_for_selector(".plan-step", timeout=60000)
            page.wait_for_timeout(500)
            steps = page.locator(".plan-step .plan-step-head strong").all_inner_texts()
            results["plan_steps"] = steps
            results["checks"]["plan_has_wb_and_exposure"] = "White balance" in steps and "Exposure" in steps
            page.screenshot(path=str(OUT / "21-plan.png"))

            # preview
            page.get_by_role("button", name="Preview", exact=True).click()
            page.wait_for_selector(".compare-slider img.compare-after", timeout=60000)
            page.wait_for_timeout(900)
            results["checks"]["preview_rendered"] = page.evaluate(
                "() => { const i = document.querySelector('.compare-after'); return i && i.naturalWidth > 0 }")
            page.screenshot(path=str(OUT / "22-preview-slider.png"))
            page.get_by_role("button", name="Side by side").click()
            page.wait_for_timeout(700)
            page.screenshot(path=str(OUT / "23-preview-side-by-side.png"))
            page.get_by_role("button", name="Slider").click()

            # tweak a parameter → preview refreshes automatically
            slider = page.locator(".plan-step input[type=range]").first
            slider.focus(); slider.press("ArrowRight"); slider.press("ArrowRight")
            page.wait_for_timeout(2500)
            results["checks"]["preview_auto_refresh"] = page.locator("text=The plan changed since this preview").count() == 0

            # apply → job → version
            page.get_by_role("button", name="Apply").click()
            page.wait_for_selector("role=option[name=/^V1/]", timeout=120000)
            page.wait_for_timeout(1200)
            results["checks"]["version_created"] = True
            page.screenshot(path=str(OUT / "24-version-created.png"))
            page.get_by_role("button", name="Compare with original").click()
            page.wait_for_timeout(900)
            page.screenshot(path=str(OUT / "25-compare-with-original.png"))

            # original preserved: download it and compare bytes with what we uploaded
            vs = page.evaluate("""async (pid) => {
                const p = await (await fetch('/api/v2/projects/' + pid)).json();
                const o = p.media.find(m => m.role === 'original');
                const v = await (await fetch('/api/v2/media/' + o.id + '/versions')).json();
                const buf = await (await fetch(o.url)).arrayBuffer();
                const h = await crypto.subtle.digest('SHA-256', buf);
                return {hash: Array.from(new Uint8Array(h)).map(b => b.toString(16).padStart(2, '0')).join(''),
                        versions: v.versions.length, label: v.versions[0] && v.versions[0].label,
                        vsize: v.versions[0] && [v.versions[0].media.width, v.versions[0].media.height]};
            }""", proj["id"])
            results["version_info"] = vs
            results["checks"]["original_unchanged"] = vs["hash"] == hashlib.sha256(photo_path.read_bytes()).hexdigest()
            results["checks"]["version_full_resolution"] = vs["vsize"] == [1500, 1000]

            # rename the version, then export it as a 1080 px JPEG and download it
            page.get_by_role("button", name="Rename").click()
            page.fill("#v-label", "Morning fix")
            page.locator(".dialog button[type=submit]").click()
            page.wait_for_selector("text=Morning fix", timeout=15000)
            results["checks"]["rename_version"] = True
            page.locator(".version-actions").get_by_role("button", name="Export").click()
            page.select_option("#ex-size", "1080")
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "28-export-dialog.png"))
            page.locator(".dialog button[type=submit]").click()
            page.wait_for_selector(".export-row", timeout=120000)
            page.wait_for_timeout(600)
            page.screenshot(path=str(OUT / "29-export-done.png"))
            with page.expect_download() as dl:
                page.locator(".export-row").first.click()
            saved = tmp / "downloaded.jpg"
            dl.value.save_as(saved)
            from PIL import Image
            with Image.open(saved) as im:
                results["export_download"] = [im.format, im.size]
                results["checks"]["export_download"] = im.format == "JPEG" and max(im.size) == 1080

            # Generative: replace the background of the original with U2Net, preview it
            page.get_by_role("option", name="Original").click()
            page.get_by_role("tab", name="Generative").click()
            page.wait_for_selector(".gen-card")
            page.wait_for_timeout(700)
            page.screenshot(path=str(OUT / "30-generative-tab.png"))
            page.locator(".gen-card").nth(1).get_by_role("button", name="Add to plan").click()
            page.wait_for_selector("text=Replace background", timeout=10000)
            page.get_by_role("button", name="Preview", exact=True).click()
            page.wait_for_selector(".compare-slider img.compare-after", timeout=120000)
            page.wait_for_timeout(900)
            results["checks"]["generative_preview"] = True
            page.screenshot(path=str(OUT / "31-replace-background-preview.png"))
            page.get_by_role("button", name="Close preview").click()

            page.get_by_role("tab", name="Manual").click()
            page.wait_for_timeout(500)
            page.screenshot(path=str(OUT / "26-manual-operations.png"))

            c2_steps(page, proj, photo_path, data_dir, results)

            page.goto(f"{BASE}/studio/models")
            page.wait_for_selector("text=Downloadable models")
            page.wait_for_timeout(1500)
            page.screenshot(path=str(OUT / "27-model-center.png"))
            browser.close()
    except Exception as exc:
        results["error"] = f"{type(exc).__name__}: {str(exc)[:400]}"
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            pass
        results["server_log_tail"] = log_path.read_text(encoding="utf-8", errors="replace")[-2500:]
    (OUT / "e2e-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in results.items() if k != "server_log_tail"}, indent=2))
    bad = results.get("error") or results["console_errors"] or results["external_requests"] or \
        not all(results["checks"].values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
