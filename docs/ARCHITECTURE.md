# AI Kinz: Architecture (after Phase 1)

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

Phase 1 registers no production job types. Image and video job types are added in Phases 2 and 3.
