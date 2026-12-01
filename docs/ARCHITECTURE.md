# AI Kinz: Architecture (after Phase 2)

```
 Browser
  ├─ /            original web app (templates/index.html)  ──► /api/*  (legacy routes, now owner-scoped)
  └─ /studio      AI Kinz Studio (React, static/studio/)    ──► /api/v2/* (studio_api blueprint)
        ▲ Socket.IO (same origin, logged in, room user:<id>): legacy events + studio:job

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
  │    └─ jobs/              repository (state machine, recovery), runner (worker), procs (FFmpeg)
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

Video job types follow in Phase 3.

## Planned for Phase 3 (not built yet)

The Video Studio design is in `docs/PHASE3_PLAN.md` and is awaiting review. In summary:

- **Persistent timeline:** one validated JSON document per sequence, with a revision number for conflict detection and a revision history (`sequences`, `sequence_revisions`, `sequence_media`).
- **Derivatives:** proxies, filmstrips and waveforms are regenerable caches (`media_derivatives`), not user media.
- **Rendering:** a pure compiler turns the timeline into per-segment FFmpeg graphs. Segments are cached by content hash, so a small edit re-renders only its own segment. Audio is rendered in one whole-timeline pass.
- **Runner:** the same jobs table, with two worker lanes (light and heavy), data-only jobs and derivative outputs.

This section will be replaced by the real description as each milestone lands.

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
- `studio-job:<id>` for Studio jobs

Stop, remove and cancel kill only the caller's own operation.
