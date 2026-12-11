"""
Generated clips with known defects (and clean ones) for video analysis
calibration and tests (plan §6.1). All made with FFmpeg from synthetic
sources plus one synthesised speech passage (tests/fixtures/audio/speech_tts.wav,
made with the Windows speech synthesiser; ~23 s, pauses ≤ 1.1 s, −19.6 LUFS).

Each entry: name → (builder, expected) where `expected` lists the finding ids
that must appear (with their severity) and the ones that must not.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from processors import FFMPEG

ROOT = Path(__file__).resolve().parent
SPEECH = ROOT / "fixtures" / "audio" / "speech_tts.wav"
SIZE = "1280x720"
DUR = 20
SCENE_W, SCENE_H = 1600, 900
_scene_cache = {}


def scene_png(d: Path, name="mosaic") -> Path:
    """A still 'set' made of real photographs (scikit-image samples): a
    1600×900 mosaic of four photos, or one photo filling the frame."""
    import cv2
    import numpy as np
    from imagelib import photo
    out = d / f"scene_{name}.png"
    if out.exists():
        return out
    if name == "mosaic":
        tiles = [cv2.resize(photo(n), (SCENE_W // 2, SCENE_H // 2), interpolation=cv2.INTER_CUBIC)
                 for n in ("astronaut", "coffee", "chelsea", "rocket")]
        img = np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])
    else:
        img = cv2.resize(photo(name), (1280, 720), interpolation=cv2.INTER_CUBIC)
    cv2.imwrite(str(out), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    return out


def _camera(d: Path, x="160", y="90", extra=""):
    """Inputs + filter for a camera looking at the scene: per-frame sensor
    noise, a small subject moving across, and a 1280×720 crop at (x, y)."""
    inputs = ["-loop", "1", "-framerate", "30", "-t", str(DUR), "-i", str(scene_png(d)),
              "-f", "lavfi", "-i", f"testsrc2=s=200x150:r=30:d={DUR}"]
    graph = (f"[0:v][1:v]overlay=x='300+t*25':y=520:shortest=1,noise=alls=6:allf=t,"
             f"crop=1280:720:x='{x}':y='{y}'{extra},format=yuv420p[v]")
    return inputs, graph


def ff(*args):
    subprocess.run([FFMPEG, "-v", "error", "-y", *args], check=True)


def _speech(gain_db=-3.0, extra=""):
    """Filter chain for the speech track, trimmed to DUR, at 48 kHz."""
    return f"[{{a}}:a]atrim=duration={DUR},aresample=48000,volume={gain_db}dB{extra}[sp]"


def _enc(out: Path, video=True):
    return ([*(["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-r", "30"] if video else []),
             "-c:a", "aac", "-b:a", "192k", str(out)] if out.suffix != ".wav" else [str(out)])


def _video_src(kind="testsrc2", d=DUR):
    return ["-f", "lavfi", "-i", f"{kind}=s={SIZE}:r=30:d={d}"]


def _room(level_db=-65):
    """Faint pink room noise, as real recordings have (never pure digital silence)."""
    return ["-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude={10 ** (level_db / 20):.6f}:d={DUR}:r=48000"]


def _av(out: Path, cam_x="160", cam_y="90", vextra="", aextra="", gain=-3.0, room=-65, noise=None):
    d = out.parent
    vin, vg = _camera(d, cam_x, cam_y, vextra)
    ain = ["-i", str(SPEECH)]
    bed = ["-f", "lavfi", "-i", (f"anoisesrc=color=white:amplitude={noise}:d={DUR}:r=48000" if noise else
                                 f"anoisesrc=color=pink:amplitude={10 ** (room / 20):.6f}:d={DUR}:r=48000")]
    graph = (vg + ";" + _speech(gain_db=gain, extra=aextra).format(a=2) + ";[sp][3:a]amix=inputs=2:normalize=0[a]")
    ff(*vin, *ain, *bed, "-filter_complex", graph, "-map", "[v]", "-map", "[a]", *_enc(out))


def clean(out):
    _av(out)


def black(out):
    # 3.5 s of black from 8 s; speech continues
    _av(out, vextra=",drawbox=enable='between(t,8,11.5)':color=black:t=fill")


def frozen(out):
    # the picture at 8 s held for 4 s (8–12 s); speech continues
    _av(out, vextra=",split=3[p0][p1][p2];[p0]trim=0:8,setpts=PTS-STARTPTS[a0];"
                    "[p1]trim=8:8.034,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=4[f];"
                    "[p2]trim=12:20,setpts=PTS-STARTPTS[a2];[a0][f][a2]concat=n=3:v=1:a=0")


def dead_air(out):
    # black and silence together, 8–11.5 s
    _av(out, vextra=",drawbox=enable='between(t,8,11.5)':color=black:t=fill",
        aextra=",volume=enable='between(t,8,11.5)':volume=0")


def long_silence(out):
    # speech muted 8–11.5 s (room noise stays), picture keeps moving
    _av(out, aextra=",volume=enable='between(t,8,11.5)':volume=0")


PAUSE = ",volume=enable='between(t,9,11)':volume=0"      # the speaker pauses 9–11 s; the noise goes on


def hiss(out):
    # white noise (amplitude 0.025, floor ≈ −42 dBFS RMS) under the speech, with a
    # 2 s pause (the noise floor is measured only in pauses of ≥ 1 s)
    _av(out, noise=0.0251, aextra=PAUSE)


def hiss_continuous(out):
    # the same hiss under continuous speech (no pause of 1 s between words): with
    # Silero the noise floor cannot be measured, and the analysis must say so.
    # Energy-based activity trims word edges in the hiss, so its gaps reach 1.0–1.15 s.
    _av(out, noise=0.0251)


def noisy(out):
    # heavy white noise (amplitude 0.063, floor ≈ −34 dBFS RMS) under the speech, 2 s pause
    _av(out, noise=0.063, aextra=PAUSE)


def quiet(out):
    _av(out, gain=-19, room=-85)


def level_jump(out):
    # 20 dB quieter from 7 to 16 s
    _av(out, aextra=",volume=enable='between(t,7,16)':volume=-20dB")


def clipped(out):
    # +14 dB (peaks far over full scale), hard-clipped, kept as 16-bit PCM
    d = out.parent
    vin, vg = _camera(d)
    ff(*vin, "-i", str(SPEECH),
       "-filter_complex", vg + ";" + _speech(gain_db=11).format(a=2) + ";[sp]asoftclip=type=hard:threshold=1[a]",
       "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
       "-c:a", "pcm_s16le", str(out.with_suffix(".mov")))
    return out.with_suffix(".mov")


def letterbox(out):
    # a 2.39:1 picture in a 16:9 frame: 112 px bars top and bottom
    _av(out, vextra=",scale=1280:496,pad=1280:720:0:112")


def shaky(out, amp=24):
    # hand-held jitter: a random offset of up to ±amp px (of 1280) each frame
    _av(out, cam_x=f"160+{amp}*(2*random(1)-1)", cam_y=f"90+{amp}*(2*random(2)-1)")


def gentle_shake(out):
    return shaky(out, amp=7)


def shake_burst(out, amp=24):
    # steady footage with one short, violent shake (9–12 s, the same jitter as
    # `shaky`): a long steady recording must not dilute it to "minor"
    j = lambda k: f"if(between(t,9,12),{amp}*(2*random({k})-1),0)"   # noqa: E731
    _av(out, cam_x=f"160+{j(1)}", cam_y=f"90+{j(2)}")


def pan(out):
    # a smooth camera pan (not shake): 15 px/s
    _av(out, cam_x="10+t*15")


def turbulent(out):
    # a fixed camera on a picture that changes everywhere, every frame (like
    # moving water): soft blobs of new random brightness each frame, blended
    # over the scene. Camera motion cannot be measured from it.
    d = out.parent
    vin, vg = _camera(d)
    ff(*vin, "-f", "lavfi", "-i", f"color=gray:s=64x36:r=30:d={DUR},noise=alls=100:allf=t,scale=1280:720:flags=bicubic",
       "-i", str(SPEECH), *_room(),
       "-filter_complex", vg.replace("[v]", "[cam]") + ";[cam][2:v]blend=all_mode=normal:all_opacity=0.75,format=yuv420p[v];"
       + _speech().format(a=3) + ";[sp][4:a]amix=inputs=2:normalize=0[a]",
       "-map", "[v]", "-map", "[a]", *_enc(out))


def scenes(out):
    # four different shots (four photos), cuts at 5, 10 and 15 s
    d = out.parent
    ins = []
    for n in ("astronaut", "coffee", "chelsea", "rocket"):
        ins += ["-loop", "1", "-framerate", "30", "-t", "5", "-i", str(scene_png(d, n))]
    graph = ("".join(f"[{k}:v]noise=alls=6:allf=t,format=yuv420p[s{k}];" for k in range(4))
             + "[s0][s1][s2][s3]concat=n=4:v=1:a=0[v];" + _speech().format(a=4) + ";[sp][5:a]amix=inputs=2:normalize=0[a]")
    ff(*ins, "-i", str(SPEECH), *_room(), "-filter_complex", graph, "-map", "[v]", "-map", "[a]", *_enc(out))


def speech_wav(out):
    ff("-i", str(SPEECH), *_room(),
       "-filter_complex", _speech().format(a=0) + ";[sp][1:a]amix=inputs=2:normalize=0[a]",
       "-map", "[a]", "-c:a", "pcm_s16le", str(out.with_suffix(".wav")))
    return out.with_suffix(".wav")


def tone_wav(out):
    # a steady tone (music-like): sound, but not speech
    ff("-f", "lavfi", "-i", f"sine=frequency=440:duration={DUR}:sample_rate=48000", "-af", "volume=6dB",
       "-c:a", "pcm_s16le", str(out.with_suffix(".wav")))
    return out.with_suffix(".wav")


def no_audio(out):
    vin, vg = _camera(out.parent)
    ff(*vin, "-filter_complex", vg, "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", str(out))


# name → (builder, must have {id: severity}, must not have [ids])
CLIPS = {
    "clean": (clean, {}, ["black", "frozen", "dead_air", "shake", "letterbox", "noise", "clipping", "too_quiet",
                          "level_jumps", "true_peak"]),
    "black": (black, {"black": "major"}, ["dead_air", "shake"]),
    "frozen": (frozen, {"frozen": "minor"}, ["black", "dead_air"]),
    "dead_air": (dead_air, {"dead_air": "major", "black": "major", "silence": "minor"}, []),
    "long_silence": (long_silence, {"silence": "minor"}, ["dead_air", "black", "frozen"]),
    "hiss": (hiss, {"noise": "minor"}, ["clipping"]),
    # no 1 s pause per Silero (noise not measured); energy-based gaps by level reach 1.0–1.15 s (measured)
    "hiss_continuous": (hiss_continuous, {}, ["clipping"]),
    "noisy": (noisy, {"noise": "major"}, ["clipping"]),
    "quiet": (quiet, {"too_quiet": "major"}, ["clipping"]),
    "level_jump": (level_jump, {"level_jumps": "minor"}, ["clipping"]),
    "clipped": (clipped, {"clipping": "major"}, []),
    "letterbox": (letterbox, {"letterbox": "minor"}, ["black"]),
    "shaky": (shaky, {"shake": "major"}, ["letterbox"]),
    "gentle_shake": (gentle_shake, {"shake": "minor"}, []),
    "shake_burst": (shake_burst, {"shake": "major"}, ["letterbox"]),
    "pan": (pan, {}, ["shake"]),
    "turbulent": (turbulent, {"shake_unmeasured": "info"}, ["shake"]),
    "scenes": (scenes, {"scenes": "info"}, ["black", "shake"]),
    "speech_wav": (speech_wav, {}, ["noise", "clipping", "too_quiet"]),
    "tone_wav": (tone_wav, {}, ["clipping", "noise"]),
    "no_audio": (no_audio, {"no_audio": "info"}, []),
}


def build(name: str, d: Path) -> Path:
    fn = CLIPS[name][0]
    out = d / f"{name}.mp4"
    res = fn(out)
    return Path(res) if res else out


def large(out: Path, size: str, fps: int, minutes: int, video_mbps: float, segment_s: int = 60) -> Path:
    """A long generated source with audio for the M8 large-media test (P12, PHASE3_M8_PLAN.md §9.1):
    one `segment_s` segment of testsrc2 (a moving pattern and a frame counter) with a 440 Hz tone,
    encoded at a fixed bitrate with a keyframe every 2 s, then repeated `minutes` × 60 / segment_s
    times with the concat demuxer (stream copy). A real file of that length, size and frame rate,
    built in minutes instead of hours. Kept and reused when it already exists."""
    if out.exists():
        return out
    seg = out.with_name(out.stem + ".segment.mp4")
    rate = f"{video_mbps}M"
    ff("-f", "lavfi", "-i", f"testsrc2=s={size}:r={fps}:d={segment_s}",
       "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:d={segment_s}",
       "-c:v", "libx264", "-preset", "ultrafast", "-b:v", rate, "-maxrate", rate, "-bufsize", rate,
       "-g", str(2 * fps), "-pix_fmt", "yuv420p", "-r", str(fps),
       "-c:a", "aac", "-b:a", "128k", "-shortest", str(seg))
    lst = out.with_name(out.stem + ".concat.txt")
    lst.write_text("".join(f"file '{seg.name}'\n" for _ in range(minutes * 60 // segment_s)), encoding="utf-8")
    tmp = out.with_name(out.stem + ".part.mp4")
    ff("-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(tmp))
    tmp.replace(out)
    seg.unlink()
    lst.unlink()
    return out
