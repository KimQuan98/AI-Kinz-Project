# AI Kinz Studio 2.0: Phase 2 Plan (AI Image Studio)

Branch `phase2/image-studio`, based on `phase1/foundation` after the closeout commit (481612b).

## 0. What I checked before planning

Every item below was verified on this machine (Windows 11, Python 3.12, CPU only, no PyTorch).

| Area | Finding | Consequence for Phase 2 |
|---|---|---|
| Analysis libraries | OpenCV 5.1, scikit-image, scipy and numpy are installed | Real measurements are possible with no new dependencies |
| `ImageProcessor.auto_white_balance`, `auto_crop`, `upscale` (Lanczos) | Work | Reused as they are |
| `ImageProcessor.face_blur`, `auto_retouch` | **Broken.** OpenCV 5 removed the Haar `CascadeClassifier` that both use. Pre-existing bug, also affects the old UI | Fix in `processors.py` with a shared face detector: OpenCV's DNN detector **YuNet** (MIT licence, about 230 KB). Fall back to Haar when an older OpenCV has it |
| `ImageProcessor.sharpen` | Needs PyTorch + Real-ESRGAN. PyTorch is missing, so it returns False | Shown as **AI deblur: unavailable (needs PyTorch)**. Ordinary sharpening is a separate unsharp-mask operation |
| `ImageProcessor.remove_background` | Works, but **rembg 2.0.88's default model is BRIA RMBG-2.0**: a 1 GB download on first use, licensed for **non-commercial use only**. My check downloaded it to `~/.rembg` | Studio and processors pass an explicit **U2Net** session (Apache-2.0, 176 MB). It is already present in `~/.u2net`, so no download is needed |
| Real-ESRGAN weights | `~/.cache/aikinz/RealESRGAN_x4plus.pth` exists, but PyTorch doesn't | AI upscaling is unavailable. Lanczos upscaling is offered and labelled "not AI" |
| OCR / inpainting models | None installed (no Tesseract, EasyOCR, LaMa or diffusers) | Design only. Not offered as working (§8) |
| Provider keys | `keyring` not installed | No cloud image editing in Phase 2 |

## 1. Workflow delivered

```
Upload ─► original preserved (role=original, never rewritten)
  └► Analyze  (POST /media/<id>/analyze) ─ measured findings, stored
      └► Plan  (POST /media/<id>/plan)   ─ typed, allow-listed steps, each with a "why"
          └► Review/adjust in the UI (toggle steps, sliders, add manual steps)
              └► Preview (POST /media/<id>/preview) ─ ≤1280 px render, nothing saved
                  └► Apply (POST /media/<id>/edits) ─ job "image.edit" in the Phase 1 queue
                      └► tmp/<job>/ → output validated → os.replace → media(role=version)
                         + versions row in the same transaction
                          └► Compare (slider / side by side), download, Export ("image.export" job)
```

The five stages are separate code with separate inputs and outputs:

| Stage | Module | Input | Output |
|---|---|---|---|
| Analysis | `studio_api/image/analysis.py` | Pixels | `ImageAnalysis` (metrics + findings). No edit decisions |
| Plan generation | `studio_api/image/planner.py` | `ImageAnalysis` | `EditPlan` (JSON). No pixels touched |
| User approval | Frontend + `POST /edits` | `EditPlan` edited by the user | Validated `EditPlan` |
| Execution | `studio_api/image/pipeline.py` + `operations.py` | Validated plan + original | Image file in the job's tmp folder |
| Output validation | Phase 1 runner (`is_valid_output`) + pipeline checks | Output file | Committed version, or a failed job |

## 2. Honest naming of the "AI"

- **The analysis is real measurement.**
  - exposure and clipping: histogram percentiles on luminance
  - colour cast: gray-edge illuminant estimate (van de Weijer et al. 2007, Minkowski p = 6, Gaussian σ = 1) in linear light, reported as the angle from neutral and a hue name
    - *Changed during implementation:* the first design (mean a*/b* of near-neutral pixels) missed casts in scenes dominated by one colour, so it was replaced.
  - contrast: RMS and percentile spread
  - sharpness: 90th percentile of the Laplacian variance over an 8×8 tile grid, at ≤ 1024 px
  - noise: Immerkær fast noise estimate on flat areas of a full-resolution crop (*changed:* PyWavelets, which `estimate_sigma` needs, is not installed)
  - resolution, JPEG quality: estimated from the file's quantisation tables
  - faces: YuNet DNN, when its model is installed
- **The edit plan comes from a deterministic, rule-based recommendation engine** working from those measurements. It is not a language model.
  - Each recommendation carries the measured value, the threshold, a plain-language reason and a confidence value.
  - Confidence is a **heuristic estimate**, not a statistically calibrated probability. It is 0.55 when a measurement sits exactly on its threshold and rises towards 1.0 the further past the threshold it is. It says how clearly a measurement crosses a line, not how often the finding is right.
  - The UI calls it the "Auto Edit plan" and says it is generated from the analysis.
- **The plan format is designed so a future language-model planner can be added** (prompt-guided editing, §8).
  - Its output would go through the same validator.
  - It can only choose allow-listed operations with range-checked parameters.
  - A prompt can never become code, a shell command, a file path or FFmpeg input.

## 3. The plan format (allow-listed, typed)

```json
{ "version": 1,
  "steps": [ { "op": "white_balance", "params": { "strength": 0.8 }, "enabled": true,
               "reason": "Blue cast: neutral b* = −9.4 (threshold 4)" } ] }
```

`plan.validate()` enforces the following and rejects everything else:

- `version` must be 1.
- 1–12 steps.
- `op` must exist in the operation registry **and** be available on this machine.
- Every parameter is declared in the op's schema: type (`float`, `int` or `enum`), min/max or choices, and a default.
  - Unknown keys are rejected.
  - Out-of-range numbers are rejected, never clamped or interpreted.
- `reason` is display text only. It is length-limited and never executed.
- Ops that need an extra input reference a **media id owned by the caller**, checked server-side, never a path. Phase 2 has one such op: `replace_background` with `mode=image`.

### Operation registry (`studio_api/image/operations.py`)

| op | Implementation | Parameters | Availability |
|---|---|---|---|
| `auto_levels` | New: luminance percentile stretch (LUT) | `clip_low` 0–5 %, `clip_high` 0–5 % | Always |
| `exposure` | New: EV adjustment in linear light (sRGB↔linear LUT) | `ev` −2…+2 | Always |
| `contrast` | New: S-curve around mid-grey (LUT) | `amount` −0.5…+0.8 | Always |
| `highlights_shadows` | New: tone-mapping on L* with smooth masks | `highlights` −1…0, `shadows` 0…+1 | Always |
| `white_balance` | `method` **gray-edge** (default, new: divides out the gray-edge illuminant in linear light) or **gray-world** (reuses `ImageProcessor.auto_white_balance`); blended by strength | `strength` 0–1, `method` | Always |
| `saturation` | New: vibrance-style chroma scaling in LAB | `amount` −1…+1 | Always |
| `denoise` | New: OpenCV fast non-local means (colour) | `strength` 1–20 | Always |
| `sharpen` | New: unsharp mask on luminance | `amount` 0–2, `radius` 0.5–3 | Always |
| `ai_deblur` | **Reuses** `ImageProcessor.sharpen` (Real-ESRGAN) | none | Needs PyTorch + spandrel + weights: **unavailable here** |
| `auto_crop` | **Reuses** `ImageProcessor.auto_crop` | `ratio` enum (1:1, 4:5, 3:2, 16:9, 9:16) | Always |
| `upscale` | **Reuses** `ImageProcessor.upscale` (Lanczos, labelled "not AI") | `scale` enum (2, 4); output pixel cap enforced | Always |
| `face_blur` | **Reuses** `ImageProcessor.face_blur` (detector fixed, §0) | `strength` enum | Needs the YuNet model |
| `auto_retouch` | **Reuses** `ImageProcessor.auto_retouch` (detector fixed) | none | Needs the YuNet model |
| `remove_background` | **Reuses** `ImageProcessor.remove_background` with an explicit U2Net session | none | Needs rembg + U2Net |
| `replace_background` | New: U2Net alpha matte composited over a colour, a blur of the original, or another owned image | `mode` enum, `color`, `blur` | Needs rembg + U2Net |

Unavailable ops are listed with the reason, never hidden or faked. The planner never recommends an unavailable op.

## 4. Analysis → recommendation rules (first version)

| Finding | Measurement | Recommends |
|---|---|---|
| Colour cast | Gray-edge cast angle from neutral above the minor threshold (larger angle → major) | `white_balance` (gray-edge), strength scaled by the angle |
| Underexposed / overexposed | Median L* < 35 / > 72, with clipping guards | `exposure` with EV from the median (capped), plus `highlights_shadows` when clipping |
| Clipped highlights / crushed shadows | > 1 % pixels at ≥ 250 / ≤ 5 | `highlights_shadows` (recover), or a warning only when the detail is gone |
| Low contrast | L* p95−p5 < 45 | `auto_levels`, then `contrast` |
| Muted colour | Mean chroma low, while the image is not near-greyscale | `saturation` +0.15…0.3 |
| Blur / softness | Normalised Laplacian variance below the soft threshold | `sharpen` (amount scaled). If severely blurred: warning, plus "AI deblur needs PyTorch" |
| Noise | Wavelet σ > 2.5 (major > 5) | `denoise`, strength from σ. Sharpening is then reduced so noise is not amplified |
| Low resolution | Long side < 1600 px | `upscale` ×2 offered **unticked** with "Lanczos, not AI" |
| Heavy JPEG compression | Estimated quality < 70 | Information only |
| Faces present | YuNet count | `auto_retouch` / `face_blur` offered **unticked** (privacy and style choices are the user's) |

Steps are ordered: denoise → white balance → exposure/levels/tone → contrast → saturation → sharpen → crop → upscale. Thresholds are constants in `planner.py`, and the test suite checks them against controlled images (§9).

## 5. Database changes: migration `0002_image_studio.sql` (additive only)

```sql
CREATE TABLE image_analyses (
  id TEXT PRIMARY KEY CHECK (length(id)=32), owner_user_id INTEGER NOT NULL CHECK (owner_user_id>0),
  media_id TEXT NOT NULL, analyzer_version INTEGER NOT NULL, result_json TEXT NOT NULL, created_at TEXT NOT NULL,
  UNIQUE (media_id, analyzer_version),
  FOREIGN KEY (media_id, owner_user_id) REFERENCES media_assets(id, owner_user_id));
ALTER TABLE versions ADD COLUMN deleted_at TEXT;
CREATE INDEX ix_versions_source ON versions(source_media_id, owner_user_id);
```

- **Unchanged tables:**
  - `media_assets.role` already allows `version`, `export` and `asset`.
  - The `versions` table from Phase 1 already holds `plan_json`, `parent_version_id` and `created_by_job_id`.
- **Version rows:**
  - `source_media_id` is always the **original**, so the lineage of every version is one query.
  - `parent_version_id` is set when the user edits a version.
  - `media_assets.parent_media_id` is the exact input media.

## 6. Job types, registered in the Phase 1 runner (no second queue)

| Type | Input | Output role / folder | Notes |
|---|---|---|---|
| `image.edit` | 1 image (original or version), plus an optional background image | `version` / `versions/` | The `versions` row is created **in the same transaction** as the media row |
| `image.export` | 1 image | `export` / `exports/` | Format JPG / PNG / WEBP / TIFF, quality, optional longest-side limit, metadata keep or strip |

Runner additions:

- **Commit hook:** `JobType.on_commit(conn, job_row, media_id)` writes the version row. It is also called by restart recovery, so a verified recovered output gets its version row too.
- **Process ownership:** handlers run inside `processors.operation("studio-job:<id>")`, and `procs.kill_job` also kills that operation.
- **Cancellation** is checked between steps. A single long step, such as background removal, can't be interrupted part-way; that is documented, not hidden.
- **Progress** is reported per step, with the step name.
- **Recovery:** the Phase 1 rules apply unchanged (interrupted unless the output is verified; retry is owner-only).

Image quality rules in the pipeline:

- EXIF orientation is applied before editing.
- The ICC profile is kept.
- 16-bit and CMYK images are converted to 8-bit RGB explicitly, and the version notes it.
- Alpha is preserved; tonal ops work on RGB only.
- Output keeps the source format, except that PNG is used when alpha is added.
- JPEG output uses quality 95 with 4:4:4 chroma.
- The edit pixel limit is `AIKINZ_MAX_EDIT_PIXELS`, default 60 MP. Upscaling may not exceed it.

## 7. API endpoints (all owner-scoped, CSRF and Origin checked, ids validated)

| Method + path | Purpose |
|---|---|
| `GET /api/v2/image/operations` | Registry: ops, parameter schemas, availability and reason |
| `POST /api/v2/media/<id>/analyze` | Run (or return cached) analysis. Synchronous, about 1 s on a downscaled copy plus a full-res noise crop |
| `GET /api/v2/media/<id>/analysis` | Cached analysis, or 404 |
| `POST /api/v2/media/<id>/plan` | Recommended `EditPlan` from the analysis |
| `POST /api/v2/media/<id>/preview` | Body: plan. Returns a JPEG (≤ 1280 px), `Cache-Control: no-store`. At most 2 analyses/previews run at once; a request waits up to 20 s for a slot, then gets 503. Not stored |
| `POST /api/v2/media/<id>/edits` | Body: plan + label. Validates, then creates an `image.edit` job (202) |
| `GET /api/v2/media/<id>/versions` | The original plus all live versions (lineage, plan, label, job) |
| `PATCH /api/v2/versions/<vid>` | Rename the label |
| `DELETE /api/v2/versions/<vid>` | Remove the version from the project. The file stays on disk, the original is untouchable |
| `POST /api/v2/media/<id>/export` | Creates an `image.export` job |
| `GET /api/v2/models` / `POST /api/v2/models/<name>/download` | Allow-listed small model downloads (YuNet face detector) |

Previews are synchronous, not jobs. They are bounded (size, concurrency, time), not stored and not queued, so they don't create a second queue. Applying is always a job.

**Model downloads:**

- Fixed allow-list: name, HTTPS URL, SHA-256, size cap and licence.
- Downloaded to `<data dir>/models/`, written to a temp file, hash-checked, then moved into place.
- Only started by a logged-in user's explicit click in the Model Center.
- Never automatic, and never on behalf of an operation.

## 8. Advanced editing (Priority 4)

**Built in Phase 2 (first feasible advanced capability): background replacement and removal.** U2Net is a real segmentation model and is already installed. Outputs are colour, blurred original, or another image from the same project. The matte is eroded by about 1 px and feathered, then composited in linear light. Blur mode blurs only the background pixels, so there is no halo.

**Designed, not built.** These appear as "Not implemented" in the Generative tab and in capabilities.

| Capability | Planned engine | Interface |
|---|---|---|
| OCR text **detection** | OpenCV DNN text detector (DB, ONNX), or PaddleOCR detection ONNX | `detect_text(image) → [polygons, confidence]`. Separate capability |
| OCR text **recognition** | PaddleOCR rec ONNX / Tesseract | Optional, separate |
| Text **removal** | Text detection → mask → inpainting | Its own capability; it depends on detection and inpainting |
| Object removal / inpainting | LaMa (ONNX, Apache-2.0) via onnxruntime; user-drawn mask | `inpaint(image, mask)` op, with the mask uploaded as an owned `asset` |
| Generative fill / prompt-guided edit / AI background generation | Stable Diffusion inpainting (needs PyTorch + GPU), or a cloud provider after keyring storage (Phase 4) | A prompt becomes an `EditPlan` through a model, then the same validator. Never code |

## 9. Milestones (one commit each)

1. **Workflow and media selection:**
   - the Image Studio layout for the real workflow, with version-aware media selection (originals in the rail, versions in the strip)
   - the operations registry endpoint
   - migration 0002
   - the face-detector fix and explicit U2Net session in `processors.py`
2. **Analysis engine and API:** the analyze endpoints and the Analyze tab with real findings.
3. **Plan and recommendations:** planner, validator, the plan endpoint, and the Auto Edit tab with an editable plan.
4. **Processors in the job system:** `image.edit` job type, pipeline, operation tagging, version rows and recovery hook.
5. **Preview and user control:** the preview endpoint, before/after compare (slider and side by side), and the Manual tab (add any available op).
6. **Versions and export:** version strip, rename and remove, `image.export` job, export dialog, downloads.
7. **Advanced:**
   - background replacement end to end
   - model manager plus the YuNet download in the Model Center
   - advanced-architecture doc
   - honest capability entries for OCR, text removal, inpainting and generative fill
8. **Tests, security, desktop and docs:**
   - integration, security and recovery tests
   - desktop regression and e2e screenshots
   - `useAsync` lint cleanup
   - `PHASE2_REPORT.md`

## 10. Acceptance tests (automated unless stated)

| Criterion | Test |
|---|---|
| Real upload | API upload of real photographs: scikit-image's bundled sample photos (astronaut, coffee, chelsea) plus generated test images |
| Real analysis | Controlled degradations are detected: blue cast, −1.5 EV, +1.2 EV, low contrast, Gaussian blur σ=3, noise σ=12, 400×300. A clean image raises no major findings |
| Recommendations from analysis | Each degradation produces the matching step with the measured value in its reason. Unavailable ops are never recommended |
| Review and approve | Plan validator: unknown op, unknown param, out-of-range, too many steps, wrong types, foreign media id and path-like strings are all rejected |
| Core ops end to end | For each degradation, applying the plan **moves the metric toward normal**: cast C* reduced, median L* toward the target, Laplacian variance up after sharpen, σ down after denoise |
| Preview | Returns a JPEG ≤ 1280 px. Nothing is written to the project. Owner-only |
| Original unchanged | SHA-256 of the original file is the same before and after edit, export, version delete and recovery |
| Versions | Version row and media row exist, lineage is correct, an edit of a version records `parent_version_id`, rename and remove work, and other users get 404 |
| Export | JPG/PNG/WEBP/TIFF outputs pass `is_valid_output`. Quality and size limits are applied. Metadata stripping is verified |
| Restart recovery | Kill during an `image.edit` job gives `interrupted`. An output already moved into place is recovered as `completed` **with its version row**. Retry creates a new attempt |
| Cancellation | A cancelled `image.edit` produces no version |
| Multi-user | Every new endpoint returns 404 for another user's media, version or job. Socket events go only to the owner's room |
| Security | CSRF and Origin required on all new POST/PATCH/DELETE routes. Preview is size- and concurrency-bounded. Model download is allow-listed and hash-checked (tested with a local fake server) |
| Desktop | `tests/test_desktop_smoke.py` passes, plus a PyInstaller build launch (manual, recorded in the report) |
| Browser | Playwright (Edge): upload → analyze → plan → preview → apply → version appears → compare → export → download, with 0 console errors |

## 11. Out of scope for Phase 2

- Video (Phase 3)
- Cloud generation and keyring (Phase 4)
- Model install UI beyond the allow-listed small models
- Batch editing of many images
- Layer and mask editing beyond what §8 lists
