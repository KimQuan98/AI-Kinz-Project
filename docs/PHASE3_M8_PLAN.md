# Phase 3 / M8: Integration and Testing — implementation plan and test strategy

Status: **revision 1, for review. Planning only: M8 implementation is NOT authorised.**

- **Basis:** M7 was formally accepted by the owner after the independent review of `96352a0` (accepted HEAD `96352a0829480ffead3aff02734e92a660853cda`, branch `phase3/video-studio`). This plan is on branch `m8/plan`, made from that commit.
- **Authority:** `PHASE3_PLAN.md` §10 (the M8 row and the release gates approved after M3) is the authoritative scope. The owner's M8 planning brief of 2026-12-10 (items A–K) restates it. Where the two differ, or where the repository has changed since the row was written (the old UI and the desktop app were removed on 2026-12-03), this plan says so and asks (§16, Q1–Q12).
- **What this commit changes:** this document, plus the M7/M8 status in `PHASE3_PLAN.md`, `PHASE3_REPORT.md` and the heading of `ARCHITECTURE.md`. **No application code, test or dependency is changed.**
- **Implementation** starts only after this plan is independently reviewed and formally approved by the owner. Reels & Shorts and Phase 4 stay outside M8.

**What M8 is:**
- proof, in a real browser, that the parts built in M1–M7 work together;
- a sweep of the security of every Phase 3 route and integration;
- the regression of what must keep working (Image Studio, the parts of the old app that were kept);
- the six release gates approved after M3, each measured against a threshold set in this plan before the run.

**What M8 is not:** new features. M8 adds tests, measurements, documentation and the dependency or label corrections that a gate requires. When a gate finds a defect, the fix is made in its own commit with a test that fails before it, and is reported (§4.0). Accepted M1–M7 behaviour is not refactored.

**How to read the findings.** §2 separates what was **found in the repository** (with the command or file that shows it) from what is **proposed** (§3 onwards). The status words are the Phase 3 ones: *Implemented and verified*, *Implemented but not sufficiently verified*, *Partial*, *Not implemented*, *Not applicable*.

---

## 1. Executive summary and objectives

**Where the project stands (found).** M1–M7 are built and formally accepted. The last full regression at `96352a0` passed:
- pytest: 1,465 passed and 37 skipped, plus 52 transcription tests;
- Vitest: 446 tests;
- tsc, oxlint (0 warnings) and the build;
- all 25 browser suites: every check passed, no console errors.

**Gaps (found).** The M8 work is mostly gaps between separately tested parts:
1. **No single browser run of the whole flow.** Upload → arrange → captions → audio → render → reload → reopen → render again is covered piece by piece, by different suites, but never as one flow (§2.4).
2. **No route-by-route security check.** Login, CSRF, Host, Origin and Referer are tested in general, and ownership is tested per feature. But there is no test that lists all 84 routes and fails when one is not covered (§2.3).
3. **The 4-hour / 2,000-clip gate has not been measured as required.** M5 measured scroll and zoom only, through requestAnimationFrame intervals in headless Edge. That does not measure input responsiveness, and load time, selection, editing, memory, autosave and stability were not measured (§2.5).
4. **Render correctness is measured for 1 of 21 transition types and for 1 of 7 looks** (plus brightness) (§2.6).
5. **The accessibility scan stops at M6.** It does not cover the M7 controls (Export manager, transition inspector, picture controls, render history) or the pages outside the Video Studio (§2.7).
6. **The `remove_silence` regression test, an approved release gate, does not exist.** The function now has no caller (§2.8).
7. **`pip-audit` finds 30 advisories, all in `filelock` 4.2.11.** That version is pinned in the optional ASR hash lock, and 4.2.12 fixes them. `npm audit` is clean (§2.9).
8. **One capability label is out of date.** "Caption burn-in into an exported video" is still marked *not implemented*, "arrives in M7" (§2.10).
9. **Brief items D and E no longer have their subject.** The old web UI and the PyQt desktop app were removed in `c99ef68` at the owner's request (§2.2, Q1–Q2).

**Objectives.** Close each gap with a test or a measurement that has a threshold set in advance, make only the corrections a gate needs, and finish with the acceptance checklist (§15). Every row of the checklist names its evidence.

---

## 2. Current repository and architecture audit (found, at `96352a0`)

Method: the files were read and the commands listed were run on the owner's machine (Windows 11, Python 3.12.10, Ryzen 7 7800X3D, 16 threads, 31 GB, Edge 158, FFmpeg 9.0.2 from imageio-ffmpeg). Nothing here is assumed complete because its unit tests pass: each row says what the evidence actually covers.

### 2.1 Components

| Component | Where | Evidence found |
|---|---|---|
| Phase 1 core: accounts, CSRF, Host/Origin/Referer checks, projects, media, jobs, Socket.IO | `web_server.py`, `studio_api/{api,security,sockets,storage,db}.py`, `studio_api/jobs/` | `tests/test_security.py` (17), `test_v2_api.py` (14), `test_jobs.py` (15), `test_runner_lanes.py` (9), `test_serving.py` (11), `test_phase1_closeout.py` |
| Phase 2 Image Studio | `studio_api/image_api.py` (13 routes), `studio_api/image/`, `frontend/src/features/image/`, `pages/ImageStudio` | 70 pytest tests in 8 `test_image_*.py` files; browser suite `phase2_image_flow.py` |
| Phase 3 Video Studio | `studio_api/video_api.py` (44 routes), `studio_api/video/` (timeline, sequences, compiler, render, render_job, audiograph, captions, transcription, analysis, cutplan), `frontend/src/features/video/`, `pages/VideoStudio` | pytest files among the 57 in `tests/`; 22 browser suites (`tests/e2e/phase3_*`, `delete_flow_check`, `upload_progress_check`, `capture_screens`); Vitest 21 files |
| Database | `studio_api/migrations/0001`–`0008` | `test_migrations.py`: fresh install, upgrades and the 0008 data migration |
| Render compiler and renderer | `studio_api/video/compiler.py`, `render.py`, `render_job.py` | `test_render_compiler.py` (27), `test_render_measured.py` (21, decoded frames and samples), `test_render_jobs.py`, `test_render_retry.py`, `test_render_delete.py`, `test_audio_groups.py` |
| Browser automation | Playwright driving the installed Edge; each suite starts `web_server.py` on its own port with throwaway data | 25 suites, each writing a results JSON and screenshots to `docs/screenshots/` |
| Accessibility | axe-core 4.14.1 (dev dependency) injected by `phase3_m6_keyboard_a11y.py` (30 scans), `phase3_m6_flow.py`, `phase3_m5_flow.py` | Gate in M6: 0 serious and 0 critical |
| Performance | `tests/e2e/m5_timeline_perf.py` (4 h, 2,000 items), `tests/perf_video_analysis.py`, `tests/perf_transcribe.py` | `docs/screenshots/phase3/m5-perf-{before,after}.json`, `m4-performance.json` |
| Dependency control | `requirements.txt`, `requirements-dev.txt`, `requirements-ai.txt` (optional, not installed), `requirements-asr.lock.txt` (hash-locked, optional ASR), `frontend/package-lock.json` | `test_asr_lock.py`; no `pip-audit` in any requirements file |

### 2.2 The old web UI and the desktop app (found)

- **Both were removed on 2026-12-03 at the owner's request**, in commit `c99ef68` ("Remove the original v1 web app and the PyQt desktop app"; `PHASE3_REPORT.md`, "Housekeeping outside M6"). Removed:
  - `app.py`, `main.py`, `engine.py`, `screenshot_app.py`, `preset_manager.py`;
  - `build/` (the PyInstaller scripts);
  - `templates/index.html`;
  - about 1,560 lines of old routes;
  - PyQt6 and PyInstaller from the requirements;
  - `tests/test_desktop_smoke.py` and `tests/test_legacy_routes.py`.
- **Kept:**
  - the sign-in pages and `static/js/i18n.js`;
  - `processors.py`;
  - `generator.py` (the Model Center capability check uses it);
  - all of `studio_api` and the React frontend.
  `/` redirects to `/studio`, and the old routes answer 404 (`test_security.py::test_removed_old_app_routes_are_gone`).
- **No desktop application exists in the repository now**, so there is nothing to build or launch. `PHASE3_PLAN.md` §5.4 still says "`test_desktop_smoke.py` and a fresh PyInstaller build in M8". That line predates the removal (Q1).

### 2.3 Routes and security (found)

- **84 HTTP routes:**
  - `api.py`: 22 (projects, media, jobs, settings, activity, csrf, me, capabilities);
  - `image_api.py`: 13;
  - `video_api.py`: 44;
  - app routes: 5 (`/studio`, `/studio/<path>`, `/studio-assets/fonts/<name>`, `/`, `/favicon.ico`);
  - plus the sign-in pages.
- **One Socket.IO connect handler** (`studio_api/sockets.py`): signed-in users only, each in its own room `user:<id>`. `SocketIO(cors_allowed_origins=studio_config.allowed_origins())` is in `web_server.py`.
- **Tested today:**
  - anonymous POST refused; CSRF required, including multipart;
  - a foreign Host, a cross-origin POST or a cross-site Referer refused;
  - IPv6 host lists; no open redirect at login;
  - socket login required, and socket events isolated per user (test client);
  - ownership and 404 for other users' ids, per feature (for example `test_video_sequences.py`, `test_render_jobs.py`, `test_image_security.py`, `test_permanent_delete.py`, `test_delete_races.py`).
- **Not found:**
  - a test that lists the routes (`app.url_map`) and checks each one for login, CSRF, Origin and owner isolation, and fails when a new route is added without a classification;
  - a cross-origin Socket.IO handshake against a running server (the Flask test client bypasses the CORS check);
  - path-containment tests for every route that takes a name or key from the URL: `/previews/<key>`, `/sequences/<sid>/captions/<track_id>.<fmt>`, `/media/<mid>/derivatives/<kind>` and `/studio-assets/fonts/<name>`. Some are tested, but not all in one place.

### 2.4 Workflow coverage in the browser (found)

| Step | Covered by | Gap |
|---|---|---|
| Upload | `phase3_m1/m2_flow`, `upload_progress_check` (file chooser, progress, cancel) | — |
| Arrange (drag, move, trim, split, link, transitions, picture controls) | `phase3_m3_flow`, `m6_clip_move`, `m7_render_flow` | — |
| Captions (import, edit, style, position, transcribe) | `phase3_m6_flow`, `m6_caption_*`, `m6_s4_ui` | — |
| Audio (gain, mute, solo, loop, ducking, extract) | `phase3_m6_audio_flow`, `m6_audio_review` | — |
| Render and export (preview, MP4 with burned captions, WAV loudness, retry, delete) | `phase3_m7_render_flow` (53 checks) | It does **not** reload the page |
| Reload and restore | `phase3_m1_flow` (4 reloads), `phase3_m6_flow` (2) | No render after a reload |
| **The whole chain in one run, with a second render after a reload** | — | **Not covered** |

### 2.5 Performance (found)

- `m5_timeline_perf.py` (M5) generates the gate's sequence: 4 hours, 2,000 items (1,000 clips on V1 and 1,000 linked on A1; 2,000 is the timeline's item limit, `timeline.LIMITS["items"]`), fixed seed 5.
- **What it measured:**
  - requestAnimationFrame intervals during 60 Shift+wheel scroll steps and 20 Ctrl+wheel zoom steps, in **headless** Edge (after M5: p95 5.7 ms);
  - DOM nodes under `.tl-grid` (19,089 at Zoom to Fit, 269 in a 60 s view).
- **Limits of that evidence:**
  - Headless Edge schedules frames on its own timer. A rAF interval shows that frames were produced, not how long the page took to respond to an input.
  - Not measured: the time to open the sequence, selection and edit latency, memory, autosave of a 2,000-item document, stability over a longer session, and the Zoom to Fit view (which draws every clip, a known M5 limitation).
- **Not found:** any pass/fail threshold. The roadmap says "budget measured, not assumed".

### 2.6 Render correctness (found)

| Area | Measured today (`test_render_measured.py`, `test_render_compiler.py`) | Gap |
|---|---|---|
| Frame accuracy | Frame-exact cuts across segment joins, gaps are background, fractional rates and speed choose the nearest source frame, every frame exactly once with monotonic timestamps, exact ranges, exact preview | — |
| Compositing and track stacking | The upper track is on top, with transform and opacity (2 tracks); hidden tracks | 3 or more tracks; opacity stacking over 2 layers; a muted or hidden middle track |
| Transitions | Placement and frame count (dissolve), chained transitions, segments never split a transition; compiler offsets for any type | **20 of the 21 types** (`timeline.TRANSITIONS`) are not rendered and measured |
| Effects and looks | Black-and-white look (red becomes grey), brightness | **6 of the 7 looks** (`timeline.LOOKS`), contrast, saturation, and the order of several effects |
| Transform, crop and position | Crop then rotate; contain and cover; position as a fraction of the width (compiler) | Measured position or scale of a marker in the output; vertical position; rotation angles |
| A/V sync | Flash and beep within 1 frame across joins; audio crossfade level | Sync at the end of a 4 h sequence; sync after speed changes |
| Output integrity | Every format passes the output check; corrupt cached segment rendered again; HDR tone-mapped | A full decode with errors made fatal (`-xerror`); video and audio stream durations equal within one frame; MP4 `faststart` |

### 2.7 Keyboard and accessibility (found)

- `phase3_m6_keyboard_a11y.py` (M6, 30 axe scans and focus-ring checks) covers:
  - a keyboard-only edit: adding clips, transport and J/K/L, nudge with undo, trim with the time fields, tracks, captions, the help dialog and Space rules;
  - focus rings at every Tab stop;
  - axe gate: 0 serious and 0 critical.
- **Not covered:**
  - the M7 controls (Export manager, render history checkboxes and confirmation, transition inspector, picture controls, stage-bar Export);
  - starting a render by keyboard;
  - the pages outside the Video Studio (Home, Projects, Image Studio, Queue, Model Center, Settings, Generator, sign-in and register).
- No screen-reader run has been recorded.

### 2.8 The `remove_silence` release gate (found)

- `VideoProcessor.remove_silence` (`processors.py:496`) keeps its own copy of the old silence logic. It can keep a padding-only piece at the start or end (`PHASE3_REPORT.md`, M3 review follow-up 2). The roadmap made "the old `remove_silence` regression test passes" an M8 release gate (`PHASE3_REPORT.md`, roadmap gates, item 4).
- **No test calls `remove_silence`.** `git log -S remove_silence -- tests` shows only CutPlan's `remove_silences` goal.
- Since `c99ef68` there is also **no caller** in the application. The old UI and the desktop app, its only users, are gone. `detect_silence` was fixed in M2 and is tested.

### 2.9 Dependency audits (found, run on 2026-12-10 for this plan)

| Audit | Result |
|---|---|
| `npm audit` (frontend, 128 packages: 21 prod, 108 dev, 68 optional) | **0 vulnerabilities** |
| `pip-audit 2.10.1` (run from a separate venv against the project's `.venv` site-packages: 91 packages, core + ASR + dev) | **30 advisories, all in `filelock 4.2.11`** (CVE-2026-144333 … 144405, GHSA ids recorded in the run output). Fix version **4.2.12**. `filelock` is pinned by hash in `requirements-asr.lock.txt`, pulled in by `huggingface_hub` (the optional ASR model downloads). Every advisory needs another **local account** with access to a lock directory or file (shared or group-writable lock directories, POSIX permission inheritance, Windows read access to lock files). Nothing else is affected. |
| `requirements-ai.txt` (PyTorch and the rest; optional, **not installed** here) | **Not audited**: installed-package audit cannot see it |

### 2.10 Scope labels (found)

- **Phase 4 is labelled as Phase 4:**
  - the Generator page ("arrives in Phase 4", disabled prompt and Generate button);
  - Settings (API key storage);
  - capabilities for Stable Diffusion, CogVideoX, Ken Burns, DALL·E 3, Kling, text-to-video and image-to-image.
- **Image features not built are labelled *not implemented*:** OCR, text removal, object removal, generative fill and background generation (`studio_api/capabilities.py`).
- **Out of date:** `capabilities.py` still lists "Caption burn-in into an exported video (libass)" as `not_implemented`, with "Exporting a video, with or without burned-in captions, arrives in M7". M7 shipped it.
- **The `PHASE3_PLAN.md` §11 items** (keyframes, motion tracking, multicam, colour wheels/curves/LUTs, speed ramps, generative video, diarisation, caption translation, GPU encoding, collaborative editing, sync lock, insert/overwrite modes, persistent undo, compositing in Quick preview) are **not offered by any control**:
  - the frontend searched for these terms shows no control;
  - the Transcribe panel says plainly that it does not translate;
  - Settings says translations of the UI are not built;
  - Quick preview says it shows one picture.
  None of them has a capability row. "Shown as Not implemented wherever they could appear" is therefore met by their absence, but no test checks it.
- **Reels & Shorts:** only the sequence preset label "Vertical 1080 × 1920 · 30 fps (Shorts, Reels, TikTok)". That is an output size, not the Reels & Shorts feature.

### 2.11 Documentation (found)

- `PHASE3_REPORT.md`, M6 row: it starts "Done; formally accepted" but ends "M6 is not complete; it is accepted only after S5" (history text left in the cell).
- `PHASE3_PLAN.md` §5.4: mentions the desktop smoke test and PyInstaller build in M8 (see §2.2).
- `SECURITY.md`: has a Video Studio section; its "Known remaining risks" points to the Phase 1 report only.
- This commit corrects only the M7/M8 status and the `ARCHITECTURE.md` heading (which said "M7 not started"). The rest is for S7.

### 2.12 Status summary

| Area | Status | Evidence / reason |
|---|---|---|
| Accounts, CSRF, Host/Origin/Referer, login guard | Implemented and verified | `test_security.py` |
| Owner isolation per feature | Implemented, **not sufficiently verified** as a whole | Per-feature tests; no route inventory (§2.3) |
| Socket.IO login and room isolation | Implemented and verified (test client) | `test_security.py`, `test_jobs.py::test_studio_job_socket_event_is_owner_only` |
| Socket.IO cross-origin handshake | Implemented (configuration), **not verified** | No test against a running server |
| Job runner: lanes, fairness, limits, cancel, recovery, retry | Implemented and verified | `test_jobs.py`, `test_runner_lanes.py`, `test_render_retry.py`, `test_delete_races.py` |
| Image Studio | Implemented and verified | 70 pytest tests and `phase2_image_flow` (re-run in every M7 regression) |
| Sequences, revisions, conflicts, restore | Implemented and verified | M1 tests and `phase3_m1_flow` |
| Upload, proxies, metadata | Implemented and verified | M2 tests and flows |
| Timeline editing, zoom, virtualisation | Implemented and verified (function); performance **not sufficiently verified** | §2.5 |
| Analysis, Auto Edit | Implemented and verified | M4/M5 tests and flows |
| Short-form framing | **Partial** (by design) | One static offset per clip, no tracking (report) |
| Captions, audio, transcription | Implemented and verified | M6 tests and flows |
| Quick preview | **Partial** (by design) | One picture at a time; no transitions, looks or crop (stated in the viewer) |
| Rendering and export | Implemented and verified for what is measured; **not sufficiently verified** for 20 transitions, 6 looks, position/scale and 3+ layers | §2.6 |
| Whole flow with reload and re-render | **Not sufficiently verified** | §2.4 |
| Keyboard and accessibility | Verified up to M6; **not verified** for the M7 controls and the other pages | §2.7 |
| `remove_silence` regression test | **Not implemented** | §2.8 |
| Dependency audits | npm clean; **pip: 30 advisories open** (`filelock`) | §2.9 |
| Scope labels | Mostly correct; **1 out-of-date label**; no test | §2.10 |
| Old web UI | **Not applicable** (removed, `c99ef68`); retirement verified by 404 tests | §2.2 |
| Desktop app | **Not applicable** (removed, `c99ef68`) | §2.2 |
| Skipped tests (37) | Listed in §13.3 with their reasons | |

---

## 3. M8 scope and boundaries

**In scope:** brief items A–K, as mapped to stages in §4. Where an item's subject no longer exists (D, E), M8 verifies the retirement and what was kept (§11).

**Boundaries:**
- **No new features**, and no change to accepted M1–M7 behaviour except to fix a defect a gate finds. Each such fix is in its own commit, with a failing-first test, listed in the report (§4.0).
- **Dependency changes** only where an audit requires one, approved in this plan (the `filelock` re-lock, Q4) or reported before they are made.
- **Fixtures:** generated fixtures and the approved test assets only (videolib, renderlib, speechlib, `tests/fixtures`).
  - `Testing123.mp4` is never read.
  - If real footage is wanted for the whole-flow run, the owner is asked for one or two short clips. They stay local and are never committed (Q8).
- **The Quick Preview loop-seam timing race** (documented, intermittent) is **not** fixed in M8 unless separately authorised. Its browser checks are re-run before any failure is called a regression.
- **Reels & Shorts and Phase 4 (AI Generator)** are out of scope (§16).

---

## 4. Implementation stages

### 4.0 Rules for every stage

- One stage is one commit (or a stage commit followed by separately listed fix commits), pushed with its results for independent review.
- Every stage ends with the stage regression (§13.1). S7 ends with the full regression (§13.2).
- **Thresholds come first.** A gate's thresholds (§9 and the tables in §6, §8 and §10) are approved with this plan. They are not changed after a run to make it pass. If one proves wrong, a plan amendment is proposed, with the measured numbers, before the gate is judged.
- **Defects found by a gate:** the stage records the failing test, stops that gate, and proposes the fix (size, files, risk). Small, contained fixes (a missing owner check, a label) are made in a separate commit in the same stage. A fix that changes accepted behaviour, or a performance optimisation that touches the timeline renderer, waits for the owner's approval.
- **No measurement is invented.** A number in the report comes from a results JSON written by the script that measured it, with the machine, browser, commit and procedure recorded.

### S1 — Security sweep (brief B)

- **Objectives:** prove, route by route, the login, CSRF, same-Origin and owner rules. Prove path containment, job cancel/retry/recovery protections and Socket.IO access control. Negative cases throughout.
- **Likely files:**
  - new `tests/test_security_sweep.py` (route inventory and generated cases);
  - new `tests/test_socket_origin.py` (a running server, a cross-origin engine.io handshake);
  - `tests/e2e/m8_socket_isolation.py` if the browser is needed (two signed-in users, events of one never reach the other);
  - `docs/SECURITY.md`.
  - No application file unless a defect is found.
- **Depends on:** nothing.
- **Tests:** §6.
- **Acceptance:**
  - every route in `app.url_map` is classified;
  - every unsafe method needs CSRF and a same-Origin request;
  - every id-taking route answers 404 to another user, and the other user's data is unchanged;
  - path parameters cannot leave their folder;
  - cross-origin socket handshakes are refused;
  - zero unexplained exceptions.
- **Regression risk:** none for the app (tests only). If a defect is found, its fix is the risk and is reviewed on its own.
- **Deliverables:** the tests, a route table in `SECURITY.md`, and the S1 report section.

### S2 — Dependency audit, scope labels and the legacy gate (brief I, J, K)

- **Objectives:** clean or documented audits; correct and tested labels; the `remove_silence` gate.
- **Likely files:**
  - `requirements-asr.lock.txt` (re-lock with `filelock==4.2.12` through `tools/lock_asr.py`, Q4);
  - `requirements-dev.txt` or a separate `tools/audit/` venv recipe (Q5);
  - new `tools/run_audits.py` (runs `npm audit --json` and `pip-audit --path .venv/Lib/site-packages -f json` and a resolution audit of `requirements-ai.txt`, writes `docs/audits/m8-audit.json`);
  - `studio_api/capabilities.py` (the out-of-date `subtitles` row becomes `available` or `missing` from the real libass check, with M7 wording);
  - new `tests/test_scope_labels.py`;
  - new `tests/test_remove_silence_regression.py`;
  - `processors.py` only if Q3 is answered "fix".
- **Depends on:** nothing (it can run alongside S1).
- **Tests:**
  - **`test_asr_lock.py`** still passes with the new lock. The ASR smoke and transcription tests (52) pass.
  - **`test_scope_labels.py`:**
    - each Phase 4 capability says Phase 4 and is not `available` unless its runtime is installed;
    - each §11 item has no enabled control (a frontend source scan by Vitest, plus a browser scan of the Video Studio's menus and inspectors for the §11 terms);
    - the `subtitles` capability matches the libass check.
  - **`remove_silence`:** generated tone-silence-tone clips with silence at the start, the middle and the end. The test checks:
    - output duration equals the speech duration within one frame;
    - no piece is padding-only;
    - the audio is continuous at the joins;
    - a file without audio is copied unchanged.
- **Acceptance:**
  - `npm audit` reports 0, or each advisory is documented (§12);
  - `pip-audit` reports 0 for installed packages, or each advisory is documented;
  - the `requirements-ai.txt` audit is recorded;
  - labels are correct and tested;
  - the `remove_silence` test passes.
- **Regression risk:**
  - The ASR re-lock could change the resolver result: `pip check` must stay clean, and the transcription tests must pass.
  - The capability change is visible in the Model Center: the screenshot is updated.
- **Deliverables:** the audit JSON, the tests, the updated lock, and the report section.

### S3 — Performance gate on 4 hours and 2,000 clips (brief G)

- **Objectives:** measure every metric in §9 against its threshold, in headed and headless Edge.
- **Likely files:**
  - new `tests/e2e/m8_perf.py`, built from `m5_timeline_perf.py`'s generator (same seed, same document shape), with the new metrics;
  - `docs/screenshots/phase3/m8-perf-*.json`.
  - No application file unless a threshold fails (§4.0).
- **Depends on:** nothing. It runs early because a failure here could need the most work.
- **Tests:** §9.
- **Acceptance:** every §9 threshold met in 3 runs (the median is judged; each run is recorded). Results are reported with the machine and browser details.
- **Regression risk:** none for tests. An optimisation, if needed, is a separate approved change with the full timeline browser suites re-run.
- **Deliverables:** the script, the results, the report section.

### S4 — Render correctness consolidation (brief H)

- **Objectives:** a measured test for each item in §10, with generated fixtures.
- **Likely files:**
  - `tests/test_render_measured.py` (new cases);
  - possibly a new `tests/test_render_matrix.py` for the per-type transition and per-look matrix, if the runtime of the existing file grows too much;
  - `tests/renderlib.py` helpers (marker locating, colour signatures, stream-duration probe);
  - `tests/render_evidence.py`.
- **Depends on:** nothing.
- **Tests:** §10.
- **Acceptance:** every §10 row passes; the run time of the new tests is reported.
- **Regression risk:** none for the app. A transition or look that measures wrong is a renderer defect (§4.0).
- **Deliverables:** the tests, the evidence frames (PNG) for the report, and the report section.

### S5 — The whole Video Studio flow in the browser (brief A)

- **Objectives:** one browser run of upload → arrange → captions → audio → render → reload → reopen → render again, with persistence, revision integrity, playback, rendering and output files checked (§7).
- **Likely files:**
  - new `tests/e2e/phase3_m8_full_flow.py`;
  - generated fixtures through `tests/videolib.py`, `speechlib.py`, `renderlib.py`;
  - screenshots `m8-flow-*.png`, `e2e-m8-flow-results.json`.
- **Depends on:** S4's measuring helpers (the output checks reuse them).
- **Tests:** §7.
- **Acceptance:** every §7 check true, no console errors, and stable over 3 consecutive runs.
- **Regression risk:** none for the app.
- **Deliverables:** the suite, the results, the screenshots, and the report section.

### S6 — Keyboard-only workflow and accessibility, final gate (brief F)

- **Objectives:** repeat the M6 keyboard and axe gates, and extend them to the M7 controls and to every page (§8).
- **Likely files:**
  - `tests/e2e/phase3_m6_keyboard_a11y.py` (unchanged, re-run);
  - new `tests/e2e/phase3_m8_keyboard_a11y.py` (M7 controls, a render started and deleted by keyboard, and all pages scanned);
  - `docs/screenshots/phase3/e2e-m8-a11y-results.json`.
- **Depends on:** S5's flow (the keyboard run reuses its set-up).
- **Tests:** §8.
- **Acceptance:** §8.
- **Regression risk:** none for tests. Accessibility defects found are fixed in separate commits (§4.0): usually a name, a role or a focus style.
- **Deliverables:** the suite, the results, the findings table, and the report section.

### S7 — Image Studio, retired-UI and desktop regression; full regression; closeout (brief C, D, E, K, documentation)

- **Objectives:**
  - re-run and extend the Image Studio regression;
  - verify the retirement and the kept parts (§11);
  - run the full regression (§13.2);
  - write the M8 report and update `ARCHITECTURE.md`, `SECURITY.md` and the screenshots;
  - fill the acceptance checklist (§15).
- **Likely files:**
  - `tests/e2e/phase2_image_flow.py` (extended: Manual operations, version delete and restore, export of a version);
  - new `tests/test_retired_ui.py`, or an extension of `test_security.py`;
  - `docs/PHASE3_REPORT.md`, `ARCHITECTURE.md`, `SECURITY.md`, `PHASE3_PLAN.md` (§5.4 and §10 wording);
  - screenshots.
- **Depends on:** S1–S6.
- **Acceptance:** §15, every row proven.
- **Regression risk:** documentation only, apart from the tests.
- **Deliverables:** the M8 report section, the completed checklist, and the closeout results.

---

## 5. Backend and frontend integration strategy

- **The browser runs against the real server and the real worker**, as every suite does today. `web_server.py` is started on a spare port with a throwaway data folder (`AIKINZ_DATA_DIR`), and the jobs run in the real lanes. Nothing is mocked in the browser suites.
- **Each layer is checked where it is cheapest, and the browser checks that they agree:**
  - the document the UI saves equals the document the server returns (canonical JSON);
  - the job the UI follows over Socket.IO equals the job the API returns;
  - the file the UI downloads is measured by the same helpers the pytest render tests use.
- **Revision integrity** is checked through the API from the browser test: a render pins the revision it was queued from; reopening shows the latest revision; and the second render uses the new revision while the first export is unchanged (same SHA-256).
- **Cross-layer contracts** that already have shared fixtures (timeline JSON in `tests/fixtures/timeline/`, the keyboard guide fixture) stay the single source of truth. M8 adds no second copy.

---

## 6. Security verification strategy (S1)

### 6.1 Route inventory

`test_security_sweep.py` builds the list from `app.url_map`. A hand-written table classifies every rule:
- the login requirement (public: `/login`, `/register`, static, fonts; everything else needs login);
- whether it changes state (POST, PUT, PATCH, DELETE);
- which id it takes (project, media, sequence, plan, version, job, preview key, track and format, font name, model name);
- the expected answer for another user (404, never 403, so ids are not disclosed).

**A route missing from the table fails the test.** A new route can never be added unclassified.

### 6.2 Generated cases for every route

| Case | Expected |
|---|---|
| Anonymous | 401 JSON for `/api/v2/*`, redirect to `/login` for pages; no state change |
| Signed in, unsafe method without CSRF token | 400/403 CSRF error; no state change |
| With CSRF but a foreign `Origin` | 403 |
| With CSRF but a foreign `Referer` and no `Origin` | 403 |
| A foreign `Host` | 400 |
| Another user's id (each id kind) | 404, and the owner's row and files are unchanged (hash of the DB rows and the file) |
| A malformed id (wrong length, non-hex, `..`, `%2e%2e`, backslash, NUL) | 404 or 400, never 500 |
| Oversized body (timeline above `doc_bytes`, upload above `MAX_UPLOAD_MB`) | 413 / 422 as documented |

### 6.3 Path containment

For each route that maps a URL part to a file:
- `media/<mid>/file`, `derivatives/<kind>`, `previews/<key>`;
- `captions/<track_id>.<fmt>`, `studio-assets/fonts/<name>`;
- `/studio/<path>` (SPA assets).

Traversal attempts (`../`, encoded, mixed slashes, absolute paths, drive letters, alternate data streams `::$DATA` and reserved names like `CON` on Windows) answer 404 or 400, and no file outside the owner's project folder, the font folder or the build folder is served. `storage.resolve_media` is also tested directly with the same list.

### 6.4 Jobs

Another user cannot:
- cancel, retry or read a job;
- follow its events;
- delete its renders;
- reach its outputs through `/media/<mid>/file`.

Concurrency and recovery are tested already. S1 adds the cross-user negative cases for each job route and checks that a refused request leaves the job's status, attempt and files unchanged.

### 6.5 Socket.IO

A new test starts the server and checks:
- an engine.io handshake (`/socket.io/?EIO=4&transport=polling`) with a foreign `Origin` is refused;
- the handshake without a session is refused;
- a signed-in user receives only `user:<own id>` events: two users each run a job, and each sees only their own `studio:job` events;
- a client cannot join another room (there is no join event; the test sends one and checks nothing is received).

### 6.6 Output

The route table goes into `SECURITY.md` (one row per route: login, CSRF, Origin, owner check, file access). The negative results go into the report.

---

## 7. Browser E2E strategy (S5, `phase3_m8_full_flow.py`)

**Fixtures (generated):**
- two frame-numbered pattern clips with a tone (videolib/renderlib, as in M7);
- a speech clip (speechlib, the approved synthetic voice);
- a music bed;
- a VTT file.

**Steps** (each followed by the checks listed):

1. **Upload** the four files through the file chooser. Checks: progress to 100 %; the files are prepared (proxy, filmstrip, waveform); metadata is correct.
2. **Arrange:** create a sequence and drag the clips to V1 in order. Trim one, split one, add a 10-frame cross dissolve, and set a look and a position on the second clip. Checks: the saved document equals the expected fixture; the revision number goes up by the number of saves.
3. **Captions:** import the VTT, edit one cue's text and time, and set the size and position. Checks: the saved cues equal the expected ones.
4. **Audio:** add the music on A2 with Loop to fill and ducking; set the dialogue gain and mute one clip. Checks: the saved audio settings; the duck envelope endpoint answers.
5. **Render:** an MP4 with burned captions, and a WAV. Checks:
   - frame count = the sequence's frames;
   - the frame numbers at the cut and the transition span (as M7);
   - caption pixels on their frames only;
   - loudness within ±1 LU;
   - flash and beep within one frame;
   - the file decodes with errors made fatal;
   - the render pins revision N.
6. **Reload** the page, then close the browser context and sign in again in a new one. Checks: the sequence list shows it; no unsaved-changes state.
7. **Reopen** the sequence. Checks:
   - the timeline equals revision N (document equality through the API);
   - the zoom and scroll view state is restored;
   - Quick preview plays: `currentTime` advances, the caption overlay shows on its cue, and the audio meter moves;
   - the render history lists the two exports, and their downloads work.
8. **Render again** after one small edit (move one caption, change one clip's gain). Checks:
   - the new render pins revision N+1;
   - only the segments that changed are rendered (reuse count from the result);
   - the output reflects the edit (the caption's new position in its frames; the clip's measured level up by the set dB) and is otherwise frame-identical to the first render;
   - the first export's file is unchanged (SHA-256).
9. **Isolation spot check:** a second user sees none of it, and their requests for its ids answer 404.

**Recorded for every run:** the console errors (must be none), the requests to other hosts (must be none), timings, screenshots and the results JSON. The suite runs three times in a row before the gate is judged (flakiness check).

---

## 8. Keyboard and accessibility acceptance criteria (S6)

| # | Criterion | Evidence |
|---|---|---|
| K1 | The M6 keyboard suite passes unchanged | `phase3_m6_keyboard_a11y.py` results (current: all checks) |
| K2 | A meaningful edit by keyboard only, after the set-up: add clips, trim, split, add a transition with the transition inspector, set a look and position with the picture controls, add and edit a caption, change a track gain, save (Ctrl+S) | New suite: no mouse calls after the set-up (the suite fails if one is made); the saved document equals the expected fixture |
| K3 | The Export manager by keyboard: open it from the stage bar, choose a format and settings, start a render, follow it, tick finished renders (Space), open the confirmation, confirm or cancel, close with Escape (focus returns to the Export button) | New suite: focus order recorded; focus trap inside the dialog; focus return checked |
| K4 | Visible focus at every Tab stop of each page and dialog | The M6 focus-ring check (outline or box-shadow, not clipped by any ancestor), run on every page |
| K5 | Accessible names | Every interactive element has a non-empty name (computed from the accessibility tree); every icon-only button has `aria-label` |
| K6 | Shortcuts | Every entry of the keyboard guide (`tests/fixtures/e2e/m6_keyboard_help.json`) works when its condition holds, and does nothing when it does not (for example in a text field) |
| K7 | Automated scan | axe-core 4.14.1 on each editor state (M6's 30) plus each M7 control state, plus Home, Projects, Image Studio (each tab), Queue, Model Center, Settings, Generator, Login, Register, Not Found. **Gate: 0 serious and 0 critical.** Moderate and minor findings are listed with a decision (fix or accepted exception, with the reason) |
| K8 | Announcements | The live region announces a save, a render's start and end, and a delete |
| K9 | Known exceptions recorded | The report lists every accepted exception. A screen-reader pass (NVDA) is **not automated**; proposed as an owner check (Q11) |

---

## 9. Performance benchmark methodology and thresholds (S3)

### 9.1 The sequence

Built as in M5, for comparison:
- 4 hours, 2,000 items (1,000 video clips on V1 and 1,000 linked audio clips on A1; the item limit);
- fixed seed 5, 4 prepared generated media with filmstrips ready;
- made through the API.

A second variant measures the same 2,000 items spread over 4 video and 4 audio tracks (the worst case for vertical layout). The document must stay under the 2 MiB `doc_bytes` limit; its size is recorded. Q6 asks which variant the gate uses.

### 9.2 Environment

- The owner's machine (recorded: CPU, RAM, OS, Edge version, commit).
- **Headed** Edge 1600 × 1000 at 100 % scaling on a 60 Hz display for interaction metrics, because headless frame timing is not representative (§2.5). Headless runs are also recorded, for comparison with M5.
- 3 runs each after one warm-up. The **median of the 3** is judged; every run is in the JSON.

### 9.3 Metrics and thresholds (to be approved before the run)

| # | Metric | How it is measured | Threshold |
|---|---|---|---|
| P1 | Open the sequence | From the click on the sequence to the timeline's first paint with clips, and to "interactive" (the first input handled), via `performance.mark` around the navigation and `PerformanceObserver` | first paint ≤ 3.0 s, interactive ≤ 5.0 s (median) |
| P2 | Scroll along time (Shift+wheel, 60 steps, 400 px, 16 ms apart) and through tracks | Event Timing API: input delay + processing + presentation per event | p95 ≤ 50 ms, max ≤ 100 ms |
| P3 | Zoom (Ctrl+wheel, 20 steps; +/−; Zoom to Fit) | Event Timing per event; Zoom to Fit measured on its own | steps p95 ≤ 50 ms; Zoom to Fit ≤ 500 ms |
| P4 | Frame pacing while scrolling (headed) | requestAnimationFrame intervals | p95 ≤ 33.4 ms (no worse than 30 fps) |
| P5 | Long tasks during P2–P3 | Long Tasks API | none ≥ 200 ms; at most 3 ≥ 50 ms per 60-step run |
| P6 | Select a clip (click, and Tab/Enter) | Event Timing, until the inspector shows the clip | p95 ≤ 100 ms |
| P7 | Edit one clip (move by drag, nudge, trim with a field, undo, redo) | Event Timing, until the clip is drawn in place | p95 ≤ 100 ms |
| P8 | Autosave of the 2,000-item document | Client: serialisation time (marks around it) and the longest task while it runs; server: PUT round trip and validation time (`Server-Timing` added only if missing, otherwise the response time) | serialisation ≤ 100 ms, no long task ≥ 200 ms, PUT round trip p95 ≤ 1.5 s |
| P9 | Memory | CDP `Performance.getMetrics` (`JSHeapUsedSize`, Nodes, documents) after load, after the interaction script, and after a 10-minute soak (scripted scroll, zoom, select, edit, autosave), with GC forced before each reading | heap after load ≤ 300 MB; growth over the soak ≤ 50 MB and ≤ 20 % |
| P10 | Virtualisation | DOM nodes under `.tl-grid` at a 60 s view and after scrolling | ≤ 1,000 at a 60 s view (M5: 269–344); Zoom to Fit recorded (M5: 19,089) and judged by P3 |
| P11 | Stability | The 10-minute soak: no crash, no console error, no failed request, page still responsive at the end (a final edit and save succeed) | pass/fail |

These thresholds are proposals, chosen to match common interaction budgets (100 ms for a response felt as immediate; 50 ms for continuous gestures; 200 ms as the long-task limit). **They are judged as approved; they are not tuned after a run.**

### 9.4 Reporting

`docs/screenshots/phase3/m8-perf-{headed,headless}.json` hold every run and the procedure text. The report shows a table of medians against thresholds. Any threshold missed is reported as missed, with the numbers (§4.0).

---

## 10. Render correctness test strategy (S4)

All fixtures are generated: frame-numbered patterns, colour bars, markers at known positions, a tone with flashes and beeps. Measurements are decoded frames and samples, as in `test_render_measured.py`.

| # | Area | New measured test | Pass condition |
|---|---|---|---|
| R1 | Compositing | 3 video tracks: opaque bottom, a 50 % middle, a positioned top | Pixel values in each region equal the alpha-blend of the known colours within ±3 (8-bit) |
| R2 | Track stacking | The same layers in different track orders; a hidden middle track; a muted track (picture unaffected) | The top track wins in each overlap; a hidden track adds nothing |
| R3 | Transitions, every type | Each of the 21 `TRANSITIONS`, 10 frames, between two flat colours | Frames before the span are pure A, after it pure B; inside, at least 8 of 10 frames differ from both A and B; the frame count is unchanged. Each type is also distinct from `fade` where it should be: a direction-sensitive measure (left/right/up/down halves) for wipes and slides, centre vs. corners for circles and radial |
| R4 | Effects and looks, every look | Each of the 7 `LOOKS` on colour bars; brightness, contrast and saturation at their limits; two effects in both orders | Each look's measured signature (mean hue, saturation and luminance shift) matches `processors.color_filter` applied to the same frame directly, within a tolerance set from that reference run; effect order follows the document order |
| R5 | Transform, crop and position | A marker clip scaled 0.5, positioned at (0.25, 0.75), rotated 90 and 180, and cropped | The marker's measured centre is within 2 px of the expected one, its size within 2 px, its orientation correct |
| R6 | Frame accuracy | Already measured; added: a 4-hour sequence of sparse clips rendered as a range near the end | The frame numbers at 3:59:50 are exact |
| R7 | A/V sync | Flash and beep at the start, middle and end of a long render; after a 1.5× speed change | Offset ≤ 1 frame everywhere |
| R8 | Output integrity | Every format | A full decode with errors made fatal (`-xerror`) has no errors; video and audio stream durations are equal within one frame; MP4 has `faststart` (moov before mdat); the frame count and the metadata match the request |

**Run time:** the R3/R4 matrix is rendered at 320 × 180, 10 frames per case, so it adds about a minute (measured and reported).

---

## 11. Image Studio, legacy UI and desktop regression (S7)

### 11.1 Image Studio (brief C)

**Backend:** the 70 `test_image_*.py` tests and the processor regression tests, unchanged.

**Browser:** `phase2_image_flow.py` (upload → Analyse → plan → preview → apply → version → compare → download → Manual → Model Center). It is extended with:
- each Manual operation that is available on this machine (and Unavailable shown for the rest);
- version rename, delete and restore;
- export of a version;
- the permanent delete of an image with versions.

**Checks:** the original is byte-identical; versions are made by the worker; no console errors; no other hosts; ownership 404s (S1).

### 11.2 The old web UI (brief D): retired, with what must still work

| Retired (verify it stays retired) | Must still work |
|---|---|
| Every old route answers 404 (the full list from `c99ef68`, not a sample) | `/` → `/studio` (anonymous → `/login`) |
| No page links to the old app | Sign-in, register, logout, the language switcher (`static/js/i18n.js`) |
| No old template, script or route is served | `processors.py`: the processor regression (§5.4 of the plan) and the `remove_silence` gate (S2) |
| | `generator.py`: the capability check used by the Model Center |
| | Files the old app wrote on the Desktop are not touched (no code refers to them) |

### 11.3 The desktop app (brief E): not applicable as written

There is no desktop application in the repository (§2.2). This plan proposes to:
- record E as **Not applicable**, with the removal commit;
- check that nothing in the repository still refers to the desktop entry points (`main.py`, PyQt6, PyInstaller), apart from the history in the docs.

The brief lists the desktop's lifecycle concerns: the local backend, frontend routing, authentication, media access and start/stop. The browser suites exercise each of them against the server, and the report maps them there.

**If the owner wants a desktop shell again** (for example, the web app in a native window), that is new scope for a later phase, not M8 (Q1).

---

## 12. Dependency and vulnerability audit (S2)

| Step | Command (recorded with versions) |
|---|---|
| npm | `npm audit --json` in `frontend/` (the whole tree, dev included), and `npm audit --omit=dev --json` |
| Python, installed | `pip-audit --path .venv/Lib/site-packages -f json`, run from a separate audit venv so the tool is not installed into the app (Q5) |
| Python, optional AI | `pip-audit -r requirements-ai.txt -f json` (resolution mode; nothing installed into the app venv) |
| Python, the ASR lock | `pip-audit -r requirements-asr.lock.txt --require-hashes -f json` |

**Acceptance:** 0 advisories, or each remaining advisory documented in the report with:
- the advisory id and severity (from the advisory; where OSV gives none, "not rated" is written, not guessed);
- the affected package and version, and the fixed version;
- whether the vulnerable code path is reachable in this app, and the impact;
- the mitigation;
- the decision: upgrade, accept with reason, or remove the dependency.

No advisory is suppressed with an ignore flag without that row. Audits are re-run at the closeout (S7), because new advisories can appear between stages.

**Known now:** 30 `filelock` 4.2.11 advisories, fixed in 4.2.12.
- **Proposed decision:** re-lock the ASR set with `filelock==4.2.12` (Q4).
- **Reasoning:** every advisory needs another local account with access to the lock directory. The app is local and single-user, and the locks live in the user's own Hugging Face cache, so the practical impact is low. But a fix exists, so the upgrade is preferred to an accepted risk.

---

## 13. Full regression strategy

### 13.1 Every stage

- Vitest, tsc, oxlint with 0 warnings, and the build;
- the main pytest suite and the transcription tests;
- the stage's own new suites;
- the browser suites that touch the same area.

### 13.2 S7 (closeout)

- **Everything in §13.1;**
- **all browser suites:**
  - the 25 existing ones;
  - the new `phase3_m8_full_flow`, `phase3_m8_keyboard_a11y` and `m8_socket_isolation` (if used);
  - the perf script once more, headed;
- **the audits once more;**
- **`capture_screens.py`** for the report screenshots.

Known timing-sensitive checks are re-run before a failure is called a regression:
- `phase3_m3_flow`'s `zoom_stops_at_limit`, with its 300 ms gesture window;
- the Quick Preview loop seam, the documented intermittent race (not fixed in M8, §3).

### 13.3 Skipped tests

Finding, from `pytest -rs` at `96352a0` (1465 passed, 37 skipped). Every skip is an opt-in real-model test that runs only when its model is named in an environment variable:

| Skips | Files | Reason | Variable |
|---|---|---|---|
| 20 | `test_asr_real.py` (9), `test_asr_multilingual.py` (11) | Real speech-recognition engine | `AIKINZ_TEST_ASR=<model>` |
| 12 | `test_video_analysis.py` (11), `test_auto_edit_api.py` (1) | Silero VAD model file | `AIKINZ_TEST_SILERO` |
| 5 | `test_auto_edit_api.py` | YuNet face model file | `AIKINZ_TEST_YUNET` |

No test is skipped for a missing feature or a known failure. Proposal (S7): run the 37 once with the three variables set on the owner's machine and record the result in the M8 report; if a model cannot be provided, record that the skip stands and why.

---

## 14. Risks, dependencies and mitigation

| # | Risk | Mitigation |
|---|---|---|
| X1 | A performance threshold fails, and the fix touches the accepted timeline renderer | S3 runs early. A fix is a separate approved change, with the M3/M5/M6 timeline browser suites re-run (§4.0) |
| X2 | The security sweep finds a real defect | Fixed in its own commit with a failing-first test, reported. Ownership defects are treated as release-blocking |
| X3 | Re-locking the ASR set changes other resolved versions | `tools/lock_asr.py` diff reviewed; `pip check`, `test_asr_lock.py` and the 52 transcription tests must pass; if any other package moves, it is listed |
| X4 | New advisories appear between stages | Audits run in S2 and again in S7; the S7 result is the one judged |
| X5 | Flaky browser timing (headed perf; long renders in the full flow) | Medians of 3 runs; the flow runs 3 times; known timing checks re-run before judging (§13.2) |
| X6 | The transition/look matrix makes pytest slower | Small frames (320 × 180, 10 frames); measured; split into its own file if over 2 minutes |
| X7 | Headed perf runs depend on the display and other load on the machine | Recorded environment; nothing else running; the same machine for every run; headless also recorded |
| X8 | Real-footage behaviour differs from generated fixtures | Optional owner clip for the flow (Q8), kept local, never committed |
| X9 | Scope creep (new features presented as test work) | §3 boundaries; each stage lists its files; anything else needs approval |
| X10 | `remove_silence` has no caller, so fixing it changes dead code | Q3 offers a characterisation test (pin today's behaviour) or the recorded fix |
| X11 | The brief's original acceptance list (PDF) could not be read here (image-only PDF) | Q7: the owner confirms that this plan's list is complete, or supplies the text |

**Dependencies between stages:** S5 uses S4's helpers; S6 reuses S5's set-up; S7 needs all others. S1, S2, S3 and S4 are independent.

---

## 15. Acceptance checklist (one requirement per row)

| # | Requirement | Evidence that will prove it | Stage |
|---|---|---|---|
| A1 | Upload in the browser, files prepared | `phase3_m8_full_flow` step 1 checks | S5 |
| A2 | Clips arranged on the timeline (drag, trim, split, transition, look, position) and saved exactly | step 2: saved document = expected fixture | S5 |
| A3 | Captions edited and saved | step 3: saved cues = expected | S5 |
| A4 | Audio edited and saved (loop, ducking, gain, mute) | step 4 | S5 |
| A5 | Render and export correct | step 5: frame count, cut and transition frames, caption pixels, loudness, A/V sync, full decode, pinned revision | S5 |
| A6 | Persistence across reload and a new sign-in | steps 6–7: document = revision N, view state restored | S5 |
| A7 | Playback after reopening | step 7: Quick preview time advances, caption shown, meter moves | S5 |
| A8 | Re-render after an edit is correct and reuses unchanged parts | step 8: revision N+1, reuse count, measured edit, first export unchanged (SHA-256) | S5 |
| A9 | The flow is stable | 3 consecutive passing runs, no console errors, no foreign hosts | S5 |
| B1 | Every route classified; an unclassified route fails | `test_security_sweep.py::test_every_route_is_classified` | S1 |
| B2 | Login required on every non-public route | generated anonymous cases | S1 |
| B3 | CSRF on every unsafe method | generated cases | S1 |
| B4 | Same-Origin (Origin, Referer) and Host checks on every unsafe method | generated cases | S1 |
| B5 | Owner isolation: another user's ids → 404, data unchanged | generated cases per id kind | S1 |
| B6 | Project and sequence ownership on nested resources (media in sequence, plans, renders, captions, previews) | generated cases | S1 |
| B7 | File path containment on every file-serving route | traversal list per route and `storage.resolve_media` | S1 |
| B8 | Job cancel, retry, delete and output access refused across users; state unchanged | job cases | S1 |
| B9 | Retry and recovery protections hold (existing tests re-run, cross-user added) | `test_jobs.py`, `test_render_retry.py`, `test_render_delete.py`, sweep | S1 |
| B10 | Socket.IO: login required, foreign Origin refused, events only to the owner's room | `test_socket_origin.py`, `test_security.py`, two-user job events | S1 |
| C1 | Image Studio backend unchanged | 70 `test_image_*.py` tests pass | S7 |
| C2 | Image Studio workflow in the browser, extended | `phase2_image_flow` results | S7 |
| D1 | Old routes all answer 404; no links to the old app | `test_retired_ui.py` with the full route list from `c99ef68` | S7 |
| D2 | Kept parts work: `/` redirect, sign-in, register, logout, language switcher | `test_security.py`, `capture_screens.py`, new checks | S7 |
| E1 | Desktop app: recorded as not applicable (removed in `c99ef68`), no live references left | repository scan test; report row (Q1) | S7 |
| F1 | M6 keyboard suite still passes | `phase3_m6_keyboard_a11y` results | S6 |
| F2 | A meaningful edit by keyboard only, including the M7 controls | `phase3_m8_keyboard_a11y` K2 | S6 |
| F3 | Render started, followed and deleted by keyboard | K3 | S6 |
| F4 | Visible focus on every page and dialog | K4 | S6 |
| F5 | Accessible names on every control | K5 | S6 |
| F6 | Every listed shortcut works and respects its condition | K6 | S6 |
| F7 | axe: 0 serious and 0 critical on every state and page; the rest listed with decisions | K7 results | S6 |
| F8 | Known exceptions recorded | report table | S6 |
| G1 | P1 open time | `m8-perf-headed.json` | S3 |
| G2 | P2 scroll responsiveness | same | S3 |
| G3 | P3 zoom responsiveness, Zoom to Fit | same | S3 |
| G4 | P4 frame pacing | same | S3 |
| G5 | P5 long tasks | same | S3 |
| G6 | P6 selection latency | same | S3 |
| G7 | P7 edit latency | same | S3 |
| G8 | P8 autosave | same | S3 |
| G9 | P9 memory | same | S3 |
| G10 | P10 virtualisation | same | S3 |
| G11 | P11 stability over 10 minutes | same | S3 |
| H1 | R1 compositing | `test_render_measured.py` / `test_render_matrix.py` | S4 |
| H2 | R2 track stacking | same | S4 |
| H3 | R3 all 21 transitions | same | S4 |
| H4 | R4 all 7 looks and effect order | same | S4 |
| H5 | R5 transform, crop, position | same | S4 |
| H6 | R6 frame accuracy, including late in a 4 h sequence | same | S4 |
| H7 | R7 A/V sync | same | S4 |
| H8 | R8 output integrity, every format | same | S4 |
| I1 | The `remove_silence` regression test passes | `test_remove_silence_regression.py` | S2 |
| J1 | `npm audit` clean or each advisory documented | `docs/audits/m8-audit.json`, report table | S2, S7 |
| J2 | `pip-audit` clean or each advisory documented (installed, AI requirements, ASR lock) | same | S2, S7 |
| K1 | Phase 4 items labelled Phase 4 and not available without their runtime | `test_scope_labels.py` | S2 |
| K2 | §11 items not offered by any control | `test_scope_labels.py` and the browser scan | S2 |
| K3 | No out-of-date capability label (caption burn-in corrected) | `test_scope_labels.py` | S2 |
| K4 | Reels & Shorts and Phase 4 not started | report statement; no code under their names | S7 |
| L1 | Full regression green at the closeout | §13.2 results | S7 |
| L2 | Report, ARCHITECTURE, SECURITY and screenshots updated | the closeout commit | S7 |

---

## 16. Out-of-scope items and unresolved questions

### 16.1 Not in M8

- **Reels & Shorts** (the separate brief).
- **Phase 4:** the AI Generator, API key storage, cloud providers.
- **Every `PHASE3_PLAN.md` §11 item:** keyframes, motion tracking, multicam, colour wheels/curves/LUTs, speed ramps, generative video, diarisation, caption translation, GPU encoding, collaborative editing, sync lock, insert/overwrite modes, persistent undo, compositing in Quick preview.
- **A new desktop shell** (Q1).
- **The Quick Preview loop-seam timing race**, unless separately authorised.
- **Refactoring** of accepted M1–M7 code.

### 16.2 Questions for the owner and the reviewer

| # | Question | Proposal |
|---|---|---|
| Q1 | The desktop app was removed in `c99ef68` at the owner's request. Brief item E asks to verify that it builds and launches. | Record E as not applicable, with the removal commit and a check that no live reference remains (E1). A desktop shell, if wanted, is new scope after Phase 3. |
| Q2 | The old web UI was removed in the same commit. | D verifies the retirement (every old route 404) and the kept parts (§11.2). |
| Q3 | `remove_silence` has no caller now. Should M8 **fix** its padding-only pieces (the recorded follow-up) and test the fixed behaviour, or **pin** today's behaviour with a characterisation test? | Fix and test: `processors.py` is a kept module, and the gate was approved as "regression test passes" after the correction. The fix is small and contained, in S2 with its own commit. |
| Q4 | Re-lock the optional ASR set with `filelock==4.2.12`? | Yes (§12). |
| Q5 | Where does `pip-audit` live? | A separate audit venv made by `tools/run_audits.py` (not in the app's requirements), with its version pinned in the script; the alternative is a pinned line in `requirements-dev.txt`. |
| Q6 | The 2,000-clip definition and the §9.3 thresholds. | The M5 shape (1,000 V + 1,000 linked A), with the 8-track variant recorded too; the thresholds as proposed in §9.3, judged in headed Edge. |
| Q7 | `PHASE3_PLAN.md` §10 refers to "the acceptance list in the brief". The brief PDF in the repository folder is image-only and could not be read by the tools used here. | Confirm that §15 is complete, or supply the brief's list so rows can be added. |
| Q8 | Real footage for the whole-flow run? | Generated fixtures are the gate. Optionally one or two short owner clips with speech, kept local and never committed, for a recorded (not gating) extra run. |
| Q9 | Should the §11 items get capability rows ("Not implemented") in the Model Center, or is "no control offers them" enough? | No new rows: they appear nowhere today, and K2 proves that by test. The plan's wording "shown as Not implemented wherever they could appear" is then met. |
| Q10 | Browsers: Edge only (installed, used by every suite)? | Edge only, as in Phases 1–3. Chrome or Firefox would be new infrastructure. |
| Q11 | A screen-reader pass (NVDA) is not automated. | One owner check of the keyboard flow with NVDA, recorded as a note, not a gate. |
| Q12 | Documentation corrections found in §2.11 (M6 row history text, `PHASE3_PLAN.md` §5.4 desktop line). | Corrected in S7, with the closeout docs. |

---

## 17. Proposed implementation order and commit boundaries

| Order | Stage | Commit includes | Can run in parallel with |
|---|---|---|---|
| 1 | **S1** Security sweep | `test_security_sweep.py`, `test_socket_origin.py`, the route table in `SECURITY.md`, the report section; fixes (if any) in separate commits | S2, S3, S4 |
| 2 | **S2** Audits, labels, `remove_silence` | `tools/run_audits.py`, the audit JSON, the ASR re-lock (Q4), the `capabilities.py` label, `test_scope_labels.py`, `test_remove_silence_regression.py` (and the `processors.py` fix if Q3 = fix) | S1, S3, S4 |
| 3 | **S3** Performance | `tests/e2e/m8_perf.py`, results JSON, report section | S1, S2, S4 |
| 4 | **S4** Render correctness | new measured tests and helpers, evidence frames, report section | S1, S2, S3 |
| 5 | **S5** Whole flow | `phase3_m8_full_flow.py`, results, screenshots, report section | after S4 |
| 6 | **S6** Keyboard and accessibility | `phase3_m8_keyboard_a11y.py`, results, findings table, fixes in separate commits | after S5 |
| 7 | **S7** Regression and closeout | `phase2_image_flow` extension, `test_retired_ui.py`, full regression, audits again, report, ARCHITECTURE, SECURITY, PLAN corrections, screenshots, the completed §15 checklist | after S1–S6 |

Each stage is pushed with its results for independent review. **M8 is accepted once, as a whole, after S7**, when every §15 row is proven.

---

## Change log

- **Revision 1** (this one): the first M8 plan, from the accepted M7 HEAD `96352a0`. It contains the repository audit (§2), the stages (§4) and the thresholds set before any run (§8–§10).
