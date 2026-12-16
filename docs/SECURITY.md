# AI Kinz: Security Model (Phases 1–3; Phase 3 up to M8 S7, in progress)

AI Kinz is a **local-first** app. The server binds to `127.0.0.1` by default, and accounts are stored on this computer. Binding to localhost is not treated as protection on its own: every request is also checked for login, CSRF token and origin.

## Request protections (`studio_api/security.py`)

| Protection | Applies to | Notes |
|---|---|---|
| Login required | `/api/*`, `/files/*`, `/preview/*`, `/studio`, Socket.IO | Anonymous API calls get `401`. Pages redirect to `/login`. |
| CSRF token (Flask-WTF) | Every POST, PUT, PATCH and DELETE | Studio: token from `GET /api/v2/csrf`. Login and register forms: hidden field. |
| Host allow-list | All requests | `127.0.0.1:<port>`, `localhost:<port>`, the specific address in `AIKINZ_HOST` (an IPv6 address in brackets, e.g. `[::1]:<port>`; never a wildcard such as `0.0.0.0` or `::`), plus `AIKINZ_ALLOWED_HOSTS`. Allowed origins are `http://` plus each of these. Blocks DNS rebinding. For sharing through a tunnel (e.g. a Cloudflare quick tunnel), `AIKINZ_PUBLIC_ORIGINS` lists exact origins (`https://name.trycloudflare.com`, comma-separated): each adds its host to the Host list and itself, exactly, to the allowed origins; a wildcard, path, user name, other scheme, `null` or a malformed port (empty as in `https://a.example:`, `0`, a leading zero, over 65535, non-ASCII digits) is ignored (`tests/test_public_origin.py`). Unset by default. A quick tunnel has no access control of its own: anyone with the link reaches the sign-in and registration pages (see "Sharing through a quick tunnel" below). |
| Origin / Referer check | State-changing requests | Must match an allowed origin. The Vite dev origin is allowed only with `AIKINZ_DEV=1`. A foreign `Origin` → 403. With no `Origin`, a foreign `Referer` → 403. **`Origin: null` → 403**, whatever the token or `Referer` (M8 S1, Q13). **With neither header**, the request is allowed only with a valid CSRF token (non-browser clients); without one it is refused with 400 (browsers send `Origin` on every cross-site POST). |
| Sign-out | `POST /logout` | POST only, with the CSRF token and the Origin/Referer check (M8 S1). `GET /logout` → 405 and the session is kept, so a cross-site link or image cannot sign the user out. The Studio's two sign-out controls are buttons that POST with the token. |
| Request bodies | Every API handler that reads JSON | The body must be a JSON object, or absent (read as `{}`). Invalid JSON, or a top-level array, `null`, string or number → 400 "Expected a JSON object." before anything changes (M8 S1, F2). Inside the object, a field of the wrong type is refused (400/422 with an `error` message), never converted or replaced by its default: names must be strings, `kind`, `refresh`, `quality`, render `format` and a caption file's `media_id` must have their own types. Absent or `null` optional fields keep their defaults; handlers with an open schema still ignore unknown fields, and closed schemas refuse them (M8 S1, B13). |
| Socket.IO | Connections | CORS limited to allowed origins (never `*`). The connection is refused without a login. Events go only to the room `user:<id>`. |
| Session cookies | All | HttpOnly and SameSite=Lax. Signed with a per-installation secret in `<data dir>/secret_key`, never stored in the repo. |
| Post-login redirect | `/login?next=` | Only same-site relative paths are followed. |
| Security headers | All responses | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`. |

## Sharing through a quick tunnel (`tools/share_quick_link.py`, optional)

Off by default. When the owner runs the tool, the Studio on this computer is reachable at a temporary `https://<random>.trycloudflare.com` link. How to run it and what is kept where: `docs/SHARING.md`.

- **Public self-registration (approved by the owner, Option B).** Anyone with the link can open `/register` and create an account. There is no invitation, no approval step and no e-mail verification.
- **What still applies after registration.** Every protection in the table above is unchanged: sign-in for `/api/*`, files, previews, `/studio` and Socket.IO; the CSRF token and the Origin check (the link's origin, exactly, is the only public origin added); per-user ownership of every project, file, version, job and export ("Ownership" below). A registered stranger is an ordinary user and reaches only their own work.
- **No separate access control.** A quick tunnel has none of its own (no Cloudflare Access): the link is the only barrier.
- **Resource use.** Public users run uploads, analysis, transcription, renders and Image Studio edits on this computer. There is no sign-in or registration rate limit and no per-user storage quota; the only per-user limit is 50 waiting jobs. Cloudflare limits one upload through the link to 100 MB.
- **One address throughout.** The tool accepts only a loopback host (`127.0.0.1` or `::1`; `--host`, else `AIKINZ_HOST`). It checks that port on that address, points the tunnel at it and starts the server bound to it. Any other host is refused before anything starts. If the port is taken, nothing starts, so a second Studio never initialises over a running one (`tests/test_share_quick_link.py`).
- **Persistence.** Accounts are in `aikinz_users.db` in the project folder (or `AIKINZ_USERS_DB`), not in the data folder, so `--data-dir` does not separate them. Studio data is in the data folder. Both outlive the link: a new link reaches the same accounts and work, and people sign in again because the browser has no cookie for the new address.

## Files and paths

- **The browser never sends file paths.** Studio media is addressed by server-generated IDs.
- **Path containment.** Every stored path is resolved and must stay inside `media/<owner>/<project>/`.
- **Windows path aliases are refused** (M8 S1, F3/F4; `storage.unsafe_segment`). A path segment is refused if it is empty, `.` or `..`, ends in a dot or space (Windows drops them, so `x.png.` opens `x.png`), contains `:` (drive letters, NTFS streams such as `x::$DATA`), a backslash or a control character, or is a device name (`CON`, `PRN`, `AUX`, `NUL`, `COM0`–`COM9`, `LPT0`–`LPT9`, `CONIN$`, `CONOUT$`, with or without an extension). `storage.resolve_media` refuses such a stored path, and `/static/` and `/studio/` answer 404 for such a URL.
- **`/studio/<path>` exception** (accepted in the S1 review). `/studio/` serves the single-page app's `index.html` for any deep link, so a traversal attempt under `/studio/` may answer 200 with exactly those bytes (or, with no frontend build, exactly the "not built yet" 503 page). Nothing else is served from outside the build folder. A missing file under `/studio/assets/` is a real 404, never the app shell. Every other file-serving rule answers 400 or 404.
- **Content validation.** Uploads are checked by their real content, not their extension:
  - images: Pillow decode, with a pixel limit
  - audio and video: FFmpeg container check plus a decode of the first 2 seconds
  - subtitles: UTF-8 and structure check
  - limits on size (`AIKINZ_MAX_UPLOAD_MB`), duration (`AIKINZ_MAX_DURATION_S`) and pixels (`AIKINZ_MAX_IMAGE_PIXELS`), and a timeout on each check (`AIKINZ_PROBE_TIMEOUT_S`)
- **FFmpeg filter paths** are escaped at both FFmpeg levels by `processors._ffmpeg_filter_path`. All subprocesses use argument lists (`shell=False`).

## Ownership

Every Studio record (project, media, version, job, job input, setting) has an `owner_user_id`, taken **only** from the logged-in session. Composite `(id, owner_user_id)` foreign keys stop one user's record from pointing at another user's data.

**The removed v1 web app** (removed 2026-12-03, with its `/api/*`, `/files/*` and `/preview/*` routes, which now answer 404). Its files in `Desktop\aikinz_output\` and `Desktop\aikinz_gen\` stay untouched on disk and are not served over HTTP to anyone. `tests/test_retired_ui.py` (M8 S7) checks this. The 34 removed rule–method pairs answer 404 signed in, and the login guard's 401 signed out. None of them is in `app.url_map`. No served page, built bundle or frontend source links to an old `/api/`, `/files/` or `/preview/` path. No live code refers to the removed desktop app.

## Provider API keys

Cloud generation (DALL·E 3, Kling) is **disabled** until keys can be stored in Windows Credential Manager. That's planned for Phase 4, before cloud generation is enabled. The Studio never accepts or stores keys. (The removed v1 web app sent Kling keys with each request; that path no longer exists.)

## Image Studio (Phase 2)

- **Plans are data, never code.**
  - Every edit plan, whether from the recommendation engine, the user, or in future a language model, passes `studio_api/image/plan.validate_plan()`.
  - It accepts only registered operations that are available on this computer, with declared parameters checked for type, range and choices.
  - Unknown fields are rejected and the number of steps is limited.
  - Images referenced inside a plan (for example a replacement background) must be the caller's own **and in the same project** as the image being edited, by id. When the job runs, the plan is checked again: it may only reference that job's own inputs, and every input must belong to the job's project.
- **Previews and analysis** run in the request, at most two at a time. A request waits up to 20 s for a slot, then gets `503`. Previews are reduced to ≤ 1280 px, never stored, and their scratch folder is removed.
- **Versions and exports** belong to their owner like all media. Removing a version only hides it; the file stays on disk and the original is never modified.
- **Model downloads** (`studio_api/models.py`):
  - only models on a fixed allow-list, named by the browser and never given as a URL
  - HTTPS from the listed hosts only, with every redirect re-checked
  - a size cap and a SHA-256 check; the file is moved into place only after it passes
  - started only by a click in the Model Center
- **Licences:** background removal always uses U2Net (Apache-2.0). rembg's newer default model is licensed for non-commercial use only, so AI Kinz never uses it.

## Video Studio (Phase 3)

**Enforced now (M1):**

- **Timelines are data, validated against a closed schema** (`studio_api/video/timeline.py`), on every save, restore and duplicate.
  - Unknown fields are rejected, and every value is typed and range-checked.
  - Names come from allow-lists: transitions, looks, fonts, roles, loudness targets.
  - Control and bidi-override characters are stripped from text.
  - Limits: tracks, clips (2,000), captions (10,000), markers, 4 h length, 2 MB document. A larger request body gets 413.
  - **Locked tracks (M8 S2, U8):** `PUT /timeline` compares the document with the stored revision. A track locked there cannot be removed, and while the new document keeps it locked, none of these can change: its clips or captions; its place among the tracks of its kind (it cannot move and no track can move past it); and, for a caption track, its style, including the track position, or its language. A refused save answers 422 with code `track_locked` and writes nothing. Unlocking it in the document allows changes in the same save (owner decision: the editor's autosave combines an Unlock with the next edit). Renaming and hiding stay allowed, as in the editor. A lock is an integrity guard against accidental edits by the owner, not an access control. Restore brings back a whole earlier revision and is not compared.
- **Media references** must be the caller's own **and in the sequence's project**, checked on every save.
  - A media item removed *after* it was placed stays accepted for that sequence, so saving never gets stuck. It is flagged `media_removed`, and previews and renders will refuse it (M7).
  - Other users' media and other projects' media are rejected.
- **Database integrity:**
  - composite `(id, owner_user_id)` foreign keys on `sequences`, `sequence_revisions`, `sequence_media`, `media_derivatives`, `video_analyses`, `transcripts` and `renders`
  - `renders` must name a stored revision
  - triggers make revisions immutable and pinned revisions undeletable
- **Every route:** login required, owner-scoped (404 for other users), CSRF and same-Origin on every change, and `studio:sequence` events go to the owner's room only. Tests are in `tests/test_video_sequences.py`.
- **Jobs:** per-owner limit of 50 waiting jobs (429), fair claiming, per-lane CPU budgets, and time limits that kill a job's processes.

**Deleting and concurrency (after M1, review fixes A–F):**

- Permanent delete marks rows (`purged_at`) and removes files only after the commit; it is refused while a live sequence or a non-cache job uses the file.
- Uploads, job creation and sequence saves re-check the project and every referenced item **inside their own transaction**, so an earlier check cannot go stale (`tests/test_delete_races.py`).
- Stored paths are resolved inside the owning **project** folder (derivatives included); nothing outside it is deleted.

**Derivatives (M2):**

- Preview copies, filmstrips and waveforms are served only to the owner (404 otherwise), with `Cache-Control: private, no-cache` and `nosniff`; the kind comes from an allow-list.
- Their files are validated before commit and resolved inside the media's project folder; a start-up sweep deletes only unreferenced files in `derived/` folders.
- A preview job never attaches derivatives to a file deleted while it ran (re-checked under the write lock).
- FFmpeg for `video.prepare` gets the stored path as an argument (no shell) and fixed filter graphs; no user text reaches FFmpeg.

**Analysis (M4):**

- `POST /media/<mid>/video-analyze` and `GET /media/<mid>/video-analysis` are owner-checked: another user's or a purged item answers 404 (no existence leak); queueing needs CSRF and same Origin; only live video/audio items can be analysed (a removed item's cached result can still be read).
- The job's input is checked inside its creating transaction (owner, project, live) and analysis rows are written with the job owner's id only after re-checking, under the write lock, that the job was not cancelled and the file was not purged. A permanent delete cancels a queued or running analysis (a cache job) instead of being blocked by it, and deletes its `video_analyses` rows (and, since M4, Phase 2's `image_analyses` rows too).
- `DELETE /media/<mid>/video-analysis` (M5 UX corrections) clears a file's cached analysis: owner-checked like the read (another user's or a purged item is 404; video/audio only), CSRF and same Origin required. In one `BEGIN IMMEDIATE` transaction it cancels every waiting or running analysis of that file (the owner's own jobs only) and deletes its `video_analyses` rows. Because the job re-checks its cancel flag under the write lock before storing, a cleared result cannot be written back. It never deletes the file, derivatives, sequences, revisions or Auto Edit plans.
- Both FFmpeg passes take the stored path as an argument (no shell) and fixed filter graphs; no user text reaches FFmpeg. Streamed processes are registered under their job, so only that job's cancel or deadline stops them.
- The Silero VAD model is in the Model Center allow-list: HTTPS from GitHub only, a pinned revision (v5.1.2), size and SHA-256 checked before use, downloaded only by a user click. A file with a wrong hash is ignored.

**Auto Edit (M5):**

- **Plans are data.** Every plan passes `cutplan.validate_plan`:
  - closed schema and allow-listed ops
  - typed, range-checked integers; overlapping removals rejected
  - `reason`, `label` and `measure` are plain text with control characters rejected, and are never used as paths, commands or filter syntax
  - evidence media must be in the sequence, owned, in its project and not purged
  - locked tracks and links split across cut/uncut tracks are refused
  - at most 2,000 ops and 1 MB
  - A future language-model planner could only produce this JSON.
- **Routes:** every plan route is owner-checked (another user's plan, sequence or job answers 404) and needs CSRF and same Origin to change anything.
- **The plan job** re-checks owner, project, live/unpurged media and the base revision at start and again under the write lock before storing; a moved revision stores `stale`, while cancel, sequence delete or purge stores nothing. Its extra `silencedetect` pass takes the stored path as an argument with a fixed graph (the threshold is a validated integer).
- **Apply** needs `confirm: true`, a non-empty, known, duplicate-free op list and `base_revision` equal to both the plan's and the stored revision. It re-checks media inside the same transaction that saves the revision and moves the plan `proposed → applied` with a conditional update, so concurrent apply/apply or apply/discard can never both succeed (tested on two threads).
- **Files and cleanup:** media files are never written (a SHA-256 is checked in the tests). A permanent delete or sequence delete removes the related plans; `video.plan` is a cache job, so a purge cancels it.

**Captions without transcription (M6 S2):**

- **Subtitle uploads** (`.srt`, `.vtt`) are accepted in video and mixed projects only, through the same upload path, size limits and ownership rules as other media. They are text files: never executed, never passed to FFmpeg.
- **`POST /sequences/<sid>/captions/parse`** takes a closed body (`{media_id}` only; anything else is 400). The file must be the caller's, in the sequence's project and of type subtitle (another user's or another project's is 404; any other type 422); at most 2 MB. The parser is a line-based state machine with fixed-shape timestamp patterns (no backtracking-prone regular expressions), strips markup and control/format characters, and returns data only: nothing is saved until the browser applies it as an ordinary validated timeline save.
- **`GET /sequences/<sid>/captions/<track>.<srt|vtt>?revision=N`** is owner-checked (404 otherwise), reads only a stored revision (invalid 422, missing 404), and answers as an attachment with a sanitised file name, `Cache-Control: no-store` and `nosniff`. VTT escapes `& < >`; SRT has no escaping, so cues containing `<…>` are listed in `X-Caption-Warnings` and in the editor.
- **`GET /video/fonts`** (login required) and **`/studio-assets/fonts/<name>`** (public, immutable cache, `nosniff`): only the 24 file names in the manifest (12 families, Regular and Bold) are served; anything else is 404. Each file's size and SHA-256 are checked against `assets/fonts/fonts.json` once, when the server starts (the result is cached for the life of the process); a missing or changed file marks captions' fonts unavailable instead of serving it.
- **ASS writer** (`captions.write_ass`, used by renders from M7): text is cleaned, every `\` is followed by U+2060 (WORD JOINER) so no override tag can be formed, braces become libass's `\{` `\}` escapes, line breaks become `\N`, and only the writer itself adds `{\fn…}` runs. A libass render test shows hostile text (`{\fs200}…`, `\N`, `\h`) drawn literally at the style size on one line. Font names come from the allow-list only.
- **Caption track language** (`timeline.valid_language`): a BCP 47 tag of at most 35 characters (language, optional Script, optional REGION, at most two variants), or a value the S2 rule accepted, so older projects still load. Anything else is refused with 422. It is metadata only: it picks no code path beyond the regional-forms warning.
- **New core dependency:** `regex==2026.11.15`, installed hash-checked (`tools/regex.hash.txt`, `--require-hashes --only-binary=:all:`); a test keeps it equal to the ASR lock's pin. No speech-to-text package or model is installed in S2.

**Audio (M6 S3):**

- **Looped items** are validated like every other timeline field: audio only, speed 1, no link or transition, body 1 s – 10 min, phase below the body, and one 512 MiB budget for all looped bodies (validator, editor and graph builder), so a document cannot ask for unbounded memory.
- **`GET /sequences/<sid>/duck-envelope`** is owner-checked (404 otherwise) and reads stored analyses only; it never starts an analysis.
- **`POST /media/<mid>/extract-audio`** takes an empty JSON body only (anything else 400), is owner-checked (another user's file, or one that is not video or audio, is 404), needs CSRF and same Origin, and allows one active job per source. The original's SHA-256 is checked before and after the copy; if it changed, the job fails and stores nothing. The new file is a normal media row of the same owner and project.
- **The render graph** (`audiograph.py`) has no route in M6. Filter names come from an allow-list and labels are positional; no user text (names, ids, file names) enters the graph or its command files. It refuses `needs_analysis` and loop bodies over budget.

**Transcription (M6 S4):**

- **Packages:** the speech-to-text engine is optional and installed only from `requirements-asr.lock.txt` (every line an exact version with a SHA-256; `--require-hashes --only-binary=:all: --no-deps`, then `pip check`). `asr.py` accepts only the locked versions; another combination is refused unless `AIKINZ_ASR_ALLOW_UNTESTED=1`, and then labelled "Untested combination" in the Captions tab and the capability report. The web process never imports the engine.
- **Models:** Whisper bundles are on the Model Center allow-list as file sets with exact sizes and SHA-256s, downloaded only by a user click, over HTTPS from the listed hosts with every redirect re-checked, at most 2 GiB and only with enough free disk. Files are staged and the bundle is moved into place only when every file checks out; a folder in use is never replaced. openai-whisper is never downloaded; it is used only with an already-present checkpoint whose hash matches its official URL, and is labelled untested.
- **The child process** (`asr_worker.py`) runs with the Hugging Face hub offline and no token, loads only the verified bundle folder, and has PyAV blocked (FFmpeg decodes in the parent's job folder). Its JSON-lines output is validated strictly (types, ranges, monotonic times, words inside segments); anything else fails the job and stores nothing. Cancel, the time limit and a crash kill the whole process tree; the temporary PCM is always removed.
- **Routes** (`/video/transcription`, `/media/<mid>/transcribe`, `/media/<mid>/transcript`, `/sequences/<sid>/captions/from-transcript`): login, owner checks (another user's file or sequence is 404), closed bodies (unknown keys 400), CSRF and same Origin on every change. A transcription session must name the caller's sequence in the file's project. `from-transcript` reads a stored revision and never writes the sequence.
- **Clear versus commit:** clearing a transcript cancels the file's active jobs and deletes its rows in one write transaction; the job re-checks its cancel flag under the same lock before storing, so a cleared transcript is never written back. Purging a file or deleting a project removes its transcripts.
- **Transcript text** becomes caption text only through an ordinary validated timeline save (control and bidi characters stripped, length limits), and reaches libass only through the escaping ASS writer.

**Caption position (M6 amendment A3):** a cue's `pos` and a caption track's `style.pos` are closed objects of finite numbers in 0 … 1, with an optional integer anchor 1–9; anything else is 422. Only the ASS writer turns them into `{\anN\pos(X,Y)}`, at the sequence size, so no position tag can come from caption text.

**One server per port (M6 S4 owner testing):** on Windows the server binds its socket with `SO_EXCLUSIVEADDRUSE`, so a second server cannot share the port (or be reached instead of the current one), and it refuses to start on a taken port. The configured `AIKINZ_HOST` address is added to the Host and Origin allow-lists (wildcards never).

**Rendering (M7):**

- **Graphs:**
  - The video compiler emits only filters in `compiler.ALLOWED_FILTERS`; any other node is refused (`CompileError`).
  - Labels are positional, and numbers are formatted from validated document fields.
  - No user text (sequence, track or file names, caption text, ids) enters a filter script, and tests check this with hostile names and caption text.
  - Caption text reaches FFmpeg only inside an ASS file written by the M6 escaping writer, in the job folder.
  - The runner fills the `subtitles=` file and font paths with `_ffmpeg_filter_path`.
  - Scripts are passed as files (`-/filter_complex`), never on the command line.
- **Routes** (`/video/render-formats`, `/sequences/<sid>/render`, `/sequences/<sid>/renders`, `/sequences/<sid>/preview`, `/previews/<key>`, `/media/<mid>/stabilize`) apply:
  - login and owner checks (another user's sequence or file is 404);
  - closed JSON bodies (unknown keys 400);
  - CSRF and same Origin on every change.
- **Settings:** every setting is re-validated on the server, at queue time and again when the job runs:
  - allow-listed format, quality, resolution, captions and loudness;
  - a range in whole frames inside the sequence;
  - a GIF of at most 60 s and 720 px;
  - at most 3840 × 2160 output pixels.
- **The revision is pinned:** a render reads the pinned, saved revision, never the live document. A clip whose file was removed is 409 `media_removed`; ducking without its analysis is 409 `needs_analysis`.
- **Files:**
  - Renders read originals through `storage.resolve_media` (owner and project checked) and never write them.
  - Work files stay in the job's temporary folder; the export is moved into the project's `exports/` only after the output check.
  - Stabilised versions go to `versions/`.
  - Previews stay in the cache, never in the project.
  - **Deletion while a render runs:** the export is committed only if its sequence and project still exist (not soft-deleted) and the sequence is still in the job's project, checked in the same transaction as the export's media row. Otherwise the moved file is deleted and the transaction rolled back, so no media row and no `renders` row remain, and the job fails. Restart recovery applies the same check: a refused output marks the job interrupted (its file removed) instead of stopping recovery. A project cannot be deleted (soft or permanent) while a render or preview of it is waiting or running (409); the Rendered preview's commit also refuses a deleted sequence.
- **Caches are split by owner:**
  - `cache/render/<owner>/` and `cache/previews/<owner>/`;
  - `GET /previews/<key>` accepts only a 64-character hex key in the caller's own folder, and is served `no-store` and `nosniff`;
  - both caches have size limits and least-recently-used eviction.
- **Limits:**
  - A render's time limit is 30 min + 3 × its length.
  - The preview runs on the light lane (15 min).
  - Cancel and the time limit kill only that job's FFmpeg processes, and a test checks that another user's render keeps running.

## Route table (M8 S1)

Every rule–method pair of the running app (`app.url_map`, methods minus HEAD and OPTIONS): **90 rules, 92 pairs** (89 and 91 before M8 S7-F3 added `POST /api/v2/versions/<vid>/restore`, row 67). Some paths have a separate GET rule and POST rule, so there are 77 distinct paths. `tests/test_security_sweep.py` holds the same table (`CLASSIFICATION`) and fails if the app gains, loses or changes a pair. For every pair:

- **Behaviour.** Every GET is safe: the sweep hashes the database and data folder before and after each GET. Every POST, PUT, PATCH and DELETE is state-changing and needs the CSRF token and the Origin/Referer check above. No view is exempt from CSRF.
- **Ids.** For every id kind a rule takes, another signed-in user gets 404, never 403, and the owner's rows and files are unchanged.
- **Malformed input.** Malformed ids and integers (wrong length, non-hex, `..`, `%2e%2e`, backslash, NUL, numbers above SQLite's 64-bit range) → 400 or 404. Malformed bodies → 4xx with a readable error, never 500.

Classes: `public`; `public-redirect` (a fixed redirect for every caller); `login-page` (signed out: 302 to `/login?next=<path>`); `login-api` (401 JSON); `login-action` (`/logout`). Files: `owner-file` (the caller's media, derivatives, previews and caption exports); `shared-file` (fonts from the manifest, `static/`, the Studio build).

| # | Method | Rule | Class | Ids checked (another user → 404) | Files | Anonymous answer |
|---|---|---|---|---|---|---|
| 1 | GET | `/` | public-redirect | — | none | 302 → `/studio` |
| 2 | GET | `/favicon.ico` | public-redirect | — | none | 301 → `/static/favicon.svg` |
| 3 | GET | `/login` | public | — | none | 200 |
| 4 | POST | `/login` | public | — | none | the form (200 or 302); 400 without a CSRF token |
| 5 | GET | `/register` | public | — | none | 200 |
| 6 | POST | `/register` | public | — | none | the form (200 or 302); 400 without a CSRF token |
| 7 | GET | `/forgot-password` | public | — | none | 200 |
| 8 | POST | `/logout` | login-action | — | none | 302 → `/login` (signed out already); 400 without a CSRF token |
| 9 | GET | `/static/<path:filename>` | public | — | shared-file | 200 for a real file, else 404 |
| 10 | GET | `/studio-assets/fonts/<name>` | public | font | shared-file | 200 for a real file, else 404 |
| 11 | GET | `/studio` | login-page | — | shared-file | 302 → `/login?next=<path>` |
| 12 | GET | `/studio/<path:subpath>` | login-page | — | shared-file | 302 → `/login?next=<path>` |
| 13 | GET | `/api/v2/activity` | login-api | — | none | 401 JSON |
| 14 | GET | `/api/v2/capabilities` | login-api | — | none | 401 JSON |
| 15 | GET | `/api/v2/csrf` | login-api | — | none | 401 JSON |
| 16 | GET | `/api/v2/me` | login-api | — | none | 401 JSON |
| 17 | GET | `/api/v2/settings` | login-api | — | none | 401 JSON |
| 18 | PUT | `/api/v2/settings` | login-api | — | none | 401 JSON |
| 19 | GET | `/api/v2/image/operations` | login-api | — | none | 401 JSON |
| 20 | GET | `/api/v2/models` | login-api | — | none | 401 JSON |
| 21 | POST | `/api/v2/models/<name>/download` | login-api | model | none | 401 JSON |
| 22 | POST | `/api/v2/models/<name>/remove-superseded` | login-api | model | none | 401 JSON |
| 23 | GET | `/api/v2/video/fonts` | login-api | — | none | 401 JSON |
| 24 | GET | `/api/v2/video/render-formats` | login-api | — | none | 401 JSON |
| 25 | GET | `/api/v2/video/transcription` | login-api | — | none | 401 JSON |
| 26 | GET | `/api/v2/jobs` | login-api | — | none | 401 JSON |
| 27 | GET | `/api/v2/jobs/<jid>` | login-api | job | none | 401 JSON |
| 28 | POST | `/api/v2/jobs/<jid>/cancel` | login-api | job | none | 401 JSON |
| 29 | POST | `/api/v2/jobs/<jid>/retry` | login-api | job | none | 401 JSON |
| 30 | GET | `/api/v2/projects` | login-api | — | none | 401 JSON |
| 31 | POST | `/api/v2/projects` | login-api | — | none | 401 JSON |
| 32 | GET | `/api/v2/projects/<pid>` | login-api | project | none | 401 JSON |
| 33 | PATCH | `/api/v2/projects/<pid>` | login-api | project | none | 401 JSON |
| 34 | DELETE | `/api/v2/projects/<pid>` | login-api | project | none | 401 JSON |
| 35 | GET | `/api/v2/projects/<pid>/derivatives` | login-api | project | none | 401 JSON |
| 36 | POST | `/api/v2/projects/<pid>/media` | login-api | project | none | 401 JSON |
| 37 | GET | `/api/v2/projects/<pid>/removed` | login-api | project | none | 401 JSON |
| 38 | GET | `/api/v2/projects/<pid>/sequences` | login-api | project | none | 401 JSON |
| 39 | POST | `/api/v2/projects/<pid>/sequences` | login-api | project | none | 401 JSON |
| 40 | GET | `/api/v2/media/<mid>` | login-api | media | none | 401 JSON |
| 41 | DELETE | `/api/v2/media/<mid>` | login-api | media | none | 401 JSON |
| 42 | GET | `/api/v2/media/<mid>/analysis` | login-api | media | none | 401 JSON |
| 43 | POST | `/api/v2/media/<mid>/analyze` | login-api | media | none | 401 JSON |
| 44 | GET | `/api/v2/media/<mid>/derivatives` | login-api | media | none | 401 JSON |
| 45 | GET | `/api/v2/media/<mid>/derivatives/<kind>` | login-api | media, derivative | owner-file | 401 JSON |
| 46 | POST | `/api/v2/media/<mid>/edits` | login-api | media | none | 401 JSON |
| 47 | POST | `/api/v2/media/<mid>/export` | login-api | media | none | 401 JSON |
| 48 | POST | `/api/v2/media/<mid>/extract-audio` | login-api | media | none | 401 JSON |
| 49 | GET | `/api/v2/media/<mid>/file` | login-api | media | owner-file | 401 JSON |
| 50 | GET | `/api/v2/media/<mid>/metadata` | login-api | media | none | 401 JSON |
| 51 | POST | `/api/v2/media/<mid>/plan` | login-api | media | none | 401 JSON |
| 52 | POST | `/api/v2/media/<mid>/prepare` | login-api | media | none | 401 JSON |
| 53 | POST | `/api/v2/media/<mid>/preview` | login-api | media | none | 401 JSON |
| 54 | POST | `/api/v2/media/<mid>/restore` | login-api | media | none | 401 JSON |
| 55 | POST | `/api/v2/media/<mid>/stabilize` | login-api | media | none | 401 JSON |
| 56 | GET | `/api/v2/media/<mid>/stabilize` | login-api | media | none | 401 JSON |
| 57 | POST | `/api/v2/media/<mid>/transcribe` | login-api | media | none | 401 JSON |
| 58 | GET | `/api/v2/media/<mid>/transcript` | login-api | media | none | 401 JSON |
| 59 | DELETE | `/api/v2/media/<mid>/transcript` | login-api | media | none | 401 JSON |
| 60 | GET | `/api/v2/media/<mid>/usage` | login-api | media | none | 401 JSON |
| 61 | GET | `/api/v2/media/<mid>/versions` | login-api | media | none | 401 JSON |
| 62 | GET | `/api/v2/media/<mid>/video-analysis` | login-api | media | none | 401 JSON |
| 63 | DELETE | `/api/v2/media/<mid>/video-analysis` | login-api | media | none | 401 JSON |
| 64 | POST | `/api/v2/media/<mid>/video-analyze` | login-api | media | none | 401 JSON |
| 65 | PATCH | `/api/v2/versions/<vid>` | login-api | version | none | 401 JSON |
| 66 | DELETE | `/api/v2/versions/<vid>` | login-api | version | none | 401 JSON |
| 67 | POST | `/api/v2/versions/<vid>/restore` | login-api | version | none | 401 JSON |
| 68 | GET | `/api/v2/plans/<pid>` | login-api | plan | none | 401 JSON |
| 69 | POST | `/api/v2/plans/<pid>/apply` | login-api | plan | none | 401 JSON |
| 70 | POST | `/api/v2/plans/<pid>/discard` | login-api | plan | none | 401 JSON |
| 71 | POST | `/api/v2/plans/<pid>/preview` | login-api | plan | none | 401 JSON |
| 72 | POST | `/api/v2/plans/<pid>/sequences` | login-api | plan | none | 401 JSON |
| 73 | GET | `/api/v2/previews/<key>` | login-api | preview | owner-file | 401 JSON |
| 74 | GET | `/api/v2/sequences/<sid>` | login-api | sequence | none | 401 JSON |
| 75 | PATCH | `/api/v2/sequences/<sid>` | login-api | sequence | none | 401 JSON |
| 76 | DELETE | `/api/v2/sequences/<sid>` | login-api | sequence | none | 401 JSON |
| 77 | GET | `/api/v2/sequences/<sid>/captions/<track_id>.<fmt>` | login-api | sequence, track, format | owner-file | 401 JSON |
| 78 | POST | `/api/v2/sequences/<sid>/captions/from-transcript` | login-api | sequence | none | 401 JSON |
| 79 | POST | `/api/v2/sequences/<sid>/captions/parse` | login-api | sequence | none | 401 JSON |
| 80 | GET | `/api/v2/sequences/<sid>/duck-envelope` | login-api | sequence | none | 401 JSON |
| 81 | POST | `/api/v2/sequences/<sid>/duplicate` | login-api | sequence | none | 401 JSON |
| 82 | GET | `/api/v2/sequences/<sid>/plan-preflight` | login-api | sequence | none | 401 JSON |
| 83 | GET | `/api/v2/sequences/<sid>/plans` | login-api | sequence | none | 401 JSON |
| 84 | POST | `/api/v2/sequences/<sid>/plans` | login-api | sequence | none | 401 JSON |
| 85 | POST | `/api/v2/sequences/<sid>/preview` | login-api | sequence | none | 401 JSON |
| 86 | POST | `/api/v2/sequences/<sid>/render` | login-api | sequence | none | 401 JSON |
| 87 | GET | `/api/v2/sequences/<sid>/renders` | login-api | sequence | none | 401 JSON |
| 88 | POST | `/api/v2/sequences/<sid>/renders/delete` | login-api | sequence | none | 401 JSON |
| 89 | POST | `/api/v2/sequences/<sid>/restore` | login-api | sequence | none | 401 JSON |
| 90 | GET | `/api/v2/sequences/<sid>/revisions` | login-api | sequence | none | 401 JSON |
| 91 | GET | `/api/v2/sequences/<sid>/revisions/<int:rev>` | login-api | sequence, revision | none | 401 JSON |
| 92 | PUT | `/api/v2/sequences/<sid>/timeline` | login-api | sequence | none | 401 JSON |

**Socket.IO** (`/socket.io/`, not in `url_map`): login required (no session → refused); a handshake with a foreign `Origin` is refused; `studio:job` events go only to the room `user:<id>`; a room join or subscribe sent by the client does nothing (`tests/test_socket_origin.py`, against a running server).

## Known remaining risks

See `docs/PHASE1_REPORT.md` → "Remaining security risks" for the earlier list. Added or confirmed in M8 S1:

| Risk | Severity (local-first) | Note |
|---|---|---|
| A state-changing request with **neither `Origin` nor `Referer`** is accepted when it carries a valid CSRF token | Low | Intended for non-browser clients. A browser sends `Origin` on every cross-site POST, and the token cannot be read cross-site. Without a token the request is refused. |
| `/studio/<path>` answers 200 with the app shell for unknown paths, including traversal attempts | Low (no file outside the build folder is served) | Accepted exception (S1 review). Tested to return exactly `index.html`, or exactly the not-built page. |
| Werkzeug development server; no login rate limit; minimum password length 6 | Low on localhost; higher while a quick-tunnel link is shared (anyone with the link can try passwords and register) | Unchanged (PHASE1_REPORT §8). Sharing is optional and owner-started; see "Sharing through a quick tunnel". |
| No backup is made before a migration, and the app has no backup feature | Data risk, not access | Recorded (Q14); no backup feature in M8. Each migration runs in a transaction and rolls back on failure; a migration that succeeds but writes wrong data is not protected. M8 S8 shows that on the four historical databases (M3, M5, M6, M7 fixtures) the migrations to 0008 lose no row and change no owner: evidence for those databases only, not a backup. |
| Open dependency advisories (M8 S2 audit, `docs/audits/m8-audit.json`): **filelock 4.2.11** in the optional ASR lock, 34 advisories (30 found by pip-audit, 4 only by the manual GitHub check), all about lock files another local account can reach; **rembg 2.0.88**, GHSA-jx9g-mfxq-7hgv, in the `rembg s` HTTP server's session cache | Low on a single-user Windows machine; no AI Kinz code path found that reaches either | filelock: re-lock to 4.4.2 on or after 2026-12-25 (Q4 option A). rembg: **accepted for this checkpoint** (owner decision, S2 review). The advisory stays open against installed rembg 2.0.88; AI Kinz never starts `rembg s` and uses the library directly with its own shared U2Net session; no upgrade in S2. Reassess at S7's fresh audit, or earlier if the app starts using that server path. One row per advisory in `PHASE3_REPORT.md`, M8 S2. npm: 0 advisories. **Recorded again before the re-lock (M8 S7, 2026-12-16, not judged):** `docs/audits/m8-s7-audit-pre-relock-final.json` gives the same 35 rows. Nothing is new and nothing is gone. Both stay open until the re-lock and the judged audit after it. |
