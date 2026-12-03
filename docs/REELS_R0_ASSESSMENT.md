# Reels & Shorts Editor: R0 architecture assessment and R1 proposal

**Status:** **R0 FORMALLY ACCEPTED** by the owner. The accepted revision is **revision 5**, commit **`45e96fe`** on `reels/plan`. This note, recording the acceptance, is a documentation-only follow-up commit and changes nothing in the accepted content except the §5.3.3 wording fix listed in the change log.
- Revision 4 made the targeted corrections of the third R0 review, which conditionally approved the architecture direction. Revision 5 adds the client-profile lifecycle clarification of the fourth review. The change log at the end lists every change since revision 1.
- **Commit status.** At the owner's request this assessment is committed on the separate branch **`reels/plan`**:
  - the planning-only commit for revision 3 is **`f41c6a2`**;
  - revisions 4 (`e9118f6`) and 5 are separate, focused documentation commits on the same branch;
  - each commit contains only `docs/REELS_R0_ASSESSMENT.md`.
- **No implementation changes.** No code, schema, route, package, database structure or test has been changed.
- **`phase3/video-studio` is untouched** and remains at `2137e3e`.
- **R0 acceptance is not R1 authorisation.** The following remain strictly unauthorised until the owner explicitly authorises the next stage:
  - R1.0a (import-boundary guard);
  - R1.0b (shared-core extraction);
  - R1 and any other Reels implementation.

  Nothing in this document authorises implementation.
- **`reels/plan` is parked** after this acceptance record. It is not synchronised with any other branch until M8 is formally accepted and the owner authorises the branch sync (E15).
- **Phase 3 remains the immediate priority:**
  - the review of `2137e3e` is completed first;
  - M6 S3 stays on hold until that review is accepted;
  - M6 S4, S5, M7 and M8 each go through their own review and acceptance gates.

**Source:**
- *AI Kinz Studio — Claude Implementation Brief v3*: the "Phase 3 Extension — Reels & Shorts Editor" insert (pages 1–9) and the Phase 4 section;
- checked against branch `phase3/video-studio` at `2137e3e`;
- the owner's R0 reviews (four rounds) and the formal acceptance of revision 5.

**Boundaries kept:**
- The Reels workstream is separate from M6. The `2137e3e` review is a separate activity.
- M6 S3 is on hold pending that review. S4, S5 and M7 are not started.
- No ASR package, no ASR model, no `Testing123.mp4`.
- Nothing in Video Studio changes until a Reels implementation plan is approved.

**How to read this document.** Every statement carries one of these labels:

| Label | Meaning |
|---|---|
| ✅ **Operational** | Exists in the repository at `2137e3e` and works for the user today. I read the code; the evidence is named. |
| 📦 **Stored, not rendered** | The data structure and its validation exist, but nothing draws or exports it yet. **Not operational.** |
| 🗓 **Planned (M6/M7/M8)** | Approved in an existing Phase 3 plan, not built yet. |
| 🆕 **New for Reels** | Work for the Reels workstream. |
| ✔ **Agreed** | A decision the owner has agreed (preliminary until R0 is formally accepted). |
| ❓ **Needs approval** | A decision or detail still open. |

**Rule used throughout:** a capability is called operational only if the user can see or get its effect today. It does not count if its fields are only stored and validated.

**Export status.** The new Video Studio sequence/timeline system does not yet produce exported video. Its shared renderer and export pipeline are planned for M7. The existing legacy single-track editor retains its separate export functionality.

---

## 0. Summary

1. ✅ **Most of the shared editing engine exists already.** It is Video Studio's timeline:
   - closed timeline schema v1;
   - integer-microsecond time on an exact rational frame grid;
   - revisions with optimistic concurrency;
   - pure edit commands with undo/redo;
   - captions, fonts, the ASS writer, SRT/VTT;
   - the persistent job runner.
   - A Reels edit is the **same sequence document**, opened in a second workspace (✔ E2).
2. 📦 **Much of what Reels needs is stored but not fully rendered.** Scale, vertical position, rotation, crop, looks, colour, transitions and opacity over lower layers are stored and validated. In the new timeline system they are not drawn, or (opacity, `transform.x`) only partly previewed, and nothing exports them. M7 must implement and verify them (§3.2).
3. 🗓 **The renderer is the critical dependency.** The timeline compiler and export are **M7**, not started.
   - The order is **M6 S3–S5 → M7 → M8 → R1.0 → R1** (✔ E1).
   - R1 is not complete until a real export has been validated against the preview.
   - The shared composition specification is the single source of truth for both the browser preview and the M7 renderer (✔ E10). There is no Reels-only exporter and no second editing engine.
4. 🆕 **R1 needs no timeline schema change.** Schema v2 (additive, versioned) starts at R2. The server alone decides what each client may change, so an older or limited client cannot discard v2 data (§5.3, ❓ P1).
5. The safeguards are in §5:
   - one shared engine;
   - preview/export parity, with a measurement procedure;
   - schema v2 save protection, with HTTP responses and tests;
   - fractional frame rates;
   - the controlled module extraction.
   - Each roadmap stage has dependencies and acceptance criteria in §11.

---

## 1. What was checked

| Area | Evidence read |
|---|---|
| Timeline model and validation | `studio_api/video/timeline.py` (schema v1), `timebase.py`, `sequences.py`, migration `0003_video_studio.sql` |
| Frame maths in both languages | `studio_api/video/timebase.py`, `frontend/src/features/video/time.ts`, `commands.ts` (`toFrame`), `tests/test_video_timeline.py`, `tests/fixtures/timeline/03_ntsc_rounding.json` |
| API | `studio_api/api.py` (22 routes), `video_api.py` (29), `image_api.py` (12): 63 routes under `/api/v2`. Save and restore handlers and their 409/422 bodies in `video_api.py` |
| Captions and fonts | `captions.py` (ASS writer, reading rules), `subtitles.py`, `fonts.py`, `assets/fonts/fonts.json` |
| Preview | `QuickPreview.tsx` (what it draws, and its own on-screen note), `twoPlayer.ts`, `audioEngine.ts`, `playback.ts`, `CaptionOverlay`, `overlayGeometry.ts` |
| Rendering plan | `docs/PHASE3_PLAN.md` §4 (compiler, frame semantics, segment cache, export checks): approved, not implemented |
| Frontend | `app/App.tsx` (routes); `features/video/` (49 files), including `TimelinePanel.tsx`, `commands.ts`, `captionCommands.ts`, `useSequence.ts`, `SequenceList.tsx`; `types/video.ts` |
| Generator (Phase 4) | `generator.py` (DALL·E, Stable Diffusion, CogVideoX, Kling, Ken Burns), `pages/Generator/GeneratorPage.tsx` |
| Plans and status | `PHASE3_PLAN.md` §10, §11 ("Not in Phase 3"), §12; `PHASE3_M6_PLAN.md` §14 |
| Brief | All text pages. Images were extracted from the PDF; the Reels concept mockup was used for the layout spec (§10.2) |

**Test baseline at `2137e3e`:**

| Suite | Result |
|---|---|
| pytest | 868 passed, 17 skipped |
| vitest | 248 |
| e2e `phase3_m6_flow` | 48/48 |
| e2e keyboard/accessibility | 29/29, axe 0 violations |
| Earlier flows | M3–M5 e2e |

This assessment ran no tests: it changes nothing that runs.

---

## 2. Existing architecture map

```
Browser /studio (React 19 + TS 7 + Vite 8, React Router; no state library)           ✅
├─ AppShell (left nav · top bar)       pages/: Home, Projects, Image Studio, Video Studio,
│                                      Generator, Queue, Model Center, Settings
└─ Video Studio  (pages/VideoStudio/VideoStudioPage.tsx + features/video/*)
     ├─ useSequence.ts ─ load · autosave (1.5 s, one in flight) · Ctrl+S · 409 conflict dialog
     │                   checkpointQueue.ts (FIFO manual saves) · RevisionHistory
     ├─ commands.ts / captionCommands.ts ─ PURE edit commands → new document (undo/redo stack)
     │     frame maths shared with Python through JSON fixtures (tests/fixtures/timeline/…)
     ├─ TimelinePanel.tsx ─ DOM timeline, virtualised (virtual.ts), zoom.ts, keymap.ts, a11y.ts
     ├─ QuickPreview.tsx ─ ONE visible picture at a time (top visible clip), from proxies:
     │     <video> ×2 (twoPlayer.ts) or <img>; fit, speed, opacity of that one clip, transform.x
     │     framing for cover-fit; Web Audio mix (gain, mute/solo, fades); CaptionOverlay.
     │     NOT drawn: lower tracks, scale, y, rotation, crop, looks, colour, transitions
     │     (its own note says so on screen)
     ├─ Inspectors: ClipInspector, TrackInspector, CaptionEditor, CaptionStyle
     └─ AI Assistant: AnalysisPanel (M4), AutoEditPanel (M5), Captions (S2); Audio 🗓 S3
                │ fetch /api/v2 (session · CSRF · same Origin · owner checks)
                ▼  Socket.IO studio:job · studio:sequence (owner room)
Flask (web_server.py → studio_api/)                                                  ✅
├─ api.py ─ projects · media upload/remove/restore · jobs (cancel/retry) · settings
├─ video_api.py ─ sequences (CRUD, PUT timeline with base_revision, revisions, restore,
│                 duplicate) · derivatives · analysis · plans · fonts · caption parse/export
├─ video/ ─ timeline.py (closed schema v1 = the single source of truth) · sequences.py
│           timebase.py · prepare.py · probe.py · analysis.py · vad.py · faces.py
│           planner.py · cutplan.py · plan_job.py · captions.py · subtitles.py · fonts.py
│           graphemes.py · [🗓 M7: compiler.py · render.py] · [🗓 S3: audiograph.py]
├─ jobs/ ─ runner.py (persistent queue, light and heavy lanes) · procs.py (owned FFmpeg processes)
└─ SQLite: projects · media_assets(role: original|version|generated|export|asset|proxy)
           sequences · sequence_revisions (immutable) · sequence_media · media_derivatives
           video_analyses · transcripts · renders (🗓 written by M7) · cut_plans · jobs
```

**What the brief's entities are in the existing code:**

| Brief entity | Existing equivalent | Gap |
|---|---|---|
| EditingProject | ✅ `projects` row (media container) + **`sequences` row** (one edit: canvas, fps, tracks, revision) | Which editor a sequence opens in (🆕) |
| MediaAsset | ✅ `media_assets` (immutable originals, SHA-256, roles include `asset` and `generated`) + `media_derivatives` | — |
| EditingTrack | ✅ `tracks[]`: `video` / `audio` / `caption`, with lock, hide, mute and solo | Kinds `text` and `graphic` (🆕 R3/R4) |
| TimelineElement | ✅ Video/audio items (`start_us`, `in_us`, `out_us`, speed, fit); 📦 transform, crop, opacity over lower layers; ✅ caption cues | Free rotation, animation (🆕) |
| CaptionElement | ✅ A cue: id, times, text. Style is per track. | Word timings, per-cue overrides, presets, animation (🆕 R2) |
| Text / Graphic / Audio / Effect | ✅ Audio items (gain, fades); 📦 track ducking, effects `look` and `color`; ✅ images on video tracks | Text elements, blur/zoom, voiceover (🆕) |
| Animation | — | A preset list (🆕, ✔ E5) |
| Template / Brand kit | — | 🆕 R4 |

---

## 3. Capability register

The four tables below match the review's first four categories. Decisions (categories 5 and 6) are in §4.

### 3.1 Existing functionality verified in the codebase (✅ operational)

| Capability | Evidence |
|---|---|
| Any even canvas 16–7680 × 16–4320, so 9:16, 1:1, 4:5 and 16:9 sequences can be created and edited | `timeline._settings`; presets "Vertical 1080 × 1920" and "Square 1080 × 1080" in `SequenceList.tsx` |
| Rational frame rates (e.g. 30000/1001), exact integer frame maths in Python and TS | `timebase.py`, `time.ts` (BigInt); §5.4 |
| Up to 8 video, 8 audio and 4 caption tracks; 2,000 items; 10,000 cues; 4 h; 2 MB document | `timeline.LIMITS` |
| Still images on video tracks, shown in Quick preview | `timeline._item` (`media_type == "image"`); `QuickPreview.tsx` `<img>` |
| Timeline editing: place, move, trim, split, delete, ripple, linked audio/video, box selection, track rename and reorder, lock/hide | `commands.ts`, `TimelinePanel.tsx`; e2e `phase3_m6_flow` |
| Save with `base_revision`, 409 conflict dialog, revision history, restore, duplicate | `video_api.py`, `sequences.py`, `useSequence.ts` |
| Pure edit commands with undo/redo; locked-track invariant; frame snapping | `commands.ts`, `captionCommands.ts` (vitest and shared fixtures) |
| **Quick preview, for the one top visible clip only:** cuts, track order, hidden tracks, speed, fit (`contain`/`cover`/`stretch`), the clip's opacity (over the black stage, not over lower tracks), static `transform.x` framing of a cover-fit clip | `QuickPreview.tsx` (lines 140–158 and its on-screen note) |
| Audio in Quick preview: clip and track gain, mute/solo, fades, through one Web Audio graph | `QuickPreview.tsx`, `audioEngine.ts`, `playback.ts` (`gainAt`) |
| Caption track: language, style (12 bundled OFL fonts, Regular and Bold), cue editing and timing handles, SRT/VTT import/export, caption overlay in Quick preview | M6 S2 (accepted) and its UX follow-up (`2137e3e`, in review) |
| ASS writer with sanitised text and font-fallback runs; libass rendering checked against the browser overlay in the test harness (cap height within 3%) | `captions.py`, `tools/libass_render.py`, `overlayGeometry.ts`. **Burned-in captions in an exported video are M7.** |
| Upload, proxy, filmstrip, waveform | `prepare.py` |
| Static face-centred 9:16 reframing suggestion (M5 Auto Edit), shown through `transform.x` framing | `faces.py`, `planner.py` |
| Persistent job runner (light and heavy lanes), progress, cancel, retry | `jobs/runner.py` |
| Media roles `asset` and `generated` | migration `0001_initial.sql` |
| Keyboard map as the single source of shortcut documentation; accessibility harness (axe) | `keymap.ts`, M6 S1 |

### 3.2 Existing functionality stored or validated but not yet rendered (📦 not operational)

These values can be **stored and validated**, but the new sequence/timeline system does not fully render or composite them. It has no export at all yet (M7).
- **Some have preview-only behaviour today:**
  - speed, gain and fades are applied in Quick preview;
  - opacity is applied to the single visible clip only, over the black stage;
  - `transform.x` is shown only as cover-fit framing.
- **None of them is rendered into an output file** by the new system.
- They stay listed here until M7 implements them and its tests verify them.

| Stored and validated | Where it is validated | What is missing | Rendered by |
|---|---|---|---|
| `transform.scale`, `transform.y`, `transform.rotate` (0/90/180/270) | `timeline._item` | Not drawn in Quick preview, no export | 🗓 M7 |
| `transform.x` for `contain`/`stretch` clips, and for any clip in an export | `timeline._item` | Only the cover-fit framing is shown in preview | 🗓 M7 |
| `crop` | `timeline._item` | Not drawn, no export | 🗓 M7 |
| `opacity` **over lower tracks** | `timeline._item` | Quick preview shows one clip; there is no compositing | 🗓 M7 (export); preview compositing is listed in "Not in Phase 3" (plan §11) and becomes 🆕 LayerStage (E9) |
| Looks (7 presets), brightness/contrast/saturation | `timeline._effects`, `LOOKS` | Not drawn, no export | 🗓 M7 |
| Transitions (21 `xfade` types, audio crossfade) with exact placement rules | `timeline._check_track_items`, plan §4.2.1 | Not drawn, no export | 🗓 M7 |
| Track ducking parameters | `timeline._duck` | No ducking envelope in preview or export | 🗓 M6 S3 (envelope), M7 (export) |
| Speed, gain, fades **in an export** | `timeline._item` | Applied in Quick preview (✅ §3.1); no export | 🗓 M7 |
| Captions **burned into a video** | `captions.py` | The ASS file is written and checked in tests; no export uses it yet | 🗓 M7 |

### 3.3 Functionality planned under M6, M7 or M8 (🗓)

| Capability | Stage | State |
|---|---|---|
| Audio mixer, ducking envelope, music loop, audio graph | M6 S3 | On hold pending the `2137e3e` review |
| Speech-to-text with word timestamps | M6 S4 | Not started; not authorised (no ASR packages, models or `Testing123.mp4`) |
| M6 S5 (per `PHASE3_M6_PLAN.md`) | M6 S5 | Not started |
| Timeline compiler, segment cache, audio pass, export formats, output checks; rendering of everything in §3.2 | M7 | Not started |
| Transform/crop/position/transition/look controls in Video Studio | M7 | Not started |
| Release gates (security sweep, performance, regression) | M8 | Not started |
| Shared composition specification (`composition.py` / `composition.ts`) | Specified here; built with M7 so that M7 consumes it (✔ E10) | Not started |

### 3.4 New functionality that must be built for Reels (🆕)

| Capability | Stage |
|---|---|
| Separate navigation entry, route, New Reel dialog, `sequences.workspace` column | R1 |
| Reels workspace, format picker, reframe handles, configurable safe zones, LayerStage | R1 |
| Client profile header (sent from R1, enforced from R2), schema v2, save protection | R1 (header) / R2 |
| Caption designer (presets, word highlight, manual/estimated word timing with labels) | R2 |
| Text and graphic lanes; text, shape, sticker and logo layers; templates; brand kits | R3–R4 |
| Voiceover recording, SFX bin, simplified audio panel | R5 |
| Blur, zoom and motion presets (from the fixed preset list only) | R6 |
| Social export presets, export history in the workspace | R7 |
| LayerStage in Video Studio; cross-editor switching; editing v2 content in Video Studio | R8 |

---

## 4. Decisions

### 4.1 Agreed (✔ preliminary, until R0 is formally accepted)

| # | Decision | Owner's condition, recorded |
|---|---|---|
| **E1** | R1 starts only after M6, M7 and M8 are complete and the shared rendering pipeline is ready. | R1 is not complete until a real exported video has been validated against the preview. |
| **E2** | Reuse the project and sequence structure. Add a `workspace` distinction (`studio` / `reels`). No separate Reels project format. | — |
| **E3** | Closed schema. Explicit schema versions and migrations; no arbitrary unknown fields. | Older clients must not overwrite or discard v2 data; protected at API level (§5.3). |
| **E4** | Integer microseconds and the exact frame grid. | Fractional rates such as 29.97 fps without cumulative rounding error (§5.4). |
| **E5** | A controlled set of Reels animation presets. No general keyframe animation in Phase 3. | The plan amendment must not be readable as permission for a general animation system (P3). |
| **E6** | Word timings from S4 ASR when implemented and authorised. Manual and estimated timings are also supported. | Estimated timings are clearly labelled and never presented as verified. |
| **E7** | Emoji and stickers as licensed image assets, not colour emoji through libass. | The source is still a proposal (P4). |
| **E8** | MVP music is user-imported audio only. | — |
| **E9** | Layered Quick preview in Reels first; Video Studio adopts it in R8 using the same composition rules. | — |
| **E10** | The shared composition specification is the single source of truth for browser preview and final rendering. M7's compiler consumes it. No Reels-only exporter and no separate editing engine. | Strongly agreed. |
| **E11** (was P6) | The `features/editing-core` extraction is **R1.0**: a separate, behaviour-preserving refactor after M8 is formally accepted and before any R1 code (§5.5). | Its own review and test evidence. The guard is in its own commit (E16). |
| **E12** (was P7) | R1 gives Reels & Shorts a **separate entry point in the application navigation**. No top-bar editor-switch control in R1, and R1 does not depend on one. Cross-editor switching and deeper project compatibility belong to R8. | — |
| **E13** (was P8) | When commits are authorised, Reels planning and implementation live on a **separate branch**, never on `phase3/video-studio`. | — |

### 4.2 Owner decisions from the third R0 review (✔)

| # | Decision | Where specified |
|---|---|---|
| **P1** | **Approved**, with three extra requirements: released client profiles are immutable; the preservation guard protects every part a profile is not explicitly authorised to edit (default deny); and GET behaves compatibly for older clients, with tests. | §5.3 |
| **P2** | **Approved**: the Exact / Approximate / Not-shown classification and the measurement framework. Two corrections are made: the ITU-R BT.1359 statement, and the preview clock mapping. The export A/V gate is kept as proposed. | §5.2 |
| **P3** | **Approved**: a fixed, closed animation preset list. General-purpose keyframe animation stays outside Phase 3. | §5.6 |
| **P4** | **Twemoji is NOT approved as a dependency.** It remains a proposal pending licensing and attribution review at R4 planning. The initial Reels release uses first-party or user-imported stickers, and the MVP does not depend on Twemoji. | §5.7 |
| **P5** | **Approved**: documented, dated and configurable safe-zone guidance. The actual values are sourced and reviewed during R1 planning. | §5.8 |
| **E14** | **Export attribution:** never burned in automatically. When attribution-required assets are used: a copyable credit line in the export dialog, `credits.txt` in an export package, an optional credits end card, and a clear notice that attribution must accompany distributed content. | §5.7 |
| **E15** | **Branch synchronisation:** before R1.0 is authorised, `reels/plan` is updated from the final, formally accepted M8 commit, intervening changes are reconciled, and the required regression tests are run. No extraction or R1 work on the older base. | §5.5, §11 |
| **E16** | **R1.0 is split:** an import-boundary guard in its own preparatory commit, verified on its own (R1.0a), then the rename-and-import-only extraction (R1.0b) with identical existing test counts and results. | §5.5 |
| **E17** | **Client-profile lifecycle** (fourth review): the released profiles are `studio/1` and `reels/1` (R1, schema v1), `studio/2` and `reels/2` (R2), and `studio/3` (R8). No header continues to alias `studio/1`. Every released profile is immutable. The R2 server recognises `reels/1` (it is never `unknown_client`) but never treats it as schema-v2 capable. | §5.3.1, tests T27–T33 |

### 4.3 Still open (❓)

| Item | When it is decided |
|---|---|
| Safe-zone values (P5) | R1 planning |
| Sticker set and its licensing and attribution (P4) | R4 planning |
| Text block position tolerance (2 px, proposed within P2) | Confirmed with the M7 parity measurements |

The detailed R1 plan (migration number, exact routes, test ports) is a separate document, written only when R1 is authorised.

---

## 5. Architectural safeguards

### 5.1 One shared editing engine

**Rule:** the two workspaces differ only in UI and workflow. The parts below exist **once** and are imported by both. Neither editor gets its own editing engine, renderer or exporter.

| Concern | The single implementation |
|---|---|
| Document model and validation | `timeline.py` (Python) + `types/video.ts`, on shared fixtures |
| Frame maths and snapping | `timebase.py` / `time.ts` |
| Edit behaviour | Pure commands in `commands.ts` / `captionCommands.ts` (+ new command files for v2 element kinds, same pattern) |
| History | The same undo/redo stack, revision history and 409 dialog (`useSequence.ts`) |
| Persistence and save protection | `PUT /sequences/<sid>/timeline`, `sequences.py`, `savecheck.py` (§5.3) |
| Composition | `composition.py` / `composition.ts`: the single source of truth for preview and render (§5.2) |
| Rendering and export | The M7 compiler and the render job. Reels export calls the same render route with a named preset. |
| Captions and fonts | `captions.py`, `fonts.py`, `overlayGeometry.ts`, `captionFonts.ts` |
| Keyboard | `keymap.ts`: Reels keys are added to the same table |

**How this is enforced:**
- **Import boundary.** `features/reels/` may import from `features/editing-core/` but never from `features/video/`. A vitest check scans the import graph and fails otherwise. It is added in its own commit, R1.0a, before the extraction (§5.5).
- **Document changes only through shared commands.** `features/reels/` contains no document-changing logic. A Reels-only command is still a pure command in `editing-core` with fixture tests, so Video Studio can adopt it unchanged.
- **One render path.** The M7 compiler accepts only a `CompositionSpec`. There is no second path from a sequence document to FFmpeg, and a pytest check asserts that `compiler.py` reads the document only through `composition.py`.
- **Review rule.** Code review rejects a second implementation of any row of the table above.

### 5.2 Preview and export parity (✔ P2, approved with the A/V corrections)

**The source of truth** is the shared composition specification. It is computed from the sequence document and never stored.

```
sequence document (v1/v2)
   │ composition.py  ⇄  composition.ts      pure, no I/O; identical output on shared JSON fixtures
   ▼
CompositionSpec per frame: element → output-pixel box, crop, rotation, opacity, z-order,
                 visibility interval [S, E) in frames, preset animation values at T(f), text runs + fonts
   ├──▶ browser preview (LayerStage): DOM layers positioned from the spec
   └──▶ M7 compiler: FFmpeg graph + one ASS file, built from the same spec
```

**Exact meanings, fixed with M7:**
- `transform.x` keeps the M5 meaning: units of output width;
- `transform.y` is in units of output height;
- `scale` is relative to the fitted size;
- rotation is about the element's centre;
- crop is applied before fit;
- visibility uses the frame intervals of §5.4.

#### 5.2.1 Parity classes

Every composition feature is in exactly one class. The class is fixed in code, tested, and shown in the UI.

| Class | Meaning | Features |
|---|---|---|
| **Exact** | At a paused or seeked frame, the preview matches the export within the tolerances of §5.2.2. Gated by tests. | Element boxes: fit, scale, position, crop, rotation. Layer order. Opacity of image and video layers. Caption and text visibility intervals and word-highlight intervals. Text cap height and position. Preset animation values for position, scale and opacity. Sticker and logo boxes. |
| **Approximate** | The preview shows an approximation. The export is the authority; only the export is gated. The UI labels the feature "approximate" while it is visible at the playhead. | Transitions; looks, colour adjustments and blur (unless a measured mapping passes ΔE ≤ 3, which moves them to Exact); glyph shapes and kerning (different rasterisers; only cap height and position are promised); timing **during real-time playback** (the browser may present frames late or drop them); preview A/V sync. |
| **Not shown in preview** | Not drawn. The UI says so and points to the Rendered preview. | Video layers beyond the decoder cap ("simplified preview"); anything M7 renders that LayerStage does not yet draw. |

**UI labelling rule.** A **"Preview differences"** indicator on the stage lists every Approximate or Not-shown feature active at the playhead, e.g. "Transition: approximate" or "2 video layers not shown". It is hidden when there are none. An e2e test checks the indicator for one fixture of each class. This extends the existing honest-labelling rule of Quick preview.

#### 5.2.2 Tolerances (✔ approved; text position ❓ confirmed with M7)

| Measure | Tolerance | Applies to |
|---|---|---|
| Box edges | ≤ 1 output pixel per edge | Exact-class boxes |
| Text cap height | ≤ 3% (the existing libass gate) | Captions and text |
| Text block position (proposed) | Centre within 2 output pixels | Captions and text |
| Cue, word and element timing | **Exact to the frame**: first and last frame equal `F(start)` and `F(end) − 1` | Export always; preview at seeked frames |
| Opacity | ± 2/255 on a flat patch | Exact-class opacity |
| Colour (where exactness is claimed) | Mean ΔE₀₀ ≤ 3 over the patch interior | Looks/colour only if moved to Exact |
| **A/V sync, export (gate)** | Flash-to-beep offset ≤ one frame duration (≤ 33.4 ms at 29.97 fps) at the start, middle and end of a 10-minute render; the offset changes by at most half a frame from start to end (no drift) | Every export format |
| **A/V sync, preview (approximate, non-gating)** | Measured and reported each run. Engineering target ≤ 2 frames (~67 ms at 30 fps). This is a practical target only, **not** a perceptual threshold. ITU-R BT.1359 gives asymmetric detectability thresholds of about 45 ms when audio leads video and about 125 ms when audio lags, so a 2-frame audio lead would exceed the audio-leading threshold. Not a gate. | Quick preview / LayerStage |

#### 5.2.3 Measurement procedure

1. **Fixtures.** Each one is a pair in `tests/fixtures/composition/`:
   - a sequence document;
   - the expected `CompositionSpec`.

   pytest and vitest both run every fixture (as the existing timeline and caption fixtures are run). Each fixture exists at 30 fps and at 30000/1001.
2. **Test media.** It is generated at test time with FFmpeg `lavfi` sources (`testsrc2`, `color`, `sine`), so no external or personal media is used.
   - **Box pattern:** a 1920 × 1080 mid-grey frame with 16 × 16 markers in four unique colours at the corners (16 px survives 4:2:0 chroma subsampling).
   - **Colour patches:** 64 × 64.
   - **Timing marker:** a per-word coloured marker.
   - **Sync clip:** a white flash on frame `F(k·10⁶)` and a 1 kHz beep starting at k seconds.
3. **Export side.** Run the real M7 render job, then decode exact frames with FFmpeg `select=eq(n\,f)`. Decoding converts to full-range RGB with an explicit BT.709 matrix, so the conversion is not left to defaults.
4. **Preview side.** In Playwright, LayerStage is shown at output size (1080 × 1920) with `deviceScaleFactor: 1`, so one screenshot pixel is one output pixel. The test seeks to `T(f)`, waits until the frame is presented (`requestVideoFrameCallback`, paused), and screenshots the stage element.
5. **Boxes.** Locate each corner marker by colour (per-channel threshold) and take its centroid. Derive the box edges, then compare:
   - export against the spec;
   - preview against the spec;
   - export against preview.
6. **Text.** Cap height is measured with the method of the existing M6 S2 caption gate. Position is the centre of the ink bounding box.
7. **Timing.**
   - **Export:** decode every frame in a window around each cue or word, find the first and last frame showing its marker, and compare exactly.
   - **Preview:** at `T(S)`, `T(E−1)` and `T(E)`, assert what is visible (DOM state and screenshot).
8. **Colour.** Convert sRGB to CIELAB (D65), then compute the mean ΔE₀₀ over the inner 50% of each patch.
9. **A/V sync.**
   - **Export (gate).** Take the flash frame index and convert it with `T(f)`. Detect the audio onset as the first sample whose 1 ms envelope exceeds −20 dBFS. Both times are in the file's own timeline, so they compare directly.
   - **Preview (measured, non-gating).** Both events are first mapped to the **performance clock** (`performance.now()` time base). Video media time is never compared with the audio context's time.
     - **Video:** the `requestVideoFrameCallback` call for the flash frame (identified by its `mediaTime`) gives `expectedDisplayTime`: the browser's estimate, on the performance clock, of when that frame is displayed.
     - **Audio:** an `AudioWorklet` tap on the master output finds the onset of the beep and its context time, `t_ctx = (currentFrame + i) / sampleRate`. `AudioContext.getOutputTimestamp()` returns a pair `{contextTime, performanceTime}`: the context time being output at that performance time. Read it close to the onset and map: `t_audio = performanceTime + (t_ctx − contextTime) · 1000`.
     - **Offset** = `t_audio − expectedDisplayTime`. It is reported for every beep, with its sign (positive = audio lags).
   - **Limitations, stated in every report:**
     - Both values are the browser's own estimates, not measured light or sound. Device and OS output latency (Bluetooth, the system mixer) may be missing from `getOutputTimestamp()`.
     - `expectedDisplayTime` is the compositor's estimate, not the moment the display shows the frame.
     - Headless test browsers may use a fake audio device.
     - The browser coarsens timer resolution.
     - The result is therefore an engineering indication, not a perceptual measurement. A true end-to-end figure would need an external camera and microphone, which is out of scope.
10. **Report.** Every parity run writes a JSON result (fixture, frame, measure, value, tolerance, pass), kept with the stage's test logs.

### 5.3 Schema v2 backward compatibility and save protection (✔ P1, approved with additional requirements)

**Goal:** no client can lose v2 data by saving. That covers an older Video Studio tab, a stale browser build, and a client that cannot edit a v2 element kind.

**The server is the authority.** The client never declares what it may edit, so a client cannot grant itself permission.

#### 5.3.1 Client profiles: owned by the server

- **The header.** From R1, every build sends `X-Aikinz-Client: <editor>/<generation>`, for example `studio/1` or `reels/1`. The header only **names** a profile.
  - The number is the profile's generation, not a schema version: `studio/3` still reads and edits schema v2.
- **The table.** What each profile may change is fixed in a server-side table, `savecheck.CLIENT_PROFILES`.
- **No client declaration.** Any `editable` field or similar in the request body is ignored. A test proves this.

| Profile | Introduced in | Sent by | Can read | May edit and save (explicit allow-list) |
|---|---|---|---|---|
| *(no header)* | — (alias) | Every build deployed before R1 | Treated **exactly as `studio/1`**, permanently | As `studio/1` |
| `studio/1` | R1 | R1 Video Studio | Schema v1 | v1 parts of schema-v1 documents |
| `reels/1` | R1 | R1 Reels & Shorts | Schema v1 | v1 parts of schema-v1 documents. **Never schema-v2 capable.** |
| `studio/2` | R2 | Video Studio from R2 until R8 | Schema v1 and v2 | **v1 parts only, permanently.** All v2 parts are protected. |
| `reels/2` | R2 | Reels & Shorts from R2 | Schema v1 and v2 | v1 and v2 parts |
| `studio/3` | R8 | Video Studio from R8 | Schema v1 and v2 | v1 parts plus the v2 editing capabilities approved for R8. A **new** profile; `studio/2` is unchanged. |
| Any other value | — | — | — | From R2: refused, **400 `unknown_client`**. In R1: logged only, not refused. |

**Rollout of the header.**
- **R1:** both editors send their profile (`studio/1`, `reels/1`). The server recognises and records `studio/1`, `reels/1` and the no-header alias. Nothing is enforced, because no schema-v2 document can exist yet.
- **R2:** enforcement starts, and `studio/2` and `reels/2` are added. The R2 server keeps recognising `studio/1`, `reels/1` and the no-header alias with **exactly** their R1 meaning. They can still open and save schema-v1 sequences, but they are refused any schema-v2 document (§5.3.2–5.3.4).
- **R8:** `studio/3` is added. No earlier profile changes.

**Profile immutability.**
- A profile's meaning is fixed once a build that sends it is released: its name, the schemas it can read and its allow-list. Its permissions are never widened or changed silently.
- The profile table only grows. A released profile is never removed, so an old tab is never answered with `unknown_client`.
- New permissions always mean a **new profile name**. For example, R8 adds `studio/3`; it does not change `studio/2`.
- Builds still sending an old profile keep the old, narrower rights.
- **Test:** a frozen snapshot of every released profile (name, highest schema, allow-list) is in the test suite. Changing a released entry fails the test. Adding a new entry is allowed only together with its snapshot.

**Default deny.**
- Each profile lists only what it **may** change. Everything else is protected: every element kind, track kind and field the profile is not explicitly authorised to edit, including any added in a later schema.
- Protected parts are compared as canonical JSON, with elements matched by `id`.
- For `studio/2`, the protected parts include:
  - every `text` and `graphic` track: its content, and its position in the track list;
  - every cue that has `words`, `timing_source` or `style_override`: the whole cue, including its text and times;
  - the caption-track style fields `preset`, `highlight` and `animation`: the whole style object of such a track;
  - every item with `animation` or a rotation outside 0/90/180/270: the whole item.

**Classification of every schema field (test).**
- `savecheck.FIELD_CLASSES` lists every field path and element/track kind the validator accepts, with the schema version that introduced it.
- A pytest walks the validator's accepted fields and kinds for every schema version. It fails if any field or kind is not classified, or if any profile refers to an unknown path.
- A new field therefore cannot ship until it is classified. Until a profile explicitly lists it, it is protected for that profile.

**Threat model, stated plainly:**
- This protects against **accidental** loss by older or limited clients.
- It is not a permission boundary between people. A hand-made request naming `reels/2` comes from the owner, who may edit their own sequence in the Reels editor anyway.
- Authorisation is unchanged: session, CSRF, same-origin and owner checks on every route. The guard cannot let one user change another user's data.

#### 5.3.2 Rules on every save

These rules apply to `PUT /sequences/<sid>/timeline`, including "Keep mine" after a conflict.

The checks below run **in this order**. Checks 3 and 5–7 run in **the same database transaction** as the revision write. Each check reads the stored row that the save would replace.

**Why 422 and not 409 for the two schema refusals.** A build deployed today treats any 409 on save as an edit conflict and loads `current` into its conflict dialog, which would put a v2 document in front of a client that cannot show it. On a 422 the same build stops saving and shows the server's message (`useSequence.ts`: status `invalid`). So 422 is the safe answer for builds that already exist, and these refusals carry no document.

1. Existing checks: owner, size (413), JSON (400), `base_revision` format (422). These are unchanged.
2. **Client profile.** Look up the header in the table. Unknown → **400 `unknown_client`**.
3. **Stale client.** The profile's highest schema is lower than the stored schema, **or lower than the schema of the submitted document** → **422 `client_outdated`**. This catches a tab opened before an upgrade, even if it echoes `"schema": 2` back unchanged.
4. **Validation.** Validate against the document's own schema version. Invalid → **422** (existing body: `error`, `path`).
5. **Schema floor.** Stored document is schema 2 and the request document is schema 1 → **422 `newer_schema`**.
6. **Revision.** `base_revision` is not the current revision → **409** (existing conflict, unchanged).
7. **Preservation.** For every part the profile may not change, compare the request with the current revision. Any difference → **422 `would_discard`**, with the `path` of the first differing element and its kind.
8. Write the new revision.

#### 5.3.3 HTTP responses

New responses add a `code` field; existing responses keep today's bodies.

| Situation | Status | Body |
|---|---|---|
| Saved | 200 | Unchanged: `revision`, `duration_us`, `timeline`, `warnings` |
| Invalid document | 422 | Unchanged: `error`, `path` |
| `base_revision` is not current | 409 | Unchanged: `error`, `current` |
| v1 document onto a v2 sequence | 422 | `code: "newer_schema"`, `error: "This sequence has content from a newer editor. Reload the page."`; no document |
| The client's profile cannot support the **stored** schema **or the submitted document's** schema (save rule 3) | 422 | `code: "client_outdated"`, the same message; no document |
| Unknown client profile | 400 | `code: "unknown_client"`, `error` |
| Save would change protected content | 422 | `code: "would_discard"`, `error` naming the element ("This caption has word timings from Reels & Shorts…"), `path` |
| Restore of an older-schema revision without confirmation | 422 | `code: "newer_schema"`; no document |
| A client whose profile cannot read the document asks for it (§5.3.4) | 409 | `code: "client_outdated"`, `error`; **no document** |

**Compatibility with builds already deployed.** A build from before R1 sends no header (alias of `studio/1`). Neither it nor an R1 build (`studio/1`, `reels/1`) can open or save a v2 sequence:
- opening fails with a clear message (§5.3.4);
- a save from a tab opened earlier stops with the 422 message.

It never receives, displays or writes a v2 document.

#### 5.3.4 Reading (GET) with older clients

Saving is only half of the protection. A client must also not silently show an incomplete project.

**Read rule.** Every route that returns a timeline document applies the read rule:
- `GET /sequences/<sid>`;
- `GET /sequences/<sid>/revisions/<n>`;
- the `sequence` returned by duplicate, plan apply and restore;
- the `current` returned in a conflict.

| Client profile vs the document | Response |
|---|---|
| The profile's highest schema ≥ the document's schema, and it may edit everything present | 200, as today |
| The profile can read the schema but may not edit some parts (e.g. `studio/2` on a v2 document) | 200 with the document plus `"access": {"profile": "studio/2", "read_only": [paths…]}`. The editor shows those parts **read-only** ("Edit in Reels & Shorts") and the save guard still enforces it. |
| The profile's highest schema < the document's schema (every pre-R1 build with no header, and the R1 profiles `studio/1` and `reels/1`) | **409 `client_outdated`**: `error: "This sequence was made with a newer version of the editor. Reload the page to update."`, **no document**. A pre-R1 build shows this message as its load error (`useSequence.ts` displays the server's message) and displays nothing of the project. |

- The rule is checked against the schema of the document actually returned. An old revision that is v1 can still be read by an old client.
- Lists of sequences and revisions return only summaries (no document) and are unchanged.
- Socket.IO `studio:sequence` events carry only ids and revision numbers, never a document, and are unchanged.

#### 5.3.5 Revision history and explicit Restore

- Every accepted save is a new **immutable** revision (existing). A refused save writes nothing.
- **The only way to replace a v2 document with a v1 document is an explicit Restore** of an older revision:
  - the restore body must include `"allow_schema_downgrade": true`;
  - the client's profile must understand the current schema, so `studio/1` gets 422 `client_outdated`;
  - the UI first shows a confirmation listing what the restored version does not contain.
  - The restore is a new revision. **The v2 revision stays in history and can be restored again.**
- Restoring a revision of the same or a higher schema works as today. Restore is server-side copying and cannot discard anything.
- Duplicate copies the document server-side and preserves everything.

#### 5.3.6 Version handling

- The server reads v1 and v2.
- A v1 document is **never rewritten** unless it is edited. It becomes v2 only when a v2 feature is added (by a `reels/2` client).
- `upgrade_v1_to_v2()` is pure and round-trip tested on every fixture.
- An older server build refuses a v2 document whole ("unsupported schema version", as today) and never half-reads it.
- **Video Studio as `studio/2` (R2 until `studio/3` in R8):**
  - It shows protected content as read-only lanes or cues, labelled "Edit in Reels & Shorts", from the `access.read_only` list.
  - Its commands copy unknown parts unchanged; a vitest round-trip fixture checks this.
  - Rule 7 still protects the data if this ever fails.

#### 5.3.7 Tests (pytest unless marked; written with R2, except T15–T16, T27 (R1 part) and the R1 entries of T30/T33, which run from R1)

| # | Case | Expected |
|---|---|---|
| T1 | v1 document PUT onto a v2 sequence | 422 `newer_schema`; revision count unchanged; stored document byte-identical |
| T2 | No header (pre-R1 build) saving onto a v2 sequence, also with `"schema": 2` echoed | 422 `client_outdated`; no document in the body; nothing written |
| T3 | `studio/1` header, same | 422 `client_outdated` |
| T4 | Header `reels/9`, `x/2`, empty or malformed | 400 `unknown_client` |
| T5 | `studio/2` changes a text-track item | 422 `would_discard`, `path` names it; nothing written |
| T6 | `studio/2` deletes or reorders a text track | 422 `would_discard` |
| T7 | `studio/2` edits the text or times of a cue that has `words` | 422 `would_discard` |
| T8 | `studio/2` changes rotation 12.5° → 0° | 422 `would_discard` |
| T9 | `studio/2` moves and trims video items only | 200; protected parts canonically identical afterwards |
| T10 | `reels/2` edits a text track and word timings | 200 |
| T11 | Body includes `"editable": ["text", …]` from `studio/2` | Ignored: still 422 for T5's change |
| T12 | "Keep mine" after a 409 conflict, carrying a protected change | 422 `would_discard` |
| T13 | Restore of a v1 revision onto a v2 sequence: without the flag; with the flag from `studio/1`; with the flag from `reels/2` | 422 `newer_schema`; 422 `client_outdated`; 200, new v1 revision, the v2 revision still listed and restorable |
| T14 | Two concurrent saves | One succeeds; preservation was checked against the revision actually replaced |
| T15 | v1 document on a v1 sequence with no header (today's behaviour) | 200. All existing tests pass unchanged. |
| T16 | Every existing v1 fixture | Validates unchanged |
| T17 | e2e: open the sequence in Video Studio; upgrade it to v2 in a Reels tab; Video Studio autosaves | "Newer editor" notice; no write; after reload the v2 content is intact and shown read-only |
| T18 | vitest: Video Studio commands on a v2 fixture | Unknown parts byte-identical after every command |
| T19 | Released-profile snapshot | Changing any released profile's schema or allow-list fails; `studio/2` allow-list equals the v1 parts; `studio/1` and `reels/1` read schema 1 only |
| T20 | Field classification | Every field and kind accepted by the validator (v1 and v2) is classified; an unclassified test field makes the test fail; a field not in a profile's allow-list is protected for it (422 on change) |
| T21 | GET `/sequences/<sid>` of a v2 sequence with no header, and with `studio/1` | 409 `client_outdated`; the body has no `timeline`, `media` or `current` |
| T22 | GET `/sequences/<sid>/revisions/<n>` from a pre-R1 client: n is a v2 revision; n is a v1 revision | 409 `client_outdated`; 200 with the v1 document |
| T23 | GET of a v2 sequence with `studio/2` | 200 with `access.read_only` listing exactly the protected paths |
| T24 | GET of a v1 sequence with no header (today's behaviour) | 200, byte-identical to today's response |
| T25 | Route inventory: every route whose response contains a timeline document | Each one applies the read rule (the test walks the URL map) |
| T26 | e2e with a build that sends no header (simulated pre-R1 client) opening a v2 sequence | The load-error message is shown; no timeline, lane or preview is drawn; the console has no uncaught errors |
| T27 | `reels/1` (R1 Reels client) GETs a schema-v1 sequence, edits it and saves | GET 200 with the document; PUT 200, new revision. Runs at R1 and again at R2 with enforcement active. |
| T28 | With R2 enforcement active, `reels/1` GETs a schema-v2 sequence (also `GET …/revisions/<n>` of a v2 revision) | 409 `client_outdated`; no `timeline`, `media` or `current` in the body |
| T29 | `reels/1` PUTs a schema-v2 document, both onto a v2 sequence and onto a v1 sequence | **422** `client_outdated` (never 409, so the R1 client does not mistake it for an edit conflict); no document in the body; nothing written. A v1 sequence is never upgraded by a `reels/1` save. |
| T30 | `reels/1` and `studio/1` headers on the R2 server | Recognised as released profiles: never 400 `unknown_client`; their highest readable schema is 1 |
| T31 | No header on the R2 server | Behaves byte-identically to `studio/1` in every T-case run with `studio/1` |
| T32 | Restore with `allow_schema_downgrade` from `reels/1` onto a v2 sequence | 422 `client_outdated` |
| T33 | Released-profile snapshot (extends T19) | The frozen snapshot holds every released profile (`studio/1`, `reels/1`, `studio/2`, `reels/2`, later `studio/3`) and the no-header alias, each with its readable schemas and allow-list. The test fails if any entry is changed or removed. Adding a profile requires adding its snapshot entry in the same change. |

### 5.4 Fractional frame rates (29.97 fps and others)

✅ **What exists (verified):**
- **Storage.** The rate is a reduced fraction `{num, den}` (the validator divides by the GCD), e.g. 29.97 fps = `30000/1001`. Times are integer microseconds, never seconds or floats.
- **Two exact functions**, identical in Python (`timebase.py`, integers) and TS (`time.ts`, BigInt):
  - frame containing time t: `F(t) = (2·t·N + D·10⁶) // (2·D·10⁶)` (halves round up);
  - first microsecond of frame f: `T(f) = ⌈f·D·10⁶ / N⌉`.
  - Tested: `F(T(f)) = f` for 24, 25, 30, 50, 60, 120 and 24000/1001, 30000/1001, 60000/1001, up to the 4-hour frame count (`test_frame_of_time_of_round_trip`).
- **Snapping** writes `T(F(t))` (`commands.toFrame`, used by clip and caption commands), so stored times sit exactly on frame starts. At 30000/1001, `T(90) = 3 003 000 µs` and `T(135) = 4 504 500 µs` (fixture `03_ntsc_rounding.json`).
- **No accumulation:**
  - a clip's frames are `S = F(start)` and `E = F(start + len)`; the **boundaries** are rounded, not the length;
  - touching clips therefore share one boundary frame;
  - 1,000 consecutive one-third-second clips at 29.97 keep exact boundaries (`test_touching_items_share_a_boundary_without_drift`).
- **Audio** uses its own sample grid at the sequence's selected sample rate, 44.1 kHz or 48 kHz (default 48 kHz): `num = sample_rate, den = 1` (`timeline._settings`). Audio edits are therefore sample-accurate.
  - A 29.97 fps frame is 1601.6 samples at 48 kHz (1471.47 at 44.1 kHz), so video and audio boundaries are each rounded on their own grid.
  - At any one point they are at most half a frame or half a sample apart, and the difference never accumulates.
- **Display.** Timecode is non-drop-frame (frames counted at the nominal rate, 30 for 29.97), the common editor convention. It is display only and never used for storage or arithmetic.

🗓 / 🆕 **What later stages must keep:**
- **M7 export** gives FFmpeg the exact rational rate (`fps=N/D`, `-r N/D`, `settb=expr=D/N`) and produces exactly `E − S` frames per clip (plan §4.2.1).
  - The output checks compare frame count and duration within one frame.
  - Tests at 30000/1001 and 24000/1001 are already in the M7 plan.
- **Composition, animations and word timings** are expressed in µs and converted to frame intervals with `F`.
  - Animation curves are sampled at `T(f)` for each output frame, never at a float step.
  - A 29.97 export therefore samples exactly the instants the preview uses.
- **Reels format presets** default to 30 fps; 29.97, 25 and 24 are offered under "More". Fixtures at 30000/1001 are added for every new element kind (text, graphic, word timings, animation).
- **Changing a sequence's frame rate** is not offered in the Reels workspace (as in Video Studio today). "Duplicate as …" creates a new sequence and re-snaps with `T(F(t))` in one pure, tested function.

### 5.5 Controlled module extraction: R1.0 (✔ E11, E15, E16)

**Precondition: branch synchronisation (E15).**
- `reels/plan` starts from `2137e3e`, before the rest of M6, M7 and M8.
- Before R1.0 is authorised, the branch is updated from the **final, formally accepted M8 commit**.
- Intervening changes are reconciled; this document is updated where M6, M7 or M8 changed a fact it relies on.
- The required regression suites are run on the updated branch, and their counts become the baseline for R1.0.
- No extraction or R1 work starts on the older base.

**R1.0a: import-boundary guard (its own preparatory commit).**
- **What:** a vitest check that scans the import graph and fails if any file under `features/reels/` imports from `features/video/` (§5.1).
- **Verified on its own:**
  - it passes on the real tree;
  - it **fails** on a test fixture tree containing a forbidden import, so the guard is shown to work;
  - all other suites are unchanged.
- **Test counts.** The commit adds only the guard's own tests (vitest count = baseline + those tests). The new counts become the R1.0b baseline.
- **Review:** reviewed separately, before R1.0b.

**R1.0b: extraction (rename and imports only).**
- **What:** move the shared pure modules and hooks from `features/video/` to `features/editing-core/`:
  - `time.ts`, `commands.ts`, `captionCommands.ts`, `captionRules.ts`, `captionFonts.ts`, `overlayGeometry.ts`, `virtual.ts`, `zoom.ts`, `keymap.ts`, `checkpointQueue.ts`, `useSequence.ts`;
  - `TimelinePanel.tsx` with its helpers.
- **How:** one commit with **no behaviour change, no new feature and no new or changed test**:
  - only file moves and import paths;
  - no Reels files in the same commit.
- **When:** after M8 is formally accepted, after R1.0a, and before any R1 code, on the Reels branch (E13).
- **Review:** its own review, with its own test evidence.
- **Proof that nothing changed:**
  - every existing suite (pytest, vitest including the R1.0a guard, all e2e flows including keyboard and axe) passes with **identical counts and results** to the R1.0a baseline, and the logs are attached;
  - `git diff -M --stat` shows only renames plus import lines;
  - the production bundle builds.

### 5.6 Animation scope: the exact plan amendment (✔ P3, approved)

**Current text** of `PHASE3_PLAN.md` §11 ("Not in Phase 3"), first bullet:

> - keyframe animation of position or scale

**Approved replacement.** It is applied to `PHASE3_PLAN.md` on the Reels branch in the first commit that is authorised to touch plan documents; it is not applied by this revision:

> - keyframe animation of position or scale, and **any general-purpose animation system**: user-defined keyframes, curves or timing graphs, an animation editor, per-property animation, or animation of any property not listed below.
>   - **Sole exception: the Reels & Shorts workstream (stages R2, R4 and R6).** That workstream may include a **fixed, closed list of named animation presets** defined in code and listed in `REELS_R0_ASSESSMENT.md` §6.2.
>   - Each preset has fixed curves shared by Python and TypeScript.
>   - Each preset exposes only these parameters: duration (100 ms – 2 s), easing (`linear`, `ease_in`, `ease_out`, `ease_in_out`) and, for motion presets only, an amount (1.0 – 1.3).
>   - Presets animate only position, scale and opacity of a whole element, and the highlight of caption words.
>   - Adding, removing or changing a preset requires owner approval.
>   - No preset exposes keyframes. The preset list is not a foundation for, and may not be extended into, a keyframe or general animation system in Phase 3.

### 5.7 Sticker licensing and export attribution (P4: Twemoji NOT approved; ✔ E14)

**Twemoji is NOT approved as a dependency.**
- It remains a proposal pending a licensing and attribution review at R4 planning, where every item below must be met.
- The initial Reels release uses **first-party or user-imported stickers only**. The MVP does not depend on Twemoji or on any third-party sticker set.

| Requirement | Detail |
|---|---|
| **Licence** | Twemoji graphics are CC-BY 4.0 (its code is MIT; we would use only the graphics). The licence permits use, copying, redistribution and modification, including commercially, with attribution. CC-BY 4.0 §2(a)(4) permits technical format changes such as SVG → PNG. |
| **Source to verify** | The original repository is no longer maintained by its first publisher; a community-maintained continuation exists. Which source is pinned, and its licence statement, is verified at R4 planning. |
| **Provenance** | `assets/stickers/<set>/manifest.json` records the repository URL, the tag or commit, the download date, the licence, and the SHA-256 of every shipped file. A curated subset is shipped, not the whole set. Files are unmodified, or marked "modified" with a description. |
| **Attribution in the app** | Credit ("Twemoji graphics by … licensed under CC-BY 4.0" with the licence link and an indication of changes) on the app's third-party notices page. The licence text sits next to the assets, and the credit is in the repository's notices file. |
| **Attribution in exported videos** | ✔ E14, below |
| **Trademarks** | No use of the original publisher's names or logos. The CC licence grants no trademark rights. |
| **Distribution** | Bundled with the app and served locally: no CDN hotlinking (privacy, availability). The licence and notice ship with every distribution of the assets. |
| **User stickers** | Users' own PNGs (role `asset`) are always allowed. The upload notice says the user is responsible for rights to what they upload. |
| **Alternatives** | Assessed against the same table: an owner-supplied set; other open emoji sets, whose licences must be verified first (a share-alike licence, for example, adds obligations). |

**Export attribution (✔ E14, owner decision).** It applies to any attribution-required asset: a third-party sticker set if one is ever approved, and any later licensed asset type.
- **Never burned in automatically.** Third-party attribution is never added to the exported video without the user choosing it.
- **Export dialog.** When the sequence uses attribution-required assets, the dialog shows a copyable credit line built from the assets' manifests.
- **`credits.txt`.** When the export is delivered as a package (e.g. video + SRT), the package includes `credits.txt` listing every attribution-required asset with its credit and licence link.
- **Optional credits end card.** A toggle adds a short end card with the credits, rendered by the normal export path.
- **User notice.** The dialog states clearly that the attribution must accompany the content when it is distributed.
- **Tests (at R4, with any such asset):**
  - credit line present and complete;
  - `credits.txt` contents;
  - the end card only when chosen;
  - nothing added when no attribution-required asset is used.

### 5.8 Safe zones (✔ P5 approach approved; values at R1 planning)

- **Source.** Each platform's own published creator guidance, where it exists.
  - Every entry records the source URL and the date it was checked.
  - An entry without published guidance is marked **"estimated"**, never presented as official.
- **Data, not code.** The zones are a versioned data file, `assets/safezones.json`. Each entry holds:
  - the platform and format;
  - the insets as fractions of the canvas;
  - the source, the date checked, and the status `published|estimated`.

  Updating it is a reviewed data change.
- **Configurable**, because platform layouts change:
  - toggle per platform, or none;
  - adjust the margins of a built-in zone;
  - define a custom zone.

  These settings are per user, in Settings.
- **Guides only.** Overlays are labelled "approximate interface areas". They never change the document or the export.
- **Values.** They are sourced, cited and reviewed during R1 planning.

---

## 6. Project model

### 6.1 Principles

1. ✔ **One document per edit:** the sequence's timeline.
   - The editor mode is the `sequences.workspace` column (`'studio'|'reels'`, default `'studio'`), added in an additive migration.
   - Changing the column creates no revision.
   - Either editor can open any sequence; how each case behaves is in §6.3.
2. ✔ **Integer microseconds and the rational frame grid** (§5.4).
3. ✔ **A closed, versioned schema**, with server-side save protection (§5.3).
4. ✅ **Track order decides compositing order** (existing rule). Video, graphic and text layers stack in track-list order. Captions are drawn on top. Audio is mixed.
5. ✅ **Every edit goes through a pure command**, with TS and Python agreeing on shared fixtures.

### 6.2 Schema v2 (🆕): additive fields; no v1 field changes meaning

```jsonc
{
  "schema": 2,
  "settings": { /* v1 */ },
  "tracks": [
    { "kind": "video", "items": [ { /* v1 item */,
        "transform": { "scale": 1.0, "x": 0.0, "y": 0.0,
                       "rotate": 12.5 },               // v2: −180…180; v1 allowed 0/90/180/270
        "animation": { "in": {"preset": "pop", "duration_us": 300000, "easing": "ease_out"},
                       "out": null, "motion": {"preset": "slow_zoom", "amount": 1.1} } } ] },
    { "kind": "caption", "style": { /* v1 */,
        "preset": "karaoke",                               // tiktok_bold|karaoke|minimal|pop|creator|business|custom
        "highlight": {"mode": "word", "color": "#6366F1", "box": true},
        "animation": {"preset": "word_by_word", "duration_us": 300000, "easing": "ease_out"} },
      "cues": [ { /* v1 cue */,
        "words": [ {"start_us": 1300000, "end_us": 1610000, "text": "Here", "emphasis": false} ],
        "timing_source": "asr" /* | "manual" | "estimated" */,   // E6: drives the label
        "style_override": { "color": "#FFD400" } } ] },
    { "kind": "text", "id": "t_x1", "name": "Text", "locked": false, "hidden": false,
      "items": [ { "id": "x_01", "start_us": 0, "end_us": 3000000, "text": "Productivity Tips",
                   "style": { /* caption-style fields + weight, align, letter_spacing */ },
                   "box": {"x": 0.5, "y": 0.18, "w": 0.8},   // fractions of the canvas
                   "transform": {"scale": 1.0, "rotate": 0}, "opacity": 1.0,
                   "animation": { "in": {"preset": "slide_up", "duration_us": 400000}, "out": null } } ] },
    { "kind": "graphic",
      "items": [ { "id": "g_01", "start_us": 0, "end_us": 5000000,
                   "source": {"media_id": "<32 hex>"} /* or {"shape": "arrow", "fill": "#FFFFFF"} */,
                   "box": {"x": 0.85, "y": 0.1, "w": 0.18}, "transform": {...}, "opacity": 0.9,
                   "animation": {...} } ] }
  ]
}
```

**Rules for new fields:**
- optional with a default;
- enums from allow-lists;
- every number range-checked;
- every text through the existing `_text` cleaning.

**Animation presets (✔ E5, wording ❓ P3)** are a closed list in code, with fixed curves stored as integer-scaled tables that Python and TS share. There is no user-editable keyframe. The proposed list:

| Group | Presets |
|---|---|
| In / out (element) | `fade`, `pop`, `slide_up`, `slide_down`, `slide_left`, `slide_right`, `zoom_in` (out = the mirrored curve) |
| Captions | `word_by_word`, `karaoke_fill`, `pop_word`, `typewriter` |
| Motion (R6) | `slow_zoom`, `pan_left`, `pan_right` |

Parameters are only those in §5.6.

**Words:**
- ordered, not overlapping, and inside their cue;
- their joined text equals the cue text after normalisation;
- editing a cue's text drops its words unless they still match;
- words are never silently re-timed.

**`timing_source`** is set by the command that created the words:
- `asr` only from an S4 transcript;
- `manual` when the user times them;
- `estimated` from the character-count split.

The UI shows an **"Estimated timing"** badge on such cues and in the caption designer, and the export dialog lists how many cues are estimated (✔ E6).

**Limits:** text items ≤ 500, graphics ≤ 500, words ≤ 100 per cue; document ≤ 2 MB (unchanged).

**Templates and brand kits** are their own rows, not part of the sequence. A template is a v2 document with **placeholder slots** instead of media ids, validated by the same validator in "template mode".

### 6.3 Opening sequences across the two editors

| Case | Behaviour |
|---|---|
| Existing v1 sequence in Video Studio | Unchanged. No migration, no rewrite. |
| Existing v1 sequence in Reels | Opens as it is. A landscape canvas shows **Duplicate as 9:16** (the existing duplicate route plus a canvas change); the original is never altered. |
| Sequence created in Reels, opened in Video Studio from Projects or Video Studio's sequence list (R1) | Opens and edits normally while it is still v1 (R1 creates only v1 content) |
| v2 sequence in Video Studio (R2–R7) | v2 content appears read-only ("Edit in Reels & Shorts"); word highlighting is shown as plain cues with a notice. Saves are protected by §5.3. |
| Direct switching between the editors on an open sequence | Not in R1 (E12). R8. |
| v2 document read by an older server build | Refused whole by the version check |

---

## 7. Rendering of each element type

| Element | Browser preview (LayerStage) | Export (🗓 M7, from the spec) | Parity class and test (§5.2) |
|---|---|---|---|
| Video and image layers | `<video>`/`<img>` with CSS transform from the spec | `scale`, `crop`, `rotate`, `overlay` at spec pixels | Exact: box edges ≤ 1 px |
| Captions and text | DOM text with measured `ASS_TO_CSS` ratios (✅ existing method for captions) | libass via the ASS writer (✅ writer exists). Karaoke and highlight via writer-made `\k`/`\kf` and `\c` runs; pop/scale via `\t(\fscx\fscy)`. User text can never form tags (✅ sanitiser). | Exact: cap height ≤ 3%, position ≤ 2 px, timing exact. Glyph shapes approximate. |
| Shapes | SVG | The same SVG rasterised once to PNG at output size, then overlay | Exact: box edges ≤ 1 px |
| Opacity | CSS `opacity` | `colorchannelmixer` / overlay alpha | Exact: ± 2/255 |
| Looks, colour | CSS `filter` | `eq` and the existing look presets | Approximate (labelled) unless measured ΔE ≤ 3 |
| Transitions, blur | Approximate or not drawn, labelled | `xfade`, `gblur` | Approximate; export gated by the M7 frame-numbered tests |
| Zoom and motion presets | CSS transform from per-frame spec values | Scale/crop expressions from the same table | Exact at seeked frames: ≤ 1 px |
| Emoji and stickers (✔ E7) | `<img>` | Overlay of the same image file | Exact: box edges ≤ 1 px |

**The browser compositor (LayerStage):**
- a fixed-size stage scaled to the panel;
- at most **two** decoding `<video>` elements per video track with content at the playhead (the existing two-player swap);
- at most **four** decoders in total, with "simplified preview" in the Preview differences indicator beyond that;
- images, text and shapes are cheap DOM;
- audio stays on the existing Web Audio graph.

Reels uses it first. Video Studio adopts it in R8 (✔ E9).

---

## 8. Module structure and API

### 8.1 Frontend (after R1.0)

```
src/
  features/editing-core/   shared engine: UI-independent code + TimelinePanel (variant prop),
                           composition.ts (🆕), layerStage/ (🆕)
  features/video/          Video Studio–only: AnalysisPanel, AutoEditPanel, inspectors, mixer …
  features/reels/          🆕 ReelsWorkspace, ToolRail, FormatPicker, SafeZones, ReframeHandles,
                           PreviewDifferences, CaptionDesigner (R2), TextDesigner/StickerPanel (R4),
                           AudioPanel (R5), EffectsPanel (R6), TemplateGallery (R4), ExportPanel (R1/R7)
  pages/Reels/ReelsPage.tsx  🆕 route /studio/reels?project=&seq=, with its own left-nav entry (E12)
```

### 8.2 Backend

```
studio_api/video/            (the engine stays here; no package rename)
  timeline.py      v1 + v2 validator (split into timeline_schema/{v1,v2}.py if it passes ~900 lines)
  migrate.py       🆕 upgrade_v1_to_v2 (pure, round-trip tested)
  savecheck.py     🆕 CLIENT_PROFILES, schema floor, stale-client and preservation checks (§5.3)
  composition.py   🆕 CompositionSpec (shared fixtures with composition.ts)
  compiler.py, render.py, audiograph.py      🗓 M7 / S3, consuming composition.py
  templates.py, brand.py                     🆕 R4
studio_api/reels_api.py      🆕 only genuinely new routes
```

| Brief's endpoint | Here |
|---|---|
| `/api/editing/projects…` | ✅ existing `/api/v2/projects/<pid>/sequences`, `/sequences/<sid>`, `PUT /sequences/<sid>/timeline`; `PATCH /sequences/<sid>` gains `workspace` (🆕 R1) |
| `…/assets` | ✅ `POST /projects/<pid>/media` |
| `/api/editing/templates` | 🆕 `GET/POST /api/v2/templates`, `POST /api/v2/templates/<id>/apply` (R4) |
| Brand kits | 🆕 `GET/POST/PATCH/DELETE /api/v2/brand-kits` (R4) |
| `/api/editing/exports…` | 🗓 M7 render routes; social presets are named settings (R1/R7) |

**Database (additive only):**

| Change | Stage |
|---|---|
| `sequences.workspace` | R1 |
| `templates` | R4 |
| `brand_kits` | R4 |
| Built-in templates | R4: versioned JSON in the repo, validated by the same validator; no rows |

---

## 9. Phase 4 boundary (AI Generator)

- The editors never call providers.
- Phase 4 generation jobs reuse `generator.py` and save outputs as `media_assets` with role **`generated`** (✅ the role already exists).
- "Send to Reels & Shorts" / "Add to current project" attaches that media to a project and opens the chosen editor. The asset is then ordinary, editable media in **both** editors.
- Provider capability checks (aspect ratio, duration) belong to Phase 4.
- Nothing in R0–R8 depends on Phase 4.

---

## 10. UI layout specifications

### 10.1 Video Studio: unchanged (current layout)

```
┌ App nav ┬──────────────────────────── top bar: project · sequence · Saved · rev N ─────────────┐
│ …       │ Media bin /   │      Viewer: Quick preview | Rendered     │ Inspector (clip/track)  │
│ Video   │ sequences     │      the sequence's own canvas            │ AI Assistant tabs:      │
│ Studio  │               │      captions overlay, timecode, J/K/L    │ Analyse · Auto Edit ·   │
│ Reels & │               │                                           │ Captions · Audio        │
│ Shorts* ├───────────────┴───────────── resizable ───────────────────┴─────────────────────────┤
│ …       │ Timeline: ruler · V1..V8 · A1..A8 · C1..C4 · markers · playhead · zoom · box select │
└─────────┴──────────────────────────────────────────────────────────────────────────────────────┘
* new nav entry from R1 (E12)
```

- **R1:** no change to the Video Studio layout or top bar. Reels & Shorts is reached from its own navigation entry (E12).
- **R2–R7:** v2 content appears as read-only lanes or cues.
- **R8:** editor switching.

### 10.2 Reels & Shorts Editor (from the concept mockup, adapted to the real shell)

```
┌ App nav (collapsed to icons; "Reels & Shorts" entry active) ─────────────────────────────────┐
│ Top bar: Reels & Shorts · project/sequence name ✎ · ↶ ↷ · Saved·rev N · [Save] [Export ▾]    │
├──────┬──────────────────┬──────────────────────────────────┬─────────────────────────────────┤
│ Tool │ Panel for the    │  Format: 9:16 ▾  1080 × 1920     │ Properties of the selection     │
│ rail │ chosen tool:     │  ┌────────────┐                  │ (clip · caption · text ·        │
│ Media│ Media (All/Video │  │ portrait   │ safe-zone overlay│  graphic · audio)               │
│ Capt.│ /Image/Audio,    │  │ stage      │ (configurable,   │ Caption: text, font, weight,    │
│ Text │ import)          │  │ drag/pinch │  "approximate    │ size, colour, outline, box,     │
│ Stick│ Captions (presets│  │ to reframe │  interface areas"│ animation preset, easing,       │
│ Audio│  list)           │  └────────────┘                  │ duration, "Apply to all"        │
│ Effx │ Text · Stickers ·│  ⓘ Preview differences (if any)  │ Tabs: Properties · Style presets│
│ Tmpl │ Audio · Effects ·│  00:12.4 / 00:32.0  ⏮ ▶ ⏭  Fit ⛶ │                                 │
│      │ Templates        │                                  │                                 │
├──────┴──────────────────┴──────────────────────────────────┴─────────────────────────────────┤
│ Timeline (reels variant): Video · Captions · Text · Graphics · Audio lanes; eye/lock per lane; │
│ split · delete · duplicate · snap · zoom slider. Same keyboard model and a11y as Video Studio. │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

**Sizes:**
- tool rail 72 px;
- tool panel 280–320 px;
- properties 320–360 px;
- timeline 220–280 px and resizable (existing behaviour);
- below 1280 px the tool panel becomes a drawer.

**Guided flow:**
1. **New Reel** opens a dialog: format (9:16 default, 1:1, 4:5, 16:9; 30 fps, more rates under "More") and, from R4, a template.
2. It creates a project and sequence (`workspace='reels'`).
3. **Import** is the first step.

**Other rules:**
- Tools that are not yet built are hidden, not shown as fake controls. In R1 the rail shows Media only.
- **Accessibility:** the same rules as M6 S1 (named controls, roving focus, keymap table as the single source).

---

## 11. Roadmap: dependencies and acceptance criteria per stage

The order is **M6 S3–S5 → M7 → M8 → branch synchronisation → R1.0a → R1.0b → R1 → … → R8**.
- All Reels stages are on the separate Reels branch (E13).
- Each stage is one reviewed commit with full test output, as in M6.
- Every stage keeps all existing suites green with unchanged expectations (the regression gate) and hides or labels everything not yet built.
- No stage starts without the owner's authorisation.

| Stage | Depends on | Delivers (🆕 unless marked) | Acceptance criteria |
|---|---|---|---|
| **R0** Assessment | — | This document | ✔ **Accepted**: revision 5, commit `45e96fe` |
| **Branch sync** | M8 formally accepted; R0 accepted | `reels/plan` updated from the final accepted M8 commit; conflicts reconciled; document facts rechecked (§5.5, E15) | Required regression suites pass on the updated branch; their counts are recorded as the baseline |
| **R1.0a** Guard | Branch sync | Import-boundary check in its own commit (§5.5) | Passes on the real tree; fails on a fixture tree with a forbidden import; all other suites unchanged; reviewed on its own |
| **R1.0b** Extraction | R1.0a | Module move only (§5.5) | Identical existing test counts and results to the R1.0a baseline, with logs; diff shows only renames and imports; build passes; reviewed on its own |
| **R1** Social canvas | R1.0b; **M7** (compiler on the composition spec, render job, output checks) | Navigation entry and route, New Reel dialog, `workspace` column, client profiles `studio/1` and `reels/1` (sent and recognised, not yet enforced), LayerStage (one video layer + captions) with the Preview differences indicator, reframe handles, configurable safe zones, `TimelinePanel` reels variant, export presets 1080 × 1920 / 1080 × 1080 / 1080 × 1350 / 1920 × 1080 | §12 A1–A6. Never declared complete without a real export validated against the preview. |
| **R2** Caption designer | R1; schema v2 with §5.3 save protection; **S4** for ASR words (manual/estimated work without it) | Words, `timing_source`, presets, per-cue overrides, highlight and animation presets; ASS karaoke/animation tags; read-only v2 content in Video Studio; profiles `studio/2` and `reels/2`; enforcement of client profiles on save and read | §5.3.7 T1–T33 pass; parity: cue and word first/last frames exact, cap height ≤ 3%; estimated timings badged in editor and export dialog; v1 fixtures unchanged; 30000/1001 fixtures pass |
| **R3** Multitrack timeline | R2 | Text and graphic lanes in the reels variant; ordering, trim, split, snap, lock/hide on them through shared commands | Independent elements edited, saved and reopened with no timing loss (round-trip fixtures, including 29.97); undo/redo over every new command; keyboard-only edit and axe 0; protected-content tests extended to the new kinds |
| **R4** Graphics and templates | R3; the P4 licensing review at R4 planning (only if a third-party set is proposed) | Text elements, shapes, first-party and user-imported stickers (a third-party set only if separately approved), logos/CTA; templates (tables, routes, gallery, apply); brand kits; E14 attribution features if any attribution-required asset is approved | Template applied, customised, saved, reopened; template validation refuses invalid slots; brand kit applied to captions/text; parity per element type (§7); §5.7 provenance, notices and E14 tests when applicable |
| **R5** Audio | R3; **S3** (mixer, audio graph); M7 audio pass | Voiceover recording (microphone → upload as media), SFX bin, simplified audio panel over the existing mixer | Export A/V sync within the §5.2.2 gate; peaks ≤ −1 dBTP with the limiter; fades checked on samples; recorded voiceover is ordinary immutable media |
| **R6** Effects and transitions | M7 (effects and transitions in the compiler); R3 | Blur, zoom and motion presets; text motion presets (the §5.6 list only) | Each preset's per-frame values equal in Python and TS; rendered samples within 1 px; approximate items shown in Preview differences |
| **R7** Export and polish | M7 | Social presets finalised, SRT option, export history in the workspace, error and retry presentation | Long exports do not block the UI; outputs pass M7 checks (size, rate, duration ±1 frame, audio present); cancel affects only that job |
| **R8** Video Studio integration | R1–R7 | LayerStage in Video Studio (E9); cross-editor switching; the **new** `studio/3` profile (`studio/2` unchanged); cross-open tests | Both editors open and edit the same sequences; no regression in any Video Studio flow; parity tests also run in Video Studio |

**MVP** (brief §6): R1 + R2 + the R3 text lane + the R4 logo and template gallery (first-party or user-imported stickers; no Twemoji dependency) + basic R5 music + R7. Its critical path is M7.

---

## 12. R1 proposal (for approval later; not authorised)

**Goal:** a vertical project can be created, edited (place, trim, split, reframe), saved, reopened and exported, and the export matches the preview.

**Scope:**
1. **Navigation entry** "Reels & Shorts" in the left nav, the route `/studio/reels`, and the **New Reel** dialog (format picker as in §10.2).
2. **`sequences.workspace`** migration:
   - the `PATCH` field;
   - Home and Projects open a sequence in its own workspace.
   - No editor-switch control (E12).
3. **Client profile header** (§5.3.1):
   - Video Studio sends `X-Aikinz-Client: studio/1`; Reels & Shorts sends `reels/1`. Both are schema-v1 profiles.
   - A request with no header continues to alias `studio/1`.
   - The server recognises and records the profile but enforces nothing until R2, since no schema-v2 document exists in R1.
   - From R1 these two profiles are released, and therefore immutable: R2 and later servers must keep recognising them with exactly this meaning.
4. **Workspace:**
   - Media tool only;
   - properties: fit/fill, scale, position, crop, **Auto reframe** (✅ M5 face framing), speed, volume.
5. **LayerStage** for the single visible video layer plus the existing caption overlay, driven by `composition.ts`, with the Preview differences indicator.
6. **Reframe handles:**
   - drag sets x/y, a corner drag sets scale, snap to centre lines;
   - arrow keys move 1%, Shift+arrow 10%;
   - each change is one undoable command on the existing transform fields.
7. **Safe zones** (§5.8): configurable, labelled "approximate interface areas".
8. **`TimelinePanel variant="reels"`** with video, audio and caption lanes; the same commands and keys.
9. **Export panel:** social preset → M7 render job → progress, cancel, download. Captions burned in, or SRT separately.

**Not in R1:** schema v2, text, stickers, templates, animation, voiceover, new effects, editor switching.

**Tests:**

| Layer | Test |
|---|---|
| pytest | Migration (default `studio`, old rows unchanged); `PATCH workspace` owner checks; `studio/1`, `reels/1` and no header recognised as released profiles and recorded (T30, R1 part); an unknown header logged and not refused (enforcement is R2); `reels/1` GET and save of a v1 sequence (T27); the released-profile snapshot holds `studio/1` and `reels/1` (T33, R1 part); `composition.py` fixtures (including 30000/1001); export preset validation; a 9:16 render probed for 1080 × 1920, frame count `= max(E)`, audio present |
| vitest | `composition.ts` on the same fixtures; reframe commands (bounds, snapping, undo); safe-zone data and custom zones; the `TimelinePanel` reels variant; the R1.0a import-boundary check keeps passing |
| Parity (§5.2.3) | Landscape box pattern reframed to 9:16 at three transforms, at 30 and 29.97 fps: rendered frames vs stage screenshots, box edges ≤ 1 px; caption cue first/last frames exact; export A/V sync gate; JSON result kept |
| e2e `reels_r1_flow` | Nav entry → New Reel → import landscape clip → place → trim → split → Auto reframe → drag → save → reload (restored) → export → download → probe size, duration within one frame, audio. Open the same sequence from Projects in Video Studio: it opens and edits unchanged. |
| Keyboard/axe | The Reels workspace edited by keyboard only; axe 0 violations |
| Regression | Every existing suite unchanged |

**R1 acceptance criteria:**
- **A1:** a 9:16 project is created, edited, saved, reopened and exported. The output is 1080 × 1920 H.264/AAC MP4 and passes M7's output checks.
- **A2:** exported frames match the stage at the tested transforms (≤ 1 px), at 30 and 29.97 fps. Caption timing is exact, and export A/V sync is within the gate.
- **A3:** a sequence created in Reels opens and edits in Video Studio unchanged. A Video Studio sequence opens in Reels without modification.
- **A4:** no existing test changes its expected result.
- **A5:** everything not built is hidden or labelled; there are no fake controls; the Preview differences indicator is correct for the tested fixtures.
- **A6:** R1 is not declared complete until A1 and A2 are shown with a real exported file and its measurements in the report.

---

## 13. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| **M7 not started**, and every export exit depends on it | High: schedule | E1; M7 is the Reels critical path; M7 built on the composition spec (E10) |
| Stored-but-unrendered features mistaken for working ones | High: user trust, review accuracy | §3.2 kept until M7 verifies each item; Quick preview's existing note; Preview differences indicator |
| Preview/export mismatch | High: user trust | §5.2: one spec, two languages, shared fixtures, measured rendered-frame comparisons, parity classes shown in the UI |
| Older clients discarding v2 data | High: data loss | §5.3: server-owned profiles, schema floor, stale-client check, preservation check in the save transaction, Restore-only downgrade, read-only content |
| Engine or exporter duplication over time | Medium | §5.1: one implementation per concern, import-boundary check, compiler accepts only the spec, review rule |
| Browser performance with several video layers | Medium | Decoder cap, proxies, virtualised timeline (✅), measured on the M5 performance harness |
| Rounding drift at fractional rates | Medium | §5.4: exact integer maths (✅), sampling at `T(f)`, 29.97 fixtures for every new element |
| Word highlighting without ASR | Medium | E6: manual and estimated timings, badged |
| Animation scope creep | Medium | E5; the exact §11 amendment (§5.6) with a closed preset list |
| Fonts: no Arabic, partial Devanagari | Medium for some markets | Documented; per-character warnings apply to text elements too |
| Emoji not exporting | Medium | E7 |
| Music and sticker licensing | Medium: legal | E8; §5.7 requirements before any set is adopted; templates ship no third-party audio |
| Safe zones going out of date | Low | §5.8: sourced, dated data file; configurable; guides only |
| Two UIs doubling maintenance | Medium | Shared modules and the `TimelinePanel` variant |
| Module move destabilising code | Low | §5.5: guard first (R1.0a), then a separate rename-only commit with identical test results (R1.0b) |
| Reels branch built on an outdated base | Medium | E15: synchronise from the final accepted M8 commit and rerun the regression suites before R1.0 |
| A released client profile changed later | High: silent data loss | §5.3.1: immutable profiles with a snapshot test; new rights need a new profile; default deny with a field-classification test |
| Both editors open on one sequence | Low | Existing revision check and 409 dialog (✅), plus §5.3 |

---

## 14. What this assessment did not do

- **Commit status:**
  - The assessment is committed on `reels/plan` only.
  - Revision 3 is the planning-only commit `f41c6a2`; revision 4 is `e9118f6`; revision 5 is `45e96fe` (**formally accepted**); the acceptance record is its own documentation commit.
  - Each commit contains only `docs/REELS_R0_ASSESSMENT.md`.
  - `phase3/video-studio` is untouched at `2137e3e`.
- **No implementation:** no code, schema, migration, route, package or database change. No tests were run for this document, because nothing that runs changed.
- **Still open:**
  - Safe-zone values (P5) are sourced at R1 planning.
  - Any third-party sticker set (P4) is reviewed at R4 planning.
  - The text position tolerance is confirmed with the M7 measurements.
- The concept mockup was used for layout only. Its features are not claimed as existing.

---

## Change log

**Revision 1** (first R0 deliverable):
- architecture map;
- reuse versus new;
- unified project model and schema v2 sketch;
- module structure;
- wireframes for both editors;
- R0/R1 proposal;
- risks.
- E1–E10 were recommendations.

**Revision 2** (answering the first R0 review):
- Status labels: verified, planned elsewhere, to build, agreed, needs approval.
- §3 capability register: existing with evidence, and still to implement.
- §4: E1–E10 agreed with the owner's conditions; P1–P8 open.
- §5 safeguards:
  - one shared engine;
  - parity tests per composition feature;
  - schema v2 save protection: schema floor, client header, and a preservation check driven by a client-declared editable list;
  - fractional frame rates, verified against the code and tests;
  - the extraction as its own commit.
- `timing_source` on cues for E6.
- §11 dependencies and acceptance criteria for every stage.
- R1 criterion A6.
- Corrected the route count (63) and the snapping citation (`commands.toFrame`).

**Revision 3** (answering the second R0 review; this document):
- **Six categories kept apart.**
  - New label 📦 "Stored, not rendered".
  - §3 is split into 3.1 operational, 3.2 stored but not rendered, 3.3 planned M6/M7/M8 and 3.4 new for Reels. Decisions are in §4.
  - Quick preview's real abilities are stated precisely from `QuickPreview.tsx`: one visible clip, with fit, speed, opacity over black, cover-fit `transform.x`, and audio gain, mute/solo and fades. Revision 2 had listed opacity and fit only as schema fields.
  - "No feature produces an exported video today" is stated.
- **P1 redesigned.**
  - The server owns `CLIENT_PROFILES`. The client only names a profile in `X-Aikinz-Client`, and the revision 2 body declaration (`editable`) is removed and ignored.
  - Check order, run inside the save transaction.
  - A full HTTP response table (400 `unknown_client`, 409 `newer_schema` / `client_outdated`, 422 `would_discard`), with behaviour for builds already deployed.
  - The explicit Restore with `allow_schema_downgrade`; the threat model; tests T1–T18.
- **P2 expanded.**
  - Parity classes: Exact, Approximate, Not shown.
  - The Preview differences indicator.
  - The full tolerance table, including the A/V sync gate for export and a proposed approximate target for preview.
  - A ten-step measurement procedure with generated fixtures and media.
- **P3:** the exact replacement text for plan §11, with a closed preset list and parameters (§5.6).
- **P4:** Twemoji kept as a proposal only; licensing, provenance, attribution and distribution requirements, and the open export-attribution question (§5.7).
- **P5:** documented sources with dates; configurable zones as a data file; guides only (§5.8).
- **Decisions.** P6, P7 and P8 became agreed decisions E11–E13.
  - The "Switch editor" control is removed from R1: a separate navigation entry instead, and switching moves to R8.
  - Updated in §6.3, §10, §11 and §12; the e2e test and A3 were adjusted.
- **E10** reworded: the composition spec is the single source of truth for preview and render. Added the enforcement that the compiler accepts only the spec.
- R1.0 now requires M8 to be **formally** accepted, with its own review.
- Committed, at the owner's request, as `f41c6a2` on the separate branch `reels/plan`.

**Revision 4** (the targeted corrections of the third R0 review, which conditionally approved the architecture direction):
1. **P1 (approved, with requirements):**
   - released client profiles are immutable (snapshot test T19); `studio/2` stays v1-only permanently, and R8 adds the new profile `studio/3`;
   - the preservation guard is default-deny: an explicit allow-list per profile, everything else protected;
   - every schema field and kind must be classified (test T20);
   - new §5.3.4 on reading with older clients: a pre-R1 client gets an explicit 409 `client_outdated` with no document instead of an incomplete project; `studio/2` gets a read-only `access` list; tests T21–T26;
   - the save-time schema refusals changed from 409 to 422 with no document, because builds already deployed load `current` from any save 409 into their conflict dialog.
2. **P2 (approved, with corrections):**
   - removed the incorrect claim that a 2-frame preview offset is within the ITU-R BT.1359 thresholds; it is now stated as a non-gating engineering target, with the asymmetric thresholds (≈45 ms audio leading, ≈125 ms audio lagging);
   - the preview measurement maps both events to the performance clock (`expectedDisplayTime`; `getOutputTimestamp()` `{contextTime, performanceTime}`), with its limitations;
   - the export gate is unchanged.
3. **R1.0 split:** R1.0a, the import-boundary guard in its own verified commit; R1.0b, the rename-and-import-only extraction with identical existing test counts and results.
4. **Wording corrections:**
   - §3.2 now says "not fully rendered or composited in the new timeline system" and names the existing preview-only behaviour;
   - the export statement now distinguishes the new sequence/timeline system (no export until M7) from the legacy single-track editor (its own export);
   - the audio grid uses the sequence's selected sample rate, 44.1 or 48 kHz (default 48 kHz).
5. **Branch synchronisation (E15):** `reels/plan` is updated from the final, formally accepted M8 commit, with regression runs, before R1.0 is authorised.
6. **Decisions recorded:**
   - P1–P3 and P5 approved; P4: Twemoji not approved, with first-party or user-imported stickers for the initial release and an MVP without a Twemoji dependency;
   - export attribution (E14): never burned in automatically; a credit line in the export dialog; `credits.txt` in packages; an optional end card; a user notice.
7. **Commit status** in the header and §14 now reflects `reels/plan` / `f41c6a2`; the document is no longer described as uncommitted.
- Committed as `e9118f6` on `reels/plan`.

**Revision 5** (the client-profile lifecycle clarification of the fourth review; documentation and test specification only):
- **Profile table (§5.3.1)** now lists every profile explicitly:
  - `studio/1` and `reels/1` (R1, schema v1);
  - no header = `studio/1`, permanently;
  - `studio/2` (R2: reads v2, edits and saves v1 parts only) and `reels/2` (R2: reads and edits v2);
  - `studio/3` (R8: the approved v2 editing; `studio/2` unchanged).
  - The header number is a profile generation, not a schema version.
- **Rollout of the header:** R1 sends and recognises, with no enforcement; R2 enforces and adds profiles; R8 adds `studio/3`. Released profiles are never removed or changed.
- **The R2 server recognises `reels/1`** (never `unknown_client`) but never treats it as schema-v2 capable.
- **New tests T27–T33:**
  - `reels/1` GET and save of v1;
  - `reels/1` GET of v2 → 409 `client_outdated`;
  - `reels/1` save of v2 → 422 (never 409);
  - `reels/1` and `studio/1` recognised;
  - no header = `studio/1`;
  - `reels/1` restore downgrade refused;
  - the snapshot covers every released profile and the alias.
- **T19 extended.**
- **Kept consistent:** the decision register (E17), §5.3.4 read rule, §11 R1/R2 rows, §12 R1 scope item 3 and R1 pytest row, and §14.
- Committed as `45e96fe` on `reels/plan`.

**R0 formally accepted** (owner decision on revision 5, commit `45e96fe`). The acceptance record is a documentation-only commit:
- The status changed from "conditionally approved" to **formally accepted**, with the accepted revision (5) and commit (`45e96fe`). The open item "Formal R0 acceptance" is removed from §4.3, and the R0 row in §11 is marked accepted.
- **§5.3.3 wording fix (non-blocking note):** the save-response row for `422 client_outdated` now says that it applies when the client's profile cannot support **either** the stored schema **or** the submitted document's schema, matching save rule 3.
- Recorded:
  - R0 acceptance is not R1 authorisation: R1.0a, R1.0b, R1 and all Reels implementation remain unauthorised;
  - `reels/plan` is parked and is not synchronised until M8 is formally accepted and the owner authorises it;
  - Phase 3 (the `2137e3e` review, then M6 S3–S5, M7 and M8 through their own gates) remains the priority.
