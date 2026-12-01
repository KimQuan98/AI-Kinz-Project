# AI Kinz Studio 2.0: Phase 1 Plan (Foundation)

**Status:** **Approved with amendments.** Implementation is in progress on the branch `phase1/foundation`.
**Responds to:** "Product Owner Approval for Phase 1" and "Final Phase 1 Plan Review" (ChatGPT, on behalf of the owner).
**Where §1–§9 and §10 differ, §10 (the amendments) wins.**

---

## 1. Confirmation of the five product-owner decisions

| | Decision | Confirmed implementation |
|---|---|---|
| A | Git | `video_editor/` becomes the local repo root and is pushed to the root of `KimQuan98/AI-Kinz-Project`. The existing `README.md` and `docs/PHASE0_AUDIT.md` are kept. An unconnected local repo at `AI-Kinz-Project/AI-Kinz-Project/` has already been deleted, with the owner's OK. The real clone of the GitHub repo is the outer `AI-Kinz-Project/` folder. Its `.git` is retired when `video_editor/` takes over (see §7), so only one repo remains. **Application source is pushed only after the owner chooses public or private.** |
| B | Accounts | `auth.py`, `aikinz_users.db` and all existing user records stay as they are. Logins keep working. Every new record carries `owner_user_id`. No move to single-user mode. |
| C | Old UI | The old UI stays at `/`. The new Studio is served at `/studio`. The old UI is retired only after the new one is verified to do everything it does. |
| D | PyQt desktop | Frozen at v1.0, with no redesign. Any change to a shared processor gets a desktop regression test (§8). |
| E | React | Fresh Vite + React + TypeScript template. A starter ZIP, if supplied, is used for visual reference only. Its API routes are ignored. |

---

## 2. Phase 1 checklist (in commit order)

Each numbered milestone is its own commit.

1. **Git foundation**
   - `git init` in `video_editor/`, then connect it to the GitHub repo.
   - The first commit **already has the hard-coded secret key removed**, so the secret never appears in git history.
   - Add `.gitignore`, `README.md` and `.env.example`.
2. **Dependencies**
   - Complete `requirements.txt` (core).
   - New `requirements-ai.txt` (optional heavy models: torch, diffusers, whisper, spandrel) and `requirements-dev.txt` (pytest and similar).
   - Pin versions to what is installed in `.venv` and works.
3. **Config and secrets**
   - New `studio_api/config.py`. It creates and keeps an installation secret in `~/.aikinz/secret_key` (outside the source folder, with permissions limited to the current user).
   - Upload size and resource limits are read from environment variables, with safe defaults.
   - The app keeps binding to `127.0.0.1`.
4. **Database**
   - New `~/.aikinz/studio.db` with a migration runner (`schema_migrations` table) and migration `0001_initial.sql` (§6).
   - Users stay in `aikinz_users.db` (decision B), so there is no duplicate user store.
5. **Security baseline** (§5): CSRF protection, origin checks, logins required on old routes, logged-in Socket.IO with rooms, opaque asset IDs, the subtitle filter fix, unique generation filenames, the disconnect fix, media content checks, and the `music_url` allow-list.
6. **`/api/v2` blueprint** with:
   - `health`, `me`, `capabilities` (which features really work on this machine)
   - projects (create, list, get, rename, soft-delete)
   - media (upload with content validation, list, get, preview through server IDs)
   - jobs (list, get, cancel, retry)
   - settings (non-secret user preferences)
   - All routes require login, and each user sees only their own records.
7. **Job runner foundation**
   - A persistent state machine, one worker thread, per-job tracking of FFmpeg processes, a temporary folder per job with cleanup afterwards, and recovery on restart (§6).
   - **No real job types are switched on in Phase 1.** Image and video job types arrive in Phases 2–3. A test-only job type exercises the runner, so there is no fake processing in the UI.
8. **Frontend**
   - Vite app in `frontend/`, with design tokens taken from the brief (`#0B0D12`, `#10131B`, `#151923`, `#1A1F2B`, `#927CFF`, `#58A9F7`, `#47D6A0`, Inter).
   - App shell: sidebar, top bar, and an optional right-hand assistant panel.
   - Routes for all 8 screens.
   - Home dashboard showing real data (recent projects and jobs from `/api/v2`, plus real backend capabilities).
   - Empty, loading and error states throughout.
   - Disconnected actions are labelled "Coming in Phase N", so nothing pretends to work.
9. **Serve `/studio`**: Flask serves the built files from `static/studio/` behind login. During development, the Vite dev server forwards `/api` and Socket.IO requests to Flask.
10. **Tests and verification** (§8), then a Phase 1 report covering what was implemented, partly implemented, not implemented and not tested.

---

## 3. Files to create

```
.gitignore                         README.md (replace placeholder)      .env.example
requirements-ai.txt                requirements-dev.txt
docs/PHASE1_PLAN.md (this)         docs/ARCHITECTURE.md                 docs/SECURITY.md
studio_api/__init__.py             blueprint factory + init_studio(app, socketio)
studio_api/config.py               data dir, secret, limits
studio_api/db.py                   connection + migration runner
studio_api/migrations/0001_initial.sql
studio_api/security.py             CSRF, origin check, login guard for legacy routes, asset tokens
studio_api/media_validation.py     ffprobe/Pillow content validation
studio_api/storage.py              per-owner/project paths, unique names, temp cleanup
studio_api/jobs/__init__.py  jobs/repository.py  jobs/runner.py  jobs/procs.py
studio_api/routes/health.py  projects.py  media.py  jobs.py  settings.py
studio_api/sockets.py              authenticated connect, rooms, studio:job events
frontend/ package.json  vite.config.ts  tsconfig*.json  index.html  eslint.config.js
frontend/src/main.tsx  app/App.tsx  app/routes.tsx
frontend/src/layouts/AppShell.tsx  Sidebar.tsx  TopBar.tsx
frontend/src/components/ Button  Card  StatusBadge  EmptyState  ErrorState  LoadingState
                         PageHeading  ProgressBar  UnavailableNotice
frontend/src/pages/ Home  ImageStudio  VideoStudio  Generator  Projects  Queue  ModelCenter  Settings
frontend/src/services/ api.ts (CSRF-aware fetch)  socket.ts
frontend/src/types/api.ts          frontend/src/styles/tokens.css  global.css
tests/conftest.py  test_security.py  test_legacy_routes.py  test_v2_api.py
tests/test_migrations.py  test_jobs.py  test_processors_regression.py  test_desktop_smoke.py
```

---

## 4. Existing files to modify (minimal, additive)

| File | Change |
|---|---|
| `web_server.py` | Secret comes from config. Socket.IO CORS limited to the app's own address. Call `init_studio(app, socketio)`. Add the `/studio` route. Remove the "cancel generation on disconnect" handler. Give generation outputs and `gen-upload` files unique names. `upload-asset` returns an opaque token instead of a path, and `watermark_path`/`srt_path` must be tokens. Configurable upload limit. Content validation on `/api/upload`, `/api/veditor-upload`, `/api/gen-upload`. Allow-list for `music_url`. |
| `processors.py` | **Only one change:** a shared helper that escapes paths placed in FFmpeg filter strings, used by `add_subtitles` (line 445, currently unescaped, so Windows `C:` paths probably break it) and `burn_subtitles_file` (line 624, which doesn't escape quotes). No other processor changes. |
| `auth.py` | Validate `?next=` (local paths only) to stop the open redirect. Make "forgot password" honest: say that email reset isn't available and show what to do instead. User schema and records are untouched. |
| `templates/index.html` | Add a CSRF `<meta>` tag and one small script that adds the CSRF header to same-origin `fetch` and `XMLHttpRequest` calls. No other changes. |
| `templates/login.html`, `register.html`, `forgot_password.html` | Add a hidden CSRF field to each form. |
| `requirements.txt` | Complete the core dependency list. |

**Not touched:** `generator.py`, `engine.py`, `preset_manager.py`, `app.py`, `main.py`, `static/js/i18n.js`, `aikinz_users.db`, `build/` scripts and `dist/`.

---

## 5. Security changes and their effect on the old UI

| Change | Effect on the old UI at `/` |
|---|---|
| A login is required for all `/api/*`, `/files/*` and `/preview/*` routes (one central guard, so each route isn't edited separately) | None in normal use, because the old UI already sits behind a login. Direct file links opened without a login now redirect to the login page, and API calls return 401. |
| CSRF token plus same-origin check on every POST, PUT and DELETE | Handled by the injected script, so nothing is visible. Requests from other websites are rejected. |
| Socket.IO limited to the app's own address, and logins required | No visible change. Events go only to the user who owns them, not to every connected client. |
| Closing a tab **no longer cancels** a running generation | Changed behaviour: the user cancels with the Cancel button instead. |
| Unique generation filenames, e.g. `slideshow_20261201-142233_a1b2.mp4` | Earlier results are no longer overwritten. The gallery shows the new names. |
| `gen-upload` gives clashing filenames a unique suffix | Uploading two images with the same name keeps both. |
| `upload-asset` returns a token in the existing `path` field | Watermark and subtitle uploads keep working without changing the old UI's JavaScript. Raw paths are refused. |
| Media content is checked on upload | Corrupt files, or files whose extension doesn't match their content, are rejected with a clear message. |
| `music_url` is limited to Deezer preview hosts | The app's own music search keeps working. Any other URL is refused. |
| New installation secret | Everyone is logged out once and needs to sign in again. |
| Open redirect fixed; forgot-password message made honest | Visible only on those pages. |

**Not changed in Phase 1 (planned for later phases):**
- D3, per-job settings: comes with v2 jobs, while the old queue keeps its one shared settings object.
- D5, asynchronous export: Phase 3.
- D6, per-job FFmpeg tracking for old routes: v2 jobs get it in Phase 1, old routes in Phase 3.
- D8, real progress: Phases 2–3.
- D9, one processing order: Phase 3.
- Moving provider keys to keyring: before cloud generation is enabled again in Phase 4. Until then, the old UI keeps sending Kling keys per request, as it does now.

---

## 6. Database schema (`~/.aikinz/studio.db`, migration 0001)

Users stay in `aikinz_users.db`. `owner_user_id` refers to `users.id` there. SQLite can't enforce a link between two separate database files, so the app checks it.

```sql
CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);

CREATE TABLE projects (
  id TEXT PRIMARY KEY,                 -- uuid4, server-generated
  owner_user_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('image','video','generation','mixed')),
  cover_media_id TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
);

CREATE TABLE media_assets (
  id TEXT PRIMARY KEY,
  owner_user_id INTEGER NOT NULL,
  project_id TEXT REFERENCES projects(id),
  role TEXT NOT NULL CHECK (role IN ('original','version','generated','export','asset','proxy')),
  media_type TEXT NOT NULL CHECK (media_type IN ('image','video','audio','subtitle')),
  original_filename TEXT,              -- display only, never used as a path
  storage_relpath TEXT NOT NULL,       -- relative to data dir; never sent to the browser
  mime TEXT, size_bytes INTEGER, sha256 TEXT,
  width INTEGER, height INTEGER, duration_s REAL,
  probe_json TEXT,                     -- validated ffprobe/Pillow metadata
  parent_media_id TEXT REFERENCES media_assets(id),
  created_at TEXT NOT NULL, deleted_at TEXT
);

CREATE TABLE versions (
  id TEXT PRIMARY KEY,
  owner_user_id INTEGER NOT NULL,
  project_id TEXT NOT NULL REFERENCES projects(id),
  source_media_id TEXT NOT NULL REFERENCES media_assets(id),   -- the untouched original
  parent_version_id TEXT REFERENCES versions(id),
  output_media_id TEXT REFERENCES media_assets(id),
  label TEXT, plan_json TEXT NOT NULL,  -- the edit plan that produced it
  created_by_job_id TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE jobs (
  id TEXT PRIMARY KEY,
  owner_user_id INTEGER NOT NULL,
  project_id TEXT REFERENCES projects(id),
  type TEXT NOT NULL,                  -- e.g. image.process, video.export (registered in later phases)
  status TEXT NOT NULL CHECK (status IN ('queued','validating','scheduled','processing',
                                         'completed','failed','cancelled','interrupted')),
  progress REAL NOT NULL DEFAULT 0,  current_step TEXT,
  config_json TEXT NOT NULL,           -- per-job settings (fixes D3)
  input_media_ids TEXT NOT NULL,       -- JSON array of media ids
  output_media_id TEXT REFERENCES media_assets(id),
  expected_output_relpath TEXT,        -- used for safe recovery checks
  retry_safe INTEGER NOT NULL DEFAULT 0,
  cancel_requested INTEGER NOT NULL DEFAULT 0,
  attempt INTEGER NOT NULL DEFAULT 1,  retry_of_job_id TEXT REFERENCES jobs(id),
  error_summary TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, started_at TEXT, finished_at TEXT
);

CREATE TABLE job_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id TEXT NOT NULL REFERENCES jobs(id),
  ts TEXT NOT NULL, status TEXT, progress REAL, step TEXT, message TEXT
);

CREATE TABLE user_settings (
  owner_user_id INTEGER NOT NULL, key TEXT NOT NULL, value_json TEXT NOT NULL,
  updated_at TEXT NOT NULL, PRIMARY KEY (owner_user_id, key)
);   -- never stores secrets; keys live in Windows Credential Manager (Phase 4)

-- indexes on owner_user_id for every table, and on jobs(status), media_assets(project_id)
```

**Restart recovery rules:**
- A job that was `queued` and never started stays queued.
- A job that was `validating`, `scheduled` or `processing` is marked **`interrupted`** and is **not** re-run automatically.
- When the user presses Retry, the runner first checks two things: whether `retry_safe` is set, and whether `expected_output_relpath` already exists and is valid. If a valid output exists, the job is marked completed rather than re-run.

**Storage layout:**

```
~/.aikinz/media/<owner_id>/<project_id>/
    originals/   read-only originals
    versions/
    exports/
~/.aikinz/tmp/<job_id>/   per-job temp files, deleted when the job finishes, plus a sweep at start-up
```

The root folder can be changed with `AIKINZ_DATA_DIR`.

---

## 7. Git preparation and repository visibility

1. **Visibility is decided: the repo stays PUBLIC** (owner's decision, 1 Dec 2026). No licence is added without the owner's approval.
2. Run `git init` in `video_editor/`, connect it to the GitHub repo, and fetch.
3. Base the work on the existing branch so `README.md` and `docs/PHASE0_AUDIT.md` are kept. A "mixed reset" points git at that branch without changing any file on disk.
4. Work on the branch `phase1/foundation`, with one commit per milestone, and open a pull request into `main` when Phase 1 passes its exit conditions.
5. **`.gitignore`** excludes:
   - `.venv/`, `__pycache__/`, `.env`, `*.db`, `*.sqlite*`
   - `dist/`, `build/ai_kinz_editor/`, `build/pyinstaller_log.txt`
   - `frontend/node_modules/`, `static/studio/` (build output)
   - `*.pth`, `*.safetensors`, `*.onnx`, `*.ckpt`, `models/`
   - `aikinz_output/`, `aikinz_gen/`, temp files
   - `*.key`, `secret_key`, `credentials*.json`
6. **Adjustment to the request to ignore all of `build/`:** `build/` also contains source files needed to package the desktop app (`ai_kinz_editor.spec`, `build.ps1`, `installer.iss`, `version_info.txt`, icon and splash generators, icons). I propose ignoring only the PyInstaller work folder and log, and keeping those build files in git.
7. **Checks before every push:**
   - Search the staged files for secrets: keys, tokens, `sk-`, passwords.
   - Confirm no files over 5 MB and no `.db` files are staged.
8. **Correction to the audit:** the outer folder `AI-Kinz-Project/` is the actual clone of the GitHub repo. It has no commits beyond `Initial commit` (README only); only a few staged or untracked files: `.vscode/launch.json`, `Project AI Generate/AI.py`, `galactic_siege.py`, the brief PDF, and `video_editor/` itself. A second repo inside `video_editor/` would sit inside it, which is the "two competing repos" problem. So in milestone 1:
   - Back up the outer `.git` folder as a zip in `~/.aikinz/backups/`.
   - Remove the outer `.git`, so `video_editor/` is the only repo.
   - Leave all files in the outer folder (`AI.py`, `galactic_siege.py`, the PDF, `.vscode`) where they are. They are not part of AI Kinz Studio and are not pushed.

---

## 8. Phase 1 test strategy

**Backend (pytest):**
- Every test uses a temporary data folder and a temporary copy of the users database. The real `aikinz_users.db` and `~/.aikinz` are never touched.
- `test_security.py`:
  - Without a login, every old and v2 route returns 401 or redirects to the login page.
  - A POST without a CSRF token returns 400, and a request from another site returns 403.
  - A Socket.IO connection without a login is refused.
  - A raw file path in `watermark_path`/`srt_path` is rejected.
  - Subtitle filter escaping holds for paths containing `C:\`, quotes, commas and brackets.
  - A fake `.mp4` (random bytes) is rejected on upload.
  - Two generations produce different filenames.
  - A `music_url` outside the Deezer allow-list is refused.
  - `?next=https://evil.example` does not redirect off-site.
- `test_legacy_routes.py`: logged in with a CSRF token, every old route still responds with its original response shape. `/` renders. A real tiny video (made with FFmpeg's built-in test source) goes through `/api/upload` and `/api/process`, reaches `complete`, and the output file exists.
- `test_v2_api.py`: projects, media and jobs work end to end, including **ownership isolation** (user B gets 404 for user A's records).
- `test_migrations.py`: a fresh database migrates. Running the migration again does nothing. The schema version is recorded.
- `test_jobs.py`: state transitions, cancel, retry, recovery after a simulated crash (processing becomes interrupted and isn't re-run), the retry-safe check, and temp folder cleanup.
- `test_processors_regression.py`: about 8 fast processors run on tiny generated media (white balance, trim, normalize, rotate, image sharpen/auto-crop/white balance, burn subtitles with a path containing awkward characters). This guards the desktop app against the one `processors.py` change.
- `test_desktop_smoke.py`: `app.MainWindow` builds without opening a window (Qt offscreen mode).

**Frontend:** `tsc --noEmit` (strict), ESLint and `vite build` must all pass. All 8 routes are checked manually through Flask at `/studio`, with screenshots of each screen.

**Manual exit check:**
- Start Flask, then log in and use the old UI at `/`: batch-process one file and open the timeline editor.
- Then use `/studio`: navigate every screen, create a project, upload a medium and see it listed.
- Results go into `docs/PHASE1_REPORT.md`, with failures included.

---

## 9. Phase 1 exit conditions

These come from the owner's approval note:
- Both the old and new UIs load.
- All screens navigate correctly.
- TypeScript checks pass, and the Vite production build passes.
- The Flask server starts.
- The old routes keep working.
- The security baseline tests pass.

---

## 10. Amendments from the final review (approved, 1 Dec 2026)

### 10.1 Database

- **Composite ownership keys.** Every parent table has `UNIQUE(id, owner_user_id)`. Children reference it with `FOREIGN KEY (x_id, owner_user_id) REFERENCES parent(id, owner_user_id)`. So a media item, version, job or job input can't point at another user's project or asset.
- **New table `job_inputs(job_id, media_id, owner_user_id, position)`**, with composite keys to `jobs` and `media_assets`. It replaces the JSON array of input IDs.
- **Relationships added:**
  - `projects.cover_media_id` → `media_assets`
  - `versions.parent_version_id`, `output_media_id` and `created_by_job_id`
  - `jobs.output_media_id` and `retry_of_job_id`
- **CHECK constraints:**
  - `progress BETWEEN 0 AND 100`
  - valid enums for `media_type`, `role`, `status` and `kind`
  - `size_bytes >= 0`
  - `storage_relpath UNIQUE`
- **On every connection:** `PRAGMA foreign_keys=ON`, `journal_mode=WAL` and `busy_timeout=5000`.
- **Atomic migrations.** Each migration and its `schema_migrations` row are applied in one `BEGIN IMMEDIATE … COMMIT`. `PRAGMA foreign_key_check` must return nothing afterwards.
- **Ownership comes only from the logged-in session.** Flask-Login loads the user from `aikinz_users.db` on every request, so a deleted user means no session. No route accepts an owner ID from the browser.
- **Paths are contained.** Every stored path is resolved and checked to stay inside `media/<owner>/<project>/`. Anything else raises an error.

### 10.2 Jobs and restart recovery

- **Atomic claim:** `UPDATE jobs SET status='validating' … WHERE id=(SELECT … status='queued' ORDER BY created_at LIMIT 1) AND status='queued' RETURNING id`.
- **Single-instance worker.** An OS-level exclusive lock on `~/.aikinz/worker.lock` (`msvcrt` on Windows, `fcntl` elsewhere). A second server process runs without a worker and logs why.
- **Output safety:**
  - Each job writes to `tmp/<job_id>/`.
  - The output is **checked** with ffprobe or Pillow: the type matches and the file is readable.
  - It's then **moved into place in one step** (`os.replace`) to a unique final path.
- **Recovery:**
  - Jobs that were `queued` stay queued.
  - Jobs that were `validating`, `scheduled` or `processing` become `interrupted`.
  - A job is marked completed **only** if its expected final output exists **and passes the same check**. A file merely existing isn't enough.
  - Nothing is retried automatically.
- **Per-job FFmpeg tracking.** A registry maps each job ID to its processes. Cancelling kills only that job's processes.
- **Diagnostics.** Each job keeps a log at `logs/jobs/<job_id>.log`. Failed-job logs are kept for 30 days. Completed-job logs and temp folders are cleaned up automatically, and orphaned `tmp/` folders are swept at start-up.
- **Cancellation** happens only through an explicit request from the logged-in owner. It never happens because a socket disconnected.
- **One worker thread.** No distributed infrastructure.

### 10.3 Ownership of old-UI data (critical)

Requiring a login is not enough on its own. The old UI's resources become **owned**:

| Old-UI resource | How ownership is enforced |
|---|---|
| Batch jobs (`_jobs`) | Each `Job` records its owner. `/api/jobs`, `process`, `stop`, `remove-job`, `clear-done` and `merge-videos` only see or act on the caller's jobs. The queue processes only the caller's pending jobs, with the caller's settings. Stop affects only a queue the caller started. |
| Uploads, proxies and timeline clips | Stored in `uploads/user_<id>/`. `_ved_clips` records the owner. `veditor-*`, `auto-cut` and `video-edit-export` check it. `/preview/veditor/<f>` serves only from the caller's folder. |
| Batch and timeline outputs | `aikinz_output/user_<id>/`. `/files/output` and `/preview/output` serve only from the caller's folder. `open-output` opens only the caller's folder. |
| Generation inputs and results | `aikinz_gen/user_<id>/`. `gen-upload`, `gen-delete`, `music-analyze`, `generate`, `/files/gen` and `/preview/gen` work only in the caller's folder. One generation runs at a time. Only its owner can pause, resume or cancel it, and another user gets "busy". |
| Asset tokens (`upload-asset`) | Random 128-bit tokens tied to the owner, checked on the server, and turned back into a path only for that owner. Raw paths are refused. |
| Progress events | Every server event goes to the Socket.IO room `user:<id>`. Nothing is broadcast to everyone. |

**Files from before this change** (sitting directly in `aikinz_output/` and `aikinz_gen/` from before Phase 1) have no known owner. The web app **does not serve them to anyone**. They stay untouched on disk and can be opened from Windows Explorer by the computer's owner. This is written up in `docs/SECURITY.md`.

**Visible change for the old UI:** new outputs go into a per-user subfolder, e.g. `Desktop\aikinz_output\user_1\`.

### 10.4 Other security points

- **CSRF:** the script added to the old UI puts the token in a header only. It never changes the request body or `Content-Type`, so `FormData` uploads, including the XHR upload, keep working. A test covers this.
- **Host check:** the `Host` header must be one of the allowed local addresses, to block DNS-rebinding attacks.
- **Origin/Referer check:** on any request that changes data, `Origin`/`Referer` must be one of the allowed origins.
- **Vite dev server:** its address (`http://localhost:5173`) is allowed only when `AIKINZ_DEV=1`.
- **No wildcard CORS anywhere.**
- **Deezer music:** the server downloads the preview itself, over HTTPS, from `*.dzcdn.net` only, and **re-checks every redirect**. It enforces a size cap and a timeout, then passes a local file to `create_slideshow(music_path=…)`. `generator.py` is unchanged.
- **Resource limits** (all configurable):
  - upload size
  - media duration
  - image pixel count (`Image.MAX_IMAGE_PIXELS`)
  - a time limit on each ffprobe check
- **Provider keys:** keys sent by the old UI are **never logged or stored**. The React Studio exposes **no** cloud generation until keyring storage exists, which is required before Phase 4.

### 10.5 Packaging and processors

- **`.gitignore`** excludes only generated packaging output (`dist/`, `build/ai_kinz_editor/`, `build/pyinstaller_log.txt`). The spec file, scripts, installer, version file and icons stay in git.
- **One new helper, `_ffmpeg_filter_path()`, in `processors.py`.** It escapes at both FFmpeg levels, the option-value level and the filtergraph level, rather than relying on shell quoting.
  - It's used by `add_subtitles` and `burn_subtitles_file`.
  - Commands keep `shell=False`.
  - **Integration test:** real subtitle rendering with paths that contain spaces, `C:`, commas, quotes, brackets, backslashes and Unicode.

### 10.6 Git

- `video_editor/` becomes the repo root.
- The outer `AI-Kinz-Project/.git` is backed up as a zip to `~/.aikinz/backups/` and then removed.
- Git is pointed at the existing remote branch with a mixed reset, so **no file on disk changes**.
- Branch `phase1/foundation`, one commit per milestone, then a PR into `main`.
- **Before the first push**, scan the staged files and the whole remote history for secrets, and check that no `.db` files, media or model weights are included.
- No licence file is added without the owner's approval.

### 10.7 Stronger exit conditions

Every item in the owner's "Strengthened Phase 1 exit conditions" is required: Git, backend, database, security, frontend, regression and documentation. That includes:
- refreshing a deep link under `/studio`
- frontend assets that work **offline**: fonts and icons are bundled, with no CDN
- the PyQt desktop app still building, into a separate output folder so the v1.0 `dist/` is kept
- `docs/PHASE1_REPORT.md`, listing completed, partial and untested work, test failures and remaining risks
