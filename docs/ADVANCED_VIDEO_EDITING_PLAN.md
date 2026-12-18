# AI Kinz Studio: Advanced Video Editing (AVE), joint plan proposal

| | |
|---|---|
| Status | PROPOSED, planning only. Revision 3. No implementation, installs, model downloads or app changes are authorised by this document. |
| Branch | `future/ave-plan`, made from `1b09627`. Separate from M8 (`m8/impl`), Phase 4 and `post-m8/plans`. |
| Authors | The owner's independent reviewer (ChatGPT) wrote the first draft. Claude reviewed it against the code and wrote revision 1 (`2c87f32`, 2026-12-18). The reviewer reviewed revision 1 against the code ("direction approved conceptually; one more documentation-only revision before it is treated as agreed"). Revision 2 (`251bb3c`) answered every finding (§13). The reviewer reviewed revision 2 ("architecture, stage order and technical direction approved conceptually; four final documentation corrections"). This is revision 3, making those four corrections (§14), for the owner's sign-off. |
| Earlier record | Appendix B of `docs/PHASE4_PLAN.md` (rev 5, `9167e97`) records the four capabilities as a deferred direction. This plan does not change Phase 4 or that appendix. |
| When work may start | Only after: M8 formally accepted; Phase 4 implemented and formally accepted; this plan independently reviewed and approved by the owner; each stage separately authorised. |

The four capabilities, from the owner's reference screenshot:

1. a large effects library;
2. powerful search tools (find media by objects, dialogue and people);
3. keyframes and graphs;
4. colour wheels and auto adjust.

Everything is to be built as our own design. The reference shows a commercial editor's page; we do not reuse its look, its effect names (for example "Flash IV", "Laser Beam", "Dizzy"), its thumbnails or its assets, and we do not depend on the paid generator it advertises.

---

## 1. What Studio already has (the starting point)

| Area | What exists today (at `1b09627`) | Where |
|---|---|---|
| Timeline document | Closed, versioned JSON schema (`SCHEMA_VERSION = 1`), validated on every save and before every render. Unknown fields are rejected; every value is typed and range-checked; names come from allow-lists. Limit 2 MB per document. Times are microseconds on a rational frame grid N/D (`timebase.py`). | `studio_api/video/timeline.py` |
| Clip picture properties | crop (fractions), rotate (0/90/180/270 only), fit (contain/cover/stretch), transform scale/x/y, opacity. All static: one value per clip. | `timeline.py`, `ClipPicture.tsx` |
| Effects on a clip | Up to 8 per clip, in order. Video: `look` (7 presets) and `color` (brightness, contrast, saturation). Audio: `denoise`. | `timeline.py` `_effects` |
| Transitions | 21 FFmpeg `xfade` transitions with exact frame rules (A runs past its out point, B starts before its in point). | `timeline.py`, `compiler.py` |
| Render | A pure compiler turns the validated document into FFmpeg filter graphs. Filters come only from `ALLOWED_FILTERS`: color, trim, settb, setpts, fps, tpad, crop, transpose, hflip, vflip, scale, setsar, format, pad, eq, colorbalance, hue, colorchannelmixer, concat, xfade, overlay, subtitles, zscale, tonemap, null. No user text enters a graph. Output is tagged BT.709 limited range; HDR sources are tone-mapped (zscale + hable). | `compiler.py`, `render.py` |
| Quick preview | Plays the timeline live with two `<video>` elements and a Web Audio graph. It shows ONE picture at a time: `pictureAt(doc, t)` returns the first visible video track's clip at t. The two elements exist to preload and swap at cuts, not to composite. It draws no multi-track composition, transitions, looks, colour, scale, rotation or crop. | `QuickPreview.tsx`, `playback.ts`, `twoPlayer.ts` |
| Rendered preview | The exact result, rendered by the server for a short range. Correct but not live. | `RenderedPreview.tsx` |
| Undo and redo | Command history for timeline edits. | `history.ts`, `commands.ts` |
| Analysis | Scene-change scores, black and frozen frames, letterbox, shake, silence, loudness, clipping, SNR; optional Silero VAD. Cached per media. | `studio_api/video/analysis.py` |
| Speech | Whisper transcription with word timestamps, multilingual; captions. | `asr.py`, `transcribe.py`, `captions.py` |
| Faces | YuNet face detection (Model Center, hash-checked), used for static 9:16 framing. | `faces.py` |
| Models | Allow-listed downloads with size and SHA-256 checks, licences recorded, download only on click. | `studio_api/models.py` |
| FFmpeg build | 9.0.2 (gyan.dev essentials, GPL build). Available in the binary (not all allowed by the compiler today): `lut3d`, `curves`, `colortemperature`, `vibrance`, `selectivecolor`, `colorlevels`, `sendcmd`, `geq`, `gblur`, `vignette`, `lenscorrection`, `chromashift`, `noise`, `perspective`, CUDA filters and NVENC encoders. Adding any of them to `ALLOWED_FILTERS` is a separate, reviewed change. | checked 2026-12-18 |
| Database | SQLite 3.49.1 with FTS5 available. | checked 2026-12-18 |
| Hardware | NVIDIA RTX 5070 Ti, 16 GB VRAM (Phase 4 plan §2). | `PHASE4_PLAN.md` |

Consequences:

- The biggest gap is the live preview. Today it shows one clip's unprocessed picture. A matching live preview needs a new multi-source compositor (§4.3), not a filter laid over the existing video element.
- Keyframes are a timeline schema change (version 2): a document change, not a database change, but it touches the validator, the compiler, the preview and how saved revisions are read, so it belongs in the foundation.

## 2. Review of the first draft

Kept as written: the purpose, the restrictions and sequencing (draft §1-2), the principles (§3), the four feature scopes as the long-term target, the shared-architecture idea (§5), the testing categories (§7), the licence review (§8), the risk list (§9) and the definition of completion (§10).

Changed or added:

| # | Draft | Change | Why |
|---|---|---|---|
| R1 | Effects before keyframes | The keyframe engine (data, interpolation, render, preview) moves into the foundation; only the graph-editor UI stays a later stage | Every effect and colour parameter must be animatable; building effects first means retrofitting each one |
| R2 | Colour after effects | Colour comes first after the foundation | Smallest feature, highest value, no models, proves the parity pipeline on simple maths |
| R3 | Search as one stage | Split: dialogue and metadata search (no models) and visual search (models) | Dialogue search reuses existing transcripts and FTS5; visual search needs models and licences |
| R4 | "Preview and rendering consistency" as a goal | A measured parity procedure and gates (§7), numbers set in AVE-0 | "Looks the same" must be testable |
| R5 | "No DB schema change assumed" | Editing features need none (they live in the timeline document). Search needs stored indexes. No production migration of `studio.db` happens until the backup-before-migration mechanism (post-M8 plan D) is implemented, tested and formally accepted. AVE-0 also evaluates a separate, fully rebuildable index store (§4.5), which would need no `studio.db` migration at all. | Data safety |
| R6 | "People appearing in footage" | Search for shots with a visible face (existing YuNet) in the first scope; broader person detection is a separate model-dependent capability with its own approval; recognising a specific person (biometric) deferred, owner decision | Accuracy and privacy |
| R7 | Not mentioned | Accessibility for every new control | Same bar as M6-M8 |
| R8 | Not mentioned | Speed ramps, motion tracking, masks, HDR grading, AI effects explicitly out of first scope (§10) | Visibly deferred, not dropped |
| R9 | "GPU-accelerated processing" | Proposed direction: preview on the browser GPU (WebGL2); export on FFmpeg CPU filters first, NVENC and CUDA filters as a measured option. This direction is conditional on AVE-0 results, not a fixed technology decision; if AVE-0 fails its gates, the alternatives (WebGPU, server-side preview frames, or a reduced live preview with the Rendered preview as reference) are compared and decided there. | Evidence first |
| R10 | Not mentioned | The Edge 158 to 159 GPU regression found in M8 (P2_max) is a specific performance risk for a GPU-heavy preview | Own gates on the current Edge |

## 3. Principles

### 3.1 Project constraints (apply to every AVE stage, AVE-0 to AVE-7)

1. **Local processing, free only.** No paid AI APIs, subscriptions, credits, or cloud generation or editing services. Everything runs on the user's own PC.
2. **Licences checked first.** Every library, model, weight file and asset is checked for commercial use and redistribution before it is adopted (§8). Freely downloadable does not mean it may be bundled. Nothing is installed or downloaded without separate owner approval.
3. **Non-destructive editing.** Original source media are never modified. Effects, keyframes, colour and search results live in the project or a derived index, and can be removed.
4. **Never force users to split or shrink their media.** Large and long files are handled inside Studio, with tiling, proxies, caching or background processing where needed, and with limits and resource use shown honestly.
5. **Existing Studio stays intact.** Current Video Studio features and workflows (timeline, editing, audio, captions, export, history) keep working. Existing projects stay compatible. No accepted test, gate or criterion is weakened.
6. **Sequencing.** No implementation, including AVE-0, before M8 and Phase 4 are formally accepted and the owner separately authorises AVE. Each stage is then authorised and accepted on its own.

### 3.2 Design rules


1. **One source of truth.** The validated timeline document. Compiler and preview both read it; neither invents values.
2. **One definition per effect.** Each effect is a registry entry (§4.2). Python owns the registry; the browser reads its metadata from the API.
3. **Same maths in two languages, each checked against independent expected values** (§7.3).
4. **Plain data, never code.** No expression, shader source, command text, file path or user text from a document or the API ever reaches FFmpeg or the GPU. Builders produce graphs and command files from typed numbers; shaders are static, reviewed frontend code.
5. **Honest labels.** Classical auto adjust is labelled "automatic (not AI)". Model-based features show as unavailable with a reason until installed.
6. **Old projects and history stay intact.** Stored v1 revisions are never rewritten (§4.1).

## 4. Shared architecture

### 4.1 Timeline schema version 2

Time base for keyframes:

- Canonical keyframe time is an integer **clip-local frame index** on the sequence frame grid N/D: frame 0 is the clip's first frame on the timeline (its `start_us`, as `timebase.frame_of` already computes it). It is the clip's presentation time, not source-media time, so clip speed and the source in-point do not change where a key sits.
- Frames are integers, so there is no rounding inside interpolation. Microseconds are converted to frames only at the edges (UI input, migration), with the existing `timebase` rounding rule; that rule is stated in the AVE-1A spec and tested with rational rates (24000/1001, 30000/1001, 25, 60).
- Frames a clip shows outside its own range (the extra frames under a transition) take the value of the nearest key (clamp).
- Trimming: keys are stored relative to the clip start. When the user trims the clip's left edge, the editor shifts keys so they stay on the same picture content (the common behaviour); keys that fall outside the new range are kept but inactive. This is an AVE-1A spec item with tests.

Values and keys:

- An animatable value is either a plain number (as today) or `{"keys": [...]}`. Each key: `f` (clip-local frame), `v`, `interp` (`hold`, `linear`, `ease_in`, `ease_out`, `ease_in_out`, `bezier`), and for `bezier` two handles constrained so time is monotonic.
- Only continuous numeric properties are animatable. Discrete properties are static per clip: effect type, effect order, enabled flag, look preset, LUT asset, fit, 90-degree rotation, interpolation type itself, blend mode. A stepped (hold-key) policy for discrete properties is out of first scope.

Migration and history:

- Stored v1 revisions are never rewritten. They stay in the database exactly as saved.
- Opening a v1 document converts it to v2 in memory (a pure function). The next save writes a new v2 revision; the old revisions remain v1.
- Rendering or restoring a historical v1 revision gives the same output as today. AVE-1A decides whether that is done by the unchanged v1 path or by the in-memory migration, and must prove it with decoded-frame hashes identical to today's for every v1 fixture.
- The existing `look` and `color` effects migrate with exact order and values preserved; tested per fixture.

New properties: free rotation angle (in addition to 90-degree steps), anchor point, animatable crop, clip gain (volume automation).

Fixed output geometry: the sequence output size is fixed for the whole export. Animated scale, position, rotation, anchor and crop move and resize the content inside that fixed canvas; the width and height of the output stream never change from frame to frame, in preview or export. Content outside the canvas is cut off, and uncovered areas show the layers below or the background. Export builds every animated transform on a fixed-size canvas (for example a fixed-size pad or overlay), and this is checked by a test that reads every frame's size.

Limits (keys per property, effects per clip, document size; today 2 MB and 8 effects) are set in AVE-0 from measured sizes.

### 4.2 Effect registry

Each entry: id, category, display name (ours), parameters (type, range, default, unit, animatable or static), FFmpeg builder (typed, allow-listed filters only), preview shader **identifier**, parity tolerances, cost class and a version.

Security:

- The API returns metadata and an allow-listed shader identifier, never shader source. Shader implementations are static, reviewed frontend code, bundled with the app.
- FFmpeg builders stay typed and allow-listed. Each filter an effect needs is added to `ALLOWED_FILTERS` individually, in a reviewed change with tests (today `sendcmd`, `curves`, `lut3d`, `vignette` and others are not allowed).
- Any command file (§4.4) is generated by the compiler from typed numbers, written by the server into the job's own folder, and referenced by an escaped server path, as caption ASS files are today.

### 4.3 Live GPU preview: a multi-source compositor

AVE-1B builds a new compositor; it replaces the single-picture display of Quick preview. Required:

- several video clips active at once across tracks, and still images together with video;
- track order (first track on top, as the compiler) and hidden tracks;
- opacity, transparency, the background colour and gaps;
- overlaps and all 21 transitions, with the compiler's frame rules;
- every transform, crop, colour and effect, in the compiler's order;
- seeking, scrubbing and playback in sync with audio.

Timing: the existing single clock in Quick preview stays the timing authority. `requestVideoFrameCallback` is used only as a signal that a decoded frame is available (and which media time it shows). If the frame for the current timeline time is not available, the last frame is held and counted as a late frame in the preview's metrics, like late swaps today.

Number of decoders: several `<video>` elements may be needed at overlaps and transitions; AVE-0 measures how many simultaneous 1080p and 4K decodes Edge sustains, and AVE-1B sets the limit and the honest fallback (for example "preview simplified here; Rendered preview shows the exact result").

Source colour handling:

- Each source's matrix, primaries, transfer and range are read from the probe (already done for render).
- Unknown or missing metadata gets one documented default on both sides. The compiler sets input matrix and range explicitly (FFmpeg's own default for untagged input can differ by resolution), so the default can't drift.
- Browser video textures: how Edge converts YUV to RGB when a video is uploaded to WebGL (`texImage2D` from a video element) is measured in AVE-0 for tagged BT.709, BT.601, full and limited range, and untagged files. If Edge's conversion can't be matched, the preview corrects for it in the shader, or AVE-0 records that case as unsupported for parity.
- HDR sources (PQ, HLG): the preview shows them tone-mapped as the export does today; HDR parity is out of first scope.

Precision and robustness:

- Internal render targets in higher precision (RGBA16F via `EXT_color_buffer_float`) if AVE-0 shows they are supported and fast enough on Edge; otherwise 8-bit targets with the parity impact measured.
- WebGL context loss (`webglcontextlost`) is handled: the preview recovers or falls back, never shows a wrong picture silently.
- GPU unavailable (WebGL disabled or blocked): the preview falls back to today's behaviour with a clear message.
- Before and after view, and scopes (waveform, vectorscope, histogram) computed on the GPU from the composited frame.

### 4.4 Export with keyframes

Not every filter option can change while a filter runs. FFmpeg runtime commands (`sendcmd`) work only for options marked with the `T` flag in `ffmpeg -h filter=<name>`; some filters instead accept per-frame expressions (`eval=frame`). Support in the installed build (checked 2026-12-18; to be completed in AVE-0):

| Filter | Runtime-command options (`T`) | Per-frame expressions | Notes for animation |
|---|---|---|---|
| eq | contrast, brightness, saturation, gamma (and per-channel) | yes (`eval=frame`) | brightness/contrast/saturation animatable either way |
| colorbalance | all lift/mid/high RGB values, preserve lightness | no | via commands |
| colortemperature | temperature, mix, pl | no | via commands |
| vibrance | intensity, balances, luminance | no | via commands |
| hue | h, s, b | expressions in h/s/b | via commands or expressions |
| colorchannelmixer | all coefficients | no | via commands |
| colorlevels | all in/out levels | no | via commands |
| curves | curve points, presets | no | via commands (re-parses curves; cost to measure) |
| lut3d | file, interpolation | no | LUT choice is static; intensity via a blend |
| selectivecolor | none | no | static only, or piecewise segments |
| overlay | x, y | yes | position animatable |
| scale | w, h | yes | the layer's size is animatable, then placed on the fixed output canvas, so the stream size never changes (cost: re-init per change) |
| rotate | angle | expression in angle | free rotation animatable |
| crop | w, h, x, y | expressions in x, y | x/y fine; changing w/h would change the frame size mid-stream, so animated crop is built as fixed-size crop + scale or as a mask on the fixed canvas, decided in AVE-0 |
| gblur | sigma, steps | no | via commands |
| vignette | none | yes (`eval=frame`) | via expressions |
| chromashift | shifts | no | via commands |
| lenscorrection | cx, cy, k1, k2 | no | via commands |
| volume | volume | yes (`eval=frame`) | clip gain animatable |

Approaches compared in AVE-0:

- (a) per-frame expressions, where the filter supports them;
- (b) runtime commands from a compiler-generated command file, for `T` options;
- (c) piecewise segments: the clip is split at keys and each piece uses static values (for options with neither);
- (d) per-frame processing outside FFmpeg (last resort).

None is assumed to be the general answer. AVE-0 benchmarks, on 1080p and 4K, 10-minute timelines with dense keys: command-file size and parsing overhead, export speed against today's export, frame accuracy (the value applied at exactly frame f, checked by measurement), timestamp behaviour across speed changes and transitions, and the security model (typed builders, allow-list). The output is a per-property method table, decided in AVE-0.

### 4.5 Search index

- Dialogue: the existing transcripts in an SQLite FTS5 index with word timestamps, rebuilt when a transcript changes.
- Visual: frames sampled per scene plus a fixed rate, turned into embeddings by one local image-text model for "find a car" and "find similar shots"; plain NumPy search, no vector database.
- Text in video: OCR on the same frames (the PaddleOCR ONNX path designed for the image studio).
- Faces: "shots with a visible face", from the existing YuNet face detector. This does not establish that a person is present: people seen from behind, far away, small or with the face hidden are not found, so results are labelled "visible face", not "person".
- People (separate capability): detecting a person in the shot regardless of face visibility needs a separate person-detection model. It requires its own licence review, an accuracy evaluation on a labelled set, and the owner's approval before it is downloaded or used.
- Specific-person recognition is deferred (§5.2).

Storage, rebuildability and invalidation:

- Recommended for AVE-0 evaluation: a separate index store (for example `search.db` in the data folder) holding only derived data. It can be deleted and rebuilt from media and transcripts at any time, so it needs no migration of `studio.db` and no backup of its own.
- If AVE-0 shows the index must live in `studio.db`, that migration waits until the backup-before-migration mechanism is implemented, tested and formally accepted.
- Every index entry records its inputs: media id and content hash, analyser version, model id and SHA-256, sampling settings, and the transcript revision. A change to any of them marks the entry stale; stale entries are rebuilt in the background and never shown as current.
- Deleting a media item deletes its index entries.
- All indexing runs as cancellable, recoverable background jobs, and never modifies media or projects.

## 5. Feature plans

### 5.1 Effects library

First catalogue: **24 fully tested effects** (our own names), across light and glow, blur and focus, lens and camera, distortion and glitch, film and retro (procedural grain, fade), stylise, colour styles (the existing seven looks plus new ones) and motion (built on keyframed transform). About 40 is the longer-term target, reached by later, separately approved batches of registry entries. Effects needing image assets (particles, light-leak plates) come later, from our own or CC0 assets.

Browser: categories, search by name, favourites, recently used, live thumbnails rendered from the selected clip's own frame, drag onto a clip, stack order, enable/disable, intensity and parameters.

Acceptance: every effect passes its processing and end-to-end parity gates (§7); stack order is identical in preview and export; the preview meets its performance budget with 4 effects plus colour at 1080p and the 4K budget set in AVE-0.

### 5.2 Search

Stage A (no models): search by name, type, duration, date, resolution, tags; dialogue search with jump-to-moment, preview, add range to timeline, markers.

Stage B (models, after licence checks and owner approval of each model): text-to-image, similar shots, on-screen text, shots with a visible face (YuNet). Broader person detection only as a separate capability, with its own licence review, accuracy evaluation and owner approval. Results show media, time range, thumbnail and an honest confidence; nothing is applied automatically.

Specific-person recognition: not in the first scope (reviewer recommendation, owner decision AVE-D3). If ever added: opt-in per project, local only, deletable.

Acceptance: precision and recall on a labelled set built from generated or licence-clean clips; dialogue search finds every word occurrence in the test transcripts at the right frame; index jobs cancellable and recoverable; stale entries never shown as current.

### 5.3 Keyframes and graphs

Properties: position X/Y, scale, free rotation, anchor, opacity, crop, clip volume, every animatable effect and colour parameter.

Editing: add/delete/move keys on the clip in the timeline, multi-select, copy/paste, previous/next key, reset; per-key interpolation; a graph editor with value curves and Bézier handles; easing presets; undo/redo through the existing command history.

Accessibility: every key reachable and movable by keyboard (frame and value steps), values in number fields, announcements through the existing live region.

Acceptance: interpolation passes independent golden values in both languages; integer frame selection and discrete state (which key, segment, effect and order applies at frame f) are exactly equal in preview and export; continuous values applied at every frame agree within numeric tolerances set in AVE-0 per property (for example an absolute limit in the property's own units), never loosened afterwards without the owner's approval; keys survive save, reload and revision restore; undo/redo covers every key operation.

### 5.4 Colour wheels and auto adjust

Controls: exposure, contrast (with pivot), saturation, vibrance, temperature, tint, highlights, shadows, whites, blacks; lift / gamma / gain / offset wheels; RGB and per-channel curves; LUT import (`.cube` files the user owns, size-limited own parser, stored as an owned project asset; no bundled third-party LUTs unless CC0); user presets; apply to several clips; reset per control or all.

Precision: grading in at least 10-bit or float inside the FFmpeg graph, then conversion to the export format. HDR grading out of first scope.

Auto adjust (labelled "automatic, not AI"): white balance from grey-world and white-patch statistics, exposure and contrast from luminance percentiles, saturation toward a target, on sampled frames. It only sets the ordinary sliders.

Acceptance: each control passes its parity gates; auto adjust is deterministic and moves deliberately miscoloured test clips measurably toward their references (target set in AVE-0); settings persist and migrate.

## 6. Stages

| Stage | Scope | Output |
|---|---|---|
| AVE-0 | Feasibility, no product code, scratch area only. Prototypes: the multi-source compositor with **two overlapping tracks, a still image, a transition and a keyframed property**, against FFmpeg export; Edge's video-texture colour conversion (tagged and untagged sources); RGBA16F render-target support; simultaneous decode limits at 1080p and 4K; the export-method comparison of §4.4 with its benchmarks; a separate rebuildable search index vs `studio.db`; licence and speed of candidate search models (no download without approval). | A decisions record with measured numbers: parity limits, performance budgets, limits, the per-property export method table, the index store choice. If the WebGL2 direction fails, the alternatives in R9 are decided here. |
| AVE-1A | Schema v2 and in-memory migration, v1 history preserved, effect registry (looks and colour moved in), keyframe engine and its golden tests, compiler support (filters added to the allow-list one by one) | Reviewed and accepted on its own |
| AVE-1B | The multi-source WebGL2 compositor (§4.3), with fallbacks, context loss and GPU-unavailable handling | Reviewed and accepted on its own |
| AVE-1C | Preview/export parity and performance acceptance for all existing picture properties, looks and colour, using the §7 procedure | The gate every later stage reuses |
| AVE-2 | Colour: controls, wheels, curves, scopes, LUT import, auto adjust, presets | |
| AVE-3 | Keyframe UI and graph editor | |
| AVE-4 | Effects library: first catalogue of 24 and the browser | |
| AVE-5A | Search without models: metadata and dialogue | May be scheduled independently and earlier once AVE implementation is authorised and its storage dependency is met (a rebuildable separate index, or an accepted backup-before-migration mechanism) |
| AVE-5B | Visual search with models, after licence review and approvals | |
| AVE-6 | Integration, performance and full regression | |
| AVE-7 | Final acceptance and documentation | |

## 7. Testing and gates

### 7.1 Parity procedure

Two levels, both required:

1. **Processing parity**: identical decoded input frames. This isolates the effect, colour and composition maths, and must not measure browser image or video decoding or any implicit colour conversion.
   - Input: each source frame is decoded once by FFmpeg to `rgb48le` (16-bit per channel, R, G, B order, little-endian), with the input matrix and range set explicitly, and saved as raw bytes with its SHA-256.
   - FFmpeg side: the same raw file is read back with `-f rawvideo -pixel_format rgb48le` and an explicit size and rate, so FFmpeg decodes nothing a second time.
   - Browser side: the raw bytes are fetched as an `ArrayBuffer`, viewed as a `Uint16Array`, and uploaded with `texImage2D` as `RGBA16UI`/`RGB16UI` (or as `RGBA32F` after an explicit division by 65535 in JavaScript, whichever AVE-0 proves exact), with `UNPACK_COLORSPACE_CONVERSION_WEBGL` set to `NONE`, premultiply and flip off, and `UNPACK_ALIGNMENT` set to match. No `<img>`, `<video>`, `ImageBitmap` or PNG decode is on this path. Normalisation (value / 65535) is defined once and tested.
   - Round-trip test: before any parity comparison, each uploaded texture is read straight back (`readPixels` from a framebuffer holding it) and must equal the source array exactly, value for value. If it doesn't, processing parity is not run.
   - Browser video-texture colour conversion is tested only in end-to-end parity (level 2) and in its own AVE-0 measurement (§4.3), never inside processing parity.
2. **End-to-end parity**: the browser decodes the video itself and FFmpeg decodes it for export, so decoder and colour-conversion differences are included.

Procedure:

- Capture point: the compositor's final render target, read back with `readPixels` at the sequence output resolution before any canvas or CSS scaling. Never a screenshot.
- Frame alignment: the same sequence frame index f on both sides. The preview is paused at f, and the presented media time from `requestVideoFrameCallback` must equal the expected source frame before capture. The export frame f is decoded from a lossless test export (FFV1 or PNG sequence). No rescaling; both are compared at the output resolution.
- Colour conversion for comparison: both images as full-range RGB in the output's encoding (BT.709 transfer), linearised, converted to CIE XYZ (D65), then CIELAB, then CIEDE2000 per pixel.
- Samples per case: first and last frame; every keyframe frame and its neighbours (f-1, f+1); mid-interpolation frames; frames inside track overlaps; transition start, middle and end. Footage: natural video, synthetic ramps and colour bars, skin tones, and untagged sources.
- Limits: mean ΔE2000, 99th-percentile ΔE2000, and a localised-artefact limit (the largest mean ΔE2000 over any 16x16 block), so a small wrong region can't hide in a good average. Separate limits for processing and end-to-end parity, all set in AVE-0, never loosened afterwards without the owner's approval.

### 7.2 Determinism

The same document exported twice gives identical decoded frames: hashes of lossless decoded frames (not of the encoded file), with the FFmpeg binary pinned by SHA-256 and thread and filter settings fixed.

### 7.3 Golden values

Expected values are derived independently of both implementations (by hand from the specification, or by a separate high-precision reference script), stored in one file, and checked by pytest and vitest. Neither implementation's output is ever copied in as the expected value.

### 7.4 Performance

- All existing M8 performance gates stay as they are and must not get worse.
- AVE has its own budgets, set in AVE-0 on this PC and the current Edge: preview frame time at 1080p and 4K with a stack of effects and colour, scrubbing latency, late-frame rate, export time relative to today's export of the same timeline, GPU memory ceiling, RAM ceiling.
- Robustness tests: GPU unavailable (WebGL disabled) falls back correctly; WebGL context loss (`WEBGL_lose_context`) recovers or falls back without a wrong picture.

### 7.5 Other

- Migration: every v1 fixture and stored revision renders to identical decoded-frame hashes after AVE-1A; stored v1 revisions unchanged in the database.
- Accessibility: keyboard and screen-reader checks for every new control.
- Search quality: precision and recall on a labelled set; stale-index behaviour.
- Regression: all existing pytest, vitest and browser suites pass. No accepted test or criterion is weakened.
- Test media: generated clips and licence-clean footage only; `Testing123.mp4` is never processed.

## 8. Licences and dependencies (to verify in AVE-0)

| Item | Use | Licence (as reported, to verify) | Note |
|---|---|---|---|
| FFmpeg 9.0.2, gyan.dev GPL build | Export, filters | GPL | Already used. Distribution in the desktop app must meet the build's licence terms, or switch to an LGPL build; decided before release. |
| OpenCV | Auto adjust statistics, later tracking | Apache-2.0 | Already used. |
| WebGL2 shaders | Preview | Our own code | |
| CLIP-family image-text model | Visual search | Varies by weights | Each weight file checked individually. |
| PaddleOCR det/rec ONNX | Text in video | Apache-2.0 | Already designed for the image studio. |
| YuNet | Shots with a visible face | Already in Model Center | Face detection only; not person detection. |
| Person-detection model | Person in shot, face visible or not | To verify | Separate capability: own licence review, accuracy evaluation and owner approval. |
| Face recognition model | Specific person | To verify | Deferred (AVE-D3). |
| Ultralytics YOLO | Object detection | AGPL-3.0 | Excluded under our current licence-risk policy: AGPL obligations for a distributed desktop app are not ones we want to take on. Whether they would extend to the whole app depends on how it is combined, which we are not relying on either way. |
| LUT files | Colour | User's own files | No bundled third-party LUTs unless CC0. |
| Effect assets | Effects | Our own or CC0 only | Procedural first. |

No download or install happens without a separate approval.

## 9. Risks

Each risk needs a mitigation recorded before implementation is approved.

General risks (from the first draft):

1. GPU memory limits when several effects are stacked.
2. Differences between preview and final export.
3. Performance on long timelines.
4. Compatibility with existing timeline and project structures.
5. Keyframe precision and interpolation accuracy.
6. Search accuracy and false detections.
7. Large model dependencies for local content analysis.
8. Third-party licence restrictions.
9. Cache and index storage growth.
10. Windows GPU and driver compatibility.

Specific risks found in review:

11. Browser GPU changes outside our control (Edge 158 to 159 already slowed M8 scrolling). Own budgets on the current Edge; Rendered preview as exact reference.
12. Colour matrix and range differences between Edge's video textures and FFmpeg, including untagged files.
13. Decoder limits at overlaps and transitions (several simultaneous videos).
14. Filter options that can't be changed at runtime (§4.4).
15. Document size with dense keys: values stored only at keys.
16. History integrity: stored v1 revisions never rewritten.
17. Search index growth and staleness: rebuildable store, explicit invalidation.
18. Scope growth: 24 first, growth by approved batches.

## 10. Out of the first scope (recorded so they are not lost)

Speed curves and time remapping; motion tracking; masks and rotoscoping; HDR grading; third-party plugin formats; AI-generated or AI-restyled effects (a later bridge to the Phase 4 generator); body effects that need segmentation models; stepped animation of discrete properties; specific-person recognition; new transitions beyond today's 21.

## 11. Owner decisions

| ID | Decision | Reviewer recommendation |
|---|---|---|
| AVE-D1 | Stage order of §6 (foundation with keyframe engine, then colour, keyframe UI, effects, search) | Yes, with AVE-1 split into 1A/1B/1C (done in this revision) |
| AVE-D2 | AVE-5A may be scheduled independently and earlier | Yes, once AVE is authorised and its storage dependency is met |
| AVE-D3 | Specific-person face recognition in first scope | No: defer recognition (visible-face search with YuNet stays; broader person detection is a separate, separately approved capability) |
| AVE-D4 | First effects catalogue size | 24 fully tested; about 40 as the longer-term target |
| AVE-D5 | Independent review of this revision before it is treated as agreed | Required |

## 12. Current decision

Planning only. The immediate order is unchanged: finish and accept M8 (closeout on or after 2026-12-25), then Phase 4, then revisit this plan. Nothing here is implemented, and no M8, Phase 4 or post-M8 branch is touched.

## 13. Revision 2: how each review finding was addressed

| Reviewer finding | Where | Change |
|---|---|---|
| 1. Keep R1-R8 | §2 | Kept |
| 1. R9 conditional on AVE-0 | §2 R9, §6 AVE-0 | Stated as a proposed direction with named alternatives decided in AVE-0 |
| 1. Keep Edge 159 risk | §2 R10, §9.1 | Kept |
| 1. Clarify R5 / separate index store | §2 R5, §4.5 | No `studio.db` migration before plan D is accepted; separate rebuildable store evaluated |
| 2. Keyframe time relative to clip presentation | §4.1 | Integer clip-local frame index on the sequence grid |
| 2. Rounding and rational fps | §4.1 | Integer frames canonical; µs converted only at edges with the `timebase` rule; rational-rate tests |
| 2. Preserve v1 revisions | §4.1, §7.5 | Stored revisions never rewritten; in-memory migration; new saves v2; identical decoded-frame hashes |
| 2. Exact look/colour order and values | §4.1 | Required and tested per fixture |
| 2. Continuous vs discrete policy | §4.1 | Continuous only animatable; discrete list static; stepped animation out of scope |
| 3. Registry security | §3.2 rule 4, §4.2 | API returns shader identifiers only; static reviewed shaders; typed builders |
| 3. Filters not in `ALLOWED_FILTERS` | §1, §4.2 | Stated; each filter added individually in a reviewed change |
| 4. Multi-source compositor | §1, §4.3, §6 AVE-1B | Quick preview's single-picture model described; compositor requirements listed; explicit AVE-1B deliverable |
| 4. Source colour handling | §4.3 | Matrix, primaries, transfer, range, untagged default, Edge texture conversion measured |
| 4. rVFC not the clock | §4.3 | Single clock stays authority; rVFC is an availability signal |
| 5. sendcmd not general | §4.4 | Support matrix from the installed build; four approaches compared; method decided per property in AVE-0 |
| 5. Benchmarks | §4.4 | Command size, parsing, speed, frame accuracy, timestamps |
| 6. Index rebuild and invalidation | §4.5 | Recorded inputs, stale marking, background rebuild, deletion with media |
| 7. Split AVE-1 | §6 | AVE-1A, 1B, 1C |
| 7. AVE-0 with overlaps and transitions | §6 | Prototype includes two overlapping tracks, a still, a transition and a key |
| 7. AVE-5A independent | §6, §11 | Stated with its storage dependency |
| 8. Parity procedure | §7.1 | Capture point, alignment, conversion, samples, mean/P99/block limits |
| 8. Processing vs end-to-end parity | §7.1 | Both levels defined |
| 8. Independent golden values | §7.3 | Derived independently of both implementations |
| 8. Lossless decoded-frame hashes | §7.2 | Pinned binary and settings |
| 8. M8 gates kept, AVE budgets, 4K, VRAM, fallback, context loss | §7.4 | Added |
| 9. WebGL2 precision in AVE-0 | §4.3, §6 | RGBA16F feasibility |
| 9. DB migration dependency | §2 R5, §4.5, §6 | Stated in three places |
| 9. 24 first, 40 longer term | §5.1, §11 | Changed |
| 9. AGPL wording | §8 | Reworded: excluded under our licence-risk policy, no claim about automatic effect |
| 10. Documentation only | whole document | No code, tests, dependencies or other files changed |

## 14. Revision 3: final review corrections

| Reviewer finding | Where | Change |
|---|---|---|
| 1. Make the constraints self-contained | §3.1 | Local and free only; licence checks; non-destructive, originals preserved; never force splitting or shrinking; tiling, proxies, caching; existing Studio intact; no implementation before M8 and Phase 4 acceptance and separate AVE authorisation. Stated to apply to every stage. The reference to the earlier draft is removed. |
| 2. YuNet terminology | §2 R6, §4.5, §5.2, §8, §11 D3 | YuNet described as "shots with a visible face", not person presence. Broader person detection listed as a separate model-dependent capability needing its own licence review, accuracy evaluation and owner approval. D3's recommendation unchanged. |
| 3. Lossless processing-parity input | §7.1 | `rgb48le` raw frames with explicit format, channel order and normalisation; raw typed-array upload with colour conversion off; exact upload round-trip test before any comparison; browser video-texture conversion tested only in end-to-end parity. |
| 4. Fixed geometry | §4.1, §4.4 | Output size fixed for the whole export; animated transforms move content inside the canvas; per-frame size test. |
| 4. Numeric tolerances | §5.3 | Exact equality only for integer frame selection and discrete state; continuous values within tolerances set in AVE-0 per property. |
| 1. (same reason) Risks self-contained | §9 | The first draft's ten risks are now listed in the plan itself, instead of "the draft's ten risks stand". No risk added or removed. |
| Documentation only | whole document | Only this file changed. No code, tests, dependencies, M8, Phase 4 or other branches. |
