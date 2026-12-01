"""
Shared-processor regression tests (these processors are also used by the
frozen PyQt desktop app), plus the Windows FFmpeg filter-path escaping
integration test for subtitle burn-in.
"""
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import processors
from processors import FFMPEG, AudioProcessor, ImageProcessor, VideoProcessor, _ffmpeg_filter_path
from studio_api.media_validation import is_valid_output

# ── Filter-path escaping ───────────────────────────────────────────────────

def test_filter_path_escaping_levels():
    esc = _ffmpeg_filter_path(r"C:\My Files\a'b [x],y;z.srt")
    # Separators become forward slashes. Level 1 turns ":" into "\:", and
    # level 2 escapes that backslash, giving the literal text  C\\:/My Files/
    assert esc.startswith(r"C\\:/My Files/")
    assert esc.endswith(r"a\\\'b \[x\]\,y\;z.srt")
    for raw in ("'", "[", "]", ",", ";"):
        assert raw not in esc.replace("\\" + raw, "")


WEIRD_DIRS = [
    "plain",
    "with space",
    "comma, and; semicolon",
    "quote's here",
    "brackets [x] (y)",
    "unicode 字幕 ñ é",
    "mix C-colon test, 'q' [b]",
]


@pytest.fixture(scope="module")
def black_video(tmp_path_factory):
    d = tmp_path_factory.mktemp("subs_src")
    v = d / "black.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi",
                    "-i", "color=c=black:size=320x240:rate=25:duration=2",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-shortest",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(v)], check=True)
    return v


def _frame_brightness(video: Path, tmp: Path) -> float:
    png = tmp / (video.stem + "_frame.png")
    subprocess.run([FFMPEG, "-v", "error", "-y", "-ss", "0.8", "-i", str(video),
                    "-frames:v", "1", str(png)], check=True)
    return float(np.asarray(Image.open(png).convert("L")).mean())


@pytest.mark.parametrize("dirname", WEIRD_DIRS)
def test_burn_subtitles_with_awkward_windows_paths(dirname, black_video, tmp_path):
    d = tmp_path / dirname
    d.mkdir()
    srt = d / f"subs {dirname[:6]}.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nAI KINZ SUBTITLE TEST\n", encoding="utf-8")
    out = tmp_path / f"out_{abs(hash(dirname))}.mp4"

    assert VideoProcessor.burn_subtitles_file(str(black_video), str(out), str(srt)) is True
    assert is_valid_output(out, "video")
    # Text was really drawn: the frame is noticeably brighter than pure black.
    assert _frame_brightness(out, tmp_path) > _frame_brightness(black_video, tmp_path) + 0.5


# ── Shared processors still work (desktop + web) ───────────────────────────

@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    d = tmp_path_factory.mktemp("proc_src")
    v = d / "clip.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-shortest",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(v)], check=True)
    a = d / "tone.wav"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=1", str(a)], check=True)
    img = d / "pic.png"
    Image.fromarray((np.random.default_rng(0).random((120, 160, 3)) * 255).astype("uint8")).save(img)
    return {"video": v, "audio": a, "image": img}


VIDEO_CASES = [
    ("auto_white_balance", lambda i, o: VideoProcessor.auto_white_balance(i, o)),
    ("trim",               lambda i, o: VideoProcessor.trim(i, o, 0.2, 1.2)),
    ("normalize_audio",    lambda i, o: VideoProcessor.normalize_audio(i, o)),
    ("rotate",             lambda i, o: VideoProcessor.rotate(i, o, "cw90")),
    ("resize",             lambda i, o: VideoProcessor.resize(i, o, "720p")),
    ("speed",              lambda i, o: VideoProcessor.speed(i, o, 1.5)),
]


@pytest.mark.parametrize("name,fn", VIDEO_CASES, ids=[c[0] for c in VIDEO_CASES])
def test_video_processors(name, fn, clip, tmp_path):
    out = tmp_path / f"{name}.mp4"
    assert fn(str(clip["video"]), str(out)) is True
    assert is_valid_output(out, "video")


IMAGE_CASES = [
    ("auto_white_balance", lambda i, o: ImageProcessor.auto_white_balance(i, o)),
    ("auto_crop",          lambda i, o: ImageProcessor.auto_crop(i, o, "1:1")),
]

# sharpen / auto_retouch need PyTorch (requirements-ai.txt); without it they
# return False. That pre-existing behaviour is checked, not hidden.
TORCH_CASES = [
    ("sharpen",      lambda i, o: ImageProcessor.sharpen(i, o)),
    ("auto_retouch", lambda i, o: ImageProcessor.auto_retouch(i, o)),
]


def _has_torch():
    import importlib.util
    return importlib.util.find_spec("torch") is not None


@pytest.mark.parametrize("name,fn", TORCH_CASES, ids=[c[0] for c in TORCH_CASES])
def test_torch_image_processors(name, fn, clip, tmp_path):
    out = tmp_path / f"{name}.png"
    ok = fn(str(clip["image"]), str(out))
    if _has_torch():
        assert ok is True and is_valid_output(out, "image")
    else:
        assert ok is False      # reports failure instead of producing output


@pytest.mark.parametrize("name,fn", IMAGE_CASES, ids=[c[0] for c in IMAGE_CASES])
def test_image_processors(name, fn, clip, tmp_path):
    out = tmp_path / f"{name}.png"
    assert fn(str(clip["image"]), str(out)) is True
    assert is_valid_output(out, "image")


def test_audio_normalize(clip, tmp_path):
    out = tmp_path / "norm.wav"
    assert AudioProcessor.normalize(str(clip["audio"]), str(out)) is True
    assert is_valid_output(out, "audio")
