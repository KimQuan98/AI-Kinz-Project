"""
Remove / restore / delete permanently in a real browser (not part of pytest).

  * Video Studio: "Delete selected…" → Remove keeps the file, shows it under
    "Removed files"; Restore brings it back; Delete permanently removes the
    file from disk; a file used by a sequence cannot be deleted permanently.
  * Image Studio: the same dialog is there.
  * Deleting a project with "also delete all its files" removes its folder.

Writes screenshots + delete-flow-results.json to docs/screenshots/phase3/.
Usage:  .venv\\Scripts\\python tests\\e2e\\delete_flow_check.py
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
OUT = ROOT / "docs" / "screenshots" / "phase3"
PORT = 5059
BASE = f"http://127.0.0.1:{PORT}"


def make_media(tmp: Path) -> dict:
    sys.path.insert(0, str(ROOT))
    from processors import FFMPEG
    out = {}
    for name, freq in (("interview.mp4", 300), ("b-roll.mp4", 500)):
        p = tmp / name
        subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=3",
                        "-f", "lavfi", "-i", f"sine=frequency={freq}:duration=3", "-shortest",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(p)], check=True)
        out[name] = p
    img = tmp / "photo.png"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=800x600:d=1",
                    "-frames:v", "1", str(img)], check=True)
    out["photo.png"] = img
    return out


def wait_up(url, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url + "/login", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("server did not start")


def main() -> int:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="aikinz_del_"))
    data = tmp / "data"
    env = {**os.environ, "AIKINZ_PORT": str(PORT), "AIKINZ_DATA_DIR": str(data),
           "AIKINZ_USERS_DB": str(tmp / "users.db"), "AIKINZ_UPLOAD_DIR": str(tmp / "uploads"),
           "AIKINZ_OUTPUT_DIR": str(tmp / "output"), "AIKINZ_GEN_DIR": str(tmp / "gen")}
    files = make_media(tmp)
    log_path = tmp / "server.log"
    server = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=env,
                              stdout=open(log_path, "w"), stderr=subprocess.STDOUT)
    results = {"console_errors": [], "checks": {}}
    chk = results["checks"]

    def originals():
        return sorted(p.name.split("_")[0] for p in (data / "media").rglob("originals/*") if p.is_file())

    try:
        wait_up(BASE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
            page.on("console", lambda m: m.type == "error" and results["console_errors"].append(m.text))
            page.goto(f"{BASE}/register"); page.wait_for_timeout(2500)
            page.fill("input[name=username]", "maya"); page.fill("input[name=email]", "maya@example.test")
            page.fill("input[name=password]", "secret123"); page.fill("input[name=confirm]", "secret123")
            page.press("input[name=confirm]", "Enter"); page.wait_for_timeout(1200)
            page.goto(f"{BASE}/login"); page.wait_for_timeout(2500)
            page.fill("input[name=identifier]", "maya"); page.fill("input[name=password]", "secret123")
            page.press("input[name=password]", "Enter"); page.wait_for_url(f"{BASE}/studio**")   # / now forwards to the Studio
            token = page.evaluate("async () => (await (await fetch('/api/v2/csrf')).json()).token")
            hdr = {"X-CSRFToken": token, "Origin": BASE}
            proj = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                     data={"name": "Trip edit", "kind": "video"}).json()["project"]

            page.goto(f"{BASE}/studio/video?project={proj['id']}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", [str(files["interview.mp4"]), str(files["b-roll.mp4"])])
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 2", timeout=30000)
            chk["two_files_on_disk"] = originals() == ["b-roll", "interview"]

            # 1. Remove keeps the file and lists it under Removed files.
            page.get_by_role("button", name="Select interview.mp4").click()
            page.get_by_role("button", name="Delete selected…").click()
            page.wait_for_selector(".delete-choice.danger >> text=frees")
            page.screenshot(path=str(OUT / "10-delete-dialog.png"))
            page.get_by_role("button", name="Remove", exact=True).click()
            page.wait_for_selector(".removed-toggle")
            chk["remove_keeps_file"] = (page.locator(".rail-list .thumb").count() == 1
                                        and originals() == ["b-roll", "interview"])
            page.locator(".removed-toggle").click()
            page.screenshot(path=str(OUT / "11-removed-files.png"))

            # 2. Restore brings it back.
            page.get_by_role("button", name="Restore").click()
            page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 2", timeout=10000)
            chk["restore_works"] = page.locator(".removed-toggle").count() == 0

            # 3. A file used by a sequence cannot be deleted permanently.
            media = page.request.get(f"{BASE}/api/v2/projects/{proj['id']}").json()["media"]
            broll = next(m for m in media if m["filename"] == "b-roll.mp4")
            seq = page.request.post(f"{BASE}/api/v2/projects/{proj['id']}/sequences", headers=hdr,
                                    data={"name": "Cut 1"}).json()
            t = seq["timeline"]
            t["tracks"][0]["items"].append({"id": "c_a", "media_id": broll["id"], "start_us": 0,
                                            "in_us": 0, "out_us": 1_000_000})
            r = page.request.put(f"{BASE}/api/v2/sequences/{seq['sequence']['id']}/timeline", headers=hdr,
                                 data={"base_revision": 1, "timeline": t})
            chk["sequence_saved"] = r.ok
            page.get_by_role("button", name="Select b-roll.mp4").click()
            page.get_by_role("button", name="Delete selected…").click()
            page.wait_for_selector(".delete-choice.danger .delete-blocked")
            blocked_btn = page.get_by_role("button", name="Delete permanently")
            chk["used_file_is_protected"] = (blocked_btn.is_disabled()
                                             and "Cut 1" in page.locator(".delete-choice.danger .delete-blocked").inner_text())
            page.screenshot(path=str(OUT / "12-delete-blocked.png"))
            page.get_by_role("button", name="Cancel").click()

            # 4. Delete permanently removes the file from disk.
            page.get_by_role("button", name="Select interview.mp4").click()
            page.get_by_role("button", name="Delete selected…").click()
            page.wait_for_selector(".delete-choice.danger >> text=frees")
            page.get_by_role("button", name="Delete permanently").click()
            page.get_by_role("button", name="Yes, delete").click()
            page.wait_for_selector(".rail-note >> text=freed")
            results["purge_note"] = page.locator(".rail-note").inner_text()
            # the note can appear just before the media list refreshes
            try:
                page.wait_for_function("() => document.querySelectorAll('.rail-list .thumb').length === 1", timeout=5000)
            except Exception:
                pass
            results["after_purge"] = {"originals": originals(), "thumbs": page.locator(".rail-list .thumb").count()}
            chk["purge_removes_file"] = (originals() == ["b-roll"] and page.locator(".rail-list .thumb").count() == 1)
            page.screenshot(path=str(OUT / "13-deleted-permanently.png"))

            # 5. Image Studio has the same controls.
            iproj = page.request.post(f"{BASE}/api/v2/projects", headers=hdr,
                                      data={"name": "Photos", "kind": "image"}).json()["project"]
            page.goto(f"{BASE}/studio/image?project={iproj['id']}")
            page.wait_for_selector(".dropzone")
            page.set_input_files("input[type=file]", str(files["photo.png"]))
            page.wait_for_selector(".rail-list .thumb img", timeout=20000)
            page.get_by_role("button", name="Delete selected…").click()
            page.wait_for_selector(".delete-choice.danger >> text=frees")
            page.get_by_role("button", name="Delete permanently").click()
            page.get_by_role("button", name="Yes, delete").click()
            page.wait_for_selector(".rail-note >> text=freed")
            chk["image_studio_delete"] = page.locator(".rail-list .thumb").count() == 0

            # 6. Delete a project together with its files.
            page.goto(f"{BASE}/studio/video?project={proj['id']}")
            page.wait_for_selector(".rail-list .thumb")
            page.get_by_role("button", name="Delete project Trip edit").click()
            page.get_by_label("Also delete all its files permanently", exact=False).check()
            page.screenshot(path=str(OUT / "14-delete-project.png"))
            page.get_by_role("button", name="Delete project and files").click()
            page.wait_for_selector(".rail-note >> text=freed")
            pdir = next((data / "media").iterdir()) / proj["id"]
            listed = [p["id"] for p in page.request.get(f"{BASE}/api/v2/projects").json()["projects"]]
            chk["project_purge_removes_folder"] = not pdir.exists() and proj["id"] not in listed
            browser.close()
    except Exception as exc:
        results["error"] = f"{type(exc).__name__}: {str(exc)[:500]}"
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            pass
        results["server_log_tail"] = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
    (OUT / "delete-flow-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in results.items() if k != "server_log_tail"}, indent=2))
    bad = results.get("error") or results["console_errors"] or not all(results["checks"].values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
