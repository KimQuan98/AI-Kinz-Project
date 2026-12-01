# AI Kinz Studio: Advanced Image Editing Architecture

Status at the end of Phase 2:

| Capability | Status |
|---|---|
| Background removal | **Built** (U2Net, local) |
| Background replacement (colour, blur, own image) | **Built** (U2Net, local) |
| Text detection (OCR) | Designed, not built |
| Text removal | Designed, not built (a separate capability) |
| Object removal / inpainting | Designed, not built |
| Generative fill, prompt-guided editing, AI background generation | Designed, not built |

Nothing in the "designed" rows is offered as working anywhere in the app. The Studio's Generative tab and the capability report (`/api/v2/capabilities`) list each one as "Not implemented".

## 1. Rules every advanced feature follows

These are the same rules as the rest of the Image Studio.

1. **It is an operation in the registry.** Each feature is an `OpSpec` in `studio_api/image/operations.py`:
   - typed, range-limited parameters
   - a real availability check (package installed, model file present and hash-verified, GPU when needed)
2. **It runs only through a validated `EditPlan`.** Every plan passes `plan.validate_plan()`, including plans written by a language model:
   - only registered, available operations
   - only declared parameters
   - media references only to images the caller owns
   - a prompt is never executed, and never becomes a path, a shell command or FFmpeg input
3. **It runs as an `image.edit` job.** Output goes to a tmp folder, is validated, moved into place atomically, and gets a version row. The original is never modified.
4. **Models come only from an allow-list** (`studio_api/models.py`):
   - HTTPS, from listed hosts only, with a size cap and SHA-256 check
   - downloaded only when the user clicks
   - licences are recorded, and models that don't allow commercial use are not added
5. **Masks are owned media.** A user-drawn mask is uploaded as a project media item with role `asset`, and the plan references it by id like a background image. A mask is never a path or a data URL inside the plan.

## 2. Built: background removal and replacement

| | |
|---|---|
| Model | U2Net (rembg session `u2net`, Apache-2.0, 176 MB), used explicitly. rembg 2.x would otherwise default to BRIA RMBG-2.0 (1 GB, non-commercial licence). |
| Code | `ImageProcessor.remove_background` (existing processor, now with the U2Net session). `engine.op_replace_background` produces the matte with `remove(…, only_mask=True)`. |
| Matte refinement | The edge is eroded by about 1 px per 1000 px of image size, then feathered, so the old background doesn't fringe the subject. |
| Compositing | In linear light, `fg·α + bg·(1−α)`. |
| Background modes | **Colour:** any `#rrggbb`. **Blur:** blurs only the background pixels (normalised convolution, so the subject's colours don't form a halo). **Image:** another image the user owns in the project, cover-fitted and centre-cropped. |
| Limits | U2Net is a general salient-object model. Fine hair and objects touching the frame edge can be imperfect, and the before/after compare shows this before applying. |

## 3. Designed: text detection (OCR) and text removal

These are two separate capabilities. Detection is useful on its own, for example to find text before publishing. Removal needs detection **and** inpainting.

```
detect_text(image) -> [ {polygon: [[x,y]…4], confidence: float, text: str | None} ]
```

| | |
|---|---|
| Detection engine | A DB (Differentiable Binarization) text-detection ONNX model run with onnxruntime (already installed). Candidates: PaddleOCR det, Apache-2.0, about 3–5 MB; or OpenCV's `TextDetectionModel_DB` with an ONNX model. Added to the model allow-list with URL, SHA-256 and licence. |
| Recognition (optional, separate) | PaddleOCR rec ONNX, or Tesseract when installed. Only needed to *read* text; removal doesn't need it. |
| API | `POST /api/v2/media/<id>/text` → detected boxes, cached like analysis (`image_analyses` with its own analyzer version). |
| UI | Boxes drawn over the image in the Generative tab. The user ticks which boxes to remove. |
| Removal operation | `remove_text {regions: [box ids]}`, which builds a mask from the ticked polygons (dilated by a few px) and calls `inpaint` (§4). Available only when **both** detection and inpainting models are installed. |
| Tests | Rendered text on real photos: check detection recall and precision, and that removal leaves no OCR-detectable text in the region while the rest of the image stays within a small difference. |

## 4. Designed: object removal and inpainting

```
inpaint(image, mask) -> image          # mask: 8-bit, 255 = fill
```

| | |
|---|---|
| Engine | **LaMa** (Large Mask Inpainting, Apache-2.0) exported to ONNX, run with onnxruntime on CPU. It processes a crop around the mask at 512 px and blends it back. |
| Not used as "AI" | OpenCV `cv2.inpaint` (Telea/NS). It is a classical algorithm, fine for tiny blemishes but not for objects. If it is ever offered, it will be labelled "simple retouch (not AI)". |
| Mask input | A brush tool on the stage (canvas overlay). The mask is uploaded as an owned `asset` PNG and referenced by id: `{"op": "inpaint", "params": {"mask_media_id": "…"}}`. The validator checks ownership, size match and binary content. |
| Job | A normal `image.edit` job. The mask is a job input, so recovery and retry work unchanged. |
| Availability | Model file present and hash-verified in `<data dir>/models/`. Until then, the operation shows the reason and a Download button in the Model Center, and the planner never proposes it. |

## 5. Designed: generative fill, prompt-guided editing and AI backgrounds

| | |
|---|---|
| Local engine | Stable Diffusion inpainting through diffusers. Needs PyTorch, a CUDA GPU and several GB of models. Shown as unavailable on computers without them, which includes this one. |
| Cloud engine | A provider API, only after Phase 4 stores keys in Windows Credential Manager. Keys never reach the browser. Requests send the image crop and the prompt only, with the user's consent shown in the UI. |
| Prompt-guided editing | Two separate stages. (1) A language model turns the user's request ("make it warmer and brighter, remove the cup") into an **EditPlan JSON**, with the operation registry and parameter ranges supplied as the schema. (2) `validate_plan()` checks it exactly like a user plan. The user then reviews, previews and approves it in the same plan editor. The model only proposes; it can never act. |
| AI background generation | `generate_background {prompt}` produces a background image (provider or SD), which is saved as an owned `generated` media item. That then feeds the **built** `replace_background` with `mode=image`. |

## 6. Test strategy (applies to every advanced operation)

- **Availability is honest:** with the model missing, the operation is listed as unavailable with a reason, plans using it are rejected, and the planner never proposes it.
- **Model downloads:** allow-listed host, size and hash checks, and an atomic move (already covered in `tests/test_image_m1.py`).
- **Result quality:** measured on real photographs with known ground truth, for example synthetic text over a photo, or an object pasted onto a known background.
- **Pipeline guarantees:** the original's hash is unchanged, a version row is created, and the operation is owner-scoped, cancellable between steps and recoverable after restart.
