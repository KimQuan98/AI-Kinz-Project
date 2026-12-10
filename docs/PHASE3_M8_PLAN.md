# Phase 3 / M8: Integration and Testing — implementation plan and test strategy

Status: **revision 2, for review. Planning only: M8 implementation is NOT authorised.**

- **Basis:** M7 was formally accepted by the owner after the independent review of `96352a0` (accepted HEAD `96352a0829480ffead3aff02734e92a660853cda`, branch `phase3/video-studio`). This plan is on branch `m8/plan`, made from that commit. Revision 1 is `6fd7efb`.
- **Authority, in this order:**
  1. `PHASE3_PLAN.md` §10, the M8 row and the release gates approved after M3;
  2. **Section 7 of the original implementation brief**, `AI_Kinz_Studio_Claude_Implementation_Brief_v3_Reels_Shorts.pdf`, page 28 ("Testing, release gates and product boundaries"), and Section 8, page 29 (the Phase 3 / Phase 4 boundary). Every applicable Section 7 requirement is traced in §15.2;
  3. the owner's M8 planning brief of 2026-12-10 (items A–K) and the Revision 2 review (items A–H).
  Where these differ from the repository (the old UI and the desktop app were removed on 2026-12-03), the plan says so and asks (§16).
- **What this commit changes:** this document, and the M8 status lines in `PHASE3_PLAN.md` and `PHASE3_REPORT.md`, which now name revision 2. **No application code, test or dependency is changed. Nothing was installed.**
- **Implementation** starts only after this plan is independently reviewed and formally approved by the owner. Reels & Shorts and Phase 4 stay outside M8.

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
3. **`/logout` is a GET request that changes the authentication state.** Any page can sign the user out with a link or an image tag (§2.3).
4. **`Origin: null` is treated like a missing Origin**, and a request with neither Origin nor Referer passes the same-origin check; the CSRF token is then the only barrier. That intended behaviour is not documented or tested (§2.3).
5. **The 4-hour / 2,000-clip gate has not been measured as required** (§2.5).
6. **Render correctness is measured for 1 of 21 transition types and 1 of 7 looks.** Output checks are not split by format kind (§2.6).
7. **Historical project compatibility is tested at the database level only.** No test opens a sequence saved by an earlier milestone, edits it, saves and renders it (§2.11).
8. **No database backup is made before a migration**, although Section 7 names a "backup strategy" as a mitigation (§2.11).
9. **The accessibility scan stops at M6** (§2.7).
10. **The `remove_silence` regression test, an approved release gate, does not exist.** The function also has a second possible defect: overlapping pieces when the padding is large (§2.8).
11. **`pip-audit` finds 30 advisories in `filelock` 4.2.11.** Only **one is fixed in 4.2.12; 29 need 4.3.0** (§2.9). Revision 1 said 4.2.12 fixed all of them; that was wrong.
12. **Capability metadata:** `text_to_video` and `image_to_image` are Phase 4 items without `phase=4`, and the `subtitles` row is out of date (§2.10).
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
| Application routes | 6 | `/`, `/favicon.ico`, `/studio`, `/studio/<path:subpath>`, `/studio-assets/fonts/<name>`, and Flask's `/static/<path:filename>` |
| **Total** | **89 rules** | **91 rule–method pairs**: GET 48, POST 32, DELETE 6, PATCH 3, PUT 2 |
| Outside the URL map | — | The Socket.IO endpoint `/socket.io/`, served by Flask-SocketIO's middleware, with one connect handler (`studio_api/sockets.py`): signed-in users only, each in its own room `user:<id>` |

Revision 1 reported "84 routes". That subtotal left out the four auth rules and the static route, and it was not read from `url_map`.

**`/logout` (finding).** In `auth.py`, `@auth_bp.route("/logout")` accepts GET only, is `@login_required`, and calls `logout_user()`. It changes the authentication state on a GET. The frontend reaches it through plain links (`AppShell.tsx` menu item "Sign out", `SettingsPage.tsx` "Sign out" button). Session cookies are `SameSite=Lax`, which still sends them on a top-level cross-site GET navigation. So any website can sign the user out, by sending them a link, or a redirect, to `/logout`. Impact: forced sign-out (nuisance and denial of service), with no data loss. **No test covers `/logout`.**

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
- **Defect 1 (recorded since M2, `PHASE3_REPORT.md`):**
  - **At the start:** a file that starts with silence gives `silence_start = 0`. The first piece is then `[0, p]`, a padding-only piece.
  - **At the end:** a file that ends in silence can produce a padding-only or silence-only last piece. It depends on whether FFmpeg reports a `silence_end` at the end of the stream: unmatched starts are dropped by `zip`.
- **Possible defect 2 (found while planning, unproven):** when `2p` is larger than a detected silence (for example `p = 0.4` with `min_duration = 0.5`), consecutive pieces overlap. `concat` then plays the overlapping audio twice. The test in §4 S2 measures this rather than assuming it.
- **No test calls `remove_silence`.** Since `c99ef68` it also has **no caller**: the old UI and the desktop app, its only users, are gone. `detect_silence` was fixed in M2 and is tested.

### 2.9 Dependency audits (found, run on 2026-12-10)

| Audit | Result |
|---|---|
| `npm audit` (frontend, 128 packages) | **0 vulnerabilities** |
| `pip-audit 2.10.1`, run from a separate venv against the project's `.venv` site-packages (91 packages: core, ASR and dev) | **30 advisories, all in `filelock 4.2.11`**: **CVE-2026-144405** (GHSA-386w-3w6q-9c53) is fixed in **4.2.12**; the other **29** (CVE-2026-144333, -144334, -144335, -144336, -144338, -144339, -144340, -144342, -144349, -144350, -144351, -144352, -144353, -144381 … -144389, -144391 … -144395, -144403, -144404) are fixed in **4.3.0**. Each id and its GHSA alias are in the run output |
| `requirements-ai.txt` (optional, **not installed**) | **Not audited** (an installed-package audit cannot see it) |

- **Where `filelock` comes from:** it is pinned by hash in `requirements-asr.lock.txt` (`filelock==4.2.11`), pulled in by `huggingface_hub`, which declares `filelock>=3.10.0`. 4.3.0 satisfies that declared range. PyPI lists 4.3.0 through 4.4.2 (`pip index versions`, read-only).
- **How the lock is made:** `tools/lock_asr.py` holds every installed package at its installed version (a `pip freeze` constraints file). It also applies a 14-day rule against `RELEASE_CUTOFF` (2026-12-02). An upgrade is therefore an **explicit regeneration** with a new pin and a new cutoff; it never happens by drift.
- **Advisory text (from the run output):** the advisories concern lock files and directories that another local account can reach (shared or group-writable lock directories, permission inheritance, and Windows access to lock files). The fix versions are in the run output.

### 2.10 Scope labels and capability metadata (found)

`GET /api/v2/capabilities` on this machine returns 23 records. The phase metadata:

| Id | Status here | `phase` | Finding |
|---|---|---|---|
| `sd` | missing (runtime-dependent) | 4 | correct |
| `cogvideox` | missing (runtime-dependent) | 4 | correct |
| `ken_burns` | not_implemented | 4 | correct |
| `dalle3` | disabled | 4 | correct |
| `kling` | disabled | 4 | correct |
| `text_to_video` | not_implemented | **None** | **missing `phase=4`** |
| `image_to_image` | not_implemented | **None** | **missing `phase=4`** |
| `subtitles` | not_implemented | 3 | **out of date**: "Exporting a video … arrives in M7". M7 shipped caption burn-in |
| `text_detection`, `text_removal`, `object_removal`, `generative_fill`, `bg_generation` | not_implemented | None | correct: image features not built, not phase-bound |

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
| Dependency audits | npm clean; **pip: 30 advisories open** (`filelock`; 4.3.0 needed) | §2.9 |
| Scope labels | **2 missing phase tags, 1 out-of-date label**, no test | §2.10 |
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
- caption wrapping in a narrow (9:16) frame (H14).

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
  - `requirements-asr.lock.txt` and `tests/fixtures/asr_lock_report.json`, regenerated by `tools/lock_asr.py` with `filelock==4.3.0` pinned explicitly and a new `RELEASE_CUTOFF` (Q4). The script's 14-day rule must hold for 4.3.0: its upload date is checked by the tool, not assumed;
  - the venv's `filelock` installed at 4.3.0, the version the lock records;
  - a separate, version-pinned audit environment (Q5) and new `tools/run_audits.py`, writing `docs/audits/m8-audit.json`;
  - `studio_api/capabilities.py`:
    - `text_to_video` and `image_to_image` get `phase=4`;
    - `subtitles` gets a current status (`available` or `missing` from the real libass check) and M7 wording;
  - new `tests/test_scope_labels.py`;
  - new `tests/test_remove_silence_regression.py`, and `processors.py` (the fix, in a separate commit after the failing test, Q3);
  - the unit inventory table in the report, with new unit tests only where the inventory finds a gap.
- **Depends on:** nothing.
- **Tests:**
  - **The ASR lock:** `test_asr_lock.py` passes against the regenerated report. `pip check` is clean. The 52 transcription tests and the ASR smoke tests pass. Every other package whose version moves is listed.
  - **`test_scope_labels.py` (exact ids):**
    - **Phase 4:** `sd`, `cogvideox`, `ken_burns`, `dalle3`, `kling`, `text_to_video`, `image_to_image` must have `phase == 4`. `ken_burns`, `text_to_video` and `image_to_image` must be `not_implemented`; `dalle3` and `kling` must be `disabled`. `sd` and `cogvideox` may be `available` or `missing` (runtime), and a frontend scan proves no enabled Studio control starts generation (the Generator page's prompt and Generate stay disabled).
    - **Image features not built:** `text_detection`, `text_removal`, `object_removal`, `generative_fill`, `bg_generation` must be `not_implemented`, and no enabled control offers them.
    - **Phase 3:** `subtitles` must be `available` or `missing`, matching the libass probe, and its detail must not say "arrives in M7". `captions`, `transcription` and `video_analysis` must not be `not_implemented`.
    - **Completeness:** the set of ids equals the 23 above, so a new capability without a classification fails.
    - **§11 items:** no enabled control offers any of them (a Vitest source scan, plus a browser scan of the Video Studio's menus and inspectors).
  - **`remove_silence`** (generated clips: a 1 kHz tone at −12 dBFS with frame-numbered video, digital silence between; a 30 fps video track):
    - **Expected output:**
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
      - (e) all silence;
      - (f) no audio stream (copied unchanged).
    - **Checks:**
      - the output's video and audio durations each equal `E` within `n_pieces` frames, plus one AAC frame (1024 samples);
      - `silencedetect` on the output finds no silence longer than `2p` + 1 frame inside it, and none longer than `p` + 1 frame at its start or end (no padding-only piece);
      - the frame numbers in the output are increasing, and each kept source frame appears once (no duplicated overlap);
      - (e) and (f) behave as the function documents.
    - **Recording:** FFmpeg's exact `silence_start`/`silence_end` lines are recorded for each case, so the end-of-stream behaviour is evidence, not assumption.
  - **Unit inventory (U1–U8):** each Section 7 unit item is mapped to named tests, and a gap gets a new test (§15.2).
- **Acceptance:** I1, J1–J4, K1–K3, K5, U1–U8 (U8 completed by S6's K12 browser check).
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
  - new `tools/make_historical_fixtures.py`: runs the accepted M3, M5, M6 and M7 HEADs in temporary git worktrees, drives their own APIs to save sequences, and copies out each database and media folder;
  - `tests/fixtures/historical/` (generated media only, small);
  - new `tests/test_historical_projects.py`;
  - new `tests/e2e/phase3_m8_recovery.py`.
- **Depends on:** S5 (the flow's helpers).
- **Acceptance:** M1–M10.
- **Regression risk:** none for the app. A compatibility failure is a defect (§4.0). **No schema or migration is added to make a test pass.**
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
| Authentication | `public` (`/login`, `/register`, `/forgot-password`, `/static/*`, `/studio-assets/fonts/*`, `/favicon.ico`), `login-page` (redirect to `/login`: `/`, `/studio`, `/studio/*`), `login-api` (401 JSON: `/api/v2/*`), `login-action` (`/logout`) |
| Behaviour | `safe` (GET, no state change) or `state-changing` (every POST/PUT/PATCH/DELETE, and **no GET**; the sweep asserts that a GET leaves the database and files unchanged) |
| CSRF | required on every state-changing pair, **including** `/login` and `/register` (Flask-WTF on the forms) and the new POST `/logout` |
| Origin/Referer policy | every state-changing pair: a foreign Origin → 403; with no Origin, a foreign Referer → 403; with neither header → allowed only with a valid CSRF token (the documented intended behaviour); `Origin: null` → Q13 |
| Owner/resource isolation | the id kinds the rule takes: project, media, sequence, plan, version, job, preview key, track and format, revision, model name, font name; the expected answer for another user's id is 404 |
| Files and path containment | `none`, `owner-file` (media, derivatives, previews, captions export), `shared-file` (fonts, static, SPA assets) |
| Anonymous answer | 401 JSON (API), 302 to `/login` (pages), 200 (public) |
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

- **Fixture production:** `tools/make_historical_fixtures.py` checks out the accepted HEAD of M3, M5, M6 and M7 (the commits recorded in `PHASE3_REPORT.md`) into temporary git worktrees and starts each one's own server. Through that version's own API, it:
  - creates a project;
  - uploads generated media;
  - saves a sequence that uses the features of that milestone (M3: transitions and links; M5: an applied cut plan; M6: captions, loops, ducking; M7: looks, position, a render);
  - leaves several revisions.
  It then copies out the database and the media folder. Today's code is never used to write these fixtures. The tool and its output are committed; the fixtures are small, generated media only.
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
| **P12 (new, for approval)** | Large media (§9.1) | Upload and prepare: the server's peak working set (sampled every 250 ms from outside the process through the Windows process API via `ctypes`, because `psutil` is not installed and no dependency is added) and the time recorded; open in a sequence and scrub: seek latency (the `seeked` event after `currentTime` is set) on the proxy; the browser heap after opening | server peak RSS ≤ 1.5 GB during prepare; seek p95 ≤ 500 ms; heap within P9; the prepare time is **recorded, not gated** (machine-dependent) |

The P1–P11 thresholds are **unchanged**; only their measurement method is corrected. No threshold is changed without a measured technical reason, approved before the benchmark (§4.0). **P12 is new** and needs approval with this revision (Q16).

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
| R3 | Transitions, every type | Each of the 21 `TRANSITIONS`, 10 frames, between two flat colours | Pure A before and pure B after; ≥ 8 of 10 frames differ from both; frame count unchanged; direction-sensitive measures for wipes and slides, centre vs. corners for circles and radial |
| R4 | Looks and effects | Each of the 7 `LOOKS` on colour bars; brightness, contrast and saturation at their limits; two effects in both orders | Each look's signature matches `processors.color_filter` on the same frame, within a tolerance set from that reference run; effect order follows the document |
| R5 | Transform, crop, position | A marker scaled 0.5 at (0.25, 0.75), rotated 90 and 180, cropped | Centre within 2 px, size within 2 px, orientation correct |
| R6 | Frame accuracy | A 4-hour sparse sequence, a range near the end | Exact frame numbers at 3:59:50 |
| R7 | A/V sync | Flash and beep at the start, middle and end; after a 1.5× speed change | ≤ 1 frame |
| R8 | Output integrity | **Per format kind, §10.2** | §10.2 |
| R9 | Preview/export parity | One range containing a caption (bold, positioned), a look, a transform, a transition and two audio clips, rendered as the rendered preview and as an MP4 export | The decoded frames are equal within the encoder tolerance (PSNR ≥ 45 dB per frame; the preview encoder differs); the caption bounding box is within 2 px; the audio samples correlate ≥ 0.999 with the same offset. Quick preview is **not** claimed (Partial by design) |
| R10 | Caption parity in the browser | `phase3_m6_caption_position` re-run, plus the text-box comparison at three preview sizes | As in M6 |
| R11 | Fonts | The browser loads the caption fonts from `/studio-assets/fonts/`: the files it receives have the manifest SHA-256 (fetched and hashed in the page); the families in `document.fonts` equal the manifest's; the burn-in uses the same files (`test_caption_fonts.py`); a cue with characters outside the style font is rendered with the fallback chain in both the overlay (a visible glyph, not tofu, by pixel check) and the burn-in | All equal |
| R12 | Narrow captions | A 1080 × 1920 sequence (the existing vertical preset) with a long cue | The wrapped text stays inside the safe margins in the overlay and the burn-in (measured boxes); the line count is the same in both |
| R13 | Audio levels and clipping | A loud mix (3 clips at +6 dB) through the existing limiter | The true peak ≤ the limiter ceiling (as `test_audiograph.py`), in the WAV and in each lossy format's decode; loudness as set |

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
| Every old route answers 404 (the full list from `c99ef68`) | `/` → `/studio` (anonymous → `/login`) |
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

**Acceptance:** 0 advisories, or **each remaining advisory as its own row** in the report, with:
- the id and its aliases;
- the severity, as given by the advisory ("not rated" where none is given, not guessed);
- the package, the installed version and the fixed version;
- whether the code path is reachable here, and its impact;
- the mitigation;
- the decision: upgrade, accept with a reason, or remove.

No advisory is suppressed with an ignore flag without its row. Audits are re-run at S7, and the S7 result is the one judged.

**The `filelock` remediation (proposed):**
1. **The target is `filelock==4.3.0`**, the lowest version that the advisory data marks as fixing all 30 (one fixed in 4.2.12, 29 in 4.3.0). Newer versions (4.3.x, 4.4.x) exist; 4.3.0 is proposed as the reviewed minimum. If the fresh audit at S2 reports an advisory against 4.3.0 itself, the lowest version that clears it is proposed instead, with its own row.
2. **Compatibility:** `huggingface_hub` declares `filelock>=3.10.0`. `pip check` after the change, `test_asr_lock.py`, the ASR smoke tests and the 52 transcription tests must pass.
3. **Regeneration by the project's own process:** install `filelock==4.3.0` into the venv, add the explicit pin to `tools/lock_asr.py`'s inputs, and set a new `RELEASE_CUTOFF` that satisfies the script's 14-day rule. If 4.3.0 is younger than 14 days at that time, the tool stops and the owner is asked. Then run `tools/lock_asr.py`, and commit `requirements-asr.lock.txt` and `tests/fixtures/asr_lock_report.json`. Every version that moves is listed.
4. **Fresh audit:** all four audits are re-run after the re-lock. **The audit is reported clean only if that output shows 0.** Otherwise each remaining advisory gets its row.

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
- **The audits once more.**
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
| X4 | New advisories between stages, or against 4.3.0 | Audits at S2 and S7; the S7 result is judged; each advisory gets its row |
| X5 | Flaky browser timing | Medians of 3; the flow 3 times; known timing checks re-run |
| X6 | The matrices slow pytest | 320 × 180, 10 frames; measured; split if over 2 minutes |
| X7 | Headed runs depend on the display and the load | Recorded environment; same machine; headless also recorded |
| X8 | Real footage differs from fixtures | Optional owner clip, local, non-gating (Q8) |
| X9 | Scope creep | §3 boundaries; each stage lists its files |
| X10 | The `/logout` change breaks sign-out in a flow | Failing test first; the M1 flow, `capture_screens` and the keyboard suites re-run |
| X11 | Historical fixtures need old milestones' environments (old dependencies) | Worktrees use the current venv. If an old HEAD cannot run on it, that milestone is reported and the nearest one that runs is used. Fixtures are made once and committed |
| X12 | Instrumentation changes what it measures | Harness-side observers are passive; their overhead is measured with an empty run and reported; app marks only with Q15 |
| X13 | Kill-and-restart tests leave stray processes or ports | Each test owns its data folder and port; teardown kills the process tree; port checks before and after |
| X14 | `filelock` 4.3.0 fails the 14-day rule or a compatibility test | The tool stops; the owner is asked; the advisory rows stay open, documented |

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

Revision 1 had **60 rows**; revision 1's report said 69, which was wrong (the extra 9 were §8's K1–K9). Revision 2 has **101 rows** (counted below). Each row is one requirement, and its evidence must prove all of that row.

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
| H3 | R3 all 21 transitions | same | S4 |
| H4 | R4 all 7 looks and effect order | same | S4 |
| H5 | R5 transform, crop, position | same | S4 |
| H6 | R6 frame accuracy late in 4 h | same | S4 |
| H7 | R7 A/V sync | same | S4 |
| H8 | R8 video formats (4): §10.2 video column | format matrix | S4 |
| H9 | R8 audio-only formats (3): §10.2 audio column | format matrix | S4 |
| H10 | R8 GIF: §10.2 GIF column | format matrix | S4 |
| H11 | R9 rendered preview / export parity | parity test | S4 |
| H12 | R10 caption overlay / burn-in parity | `phase3_m6_caption_position` + text-box check | S4 |
| H13 | R11 fonts: the same files in browser and backend; fallback agrees | `test_caption_fonts.py` + `phase3_m8_parity` | S4 |
| H14 | R12 narrow (vertical) caption wrapping | parity test | S4 |
| H15 | R13 audio peaks and loudness | render test | S4 |
| I1 | `remove_silence`: the expected duration (padding, clamping, merge), no padding-only piece, no duplicated overlap; failing first, then fixed | `test_remove_silence_regression.py`; the fix commit | S2 |
| I2 | Processor regression unchanged | `test_processors_regression.py`, `test_processors_m1_fixes.py`, `test_phase1_closeout.py` | S7 |
| J1 | `npm audit` clean, or each advisory its own documented row | `docs/audits/m8-audit.json`, report | S2, S7 |
| J2 | `pip-audit` of installed packages clean, or each advisory documented | same | S2, S7 |
| J3 | `pip-audit` of `requirements-ai.txt` recorded, with each advisory documented | same | S2, S7 |
| J4 | `pip-audit` of the ASR lock after the `filelock` 4.3.0 re-lock: clean, or each advisory documented | same; the regenerated lock and report | S2, S7 |
| K1 | The 7 Phase 4 ids (`sd`, `cogvideox`, `ken_burns`, `dalle3`, `kling`, `text_to_video`, `image_to_image`) carry `phase=4` with the stated statuses; no Studio control generates | `test_scope_labels.py` | S2 |
| K2 | The §11 items are offered by no control | `test_scope_labels.py` + the browser scan | S2 |
| K3 | `subtitles` is current (matches libass; no "arrives in M7") | `test_scope_labels.py` | S2 |
| K4 | Reels & Shorts and Phase 4 not started | report statement; no code under their names | S7 |
| K5 | The 5 image ids not built (`text_detection`, `text_removal`, `object_removal`, `generative_fill`, `bg_generation`) stay `not_implemented` and are not offered; the id set is complete (23) | `test_scope_labels.py` | S2 |
| L1 | Full regression green at the closeout | §13.2 results | S7 |
| L2 | Report, ARCHITECTURE, SECURITY, PLAN and screenshots updated | the closeout commit | S7 |
| L3 | The caption regression suites pass (named in §13.2) | results | S7 |
| L4 | The upload regression suites pass | results | S7 |
| M1 | A project saved by each accepted earlier milestone (M3, M5, M6, M7) opens after migration with no row lost | `test_historical_projects.py` (§7.2 items 1–3) | S8 |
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

Count: A 9 + B 13 + C 2 + D 2 + E 1 + F 13 + G 13 + H 15 + I 2 + J 4 + K 5 + L 4 + M 10 + U 8 = **101**.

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

The "Reviewer's recommendation" column is the independent reviewer's direction from the revision 2 review. **None of these is owner-approved yet.**

| # | Question | Reviewer's recommendation (not owner-approved) | Status |
|---|---|---|---|
| Q1 | Desktop app (brief E) | Not applicable: deliberately removed; verify no live entry points remain (E1) | Awaiting owner |
| Q2 | Old web UI (brief D) | Verify the retirement and the kept functionality (D1, D2) | Awaiting owner |
| Q3 | `remove_silence` | Fix the recorded defect and test it (I1) | Awaiting owner |
| Q4 | ASR lock | `filelock==4.3.0`, subject to a fresh audit and the compatibility tests (§12) | Awaiting owner |
| Q5 | `pip-audit` location | A separate, version-pinned audit environment | Awaiting owner |
| Q6 | Performance shape | M5's 1,000 + 1,000 linked items as the gate; the 8-track variant as a supplemental diagnostic (G13) | Awaiting owner |
| Q7 | The original brief | Use Section 7 and map all of it. **Done in this revision** (§15.2) | Resolved in the plan, subject to review |
| Q8 | Real footage | Generated fixtures gate; owner footage optional, local, non-gating | Awaiting owner |
| Q9 | Model Center rows | No unnecessary new rows; correct the existing metadata (K1, K3) and prove that unsupported items are not offered (K2, K5) | Awaiting owner |
| Q10 | Browser | Edge only, with the version recorded | Awaiting owner |
| Q11 | Screen reader | Optional owner NVDA check, recorded separately; keyboard and automated checks remain the gates | Awaiting owner |
| Q12 | Documentation | Correct the stale M6 history and the desktop references at closeout (L2) | Awaiting owner |

**New questions that need the owner (no reviewer recommendation yet):**

| # | Question | Proposal |
|---|---|---|
| Q13 | `Origin: null` on a state-changing request is treated as a missing Origin today (the CSRF token is then the only check). Keep it, or refuse it with 403? | Refuse it: browsers send `null` from sandboxed or opaque contexts, never from this app's own pages. Failing test first, then a one-line change in `security.py`, in its own commit in S1 |
| Q14 | Section 7 names a "backup strategy" for migrations. None exists. Add one (for example, copy `studio.db` with SQLite's backup API before a pending migration runs), or record the gap? | Record the gap in M8, and propose the backup as a separate, small, approved change. It is a new behaviour, not test work |
| Q15 | Approve three behaviour-neutral `performance.mark()` calls in the frontend (`tl:clips-drawn`, `autosave:serialise:start`/`end`) for P1 and P8? | Yes; without them, P8's serialisation time is reported as not separated |
| Q16 | Approve the new P12 (large media) thresholds: server peak RSS ≤ 1.5 GB during prepare, proxy seek p95 ≤ 500 ms, heap within P9, prepare time recorded only? | Yes, as written, before any run |

---

## 17. Proposed implementation order and commit boundaries

| Order | Stage | Commit includes | Can run in parallel with |
|---|---|---|---|
| 1 | **S1** Security | `test_security_sweep.py`, `test_socket_origin.py`, `test_logout.py` (failing first); then fix commits: `/logout` POST; the `Origin: null` policy if Q13; the `SECURITY.md` route table | S2, S3, S4 |
| 2 | **S2** Audits, labels, `remove_silence`, unit inventory | `tools/run_audits.py`, the audit JSON; the ASR re-lock (4.3.0); `test_scope_labels.py`, then the `capabilities.py` fix; `test_remove_silence_regression.py` (failing first), then the `processors.py` fix; the unit inventory | S1, S3, S4 |
| 3 | **S3** Performance | `m8_perf.py`, the instrumentation, the results; app marks only if Q15 | S1, S2, S4 |
| 4 | **S4** Render correctness and parity | `test_render_matrix.py`, helpers, `phase3_m8_parity.py`, evidence | S1, S2, S3 |
| 5 | **S5** Whole flow | `phase3_m8_full_flow.py`, results | after S4 |
| 6 | **S8** Compatibility and recovery | `make_historical_fixtures.py`, the fixtures, `test_historical_projects.py`, `phase3_m8_recovery.py` | after S5 |
| 7 | **S6** Keyboard, accessibility, UI | `phase3_m8_keyboard_a11y.py`, results; fixes in separate commits | after S5 (can run alongside S8) |
| 8 | **S7** Regression and closeout | the Image Studio extension, `test_retired_ui.py`, the full regression, the audits again, the docs, the completed checklist | after all |

Each stage is pushed with its results for independent review. **M8 is accepted once, as a whole, after S7**, when every §15.1 row is proven.

---

## Change log

- **Revision 1** (`6fd7efb`): the first M8 plan, from the accepted M7 HEAD `96352a0`.
- **Revision 2** (this one): the corrections from the independent review of revision 1:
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
