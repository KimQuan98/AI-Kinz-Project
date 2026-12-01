# AI Kinz Studio 2.0: Phase 1 Report (Foundation)

**Branch:** `phase1/foundation` on `KimQuan98/AI-Kinz-Project`, one commit per milestone.
**Date:** 1 December 2026.
**Scope:** `docs/PHASE1_PLAN.md`, including the §10 amendments.

This report covers only what was actually built and run on the development machine (Windows 11, Python 3.12.10, Node 24.14).

---

## 1. Summary

Every Phase 1 exit condition was met, with two exceptions. Both are explained below:
- The old timeline editor was not re-tested in a browser.
- A few frontend lint warnings remain (no errors).

The old app at `/` still works, now with logins, CSRF protection and per-user ownership enforced. The new Studio runs at `/studio`, with eight screens connected to a real `/api/v2` and a persistent job system.

No processing is faked. Every feature that isn't built yet is labelled with the phase that delivers it.

| Area | Result |
|---|---|
| Backend tests (pytest) | **108 passed**, 0 failed |
| Frontend type-check (`tsc -b`, strict) | **0 errors** |
| Frontend lint (oxlint) | **0 errors, 9 warnings** (§5) |
| Frontend production build (Vite) | **Passes**: 335 KB JS (107 KB gzipped) plus bundled fonts |
| Real-browser end-to-end check (Edge via Playwright) | **All checks pass** (`docs/screenshots/phase1/e2e-results.json`) |
| Real server start with real folders | **Passes**: binds `127.0.0.1:5000`, `/studio` redirects to login, anonymous API calls get 401 |
| PyQt desktop app: PyInstaller build and launch | **Passes**: built into a separate folder and the main window opened. v1.0 `dist/` untouched. |

## 2. Commits

| Milestone | Commit | Content |
|---|---|---|
| 1 | `f46ad9f` | Git: `video_editor/` is the repo root; hard-coded secret removed **before** the first commit; `.gitignore`; README |
| 2 | `3fb8419` | Complete, pinned `requirements.txt`, plus `requirements-ai.txt` and `requirements-dev.txt` |
| 3 | `5fa4839` | `studio.db` migrations, storage layout, content-based media validation |
| 4 | `658e842` | Security baseline and per-user ownership for the old UI |
| 5 | `4b29acc` | FFmpeg filter-path escaping fix; failed batch steps no longer reported as complete; processor regression tests |
| 6 | `9a08f2d` | `/api/v2` and the persistent job runner |
| 7 | `3466f42` | React Studio at `/studio`; end-to-end browser check; screenshots |
| 8 | (this commit) | Documentation: this report, `SECURITY.md`, `ARCHITECTURE.md` |

## 3. Completed

### Git and repository
- **One repository.** `video_editor/` is the repo root, and the GitHub history (README, Phase 0 audit, Phase 1 plan) is kept.
  - The outer `AI-Kinz-Project/.git` was backed up to `%USERPROFILE%\.aikinz\backups\outer-AI-Kinz-Project-git-20261201.zip` (531 MB) and then removed.
  - An unconnected empty repo was deleted with the owner's OK.
- **Secret scan.** History and staged files were scanned for keys, tokens, private keys and the old secret: **none found**.
  - No `.db` files, media, model weights or archives are tracked.
  - No licence file was added.
- **Packaging sources stay tracked** (`build/*.spec`, `build.ps1`, `installer.iss`, `version_info.txt`, icons). Only PyInstaller output and logs are ignored.

### Backend
- **`studio.db` (migration 0001):**
  - Tables: projects, media_assets, versions, jobs, job_inputs, job_events and user_settings.
  - Composite `(id, owner_user_id)` foreign keys, CHECK constraints and unique storage paths.
  - Every connection uses WAL, foreign keys and a busy timeout.
  - Migrations are atomic, followed by a foreign-key check.
- **`/api/v2`** (login required, owner taken from the session):
  - me, csrf, capabilities, activity
  - projects: create, list, search, filter, get, rename, soft-delete
  - media: validated upload, metadata, file serving with path containment, remove
  - jobs: list, detail with events, cancel, retry
  - non-secret settings
- **Job runner:**
  - an atomic SQLite claim, and one worker thread with an OS-level single-instance lock
  - per-job FFmpeg tracking with real `-progress`
  - per-job temp folders; output checked, then moved into place in one step
  - failed-job logs kept; temp folders swept at start-up
  - restart recovery that never re-runs jobs automatically and checks outputs before accepting them
  - owner-only cancel and retry
- **`studio:job` Socket.IO events**, sent only to the owner's room.
- **Capabilities report** built from real checks: FFmpeg, libass, rembg, PyTorch, Whisper, ESRGAN weights, Stable Diffusion, CogVideoX. DALL·E 3 and Kling are shown as disabled; text-to-video, image-to-image, OCR and analysis as not implemented.

### Security baseline (all 15 Phase 1 blockers)

1. **Per-installation secret** in `<data dir>/secret_key`, never in the repo.
2. **Logins required** on all v2 routes.
3. **Old routes protected** by a central login guard, plus **ownership** of jobs, queue, uploads, timeline clips, outputs, generation files, previews, deletes and events.
4. **CSRF and origin checks:** Flask-WTF CSRF; Host allow-list; Origin and Referer checks.
5. **Socket.IO** limited to the app's own origin, logged-in users only, events sent per user.
6. **No browser-supplied file paths.** Raw paths are refused, and owner-scoped random asset tokens are used instead.
7. **Server-generated media IDs.**
8. **FFmpeg subtitle-path escaping**, two-level, verified by real renders.
9. **Unique names** for generated files and uploads.
10. **Disconnecting no longer cancels a generation.** Only the owner's explicit cancel does.
11. **`shell=False`** for all new subprocess calls; the existing FFmpeg calls already use it.
12. **Configurable limits** on upload size, duration, pixels and validation time.
13. **Media checked by content**, not just by extension.
14. **No provider keys** in Studio code; cloud generation stays disabled in the Studio.
15. **No databases, credentials, weights or media** in git.

Also done:
- The `music_url` server-side request risk is closed: an allow-list, redirects re-checked, a size cap.
- The open redirect after login is fixed.
- "Forgot password" no longer pretends to send an email.

### Bug found and fixed during testing
- **The old batch pipeline reported empty files as "complete".** It ignored a processor's `False` result. For example, *Sharpen* without PyTorch produced a 0-byte "complete" output. Failed steps now fail the job with a clear message.
- The frozen desktop engine already handled this correctly.

### Frontend
- Fresh Vite + React 19 + strict TypeScript, using the brief's design tokens.
- App shell: sidebar, top bar with live server status, and user menu.
- **The 8 screens:**
  - **Home:** real recent projects, activity and capabilities.
  - **My Projects:** CRUD, search, filter, confirm dialogs.
  - **Image Studio:** project picker, validated upload, preview with fit/100%, original download, versions strip (Phase 2 placeholder), assistant tabs labelled as coming.
  - **Video Studio:** upload, real playback, timeline lanes (Phase 3 placeholder), assistant tabs labelled as coming.
  - **AI Generator:** real provider availability per mode; Generate disabled until Phase 4.
  - **Processing Queue:** live updates, cancel and retry.
  - **AI Model Center:** real capabilities and hardware.
  - **Settings:** stored preferences, data folder, providers notice, sign out.
- Loading, empty and error states on every screen.
- Deep-link refresh works.
- **Fonts and icons are bundled:** the end-to-end check recorded **0 requests to other hosts** from Studio pages.

## 4. Tests actually run

| Suite | What it covers | Result |
|---|---|---|
| `tests/test_security.py` (37) | Anonymous rejection; CSRF (including multipart uploads); Host, Origin and Referer checks; open redirect; fake media; ownership of old-UI jobs, outputs, generation files and timeline clips; files without an owner not served; asset tokens; Socket.IO login and per-user events; disconnect doesn't cancel; another user can't cancel; Deezer allow-list and redirect guard; honest forgot-password page | Pass |
| `tests/test_legacy_routes.py` (9) | Old-UI page with CSRF shim; auth pages; presets, status, upload, timeline and upload-asset response shapes; **real batch video processing** to a validated output; stop is owner-only; failed step reported as a failure | Pass |
| `tests/test_v2_api.py` (17) | v2 login requirement; project CRUD, search, filter and validation; owner taken from the session, not the request body; media upload, validation and serving; **isolation between two users**; settings validation; honest capabilities; path containment; loopback defaults; `/studio` SPA serving, deep links and traversal attempts | Pass |
| `tests/test_migrations.py` (10) | Fresh migration and pragmas; second run does nothing; **failed migration rolled back**; cross-owner media, job input, version and cover blocked; CHECK constraints; unique paths | Pass |
| `tests/test_jobs.py` (15) | Full lifecycle with a checked, atomically-moved output; failure logging; invalid output not committed; unknown type fails honestly; cancel while queued; **cancel while running kills only that job's FFmpeg**; **real progress**; **atomic claim with exactly one winner across 4 threads**; recovery marks interrupted with no re-run; recovery accepts only a *valid* output; retry rules; temp sweep; single-instance worker; owner-scoped job API; owner-only `studio:job` events | Pass |
| `tests/test_processors_regression.py` (19) | Escaping levels; **real subtitle burn-in for 7 awkward Windows paths** (spaces, commas, semicolons, quotes, brackets, Unicode), with frame brightness proving text was drawn; 6 video, 2 image and 1 audio processors; PyTorch-only processors report failure honestly | Pass |
| `tests/test_desktop_smoke.py` (1) | PyQt `MainWindow` builds offscreen | Pass |
| `tests/e2e/capture_screens.py` | Real Edge browser on a real server with throwaway data: register and login through the forms; old UI loads; **old-UI `fetch` + FormData upload works with the CSRF shim**; real image and video upload; 8 screens render on direct load; **video plays** (1280×720); new-project dialog creates and opens a project; responsive layout at 900 px; 0 Studio console errors; 0 requests to other hosts; 0 stuck requests | Pass |
| Manual | Real server with real folders (`/login` 200, `/studio` → login, anonymous `/api/jobs` 401); desktop PyInstaller build and launch | Pass |

## 5. Test failures and how they were resolved

- **Socket.IO test client vs Host check.** Flask-SocketIO's test client always uses the host `localhost`. Tests now add `localhost` through `AIKINZ_ALLOWED_HOSTS`. Real defaults are unchanged and covered by `test_default_hosts_include_loopback`.
- **Escaping unit test.** My first assertion expected the wrong number of backslashes. The real renders passed, and the assertion was corrected to match FFmpeg's documented two-level escaping.
- **`sharpen` and `auto_retouch`** fail without PyTorch, as they did before Phase 1. This revealed the "empty output marked complete" bug (fixed, §3). The tests now expect an honest failure when PyTorch is missing.
- **End-to-end stalls.** 2 of the early runs stalled. The cause was the **test harness**: it piped the server's output and never read the pipe, so the server blocked while writing its request log once the buffer filled. Logging to a file fixed it; 5 of 5 runs have passed since. A normal `python web_server.py` writes to the console and isn't affected.
- **Lint warnings (9, no errors):**
  - 5 are React fast-refresh notes about files that export helpers next to components (development only).
  - 3 are about the `useAsync` hook's state handling.
  - 1 is about the projects search-sync effect.

  None affects behaviour. To be tidied in Phase 2.

## 6. Partially completed or not implemented (by design for Phase 1)

| Item | Status |
|---|---|
| Image analysis, editing plan, versions | Not implemented: **Phase 2**. The UI says so. |
| Video analysis, editable timeline, captions in the Studio | Not implemented: **Phase 3**. The original app's timeline editor remains. |
| Generation inside the Studio | Not implemented: **Phase 4**. The Generator shows real provider availability only. |
| Production job types | None registered yet. The job runner is complete and tested with a test-only FFmpeg job type. |
| Old-UI per-job settings (D3), asynchronous export (D5), per-job FFmpeg tracking (D6), real progress (D8), one processing order (D9) | Done for the **v2 job system**. The old UI's queue keeps its previous behaviour until Phase 3. |
| "All Media" screen (P1) | Not built. Media is browsed per project inside the studios. |
| Language preference | Stored but not applied; the Studio is English-only. The settings screen says so. |
| Light theme | Not available; the settings screen says so. |
| Model download, install and remove | Not available; the Model Center says so. |

## 7. Known limitations and existing issues found

1. ~~**No `ffprobe` on this machine.**~~ **Fixed in the closeout (§10).** `get_media_info()` now falls back to `ffmpeg -i` when ffprobe is missing.
2. **The old timeline editor's interactive flow was not re-tested in a browser.** Its server side is now tested end-to-end with real media (§10); the drag-and-drop UI itself was not driven.
3. **Old-UI upload rejections are silent.** Uploads that fail validation are listed in a new `rejected` field in the response, which the old UI's JavaScript doesn't display. The file just doesn't appear.
4. **Presets are shared by all accounts** (`~/.aikinz/presets.json`). Any user can add or delete custom presets that other users see. Built-in presets can't be deleted.
5. **One generation at a time across all users.** Another user's request gets "busy" (409). One batch queue runs at a time.
6. **Asset tokens live in memory.** After a server restart, a watermark or subtitle file must be uploaded again.
7. **One-time sign-out.** The new installation secret logs everyone out once.
8. **Development server.** The app still runs on Werkzeug's development server (`allow_unsafe_werkzeug`), as before. A production server is scheduled for Phase 6.
9. **Old-UI CDN assets.** The old UI still loads Bootstrap and socket.io from public CDNs, so it needs internet access. The Studio doesn't.

## 8. Remaining security risks

| Risk | Severity (local-first) | Plan |
|---|---|---|
| Old UI still sends Kling keys with each request (approved temporary exception; never logged or stored) | Medium | Windows Credential Manager via keyring before Phase 4 |
| ~~Old-UI **Stop** could kill another user's FFmpeg process~~ | — | **Fixed in the closeout (§10)** |
| No login rate limit or lockout; minimum password length is 6 | Low on localhost | Phase 6 hardening |
| Werkzeug development server | Low on localhost | Production WSGI server (Phase 6) |
| FFmpeg parses untrusted uploads (inherent); validation decodes only the first 2 s | Low | Keep FFmpeg updated; consider sandboxing in Phase 6 |
| Old UI depends on public CDNs (supply chain) | Low | Bundle its assets when the old UI is retired or updated |
| Shared presets (item 4 above) | Low | Per-user presets with the Phase 5 settings work |

## 9. How to run

```powershell
cd "Project AI Generate\video_editor"
.venv\Scripts\python -m pip install -r requirements-dev.txt
cd frontend; npm install; npm run build; cd ..
.venv\Scripts\python web_server.py          # http://127.0.0.1:5000/  and  /studio
.venv\Scripts\python -m pytest tests -q     # 116 tests
.venv\Scripts\python tests\e2e\capture_screens.py   # browser check + screenshots
```

Screenshots of every screen are in `docs/screenshots/phase1/`.

## 10. Phase 1 closeout (after the ChatGPT review)

| Item | Result |
|---|---|
| **A1. Missing ffprobe** | `processors.get_media_info()` uses ffprobe when it is installed, otherwise parses the `ffmpeg -i` header: duration, width/height, fps, audio/video streams (cover-art images are not counted as video). Tested on real files, with and without the fallback forced. **The original timeline was tested end-to-end with real media** (`tests/test_phase1_closeout.py`): upload duration 3.5 s (was 0), resolution 640×360, original preview, automatic 480p proxy (valid, correct duration), auto-cut, and export of an untrimmed + trimmed clip (valid MP4, 4.5 s, 640×360, downloadable). |
| **A2. Legacy FFmpeg ownership** | `processors._run` registers each process under the **operation** running on that thread (`processors.operation(key)`). Each old-UI batch job runs as `legacy-job:<id>`. `/api/stop` kills only the caller's running jobs' processes, and only if the caller owns the running queue. `/api/remove-job` kills only that job's processes, and stops the queue only if it is the caller's. The module-wide kill is gone; `kill_active_proc()` remains for compatibility but can only reach untagged processes. Regression tests run **two users' FFmpeg processes at the same time**: B's Stop and Remove do nothing to A; A's Stop kills only A's process; B's process keeps running; B's Remove kills only B's. |
| **A3. "/register 404"** | **Not a registration bug.** Reproduced in Edge with a response logger: the failing resource was **`/favicon.ico`**, requested by the browser because the old pages declared no icon. Playwright reported it with the *page* URL (`/register`), which made it look like the register route. Registration and login through the real forms both succeed. Fix: the four old pages now link `/static/favicon.svg`, `/favicon.ico` redirects there, and the e2e harness now records the failing resource's URL. |
| **A4. `.env.example`** | Added. Lists every supported `AIKINZ_*` variable with safe defaults and no secrets, and states that the app reads environment variables (it does not load `.env` files itself) and that provider keys are deliberately not configured there. |

Tests after the closeout: **116 passed** (`pytest tests`).
