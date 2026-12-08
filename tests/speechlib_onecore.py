"""
Speech fixtures from the Windows OneCore voices (Windows.Media.SpeechSynthesis),
for languages the desktop SAPI voices do not cover — Mandarin above all
(S4 review §4, owner decision 2026-12-08: synthetic Chinese for long and
quiet-speech fixtures, real FLEURS speech for accuracy).

A zh-CN voice must be installed: Settings → Time & language → Speech →
Manage voices → Add voices → Chinese (Simplified, China). available("zh-CN")
says whether one is.

synthesize(sentences, lang) speaks the sentences with a pause between them
and returns (wav path, [(word, start_ms)]) from the voice's word-boundary
metadata. Files are cached by content under the system temp folder and never
committed. The sentences used for Chinese are FLEURS's verified transcripts
(tools/fetch_fleurs.py), so the reference text is known exactly.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Tuple
from xml.sax.saxutils import escape

CACHE = Path(tempfile.gettempdir()) / "aikinz_speech_fixtures" / "onecore"

_PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
[Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType = WindowsRuntime] | Out-Null
if ($env:AIKINZ_LIST) {
  [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | ForEach-Object { "{0}`t{1}" -f $_.Language, $_.DisplayName }
  exit 0
}
$s = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.Language -eq $env:AIKINZ_LANG } | Select-Object -First 1
if (-not $voice) { throw "no OneCore voice for $env:AIKINZ_LANG" }
$s.Voice = $voice
$s.Options.IncludeWordBoundaryMetadata = $true
$ssml = [IO.File]::ReadAllText($env:AIKINZ_SSML)
$stream = Await ($s.SynthesizeSsmlToStreamAsync($ssml)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
$lines = New-Object System.Collections.Generic.List[string]
foreach ($track in $stream.TimedMetadataTracks) {
  foreach ($cue in $track.Cues) { $lines.Add(("{0}`t{1}" -f [long]$cue.StartTime.TotalMilliseconds, $cue.Text)) }
}
$size = [uint32]$stream.Size
$reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
Await ($reader.LoadAsync($size)) ([uint32]) | Out-Null
$bytes = New-Object byte[] $size
$reader.ReadBytes($bytes)
[IO.File]::WriteAllBytes($env:AIKINZ_WAV, $bytes)
[IO.File]::WriteAllText($env:AIKINZ_TIMES, ($lines -join "`n"), [Text.Encoding]::UTF8)
"""


def _run(env_extra: dict) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    script = CACHE / "onecore.ps1"
    script.write_text(_PS, encoding="utf-8-sig")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                       env={**os.environ, **env_extra}, capture_output=True, timeout=3600)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-1500:])
    return r.stdout.decode("utf-8", "replace")


def voices() -> List[Tuple[str, str]]:
    if sys.platform != "win32":
        return []
    try:
        out = _run({"AIKINZ_LIST": "1"})
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return []
    return [tuple(line.split("\t", 1)) for line in out.splitlines() if "\t" in line]


def available(lang: str) -> bool:
    return any(code.lower() == lang.lower() for code, _ in voices())


def ssml(sentences: List[str], lang: str, pause_ms: int = 700, volumes: List[int] | None = None) -> str:
    body = []
    for i, s in enumerate(sentences):
        text = escape(s)
        if volumes:
            text = f'<prosody volume="{volumes[i % len(volumes)]}">{text}</prosody>'
        body.append(f'{text}<break time="{pause_ms}ms"/>')
    return (f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{lang}">'
            + "".join(body) + "</speak>")


def synthesize(sentences: List[str], lang: str = "zh-CN", pause_ms: int = 700) -> Tuple[Path, List[Tuple[str, int]]]:
    text = ssml(sentences, lang, pause_ms)
    key = hashlib.sha256(json.dumps([text, lang]).encode()).hexdigest()[:20]
    wav, times, src = CACHE / f"{key}.wav", CACHE / f"{key}.tsv", CACHE / f"{key}.ssml"
    if not (wav.exists() and times.exists()):
        CACHE.mkdir(parents=True, exist_ok=True)
        src.write_text(text, encoding="utf-8")
        _run({"AIKINZ_LANG": lang, "AIKINZ_SSML": str(src), "AIKINZ_WAV": str(wav), "AIKINZ_TIMES": str(times)})
    out = []
    for line in times.read_text(encoding="utf-8-sig").splitlines():
        ms, _, word = line.partition("\t")
        if word.strip():
            out.append((word.strip(), int(ms)))
    return wav, out
