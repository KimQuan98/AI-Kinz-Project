"""
The operation registry: the ONLY edits the Image Studio can perform.

Each operation declares typed, range-limited parameters and a real
availability check. A plan (from the planner, the user, or in future a
language model) can only name these operations with in-range parameters —
nothing else is ever executed.
"""
from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

Availability = Tuple[bool, str]


@dataclass(frozen=True)
class Param:
    name: str
    kind: str                      # float | int | enum | color | media
    default: object = None
    min: Optional[float] = None
    max: Optional[float] = None
    step: Optional[float] = None
    choices: tuple = ()
    label: str = ""
    required: bool = False

    def to_json(self) -> dict:
        d = {"name": self.name, "kind": self.kind, "default": self.default,
             "label": self.label or self.name.replace("_", " ").capitalize()}
        if self.kind in ("float", "int"):
            d.update(min=self.min, max=self.max, step=self.step)
        if self.kind == "enum":
            d["choices"] = list(self.choices)
        if self.required:
            d["required"] = True
        return d


@dataclass(frozen=True)
class OpSpec:
    id: str
    label: str
    group: str                     # tone | colour | detail | geometry | ai | privacy
    description: str
    engine: str                    # how it is implemented (shown to the user)
    params: Tuple[Param, ...] = ()
    ai_model: bool = False         # uses a trained model
    heavy: bool = False            # slow on CPU
    adds_alpha: bool = False
    changes_size: bool = False
    check: Callable[[], Availability] = field(default=lambda: (True, ""))

    def param(self, name: str) -> Optional[Param]:
        return next((p for p in self.params if p.name == name), None)


# ── availability checks (real, on this machine) ────────────────────────────

def _has(mod: str) -> bool:
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


def _always() -> Availability:
    return True, ""


def _u2net() -> Availability:
    import processors
    if not processors.REMBG_AVAILABLE:
        return False, "Needs the rembg package (pip install rembg[cpu])."
    if processors.rembg_model_path() is None:
        return False, ("The U2Net model (176 MB) is not downloaded. Run Background removal once "
                       "in the original app to download it.")
    return True, ""


def _faces() -> Availability:
    import processors
    ok, _engine, detail = processors.face_detector_status()
    return (True, "") if ok else (False, detail)


def _esrgan() -> Availability:
    if not _has("torch"):
        return False, "Needs PyTorch (requirements-ai.txt). Not installed on this computer."
    if not _has("spandrel"):
        return False, "Needs spandrel (requirements-ai.txt)."
    if not (Path.home() / ".cache" / "aikinz" / "RealESRGAN_x4plus.pth").exists():
        return False, "Needs the Real-ESRGAN x4plus weights in ~/.cache/aikinz/."
    return True, ""


RATIOS = ("1:1", "4:5", "3:2", "16:9", "9:16")

OPS: Dict[str, OpSpec] = {o.id: o for o in (
    OpSpec("auto_levels", "Auto levels", "tone",
           "Stretches the tonal range so the darkest and brightest tones use the full range.",
           "Luminance percentile stretch",
           (Param("clip_low", "float", 0.5, 0, 5, 0.1, label="Shadow clip %"),
            Param("clip_high", "float", 0.5, 0, 5, 0.1, label="Highlight clip %"))),
    OpSpec("exposure", "Exposure", "tone",
           "Brightens or darkens the whole image in linear light, like a camera's exposure.",
           "Linear-light EV adjustment",
           (Param("ev", "float", 0.0, -2, 2, 0.05, label="Exposure (EV)"),)),
    OpSpec("highlights_shadows", "Highlights & shadows", "tone",
           "Recovers bright areas and opens up dark areas without changing mid-tones much.",
           "Smooth tone masks on CIELAB lightness",
           (Param("highlights", "float", -0.3, -1, 0, 0.05, label="Highlights"),
            Param("shadows", "float", 0.3, 0, 1, 0.05, label="Shadows"))),
    OpSpec("contrast", "Contrast", "tone",
           "Adds or reduces contrast with a smooth S-curve around mid-grey.",
           "Tone curve",
           (Param("amount", "float", 0.15, -0.5, 0.8, 0.05, label="Amount"),)),
    OpSpec("white_balance", "White balance", "colour",
           "Removes a colour cast so neutral greys look neutral.",
           "Gray-edge illuminant correction (default) or the existing gray-world processor",
           (Param("strength", "float", 1.0, 0, 1, 0.05, label="Strength"),
            Param("method", "enum", "gray_edge", choices=("gray_edge", "gray_world"), label="Method"))),
    OpSpec("saturation", "Vibrance", "colour",
           "Makes muted colours richer (or calmer) while protecting already-saturated colours.",
           "Chroma scaling in CIELAB",
           (Param("amount", "float", 0.2, -1, 1, 0.05, label="Amount"),)),
    OpSpec("denoise", "Noise reduction", "detail",
           "Reduces grain and colour noise.",
           "OpenCV non-local means",
           (Param("strength", "float", 6.0, 1, 20, 0.5, label="Strength"),), heavy=True),
    OpSpec("sharpen", "Sharpen", "detail",
           "Increases edge definition on the image's lightness (no colour halos).",
           "Unsharp mask on luminance",
           (Param("amount", "float", 0.6, 0, 2, 0.05, label="Amount"),
            Param("radius", "float", 1.2, 0.5, 3, 0.1, label="Radius (px)"))),
    OpSpec("ai_deblur", "AI deblur (Real-ESRGAN)", "detail",
           "Restores detail in soft images with a neural network.",
           "Existing processor: Real-ESRGAN ×4 (PyTorch)", (), ai_model=True, heavy=True,
           check=_esrgan),
    OpSpec("auto_crop", "Crop to ratio", "geometry",
           "Centre-crops the image to a standard aspect ratio.",
           "Existing processor: centre crop",
           (Param("ratio", "enum", "4:5", choices=RATIOS, label="Aspect ratio"),), changes_size=True),
    OpSpec("upscale", "Upscale (Lanczos, not AI)", "geometry",
           "Enlarges the image with high-quality Lanczos resampling. It does not invent new detail.",
           "Existing processor: Lanczos resize",
           (Param("scale", "enum", 2, choices=(2, 4), label="Scale"),), changes_size=True),
    OpSpec("face_blur", "Face blur", "privacy",
           "Finds faces and blurs them for privacy.",
           "Existing processor + YuNet DNN face detector", (), ai_model=True, check=_faces),
    OpSpec("auto_retouch", "Auto retouch", "ai",
           "Smooths skin inside detected faces and restores edge detail.",
           "Existing processor + YuNet DNN face detector", (), ai_model=True, check=_faces),
    OpSpec("remove_background", "Remove background", "ai",
           "Cuts out the main subject and makes the background transparent (PNG).",
           "Existing processor: rembg with the U2Net segmentation model", (),
           ai_model=True, heavy=True, adds_alpha=True, check=_u2net),
    OpSpec("replace_background", "Replace background", "ai",
           "Keeps the subject and replaces the background with a colour, a blur of the "
           "original, or another image from this project.",
           "U2Net segmentation matte + edge-aware compositing",
           (Param("mode", "enum", "blur", choices=("blur", "color", "image"), label="New background"),
            Param("color", "color", "#ffffff", label="Colour"),
            Param("blur", "float", 25, 5, 80, 1, label="Blur radius"),
            Param("background_media_id", "media", None, label="Background image")),
           ai_model=True, heavy=True, check=_u2net),
)}

# Order steps run in when a plan is generated (users may reorder manually).
CANONICAL_ORDER = ("denoise", "white_balance", "auto_levels", "exposure", "highlights_shadows",
                   "contrast", "saturation", "sharpen", "ai_deblur", "auto_retouch",
                   "face_blur", "remove_background", "replace_background", "auto_crop", "upscale")


def available(op_id: str) -> Availability:
    spec = OPS.get(op_id)
    if spec is None:
        return False, "Unknown operation."
    try:
        return spec.check()
    except Exception as exc:  # noqa: BLE001 — a broken check means "not available"
        return False, f"Availability check failed: {exc}"


def registry_json() -> list:
    out = []
    for op_id in CANONICAL_ORDER:
        s = OPS[op_id]
        ok, reason = available(op_id)
        out.append({"id": s.id, "label": s.label, "group": s.group, "description": s.description,
                    "engine": s.engine, "ai_model": s.ai_model, "heavy": s.heavy,
                    "adds_alpha": s.adds_alpha, "changes_size": s.changes_size,
                    "params": [p.to_json() for p in s.params],
                    "available": ok, "unavailable_reason": reason or None})
    return out
