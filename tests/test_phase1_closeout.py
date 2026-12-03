"""Phase 1 closeout: ffprobe-free media info, per-operation FFmpeg ownership,
and the sign-in pages' favicon. (The old timeline and batch-queue tests went
with the old app.)"""
import subprocess
import threading
import time

import pytest

import processors
from conftest import BASE


# ── 1. Media info without ffprobe ──────────────────────────────────────────

@pytest.fixture(scope="module")
def av_files(tmp_root):
    d = tmp_root / "closeout_media"
    d.mkdir(exist_ok=True)
    video = d / "clip 640 (test).mp4"           # spaces/brackets in the name on purpose
    subprocess.run([processors.FFMPEG, "-v", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=3.5",
                    "-f", "lavfi", "-i", "sine=frequency=330:duration=3.5",
                    "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(video)], check=True)
    silent = d / "silent.mp4"
    subprocess.run([processors.FFMPEG, "-v", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc=size=320x240:rate=24:duration=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(silent)], check=True)
    audio = d / "tone.wav"
    subprocess.run([processors.FFMPEG, "-v", "error", "-y",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5", str(audio)], check=True)
    return {"video": video, "silent": silent, "audio": audio}


@pytest.mark.parametrize("force_fallback", [True, False])
def test_get_media_info_without_ffprobe(av_files, monkeypatch, force_fallback):
    if force_fallback:
        monkeypatch.setattr(processors, "_have_ffprobe", lambda: False)
    v = processors.get_media_info(str(av_files["video"]))
    assert v["has_video"] and v["has_audio"]
    assert (v["width"], v["height"]) == (640, 360)
    assert v["fps"] == pytest.approx(30, abs=0.01)
    assert v["duration"] == pytest.approx(3.5, abs=0.1)

    s = processors.get_media_info(str(av_files["silent"]))
    assert s["has_video"] and not s["has_audio"]
    assert (s["width"], s["height"], s["fps"]) == (320, 240, 24)
    assert s["duration"] == pytest.approx(2.0, abs=0.1)

    a = processors.get_media_info(str(av_files["audio"]))
    assert a["has_audio"] and not a["has_video"]
    assert a["duration"] == pytest.approx(1.5, abs=0.05)


def test_get_media_info_on_garbage_returns_defaults(tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video" * 100)
    info = processors.get_media_info(str(bad))
    assert info["duration"] == 0.0 and not info["has_video"] and not info["has_audio"]


# ── helpers ────────────────────────────────────────────────────────────────

def _wait(pred, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.25)
    return False


# ── 2. FFmpeg process ownership ────────────────────────────────────────────

def _long_ffmpeg():
    # Real-time (-re) encode of a 60 s test pattern: stays alive until killed.
    return [processors.FFMPEG, "-v", "error", "-re", "-f", "lavfi",
            "-i", "testsrc=size=160x120:rate=10", "-t", "60", "-f", "null", "-"]


def _start_op(key):
    box = {}

    def run():
        with processors.operation(key):
            box["result"] = processors._run(_long_ffmpeg(), timeout=120)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert _wait(lambda: processors.running_operations().get(key) == 1, 15), key
    return t, box


def test_kill_operation_only_kills_that_operation():
    ta, a = _start_op("test-op:A")
    tb, b = _start_op("test-op:B")
    try:
        assert processors.kill_operation("test-op:A") == 1
        ta.join(10)
        assert not ta.is_alive() and a["result"].returncode != 0
        time.sleep(0.5)
        assert processors.running_operations().get("test-op:B") == 1   # untouched
        assert tb.is_alive()
        # The untagged legacy helper must not reach tagged operations either.
        processors.kill_active_proc()
        time.sleep(0.3)
        assert processors.running_operations().get("test-op:B") == 1
    finally:
        processors.kill_operation("test-op:A")
        processors.kill_operation("test-op:B")
        tb.join(10)
    assert "test-op:B" not in processors.running_operations()


# ── 3. Sign-in pages declare an icon (the e2e "/register 404" was /favicon.ico)

def test_sign_in_pages_have_icon_and_favicon_route(anon):
    for url in ("/login", "/register", "/forgot-password"):
        html = anon.get(url, base_url=BASE).get_data(as_text=True)
        assert 'rel="icon"' in html and "/static/favicon.svg" in html
    assert anon.get("/static/favicon.svg", base_url=BASE).status_code == 200
    r = anon.get("/favicon.ico", base_url=BASE)
    assert r.status_code == 301 and r.headers["Location"].endswith("/static/favicon.svg")


def test_sign_in_pages_load_only_assets_that_exist(anon):
    """Every local script/stylesheet the sign-in pages reference is served
    (i18n.js, the language switcher, was nearly removed with the old app)."""
    import re
    for url in ("/login", "/register", "/forgot-password"):
        html = anon.get(url, base_url=BASE).get_data(as_text=True)
        refs = re.findall(r'(?:src|href)="(/static/[^"?#]+)', html)
        assert refs, url
        for ref in refs:
            assert anon.get(ref, base_url=BASE).status_code == 200, (url, ref)
