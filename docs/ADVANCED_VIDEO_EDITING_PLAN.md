# AI Kinz Studio: Advanced Video Editing (AVE), joint plan proposal

| | |
|---|---|
| Status | PROPOSED, planning only. No implementation, installs, model downloads or app changes are authorised by this document. |
| Branch | `future/ave-plan`, made from `1b09627`. Separate from M8 (`m8/impl`), Phase 4 and `post-m8/plans`. |
| Authors | The owner's independent reviewer (ChatGPT) wrote the first draft, "Advanced Video Editing, Future Phase Planning Proposal". Claude reviewed it against the current code and wrote this joint version (2026-12-18). |
| Earlier record | Appendix B of `docs/PHASE4_PLAN.md` (rev 5, `9167e97`) records the four capabilities as a deferred direction. This plan does not change Phase 4 or that appendix. |
| When work may start | Only after: M8 formally accepted; Phase 4 implemented and formally accepted; this plan reviewed and approved by the owner; each stage separately authorised. |

The four capabilities, from the owner's reference screenshot:

1. a large effects library;
2. powerful search tools (find media by objects, dialogue and people);
3. keyframes and graphs;
4. colour wheels and auto adjust.

Everything is to be built as our own design. The reference shows a commercial editor's page; we do not reuse its look, its effect names (for example "Flash IV", "Laser Beam", "Dizzy"), its thumbnails or its assets, and we do not depend on the paid generator it advertises.

---

## 1. What Studio already has (the starting point)

The first draft planned from a blank page. In fact several building blocks exist, and the plan must extend them rather than build beside them.

| Area | What exists today (at `1b09627`) | Where |
|---|---|---|
| Timeline document | Closed, versioned JSON schema (`SCHEMA_VERSION = 1`), validated on every save and before every render. Unknown fields are rejected; every value is typed and range-checked; names come from allow-lists. Limit 2 MB per document. | `studio_api/video/timeline.py` |
| Clip picture properties | crop (fractions), rotate (0/90/180/270 only), fit (contain/cover/stretch), transform scale/x/y, opacity. All static: one value per clip. | `timeline.py`, `ClipPicture.tsx` |
| Effects on a clip | Up to 8 per clip. Video: `look` (7 presets: cinematic, vintage, bw, warm, cool, vivid, fade) and `color` (brightness, contrast, saturation). Audio: `denoise`. | `timeline.py` `_effects` |
| Transitions | 21 FFmpeg `xfade` transitions with exact frame rules. | `timeline.py` `TRANSITIONS` |
| Render | A pure compiler turns the validated document into FFmpeg filter graphs, using allow-listed filters only (`ALLOWED_FILTERS`). No user text enters a graph. | `studio_api/video/compiler.py`, `render.py` |
| Quick preview | Plays the timeline live in the browser with two `<video>` elements and a Web Audio graph. It does NOT draw transitions, looks, colour, scale, rotation or crop. | `QuickPreview.tsx` |
| Rendered preview | The exact result, rendered by the server for a short range. Correct but not live. | `RenderedPreview.tsx` |
| Undo and redo | Command history for timeline edits. | `history.ts`, `commands.ts` |
| Analysis | Scene-change scores, black and frozen frames, letterbox, shake, silence, loudness, clipping, SNR; optional Silero VAD. Cached per media. | `studio_api/video/analysis.py` |
| Speech | Whisper transcription with word timestamps, multilingual; captions. | `asr.py`, `transcribe.py`, `captions.py` |
| Faces | YuNet face detection (Model Center, hash-checked), used for static 9:16 framing. | `faces.py` |
| Models | Allow-listed downloads with size and SHA-256 checks, licences recorded, download only on click. | `studio_api/models.py` |
| FFmpeg build | 9.0.2 (gyan.dev essentials, GPL build) with `lut3d`, `curves`, `colorbalance`, `colortemperature`, `vibrance`, `selectivecolor`, `colorlevels`, `zscale`, `sendcmd`, `geq`, `gblur`, `vignette`, `lenscorrection`, `chromashift`, `noise`, `perspective`, CUDA filters (`scale_cuda`, `overlay_cuda`) and NVENC encoders (H.264, HEVC, AV1). | checked 2026-12-18 |
| Database | SQLite 3.49.1 with FTS5 full-text search available. | checked 2026-12-18 |
| Hardware | NVIDIA RTX 5070 Ti, 16 GB VRAM (Phase 4 plan §2). | `PHASE4_PLAN.md` |

Two consequences:

- The biggest technical gap is not effects or colour maths, which FFmpeg already provides. It is the live preview. Today the live preview shows none of the picture properties, so "preview and export look the same" (draft §5.2) is currently met only by the slow Rendered preview. Every one of the four features depends on closing that gap.
- Keyframes are a change to the timeline schema (version 2). That is a document change, not a database change, but it touches the validator, the compiler, the preview and every saved revision, so it belongs in the foundation, not in a later feature stage.

## 2. Review of the first draft

Kept as written: the purpose, the restrictions and sequencing (draft §1-2), the principles (§3: local and free, preserve features, non-destructive, never split media), the four feature scopes as the long-term target, the shared-architecture idea (§5), the testing categories (§7), the licence review (§8), the risk list (§9) and the definition of completion (§10).

Changed or added, with reasons:

| # | Draft | Change | Why |
|---|---|---|---|
| R1 | Effects (AVE-2) before keyframes (AVE-3) | The keyframe *engine* (data, interpolation, render, preview) moves into the foundation; only the graph-editor *UI* stays a later stage | Every effect and colour parameter must be animatable. Building effects first means retrofitting each one. |
| R2 | Colour (AVE-4) after effects | Colour comes first after the foundation | It is the smallest feature, highest value, needs no models, and proves the whole preview/render parity pipeline on simple maths before 40 effects depend on it. |
| R3 | Search is one stage (AVE-5) | Split: dialogue and metadata search (no models) and visual search (models) | Dialogue search reuses the existing transcripts and SQLite FTS5 and could ship early. Visual search needs models, licences and the Model Center, and should not hold anything else up. |
| R4 | "Preview and rendering consistency" as a goal | A measured parity gate per effect and per property, with numbers set in AVE-0 | Without a number, "looks the same" can't be accepted or failed. |
| R5 | "No DB schema change assumed" | Editing features need none (they live in the timeline document). Search will need new tables (an index); that migration is planned openly and goes through the backup-before-migration plan (post-M8 item D). | Honest about where data lives. |
| R6 | "People appearing in footage" | Split into "a person is in the shot" (detection) and "this specific person" (face recognition). The second is biometric data: opt-in, local only, deletable, owner decision. | Privacy. |
| R7 | Not mentioned | Accessibility: keyboard and screen-reader use of the graph editor, colour wheels and effect browser, as for every M6-M8 feature | Studio has a11y tests for all editing features; new ones must meet the same bar. |
| R8 | Not mentioned | Speed ramps (time remap), motion tracking, masks, HDR grading and AI-generated effects are listed explicitly as out of first scope | They were in the reference images (Appendix B notes speed curves and motion tracking) and need to be visibly deferred, not silently dropped. |
| R9 | "GPU-accelerated processing" | Preview uses the browser GPU (WebGL2). Export stays on FFmpeg CPU filters first, with NVENC encoding and CUDA filters as a measured option | Keeps one exact render path; GPU export only where AVE-0 shows it is both faster and identical within the gate. |
| R10 | Not mentioned | The Edge 159 GPU regression found in M8 (P2_max) is a live risk for a GPU-heavy preview | The preview layer must have its own performance gates, measured on the current Edge. |

## 3. Principles

The draft's §3 principles apply unchanged. In addition:

1. **One source of truth.** The validated timeline document. The compiler (export) and the live preview both read it; neither invents values.
2. **One definition per effect.** Each effect is a registry entry with its parameters, ranges, defaults, which parameters can be animated, an FFmpeg builder and a preview shader. Python owns the registry; the browser reads it from the API (as it reads capabilities today).
3. **Same maths in two languages, proved by shared test vectors.** Interpolation, colour formulas and effect parameter mappings are implemented in Python (render) and TypeScript (preview). A shared file of golden test vectors must pass in both.
4. **Plain data, never code.** As today: no expression, shader text, file path or user text from a document ever reaches FFmpeg or the GPU. Builders produce graphs from typed numbers.
5. **Honest labels.** Auto adjust is labelled "automatic (not AI)" when it is classical image statistics. A feature that needs a model shows as unavailable with a reason until the model is installed.
6. **Old projects keep working.** A version 1 document opens, previews and renders exactly as before, and its saved revisions stay reproducible.

## 4. Shared architecture

### 4.1 Timeline schema version 2

- An *animatable value* is either a plain number (as today) or `{"keys": [...]}`. Each key: `t_us` (relative to the clip's in point, on the frame grid), `v`, `interp` (`hold`, `linear`, `ease_in`, `ease_out`, `ease_in_out`, `bezier`), and for `bezier` two handles constrained so the curve's time axis is monotonic (so every frame has exactly one value).
- Effect instances become `{"id", "type", "v" (effect version), "enabled", "params"}`. The existing `look` and `color` ops become registry effects; v1 documents migrate to v2 losslessly on load (pure function, tested on every saved v1 fixture).
- New picture properties: free rotation (angle in degrees, in addition to today's 90-degree steps), anchor point, and animatable crop.
- Audio: animatable clip gain (volume automation) using the same key format.
- Limits are set in AVE-0 with real sizes in mind (keys per property, effects per clip, document size; today's 2 MB and 8 effects per clip may need to change, which is a recorded decision).

### 4.2 Effect registry

Each entry: id, category, display name (ours), parameters (type, range, default, unit, animatable), FFmpeg builder (allow-listed filters only), preview shader (WebGL2), parity tolerance, cost class (cheap / medium / heavy) and a version number. A new effect is added by adding one entry and passing its parity and golden tests; nothing else in the editor changes.

### 4.3 Live GPU preview

- A WebGL2 canvas takes the current frame of the visible `<video>` element (`requestVideoFrameCallback`) and applies crop, transform, colour and effects with shaders, then composites tracks. Quick preview keeps its two-player timing, audio and caption logic.
- Colour handling is explicit on both sides: the source's matrix and range (Rec.709 limited range for most video) are converted the same way in the shader and in FFmpeg. This is the most common cause of "preview and export look different", so it is tested directly.
- If the GPU path is unavailable or too slow, the preview says so and the Rendered preview remains the exact reference.
- Before and after: a split or toggle view of the same frame.
- Scopes (waveform, vectorscope, histogram) are computed on the GPU from the preview frame.

### 4.4 Export with keyframes

AVE-0 compares, on real footage (generated or licence-clean clips, never `Testing123.mp4`):

- (a) per-frame values written as `sendcmd` commands (the compiler samples each curve once per output frame);
- (b) filter expressions where filters support them (`overlay`, `scale`, `rotate` with `eval=frame`);
- (c) per-frame processing outside FFmpeg (slowest, last resort).

Recommendation to test first: (a), because the compiler evaluates the curve with the same function as the preview, so the values are identical by construction, and the filter graph stays plain data.

### 4.5 Search index

- Dialogue: the existing transcripts go into an SQLite FTS5 index (word-level timestamps already exist), per media, rebuilt when a transcript changes.
- Visual: frames sampled per scene (the analysis already finds scene changes) plus a fixed rate, turned into image embeddings by one local model for both "find a car" (text to image) and "find similar shots" (image to image). Thousands of vectors per hour of footage are searched by plain NumPy; no vector database is needed.
- Text in video: OCR on the same sampled frames (the image studio already designed a PaddleOCR ONNX path, Apache-2.0).
- People: face detection (YuNet, already present) for "shots with a person"; face recognition for "this person" only if the owner approves it (§5.2).
- All of it runs as cancellable background jobs per media, cached by analyser version, and never modifies media or projects.

## 5. Feature plans

### 5.1 Effects library

First catalogue (about 40 effects, our own names), in categories: light and glow, blur and focus, lens and camera (vignette, chromatic aberration, lens distortion), distortion and glitch, film and retro (grain, faded, light leak drawn procedurally), stylise (posterise, edge, halftone), colour styles (the existing seven looks plus new ones), motion (shake, zoom pulse, drift, built on keyframed transform). Particles and overlays that need image assets come later, from assets we create or that are CC0.

Browser: categories, search by name, favourites, recently used, live thumbnails rendered from the selected clip's own frame (so no third-party sample photos are needed), drag onto a clip, stack order, enable/disable, intensity and parameters (animatable where marked).

"Massive" grows by registry entries over time; the first catalogue is sized so every effect can be parity-tested properly.

Acceptance: every effect passes its parity gate and golden tests; stacking order is respected identically in preview and export; the preview meets the performance gate (§7) with a stack of 4 effects plus colour at 1080p.

### 5.2 Search

Stage A (no models): search by name, type, duration, date, resolution, tags; dialogue search over transcripts with jump-to-moment, preview, add range to timeline, and markers.

Stage B (models, after licence checks and owner approval of each model): text-to-image search, similar-shot search, on-screen text search, shots with people. Results show the media, the time range and a thumbnail; confidence is shown honestly; nothing is auto-applied.

Face recognition ("this person") is a separate owner decision: opt-in per project, embeddings stored only on this PC, a clear delete button, never used for anything but this search.

Acceptance: precision and recall measured on a labelled test set we build from generated or licence-clean clips; dialogue search finds every word occurrence in the test transcripts with the right timestamp (±1 frame); index jobs are cancellable and recoverable after restart.

### 5.3 Keyframes and graphs

Properties in the first scope: position X/Y, scale, free rotation, anchor, opacity, crop, clip volume, every animatable effect and colour parameter.

Editing: add/delete/move keyframes on the clip in the timeline, multi-select, copy/paste, previous/next keyframe navigation, reset; per-key interpolation; a graph editor showing value curves with editable Bézier handles; easing presets. Undo and redo through the existing command history.

Accessibility: every key reachable and movable by keyboard (frame steps and value steps), values editable in number fields, announcements through the existing live region.

Later (out of first scope): speed curves / time remapping (they change the frame contract and the audio), motion tracking (needs a tracker and its licence check).

Acceptance: interpolation golden vectors pass in both languages; preview and export give the same value at every frame (exact for sampled values; picture within the parity gate); keyframes survive save, reload and revision restore; undo/redo covers every key operation.

### 5.4 Colour wheels and auto adjust

Controls: exposure, contrast (with pivot), saturation, vibrance, temperature, tint, highlights, shadows, whites, blacks; lift / gamma / gain / offset wheels with luminance; RGB and per-channel curves; LUT import (`.cube` files the user owns, parsed by our own size-limited parser and stored as an owned project asset like image masks; no bundled third-party LUTs unless CC0); presets the user saves; apply to several selected clips; reset each control or all.

Processing precision: grading runs in at least 10-bit (or float) in the FFmpeg graph to avoid banding, then converts to the export format. HDR grading is out of the first scope; HDR sources keep today's handling.

Auto adjust (classical, labelled "automatic, not AI"): white balance from grey-world and white-patch statistics, exposure and contrast from luminance percentiles, saturation toward a target, computed on sampled frames of the clip. It only sets the ordinary sliders, so the user can see and change every value. A learned auto-colour model could be evaluated later, as a separate decision.

Acceptance: each control and wheel passes the parity gate; auto adjust is deterministic (same clip, same values) and moves a set of deliberately miscoloured test clips measurably toward their reference (ΔE target set in AVE-0); colour settings persist and migrate.

## 6. Stages

| Stage | Scope | Output |
|---|---|---|
| AVE-0 | Feasibility, no product code. Spikes in a scratch area: WebGL2 preview of one effect and one keyframed property vs FFmpeg (parity numbers); `sendcmd` vs expressions on a 10-minute 4K clip (speed); preview frame time on Edge (current version) at 1080p and 4K; colour matrix/range handling; FTS5 dialogue index on existing transcripts; licence and speed check of candidate search models (no download without approval). | A decisions record with measured numbers: parity tolerances, performance gates, limits, chosen export method |
| AVE-1 | Foundation: schema v2 and migration, effect registry (existing looks and colour moved into it), keyframe engine (data, interpolation, compiler, preview), live GPU preview of all existing picture properties | Quick preview finally shows crop, transform, looks and colour live |
| AVE-2 | Colour: controls, wheels, curves, scopes, LUT import, auto adjust, presets | |
| AVE-3 | Keyframe UI and graph editor | |
| AVE-4 | Effects library: first catalogue and browser | |
| AVE-5A | Search without models: metadata and dialogue | Can be scheduled earlier; it depends only on existing transcripts |
| AVE-5B | Visual search with models (after licence review and approvals) | |
| AVE-6 | Integration, performance and full regression | |
| AVE-7 | Final acceptance and documentation | |

Each stage has its own plan, review and acceptance, as in Phase 3.

## 7. Testing and gates

- Parity gate (per effect, per colour control, per animated property): a frame from the live preview canvas and the same frame from an FFmpeg export, compared by colour difference (CIEDE2000): mean and 99th percentile limits set in AVE-0, and never loosened afterwards without the owner's approval.
- Golden vectors: one shared JSON file of inputs and expected outputs for interpolation, colour formulas and parameter mappings, run by pytest and vitest.
- Determinism: the same document renders to identical frame hashes twice.
- Performance (numbers from AVE-0, on this PC and the current Edge): live preview frame time at 1080p with 4 effects and colour; scrubbing latency; export time relative to today's export of the same timeline; memory and VRAM ceilings. The M8 timing gates must not get worse.
- Migration: every v1 fixture and saved revision opens and renders byte-identically to today's output after migration.
- Accessibility: keyboard and screen-reader checks for every new control, in the existing a11y suite style.
- Search quality: precision and recall on a labelled set.
- Regression: all existing pytest, vitest and browser suites pass. No accepted test or criterion is weakened.
- Test media: generated clips and licence-clean footage only; `Testing123.mp4` is never processed.

## 8. Licences and dependencies (to verify in AVE-0)

| Item | Use | Licence (as reported, to verify) | Note |
|---|---|---|---|
| FFmpeg 9.0.2, gyan.dev GPL build | Export, filters | GPL | Already used. Distribution in the desktop app must meet GPL terms (source offer) or switch to an LGPL build; decision before release, not before AVE. |
| OpenCV | Auto adjust statistics, tracking later | Apache-2.0 | Already used. |
| WebGL2 shaders | Preview | Our own code | |
| CLIP-family image-text model (e.g. OpenAI CLIP or an OpenCLIP model) | Visual search | Varies by weights (MIT for OpenAI's; others differ) | Weights checked individually. |
| PaddleOCR det/rec ONNX | Text in video | Apache-2.0 | Already designed for the image studio. |
| YuNet | Faces present | Already in Model Center | |
| SFace (OpenCV zoo) or similar | "This person" | To verify | Only if the owner approves face recognition. |
| Ultralytics YOLO | (object detection) | AGPL-3.0 | Excluded: AGPL would bind the whole app. |
| LUT files | Colour | User's own files | No bundled third-party LUTs unless CC0. |
| Effect assets (grain plates, light leaks, particles) | Effects | Our own or CC0 only | Procedural first. |

No download or install happens without a separate approval, as for every model so far.

## 9. Risks

The draft's ten risks stand. Added:

1. Browser GPU changes outside our control (the Edge 158 to 159 update already slowed scrolling in M8). Mitigation: preview performance gates measured on the current Edge before each acceptance, and the Rendered preview as the exact fallback.
2. Colour matrix and range mismatch between browser and FFmpeg. Mitigation: explicit conversion on both sides and a dedicated parity test.
3. Document size with dense keyframes. Mitigation: key limits, and storing values only at keys (curves are evaluated, never baked into the document).
4. Migration of saved revisions to schema v2. Mitigation: migrate on load (pure function), keep v1 rendering reproducible, test every fixture.
5. Privacy of face recognition. Mitigation: owner decision, opt-in, local only, deletable.
6. Scope growth ("massive"). Mitigation: a fixed first catalogue with full tests; growth by registry entries in later, separately approved batches.

## 10. Out of the first scope (recorded so they are not lost)

Speed curves and time remapping; motion tracking; masks and rotoscoping; HDR grading; third-party plugin formats; AI-generated or AI-restyled effects (a later bridge to the Phase 4 generator); body effects that need segmentation models; new transitions beyond today's 21 (the registry makes them a later batch).

## 11. Owner decisions

- AVE-D1: approve the stage order of §6 (foundation with keyframe engine first, then colour, keyframe UI, effects, search), or keep the draft's order.
- AVE-D2: whether dialogue search (AVE-5A, no models) may be scheduled earlier than the other stages once AVE work is authorised.
- AVE-D3: whether "find this specific person" (face recognition) is in scope at all.
- AVE-D4: the size of the first effects catalogue (about 40 proposed).
- AVE-D5: whether the reviewer (ChatGPT) should review this joint version before it is treated as the agreed plan.

## 12. Current decision

Planning only. The immediate order is unchanged: finish and accept M8 (closeout on or after 2026-12-25), then Phase 4, then revisit this plan. Nothing here is implemented, and no M8, Phase 4 or post-M8 branch is touched.
