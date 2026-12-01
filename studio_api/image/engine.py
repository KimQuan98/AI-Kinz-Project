"""
Operation implementations. Each takes the current ImageState and validated
params and returns a new ImageState. Existing processors.ImageProcessor
functions are reused where they exist (file in → file out, via the job's tmp
folder); new operations work on arrays.

Colour work is done where it belongs: exposure and white balance in linear
light, tone and vibrance on CIELAB lightness/chroma, sharpening on lightness
only (no colour halos). Alpha is carried through unchanged unless an op
changes it on purpose.
"""
from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Dict, Optional

import numpy as np

from .. import config
from .analysis import gray_edge_illuminant, srgb_to_linear


class EditError(RuntimeError):
    """A user-facing reason an edit step could not run."""


@dataclass
class ImageState:
    rgb: np.ndarray                 # H×W×3 uint8 sRGB
    alpha: Optional[np.ndarray]     # H×W uint8, or None
    icc: Optional[bytes] = None
    exif: Optional[bytes] = None
    src_format: str = "PNG"


@dataclass
class OpContext:
    tmp_dir: Path
    resolve_media: Callable[[str], Path]       # owner-checked media id → path
    preview: bool = False


# ── colour helpers ─────────────────────────────────────────────────────────

def _to_srgb8(lin: np.ndarray) -> np.ndarray:
    lin = np.clip(lin, 0.0, 1.0)
    s = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055)
    return np.clip(np.round(s * 255.0), 0, 255).astype(np.uint8)


def _lut_apply(rgb: np.ndarray, lut: np.ndarray) -> np.ndarray:
    import cv2
    return cv2.LUT(rgb, lut.astype(np.uint8))


def _lab(rgb: np.ndarray) -> np.ndarray:
    import cv2
    return cv2.cvtColor(rgb.astype(np.float32) / 255.0, cv2.COLOR_RGB2Lab)


def _from_lab(lab: np.ndarray) -> np.ndarray:
    import cv2
    out = cv2.cvtColor(lab.astype(np.float32), cv2.COLOR_Lab2RGB)
    return np.clip(np.round(out * 255.0), 0, 255).astype(np.uint8)


def _shoulder(y: np.ndarray, knee: float = 0.8) -> np.ndarray:
    """Soft highlight roll-off instead of hard clipping (values may exceed 1)."""
    over = y > knee
    out = y.copy()
    out[over] = knee + (1 - knee) * (1 - np.exp(-(y[over] - knee) / (1 - knee)))
    return out


# ── new operations ─────────────────────────────────────────────────────────

def op_auto_levels(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    luma = st.rgb.astype(np.float32) @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    sel = luma if st.alpha is None else luma[st.alpha > 128]
    if sel.size == 0:
        return st
    lo = float(np.percentile(sel, p["clip_low"]))
    hi = float(np.percentile(sel, 100.0 - p["clip_high"]))
    if hi - lo < 8:
        return st                                       # nearly flat image: nothing sensible to stretch
    x = np.arange(256, dtype=np.float64)
    lut = np.clip((x - lo) * 255.0 / (hi - lo), 0, 255).round()
    return replace(st, rgb=_lut_apply(st.rgb, lut))


def op_exposure(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    ev = p["ev"]
    if abs(ev) < 1e-6:
        return st
    x = np.arange(256, dtype=np.float64) / 255.0
    y = srgb_to_linear(x) * (2.0 ** ev)
    if ev > 0:
        y = _shoulder(y)
    return replace(st, rgb=_lut_apply(st.rgb, _to_srgb8(y).astype(np.float64)))


def op_contrast(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    a = p["amount"]
    if abs(a) < 1e-6:
        return st
    lab = _lab(st.rgb)
    L = lab[..., 0] / 100.0
    lab[..., 0] = np.clip(L - a * np.sin(2 * math.pi * L) / (2 * math.pi), 0, 1) * 100.0
    return replace(st, rgb=_from_lab(lab))


def op_highlights_shadows(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    import cv2
    h, s = p["highlights"], p["shadows"]
    if abs(h) < 1e-6 and abs(s) < 1e-6:
        return st
    lab = _lab(st.rgb)
    L = lab[..., 0] / 100.0
    sigma = max(2.0, 0.015 * max(L.shape))              # regional, not per-pixel, tone masks
    base = cv2.GaussianBlur(L, (0, 0), sigma)
    m_sh = np.clip(1.0 - base / 0.5, 0, 1) ** 2
    m_hi = np.clip((base - 0.5) / 0.5, 0, 1) ** 2
    L2 = L + s * 0.45 * m_sh * (1.0 - L) + h * 0.45 * m_hi * L
    ratio = np.where(L > 1e-3, np.clip(L2, 0, 1) / np.maximum(L, 1e-3), 1.0)
    lab[..., 0] = np.clip(L2, 0, 1) * 100.0
    chroma_gain = np.clip(1.0 + 0.35 * (ratio - 1.0), 0.6, 1.4)  # keep colour plausible as tones move
    lab[..., 1] *= chroma_gain
    lab[..., 2] *= chroma_gain
    return replace(st, rgb=_from_lab(lab))


def op_saturation(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    amt = p["amount"]
    if abs(amt) < 1e-6:
        return st
    lab = _lab(st.rgb)
    C = np.hypot(lab[..., 1], lab[..., 2])
    if amt > 0:
        protect = 1.0 - np.clip(C / 80.0, 0, 1)        # vibrance: muted colours gain most
        gain = 1.0 + amt * (0.35 + 0.65 * protect)
    else:
        gain = np.full_like(C, 1.0 + amt)
    lab[..., 1] *= gain
    lab[..., 2] *= gain
    return replace(st, rgb=_from_lab(lab))


def op_denoise(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    import cv2
    h = float(p["strength"])
    bgr = cv2.cvtColor(st.rgb, cv2.COLOR_RGB2BGR)
    out = cv2.fastNlMeansDenoisingColored(bgr, None, h, h, 7, 21)
    return replace(st, rgb=cv2.cvtColor(out, cv2.COLOR_BGR2RGB))


def op_sharpen(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    import cv2
    amount, radius = p["amount"], p["radius"]
    if amount < 1e-6:
        return st
    lab = _lab(st.rgb)
    L = lab[..., 0]
    blurred = cv2.GaussianBlur(L, (0, 0), radius)
    lab[..., 0] = np.clip(L + amount * (L - blurred), 0, 100)
    return replace(st, rgb=_from_lab(lab))


def _white_balance_gray_edge(st: ImageState, strength: float) -> ImageState:
    mask = None if st.alpha is None else st.alpha > 128
    illum = gray_edge_illuminant(st.rgb, mask)
    gains = illum.mean() / np.maximum(illum, 1e-6)
    gains = 1.0 + strength * (gains - 1.0)
    # Keep overall brightness: normalise by the luminance-weighted gain.
    gains = gains / float(np.dot(gains, [0.2126, 0.7152, 0.0722]))
    x = np.arange(256, dtype=np.float64) / 255.0
    lin = srgb_to_linear(x)
    out = np.empty_like(st.rgb)
    for c in range(3):
        out[..., c] = _lut_apply(st.rgb[..., c].copy(), _to_srgb8(lin * gains[c]).astype(np.float64))
    return replace(st, rgb=out)


# ── existing processors (file in → file out) ───────────────────────────────

def _tmp(ctx: OpContext, ext: str) -> Path:
    return ctx.tmp_dir / f"step_{uuid.uuid4().hex[:10]}{ext}"


def _write(st: ImageState, path: Path, with_alpha: bool = True) -> Path:
    from PIL import Image
    if with_alpha and st.alpha is not None:
        Image.fromarray(np.dstack([st.rgb, st.alpha]), "RGBA").save(path)
    else:
        Image.fromarray(st.rgb, "RGB").save(path)
    return path


def _read(path: Path) -> tuple:
    from PIL import Image
    with Image.open(path) as im:
        if im.mode in ("RGBA", "LA", "PA"):
            a = np.asarray(im.convert("RGBA"))
            return np.ascontiguousarray(a[..., :3]), np.ascontiguousarray(a[..., 3])
        return np.ascontiguousarray(np.asarray(im.convert("RGB"))), None


def _run_processor(name: str, fn, st: ImageState, ctx: OpContext, *args,
                   keep_alpha: bool = True, pass_alpha: bool = False) -> ImageState:
    src = _write(st, _tmp(ctx, ".png"), with_alpha=pass_alpha)
    dst = _tmp(ctx, ".png")
    ok = fn(str(src), str(dst), *args)
    if ok is False or not dst.exists() or dst.stat().st_size == 0:
        raise EditError(f"{name} could not produce a result.")
    rgb, alpha = _read(dst)
    if alpha is None and keep_alpha and st.alpha is not None and rgb.shape[:2] == st.alpha.shape:
        alpha = st.alpha
    for f in (src, dst):
        f.unlink(missing_ok=True)
    return replace(st, rgb=rgb, alpha=alpha)


def op_white_balance(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    strength = p["strength"]
    if strength < 1e-6:
        return st
    if p.get("method", "gray_edge") == "gray_edge":
        return _white_balance_gray_edge(st, strength)
    from processors import ImageProcessor
    out = _run_processor("White balance", ImageProcessor.auto_white_balance, st, ctx)
    if strength < 1.0:                                   # existing processor is full-strength; blend
        blend = st.rgb.astype(np.float32) * (1 - strength) + out.rgb.astype(np.float32) * strength
        out = replace(out, rgb=np.clip(np.round(blend), 0, 255).astype(np.uint8))
    return out


def op_auto_crop(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    from processors import ImageProcessor
    return _run_processor("Crop", ImageProcessor.auto_crop, st, ctx, p["ratio"], pass_alpha=True)


def op_upscale(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    scale = int(p["scale"])
    h, w = st.rgb.shape[:2]
    if ctx.preview:
        return st          # previews show the look at reduced size; the size change happens on apply
    if w * h * scale * scale > config.MAX_EDIT_PIXELS:
        raise EditError(f"Upscaling ×{scale} would make the image larger than the "
                        f"{config.MAX_EDIT_PIXELS // 1_000_000} MP limit.")
    from processors import ImageProcessor
    return _run_processor("Upscale", ImageProcessor.upscale, st, ctx, scale, pass_alpha=True)


def op_face_blur(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    from processors import ImageProcessor
    return _run_processor("Face blur", ImageProcessor.face_blur, st, ctx)


def op_auto_retouch(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    from processors import ImageProcessor
    return _run_processor("Auto retouch", ImageProcessor.auto_retouch, st, ctx)


def op_ai_deblur(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    from processors import ImageProcessor
    out = _run_processor("AI deblur", ImageProcessor.sharpen, st, ctx, keep_alpha=False)
    if st.alpha is not None and out.rgb.shape[:2] != st.alpha.shape:
        import cv2
        out = replace(out, alpha=cv2.resize(st.alpha, (out.rgb.shape[1], out.rgb.shape[0]),
                                            interpolation=cv2.INTER_LINEAR))
    return out


def op_remove_background(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    from processors import ImageProcessor
    out = _run_processor("Background removal", ImageProcessor.remove_background, st, ctx, keep_alpha=False)
    if out.alpha is None:
        raise EditError("Background removal did not produce a transparent image.")
    if st.alpha is not None:
        out = replace(out, alpha=np.minimum(out.alpha, st.alpha))
    return out


def subject_matte(rgb: np.ndarray) -> np.ndarray:
    """Soft subject matte (0–1 float) from the U2Net segmentation model."""
    import io
    import processors
    from PIL import Image
    from rembg import remove
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG")
    mask_png = remove(buf.getvalue(), session=processors.rembg_session(), only_mask=True)
    with Image.open(io.BytesIO(mask_png)) as m:
        mask = np.asarray(m.convert("L").resize((rgb.shape[1], rgb.shape[0]))).astype(np.float32) / 255.0
    return mask


def op_replace_background(st: ImageState, p: dict, ctx: OpContext) -> ImageState:
    import cv2
    h, w = st.rgb.shape[:2]
    matte = subject_matte(st.rgb)
    # Refine: pull the edge in by ~1 px and feather, so background colour does not fringe the subject.
    k = max(1, round(max(h, w) / 1000))
    matte = cv2.erode(matte, np.ones((2 * k + 1, 2 * k + 1), np.uint8))
    matte = cv2.GaussianBlur(matte, (0, 0), 0.8 * k + 0.5)[..., None]

    mode = p["mode"]
    if mode == "color":
        hexv = p["color"].lstrip("#")
        bg = np.empty_like(st.rgb)
        bg[...] = [int(hexv[i:i + 2], 16) for i in (0, 2, 4)]
    elif mode == "blur":
        # Blur only the background (normalised convolution), so the subject's
        # colours do not bleed into a halo around it.
        r = max(1.0, float(p["blur"]) * max(h, w) / 1000.0)
        w_bg = (1.0 - matte[..., 0]).astype(np.float32)
        num = cv2.GaussianBlur(st.rgb.astype(np.float32) * w_bg[..., None], (0, 0), r)
        den = cv2.GaussianBlur(w_bg, (0, 0), r)[..., None]
        far = cv2.GaussianBlur(st.rgb.astype(np.float32), (0, 0), r * 3)      # fallback deep inside the subject
        bg = np.where(den > 0.02, num / np.maximum(den, 1e-6), far)
        bg = np.clip(bg, 0, 255).astype(np.uint8)
    else:
        path = ctx.resolve_media(p["background_media_id"])
        from PIL import Image, ImageOps
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            # cover-fit and centre-crop to the subject image's size
            s = max(w / im.width, h / im.height)
            im = im.resize((max(w, round(im.width * s)), max(h, round(im.height * s))), Image.LANCZOS)
            left, top = (im.width - w) // 2, (im.height - h) // 2
            bg = np.asarray(im.crop((left, top, left + w, top + h)))
    fg_lin = srgb_to_linear(st.rgb.astype(np.float32) / 255.0)
    bg_lin = srgb_to_linear(bg.astype(np.float32) / 255.0)
    out = _to_srgb8(fg_lin * matte + bg_lin * (1.0 - matte))       # composite in linear light
    return replace(st, rgb=out, alpha=None)


OPERATIONS: Dict[str, Callable[[ImageState, dict, OpContext], ImageState]] = {
    "auto_levels": op_auto_levels, "exposure": op_exposure, "contrast": op_contrast,
    "highlights_shadows": op_highlights_shadows, "white_balance": op_white_balance,
    "saturation": op_saturation, "denoise": op_denoise, "sharpen": op_sharpen,
    "ai_deblur": op_ai_deblur, "auto_crop": op_auto_crop, "upscale": op_upscale,
    "face_blur": op_face_blur, "auto_retouch": op_auto_retouch,
    "remove_background": op_remove_background, "replace_background": op_replace_background,
}
