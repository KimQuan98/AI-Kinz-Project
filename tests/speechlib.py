"""
Speech fixtures made at test time with Windows SAPI (System.Speech;
PHASE3_M6_PLAN.md §10.1, C12). Nothing generated here is committed: files go
to a cache folder under the system temp directory.

synthesize(ssml, path) writes a 16 kHz mono 16-bit WAV and returns the
ground truth: [(word, start_ms)] from SpeakProgress (the audio position of
each word as SAPI speaks it).

Scripts:
  script_10min()        sentences with commas and 0.4 / 0.8 / 2 s pauses
  script_continuous(n)  speech with NO pause (for the block-boundary test)
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Tuple

CACHE = Path(tempfile.gettempdir()) / "aikinz_speech_fixtures"

_PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$src = @'
using System;
using System.Collections.Generic;
using System.Speech.Synthesis;
using System.Speech.AudioFormat;
public static class AikinzSpeak {
  public static string Run(string ssml, string wav, string voice, int rate) {
    var s = new SpeechSynthesizer();
    if (!String.IsNullOrEmpty(voice)) s.SelectVoice(voice);
    s.Rate = rate;
    var lines = new List<string>();
    s.SpeakProgress += (o, e) => lines.Add(((long)e.AudioPosition.TotalMilliseconds) + "\t" + e.Text);
    s.SetOutputToWaveFile(wav, new SpeechAudioFormatInfo(16000, AudioBitsPerSample.Sixteen, AudioChannel.Mono));
    s.SpeakSsml(ssml);
    s.SetOutputToNull();
    s.Dispose();
    return String.Join("\n", lines);
  }
}
'@
Add-Type -TypeDefinition $src -ReferencedAssemblies System.Speech
$ssml = [IO.File]::ReadAllText($env:AIKINZ_SSML)
[IO.File]::WriteAllText($env:AIKINZ_TIMES, [AikinzSpeak]::Run($ssml, $env:AIKINZ_WAV, $env:AIKINZ_VOICE, [int]$env:AIKINZ_RATE))
"""


def available() -> bool:
    return sys.platform == "win32"


def ssml(body: str) -> str:
    return ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">'
            + body + "</speak>")


def synthesize(ssml_text: str, voice: str = "Microsoft David Desktop", rate: int = 0) -> Tuple[Path, List[Tuple[str, int]]]:
    """(wav path, [(word, start_ms)]) — cached by content."""
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(json.dumps([ssml_text, voice, rate]).encode()).hexdigest()[:20]
    wav, times, src = CACHE / f"{key}.wav", CACHE / f"{key}.tsv", CACHE / f"{key}.ssml"
    if not (wav.exists() and times.exists()):
        src.write_text(ssml_text, encoding="utf-8")
        script = CACHE / "speak.ps1"
        script.write_text(_PS, encoding="utf-8")
        env = {**os.environ, "AIKINZ_SSML": str(src), "AIKINZ_WAV": str(wav), "AIKINZ_TIMES": str(times),
               "AIKINZ_VOICE": voice, "AIKINZ_RATE": str(rate)}
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-File", str(script)], check=True, env=env, capture_output=True, timeout=3600)
    out = []
    for line in times.read_text(encoding="utf-8").splitlines():
        ms, _, word = line.partition("\t")
        if word.strip():
            out.append((word.strip(), int(ms)))
    return wav, out


# ── scripts ─────────────────────────────────────────────────────────────────

_SUBJECTS = ["the river", "my neighbour", "the old library", "a quiet garden", "the morning train",
             "our small team", "the mountain road", "a friendly teacher", "the city market", "the new bridge",
             "her brother", "the winter forest", "a careful painter", "the busy kitchen", "the village school"]
_VERBS = ["carried", "painted", "described", "welcomed", "followed", "remembered", "discovered",
          "protected", "visited", "explained", "admired", "repaired", "watched", "gathered", "opened"]
_OBJECTS = ["a basket of apples", "the long story", "every visitor", "the broken window", "a simple plan",
            "the evening light", "a letter from home", "the green hills", "a warm blanket", "the tall tower",
            "the bright stars", "a wooden boat", "the friendly dog", "a cup of tea", "the heavy door"]
_TAILS = ["before the rain began", "after a long day", "with great care", "during the summer festival",
          "while the children played", "in the early evening", "near the edge of town", "without a word",
          "as the sun went down", "for the first time"]


def sentences(n: int, seed: int = 1) -> List[str]:
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        s = f"{rnd.choice(_SUBJECTS)} {rnd.choice(_VERBS)} {rnd.choice(_OBJECTS)}"
        if rnd.random() < 0.5:
            s += f", {rnd.choice(_TAILS)}"
        out.append(s[0].upper() + s[1:] + ".")
    return out


def script_with_pauses(minutes: float, seed: int = 1) -> str:
    """Sentences and commas with 0.4, 0.8 and 2 s pauses between sentences."""
    rnd = random.Random(seed)
    parts, est = [], 0.0
    pauses = ["400ms", "800ms", "2000ms"]
    for s in sentences(10_000, seed):
        p = rnd.choice(pauses)
        parts.append(f"{s}<break time=\"{p}\"/>")
        est += len(s.split()) * 0.36 + int(p[:-2]) / 1000
        if est >= minutes * 60:
            break
    return ssml("".join(parts))


def script_continuous(minutes: float, seed: int = 5) -> str:
    """Speech with no pause at all: sentences joined by commas into one
    flowing sentence-less stream (SAPI pauses only at full stops)."""
    words, est = [], 0.0
    for s in sentences(20_000, seed):
        words.append(s.rstrip(".").lower())
        est += len(s.split()) * 0.36
        if est >= minutes * 60:
            break
    return ssml(" and ".join(words) + ".")


NOISE_SEED = 1    # fixed, so the noise is the same every time it is generated


def music_wav(path: Path, seconds: int = 30, kind: str = "music") -> Path:
    """Non-speech fixtures made with FFmpeg: a chord progression ('music') or
    pink noise ('noise'). The noise uses a fixed seed (NOISE_SEED): unseeded,
    anoisesrc gave different noise each time, and the quiet-speech results
    over noise depended on which noise happened to be cached."""
    from processors import FFMPEG
    if kind == "music":
        src = ["-f", "lavfi", "-i",
               f"sine=f=220:d={seconds},volume=0.3", "-f", "lavfi", "-i", f"sine=f=277:d={seconds},volume=0.2",
               "-f", "lavfi", "-i", f"sine=f=330:d={seconds},volume=0.2",
               "-filter_complex", "[0][1][2]amix=inputs=3,tremolo=f=2:d=0.6"]
    else:
        src = ["-f", "lavfi", "-i", f"anoisesrc=d={seconds}:c=pink:a=0.3:seed={NOISE_SEED}"]
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *src, "-ar", "16000", "-ac", "1",
                    str(path)], check=True)
    return path


def concat_wavs(parts: List[Path], out: Path) -> Path:
    from processors import FFMPEG
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(lst), "-c", "copy", str(out)], check=True)
    return out


# ── scoring ─────────────────────────────────────────────────────────────────

def norm_words(text: str) -> List[str]:
    import re
    return [w for w in re.sub(r"[^a-z' ]+", " ", text.lower().replace("-", " ")).split() if w]


def align_words(ref: List[str], hyp: List[str]):
    """Levenshtein alignment → (substitutions, deletions, insertions, pairs)
    where pairs are (ref_index, hyp_index) of equal words."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        ri = ref[i - 1]
        row, prev = d[i], d[i - 1]
        for j in range(1, m + 1):
            row[j] = min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (ri != hyp[j - 1]))
    i, j, s, de, ins, pairs = n, m, 0, 0, 0, []
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            if ref[i - 1] == hyp[j - 1]:
                pairs.append((i - 1, j - 1))
            else:
                s += 1
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            de, i = de + 1, i - 1
        else:
            ins, j = ins + 1, j - 1
    return s, de, ins, pairs[::-1]
