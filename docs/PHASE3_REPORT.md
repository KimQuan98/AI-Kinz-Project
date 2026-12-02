# AI Kinz Studio 2.0: Phase 3 Report (AI Video Studio)

A living report: each milestone adds its section with the results that were actually measured.

| | |
|---|---|
| Branch | `phase3/video-studio` |
| Plan | `docs/PHASE3_PLAN.md`, approved in principle with amendments A1–A6 and decisions D1–D6 |
| Machine | Windows 11, Python 3.12, 16 CPU threads, no GPU work, no PyTorch, FFmpeg 9.0.2 (imageio-ffmpeg) |
| Status words | **Implemented** = works end to end and is tested. **Partial** = works with a stated limit. **Unavailable** = code exists but a dependency is missing here. **Not implemented** = not built yet, and the app says so. **Untested** = not verified. |

## Milestone status

| # | Milestone | State |
|---|---|---|
| M1 | Architecture and workflow foundation | **Done** (this section) |
| M2 | Video upload and preview | Not started |
| M3 | Persistent multi-track timeline (editing) | Not started |
| M4 | Video analysis | Not started |
| M5 | AI-assisted editing | Not started |
| M6 | Captions and audio editing | Not started |
| M7 | Rendering and export | Not started |
| M8 | Integration and testing | Not started |

## Feature status (updated every milestone)

| Feature | Status |
|---|---|
| Sequences: create, list, open, rename, duplicate, delete | **Implemented** (M1) |
| Timeline schema v1: strict validation and normalisation, exact frame maths | **Implemented** (M1) |
| Saving: autosave (1.5 s), manual save (Ctrl+S, button), saved/unsaved indicator | **Implemented** (M1). The last save when a tab closes is best-effort by design. |
| Upload progress (both studios): real bytes sent, %, speed, time left, then a "Checking the file…" step; Cancel | **Implemented** (after M1, user request). Checked in Edge with the upload throttled to 4 MB/s: `tests/e2e/upload_progress_check.py`, 6/6 checks (a 30 MB file, cancelled part-way leaves nothing on the server). The checking step has no percentage because the server does not report one. |
| Delete files and projects (both studios): **Remove** (hidden, file kept, listed under "Removed files" with Restore) or **Delete permanently** (file and its edited versions deleted from disk, space freed shown); project delete with an option to delete all its files | **Implemented** (after M1, user request). Migration 0004 adds `purged_at`; rows are kept so jobs, revisions and versions stay consistent. Permanent delete is refused while a live sequence or a queued/running job uses the file (or any of its versions), never crosses owners or projects, and needs CSRF. A file Windows keeps locked is deleted at the next start-up. `tests/test_permanent_delete.py` (11 tests); `tests/e2e/delete_flow_check.py` 8/8 in Edge (screenshots 10–14). Limitation: a soft-deleted sequence's history may still name a purged file; such a sequence cannot be restored anyway. |
| Permanent-delete safety fixes (review A–F) | **Implemented.** (A) project purge checks queued/running jobs inside its own BEGIN IMMEDIATE transaction; (B) upload validates and hashes the file in scratch outside the lock, then in one transaction re-checks the project, moves the file in and inserts the row, and removes the moved file if anything fails; (C) `create_job` re-checks inside its transaction that the project is live and every input is the owner's, live (not removed or purged) and in the job's project (409); (D) sequence create/save re-check project and media inside the save transaction, so a removed or purged item can never be (re)introduced (422; an item the sequence already uses may still be soft-removed, as before); (E) derivative files are resolved inside the project of the media they belong to, never just the owner's folder; (F) freed space is the bytes actually removed from disk (project purge measures the folder). `tests/test_delete_races.py` (13): each race injects the concurrent delete from a second connection after the API's early check. Limitation: a derivative file that was locked during a purge loses its row; the M2 orphaned-derivative sweep removes such files. |
| Revision conflicts between tabs (409, dialog: load theirs, keep mine, save mine as a copy) | **Implemented** (M1) |
| Revision history and restore | **Implemented** (M1) |
| Timeline panel: ruler, playhead, tracks, clips, captions, zoom, resizing, track mute/solo/lock/hide | **Implemented** for display and track toggles (M1) |
| Adding, moving, trimming and splitting clips; undo/redo; snapping | **Not implemented** (M3) |
| Quick preview of the timeline | **Not implemented** (M3). The viewer plays the selected source file and says so. |
| Rendered preview | **Not implemented** (M7). The tab says so. |
| Proxies, filmstrips, waveforms | **Not implemented** (M2). The storage and runner support for them is built. |
| Video analysis, Auto Edit, captions, audio tools, rendering, export | **Not implemented** (M4–M7). Each tab says so. |
| Speech-to-text | **Unavailable** until faster-whisper and a model are installed (D1, M6) |
| Generative video | Not part of Phase 3, and not shown anywhere |

---

## M1: Architecture and workflow foundation

### What was built

1. **Migration `0003_video_studio.sql`** (additive). It adds these tables:
   - `sequences`, `sequence_revisions` and `sequence_media`
   - `media_derivatives`, `video_analyses`, `transcripts` and `renders`
   - the column `jobs.result_json`

   Integrity is enforced in the database itself:
   - composite `(id, owner_user_id)` foreign keys everywhere, including `sequence_media` to **both** the sequence and the media item (amendment A5)
   - `renders` must reference a stored revision
   - triggers make revisions immutable, and pinned revisions can never be unpinned or deleted
2. **Timeline schema v1** (`studio_api/video/timeline.py`) and **frame maths** (`video/timebase.py`), exactly as in plan §3 and §4.2.1:
   - closed schema with typed, range-checked values and allow-listed names
   - clips may not overlap, checked on the frame grid; transitions follow the A1 rules (touching clips, `L`/`R` split, length limits, `handle_short` warnings)
   - link groups, captions, markers, master settings and size limits
   - the normalised document is returned to the browser
3. **Persistence** (`video/sequences.py`):
   - each save is one transaction: revision check, document, immutable revision row, and `sequence_media`
   - a stale base revision gets 409 and writes nothing
   - autosave history is coalesced (one per 2 minutes) and capped at 50
   - pinned revisions are never pruned
4. **Sequence API** (`studio_api/video_api.py`):
   - list, create (with format settings), read (with media facts), save
   - rename, delete (soft), duplicate
   - revision list and read, restore
   - `studio:sequence` Socket.IO event to the owner's room
5. **Runner** (amendment A4, D4), still one queue:
   - two lanes on one instance lock and one jobs table
   - per-lane CPU budgets and per-job time limits with a watchdog
   - a real FFmpeg deadline in `run_ffmpeg`
   - fair claiming between users and a limit of 50 waiting jobs per owner (429)
   - data-only jobs and derivative outputs
   - existing image jobs are unchanged and run in the heavy lane, one at a time as before
6. **Job registration:** `studio_api/video/jobs.py` is wired in. It registers **no** video job types yet; each is added with the milestone that implements it.
7. **Video Studio page** (amendment A6), in the Image Studio's visual language:
   - **Left:** project selector, sequence list and media bin.
   - **Centre:** viewer, with clearly separate **Quick preview** and **Rendered preview** tabs.
   - **Right:** AI Assistant with an Inspector (sequence settings, warnings, history with restore).
   - **Bottom:** a full-width timeline panel you can **resize** (drag or arrow keys; it remembers its size and never shrinks below 3 tracks). It has a ruler, playhead, track headers with mute/solo/lock/hide, clips and caption cues.
   - Saving uses autosave, Ctrl+S, the status indicator, the conflict dialog and live notices from other tabs.
8. **Legacy fixes** (D6, M1 items only):
   - **Old editor export and merge:** every FFmpeg call now goes through `processors._run` under `legacy-export:<owner>`, so **Stop** ends them, and only that owner's. Their scratch files go to a private temp folder, not the user's upload folder.
   - **`VideoProcessor.add_subtitles`:**
     - the `.srt` goes to a private temp folder instead of next to the user's file
     - Whisper runs under the shared `_whisper_lock`
     - audio is decoded with AI Kinz's own FFmpeg (`_load_audio_16k`, shared with `generate_captions`)
     - *Found while fixing:* it passed a file path to Whisper, whose loader needs an `ffmpeg` on PATH that this app doesn't have, so it could never have worked here even with Whisper installed.
   - **Video `face_blur`:** uses YuNet through the new `processors.make_face_detector()`. Before, it crashed with `AttributeError` on OpenCV 5. It returns `False` when no detector is installed.
9. **Phase 2 review corrections** (commit c409f06): same-project background images, test counts, gray-edge description, and confidence wording.

The `make_proxy` odd-width fix and the `detect_silence` trailing-piece fix are **M2**, as decided in the review. They are not done yet.

### Tests actually run (M1)

| Suite | Count | Result |
|---|---|---|
| `test_video_timeline.py`: frame-maths properties for 9 rates, the 14 shared JSON fixtures (`tests/fixtures/timeline/`), normalisation, 79 rejection cases plus a too-many-clips case | 124 | Pass |
| `test_video_sequences.py`: create, save, reload, 409 conflict, keep mine, history, restore, coalescing and cap, pinning, DB triggers, composite FKs, same-project and other-user media, removed media, rename/duplicate/delete, 404 for other users, anonymous refused, CSRF/Origin, owner-only socket events, 429 queue limit | 21 | Pass |
| `test_runner_lanes.py`: lane assignment and budgets, lane-only claiming, **a light job completes while an 8 s heavy render is running**, fair claiming (A, B, A, A), time limit kills and fails, real FFmpeg deadline, data job atomicity, derivative validation, move, replace and failure | 9 | Pass |
| `test_legacy_m1_fixes.py`: export and merge FFmpeg tagged with the owner's operation; no scratch files in the upload folder; Stop ends only the caller's export; `add_subtitles` with a stand-in Whisper module (no file next to the input, lock held, decoded audio passed); no-Whisper case; video face blur with real YuNet (face region detail −40 % or more, rest unchanged) and without a detector | 7 | Pass |
| All earlier suites (Phases 0–2, image studio, legacy routes, desktop smoke; migration test updated for schema 3) | 267 | Pass |
| `test_permanent_delete.py` (after M1): remove keeps the file and restore works; permanent delete removes file + versions and cannot be undone; refused while a sequence or a queued job uses it; other users get 404; CSRF required; project purge removes its folder, soft delete keeps files; start-up sweep removes files that were locked | 11 | Pass |
| `test_delete_races.py` (review fixes A–F): job queued before project purge; no job in a purged project; upload finishing after project purge (409, no orphan, no scratch); upload failing after the move; job created after its input was purged or removed; job inputs from another project or missing; save after a purge or remove of a new clip (422, no revision); save still works for an already-used removed item; sequence create in a purged project; derivative containment; freed bytes | 13 | Pass |
| **Total `pytest tests`** | **452** | **Pass** (428 at M1, 439 after the delete feature) |
| `tests/e2e/phase3_m1_flow.py` (real Edge, real server, worker on) | 14 checks | **Pass**, 0 console errors, 0 requests to other hosts from Studio pages |
| `tests/e2e/phase2_image_flow.py` (Image Studio regression) | 11 checks | Pass, 0 console errors |
| `tests/e2e/capture_screens.py` (Phase 1 screens and the original app) | all checks | Pass, original app 0 console errors |
| Frontend: `tsc -b`, `oxlint`, `vite build` | | Pass, 0 lint warnings |

**The M1 browser run checked:**

1. upload a video through the UI
2. create a sequence (29.97 fps) through the UI
3. ruler, playhead and 4 tracks shown, with "Saved · rev 1"
4. a saved edit (linked clip and 2 captions) restored after a reload
5. a track toggle moves the status Unsaved → Saved · rev 3 and survives a reload
6. the timeline resized from 300 to 396 px and kept after a reload
7. second tab: notified live, then a 409 conflict dialog, then "Keep mine" saved rev 5 (pinned)
8. restore "Rough cut" from history (rev 6)
9. Rendered preview says "not built yet"
10. the Image Studio still loads

The single 409 response the browser logs during the two-tab step is the intended conflict. It is recorded separately as `expected_console`.

**Screenshots** (`docs/screenshots/phase3/`):

- `01-video-studio-new-sequence.png`
- `02-timeline-clips-captions.png`
- `03-timeline-resized.png`
- `04-conflict-dialog.png`
- `05-history-restored.png`
- `06-rendered-preview-not-built.png`

### Changed files (M1)

| Area | Files |
|---|---|
| New backend | `studio_api/migrations/0003_video_studio.sql`, `studio_api/video/{__init__,timebase,timeline,sequences,jobs}.py`, `studio_api/video_api.py` |
| Changed backend | `studio_api/jobs/{runner,repository,procs}.py`, `studio_api/{__init__,config,storage,sockets}.py` |
| Legacy | `web_server.py` (export/merge ownership, Stop), `processors.py` (`make_face_detector`, `_load_audio_16k`, video `face_blur`, `add_subtitles`) |
| Frontend | `frontend/src/types/video.ts`, `features/video/{useSequence.ts,time.ts,TimelinePanel.tsx,SequenceList.tsx,RevisionHistory.tsx}`, `pages/VideoStudio/VideoStudioPage.tsx`, `styles/video-studio.css`, `components/StudioWorkspace.tsx` (optional rail-top and bottom slots), `services/{api,socket}.ts` |
| Tests | `tests/test_video_timeline.py`, `test_video_sequences.py`, `test_runner_lanes.py`, `test_legacy_m1_fixes.py`, `tests/fixtures/timeline/*.json`, `tests/e2e/phase3_m1_flow.py`, `conftest.py` (put/patch helpers), `test_migrations.py` |
| Docs | `PHASE3_PLAN.md` (amendments A1–A6), `PHASE3_REPORT.md`, `ARCHITECTURE.md`, `SECURITY.md` |

### Known limitations and risks after M1

- **Editing clips** (add, move, trim, split, undo) is **not built yet** (M3). In M1 the timeline is a real, saved document, but only track settings can be changed in the UI. The browser test adds clips through the API.
- **Track header controls** for audio volume, clip inspector, snapping and zoom-to-fit are M3.
- **Vitest (D5)** is not installed yet. It arrives in M3 together with the TS timeline commands that it tests. The shared JSON fixtures it will use already exist and run in pytest.
- **Removed media:** a sequence that uses a removed file can still be saved, with a warning, so work is never stuck. Rendering it will be refused (M7). Removing a file does not yet warn "used in N sequences" (M2/M3, `sequences_using()` exists).
- **Orphaned derivative files:** if the app stops between moving derivative files and recording them, unreferenced files can remain in `derived/`. They are caches, harmless, and a startup sweep is planned for M2.
- **Time limits are cooperative for pure-Python work:** the watchdog kills a job's processes and flags it, and Python handlers must check `ctx.cancelled()`. Every FFmpeg-based step does.
- **Fairness is between users**, not between jobs of one user. A single user's jobs still run in creation order.
- **Pre-existing:** the old login and register pages load Bootstrap from a CDN. That predates Phase 3, and the Studio pages make no outside requests.
- **The desktop app** was checked by the smoke test only in M1. A fresh PyInstaller build is in M8, as in Phase 2.
