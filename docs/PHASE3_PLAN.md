# AI Kinz Studio 2.0: Phase 3 Plan (AI Video Studio)

| | |
|---|---|
| Status | **Approved in principle** (review of 2026-12-01), with amendments A1–A6 below. All are now written into the sections they change. Decisions D1–D6 are approved (§12). M1–M5 accepted; the roadmap additions after M3 approved (2026-12-02, §10). **M5 formally accepted** (`c41b8a5`, `d890552`, `ea4f9e9`, `ca8945f`, `d035a5b`). **M6: planning**: `PHASE3_M6_PLAN.md` revision 1 was approved in principle; revision 2 (`f8b9348`) and revision 3 (`d96e80f`) were accepted apart from final corrections; revision 4 (`823e13c`) was formally approved on 2026-12-03 and M6 implementation authorised. **M6: in progress** (five stages, one commit each): S1 formally accepted (`ec30a84`, `39c65fe`, `e33480d`); S2 (captions without transcription) formally accepted (`c9a8846`, `651e206`, `d13f139`); the owner-requested S2 UX follow-up formally accepted (`85b7aff`, `2137e3e`, `e7a5178`, `af1e813`, `e979e92`), including M6 amendment A1 (no per-caption maximum); S3, S4 and S5 accepted; **M6 formally accepted** (owner, 2026-12-10, baseline `16fd1ea`). **M7 (rendering and export): formally accepted by the owner** after the independent review of `96352a0` (accepted HEAD `96352a0`, 2026-12-10). It includes the implementation (`1980156`, `304d07a`), four rounds of review corrections (`bdb01e4`, `f124cfd`, `fabd9fd`, `cd1c838`), the owner-approved follow-ups after M7 (Export manager in the stage bar and in-place render retry, `75ef18c` + `1c20e5d`; AI Assistant tabs on one row and deleting renders, `9ed0524`) and the review correction of `9ed0524` (`96352a0`) (`PHASE3_REPORT.md`, "M7" sections). **M8 (integration and testing): in planning** (`PHASE3_M8_PLAN.md`, revision 6 after the reviews of revisions 1 `6fd7efb`, 2 `8bb3de7`, 3 `94ffbf6`, 4 `c02c0ac` and 5 `1d33250`, branch `m8/plan` from `96352a0`); **M8 implementation is not authorised.** **Later (M8 S7 update):** the owner approved revision 6 and Q1–Q16 and authorised M8 (`PHASE3_REPORT.md`, "M8: S1"). The plan is now at revision 7 (`3cc7bc2`; `m8/plan` `d785352`). **M8: in progress** on branch `m8/impl`: S1–S6 and S8 formally accepted, S7 in progress and not accepted. M8 is accepted only as a whole, after S7. |
| Branch | `phase3/video-studio`, from `phase2/image-studio` (55ee4fd) |
| Already on the branch | c409f06: the four Phase 2 review corrections (§13) |
| Machine | Windows 11, Python 3.12, 16 CPU threads, no GPU work, no PyTorch |
| FFmpeg | 9.0.2 "essentials" build from imageio-ffmpeg. No ffprobe. Has libx264, libx265, libvpx-vp9, libopus, libass, vidstab, zscale and all the filters listed in §6.1. |
| Review amendments | A1 transition timing (§4.2.1), A2 segment cache contract (§4.4), A3 autosave wording (§3.4), A4 worker limits and fairness (§2.5), A5 revision and foreign-key integrity (§2.4, §4.7), A6 UI direction (§2.3) |

**Goal.** A video editor people can actually use, not a timeline-shaped screen:

- arrange clips on several tracks
- save, close and reopen the work
- edit audio and captions
- render a real file

This is built on the Phase 1 database, job runner and security model, and the Phase 2 pattern:

> analyse → typed plan → user review → job → validated output

**Status words** are the same as Phase 2: *Implemented*, *Partial*, *Unavailable*, *Not implemented*, *Untested*.

---

## 1. What exists today (audited for this plan)

| Area | State |
|---|---|
| Studio Video page (`/studio/video`) | Upload and play one file. The timeline is a static mock-up and every tab says "Phase 3". |
| Old UI timeline (`/`, "Video Editor") | Works for single-track cut lists: per-clip trim, speed, colour, volume, fades, freeze, crop, transitions, export. The timeline lives only in the browser (lost on reload). Export runs synchronously inside the HTTP request (§5.3). |
| Database | `media_assets.role` already allows `proxy`. `projects.kind` allows `video`. Nothing for sequences or timelines. |
| Job runner | One worker thread. Every job must produce exactly one media file. |
| Processors | 24 video and audio functions. All are audited in §5, and 6 problems were found by running them on test media. |
| Speech-to-text | `openai-whisper` is **not installed** (it needs PyTorch, which is not on this machine). Captions are therefore unavailable today, in the old UI as well. |

**Speed of this machine**, measured on a 20 s 1080p30 test pattern. Real footage encodes more slowly, so M7 will measure real clips.

| Task | Time |
|---|---|
| libx264 ultrafast | 0.8 s |
| libx264 veryfast | 1.5 s |
| libx264 medium | 2.6 s |
| 540p proxy | 0.5 s |
| Two-clip `xfade` graph | 1.3 s |
| Scene, black-frame and loudness pass | 0.3 s |
| `afftdn` noise reduction on 60 s of audio | 0.2 s |
| `anlmdn` noise reduction on 60 s of audio | 1.0 s |

Rendering on the CPU is quick enough for local use. Rendering everything again after every edit would not be, so §4 is designed around caching.

---

## 2. Architecture

### 2.1 How it fits together

```
Browser (React)                         Flask /api/v2 (login, CSRF, Origin, owner checks)
────────────────                        ─────────────────────────────────────────────────
Media bin ── upload ──────────────────▶ POST /projects/<pid>/media   (Phase 1, unchanged)
                                         └─ queues video.prepare → proxy, filmstrip, waveform
Timeline editor (pure TS commands)
  undo/redo in memory
  autosave (debounced) ───────────────▶ PUT /sequences/<sid>/timeline {base_revision, timeline}
                                         └─ timeline.validate() → sequences row, revision+1
Quick preview (proxies, in browser)
Rendered preview ─────────────────────▶ POST /sequences/<sid>/preview  → video.preview job
                                         └─ compiler → cached segments (not project files)
Analysis / Auto Edit ─────────────────▶ video.analyze job → findings → planner → CutPlan
                                         └─ user reviews → POST apply-plan → new revision
Captions ─────────────────────────────▶ video.transcribe job → transcript → caption cues
Render ───────────────────────────────▶ video.render job → compiler → segments + audio
                                         → mux → validate → export media + renders row
Socket.IO  studio:job (Phase 1), studio:sequence (new)   — owner room only
```

### 2.2 Backend modules (new)

```
studio_api/
  video_api.py        routes: sequences, derivatives, analysis, plans, captions, preview, render
  video/
    timeline.py       Timeline schema v1: validator + normaliser + limits (the single source of truth)
    sequences.py      load/save with revision check, revision history, sequence_media sync
    probe.py          media facts for the compiler (wraps media_validation.probe_av; rotation, HDR, VFR)
    prepare.py        video.prepare: proxy (fixed make_proxy), filmstrip sprite, waveform peaks
    analysis.py       scenes, black/freeze, silence, loudness, noise floor, stability, framing
    vad.py            optional Silero VAD speech detection (ONNX; §12 D2)
    planner.py        rule-based cut plans from analysis and transcript
    cutplan.py        CutPlan validator + apply-to-timeline (pure)
    transcribe.py     transcription engine abstraction (faster-whisper / openai-whisper; §12 D1)
    captions.py       transcript → cues; SRT/VTT import/export; ASS writer with text sanitising
    compiler.py       timeline → render graph (pure, no I/O, unit-tested)
    render.py         runs graphs: segments, cache, audio pass, mux, output checks
    jobs.py           registers the video job types with the Phase 1 runner
    fonts.py          the allow-listed caption fonts (§12 D3)
```

**Reuse rule:** existing processors are called, or their logic is moved into a shared function, never copied. For example, the colour presets currently duplicated in `processors.py` and `web_server.py` become one constant.

### 2.3 Frontend structure (new)

```
src/pages/VideoStudio/VideoStudioPage.tsx   layout: media bin | viewer | inspector+assistant ; timeline below
src/features/video/
  timeline/
    schema.ts         TS types for Timeline v1 (mirrors timeline.py)
    commands.ts       pure edit commands: add, move, trim, split, ripple delete, link/unlink,
                      set transition, set clip props… each returns a new document
    history.ts        undo/redo stack of documents (structural sharing, 200 steps)
    snapping.ts       snap to frames, playhead, clip edges, markers
    useSequence.ts    load, autosave, manual save, conflict handling (§3.4)
    TimelineView.tsx  ruler, tracks, clips, playhead, zoom, drag/drop, keyboard
    TrackHeader.tsx, ClipItem.tsx (filmstrip/waveform background), CaptionLane.tsx
  player/
    QuickPlayer.tsx   instant proxy playback that follows the timeline (§4.6)
    RenderedPreview.tsx
  media/MediaBin.tsx, PrepareStatus.tsx
  inspector/ClipInspector.tsx, TrackInspector.tsx, TransitionInspector.tsx, SequenceSettings.tsx
  analysis/VideoAnalysisPanel.tsx, CutPlanReview.tsx
  captions/TranscribePanel.tsx, CaptionEditor.tsx, CaptionStyle.tsx
  audio/AudioMixer.tsx
  render/RenderDialog.tsx, RenderList.tsx
```

**Layout (review amendment A6).** The Image Studio screen is the visual reference: same shell, colours, type, panels and controls.

- **Left:** project selector, sequence list and media bin.
- **Centre:** the viewer. It is clearly labelled **Quick preview** or **Rendered preview**, and the user switches between them on purpose.
- **Right:** the contextual AI Assistant (Analyse, Auto Edit, Captions, Audio) and the inspector for the selected clip, track or transition.
- **Bottom:** a dedicated timeline panel that the user can **resize** by dragging its top edge (or with the arrow keys). The size is remembered in this browser, and it has a minimum height of 3 tracks, so it is never a thin strip.
- **Timeline contents:** time ruler, playhead, clip thumbnails (filmstrip), audio waveforms, caption lanes, and per-track controls (mute, solo, lock, hide).
- **Not offered:** generative video is not shown as available anywhere in Phase 3.

The timeline is drawn with DOM elements and virtualised horizontally: only the clips in view are drawn. Filmstrips and waveforms are pre-computed images and data (§2.5), so drawing stays cheap.

**Keyboard:**

| Keys | Action |
|---|---|
| Space, J / K / L | Play, pause, shuttle |
| ← / → | Step one frame |
| S | Split |
| Delete / Shift+Delete | Lift / ripple delete |
| Ctrl+Z / Ctrl+Y | Undo / redo |
| + / − | Zoom |

All controls also work with the mouse, and every control has an accessible name.

### 2.4 Database: migration `0003_video_studio.sql` (additive only)

```sql
sequences          (id, owner_user_id, project_id, name, timeline_json, revision INTEGER,
                    schema_version, duration_us, created_at, updated_at, deleted_at)
                    UNIQUE (id, owner_user_id); FK (project_id, owner_user_id) → projects
sequence_revisions (sequence_id, owner_user_id, revision, timeline_json, reason, label, pinned,
                    created_at)  PK (sequence_id, revision)
                    FK (sequence_id, owner_user_id) → sequences
                    trigger: timeline_json / revision / sequence_id can never be UPDATEd or the row DELETEd
                    while pinned (immutable history)
sequence_media     (sequence_id, owner_user_id, media_id)  PK (sequence_id, media_id)
                    FK (sequence_id, owner_user_id) → sequences
                    FK (media_id, owner_user_id)    → media_assets   -- rebuilt on every save
media_derivatives  (id, owner_user_id, media_id, kind CHECK IN ('proxy','filmstrip','waveform'),
                    storage_relpath UNIQUE, params_json, size_bytes, job_id, created_at)
video_analyses     (id, owner_user_id, media_id, analyzer_version, result_json, created_at)
transcripts        (id, owner_user_id, media_id, engine, model, language, result_json, created_at)
renders            (id, owner_user_id, sequence_id, revision, settings_json, job_id,
                    output_media_id, created_at)
                    FK (sequence_id, owner_user_id) → sequences
                    FK (sequence_id, revision) → sequence_revisions   -- a render always names a stored revision
ALTER TABLE jobs ADD COLUMN result_json TEXT;   -- for jobs whose result is data, not a file
```

The design follows the Phase 1 rules: composite `(id, owner_user_id)` foreign keys, so no row can point at another user's data.

**Revision integrity (review amendment A5):**

- **Every saved revision is stored.** Each save writes the new document to `sequences` **and** inserts an immutable `sequence_revisions` row in the same transaction.
- **Pruning.** Autosave rows that are not pinned are pruned later: at most 50 per sequence are kept, and no more than one every 2 minutes.
- **Pinned rows are never pruned:**
  - the creation revision
  - manual saves
  - applied plans
  - restores
  - any revision a render, preview or job refers to
- **Jobs work on frozen data.** Render, preview and plan jobs carry `{sequence_id, revision}`. When they run, they read the revision row, never `sequences.timeline_json`, so an edit made during a render cannot change its inputs.
- **Ownership is re-checked at every step.** Owner and same-project membership of every referenced media item are validated:
  - on save
  - on preview submit and when the preview runs
  - on applying a plan
  - on render submit and when the render runs

**Why the timeline is one validated JSON document plus a revision number, rather than one row per clip:**

- A single edit often changes many clips at once (ripple delete, AI cut plans). Saving the whole document in one transaction, with one revision check, makes these edits atomic and conflicts easy to detect.
- One validator checks the whole document, as `EditPlan` does in Phase 2. Clip overlaps, transitions and media references can only be checked properly with the whole timeline in view.
- `sequence_media` keeps the parts that need database integrity:
  - foreign keys to the user's media
  - "this file is used in 2 sequences" warnings before removing a file
  - the render job's input list
- Size limits keep the document small (§3.3): about 1 MB for an hour-long, 2,000-clip edit.

**Media and versions:**

- Originals are never modified (Phase 1 rule).
- Proxies, filmstrips and waveforms are **derivatives**: regenerable caches stored under `<project>/derived/`. They are not user media, so they never appear in the media library or in version lists. `role='proxy'` stays unused.
- Rendered videos are `role='export'` media in `exports/`, with a `renders` row recording the sequence and revision they came from.
- A stabilised copy of a clip is a **version** of that clip, using the Phase 2 `versions` table. The user can swap a clip's source to it.
- Extracted audio is a new `generated` audio file in the project.

### 2.5 Job types (all on the existing runner; no second queue)

| Type | Inputs | Output | Lane |
|---|---|---|---|
| `video.prepare` | one video/audio | derivatives: proxy (540p H.264, keyframe every 0.5 s, faststart), filmstrip sprite (one 160 px frame every *n* s), waveform peaks (JSON, 100 per second) | light |
| `video.analyze` | one video/audio | `video_analyses` row (data) | light |
| `video.preview` | a sequence revision | cached preview file (not a project file) | light |
| `video.transcribe` | one video/audio | `transcripts` row (data) | heavy |
| `video.render` | a sequence revision | export media + `renders` row | heavy |
| `video.extract_audio` | one video | generated audio media | heavy |
| `video.stabilize` | one video | a version of it (`versions` row) | heavy (M7, M6 decision Q5) |

**Runner changes:** small, backward compatible, and each one tested.

1. **Two lanes** (review amendment A4).
   - **Structure:**
     - one process-wide worker lock, as in Phase 1: only one AI Kinz process runs jobs
     - one jobs table and one state machine
     - **two threads** inside that process
   - **Lane assignment:**
     - Each job type declares its lane. The default is `heavy`, which keeps every existing type (`image.edit`, `image.export`) running one at a time, as today.
     - `claim_next(conn, lane)` only takes jobs of its lane. Unknown or unregistered types go to the heavy lane, which fails them honestly.
   - **Bounded CPU:**
     - each lane has a thread budget: heavy defaults to ¾ of the CPU threads, light to ¼; `AIKINZ_HEAVY_THREADS` and `AIKINZ_LIGHT_THREADS` override them
     - jobs pass the budget to FFmpeg (`-threads`, `-filter_threads`), OpenCV (`setNumThreads`) and ONNX Runtime (`intra_op_num_threads`)
     - so the two lanes together never ask for more threads than the machine has
   - **Bounded time:**
     - Each job type has a maximum run time. For example, the light lane defaults to 15 minutes, and a render gets 30 minutes plus 3× the timeline length.
     - A watchdog kills the job's processes when the limit passes, and the job **fails** with "exceeded its time limit".
     - `run_ffmpeg` also gets a real per-process deadline. Its current `timeout_s` only applies after FFmpeg's output has ended.
   - **Fair claiming:**
     - Within a lane, the next job comes from the owner whose most recent job started longest ago (round-robin between users), and in creation order within one owner.
     - Each owner may have at most 50 jobs waiting (429 above that).
   - **Why two lanes:** without them, a 10-minute render would block every preview and analysis.
2. **Data-only jobs.** `output_media_type=None`. The handler returns a dict, and `on_commit` stores it (analysis, transcript, preview cache key) in the same transaction as the job's completion. `jobs.result_json` keeps a short summary.
3. **Derivative outputs.** The handler returns `{kind: tmp_path}`. Each file is validated and moved atomically, then all `media_derivatives` rows are written in one transaction.

Recovery after a restart keeps the Phase 1 rule: outputs are verified on disk, otherwise the job is marked `interrupted`. `video.render` and `video.preview` are retry-safe. A retry reuses the segment cache (§4.4), so it resumes rather than restarting. **Follow-up after M7 (owner request):** a retry of `video.render` runs the same job again (same id, sequence, revision, settings and history entry; the attempt number goes up), one attempt per request even when requests race; no new job row, `renders` row or export file. Every other type still retries as a new attempt row (`retry_of_job_id`).

### 2.6 API (all under `/api/v2`; login, CSRF, same-Origin and owner checks as in Phases 1–2)

| Method and path | Purpose |
|---|---|
| `GET /projects/<pid>/sequences` · `POST` | List sequences, or create one (empty, or from chosen media) |
| `GET /sequences/<sid>` | Sequence, timeline, revision, media facts for the editor |
| `PUT /sequences/<sid>/timeline` | Save `{base_revision, timeline, reason}` → `{revision}`, or **409** with the current revision (§3.4) |
| `PATCH` / `DELETE /sequences/<sid>` | Rename, or remove (soft delete) |
| `POST /sequences/<sid>/duplicate` | Copy a sequence |
| `GET /sequences/<sid>/revisions` · `GET …/revisions/<n>` · `POST …/restore` | History and restore (restoring creates a new revision; nothing is lost) |
| `GET /media/<mid>/derivatives` · `GET …/derivatives/<kind>` | Proxy (with Range support), filmstrip, waveform |
| `POST /media/<mid>/prepare` | Rebuild derivatives |
| `POST /media/<mid>/video-analyze` · `GET …/video-analysis` | Analysis (`null` when not analysed yet, as in Phase 2) |
| `POST /sequences/<sid>/cut-plan` | Recommended `CutPlan` for a goal (tighten, remove silences, short clips) |
| `POST /sequences/<sid>/apply-plan` | Validated plan + `base_revision` → new revision |
| `POST /media/<mid>/transcribe` · `GET …/transcript` | Speech-to-text |
| `POST /sequences/<sid>/captions/from-transcript` · `…/import` · `GET …/captions/<track>.srt\|.vtt` | Captions in and out |
| `POST /sequences/<sid>/preview` · `GET /previews/<key>` | Rendered preview (owner-checked cache file, `no-store`) |
| `POST /sequences/<sid>/render` · `GET …/renders` | Final render, and the render history |
| `POST /media/<mid>/extract-audio` · `POST /media/<mid>/stabilize` | Source tools |
| `GET /video/fonts` | Allowed caption fonts |

Every request body is validated against a closed schema: unknown fields are rejected, and every number has a type and range. Every media id must be the caller's own **and in the sequence's project**, the same rule now enforced for image plans (§13).

### 2.7 Socket.IO events

- `studio:job` (Phase 1, unchanged) carries every job's progress, step, completion and errors.
- `studio:sequence` (new) is `{sequence_id, revision, saved_by_tab}`, sent after each save. Another tab with the same sequence open shows "Changed in another tab: reload / keep mine" (§3.4).

Both are sent only to the room `user:<owner_id>`.

---

## 3. Persistent timeline

### 3.1 Concepts

- **Sequence:** one edit, with its own canvas (size, frame rate, sample rate, background colour). A project can have several sequences, e.g. a long version and a short one.
- **Tracks:** video tracks are stacked, and the higher track is drawn on top. Audio tracks are mixed. Caption tracks hold text cues.
- **Clips (items):** each refers to a source media id, with `start` on the timeline and `in`/`out` in the source.
  - When a video with sound is added, it creates a **linked** video clip and audio clip with the same `link` id, the usual NLE behaviour.
  - Moving or trimming one moves or trims the other, unless the user unlinks them.
- **Time** is stored as **integer microseconds** everywhere, so there is no floating-point drift. The frame rate is a fraction (e.g. `30000/1001`).
  - The editor snaps to frames by default.
  - The compiler converts to frame numbers with one rounding rule, shared by the TS and Python tests.

### 3.2 Timeline document, schema v1

```json
{
  "schema": 1,
  "settings": { "width": 1920, "height": 1080, "fps": {"num": 30, "den": 1},
                "sample_rate": 48000, "background": "#000000" },
  "tracks": [
    { "id": "t_v1", "kind": "video", "name": "Video 1", "hidden": false, "locked": false,
      "items": [
        { "id": "c_8f2k1x0a", "media_id": "<32 hex>", "link": "l_3n0c",
          "start_us": 0, "in_us": 1200000, "out_us": 9400000, "speed": 1.0,
          "fit": "contain", "transform": {"scale": 1.0, "x": 0.0, "y": 0.0, "rotate": 0},
          "crop": {"l": 0, "t": 0, "r": 0, "b": 0}, "opacity": 1.0,
          "effects": [ {"op": "look", "params": {"preset": "warm"}},
                       {"op": "color", "params": {"brightness": 0.02, "contrast": 1.05, "saturation": 1.1}} ],
          "transition_in": {"type": "fade", "duration_us": 500000} }
      ] },
    { "id": "t_a1", "kind": "audio", "name": "Dialogue", "role": "dialogue",
      "gain_db": 0, "muted": false, "solo": false,
      "items": [
        { "id": "c_q7m2", "media_id": "<32 hex>", "link": "l_3n0c",
          "start_us": 0, "in_us": 1200000, "out_us": 9400000, "speed": 1.0,
          "gain_db": 0, "muted": false, "fade_in_us": 0, "fade_out_us": 300000,
          "effects": [ {"op": "denoise", "params": {"strength": 12}} ] }
      ] },
    { "id": "t_a2", "kind": "audio", "name": "Music", "role": "music", "gain_db": -6,
      "duck": {"under": "dialogue", "amount_db": 12, "attack_ms": 20, "release_ms": 400},
      "items": [ … ] },
    { "id": "t_c1", "kind": "caption", "name": "English", "language": "en",
      "style": { "font": "Inter", "size": 54, "color": "#FFFFFF", "outline": "#000000",
                 "outline_px": 3, "box": false, "position": "bottom", "margin_v": 60,
                 "max_chars_per_line": 42 },
      "cues": [ {"id": "q_01", "start_us": 1300000, "end_us": 3900000, "text": "Hello and welcome."} ] }
  ],
  "markers": [ {"id": "m_01", "at_us": 5000000, "label": "Intro ends"} ],
  "master": { "gain_db": 0, "loudness_target": "-14", "limiter": true }
}
```

**`transform.x` (defined in M5):** a horizontal offset in units of the **output width**, positive to the right (the schema allows −2 to 2). M5 uses it for static face-centred 9:16 framing of cover-fit clips, and Quick preview shows it with `object-position`. The M7 compiler must use the same meaning. The other transform fields keep their schema ranges and are defined with the M7 compiler.

### 3.3 Validation rules (`timeline.py`, run on every save, again on every render)

- **Closed schema.** Only the fields above. Every value is typed, ids match `^[a-z]_[0-9a-z]{1,24}$`, and colours are `#RRGGBB`.
- **Enums from allow-lists:**
  - fit: `contain`, `cover`, `stretch`
  - transition types: an allow-list of FFmpeg `xfade` names
  - effect `op`s, with each op's parameters range-checked
  - fonts (§12 D3)
  - loudness targets: `off`, −14, −16, −23 LUFS
- **Media references** must be:
  - owned by the caller, in the same project, and not removed
  - the right kind for the track: video tracks take video or still images, audio tracks take audio or video-with-sound
  - inside the source: `0 ≤ in < out ≤ duration` (1-frame tolerance)
- **Clips:**
  - no two items on one track overlap
  - `start ≥ 0`
  - speed from 0.25 to 4
  - fades no longer than the clip
- **Transitions** sit on the cut between two touching clips. The duration is at most half of each clip. If a source has no spare frames beyond the cut, the edge frame is held (`tpad=clone`), and the UI says so.
- **Captions:**
  - cues sorted, with no overlap within a track
  - each cue at least 0.2 s (originally 0.2–20 s; the 20 s maximum was removed by M6 amendment A1, see `PHASE3_M6_PLAN.md`)
  - text at most 500 characters, with control characters removed
- **Limits:**
  - 8 video, 8 audio and 4 caption tracks
  - 2,000 items and 10,000 cues
  - 4 h maximum length (`MAX_MEDIA_DURATION_S`)
  - document no larger than 2 MB
- **Normalising:** the server sorts items, rounds to whole microseconds, fills defaults and returns the normalised document. The browser replaces its copy with that document, so both sides agree.

### 3.4 Saving, restoring and concurrency

- **Autosave** (review amendment A3).
  - It runs 1.5 s after the last change. At most one save request is in flight at a time, and changes made meanwhile are coalesced into the next save.
  - When the tab is hidden or closed, a final `fetch` with `keepalive` is sent. That last request is **best-effort**: the browser may drop it, so it is not counted as a guaranteed save.
  - A visible indicator always shows **Saved · rev N**, **Unsaved changes**, **Saving…** or **Not saved: retrying**.
  - Closing the tab with unsaved changes asks for confirmation.
- **Manual save.** Ctrl+S, or the Save button. It saves now and creates a **named checkpoint** in the history.
- **Revision check.** Every save sends `base_revision`. If the stored revision is different, nothing is written and the server answers 409 with the current document. The UI then offers:
  - **Reload theirs**
  - **Keep mine**: re-saves on top of the newer revision; the overwritten one stays in history
  - **Save mine as a copy**

  Nothing is merged silently.
- **History.**
  - `sequence_revisions` keeps snapshots, at most one every 2 minutes during autosave.
  - It also keeps every manual save, every applied AI plan, and the revision of every render.
  - Autosave snapshots are capped at 50 per sequence; named ones are never pruned.
  - "Restore" writes a restored copy as a new revision.
- **Undo/redo.** A command stack in memory for the current session: 200 steps, structural sharing, so it is cheap. After a restart, the user restores from the revision history instead. Undo is in memory only, and the editor says so.
- **What restart recovery aims for:**
  - the normal autosave target is ~1.5 s of edits at most, provided the browser and the server stay available; a request the browser drops on close is lost
  - the saved/unsaved indicator shows the true state
  - a sequence always reopens at its last saved revision
  - the open sequence is in the page address (`?seq=`), so a reload or restart reopens it; saving the playhead, zoom and selection per sequence is planned for M3

---

## 4. Rendering

### 4.1 The compiler (`compiler.py`, pure)

`compile(timeline, media_facts, output, mode) → RenderJobSpec`. It has no I/O and no subprocess calls, so it can be unit-tested exhaustively.

The spec contains:

- the inputs: media id, seek, duration
- one FFmpeg filter graph **per segment**
- the audio graph
- the ASS caption file contents
- the encoder settings

Every graph is assembled from a fixed set of node builders. Numbers are formatted by the compiler (`f"{x:.6f}"`), and names come from allow-lists. **No user-supplied text ever enters a filter graph.**

- File paths appear only as `-i` arguments, or as the job-tmp ASS path escaped by the existing, tested `_ffmpeg_filter_path`.
- Caption text reaches FFmpeg only inside the ASS file, after sanitising (§4.5).

### 4.2 Video graph (per segment)

**For each clip in the segment:**

1. Input with **input seeking**: `-ss in -t dur -i file`. This is frame-accurate because the output is re-encoded, and it avoids decoding the source from the start.
2. `setpts=PTS-STARTPTS`, then speed: `setpts=PTS/speed`.
3. `fps=F` to conform variable-frame-rate phone footage to the sequence rate.
4. Rotation from side data is applied by FFmpeg's auto-rotate. `probe.py` reports the display orientation, and a test uses a rotated phone clip.
5. HDR (PQ/HLG, 10-bit) sources are tone-mapped to SDR BT.709 with `zscale` + `tonemap`. They are detected in `probe.py`, and this is marked **Partial** until tested on real HDR clips.
6. Fit to the canvas with `scale`: `contain` adds padding, `cover` crops, `stretch` scales. Then the user's crop and transform, and `setsar=1`.
7. Effects:
   - `eq` and `colorbalance` "looks": the existing presets, moved into one constant
   - opacity: `format=yuva420p,colorchannelmixer=aa=`

**For each track:**

- `concat` of the clips and the gaps between them. A gap is a `color` source: the background colour on the bottom track, transparent above it.
- `xfade` at each transition, exactly as defined in §4.2.1.

#### 4.2.1 Frame and transition semantics (review amendment A1: this is the contract the tests check)

**Frame grid.** The sequence rate is a fraction `N/D` (e.g. `30000/1001`). All arithmetic uses integers.

- *Frame of a time `t` (µs), rounding halves up:* `F(t) = (2·t·N + D·10⁶) // (2·D·10⁶)`
- *Start time of frame `f` (µs):* `T(f) = ⌈f·D·10⁶ / N⌉`
- `F(T(f)) = f` for any rate below 500,000 fps, and a test checks this. The editor always writes times as `T(f)`, so stored times and frames agree exactly. A time that is not on the grid still maps to exactly one frame through `F`.

**A clip on the timeline:**

- *Timeline length:* `len_us = round((out_us − in_us) / speed)`
- *Start frame:* `S = F(start_us)`
- *End frame (exclusive):* `E = F(start_us + len_us)`
- *Frame count:* `n = E − S`

Rounding the two **boundaries**, not the length, means touching clips share a boundary frame and rounding errors never accumulate.

- *Output frame `k` (S ≤ k < E) shows source time:* `in_us + (T(k) − T(S))·speed`
- *How the renderer guarantees `n` frames:*
  1. input seek `-ss in`
  2. `setpts=(PTS-STARTPTS)/speed`
  3. `fps=N/D` (nearest source frame)
  4. `tpad=stop_mode=clone:stop=n`
  5. `trim=end_frame=n`

  So each clip produces **exactly `n` frames**. Which source frame appears is accurate to within half a source frame.
- **Gaps:** frames `[E_prev, S_next)` are the gap colour (opaque on the bottom track, transparent above).

**Transitions:**

- **Where it sits.** `transition_in` on clip B describes the **cut** between B and the clip A before it on the same track. A and B must touch **in frames**: `E_A = S_B = C`. Otherwise the save is rejected with "a transition needs a clip that ends exactly where this one starts". The editor's commands remove or keep transitions consistently when clips move.
- **Length.** `d = max(1, round(duration_us·N / (D·10⁶)))` frames. It is split around the cut: `L = d // 2` frames before it and `R = d − L` after. The transition occupies output frames **`[C − L, C + R)`**.
- **Handles.** During those frames, A continues past its out point for `R` frames (source frames after `out`), and B starts `L` frames before its in point (source frames before `in`). If the source has no such frames, the edge frame is held (`tpad=…:stop_mode=clone` / `start_mode=clone`). The save response then carries a `handle_short` **warning**, shown on the transition; it is not an error.
- **Nothing moves.** Transitions **never move clips and never change the length**: total output length = `max(E)` over all video and audio items and caption cues (at least 1 frame); in µs, `T(max E)`.
- **Validation.**
  - `L ≤ n_A`, `R ≤ n_B`
  - a clip with both an incoming and an outgoing transition needs `R_in + L_out ≤ n`
  - the type must be on the allow-list
- **Graph form.**
  - `A_ext` covers `[S_A, C+R)` and `B_ext` covers `[C−L, E_B)`.
  - `xfade=transition=<type>:duration=d/fps:offset=(C−L−S_A)/fps` outputs `(C+R−S_A) + (E_B−C+L) − d = E_B − S_A` frames, the same as without a transition.
  - Further transitions on the track chain onto the result.
  - **Before every `xfade`**, both inputs go through the same normaliser:
    - `fps=N/D` and `settb=expr=D/N`, so one frame = one tick and PTS = frame index
    - `scale`/`pad` to W×H, `setsar=1`
    - the same pixel format: `yuv420p` on the bottom track, `yuva420p` above
- **Audio.** An audio item may have `transition_in` of type `crossfade`. It uses the same `L`/`R` split on the 48 kHz sample grid (`acrossfade` with handles). When the user adds a video transition, the editor command adds the matching audio crossfade to the linked audio.
- **Tests (M7):**
  - frame-numbered test patterns: every output frame's number is read back
  - exact transition placement, `[C−L, C+R)`
  - exact total frame count, with and without transitions
  - fractional rates `30000/1001` and `24000/1001`
  - handle-short holding
  - chains of three transitions

**Across tracks:** `overlay=eof_action=pass` from the bottom track to the top, then `format=yuv420p`, tagged BT.709.

### 4.3 Audio graph (whole timeline, one pass)

Audio is cheap to process and must not have joins at segment boundaries, so it is rendered once for the whole range to 48 kHz stereo float WAV:

1. **Per audio item:**
   - input seeking
   - `atempo` chain for speed (the existing processor logic)
   - `aresample=48000`, stereo layout
   - clip gain (`volume`), `afade` in and out
   - effects: `afftdn` or `anlmdn` denoise (the existing filter settings)
   - `adelay` to its start time
2. **Per track:** `amix=normalize=0` (verified on this build) of its items, then track gain and mute or solo.
3. **Ducking:**
   - `sidechaincompress`, with the music track as the main input and the dialogue track(s) as the sidechain
   - parameters: amount, attack, release
   - this is real ducking; the existing `duck_music` only lowers the music by a fixed amount (§5)
   - **Superseded by M6 decision C6 (approved):** ducking is **analysis-based**, not a live sidechain compressor. A gain envelope is built from the M4 speech ranges of the audible dialogue clips and applied with `asendcmd` + `volume`, using the same steps as Quick Preview. If any relevant file (audible dialogue overlapping the music) lacks analysis, no ducking is applied. See `PHASE3_M6_PLAN.md` §6.3.
4. **Master:**
   - sum of all tracks, then master gain
   - optional **two-pass loudness normalisation**: measure with `loudnorm print_format=json`, then apply `loudnorm` with `linear=true` and the measured values; more accurate than the existing single pass
   - then `alimiter` at −1 dBTP
5. **Limits:** more than 32 items are mixed in groups into intermediate WAVs, so a graph never grows without bound. `apad` pads to the sequence length.
   - *Implemented in M7 (review correction):* with more than 32 heard clips, each track's clips are summed (`amix normalize=0`) in groups of at most 32 into float WAVs, cached by their own keys; groups never cross tracks, and a track keeps at most 32 ÷ (tracks heard) inputs, grouping again if needed, so no graph has more than 32 inputs. Track gain, ducking and the master stay in the final graph. A group WAV holds only the render range (exactly its sample count): a clip starting inside the range is delayed relative to the range start, one starting before it is trimmed by the difference after its own fades, and the final graph delays each group back to the range start. A cached group WAV is reused only when it has exactly that sample count. With 32 clips or fewer the graph is exactly the M6 one.

### 4.4 Segments and caching: why small edits do not re-render everything

The compiler splits the timeline into **segments** at cut points where no transition or clip-on-an-upper-track crosses the boundary. A segment is up to about 10 s for previews and up to about 60 s for final renders.

**Where segments may end.** A segment boundary is a frame `b` that does **not** fall strictly inside any transition interval: `C−L < b < C+R` is forbidden; `b = C−L` or `b = C+R` is allowed. Clips may cross a boundary: each side reads its own source range.

**Cache key contract (review amendment A2).** A segment's key is the SHA-256 of canonical JSON (sorted keys, integers only) containing:

1. **The timeline slice.**
   - every item and gap in the segment, with frame numbers relative to the segment start
   - every clip's parameters, effects, transform, crop, opacity and speed
   - every transition touching the segment
   - the exact **source frame range each clip reads**, including handles
2. **Sources.** The SHA-256 of every source file that is read (from `media_assets.sha256`, computed at upload).
3. **Output and encoder settings.**
   - size, rate, pixel format, codec, profile, level, CRF/bitrate, preset
   - GOP settings, colour tags, thread-independent encoder flags
4. **Versions.**
   - the compiler / filter-graph version constant
   - the **effective FFmpeg build**: the SHA-256 of the FFmpeg binary plus its `-version` text, computed once per process
5. **Captions**, when they are burned into the segment:
   - the SHA-256 of the generated ASS text for that segment
   - the SHA-256 of every font file the caption styles use

A change to any of these gives a new key, so a stale segment can never be reused. Changing a clip at 3:20 changes only the keys of the segments that read it. The cache index is the file name, so a damaged or partial file (checked by frame count on reuse) is simply rendered again.

**Joining segments without re-encoding.** All segments of one render share every stream parameter:

- same codec, profile, level, pixel format, size and SAR
- constant frame rate
- closed GOPs, each segment starting on an IDR frame
- the same B-frame settings
- **no audio** in the segments

How they are joined (as implemented and measured in M7): every segment is written in its own container and all segments are joined with the **concat demuxer and stream copy** (`-f concat … -c copy`), never re-encoded:

- **H.264 and H.265:** MP4 segments.
- **ProRes:** intra-only MOV segments.
- **VP9:** WebM segments, each starting with a keyframe.
- **GIF:** made from the finished H.264 render (palette export, 15 fps, long side at most 720 px).

*Why this changed from the original plan (M7 decision 1).* The plan first specified **Annex-B elementary streams** for H.264 and H.265, joined in order with the exact rate given to the final mux. Measured on this FFmpeg build (9.0.2), joining Annex-B segments that contain B-frames gave misordered timestamps after the mux (frames 2, 3, 3, 4 … at the start). Per-segment MP4 joined with the concat demuxer gave every frame exactly once with a constant timestamp step: 251 frames across 9 joins, none missing or duplicated, one step (`docs/screenshots/phase3/m7-render-evidence.json`, `test_joins_have_every_frame_once_and_monotonic_timestamps`). The join tests below are unchanged.

**Join tests (M7):**

- the final frame count equals `max(E)`
- segment join points have no duplicated or missing frame numbers
- timestamps rise monotonically with a constant step
- **audio sync:** a flash and beep every second stay within one frame across every join

- **Video:** each segment is encoded video-only with identical settings and joined as described above, with no re-encoding.
- **Audio:** the whole-timeline WAV is cached by its own key (the audio graph). It is encoded to AAC or Opus **once** during the final mux, which avoids clicks and priming gaps at segment joins.
- **Long graphs:** passed to FFmpeg as a script file (`-/filter_complex <file>`, verified on this build), because Windows command lines are limited to 32,767 characters.

### 4.5 Captions in the output

- **Burned in.**
  - Caption tracks compile to an ASS file with `PlayResX/Y` equal to the output size, so sizes match the editor.
  - The text is sanitised: `{`, `}` and `\` cannot start ASS override tags.
  - A test renders a cue containing `{\fs200}` and checks that it appears as literal text.
  - Rendered with `subtitles=…:fontsdir=<bundled fonts>`.
  - The same font files are used by the browser's caption overlay, so the editor matches the export (§12 D3).
- **Soft subtitles.** `mov_text` in MP4, SRT in MKV, WebVTT in WebM, plus `.srt` and `.vtt` downloads.

### 4.6 Preview is separate from final rendering

| | Quick preview | Rendered preview | Final render |
|---|---|---|---|
| Where | In the browser | Server job (light lane) | Server job (heavy lane) |
| Source | Proxies | Proxies (original if no proxy) | **Originals** |
| Shows | The top visible video clip at the playhead, with its own sound, and captions as an HTML overlay | Everything: all tracks, transitions, effects, audio mix, ducking, captions | Everything, at full quality |
| Cost | None: instant on every edit | Only changed segments re-render | Full encode; cached segments reused if the settings match |
| Output | Nothing stored | Cache file in `<data>/cache/previews/<owner>/`, evicted by size (2 GB default). Not a media row or a project file | Export media + `renders` row, validated before commit |

The quick player swaps between two `<video>` elements at cuts, so playback continues without a black gap.

It is labelled **"Quick preview: transitions, effects and the audio mix appear in Rendered preview."** It does not pretend to be exact.

### 4.7 Export settings and output checks

**Presets:**

- MP4 H.264 + AAC at High (CRF 18, medium), Standard (CRF 21, veryfast) or Small (CRF 26)
- MP4 H.265
- WebM VP9 + Opus
- MOV ProRes 422 for editing elsewhere
- audio-only M4A, WAV or MP3
- GIF, from the rendered result with the existing two-pass palette processor; at most 60 s and 720 px

**Settings:**

- resolution: sequence size, or 2160p, 1080p, 720p, 480p, or vertical and square variants
- frame rate: the sequence rate
- range: whole sequence, or an in/out range
- captions: burn, soft, or none
- loudness target

**Checks before commit** (the output is first written to the job's tmp folder):

- the file opens and has the expected streams
- duration within one frame or 0.1 s of the timeline
- size and frame rate as requested
- the first and last second decode without errors
- audio is present when expected, and is not all silence when the timeline has sound

Only then is it moved atomically into `exports/` and its media and `renders` rows written, in one transaction.

**Progress and cancel:**

- Progress is real: segment progress comes from FFmpeg's `-progress` output, weighted by duration, plus the audio and mux steps.
- Cancel kills only that job's processes, through the Phase 1 per-operation registry.

---

## 5. Existing processors: audit and reuse

Each function was run on test media for this plan: 1080p, 720p and 320×240 synthetic clips, and tone plus silence.

### 5.1 Reuse table

| Function | Verified state | Use in Phase 3 | Change needed |
|---|---|---|---|
| `detect_silence` | Works | Silence findings and the "remove silences" cut plan | Minor bug: when audio *ends* in silence, it returns a ~0.1 s piece of that silence as speech. Fix and add a test. |
| `remove_silence` | Works (destructive whole-file re-encode) | Not called. The Studio removes silences as **timeline edits**, which is non-destructive and editable. | None; it stays for the old UI and desktop. **Later:** both were removed on 2026-12-03 (`c99ef68`), so `remove_silence` has no caller. M8 S2 corrected it and added `tests/test_remove_silence_regression.py` |
| `normalize_audio`, `AudioProcessor.normalize` | Work; single-pass `loudnorm` (dynamic mode) | Same filter, used as **two-pass linear** at the master stage (§4.3) | None to the legacy functions |
| `reduce_noise_video`, `AudioProcessor.reduce_noise` | Work (`anlmdn`; 1 s per minute of audio) | The clip audio effect "Noise reduction", with `anlmdn` (existing settings) or `afftdn` (faster) | Filter settings moved into one shared constant |
| `stabilize` | Works: vidstab is in this FFmpeg build | `video.stabilize` job → a **version** of the clip | Writes its `.trf` to the system temp folder, and when vidstab is missing it copies the input and **reports success**. The Studio checks availability first and passes a job tmp folder (new optional parameter, same default). |
| `auto_crop` | Works (centre crop) | Sequence aspect ratio + clip `cover`/offset. **Face-centred reframing:** the median position of YuNet faces in the clip (Phase 2 detector) sets the offset | None. Reframing that tracks a moving subject is **Not implemented** in Phase 3 |
| `generate_captions` | **Unavailable**: no Whisper installed | `transcribe.py` engine abstraction (§12 D1) | Cache the loaded model instead of loading it per call |
| `add_subtitles` | **Unavailable** (Whisper), and has 2 bugs | Not called by the Studio | Bugs: writes `<input>.srt` **next to the user's uploaded file**, and loads Whisper **without** the shared lock. Fix both; use the engine abstraction. |
| `trim`, `resize`, `speed`, `rotate`, `mute_audio`, `adjust_volume`, `audio_fade`, `color_filter` | Work | Their logic is reused as compiler node builders: `atempo` chain, presets, transpose map | Presets and `atempo` logic moved into shared helpers that the legacy functions also call. Same output. |
| `add_watermark` | Works | Watermark = an image clip on an upper video track (opacity, position presets from this function) | Position map shared |
| `export_gif` | Works | GIF export format (§4.7) | Palette file into the job tmp folder (optional parameter) |
| `burn_subtitles_file` + `_ffmpeg_filter_path` | Work (path escaping already regression-tested) | ASS burn-in (§4.5) | None |
| `make_proxy` | **Broken for most real videos** | `video.prepare` | **Bug:** the scale filter can produce an odd width (1920×1080 → 853×480, also 1280×720), and libx264 refuses to encode it, so no proxy is made. The old editor then silently plays the full-size original. Fix with `force_divisible_by=2`; add a keyframe every 0.5 s (`-g`) for smooth scrubbing. |
| `face_blur` (video) | **Broken**: `AttributeError: cv2 has no CascadeClassifier` (OpenCV 5) | Not in the Phase 3 milestones | Switch to the YuNet detector, as was done for images in Phase 2. It is an existing feature of the old UI and the desktop app. **Later:** switched to YuNet in M1 (`e40f41f`; the Haar cascade is used only where OpenCV still has it); the old UI and the desktop app were removed on 2026-12-03 (`c99ef68`). |
| `AudioProcessor.duck_music` | Works, but it is a **fixed −15 dB**, not ducking | Not used. Real sidechain ducking is in the compiler (§4.3) | Docstring corrected to say what it does |
| `get_media_info` | Works (ffprobe fallback from the closeout) | `probe.py` builds on `media_validation.probe_av` | Adds rotation, HDR and VFR flags |
| `extract_audio` | Works | `video.extract_audio` job | Output in the job tmp folder; format choice |

### 5.2 Correction to the Phase 1 closeout report

The closeout said proxies were tested with real media. The test used a **320×240** clip, which is never scaled, so the odd-width bug was not exercised. It affects any 16:9 HD upload in the old editor today. The fix, with tests on 1080p, 720p and portrait sources, is in **M2** (as decided in the review). The `detect_silence` trailing-piece fix is also in M2, before M4 relies on it.

### 5.3 Old-UI export (not used by the Studio)

`/api/video-edit-export` has three problems:

- It runs FFmpeg with `subprocess.run` directly, so its processes are **not** in the per-operation registry, and Stop cannot end them.
- It runs inside the HTTP request.
- It writes temporary files into the user's upload folder.

**Proposal:** route its FFmpeg calls through `processors._run`, under `operation("legacy-export:<id>")`, and use a tmp folder. Behaviour and output are otherwise unchanged. The old UI stays as it is otherwise.

### 5.4 Regression strategy

- `tests/test_processors_regression.py` gains:
  - 1080p, 720p and portrait proxy cases
  - YuNet video face blur
  - "no file written next to the input" for captions
  - the trailing-silence case
  - an equality check that the shared preset and `atempo` helpers produce the same filter strings as before
- `tests/test_legacy_routes.py` gains the old-UI export stopping under Stop.
- `test_desktop_smoke.py` and a fresh PyInstaller build in M8. The desktop app calls `VideoProcessor.remove_silence`, `normalize_audio`, `reduce_noise_video`, `auto_white_balance`, `stabilize`, `face_blur`, `auto_crop` and `add_subtitles`, with unchanged signatures.
- **Superseded (M8 S7 update, plan Q12):** the two items above no longer apply. The old web UI and the PyQt6 desktop app were removed on 2026-12-03 at the owner's request (`c99ef68`), with `test_legacy_routes.py` and `test_desktop_smoke.py`, so there is no desktop app to smoke-test or build. In their place, M8 checks that the old routes answer 404, that the kept parts (redirects, sign-in pages, language switcher, favicon) work, and that no live code refers to the desktop app (`tests/test_retired_ui.py`; `PHASE3_M8_PLAN.md` rows D1, D2 and E1). A desktop shell, if wanted, is new scope after Phase 3.
- The full Phase 2 image suite and the browser run, every milestone.

---

## 6. Analysis (M4)

### 6.1 Findings and techniques (all real measurements)

| Finding | Technique | Runs on |
|---|---|---|
| Scenes | FFmpeg `scdet` scene scores. Threshold calibrated on cut and non-cut test clips. | Proxy |
| Black frames | `blackdetect` | Proxy |
| Frozen frames | `freezedetect` | Proxy |
| Silence | `detect_silence` (existing, fixed) | Original audio |
| Speech | **Silero VAD** (ONNX on the installed `onnxruntime`) when downloaded (§12 D2). Otherwise reported as "quiet vs. sound (energy-based)" and **not** called speech. | Original audio, 16 kHz |
| Loudness | `ebur128`: integrated LUFS, LRA, true peak | Original audio |
| Noise floor / SNR | numpy on 50 ms RMS windows: noise = 10th percentile of the windows in **continuous non-speech pauses of at least 1.0 s**, excluding digital silence (short gaps between words do not add up); measured only when ≥ 5% of the file is speech or sound, otherwise reported as not measured. SNR = speech (or sound) RMS − noise. *(As built in M4.)* | Original audio |
| Clipping | Share of samples at ≥ −0.1 dBFS | Original audio |
| Resolution, aspect, frame rate, VFR, HDR, rotation | `probe.py` | Header |
| Letterboxing | `cropdetect` | Proxy |
| Camera shake | OpenCV phase correlation between downscaled frames at 10 fps → trajectory. Shake = RMS of (trajectory − its 1 s moving average), as % of the frame width, per **2 s window** (every window exactly 2 s; a shorter tail is covered by one more 2 s window aligned to the end). Only windows whose frames match well count. Severity comes from the strongest trusted window. Under 2 s of motion, or under half the windows trusted: "not measured", never "no shake". *(As built in M4.)* | Proxy |

**How findings are reported:**

- Each finding has a severity, a time range where it applies, the measured value and its threshold, and a heuristic confidence. The confidence is described as in Phase 2: not a calibrated probability.
- Results are cached per media item and analyser version.
- Thresholds are calibrated on generated test clips with known defects, as in Phase 2:
  - inserted black, frozen and silent sections
  - added shake
  - added noise
  - level changes
- **At least one real camera or phone clip** is also used. Phase 2 had no real camera images and was criticised for it, so I will ask you for one or two short real clips in M4 (§12).

### 6.2 Honest naming

The only trained models in Phase 3 are:

- Whisper, for transcription, when installed
- Silero VAD, for speech detection, when downloaded
- YuNet, for faces in reframing

Everything else is signal processing plus rule-based recommendations, and the UI and report say so.

---

## 7. AI-assisted editing (M5)

- **CutPlan** is a typed, allow-listed document, like Phase 2's `EditPlan`:

  ```json
  {"version": 1, "goal": "remove_silences", "base_revision": 41,
   "ops": [ {"op": "remove_range", "track": "t_a1", "start_us": 12000000, "end_us": 13450000,
             "reason": "1.45 s silence (−48 dBFS, below −35 dBFS)", "finding": "f_12", "enabled": true},
            {"op": "add_marker", "at_us": 61000000, "label": "Scene change"} ]}
  ```

  The ops are:
  - `remove_range`: ripple, across linked tracks
  - `keep_only_ranges`
  - `split_at`
  - `add_marker`
  - `set_gain`
  - `add_transition`

  Validated like a timeline: closed schema, ranges inside the sequence.
- **Goals:**
  - **Remove silences:** from silence/VAD findings, with padding and a minimum length the user can change.
  - **Remove dead air at the start and end:** black or frozen frames and silence.
  - **Scene markers:** split points at detected scenes.
  - **Short-form clip suggestions:**
    - Windows of 15–60 s are scored by speech density, loudness energy and scene-change rate.
    - When a transcript exists, windows start and end on sentence boundaries.
    - Each suggestion can become a **new sequence**, which can be set to 9:16 with face-centred reframing.
    - This is labelled as heuristic scoring, not content understanding.
- **Review:**
  - Removed ranges are shaded on the timeline, before and after.
  - Every op has a toggle and its reason.
  - The quick preview plays the result.
- **Apply:** applying creates a **new revision**. One undo, or "Restore", returns to the previous one. Nothing is rendered until the user chooses Render, and nothing touches the media files.
- **Future language-model planner:** it could only output a CutPlan, which passes through the same validator. A prompt can never become code, a shell command or FFmpeg input.

---

## 8. Captions and audio (M6)

> **Detailed plan:** `PHASE3_M6_PLAN.md`. Revision 1 (`79f0c36`) was approved in principle; revision 2 (`f8b9348`) and revision 3 (`d96e80f`) were accepted apart from final corrections; revision 4 (`823e13c`, two block-merge edge cases) was formally approved on 2026-12-03 and implementation authorised, stage by stage (S1–S5).
>
> **Decisions recorded in the revision 1 review:**
> - C1–C8, C10–C12: approved as recommended, with the revision 2 corrections.
> - **C5:** an additive `loop` field on audio items, for `aloop`. Its full lifecycle is in M6 plan §5.3.
> - **C6:** ducking is **analysis-based**: a gain envelope from the M4 speech ranges of the audible dialogue, replacing `sidechaincompress` in §4.3 below. With incomplete analysis there is no ducking at all, never a partial envelope. Since revision 3, analysis is required only for **relevant** dialogue: audible and overlapping the music track.
> - **C9:** D3 is extended with **Noto Sans SC for Simplified Chinese only**. Japanese, Traditional Chinese and Korean regional forms are flagged, not claimed.
> - Q2: the optional ASR packages and models may be installed once M6 implementation is authorised.
> - Q3: one commit per stage (S1–S5); M6 is accepted as one milestone.
> - Q4: the transcription, ducking and overlay thresholds are acceptance gates.
> - Q5: stabilisation moves to M7.
>
> **Recorded in the revision 2 review:**
> - `regex==2026.11.15` becomes a **core runtime dependency** (`requirements.txt`, added and installed in S2), so captions work without the optional ASR install.
> - The transcription block merge accounts for every discarded word; any boundary it cannot reconcile is flagged as uncertain, never reported as reliable.
>
> **Recorded in the revision 3 review:** anchor cuts discard and count any retained word that would start at or after the cut (no emitted word has `end ≤ start`), and the midpoint fallback classifies matched pairs too and is always unreliable.
>
> Where the text below differs from those decisions, the decisions win.

- **Transcription:**
  - `video.transcribe` job → words and segments with timestamps
  - language detection or a chosen language
  - Real progress: faster-whisper reports segment times. The old UI's time-estimated progress is not used.
  - Cancel kills only that job.
  - Without an engine, the panel says **Unavailable** and explains how to install one.
- **Cues from the transcript:**
  - at most 42 characters per line and 2 lines per cue
  - 1–7 s per cue
  - at most 17 characters per second
  - cues break at punctuation or pauses, using word timestamps
- **Caption editor:**
  - a list of cue blocks: edit text, change timing by dragging on the caption lane or nudging, split, merge, delete, add
  - track style: font, size, colours, outline, box, position, margin
  - import SRT or VTT (subtitle media already validated by Phase 1); export SRT or VTT
- **Audio:**
  - per clip: gain, mute, fades, denoise
  - per track: gain, mute, solo
  - ducking: music under dialogue
  - background music: add an audio file to a music track, with a "loop to fill" option using `aloop`
  - master: loudness target and limiter
  - extract audio: `video.extract_audio`, which creates a new audio file in the project
  - waveforms on the clips, from the `video.prepare` peaks

---

## 9. Security changes

These will be added to `docs/SECURITY.md` when they are built:

- The timeline, CutPlan and render settings are **data validated against closed schemas**. The FFmpeg graph is built only by the compiler from allow-listed nodes. User text reaches FFmpeg only as sanitised ASS dialogue in a file the server writes.
- All media references must be the caller's own and in the sequence's project. They are checked on save, on preview, on applying a plan and on render, and again when each of those jobs runs. Jobs read immutable revisions only.
- Derivative, preview and transcript routes are owner-checked. The preview cache is split by owner, and preview responses are `no-store`.
- Limits:
  - track, item and cue counts
  - document size
  - render length
  - output resolution (≤ 4K)
  - inputs per segment
  - GIF length
- Model downloads (Silero VAD, Whisper models) go only through the Phase 2 Model Center allow-list: HTTPS, hash-checked, started by a user click.
- Caption fonts come only from the bundled folder.

---

## 10. Milestones (one commit each)

Each milestone ends with: the full pytest suite, oxlint with 0 warnings, the frontend build, and the Phase 2 browser run. The status of each feature is recorded in the report as it lands.

| # | Delivers | Proven by |
|---|---|---|
| **M1** Foundation | Migration 0003. `timeline.py` validator. `sequences.py` (revisions, conflict check, `sequence_media`). Runner: lanes, data-only and derivative outputs. Sequence API. Job-type registration. Video Studio page skeleton with a real sequence list. Fixes: legacy-export process ownership, `add_subtitles` temp file and lock, video `face_blur` on YuNet. Runner limits and fairness (A4). Shared timeline JSON fixtures in `tests/fixtures/timeline/`. | Migration tests. Validator tests (≥ 60 rejection and normalisation cases). Save/409/restore tests. Two-lane runner tests (a light job completes while a heavy one runs). Ownership tests. Legacy regression. |
| **M2** Upload and preview | **Legacy fixes:** `make_proxy` odd width, and the `detect_silence` trailing piece (needed before M4 uses it). Upload → `video.prepare` (fixed proxy, filmstrip, waveform). Media bin with status. Player on proxies with Range requests. Metadata panel: duration, size, fps, VFR, HDR, rotation, audio. | Proxy tests at 1080p, 720p and portrait. Trailing-silence test. Rotation and VFR fixtures. Durations within 1 frame. Derivatives owner-checked and not in the media list. |
| **M3** Timeline | Multi-track editor: drag from the bin, move, trim, split, ripple and lift delete, link/unlink, snapping, zoom, track mute/solo/lock/hide, clip and track audio controls, undo/redo, autosave, Ctrl+S, conflict dialog, restore. Quick preview. **Wheel zoom (review request):** Ctrl+wheel zooms the time scale around the pointer (the time under the cursor stays under the cursor), plain wheel scrolls tracks vertically, Shift+wheel scrolls along the timeline; the + / − buttons stay; a Zoom to Fit control. Timeline zoom changes only the horizontal time scale, never the viewer. Zoom and scroll position are remembered per sequence as view preferences (browser storage), not timeline edits, so they never create a revision. | TS command tests (vitest, §12 D5) and matching Python validator tests on the same JSON fixtures. Unit tests for pointer-anchored zoom (the anchor time maps to the same screen x before and after, at both zoom limits and near 0) and a browser check that Ctrl+wheel over a later point keeps it under the cursor and adds no revision. Browser run: build an edit, reload, everything restored; two tabs give a conflict. |
| **M4** Analysis | §6. Analysis panel with findings on the timeline. Silero VAD if approved. | Each degradation detected on generated clips; clean clips give no major findings; at least one real clip; cache; ownership. |
| **M5** AI-assisted editing | §7: CutPlan, planner, review on the timeline, apply as a revision, short-clip suggestions as new sequences. **Added after M3 (approved):** timeline virtualisation (only clips in view are drawn; the 80-tile filmstrip cap goes with it); gap-free Quick preview at cuts (two players swapped, §4.6); the CutPlan states which tracks `remove_range` ripples (linked tracks; music unchanged unless asked). | Plan validator abuse tests. Applying the silence plan removes exactly the detected ranges (checked by re-analysing the render). Undo and restore. Scroll/zoom frame times measured on a long many-clip sequence. |
| **M6** Captions and audio | §8. Transcription if an engine is approved and installed. Caption lane and editor, styles, SRT/VTT, ASS writer, audio mixer, ducking, music loop, extract audio. **Added after M3 (approved):** keyboard movement of clips (nudge by frame or second, shared with caption-cue nudging), box selection, the §2.3 keys (J/K/L shuttle, ←/→ frame step anywhere, +/− zoom), track renaming and reordering (TrackInspector), and the accessibility build (accessible names, visible focus). | Sanitiser test (`{\fs200}` stays literal). Cue rules. Ducking measured: music level drops by the set amount under speech. Fades checked on the samples. |
| **M7** Rendering and export | §4: compiler, segments, cache, audio pass, mux, all formats, output checks, progress, cancel, recovery, render history, saved into the project. **Added after M3 (approved):** the editing controls rendering needs — manual transition editing (TransitionInspector), effect/look controls, and transform, crop and position controls. Rendering alone does not provide them. | Compiler unit tests. Renders checked by measurement: frame-exact cuts using frame-number test patterns, transition placement, track stacking, audio sync (beep and flash), loudness within ±1 LU, caption burn-in present. Cancel during a render doesn't touch another user's FFmpeg. Restart mid-render → retry reuses segments. |
| **M8** Integration | Browser E2E of the whole flow: upload → arrange → captions → audio → render → reload → re-render. Security sweep over every new route. Image Studio, old UI and desktop regression. `PHASE3_REPORT.md`, screenshots, ARCHITECTURE and SECURITY. | The acceptance list in the brief, one row each, with the test that proves it. **Release gates added after M3 (approved):** (1) a keyboard-only edit in the browser plus an automated accessibility scan; (2) measured performance on a 4-hour, 2,000-clip sequence; (3) render tests for compositing, transitions, effects and transforms; (4) the old `remove_silence` regression test; (5) `npm audit` and `pip-audit` clean or every advisory documented; (6) every out-of-scope item still labelled not implemented. **Regression checklist note:** `phase3_m3_flow`'s `zoom_stops_at_limit` is timing-sensitive under load (a 300 ms gesture window, recorded in `PHASE3_REPORT.md`). Re-run it before calling it a regression. **M6 builds and tests the keyboard-only workflow and the accessibility scan; M8 repeats both as final release gates.** |

**Milestone status (2026-12-10, matches `PHASE3_REPORT.md`):**

| Milestone | Status |
|---|---|
| M1 | Accepted |
| M2 | Accepted |
| M3 | Accepted |
| M4 | Accepted (`dfa0baf`) |
| M5 | **Formally accepted**: `c41b8a5`, with follow-ups `d890552`, `ea4f9e9`, `ca8945f`, `d035a5b` |
| M6 | **Formally accepted** (owner, 2026-12-10; S1–S5 and amendments A1–A3; closeout `16fd1ea`) |
| M7 | **Formally accepted** (owner, 2026-12-10, after the independent review of `96352a0`; accepted HEAD `96352a0`, including the follow-ups after M7; `PHASE3_REPORT.md`, "M7" sections) |
| M8 | **In progress** (`PHASE3_M8_PLAN.md` revision 7, `m8/plan` `d785352`; implementation on `m8/impl`): S1–S6 and S8 formally accepted; S7 in progress, not accepted (`PHASE3_REPORT.md`, "M8: …" sections). Before this update the row read "In planning (revision 6). Implementation not authorised" |

**Scope added after M3 (approved 2026-12-02).** The additions in the M5–M8 rows above come from the M3 closeout's classification of every M3 limitation (`PHASE3_REPORT.md`, "M3 limitations: where each one goes"). Three of them were in the M3 design (§2.3, §4.6) but not delivered and are now committed to later milestones: horizontal virtualisation and the two-player gap-free cut (M5), and the J/K/L, ←/→ and +/− keys (M6). Items with no commitment in Phase 3 are listed in §11 and stay labelled "Not implemented" wherever they could appear.

---

## 11. Not in Phase 3 (shown as "Not implemented" wherever they could appear)

- keyframe animation of position or scale
- motion tracking and subject-tracking reframing
- multicam
- colour wheels, curves and LUT import
- speed ramps
- generative video and AI B-roll
- speaker diarisation
- caption translation
- GPU encoding: NVENC, QSV and AMF are in the FFmpeg build but untested here
- collaborative editing by several people on one sequence (single-user multi-tab conflicts *are* handled)
- added after M3 (see the report's roadmap table): sync lock; insert-and-push and overwrite edit modes; undo history that survives a reload (revisions are the recovery); compositing of lower tracks in Quick preview (the Rendered preview shows them)

---

## 12. Decisions (all approved in the review, with these conditions)

The review's conditions:

- **D1:** pin the versions, keep it **Unavailable** until both the package and a model are installed, keep `openai-whisper` compatibility, and benchmark CPU speed on this machine.
- **D2:** pin the model revision and check its SHA-256. Without it, label the result "energy-based", never "speech".
- **D3:** **Inter** and **Noto Sans**, with their OFL notices. The **same files** are used by the browser and by libass. *Extended by M6 decision C9 (approved): **Noto Sans SC** (OFL) for **Simplified Chinese only**. Japanese, Traditional Chinese and Korean regional glyph forms are flagged, not claimed as supported.*
- **D4:** see §2.5: limits, fairness, one lock.
- **D5:** dev-only. The timeline JSON fixtures are shared by vitest and pytest.
- **D6:** fixes only, with regression tests. Desktop compatibility is kept.

The original proposals:

| # | Decision | Recommendation | Why |
|---|---|---|---|
| **D1** (M6) | Speech-to-text engine | **faster-whisper** as an *optional* install in `requirements-ai.txt`. Models (`base` ≈ 145 MB, `small` ≈ 480 MB, MIT) downloaded through the Model Center allow-list. `openai-whisper` stays supported if already installed. | It runs on CPU without PyTorch (CTranslate2 int8); its authors report up to 4× the speed of `openai-whisper` at the same accuracy (to be measured here in M6). The alternative needs PyTorch, an extra ~200 MB+. Without either, captions stay **Unavailable** but importing and editing SRT/VTT still works. |
| **D2** (M4) | Speech detection model | **Silero VAD** ONNX (~2 MB, MIT) through the Model Center | Real speech detection using the `onnxruntime` already installed. Without it, analysis reports energy only. |
| **D3** (M6) | Caption fonts | Bundle 2–3 **SIL Open Font License** fonts (e.g. Inter, Noto Sans, a bold display face), a few hundred KB each, in `static/fonts/` | The browser preview and the burned-in export then use the same font files, so captions look the same. OFL allows redistribution in a public repo. |
| **D4** (M1) | Two worker lanes in the existing runner | Yes | Otherwise a long render blocks previews and analysis. It is still one queue (one table, one state machine). |
| **D5** (M3) | `vitest` as a **dev-only** frontend dependency | Yes | The timeline commands are the riskiest client code and need unit tests. It is not shipped to users. |
| **D6** (M1/M2) | Fix the legacy bugs found in §5 (proxy, video face blur, `add_subtitles`, old-UI export ownership, silence tail) | Yes. Fixes only, with regression tests; no behaviour changes beyond the fix. | They are real bugs in features users have today. |

**I will also ask you for:** one or two short real phone or camera clips (with speech) for M4 and M7 calibration. They stay on this computer and are never committed.

---

## 13. Phase 2 review corrections (done: commit c409f06)

| Item | Done |
|---|---|
| Test counts | `PHASE2_REPORT.md` §1 said 126 new tests. The correct figure is **147**, matching `pytest --collect-only` (264 total at 55ee4fd; 267 now). |
| `PHASE2_PLAN.md` accuracy | Now describes the gray-edge colour-cast analysis, the gray-edge default white balance (gray-world still selectable), tile-Laplacian sharpness and Immerkær noise. |
| Background-image references | **Enforced:** same project only. Checked by the plan validator (`/plan`, `/preview`, `/edits`), the preview resolver, and the `image.edit` job at run time. Three new tests. |
| Confidence wording | Described as a heuristic estimate, not a calibrated probability, in both Phase 2 documents and in the UI tooltip. |
