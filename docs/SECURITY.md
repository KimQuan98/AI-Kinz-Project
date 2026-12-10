# AI Kinz: Security Model (Phases 1–3; Phase 3 up to M7)

AI Kinz is a **local-first** app. The server binds to `127.0.0.1` by default, and accounts are stored on this computer. Binding to localhost is not treated as protection on its own: every request is also checked for login, CSRF token and origin.

## Request protections (`studio_api/security.py`)

| Protection | Applies to | Notes |
|---|---|---|
| Login required | `/api/*`, `/files/*`, `/preview/*`, `/studio`, Socket.IO | Anonymous API calls get `401`. Pages redirect to `/login`. |
| CSRF token (Flask-WTF) | Every POST, PUT, PATCH and DELETE | Studio: token from `GET /api/v2/csrf`. Login and register forms: hidden field. |
| Host allow-list | All requests | `127.0.0.1:<port>`, `localhost:<port>`, the specific address in `AIKINZ_HOST` (an IPv6 address in brackets, e.g. `[::1]:<port>`; never a wildcard such as `0.0.0.0` or `::`), plus `AIKINZ_ALLOWED_HOSTS`. Allowed origins are `http://` plus each of these. Blocks DNS rebinding. |
| Origin / Referer check | State-changing requests | Must match an allowed origin. The Vite dev origin is allowed only with `AIKINZ_DEV=1`. |
| Socket.IO | Connections | CORS limited to allowed origins (never `*`). The connection is refused without a login. Events go only to the room `user:<id>`. |
| Session cookies | All | HttpOnly and SameSite=Lax. Signed with a per-installation secret in `<data dir>/secret_key`, never stored in the repo. |
| Post-login redirect | `/login?next=` | Only same-site relative paths are followed. |
| Security headers | All responses | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`. |

## Files and paths

- **The browser never sends file paths.** Studio media is addressed by server-generated IDs.
- **Path containment.** Every stored path is resolved and must stay inside `media/<owner>/<project>/`.
- **Content validation.** Uploads are checked by their real content, not their extension:
  - images: Pillow decode, with a pixel limit
  - audio and video: FFmpeg container check plus a decode of the first 2 seconds
  - subtitles: UTF-8 and structure check
  - limits on size (`AIKINZ_MAX_UPLOAD_MB`), duration (`AIKINZ_MAX_DURATION_S`) and pixels (`AIKINZ_MAX_IMAGE_PIXELS`), and a timeout on each check (`AIKINZ_PROBE_TIMEOUT_S`)
- **FFmpeg filter paths** are escaped at both FFmpeg levels by `processors._ffmpeg_filter_path`. All subprocesses use argument lists (`shell=False`).

## Ownership

Every Studio record (project, media, version, job, job input, setting) has an `owner_user_id`, taken **only** from the logged-in session. Composite `(id, owner_user_id)` foreign keys stop one user's record from pointing at another user's data.

**The removed v1 web app** (removed 2026-12-03, with its `/api/*`, `/files/*` and `/preview/*` routes, which now answer 404). Its files in `Desktop\aikinz_output\` and `Desktop\aikinz_gen\` stay untouched on disk and are not served over HTTP to anyone.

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

## Known remaining risks

See `docs/PHASE1_REPORT.md` → "Remaining security risks".
