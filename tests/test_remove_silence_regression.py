"""
VideoProcessor.remove_silence release gate (PHASE3_M8_PLAN.md §2.8, §4 S2, I1).

Generated clips: a 1 kHz tone at -12 dBFS where there is "speech", digital
silence elsewhere, and 30 fps frame-numbered video (tests/renderlib.py
pattern frames), encoded to MP4 (H.264 + AAC).

Two kinds of case:
  * speech-containing (a)-(d): the output is cut. Its duration follows the
    padded union: K_i = [max(0, a_i - p), min(D, b_i + p)] around each
    non-silent interval S_i = [a_i, b_i] (silences shorter than min_duration
    stay inside it), overlapping pieces merged, pieces without speech
    dropped; E = |union K_i|;
  * without speech to cut (e), (f), (h): a byte-identical copy through the
    function's existing copy rules (no audio; no silence detected; no piece
    left). (e), all silence, is the one behaviour change (Q3): today it
    writes a 0.15 s padding-only file.
  (g), audio without video, is outside what the function handles: it must
    fail as it did before S2, returning False and leaving no output file.

FFmpeg's silence_start / silence_end lines for every input are recorded.
Set AIKINZ_M8_EVIDENCE=<file.json> to write them, with each case's result.
"""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import numpy as np
import pytest

import renderlib as rl
from processors import FFMPEG, VideoProcessor

FPS = 30
SR = 48000
TONE = 10 ** (-12 / 20)          # -12 dBFS
FRAME = 1 / FPS
AAC_FRAME = 1024 / SR
EVIDENCE = {}

# name: (duration, tone intervals, padding, min_duration, streams)
CASES = {
    "a_silence_start_middle_end": (6.0, [(1.0, 2.5), (3.5, 4.5)], 0.15, 0.5, "va"),
    "b_tone_from_start_to_end":   (5.0, [(0.0, 2.0), (3.0, 5.0)], 0.15, 0.5, "va"),
    "c_short_gap_kept":           (6.0, [(1.0, 2.0), (2.3, 3.0), (4.0, 5.0)], 0.15, 0.5, "va"),
    "d_overlap_merged":           (5.0, [(0.5, 2.0), (2.6, 4.0)], 0.4, 0.5, "va"),
    "e_all_silence":              (3.0, [], 0.15, 0.5, "va"),
    "f_no_audio":                 (3.0, [], 0.15, 0.5, "v"),
    "g_audio_no_video":           (5.0, [(0.0, 2.0), (3.0, 5.0)], 0.15, 0.5, "a"),
    "h_no_long_silence":          (3.0, [(0.0, 1.0), (1.3, 3.0)], 0.15, 0.5, "va"),
}
SPEECH = ["a_silence_start_middle_end", "b_tone_from_start_to_end", "c_short_gap_kept", "d_overlap_merged"]
COPY = ["e_all_silence", "f_no_audio", "h_no_long_silence"]


def nonsilent(tones, min_dur):
    """S_i: tone intervals joined across silences shorter than min_duration."""
    out = []
    for a, b in sorted(tones):
        if out and a - out[-1][1] < min_dur:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def padded_union(D, tones, p, min_dur):
    ks = sorted((max(0.0, a - p), min(D, b + p)) for a, b in nonsilent(tones, min_dur))
    merged = []
    for a, b in ks:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def make_clip(d: Path, name, D, tones, streams) -> Path:
    n = round(D * FPS)
    x = np.zeros(round(D * SR), np.float32)
    for a, b in tones:
        i, j = round(a * SR), round(b * SR)
        t = np.arange(j - i) / SR
        x[i:j] = TONE * np.sin(2 * np.pi * 1000 * t)
    wav = rl.write_wav(d / f"{name}.wav", np.stack([x, x], 1), SR)
    path = d / f"{name}.{'m4a' if streams == 'a' else 'mp4'}"
    if streams == "a":
        subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "192k", str(path)],
                       check=True)
    else:
        rl.encode_frames(path, (rl.pattern_frame(i, 1) for i in range(n)), rl.PW, rl.PH, f"{FPS}/1",
                         audio=wav if "a" in streams else None)
    return path


def silencedetect(path: Path, noise_db=-35, d=0.5):
    """FFmpeg's own lines, and (start, end) pairs (end None if never reported)."""
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-af",
                        f"silencedetect=n={noise_db}dB:d={d}", "-f", "null", "-"], capture_output=True, text=True)
    # FFmpeg's own lines ("[Parsed_silencedetect_0 @ 0x...] silence_start: 1.5"), without the
    # instance prefix; other stderr lines (such as the input file name) are left out
    lines = [l[l.index("silence_"):].strip() for l in r.stderr.splitlines()
             if "silencedetect" in l and "@" in l and ("silence_start:" in l or "silence_end:" in l)]
    pairs, cur = [], None
    for l in lines:
        m = re.search(r"silence_start:\s*(-?[\d.]+)", l)
        if m:
            cur = float(m.group(1))
        m = re.search(r"silence_end:\s*([\d.]+)", l)
        if m:
            pairs.append((cur, float(m.group(1))))
            cur = None
    if cur is not None:
        pairs.append((cur, None))
    return lines, pairs


def streams_of(path: Path):
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True)
    return {"v": " Video: " in r.stderr, "a": " Audio: " in r.stderr}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def run_case(tmp_path_factory):
    d = tmp_path_factory.mktemp("remove_silence")
    done = {}

    def _run(name):
        if name not in done:
            D, tones, p, min_dur, streams = CASES[name]
            src = make_clip(d, name, D, tones, streams)
            out = d / f"{name}_out{src.suffix}"
            lines, _ = silencedetect(src, d=min_dur)
            try:
                rv, err = VideoProcessor.remove_silence(str(src), str(out), threshold_db=-35.0,
                                                        min_duration=min_dur, padding=p), None
            except Exception as e:          # recorded, then the assertions decide
                rv, err = None, f"{type(e).__name__}: {e}"
            ev = {"duration": D, "tones": tones, "padding": p, "min_duration": min_dur, "streams": streams,
                  "input_silencedetect": lines, "returned": rv, "exception": err,
                  "output_exists": out.exists(), "output_bytes": out.stat().st_size if out.exists() else 0}
            if out.exists():
                ev["output_identical_copy"] = sha(out) == sha(src)
                ev["output_streams"] = streams_of(out)
                if ev["output_streams"]["a"]:
                    ev["output_silencedetect"] = silencedetect(out, d=0.05)[0]
                    ev["output_audio_s"] = round(len(rl.read_audio(out)) / SR, 4)
                if ev["output_streams"]["v"]:
                    ev["output_video_frames"] = len(rl.read_gray(out))
            if CASES[name][1] and streams == "va" and name in SPEECH:
                ev["expected_pieces"] = padded_union(D, tones, p, min_dur)
                ev["expected_duration"] = round(sum(b - a for a, b in ev["expected_pieces"]), 4)
            EVIDENCE[name] = ev
            done[name] = (src, out, rv, err)
        return done[name]
    return _run


def test_expected_durations_follow_the_plan():
    """The plan's worked example (a): K = [0.85, 2.65] ∪ [3.35, 4.65], E = 3.10 s."""
    D, tones, p, m, _ = CASES["a_silence_start_middle_end"]
    assert padded_union(D, tones, p, m) == [(0.85, 2.65), (3.35, 4.65)]
    D, tones, p, m, _ = CASES["d_overlap_merged"]
    k = padded_union(D, tones, p, m)
    assert len(k) == 1 and abs(sum(b - a for a, b in k) - 4.3) < 1e-9      # the union, not the sum (4.5)


def test_the_silence_parser_reads_ffmpeg(run_case):
    """Guard: the output checks below rely on silencedetect() finding silences at all."""
    src, *_ = run_case("a_silence_start_middle_end")
    _, pairs = silencedetect(src)
    want = [(0.0, 1.0), (2.5, 3.5), (4.5, 6.0)]
    assert len(pairs) == len(want), pairs
    for (s, e), (ws, we) in zip(pairs, want):
        assert abs(s - ws) < 0.01 and e is not None and abs(e - we) < 0.01, pairs


@pytest.mark.parametrize("name", SPEECH)
def test_speech_cases_cut_to_the_padded_union(run_case, name):
    src, out, rv, err = run_case(name)
    D, tones, p, min_dur, streams = CASES[name]
    pieces = padded_union(D, tones, p, min_dur)
    E, n = sum(b - a for a, b in pieces), len(pieces)
    assert err is None, err
    assert rv is True and out.exists(), f"returned {rv!r}, output exists {out.exists()}"
    assert sha(out) != sha(src)
    have = streams_of(out)
    assert have == streams_of(src) == {"v": True, "a": True}
    # stream durations
    frames = rl.decode_all(out)
    v_dur = len(frames) / FPS
    a_dur = len(rl.read_audio(out)) / SR
    assert abs(v_dur - E) <= n * FRAME + 1e-6, (v_dur, E)
    assert abs(a_dur - E) <= n * FRAME + AAC_FRAME + 1e-6, (a_dur, E)
    # no padding-only piece; no silence longer than the padding allows
    _, sil = silencedetect(out, d=0.05)
    for s, e in sil:
        e = a_dur if e is None else e
        if s <= 0.01:
            assert e - s <= p + FRAME + 1e-6, f"start silence {s}-{e}"
        elif e >= a_dur - 0.01:
            assert e - s <= p + FRAME + 1e-6, f"end silence {s}-{e}"
        else:
            assert e - s <= 2 * p + FRAME + 1e-6, f"inner silence {s}-{e}"
    # frames: increasing source numbers, each once, all inside a kept piece
    idx = [k for _, k in frames]
    assert all(b > a for a, b in zip(idx, idx[1:])), "a source frame is repeated or out of order"
    for k in idx:
        t = k / FPS
        assert any(a - FRAME - 1e-6 <= t <= b + 1e-6 for a, b in pieces), f"frame {k} outside the kept pieces"


@pytest.mark.parametrize("name", COPY)
def test_cases_without_speech_to_cut_are_identical_copies(run_case, name):
    src, out, rv, err = run_case(name)
    assert err is None, err
    assert rv is True
    assert out.exists() and sha(out) == sha(src), \
        f"not an identical copy ({out.stat().st_size if out.exists() else 0} bytes vs {src.stat().st_size})"


def test_audio_without_video_fails_and_leaves_no_output(run_case):
    """(g): outside what the function handles. It fails as before S2: returns False and
    leaves no output file (S2 review: the empty file FFmpeg leaves is removed)."""
    src, out, rv, err = run_case("g_audio_no_video")
    assert "g_audio_no_video" in EVIDENCE
    assert err is None, err
    assert rv is False, f"returned {rv!r}"
    assert not out.exists(), f"output left behind ({out.stat().st_size} bytes)"


def test_zz_write_evidence():
    """Writes the recorded FFmpeg lines and results when AIKINZ_M8_EVIDENCE names a file."""
    target = os.environ.get("AIKINZ_M8_EVIDENCE")
    if not target:
        pytest.skip("AIKINZ_M8_EVIDENCE not set")
    r = subprocess.run([FFMPEG, "-hide_banner", "-version"], capture_output=True, text=True)
    Path(target).write_text(json.dumps({"ffmpeg": r.stdout.splitlines()[0], "cases": EVIDENCE}, indent=1),
                            encoding="utf-8")
