"""
The REAL engine (PHASE3_M6_PLAN.md §10.1, §10.2) — skipped unless the ASR
lock is installed and AIKINZ_TEST_ASR names an installed model, e.g.

    set AIKINZ_TEST_ASR=whisper_base
    .venv\\Scripts\\python -m pytest tests/test_asr_real.py

Models are read (never written) from AIKINZ_TEST_ASR_MODELS, default
~/.aikinz/models (installed through the Model Center). Speech fixtures are
spoken by Windows SAPI at test time (tests/speechlib.py) and never committed.

  * no PyAV decoding: with faster_whisper.transcribe.decode_audio and av.open
    patched to raise, a float32-array transcription succeeds; the same call
    with a file path triggers the patch (negative control)
  * word_timestamps=True: every segment with text has words, each inside it
  * gates (Q4) on the 10-minute fixture through the real job: median
    |Δstart| ≤ 150 ms, 95th percentile ≤ 400 ms, WER ≤ 10 % (whisper_base)
  * language: Automatic gives en; a chosen language is used as given
  * non-speech: music and noise give no text, or only segments flagged as
    no-speech
  * real blocks on the 21-minute continuous assembly: no ground-truth word
    lost or duplicated within ±30 s of each stride, and the gates there
"""
import json
import os
import statistics
import subprocess
import sys
from pathlib import Path

import pytest

import speechlib
from conftest import BASE, file_tuple
from studio_api import models
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import Worker
from studio_api.video import asr, transcribe as tr

MODEL = os.environ.get("AIKINZ_TEST_ASR")
REAL_MODELS = Path(os.environ.get("AIKINZ_TEST_ASR_MODELS") or (Path.home() / ".aikinz" / "models"))

pytestmark = [
    pytest.mark.skipif(not MODEL, reason="set AIKINZ_TEST_ASR=<model> to run the real engine"),
    pytest.mark.skipif(not speechlib.available(), reason="SAPI speech fixtures need Windows"),
]

GATES = {"median_ms": 150, "p95_ms": 400, "wer": 0.10}
RESULTS = Path(os.environ.get("AIKINZ_ASR_RESULTS") or (Path(__file__).parent / "_asr_results.json"))


def _record(key, value):
    data = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
    data[key] = value
    RESULTS.write_text(json.dumps(data, indent=1))


@pytest.fixture(scope="module")
def real_models():
    st = asr.faster_whisper_status()
    if not st["tested_combination"]:
        pytest.skip(st["reason"])
    return REAL_MODELS


@pytest.fixture
def use_real_models(real_models, monkeypatch):
    monkeypatch.setattr(models, "models_dir", lambda: real_models)
    if not models.is_bundle_installed(MODEL):
        pytest.skip(f"{MODEL} is not installed in {real_models}")
    return real_models


@pytest.fixture
def worker():
    w = Worker()
    yield w
    w.conn.close()


def drain(w):
    while (row := repo.claim_next(w.conn, include_types=[tr.TYPE])) is not None:
        w.run_one(row)


def transcribe_file(u, w, path, **kw):
    pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "ASR", "kind": "video"}).get_json()["project"]["id"]
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    mid = r.get_json()["media"]["id"]
    body = {"engine": "faster-whisper", "model": MODEL, "language": "auto", "quality": "standard",
            "vad_filter": True, **kw}
    r = u.post(f"/api/v2/media/{mid}/transcribe", base_url=BASE, json=body)
    assert r.status_code == 202, r.get_json()
    drain(w)
    out = u.get(f"/api/v2/media/{mid}/transcript", base_url=BASE).get_json()
    assert out["job"]["status"] == "completed", out["job"]
    return out["transcript"]["result"]


def score(truth, res, window=None):
    """(wer, errors_ms, (subs, dels, ins), pairs) of hypothesis words against
    the SAPI ground truth, optionally only inside [lo, hi) ms."""
    hw = [w for s in res["segments"] for w in s["words"]]
    ref_tokens, ref_t = [], []
    for word, t in truth:
        for x in speechlib.norm_words(word):
            ref_tokens.append(x)
            ref_t.append(t)
    hyp_tokens, hyp_t = [], []
    for w in hw:
        for x in speechlib.norm_words(w["word"]):
            hyp_tokens.append(x)
            hyp_t.append(w["start"] * 1000)
    s, d, i, pairs = speechlib.align_words(ref_tokens, hyp_tokens)
    if window:
        lo, hi = window
        inside = [k for k, t in enumerate(ref_t) if lo <= t < hi]
        ins_set = set(inside)
        matched = {a for a, _ in pairs}
        dels = sum(1 for k in inside if k not in matched and not _subst(k, pairs, ref_tokens))
        # inserted hypothesis words inside the window that repeat a neighbour
        mh = {b for _, b in pairs}
        dups = sum(1 for j, t in enumerate(hyp_t) if lo <= t < hi and j not in mh
                   and ((j > 0 and hyp_tokens[j - 1] == hyp_tokens[j]) or
                        (j + 1 < len(hyp_tokens) and hyp_tokens[j + 1] == hyp_tokens[j])))
        errs = sorted(abs(hyp_t[b] - ref_t[a]) for a, b in pairs if a in ins_set)
        return {"words": len(inside), "lost": dels, "duplicated": dups, "errors_ms": errs}
    errs = sorted(abs(hyp_t[b] - ref_t[a]) for a, b in pairs)
    return {"wer": (s + d + i) / max(1, len(ref_tokens)), "errors_ms": errs, "subs": s, "dels": d, "ins": i,
            "ref_words": len(ref_tokens), "hyp_words": len(hyp_tokens)}


def _subst(k, pairs, ref):
    return False


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * (len(xs) - 1) + 0.5))]


# ── no PyAV decoding ───────────────────────────────────────────────────────

def test_no_pyav_decoding(use_real_models, monkeypatch):
    import av
    import numpy as np
    import faster_whisper.audio as fwa
    import faster_whisper.transcribe as fwt
    from faster_whisper import WhisperModel
    wav, truth = speechlib.synthesize(speechlib.script_with_pauses(0.3, seed=11))
    pcm = subprocess.run([__import__("processors").FFMPEG, "-loglevel", "error", "-i", str(wav), "-f", "s16le",
                          "-ac", "1", "-ar", "16000", "-"], capture_output=True, check=True).stdout
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / np.float32(32768.0)
    assert audio.dtype == np.float32 and audio.ndim == 1
    model = WhisperModel(str(models.installed_bundle_path(MODEL)), device="cpu", compute_type="int8",
                         cpu_threads=4, local_files_only=True)
    calls = []

    def boom(*a, **k):
        calls.append(a)
        raise RuntimeError("PyAV was used")
    monkeypatch.setattr(fwt, "decode_audio", boom)
    monkeypatch.setattr(av, "open", boom)
    segs, info = model.transcribe(audio, word_timestamps=True, language="en")
    text = " ".join(s.text for s in segs)
    assert len(text.split()) > 10 and calls == []
    # negative control 1: a path goes to decode_audio, which the patch catches
    with pytest.raises(RuntimeError, match="PyAV was used"):
        list(model.transcribe(str(wav), word_timestamps=True)[0])
    # negative control 2: the real decode_audio with only av.open patched
    monkeypatch.setattr(fwt, "decode_audio", fwa.decode_audio)
    with pytest.raises(RuntimeError, match="PyAV was used"):
        list(model.transcribe(str(wav), word_timestamps=True)[0])
    assert len(calls) == 2


def test_the_worker_blocks_pyav_itself(use_real_models, tmp_path):
    """The child replaces decode_audio before use: a path request would fail."""
    src = Path(tr.WORKER).read_text(encoding="utf-8")
    assert "fwt.decode_audio = _no_pyav" in src and "word_timestamps=True" in src


# ── the 10-minute fixture: gates ───────────────────────────────────────────

@pytest.fixture(scope="module")
def ten_minutes():
    return speechlib.synthesize(speechlib.script_with_pauses(10, seed=1))


def test_word_timestamps_and_gates_on_ten_minutes(use_real_models, make_user, worker, ten_minutes):
    wav, truth = ten_minutes
    u = make_user()
    res = transcribe_file(u, worker, wav)
    assert res["word_timestamps"] is True and res["language"] == "en"
    for s in res["segments"]:
        if s["text"].strip():
            assert s["words"]
            for w in s["words"]:
                assert s["start"] <= w["start"] < w["end"] <= s["end"]
    sc = score(truth, res)
    med, p95 = statistics.median(sc["errors_ms"]), pct(sc["errors_ms"], 0.95)
    _record(f"gates_{MODEL}", {"wer": round(sc["wer"], 4), "median_ms": med, "p95_ms": p95,
                               "ref_words": sc["ref_words"], "hyp_words": sc["hyp_words"],
                               "subs": sc["subs"], "dels": sc["dels"], "ins": sc["ins"],
                               "audio_s": res["duration_s"], "stats": res["stats"]})
    assert med <= GATES["median_ms"] and p95 <= GATES["p95_ms"], (med, p95)
    if MODEL == "whisper_base":
        assert sc["wer"] <= GATES["wer"], sc["wer"]


# ── language ───────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def short_clip():
    return speechlib.synthesize(speechlib.script_with_pauses(0.5, seed=3))


def test_automatic_language_is_english(use_real_models, make_user, worker, short_clip):
    res = transcribe_file(make_user(), worker, short_clip[0])
    assert res["requested_language"] == "auto" and res["language"] == "en"
    assert res["language_probability"] > 0.5


def test_a_chosen_language_is_used_as_given(use_real_models, make_user, worker, short_clip):
    u = make_user()
    res = transcribe_file(u, worker, short_clip[0], language="en")
    assert res["requested_language"] == "en" and res["language"] == "en" and res["language_probability"] is None
    res = transcribe_file(u, worker, short_clip[0], language="de")
    assert res["requested_language"] == "de" and res["language"] == "de"


def test_second_language_detection_needs_a_second_voice():
    import subprocess as sp
    out = sp.run(["powershell", "-NoProfile", "-Command",
                  "Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer)"
                  ".GetInstalledVoices() | % { $_.VoiceInfo.Culture.Name }"], capture_output=True, text=True).stdout
    if all(c.strip().startswith("en") for c in out.split()):
        pytest.skip("only English SAPI voices are installed: detection of another language is not tested")


# ── non-speech ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("kind", ["music", "noise"])
def test_non_speech_gives_no_text(use_real_models, make_user, worker, tmp_path, kind):
    wav = speechlib.music_wav(tmp_path / f"{kind}.wav", 40, kind)
    res = transcribe_file(make_user(), worker, wav)
    texts = [s for s in res["segments"] if s["text"].strip()]
    flagged = [s for s in texts if (s["no_speech_prob"] or 0) >= 0.6]
    _record(f"nonspeech_{kind}_{MODEL}", {"segments": len(texts), "flagged": len(flagged),
                                         "text": " ".join(s["text"] for s in texts)[:200]})
    assert len(texts) == len(flagged), [s["text"] for s in texts]


# ── 21-minute continuous speech across both strides ────────────────────────

def test_continuous_speech_across_block_boundaries(use_real_models, make_user, worker):
    # the script's length is an estimate (SAPI speaks ~5 % faster), so ask
    # for 23 min and check the real length: > 1230 s makes 3 blocks
    wav, truth = speechlib.synthesize(speechlib.script_continuous(23, seed=5))
    starts = [t for _, t in truth]
    assert starts[-1] > 1_260_000, starts[-1]
    # no pause within ±20 s of either stride: start-to-start spacing includes
    # the word itself (SAPI speaks e.g. "repaired" in ~1.3 s), so the bound
    # is 1.5 s — a full-stop pause would add ≥ 0.5 s on top of the word
    for stride in (600_000, 1_200_000):
        near = [t for t in starts if stride - 20_000 <= t <= stride + 20_000]
        assert near and max(b - a for a, b in zip(near, near[1:])) < 1_500
    res = transcribe_file(make_user(), worker, wav)
    assert len(res["blocks"]) == 3
    report = {"boundaries": [{k: b[k] for k in ("cut_after", "cut_method", "reliable", "risk", "counts")}
                             for b in res["blocks"][:-1]]}
    for stride in (600_000, 1_200_000):
        w = score(truth, res, window=(stride - 30_000, stride + 30_000))
        med, p95 = statistics.median(w["errors_ms"]), pct(w["errors_ms"], 0.95)
        report[str(stride // 1000)] = {"words": w["words"], "lost": w["lost"], "duplicated": w["duplicated"],
                                       "median_ms": med, "p95_ms": p95}
    whole = score(truth, res)
    report["wer"] = round(whole["wer"], 4)
    _record(f"continuous21_{MODEL}", report)
    for stride in ("600", "1200"):
        r = report[stride]
        assert r["lost"] == 0 and r["duplicated"] == 0, report
        assert r["median_ms"] <= GATES["median_ms"] and r["p95_ms"] <= GATES["p95_ms"], report
