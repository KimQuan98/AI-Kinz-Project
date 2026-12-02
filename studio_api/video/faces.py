"""
Static face-centred framing for 9:16 short-form suggestions (PHASE3_M5_PLAN.md
§3.4, R2). STATIC ONLY: one horizontal position per clip, from the median
face centre of frames sampled within that clip's own source range. No
tracking, no keyframes, no motion-following (PHASE3_PLAN §11).

Uses the pinned YuNet model from the Model Center (models.is_installed checks
its size and SHA-256). Without it, or without a face, the caller centres the
clip and says so.
"""
from __future__ import annotations

import statistics
from pathlib import Path
from typing import Callable, Optional, Tuple

MIN_SCORE = 0.6          # YuNet confidence for a face to count
MIN_SHARE = 0.3          # faces needed in at least this share of the samples
MAX_SAMPLES = 30
DETECT_SIDE = 640        # frames are scaled to at most this size for detection


def available() -> bool:
    try:
        import cv2
        from .. import models
        return hasattr(cv2, "FaceDetectorYN") and models.is_installed("yunet_face")
    except Exception:  # noqa: BLE001 — no OpenCV or no model: framing is centred
        return False


def _detector(w: int, h: int):
    import cv2
    from .. import models
    scale = min(1.0, DETECT_SIDE / max(w, h))
    sw, sh = max(1, int(w * scale)), max(1, int(h * scale))
    det = cv2.FaceDetectorYN.create(str(models.model_path("yunet_face")), "", (sw, sh), MIN_SCORE, 0.3, 5000)

    def largest_cx(bgr) -> Optional[float]:
        small = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA) if scale < 1 else bgr
        _, faces = det.detect(small)
        if faces is None or not len(faces):
            return None
        f = max(faces, key=lambda r: float(r[2]) * float(r[3]))
        return (float(f[0]) + float(f[2]) / 2) / sw
    return largest_cx


def sample_times(a_s: float, b_s: float) -> list:
    """Evenly spread sample times inside [a, b): one per second, at most 30."""
    span = max(0.0, b_s - a_s)
    n = max(1, min(MAX_SAMPLES, int(span)))
    return [a_s + (k + 0.5) * span / n for k in range(n)]


def face_centre(path: Path, a_s: float, b_s: float, is_image: bool,
                cancelled: Callable[[], bool] = lambda: False) -> Tuple[Optional[float], int, int]:
    """(median face centre 0–1 of the width or None, frames with a face, frames sampled)."""
    import cv2
    if is_image:
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None:
            return None, 0, 0
        cx = _detector(img.shape[1], img.shape[0])(img)
        return (cx, 1, 1) if cx is not None else (None, 0, 1)
    cap = cv2.VideoCapture(str(path))
    try:
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if w <= 0 or h <= 0:
            return None, 0, 0
        detect = _detector(w, h)
        found, n = [], 0
        for t in sample_times(a_s, b_s):
            if cancelled():
                from ..jobs.procs import JobCancelled
                raise JobCancelled()
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            if not ok:
                continue
            n += 1
            cx = detect(frame)
            if cx is not None:
                found.append(cx)
        if n and len(found) / n >= MIN_SHARE:
            return statistics.median(found), len(found), n
        return None, len(found), n
    finally:
        cap.release()
