# AI Kinz Studio 2.0: Phase 2 Report (AI Image Studio)

| | |
|---|---|
| Branch | `phase2/image-studio`, based on `phase1/foundation` after the Phase 1 closeout commit (481612b) |
| Plan | `docs/PHASE2_PLAN.md` |
| Advanced-editing design | `docs/ADVANCED_EDITING.md` |
| Machine | Windows 11, Python 3.12, CPU only, no PyTorch |
| Status words | **Implemented** = works end to end and is tested. **Partial** = works with a stated limit. **Unavailable** = code exists but a dependency is missing on this machine, and the app says so. **Not implemented** = designed only, and shown as such. **Untested** = not verified. |

## 1. Summary

The Image Studio now runs a real editing workflow end to end, on real photographs:

1. **Upload:** the original is stored and never rewritten.
2. **Analyse:** measured findings, each with a heuristic confidence estimate.
3. **Plan:** an editable, allow-listed plan with the reason for every step.
4. **Preview:** before/after, as a slider or side by side.
5. **Apply:** a job in the Phase 1 queue, which saves a new **version**.
6. **Use the result:** compare, rename, remove, export and download.

Background removal and replacement (U2Net, a trained segmentation model) is the first advanced AI capability and works end to end. OCR, text removal, inpainting and generative fill are designed but **not built**, and the app says so everywhere they could appear.

**Tests run:**
- **pytest:** 264 tests (147 new in Phase 2, 8 for the Phase 1 closeout, 109 from Phase 0–1), all passing. `pytest --collect-only` on commit 55ee4fd reports 264. *(Corrected: an earlier version of this line said 126 new; the per-file table in §6 was right.)*
- **Browser runs (real Edge):** the new Phase 2 flow passes all 11 checks, and the Phase 1 screen run still passes. Both had 0 console errors and 0 requests to other hosts.

## 2. Phase 1 closeout (from the review)

| Item | Result |
|---|---|
| **A1. Missing ffprobe** | Fixed. `get_media_info()` falls back to the `ffmpeg -i` header. The original timeline is tested end to end with real media: duration, resolution, preview, proxy, auto-cut and export. |
| **A2. Legacy FFmpeg ownership** | Fixed. Processes are tracked per operation, so `/api/stop` and `/api/remove-job` kill only the caller's own job processes. The regression test runs two users' FFmpeg processes at the same time. |
| **A3. "/register 404"** | Not a registration bug. It was `/favicon.ico`, reported against the page URL. The old pages now have an icon, the e2e harness logs the failing resource, and registration and login were re-run successfully. |
| **A4. `.env.example`** | Added: every `AIKINZ_*` variable, no secrets. |

Details are in `docs/PHASE1_REPORT.md` §10 (commit 481612b).

## 3. Commits (one per milestone)

| Commit | Milestone |
|---|---|
| 481612b | Phase 1 closeout (on `phase1/foundation`) |
| fbddd8d | M1: workflow foundation, operation registry, model manager, face-detector fix, U2Net session |
| a854a84 | M2: image analysis engine and API |
| 3b343b3 | M3: structured edit plans and recommendation engine |
| 5c3e6ec | M4: processors in the job system, versions |
| e638e13 | M5: preview, before/after compare, user-controlled editing |
| 56ea02c | M6: version management and export |
| b1d9ab1 | M7: advanced editing architecture, background replacement |
| (this commit) | M8: integration and security tests, desktop regression, lint cleanup, docs |

## 4. Feature status

### Priority 1: core image analysis

All of these are **implemented**. Thresholds were calibrated on real photographs (scikit-image's bundled samples) and on controlled degradations of them: casts, ±EV, flattening, blur, noise and desaturation.

| Check | Technique |
|---|---|
| Colour cast, with hue | Gray-edge illuminant estimate (van de Weijer 2007, p = 6) in linear light; angle from neutral |
| Exposure and brightness | CIELAB L* median and percentiles, plus a highlight-headroom rule, so twilight scenes are only "minor" |
| Contrast and clipping | L* range (p0.5–p99.5), black-point lift, % clipped highlights and crushed shadows |
| Blur and sharpness | 90th-percentile tile Laplacian variance at ≤ 1024 px |
| Noise | Immerkær fast noise estimate, on flat areas of a full-resolution crop |
| Resolution and quality | Pixel size, print size at 300 ppi, JPEG quality from the quantisation tables, 16-bit note |
| Faces | YuNet DNN detector, when its model is installed. Otherwise the result says "not checked". |

Results are cached per media item and analyser version. Each finding has a severity, a plain-language explanation, the measured value with its threshold, and a confidence value. Confidence is a **heuristic estimate**, not a statistically calibrated probability. It is 0.55 when a measurement sits exactly on its threshold and rises towards 1.0 the further past the threshold it is. It says how clearly a measurement crosses a line, not how often the finding is right.

### Priority 2: existing image processors

| Processor | Status |
|---|---|
| `auto_white_balance` (gray-world) | **Implemented** as the "gray-world" method. *Finding:* it barely reduces real casts on scenes dominated by one colour (14.7° → 14.0° on a test photo), so the default method is the new gray-edge correction (which halves the cast or better in every test). |
| `auto_crop` | **Implemented**. |
| `upscale` | **Implemented**, labelled "Lanczos, not AI". It respects a 60 MP limit. |
| `face_blur`, `auto_retouch` | **Implemented after a fix.** OpenCV 5 removed the Haar detector both used, so they were broken in the old UI too. They now use a shared YuNet DNN detector, which needs a one-time 230 KB verified download in the Model Center. |
| `remove_background` | **Implemented**, now always with the U2Net session (§7). |
| `sharpen` (Real-ESRGAN "AI deblur") | **Unavailable** on this machine: PyTorch is not installed. It is listed with that reason. A separate unsharp-mask "Sharpen" is implemented. |

### Priority 3: AI editing intelligence

| Item | Status |
|---|---|
| Typed, allow-listed `EditPlan` with a strict validator | **Implemented**. Only registered, *available* operations and declared parameters are accepted, with type, range and choice checks. Unknown fields, oversized plans and others' media are rejected. Strings are never executed or used as paths. The planner's own output goes through the same validator. |
| Recommendation engine | **Implemented**, and deterministic and rule-based. Each step carries the measured reason and a strength derived from it. It never proposes unavailable operations and explains them in notes instead. Optional suggestions (upscale, retouch) start switched off. *It is not a language model.* |
| Separated stages | **Implemented**: analysis, then plan generation, then user approval, then execution as a job, then output validation, each in its own module (`analysis.py`, `planner.py`, `plan.py`, `engine.py`/`pipeline.py`, plus the runner's validation). |

### Priority 4: advanced AI editing

| Capability | Status |
|---|---|
| Background removal | **Implemented** (U2Net) |
| Background replacement: colour, blur, or own image | **Implemented** (U2Net matte, edge refinement, linear-light compositing; blur mode has no subject halo) |
| OCR text detection | **Not implemented**, designed |
| Text removal (separate capability) | **Not implemented**, designed |
| Object removal and inpainting | **Not implemented**, designed (LaMa ONNX plus mask assets) |
| Generative fill, prompt-guided editing, AI background generation | **Not implemented**, designed. Needs a GPU, or a cloud provider after keyring storage in Phase 4. |

## 5. Acceptance criteria

| Criterion | Evidence | Result |
|---|---|---|
| A real image can be uploaded | API tests on real photos. The e2e test uploads a 1500×1000 JPEG through the UI. | Pass |
| Actual analysis results are returned | `test_image_analysis.py` (30): every degradation is detected on two real photos, and clean photos get no major findings | Pass |
| Recommendations come from the analysis | `test_image_plan.py`: each degradation produces the matching step, linked to its finding | Pass |
| User can review and approve the plan | Plan editor: toggle, reorder, remove, adjust parameters, add steps manually. The validator has 23 rejection cases. | Pass |
| Core editing operations work end to end | `test_recommended_plan_fixes_the_problem`: for 8 degradations, analysis → plan → apply → **re-analysis shows the problem gone or less severe, with no new major problem** | Pass |
| User can preview the edit | Preview endpoint tests, plus e2e slider and side-by-side screenshots | Pass |
| Original remains unchanged | SHA-256 checked before and after edit, version-of-version, export, removal and recovery. The e2e test checks the downloaded original is byte-identical. | Pass |
| Edited versions are saved correctly | Version row in the same transaction as the media row; lineage (`parent_version_id`, `parent_media_id`); rename and remove | Pass |
| Export produces a valid image | JPG, PNG, WEBP and TIFF are validated, opened and checked for format, quality, size and metadata. The e2e test downloads a 1080 px JPEG. | Pass |
| Jobs survive restarts per the recovery rules | No output → `interrupted`. Output moved into place → `completed` **with its version row**. Corrupt output → `interrupted`. Retry creates a new attempt. | Pass |
| Multi-user ownership and security tests | `test_image_security.py` (12): 14 routes return 404 cross-user and 401 anonymous, need CSRF and the same origin, and socket events reach only the owner | Pass |
| Existing desktop application still works | `test_desktop_smoke.py`, plus a fresh PyInstaller build launched (§6) | Pass |
| Report separates implemented, partial, unavailable and untested features | §4 and §9 | Done |

## 6. Tests actually run

| Suite | Count | Result |
|---|---|---|
| `test_image_m1.py`: registry, model download security (fake network), YuNet face ops, U2Net session | 12 | Pass |
| `test_image_analysis.py`: detection on real photos, EXIF, alpha, 16-bit, JPEG quality, caching, ownership | 30 | Pass |
| `test_image_plan.py`: validator rejections, planner for each degradation, no unavailable ops, API | 40 | Pass |
| `test_image_edit.py`: per-operation metric improvement, full-loop fixes, quality rules, versions, failure, cancel, recovery, retry, per-job process kill | 29 | Pass |
| `test_image_preview.py`: size cap, nothing stored, plan applied, security, busy limit | 3 | Pass |
| `test_image_versions.py`: rename, remove, export formats, size, metadata, transparency, validation | 17 | Pass |
| `test_image_advanced.py`: honest capabilities, no-halo blur, replacement jobs | 4 | Pass |
| `test_image_security.py`: cross-user, anonymous, CSRF/Origin, sockets, abusive plans, no path leaks | 12 | Pass |
| `test_phase1_closeout.py` | 8 | Pass |
| Phase 1 suites (unchanged; the migration test was updated for schema 2) | 109 | Pass |
| **Total** | **264** | **Pass** |
| `tests/e2e/phase2_image_flow.py` (Edge, real server, worker running) | 11 checks | Pass, 0 console errors, 0 external requests |
| `tests/e2e/capture_screens.py` (Phase 1 screens, re-run) | all checks | Pass |
| Desktop: PyInstaller build into a scratch folder, then launch | 1 | See §6a |
| Frontend: `tsc -b`, `vite build`, `oxlint` | | 0 errors, **0 warnings** (was 9) |

Screenshots are in `docs/screenshots/phase2/` (`20-analysis` … `31-replace-background-preview`).

### 6a. Desktop build

**Pass.**

- **Build:** PyInstaller rebuilt the desktop app from `build/ai_kinz_editor.spec` into a scratch folder (exit 0, about 110 s), with the Phase 2 `processors.py` changes included.
- **Launch:** the exe showed its splash, then the main window "AI Kinz Video & Image Editor" within 2.3 s, and it was responding. It was then closed and the scratch build deleted.
- **Shipped v1.0:** the `dist/` folder and installer were not touched.

## 7. Problems found and fixed during Phase 2

1. **OpenCV 5 removed Haar `CascadeClassifier`.** `face_blur` and `auto_retouch` silently failed in the old UI and the desktop build. They now use a shared YuNet detector, with Haar kept as a fallback on older OpenCV versions.
2. **rembg 2.x changed its default model** to BRIA RMBG-2.0: a 1 GB download licensed for **non-commercial use only**. AI Kinz now always asks for U2Net (Apache-2.0), which was already on disk. My first check downloaded the BRIA model to `%USERPROFILE%\.rembg\models\bria-rmbg\` (1 GB). It is not used and can be deleted.
3. **The gray-world white balance is weak** on scenes with a dominant colour. Gray-edge is now the default; gray-world is kept as an option.
4. **Layout:** the app shell's grid row was unbounded, so tall panels stretched the page past the window. The body has `overflow: hidden`, so the content was cut off. This was a latent Phase 1 bug; panels now scroll.
5. **Dialog focus:** an inline `onClose` re-ran the focus effect on every render, which threw focus back to the first field.
6. **"Not analysed yet" returned 404**, which the browser logs as an error. It is now 200 with `{"analysis": null}`.
7. **Lint:** `useAsync` and `ProjectsPage` set state synchronously in effects and read refs during render. They were rewritten with derived state. All 9 lint warnings are gone.

## 8. Model dependencies

| Model | Licence | Size | Where | How installed |
|---|---|---|---|---|
| U2Net (background) | Apache-2.0 | 176 MB | `~/.u2net/u2net.onnx` | Already present (old app's first use) |
| YuNet (faces) | MIT | 230 KB | `<data dir>/models/` | Model Center "Download": allow-listed URL, SHA-256 checked. Installed on this machine through that downloader. |
| Real-ESRGAN x4plus | BSD-3 | 64 MB | `~/.cache/aikinz/` | Present, but **unusable without PyTorch** |
| BRIA RMBG-2.0 | **CC BY-NC 4.0** | 1 GB | `~/.rembg/models/` | **Not used.** It was downloaded by mistake during my check and can be deleted. |

## 9. Known limitations, partial and untested items

| Item | Status |
|---|---|
| Cancellation | **Partial**: checked between steps. A single long step (for example background removal on a large photo) finishes before the job stops. |
| Preview | **Partial**: rendered at ≤ 1280 px. Detail operations (denoise, sharpen) look slightly different at full size, and the UI says so. |
| Analysis thresholds | **Partial**: calibrated on 5 real sample photos plus controlled degradations. Unusual images (night scenes, warm indoor light, black backgrounds) get "minor" or informational findings with explanations rather than strong claims. |
| U2Net segmentation | **Partial**: a general model. Fine hair and subjects touching the frame edge can be imperfect, which the compare view shows. |
| Face findings in cached analyses | Re-analysed automatically once a face detector is installed |
| Removing an original | Its versions stay on disk but are no longer reachable in the Studio (unchanged Phase 1 behaviour for media removal) |
| Batch editing several images | **Not implemented** (out of scope) |
| Desktop app | Unchanged (frozen v1.0). It benefits from the face-detector and U2Net fixes in `processors.py`, but has no Image Studio features. |
| GPU paths | **Untested.** No CUDA or PyTorch on this machine. |
| Very large images near the 60 MP limit | **Untested** for speed; protected by the limit |

## 10. Security notes

- **Exposure:** all new routes are owner-scoped, need login, and need CSRF plus the same Origin for changes. Ids are validated, and files are addressed by media id, never by path.
- **Plans** are data, not code. The validator is the only way into execution, and run-time re-validation limits references to the job's own inputs.
- **Analysis and preview** are bounded to two at a time, with a 20 s wait for a slot and then 503. Previews are never stored, and their scratch folders are removed.
- **Model downloads** come from a fixed allow-list (HTTPS, listed hosts, redirects re-checked, size cap, SHA-256, atomic move), and only start from a user click.
- **No provider keys** are involved in Phase 2.

Remaining risks from Phase 1 still apply (see `docs/PHASE1_REPORT.md` §8). New in Phase 2: CPU-heavy synchronous analysis and preview work is bounded but not time-boxed per request. This is low risk on localhost.

## 11. Corrections after the Phase 2 review (made on `phase3/video-studio`)

| Review item | Change |
|---|---|
| Test counts | §1 corrected to 147 new Phase 2 tests (it said 126). The §6 table already matched `pytest --collect-only` (264 at 55ee4fd). With the 3 tests below the suite is 267. |
| `PHASE2_PLAN.md` described the first colour-cast design | Updated to the implemented gray-edge analysis, the gray-edge default white balance (gray-world still selectable), the tile-Laplacian sharpness measure and the Immerkær noise estimate. |
| Background-image references could cross projects | **Enforced.** A plan may only reference images in the same project as the image being edited: checked by the plan validator for `/plan`, `/preview` and `/edits`, by the preview resolver, and again by the `image.edit` job at run time. The UI already only offered same-project images. Tests: `test_image_advanced.py` (other project rejected at the API, same project accepted, job refuses mixed projects at run time). |
| Confidence wording | Documented as a heuristic estimate, not a calibrated probability (§3, plan §2), and the UI tooltip says so. |

## 12. How to run

```powershell
cd "Project AI Generate\video_editor"
.venv\Scripts\python -m pip install -r requirements-dev.txt
cd frontend; npm install; npm run build; cd ..
.venv\Scripts\python web_server.py                      # http://127.0.0.1:5000/studio/image
.venv\Scripts\python -m pytest tests -q                 # 267 tests
.venv\Scripts\python tests\e2e\phase2_image_flow.py     # real-browser Image Studio check
```
