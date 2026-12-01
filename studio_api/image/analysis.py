"""
Image analysis: real measurements → findings. No edit decisions here
(those are made by planner.py from these results).

Techniques (all measured on this image's pixels):
  * tone/exposure  CIELAB L* percentiles, median, clipped highlights/shadows
  * contrast       L* range p0.5–p99.5, black-point lift
  * colour cast    gray-edge illuminant estimate (van de Weijer et al. 2007,
                   Minkowski p=6, σ=1) in linear light; angle from neutral
  * colourfulness  90th-percentile CIELAB chroma
  * sharpness      90th-percentile tile variance of the Laplacian at ≤1024 px
  * noise          Immerkær (1996) fast noise estimate on flat areas of a
                   full-resolution centre crop
  * resolution     pixel dimensions, print size at 300 ppi
  * compression    JPEG quality estimated from the quantisation tables
  * faces          YuNet DNN detector, when installed

Thresholds were calibrated on real photographs (scikit-image samples) and
controlled degradations of them; see tests/test_image_analysis.py.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import numpy as np

ANALYZER_VERSION = 1
WORK_LONG_SIDE = 1024

# ── thresholds (see module docstring) ──────────────────────────────────────
CAST_MINOR_DEG, CAST_MAJOR_DEG = 5.0, 10.0
UNDER_MEDIAN_L, UNDER_P98_L, UNDER_MAJOR_P98_L, UNDER_MAJOR_P995_L = 48.0, 75.0, 62.0, 75.0
OVER_MEDIAN_L, OVER_CLIP_PCT, OVER_MAJOR_CLIP_PCT, OVER_MAJOR_MEDIAN_L = 70.0, 2.0, 5.0, 80.0
CRUSHED_PCT = 4.0
RANGE_MINOR_L, RANGE_MAJOR_L, BLACK_LIFT_L = 60.0, 45.0, 12.0
MUTED_CP90, MONO_CP90 = 21.0, 3.0
SOFT_TILE90, BLURRY_TILE90 = 120.0, 30.0
NOISE_MINOR, NOISE_MAJOR = 2.5, 5.0
LOWRES_LONG, SMALL_LONG = 800, 1600
JPEG_LOW_Q = 70


@dataclass
class Finding:
    id: str
    category: str                 # exposure | contrast | colour | sharpness | noise | resolution | content
    severity: str                 # good | info | minor | major
    title: str
    detail: str
    metric: dict = field(default_factory=dict)
    confidence: float = 1.0

    def to_json(self) -> dict:
        return {"id": self.id, "category": self.category, "severity": self.severity,
                "title": self.title, "detail": self.detail, "metric": self.metric,
                "confidence": round(float(self.confidence), 2)}


# ── loading ────────────────────────────────────────────────────────────────

def load_image(path) -> tuple:
    """Open an image as an 8-bit RGB array (EXIF orientation applied) plus
    its alpha channel (or None) and source facts."""
    from PIL import Image, ImageOps
    from .. import config
    Image.MAX_IMAGE_PIXELS = config.MAX_IMAGE_PIXELS
    with Image.open(path) as im:
        fmt = (im.format or "").upper()
        mode = im.mode
        quant = getattr(im, "quantization", None) if fmt == "JPEG" else None
        icc = bool(im.info.get("icc_profile"))
        im = ImageOps.exif_transpose(im)
        facts = {"format": fmt, "mode": mode, "icc_profile": icc,
                 "bit_depth": 16 if mode.startswith("I;16") or mode == "I" else 8}
        alpha = None
        if mode in ("I;16", "I;16B", "I;16L", "I"):
            a = np.asarray(im, dtype=np.float64)
            a = np.clip(a / (257.0 if a.max() > 255 else 1.0), 0, 255).astype(np.uint8)
            rgb = np.dstack([a, a, a])
        else:
            has_alpha = mode in ("RGBA", "LA", "PA") or (mode == "P" and "transparency" in im.info)
            conv = im.convert("RGBA" if has_alpha else "RGB")
            arr = np.asarray(conv)
            rgb = np.ascontiguousarray(arr[..., :3])
            if has_alpha:
                alpha = np.ascontiguousarray(arr[..., 3])
    facts["jpeg_quality"] = estimate_jpeg_quality(quant) if quant else None
    return rgb, alpha, facts


# IJG standard luminance quantisation table (quality 50).
_STD_LUMA = np.array([
    16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99], float)


def estimate_jpeg_quality(quantization) -> Optional[int]:
    """Estimate the IJG quality setting from the luminance quantisation table."""
    try:
        table = np.array(list(quantization[0]), float)
        if table.size != 64:
            return None
        scale = 100.0 * table.mean() / _STD_LUMA.mean()
        q = (200.0 - scale) / 2.0 if scale <= 100 else 5000.0 / scale
        return int(max(1, min(100, round(q))))
    except Exception:
        return None


# ── measurements ───────────────────────────────────────────────────────────

def _work_copy(rgb: np.ndarray) -> np.ndarray:
    import cv2
    h, w = rgb.shape[:2]
    s = min(1.0, WORK_LONG_SIDE / max(h, w))
    if s >= 1.0:
        return rgb
    return cv2.resize(rgb, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)


def srgb_to_linear(f: np.ndarray) -> np.ndarray:
    return np.where(f <= 0.04045, f / 12.92, ((f + 0.055) / 1.055) ** 2.4)


def l_to_y(L: float) -> float:
    """CIELAB L* → relative luminance Y (0–1)."""
    fy = (L + 16.0) / 116.0
    return fy ** 3 if fy ** 3 > 0.008856 else L / 903.3


def gray_edge_illuminant(rgb: np.ndarray, mask: Optional[np.ndarray] = None) -> np.ndarray:
    """Illuminant RGB estimate (linear, unit length) by the gray-edge hypothesis."""
    import cv2
    lin = srgb_to_linear(rgb.astype(np.float64) / 255.0)
    sm = cv2.GaussianBlur(lin, (0, 0), 1.0)
    gx = cv2.Sobel(sm, cv2.CV_64F, 1, 0)
    gy = cv2.Sobel(sm, cv2.CV_64F, 0, 1)
    gm = np.hypot(gx, gy)
    sat = (rgb.max(axis=-1) >= 250)                       # clipped pixels carry no colour info
    keep = ~sat if mask is None else (~sat & mask)
    g = gm[keep] if keep.any() else gm.reshape(-1, 3)
    e = (g ** 6).mean(axis=0) ** (1.0 / 6.0)
    n = np.linalg.norm(e)
    return e / n if n > 0 else np.ones(3) / math.sqrt(3)


def cast_angle_deg(illum: np.ndarray) -> float:
    n = np.ones(3) / math.sqrt(3)
    return float(np.degrees(np.arccos(np.clip(illum @ n, -1.0, 1.0))))


def _cast_name(illum: np.ndarray) -> str:
    import cv2
    # Colour of a mid-grey lit by this illuminant, in CIELAB a*/b*.
    rgb_lin = illum / illum.max() * 0.2
    srgb = np.where(rgb_lin <= 0.0031308, rgb_lin * 12.92, 1.055 * rgb_lin ** (1 / 2.4) - 0.055)
    lab = cv2.cvtColor(srgb.reshape(1, 1, 3).astype(np.float32), cv2.COLOR_RGB2Lab)[0, 0]
    hue = math.degrees(math.atan2(lab[2], lab[1])) % 360
    for lo, hi, name in ((-30, 30, "magenta-red"), (30, 70, "orange"), (70, 110, "yellow"),
                         (110, 170, "green"), (170, 230, "cyan"), (230, 290, "blue"),
                         (290, 330, "purple")):
        if lo <= hue < hi or lo <= hue - 360 < hi:
            return name
    return "magenta-red"


def immerkaer_sigma(gray: np.ndarray) -> float:
    """Noise standard deviation (8-bit units) — Immerkær 1996, computed on the
    flatter half of the image so texture is not mistaken for noise."""
    import cv2
    g = gray.astype(np.float64)
    if min(g.shape) < 8:
        return 0.0
    kernel = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float64)
    conv = np.abs(cv2.filter2D(g, cv2.CV_64F, kernel))[1:-1, 1:-1]
    grad = np.hypot(cv2.Sobel(g, cv2.CV_64F, 1, 0), cv2.Sobel(g, cv2.CV_64F, 0, 1))[1:-1, 1:-1]
    flat = grad <= np.percentile(grad, 50)
    return float(math.sqrt(math.pi / 2.0) * conv[flat].mean() / 6.0)


def tile_sharpness(gray: np.ndarray, grid: int = 8) -> tuple:
    """(90th-percentile tile Laplacian variance, global Laplacian variance)."""
    import cv2
    lap = cv2.Laplacian(gray.astype(np.float64), cv2.CV_64F)
    h, w = gray.shape
    th, tw = max(1, h // grid), max(1, w // grid)
    tiles = [lap[i * th:(i + 1) * th, j * tw:(j + 1) * tw].var()
             for i in range(grid) for j in range(grid) if (i + 1) * th <= h and (j + 1) * tw <= w]
    return float(np.percentile(tiles, 90)) if tiles else float(lap.var()), float(lap.var())


def measure(rgb: np.ndarray, alpha: Optional[np.ndarray] = None) -> dict:
    """All metrics for an RGB uint8 image (alpha: only opaque pixels count)."""
    import cv2
    work = _work_copy(rgb)
    wa = _work_copy(alpha[..., None].repeat(3, -1))[..., 0] if alpha is not None else None
    opaque = (wa > 128) if wa is not None else np.ones(work.shape[:2], bool)
    if opaque.mean() < 0.02:
        opaque = np.ones(work.shape[:2], bool)

    lab = cv2.cvtColor(work.astype(np.float32) / 255.0, cv2.COLOR_RGB2Lab)
    L, a, b = lab[..., 0][opaque], lab[..., 1][opaque], lab[..., 2][opaque]
    chroma = np.hypot(a, b)
    gray8 = cv2.cvtColor(work, cv2.COLOR_RGB2GRAY)
    g = gray8[opaque]
    p05, p2, p5, p50, p95, p98, p995 = (float(v) for v in np.percentile(L, [0.5, 2, 5, 50, 95, 98, 99.5]))

    illum = gray_edge_illuminant(work, opaque)
    tile90, lapvar = tile_sharpness(gray8)

    full_gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    cy, cx = full_gray.shape[0] // 2, full_gray.shape[1] // 2
    crop = full_gray[max(0, cy - 512):cy + 512, max(0, cx - 512):cx + 512]
    rg = work[..., 0].astype(np.float64) - work[..., 1]
    yb = 0.5 * (work[..., 0].astype(np.float64) + work[..., 1]) - work[..., 2]

    return {
        "lightness": {"median": p50, "p0_5": p05, "p2": p2, "p5": p5, "p95": p95, "p98": p98,
                      "p99_5": p995, "mean": float(L.mean())},
        "clipped_highlights_pct": float((g >= 250).mean() * 100),
        "crushed_shadows_pct": float((g <= 5).mean() * 100),
        "tonal_range": p995 - p05,
        "rms_contrast": float(L.std()),
        "cast_angle_deg": cast_angle_deg(illum),
        "cast_hue": _cast_name(illum),
        "illuminant_rgb": [round(float(v), 4) for v in illum],
        "chroma_p90": float(np.percentile(chroma, 90)),
        "chroma_mean": float(chroma.mean()),
        "colourfulness": float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean())),
        "sharpness_tile90": tile90,
        "laplacian_var": lapvar,
        "noise_sigma": immerkaer_sigma(crop),
        "work_size": [int(work.shape[1]), int(work.shape[0])],
    }


# ── findings ───────────────────────────────────────────────────────────────

def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _conf(value: float, threshold: float, span: float) -> float:
    """Confidence grows with distance past a threshold (0.55 at the line)."""
    return round(_clamp01(0.55 + 0.45 * abs(value - threshold) / span), 2)


def findings_for(m: dict, width: int, height: int, facts: dict,
                 faces: Optional[int], face_detail: str) -> List[Finding]:
    out: List[Finding] = []
    Lm = m["lightness"]
    med, p98, p05 = Lm["median"], Lm["p98"], Lm["p0_5"]
    clip_hi, crush = m["clipped_highlights_pct"], m["crushed_shadows_pct"]

    # Exposure
    under = med < UNDER_MEDIAN_L and p98 < UNDER_P98_L
    over = (clip_hi > OVER_CLIP_PCT and med > 55) or med > OVER_MEDIAN_L
    if under:
        # Major only if even the brightest 0.5% is dim (night scenes keep bright lights).
        major = p98 < UNDER_MAJOR_P98_L and Lm["p99_5"] < UNDER_MAJOR_P995_L
        out.append(Finding("underexposed", "exposure", "major" if major else "minor",
                           "Underexposed" if major else "A little dark",
                           f"Half the image is darker than L* {med:.0f} (mid-grey is 50) and even the "
                           f"brightest tones stop at L* {p98:.0f}, so the image has unused brightness headroom."
                           + ("" if major else " Night and twilight scenes are meant to be dark."),
                           {"median_L": round(med, 1), "p98_L": round(p98, 1),
                            "threshold": {"median_L": UNDER_MEDIAN_L, "p98_L": UNDER_P98_L}},
                           _conf(p98, UNDER_P98_L, 30)))
    elif over:
        major = clip_hi > OVER_MAJOR_CLIP_PCT or med > OVER_MAJOR_MEDIAN_L
        out.append(Finding("overexposed", "exposure", "major" if major else "minor",
                           "Overexposed" if major else "A little bright",
                           f"The median brightness is L* {med:.0f} and {clip_hi:.1f}% of pixels are pure "
                           "white. Detail in pure-white areas cannot be recovered; the rest can be toned down.",
                           {"median_L": round(med, 1), "clipped_pct": round(clip_hi, 2),
                            "threshold": {"median_L": OVER_MEDIAN_L, "clipped_pct": OVER_CLIP_PCT}},
                           _conf(max(clip_hi, med - 68), OVER_CLIP_PCT, 10)))
    else:
        out.append(Finding("exposure_ok", "exposure", "good", "Exposure looks right",
                           f"Median L* {med:.0f}, highlights reach L* {p98:.0f}.",
                           {"median_L": round(med, 1), "p98_L": round(p98, 1)}, 0.8))
    if crush > CRUSHED_PCT:
        out.append(Finding("crushed_shadows", "exposure", "info", "Large pure-black areas",
                           f"{crush:.1f}% of pixels are pure black. That is fine for black backgrounds or night "
                           "skies; otherwise shadow detail there is lost and cannot be brought back.",
                           {"crushed_pct": round(crush, 2), "threshold": CRUSHED_PCT},
                           _conf(crush, CRUSHED_PCT, 10)))

    # Contrast
    rng = m["tonal_range"]
    if rng < RANGE_MINOR_L and not under:
        major = rng < RANGE_MAJOR_L
        out.append(Finding("low_contrast", "contrast", "major" if major else "minor",
                           "Flat, low contrast" if major else "Slightly flat",
                           f"The tones only span L* {Lm['p0_5']:.0f}–{Lm['p99_5']:.0f} "
                           f"(range {rng:.0f} of 100), so the image looks washed out.",
                           {"range_L": round(rng, 1), "threshold": RANGE_MINOR_L},
                           _conf(rng, RANGE_MINOR_L, 25)))
    elif p05 > BLACK_LIFT_L:
        out.append(Finding("lifted_blacks", "contrast", "minor", "Hazy blacks",
                           f"The darkest tones sit at L* {p05:.0f} instead of near 0, which looks hazy.",
                           {"p0_5_L": round(p05, 1), "threshold": BLACK_LIFT_L},
                           _conf(p05, BLACK_LIFT_L, 20)))

    # Colour
    cp90 = m["chroma_p90"]
    mono = cp90 < MONO_CP90
    ang = m["cast_angle_deg"]
    if mono:
        out.append(Finding("monochrome", "colour", "info", "Black and white image",
                           "The image has almost no colour, so colour corrections are skipped.",
                           {"chroma_p90": round(cp90, 1)}, 0.9))
    elif ang >= CAST_MINOR_DEG:
        major = ang >= CAST_MAJOR_DEG
        warm = m["cast_hue"] in ("orange", "yellow")
        out.append(Finding("colour_cast", "colour", "major" if major else "minor",
                           f"{m['cast_hue'].capitalize()} colour cast",
                           f"The light in this image is tinted {m['cast_hue']} by {ang:.1f}° away from "
                           "neutral (measured from edges, which are normally colourless)."
                           + (" Warm light can be intentional, e.g. sunsets or candlelight." if warm else ""),
                           {"cast_deg": round(ang, 2), "hue": m["cast_hue"], "threshold": CAST_MINOR_DEG},
                           _conf(ang, CAST_MINOR_DEG, 12) * (0.85 if warm else 1.0)))
    else:
        out.append(Finding("colour_ok", "colour", "good", "Neutral colour balance",
                           f"Measured cast {ang:.1f}° (below {CAST_MINOR_DEG:.0f}°).", {"cast_deg": round(ang, 2)}, 0.8))
    if not mono and cp90 < MUTED_CP90:
        out.append(Finding("muted_colour", "colour", "minor", "Muted colours",
                           f"Even the most colourful 10% of the image has low saturation (chroma {cp90:.0f}).",
                           {"chroma_p90": round(cp90, 1), "threshold": MUTED_CP90},
                           _conf(cp90, MUTED_CP90, 15)))

    # Sharpness
    t90 = m["sharpness_tile90"]
    if t90 < SOFT_TILE90:
        major = t90 < BLURRY_TILE90
        out.append(Finding("blurry", "sharpness", "major" if major else "minor",
                           "Blurry" if major else "Slightly soft",
                           f"Even the sharpest parts of the image have little fine detail "
                           f"(edge energy {t90:.0f}; sharp photos measure several hundred or more)."
                           + (" Sharpening can only partly fix strong blur." if major else ""),
                           {"edge_energy": round(t90, 1), "threshold": SOFT_TILE90},
                           _conf(t90, SOFT_TILE90, 100)))
    else:
        out.append(Finding("sharp_ok", "sharpness", "good", "Sharp", f"Edge energy {t90:.0f}.",
                           {"edge_energy": round(t90, 1)}, 0.8))

    # Noise
    sig = m["noise_sigma"]
    if sig > NOISE_MINOR:
        major = sig > NOISE_MAJOR
        out.append(Finding("noisy", "noise", "major" if major else "minor",
                           "Noisy / grainy" if major else "Some noise",
                           f"Estimated noise level σ ≈ {sig:.1f} (clean photos are usually below {NOISE_MINOR}).",
                           {"sigma": round(sig, 2), "threshold": NOISE_MINOR}, _conf(sig, NOISE_MINOR, 5)))
    else:
        out.append(Finding("noise_ok", "noise", "good", "Low noise", f"σ ≈ {sig:.1f}.",
                           {"sigma": round(sig, 2)}, 0.8))

    # Resolution / file
    long_side = max(width, height)
    mp = width * height / 1e6
    print_in = (width / 300.0, height / 300.0)
    if long_side < LOWRES_LONG:
        sev, title = "minor", "Low resolution"
    elif long_side < SMALL_LONG:
        sev, title = "info", "Small for print"
    else:
        sev, title = "good", "Good resolution"
    out.append(Finding("resolution", "resolution", sev, title,
                       f"{width} × {height} px ({mp:.1f} MP) — prints sharply up to about "
                       f"{print_in[0]:.1f} × {print_in[1]:.1f} in at 300 ppi.",
                       {"width": width, "height": height, "megapixels": round(mp, 2),
                        "threshold_long_side": LOWRES_LONG}, 1.0))
    q = facts.get("jpeg_quality")
    if q is not None and q < JPEG_LOW_Q:
        out.append(Finding("jpeg_quality", "resolution", "info", "Heavily compressed JPEG",
                           f"Saved at an estimated JPEG quality of {q}. Compression artefacts may be visible "
                           "and are made more visible by sharpening.", {"jpeg_quality": q}, 0.7))
    if facts.get("bit_depth") == 16:
        out.append(Finding("bit_depth", "resolution", "info", "16-bit image",
                           "Edits are made in 8-bit; the version will be 8-bit.", {}, 1.0))

    # Content
    if faces is not None:
        out.append(Finding("faces", "content", "info",
                           f"{faces} face{'s' if faces != 1 else ''} found" if faces else "No faces found",
                           "Found with the YuNet face detector." if faces else
                           "No faces were detected.", {"faces": faces}, 0.9))
    else:
        out.append(Finding("faces_unknown", "content", "info", "Faces not checked", face_detail, {}, 1.0))
    return out


def analyze_path(path) -> dict:
    """Full analysis of an image file; returns JSON-ready results."""
    import processors
    rgb, alpha, facts = load_image(path)
    h, w = rgb.shape[:2]
    m = measure(rgb, alpha)
    faces: Optional[int] = None
    face_detail = ""
    ok, _engine, detail = processors.face_detector_status()
    if ok:
        faces = len(processors.detect_faces(_work_copy(rgb)))
    else:
        face_detail = detail
    fs = findings_for(m, w, h, facts, faces, face_detail)
    order = {"major": 0, "minor": 1, "info": 2, "good": 3}
    fs.sort(key=lambda f: order[f.severity])
    issues = sum(1 for f in fs if f.severity in ("major", "minor"))
    return {"analyzer_version": ANALYZER_VERSION, "width": w, "height": h,
            "has_alpha": alpha is not None, "source": facts, "metrics": m,
            "faces": faces, "findings": [f.to_json() for f in fs],
            "summary": {"issues": issues,
                        "major": sum(1 for f in fs if f.severity == "major"),
                        "headline": "Looks good" if issues == 0 else
                                    f"{issues} thing{'s' if issues != 1 else ''} to improve"}}
