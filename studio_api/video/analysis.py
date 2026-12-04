"""
Video and audio analysis (plan §6): real measurements → findings.

Nothing here is a trained model except the optional Silero VAD (vad.py). Every
other finding is signal processing plus a rule with a stated threshold.

Two FFmpeg passes, both run through the job's tracked, cancellable processes:

  Picture (on the 540p preview copy; the original if there is none yet)
    scenes      scdet scene-change score per frame (0–100)
    black       blackdetect (pixel threshold 0.10, at least 0.5 s)
    frozen      freezedetect (−50 dB noise tolerance, at least 2 s), minus black
    letterbox   cropdetect at 2 fps; median box of the non-black frames
    shake       10 fps, 160 px-wide grey frames streamed to OpenCV phase
                correlation → camera trajectory; shake = RMS of (trajectory −
                its 1 s moving average), as % of the frame width
  Sound (on the original)
    silence     silencedetect −30 dB, 0.5 s (the parameters and parsing rules of
                the existing VideoProcessor.detect_silence)
    loudness    ebur128: integrated LUFS, loudness range, true peak
    clipping    share of samples at ≥ −0.1 dBFS, streamed at the native rate
    noise / SNR 50 ms RMS windows of 16 kHz mono: noise floor = 10th percentile
                of non-speech windows (digital silence excluded); SNR = speech
                RMS − noise floor
    speech      Silero VAD when installed; otherwise "sound vs. quiet" from the
                RMS windows, labelled energy-based and never called speech

Thresholds were calibrated on generated clips with known defects and on clean
clips (tests/test_video_analysis.py, PHASE3_REPORT M4). Confidence values are
heuristics from how far a measurement is past its threshold — not calibrated
probabilities.
"""
from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

ANALYZER_VERSION = 6   # 2: scene score label; 3: noise only in ≥ 1 s pauses, shake severity from the strongest window; 4: exact 2 s shake windows, "too short"; 5: planning series for Auto Edit (M5); 6: energy-based sound ranges kept beside Silero speech (M6 S3 ducking)

# ── thresholds ─────────────────────────────────────────────────────────────
SCENE_SCORE = 10.0            # scdet score (0–100) that makes a frame a cut candidate
SCENE_MIN_GAP_S = 0.5
CUT_RESPONSE = 0.5            # phase-correlation response below this across the candidate confirms a cut
BLACK_PIX_TH, BLACK_MIN_S, BLACK_MAJOR_S = 0.10, 0.5, 3.0
# −50 dB: −40 dB marked camera noise as frozen; at −50 to −60 dB an encoded
# freeze is reported up to ~0.65 s late (the encoder keeps refining the held frame).
FREEZE_NOISE_DB, FREEZE_MIN_S = -50, 2.0
DEAD_AIR_MIN_S = 2.0
SILENCE_DB, SILENCE_MIN_S = -30, 0.5
LONG_SILENCE_S, EDGE_SILENCE_S = 2.0, 1.0
QUIET_MINOR_LUFS, QUIET_MAJOR_LUFS, LOUD_MINOR_LUFS = -24.0, -30.0, -9.0
TRUE_PEAK_MINOR = -1.0
LRA_MINOR = 15.0
LEVEL_BLOCK_S, LEVEL_JUMP_DB = 3.0, 10.0
NOISE_MINOR_DB, NOISE_MAJOR_DB = -50.0, -40.0
SNR_MINOR_DB, SNR_MAJOR_DB = 20.0, 10.0
DIGITAL_SILENCE_DB = -90.0
CLIP_LEVEL = 10 ** (-0.1 / 20)          # −0.1 dBFS
CLIP_MINOR, CLIP_MAJOR = 1e-4, 1e-3     # share of samples
CLIP_WINDOW_MIN = 3                     # clipped samples in a 100 ms window to mark it
LETTERBOX_MIN = 0.03                    # bar size per side, share of the frame
SHAKE_MINOR, SHAKE_MAJOR = 0.3, 1.0     # % of the frame width (RMS)
SHAKE_WINDOW_S = 2.0
# A 2 s window's shake is trusted only when its frames match well (median
# phase-correlation response ≥ this). Calibration clips: every window ≥ 0.96.
# The real clip (handheld, mostly moving sea water): windows at 0.44–0.76 gave
# 1.3–6.5% "shake" that is not visible in the picture; steady windows 0.83–0.85.
SHAKE_MIN_MATCH = 0.8
SHAKE_MIN_RELIABLE = 0.5      # below this share of trusted windows: "not measured reliably"
SHAKE_FPS, SHAKE_W = 10, 160
RMS_WINDOW_S = 0.05
NOISE_PAUSE_MIN_S = 1.0       # the noise floor is measured only in continuous pauses at least this long
PCM_RATE = 16000
MAX_RANGES = 2000

SEVERITY_ORDER = {"major": 0, "minor": 1, "info": 2, "good": 3}

Range = Tuple[float, float]


@dataclass
class Finding:
    id: str
    category: str                 # picture | sound | speech | scenes | format
    severity: str                 # good | info | minor | major
    title: str
    detail: str
    ranges: List[Range] = field(default_factory=list)
    metric: dict = field(default_factory=dict)        # {value, threshold, unit, compare}
    confidence: float = 1.0

    def to_json(self) -> dict:
        return {"id": self.id, "category": self.category, "severity": self.severity,
                "title": self.title, "detail": self.detail,
                "ranges": [[round(s, 3), round(e, 3)] for s, e in self.ranges[:MAX_RANGES]],
                "range_count": len(self.ranges),
                "metric": self.metric, "confidence": round(float(self.confidence), 2)}


def heuristic_confidence(value: float, threshold: float, span: float) -> float:
    """0.5 at the threshold, rising to 0.95 once `value` is `span` past it.
    A heuristic, not a calibrated probability."""
    if span <= 0:
        return 0.9
    return round(min(0.95, max(0.5, 0.5 + 0.45 * abs(value - threshold) / span)), 2)


# ── range helpers ──────────────────────────────────────────────────────────

def merge(ranges: Sequence[Range], gap: float = 0.0) -> List[Range]:
    out: List[List[float]] = []
    for s, e in sorted(ranges):
        if out and s <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(a, b) for a, b in out]


def subtract(a: Sequence[Range], b: Sequence[Range]) -> List[Range]:
    out: List[Range] = []
    b = merge(b)
    for s, e in a:
        cur = s
        for bs, be in b:
            if be <= cur or bs >= e:
                continue
            if bs > cur:
                out.append((cur, bs))
            cur = max(cur, be)
        if cur < e:
            out.append((cur, e))
    return out


def intersect(a: Sequence[Range], b: Sequence[Range]) -> List[Range]:
    out: List[Range] = []
    for s, e in merge(a):
        for bs, be in merge(b):
            lo, hi = max(s, bs), min(e, be)
            if hi > lo:
                out.append((lo, hi))
    return merge(out)


def total(ranges: Sequence[Range]) -> float:
    return sum(e - s for s, e in ranges)


# ── FFmpeg log parsers (pure) ──────────────────────────────────────────────

_NUM = r"(-?[\d.]+(?:e-?\d+)?)"


def parse_scene_scores(log) -> List[Tuple[float, float]]:
    """(time, score) for every frame, from `metadata=mode=print` after scdet.
    `log` is the text or an iterable of lines."""
    out: List[Tuple[float, float]] = []
    t: Optional[float] = None
    for line in (log.splitlines() if isinstance(log, str) else log):
        m = re.search(r"pts_time:" + _NUM, line)
        if m:
            t = float(m.group(1))
            continue
        m = re.search(r"lavfi\.scd\.score=" + _NUM, line)
        if m and t is not None:
            out.append((t, float(m.group(1))))
            t = None
    return out


def scene_cuts(scores: List[Tuple[float, float]], threshold: float = SCENE_SCORE,
               min_gap: float = SCENE_MIN_GAP_S) -> List[Tuple[float, float]]:
    """Cuts (time, score): frames scoring ≥ threshold, keeping the strongest
    within `min_gap` (a cut can spread over two frames)."""
    cuts: List[Tuple[float, float]] = []
    for t, s in scores:
        if t <= 0 or s < threshold:
            continue
        if cuts and t - cuts[-1][0] < min_gap:
            if s > cuts[-1][1]:
                cuts[-1] = (t, s)
            continue
        cuts.append((t, s))
    return cuts


def confirm_cuts(cands: List[Tuple[float, float]], responses: Sequence[float],
                 fps: int = SHAKE_FPS) -> List[Tuple[float, float]]:
    """Keep the candidates where the picture really stops matching: the
    phase-correlation response of the sampled frame pairs around the candidate
    drops below CUT_RESPONSE. Camera shake raises scdet scores (up to 15 in
    calibration) but the shaken frames still match (response ≥ 0.92); across
    real cuts the response was ≤ 0.09. Without samples, the score alone decides."""
    if not responses:
        return list(cands)
    out = []
    n = len(responses)
    for t, sc in cands:
        j = int(math.ceil(t * fps)) - 1            # the pair (j, j+1) straddles t
        near = [responses[k] for k in (j - 1, j, j + 1) if 0 <= k < n]
        if not near or min(near) < CUT_RESPONSE:
            out.append((t, sc))
    return out


def read_picture_log(path: Path) -> Tuple[List[Tuple[float, float]], float, int, str]:
    """Stream the picture pass log once: per-frame scene scores are parsed as
    they are read and only the frames that can be cut candidates (score ≥
    SCENE_SCORE) are kept. Returns (those scores, the highest score, frames
    scored, the rest of the log for the black/freeze/crop parsers). Memory
    does not grow with the per-frame metadata print (~70 MB of log at 4 h)."""
    keep: List[Tuple[float, float]] = []
    top, frames = 0.0, 0
    rest: List[str] = []
    t: Optional[float] = None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "pts_time:" in line and "Parsed_metadata" in line:
                m = re.search(r"pts_time:" + _NUM, line)
                t = float(m.group(1)) if m else None
                continue
            if "lavfi.scd.score=" in line:
                m = re.search(r"lavfi\.scd\.score=" + _NUM, line)
                if m and t is not None:
                    sc = float(m.group(1))
                    frames += 1
                    top = max(top, sc)
                    if sc >= SCENE_SCORE:
                        keep.append((t, sc))
                t = None
                continue
            rest.append(line)
    return keep, top, frames, "".join(rest)


def parse_black(log: str) -> List[Range]:
    return [(float(a), float(b)) for a, b in
            re.findall(r"black_start:" + _NUM + r"\s+black_end:" + _NUM, log)]


def parse_freeze(log: str, duration_s: float) -> List[Range]:
    starts = [float(x) for x in re.findall(r"freeze_start:\s*" + _NUM, log)]
    ends = [float(x) for x in re.findall(r"freeze_end:\s*" + _NUM, log)]
    return [(s, ends[i] if i < len(ends) else duration_s) for i, s in enumerate(starts)]


def parse_silence(log: str, duration_s: float) -> List[Range]:
    """Silent ranges, with the rules of the existing detect_silence: negative
    starts clamp to 0, a silence still open at the end runs to the end."""
    starts = [float(x) for x in re.findall(r"silence_start:\s*" + _NUM, log)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*" + _NUM, log)]
    out = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else duration_s
        s, e = max(0.0, s), min(duration_s, e)
        if e > s:
            out.append((s, e))
    return out


def parse_ebur128(log: str) -> dict:
    """Integrated loudness, loudness range and true peak from the summary."""
    tail = log[log.rfind("Summary:"):] if "Summary:" in log else ""

    def grab(label):
        m = re.search(label + r":\s*(-?inf|-?[\d.]+)", tail)
        if not m:
            return None
        v = m.group(1)
        return None if "inf" in v else float(v)
    i = grab(r"\bI")
    return {"integrated_lufs": None if i is None or i <= -70 else i,
            "lra_lu": grab("LRA"), "true_peak_dbtp": grab("Peak")}


def parse_crop(log: str, width: int, height: int,
               black: Sequence[Range] = ()) -> Optional[dict]:
    """Median non-black box from cropdetect; None if no usable frames."""
    boxes = []
    for m in re.finditer(r"x1:(\d+) x2:(\d+) y1:(\d+) y2:(\d+).*?t:" + _NUM, log):
        x1, x2, y1, y2, t = int(m[1]), int(m[2]), int(m[3]), int(m[4]), float(m[5])
        if x2 <= x1 or y2 <= y1:
            continue                       # an all-black frame
        if any(s <= t <= e for s, e in black):
            continue
        boxes.append((x1, x2, y1, y2))
    if not boxes:
        return None
    a = np.array(boxes)
    x1, x2, y1, y2 = (int(np.median(a[:, k])) for k in range(4))
    return {"top": y1 / height, "bottom": (height - 1 - y2) / height,
            "left": x1 / width, "right": (width - 1 - x2) / width,
            "box": [x1, y1, x2 - x1 + 1, y2 - y1 + 1], "frames": len(boxes)}


# ── streaming meters ───────────────────────────────────────────────────────

class ShakeMeter:
    """Frame-to-frame translation by phase correlation on small grey frames."""

    def __init__(self, w: int, h: int, fps: int = SHAKE_FPS):
        import cv2
        self.cv2 = cv2
        self.w, self.h, self.fps = w, h, fps
        self.window = cv2.createHanningWindow((w, h), cv2.CV_32F)
        self.prev = None
        self.dx: List[float] = []
        self.dy: List[float] = []
        self.unreliable = 0
        self.resp: List[float] = []
        self._rest = b""

    def feed(self, data: bytes) -> None:
        size = self.w * self.h
        data = self._rest + data
        whole = len(data) // size
        self._rest = data[whole * size:]
        for k in range(whole):
            f = np.frombuffer(data, np.uint8, size, k * size).reshape(self.h, self.w).astype(np.float32)
            if self.prev is not None:
                (sx, sy), resp = self.cv2.phaseCorrelate(self.prev, f, self.window)
                self.resp.append(float(resp))
                if resp < 0.05 or abs(sx) > self.w / 4 or abs(sy) > self.h / 4 or f.std() < 2:
                    sx = sy = 0.0                # flat picture or a cut: no usable motion
                    self.unreliable += 1
                self.dx.append(sx)
                self.dy.append(sy)
            self.prev = f

    def result(self, cut_times: Sequence[float] = ()) -> dict:
        n = len(self.dx)
        win = int(round(SHAKE_WINDOW_S * self.fps))
        if n < win:                               # not one full 2 s window of motion samples
            return {"rms_pct": None, "rms_all_pct": None, "windows": [], "frames": n, "window_s": SHAKE_WINDOW_S,
                    "too_short": True, "measured_s": n / self.fps, "reliable_share": 0.0,
                    "match_median": None, "unreliable_share": self.unreliable / n if n else 0.0}
        dx, dy = np.array(self.dx), np.array(self.dy)
        for t in cut_times:                       # motion across a cut is not camera motion
            i = int(round(t * self.fps)) - 1
            for j in (i - 1, i, i + 1):
                if 0 <= j < n:
                    dx[j] = dy[j] = 0.0
        tx, ty = np.cumsum(dx), np.cumsum(dy)
        k = self.fps + 1 if self.fps % 2 == 0 else self.fps   # odd, ≈1 s
        kernel = np.ones(k) / k
        pad = k // 2

        def smooth(v):
            vp = np.pad(v, pad, mode="reflect", reflect_type="odd")   # keeps a steady pan straight at the ends
            return np.convolve(vp, kernel, mode="valid")
        jx, jy = tx - smooth(tx), ty - smooth(ty)
        mag = np.sqrt(jx ** 2 + jy ** 2) / self.w * 100      # % of the frame width
        resp = np.array(self.resp[:n]) if len(self.resp) >= n else np.ones(n)
        # Every window is exactly SHAKE_WINDOW_S. A shorter tail is covered by
        # one more window aligned to the end (overlapping the previous one), so
        # shake near the end is measured at the same window size.
        starts = list(range(0, n - win + 1, win))
        if starts[-1] + win < n:
            starts.append(n - win)
        windows = []
        trusted_frames = np.zeros(n, dtype=bool)
        for s in starts:
            seg = mag[s:s + win]
            match = float(np.median(resp[s:s + win]))
            windows.append(((s + 1) / self.fps, (s + 1 + win) / self.fps, float(np.sqrt(np.mean(seg ** 2))), match))
            if match >= SHAKE_MIN_MATCH:
                trusted_frames[s:s + win] = True
        trusted = sum(1 for w in windows if w[3] >= SHAKE_MIN_MATCH)
        rms = float(np.sqrt(np.mean(mag[trusted_frames] ** 2))) if trusted else None   # each frame once
        return {"rms_pct": rms, "rms_all_pct": float(np.sqrt(np.mean(mag ** 2))), "windows": windows,
                "frames": n, "window_s": SHAKE_WINDOW_S, "too_short": False,
                "reliable_share": trusted / len(windows), "match_median": float(np.median(resp)),
                "unreliable_share": self.unreliable / n}


class ClipMeter:
    """Counts samples at ≥ −0.1 dBFS, overall and per 100 ms window."""

    def __init__(self, rate: int, channels: int):
        self.rate, self.ch = rate, channels
        self.win = max(1, rate // 10)
        self.samples = 0
        self.clipped = 0
        self.peak = 0.0
        self.windows: List[int] = []             # clipped samples per 100 ms
        self._rest = b""                         # bytes of an unfinished frame
        self._frames = np.zeros(0, dtype=np.int64)

    def feed(self, data: bytes) -> None:
        data = self._rest + data
        frame = 4 * self.ch
        usable = len(data) - len(data) % frame
        self._rest = data[usable:]
        x = np.abs(np.frombuffer(data, dtype="<f4", count=usable // 4))
        if not len(x):
            return
        self.samples += len(x)
        hit = x >= CLIP_LEVEL
        self.clipped += int(hit.sum())
        self.peak = max(self.peak, float(x.max()))
        frames = hit.reshape(-1, self.ch).sum(axis=1)
        # per window, carried across chunks
        self._frames = np.concatenate([self._frames, frames])
        full = len(self._frames) - len(self._frames) % self.win
        if full:
            self.windows.extend(self._frames[:full].reshape(-1, self.win).sum(axis=1).tolist())
            self._frames = self._frames[full:]

    def result(self) -> dict:
        rest = self._frames
        if len(rest):
            self.windows.append(int(rest.sum()))
            self._frames = np.zeros(0, dtype=np.int64)
        step = self.win / self.rate
        ranges = merge([(i * step, (i + 1) * step) for i, c in enumerate(self.windows) if c >= CLIP_WINDOW_MIN], gap=0.2)
        return {"share": self.clipped / self.samples if self.samples else 0.0, "clipped": self.clipped,
                "samples": self.samples, "peak_dbfs": 20 * math.log10(self.peak) if self.peak > 0 else None,
                "ranges": ranges}


PCM_BLOCK_WINDOWS = 1200        # 60 s of audio per block: memory stays flat with length


def rms_windows(pcm: np.ndarray, rate: int = PCM_RATE) -> np.ndarray:
    """RMS level (dBFS) of each 50 ms window of int16 mono audio. Works in
    blocks, so a memory-mapped 4-hour file is never converted all at once."""
    n = int(rate * RMS_WINDOW_S)
    k = len(pcm) // n
    if k == 0:
        return np.zeros(0)
    out = np.empty(k, dtype=np.float64)
    for b in range(0, k, PCM_BLOCK_WINDOWS):
        e = min(k, b + PCM_BLOCK_WINDOWS)
        x = np.asarray(pcm[b * n:e * n], dtype=np.float32).reshape(e - b, n) / 32768.0
        rms = np.sqrt(np.mean(np.square(x, dtype=np.float64), axis=1))
        out[b:e] = rms
    with np.errstate(divide="ignore"):
        return np.maximum(20 * np.log10(np.maximum(out, 1e-12)), -120.0)


def open_pcm(path: Path) -> np.ndarray:
    """The 16 kHz int16 PCM file, memory-mapped (read on demand, not loaded)."""
    if Path(path).stat().st_size < 2:
        return np.zeros(0, dtype="<i2")
    return np.memmap(path, dtype="<i2", mode="r")


def level_per_second(db: np.ndarray) -> List[int]:
    """Per-second level (dBFS, whole dB, floored at −90) from the 50 ms
    windows: the power mean of each second's windows (M5 short-form scoring)."""
    k = int(round(1 / RMS_WINDOW_S))
    n = len(db) // k + (1 if len(db) % k else 0)
    out = []
    for i in range(n):
        seg = db[i * k:(i + 1) * k]
        p = float(np.mean(np.power(10.0, seg / 10.0))) if len(seg) else 0.0
        out.append(int(round(max(-90.0, 10 * math.log10(p)))) if p > 0 else -90)
    return out


def planning_data(m: dict) -> dict:
    """Uncapped, compact measurements for Auto Edit planning (M5): findings
    keep at most MAX_RANGES ranges for display, planning needs all of them.
    Times in seconds (3 decimals)."""
    def rr(rs):
        return [[round(a, 3), round(b, 3)] for a, b in rs]
    out: dict = {"duration_s": m["duration_s"]}
    pic, snd = m.get("picture"), m.get("sound")
    if pic:
        out["picture"] = {"black": rr(pic["black"]), "frozen": rr(pic["frozen"]),
                          "cuts": [[round(t, 3), round(sc, 1)] for t, sc in pic["scenes"]]}
    if snd:
        out["sound"] = {"silences": rr(snd["silence"]), "silence_db": SILENCE_DB, "silence_min_s": SILENCE_MIN_S,
                        "active": rr(snd["levels_stats"]["active_ranges"]),
                        # energy-based sound ranges, also when Silero gave `active` (M6 §6.3 step 5:
                        # ducking falls back to sound ranges for every clip when any lacks Silero)
                        "energy_active": rr(snd["energy_active"]),
                        "active_engine": snd["speech_engine"], "level_1s": snd["level_1s"],
                        # measured in pauses (None when there are none): the denoise noise floor (M6 §6.4)
                        "noise_floor_db": (None if snd["levels_stats"].get("noise_floor_db") is None
                                           else round(snd["levels_stats"]["noise_floor_db"], 1))}
    return out


def ranges_to_mask(ranges: Sequence[Range], n: int, step: float) -> np.ndarray:
    m = np.zeros(n, dtype=bool)
    for s, e in ranges:
        m[int(s / step):int(math.ceil(e / step))] = True
    return m


def mask_to_ranges(mask: np.ndarray, step: float, min_len: float = 0.0, gap: float = 0.0) -> List[Range]:
    out = []
    i, n = 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            out.append((i * step, j * step))
            i = j
        else:
            i += 1
    out = merge(out, gap)
    return [r for r in out if r[1] - r[0] >= min_len]


def long_runs(mask: np.ndarray, min_windows: int) -> np.ndarray:
    """Only the runs of consecutive True windows that are at least
    `min_windows` long (shorter runs are cleared)."""
    out = np.zeros(len(mask), dtype=bool)
    if not len(mask) or min_windows <= 0:
        return mask.copy() if min_windows <= 0 else out
    m = np.concatenate([[False], mask.astype(bool), [False]])
    d = np.diff(m.astype(np.int8))
    starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    for a, b in zip(starts, ends):
        if b - a >= min_windows:
            out[a:b] = True
    return out


def energy_activity(db: np.ndarray) -> np.ndarray:
    """Sound vs. quiet from the level alone (no speech model). The threshold
    sits halfway between the quiet and loud levels of this file (10th and 90th
    percentiles), at most 15 dB above the quiet level and never below −55 dBFS.
    A steady signal (under 6 dB between them) is all sound if above −55 dBFS."""
    live = db > DIGITAL_SILENCE_DB
    if not live.any():
        return np.zeros(len(db), dtype=bool)
    p10, p90 = np.percentile(db[live], [10, 90])
    if p90 - p10 < 6.0:
        active = db > -55.0
    else:
        active = db > max(-55.0, p10 + min(15.0, (p90 - p10) / 2))
    # bridge sub-0.3 s dips so words are not split into fragments
    return ranges_to_mask(mask_to_ranges(active, RMS_WINDOW_S, gap=0.3), len(db), RMS_WINDOW_S)


def sound_level_stats(db: np.ndarray, speech: Optional[List[Range]]) -> dict:
    """Noise floor, SNR, and the sound (or speech) ranges.
    `speech` = VAD ranges, or None to use energy-based sound activity.
    The noise floor is only measured in real pauses: continuous runs of at
    least NOISE_PAUSE_MIN_S of non-speech, non-digital-silence windows (many
    short gaps between words do not add up to a pause), and only when at least
    5% of the file is sound or speech to compare it with; otherwise it is
    reported as not measured."""
    n = len(db)
    if n == 0:
        return {"noise_floor_db": None, "signal_db": None, "snr_db": None, "active_ranges": [],
                "active_share": 0.0, "noise_from": "no audio", "noise_pauses": 0, "noise_pause_s": 0.0}
    live = db > DIGITAL_SILENCE_DB
    active = ranges_to_mask(speech, n, RMS_WINDOW_S) if speech is not None else energy_activity(db)
    quiet = (~active) & live
    pauses = long_runs(quiet, int(round(NOISE_PAUSE_MIN_S / RMS_WINDOW_S)))
    pause_ranges = mask_to_ranges(pauses, RMS_WINDOW_S)
    noise, noise_from = None, "pauses"
    if active.mean() < 0.05:
        noise_from = "not measured: no speech found" if speech is not None else "not measured: no sound"
    elif pauses.any():
        noise = float(np.percentile(db[pauses], 10))
    elif (~active).any() and not quiet.any():
        noise_from = "digital silence"
    else:
        noise_from = f"not measured: no pause of {NOISE_PAUSE_MIN_S:g} s or longer"
    sig = None
    if active.any():
        p = np.mean(10 ** (db[active] / 10))
        sig = 10 * math.log10(p) if p > 0 else None
    snr = (sig - noise) if sig is not None and noise is not None else None
    return {"noise_floor_db": noise, "signal_db": sig, "snr_db": snr, "noise_from": noise_from,
            "active_ranges": mask_to_ranges(active, RMS_WINDOW_S, min_len=0.25),
            "active_share": float(active.mean()),
            "noise_pauses": len(pause_ranges) if noise is not None else 0,
            "noise_pause_s": round(total(pause_ranges), 2) if noise is not None else 0.0}


def level_jumps(db: np.ndarray, active_ranges: List[Range]) -> dict:
    """3 s blocks of sound whose level differs from the median block by more
    than LEVEL_JUMP_DB (a much quieter or louder part)."""
    n = len(db)
    per = int(LEVEL_BLOCK_S / RMS_WINDOW_S)
    act = ranges_to_mask(active_ranges, n, RMS_WINDOW_S)
    blocks = []
    for s in range(0, n - per + 1, per):
        a = act[s:s + per]
        if a.mean() < 0.5:
            continue
        p = np.mean(10 ** (db[s:s + per][a] / 10))
        blocks.append((s * RMS_WINDOW_S, (s + per) * RMS_WINDOW_S, 10 * math.log10(p)))
    if len(blocks) < 3:
        return {"median_db": None, "quiet": [], "loud": [], "max_dev_db": 0.0}
    med = float(np.median([b[2] for b in blocks]))
    quiet = merge([(s, e) for s, e, l in blocks if l < med - LEVEL_JUMP_DB])
    loud = merge([(s, e) for s, e, l in blocks if l > med + LEVEL_JUMP_DB])
    return {"median_db": med, "quiet": quiet, "loud": loud,
            "max_dev_db": float(max(abs(b[2] - med) for b in blocks))}


# ── findings (pure: measurements in, findings out) ─────────────────────────

def _fmt_ranges(rs: Sequence[Range], n: int = 3) -> str:
    def ts(t):
        m, s = divmod(t, 60)
        return f"{int(m)}:{s:04.1f}"
    shown = ", ".join(f"{ts(s)}–{ts(e)}" for s, e in rs[:n])
    return shown + (f" and {len(rs) - n} more" if len(rs) > n else "")


def findings_for(m: dict) -> List[Finding]:
    """`m` is the measurement dict built by analyze(); see there for keys."""
    out: List[Finding] = []
    dur = m["duration_s"]
    pic, snd = m.get("picture"), m.get("sound")

    if pic:
        cuts = pic["scenes"]
        out.append(Finding(
            "scenes", "scenes", "info",
            f"{len(cuts)} scene change{'s' if len(cuts) != 1 else ''}" if cuts else "No scene changes",
            "Cuts where the picture changes abruptly (scene-change score). Scene markers can be added in Auto Edit (M5)."
            + (f" {pic['scene_candidates'] - len(cuts)} high-scoring moment"
               f"{'s were' if pic['scene_candidates'] - len(cuts) != 1 else ' was'} camera or subject motion, not a cut."
               if pic.get("scene_candidates", 0) > len(cuts) else ""),
            [(t, t) for t, _ in cuts], {"value": round(float(pic.get("scene_score_max", 0.0)), 1),
                                         "threshold": SCENE_SCORE, "unit": "highest scene-change score",
                                         "compare": ">="},
            0.8))
        black = [r for r in pic["black"] if r[1] - r[0] >= BLACK_MIN_S]
        if black:
            longest = max(e - s for s, e in black)
            sev = "major" if longest >= BLACK_MAJOR_S else "minor"
            out.append(Finding(
                "black", "picture", sev, "Black picture",
                f"{len(black)} black section{'s' if len(black) > 1 else ''} ({total(black):.1f} s): {_fmt_ranges(black)}.",
                black, {"value": round(longest, 2), "threshold": BLACK_MIN_S, "unit": "s (longest)", "compare": ">="},
                heuristic_confidence(longest, BLACK_MIN_S, 2.5)))
        frozen = [r for r in pic["frozen"] if r[1] - r[0] >= FREEZE_MIN_S]
        if frozen:
            longest = max(e - s for s, e in frozen)
            out.append(Finding(
                "frozen", "picture", "minor", "Picture does not change",
                f"{len(frozen)} section{'s' if len(frozen) > 1 else ''} where the picture is identical for at least "
                f"{FREEZE_MIN_S:.0f} s ({total(frozen):.1f} s): {_fmt_ranges(frozen)}. "
                "A frozen camera, or a static screen or slide.",
                frozen, {"value": round(longest, 2), "threshold": FREEZE_MIN_S, "unit": "s (longest)", "compare": ">="},
                heuristic_confidence(longest, FREEZE_MIN_S, 4.0)))
        lb = pic.get("letterbox")
        if lb:
            tb = min(lb["top"], lb["bottom"])
            lr = min(lb["left"], lb["right"])
            if tb >= LETTERBOX_MIN or lr >= LETTERBOX_MIN:
                kind = "top and bottom (letterbox)" if tb >= lr else "left and right (pillarbox)"
                v = max(tb, lr)
                out.append(Finding(
                    "letterbox", "picture", "minor", f"Black bars {kind}",
                    f"About {v * 100:.0f}% of the frame on each side is black. Cropping them matters when reframing.",
                    [(0.0, dur)], {"value": round(v * 100, 1), "threshold": LETTERBOX_MIN * 100, "unit": "% per side",
                                   "compare": ">="},
                    heuristic_confidence(v, LETTERBOX_MIN, 0.08)))
        sh = pic.get("shake") or {}
        if not sh.get("windows"):
            # no complete 2 s window: say so, never imply that shake was checked
            got = sh.get("measured_s", 0.0) or 0.0
            out.append(Finding(
                "shake_unmeasured", "picture", "info", "Camera shake not measured: clip is too short",
                f"Shake is measured over {SHAKE_WINDOW_S:g} s windows of frame-to-frame motion; this clip has "
                f"{got:.1f} s of it. Check the footage by eye.",
                [], {"value": round(got, 2), "threshold": SHAKE_WINDOW_S, "unit": "s of motion measured",
                     "compare": "<"}, 0.9))
        elif sh.get("reliable_share", 1.0) < SHAKE_MIN_RELIABLE:
            out.append(Finding(
                "shake_unmeasured", "picture", "info", "Camera shake not measured reliably",
                f"The picture changes too much between frames (for example water, crowds or fast movement) to "
                f"separate camera motion from movement in the scene: frames matched well in only "
                f"{sh['reliable_share'] * 100:.0f}% of the file (median match {sh['match_median']:.2f}). "
                "Check the footage by eye.",
                [], {"value": round(sh["match_median"], 2), "threshold": SHAKE_MIN_MATCH,
                     "unit": "median frame match", "compare": "<"}, 0.7))
        elif sh.get("rms_pct") is not None:
            # Severity comes from the strongest trusted 2 s window, so a short
            # violent shake is not diluted by a long steady recording; the
            # overall RMS (trusted windows only) is kept as context.
            v = sh["rms_pct"]
            good = [w for w in sh["windows"] if w[3] >= SHAKE_MIN_MATCH]
            worst_w = max(good, key=lambda w: w[2]) if good else None
            worst = worst_w[2] if worst_w else v
            shaky = merge([(w[0], w[1]) for w in good if w[2] >= SHAKE_MINOR])
            severe = merge([(w[0], w[1]) for w in good if w[2] >= SHAKE_MAJOR])
            if worst >= SHAKE_MINOR:
                sev = "major" if worst >= SHAKE_MAJOR else "minor"
                where = f" at {_fmt_ranges([(worst_w[0], worst_w[1])], 1)}" if worst_w else ""
                detail = (f"Strongest 2 s window: {worst:.2f}% of the frame width (RMS){where}; "
                          f"{v:.2f}% over the whole file. Shaky (≥ {SHAKE_MINOR:g}%) for {total(shaky):.0f} s"
                          + (f", strongly (≥ {SHAKE_MAJOR:g}%) for {total(severe):.0f} s" if severe else "")
                          + f": {_fmt_ranges(shaky)}.")
                out.append(Finding(
                    "shake", "picture", sev, "Camera shake", detail, shaky or [(0.0, dur)],
                    {"value": round(worst, 3), "threshold": SHAKE_MINOR,
                     "unit": "% of width (RMS, strongest 2 s window)", "compare": ">=",
                     "major_threshold": SHAKE_MAJOR, "overall_pct": round(v, 3),
                     "shaky_s": round(total(shaky), 1), "severe_s": round(total(severe), 1)},
                    heuristic_confidence(worst, SHAKE_MINOR, 1.0)))

    if snd:
        sil = snd["silence"]
        if sil:
            longs = [r for r in sil if r[1] - r[0] >= LONG_SILENCE_S]
            edge = [r for r in sil if (r[0] <= 0.05 or r[1] >= dur - 0.05) and r[1] - r[0] >= EDGE_SILENCE_S]
            flagged = merge(longs + edge)
            out.append(Finding(
                "silence", "sound", "minor" if flagged else "info",
                f"{len(flagged)} long silence{'s' if len(flagged) != 1 else ''}" if flagged else
                f"{len(sil)} short pause{'s' if len(sil) != 1 else ''}",
                (f"Silent (below {SILENCE_DB} dB) for {total(sil):.1f} s in {len(sil)} part"
                 f"{'s' if len(sil) != 1 else ''} of at least {SILENCE_MIN_S} s. "
                 + (f"Long or at the start/end: {_fmt_ranges(flagged)}." if flagged else "None is long.")),
                sil, {"value": round(max(e - s for s, e in sil), 2), "threshold": LONG_SILENCE_S,
                      "unit": "s (longest)", "compare": ">="},
                0.9 if flagged else 0.7))
        lo = snd["loudness"]
        I, tp, lra = lo.get("integrated_lufs"), lo.get("true_peak_dbtp"), lo.get("lra_lu")
        if I is None:
            out.append(Finding("loudness", "sound", "major", "No measurable sound",
                               "The sound track is silent (below the loudness gate).", [(0.0, dur)],
                               {"value": None, "threshold": -70, "unit": "LUFS", "compare": ">"}, 0.95))
        else:
            if I < QUIET_MINOR_LUFS:
                sev = "major" if I < QUIET_MAJOR_LUFS else "minor"
                out.append(Finding("too_quiet", "sound", sev, "Sound is quiet",
                                   f"Integrated loudness {I:.1f} LUFS (online video is usually about −14 to −16).",
                                   [(0.0, dur)], {"value": I, "threshold": QUIET_MINOR_LUFS, "unit": "LUFS", "compare": "<"},
                                   heuristic_confidence(I, QUIET_MINOR_LUFS, 8)))
            elif I > LOUD_MINOR_LUFS:
                out.append(Finding("too_loud", "sound", "minor", "Sound is very loud",
                                   f"Integrated loudness {I:.1f} LUFS.", [(0.0, dur)],
                                   {"value": I, "threshold": LOUD_MINOR_LUFS, "unit": "LUFS", "compare": ">"},
                                   heuristic_confidence(I, LOUD_MINOR_LUFS, 4)))
            if tp is not None and tp > TRUE_PEAK_MINOR:
                out.append(Finding("true_peak", "sound", "minor", "Peaks close to full scale",
                                   f"True peak {tp:.1f} dBTP; peaks above {TRUE_PEAK_MINOR:.0f} dBTP can distort after encoding.",
                                   [(0.0, dur)], {"value": tp, "threshold": TRUE_PEAK_MINOR, "unit": "dBTP", "compare": ">"},
                                   heuristic_confidence(tp, TRUE_PEAK_MINOR, 2)))
            if lra is not None and lra > LRA_MINOR:
                out.append(Finding("loudness_range", "sound", "minor", "Large loudness range",
                                   f"Loudness range {lra:.1f} LU: quiet and loud parts differ a lot.", [(0.0, dur)],
                                   {"value": lra, "threshold": LRA_MINOR, "unit": "LU", "compare": ">"},
                                   heuristic_confidence(lra, LRA_MINOR, 8)))
        lj = snd.get("levels") or {}
        jumps = merge(list(lj.get("quiet", [])) + list(lj.get("loud", [])))
        if jumps:
            out.append(Finding("level_jumps", "sound", "minor", "Level changes",
                               f"Parts are more than {LEVEL_JUMP_DB:.0f} dB quieter or louder than the rest: {_fmt_ranges(jumps)}.",
                               jumps, {"value": round(lj["max_dev_db"], 1), "threshold": LEVEL_JUMP_DB,
                                       "unit": "dB from the median", "compare": ">"},
                               heuristic_confidence(lj["max_dev_db"], LEVEL_JUMP_DB, 10)))
        st = snd["levels_stats"]
        nf, snr = st.get("noise_floor_db"), st.get("snr_db")
        basis = "speech" if snd["speech_engine"] != "energy" else "sound (energy-based)"
        bad_noise = nf is not None and nf > NOISE_MINOR_DB
        bad_snr = snr is not None and snr < SNR_MINOR_DB
        if bad_noise or bad_snr:
            sev = "major" if (nf is not None and nf > NOISE_MAJOR_DB) or (snr is not None and snr < SNR_MAJOR_DB) else "minor"
            where = (f"measured in {st['noise_pauses']} pause{'s' if st['noise_pauses'] != 1 else ''} of "
                     f"{NOISE_PAUSE_MIN_S:g} s or longer, {st['noise_pause_s']:.1f} s in all"
                     if st.get("noise_pauses") else f"measured in the {st['noise_from']}")
            detail = (f"Noise floor {nf:.1f} dBFS ({where})"
                      + (f"; {basis} is {snr:.1f} dB above it." if snr is not None else "."))
            out.append(Finding("noise", "sound", sev, "Background noise", detail, [(0.0, dur)],
                               {"value": round(nf, 1) if nf is not None else None, "threshold": NOISE_MINOR_DB,
                                "unit": "dBFS noise floor", "compare": ">",
                                "snr_db": round(snr, 1) if snr is not None else None, "snr_threshold": SNR_MINOR_DB},
                               max(heuristic_confidence(nf, NOISE_MINOR_DB, 10) if bad_noise else 0.5,
                                   heuristic_confidence(snr, SNR_MINOR_DB, 10) if bad_snr else 0.5)))
        cl = snd["clipping"]
        if cl["share"] >= CLIP_MINOR:
            sev = "major" if cl["share"] >= CLIP_MAJOR else "minor"
            out.append(Finding("clipping", "sound", sev, "Clipped sound",
                               f"{cl['share'] * 100:.3f}% of samples are at full scale (≥ −0.1 dBFS)"
                               + (f": {_fmt_ranges(cl['ranges'])}." if cl["ranges"] else "."),
                               cl["ranges"] or [(0.0, dur)],
                               {"value": round(cl["share"] * 100, 4), "threshold": CLIP_MINOR * 100, "unit": "% of samples",
                                "compare": ">="},
                               heuristic_confidence(cl["share"], CLIP_MINOR, CLIP_MAJOR)))
        act = st["active_ranges"]
        if snd["speech_engine"] == "energy":
            out.append(Finding("sound_activity", "speech", "info",
                               f"Sound in {st['active_share'] * 100:.0f}% of the file (energy-based)",
                               "Sound versus quiet from the signal level only. This is not speech detection: music, "
                               "noise and speech all count as sound. Install Silero VAD in the Model Center for speech detection.",
                               act, {"value": round(st["active_share"] * 100, 1), "threshold": None, "unit": "% sound",
                                     "compare": None}, 0.6))
        else:
            out.append(Finding("speech", "speech", "info",
                               f"Speech in {st['active_share'] * 100:.0f}% of the file",
                               f"Detected by {snd['speech_engine']} (a trained speech/non-speech model).",
                               act, {"value": round(st["active_share"] * 100, 1), "threshold": 0.5,
                                     "unit": "% speech", "compare": None}, 0.85))

    # Dead air: no change in the picture (or no picture) and silence together.
    if pic and snd:
        still = merge(list(pic["black"]) + list(pic["frozen"]))
        dead = [r for r in intersect(still, snd["silence"]) if r[1] - r[0] >= DEAD_AIR_MIN_S]
        if dead:
            longest = max(e - s for s, e in dead)
            out.append(Finding("dead_air", "picture", "major", "Dead air",
                               f"Nothing changes on screen and nothing is heard: {_fmt_ranges(dead)} ({total(dead):.1f} s).",
                               dead, {"value": round(longest, 2), "threshold": DEAD_AIR_MIN_S, "unit": "s (longest)",
                                      "compare": ">="},
                               heuristic_confidence(longest, DEAD_AIR_MIN_S, 3)))

    fmt = m.get("format") or {}
    v = fmt.get("video")
    if v:
        short = min(v.get("width") or 0, v.get("height") or 0)
        if short and short < 480:
            out.append(Finding("low_resolution", "format", "minor", "Low resolution",
                               f"{v['width']}×{v['height']}: soft on large screens.", [],
                               {"value": short, "threshold": 480, "unit": "px (short side)", "compare": "<"}, 0.9))
        if fmt.get("vfr"):
            out.append(Finding("vfr", "format", "info", "Variable frame rate",
                               f"{fmt['vfr_ratio'] * 100:.1f}% of frames have a different duration (measured). "
                               "Renders convert to the sequence's constant frame rate.", [],
                               {"value": round(fmt["vfr_ratio"] * 100, 2), "threshold": 2.0, "unit": "% of frames",
                                "compare": ">"}, 0.9))
        if v.get("hdr"):
            out.append(Finding("hdr", "format", "info", f"HDR source ({v['hdr']})",
                               "The preview copy is SDR, so colours in the editor can look different from the original.",
                               [], {"value": v["hdr"], "threshold": None, "unit": "", "compare": None}, 1.0))
    if m.get("has_video") and not m.get("has_audio"):
        out.append(Finding("no_audio", "format", "info", "No sound track", "This video has no audio.", [], {}, 1.0))

    issues = [f for f in out if f.severity in ("major", "minor")]
    if pic and not any(f.category == "picture" and f.severity in ("major", "minor") for f in issues):
        unmeasured = any(f.id == "shake_unmeasured" for f in out)
        out.append(Finding("picture_ok", "picture", "good", "Picture: nothing to fix",
                           "No black or frozen sections and no black bars were found; camera shake could not be checked."
                           if unmeasured else "No black, frozen or shaky sections and no black bars were found.",
                           [], {}, 0.8))
    if snd and not any(f.category == "sound" and f.severity in ("major", "minor") for f in issues):
        out.append(Finding("sound_ok", "sound", "good", "Sound: nothing to fix",
                           "Level, noise, clipping and silences are within the thresholds.", [], {}, 0.8))
    out.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.category))
    return out


# ── the job's work ─────────────────────────────────────────────────────────

def _even(v: float) -> int:
    return max(2, int(round(v / 2)) * 2)


def analyze(ctx, src: Path, proxy: Optional[Path], facts: dict, vfr_ratio: Optional[float]) -> dict:
    """Run both passes for one file and build the result. `ctx` is the job
    context (tracked FFmpeg, cancel, progress); `facts` = probe.describe(src)."""
    from . import probe, vad
    t0 = time.perf_counter()
    dur = float(facts["duration_s"] or 0)
    v, a = facts["video"], facts["audio"]
    timings: Dict[str, float] = {}
    measures: dict = {"duration_s": dur, "has_video": bool(v), "has_audio": bool(a)}
    tmp = Path(ctx.tmp_dir)
    span_v = (0.0, 55.0) if a else (0.0, 95.0)

    if v:
        vsrc = proxy if proxy is not None else src
        vf = probe.describe(vsrc)["video"] if proxy is not None else v
        W, H = vf.get("width") or 640, vf.get("height") or 360
        sw, sh = SHAKE_W, _even(SHAKE_W * H / W)
        meter = ShakeMeter(sw, sh)
        log = tmp / "picture.log"
        graph = (f"[0:v]split=5[s][b][f][c][m];"
                 f"[s]scdet=threshold={SCENE_SCORE},metadata=mode=print:key=lavfi.scd.score[o1];"
                 f"[b]blackdetect=d={BLACK_MIN_S}:pix_th={BLACK_PIX_TH}[o2];"
                 f"[f]freezedetect=n={FREEZE_NOISE_DB}dB:d={FREEZE_MIN_S}[o3];"
                 f"[c]fps=2,cropdetect=limit=24:round=2:reset=1[o4];"
                 f"[m]fps={SHAKE_FPS},scale={sw}:{sh}:flags=area,format=gray[o5]")
        args = [*ctx.thread_args(), "-i", str(vsrc), "-filter_complex", graph]
        for o in ("o1", "o2", "o3", "o4"):
            args += ["-map", f"[{o}]", "-f", "null", "-"]
        args += ["-map", "[o5]", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
        tv = time.perf_counter()
        ctx.ffmpeg_stream(args, chunk_bytes=sw * sh * 50, on_chunk=meter.feed,
                          total_bytes=int(dur * SHAKE_FPS + 1) * sw * sh, step="Analysing the picture",
                          progress_span=span_v, stderr_file=log)
        scores, score_max, frames_scored, text = read_picture_log(log)
        candidates = scene_cuts(scores)
        cuts = confirm_cuts(candidates, meter.resp)
        black = parse_black(text)
        frozen = subtract(parse_freeze(text, dur), merge(black))
        frozen = [r for r in frozen if r[1] - r[0] >= FREEZE_MIN_S]
        measures["picture"] = {
            "ran_on": "proxy" if proxy is not None else "original",
            "scenes": cuts, "black": black, "frozen": frozen,
            "letterbox": parse_crop(text, W, H, black),
            "shake": meter.result([t for t, _ in cuts]),
            "scene_score_max": score_max,
            "scene_candidates": len(candidates),
            "frames_scored": frames_scored,
        }
        timings["picture_s"] = round(time.perf_counter() - tv, 2)

    if a:
        ta = time.perf_counter()
        rate = int(a.get("sample_rate") or 48000)
        ch = max(1, min(8, int(a.get("channels") or 2)))
        clip = ClipMeter(rate, ch)
        pcm_path = tmp / "audio16k.raw"
        log = tmp / "sound.log"
        graph = (f"[0:a:0]asplit=3[x][y][z];"
                 f"[x]silencedetect=noise={SILENCE_DB}dB:d={SILENCE_MIN_S},ebur128=peak=true:framelog=verbose[o1];"
                 f"[y]aresample={PCM_RATE},aformat=sample_fmts=s16:channel_layouts=mono[o2];"
                 f"[z]aformat=sample_fmts=flt[o3]")
        args = [*ctx.thread_args(), "-i", str(src), "-filter_complex", graph,
                "-map", "[o1]", "-f", "null", "-",
                "-map", "[o2]", "-f", "s16le", str(pcm_path),
                "-map", "[o3]", "-ac", str(ch), "-f", "f32le", "pipe:1"]
        lo = span_v[1] if v else 0.0
        ctx.ffmpeg_stream(args, chunk_bytes=clip.win * ch * 4 * 10, on_chunk=clip.feed,
                          total_bytes=int(dur * rate * ch * 4), step="Analysing the sound",
                          progress_span=(lo, 90.0), stderr_file=log)
        text = log.read_text(encoding="utf-8", errors="replace")
        pcm = open_pcm(pcm_path)               # memory-mapped: read in blocks, never loaded whole
        db = rms_windows(pcm)
        timings["sound_s"] = round(time.perf_counter() - ta, 2)
        speech = None
        engine = "energy"
        if vad.available():
            tvad = time.perf_counter()
            ctx.progress(90, "Detecting speech")
            model = vad.Silero(vad.model_path())
            probs = model.probs(pcm, is_cancelled=ctx.cancelled,
                                on_progress=lambda p: ctx.progress(90 + 8 * p / 100))
            speech = vad.speech_ranges(probs, dur)
            engine = vad.ENGINE
            timings["speech_s"] = round(time.perf_counter() - tvad, 2)
        stats = sound_level_stats(db, speech)
        measures["sound"] = {
            "ran_on": "original",
            "silence": parse_silence(text, dur),
            "loudness": parse_ebur128(text),
            "clipping": clip.result(),
            "levels_stats": stats,
            "levels": level_jumps(db, stats["active_ranges"]),
            "speech_engine": engine,
            "level_1s": level_per_second(db),
            "energy_active": (stats["active_ranges"] if speech is None
                              else mask_to_ranges(energy_activity(db), RMS_WINDOW_S, min_len=0.25)),
        }
        mm = getattr(pcm, "_mmap", None)
        del pcm
        try:
            if mm is not None:
                mm.close()                     # Windows cannot delete a mapped file
            pcm_path.unlink()
        except (OSError, BufferError):
            pass

    measures["format"] = {"video": v, "audio": a, "container": facts.get("container"),
                          "vfr_ratio": vfr_ratio, "vfr": bool(vfr_ratio is not None and vfr_ratio > 0.02)}
    fs = findings_for(measures)
    timings["total_s"] = round(time.perf_counter() - t0, 2)
    issues = [f for f in fs if f.severity in ("major", "minor")]
    return {
        "analyzer_version": ANALYZER_VERSION,
        "duration_s": dur,
        "planning": planning_data(measures),
        "speech_engine": measures.get("sound", {}).get("speech_engine"),
        "ran_on": {"picture": measures.get("picture", {}).get("ran_on"),
                   "sound": "original" if a else None},
        "measurements": _measurements_json(measures),
        "findings": [f.to_json() for f in fs],
        "summary": {"issues": len(issues), "major": sum(1 for f in fs if f.severity == "major"),
                    "minor": sum(1 for f in fs if f.severity == "minor"),
                    "headline": "Nothing to fix" if not issues else
                                f"{len(issues)} thing{'s' if len(issues) != 1 else ''} to look at"},
        "timings": timings,
        "note": "Signal measurements and rules with stated thresholds. Confidence values are heuristics, "
                "not calibrated probabilities." + ("" if measures.get("sound", {}).get("speech_engine") not in (None, "energy")
                                                   else " Speech is not detected without Silero VAD."),
    }


def _measurements_json(m: dict) -> dict:
    """The compact numbers kept with the result (not every frame)."""
    out: dict = {}
    pic = m.get("picture")
    if pic:
        sh = pic["shake"]
        trusted_w = [w[2] for w in sh.get("windows", []) if w[3] >= SHAKE_MIN_MATCH]
        out["picture"] = {"ran_on": pic["ran_on"], "scene_cuts": len(pic["scenes"]),
                          "scene_cut_scores": [[round(t, 3), round(sc, 1)] for t, sc in pic["scenes"][:200]],
                          "scene_score_max": round(pic["scene_score_max"], 2), "frames_scored": pic["frames_scored"],
                          "scene_candidates": pic["scene_candidates"],
                          "black_s": round(total(pic["black"]), 2), "frozen_s": round(total(pic["frozen"]), 2),
                          "letterbox": pic["letterbox"],
                          "shake_rms_pct": round(sh["rms_pct"], 3) if sh.get("rms_pct") is not None else None,
                          "shake_window_s": sh.get("window_s"), "shake_windows": len(sh.get("windows", [])),
                          "shake_too_short": bool(sh.get("too_short")),
                          "shake_worst_window_pct": round(max(trusted_w), 3) if trusted_w else None,
                          "shake_major_windows": sum(1 for x in trusted_w if x >= SHAKE_MAJOR),
                          "shake_frames": sh.get("frames"),
                          "shake_reliable_share": round(sh.get("reliable_share", 0.0), 3),
                          "shake_match_median": round(sh["match_median"], 3) if sh.get("match_median") is not None else None,
                          "shake_rms_all_pct": round(sh["rms_all_pct"], 3) if sh.get("rms_all_pct") is not None else None,
                          "shake_unreliable_share": round(sh.get("unreliable_share", 0.0), 3)}
    snd = m.get("sound")
    if snd:
        st, cl = snd["levels_stats"], snd["clipping"]
        out["sound"] = {"ran_on": snd["ran_on"], "speech_engine": snd["speech_engine"],
                        **snd["loudness"],
                        "silence_s": round(total(snd["silence"]), 2), "silences": len(snd["silence"]),
                        "noise_floor_db": _r(st.get("noise_floor_db")), "signal_db": _r(st.get("signal_db")),
                        "snr_db": _r(st.get("snr_db")), "noise_from": st.get("noise_from"),
                        "noise_pauses": st.get("noise_pauses", 0), "noise_pause_s": st.get("noise_pause_s", 0.0),
                        "active_share": round(st["active_share"], 3),
                        "clipped_share": cl["share"], "sample_peak_dbfs": _r(cl.get("peak_dbfs")),
                        "level_median_db": _r(snd["levels"].get("median_db")),
                        "level_max_dev_db": _r(snd["levels"].get("max_dev_db"))}
    return out


def _r(v, n=1):
    return None if v is None else round(float(v), n)
