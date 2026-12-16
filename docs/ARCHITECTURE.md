# AI Kinz: Architecture (Phase 3 in progress: M1–M7 formally accepted; M8 in progress: S1–S6 and S8 formally accepted, S7 in progress)

```
 Browser
  ├─ /            redirects to /studio
  └─ /studio      AI Kinz Studio (React, static/studio/)    ──► /api/v2/* (studio_api blueprint)
        ▲ Socket.IO (same origin, logged in, room user:<id>): studio:job + studio:sequence

 web_server.py  Flask + Flask-SocketIO, binds 127.0.0.1
  ├─ auth.py                 login/register (aikinz_users.db, unchanged schema)
  ├─ studio_api/security.py  CSRF, Host/Origin checks, login guard
  ├─ studio_api/__init__.py  init_studio(): migrations, /api/v2, /studio, job worker
  │    ├─ api.py             projects, media, jobs, settings, capabilities, activity
  │    ├─ db.py + migrations/  studio.db (WAL, foreign keys, atomic versioned migrations)
  │    ├─ sockets.py         Socket.IO login check, per-user rooms, studio:* events
  │    ├─ storage.py         media/<owner>/<project>/…, tmp/<job>/, logs/
  │    ├─ media_validation.py content checks (Pillow / FFmpeg)
  │    ├─ capabilities.py    honest installed-feature and hardware report (transcription from video/asr.report)
  │    ├─ models.py          allow-listed, hash-verified model downloads (Model Center)
  │    ├─ image_api.py       Image Studio routes (analyse, plan, preview, edits, versions, export)
  │    ├─ image/             analysis → planner → plan (validator) → engine/pipeline → jobs
  │    ├─ video_api.py       Video Studio routes (sequences, saves, revisions, restore)
  │    ├─ video/             timebase (frame maths) · timeline (schema v1 validator) · sequences (persistence)
  │    │                     graphemes · fonts (manifest, cmap) · subtitles (SRT/VTT) · captions (rules, ASS writer)  [M6 S2]
  │    │                     loops · duck · audiograph · extract_audio                                         [M6 S3]
  │    │                     asr (engines, models) · asr_worker (child) · transcribe (job) · transcript_merge   [M6 S4]
  │    └─ jobs/              repository (state machine, fair claiming, recovery), runner (2 lanes), procs (FFmpeg)
  ├─ studio_api/serving.py   one server per port (SO_EXCLUSIVEADDRUSE on Windows), start-up line with pid and version
  └─ processors.py / generator.py   processing engine

 The original v1 web app and the PyQt6 desktop app were removed on 2026-12-03 (still in git history).
 Their routes answer 404 and no live code refers to them (tests/test_retired_ui.py, M8 S7).
 tools/  lock_asr.py (ASR lock, 14-day rule) · run_audits.py (dependency audits) · make_historical_fixtures.py
```

## Integration and hardening (Phase 3, M8)

M8 added no feature. It tested the whole app and corrected what the tests found. Details and evidence are in `PHASE3_REPORT.md` ("M8: …" sections) and the plan in `PHASE3_M8_PLAN.md`. What changed in the code:

- **Requests (S1):**
  - `/logout` is a POST with the CSRF token. `Origin: null` is refused (403) on state-changing requests.
  - JSON bodies must be objects (`api.json_object()`), and wrong-typed fields are refused, not converted.
  - Revision numbers outside SQLite's 64-bit range give a 4xx.
  - Windows path aliases are refused in `/static/`, `/studio/` and `storage.resolve_media` (`storage.unsafe_segment`).
  - Every route is listed in `SECURITY.md`, one row per rule and method.
- **Timeline saves (S2):** `PUT /timeline` refuses any change to a track that is locked in the stored revision. That covers its items, its place, its caption style and its language. An explicit unlock in the same save is allowed.
- **Scope labels (S2):** Phase 4 items carry `phase=4` in the capability report. `subtitles` reports the libass check.
- **`processors.remove_silence` (S2):** it keeps pieces only around sound, joins them in order, copies an all-silent input, and removes the output of a failed FFmpeg run.
- **Dependencies (S2, S7):**
  - `tools/lock_asr.py` judges the 14-day release rule against the committed baseline.
  - `tools/run_audits.py` runs npm audit and pip-audit from a separate, version-pinned audit environment, and reads the upstream GitHub advisories by hand. It keeps the two kinds of result apart. It exits 1 if any part, the manual check included, did not complete (S7-F4).
- **Quick preview (S3):** `twoPlayer.ts` seeks a paused picture only when it is more than 1 ms off (`pictureNeedsSeek`). It reloads an element whose source changed, also within the same clip (`Slot.src`).
- **Render (S4):**
  - subtitle language tags are mapped per container (`render.container_language`);
  - crops are exact (`:exact=1`);
  - a mix too loud for the loudness pass gets a headroom gain and is measured again (`render.needs_headroom`, `headroom_gain_db`).
- **Sign-in pages (S5, S6):**
  - Bootstrap 5.3.3 and Bootstrap Icons 1.11.3 are served from `static/vendor/`, with `SHA256SUMS`; no CDN.
  - The pages pass the keyboard and accessibility checks of S6.
- **Recovery (S8):**
  - Jobs changed by start-up recovery are sent to their owner when the owner's socket connects (`sockets.remember_recovered`).
  - Each job's processes run in a Windows Job Object with `KILL_ON_JOB_CLOSE` (`jobs/procs.py`), so they end when the server process dies.
  - A removed file's clips show as missing at once.
- **Keyboard and accessibility (S6):**
  - The pages announce saves, renders and deletions through persistent live regions.
  - Every progress bar has a name.
  - A failed move of a render's finished output into the project folder is described without paths (`JobType.plain_output_write_error`, set for `video.render` only).
- **Desktop leftovers (S7):** the PyInstaller-bundle FFmpeg lookup is removed from `processors.py` and `generator.py`. FFmpeg comes from `imageio_ffmpeg`, else PATH.
- **Tests added in M8:**
  - historical projects from M3, M5, M6 and M7 (`tests/fixtures/historical/`, made by `tools/make_historical_fixtures.py`);
  - restart and recovery tests;
  - the whole-flow, parity, keyboard, accessibility and performance browser suites in `tests/e2e/`.

No database schema or migration changed in M8.

## Data locations

| Data | Default location | Override |
|---|---|---|
| Studio database, media, temp files, logs, installation secret | `%USERPROFILE%\.aikinz\` | `AIKINZ_DATA_DIR` |
| User accounts | `video_editor\aikinz_users.db` | `AIKINZ_USERS_DB` |
| Files made by the removed v1 web app (left in place, no longer used or served) | `Desktop\aikinz_output\`, `Desktop\aikinz_gen\`, `%TEMP%\aikinz_uploads\` | — |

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
  - Nothing is re-run automatically. Retry is owner-only and creates a new attempt (a new job row linked by `retry_of_job_id`). Exception, after M7: a render (`video.render`, `repository.RETRY_IN_PLACE`) is retried as the same job, queued again with its attempt number raised, so its history entry and output target stay the same and racing requests queue one attempt.
- **Cancel** is owner-only. It kills only that job's FFmpeg processes, which are tracked per job.

## Job types

| Type | Registered by | Output |
|---|---|---|
| `image.edit` | `studio_api/image/jobs.py` | A new version (`role=version`, `versions/`) **plus** a `versions` row in the same transaction. Recovery writes it too. |
| `image.export` | `studio_api/image/jobs.py` | An export file (`role=export`, `exports/`) in JPG, PNG, WEBP or TIFF |

Video job types are added in the milestone that implements each one (`studio_api/video/jobs.py` lists them), so no job type exists that cannot really run. Registered after M7:

| Type | Lane | Output | Milestone |
|---|---|---|---|
| `video.prepare` | light | derivatives (preview copy, filmstrip, waveform) | M2 |
| `video.analyze` | light | data (`video_analyses`) | M4 |
| `video.plan` | light | data (`cut_plans`) | M5 |
| `video.extract_audio` | heavy | media (a new audio file in the same project) | M6 S3 |
| `video.transcribe` | heavy | data (`transcripts`) | M6 S4 |
| `video.preview` | light | data (the result names a file in the per-owner preview cache; no media row) | M7 |
| `video.render` | heavy | media (an export, `role=export`, `exports/`) plus a `renders` row in the same transaction | M7 |
| `video.stabilize` | heavy | media (a version, `role=version`, `versions/`) plus a `versions` row labelled "Stabilised" | M7 |

A job type may name its output media type from its config (`JobType.media_type_for`): a render is a video, an audio file or an image (GIF) depending on the format. Validation and restart recovery use the same answer.

## Rendering (Phase 3, M7)

One pipeline serves Rendered preview and the final export (`studio_api/video/`):

1. **`compiler.py` (pure, no I/O):** a saved timeline revision → a `Plan` of segments. Each segment has its FFmpeg filter script, its inputs (file, seek, length) and its caption tracks. Every filter name comes from `ALLOWED_FILTERS`; labels are positional; no user text enters a graph. Timing follows the frame grid of `timebase.py`:
   - an item covers frames [S, E);
   - a transition of d frames covers [C − L, C + R), where L = ⌊d/2⌋ and R = d − L;
   - each output frame shows the source frame nearest its time (`setpts` with a half-frame shift, then `fps=…:round=up`, `tpad`, `trim`);
   - the first video track in the document is on top;
   - per clip: crop → rotate → fit → scale about the centre → offset, then opacity; tracks are joined with `xfade`, gaps are transparent, and everything is laid over the background colour;
   - captions are burned in with `subtitles=` (libass, bundled fonts) from the M6 ASS writer.
2. **Segments:**
   - boundaries never fall inside a transition and prefer clip edges;
   - at most 40 inputs, 60 s (final) or 10 s (preview) per segment;
   - each segment is an MP4 encoded with a closed GOP;
   - the cache key is a SHA-256 over the compiler and render versions, the FFmpeg binary, the script, the frame range, the size and rate, each input's file SHA-256, seek and length, the encoder settings, and the ASS and font hashes;
   - a cached segment is reused only if its frame count is right;
   - segments are joined with the concat demuxer and stream copy. Raw H.264 with B-frames gave misordered timestamps; MP4 segments gave every frame once, at a constant step (measured).
3. **Audio:** the accepted M6 graph (`audiograph.py`) renders the whole range to one WAV, cached by key: gain, mute and solo, fades, speed, denoise, analysis-based ducking (409 `needs_analysis` without it), audio crossfades, master gain, two-pass `loudnorm` and the limiter. M7 adds audio crossfades: the outgoing clip runs R samples past the cut and the incoming one starts L samples early, with triangular fades over d. Without a crossfade the graph is unchanged. More than 32 heard clips are first summed per track in groups of at most 32 into cached float WAVs that hold only the render range (§4.3 item 5), so no FFmpeg graph has more than 32 inputs; at 32 or fewer the graph is the M6 one.
4. **Mux:** the video is copied, and the audio is encoded once for the format. Soft subtitles are SRT in MP4 and MOV, or WebVTT in WebM. A GIF uses the existing `processors` palette export at 15 fps, with the long side at most 720 px.
5. **Output check** (`render.check_output`), before the runner's atomic move:
   - streams, duration (within one frame or 0.1 s), size, frame rate and exact frame count;
   - subtitle stream count;
   - a clean decode of the first and last second;
   - not silent when the timeline has sound.

**Formats** (`render.FORMATS`): MP4 H.264 + AAC (High, Standard or Small), MP4 H.265, WebM VP9 + Opus, MOV ProRes 422, M4A, WAV, MP3 and GIF (at most 60 s). Each render can set its resolution (short side; the sequence's shape is kept; at most 4K pixels), range, captions (burn, soft or none) and loudness.

**Lifecycle:**
- `POST /sequences/<sid>/render` pins the revision and queues the job with the revision's media as inputs, so the render always reads that frozen document.
- `_on_commit` names the export "<sequence> (rev N).ext", inserts the `renders` row and copies the stats into `jobs.result_json`.
- Cancel kills only that job's processes.
- Restart recovery marks an unfinished render interrupted, and a retry reuses the cached segments.
- The commit (`_on_commit`, same transaction as the export's media row) refuses an export whose sequence was soft-deleted or whose project was deleted while it rendered: the moved file is removed, no rows remain and the job fails. Recovery treats such a refusal as interrupted.
- `GET /sequences/<sid>/renders` is the history.
- `POST /sequences/<sid>/renders/delete` (`{job_ids}`, Export manager) deletes finished renders from the history, all or none. A waiting or running render is refused (409 `still_running`). A done render's export is deleted permanently through `media_delete.purge_in_tx`, with the same checks as "Delete permanently": it is refused (409 `in_use`) while a sequence or a running job uses the file, and the files are removed after the commit. The job row stays, with `jobs.dismissed_at` set (migration 0007); a deleted render cannot be retried. The older attempts of a deleted render (a `retry_of_job_id` chain from before the in-place retry, of which the history lists only the newest) are deleted with it, and migration 0008 marks those of renders deleted before that. An attempt that has a newer attempt is never queued again (409 `superseded`; `requeue_in_tx` also checks it).

**Caches:**
- `<data>/cache/render/<owner>/` (10 GB by default, `AIKINZ_RENDER_CACHE_MB`);
- `<data>/cache/previews/<owner>/` (2 GB by default);
- least recently used files are evicted after each job.

A preview file is named by a key derived from its segment and audio keys. An existing file with the same key is kept, not replaced, because a player may have it open (Windows).

**Stabilise** (`stabilize.py`): two `vidstab` passes in the job folder, H.264 output, and the audio copied when MP4 can hold it. The original is never written.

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
cut_plans            Auto Edit plans: CutPlan JSON, report, status proposed/applied/discarded/stale (video.plan, M5)
transcripts          transcript per media item and request key (migration 0006)  (video.transcribe, M6)
renders                                                                           (filled from M7)
```

**Saving:** `PUT /api/v2/sequences/<sid>/timeline` with `base_revision` works in four steps:

1. `timeline.validate_timeline()` checks the whole document against a media lookup restricted to the owner and the sequence's project.
2. One transaction checks the revision, writes `sequences`, inserts the revision row and rebuilds `sequence_media`.
3. If the base revision is stale, nothing is written and the response is 409 with the current copy.
4. `studio:sequence` tells the owner's other tabs.

**Browser:** `features/video/useSequence.ts` does the following:

- autosaves 1.5 s after the last change, one request at a time
- queues manual saves (Save, Ctrl+S, an import's pinned checkpoint) in order in `checkpointQueue.ts`: one asked for during another save runs after it on the latest document with its own label, a failed one is retried as itself, and a conflict pauses the queue (M6 S2 follow-up)
- shows Saved / Unsaved / Saving / retrying
- shows the conflict dialog
- sends a best-effort keepalive save when the tab is hidden or closed

Frame maths (`video/timebase.py` and `features/video/time.ts`) is integer-only and shared through `tests/fixtures/timeline/`.

**Editing (M3):** every edit is a pure command in `features/video/commands.ts` (document in → new document out). `useSequence` keeps earlier documents for undo/redo and autosaves the result; the server re-validates every save. The TS `check()` mirrors the server's clip rules, and the command results in `tests/fixtures/timeline/commands/` are validated by pytest unchanged, so the two sides cannot drift apart. `TimelinePanel` only previews a command while dragging and commits it on release. Zoom maths is in `zoom.ts` (pointer-anchored); zoom and scroll are per-sequence browser preferences, never revisions. `QuickPreview` plays the timeline from the M2 preview copies using the rules in `playback.ts`.

**Analysis (M4):** `video.analyze` is a light-lane, data-only job (`studio_api/video/analyze.py`). `analysis.py` runs two FFmpeg passes through the job's tracked processes: the picture pass on the preview copy (scdet, blackdetect, freezedetect, cropdetect, plus 10 fps grey frames streamed to OpenCV phase correlation for shake and to confirm cuts), and the sound pass on the original (silencedetect, ebur128, native-rate samples streamed for clipping, 16 kHz PCM for 50 ms RMS windows and optional Silero VAD in `vad.py`). Raw frames and samples stream through `procs.run_ffmpeg_stream`, so long files need no large temporary files (only the 16 kHz PCM, ≈ 2 MB per minute, and the filter log). The PCM is memory-mapped and processed 60 s at a time (RMS windows and Silero VAD), and the picture log is parsed line by line, so memory stays flat with length (measured: +21 MB private from 16 min to 4 h). The result and the job's completion are written in one transaction after re-checking cancel and purge; `GET /media/<mid>/video-analysis` reads the row for the current `ANALYZER_VERSION`. The browser (`useAnalysis`, `AnalysisPanel`, `analysisMarks`) shows findings and draws ranged ones on the clips, mapping source time through each clip's in point and speed. Since the M5 UX corrections the Analyze tab can cancel a running analysis (the owner-only job cancel) and clear a cached result (`DELETE /media/<mid>/video-analysis`, which cancels and deletes in one transaction); the timeline draws the marks only when "Show analysis marks" is on (a per-sequence browser setting, hidden by default, never a revision). Each clip is its own stacking context (`isolation: isolate`): thumbnails and waveform, then the marks, then the filename label, then the resize handles, so marks move with the clip during drags and trims but never cover its label. The playhead line is click-through; dragging it is decided by the existing handlers (`playheadDrag.ts`): the ruler and empty lanes scrub, a clip is edited unless Alt is held (then it scrubs), so no overlay can intercept media dropped from the bin.

**Auto Edit (M5, `PHASE3_M5_PLAN.md`):**
- **Plans (`cutplan.py`, pure):** a CutPlan is a closed, allow-listed JSON document (`validate_plan`). `apply_plan` is the ONE applier, used by both preview and apply. All op times are in the base revision's coordinates; enabled removals form one sorted, disjoint list on the frame grid (`timebase`, halves round up), and one mapping `m(t)` places everything that survives.
  - `ripple_tracks` (plan level) is the only list of tracks that are cut. Music is excluded by default, so it keeps its times, and the sequence keeps its length with an audio-only tail.
  - Caption cues and markers are remapped. Transitions survive only if still valid.
  - `apply_keep_only` builds a short-form sequence from all tracks, starting at 0.
- **Planners (`planner.py`, pure):** rules over the analysis `planning` series. Times where any covering dialogue or effects clip has sound are never cut; gaps with no clip are neutral, and unmeasured times are never cut. Dead air uses the top visible picture. Short-form scoring is a deterministic, min–max normalised weighted sum.
- **Job (`plan_job.py`):** `video.plan` is a light-lane, data-only job with no media inputs. It takes a sequence revision and is deduplicated by a `plan_key` over parameters, versions and models. It re-checks owner, project, media and revision at start and in `on_commit`; if the revision moved, the plan is stored as `stale`.
  - A non-default silence threshold runs one extra tracked `silencedetect` pass.
  - 9:16 framing samples YuNet (`faces.py`) inside each clip's own source range.
- **Applying** is one `BEGIN IMMEDIATE` transaction: `save_in_tx` writes reason `plan`, then a conditional `UPDATE … WHERE status='proposed'`. New short-form sequences use `create_in_tx`.
- **Browser:**
  - `useAutoEdit` and `AutoEditPanel` (asks `plan-preflight` first, then plans).
  - Plan shading on the timeline (`planOverlay.ts`); "Show result" is read-only.
  - Horizontal virtualisation (`virtual.ts`: only clips, cues, ticks and filmstrip tiles in the visible window plus one viewport each side).
  - Quick preview with two picture elements (`twoPlayer.ts`: idle element pre-loaded and pre-rolled before the next cut, exactly one visible).

**Captions without transcription (M6 S2, `PHASE3_M6_PLAN.md` §3–§4):**
- **Text rules, both sides:** a character is one extended grapheme cluster (`video/graphemes.py` with `regex` `\X`; `captionRules.ts` with `Intl.Segmenter`). Reading rules (lines, characters per line, 1–7 s, 17 characters/s) and font warnings are warnings only. `tests/fixtures/captions/{grapheme_corpus,warnings}.json` are checked by pytest and vitest, so the two sides cannot drift.
- **Fonts:** `assets/fonts/` holds 12 OFL families, Regular and Bold each (Inter, the default; Roboto, Open Sans, Lato, Montserrat, Poppins, Nunito Sans, Noto Sans; Oswald; Merriweather, Playfair Display; Noto Sans SC), recorded with size, SHA-256, source, menu group, coverage and the libass measurement in `fonts.json` (`tools/build_font_manifest.py`). `video/fonts.py` reads the cmaps (formats 4 and 12) and computes fallback runs: the style font, then Noto Sans SC, else "not covered". The browser declares the same files as `@font-face` faces named "AIKinz Caption …" and fetches a face only when it is needed (`captionFonts.ts`: `useCaptionFaces`): the faces the visible captions use (Noto Sans SC only when some text falls back to it) and the style panel's sample. The overlay says when a face is still loading or failed.
- **Language:** `captionLanguages.ts` holds the Language menu (common languages; "Other…" for any BCP 47 code), the tag check (mirrors `timeline.valid_language`) and the regional-forms rule (mirrors `fonts.regional`). The language is metadata for warnings; nothing translates or detects speech.
- **Import/export:** `video/subtitles.py` parses SRT/VTT into frame-snapped cues plus a fix report and writes SRT/VTT. Import is parse (server) → `replaceCues` or `addCuesAtOffset` (browser command, one undo step) → a pinned manual revision labelled "Captions imported from …".
- **Editing:** `captionCommands.ts` holds pure commands (add, delete, text, times, lane drag, grapheme-safe split, merge, replace, styles, language), mirrored by the server validator. `CaptionEditor` (Captions tab) has the virtualised cue list, import/export and `CaptionStylePanel`; `TimelinePanel` drags and trims cues on the caption lane: the body moves a cue, and its start and end handles (named sliders; ←/→ one frame, Shift one second) trim it. On a cue narrower than 21 px the handles sit just outside its edges, so the cue keeps its true width.
- **Preview geometry:** `overlayGeometry.ts` follows the ASS file the writer makes: PlayRes is the sequence size, so lengths scale by frame height ÷ sequence height; each font run is sized by its own family's measured ASS→CSS ratio (libass sizes a font so that winAscent + winDescent equals the font size); no automatic wrapping. The e2e measures the overlay's cap height against a libass render of the same ASS (within ±3%).
- **ASS writer:** `captions.write_ass` (used by renders from M7) writes one style per track and `{\fn…}` runs for the fallback font; see SECURITY.md for the escaping order.

**Audio (M6 S3, `PHASE3_M6_PLAN.md` §5.3, §6):**
- **Looped items** (`video/loops.py`, `features/video/loops.ts`, checked against the same fixtures): an audio item may carry `loop: {length_us, phase_us}` (schema version still 1). All loop maths is in integer samples; every edit reduces to one `loop_piece(item, a, b)`, also used by the Auto Edit applier. The looped bodies share one 512 MiB budget, checked by the validator, the editor and the graph builder.
- **Mixer** (`AudioMixer.tsx`): a strip per audio track (role, fader, Mute, Solo, meter), master gain and meter, the selected clip's volume, mute, noise reduction and loop, and Extract audio. Every change is one undoable command. Loudness target, limiter and noise reduction are saved and labelled as heard in M7.
- **Analysis-based ducking** (`video/duck.py`, `features/video/duck.ts`): an envelope computed from stored M4 analyses of audible, overlapping dialogue (Silero speech when every relevant clip has it, otherwise energy-based sound ranges). If any relevant clip lacks a current analysis the status is `needs_analysis` and there is no envelope at all. `GET /sequences/<sid>/duck-envelope` returns the server's envelope for a saved revision; the browser's equals it (tested).
- **Quick preview** (`audioEngine.ts`): clip gain → track bus (ducking steps, meter) → master gain → master meter; looped clips alternate two audio elements at each seam, and seam timing is measured.
- **Extract audio** (`video.extract_audio`): stream copy for AAC, MP3, Opus and FLAC, otherwise FLAC; the original's SHA-256 is checked before and after.
- **Render graph** (`video/audiograph.py`): pure and route-less; M7's render job will run it. In M6 it runs only in tests, through FFmpeg on generated signals.

**Transcription (M6 S4, `PHASE3_M6_PLAN.md` §2):**
- **Engine status** (`video/asr.py`): reads package versions with `importlib.metadata`, never imports the engine, so the web process stays light and captions keep working without it. faster-whisper runs only at the exact versions of `requirements-asr.lock.txt`; anything else is unavailable, or "untested combination" with `AIKINZ_ASR_ALLOW_UNTESTED=1`. The same report feeds `GET /video/transcription`, the Captions tab and the capability report (`transcription`).
- **Models** (`models.py`): Whisper bundles (tiny, base (default), small, optional large-v3-turbo) are allow-listed file sets with sizes and SHA-256s; a bundle installs to `models/<name>@<digest16>` only when every file checks out.
- **Job** (`video/transcribe.py`, `video.transcribe`, heavy lane): FFmpeg decodes to 16 kHz PCM in the job's folder; Silero speech regions (padded 1 s, merged within 3 s) are decoded in place; a segment's first word that Whisper starts inside genuine silence (10 ms frames at or below −70 dBFS for at least 150 ms) is moved later to the sound's onset, by at most 1 s, never out of its word or region and never past the next word's start; only the engine's own first word of the segment is eligible (`asr.FIRST_WORD_ONSET`, transcriber version 5); files longer than one block run in 600 s blocks with 30 s overlap, joined by `transcript_merge.py` (uncertain joins are flagged, never reported as reliable). The transcript is stored with its request key (media, engine versions, model digest, language, options, speech regions, first-word onset settings, transcriber version 5, and the caption-track session) in the same transaction that completes the job.
- **Child process** (`video/asr_worker.py`): faster-whisper runs in a separate process with PyAV blocked and the Hugging Face hub offline, reading the memory-mapped PCM; it writes JSON lines that the parent validates strictly. Cancel and the time limit kill the process tree.
- **Captions from a transcript** (`captions.py`, `POST /sequences/<sid>/captions/from-transcript`): cues are proposed for a saved revision inside each clip's bounds and within the reading rules; the browser adds them as one undoable edit with a pinned checkpoint. Generated captions do not follow clips moved later (the dialog says so).

**Caption position (M6 owner amendment A3):**
- A cue may carry `pos: {x, y}` (centre of its text block, frame fractions); a caption track's style may carry `pos: {x, y, anchor}` (anchor 1–9 as in ASS `\an`). Precedence: the cue's `pos`, then its track's `style.pos`, then the style's Position and Vertical margin. The ASS writer (`captions.position_tag`) and the preview overlay follow the same rule.
- Commands (`captionCommands.ts`): `setCuePosition` (dragging the selected caption in Quick preview, Default position) and `setSequencePosition` (Caption position: nine presets, X/Y, Reset position; every unlocked caption track). The Captions tab shows Caption style (appearance only), then Caption position, whose Default placement group edits the track style's Position and Vertical margin and is marked "Not in use" while a position is set.
- The caption list (`CaptionEditor.tsx`) is virtualised with a fixed row pitch; the row's buttons and fields fit from a 1100 px window up (`tests/e2e/phase3_m6_caption_rows_responsive.py`, including 240 fps timecodes).
