"""Phase 3 / M1 (D6): regression tests for the legacy bugs found in the
Phase 3 audit and fixed in M1 — the old editor's export/merge processes
are now owned and stoppable, add_subtitles no longer writes next to the
user's file and runs under the shared Whisper lock, and video face blur
works on OpenCV 5 (YuNet)."""
import shutil
import subprocess
import sys
import threading
import time
import types

import numpy as np
import pytest

import processors
from conftest import BASE, file_tuple
from studio_api import models
from studio_api.media_validation import is_valid_output

REAL_MODELS = __import__("pathlib").Path.home() / ".aikinz" / "models"


def _wait(pred, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.1)
    return False


# ── old editor export / merge: process ownership ───────────────────────────

def test_old_editor_export_runs_every_ffmpeg_under_the_owners_operation(make_user, media, ws, monkeypatch):
    u = make_user()
    clip = u.post("/api/veditor-upload", base_url=BASE, data={"files": file_tuple(media["video"])},
                  content_type="multipart/form-data").get_json()["clips"][0]
    udir = ws._upload_dir(u.id)
    _wait(lambda: any(p.name.startswith("proxy_") for p in udir.iterdir()), 30)   # let the proxy thread settle
    before = {p.name for p in udir.iterdir()}
    seen = []
    real_run = processors._run

    def spy(cmd, timeout=600):
        seen.append(processors.current_operation())
        return real_run(cmd, timeout)
    monkeypatch.setattr(processors, "_run", spy)
    ex = u.post("/api/video-edit-export", base_url=BASE, json={
        "clips": [{"id": clip["id"], "settings": {}},
                  {"id": clip["id"], "trimStart": 0.5, "trimEnd": 1.5,
                   "settings": {"transition": {"type": "fade", "duration": 0.4}}}],
        "format": "mp4"}).get_json()
    assert ex["ok"], ex
    assert len(seen) >= 3 and set(seen) == {ws._legacy_export_op(u.id)}
    assert is_valid_output(ws.OUTPUT_DIR / f"user_{u.id}" / ex["output"], "video")
    # Scratch files no longer go into the user's upload folder.
    assert {p.name for p in udir.iterdir()} == before


def _start_op(key):
    def run():
        with processors.operation(key):
            processors._run([processors.FFMPEG, "-v", "error", "-re", "-f", "lavfi",
                             "-i", "testsrc=size=160x120:rate=10", "-t", "60", "-f", "null", "-"], timeout=120)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert _wait(lambda: processors.running_operations().get(key) == 1), key
    return t


def test_stop_ends_only_the_callers_export(make_user, ws):
    a, b = make_user(), make_user()
    op_a, op_b = ws._legacy_export_op(a.id), ws._legacy_export_op(b.id)
    ta, tb = _start_op(op_a), _start_op(op_b)
    try:
        a.post("/api/stop", base_url=BASE)
        ta.join(10)
        assert not ta.is_alive()
        time.sleep(0.4)
        assert processors.running_operations().get(op_b) == 1 and tb.is_alive()
    finally:
        processors.kill_operation(op_a)
        processors.kill_operation(op_b)
        tb.join(10)


def test_merge_videos_is_owned_too(make_user, ws, monkeypatch):
    u = make_user()
    seen = []
    monkeypatch.setattr(processors, "_run", lambda cmd, timeout=600: seen.append(processors.current_operation())
                        or subprocess.CompletedProcess(cmd, 1, "", ""))
    with ws._jobs_lock:
        for jid in ("mergea", "mergeb"):
            ws._jobs[jid] = ws.Job(id=jid, filename="x.mp4", upload_path=__file__, media_type="video",
                                   status="pending", owner_id=u.id)
    try:
        r = u.post("/api/merge-videos", base_url=BASE, json={"job_ids": ["mergea", "mergeb"]}).get_json()
        assert r["ok"] is False and seen == [ws._legacy_export_op(u.id)]
    finally:
        with ws._jobs_lock:
            ws._jobs.pop("mergea", None)
            ws._jobs.pop("mergeb", None)


# ── add_subtitles ──────────────────────────────────────────────────────────

@pytest.fixture
def fake_whisper(monkeypatch):
    calls = {}

    class Model:
        def transcribe(self, audio):
            calls["audio_type"] = type(audio).__name__
            calls["locked"] = processors._whisper_lock.locked()
            calls["samples"] = len(audio)
            return {"segments": [{"start": 0.1, "end": 1.2, "text": " Hello there "}]}

    mod = types.ModuleType("whisper")
    mod.load_model = lambda name: calls.setdefault("model", name) and Model()
    monkeypatch.setitem(sys.modules, "whisper", mod)
    return calls


def test_add_subtitles_writes_nothing_next_to_the_input(media, tmp_path, fake_whisper):
    src_dir = tmp_path / "user upload"
    src_dir.mkdir()
    src = src_dir / "clip.mp4"
    shutil.copy(media["video"], src)
    out = tmp_path / "out.mp4"
    assert processors.VideoProcessor.add_subtitles(str(src), str(out)) is True
    assert sorted(p.name for p in src_dir.iterdir()) == ["clip.mp4"]        # no clip.mp4.srt
    assert is_valid_output(out, "video")
    # Whisper got decoded audio (16 kHz numpy, from our own FFmpeg), under the shared lock.
    assert fake_whisper["audio_type"] == "ndarray" and fake_whisper["locked"] is True
    assert fake_whisper["samples"] == pytest.approx(2 * 16000, rel=0.05)
    assert fake_whisper["model"] == "base"


def test_add_subtitles_without_whisper_still_reports_false(media, tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "whisper", None)          # import whisper → ImportError
    assert processors.VideoProcessor.add_subtitles(str(media["video"]), str(tmp_path / "o.mp4")) is False


# ── video face blur on OpenCV 5 ────────────────────────────────────────────

@pytest.fixture
def portrait_video(tmp_path):
    from PIL import Image
    from skimage import data
    img = tmp_path / "astronaut.png"
    Image.fromarray(data.astronaut()).save(img)
    vid = tmp_path / "astronaut.mp4"
    subprocess.run([processors.FFMPEG, "-v", "error", "-y", "-loop", "1", "-i", str(img), "-t", "1",
                    "-r", "10", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "10", str(vid)], check=True)
    return vid


def _frame(path, tmp_path, name):
    from PIL import Image
    png = tmp_path / name
    subprocess.run([processors.FFMPEG, "-v", "error", "-y", "-ss", "0.5", "-i", str(path),
                    "-frames:v", "1", str(png)], check=True)
    return np.asarray(Image.open(png).convert("RGB")).astype(float)


def test_video_face_blur_without_a_detector_fails_honestly(portrait_video, tmp_path):
    models.model_path("yunet_face").unlink(missing_ok=True)
    out = tmp_path / "o.mp4"
    assert processors.VideoProcessor.face_blur(str(portrait_video), str(out)) is False   # no crash, no fake output


def test_video_face_blur_blurs_the_face_with_yunet(portrait_video, tmp_path):
    src = REAL_MODELS / models.MODELS["yunet_face"].filename
    if not src.exists():
        pytest.skip("YuNet model not downloaded on this machine")
    dest = models.model_path("yunet_face")
    shutil.copy(src, dest)
    try:
        out = tmp_path / "blurred.mp4"
        assert processors.VideoProcessor.face_blur(str(portrait_video), str(out)) is True
        assert is_valid_output(out, "video")
        before, after = _frame(portrait_video, tmp_path, "b.png"), _frame(out, tmp_path, "a.png")
        face = (slice(60, 160), slice(180, 260))                       # the astronaut's face
        detail = lambda a: np.abs(np.diff(a[face], axis=1)).mean()
        assert detail(after) < 0.6 * detail(before)
        corner = (slice(400, 500), slice(0, 100))                      # away from the face: unchanged
        assert np.abs(after[corner] - before[corner]).mean() < 4
    finally:
        dest.unlink(missing_ok=True)
