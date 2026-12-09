"""
The transcription child process (PHASE3_M6_PLAN.md §2.5, C1).

Started by the video.transcribe job as
    <venv python> -I asr_worker.py
with a minimal environment (HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1), so a
crash, a hang or the model's memory stays in this process. It deliberately
imports nothing from studio_api.

Input: ONE JSON line on stdin:
  {"pcm": path to 16 kHz mono s16le PCM, "sample_rate": 16000,
   "blocks": [[start_sample, end_sample], …], "engine": "faster-whisper" |
   "openai-whisper", "model_dir": path, "model_digest": hex,
   "language": "auto" | code, "beam_size": 5 | 1, "vad_filter": bool,
   "vad_parameters": {threshold, neg_threshold, min_silence_duration_ms,
   speech_pad_ms} | null, "speech_regions": {"pad_ms": n, "merge_ms": n} |
   null, "first_word_onset": {see below} | null,
   "languages": [codes the parent accepts], "threads": n}

Speech regions (transcriber version 3, owner sync report): with vad_filter
and speech_regions, Silero VAD finds the speech, each region is widened by
pad_ms (unless the request's vad_parameters set speech_pad_ms), regions at
most merge_ms apart are joined, and faster-whisper decodes every region IN
PLACE (clip_timestamps, vad_filter off). Its own vad_filter instead joins
all speech end to end before decoding and maps times back by the chunk that
holds each word's middle, so a word next to a join could be placed in the
wrong chunk (measured: 颜 placed 23 s before 面扫地) and one segment could
span a long pause. Decoding in place cannot move a word out of its region.
speech_regions null keeps the joined decoding (comparisons only).

First-word onset (transcriber version 4 and 5, S5 follow-up T1): request field
"first_word_onset": {"silence_dbfs", "max_shift_ms", "min_silence_ms",
"sustain_ms", "min_word_ms"} | null. Whisper's word alignment can start a
segment's first word up to ~0.7 s early, inside the silence before it. When
that start lies in genuine silence (onset_in_silence), only that word's
start moves later, to where the sound begins; no other word, no end, no
order changes, and the word never leaves its speech region (counted in
stats.first_word_onsets). Over music, noise or effects nothing moves.
Version 5 (S5 follow-up review): only the engine's own first word of a
segment is corrected (when it was dropped as outside the block, the next
word is not treated as first), and never past the next surviving word's
start, in the segment or the next segment of the block (refused, counted
in stats.first_word_onsets_refused_order), so word times never go
backwards. Each segment is emitted once the next one is decoded.

The PCM is memory-mapped; each block becomes a NumPy float32 1-D array only
when it is processed (at most 630 s = 40 MB). Only arrays are passed to the
engine — never a path or a file object — and faster-whisper's PyAV decoder
(`decode_audio`) is replaced by a function that raises, so PyAV can never
decode audio here (§9.2; the tests prove the array path works with it
blocked).

Output: one JSON object per line on stdout:
  {"type": "ready", "versions": {...}}
  {"type": "block", "block": k}                       block started
  {"type": "language", "block": k, "language": "en", "probability": 0.97,
   "requested_probability": 0.01 | null, "method": "check" | "engine"}
  {"type": "segment", "block": k, "start": ms, "end": ms, "text": "...",
   "avg_logprob": x, "no_speech_prob": x, "words": [[start_ms, end_ms, "word", p], …]}
  {"type": "block_done", "block": k}
  {"type": "done", "stats": {...}}
Times are integer milliseconds of the whole recording (the block offset is
added here). Words whose start lies outside the block are discarded and a
word end past the block end is clamped to it (both counted in stats); an
engine word whose end is not after its start once in whole milliseconds is
given 1 ms (counted in stats.zero_length_words — never silent). The parent
validates every line strictly and fails the job on anything else.

Language check (S4 review, owner decision 2026-12-08): before a block is
transcribed — until one block has enough speech — the speech in it (found by
Silero VAD with the request's parameters) is passed to Whisper's language
identification in up to DETECT_WINDOWS windows of 30 s and the probabilities
are averaged. The line reports the most likely language, its probability and
the probability of the language the user chose (method "check"). With
"auto" that language is then used for every block; with a chosen language
the choice is always used as given (never overridden) and the parent decides
whether to warn. If no block has enough speech for the check, "auto" falls
back to the engine's own detection on the first block with words (method
"engine").
"""
from __future__ import annotations

import importlib.metadata as md
import json
import math
import os
import sys
import time

SR = 16_000
DETECT_WINDOWS = 3            # up to 3 × 30 s of speech for the language check
DETECT_MIN_SPEECH_S = 1.0     # less speech than this: no check in this block
VAD_KEYS = {"threshold", "neg_threshold", "min_silence_duration_ms", "speech_pad_ms"}
REGION_KEYS = {"pad_ms", "merge_ms"}
ONSET_KEYS = {"silence_dbfs", "max_shift_ms", "min_silence_ms", "sustain_ms", "min_word_ms"}
FRAME_MS = 10                 # level frames for the first-word onset
# A segment of at least IMPLAUSIBLE_MIN_WORDS words whose median word lasts
# less than IMPLAUSIBLE_MEDIAN_MS is not speech: Whisper hallucinates such
# runs at the end of a region, over silence (measured on the owner's
# recording: "优优独播剧场——YoYo Television Series Exclusive", 12 words in
# 1 ms). Real segments there had medians of 100 ms or more. Such segments are
# dropped and counted (stats.implausible_segments).
IMPLAUSIBLE_MIN_WORDS = 3
IMPLAUSIBLE_MEDIAN_MS = 60

# The child runs with -I (isolated), which ignores PYTHONIOENCODING and
# PYTHONUTF8, so on Windows a pipe would default to the ANSI code page
# (cp1252) and any word outside it (CJK, ♪, emoji…) would crash the child.
# The parent reads UTF-8: say so here, for both streams.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace" if _stream is sys.stderr else "strict")
    except (AttributeError, ValueError):
        pass


def emit(obj) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, allow_nan=False) + "\n")
    sys.stdout.flush()


def _versions(names):
    out = {}
    for n in names:
        try:
            out[n] = md.version(n)
        except md.PackageNotFoundError:
            out[n] = None
    return out


class FasterWhisperEngine:
    def __init__(self, req):
        import faster_whisper.transcribe as fwt
        from faster_whisper import WhisperModel

        def _no_pyav(*_a, **_k):
            raise RuntimeError("PyAV decoding is not allowed: audio must be a float32 array")
        fwt.decode_audio = _no_pyav                       # never reached with arrays (§9.2)
        self.versions = _versions(("faster-whisper", "ctranslate2", "av", "tokenizers", "onnxruntime", "numpy"))
        self.model = WhisperModel(req["model_dir"], device="cpu", compute_type="int8",
                                  cpu_threads=int(req["threads"]), num_workers=1, local_files_only=True)

    def transcribe(self, audio, language, req):
        regions = _speech_regions(req)
        if req["vad_filter"] and regions:
            from faster_whisper.vad import VadOptions, get_speech_timestamps
            opts = _vad_parameters(req) or {}
            opts.setdefault("speech_pad_ms", regions["pad_ms"])
            clips = plan_regions(get_speech_timestamps(audio, VadOptions(**opts)), regions["merge_ms"], len(audio))
            if not clips:
                return iter(()), {"language": None, "probability": None, "regions_ms": []}
            regions_ms = [[a * 1000 // SR, b * 1000 // SR] for a, b in clips]
            segments, info = self.model.transcribe(
                audio, language=language, beam_size=int(req["beam_size"]), word_timestamps=True,
                vad_filter=False, clip_timestamps=[x / SR for c in clips for x in c],
                condition_on_previous_text=True)
        else:
            regions_ms = None
            segments, info = self.model.transcribe(
                audio, language=language, beam_size=int(req["beam_size"]),
                word_timestamps=True, vad_filter=bool(req["vad_filter"]),
                vad_parameters=_vad_parameters(req), condition_on_previous_text=True)

        def gen():
            for s in segments:
                yield {"text": s.text, "avg_logprob": s.avg_logprob, "no_speech_prob": s.no_speech_prob,
                       "words": [(w.start, w.end, w.word, w.probability) for w in (s.words or [])]}
        return gen(), {"language": info.language, "probability": info.language_probability,
                       "regions_ms": regions_ms}

    def speech(self, audio, req):
        """The speech of a block, joined (Silero VAD with the request's parameters)."""
        import numpy as np
        from faster_whisper.vad import VadOptions, collect_chunks, get_speech_timestamps
        chunks = get_speech_timestamps(audio, VadOptions(**(_vad_parameters(req) or {})))
        if not chunks:
            return audio[:0]
        return np.concatenate(collect_chunks(audio, chunks)[0])

    def language_probs(self, window):
        _lang, _p, probs = self.model.detect_language(audio=window)
        return dict(probs)


class OpenAIWhisperEngine:
    """Adapter for an already-present, verified openai-whisper checkpoint
    (C3). Labelled Untested: exercised with a fake module only."""

    def __init__(self, req):
        import whisper
        self.versions = _versions(("openai-whisper", "torch", "numpy"))
        self.model = whisper.load_model(req["model_dir"], device="cpu")

    def transcribe(self, audio, language, req):
        beam = int(req["beam_size"])
        r = self.model.transcribe(audio, language=language, word_timestamps=True, fp16=False,
                                  condition_on_previous_text=True, beam_size=beam if beam > 1 else None)

        def gen():
            for s in r.get("segments", []):
                yield {"text": s.get("text", ""), "avg_logprob": s.get("avg_logprob"),
                       "no_speech_prob": s.get("no_speech_prob"),
                       "words": [(w["start"], w["end"], w["word"], w.get("probability", 0.0))
                                 for w in s.get("words", [])]}
        return gen(), {"language": r.get("language"), "probability": None}

    def speech(self, audio, req):
        return audio                      # no separate VAD in this adapter

    def language_probs(self, window):
        import whisper
        mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(window), self.model.dims.n_mels).to(self.model.device)
        _tokens, probs = self.model.detect_language(mel)
        return dict(probs)


class FakeEngine:
    """Tests only: AIKINZ_ASR_FAKE_ENGINE names a Python file defining
    transcribe(audio, language, req, block_index, block_start_s) → (segments, info)
    in block-local seconds. It may sleep, crash or print anything."""

    def __init__(self, req, path):
        import importlib.util
        spec = importlib.util.spec_from_file_location("aikinz_fake_asr", path)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.versions = getattr(self.mod, "VERSIONS", {"fake": "1"})
        self.block = 0
        self.block_start_s = 0.0

    def transcribe(self, audio, language, req):
        return self.mod.transcribe(audio, language, req, self.block, self.block_start_s)

    def speech(self, audio, req):
        f = getattr(self.mod, "speech", None)
        return f(audio, req, self.block) if f else audio[:0]

    def language_probs(self, window):
        return self.mod.language_probs(window, self.block)


def _vad_parameters(req):
    p = req.get("vad_parameters")
    if not p:
        return None
    if not isinstance(p, dict) or set(p) - VAD_KEYS:
        raise SystemExit("bad vad_parameters")
    return dict(p)


def _speech_regions(req):
    r = req.get("speech_regions")
    if not r:
        return None
    if not isinstance(r, dict) or set(r) != REGION_KEYS or not all(
            isinstance(r[k], int) and 0 <= r[k] <= 10_000 for k in REGION_KEYS):
        raise SystemExit("bad speech_regions")
    return dict(r)


def implausible(words) -> bool:
    """[[start_ms, end_ms, text, p], …] too short to be speech (see IMPLAUSIBLE_*)."""
    if len(words) < IMPLAUSIBLE_MIN_WORDS:
        return False
    d = sorted(b - a for a, b, _t, _p in words)
    n = len(d)
    median = d[n // 2] if n % 2 else (d[n // 2 - 1] + d[n // 2]) / 2
    return median < IMPLAUSIBLE_MEDIAN_MS


def plan_regions(chunks, merge_ms: int, n_samples: int):
    """Speech chunks ({"start", "end"} in samples, in order) → [[start, end]]
    regions: clamped to the audio, regions at most merge_ms apart joined."""
    out = []
    gap = merge_ms * SR // 1000
    for c in chunks:
        a, b = max(0, int(c["start"])), min(n_samples, int(c["end"]))
        if b <= a:
            continue
        if out and a - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _first_word_onset(req):
    p = req.get("first_word_onset")
    if not p:
        return None
    if (not isinstance(p, dict) or set(p) != ONSET_KEYS
            or not all(isinstance(p[k], int) and not isinstance(p[k], bool) for k in ONSET_KEYS)
            or not -120 <= p["silence_dbfs"] <= 0
            or not all(0 <= p[k] <= 10_000 for k in ONSET_KEYS - {"silence_dbfs"})
            or p["sustain_ms"] < FRAME_MS):
        raise SystemExit("bad first_word_onset")
    return dict(p)


def frame_levels(audio):
    """Level of each whole 10 ms frame of a block, in dBFS (silence → about -200)."""
    import numpy as np
    step = SR * FRAME_MS // 1000
    n = len(audio) // step
    f = np.asarray(audio[: n * step], dtype=np.float64).reshape(n, step)
    return 10 * np.log10((f * f).mean(axis=1) + 1e-20)


def region_end(regions_ms, start_ms: int, block_ms: int):
    """End (block ms) of the speech region holding start_ms: the block when
    there are no regions (vad off / joined decoding), None outside them."""
    if regions_ms is None:
        return block_ms
    for a, b in regions_ms:
        if a <= start_ms < b:
            return b
    return None


def onset_in_silence(levels, start_ms: int, end_ms: int, bound_ms: int, p: dict):
    """The later start (block ms) for a segment's first word [start_ms,
    end_ms), or None to leave it. It moves only on clear evidence:
      - the frame holding start_ms is at or below silence_dbfs, inside a run
        of such frames at least min_silence_ms long (a pause, not the closure
        of a consonant);
      - within max_shift_ms after it, the sound starts (the first frame above
        the threshold) and every frame of the next sustain_ms is above it (a
        click alone is not an onset);
      - the onset is before end_ms - min_word_ms and before bound_ms (the end
        of the word's speech region).
    The result is always later than start_ms."""
    thr = p["silence_dbfs"]
    n = len(levels)
    f0 = start_ms // FRAME_MS
    if f0 < 0 or f0 >= n or levels[f0] > thr:
        return None
    need = -(-p["min_silence_ms"] // FRAME_MS)
    first = f0
    while first > 0 and levels[first - 1] <= thr and f0 - first < need:
        first -= 1
    limit = min(n, (start_ms + p["max_shift_ms"]) // FRAME_MS + 1)
    f = f0
    while f < limit and levels[f] <= thr:
        f += 1
    if f >= limit or f - first < need:
        return None
    sustain = p["sustain_ms"] // FRAME_MS
    if f + sustain > n or not all(levels[i] > thr for i in range(f, f + sustain)):
        return None
    new = f * FRAME_MS
    if new <= start_ms or new > start_ms + p["max_shift_ms"]:
        return None
    if new > end_ms - p["min_word_ms"] or new >= bound_ms:
        return None
    return new


def first_word_start(levels, regions_ms, off_ms: int, block_end_ms: int, word, next_start, p: dict):
    """The corrected start (absolute ms) of a segment's first word, or None
    to leave it. `word` must be the engine's ORIGINAL first word of the
    segment (the caller passes nothing when that word was dropped, so the
    next surviving word is never treated as first). next_start is the start
    of the next surviving word after it, in this segment or the next
    surviving segment of the block (None: none). A start that would pass it
    is refused, so word times never go backwards (the parent rejects that);
    an equal start is allowed, as the parent allows it."""
    a, b = word[0] - off_ms, word[1] - off_ms
    bound = region_end(regions_ms, a, block_end_ms - off_ms)
    new = None if bound is None else onset_in_silence(levels, a, b, bound, p)
    if new is None:
        return None
    new += off_ms
    if next_start is not None and new > next_start:
        return False
    return new


def check_language(engine, audio, req):
    """(language, probability, {code: probability}) from up to DETECT_WINDOWS
    × 30 s of the block's speech, or None when it has too little speech."""
    speech = engine.speech(audio, req)
    if len(speech) < DETECT_MIN_SPEECH_S * SR:
        return None
    win, sums, n = 30 * SR, {}, 0
    for i in range(0, min(len(speech), DETECT_WINDOWS * win), win):
        w = speech[i:i + win]
        if n and len(w) < 5 * SR:          # a short tail window would only add noise
            break
        for code, p in engine.language_probs(w).items():
            sums[code] = sums.get(code, 0.0) + float(p)
        n += 1
    allowed = set(req.get("languages") or sums)
    avg = {c: v / n for c, v in sums.items() if c in allowed}
    if not avg:
        return None
    top = max(avg, key=avg.get)
    return top, avg[top], avg


def _engine(req):
    fake = os.environ.get("AIKINZ_ASR_FAKE_ENGINE")
    if fake:
        return FakeEngine(req, fake)
    if req["engine"] == "faster-whisper":
        return FasterWhisperEngine(req)
    if req["engine"] == "openai-whisper":
        return OpenAIWhisperEngine(req)
    raise SystemExit(f"unknown engine {req['engine']!r}")


def _ms(x: float) -> int:
    return int(math.floor(float(x) * 1000 + 0.5))


def _own_peak_mb():
    """This process's peak working set (Windows). The parent cannot read it
    itself: on Windows a venv's python.exe is a launcher that starts the real
    interpreter as ITS child, so the parent's handle is the launcher's."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("a", ctypes.c_size_t), ("b", ctypes.c_size_t), ("c", ctypes.c_size_t),
                    ("d", ctypes.c_size_t), ("e", ctypes.c_size_t), ("f", ctypes.c_size_t)]
    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    fn = ctypes.WinDLL("psapi").GetProcessMemoryInfo
    fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
    fn.restype = wintypes.BOOL
    if not fn(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
        return None
    return round(c.PeakWorkingSetSize / (1 << 20), 1)


def run(req) -> None:
    import numpy as np
    t0 = time.monotonic()
    engine = _engine(req)
    emit({"type": "ready", "versions": engine.versions})
    pcm = np.memmap(req["pcm"], dtype=np.int16, mode="r")
    requested = None if req["language"] == "auto" else req["language"]
    language = requested                  # the language each block is transcribed in
    checked = False
    stats = {"zero_length_words": 0, "words_outside_block": 0, "ends_clamped": 0,
             "segments_without_words": 0, "implausible_segments": 0, "first_word_onsets": 0,
             "first_word_onsets_refused_order": 0, "load_s": round(time.monotonic() - t0, 2)}
    onset = _first_word_onset(req)
    for k, (bs, be) in enumerate(req["blocks"]):
        emit({"type": "block", "block": k})
        audio = np.asarray(pcm[bs:be], dtype=np.float32) / np.float32(32768.0)
        if audio.dtype != np.float32 or audio.ndim != 1 or SR != int(req["sample_rate"]):
            raise SystemExit("audio must be float32, one-dimensional, 16 kHz")
        if isinstance(engine, FakeEngine):
            engine.block, engine.block_start_s = k, bs / SR
        if not checked:
            found = check_language(engine, audio, req)
            if found:
                top, prob, probs = found
                checked = True
                emit({"type": "language", "block": k, "language": top, "probability": round(prob, 4),
                      "requested_probability": None if requested is None else round(probs.get(requested, 0.0), 4),
                      "method": "check"})
                if requested is None:
                    language = top
        segs, info = engine.transcribe(audio, language, req)
        off_ms = bs * 1000 // SR
        b0, b1 = off_ms, be * 1000 // SR
        levels = frame_levels(audio) if onset else None
        regions_ms = info.get("regions_ms")
        had_speech = False

        def finish(item, after):
            """Correct (when eligible) and emit one held segment; after is the
            first word start of the next surviving segment (None: none)."""
            s, words, engine_first = item
            if levels is not None and engine_first:
                nxt = words[1][0] if len(words) > 1 else after
                new = first_word_start(levels, regions_ms, off_ms, b1, words[0], nxt, onset)
                if new is False:
                    stats["first_word_onsets_refused_order"] += 1
                elif new is not None:
                    words[0][0] = new
                    stats["first_word_onsets"] += 1
            emit({"type": "segment", "block": k, "start": words[0][0], "end": max(w[1] for w in words),
                  "text": s["text"], "avg_logprob": s["avg_logprob"], "no_speech_prob": s["no_speech_prob"],
                  "words": words})

        # One segment is held back until the next surviving one is known (its
        # first word bounds the held segment's correction); segments are still
        # emitted as they are decoded, in order, one behind.
        held = None
        for s in segs:
            words = []
            engine_first = False          # the engine's own first word survived
            for i, (ws, we, text, p) in enumerate(s["words"]):
                a, b = off_ms + _ms(ws), off_ms + _ms(we)
                if not (b0 <= a < b1):
                    stats["words_outside_block"] += 1
                    continue
                if i == 0:
                    engine_first = True
                if b > b1:
                    b = b1
                    stats["ends_clamped"] += 1
                if b <= a:
                    b = a + 1
                    stats["zero_length_words"] += 1
                words.append([a, b, text, float(p)])
            if not words:
                if s["text"].strip():
                    stats["segments_without_words"] += 1
                continue
            if implausible(words):
                stats["implausible_segments"] += 1
                continue
            had_speech = True
            if held is not None:
                finish(held, words[0][0])
            held = (s, words, engine_first)
        if held is not None:
            finish(held, None)
        if language is None and not checked and had_speech and info.get("language"):
            language = info["language"]
            prob = info.get("probability")
            checked = True
            emit({"type": "language", "block": k, "language": language,
                  "probability": None if prob is None else float(prob), "requested_probability": None,
                  "method": "engine"})
        emit({"type": "block_done", "block": k})
        del audio
    stats["wall_s"] = round(time.monotonic() - t0, 2)
    peak = _own_peak_mb()
    if peak is not None:
        stats["peak_rss_mb"] = peak
    emit({"type": "done", "stats": stats})


def main() -> int:
    line = sys.stdin.readline()
    try:
        req = json.loads(line)
    except ValueError:
        sys.stderr.write("bad request\n")
        return 2
    run(req)
    return 0


if __name__ == "__main__":
    sys.exit(main())
