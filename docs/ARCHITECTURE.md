# AI Kinz: Architecture (Phase 3 in progress: M1–M5 built, M6 in progress)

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
  │    ├─ capabilities.py    honest installed-feature and hardware report
  │    ├─ models.py          allow-listed, hash-verified model downloads (Model Center)
  │    ├─ image_api.py       Image Studio routes (analyse, plan, preview, edits, versions, export)
  │    ├─ image/             analysis → planner → plan (validator) → engine/pipeline → jobs
  │    ├─ video_api.py       Video Studio routes (sequences, saves, revisions, restore)
  │    ├─ video/             timebase (frame maths) · timeline (schema v1 validator) · sequences (persistence)
  │    │                     graphemes · fonts (manifest, cmap) · subtitles (SRT/VTT) · captions (rules, ASS writer)  [M6]
  │    └─ jobs/              repository (state machine, fair claiming, recovery), runner (2 lanes), procs (FFmpeg)
  └─ processors.py / generator.py   processing engine

 The original v1 web app and the PyQt6 desktop app were removed on 2026-12-03 (still in git history).
```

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
cut_plans            Auto Edit plans: CutPlan JSON, report, status proposed/applied/discarded/stale (video.plan, M5)
transcripts, renders                                                              (filled from M6/M7)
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
