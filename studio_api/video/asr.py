"""
Speech-to-text engines: availability, versions and models
(PHASE3_M6_PLAN.md §2.1, §2.2, §9.2). Nothing here imports an ASR package:
versions come from importlib.metadata, so the web process stays light and the
captions-without-ASR guarantee (§9.4) holds. The engine itself runs only in
the transcription child process (asr_worker.py).

Engines:
  faster-whisper   first choice, only at EXACTLY the locked versions
                   (TESTED below = requirements-asr.lock.txt; a test checks
                   they agree). AIKINZ_ASR_ALLOW_UNTESTED=1 lets a different
                   combination run, labelled "Untested combination".
  openai-whisper   only when the package, PyTorch AND an already-present
                   checkpoint verified against the SHA-256 in its own model
                   URL exist; no downloads for it; always labelled Untested
                   (tested here with a fake module only).
"""
from __future__ import annotations

import hashlib
import importlib.metadata as md
import importlib.util
import os
import re
from pathlib import Path
from typing import Dict, Optional

from .. import models

# 2: language check in every request (S4 review), Include quiet speech
# 3: speech regions decoded in place (owner sync report; asr_worker docstring)
# 4: a segment's first word starting in genuine silence starts at the speech
#    onset (S5 follow-up, T1; FIRST_WORD_ONSET below)
# 5: that correction only for the engine's own first word of the segment, and
#    never past the next word's start (S5 follow-up review; asr_worker
#    first_word_start). Version 4 results are not reused.
TRANSCRIBER_VERSION = 5
BLOCK_STRIDE_S = 600
BLOCK_OVERLAP_S = 30
ENGINES = ("faster-whisper", "openai-whisper")
DEFAULT_ENGINE = "faster-whisper"

# The tested combination (§9.2) — exactly the versions in requirements-asr.lock.txt.
TESTED: Dict[str, str] = {"faster-whisper": "1.2.1", "ctranslate2": "4.9.0", "av": "19.0.2",
                          "tokenizers": "0.23.3", "onnxruntime": "1.32.0", "numpy": "2.5.5"}
INSTALL_HINT = ("Install the optional speech-to-text packages with "
                "'pip install --require-hashes --only-binary=:all: --no-deps -r requirements-asr.lock.txt', "
                "then download a Whisper model in the Model Center.")

# Whisper's 99 language codes (the tiny/base/small models). faster-whisper
# 1.2.1 also lists "yue", which only large-v3 understands (a test checks the
# difference is exactly that).
LANGUAGES = (
    "af am ar as az ba be bg bn bo br bs ca cs cy da de el en es et eu fa fi fo fr gl gu ha haw he hi "
    "hr ht hu hy id is it ja jw ka kk km kn ko la lb ln lo lt lv mg mi mk ml mn mr ms mt my ne nl nn no "
    "oc pa pl ps pt ro ru sa sd si sk sl sn so sq sr su sv sw ta te tg th tk tl tr tt uk ur uz vi yi yo zh"
).split()
assert len(LANGUAGES) == 99

# Measured real-time factors (tests/perf_transcribe.py, 12 threads, int8,
# Standard quality) — set from the S4 benchmark (2026-12-08, AMD Family 25
# Model 97, 16 logical CPUs; the slower of the 10-minute and long runs, see
# PHASE3_REPORT "S4: Transcription"); None = not measured, and the time limit
# falls back to 15 min + 2 × duration.
MEASURED_RTF: Dict[str, Optional[float]] = {"whisper_tiny": 0.027, "whisper_base": 0.045, "whisper_small": 0.11,
                                               "whisper_large_v3_turbo": 0.23}  # A2: 0.228 measured, Standard, 10-min fixture


# ── language check (S4 review §2) ──────────────────────────────────────────
# A chosen language that differs from what the speech sounds like is called a
# mismatch only when the check is confident (MISMATCH_MIN_P) and gives the
# chosen language almost nothing (MISMATCH_MAX_REQUESTED_P); otherwise it is
# "uncertain" and the UI only notes it. Closely related pairs that Whisper's
# identification confuses on real speech are never a definite mismatch.
MISMATCH_MIN_P = 0.80
MISMATCH_MAX_REQUESTED_P = 0.10
CLOSE_LANGUAGES = frozenset(frozenset(p) for p in (("ms", "id"), ("no", "nn"), ("hr", "sr"), ("bs", "hr"),
                                                   ("bs", "sr"), ("cs", "sk"), ("gl", "pt"), ("be", "ru"),
                                                   ("uk", "ru"), ("hi", "ur"), ("da", "no")))

# ── Include quiet speech (S4 review §3) ────────────────────────────────────
# Off: Silero VAD with faster-whisper's defaults, audio as recorded.
# On: an ASR-only level normalisation of the temporary PCM (the user's file
# and playback are untouched), VAD unchanged. Measured (tests/asr_eval.py,
# PHASE3_REPORT S4 review): a lower VAD threshold or no VAD worsened timing
# and added words in background-only stretches, while normalisation with the
# default VAD recovered quiet passages next to loud ones. QUIET_VAD stays a
# hook (None = faster-whisper's defaults) so the comparison can be re-run.
QUIET_VAD: Optional[dict] = None
QUIET_FILTER = "dynaudnorm=f=250:g=15:p=0.9:m=20:s=0"

# ── Speech regions (owner sync report, transcriber version 3) ──────────────
# With "Skip parts without speech", each speech region is decoded in place
# instead of joining all speech end to end (which let a word near a join be
# placed in the wrong region, up to 23 s off, and let one segment span a long
# pause). Regions are widened by 1 s and regions ≤ 3 s apart are decoded
# together: on the owner's recording 1 s was clearly best (0.4 s and 2 s
# gave twice the cue start p95 and more cues starting early); one
# quiet-over-noise test case is worse with it. Measured: PHASE3_REPORT "S4 owner follow-up: caption synchronisation".
SPEECH_REGIONS = {"pad_ms": 1000, "merge_ms": 3000}

# ── First-word onset (S5 follow-up, T1, transcriber version 4) ─────────────
# Whisper's word alignment can start the first word of a segment up to about
# 0.7 s early, inside the pause before it (faster-whisper add_word_timestamps
# caps a word at twice the median word length). When that start lies in
# GENUINE silence (every 10 ms frame at or below silence_dbfs, in a silent run
# of at least min_silence_ms) and the sound then starts and lasts sustain_ms,
# the start moves later to that onset: at most max_shift_ms, never past the
# word's end minus min_word_ms, never out of its speech region, never earlier.
# No other word changes. The threshold is set below the quietest background
# measured: the music and noise beds of the evaluation sets never stay at or
# below -62.3 dBFS for 150 ms (and at -60 the correction moved words under a
# -55 dBFS music bed), while pauses in speech recordings reach -75 to -200 dBFS.
# On the owner's film no segment start is below -47.6 dBFS and the correction
# moves no word (PHASE3_REPORT "S5 follow-up: T1 correction").
FIRST_WORD_ONSET = {"silence_dbfs": -70, "max_shift_ms": 1000, "min_silence_ms": 150, "sustain_ms": 30,
                    "min_word_ms": 30}

# ── Written script (S4 review §4) ──────────────────────────────────────────
# Chinese transcripts are written in Simplified characters (zh_script.py).
# Whisper mixes Traditional and Simplified; an initial prompt in Simplified
# was measured and rejected because it made the model skip whole sentences.
CHINESE_SCRIPT = "simplified"


def vad_parameters(quiet: bool) -> Optional[dict]:
    return dict(QUIET_VAD) if (quiet and QUIET_VAD) else None


def audio_filter(quiet: bool) -> Optional[str]:
    return QUIET_FILTER if quiet else None


def _version(dist: str) -> Optional[str]:
    try:
        return md.version(dist)
    except md.PackageNotFoundError:
        return None


def allow_untested() -> bool:
    return os.environ.get("AIKINZ_ASR_ALLOW_UNTESTED") == "1"


def faster_whisper_status() -> dict:
    versions = {d: _version(d) for d in TESTED}
    missing = [d for d, v in versions.items() if v is None]
    out = {"id": "faster-whisper", "versions": versions, "installed": not missing,
           "tested_combination": False, "usable": False, "reason": None}
    if missing:
        out["reason"] = f"Unavailable: {', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not installed. " + INSTALL_HINT
        return out
    diff = [f"{d} {versions[d]} ≠ {TESTED[d]}" for d in TESTED if versions[d] != TESTED[d]]
    if diff:
        out["reason"] = "Unavailable: installed versions differ from the tested set (" + "; ".join(diff) + ")"
        if allow_untested():
            out.update(usable=True, reason="Untested combination: " + "; ".join(diff))
        return out
    out.update(tested_combination=True, usable=True)
    return out


# ── openai-whisper (already-present, verified checkpoints only; C3) ────────

_OW_NAMES = {"whisper_tiny": "tiny", "whisper_base": "base", "whisper_small": "small"}


def _ow_urls() -> Dict[str, str]:
    """openai-whisper's checkpoint URLs read from its source WITHOUT importing
    it (importing it loads PyTorch)."""
    spec = importlib.util.find_spec("whisper")
    if not spec or not spec.origin:
        return {}
    try:
        text = Path(spec.origin).read_text(encoding="utf-8")
    except OSError:
        return {}
    return dict(re.findall(r'"([a-z0-9.\-]+)":\s*"(https://openaipublic\.azureedge\.net/main/whisper/models/[0-9a-f]{64}/[^"]+\.pt)"', text))


def _ow_cache() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "whisper"


_ow_verified: Dict[str, tuple] = {}


def openai_whisper_checkpoint(model: str) -> Optional[Path]:
    """The checkpoint of `model` if present and its SHA-256 equals the hash
    in its official URL; never downloads."""
    short = _OW_NAMES.get(model)
    url = _ow_urls().get(short or "")
    if not url:
        return None
    expected = url.split("/")[-2]
    path = _ow_cache() / url.rsplit("/", 1)[-1]
    try:
        st = path.stat()
    except OSError:
        return None
    key = (st.st_mtime, st.st_size)
    if _ow_verified.get(model) == key:
        return path
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != expected:
        return None
    _ow_verified[model] = key
    return path


def openai_whisper_status() -> dict:
    versions = {"openai-whisper": _version("openai-whisper"), "torch": _version("torch")}
    installed = all(versions.values())
    out = {"id": "openai-whisper", "versions": versions, "installed": installed, "tested_combination": False,
           "usable": False, "reason": None}
    if not installed:
        out["reason"] = "Unavailable: openai-whisper and PyTorch are not installed (optional; no downloads are made for it)."
        return out
    if not any(openai_whisper_checkpoint(m) for m in _OW_NAMES):
        out["reason"] = "Unavailable: no verified openai-whisper checkpoint is present (none is downloaded for it)."
        return out
    out.update(usable=True, reason="Untested: the openai-whisper adapter is tested with a fake module only.")
    return out


def engine_status(engine: str) -> dict:
    return faster_whisper_status() if engine == "faster-whisper" else openai_whisper_status()


# ── models ─────────────────────────────────────────────────────────────────

def model_info(engine: str, model: str) -> Optional[dict]:
    """{path, digest} of an installed, verified model for an engine, else None."""
    if model not in models.BUNDLES:
        return None
    if engine == "faster-whisper":
        p = models.installed_bundle_path(model)
        return {"path": str(p), "digest": models.bundle_digest(models.BUNDLES[model])} if p else None
    p = openai_whisper_checkpoint(model)
    if not p:
        return None
    url = _ow_urls()[_OW_NAMES[model]]
    # the single-file digest formula of §2.2, for the verified checkpoint
    digest = hashlib.sha256(models._canonical({
        "name": model, "source": url, "revision": "",
        "files": [{"name": p.name, "size": p.stat().st_size, "sha256": url.split("/")[-2]}]})).hexdigest()
    return {"path": str(p), "digest": digest}


def report() -> dict:
    """GET /video/transcription."""
    engines = [faster_whisper_status(), openai_whisper_status()]
    ms = []
    for name, b in models.BUNDLES.items():
        st = models.bundle_status(name)
        ms.append({"name": name, "title": b.title, "engine": b.engine,
                   "installed": model_info(b.engine, name) is not None,
                   "size_bytes": b.size_bytes, "digest": st["digest"], "licence": b.license,
                   "superseded": st["superseded"], "default": name == models.DEFAULT_BUNDLE,
                   "minutes_per_10": _estimate(name)})
    fw = engines[0]
    any_model = any(m["installed"] for m in ms)
    if fw["usable"] and any_model:
        status = "untested" if not fw["tested_combination"] else "available"
        reason = fw["reason"]
    elif fw["usable"]:
        status, reason = "unavailable", "Unavailable: no Whisper model is installed. Download one in the Model Center."
    else:
        status, reason = "unavailable", fw["reason"]
    return {"engines": engines, "models": ms, "languages": list(LANGUAGES), "status": status, "reason": reason,
            "transcriber_version": TRANSCRIBER_VERSION, "block_stride_s": BLOCK_STRIDE_S,
            "block_overlap_s": BLOCK_OVERLAP_S}


def _estimate(model: str) -> Optional[float]:
    rtf = MEASURED_RTF.get(model)
    return round(rtf * 10, 1) if rtf else None


def time_limit_s(model: str, duration_s: float) -> int:
    """§2.4: 15 min + 2 × duration before the benchmark; after it, 15 min +
    3 × the measured real-time factor × duration, per model."""
    rtf = MEASURED_RTF.get(model)
    if rtf:
        return int(900 + 3 * rtf * duration_s)
    return int(900 + 2 * duration_s)
