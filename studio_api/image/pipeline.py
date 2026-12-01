"""
Runs a validated EditPlan on an image file — used by the image.edit job
(full resolution) and by previews (reduced size, never stored).

Image-quality rules:
  * EXIF orientation is applied first; the saved file is upright with
    orientation reset, other EXIF data kept (unless stripped on export)
  * the ICC colour profile is carried over
  * 16-bit and CMYK sources are converted to 8-bit RGB explicitly
  * alpha is preserved; tonal ops change RGB only
  * output keeps the source format; PNG when transparency must be kept;
    JPEG at quality 95 with 4:4:4 chroma
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .. import config
from .engine import OPERATIONS, EditError, ImageState, OpContext
from .operations import OPS
from .plan import enabled_steps

PREVIEW_LONG_SIDE = 1280
_SAVE_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "TIFF": ".tif"}


def load_state(path, max_pixels: Optional[int] = None) -> ImageState:
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = config.MAX_IMAGE_PIXELS
    with Image.open(path) as im:
        fmt = (im.format or "PNG").upper()
        icc = im.info.get("icc_profile")
        exif = im.getexif()
        im = ImageOps.exif_transpose(im)
        if max_pixels and im.width * im.height > max_pixels:
            raise EditError(f"The image is larger than the {max_pixels // 1_000_000} MP editing limit.")
        mode = im.mode
        alpha = None
        if mode in ("I;16", "I;16B", "I;16L", "I"):
            a = np.asarray(im, dtype=np.float64)
            a = np.clip(np.round(a / (257.0 if a.max() > 255 else 1.0)), 0, 255).astype(np.uint8)
            rgb = np.dstack([a, a, a])
        else:
            has_alpha = mode in ("RGBA", "LA", "PA") or (mode == "P" and "transparency" in im.info)
            if mode == "CMYK":
                icc = None                         # a CMYK profile no longer describes the RGB pixels
            arr = np.asarray(im.convert("RGBA" if has_alpha else "RGB"))
            rgb = np.ascontiguousarray(arr[..., :3])
            if has_alpha:
                alpha = np.ascontiguousarray(arr[..., 3])
                if alpha.min() == 255:
                    alpha = None                   # fully opaque: no need to keep a channel
    exif_bytes = None
    if exif:
        exif[0x0112] = 1                           # pixels are upright now
        try:
            exif_bytes = exif.tobytes()
        except Exception:
            exif_bytes = None
    return ImageState(rgb=rgb, alpha=alpha, icc=icc, exif=exif_bytes, src_format=fmt)


def downscale(st: ImageState, long_side: int) -> ImageState:
    import cv2
    h, w = st.rgb.shape[:2]
    s = long_side / max(h, w)
    if s >= 1:
        return st
    size = (max(1, round(w * s)), max(1, round(h * s)))
    rgb = cv2.resize(st.rgb, size, interpolation=cv2.INTER_AREA)
    alpha = cv2.resize(st.alpha, size, interpolation=cv2.INTER_AREA) if st.alpha is not None else None
    return replace(st, rgb=rgb, alpha=alpha)


def run_plan(st: ImageState, plan: dict, ctx: OpContext,
             progress: Callable[[int, int, str], None] = lambda i, n, label: None,
             cancelled: Callable[[], bool] = lambda: False) -> ImageState:
    steps = enabled_steps(plan)
    for i, step in enumerate(steps):
        if cancelled():
            raise Cancelled()
        label = OPS[step["op"]].label
        progress(i, len(steps), label)
        st = OPERATIONS[step["op"]](st, step["params"], ctx)
        if st.rgb.dtype != np.uint8 or st.rgb.ndim != 3 or st.rgb.shape[2] != 3:
            raise EditError(f"{label} produced an invalid image.")
    progress(len(steps), len(steps), "Saving")
    return st


class Cancelled(Exception):
    pass


def output_format(st: ImageState, requested: Optional[str] = None) -> str:
    fmt = (requested or st.src_format or "PNG").upper()
    if fmt == "JPG":
        fmt = "JPEG"
    if fmt not in _SAVE_FORMATS:
        fmt = "PNG"                                # BMP/GIF/… are saved as PNG (lossless)
    if st.alpha is not None and fmt == "JPEG":
        fmt = "PNG"                                # JPEG cannot store transparency
    return fmt


def save_state(st: ImageState, stem_path: Path, fmt: Optional[str] = None, quality: int = 95,
               strip_metadata: bool = False, max_long_side: Optional[int] = None) -> Path:
    """Save to stem_path + the right extension; returns the written path."""
    from PIL import Image
    if max_long_side:
        st = downscale_lanczos(st, max_long_side)
    fmt = output_format(st, fmt)
    path = Path(str(stem_path) + _SAVE_FORMATS[fmt])
    if st.alpha is not None and fmt in ("PNG", "WEBP", "TIFF"):
        im = Image.fromarray(np.dstack([st.rgb, st.alpha]), "RGBA")
    else:
        im = Image.fromarray(st.rgb, "RGB")
    kw = {}
    if not strip_metadata:
        if st.icc:
            kw["icc_profile"] = st.icc
        if st.exif and fmt in ("JPEG", "PNG", "WEBP", "TIFF"):
            kw["exif"] = st.exif
    if fmt == "JPEG":
        kw.update(quality=int(quality), subsampling=0, optimize=True)
    elif fmt == "WEBP":
        kw.update(quality=int(quality), method=4)
    elif fmt == "PNG":
        kw.update(optimize=False, compress_level=6)
    elif fmt == "TIFF":
        kw.update(compression="tiff_lzw")
    im.save(path, format=fmt, **kw)
    return path


def downscale_lanczos(st: ImageState, long_side: int) -> ImageState:
    from PIL import Image
    h, w = st.rgb.shape[:2]
    s = long_side / max(h, w)
    if s >= 1:
        return st
    size = (max(1, round(w * s)), max(1, round(h * s)))
    rgb = np.asarray(Image.fromarray(st.rgb).resize(size, Image.LANCZOS))
    alpha = np.asarray(Image.fromarray(st.alpha).resize(size, Image.LANCZOS)) if st.alpha is not None else None
    return replace(st, rgb=rgb, alpha=alpha)


def render_preview(path, plan: dict, ctx: OpContext) -> bytes:
    """JPEG bytes of the plan applied to a reduced-size copy (≤1280 px)."""
    import io
    from PIL import Image
    st = downscale(load_state(path), PREVIEW_LONG_SIDE)
    ctx = replace(ctx, preview=True)
    st = run_plan(st, plan, ctx)
    buf = io.BytesIO()
    if st.alpha is not None:
        # Show transparency on a neutral checkerboard so it is visible in the preview.
        h, w = st.rgb.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w]
        board = np.where(((yy // 12 + xx // 12) % 2)[..., None] == 0, 205, 160).astype(np.float32)
        a = st.alpha[..., None].astype(np.float32) / 255.0
        rgb = np.clip(st.rgb * a + board * (1 - a), 0, 255).astype(np.uint8)
    else:
        rgb = st.rgb
    Image.fromarray(rgb).save(buf, format="JPEG", quality=88, subsampling=0)
    return buf.getvalue()
