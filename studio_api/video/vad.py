"""
Speech detection with Silero VAD (plan §6, decision D2) — optional.

The model (MIT licence, ~2.3 MB ONNX, revision v5.1.2, SHA-256 pinned in
models.py) is downloaded only from the Model Center by a user click. It runs
on the onnxruntime that is already installed, on one CPU thread.

Without the model, analysis reports "sound vs. quiet (energy-based)" and never
calls anything speech (analysis.py).

The window, context and hysteresis below follow Silero's own reference
implementation (`get_speech_timestamps`): 512-sample windows at 16 kHz with
the previous 64 samples as context, speech starts at p ≥ 0.5 and ends after
p < 0.35 for 100 ms; segments shorter than 250 ms are dropped; 30 ms padding.
"""
from __future__ import annotations

from typing import Callable, List, Optional, Tuple

import numpy as np

MODEL_NAME = "silero_vad"
ENGINE = "Silero VAD v5.1.2"
SR = 16000
WINDOW = 512
CONTEXT = 64
THRESHOLD = 0.5
NEG_THRESHOLD = THRESHOLD - 0.15
MIN_SPEECH_S = 0.25
MIN_SILENCE_S = 0.10
PAD_S = 0.03


def available() -> bool:
    from .. import models
    return models.is_installed(MODEL_NAME)


def model_path():
    from .. import models
    return models.model_path(MODEL_NAME)


BLOCK_WINDOWS = 1875                     # 60 s of 16 kHz audio converted at a time


class Silero:
    def __init__(self, path):
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        so.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])

    def probs(self, x: np.ndarray, is_cancelled: Callable[[], bool] = lambda: False,
              on_progress: Optional[Callable[[float], None]] = None) -> np.ndarray:
        """Speech probability for every 32 ms window of 16 kHz mono audio:
        float in [-1, 1], or int16 (for example the memory-mapped PCM file).
        Converted one block at a time, so memory does not grow with length."""
        n = len(x) // WINDOW
        out = np.zeros(n, dtype=np.float32)
        state = np.zeros((2, 1, 128), dtype=np.float32)
        ctx = np.zeros(CONTEXT, dtype=np.float32)
        sr = np.array(SR, dtype=np.int64)
        scale = 1.0 / 32768.0 if x.dtype == np.int16 else 1.0
        block = np.zeros(0, dtype=np.float32)
        b0 = 0
        for i in range(n):
            if i - b0 >= len(block) // WINDOW:
                b0 = i
                block = np.asarray(x[i * WINDOW:min(n, i + BLOCK_WINDOWS) * WINDOW], dtype=np.float32) * scale
            chunk = block[(i - b0) * WINDOW:(i - b0 + 1) * WINDOW]
            inp = np.concatenate([ctx, chunk])[None, :]
            p, state = self.session.run(None, {"input": inp, "state": state, "sr": sr})
            out[i] = p[0, 0]
            ctx = chunk[-CONTEXT:]
            if i % 2000 == 0:
                if is_cancelled():
                    from ..jobs.procs import JobCancelled
                    raise JobCancelled()
                if on_progress and n:
                    on_progress(i / n * 100)
        return out


def speech_ranges(probs: np.ndarray, duration_s: Optional[float] = None) -> List[Tuple[float, float]]:
    """Speech segments (seconds) from window probabilities (Silero's rules)."""
    step = WINDOW / SR
    end_all = duration_s if duration_s is not None else len(probs) * step
    out: List[List[float]] = []
    triggered = False
    start = 0.0
    temp_end: Optional[float] = None
    for i, p in enumerate(probs):
        t = i * step
        if p >= THRESHOLD and temp_end is not None:
            temp_end = None
        if p >= THRESHOLD and not triggered:
            triggered, start = True, t
            continue
        if p < NEG_THRESHOLD and triggered:
            if temp_end is None:
                temp_end = t
            if t - temp_end >= MIN_SILENCE_S:
                if temp_end - start >= MIN_SPEECH_S:
                    out.append([start, temp_end])
                triggered, temp_end = False, None
    if triggered:
        end = min(end_all, len(probs) * step)
        if end - start >= MIN_SPEECH_S:
            out.append([start, end])
    padded: List[List[float]] = []
    for s, e in out:
        s, e = max(0.0, s - PAD_S), min(end_all, e + PAD_S)
        if padded and s <= padded[-1][1]:
            padded[-1][1] = max(padded[-1][1], e)
        else:
            padded.append([s, e])
    return [(round(s, 3), round(e, 3)) for s, e in padded]
