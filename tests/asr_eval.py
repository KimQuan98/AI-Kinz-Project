"""
Real-engine transcription evaluation (S4 review §3, §4). A script, not a
test: tests/test_asr_multilingual.py uses its functions, and the
PHASE3_REPORT measurements come from its CLI.

Everything runs through the job's own path: transcribe.decode_args (FFmpeg,
with the ASR-only filter), transcribe.worker_request, the real child
(asr_worker.py), the OutputReader's validation, the block merge and
transcribe.language_check — only the database is left out.

Material (never committed):
  en   Windows SAPI speech (tests/speechlib.py), word-level ground truth
  zh   FLEURS cmn_hans_cn (tools/fetch_fleurs.py; CC BY 4.0, Google): real
       human read speech, verified transcripts, no word times
  ms   FLEURS ms_my
  zh_tts  synthetic Mandarin (Windows OneCore voice, tests/speechlib_onecore.py)
       speaking FLEURS sentences, word-level truth from the voice's boundaries

Conditions are made from the material with NumPy: each unit (a sentence for
SAPI, a clip for FLEURS) set to an active-speech level, optionally every
other unit made quiet, optionally a background (pink noise or synthetic
music) under everything, and a 15 s background-only gap in the middle to
count false-positive words.

Scoring: English by words, Chinese by characters (Chinese has no spaces);
substitutions, deletions and insertions separately; deletions split between
loud and quiet units; false-positive tokens inside the background-only gap;
word-start error against the SAPI truth (English and synthetic Chinese).
Chinese output goes through zh_script (Simplified), as in the job; the
config vad_default_as_written leaves it as Whisper wrote it.

    python tests/asr_eval.py quiet  --lang en --model whisper_base
    python tests/asr_eval.py quiet  --lang zh --model whisper_base
    python tests/asr_eval.py quiet  --lang zh_tts --model whisper_base
    python tests/asr_eval.py fleurs --model whisper_base
    python tests/asr_eval.py detect --model whisper_base
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata
import wave
from pathlib import Path
from typing import List, Optional

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "tools"))

import speechlib  # noqa: E402
from processors import FFMPEG  # noqa: E402
from studio_api import models  # noqa: E402
from studio_api.video import asr, transcribe as tr, transcript_merge as tm, zh_script  # noqa: E402

SR = 16_000
REAL_MODELS = Path(os.environ.get("AIKINZ_TEST_ASR_MODELS") or (Path.home() / ".aikinz" / "models"))
WORK = Path(tempfile.gettempdir()) / "aikinz_asr_eval"
CJK = ("zh", "ja")


def use_real_models():
    models.models_dir = lambda: REAL_MODELS


# ── audio ──────────────────────────────────────────────────────────────────

def read_audio(path) -> np.ndarray:
    pcm = subprocess.run([FFMPEG, "-loglevel", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / np.float32(32768.0)


def write_wav(path: Path, x: np.ndarray) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    y = np.clip(np.round(x * 32767.0), -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(y.tobytes())
    return path


def db(x: float) -> float:
    return 20 * np.log10(max(float(x), 1e-12))


def active_rms(x: np.ndarray) -> float:
    """RMS of the 20 ms frames within 30 dB of the loudest (the speech)."""
    n = len(x) // 320 * 320
    if n == 0:
        return 0.0
    f = np.sqrt(np.mean(x[:n].reshape(-1, 320) ** 2, axis=1))
    act = f[f >= f.max() * 10 ** (-30 / 20)]
    return float(np.sqrt(np.mean(act ** 2)))


def at_level(x: np.ndarray, dbfs: float) -> np.ndarray:
    r = active_rms(x)
    return x * (10 ** (dbfs / 20) / r) if r > 0 else x


def background(kind: str, seconds: float, dbfs: float) -> np.ndarray:
    # the seed is in the noise file's name, so noise cached before the seed was fixed is never reused
    seed = f"_seed{speechlib.NOISE_SEED}" if kind == "noise" else ""
    path = WORK / f"bg_{kind}_{int(seconds)}{seed}.wav"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        speechlib.music_wav(path, int(seconds) + 1, kind)
    b = read_audio(path)[: int(seconds * SR)]
    rms = float(np.sqrt(np.mean(b ** 2)))
    return b * (10 ** (dbfs / 20) / rms)


# ── material ───────────────────────────────────────────────────────────────

class Material:
    """Units of speech with their reference text and (optionally) word times.
    units: [{"audio": float32, "ref": [tokens], "times": [ms within the unit] | None}]"""

    def __init__(self, lang: str, units: list, tokens: str):
        self.lang, self.units, self.tokens = lang, units, tokens


def tokens_of(text: str, lang: str) -> List[str]:
    if lang in CJK or lang == "zhs":
        t = unicodedata.normalize("NFKC", text).lower()
        return [ch for ch in t if unicodedata.category(ch)[0] in "LN"]
    return speechlib.norm_words(text)


def english(minutes: float = 3.0, seed: int = 31) -> Material:
    """SAPI sentences; a unit = the speech between pauses of ≥ 350 ms."""
    wav, truth = speechlib.synthesize(speechlib.script_with_pauses(minutes, seed=seed))
    x = read_audio(wav)
    toks = []
    for word, t in truth:
        for w in speechlib.norm_words(word):
            toks.append((w, t))
    # unit boundaries: midpoints of gaps ≥ 350 ms between consecutive words
    # (a SAPI word lasts < 1.3 s, so a ≥ 1.65 s start-to-start gap is a pause)
    cuts = [0]
    for (a, ta), (b, tb) in zip(toks, toks[1:]):
        if tb - ta >= 1650:
            cuts.append(tb - 200)
    cuts.append(len(x) * 1000 // SR)
    units = []
    for lo, hi in zip(cuts, cuts[1:]):
        inside = [(w, t) for w, t in toks if lo <= t < hi]
        if not inside:
            continue
        units.append({"audio": x[lo * SR // 1000: hi * SR // 1000], "ref": [w for w, _ in inside],
                      "times": [t - lo for _, t in inside]})
    return Material("en", units, "words")


def fleurs(config: str, n: Optional[int] = None, lang: str = "zh") -> Material:
    import fetch_fleurs
    clips = fetch_fleurs.load()[config][: n or None]
    units = []
    for c in clips:
        a = read_audio(c["file"])
        units.append({"audio": a, "ref": tokens_of(c["raw"], lang), "times": None, "id": c["id"],
                      "file": c["file"].name, "raw": c["raw"]})
    return Material(lang, units, "characters" if lang in CJK else "words")


def mandarin(n: int = 30, offset: int = 0) -> Material:
    """Synthetic Mandarin (a Windows zh-CN OneCore voice) speaking n distinct
    FLEURS Chinese sentences (verified text). Truth: each word's start from the
    voice's word boundaries, given to the word's first character."""
    import fetch_fleurs
    import speechlib_onecore
    seen, sents = set(), []
    for c in fetch_fleurs.load()["cmn_hans_cn"][offset:]:
        if c["id"] not in seen:
            seen.add(c["id"])
            sents.append(c["raw"])
        if len(sents) >= n:
            break
    units = []
    for s in sents:
        wav, words = speechlib_onecore.synthesize([s], "zh-CN", pause_ms=200)
        ref, times = [], []
        for w, t in words:
            toks = tokens_of(w, "zh")
            for j, tok in enumerate(toks):
                ref.append(tok)
                times.append(t if j == 0 else None)
        units.append({"audio": read_audio(wav), "ref": ref, "times": times, "raw": s})
    return Material("zh", units, "characters")


# ── conditions ─────────────────────────────────────────────────────────────

CONDITIONS = {
    # name: (normal level, quiet level for every other unit or None, background, background level)
    "normal":            (-20, None, None, None),
    "quiet_-20dB":       (-40, None, None, None),
    "quiet_-30dB":       (-50, None, None, None),
    "quiet_-40dB":       (-60, None, None, None),
    "mixed_-25dB":       (-20, -45, None, None),
    "mixed_-25dB_noise": (-20, -45, "noise", -60),
    "quiet_noise":       (-45, None, "noise", -60),
    "music":             (-20, None, "music", -35),
    "mixed_music":       (-20, -45, "music", -55),
}
GAP_S = 15.0
PAUSE_S = 0.8


def build(m: Material, cond: str, tag: str) -> dict:
    """The condition as a WAV and its map: per unit its span (ms), quiet
    flag, reference tokens (and absolute word times), and the gap span."""
    loud, quiet, bg, bg_db = CONDITIONS[cond]
    pause = np.zeros(int(PAUSE_S * SR), dtype=np.float32)
    parts, spans, t = [], [], 0
    mid = len(m.units) // 2
    gap = None
    for i, u in enumerate(m.units):
        if i == mid:
            g = np.zeros(int(GAP_S * SR), dtype=np.float32)
            gap = (t * 1000 // SR, (t + len(g)) * 1000 // SR)
            parts.append(g)
            t += len(g)
        is_quiet = quiet is not None and i % 2 == 1
        a = at_level(u["audio"], quiet if is_quiet else loud)
        start_ms = t * 1000 // SR
        parts += [a, pause]
        spans.append({"start": start_ms, "end": (t + len(a)) * 1000 // SR, "quiet": is_quiet, "ref": u["ref"],
                      "times": None if u["times"] is None else [None if x is None else start_ms + x for x in u["times"]]})
        t += len(a) + len(pause)
    x = np.concatenate(parts)
    if bg:
        x = x + background(bg, len(x) / SR + 1, bg_db)[: len(x)]
    peak = float(np.abs(x).max())
    if peak > 0.99:
        x *= 0.99 / peak
    path = write_wav(WORK / f"{tag}_{cond}.wav", x)
    return {"wav": path, "spans": spans, "gap": gap, "duration_s": len(x) / SR, "lang": m.lang}


# ── the job path, without the database ─────────────────────────────────────

def transcribe(wav, model="whisper_base", language="auto", beam=5, vad_filter=True, vad_parameters=None,
               audio_filter=None, threads=12, simplified=True, speech_regions="app",
               first_word_onset="app") -> dict:
    """speech_regions: "app" = what the job sends (asr.SPEECH_REGIONS when
    vad_filter), None = faster-whisper's joined VAD decoding (version 2).
    first_word_onset: "app" = what the job sends (asr.FIRST_WORD_ONSET,
    version 4), None = version 3 word times (comparisons only)."""
    use_real_models()
    info = asr.model_info("faster-whisper", model)
    if not info:
        raise RuntimeError(f"{model} is not installed in {REAL_MODELS}")
    params = {"engine": "faster-whisper", "model_digest": info["digest"], "requested_language": language,
              "beam_size": beam, "vad_filter": vad_filter, "vad_parameters": vad_parameters,
              "speech_regions": (dict(asr.SPEECH_REGIONS) if vad_filter else None) if speech_regions == "app"
              else speech_regions,
              "first_word_onset": dict(asr.FIRST_WORD_ONSET) if first_word_onset == "app" else first_word_onset,
              "block_stride_s": asr.BLOCK_STRIDE_S, "block_overlap_s": asr.BLOCK_OVERLAP_S}
    WORK.mkdir(parents=True, exist_ok=True)
    pcm = Path(tempfile.mkdtemp(dir=WORK)) / "audio16k.pcm"
    t0 = time.monotonic()
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", *tr.decode_args(wav, pcm, audio_filter)], check=True)
    samples = pcm.stat().st_size // 2
    req, blocks_ms = tr.worker_request(pcm, samples, params, info["path"], threads)
    reader = tr.OutputReader(blocks_ms)
    p = subprocess.Popen(tr.child_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         env=tr._child_env(), text=True, encoding="utf-8")
    p.stdin.write(json.dumps(req) + "\n")
    p.stdin.close()
    for line in p.stdout:
        reader.line(line)
    err = p.stderr.read()
    if p.wait() != 0 or reader.stats is None:
        raise RuntimeError(f"child failed: {err[-2000:]}")
    lang = reader.language if language == "auto" else language
    if simplified and lang == "zh":                     # as transcribe._run (asr.CHINESE_SCRIPT)
        zh_script.simplify_blocks(reader.blocks)
    merged = tm.merge_blocks(reader.blocks)
    pcm.unlink()
    pcm.parent.rmdir()
    return {"segments": merged["segments"], "blocks": merged["blocks"], "words": merged["words"],
            "boundary_flags": merged["boundary_flags"], "language_check": tr.language_check(language, reader),
            "language": reader.language if language == "auto" else language, "stats": reader.stats,
            "wall_s": round(time.monotonic() - t0, 1)}


# ── scoring ────────────────────────────────────────────────────────────────

def score(fx: dict, res: dict) -> dict:
    lang = fx["lang"]
    ref, ref_t, ref_unit, edges = [], [], [], []
    for k, s in enumerate(fx["spans"]):
        if s["ref"]:
            edges.append((len(ref), len(ref) + len(s["ref"]) - 1, s["quiet"]))
        for j, tok in enumerate(s["ref"]):
            ref.append(tok)
            ref_t.append(None if s["times"] is None else s["times"][j])
            ref_unit.append(k)
    hyp, hyp_t, hyp_p = [], [], []
    for seg in res["segments"]:
        for w in seg["words"]:
            for tok in tokens_of(w["word"], lang):
                hyp.append(tok)
                hyp_t.append(w["start"] * 1000)
                hyp_p.append(w["p"])
    s, d, i, pairs = speechlib.align_words(ref, hyp)
    matched_ref = {a for a, _ in pairs}
    # a substituted reference token is one aligned to a different hypothesis
    # token; align_words gives only counts, so split deletions per unit by
    # re-walking the alignment
    dels_by = _deletions(ref, hyp)
    quiet_units = {k for k, sp in enumerate(fx["spans"]) if sp["quiet"]}
    ref_quiet = sum(1 for u in ref_unit if u in quiet_units)
    del_quiet = sum(1 for a in dels_by if ref_unit[a] in quiet_units)
    dset = set(dels_by)
    gap = fx["gap"]
    fp = sum(1 for t in hyp_t if gap and gap[0] + 300 <= t < gap[1] - 300)
    errs = sorted(abs(hyp_t[b] - ref_t[a]) for a, b in pairs if ref_t[a] is not None)
    # hypothesis tokens far from any speech unit (timestamps that lie outside the speech)
    spans = [(sp["start"] - 500, sp["end"] + 500) for sp in fx["spans"]]
    outside = sum(1 for t in hyp_t if not any(lo <= t < hi for lo, hi in spans))
    low = sum(1 for p in hyp_p if p < 0.5)
    out = {"ref": len(ref), "hyp": len(hyp), "sub": s, "del": d, "ins": i,
           "error_rate": round((s + d + i) / max(1, len(ref)), 4),
           "del_quiet": del_quiet, "ref_quiet": ref_quiet,
           "del_loud": d - del_quiet, "ref_loud": len(ref) - ref_quiet,
           "first_token_lost": sum(1 for a, _, _ in edges if a in dset),
           "last_token_lost": sum(1 for _, b, _ in edges if b in dset),
           "first_token_lost_quiet": sum(1 for a, _, q in edges if q and a in dset),
           "false_positive_in_gap": fp, "outside_speech": outside, "low_confidence": low,
           "unit_missed": sum(1 for k in range(len(fx["spans"])) if not any(ref_unit[a] == k for a in matched_ref))}
    if errs:
        out["median_ms"] = statistics.median(errs)
        out["p95_ms"] = errs[min(len(errs) - 1, int(0.95 * (len(errs) - 1) + 0.5))]
    return out


def _deletions(ref, hyp) -> List[int]:
    """Indices of reference tokens deleted in a minimum-edit alignment."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for a in range(n + 1):
        d[a][0] = a
    for b in range(m + 1):
        d[0][b] = b
    for a in range(1, n + 1):
        ra, row, prev = ref[a - 1], d[a], d[a - 1]
        for b in range(1, m + 1):
            row[b] = min(prev[b] + 1, row[b - 1] + 1, prev[b - 1] + (ra != hyp[b - 1]))
    a, b, out = n, m, []
    while a > 0 or b > 0:
        if a > 0 and b > 0 and d[a][b] == d[a - 1][b - 1] + (ref[a - 1] != hyp[b - 1]):
            a, b = a - 1, b - 1
        elif a > 0 and d[a][b] == d[a - 1][b] + 1:
            out.append(a - 1)
            a -= 1
        else:
            b -= 1
    return out


# ── configurations compared (S4 review §3 A) ───────────────────────────────

# The less aggressive VAD tried for Include quiet speech and rejected (§3 A):
# lower speech/silence thresholds and more padding than Silero's defaults.
SENSITIVE_VAD = {"threshold": 0.3, "neg_threshold": 0.15, "min_silence_duration_ms": 2000, "speech_pad_ms": 600}

CONFIGS = {
    "vad_default":    {"vad_filter": True, "vad_parameters": None, "audio_filter": None},
    "vad_default_as_written": {"vad_filter": True, "vad_parameters": None, "audio_filter": None, "simplified": False},
    "vad_off":        {"vad_filter": False, "vad_parameters": None, "audio_filter": None},
    "vad_sensitive":  {"vad_filter": True, "vad_parameters": SENSITIVE_VAD, "audio_filter": None},
    "norm_vad":       {"vad_filter": True, "vad_parameters": None, "audio_filter": asr.QUIET_FILTER},  # = Include quiet speech
    "norm_sensitive": {"vad_filter": True, "vad_parameters": SENSITIVE_VAD, "audio_filter": asr.QUIET_FILTER},
    "speechnorm_sensitive": {"vad_filter": True, "vad_parameters": SENSITIVE_VAD,
                             "audio_filter": "speechnorm=e=25:r=0.0001:l=1:p=0.9"},
}


def cmd_quiet(a):
    if a.lang == "en":
        m = english(3.0)
    elif a.lang == "zh":
        m = fleurs("cmn_hans_cn", a.units or 20, "zh")          # real speech: text truth only
    else:
        m = mandarin(a.units or 40)                               # zh_tts: synthetic, with word times
    language = "en" if a.lang == "en" else "zh"
    out = open(a.out, "a", encoding="utf-8") if a.out else None
    conds = a.conditions.split(",") if a.conditions else list(CONDITIONS)
    cfgs = a.configs.split(",") if a.configs else list(CONFIGS)
    for cond in conds:
        fx = build(m, cond, f"quiet_{a.lang}")
        for name in cfgs:
            res = transcribe(fx["wav"], a.model, language, **CONFIGS[name])
            row = {"lang": a.lang, "model": a.model, "condition": cond, "config": name, **score(fx, res),
                   "wall_s": res["wall_s"]}
            print(json.dumps(row, ensure_ascii=False), flush=True)
            if out:
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()


def cmd_fleurs(a):
    """Accuracy on real speech: one long assembly per language (crosses a
    600 s block boundary for Chinese), Detect automatically and the language
    chosen, Standard quality."""
    rows = []
    for config, lang, n in (("cmn_hans_cn", "zh", None), ("ms_my", "ms", None)):
        m = fleurs(config, n, lang)
        fx = build(m, "normal", f"fleurs_{lang}")
        for language in ("auto", lang):
            for cfg in a.configs.split(","):
                res = transcribe(fx["wav"], a.model, language, **CONFIGS[cfg])
                sc = score(fx, res)
                row = {"set": config, "clips": len(m.units), "audio_s": round(fx["duration_s"], 1), "model": a.model,
                       "language": language, "config": cfg, "detected": res["language_check"], **sc,
                       "blocks": len(res["blocks"]), "boundary_flags": res["boundary_flags"],
                       "zero_length_words": res["stats"].get("zero_length_words"), "wall_s": res["wall_s"]}
                if a.dump:
                    Path(a.dump).mkdir(parents=True, exist_ok=True)
                    (Path(a.dump) / f"{config}_{language}_{cfg}_{a.model}.json").write_text(
                        json.dumps({"fixture": {k: v for k, v in fx.items() if k != "wav"}, "result": res},
                                   ensure_ascii=False, default=str), encoding="utf-8")
                print(json.dumps(row, ensure_ascii=False), flush=True)
                rows.append(row)
    if a.out:
        with open(a.out, "a", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def cmd_detect(a):
    """The language check alone (asr_worker.check_language, in-process with the
    real engine) on single clips: FLEURS zh/ms and SAPI English."""
    sys.path.insert(0, str(Path(tr.WORKER).parent))
    import asr_worker
    use_real_models()
    info = asr.model_info("faster-whisper", a.model)
    eng = asr_worker.FasterWhisperEngine({"model_dir": info["path"], "threads": 12})
    req = {"vad_parameters": None, "languages": list(asr.LANGUAGES)}
    sets = []
    import fetch_fleurs
    data = fetch_fleurs.load()
    for config, lang in (("cmn_hans_cn", "zh"), ("ms_my", "ms")):
        sets += [(lang, c["file"].name, read_audio(c["file"])) for c in data[config]]
    for k in range(12):
        wav, _ = speechlib.synthesize(speechlib.script_with_pauses(0.25, seed=100 + k))
        sets.append(("en", wav.name, read_audio(wav)))
    out = open(a.out, "a", encoding="utf-8") if a.out else None
    for lang, name, x in sets:
        found = asr_worker.check_language(eng, x, req)
        top, p, probs = found if found else (None, None, {})
        second = sorted(probs.items(), key=lambda kv: -kv[1])[1:3]
        row = {"truth": lang, "clip": name, "seconds": round(len(x) / SR, 1), "detected": top,
               "probability": None if p is None else round(p, 4), "truth_probability": round(probs.get(lang, 0.0), 4),
               "next": [[c, round(q, 4)] for c, q in second], "model": a.model}
        print(json.dumps(row), flush=True)
        if out:
            out.write(json.dumps(row) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("quiet")
    q.add_argument("--lang", choices=("en", "zh", "zh_tts"), default="en")
    q.add_argument("--units", type=int, default=0, help="sentences/clips (zh: 20, zh_tts: 40)")
    q.add_argument("--conditions", default="")
    q.add_argument("--configs", default="")
    f = sub.add_parser("fleurs")
    f.add_argument("--configs", default="vad_default")
    f.add_argument("--dump", default="")
    d = sub.add_parser("detect")
    for p in (q, f, d):
        p.add_argument("--model", default="whisper_base")
        p.add_argument("--out", default="")
    a = ap.parse_args()
    {"quiet": cmd_quiet, "fleurs": cmd_fleurs, "detect": cmd_detect}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
