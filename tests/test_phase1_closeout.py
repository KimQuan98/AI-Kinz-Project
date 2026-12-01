"""Phase 1 closeout: ffprobe-free media info, the original timeline with real
media, per-operation FFmpeg ownership, and the old pages' favicon."""
import subprocess
import threading
import time

import pytest

import processors
from conftest import BASE, file_tuple
from studio_api.media_validation import is_valid_output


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


# ── 1b. Original timeline editor, real media, end to end ───────────────────

def _wait(pred, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.25)
    return False


def test_original_timeline_with_real_media(make_user, av_files, ws):
    u = make_user()
    r = u.post("/api/veditor-upload", base_url=BASE,
               data={"files": file_tuple(av_files["video"])},
               content_type="multipart/form-data").get_json()
    assert r["rejected"] == []
    clip = r["clips"][0]
    # Duration drives clip placement/width on the timeline — it was 0 before.
    assert clip["duration"] == pytest.approx(3.5, abs=0.1)

    stored = ws._ved_clips[clip["id"]]
    info = processors.get_media_info(stored["path"])
    assert (info["width"], info["height"]) == (640, 360)

    # Original-file preview
    assert u.get(clip["url"], base_url=BASE).status_code == 200

    # Proxy: started automatically on upload; the route reports it when ready.
    udir = ws._upload_dir(u.id)
    proxy = udir / f"proxy_{clip['id']}.mp4"
    assert _wait(lambda: proxy.exists() and is_valid_output(proxy, "video"), 90)
    pr = u.post("/api/veditor-proxy", base_url=BASE, json={"clip_id": clip["id"]}).get_json()
    assert pr["ok"] and pr["ready"]
    assert u.get(pr["url"], base_url=BASE).status_code == 200
    pinfo = processors.get_media_info(str(proxy))
    assert pinfo["duration"] == pytest.approx(3.5, abs=0.15)

    # Auto-cut uses the real duration (tone is continuous → one segment).
    ac = u.post("/api/auto-cut", base_url=BASE, json={"clip_id": clip["id"]}).get_json()
    assert ac["ok"] and ac["segments"][-1]["end"] == pytest.approx(3.5, abs=0.1)

    # Export: untrimmed and trimmed clips, concatenated
    ex = u.post("/api/video-edit-export", base_url=BASE, json={
        "clips": [{"id": clip["id"], "settings": {}},
                  {"id": clip["id"], "trimStart": 1.0, "trimEnd": 2.0, "settings": {}}],
        "format": "mp4"}).get_json()
    assert ex["ok"], ex
    out = ws.OUTPUT_DIR / f"user_{u.id}" / ex["output"]
    assert is_valid_output(out, "video")
    oinfo = processors.get_media_info(str(out))
    assert oinfo["duration"] == pytest.approx(4.5, abs=0.25)
    assert (oinfo["width"], oinfo["height"]) == (640, 360)
    assert u.get(ex["download"], base_url=BASE).status_code == 200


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


def test_stop_and_remove_only_affect_the_callers_processes(make_user, ws):
    """Two users with FFmpeg running at the same time: user A's Stop and
    Remove must never interrupt user B's process, and B cannot stop A."""
    a, b = make_user(), make_user()
    ja, jb = "closeouta", "closeoutb"
    with ws._jobs_lock:
        ws._jobs[ja] = ws.Job(id=ja, filename="a.mp4", upload_path="", media_type="video",
                              status="running", owner_id=a.id)
        ws._jobs[jb] = ws.Job(id=jb, filename="b.mp4", upload_path="", media_type="video",
                              status="running", owner_id=b.id)
        ws._queue_active.clear()
        ws._queue_owner = a.id                     # A's batch queue is running
    op_a, op_b = ws._legacy_op(ja), ws._legacy_op(jb)
    ta, _ = _start_op(op_a)
    tb, _ = _start_op(op_b)
    try:
        # B is not the queue owner: Stop does nothing to anyone.
        b.post("/api/stop", base_url=BASE)
        time.sleep(0.5)
        ops = processors.running_operations()
        assert ops.get(op_a) == 1 and ops.get(op_b) == 1
        assert not ws._stop_flag.is_set()
        # B cannot remove A's job (invisible to B).
        assert b.delete(f"/api/remove-job/{ja}", base_url=BASE).get_json()["was_running"] is False
        assert processors.running_operations().get(op_a) == 1

        # A stops: only A's FFmpeg dies.
        a.post("/api/stop", base_url=BASE)
        ta.join(10)
        assert not ta.is_alive()
        time.sleep(0.5)
        assert processors.running_operations().get(op_b) == 1 and tb.is_alive()

        # B removes its own running job: kills B's process only.
        ws._stop_flag.clear()
        r = b.delete(f"/api/remove-job/{jb}", base_url=BASE).get_json()
        assert r["was_running"] is True
        tb.join(10)
        assert not tb.is_alive()
        assert not ws._stop_flag.is_set()          # B's remove did not stop A's queue
    finally:
        processors.kill_operation(op_a)
        processors.kill_operation(op_b)
        with ws._jobs_lock:
            ws._jobs.pop(ja, None)
            ws._jobs.pop(jb, None)
            ws._queue_owner = 0
            ws._queue_active.set()
        ws._stop_flag.clear()


def test_batch_job_processes_are_tagged_with_their_job(make_user, ws, av_files):
    """A real batch job runs its FFmpeg under legacy-job:<id>."""
    seen = set()
    orig = processors._register_proc

    def spy(proc):
        seen.add(processors.current_operation())
        return orig(proc)
    u = make_user()
    r = u.post("/api/upload", base_url=BASE, data={"files": file_tuple(av_files["video"])},
               content_type="multipart/form-data").get_json()
    jid = r["jobs"][0]["id"]
    processors._register_proc = spy
    try:
        assert u.post("/api/process", base_url=BASE,
                      json={"rotate": True, "rotate_direction": "cw90"}).get_json()["status"] == "started"
        assert _wait(lambda: {j["id"]: j for j in u.get("/api/jobs", base_url=BASE).get_json()}
                     [jid]["status"] in ("complete", "error"), 120)
    finally:
        processors._register_proc = orig
    assert ws._legacy_op(jid) in seen


# ── 3. Original pages declare an icon (the e2e "/register 404" was /favicon.ico)

def test_old_pages_have_icon_and_favicon_route(anon):
    for url in ("/login", "/register", "/forgot-password"):
        html = anon.get(url, base_url=BASE).get_data(as_text=True)
        assert 'rel="icon"' in html and "/static/favicon.svg" in html
    assert anon.get("/static/favicon.svg", base_url=BASE).status_code == 200
    r = anon.get("/favicon.ico", base_url=BASE)
    assert r.status_code == 301 and r.headers["Location"].endswith("/static/favicon.svg")
