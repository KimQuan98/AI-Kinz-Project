"""
Include quiet speech (S4 review §3) — the ASR-only audio preparation (the VAD
keeps faster-whisper's defaults, asr.QUIET_VAD is None), always
run (FFmpeg only; the real engine's effect is measured in
tests/test_asr_multilingual.py and tests/asr_eval.py).

The filter (asr.QUIET_FILTER) runs inside transcribe.decode_args on the
temporary 16 kHz PCM; the user's file is only read. On a signal of loud and
quiet bursts over a low noise floor:
  * no delay: same length, onsets and sample-level alignment unchanged
    (a shifted PCM would shift every word timestamp)
  * quiet bursts are raised by at least 10 dB and the loud-to-quiet difference
    (25 dB) shrinks below 12 dB
  * no clipping (peak below 0 dBFS)
  * the noise floor between bursts is not raised past the filter's own
    maximum gain (no unbounded amplification of background noise)
  * the source file is byte-identical afterwards
"""
import hashlib
import subprocess

import numpy as np
import pytest

from processors import FFMPEG
from studio_api.video import asr, transcribe as tr

SR = 16_000


def _db(x):
    return 20 * np.log10(max(float(x), 1e-12))


def _rms(x):
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


@pytest.fixture(scope="module")
def bursts(tmp_path_factory):
    """2 s bursts (a 3-tone 'voice' with a syllable-rate envelope): loud
    (−20 dBFS) and quiet (−45 dBFS) alternating, 1.5 s gaps of noise at
    −70 dBFS, 44.1 kHz stereo (decode_args downmixes and resamples)."""
    d = tmp_path_factory.mktemp("quiet")
    rng = np.random.default_rng(7)
    sr = 44_100
    parts, marks, t = [], [], 0
    for k in range(8):
        n = int(2.0 * sr)
        tt = np.arange(n) / sr
        voice = sum(np.sin(2 * np.pi * f * tt) for f in (180, 360, 540)) * (0.5 + 0.5 * np.sin(2 * np.pi * 4 * tt))
        level = -20 if k % 2 == 0 else -45
        voice = voice / _rms(voice) * 10 ** (level / 20)
        gap = np.zeros(int(1.5 * sr))
        marks.append((t / sr, level))
        parts += [voice, gap]
        t += n + len(gap)
    x = np.concatenate(parts)
    x = x + rng.standard_normal(len(x)) * 10 ** (-70 / 20)
    stereo = np.stack([x, x * 0.9], axis=1)
    path = d / "bursts.wav"
    pcm = (np.clip(stereo, -1, 1) * 32767).astype("<i2").tobytes()
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(sr), "-ac", "2", "-i", "-", str(path)],
                   input=pcm, check=True)
    return path, marks


def _decode(src, out, flt):
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", *tr.decode_args(src, out, flt)], check=True)
    return np.fromfile(out, dtype="<i2").astype(np.float32) / 32768.0


def test_filter_keeps_alignment_raises_quiet_speech_and_does_not_clip(bursts, tmp_path):
    src, marks = bursts
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    plain = _decode(src, tmp_path / "plain.pcm", None)
    quiet = _decode(src, tmp_path / "quiet.pcm", asr.QUIET_FILTER)
    assert len(plain) == len(quiet)                                       # no added or lost samples
    # sample-level alignment: the best lag of the cross-correlation is 0
    seg = slice(int(3.5 * SR), int(5.5 * SR))                             # inside a quiet burst
    lags = range(-64, 65)
    xc = [abs(float(np.dot(plain[seg], np.roll(quiet, -lag)[seg]))) for lag in lags]
    assert list(lags)[int(np.argmax(xc))] == 0
    gains, after = {}, {}
    for start, level in marks:
        a, b = int((start + 0.25) * SR), int((start + 1.75) * SR)
        gains.setdefault(level, []).append(_db(_rms(quiet[a:b])) - _db(_rms(plain[a:b])))
        after.setdefault(level, []).append(_db(_rms(quiet[a:b])))
    assert min(gains[-45]) >= 10, gains                                    # quiet bursts raised
    # the 25 dB difference between loud and quiet passages is reduced below 12 dB
    assert min(after[-20]) - max(after[-45]) <= 12, after
    assert float(np.abs(quiet).max()) < 0.999                              # no clipping
    # the noise floor in the gaps: raised by no more than the filter's maximum gain (m=20 → 26 dB)
    gap = slice(int(2.4 * SR), int(3.1 * SR))
    assert _db(_rms(quiet[gap])) - _db(_rms(plain[gap])) <= 26.1
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before          # the user's file is untouched


def test_without_the_option_the_pcm_is_the_plain_decode(bursts, tmp_path):
    src, _ = bursts
    args = tr.decode_args(src, tmp_path / "x.pcm", None)
    assert "-af" not in args and args[args.index("-ac") + 1] == "1" and args[args.index("-ar") + 1] == str(SR)
    assert asr.audio_filter(False) is None and asr.vad_parameters(False) is None
    assert asr.audio_filter(True) == asr.QUIET_FILTER and asr.vad_parameters(True) is None   # default VAD (measured)
