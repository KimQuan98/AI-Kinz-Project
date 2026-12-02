# AI Kinz: Architecture (Phase 3 in progress: M1–M4 built)

```
 Browser
  ├─ /            original web app (templates/index.html)  ──► /api/*  (legacy routes, now owner-scoped)
  └─ /studio      AI Kinz Studio (React, static/studio/)    ──► /api/v2/* (studio_api blueprint)
        ▲ Socket.IO (same origin, logged in, room user:<id>): legacy events + studio:job + studio:sequence

 web_server.py  Flask + Flask-SocketIO, binds 127.0.0.1
  ├─ auth.py                 login/register (aikinz_users.db, unchanged schema)
  ├─ studio_api/security.py  CSRF, Host/Origin checks, login guard, asset tokens, safe downloads
  ├─ studio_api/__init__.py  init_studio(): migrations, /api/v2, /studio, job worker
  │    ├─ api.py             projects, media, jobs, settings, capabilities, activity
  │    ├─ db.py + migrations/  studio.db (WAL, foreign keys, atomic versioned migrations)
  │    ├─ storage.py         media/<owner>/<project>/…, tmp/<job>/, logs/, legacy user_<id>/
  │    ├─ media_validation.py content checks (Pillow / FFmpeg)
  │    ├─ capabilities.py    honest installed-feature and hardware report
  │    ├─ models.py          allow-listed, hash-verified model downloads (Model Center)
  │    ├─ image_api.py       Image Studio routes (analyse, plan, preview, edits, versions, export)
  │    ├─ image/             analysis → planner → plan (validator) → engine/pipeline → jobs
  │    ├─ video_api.py       Video Studio routes (sequences, saves, revisions, restore)
  │    ├─ video/             timebase (frame maths) · timeline (schema v1 validator) · sequences (persistence)
  │    └─ jobs/              repository (state machine, fair claiming, recovery), runner (2 lanes), procs (FFmpeg)
  └─ processors.py / generator.py / preset_manager.py   shared processing engine (unchanged API)

 main.py → app.py → engine.py   PyQt6 desktop app v1.0 (frozen), same processors
```

## Data locations

| Data | Default location | Override |
|---|---|---|
| Studio database, media, temp files, logs, installation secret | `%USERPROFILE%\.aikinz\` | `AIKINZ_DATA_DIR` |
| User accounts | `video_editor\aikinz_users.db` | `AIKINZ_USERS_DB` |
| Old-UI uploads | `%TEMP%\aikinz_uploads\user_<id>\` | `AIKINZ_UPLOAD_DIR` |
| Old-UI outputs | `Desktop\aikinz_output\user_<id>\` | `AIKINZ_OUTPUT_DIR` |
| Old-UI generation | `Desktop\aikinz_gen\user_<id>\` | `AIKINZ_GEN_DIR` |

## Job lifecycle (Studio)

```
queued → validating → scheduled → processing → completed
                                        └────→ failed / cancelled / interrupted
```

- **Claiming:** jobs are claimed atomically, and one worker thread runs per installation (enforced by an OS file lock).
- **Outputs:**
  - Each job writes to `tmp/<job_id>/`.
  - The output is checked by content.
  - It is then moved into the project folder with `os.replace` and registered as a media row in the same step that completes the job.
- **Restart:**
  - Queued jobs stay queued.
  - Running jobs become `interrupted`, unless their expected output exists **and** validates.
  - Nothing is re-run automatically. Retry is owner-only and creates a new attempt.
- **Cancel** is owner-only. It kills only that job's FFmpeg processes, which are tracked per job.

## Job types

| Type | Registered by | Output |
|---|---|---|
| `image.edit` | `studio_api/image/jobs.py` | A new version (`role=version`, `versions/`) **plus** a `versions` row in the same transaction. Recovery writes it too. |
| `image.export` | `studio_api/image/jobs.py` | An export file (`role=export`, `exports/`) in JPG, PNG, WEBP or TIFF |

Video job types are added in the milestone that implements each one (`studio_api/video/jobs.py` lists them). None is registered in M1, so no job type exists that cannot really run.

## Job worker: one queue, two lanes (Phase 3, M1)

- **One queue.** One process-wide worker (one instance lock, one `jobs` table, one state machine) runs **two threads**:
  - **heavy:** the default lane, holding every existing type plus unregistered types, which fail honestly
  - **light:** types that declare `lane="light"`
- **Bounded CPU.** Each lane has a CPU-thread budget (`config.LANE_THREADS`, by default ¾ and ¼ of the CPU threads). Jobs pass it to their tools through `ctx.thread_args()`.
- **Bounded time.**
  - Each job has a maximum run time (`JobType.max_runtime_s`, or the lane default). A watchdog kills the job's processes when it passes, and the job fails with "exceeded its time limit".
  - `procs.run_ffmpeg` also has a real per-process deadline.
- **Fair claiming.** `claim_next` takes the next job from the owner whose latest job started longest ago, then in creation order. Each owner may have at most 50 waiting jobs (429 above that).
- **Output kinds:**
  - `media`: one file plus a media row, as before
  - `data`: the handler returns a dict, and `on_commit` stores it in the same transaction as the job's completion (`jobs.result_json` keeps a summary)
  - `derivatives`: `{kind: file}`; each file is validated, moved into `<project>/derived/` and recorded in `media_derivatives`, replacing older ones

## Video Studio data model (Phase 3, M1)

```
sequences            current timeline document (validated JSON) + revision number
sequence_revisions   every saved revision, immutable (database triggers), pinned ones never pruned
sequence_media       media used by the current revision (composite FKs to sequence and media)
media_derivatives    proxies / filmstrips / waveforms — caches, not user media   (video.prepare, M2)
video_analyses       analysis result per media item and analyser version (cache)  (video.analyze, M4)
transcripts, renders                                                              (filled from M6/M7)
```

**Saving:** `PUT /api/v2/sequences/<sid>/timeline` with `base_revision` works in four steps:

1. `timeline.validate_timeline()` checks the whole document against a media lookup restricted to the owner and the sequence's project.
2. One transaction checks the revision, writes `sequences`, inserts the revision row and rebuilds `sequence_media`.
3. If the base revision is stale, nothing is written and the response is 409 with the current copy.
4. `studio:sequence` tells the owner's other tabs.

**Browser:** `features/video/useSequence.ts` does the following:

- autosaves 1.5 s after the last change, one request at a time
- shows Saved / Unsaved / Saving / retrying
- shows the conflict dialog
- sends a best-effort keepalive save when the tab is hidden or closed

Frame maths (`video/timebase.py` and `features/video/time.ts`) is integer-only and shared through `tests/fixtures/timeline/`.

**Editing (M3):** every edit is a pure command in `features/video/commands.ts` (document in → new document out). `useSequence` keeps earlier documents for undo/redo and autosaves the result; the server re-validates every save. The TS `check()` mirrors the server's clip rules, and the command results in `tests/fixtures/timeline/commands/` are validated by pytest unchanged, so the two sides cannot drift apart. `TimelinePanel` only previews a command while dragging and commits it on release. Zoom maths is in `zoom.ts` (pointer-anchored); zoom and scroll are per-sequence browser preferences, never revisions. `QuickPreview` plays the timeline from the M2 preview copies using the rules in `playback.ts`.

**Analysis (M4):** `video.analyze` is a light-lane, data-only job (`studio_api/video/analyze.py`). `analysis.py` runs two FFmpeg passes through the job's tracked processes: the picture pass on the preview copy (scdet, blackdetect, freezedetect, cropdetect, plus 10 fps grey frames streamed to OpenCV phase correlation for shake and to confirm cuts), and the sound pass on the original (silencedetect, ebur128, native-rate samples streamed for clipping, 16 kHz PCM for 50 ms RMS windows and optional Silero VAD in `vad.py`). Raw frames and samples stream through `procs.run_ffmpeg_stream`, so long files need no large temporary files (only the 16 kHz PCM, ≈ 2 MB per minute, and the filter log). The PCM is memory-mapped and processed 60 s at a time (RMS windows and Silero VAD), and the picture log is parsed line by line, so memory stays flat with length (measured: +21 MB private from 16 min to 4 h). The result and the job's completion are written in one transaction after re-checking cancel and purge; `GET /media/<mid>/video-analysis` reads the row for the current `ANALYZER_VERSION`. The browser (`useAnalysis`, `AnalysisPanel`, `analysisMarks`) shows findings and draws ranged ones on the clips, mapping source time through each clip's in point and speed.

## Image Studio data flow

```
original (never rewritten)
  │  POST /media/<id>/analyze   analysis.py   → measured findings (cached in image_analyses)
  │  POST /media/<id>/plan      planner.py    → EditPlan, re-checked by plan.validate_plan()
  │  user edits the plan in the browser
  │  POST /media/<id>/preview   pipeline.py   → JPEG ≤1280 px, not stored
  └─ POST /media/<id>/edits     image.edit job → engine.py operations at full size
         → tmp/<job>/result.* → is_valid_output → os.replace → media row + versions row
```

Each operation is declared once in `image/operations.py`: parameters, ranges and a real availability check. That declaration drives the validator, the planner, the UI controls and the Model Center messages.

## Process ownership

FFmpeg processes started by `processors._run` are registered under the operation running on that thread (`processors.operation(key)`):

- `legacy-job:<id>` for old-UI batch jobs
- `legacy-export:<owner>` for the old editor's timeline export and merge (Phase 3 M1; before, these ran outside the registry and could not be stopped)
- `studio-job:<id>` for Studio jobs

Stop, remove and cancel kill only the caller's own operation.
