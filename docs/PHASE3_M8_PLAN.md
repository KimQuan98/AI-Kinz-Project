# Phase 3 / M8: Integration and Testing — implementation plan and test strategy

Status: **revision 7 (with the distance correction of 2026-12-11), for review. It amends the S4 render criteria R3 and R4 only (§10.1, §10.1.1, §10.1.2), as decided by the owner on 2026-12-11 (Q-R3 and Q-R4).** Revision 6 (`841b1d3`) is the approved plan under which M8 is implemented on branch `m8/impl`. Everything outside R3 and R4 is unchanged from revision 6.

- **Basis:** M7 was formally accepted by the owner after the independent review of `96352a0` (accepted HEAD `96352a0829480ffead3aff02734e92a660853cda`, branch `phase3/video-studio`). This plan is on branch `m8/plan`, made from that commit. Revision 1 is `6fd7efb`; revision 2 is `8bb3de7`; revision 3 is `94ffbf6`; revision 4 is `c02c0ac`; revision 5 is `1d33250`; revision 6 is `841b1d3`.
- **Authority, in this order:**
  1. `PHASE3_PLAN.md` §10, the M8 row and the release gates approved after M3;
  2. **Section 7 of the original implementation brief**, `AI_Kinz_Studio_Claude_Implementation_Brief_v3_Reels_Shorts.pdf`, page 28 ("Testing, release gates and product boundaries"), and Section 8, page 29 (the Phase 3 / Phase 4 boundary). Every applicable Section 7 requirement is traced in §15.2;
  3. the owner's M8 planning brief of 2026-12-10 (items A–K), the Revision 2 review (items A–H), the Revision 3 review (items 1–8), the Revision 4 review (items 1–4), the Revision 5 clarification (`baseline_commit` and `--check`), the Revision 6 review (the generation commit, and the legacy report blob) and the owner's S4 decisions of 2026-12-11 on Q-R3 and Q-R4 (revision 7).
  Where these differ from the repository (the old UI and the desktop app were removed on 2026-12-03), the plan says so and asks (§16).
- **What this commit changes (revision 7):** this document only: the R3 and R4 rows of §10.1, the new §10.1.1 (R3) and §10.1.2 (R4), the checklist rows H3 and H4 (reworded, no row added or removed), the status lines above and the revision entry (change log). `PHASE3_PLAN.md` and `PHASE3_REPORT.md` on this branch are not changed; the live M8 status is in `PHASE3_REPORT.md` on `m8/impl`. **No application code, test or dependency is changed. Nothing was installed.** The original PDF and the accepted M7 baseline are unchanged.
- **Correction to revision 7 (this commit; documentation only):** after the review of the S4 gate, the explanation of the distance transition in §10.1.1 (checks 4 and 5 and the measured line) is corrected, and the change log records it. The measured dissolve control has 0.07 of the far half within 8 levels of B at transition frame 9, so the earlier sentence that a dissolve cannot bring a far block within the threshold was wrong. The criteria, thresholds and measured values are unchanged; the controls of check 5 are stated per check. No other section is changed.
- **Implementation** of M8 was authorised on revision 6 and continues on `m8/impl`. The R3/R4 criteria of revision 7 were approved by the owner on 2026-12-11; this text is submitted for independent review of its accuracy. S4 is not accepted, and S5 does not start before S4 is formally accepted. Reels & Shorts and Phase 4 stay outside M8.

**What M8 is:**
- proof, in a real browser, that the parts built in M1–M7 work together, including after a reload and on a project saved earlier;
- a security sweep of every route in the running application;
- the regression of what must keep working: Video Studio, Image Studio, uploads, processors, captions, font manifests and historical projects;
- the six release gates approved after M3, each measured against a threshold set in this plan before the run.

**What M8 is not:** new features. M8 adds tests, measurements and documentation, plus the corrections that a gate requires. When a gate finds a defect, the fix is made in its own commit, with a test that fails before it, and is reported (§4.0). Two such fixes are already known and planned: the `/logout` method (§2.3) and `remove_silence` (§2.8). Accepted M1–M7 behaviour is not refactored.

**How to read this plan.** §2 holds what was **found in the repository**, with the command or file that shows it. §3 onwards holds what is **proposed**. The status words are the Phase 3 ones: *Implemented and verified*, *Implemented but not sufficiently verified*, *Partial*, *Not implemented*, *Not applicable*.

---

## 1. Executive summary and objectives

**Where the project stands (found).** M1–M7 are built and formally accepted. The last full regression at `96352a0` passed:
- pytest: 1,465 passed and 37 skipped (opt-in real-model tests, §13.3), plus 52 transcription tests;
- Vitest: 446 tests;
- tsc, oxlint (0 warnings) and the build;
- all 25 browser suites: every check passed, with no console errors.

**Gaps (found).**
1. **No single browser run of the whole flow.** Upload → arrange → captions → audio → render → reload → reopen → render again is covered piece by piece, never as one flow (§2.4).
2. **No route-by-route security check.** The running application has **89 URL rules (91 rule–method pairs)**, plus the Socket.IO endpoint, which is outside the Flask URL map. No test lists them (§2.3).
3. **`/logout` is a GET request that changes the authentication state.** With `SameSite=Lax` session cookies, a top-level cross-site GET navigation to `/logout` (a link the user follows, or a redirect) signs the user out (§2.3).
4. **`Origin: null` is treated like a missing Origin**, and a request with neither Origin nor Referer passes the same-origin check; the CSRF token is then the only barrier. That intended behaviour is not documented or tested (§2.3).
5. **The 4-hour / 2,000-clip gate has not been measured as required** (§2.5).
6. **Render correctness is measured for 1 of 21 transition types and 1 of 7 looks.** Output checks are not split by format kind (§2.6).
7. **Historical project compatibility is tested at the database level only.** No test opens a sequence saved by an earlier milestone, edits it, saves and renders it (§2.11).
8. **No database backup is made before a migration**, although Section 7 names a "backup strategy" as a mitigation (§2.11).
9. **The accessibility scan stops at M6** (§2.7).
10. **The `remove_silence` regression test, an approved release gate, does not exist.** The function also has a second possible defect: overlapping pieces when the padding is large (§2.8).
11. **`pip-audit` finds 30 advisories in `filelock` 4.2.11.** Only **one is fixed in 4.2.12; 29 need 4.3.0** (§2.9). The upstream `tox-dev/filelock` GitHub Security page lists **two further advisories, published 2026-12-10**: **GHSA-wr33-425q-xc9r** (up to 4.4.1, fixed in 4.4.2) and **GHSA-fc9f-wpf7-548x** (up to 4.3.2, fixed in 4.3.3). These were found by a manual check; **pip-audit did not list them** (§2.9 (b)). The target is therefore **at least 4.4.2**, uploaded to PyPI on 2026-12-10, so the 14-day rule holds it back until 2026-12-25 unless the owner approves an exception (§12, Q4). **`tools/lock_asr.py` applies the 14-day rule only to versions that differ from the installed environment**, so installing a version first bypasses it (§2.9).
12. **Capability metadata:** `text_to_video` and `image_to_image` are Phase 4 items without `phase=4`, and the `subtitles` row is out of date. All 23 ids are classified in §2.10.
13. **Brief items D and E no longer have their subject.** The old web UI and the PyQt desktop app were removed in `c99ef68` at the owner's request (§2.2).

**Objectives.** Close each gap with a test or a measurement whose threshold is set in advance. Make only the corrections a gate needs. Trace every Section 7 requirement to a row of the acceptance checklist (§15), and name the evidence for every row.

---

## 2. Current repository and architecture audit (found, at `96352a0`)

Method: the files were read and the commands were run on the owner's machine (Windows 11, Python 3.12.10, Ryzen 7 7800X3D, 16 threads, 31 GB, Edge 158, FFmpeg 9.0.2 from imageio-ffmpeg). The route inventory comes from the running application's `app.url_map`, read by a scratch script that imports `web_server` with a throwaway data folder. No repository file was changed. Nothing is assumed complete because its unit tests pass: each row says what its evidence actually covers.

### 2.1 Components

| Component | Where | Evidence found |
|---|---|---|
| Phase 1 core: accounts, CSRF, Host/Origin/Referer checks, projects, media, jobs, Socket.IO | `web_server.py`, `auth.py`, `studio_api/{api,security,sockets,storage,db}.py`, `studio_api/jobs/` | `tests/test_security.py` (17), `test_v2_api.py` (14), `test_jobs.py` (15), `test_runner_lanes.py` (9), `test_serving.py` (11), `test_phase1_closeout.py` |
| Phase 2 Image Studio | `studio_api/image_api.py` (13 rules), `studio_api/image/`, `frontend/src/features/image/`, `pages/ImageStudio` | 70 pytest tests in 8 `test_image_*.py` files; browser suite `phase2_image_flow.py` |
| Phase 3 Video Studio | `studio_api/video_api.py` (44 rules), `studio_api/video/`, `frontend/src/features/video/`, `pages/VideoStudio` | pytest files among the 57 in `tests/`; 22 browser suites; Vitest 21 files |
| Timeline document | `studio_api/video/timeline.py`: `SCHEMA_VERSION = 1` since M1. Fields added in later milestones are optional, with defaults (for example `locked`); the server refuses any other schema number | `test_video_timeline.py` (15) with fixtures `tests/fixtures/timeline/01–30` |
| Database | `studio_api/migrations/0001`–`0008` | `test_migrations.py` (10): fresh install, running twice, rollback of a failed migration, upgrade from a Phase 1 database, the 0008 data migration |
| Render compiler and renderer | `compiler.py`, `render.py` (8 formats, §2.6), `render_job.py` | `test_render_compiler.py` (27), `test_render_measured.py` (21), `test_render_jobs.py`, `test_render_retry.py`, `test_render_delete.py`, `test_audio_groups.py` |
| Caption fonts | `studio_api/video/fonts.py` with the manifest `assets/fonts/fonts.json` (24 files, SHA-256 checked at startup) | `test_caption_fonts.py` (26), `test_ass_writer.py` (fallback runs) |
| Processors (kept from the old app) | `processors.py` | `test_processors_regression.py`, `test_processors_m1_fixes.py`, `test_phase1_closeout.py` |
| Browser automation | Playwright driving the installed Edge; each suite starts `web_server.py` on its own port with throwaway data | 25 suites (26 scripts in `tests/e2e/`, including the perf script), each writing a results JSON and screenshots |
| Accessibility | axe-core 4.14.1 (dev dependency) in `phase3_m6_keyboard_a11y.py` (30 scans), `phase3_m6_flow.py`, `phase3_m5_flow.py` | Gate in M6: 0 serious and 0 critical |
| Performance | `tests/e2e/m5_timeline_perf.py`, `tests/perf_video_analysis.py`, `tests/perf_transcribe.py` | `docs/screenshots/phase3/m5-perf-{before,after}.json`, `m4-performance.json` |
| Dependency control | `requirements.txt`, `requirements-dev.txt`, `requirements-ai.txt` (optional, not installed), `requirements-asr.lock.txt` (hash-locked, made by `tools/lock_asr.py`), `frontend/package-lock.json` | `test_asr_lock.py`; no `pip-audit` in any requirements file |

### 2.2 The old web UI and the desktop app (found)

- **Both were removed on 2026-12-03 at the owner's request**, in commit `c99ef68`. Removed:
  - `app.py`, `main.py`, `engine.py`, `screenshot_app.py` and `preset_manager.py`;
  - `build/` (the PyInstaller scripts) and `templates/index.html`;
  - about 1,560 lines of old routes;
  - PyQt6 and PyInstaller from the requirements;
  - `test_desktop_smoke.py` and `test_legacy_routes.py`.
- **Kept:**
  - the sign-in pages and `static/js/i18n.js`;
  - `processors.py`;
  - `generator.py`, which the Model Center capability check uses;
  - all of `studio_api` and the React frontend.
  `/` redirects to `/studio`, and the old routes answer 404 (`test_security.py::test_removed_old_app_routes_are_gone`).
- **No desktop application exists in the repository**, so there is nothing to build or launch. `PHASE3_PLAN.md` §5.4 still mentions a desktop smoke test and a PyInstaller build in M8; that line predates the removal.

### 2.3 Routes and security (found)

**Inventory from the running `app.url_map`** (HEAD and OPTIONS left out, because Flask adds them to every rule):

| Group | Rules | Endpoints |
|---|---|---|
| `studio_api` blueprint (`/api/v2/…` core) | 22 | projects, media, jobs, settings, activity, csrf, me, capabilities |
| `studio_image` blueprint | 13 | image analysis, plans, previews, edits, export, versions, models |
| `studio_video` blueprint | 44 | sequences, timeline, revisions, derivatives, analysis, plans, captions, transcripts, previews, renders, fonts, formats |
| `auth` blueprint | 4 | `/login` (GET, POST), `/register` (GET, POST), `/logout` (GET), `/forgot-password` (GET) |
| Application routes | 6 | `/` (302 to `/studio`, for every caller), `/favicon.ico` (301 to `/static/favicon.svg`, for every caller), `/studio` and `/studio/<path:subpath>` (signed out: 302 to `/login?next=…`), `/studio-assets/fonts/<name>`, and Flask's `/static/<path:filename>` |
| **Total** | **89 rules** | **91 rule–method pairs**: GET 48, POST 32, DELETE 6, PATCH 3, PUT 2 |
| Outside the URL map | — | The Socket.IO endpoint `/socket.io/`, served by Flask-SocketIO's middleware, with one connect handler (`studio_api/sockets.py`): signed-in users only, each in its own room `user:<id>` |

Revision 1 reported "84 routes". That subtotal left out the four auth rules and the static route, and it was not read from `url_map`.

**The two redirect routes (found with the Flask test client, Host `127.0.0.1:5000` and `localhost:5000`, signed out):**
- `GET /` → **302**, `Location: /studio`. The redirect comes before any login check; the anonymous redirect to sign-in happens at the next hop (`GET /studio` → 302, `Location: /login?next=/studio`).
- `GET /favicon.ico` → **301**, `Location: /static/favicon.svg` (`web_server.py`, `redirect(..., code=301)`); `GET /static/favicon.svg` → 200.

**`/logout` (finding).**
- **The route.** In `auth.py`, `@auth_bp.route("/logout")` accepts GET only, is `@login_required`, and calls `logout_user()`, so it changes the authentication state on a GET.
- **Where the frontend uses it.** Plain links: the `AppShell.tsx` menu item "Sign out" and the `SettingsPage.tsx` "Sign out" button.
- **How it can be abused.** Session cookies are `SameSite=Lax`. A Lax cookie is sent on a **top-level cross-site navigation that uses GET**:
  - the user follows a link on another site;
  - another site sets `window.location` or opens a window;
  - another site submits a GET form;
  - a redirect occurs during such a navigation.
  Any of these to `/logout` signs the user out.
- **What does not carry it.** Lax cookies are **not** sent on cross-site subresource requests: `<img>`, `<script>`, `<iframe>`, `fetch` and XHR. An image tag on another site therefore does not sign the user out. (Revision 2's summary said it could; that was wrong.)
- **Impact:** forced sign-out (nuisance and denial of service), with no data loss.
- **No test covers `/logout`.**

**The same-origin check (finding, `studio_api/security.py`, `_host_origin_and_login_guard`).** For an unsafe method (POST, PUT, PATCH, DELETE):
- an `Origin` that is present, not `"null"` and not allowed → 403;
- otherwise (no `Origin`, or `Origin: null`) the `Referer` is checked: present and not allowed → 403;
- **no `Origin` and no `Referer` → the check passes.** Flask-WTF's CSRF token is still required on every unsafe request: `WTF_CSRF_SSL_STRICT` is `False`, so Flask-WTF checks no Referer itself.
- **`Origin: null`** (sent by sandboxed frames, some redirects and `file:` pages) is treated as missing.
- Today's tests cover a foreign Origin and a foreign Referer. They do not cover a request with neither header, or `Origin: null`.

**Also tested today:**
- anonymous POST refused, and CSRF required, including on multipart uploads;
- a foreign Host refused (400);
- IPv6 host lists;
- no open redirect at login;
- the socket requires a login, and socket events are isolated per user (with the test client);
- ownership, with 404 for another user's ids, per feature (for example `test_video_sequences.py`, `test_render_jobs.py`, `test_image_security.py`, `test_permanent_delete.py`, `test_delete_races.py`).

**Not found:**
- a test that walks `app.url_map` and fails when a rule is unclassified;
- a cross-origin Socket.IO handshake against a running server (the test client bypasses the CORS check);
- one place that tests path containment for every route that takes a name or key from the URL:
  - `/previews/<key>`;
  - `/sequences/<sid>/captions/<track_id>.<fmt>`;
  - `/media/<mid>/derivatives/<kind>`;
  - `/studio-assets/fonts/<name>`;
  - `/studio/<path:subpath>`;
  - `/static/<path:filename>`.

### 2.4 Workflow coverage in the browser (found)

| Step | Covered by | Gap |
|---|---|---|
| Upload | `phase3_m1/m2_flow`, `upload_progress_check` (file chooser, progress, cancel, network abort) | — |
| Arrange (drag, move, trim, split, link, transitions, picture controls) | `phase3_m3_flow`, `m6_clip_move`, `m7_render_flow` | — |
| Captions (import, edit, style, position, transcribe) | `phase3_m6_flow`, `m6_caption_*`, `m6_s4_ui` | — |
| Audio (gain, mute, solo, loop, ducking, extract) | `phase3_m6_audio_flow`, `m6_audio_review` | — |
| Render and export | `phase3_m7_render_flow` (53 checks) | Does **not** reload the page |
| Reload and restore | `phase3_m1_flow` (4 reloads), `phase3_m6_flow` (2) | No render after a reload |
| **The whole chain in one run, with a second render after a reload** | — | **Not covered** |
| **A sequence saved by an earlier milestone, opened and edited** | — | **Not covered** (§2.11) |

### 2.5 Performance (found)

- `m5_timeline_perf.py` (M5) generates the gate's sequence with a fixed seed (5): 4 hours, 2,000 items. That is 1,000 clips on V1 and 1,000 linked clips on A1; 2,000 is the timeline's item limit, `timeline.LIMITS["items"]`.
- **What it measured:**
  - requestAnimationFrame intervals during 60 Shift+wheel scroll steps and 20 Ctrl+wheel zoom steps, in **headless** Edge (after M5: p95 5.7 ms);
  - DOM nodes under `.tl-grid`: 19,089 at Zoom to Fit, 269 in a 60 s view.
- **Limits of that evidence:**
  - Headless Edge schedules frames on its own timer. A rAF interval shows that frames were produced, not how long the page took to show the result of an input.
  - Not measured: the time to open the sequence, selection and edit latency, drag, memory, autosave of a 2,000-item document, stability over a longer session, large source files, and the Zoom to Fit view.
- **No pass/fail threshold** exists.

### 2.6 Render correctness (found)

**Formats** (`render.FORMATS`), in three kinds:

| Kind | Formats | Streams written | Container flags |
|---|---|---|---|
| Video | `mp4_h264`, `mp4_h265` (AAC), `webm_vp9` (Opus), `mov_prores` (PCM) | video and **always** audio (silent when the timeline has none); optional soft subtitle streams (`mov_text` for MP4/MOV, `webvtt` for WebM) | `+faststart` for `.mp4` and `.mov` |
| Audio only | `m4a` (AAC), `wav` (PCM s16), `mp3` (LAME) | audio only | `+faststart` for `.m4a` |
| Image sequence | `gif` (rendered as H.264 segments, converted at `GIF_FPS`, at most `GIF_MAX_S` = 60 s and `GIF_MAX_PX`) | video only, no audio | — |

**The renderer's own output check** (`render.check_output`, with `Expect` from `render_job.py`) verifies:
- the streams expected for the kind;
- the size, the frame rate and the frame count (video);
- the duration, and the number of subtitle streams;
- a clean decode of the **first and last second only**;
- that the output is not silent where the timeline has sound.

It does not decode the whole file, compare the stream durations or check the container layout.

| Area | Measured today (`test_render_measured.py`, `test_render_compiler.py`) | Gap |
|---|---|---|
| Frame accuracy | Frame-exact cuts across segment joins; gaps are background; fractional rates and speed choose the nearest source frame; every frame exactly once; exact ranges; exact rendered preview | A range late in a 4 h sequence |
| Compositing and track stacking | Upper track on top, with transform and opacity (2 tracks); hidden tracks | 3 or more tracks; a muted or hidden middle track |
| Transitions | Dissolve placement and frame count; chained transitions; compiler offsets for any type | **20 of 21 types** not rendered and measured |
| Effects and looks | Black-and-white look, brightness | **6 of 7 looks**; contrast, saturation; effect order |
| Transform, crop and position | Crop then rotate; contain and cover; position (compiler) | Measured position, scale or rotation in the output |
| A/V sync | Flash and beep within 1 frame across joins; crossfade level | Late in a 4 h sequence; after speed changes |
| Output integrity | Every format passes `check_output`; a corrupt cached segment is rendered again; HDR tone-mapped | A full decode with errors fatal; stream durations compared; `faststart` layout checked; per-kind expectations (§10.2) |
| Preview/export parity | The rendered preview uses the compiler and is frame-exact (`test_rendered_preview_uses_the_preview_encoder_and_is_exact`); the caption position in the browser matches libass (`phase3_m6_caption_position`) | A parity case containing captions, a look, a transform and audio together. Quick preview is **Partial by design** (one picture; no transitions, looks or crop, as the viewer states) and is not claimed as parity |

### 2.7 Keyboard and accessibility (found)

- `phase3_m6_keyboard_a11y.py` (M6) covers:
  - a keyboard-only edit;
  - focus rings at every Tab stop of the editor;
  - 30 axe scans (0 serious and 0 critical).
- **Live regions in the code:**
  - `role="status"` / `aria-live="polite"` on upload progress, the analysis states and image edit jobs;
  - `role="alert"` on form errors.
  Whether a **save**, a **render start**, a **render completion** and a **deletion** are announced has **not been verified by any test** (the target of §8 K8).
- **Not covered:**
  - the M7 controls (Export manager, render history checkboxes and confirmation, transition inspector, picture controls, stage-bar Export);
  - a render started by keyboard;
  - pages outside the Video Studio;
  - responsive layout below 1400 px wide, except the M7 stage-bar check;
  - a screen-reader run.

### 2.8 The `remove_silence` release gate (found)

- `VideoProcessor.remove_silence` (`processors.py:496`) runs `silencedetect` and pairs each `silence_start` with each `silence_end`. With padding `p` (default 0.15 s) it keeps:
  - `[max(0, prev_end − p), min(D, silence_start + p)]` for each silence, if longer than 0.05 s;
  - then `[max(0, last_end − p), D]` if `last_end < D − 0.05`.
- **The function's three copy-unchanged paths (existing behaviour, `shutil.copy2`, returns `True`):**
  1. no audio stream, or no duration → copy;
  2. `silencedetect` reports no silence → copy;
  3. no kept piece remains → copy.
  **M8 preserves all three.** A change to them would need separate authorisation.
- **What FFmpeg reports at the end of a stream (probe, 2026-12-10, FFmpeg 9.0.2, generated files in the scratch folder only, `silencedetect=n=-35dB:d=0.5`):**
  - a 3 s file of digital silence: `silence_start: 0`, then `silence_end: 3`;
  - a 4 s file with a tone for 1.5 s, then silence: `silence_start: 1.5`, then `silence_end: 4`.
  So this FFmpeg reports a `silence_end` at the end of the stream.
- **Defect 1 (recorded since M2, `PHASE3_REPORT.md`):**
  - **At the start:** a file that starts with silence gives `silence_start = 0`. The first piece is then `[0, p]`, a padding-only piece.
  - **At the end:** M2 recorded a possible padding-only last piece. With the end-of-stream `silence_end` above, the code adds no tail piece for a trailing silence, so this part is **not expected with FFmpeg 9.0.2**. Case (a) records it.
  - **All silence: the fix changes its observable behaviour.**
    - **Today:** derived from the code and the probe above, the function keeps `[0, min(p, D)]` (0.15 s by default). It writes a **0.15-second, padding-only output**, re-encoded.
    - **After the proposed fix:** pieces that contain no speech are dropped, so no piece remains, and the existing path 3 runs. The output becomes a **byte-identical copy of the original file** (`shutil.copy2`; same SHA-256), and the function returns `True`.
    - **This is a behaviour change**, from a 0.15 s file to a full-length copy, and it is part of what Q3 asks the owner to approve. It uses the existing copy rule rather than a new one.
  - **Paths 1 and 2 are unchanged:** no audio (or no duration), and no silence detected, still copy as they do today.
  - **Audio without video:** the fix is **not** broadened to that case (see Streams below).
- **Possible defect 2 (found while planning, unproven):** when `2p` is larger than a detected silence (for example `p = 0.4` with `min_duration = 0.5`), consecutive pieces overlap. `concat` then plays the overlapping audio twice. The test in §4 S2 measures this rather than assuming it.
- **Streams:** the trim-and-concat graph reads `[0:v]` and `[0:a]` and always writes one video and one audio stream. An input with audio but **no video** and some silence is outside what the function handles today. Case (g) records what it does, and nothing is changed for it without authorisation (Q3).
- **No test calls `remove_silence`.** Since `c99ef68` it also has **no caller**: the old UI and the desktop app, its only users, are gone. `detect_silence` was fixed in M2 and is tested.

### 2.9 Dependency audits (found, run on 2026-12-10)

| Audit | Result |
|---|---|
| `npm audit` (frontend, 128 packages) | **0 vulnerabilities** |
| `pip-audit 2.10.1`, run from a separate venv against the project's `.venv` site-packages (91 packages: core, ASR and dev) | **30 advisories, all in `filelock 4.2.11`**: **CVE-2026-144405** (GHSA-386w-3w6q-9c53) is fixed in **4.2.12**; the other **29** (CVE-2026-144333, -144334, -144335, -144336, -144338, -144339, -144340, -144342, -144349, -144350, -144351, -144352, -144353, -144381 … -144389, -144391 … -144395, -144403, -144404) are fixed in **4.3.0**. Each id and its GHSA alias are in the run output |
| `requirements-ai.txt` (optional, **not installed**) | **Not audited** (an installed-package audit cannot see it) |

- **Where `filelock` comes from:** it is pinned by hash in `requirements-asr.lock.txt` (`filelock==4.2.11`), pulled in by `huggingface_hub`, which declares `filelock>=3.10.0`. Every 4.x version satisfies that range. `filelock` has no dependencies, and every version below declares `Requires-Python >=3.11`.
- **Advisory text (from the run output):** the advisories concern lock files and directories that another local account can reach (shared or group-writable lock directories, permission inheritance, and Windows access to lock files). The fix versions are in the run output.

**(a) Automated audit findings: `pip-audit` (2026-12-10, about 13:30 UTC, read-only).**
- **How it was run:** `pip-audit 2.10.1`, from the separate audit venv, with `--no-deps --disable-pip`, one pinned `filelock` version at a time, against both the PyPI and the OSV sources.
- **Results:**
  - **4.2.11:** 30 advisories (the 30 above);
  - **4.3.0, 4.3.2, 4.3.3, 4.4.0, 4.4.1 and 4.4.2:** none.
- **What pip-audit did not detect:** neither source listed the two GitHub advisories in (b) below, so **pip-audit did not detect them**. Its result for 4.3.0 to 4.4.1 ("none") is therefore incomplete, and is not used as evidence that those versions are safe.

**(b) Manual findings: upstream GitHub Security advisories (checked by hand on 2026-12-10, not by pip-audit).**
- **Where they appear:** the `tox-dev/filelock` repository's Security page lists two advisories, both published 2026-12-10. They were read through GitHub's repository-advisory API (`/repos/tox-dev/filelock/security-advisories/<id>`).
- **Where they do not appear:** the global GitHub Advisory Database (`/advisories/<id>`) answered **404** for both at the time of the check. That is consistent with pip-audit's sources not listing them.
- **The fix versions:** taken from the advisories' patched-version fields and confirmed in the upstream changelog (`docs/changelog.rst`, "Security" sections of 4.4.2 and 4.3.3).

| Advisory | CVE | Severity (as given) | Summary (from the advisory) | Affected | Fixed | Changelog | Source |
|---|---|---|---|---|---|---|---|
| **GHSA-wr33-425q-xc9r** | none assigned | low | `SoftReadWriteLock` deletes files in a directory another account renames to its path. On POSIX, where another local account can rename entries in the lock's parent and the parent has no sticky bit, that account can rename one of the locking account's directories to `<lock>.rw`. The next `read_lock()`/`write_lock()` then deletes all but the newest 64 matching files in its `gen` subdirectory and can rewrite `gen/epoch` and `gen/HEAD`, with the locking account's permissions | `>= 4.0.0, <= 4.4.1` | **4.4.2** | 4.4.2 (2026-12-10), Security: `SoftReadWriteLock`/`AsyncSoftReadWriteLock` refuse a directory renamed to `<path>.rw` whose generation records the lock did not write | https://github.com/tox-dev/filelock/security/advisories/GHSA-wr33-425q-xc9r |
| **GHSA-fc9f-wpf7-548x** | none assigned | low | A denied lock-file create tells another account whether a symlinked path exists. On Unix, when creating the lock file is denied, `UnixFileLock` checks existence with `Path.exists()`, which follows symlinks. Another local account that can rename entries in the lock's directory can swap a symlink in, and learn from how `acquire()` ends whether the target exists for the locking account | `>= 3.20.4, <= 4.3.2` | **4.3.3** | 4.3.3 (2026-12-04), Security: `FileLock` no longer follows a symlink at the lock path to decide whether the file exists | https://github.com/tox-dev/filelock/security/advisories/GHSA-fc9f-wpf7-548x |

- **What this means for the target:**
  - the locked 4.2.11 is affected by both;
  - 4.3.0 to 4.3.2 are affected by both;
  - 4.3.3, 4.4.0 and 4.4.1 are affected by GHSA-wr33-425q-xc9r;
  - **4.4.2 is the lowest version that clears all 32 (the 30 from (a) plus these 2).**
- **Exposure here:** both are local, multi-account attacks on POSIX/Unix lock directories. This application runs on Windows, as a single user. That lowers the exposure but does not remove the advisories, which stay open rows until the re-lock (§12).
- **The proposed minimum stays `filelock==4.4.2`**, unless the fresh audit at S2 (automated and manual) finds a newer required version.

**Upload times (PyPI JSON API, read-only), and the date from which each version passes the 14-day rule:**

| Version | Uploaded (UTC) | Earliest `RELEASE_CUTOFF` that passes (the tool compares at 00:00 UTC) |
|---|---|---|
| 4.2.11 (locked now) | 2026-11-17 06:35 | — |
| 4.3.0 | 2026-11-22 02:15 | 2026-12-07 |
| 4.3.2 | 2026-11-27 22:58 | 2026-12-12 |
| 4.3.3 | 2026-12-04 18:20 | 2026-12-19 |
| 4.4.1 | 2026-12-09 04:12 | 2026-12-24 |
| **4.4.2** | **2026-12-10 00:55** | **2026-12-25** |

**How the lock is made, and a finding about its 14-day rule (`tools/lock_asr.py`, read):**
1. `pip freeze` of the venv becomes a constraints file, so every installed package is held at its installed version.
2. The resolver runs with the `ROOTS` pins (today `filelock==4.2.11`, among others).
3. **The 14-day rule is applied only to packages whose locked version differs from the installed one** (`check_ages`: `r["new"] = have.get(name) != r["version"]`, where `have` is `pip freeze`). For a package already installed at the locked version, the upload date is recorded but not enforced.
- **Finding 1, the bypass:** installing a newer version into the venv first makes it "not new", so the rule is skipped. Revision 2's procedure (install `filelock==4.3.0`, then regenerate) would have done exactly that.
- **Finding 2, the cutoff date:** nothing stops `RELEASE_CUTOFF` from being set after the day the tool runs. A future cutoff makes a young version look old enough.
- **Revision 2's step was wrong:** an upgrade by "a new pin and a new cutoff" is not enough on its own to keep the policy. §12 replaces that procedure.

### 2.10 Scope labels and capability metadata (found)

`capabilities.report()` at the accepted baseline returns **23 records** (read on this machine on 2026-12-10, with the same scratch script; this is what `GET /api/v2/capabilities` serves). Revision 2 listed only 16 of them. **All 23**, in the six groups that `test_scope_labels.py` will check (7 + 4 + 3 + 4 + 5 = 23):

| Group | Id | Category | Status here | `phase` | Statuses the test allows | Finding |
|---|---|---|---|---|---|---|
| **A. Phase 4 generation** (7) | `sd` | generation | missing | 4 | `available` or `missing` (runtime) | correct |
| | `cogvideox` | generation | missing | 4 | `available` or `missing` (runtime) | correct |
| | `ken_burns` | generation | not_implemented | 4 | `not_implemented` | correct |
| | `dalle3` | generation | disabled | 4 | `disabled` | correct |
| | `kling` | generation | disabled | 4 | `disabled` | correct |
| | `text_to_video` | generation | not_implemented | **None** | `not_implemented` | **missing `phase=4`** |
| | `image_to_image` | generation | not_implemented | **None** | `not_implemented` | **missing `phase=4`** |
| **B. Phase 3 video** (4) | `subtitles` | video | not_implemented | 3 | `available` or `missing`, matching the libass probe | **out of date**: "Exporting a video, with or without burned-in captions, arrives in M7". M7 shipped burn-in |
| | `captions` | video | available | None | `available` or `missing` | correct |
| | `transcription` | video | missing | None | `available` or `missing` (optional install and model) | correct |
| | `video_analysis` | analysis | available | None | `available` or `missing` | correct |
| **C. Engines and runtime** (3) | `ffmpeg` | engine | available | None | `available` only: the application cannot run without it | correct |
| | `ffprobe` | engine | missing | None | `available` or `missing`; the detail says it is not required | correct |
| | `torch` | runtime | missing | None | `available` or `missing` (optional `requirements-ai.txt`) | correct |
| **D. Built Image Studio features** (4, Phase 2) | `bg_removal` | image | available | None | `available` or `missing` (model file) | correct |
| | `face_detection` | image | missing | None | `available` or `missing` (YuNet model) | correct |
| | `upscale` | image | missing | None | `available` or `missing` (PyTorch, spandrel, model file) | correct |
| | `image_analysis` | analysis | available | None | `available` or `missing` | correct |
| **E. Image features not built** (5) | `text_detection` | analysis | not_implemented | None | `not_implemented` | correct |
| | `text_removal` | image | not_implemented | None | `not_implemented` | correct |
| | `object_removal` | image | not_implemented | None | `not_implemented` | correct |
| | `generative_fill` | image | not_implemented | None | `not_implemented` | correct |
| | `bg_generation` | image | not_implemented | None | `not_implemented` | correct |

"Status here" is this machine's runtime: it depends on what is installed, and the test accepts the listed alternatives. For every id outside group A, the test asserts **`phase` is not 4**. Where `phase` is not None (only `subtitles`, 3), the test asserts the found value. For every id whose status is `missing`, it asserts the detail names what is needed (a non-empty requirement), as all of them do today.

- `sd` and `cogvideox` report `available` when their runtime is installed, although generation in the Studio is Phase 4. The Generator page is disabled ("arrives in Phase 4"), so no control offers them. Their status describes the runtime, not a feature. No test checks that combination.
- **The `PHASE3_PLAN.md` §11 items** (keyframes, motion tracking, multicam, colour wheels, curves and LUTs, speed ramps, generative video, diarisation, caption translation, GPU encoding, collaborative editing, sync lock, insert/overwrite modes, persistent undo, compositing in Quick preview) are offered by no control. The Transcribe panel says it does not translate. No test checks any of this.
- **Reels & Shorts:** only the sequence preset label "Vertical 1080 × 1920 · 30 fps (Shorts, Reels, TikTok)". That is an output size, not the Reels & Shorts editor.

### 2.11 Historical compatibility, recovery and documentation (found)

**Compatibility:**
- **The timeline document** has been at schema version 1 since M1. Later milestones added only optional fields with defaults. `validate()` refuses any other schema number with `timeline.schema`. There is no document migration, and none is needed today.
- **The database:** migrations 0001–0008 run in order, in a transaction. A failed migration is rolled back (`test_failed_migration_is_rolled_back`). A Phase 1 database upgrades (`test_upgrade_from_phase1_database`).
- **Not found:**
  - a test that opens a **sequence saved by an earlier accepted milestone** (for example M3, before M6's audio and caption fields or M7's looks), edits it in the browser, saves, reopens and renders it;
  - a database made by an earlier milestone's code, with media, revisions and renders, opened by today's code.
- **Backup:** `config.py` names a `backups` folder in a docstring, but **no code writes a backup**, and no backup is made before a migration. A migration failure rolls back, but nothing protects against a migration that succeeds with wrong data.

**Recovery (found):**
- jobs interrupted by a restart are marked interrupted and never re-run silently (`test_jobs.py::test_recovery_interrupts_and_never_reruns`);
- output is validated before it is registered (`test_recovery_completes_only_with_valid_output`);
- tmp files are swept (`test_tmp_sweep_on_recovery`);
- render retry after a restart reuses segments (`test_render_jobs.py::test_restart_recovery_then_retry_reuses_rendered_segments`);
- the leftover output of an interrupted render is removed (`test_render_retry.py`);
- image edit recovery (`test_image_edit.py::test_restart_recovery_rules_for_edits`);
- the timeline save is one `BEGIN IMMEDIATE` transaction with a base-revision check (`test_stale_base_revision_is_a_conflict_and_writes_nothing`);
- the client keeps unsaved edits in a checkpoint queue (`checkpointQueue.test.ts`).
- **Not found:** a browser test of a save interrupted by a network failure or a server stop, or of a restart in the middle of a render followed by a retry.

**Documentation (found):**
- the `PHASE3_REPORT.md` M6 row ends with history text that contradicts its start;
- `PHASE3_PLAN.md` §5.4 still mentions the desktop smoke test;
- `SECURITY.md` has no route table.

### 2.12 Status summary

| Area | Status | Evidence / reason |
|---|---|---|
| Accounts, CSRF, Host/Origin/Referer, login guard | Implemented and verified, **except** `/logout` (GET, unprotected) and the missing-header/`Origin: null` cases (untested) | `test_security.py`; §2.3 |
| Owner isolation | Implemented, **not sufficiently verified** as a whole | Per-feature tests; no inventory |
| Socket.IO login and room isolation | Implemented and verified (test client) | `test_security.py`, `test_jobs.py` |
| Socket.IO cross-origin handshake | Implemented (configuration), **not verified** | — |
| Job runner, retry and recovery | Implemented and verified (pytest); **not verified in the browser** | §2.11 |
| Image Studio | Implemented and verified | 70 tests, `phase2_image_flow` |
| Sequences, revisions, conflicts, restore | Implemented and verified | M1 tests and flows |
| Historical project compatibility | **Implemented but not sufficiently verified** (database only) | §2.11 |
| Backup before migration | **Not implemented** | §2.11 (Q14) |
| Upload, proxies, metadata | Implemented and verified | M2 tests and flows |
| Timeline editing, zoom, virtualisation | Implemented and verified (function); performance **not sufficiently verified** | §2.5 |
| Analysis, Auto Edit | Implemented and verified | M4/M5 |
| Short-form framing | **Partial** (by design) | One static offset per clip |
| Captions, audio, transcription, fonts | Implemented and verified | M6 tests and flows, `test_caption_fonts.py` |
| Quick preview | **Partial** (by design) | One picture at a time |
| Rendering and export | Implemented and verified for what is measured; **not sufficiently verified** (§2.6) | — |
| Whole flow with reload and re-render | **Not sufficiently verified** | §2.4 |
| Keyboard and accessibility | Verified up to M6; **not verified** for the M7 controls, the other pages and announcements | §2.7 |
| Animation interpolation (keyframes) | **Not applicable in Phase 3** (keyframes are a §11 out-of-scope item); what does interpolate (transition progress, audio fades, the duck envelope) is tested | §15.2 U6 |
| `remove_silence` regression test | **Not implemented**; the function has a recorded defect | §2.8 |
| Dependency audits | npm clean; **pip: 30 advisories open** (`filelock` 4.2.11), plus the 2 reported on 2026-12-10; target at least 4.4.2; the lock tool's 14-day rule can be bypassed | §2.9 |
| Scope labels | 23 ids classified; **2 missing phase tags, 1 out-of-date label**, no test | §2.10 |
| Old web UI / desktop app | **Not applicable** (removed, `c99ef68`) | §2.2 |
| Skipped tests (37) | Opt-in real-model tests | §13.3 |

---

## 3. M8 scope and boundaries

**In scope:**
- the brief items A–K;
- the six Section 7 test layers, as far as they apply to the existing Video Studio;
- critical scenarios 2 and 3 of Section 7;
- the six Section 7 risk/mitigation pairs, as far as they apply (§15.2).

**Out of scope (Reels & Shorts workstream):**
- Section 7's critical scenario 1 (landscape footage → a 9:16 project → crop/reposition → **animated** captions → title/logo → music → save/reopen → export);
- animated captions, title and logo templates, template schemas.
M8 implements none of them. M8 does test the **existing** Video Studio features that a vertical project already uses, because they are existing behaviour:
- the vertical preset's output size, in the R8 matrix;
- caption wrapping in a narrow (9:16) frame, with the existing M6 wrapping behaviour and no new wrapping feature (H14).

**Phase boundary (brief Section 8):** Phase 3 edits and assembles media; Phase 4 generates new media. M8 checks that no Phase 3 surface pretends to generate media (K1, K2). It adds no provider logic.

**Boundaries:**
- **No new features**, and no change to accepted M1–M7 behaviour except to fix a defect a gate finds. Each fix is in its own commit with a failing-first test (§4.0). Planned now:
  - `/logout` → POST with CSRF (S1);
  - `remove_silence` (S2);
  - the capability metadata (S2).
- **Dependency changes** only where an audit requires one and this plan approves it (the `filelock` re-lock, Q4), or reported before they are made.
- **No invented schema.** No timeline schema version or database migration is added to make a test pass. Historical fixtures are produced by the accepted milestones' own code (§7.2).
- **Fixtures:** generated fixtures and the approved test assets only. `Testing123.mp4` is never read. Owner footage, if any, stays local and is never committed (Q8).
- **The Quick Preview loop-seam timing race** is not fixed in M8 unless separately authorised.
- **Reels & Shorts and Phase 4** are not started.

---

## 4. Implementation stages

### 4.0 Rules for every stage

- One stage is one commit, or a stage commit followed by separately listed fix commits, pushed with its results for independent review.
- Every stage ends with the stage regression (§13.1). S7 ends with the full regression (§13.2).
- **Thresholds come first.** The thresholds in §6, §8, §9 and §10 are approved with this plan. They are not changed after a run. If one proves technically wrong, a plan amendment with the measured reason is submitted and approved **before** the gate is judged.
- **Defects found by a gate:**
  - the failing test is committed first, or shown failing in the report;
  - small, contained fixes (a missing owner check, a label, an accessible name) follow in a separate commit in the same stage;
  - a fix that changes accepted behaviour, or a performance change to the timeline renderer, waits for the owner's approval.
- **No measurement is invented.** Every number comes from a results JSON written by the script that measured it, with the machine, browser, commit and procedure.

### S1 — Security sweep (brief B; Section 7 Integration "API validation")

- **Objectives:**
  - classify every rule in the running `app.url_map` and the Socket.IO endpoint;
  - prove login, CSRF, same-origin, owner isolation, path containment and input validation, route by route, with negative cases;
  - change `/logout` to a CSRF-protected POST;
  - document and test the missing-header and `Origin: null` behaviour.
- **Likely files:**
  - new `tests/test_security_sweep.py` (the inventory and the generated cases);
  - new `tests/test_socket_origin.py` (a running server);
  - new `tests/test_logout.py` (failing first);
  - `docs/SECURITY.md` (the route table).
  - **The fix commit** (separate, after the failing test):
    - `auth.py`: `/logout` with `methods=["POST"]`;
    - the two frontend sign-out controls become a form or `fetch` POST with the CSRF token, still keyboard-operable;
    - the sign-in templates, if they link to it.
  - The `Origin: null` policy, if Q13 decides to refuse it: `studio_api/security.py`, in a separate fix commit.
- **Depends on:** nothing.
- **Tests:** §6.
- **Acceptance:**
  - B1–B13 (§15);
  - `/logout` by GET does not sign out (405), and POST without a token is refused with no state change;
  - zero unexplained 500s across the generated cases.
- **Regression risk:** the logout change touches two UI controls. `capture_screens`, the M1 flow (sign-in/out) and the keyboard suites are re-run.
- **Deliverables:** the tests, the fix commit(s), the route table in `SECURITY.md`, the S1 report section with exact counts.

### S2 — Audits, scope labels, `remove_silence` and the unit inventory (brief I, J, K; Section 7 Unit layer)

- **Objectives:**
  - clean or documented audits;
  - corrected and tested capability metadata;
  - the `remove_silence` gate;
  - an inventory proving each Section 7 unit-layer item.
- **Likely files:**
  - `tools/lock_asr.py`, **first, in its own commit with a failing-first test**: the 14-day rule is enforced against the **committed lock**, read from `HEAD` with `git show` (tamper-resistant), with a new artifact meaning any change of version, file name or SHA-256, not judged against the installed environment (§12 step 2);
  - `requirements-asr.lock.txt` and `tests/fixtures/asr_lock_report.json`, then regenerated by the corrected tool with `filelock==4.4.2` (or the version Q4 approves) in `ROOTS` and a `RELEASE_CUTOFF` no later than the day it runs. **Nothing is installed into the venv before the lock is written**;
  - the venv's `filelock` installed **from the new lock** afterwards (`--require-hashes --no-deps`);
  - a separate, version-pinned audit environment (Q5) and new `tools/run_audits.py`, writing `docs/audits/m8-audit.json` with separate `pip_audit` and `manual_github_advisories` sections;
  - **the manual upstream GitHub Security advisory check** (§12), recorded apart from pip-audit's output;
  - `studio_api/capabilities.py`:
    - `text_to_video` and `image_to_image` get `phase=4`;
    - `subtitles` gets a current status (`available` or `missing` from the real libass check) and M7 wording;
  - new `tests/test_scope_labels.py`;
  - new `tests/test_remove_silence_regression.py`, and `processors.py` (the fix, in a separate commit after the failing test, Q3);
  - the unit inventory table in the report, with new unit tests only where the inventory finds a gap.
- **Depends on:** nothing.
- **Tests:**
  - **The ASR lock:**
    - the lock tool's new policy tests, `tests/test_lock_asr_policy.py` (§12 step 2(f)): no network; fake upload dates; a throwaway git repository;
    - `test_asr_lock.py` passes against the regenerated report;
    - `pip check` is clean;
    - the 52 transcription tests and the ASR smoke tests pass;
    - every other package whose version moves is listed.
  - **`test_scope_labels.py`: every one of the 23 ids, in the six groups of §2.10:**
    - **A. Phase 4 generation:** `sd`, `cogvideox`, `ken_burns`, `dalle3`, `kling`, `text_to_video`, `image_to_image` must have `phase == 4`.
      - `ken_burns`, `text_to_video` and `image_to_image` must be `not_implemented`.
      - `dalle3` and `kling` must be `disabled`.
      - `sd` and `cogvideox` may be `available` or `missing` (runtime). A frontend scan proves no enabled Studio control starts generation: the Generator page's prompt and Generate stay disabled.
    - **B. Phase 3 video:**
      - `subtitles` must be `available` or `missing`, matching the libass probe; its `phase` stays 3, and its detail must not say "arrives in M7".
      - `captions`, `transcription` and `video_analysis` must be `available` or `missing`, never `not_implemented`.
    - **C. Engines and runtime:**
      - `ffmpeg` must be `available`;
      - `ffprobe` may be `available` or `missing`, and its detail says it is not required;
      - `torch` may be `available` or `missing`.
    - **D. Built Image Studio features:** `bg_removal`, `face_detection`, `upscale` and `image_analysis` must be `available` or `missing`, never `not_implemented` or `disabled`.
    - **E. Image features not built:** `text_detection`, `text_removal`, `object_removal`, `generative_fill` and `bg_generation` must be `not_implemented`, and no enabled control offers them.
    - **For every id in B–E:** `phase` is not 4. Every `missing` id names what it needs in its detail.
    - **Completeness:** the set of returned ids equals exactly these 23, so a new or removed capability without a classification fails.
    - **§11 items:** no enabled control offers any of them (a Vitest source scan, plus a browser scan of the Video Studio's menus and inspectors).
  - **`remove_silence`** (generated clips: a 1 kHz tone at −12 dBFS with frame-numbered video, digital silence between; a 30 fps video track; and, where a case says so, no video or no audio):
    - **Two kinds of case, two kinds of expectation:**
      - **Speech-containing cases (a)–(d):** the output is cut. Its expected duration follows the padded-union formula below.
      - **Cases without speech to cut, (e), (f) and (h):** the output is a byte-identical copy, through the function's **existing copy rules** (§2.8 paths 1–3). **The formula is not applied to them.**
        - (f) and (h) are copied today and stay unchanged.
        - (e), all silence, is **not** copied today (0.15 s padding-only output). The fix changes it to a copy (Q3).
    - **The padded-union formula (speech-containing cases only):**
      - Let `D` be the duration, `p` the padding, `S_i = [a_i, b_i]` the non-silent intervals (silences shorter than `min_duration` stay inside them).
      - Each kept piece is `K_i = [max(0, a_i − p), min(D, b_i + p)]`, clamped at both ends.
      - Pieces that contain no part of any `S_i` are dropped (the defect fix).
      - Overlapping pieces are merged into their union.
      - Expected duration `E = |⋃ K_i|`.
    - **Cases:**
      - (a) silence at the start, middle and end: `D = 6.0`, tone 1.0–2.5 and 3.5–4.5, `p = 0.15` → K = [0.85, 2.65] ∪ [3.35, 4.65], so `E = 3.10 s`;
      - (b) tone from 0.0 (clamped start) and to `D` (clamped end);
      - (c) a 0.3 s gap shorter than `min_duration` (kept);
      - (d) `p = 0.4` with a 0.6 s silence (overlap, merged): `E` is the union, not the sum;
      - (e) **all silence, with video and audio. This is the one behaviour change in this test:**
        - **today:** a 0.15-second padding-only output (§2.8), so this case fails first;
        - **expected after the fix:** a **byte-identical copy of the original** (SHA-256 equal; full length). After pieces without speech are dropped, none remains, so the existing path 3 applies; returns `True`;
      - (f) **no audio stream** (video only): **copied unchanged** by the existing path 1, today and after the fix (**no change**); returns `True`;
      - (g) **audio but no video**, with a silence: outside what the function handles today (its graph reads `[0:v]`). The result is **recorded** (return value, output present or not). No expectation is imposed and nothing is changed for it without authorisation (Q3);
      - (h) **a tone with no silence of `min_duration` or more:** copied unchanged by the existing path 2, today and after the fix (**no change**).
    - **Checks for the copy cases (e), (f), (h):**
      - the return value is `True`;
      - the output's SHA-256 equals the input's;
      - its streams are therefore those of the input, and no duration formula applies.
    - **Checks for the speech-containing cases (a)–(d):**
      - **stream durations, conditional on the streams present:** each stream in the output is probed. If the output has a video stream, its duration equals `E` within `n_pieces` frames. If it has an audio stream, its duration equals `E` within `n_pieces` frames plus one AAC frame (1024 samples). A stream that is absent from the input is not asserted. The fixtures for (a)–(d) have both, so both are asserted there, and the test asserts that the output has the same stream kinds as the input;
      - `silencedetect` on the output finds no silence longer than `2p` + 1 frame inside it, and none longer than `p` + 1 frame at its start or end (no padding-only piece);
      - where there is video, the frame numbers in the output are increasing, and each kept source frame appears once (no duplicated overlap).
    - **Recording:** FFmpeg's exact `silence_start`/`silence_end` lines are recorded for each case, so the end-of-stream behaviour is evidence, not assumption.
  - **Unit inventory (U1–U8):** each Section 7 unit item is mapped to named tests, and a gap gets a new test (§15.2).
- **Acceptance:** I1, J1–J4, K1–K3, K5, K6, U1–U8 (U8 completed by S6's K12 browser check).
- **Regression risk:**
  - the re-lock can move other versions (X3);
  - the capability change shows in the Model Center (screenshot updated);
  - `remove_silence` has no caller, so its fix cannot change any user-visible flow.
- **Deliverables:** the audit JSON, the tests, the regenerated lock, the fix commits, the report section.

### S3 — Performance on 4 hours / 2,000 clips, large media and many layers (brief G; Section 7 Performance)

- **Objectives:** measure every metric in §9 against its threshold, using measurement methods that actually observe the interactions (§9.3).
- **Likely files:**
  - new `tests/e2e/m8_perf.py`, built from `m5_timeline_perf.py`'s generator (same seed, same document shape), with a harness-side instrumentation script injected by `add_init_script`;
  - large generated media through `tests/videolib.py`;
  - `docs/screenshots/phase3/m8-perf-*.json`;
  - application-side `performance.mark()` calls only if Q15 approves them (§9.3).
- **Depends on:** nothing. It runs early.
- **Acceptance:** G1–G13.
- **Regression risk:** none for tests. An optimisation, if needed, is a separate approved change (§4.0).
- **Deliverables:** the script, the results, the report section.

### S4 — Render correctness and parity (brief H; Section 7 Rendering)

- **Objectives:**
  - a measured test for each §10 item, including the format matrix;
  - preview/export parity;
  - fonts;
  - narrow captions;
  - audio levels.
- **Likely files:**
  - `tests/test_render_measured.py`, plus a new `tests/test_render_matrix.py` (transitions, looks, formats);
  - `tests/renderlib.py` helpers (marker locating, colour signatures, a stream-duration probe, a full-decode helper, an MP4/MOV atom reader for `faststart`);
  - `tests/render_evidence.py`;
  - a browser check of font files in `tests/e2e/phase3_m8_parity.py`.
- **Depends on:** nothing.
- **Acceptance:** H1–H15.
- **Regression risk:** none for the app. A wrong measurement is a renderer defect (§4.0).
- **Deliverables:** the tests, the evidence frames, the report section.

### S5 — The whole Video Studio flow in the browser (brief A)

- **Objectives:** one browser run of upload → arrange → captions → audio → render → reload → reopen → render again (§7.1).
- **Likely files:**
  - new `tests/e2e/phase3_m8_full_flow.py`;
  - generated fixtures;
  - screenshots and `e2e-m8-flow-results.json`.
- **Depends on:** S4's helpers.
- **Acceptance:** A1–A9.
- **Deliverables:** the suite, the results, the report section.

### S8 — Historical compatibility, interrupted saves, failed exports and restart recovery (Section 7 Regression, Integration and Performance/recovery; critical scenario 2)

(Numbered S8 so that S1–S7 keep their revision 1 numbers. It runs after S5 and before S7.)

- **Objectives:**
  - prove that a project saved by earlier accepted code opens, stays editable, saves, reopens and renders;
  - prove that saves and exports fail safely and recover after a restart (§7.2, §7.3).
- **Likely files:**
  - new `tools/make_historical_fixtures.py`: runs the accepted M3, M5, M6 and M7 HEADs, each in its own temporary git worktree with its own isolated environment (§7.2), drives that version's own API to save sequences, and copies out each database and media folder;
  - `tests/fixtures/historical/` (generated media only, small);
  - new `tests/test_historical_projects.py`;
  - new `tests/e2e/phase3_m8_recovery.py`.
- **Depends on:** S5 (the flow's helpers).
- **Acceptance:** M1–M10.
- **Regression risk:** none for the app. A compatibility failure is a defect (§4.0). **No schema or migration is added to make a test pass.** A milestone whose fixture cannot be produced from its own code is reported as **unproven**; no other milestone stands in for it.
- **Deliverables:** the fixtures and their generator, the tests, the report section.

### S6 — Keyboard, accessibility and UI (brief F; Section 7 UI/accessibility)

- **Objectives:** repeat the M6 keyboard and axe gates, and extend them to:
  - the M7 controls;
  - every page;
  - the live-region announcements;
  - responsive layout;
  - clear errors;
  - pointer drag, resize and selection (§8).
- **Likely files:**
  - `phase3_m6_keyboard_a11y.py` (unchanged, re-run);
  - new `tests/e2e/phase3_m8_keyboard_a11y.py`;
  - results JSON.
- **Depends on:** S5's set-up.
- **Acceptance:** F1–F13.
- **Regression risk:** accessibility fixes, in separate commits.
- **Deliverables:** the suite, the results, the findings table, the report section.

### S7 — Image Studio, retired UI, regression and closeout (brief C, D, E, K; Section 7 Regression)

- **Objectives:**
  - re-run and extend the Image Studio regression;
  - verify the retirement and the kept parts (§11);
  - run the full regression (§13.2), including the named caption, upload and processor suites;
  - write the M8 report and update `ARCHITECTURE.md`, `SECURITY.md`, `PHASE3_PLAN.md` (§5.4) and the screenshots;
  - fill the checklist.
- **Likely files:**
  - `phase2_image_flow.py` (extended);
  - new `tests/test_retired_ui.py`;
  - the docs;
  - the screenshots.
- **Depends on:** S1–S6 and S8.
- **Acceptance:** C1–C2, D1–D2, E1, I2, K4, L1–L4, and every other row proven.
- **Deliverables:** the M8 report section, the completed checklist, the closeout results.

---

## 5. Backend and frontend integration strategy

- **The browser runs against the real server and worker.** `web_server.py` is started on a spare port with a throwaway `AIKINZ_DATA_DIR`, and jobs run in the real lanes. Nothing is mocked in browser suites, except the injected network failures of §7.3, which are named as such.
- **Each layer is checked where it is cheapest, and the browser checks that they agree:**
  - the saved document equals the server's (canonical JSON);
  - the job followed over Socket.IO equals the job the API returns;
  - the downloaded file is measured by the pytest helpers.
- **Revision integrity:** a render pins its revision; reopening shows the latest; a second render uses the new revision while the first export is unchanged (SHA-256).
- **Shared fixtures** (`tests/fixtures/timeline/`, the keyboard guide fixture, the font manifest) stay the single source of truth.

---

## 6. Security verification strategy (S1)

### 6.1 Route inventory from the running application

`test_security_sweep.py` imports the app and builds the list from `app.url_map.iter_rules()`, with methods minus HEAD and OPTIONS. **The expected totals are asserted:**
- 89 rules and 91 rule–method pairs at `96352a0`;
- after the `/logout` fix: still 89 rules and 91 pairs, with `/logout` moved from GET to POST.
Any change in the counts must come with a change to the classification table. The Socket.IO endpoint is listed separately.

**The classification table: one row per rule–method pair.**

| Column | Values |
|---|---|
| Authentication | `public` (`/login`, `/register`, `/forgot-password`, `/static/*`, `/studio-assets/fonts/*`), `public-redirect` (a fixed redirect for every caller, before any login check: `/` → **302** `Location: /studio`; `/favicon.ico` → **301** `Location: /static/favicon.svg`), `login-page` (signed out: 302 to `/login?next=<path>`: `/studio`, `/studio/*`), `login-api` (401 JSON: `/api/v2/*`), `login-action` (`/logout`) |
| Behaviour | `safe` (GET, no state change) or `state-changing` (every POST/PUT/PATCH/DELETE, and **no GET**; the sweep asserts that a GET leaves the database and files unchanged) |
| CSRF | required on every state-changing pair, **including** `/login` and `/register` (Flask-WTF on the forms) and the new POST `/logout` |
| Origin/Referer policy | every state-changing pair: a foreign Origin → 403; with no Origin, a foreign Referer → 403; with neither header → allowed only with a valid CSRF token (the documented intended behaviour); `Origin: null` → Q13 |
| Owner/resource isolation | the id kinds the rule takes: project, media, sequence, plan, version, job, preview key, track and format, revision, model name, font name; the expected answer for another user's id is 404 |
| Files and path containment | `none`, `owner-file` (media, derivatives, previews, captions export), `shared-file` (fonts, static, SPA assets) |
| Anonymous answer | the exact status and `Location` are asserted: 401 JSON (API); 302 with `Location: /login?next=<path>` (`login-page`); `/` → 302 `Location: /studio`, then `/studio` → 302 `Location: /login?next=/studio`; `/favicon.ico` → 301 `Location: /static/favicon.svg`, then 200; 200 (public) |
| Unauthorised answer (signed in, another user's id) | 404, never 403, so ids are not disclosed; data unchanged |

**A rule or method missing from the table fails the test.**

### 6.2 Generated cases (every applicable pair)

| Case | Expected |
|---|---|
| Anonymous | as classified; no state change |
| State-changing, no CSRF token | 400; no state change |
| A foreign `Origin` (with a valid token) | 403 |
| No `Origin` and a foreign `Referer` | 403 |
| **No `Origin` and no `Referer`, valid token** | **allowed** (documented: non-browser clients; browsers send `Origin` on cross-site POST) |
| **No `Origin` and no `Referer`, no token** | **400**: the missing headers never bypass CSRF |
| **`Origin: null`**, valid token, same-site Referer / no Referer | **today:** treated as missing (recorded); **proposed:** 403 (Q13); the test is written to the approved policy |
| A foreign `Host` | 400 |
| Another user's id (each id kind) | 404; the owner's rows and files are unchanged (hash of the rows and the file) |
| A malformed id or parameter (wrong length, non-hex, `..`, `%2e%2e`, backslash, NUL, oversized integers in `<int:rev>`) | 400 or 404, never 500 |
| A malformed body (wrong types, missing fields, unknown fields where refused, invalid timeline) | 400/422 with a readable error; never 500 |
| An oversized body (timeline above `doc_bytes`, upload above `MAX_UPLOAD_MB`) | 413 or 422 as documented |
| **`/logout`** | GET → 405, session unchanged; POST without a token → 400, session unchanged; POST with a token → signed out, redirected to `/login`; a cross-site form POST → 403 |

### 6.3 Path containment

For each `owner-file` and `shared-file` rule, the traversal list is tried, and the answer must be 400 or 404 with no file outside the allowed folder served:
- `../` and encoded forms;
- mixed slashes;
- absolute paths and drive letters;
- `::$DATA`;
- Windows reserved names (`CON`, `NUL`);
- trailing dots and spaces.

The allowed folders are: the owner's project folder; the font folder (manifest files only); the frontend build folder; Flask's `static` folder. `storage.resolve_media` is tested directly with the same list.

### 6.4 Jobs

Another user cannot cancel, retry, read, follow, delete renders of, or reach the outputs of a job. A refused request leaves the job's status, attempt count and files unchanged.

### 6.5 Socket.IO

Against a running server:
- an engine.io handshake with a foreign `Origin` is refused;
- a handshake without a session is refused;
- two users each run a job, and each receives only their own `studio:job` events;
- a client-sent room join does nothing.

### 6.6 Output

- The route table, one row per rule–method pair, goes into `SECURITY.md`.
- The counts and the negative results go into the report.
- `SECURITY.md` "Known remaining risks" is updated, including the documented missing-header policy.

---

## 7. Browser end-to-end, compatibility and recovery strategy

### 7.1 The whole flow (S5, `phase3_m8_full_flow.py`)

**Fixtures (generated):**
- two frame-numbered pattern clips with a tone;
- a speech clip (speechlib);
- a music bed;
- a VTT file.

**Steps and checks:**
1. **Upload** through the file chooser. Checks: progress reaches 100 %; proxy, filmstrip and waveform ready; metadata correct.
2. **Arrange:** drag the clips to V1; trim, split; add a 10-frame cross dissolve; set a look and a position. Check: the saved document equals the expected fixture, and the revision count is right.
3. **Captions:** import the VTT, edit one cue's text and time, set the size and position. Check: the saved cues are as expected.
4. **Audio:** music on A2 with Loop to fill and ducking; set the dialogue gain; mute one clip. Checks: the saved settings; the duck envelope.
5. **Render** an MP4 with burned captions, and a WAV. Checks:
   - frame count;
   - the frame numbers at the cut and the transition span;
   - caption pixels on their frames only;
   - loudness within ±1 LU;
   - sync within one frame;
   - the full decode (§10.2);
   - the pinned revision N.
6. **Reload,** then a new browser context and sign-in. Check: no unsaved-changes state.
7. **Reopen.** Checks:
   - the timeline equals revision N;
   - the view state is restored;
   - Quick preview plays (time advances, the caption overlay, the meter);
   - the render history lists both exports, and their downloads work.
8. **Render again** after a small edit. Checks:
   - the new render pins revision N+1;
   - only the changed segments are rendered;
   - the edit is measured in the output, which is otherwise frame-identical;
   - the first export is unchanged (SHA-256).
9. **Isolation spot check:** a second user gets 404 for every id.

Every run records console errors (none allowed), requests to other hosts (none allowed), timings, screenshots and the JSON. The suite runs **three times in a row** before the gate is judged.

### 7.2 Historical project compatibility (S8)

- **The accepted HEADs** (from `PHASE3_REPORT.md`, the milestone table):

  | Milestone | Commit used | Why this commit |
  |---|---|---|
  | M3 | `7f551b1` | The M3 closeout, accepted in review together with `8dcc178` |
  | M5 | `d035a5b` | The last of the accepted M5 follow-ups (`c41b8a5`, `d890552`, `ea4f9e9`, `ca8945f`, `d035a5b`, in that order) |
  | M6 | `16fd1ea` | The formally accepted M6 baseline |
  | M7 | `96352a0` | The formally accepted M7 HEAD |

- **One fixture per milestone, from that milestone's own code. No substitution.** Each of M3, M5, M6 and M7 gets its own fixture, produced by its own accepted commit:
  - if one cannot be produced, its compatibility requirement is recorded as **unproven** in the report and the checklist (M1, M2, M4 and M5 name the milestone);
  - **no other milestone's fixture stands in for it**;
  - today's code is never used to write a fixture.
- **An isolated environment per milestone.** The environments differ. At `7f551b1` and `d035a5b`, `requirements.txt` still pins `PyQt6==6.12.1` and has no `regex` pin; at `16fd1ea` and `96352a0`, `PyQt6` is gone and `regex==2026.11.15` is pinned. The project's `.venv` is therefore **not** used for an older milestone. For each milestone, `tools/make_historical_fixtures.py`:
  1. adds a temporary git worktree at that commit, outside the repository;
  2. creates a **separate, throwaway venv** outside the repository, with the same Python (3.12), and installs **that commit's own** `requirements.txt` with exact pins. No ASR packages and no `requirements-ai.txt`: the fixtures need neither;
  3. builds that commit's frontend only if its server needs the build to start, with `npm ci` from that commit's `package-lock.json`, inside the worktree;
  4. starts that commit's `web_server.py` on its own port, with its own throwaway `AIKINZ_DATA_DIR`;
  5. records the environment: `pip freeze`, the Python version, the FFmpeg version, and the commit.
  The project's `.venv`, `node_modules` and lock files are never changed. The throwaway environments are deleted afterwards, and only the fixtures and the recorded environment are committed. **These installs happen only in S8, after this plan is approved.** None was made for this plan.
- **If an environment cannot be built** (for example, a pinned version can no longer be downloaded), it is not patched with other versions. That milestone is recorded as **unproven**, with the error.
- **Through that version's own API, the tool:**
  - creates a project;
  - uploads generated media;
  - saves a sequence that uses the features of that milestone (M3: transitions and links; M5: an applied cut plan; M6: captions, loops, ducking; M7: looks, position, a render);
  - leaves several revisions.
  It then copies out the database and the media folder. The tool and its output are committed; the fixtures are small, generated media only.
- **Tests (pytest and browser), for each fixture:**
  1. today's server starts on a copy, and the migrations run up to 0008 with no error and no row lost (row counts per table before and after, and the owner of every row unchanged);
  2. each sequence validates, and every older revision can be read, exported (captions) and restored;
  3. the sequence opens in the Video Studio with no error, and its timeline equals the stored document (canonical JSON);
  4. it **stays editable**: a trim, a caption edit and a gain change are saved as revision N+1, and the reopened document equals the expected one;
  5. it renders. The output is measured: the frame count; where the fixture's milestone rendered, the same frames as that milestone's own export (decoded comparison, or a stated tolerance where the encoder changed);
  6. **behaviour is retained:** every field the old version wrote is present and unchanged after today's save, except for the edited ones. A diff of the documents proves it.

### 7.3 Interrupted saves, failed exports and restart recovery (S8, `phase3_m8_recovery.py` and pytest)

| Case | Method | Expected |
|---|---|---|
| Save lost on the network | Playwright `route.abort()` on one `PUT …/timeline` | The UI shows a clear "not saved" state (role `alert` or `status`), keeps the edits, and retries. The saved revision follows without gaps. No partial document |
| Server stopped during saves | The server process is killed during a burst of saves, then restarted | The database passes `PRAGMA integrity_check`. The stored revision is N or N+1, never partial, and `timeline_json` matches `revision`. The UI reconnects and saves the pending edits |
| Conflicting save | Two tabs | The existing conflict flow; no data lost (re-run) |
| Failed export | A render made to fail: in pytest, an injected failure of the job environment (monkeypatched, as `test_render_jobs.py` already does with its crashing environment); in the browser, a source file removed from disk after queueing, and an output folder made read-only | The job ends `failed` with a readable reason. No output file is registered or left in the project. Temporary files are swept. Retry works once the cause is removed |
| Restart during a render | The server is killed mid-render and restarted | The job shows `interrupted` and is never re-run silently. Retry in place reuses the finished segments and completes. The output passes the §10.2 checks for its format |
| Restart during prepare, analysis or transcription | Kill and restart | Each job is recovered according to its existing rule (re-run of the existing pytest cases, and one browser check) |
| Media still referenced | Delete media used by a sequence | Refused or reported as designed (`media_usage`), and the sequence still opens |

---

## 8. Keyboard, accessibility and UI acceptance criteria (S6)

| # | Criterion | Evidence |
|---|---|---|
| K1 | The M6 keyboard suite passes unchanged | `phase3_m6_keyboard_a11y.py` results |
| K2 | A meaningful edit by keyboard only: add clips, trim, split, add a transition with the inspector, set a look and position, add and edit a caption, change a track gain, save (Ctrl+S) | New suite: no mouse calls after the set-up (the suite fails if one is made); the saved document equals the fixture |
| K3 | The Export manager by keyboard: open it from the stage bar, choose a format, start a render, follow it, tick renders (Space), confirm or cancel the delete, close with Escape, focus returns to the Export button | Focus order, focus trap and focus return checked |
| K4 | Visible focus at every Tab stop of each page and dialog | The M6 focus-ring check, on every page |
| K5 | Accessible names | Every interactive element has a non-empty computed name; icon-only buttons have `aria-label` |
| K6 | Shortcuts | Every keyboard-guide entry works when its condition holds and does nothing otherwise |
| K7 | Automated scan | axe-core 4.14.1 on each editor state (M6's 30), each M7 control state, and every page: Home, Projects, Image Studio (each tab), Queue, Model Center, Settings, Generator, Login, Register, Forgot password, Not Found. **Gate: 0 serious and 0 critical.** Moderate and minor findings are listed with a decision |
| K8 | **Announcements:** a polite live region announces (a) a save, (b) a render start, (c) a render completion (done or failed), (d) a deletion (render, media, sequence) | A `MutationObserver` on every `[aria-live]` and `[role=status]`/`[role=alert]` region records the text after each action; each of the four events must produce a non-empty announcement naming the object. One checklist row per event kind (F8–F10) |
| K9 | Responsive layout | Every page at 1280 × 720, 1400 × 900, 1920 × 1080 and 2200 × 1400: no horizontal page scroll, no control clipped or overlapped (bounding boxes inside the viewport and not intersecting), the stage bar's icon-only mode where designed |
| K10 | Clear errors | Each error path (failed upload, refused save conflict, failed render, refused delete, network loss, validation error) shows a human-readable message in `role=alert` or `status`, with the cause and the next step; no raw stack trace or code-only message |
| K11 | Pointer drag, resize (trim) and selection | The checks of `phase3_m3_flow` and `m6_clip_move` (named in the report), re-run, plus a marquee and a Shift/Ctrl selection check in the new suite |
| K12 | Locked tracks | A locked track refuses a drag, a trim, a keyboard nudge and an Auto Edit plan, with a visible reason |
| K13 | Known exceptions recorded | Report table. An NVDA pass is **not automated**: an optional owner check, recorded separately (Q11) |

---

## 9. Performance benchmark methodology and thresholds (S3)

### 9.1 The sequences

- **Primary gate:** the M5 shape (Q6): 4 hours, 2,000 items (1,000 video clips on V1 and 1,000 linked audio clips on A1), seed 5, 4 prepared generated media, made through the API.
- **Many layers (G13):** the same 2,000 items over 4 video and 4 audio tracks. The document must stay under `doc_bytes` (2 MiB); its size is recorded. It is measured with P1–P11 and reported separately as a **supplemental diagnostic** (Q6).
- **Large media (G12):** generated sources of a 2-hour 1080p30 file and a 10-minute 3840 × 2160 60 fps file, both with audio.

### 9.2 Environment

- The owner's machine: CPU, RAM, OS, Edge version and commit are recorded.
- **Headed** Edge, 1600 × 1000, 100 % scaling, 60 Hz display, for the interaction metrics. Headless runs are also recorded, for comparison with M5.
- One warm-up, then 3 runs; the **median** is judged, and every run is in the JSON.

### 9.3 What can be measured, and how

**Event Timing limits.** The Event Timing API (`PerformanceObserver` type `event`) reports discrete events only: `click`, `keydown`/`keyup`, `pointerdown`/`pointerup` and similar. It does **not** report continuous events: `wheel`, `pointermove`, `mousemove`, `touchmove`, or the moves of a drag. It also reports only events at or above its `durationThreshold` (minimum 16 ms). **So Event Timing is used only for discrete interactions.** For those, an event below the threshold is counted as ≤ 16 ms (the number of interactions comes from `interactionId`).

**Continuous interactions** (scroll, wheel zoom, clip drag) are measured by **input-to-visual-update latency**, with harness-side instrumentation injected by `add_init_script`, so no application change is needed:
- **t_in:** a capture-phase listener records each `wheel` or `pointermove` event's `event.timeStamp`.
- **Commit:** a `MutationObserver` on `.tl-grid` and on the dragged clip's style, plus a `scroll` listener on the timeline scroller, record the time the DOM reflects that input (the new `scrollLeft`, the zoom scale attribute, the clip's new `left`/`transform`).
- **t_vis:** the timestamp of the first `requestAnimationFrame` callback after that commit, plus one frame, as the presentation estimate.
- **The latency is `t_vis − t_in`**, per input event. When several inputs coalesce into one update, each input is charged to the first update that reflects it.
- **The Long Animation Frames API** (`long-animation-frame`, available in Chromium/Edge) is recorded with the Long Tasks API. It attributes blocking time to scripts.

**Application-side marks.** Two metrics cannot be observed from outside without guessing: the time the timeline has drawn the sequence's clips after opening (P1), and the autosave serialisation time (P8). For these, S3 proposes three `performance.mark()` calls in the app (`tl:clips-drawn`; `autosave:serialise:start`/`end`). They are behaviour-neutral and listed in S3's commit, **subject to Q15**. Without approval, P1 uses the `MutationObserver` method above, and P8 uses the PUT request's timing from the outside (the serialisation then is not separated, and this is reported).

**Discrete interactions:**
- the Zoom to Fit click, selection clicks and keys, the nudge keys, undo and redo: **Event Timing** for input-to-next-paint;
- **plus** the input-to-visual-update method for the time until the final state is drawn, since React may finish in later frames.
Both are reported; the threshold applies to the second (the longer one).

### 9.4 Metrics and thresholds (unchanged from revision 1, except where noted; to be approved before the run)

| # | Metric | How it is measured (corrected in revision 2) | Threshold (unchanged) |
|---|---|---|---|
| P1 | Open the sequence | Click on the sequence → `tl:clips-drawn` (or the `MutationObserver` commit) + the next rAF = first paint with clips; → the first discrete input handled (Event Timing on a scripted key press) = interactive | first paint ≤ 3.0 s, interactive ≤ 5.0 s (median) |
| P2 | Scroll along time (Shift+wheel, 60 steps of 400 px, 16 ms apart) and through tracks | Input-to-visual-update latency per wheel event (§9.3); **not** Event Timing | p95 ≤ 50 ms, max ≤ 100 ms |
| P3 | Zoom: Ctrl+wheel (20 steps); +/−; Zoom to Fit | Wheel: input-to-visual-update. +/− and Zoom to Fit: Event Timing plus input-to-final-state | steps p95 ≤ 50 ms; Zoom to Fit ≤ 500 ms |
| P4 | Frame pacing while scrolling (headed) | rAF intervals | p95 ≤ 33.4 ms |
| P5 | Long tasks during P2–P3 | Long Tasks API (LoAF recorded for attribution) | none ≥ 200 ms; at most 3 ≥ 50 ms per 60-step run |
| P6 | Select a clip (click; Tab/Enter) | Event Timing (input to next paint) and input-to-final-state (the inspector shows the clip) | p95 ≤ 100 ms |
| P7 | Edit one clip: **move by drag**, nudge, trim with a field, undo, redo | Drag: input-to-visual-update per `pointermove`, and `pointerup` → the drop drawn. Nudge, field, undo, redo: Event Timing plus input-to-final-state | p95 ≤ 100 ms |
| P8 | Autosave of the 2,000-item document | Client serialisation (`autosave:serialise` marks if Q15, otherwise reported as not separated); the longest task while it runs; the PUT round trip (Resource Timing) | serialisation ≤ 100 ms, no long task ≥ 200 ms, PUT p95 ≤ 1.5 s |
| P9 | Memory | CDP `Performance.getMetrics` after load, after the script, and after a 10-minute soak, with GC forced before each reading | heap after load ≤ 300 MB; soak growth ≤ 50 MB and ≤ 20 % |
| P10 | Virtualisation | DOM nodes under `.tl-grid` at a 60 s view and after scrolling | ≤ 1,000 at a 60 s view |
| P11 | Stability | 10-minute soak: no crash, console error or failed request; a final edit and save succeed | pass/fail |
| **P12 (new, for approval)** | Large media (§9.1) | **Memory, the gated value (§9.4.1):** the **sampled working set** of the server process. Also the seek latency on the proxy, when opened in a sequence and scrubbed (the `seeked` event after `currentTime` is set), and the browser heap after opening | the **peak of the sampled working set** (`WorkingSetSize`) of the `web_server.py` Python process during upload and prepare ≤ **1.5 GiB (1,536 MiB, 1,610,612,736 bytes)**; FFmpeg child processes recorded separately, not gated; not total application memory; seek p95 ≤ 500 ms; heap within P9; the prepare time is **recorded, not gated** (machine-dependent) |

The P1–P11 thresholds are **unchanged**; only their measurement method is corrected. No threshold is changed without a measured technical reason, approved before the benchmark (§4.0). **P12 is new** and needs approval with this revision (Q16).

#### 9.4.1 P12 memory: exactly what is measured and gated

Revision 2 named the measurement "working set" in one place and the threshold "RSS" in another. They are now the same quantity, named once.
- **The process:** the `web_server.py` Python process. It contains the Flask server and the job lanes, which are threads in that process (`studio_api/jobs/runner.py`).
- **The API:** the Windows process API, called through `ctypes` from the harness, outside the server process: `K32GetProcessMemoryInfo` with `PROCESS_MEMORY_COUNTERS_EX`. `psutil` is not installed and is not added.
- **The sample:** `WorkingSetSize`, read every 250 ms from the start of the upload to the end of the prepare job.
- **The gated value:** the **maximum of those samples**, the "peak sampled working set". **Threshold: ≤ 1.5 GiB (1,536 MiB, 1,610,612,736 bytes).** Revision 3 wrote "1.5 GB", which is a different quantity (1,500,000,000 bytes); the binary value is the one intended and gated.
- **Scope of the threshold:** it measures the sampled working set of the `web_server.py` Python process only. It is **not** total application memory: FFmpeg child processes are recorded separately and not gated, and the browser's memory is P9.
- **Recorded beside it, not gated:**
  - `PeakWorkingSetSize`, the peak the OS keeps for the process's whole lifetime. A 250 ms sample can miss a shorter spike, so this cross-check shows how much the sampling missed. The server is started fresh for P12, so the lifetime peak covers start-up plus this run;
  - `PrivateUsage` (private bytes), the peak of the samples;
  - the working sets of FFmpeg child processes. They are found by parent process id at each sample and summed per sample. FFmpeg does the decoding and encoding in its own processes, so its memory is outside the server's working set. This is reported separately and **not gated**.
- **Not used:** "RSS", which is not a Windows counter. Working set is the closest Windows quantity, but it is not identical to RSS on other systems. The report names the counter and the API.

### 9.5 Reporting

- `m8-perf-{headed,headless}.json` hold every run, every raw sample, the procedure and the instrumentation script's hash.
- The report shows the medians against the thresholds. A miss is reported as a miss.

---

## 10. Render correctness test strategy (S4)

### 10.1 Measured cases

All fixtures are generated. Measurements use decoded frames and samples.

| # | Area | New measured test | Pass condition |
|---|---|---|---|
| R1 | Compositing | 3 video tracks: opaque bottom, 50 % middle, positioned top | Each region equals the alpha-blend within ±3 (8-bit) |
| R2 | Track stacking | Different orders; a hidden middle track; a muted track | The top track wins; a hidden track adds nothing |
| R3 | Transitions, every type | Each of the 21 `TRANSITIONS`, 10 frames. Two flat colours for 19 types; **zoomin**: colour bars to a flat colour; **distance**: a flat colour to a ramp (revision 7, §10.1.1) | Pure A before and pure B after; frame count unchanged. 16 types unchanged: ≥ 8 of 10 frames differ from both, direction-sensitive measures for wipes and slides. **circleopen, circleclose, radial, zoomin, distance:** the shape-specific checks of §10.1.1 (revision 7) |
| R4 | Looks and effects | Each of the 7 `LOOKS` on colour bars; brightness, contrast and saturation at their limits; two effects in both orders | Each look's signature matches `processors.color_filter` on the same frame, within a tolerance set from that reference run; effect order follows the document. **The three `colorbalance` looks (vintage, warm, cool) and the warm effect-order comparisons use the tolerance of §10.1.2 (revision 7)**; everything else unchanged |
| R5 | Transform, crop, position | A marker scaled 0.5 at (0.25, 0.75), rotated 90 and 180, cropped | Centre within 2 px, size within 2 px, orientation correct |
| R6 | Frame accuracy | A 4-hour sparse sequence, a range near the end | Exact frame numbers at 3:59:50 |
| R7 | A/V sync | Flash and beep at the start, middle and end; after a 1.5× speed change | ≤ 1 frame |
| R8 | Output integrity | **Per format kind, §10.2** | §10.2 |
| R9 | Preview/export parity | One range containing a caption (bold, positioned), a look, a transform, a transition and two audio clips, rendered as the rendered preview and as an MP4 export | The decoded frames are equal within the encoder tolerance (PSNR ≥ 45 dB per frame; the preview encoder differs); the caption bounding box is within 2 px; the audio samples correlate ≥ 0.999 with the same offset. Quick preview is **not** claimed (Partial by design) |
| R10 | Caption parity in the browser | `phase3_m6_caption_position` re-run, plus the text-box comparison at three preview sizes | As in M6 |
| R11 | Fonts | The browser loads the caption fonts from `/studio-assets/fonts/`: the files it receives have the manifest SHA-256 (fetched and hashed in the page); the families in `document.fonts` equal the manifest's; the burn-in uses the same files (`test_caption_fonts.py`); a cue with characters outside the style font is rendered with the fallback chain in both the overlay (a visible glyph, not tofu, by pixel check) and the burn-in | All equal |
| R12 | Narrow captions | A 1080 × 1920 sequence (the existing vertical preset) with a long cue. **The test uses the existing M6 line-breaking and wrapping behaviour, as accepted:** the preview overlay's wrapping and libass's wrapping in the burn-in. **It introduces no new renderer-level wrapping feature.** A mismatch it finds is reported as a defect against the existing behaviour (§4.0), not met with a new feature | The wrapped text stays inside the safe margins in the overlay and the burn-in (measured boxes); the line count is the same in both |
| R13 | Audio levels and clipping | A loud mix (3 clips at +6 dB) through the existing limiter | The true peak ≤ the limiter ceiling (as `test_audiograph.py`), in the WAV and in each lossy format's decode; loudness as set |

### 10.1.1 R3 criteria (revision 7, owner decision on Q-R3, 2026-12-11)

**Why.** Five types could not meet the revision 6 criteria for reasons in xfade's own definitions, not in the renderer (measured in S4, `test_render_matrix.py`):
- **circleopen, circleclose:** the edge is `smoothstep(r + (progress − 0.5) × 3)`. In 10 frames only 5 frames are visibly mixed, so "≥ 8 of 10 frames differ from both" cannot be met by any correct rendering;
- **radial:** a clockwise sweep. Centre vs. corners does not describe it;
- **zoomin:** the first half zooms into A, which cannot be seen on a flat colour (6 frames equal A);
- **distance:** a pixel switches to B when its A–B colour distance exceeds the remaining progress. On two flat colours every pixel has the same distance, so the whole frame switches in one frame (progress 0.50 → 1.00).

**Common to all 21 types (unchanged).**
- The document: clip A, 20 frames, on one track; clip B from frame 20, 20 frames, with a 10-frame `transition_in` of the type. The output has **40 frames**. The transition frames are output frames 15–24, called k = 0–9; xfade's progress at frame k is p_k = 1 − k/10.
- Fixtures: generated 320 × 180, 30 fps, tagged BT.709. Flat A = RGB (200, 60, 40); flat B = RGB (40, 80, 200).
- **Pure A before:** frames 0–14 do not differ from the A reference at 3 levels. **Pure B after:** frames 25–39 do not differ from the B reference at 3 levels.
- **"Differs" at t levels:** some 20 × 20 px block's mean differs from the reference's by more than t in a channel (8 levels where no t is named). "Pure B" for a block: its mean is within 8 levels of the B reference's in every channel.
- **B share** of a pixel on the flat pair: (200 − R) / (200 − 40), R its red value. Share tolerance **0.05** (8 levels / 160). A series "rises" when no step falls by more than 0.05.
- References: the 16 unchanged types use separate renders of A and B alone (as in revision 6). The five amended types use frames 5 and 35 of the same render, so the A reference of zoomin is the colour bars.

**The 16 other types: unchanged** (≥ 8 of 10 frames differ from both; for wipes and slides the direction measure: the part that shows B first leads by ≥ 0.3 and never trails by more than 0.05).

**circleopen and circleclose** (flat pair). "≥ 8 of 10" and centre vs. corners are **replaced** by:
1. **Rings:** r = distance from the frame centre / half the diagonal; 6 rings of width 1/6 (r ≥ 5/6 in ring 5). In every frame the rings' mean B share is ordered by radius within 0.05: falling outwards for circleopen, rising outwards for circleclose.
2. Each ring's share rises over the 10 frames.
3. The frame at which each ring first reaches 0.5 (10 if never) is in radius order (circleopen: inner rings first; circleclose: outer rings first), and these frames span **≥ 3 frames**.
4. **The definition:** each frame k equals xfade's definition evaluated in the test, B share m = 1 − smoothstep(0, 1, r + (p_k − 0.5) × 3) for circleopen and smoothstep(0, 1, r + (0.5 − p_k) × 3) for circleclose, model frame = A + m × (B − A), within **8 levels** in every 20 px block mean.
5. The frames that differ from both A and B are **exactly** the frames for which the model frames differ from both.
- Measured (S4): ring half-frames 4, 5, 5, 6, 6, 7 (circleopen) and 7, 6, 6, 5, 5, 4 (circleclose); largest block error 4.39 and 4.12; differing frames 3–7, as predicted.

**radial** (flat pair). **"≥ 8 of 10 frames differ from both" is kept.** Centre vs. corners is **replaced** by an eight-sector clockwise sweep:
1. θ = angle about the frame centre (pixel centres), measured **clockwise from 12 o'clock**; 8 sectors of 45°, sector 0 = [0°, 45°) (12:00 to 1:30), numbered in sweep order.
2. Each sector's mean B share rises over the frames.
3. In every frame the share does not rise from one sector to the next in sweep order (tolerance 0.05).
4. The frame at which each sector first reaches 0.5 (10 if never) is in sweep order, and these frames span **≥ 4 frames**.
- Measured (S4): 8 of 10; sector half-frames 3–10.

**zoomin.** **"≥ 8 of 10" is kept.** The pair is changed: **A = colour bars** (8 vertical bars of 40 px: RGB (191, 191, 191), (191, 191, 0), (0, 191, 191), (0, 191, 0), (191, 0, 191), (191, 0, 0), (0, 0, 191), (64, 64, 64)), **B = flat B**.
1. ≥ 8 of 10 transition frames differ from both A and B.
2. **Progress** P_k = dA / (dA + dB), d = the mean absolute difference over the whole frame from the A or B reference. With steps = the differences of (0, P_0 … P_9, 1): no step below −0.05 (progress never falls) and **no step above 0.35** (no cut).
3. **Centre-bar expansion:** on row y = 90, the width of the green bar left of the centre (bar 3, x 120–160 in A; pixels within 40 levels of (0, 191, 0) in every channel) over transition frames 0–4 never shrinks, and the last is **≥ 2 ×** the first.
- Measured (S4): 9 of 10; largest step 0.23; bar width 40, 44, 60, 110, 146 px.

**distance.** **"≥ 8 of 10" is kept.** The pair is changed: **A = flat A, B = a horizontal ramp** from A's colour at x = 0 to B's colour at x = 319 (linear, rounded to 8 bits), so the A–B distance rises from left to right.
1. ≥ 8 of 10 transition frames differ from both.
2. Progress as for zoomin: never falls by more than 0.05, **no step above 0.35**.
3. **Four-frame progression:** the share of 20 px blocks that are pure B never falls and rises in **≥ 4** frame-to-frame steps.
4. **Spatial order** (owner requirement): D = each block's A–B distance (the largest channel difference of the A and B reference block means). **D increases from left to right.** The **far half** is the blocks with D ≥ half the largest D. A block is **near B** ("pure B") in a frame when its mean is within 8 levels of B's. **A near-B block by itself does not prove that xfade switched it by the distance threshold:** a dissolve also brings some far blocks near B late in the transition (measured: 0.07 of the far half at transition frame 9 for the `dissolve` control). The distance transition is identified only by the three checks below **together**: the spatial order of the near-B set, the complete switch of the far half by the last frame, and a moving front. xfade switches the largest distances first, so the measured switched front expands **from the right edge towards the left, from larger distance to smaller distance.** The checks:
   a. **Distance order:** in no frame is a far block pure B while another far block with a distance larger by more than one ramp step (one block column, (largest D − smallest D) / 15) is not;
   b. the far half is fully switched by transition frame 9;
   c. **a moving front:** ≥ 2 frames show a partial switched far set (neither none nor all), each in distance order by (a).
   No single check identifies the distance transition: (a) also holds when no far block is near B (a fade) and for a single cut; (b) and (c) reject those. (a) rejects near-B blocks that are not ordered by distance (a dissolve).
5. **Controls (test validity),** on the same pair; their aggregate pure-B share also rises, and the test asserts that it does:
   - `dissolve` must **fail (a)**, the distance order (and so fail check 4);
   - `fade` must **pass (a)** and **fail (b) and (c)**: it brings no far block near B within the transition.
- Measured (S4, `6ed98b3`, unchanged in the evidence run at `76003e6`): 8 of 10; largest step 0.20; pure-B share 0.06 (frames 0–5), 0.25, 0.50, 0.79, 1.00; far columns fully switched: none at frames 0–5, then {14, 15} → {11–15} → {8–15} → {8–15} at frames 6–9 (the front moves leftwards, towards smaller distance); no order violation; partial frames 6 and 7.
- **Margin, disclosed:** (c) requires ≥ 2 partial frames and exactly 2 are measured. The far half spans distances 85–155 levels, which the front crosses in about 2–3 of the 10 frames.
- Controls measured: `fade`: far near-B share 0 in every frame; (a) passes, (b) and (c) fail. `dissolve`: far near-B share 0.07 at frame 9 only, not in distance order (order violation at frame 9); (a), (b) and (c) fail.
- **Diagnostic, not gated:** zoomin and distance on the original flat pair stay measured as evidence of why that pair is unsuitable (S4: zoomin 4 of 10, progress 0 for 6 frames; distance 5 of 10, one 0.50 step).

### 10.1.2 R4 tolerance for the `colorbalance` looks (revision 7, owner decision on Q-R4, 2026-12-11)

**Why.** vintage, warm and cool use `colorbalance`, which works in RGB. The renderer and `processors.color_filter` apply the same filter text but convert its RGB result back to YUV differently. A neutral `colorbalance` (all zero) on the same bars through the same two paths already differs by 3.0 levels, and the three looks' whole error is that round trip: with only their `colorbalance` zeroed they give the same 3.0 (S4).

**Unchanged.**
- The bars fixture, the signature (the mean colour of the inner part of each of the 8 bars: x from 8 to 32 px inside each bar, y 20–160) and both paths.
- **T_plan** = reference noise + render noise + 1, each noise being how far a path moves the untouched bars. It applies to cinematic, bw, vivid and fade, and to the six limits (brightness −1 and 1, contrast 0 and 3, saturation 0 and 3).
- The **effect-order separation check:** the two orders differ by more than 3 × T_plan.

**New.**
- **Neutral control:** `processors.COLOR_PRESETS["warm"]` is temporarily replaced by `colorbalance=rs=0:gs=0:bs=0`. The same bars are run through `processors.color_filter` and the renderer in the same run. **E_neutral** = the largest channel difference between the two signatures. It is recorded in the evidence (`R4.qr4_neutral_colorbalance_control`), with each `colorbalance` look's error with only its `colorbalance` zeroed.
- **T_cb = E_neutral + 1 level.** It applies **only** to vintage, warm and cool, and to the two warm effect-order reference comparisons (grey then warm, and warm then grey, each against its `-vf` reference chain). At FFmpeg 9.0.2, E_neutral = 3.0, so T_cb = 4.0.
- "Neutral + 2" (5.0) is not used.

### 10.2 Output integrity by format kind (R8)

| Check | Video: `mp4_h264`, `mp4_h265`, `webm_vp9`, `mov_prores` | Audio only: `m4a`, `wav`, `mp3` | `gif` |
|---|---|---|---|
| Streams | exactly 1 video and 1 audio; subtitle streams = requested soft subtitles | exactly 1 audio, **no** video | exactly 1 video, **no** audio |
| Full decode | `ffmpeg -xerror -v error -i … -f null -` (video and audio) with no output | the same, audio | the same, frames |
| Frame count | = the requested frames | — | = `round(duration × GIF_FPS)` ±1 |
| Sample count | audio samples = duration × rate ± 1 codec frame (AAC 1024, Opus 960, MP3 1152; PCM exact) | the same | — |
| Stream durations | video and audio equal within 1 video frame (plus the codec's priming, read from the stream) | audio = the requested range within 1 codec frame | — |
| Size and rate | width, height, fps as requested; **one vertical-preset case (1080 × 1920) with a landscape source in cover** | sample rate and channels as requested | width ≤ `GIF_MAX_PX`, the aspect kept; duration ≤ `GIF_MAX_S` |
| Codec | h264 / hevc / vp9 / prores as requested | aac / pcm_s16le / mp3 | gif |
| Container layout | **`faststart` (moov before mdat) for `.mp4` and `.mov` only**, by reading the top-level atoms; WebM: a Cues element present | `faststart` for `.m4a` only; WAV: RIFF/RF64 header sizes match the file; MP3: no check | — |
| Metadata | `-map_metadata -1` respected (no source tags); subtitle `language` tags as requested | no source tags | — |
| Content | the R1–R7 measures where they apply | loudness and the R7 beep timing | the first, middle and last frame match the MP4 render's frames (colour within the palette tolerance) |

### 10.3 Run time

The R3/R4 matrix and the format matrix are rendered at 320 × 180, 10 frames per case. The run time is measured and reported. If it is over 2 minutes, it moves to its own file.

---

## 11. Image Studio, legacy UI and desktop regression (S7)

### 11.1 Image Studio (brief C)

- **Backend:** the 70 `test_image_*.py` tests, unchanged.
- **Browser:** `phase2_image_flow.py`, extended with:
  - every Manual operation available on this machine (Unavailable shown for the rest);
  - version rename, delete and restore;
  - export of a version;
  - the permanent delete of an image with versions.
- **Checks:** the original is byte-identical; no console errors; no other hosts.

### 11.2 The old web UI (brief D)

| Retired (verify it stays retired) | Must still work |
|---|---|
| Every old route answers 404 (the full list from `c99ef68`) | `/` → 302 `Location: /studio` (signed out, `/studio` then → 302 `Location: /login?next=/studio`); `/favicon.ico` → 301 `Location: /static/favicon.svg` |
| No page links to the old app | Sign-in, register, **sign-out (POST after S1)**, forgot password, the language switcher |
| No old template, script or route is served | `processors.py`: the processor regression (I2) and the `remove_silence` gate (I1) |
| | `generator.py`: the Model Center capability check |

### 11.3 The desktop app (brief E): not applicable

There is no desktop application (§2.2). E is recorded as **Not applicable**, with the removal commit. A repository scan test checks that no live code refers to `main.py`, PyQt6, PyInstaller or `build/`; history in the docs is allowed. A desktop shell, if wanted, is new scope after Phase 3 (Q1).

---

## 12. Dependency and vulnerability audit (S2)

| Step | Command (recorded with versions) |
|---|---|
| npm | `npm audit --json` in `frontend/` (the whole tree), and `--omit=dev` |
| Python, installed | `pip-audit --path .venv/Lib/site-packages -f json`, run from the separate, version-pinned audit environment (Q5) |
| Python, optional AI | `pip-audit -r requirements-ai.txt -f json` (resolution only; nothing installed into the app venv) |
| Python, the ASR lock | `pip-audit -r requirements-asr.lock.txt --require-hashes --disable-pip -f json` |
| **Manual: upstream GitHub Security advisories** (S2 and S7) | Outside pip-audit. Read the upstream repository's published security advisories (the Security page, or read-only `GET /repos/<owner>/<repo>/security-advisories`). Record for each: the GHSA id, CVE if any, severity as given, summary, affected range, patched version, the upstream changelog entry and the URL. Then compare against the locked or installed version. **Scope:** (1) `filelock`, always; (2) every package whose version the re-lock moves; (3) the directly pinned packages of `requirements.txt` and the ASR `ROOTS` that have a GitHub repository. Any other package is listed as "not checked manually" |

**The automated and manual findings are kept apart.** `docs/audits/m8-audit.json` has a `pip_audit` section, holding only what pip-audit printed, and a separate `manual_github_advisories` section, with the date, the URLs and who or what ran the check. The report says which source found each advisory. **An advisory found only by hand is never described as detected by pip-audit.** pip-audit's "no known vulnerabilities" for a package is not reported as clean while a manual finding against that version is open.

**Acceptance:** 0 advisories from **both** sources, or **each remaining advisory as its own row** in the report, with:
- the id and its aliases;
- the severity, as given by the advisory ("not rated" where none is given, not guessed);
- the package, the installed version and the fixed version;
- whether the code path is reachable here, and its impact;
- the mitigation;
- the decision: upgrade, accept with a reason, or remove.

No advisory is suppressed with an ignore flag without its row. Audits are re-run at S7, and the S7 result is the one judged.

**The `filelock` remediation (proposed; replaces revision 2's procedure):**
1. **The target is at least `filelock==4.4.2`.**
   - The 30 advisories pip-audit reports need 4.3.0 (§2.9 (a)).
   - The two upstream GitHub advisories, found by the manual check and not by pip-audit, need 4.4.2 (GHSA-wr33-425q-xc9r, affected `>= 4.0.0, <= 4.4.1`) and 4.3.3 (GHSA-fc9f-wpf7-548x, affected `>= 3.20.4, <= 4.3.2`) (§2.9 (b)). The lowest version that clears all 32 is **4.4.2**.
   - At S2, the target is confirmed by **that day's** automated audit and manual GitHub check: 4.4.2, or the lowest later version that clears every advisory then published. A change is shown in the S2 report before the lock is regenerated.
2. **The 14-day policy is enforced against a tamper-resistant committed baseline, not the installed environment.** This is a small change to `tools/lock_asr.py`, in its own commit, after the failing-first tests in (f):
   - (a) **The baseline is read from git, not from the working copy.** The tool reads it with `git show HEAD:tests/fixtures/asr_lock_report.json` (run with `git -C <repo root>`) and parses that output.
     - **It refuses to run** if `git diff --quiet HEAD -- tests/fixtures/asr_lock_report.json requirements-asr.lock.txt` reports a difference. An uncommitted, edited report is never the baseline, and a leftover output from an earlier run must be committed or restored first.
     - It also refuses if git is unavailable, or if the file does not exist at `HEAD`.
     - The commit id of the baseline (`git rev-parse HEAD`) is written into the new report as `baseline_commit`, so the review sees which baseline the age check used. Its meaning, and how `--check` treats it, are defined in (g).
   - (b) **A new artifact** is any locked package whose **version, selected file name or SHA-256** differs from its entry in the baseline, or which has no entry there. The match is on the name; all three fields are compared. So a newly selected wheel with a different file name or hash is subject to the 14-day rule **even when its version is unchanged**. `pip freeze` plays no part in this decision any more, so installing a package first does not exempt it.
   - (c) **Roots override the frozen constraint** (kept from revision 3): the constraints file leaves out the packages named in `ROOTS`. A root pin can then move without anything being installed first; every other package stays held at its installed version, as today.
   - (d) **The cutoff cannot be in the future:** a `RELEASE_CUTOFF` later than the run date (UTC) stops the tool.
   - (e) **Exceptions are named and exact.** An exception to the 14-day rule exists only as an entry in an explicit `AGE_EXCEPTIONS` table in the tool, with: package, version, file name, SHA-256, reason, the approving owner decision (for example "Q4 (B)") and its date. It applies only to the artifact with all four identifying fields equal.
     - It is enforced as specified: an exception does not cover another version, file or hash of the same package.
     - **An entry that matches no new artifact stops the tool** (a stale exception).
     - Every exception used is written into `asr_lock_report.json` (`age_exceptions`) and into the lock header.
     - With no matching entry, a young new artifact stops the tool.
   - (f) **Failing-first tests** (`tests/test_lock_asr_policy.py`; no network). Upload dates, the installed set and today's date are injected. A throwaway git repository is created in `tmp_path`, holding a committed baseline report. Each test is shown failing against today's tool, then passing:
     1. **a local edit cannot reset the baseline:** the report in the working copy is edited so that a young artifact appears already locked. The tool refuses to run (working copy differs from `HEAD`); and the baseline function, called directly, returns the `HEAD` content, not the edit;
     2. **same version, new wheel:** the baseline has `pkg==1.0` with file A / hash A; the resolve selects `pkg==1.0` with file B / hash B, uploaded 3 days before the cutoff. The tool stops;
     3. **installing first does not bypass:** the installed set already contains the young version. The tool still stops;
     4. **a future cutoff is refused:** a `RELEASE_CUTOFF` one day after the injected "today" stops the tool;
     5. **a named exception is recorded and enforced:** an exception for exactly (package, version, file, hash) lets that artifact through. It appears in the report's `age_exceptions` and in the lock header. The same package with another hash still stops the tool, and an unused exception stops the tool;
     6. **regression:** the committed lock still passes `--check`, and an unchanged closure needs no exception;
     7. **provenance survives the commit; a new generation records the new baseline** (see (g)). In one throwaway repository:
        - commit an initial baseline (lock and report; commit `B1`);
        - generate a changed lock and report (one artifact moves, old enough under the injected dates). The report records `baseline_commit = B1`;
        - commit the two generated files (commit `C1`, whose parent is `B1`);
        - run `--check` at `HEAD = C1`. It passes, writes nothing, and the committed report still says `baseline_commit = B1`, not `C1`;
        - artifact and age tampering still fails: (i) a committed lock or report whose version, file name or SHA-256 differs from the fresh resolve fails; (ii) a moved artifact younger than the age rule, with no matching exception, fails even though the report is committed;
        - make a second generation from `HEAD = C1`. The new report records `baseline_commit = C1`. The generated pair is committed together as `D1` (parent `C1`); `--check` at `D1` passes and keeps `C1`;
     8. **a committed later rewrite of the provenance is refused** (see (g) point 2). From a valid generation pair committed as `C1` (`baseline_commit = B1`):
        - commit `C2`, changing **only** the report and rewriting its `baseline_commit` to `C1`. `--check` at `C2` fails (the latest lock commit is `C1` and the latest report commit is `C2`; and `C2`'s parent is `C1`, so the stale artifact comparison is never reached). This is the case that today's strict-ancestor rule would let through;
        - the variants also fail: a later commit changing only the lock; the pair committed together, but in a commit whose parent is not the recorded `baseline_commit` (an unrelated commit made between generation and the pair commit); the pair committed together with `baseline_commit` edited to another ancestor; the pair arriving in a merge commit (more than one parent);
        - after the pair is regenerated and committed together, `--check` passes again;
     9. **the legacy report, exactly** (see (g), legacy report):
        - the tool's `LEGACY_REPORT_BLOB` equals `16b5c19c0396770fb47d7af66f7e751bf096b08b`, and `git hash-object` of the report bytes at `96352a0` gives the same id (the blob id depends only on the bytes, so it is the same in the throwaway repository);
        - a repository whose committed report is those exact bytes, with no `baseline_commit`, and the matching lock, passes `--check`;
        - a report without `baseline_commit` that differs in any byte (one field changed, or only reformatted) is rejected;
        - the exact legacy report with a lock that differs from the fresh resolve still fails (its artifacts are verified).
   - (g) **Provenance semantics of `baseline_commit`, and what `--check` verifies.**
     - **Meaning:** `baseline_commit` is the commit from which the baseline lock and report were read **when this lock was generated**. It is provenance for that generation. It is not "the current `HEAD`", and it does not change when the generated files are committed.
     - **Generation** (no `--check`): the working copy must match `HEAD` for the lock and the report (step 2(a)). The tool records `B = git rev-parse HEAD`, reads the baseline from `B`, applies the age rule to the artifacts that differ from `B`'s report, and writes `baseline_commit = B` into the new report. The new lock and report are then committed **together, in one ordinary single-parent commit `C` whose parent is exactly `B`**: nothing else is committed between the run and that commit. `HEAD` is then `C`, and the report keeps `B`. If any other commit is made first, the pair must be regenerated.
     - **`--check` writes nothing and never recomputes `baseline_commit`.** It reads the report committed at `HEAD` with `git show`. The working copy must match `HEAD`, as for generation. It takes `B` from that report and verifies:
       1. **the artifacts:** a fresh resolve gives exactly the committed lock text, and, for each package, the same name, version, selected file name and SHA-256 as the committed report. `roots`, `release_cutoff`, `platform` and `age_exceptions` equal the tool's constants and its `AGE_EXCEPTIONS` table;
       2. **the provenance, as the generation commit:**
          - `L = git log -1 --format=%H -- requirements-asr.lock.txt` and `R = git log -1 --format=%H -- tests/fixtures/asr_lock_report.json` must be **the same commit** `C`. If either file was changed on its own after generation, they differ and `--check` fails until the pair is regenerated and committed together;
          - `C` must have **exactly one parent** (`git rev-list --parents -n 1 C`), and that parent must be **exactly `B`**. Being some strict ancestor is not enough: a later rewrite of `baseline_commit` to `C1`, committed as `C2`, fails here, because `C2`'s parent is `C1`, not the recorded value; and it already fails the first rule, because the lock's latest commit is still `C1`;
          - so `B` is the commit the generation started from, and the comparison in point 3 is against the true pre-generation baseline;
       3. **the age policy, again:** the committed closure is compared with the report at `B` (`git show B:tests/fixtures/asr_lock_report.json`). Every artifact that differs (version, file name or SHA-256) must meet the 14-day rule against the recorded cutoff, or match an exact exception recorded in `age_exceptions`. The cutoff must not be later than the run date.
       A failure of any of the three fails `--check`. Preserving `B` therefore bypasses neither artifact validation nor the age policy.
     - **A later regeneration** runs at the new `HEAD` (`C` or after) and records that commit as its own `baseline_commit`. The new report replaces the old provenance, and the previous generation's provenance stays in git history.
     - **The existing report** (generated before this fix) has no `baseline_commit`. Generation never writes a report without one. `--check` accepts a report without the field only when the blob of the report at `HEAD` (`git rev-parse HEAD:tests/fixtures/asr_lock_report.json`) is exactly **`LEGACY_REPORT_BLOB = "16b5c19c0396770fb47d7af66f7e751bf096b08b"`**, the blob of that file at the accepted M7 baseline `96352a0829480ffead3aff02734e92a660853cda` (checked by the review and on this machine on 2026-12-10). The implementation uses this exact value as a constant. Any other report without the field is rejected. For the legacy report, `--check` still verifies the artifacts (point 1) and that the lock and report were last changed in the same commit (both last changed in `7d7f58b`, the M6 S4 commit). The parent rule and the age re-check do not apply, because there is no recorded baseline. The first re-lock (the `filelock` one) replaces it, and from then on the field is required.
3. **Regeneration, in this order:**
   - (i) the tool fix above;
   - (ii) `ROOTS` changes `filelock==4.2.11` to the approved version, and `RELEASE_CUTOFF` is set to a date **no later than the day the tool runs**;
   - (iii) `tools/lock_asr.py` runs. **Nothing is installed into the venv before this step**;
   - (iv) `requirements-asr.lock.txt` and `tests/fixtures/asr_lock_report.json` are committed **together, in one single-parent commit whose parent is the recorded `baseline_commit`** (step 2(g)), with every version that moves listed. Then `--check` is run at the new `HEAD` and must pass;
   - (v) the venv is synced **from the lock** (`pip install --require-hashes --only-binary=:all: --no-deps -r requirements-asr.lock.txt`), then `pip check`.
4. **The timing that follows (Q4):** 4.4.2 was uploaded on 2026-12-10 at 00:55 UTC. With a cutoff no later than the run date, **the earliest compliant re-lock is on 2026-12-25** (cutoff 2026-12-25). Two ways forward, for the owner to choose:
   - **(A) Delay** (proposed): S2's other work goes ahead; the re-lock commit is made on or after 2026-12-25. Until then, all 32 advisories stay open as documented rows (§12 acceptance), with the source of each stated (30 pip-audit, 2 manual GitHub) and the exposure stated: all concern lock files or directories reachable by another local account, and the two GitHub ones are POSIX/Unix-only;
   - **(B) An owner-approved exception** for the exact `filelock` 4.4.2 artifact (file name and SHA-256), recorded under step 2(e), so the re-lock can happen before 2026-12-25.
   Either way, the policy is not bypassed silently.
5. **Compatibility:** `huggingface_hub` declares `filelock>=3.10.0`; `filelock` has no dependencies. These must pass: `pip check`, `test_asr_lock.py`, the new lock-tool tests, the ASR smoke tests and the 52 transcription tests.
6. **Fresh audit:** all four automated audits and the manual GitHub advisory check are re-run after the re-lock, and again at S7. **The audit is reported clean only if both the automated output and the manual check show 0** against the locked versions. Otherwise each remaining advisory gets its row, naming its source.

---

## 13. Full regression strategy

### 13.1 Every stage

- Vitest, tsc, oxlint with 0 warnings, and the build;
- the main pytest suite and the transcription tests;
- the stage's own new suites;
- the browser suites that touch the same area.

### 13.2 S7 (closeout)

- Everything in §13.1.
- **All browser suites:** the 25 existing ones and the new M8 suites (`full_flow`, `recovery`, `keyboard_a11y`, `parity`); the perf script once more, headed.
- **The named Section 7 regression suites**, reported one by one:
  - **captions:** `test_subtitles.py`, `test_captions_api.py`, `test_caption_fonts.py`, `test_caption_position.py`, `test_ass_writer.py`, `test_cues_from_transcript.py`, and the `phase3_m6_caption_*` suites;
  - **uploads:** the M2 tests, `upload_progress_check`;
  - **processors:** `test_processors_regression.py`, `test_processors_m1_fixes.py`, `test_phase1_closeout.py`;
  - **historical projects:** S8.
- **The audits once more:** the automated audits and, separately, the manual upstream GitHub Security advisory check (§12).
- **`capture_screens.py`.**

Known timing-sensitive checks are re-run before a failure is called a regression:
- `zoom_stops_at_limit` in `phase3_m3_flow`;
- the Quick Preview loop seam (not fixed in M8).

### 13.3 Skipped tests

Finding, from `pytest -rs` at `96352a0` (1,465 passed, 37 skipped). Every skip is an opt-in real-model test that runs only when its model is named in an environment variable:

| Skips | Files | Reason | Variable |
|---|---|---|---|
| 20 | `test_asr_real.py` (9), `test_asr_multilingual.py` (11) | Real speech-recognition engine | `AIKINZ_TEST_ASR=<model>` |
| 12 | `test_video_analysis.py` (11), `test_auto_edit_api.py` (1) | Silero VAD model file | `AIKINZ_TEST_SILERO` |
| 5 | `test_auto_edit_api.py` | YuNet face model file | `AIKINZ_TEST_YUNET` |

No test is skipped for a missing feature or a known failure. Proposal (S7): run the 37 once with the three variables set on the owner's machine, and record the result. If a model cannot be provided, record that the skip stands and why.

---

## 14. Risks, dependencies and mitigation

### 14.1 Plan risks

| # | Risk | Mitigation |
|---|---|---|
| X1 | A performance threshold fails, and the fix touches the timeline renderer | S3 runs early; the fix is a separate, approved change; the timeline suites are re-run |
| X2 | The security sweep finds a real defect | Its own commit with a failing-first test; ownership defects block release |
| X3 | Re-locking moves other ASR versions | `lock_asr.py` holds installed versions; every move is listed; `pip check`, `test_asr_lock.py` and the 52 transcription tests must pass |
| X4 | New advisories between stages, or against the chosen `filelock` version (it has already happened once: GHSA-wr33-425q-xc9r and GHSA-fc9f-wpf7-548x on 2026-12-10, which pip-audit's sources did not list) | The target is set from the fresh automated audit **and** the manual GitHub check on the day of S2; both at S2 and S7; the S7 result is judged; each advisory gets its row |
| X5 | Flaky browser timing | Medians of 3; the flow 3 times; known timing checks re-run |
| X6 | The matrices slow pytest | 320 × 180, 10 frames; measured; split if over 2 minutes |
| X7 | Headed runs depend on the display and the load | Recorded environment; same machine; headless also recorded |
| X8 | Real footage differs from fixtures | Optional owner clip, local, non-gating (Q8) |
| X9 | Scope creep | §3 boundaries; each stage lists its files |
| X10 | The `/logout` change breaks sign-out in a flow | Failing test first; the M1 flow, `capture_screens` and the keyboard suites re-run |
| X11 | Historical fixtures need old milestones' environments (M3 and M5 pin PyQt6 and no `regex`) | Each milestone runs in its own worktree with its own throwaway venv from its own `requirements.txt` (§7.2); the project venv is untouched. **No substitution:** a milestone whose fixture cannot be produced is reported as **unproven**, with the error. Fixtures are made once and committed |
| X12 | Instrumentation changes what it measures | Harness-side observers are passive; their overhead is measured with an empty run and reported; app marks only with Q15 |
| X13 | Kill-and-restart tests leave stray processes or ports | Each test owns its data folder and port; teardown kills the process tree; port checks before and after |
| X14 | The `filelock` target is younger than 14 days (4.4.2: until 2026-12-25), or fails a compatibility test | The corrected tool stops; the owner chooses a delay or a named exception (Q4, §12 step 4); the advisory rows stay open, documented |
| X15 | The lock tool's 14-day rule is bypassed (a version installed first; a future cutoff; a locally edited baseline report; a new wheel under the same version) | §12 step 2: the baseline is read from `HEAD` and a dirty working copy is refused; a new artifact is any change of version, file or hash; a future cutoff stops the tool; exceptions are exact and named; `--check` re-applies the age rule against the recorded `baseline_commit`, which must be exactly the parent of the single commit that last changed both the lock and the report; the legacy report is accepted only by its exact blob id (step 2(g)); failing-first tests |

### 14.2 Section 7 risks and mitigations (from the brief)

| Section 7 risk | Brief's mitigation | State found | M8 evidence | Rows |
|---|---|---|---|---|
| Preview/export mismatch | Shared deterministic composition spec and automated comparison | The compiler is the single spec for both the rendered preview and the export (found); caption overlay vs libass compared in M6; Quick preview is Partial by design | R9, R10 | H11, H12 |
| Large-media performance | Proxies, thumbnails, lazy loading, bounded memory | Proxies and filmstrips (M2), timeline virtualisation (M5) | P9, P10, P12 | G9, G10, G12 |
| Schema migration/data loss | Versioned migrations, adapters, round-trip fixtures, backup strategy | Versioned SQL migrations with rollback; timeline schema 1, no adapter needed; round-trip canonical JSON; **no backup** | §7.2; Q14 for the backup | M1–M5, U7 |
| Font differences | Browser and backend font files and metrics, fallback | Manifest with hashes; the same files served to the browser; measurements per family | R11 | H13 |
| Audio drift/clipping | Consistent timebase, waveform tests, peak checks, sync fixtures | Sample-exact timebase; limiter true-peak tests; sync tests | R7, R13 | H7, H15 |
| Template incompatibility | Template schema versions, validation against capabilities | **Not applicable**: Phase 3 has no templates (Reels & Shorts). The nearest existing check, format and preset validation against `render-formats`, is in B13 | — | B13 (partial, as stated) |

**Dependencies between stages:**
- S1, S2, S3 and S4 are independent;
- S5 uses S4's helpers;
- S8 uses S5's helpers;
- S6 uses S5's set-up;
- S7 needs all the others.

---

## 15. Acceptance checklist and traceability

### 15.1 Acceptance checklist (one requirement per row)

Revision 1 had **60 rows**; revision 1's report said 69, which was wrong (the extra 9 were §8's K1–K9). Revision 2 had **101 rows**. Revision 3 has **102 rows** (counted below): K6 is new, for the seven capability ids revision 2 left out. Each row is one requirement, and its evidence must prove all of that row. The K rows here (scope labels) are not the K1–K13 criteria of §8 (keyboard and accessibility).

| # | Requirement | Evidence that will prove it | Stage |
|---|---|---|---|
| A1 | Upload in the browser; files prepared | `phase3_m8_full_flow` step 1 | S5 |
| A2 | Clips arranged (drag, trim, split, transition, look, position) and saved exactly | step 2: document = fixture | S5 |
| A3 | Captions edited and saved | step 3 | S5 |
| A4 | Audio edited and saved | step 4 | S5 |
| A5 | Render and export correct | step 5 measures | S5 |
| A6 | Persistence across reload and a new sign-in | steps 6–7 | S5 |
| A7 | Playback after reopening | step 7 | S5 |
| A8 | Re-render after an edit is correct and reuses unchanged parts; the first export unchanged | step 8 | S5 |
| A9 | The flow is stable | 3 consecutive passing runs, no console errors, no foreign hosts | S5 |
| B1 | Every rule–method pair in the running `app.url_map` classified (89 rules / 91 pairs asserted); an unclassified one fails | `test_security_sweep.py::test_every_route_is_classified` | S1 |
| B2 | Login required on every non-public pair, with the classified anonymous answer | generated anonymous cases | S1 |
| B3 | CSRF required on every state-changing pair, including `/login`, `/register` and `/logout` | generated cases | S1 |
| B4 | Foreign Origin, or foreign Referer without Origin, refused on every state-changing pair; foreign Host refused | generated cases | S1 |
| B5 | Missing Origin and Referer: allowed only with a valid CSRF token; refused without one; `Origin: null` per the approved policy (Q13) | generated cases; `SECURITY.md` policy text | S1 |
| B6 | No GET changes state | the sweep's state hash before and after every GET | S1 |
| B7 | `/logout` is POST with CSRF; GET → 405 with no sign-out (failing first, then fixed) | `test_logout.py`; the fix commit | S1 |
| B8 | Owner isolation: another user's id → 404, data unchanged, for every id kind | generated cases | S1 |
| B9 | Nested resources (media in a sequence, plans, renders, captions, previews, revisions) owner-checked | generated cases | S1 |
| B10 | Path containment on every file-serving rule | traversal list per rule; `storage.resolve_media` | S1 |
| B11 | Job cancel, retry, read, delete and output access refused across users; state unchanged | job cases; existing job tests re-run | S1 |
| B12 | Socket.IO: login required, foreign Origin refused, events only to the owner's room | `test_socket_origin.py`; two-user events | S1 |
| B13 | API validation: malformed ids, bodies and oversized input → 4xx with a readable error, never 500, on every pair; formats and presets validated against `render-formats` | generated malformed cases | S1 |
| C1 | Image Studio backend unchanged | 70 `test_image_*.py` tests pass | S7 |
| C2 | Image Studio workflow in the browser, extended | `phase2_image_flow` results | S7 |
| D1 | Old routes all 404; no links to the old app | `test_retired_ui.py` (the full list from `c99ef68`) | S7 |
| D2 | Kept parts work: `/` redirect, sign-in, register, sign-out, forgot password, language switcher | `test_security.py`, `test_logout.py`, `capture_screens.py` | S7 |
| E1 | Desktop app not applicable (removed in `c99ef68`); no live references | repository scan test; report row | S7 |
| F1 | The M6 keyboard suite still passes | K1 | S6 |
| F2 | A meaningful edit by keyboard only, including the M7 controls | K2 | S6 |
| F3 | Render started, followed and deleted by keyboard | K3 | S6 |
| F4 | Visible focus on every page and dialog | K4 | S6 |
| F5 | Accessible names on every control | K5 | S6 |
| F6 | Every shortcut works and respects its condition | K6 | S6 |
| F7 | axe: 0 serious and 0 critical on every state and page; moderate and minor findings listed with a decision; accepted exceptions recorded | K7, K13 | S6 |
| F8 | Live region announces a save | K8 (a) | S6 |
| F9 | Live region announces a render's start and its completion (done or failed) | K8 (b, c) | S6 |
| F10 | Live region announces a deletion | K8 (d) | S6 |
| F11 | Responsive layout at the four sizes | K9 | S6 |
| F12 | Clear errors on every listed error path | K10 | S6 |
| F13 | Pointer drag, resize (trim) and selection | K11 | S6 |
| G1 | P1 open time | `m8-perf-headed.json` | S3 |
| G2 | P2 scroll responsiveness (input-to-visual-update) | same | S3 |
| G3 | P3 zoom and Zoom to Fit | same | S3 |
| G4 | P4 frame pacing | same | S3 |
| G5 | P5 long tasks | same | S3 |
| G6 | P6 selection | same | S3 |
| G7 | P7 edits, including drag | same | S3 |
| G8 | P8 autosave | same | S3 |
| G9 | P9 memory | same | S3 |
| G10 | P10 virtualisation | same | S3 |
| G11 | P11 stability | same | S3 |
| G12 | P12 large media (if approved, Q16) | `m8-perf-large-media.json` | S3 |
| G13 | Many layers: the 8-track variant measured with P1–P11 and reported (diagnostic unless Q6 decides it gates) | `m8-perf-8track.json` | S3 |
| H1 | R1 compositing | `test_render_matrix.py` / `test_render_measured.py` | S4 |
| H2 | R2 track stacking | same | S4 |
| H3 | R3 all 21 transitions (§10.1, §10.1.1 for circleopen, circleclose, radial, zoomin, distance) | same | S4 |
| H4 | R4 all 7 looks, six limits and effect order (§10.1, §10.1.2 for the `colorbalance` looks) | same | S4 |
| H5 | R5 transform, crop, position | same | S4 |
| H6 | R6 frame accuracy late in 4 h | same | S4 |
| H7 | R7 A/V sync | same | S4 |
| H8 | R8 video formats (4): §10.2 video column | format matrix | S4 |
| H9 | R8 audio-only formats (3): §10.2 audio column | format matrix | S4 |
| H10 | R8 GIF: §10.2 GIF column | format matrix | S4 |
| H11 | R9 rendered preview / export parity | parity test | S4 |
| H12 | R10 caption overlay / burn-in parity | `phase3_m6_caption_position` + text-box check | S4 |
| H13 | R11 fonts: the same files in browser and backend; fallback agrees | `test_caption_fonts.py` + `phase3_m8_parity` | S4 |
| H14 | R12 narrow (vertical) caption wrapping, with the existing M6 wrapping behaviour (no new wrapping feature) | parity test | S4 |
| H15 | R13 audio peaks and loudness | render test | S4 |
| I1 | `remove_silence`: in the speech-containing cases, the padded-union duration (padding, clamping, merge) per stream present, no padding-only piece, no duplicated overlap; **all silence: a behaviour change, from today's 0.15 s padding-only output to a byte-identical copy of the original** (failing first); the no-audio and no-silence cases copied unchanged, as today (no change); audio without video recorded only, the fix not broadened to it; failing first, then fixed | `test_remove_silence_regression.py`; the fix commit | S2 |
| I2 | Processor regression unchanged | `test_processors_regression.py`, `test_processors_m1_fixes.py`, `test_phase1_closeout.py` | S7 |
| J1 | `npm audit` clean, or each advisory its own documented row | `docs/audits/m8-audit.json`, report | S2, S7 |
| J2 | `pip-audit` of installed packages clean, or each advisory documented | same | S2, S7 |
| J3 | `pip-audit` of `requirements-ai.txt` recorded, with each advisory documented | same | S2, S7 |
| J4 | The 14-day policy enforced against the committed `HEAD` baseline (§12 step 2: version, file and hash; dirty baseline refused; future cutoff refused; exact named exceptions; `baseline_commit` kept as generation provenance, equal to the parent of the single commit that last changed both lock and report; `--check` passing at the new `HEAD` while still verifying artifacts and age; legacy report only by blob `16b5c19c`, step 2(g)); after the `filelock` re-lock (at least 4.4.2, Q4), `pip-audit` of the ASR lock **and** the manual upstream GitHub advisory check, recorded separately: clean, or each advisory documented with its source, including while a delay is in force | `tests/test_lock_asr_policy.py`; `docs/audits/m8-audit.json`; the regenerated lock and report | S2, S7 |
| K1 | The 7 Phase 4 ids (`sd`, `cogvideox`, `ken_burns`, `dalle3`, `kling`, `text_to_video`, `image_to_image`) carry `phase=4` with the stated statuses; no Studio control generates | `test_scope_labels.py` | S2 |
| K2 | The §11 items are offered by no control | `test_scope_labels.py` + the browser scan | S2 |
| K3 | Phase 3 video ids: `subtitles` is current (matches libass; no "arrives in M7"); `captions`, `transcription`, `video_analysis` are `available` or `missing` | `test_scope_labels.py` (§2.10 group B) | S2 |
| K4 | Reels & Shorts and Phase 4 not started | report statement; no code under their names | S7 |
| K5 | The 5 image ids not built (`text_detection`, `text_removal`, `object_removal`, `generative_fill`, `bg_generation`) stay `not_implemented` and are not offered; the returned id set equals exactly the 23 of §2.10 | `test_scope_labels.py` (§2.10 group E, completeness) | S2 |
| K6 | The engine/runtime ids (`ffmpeg` available; `ffprobe`, `torch` available or missing) and the built Image Studio ids (`bg_removal`, `face_detection`, `upscale`, `image_analysis`: available or missing, never `not_implemented`) are classified; no id outside the Phase 4 group has `phase=4`; every `missing` id names what it needs | `test_scope_labels.py` (§2.10 groups C, D) | S2 |
| L1 | Full regression green at the closeout | §13.2 results | S7 |
| L2 | Report, ARCHITECTURE, SECURITY, PLAN and screenshots updated | the closeout commit | S7 |
| L3 | The caption regression suites pass (named in §13.2) | results | S7 |
| L4 | The upload regression suites pass | results | S7 |
| M1 | A project saved by each accepted earlier milestone (M3 `7f551b1`, M5 `d035a5b`, M6 `16fd1ea`, M7 `96352a0`), each from its own code in its own environment, opens after migration with no row lost. M1, M2, M4 and M5 are judged **per milestone**: a milestone whose fixture cannot be produced is marked **unproven**, never covered by another | `test_historical_projects.py` (§7.2 items 1–3) | S8 |
| M2 | It stays editable: edit, save as N+1, reopen equals the expected | §7.2 item 4 (pytest and browser) | S8 |
| M3 | Save/reopen integrity: canonical document equality and an unbroken revision chain | §7.1 steps 6–7 and §7.2 | S8 |
| M4 | Migration compatibility: 0001→0008 on each historical database, row counts and owners preserved | §7.2 item 1 | S8 |
| M5 | Revision compatibility and retained behaviour: older revisions read, restored and exported; fields unchanged after save | §7.2 items 2, 6 | S8 |
| M6 | Interrupted save (network abort; server killed): no partial state, edits kept, retried | `phase3_m8_recovery` | S8 |
| M7 | Failed export: readable reason, nothing registered or left, retry works | `phase3_m8_recovery` + pytest | S8 |
| M8 | Restart recovery during a render: interrupted, never re-run silently; retry completes; output passes §10.2 | `phase3_m8_recovery` | S8 |
| M9 | Asset references: media used by a sequence cannot be removed silently; references survive save/reopen | `phase3_m8_recovery` + `test_permanent_delete.py` | S8 |
| M10 | Export job lifecycle (queued → running with progress → done/failed/cancelled → retry → delete) consistent between the API, Socket.IO and the UI | `phase3_m8_full_flow` + `test_render_jobs.py`, `test_render_retry.py`, `test_render_delete.py` | S8 |
| U1 | Timeline maths | `test_video_timeline.py` with fixtures 01–30, `test_render_compiler.py`, `m5.test.ts`, `commands.test.ts` | S2 |
| U2 | Frame snapping | `test_subtitles.py` (frame-grid snapping), `test_cues_from_transcript.py` (snapping), `test_m6s3_loops.py` (sample grid), Vitest `zoom`/`playheadDrag` | S2 |
| U3 | Trim bounds | timeline fixtures 04, 12, 14 (handles, too short, past the media) and the validator tests | S2 |
| U4 | Transforms | `test_render_compiler.py` (crop, rotate, contain, cover, position); measured in H5 | S2 |
| U5 | Caption timing | `test_subtitles.py`, `test_captions_api.py`, `cueChecks.test.ts` | S2 |
| U6 | Interpolation that exists: transition progress, audio fades, the duck envelope; keyframe animation **not applicable** (a §11 item) | `test_render_compiler.py`, `test_m6s3_duck.py`, `test_audiograph.py`; a new unit test if the inventory finds an interpolation without one | S2 |
| U7 | Project migrations | `test_migrations.py` (10) | S2 |
| U8 | Locked tracks refuse edits in the editor, the API and Auto Edit | `test_cutplan.py::test_locked_track_is_refused_not_narrowed`, `test_auto_edit_planner.py::test_locked_dialogue_track_refuses_the_plan`, plus K12 in the browser | S2, S6 |

Count: A 9 + B 13 + C 2 + D 2 + E 1 + F 13 + G 13 + H 15 + I 2 + J 4 + K 6 + L 4 + M 10 + U 8 = **102**.

### 15.2 Traceability to the original brief, Section 7 (page 28)

"Found" means the evidence exists at `96352a0`. "New" means M8 adds it.

**Test layers**

| Section 7 layer | Requirement | M8 id | Stage | Evidence (found / new) | Checklist |
|---|---|---|---|---|---|
| Unit | Timeline maths | U1 | S2 | found: `test_video_timeline.py`, compiler, Vitest | U1 |
| Unit | Frame snapping | U2 | S2 | found | U2 |
| Unit | Trim bounds | U3 | S2 | found | U3 |
| Unit | Transforms | U4, R5 | S2, S4 | found (compiler) + new (measured) | U4, H5 |
| Unit | Caption timing | U5 | S2 | found | U5 |
| Unit | Animation interpolation | U6 | S2 | found for what exists; keyframes not applicable | U6 |
| Unit | Project migrations | U7 | S2 | found | U7 |
| Integration | Project save/load | §7.1, §7.2 | S5, S8 | new | A6, M3 |
| Integration | Asset references | §7.3 | S8 | found (pytest) + new (browser) | M9 |
| Integration | API validation | §6.2 | S1 | new (every pair) | B13 |
| Integration | Export job lifecycle | §7.1, §7.3 | S5, S8 | found (pytest) + new | M10, M7, M8 |
| Integration | Audio/video synchronisation | R7 | S4 | found (joins) + new (late, speed) | H7 |
| UI/accessibility | Drag, resize, selection | K11 | S6 | found (M3/M6 suites) + new | F13 |
| UI/accessibility | Keyboard operation | K2, K3, K6 | S6 | found (M6) + new (M7, pages) | F2, F3, F6 |
| UI/accessibility | Focus states | K4 | S6 | found (editor) + new (pages) | F4 |
| UI/accessibility | Accessible names | K5 | S6 | new | F5 |
| UI/accessibility | Responsive layout | K9 | S6 | new | F11 |
| UI/accessibility | Clear errors | K10 | S6 | new | F12 |
| Rendering | Preview/export parity: text and captions | R9, R10 | S4 | found (M6 position) + new | H11, H12 |
| Rendering | Fonts | R11 | S4 | found (manifest) + new (browser files) | H13 |
| Rendering | Positions | R5, R9 | S4 | new | H5, H11 |
| Rendering | Timing | R6, R9 | S4 | found + new | H6, H11 |
| Rendering | Effects | R3, R4, R9 | S4 | new | H3, H4, H11 |
| Rendering | Audio | R7, R9, R13 | S4 | found + new | H7, H11, H15 |
| Regression | Existing Video Studio | §13.2 | S7 | found (25 suites) | L1 |
| Regression | Image Studio | §11.1 | S7 | found + extended | C1, C2 |
| Regression | Upload | §13.2 | S7 | found | L4, A1 |
| Regression | Processors | §13.2, S2 | S2, S7 | found + new (`remove_silence`) | I1, I2 |
| Regression | Captions | §13.2 | S7 | found | L3 |
| Regression | Font manifests | R11 | S4 | found + new | H13 |
| Regression | Historical project compatibility | §7.2 | S8 | **new** | M1, M2, M4, M5 |
| Performance/recovery | Large media | P12 | S3 | new (needs Q16) | G12 |
| Performance/recovery | Many layers | 8-track variant | S3 | new (Q6) | G13, H1 |
| Performance/recovery | Long timelines | P1–P11 | S3 | new (M5 partial) | G1–G11 |
| Performance/recovery | Interrupted saves | §7.3 | S8 | new (browser); found (transaction) | M6 |
| Performance/recovery | Failed exports | §7.3 | S8 | found (pytest) + new | M7 |
| Performance/recovery | Restart recovery | §7.3 | S8 | found (pytest) + new (browser) | M8 |

**Critical end-to-end scenarios**

| # | Scenario | In M8? | Mapping |
|---|---|---|---|
| 1 | Landscape footage → 9:16 project → crop/reposition → **animated** captions → title/logo → music → save/reopen → export and inspect | **No: the Reels & Shorts workstream** (§3). The existing features it would use are tested anyway: the vertical preset output (H8, §10.2), narrow captions (H14), save/reopen (A6, M3) | K4 records that it is not started |
| 2 | A supported project opens in the Video Studio and stays editable; an existing Video Studio project keeps its behaviour | **Yes** | §7.2 → M1, M2, M5 |
| 3 | Narrow captions, locked tracks, language/font fallback, keyboard accessibility, existing caption regression cases | **Yes**, for the existing Video Studio | H14; U8 and K12; H13; F2–F7; L3 |

**Risks and mitigations:** §14.2, all six mapped (template incompatibility: not applicable, stated).

**Section 8 (page 29), the phase boundary:** K1 and K2 prove that no Phase 3 surface offers generation; K4 states that Phase 4 is not started; §3 states the boundary.

---

## 16. Out-of-scope items and unresolved questions

### 16.1 Not in M8

- **Reels & Shorts**, including Section 7's critical scenario 1, animated captions, titles, logos and templates.
- **Phase 4:** the AI Generator, providers, API key storage.
- **Every `PHASE3_PLAN.md` §11 item.**
- **A new desktop shell** (Q1).
- **The Quick Preview loop-seam race**, unless separately authorised.
- **A database backup feature**, unless the owner decides otherwise (Q14).
- **Refactoring** of accepted M1–M7 code.

### 16.2 Questions

The "Reviewer's recommendation" column is the independent reviewer's direction from the revision 2 and revision 3 reviews. **None of Q1–Q16 is owner-approved yet. All sixteen remain owner decisions.**

| # | Question | Reviewer's recommendation (not owner-approved) | Status |
|---|---|---|---|
| Q1 | Desktop app (brief E) | Not applicable: deliberately removed; verify no live entry points remain (E1) | Awaiting owner |
| Q2 | Old web UI (brief D) | Verify the retirement and the kept functionality (D1, D2) | Awaiting owner |
| Q3 | `remove_silence` | Fix the recorded defect and test it (I1). Scope of the fix: drop pieces that contain no speech, and merge overlapping pieces if case (d) proves defect 2. **One behaviour change to approve:** an all-silent file, which today yields a 0.15-second padding-only output, becomes a byte-identical copy of the original (no piece with speech remains, so the existing copy rule applies). **Unchanged:** the no-audio and no-silence copy paths. **Not broadened:** case (g), audio without video, is recorded only, and changed only if separately authorised | Awaiting owner |
| Q4 | ASR lock | **Updated in revisions 3 and 4:** at least `filelock==4.4.2`. The 30 pip-audit advisories need 4.3.0. The two upstream GitHub advisories, found by the manual check and not by pip-audit, need 4.4.2 (GHSA-wr33-425q-xc9r) and 4.3.3 (GHSA-fc9f-wpf7-548x). The target is confirmed by the fresh S2 automated audit and manual check. **14-day policy:** enforced against the committed baseline read from `HEAD`. A new artifact is any change of version, file or hash. There is no pre-install bypass and no future cutoff, and exceptions are exact and named (§12 step 2). 4.4.2 is compliant from 2026-12-25. **Owner to choose: (A) delay the re-lock to 2026-12-25 or later (proposed), or (B) approve a named exception for the exact 4.4.2 artifact.** Compatibility tests as in §12 step 5 | Awaiting owner |
| Q5 | `pip-audit` location | A separate, version-pinned audit environment | Awaiting owner |
| Q6 | Performance shape | M5's 1,000 + 1,000 linked items as the gate; the 8-track variant as a supplemental diagnostic (G13) | Awaiting owner |
| Q7 | The original brief | Use Section 7 and map all of it. **Done in this revision** (§15.2) | Resolved in the plan, subject to review |
| Q8 | Real footage | Generated fixtures gate; owner footage optional, local, non-gating | Awaiting owner |
| Q9 | Model Center rows | No unnecessary new rows; correct the existing metadata (K1, K3) and prove that unsupported items are not offered (K2, K5) | Awaiting owner |
| Q10 | Browser | Edge only, with the version recorded | Awaiting owner |
| Q11 | Screen reader | Optional owner NVDA check, recorded separately; keyboard and automated checks remain the gates | Awaiting owner |
| Q12 | Documentation | Correct the stale M6 history and the desktop references at closeout (L2) | Awaiting owner |

**Questions added in revision 2 (owner decisions; no reviewer recommendation yet):**

| # | Question | Proposal |
|---|---|---|
| Q13 | `Origin: null` on a state-changing request is treated as a missing Origin today (the CSRF token is then the only check). Keep it, or refuse it with 403? | Refuse it: browsers send `null` from sandboxed or opaque contexts, never from this app's own pages. Failing test first, then a one-line change in `security.py`, in its own commit in S1 |
| Q14 | Section 7 names a "backup strategy" for migrations. None exists. Add one (for example, copy `studio.db` with SQLite's backup API before a pending migration runs), or record the gap? | Record the gap in M8, and propose the backup as a separate, small, approved change. It is a new behaviour, not test work. **This plan includes no backup work.** Unless the owner decides otherwise, the gap is recorded explicitly (see below) |
| Q15 | Approve three behaviour-neutral `performance.mark()` calls in the frontend (`tl:clips-drawn`, `autosave:serialise:start`/`end`) for P1 and P8? | Yes; without them, P8's serialisation time is reported as not separated |
| Q16 | Approve the new P12 (large media) thresholds: **the peak of the sampled working set (`WorkingSetSize`, every 250 ms, Windows process API) of the `web_server.py` Python process during upload and prepare ≤ 1.5 GiB (1,536 MiB, 1,610,612,736 bytes)**. This is the server process only, not total application memory. Also: proxy seek p95 ≤ 500 ms; heap within P9; prepare time recorded only. The OS peak working set, private bytes and FFmpeg's child processes are recorded, not gated (§9.4.1) | Yes, as written, before any run |

**Q14, the backup gap, as it will be recorded** (the report, `SECURITY.md` "Known remaining risks", the §2.12 status table and checklist row M4, unless the owner decides otherwise):
- **The gap:** no backup of `studio.db` is made before a migration runs.
- **What does exist:** each migration runs in a transaction and rolls back on failure (`test_failed_migration_is_rolled_back`).
- **What is not protected:** a migration that succeeds but writes wrong data.
- **What M8 adds:** M4 shows that, on the four historical databases, the migrations to 0008 lose no row and change no owner. That is evidence for those databases only; it is not a backup.
- **What M8 does not add:** any backup behaviour.

---

## 17. Proposed implementation order and commit boundaries

| Order | Stage | Commit includes | Can run in parallel with |
|---|---|---|---|
| 1 | **S1** Security | `test_security_sweep.py`, `test_socket_origin.py`, `test_logout.py` (failing first); then fix commits: `/logout` POST; the `Origin: null` policy if Q13; the `SECURITY.md` route table | S2, S3, S4 |
| 2 | **S2** Audits, labels, `remove_silence`, unit inventory | `tools/run_audits.py`, the audit JSON (automated and manual sections apart); `tests/test_lock_asr_policy.py` (failing first), then the `tools/lock_asr.py` fix; the ASR re-lock (at least 4.4.2; on or after 2026-12-25 unless Q4 approves an exception); `test_scope_labels.py` (23 ids), then the `capabilities.py` fix; `test_remove_silence_regression.py` (failing first), then the `processors.py` fix; the unit inventory | S1, S3, S4 |
| 3 | **S3** Performance | `m8_perf.py`, the instrumentation, the results; app marks only if Q15 | S1, S2, S4 |
| 4 | **S4** Render correctness and parity | `test_render_matrix.py`, helpers, `phase3_m8_parity.py`, evidence | S1, S2, S3 |
| 5 | **S5** Whole flow | `phase3_m8_full_flow.py`, results | after S4 |
| 6 | **S8** Compatibility and recovery | `make_historical_fixtures.py`, the fixtures, `test_historical_projects.py`, `phase3_m8_recovery.py` | after S5 |
| 7 | **S6** Keyboard, accessibility, UI | `phase3_m8_keyboard_a11y.py`, results; fixes in separate commits | after S5 (can run alongside S8) |
| 8 | **S7** Regression and closeout | the Image Studio extension, `test_retired_ui.py`, the full regression, the automated audits and the manual GitHub advisory check again, the docs, the completed checklist | after all |

Each stage is pushed with its results for independent review. **M8 is accepted once, as a whole, after S7**, when every §15.1 row is proven.

---

## Change log

- **Revision 1** (`6fd7efb`): the first M8 plan, from the accepted M7 HEAD `96352a0`.
- **Revision 2** (`8bb3de7`): the corrections from the independent review of revision 1:
  - **A, security:**
    - the inventory is read from the running `app.url_map`: 89 rules and 91 rule–method pairs, plus Socket.IO (revision 1 said 84);
    - every pair is classified (§6.1);
    - `/logout` (GET, changes state) is planned as a CSRF-protected POST, failing first;
    - the missing-Origin/Referer and `Origin: null` cases are documented and tested (Q13).
  - **B, performance:**
    - Event Timing is used only for discrete events;
    - scroll, wheel zoom and drag are measured by input-to-visual-update latency with passive harness instrumentation;
    - LoAF is recorded;
    - optional app marks (Q15);
    - P1–P11 thresholds unchanged; P12 proposed (Q16).
  - **C, dependencies:** `filelock==4.3.0` (29 of the 30 advisories need it; revision 1 wrongly said 4.2.12 fixed all); regenerated with `tools/lock_asr.py`; "clean" claimed only from the new output.
  - **D, capabilities:** `text_to_video` and `image_to_image` lack `phase=4` (finding); the exact 23 ids the test inspects are listed.
  - **E, `remove_silence`:** the expected duration accounts for padding, clamping at both ends, the silences, the kept intervals and overlap merging; a second possible defect (overlap) is recorded.
  - **F, rendering:** R8 is per format kind (§10.2); `faststart` only for MP4/MOV/M4A, where the renderer sets it; parity, fonts, narrow captions and peaks added (R9–R13).
  - **G, checklist:** revision 1 had 60 rows, not 69; the K8 announcements now have their own rows (F8–F10); the Section 7 traceability is in §15.2; there are now 101 rows.
  - **H, historical compatibility and recovery:** new stage S8 (§7.2, §7.3); no schema or migration invented; the missing backup recorded (Q14).
  - **Brief Section 7 read from the PDF** (page 28) and Section 8 (page 29) respected (§3, K1, K2, K4).
  - Q1–Q12 carry the reviewer's recommendations, marked as not owner-approved.
- **Revision 3** (`94ffbf6`): the corrections from the independent review of revision 2 (`8bb3de7`), items 1–8:
  1. **Capabilities:** all 23 ids enumerated and classified in six groups (§2.10). Revision 2's groups totalled 16; the 7 missing ids (`ffmpeg`, `ffprobe`, `bg_removal`, `face_detection`, `torch`, `upscale`, `image_analysis`) are added to the test (S2) and to a new checklist row, K6. The checklist now has 102 rows.
  2. **Historical fixtures:** the fallback to the nearest milestone is removed. Each of M3 (`7f551b1`), M5 (`d035a5b`), M6 (`16fd1ea`) and M7 (`96352a0`) gets its own fixture from its own code, in its own worktree and throwaway venv built from its own `requirements.txt`. A milestone that cannot be produced is recorded as **unproven** (§7.2, X11, M1).
  3. **`remove_silence`:**
     - the existing copy-unchanged behaviour is preserved and asserted for the all-silence, no-audio and no-silence cases;
     - the padded-union formula applies only to speech-containing cases;
     - stream-duration assertions depend on the streams present;
     - FFmpeg 9.0.2 reports `silence_end` at the end of a stream (probed). So today an all-silent file gives a 0.15 s padding-only output, and after the fix it copies through the existing rule (§2.8, S2).
  4. **ASR dependency:**
     - the target is refreshed to at least `filelock==4.4.2`, for the two advisories of 2026-12-10 reported by the review. This machine's audit sources did not list them yet (§2.9);
     - finding: `tools/lock_asr.py` applies the 14-day rule only to versions that differ from the installed environment, and accepts a future cutoff;
     - the procedure now enforces the policy against the committed lock, with no pre-install and with named exceptions only (§12). 4.4.2 is compliant from 2026-12-25; the owner chooses a delay or an exception (Q4).
  5. **Routes:** `/` (302 `Location: /studio`, before the login redirect) and `/favicon.ico` (301 `Location: /static/favicon.svg`) are classified by their actual answers (§2.3, §6.1, §11.2).
  6. **`/logout` threat:** described as a SameSite=Lax top-level cross-site GET navigation. The claim that an `<img>` request carries the session cookie is withdrawn (§1, §2.3).
  7. **P12 memory:** the gated value is the peak of the sampled `WorkingSetSize` of the `web_server.py` process, read through the Windows process API. "RSS" is no longer used. Q16 and the method now name the same quantity (§9.4.1).
  8. **Narrow captions:** R12/H14 use the existing M6 wrapping behaviour; no new renderer-level wrapping feature (§3, §10.1).
  - Q1–Q16 stay visible as owner decisions. Q4 is updated. Q14's backup gap is recorded explicitly, because this plan includes no backup work.
- **Revision 4** (`c02c0ac`): the final corrections from the independent review of revision 3 (`94ffbf6`):
  1. **P12 units:** the threshold is **1.5 GiB (1,536 MiB, 1,610,612,736 bytes)**, not "1.5 GB", in §9.4, §9.4.1 and Q16. It is stated as the sampled working set of the `web_server.py` Python process only, not total application memory; FFmpeg child processes are recorded separately and not gated.
  2. **Lock-tool baseline, tamper-resistant (§12 step 2):**
     - the baseline is read with `git show HEAD:tests/fixtures/asr_lock_report.json`;
     - the tool refuses to run when the report or the lock differs from `HEAD`;
     - `baseline_commit` is recorded in the new report;
     - a new artifact is any change of version, selected file name or SHA-256;
     - exceptions match the exact artifact, and an unused exception stops the tool;
     - six failing-first tests are listed (`tests/test_lock_asr_policy.py`); revision 5 adds a seventh, and revision 6 an eighth and a ninth;
     - the root-constraint correction from revision 3 is kept.
  3. **The two 2026-12-10 GitHub advisories recorded explicitly (§2.9 (b)):**
     - **GHSA-wr33-425q-xc9r** (`SoftReadWriteLock`, affected 4.0.0–4.4.1, fixed in 4.4.2);
     - **GHSA-fc9f-wpf7-548x** (`UnixFileLock` symlink check, affected 3.20.4–4.3.2, fixed in 4.3.3);
     - both were read from the upstream repository-advisory API, and their fixes confirmed in the upstream changelog;
     - the automated pip-audit findings are kept apart from these manual findings: pip-audit did not detect them;
     - a manual upstream GitHub advisory check is added to S2 and S7 (§12), and `m8-audit.json` keeps the two sources in separate sections;
     - the minimum stays `filelock==4.4.2`.
  4. **`remove_silence`, all silence:** stated explicitly as a behaviour change, from today's 0.15 s padding-only output to a byte-identical copy of the original, in §2.8, S2 case (e), checklist I1 and Q3. The no-audio and no-silence copy paths are unchanged, and the fix is not broadened to audio without video.
  - The checklist stays at **102 rows** (no row added or removed; I1 and J4 reworded).
- **Revision 5** (`1d33250`): the clarification asked for after the review of revision 4 (`c02c0ac`):
  - **`baseline_commit` and `--check`**, §12 step 2(g): `baseline_commit` records the `HEAD` from which the baseline lock and report were read for a generation. It is kept unchanged in the generated report after commit. `--check` writes nothing, never recomputes it, and passes at the new `HEAD`. It still verifies every package's version, file name and SHA-256, checks that `baseline_commit` is a strict ancestor of the report's commit, and re-applies the age policy against the report at `baseline_commit`. A later regeneration records its own new baseline commit. A report without the field is accepted only as the exact legacy report, by its blob id.
  - **A seventh failing-first test**, §12 step 2(f) 7: a throwaway git repository; baseline commit, generate, commit, `--check` passes at the new `HEAD` and keeps `baseline_commit`; tampering with the provenance, the artifacts or the age fails; a later update records the new baseline commit.
  - Checklist J4 and risk X15 now name the provenance rule. The checklist stays at **102 rows**.
- **Revision 6** (`841b1d3`): the corrections from the review of revision 5 (`1d33250`):
  1. **The generation commit is explicit** (§12 step 2(g) point 2, step 3(iv)). Revision 5's rule, that `baseline_commit` be a strict ancestor of the report's commit, could be bypassed: a later commit that rewrote only the report's `baseline_commit` to the generation commit made the changed artifact look unchanged. Now:
     - the lock and report are committed together, in one ordinary single-parent commit whose parent is exactly `baseline_commit`;
     - `--check` requires the latest commit changing the lock and the latest changing the report to be the same commit, with exactly one parent, equal to `baseline_commit`;
     - a file changed on its own later fails `--check` until the pair is regenerated and committed together;
     - failing-first test 8 commits the review's counterexample (`C2` rewrites only the report to `baseline_commit = C1`) and its variants, and shows `--check` failing. Test 7 keeps the two generations: the second, from `C1`, records `C1` and passes after its pair is committed together.
  2. **The legacy report blob is pinned:** `LEGACY_REPORT_BLOB = 16b5c19c0396770fb47d7af66f7e751bf096b08b`, the blob of `tests/fixtures/asr_lock_report.json` at `96352a0` (confirmed on this machine). Test 9 accepts that exact report without `baseline_commit` and rejects any different report without it.
  - Checklist J4 and risk X15 reworded. The checklist stays at **102 rows**.
- **Revision 7** (this one): the S4 amendment of R3 and R4, decided by the owner on 2026-12-11 after the S4 review (Q-R3 partly approved, then completed by the distance spatial-order check; Q-R4 approved with the stricter formula):
  1. **R3** (§10.1.1): circleopen and circleclose compared with xfade's definition, with ring order and progression, instead of "≥ 8 of 10"; radial keeps "≥ 8 of 10" with an eight-sector clockwise sweep instead of centre vs. corners; zoomin keeps "≥ 8 of 10" on colour bars to a flat colour, with progress and centre-bar expansion; distance keeps "≥ 8 of 10" on a flat colour to a ramp, with progress, four-frame progression and a spatial distance-order check, plus a dissolve control. The flat-pair zoomin and distance cases stay as diagnostics. The 16 other types are unchanged.
  2. **R4** (§10.1.2): T_cb = measured neutral `colorbalance` error + 1 level, for vintage, warm, cool and the warm effect-order comparisons only; the neutral control is part of the automated evidence. The other four looks, the six limits and the order separation keep T_plan.
  - Checklist H3 and H4 reworded. The checklist stays at **102 rows**.
- **Revision 7 correction** (documentation only, after the review of the S4 gate on 2026-12-11): §10.1.1 distance. The sentence that a dissolve cannot bring a far-half block within 8 levels of B was removed (the dissolve control measures 0.07 at frame 9). The text now states that a near-B block alone does not prove a distance-threshold switch, that the distance transition is identified by checks 4a, 4b and 4c together, and the directions (D increases from left to right; the switched front expands from the right edge towards the left, from larger to smaller distance). Check 5 now states each control's expected result per check (`dissolve` fails 4a; `fade` passes 4a and fails 4b and 4c). The two-partial-frame margin of 4c is disclosed. Criteria, thresholds and measured values are unchanged.
- **Revision 7 evidence-reference correction** (documentation only, after the independent review of the S4 gate on 2026-12-12): §10.1.1 distance, "Measured" line. The evidence reference was changed from `8260c98` to `76003e6`. The evidence JSON at `8260c98` holds the earlier flat-pair diagnostic (5 of 10 frames); the flat-to-ramp measurements quoted on that line (8 of 10 frames) come from the evidence run at `76003e6` (JSON committed in `e3efb36`). Implementation, tests, criteria, thresholds and measured values are unchanged.
