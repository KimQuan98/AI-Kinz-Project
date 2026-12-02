"""Phase 3 / M2: video.prepare (proxy, filmstrip, waveform), Range playback,
metadata (rotation, HDR, VFR), legacy make_proxy and detect_silence fixes,
cancellation/failure leaving no files, orphan sweep, ownership."""
import json
import re
import subprocess
import threading
import time
from pathlib import Path

import pytest

from conftest import BASE, file_tuple
from processors import FFMPEG, VideoProcessor
from studio_api import media_delete, storage
from studio_api.db import connect
from studio_api.jobs import repository as repo
from studio_api.jobs import runner
from studio_api.jobs.runner import Worker
from studio_api.video import prepare, probe

PREP = ["video.prepare"]


def ff(*args):
    subprocess.run([FFMPEG, "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("m2clips")
    av = ["-f", "lavfi", "-i", "sine=frequency=440:duration={d}", "-shortest", "-c:a", "aac"]

    def video(name, size, dur=2, rate=25, audio=True, extra_in=(), vf=None, codec=("-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p")):
        out = d / name
        args = ["-f", "lavfi", "-i", f"testsrc2=s={size}:r={rate}:d={dur}", *extra_in]
        if audio:
            args += [a.format(d=dur) for a in av[:4]]
        if vf:
            args += ["-vf", vf]
        args += [*codec, *(["-shortest", "-c:a", "aac"] if audio else []), str(out)]
        ff(*args)
        return out

    c = {
        "1080p": video("hd1080.mp4", "1920x1080"),
        "720p": video("hd720.mp4", "1280x720"),
        "portrait": video("portrait.mp4", "1080x1920"),
        "1440p": video("qhd1440.mp4", "2560x1440", rate=30),
        "silent_video": video("noaudio.mp4", "640x360", audio=False),
        "hdr": video("hdr.mp4", "640x360", audio=False,
                     vf="setparams=color_primaries=bt2020:color_trc=smpte2084:colorspace=bt2020nc",
                     codec=("-c:v", "libx264", "-pix_fmt", "yuv420p10le")),
        "vfr": video("vfr.mp4", "640x360", dur=3, rate=30, audio=False,
                     vf="select='gt(random(0),0.4)'", codec=("-c:v", "libx264", "-fps_mode", "vfr")),
        "long": video("long.mp4", "1920x1080", dur=40, rate=30,
                      codec=("-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p")),
    }
    # an odd-sized source (H.264 4:2:0 cannot store odd sizes; FFV1 in MKV can)
    c["odd"] = d / "odd.mkv"
    ff("-f", "lavfi", "-i", "testsrc2=s=641x361:r=25:d=2", "-c:v", "ffv1", str(c["odd"]))
    rot = d / "rotated.mp4"
    ff("-display_rotation", "90", "-i", str(c["1080p"]), "-c", "copy", str(rot))
    c["rotated"] = rot
    # audio: 1 s tone then 2 s of silence (ends in silence); and 1 s silence then 1 s tone
    tail = d / "tail_silence.wav"
    ff("-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-af", "apad=pad_dur=2", str(tail))
    head = d / "head_silence.wav"
    ff("-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-af", "adelay=1000", str(head))
    c["tail_silence"], c["head_silence"] = tail, head
    c["audio"] = d / "voice.mp3"
    ff("-f", "lavfi", "-i", "sine=frequency=220:duration=3", "-c:a", "libmp3lame", str(c["audio"]))
    return c


def dims(path):
    v = probe.describe(path)["video"]
    return v["width"], v["height"]


def keyframe_times(path):
    r = subprocess.run([FFMPEG, "-hide_banner", "-skip_frame", "nokey", "-i", str(path), "-vf", "showinfo",
                        "-f", "null", "-"], stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    return [float(t) for t in re.findall(r"pts_time:([\d.]+)", r.stderr)]


# ── legacy fixes ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("name,expect", [("1080p", (854, 480)), ("720p", (854, 480)),
                                          ("portrait", (270, 480)), ("1440p", (854, 480))])
def test_legacy_make_proxy_works_for_hd_and_portrait(clips, tmp_path, name, expect):
    out = tmp_path / "proxy.mp4"
    assert VideoProcessor.make_proxy(str(clips[name]), str(out)), "no proxy was made"
    w, h = dims(out)
    assert (w, h) == expect and w % 2 == 0 and h % 2 == 0
    ks = keyframe_times(out)
    assert len(ks) >= 4 and max(b - a for a, b in zip(ks, ks[1:])) <= 0.5 + 0.05


def test_legacy_make_proxy_odd_small_source_is_made_even(clips, tmp_path):
    out = tmp_path / "proxy.mp4"
    assert VideoProcessor.make_proxy(str(clips["odd"]), str(out))
    assert dims(out) == (640, 360)                       # not upscaled, rounded to even


def test_detect_silence_ignores_trailing_silence(clips):
    segs = VideoProcessor.detect_silence(str(clips["tail_silence"]))
    assert len(segs) == 1
    assert segs[0]["start"] == 0.0 and abs(segs[0]["end"] - 1.1) < 0.06     # tone + 0.1 s padding only


def test_detect_silence_ignores_leading_silence(clips):
    segs = VideoProcessor.detect_silence(str(clips["head_silence"]))
    assert len(segs) == 1
    assert abs(segs[0]["start"] - 0.9) < 0.06 and abs(segs[0]["end"] - 2.0) < 0.06


# ── metadata ───────────────────────────────────────────────────────────────

def test_probe_describes_rotation_hdr_audio(clips):
    r = probe.describe(clips["rotated"])["video"]
    assert r["rotation"] in (90, 270) and (r["width"], r["height"]) == (1080, 1920)
    assert (r["coded_width"], r["coded_height"]) == (1920, 1080)
    h = probe.describe(clips["hdr"])["video"]
    assert h["hdr"] == "HDR10 / PQ" and h["bit_depth"] == 10
    n = probe.describe(clips["1080p"])
    assert n["video"]["hdr"] is None and n["video"]["bit_depth"] == 8 and n["video"]["fps"] == 25
    assert n["audio"]["sample_rate"] == 44100 and n["audio"]["channels"] == 1
    assert probe.describe(clips["audio"])["video"] is None


# ── video.prepare ──────────────────────────────────────────────────────────

@pytest.fixture
def auto_prepare(monkeypatch):
    monkeypatch.setenv("AIKINZ_AUTO_PREPARE", "1")


@pytest.fixture
def worker():
    w = Worker()
    yield w
    w.conn.close()


def drain_prepare(w):
    ran = []
    while (row := repo.claim_next(w.conn, include_types=PREP)) is not None:
        w.run_one(row)
        ran.append(row["id"])
    return ran


def project(u, name="M2"):
    return u.post("/api/v2/projects", base_url=BASE, json={"name": name, "kind": "video"}).get_json()["project"]["id"]


def upload(u, pid, path):
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()


def deriv_files(owner, pid):
    d = storage.project_dir(owner, pid) / "derived"
    return sorted(p.name for p in d.iterdir()) if d.exists() else []


def status(u, mid):
    return u.get(f"/api/v2/media/{mid}/derivatives", base_url=BASE).get_json()


@pytest.mark.parametrize("name,expect", [("1080p", (960, 540)), ("720p", (960, 540)), ("portrait", (304, 540)),
                                          ("1440p", (960, 540)), ("odd", (640, 360)), ("rotated", (304, 540))])
def test_upload_prepares_proxy_filmstrip_waveform(make_user, worker, auto_prepare, clips, name, expect):
    u = make_user()
    pid = project(u)
    body = upload(u, pid, clips[name])
    mid = body["media"]["id"]
    assert body["prepare_job_id"]
    assert status(u, mid)["state"] == "preparing"
    assert drain_prepare(worker) == [body["prepare_job_id"]]
    st = status(u, mid)
    job = worker.conn.execute("SELECT status, error_summary FROM jobs WHERE id=?", (body["prepare_job_id"],)).fetchone()
    assert job["status"] == "completed", job["error_summary"]
    assert st["state"] == "ready"
    has_audio = probe.describe(clips[name])["audio"] is not None
    assert set(st["derivatives"]) == {"proxy", "filmstrip", *(["waveform"] if has_audio else [])}

    proxy = st["derivatives"]["proxy"]
    assert (proxy["width"], proxy["height"]) == expect and proxy["keyframe_s"] == 0.5
    data = u.get(proxy["url"], base_url=BASE)
    assert data.status_code == 200 and data.mimetype == "video/mp4"
    tmp = storage.tmp_root() / f"check_{mid}.mp4"
    tmp.write_bytes(data.data)
    try:
        src_dur = probe.describe(clips[name])["duration_s"]
        fps = probe.describe(clips[name])["video"]["fps"]
        assert abs(probe.describe(tmp)["duration_s"] - src_dur) <= 1 / fps + 0.03     # within a frame
        ks = keyframe_times(tmp)
        assert max(b - a for a, b in zip(ks, ks[1:])) <= 0.55
    finally:
        tmp.unlink(missing_ok=True)

    fs = st["derivatives"]["filmstrip"]
    assert fs["tile_h"] == 90 and fs["count"] == 2 and fs["interval_s"] == 1      # 2 s clip, one per second
    img = u.get(fs["url"], base_url=BASE)
    assert img.status_code == 200 and img.mimetype == "image/jpeg"
    if has_audio:
        wave = u.get(st["derivatives"]["waveform"]["url"], base_url=BASE).get_json()
        assert wave["rate"] == 100 and abs(len(wave["peaks"]) - 200) <= 2 and max(wave["peaks"]) > 10
    # derivatives are not user media
    media = u.get(f"/api/v2/projects/{pid}", base_url=BASE).get_json()["media"]
    assert [m["id"] for m in media] == [mid]


def test_audio_only_gets_a_waveform(make_user, worker, auto_prepare, clips):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["audio"])["media"]["id"]
    drain_prepare(worker)
    st = status(u, mid)
    assert st["state"] == "ready" and set(st["derivatives"]) == {"waveform"}
    assert st["derivatives"]["waveform"]["count"] in (300, 301, 302)


def test_vfr_is_measured_and_reported(make_user, worker, auto_prepare, clips):
    u = make_user()
    pid = project(u)
    vfr = upload(u, pid, clips["vfr"])["media"]["id"]
    cfr = upload(u, pid, clips["silent_video"])["media"]["id"]
    before = u.get(f"/api/v2/media/{vfr}/metadata", base_url=BASE).get_json()
    assert before["vfr"] is None and before["video"]["vfr_hint"] is True        # not measured yet
    drain_prepare(worker)
    assert u.get(f"/api/v2/media/{vfr}/metadata", base_url=BASE).get_json()["vfr"] is True
    m = u.get(f"/api/v2/media/{cfr}/metadata", base_url=BASE).get_json()
    assert m["vfr"] is False and m["video"]["fps"] == 25 and m["filename"] == "noaudio.mp4"


def test_range_requests_on_the_proxy(make_user, worker, auto_prepare, clips):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["1080p"])["media"]["id"]
    drain_prepare(worker)
    url = status(u, mid)["derivatives"]["proxy"]["url"]
    full = u.get(url, base_url=BASE)
    size = len(full.data)
    assert full.headers["Accept-Ranges"] == "bytes" and "no-cache" in full.headers["Cache-Control"]
    r = u.get(url, base_url=BASE, headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.data) == 100 and r.headers["Content-Range"] == f"bytes 0-99/{size}"
    assert r.data == full.data[:100]
    r = u.get(url, base_url=BASE, headers={"Range": f"bytes={size - 50}-"})
    assert r.status_code == 206 and r.data == full.data[-50:]
    r = u.get(url, base_url=BASE, headers={"Range": "bytes=-10"})
    assert r.status_code == 206 and r.data == full.data[-10:]
    assert u.get(url, base_url=BASE, headers={"Range": f"bytes={size + 10}-"}).status_code == 416


def test_derivatives_are_owner_only(make_user, anon, worker, auto_prepare, clips):
    u, other = make_user(), make_user()
    pid = project(u)
    mid = upload(u, pid, clips["720p"])["media"]["id"]
    drain_prepare(worker)
    url = status(u, mid)["derivatives"]["proxy"]["url"]
    for path in (f"/api/v2/media/{mid}/derivatives", url, f"/api/v2/media/{mid}/metadata"):
        assert other.get(path, base_url=BASE).status_code == 404
        assert anon.get(path, base_url=BASE).status_code in (302, 401)
    assert other.post(f"/api/v2/media/{mid}/prepare", base_url=BASE).status_code == 404
    assert u.client.post(f"/api/v2/media/{mid}/prepare", base_url=BASE).status_code in (400, 403)   # CSRF
    assert u.get(f"/api/v2/media/{mid}/derivatives/nonsense", base_url=BASE).status_code == 404


def test_rebuild_replaces_files_and_reuses_a_running_job(make_user, worker, auto_prepare, clips):
    u = make_user()
    pid = project(u)
    body = upload(u, pid, clips["720p"])
    mid = body["media"]["id"]
    again = u.post(f"/api/v2/media/{mid}/prepare", base_url=BASE)
    assert again.status_code == 202 and again.get_json()["job_id"] == body["prepare_job_id"]   # no duplicate
    drain_prepare(worker)
    first = deriv_files(u.id, pid)
    assert len(first) == 3
    assert u.post(f"/api/v2/media/{mid}/prepare", base_url=BASE).status_code == 202
    drain_prepare(worker)
    second = deriv_files(u.id, pid)
    assert len(second) == 3 and not set(first) & set(second)          # old files removed, new ones in
    assert worker.conn.execute("SELECT COUNT(*) FROM media_derivatives WHERE media_id=?", (mid,)).fetchone()[0] == 3


def test_image_is_not_prepared(make_user, tmp_path, monkeypatch):
    monkeypatch.setenv("AIKINZ_AUTO_PREPARE", "1")
    from PIL import Image
    u = make_user()
    p = u.post("/api/v2/projects", base_url=BASE, json={"name": "I", "kind": "image"}).get_json()["project"]["id"]
    img = tmp_path / "x.png"
    Image.new("RGB", (64, 64)).save(img)
    body = upload(u, p, img)
    assert body["prepare_job_id"] is None
    assert u.post(f"/api/v2/media/{body['media']['id']}/prepare", base_url=BASE).status_code == 404


# ── cancel / failure / delete leave no files ───────────────────────────────

def _no_leftovers(w, u, pid, jid):
    assert deriv_files(u.id, pid) == []
    assert w.conn.execute("SELECT COUNT(*) FROM media_derivatives d JOIN media_assets m ON m.id=d.media_id"
                          " WHERE m.project_id=?", (pid,)).fetchone()[0] == 0
    assert not (storage.tmp_root() / jid).exists()


def test_cancel_during_prepare_leaves_no_files(make_user, worker, auto_prepare, clips):
    u = make_user()
    pid = project(u)
    jid = upload(u, pid, clips["long"])["prepare_job_id"]
    row = repo.claim_next(worker.conn, include_types=PREP)
    t = threading.Thread(target=worker.run_one, args=(row,))
    t.start()
    c = connect()
    try:
        for _ in range(200):
            if c.execute("SELECT progress FROM jobs WHERE id=?", (jid,)).fetchone()[0] > 0:
                break
            time.sleep(0.05)
        assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
        t.join(timeout=60)
        assert c.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "cancelled"
    finally:
        c.close()
    _no_leftovers(worker, u, pid, jid)


def test_failed_validation_leaves_no_files(make_user, worker, auto_prepare, clips, monkeypatch):
    u = make_user()
    pid = project(u)
    jid = upload(u, pid, clips["720p"])["prepare_job_id"]
    monkeypatch.setitem(runner.DERIVATIVE_CHECKS, "waveform", lambda p: False)
    drain_prepare(worker)
    row = worker.conn.execute("SELECT status, error_summary FROM jobs WHERE id=?", (jid,)).fetchone()
    assert row["status"] == "failed" and "waveform" in row["error_summary"]
    mid = worker.conn.execute("SELECT media_id FROM job_inputs WHERE job_id=?", (jid,)).fetchone()[0]
    assert status(u, mid)["state"] == "failed"
    _no_leftovers(worker, u, pid, jid)


def test_ffmpeg_failure_leaves_no_files(make_user, worker, auto_prepare, clips, monkeypatch):
    u = make_user()
    pid = project(u)
    jid = upload(u, pid, clips["720p"])["prepare_job_id"]
    import processors
    monkeypatch.setattr(processors, "proxy_scale_filter", lambda w, h: "no_such_filter")   # FFmpeg fails
    drain_prepare(worker)
    assert worker.conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "failed"
    _no_leftovers(worker, u, pid, jid)


def test_delete_right_after_upload_cancels_the_prepare_job(make_user, worker, auto_prepare, clips):
    u = make_user()
    pid = project(u)
    body = upload(u, pid, clips["720p"])
    r = u.delete(f"/api/v2/media/{body['media']['id']}?permanent=1", base_url=BASE)
    assert r.status_code == 200, r.get_json()                     # not blocked by its own preview job
    assert worker.conn.execute("SELECT status FROM jobs WHERE id=?", (body["prepare_job_id"],)).fetchone()[0] == "cancelled"
    assert drain_prepare(worker) == []
    # project deletes are not blocked either
    pid2 = project(u, "two")
    job2 = upload(u, pid2, clips["720p"])["prepare_job_id"]
    assert u.delete(f"/api/v2/projects/{pid2}", base_url=BASE).status_code == 200
    assert worker.conn.execute("SELECT status FROM jobs WHERE id=?", (job2,)).fetchone()[0] == "cancelled"


def test_purge_while_preparing_never_attaches_derivatives(make_user, worker, auto_prepare, clips, monkeypatch):
    u = make_user()
    pid = project(u)
    body = upload(u, pid, clips["720p"])
    mid, jid = body["media"]["id"], body["prepare_job_id"]
    real = prepare.JOB.handler

    def handler_then_purge(ctx):
        out = real(ctx)                                           # files made in tmp...
        c = connect()
        try:
            media_delete.purge_media(c, u.id, mid)                # ...then the file is deleted
        finally:
            c.close()
        return out
    monkeypatch.setattr(prepare.JOB, "handler", handler_then_purge)
    drain_prepare(worker)
    assert worker.conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] in ("cancelled", "failed")
    _no_leftovers(worker, u, pid, jid)


def test_commit_refuses_a_purged_file_even_without_a_cancel_flag(make_user, worker, auto_prepare, clips, monkeypatch):
    u = make_user()
    pid = project(u)
    body = upload(u, pid, clips["720p"])
    mid, jid = body["media"]["id"], body["prepare_job_id"]
    real = prepare.JOB.handler

    def handler_then_mark(ctx):
        out = real(ctx)
        c = connect()
        try:
            c.execute("UPDATE media_assets SET deleted_at='x', purged_at='x' WHERE id=?", (mid,))
        finally:
            c.close()
        return out
    monkeypatch.setattr(prepare.JOB, "handler", handler_then_mark)
    drain_prepare(worker)
    row = worker.conn.execute("SELECT status, error_summary FROM jobs WHERE id=?", (jid,)).fetchone()
    assert row["status"] == "failed" and "deleted" in row["error_summary"]
    _no_leftovers(worker, u, pid, jid)


# ── orphan sweep ───────────────────────────────────────────────────────────

def test_startup_sweep_removes_orphaned_derivative_files_only(make_user, worker, auto_prepare, clips):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["720p"])["media"]["id"]
    drain_prepare(worker)
    kept = deriv_files(u.id, pid)
    derived = storage.project_dir(u.id, pid) / "derived"
    (derived / "stray_proxy_123.mp4").write_bytes(b"x" * 100)
    originals = sorted(p.name for p in (storage.project_dir(u.id, pid) / "originals").iterdir())
    c = connect()
    try:
        assert prepare.sweep_orphan_derivatives(c) >= 1
    finally:
        c.close()
    assert deriv_files(u.id, pid) == kept
    assert sorted(p.name for p in (storage.project_dir(u.id, pid) / "originals").iterdir()) == originals
    assert status(u, mid)["state"] == "ready"


def test_time_limit_scales_with_duration(make_user, worker, auto_prepare, clips):
    u = make_user()
    pid = project(u)
    jid = upload(u, pid, clips["long"])["prepare_job_id"]
    row = worker.conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    ctx = runner.JobContext(worker, row)
    assert prepare._max_runtime(ctx) == 900 + 2 * 40
    assert prepare.JOB.lane == "light"
    u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE)


def test_project_derivatives_batch(make_user, worker, auto_prepare, clips):
    u, other = make_user(), make_user()
    pid = project(u)
    a = upload(u, pid, clips["720p"])["media"]["id"]
    b = upload(u, pid, clips["audio"])["media"]["id"]
    got = u.get(f"/api/v2/projects/{pid}/derivatives", base_url=BASE).get_json()["media"]
    assert set(got) == {a, b} and all(s["state"] == "preparing" for s in got.values())
    drain_prepare(worker)
    got = u.get(f"/api/v2/projects/{pid}/derivatives", base_url=BASE).get_json()["media"]
    assert got[a]["state"] == "ready" and got[b]["state"] == "ready"
    assert other.get(f"/api/v2/projects/{pid}/derivatives", base_url=BASE).status_code == 404


def test_prepare_dedup_is_atomic_across_connections(make_user, clips, monkeypatch):
    """Two connections ask at the same moment; the first is held inside its
    transaction right after its 'no job yet' check. Only one job is created."""
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["720p"])["media"]["id"]           # auto-prepare is off here
    row = connect().execute("SELECT * FROM media_assets WHERE id=?", (mid,)).fetchone()
    real = prepare.active_job
    first_checked, release = threading.Event(), threading.Event()

    def slow_check(conn, owner, media_id):
        found = real(conn, owner, media_id)
        if not first_checked.is_set():
            first_checked.set()
            release.wait(5)                      # hold the write lock after the check
        return found
    monkeypatch.setattr(prepare, "active_job", slow_check)
    ids, errors = [], []

    def ask():
        c = connect()
        try:
            ids.append(prepare.queue(c, u.id, row))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            c.close()
    a = threading.Thread(target=ask)
    a.start()
    assert first_checked.wait(5)
    b = threading.Thread(target=ask)
    b.start()
    time.sleep(0.3)                              # b is now waiting for the lock
    release.set()
    a.join(10); b.join(10)
    assert not errors and len(ids) == 2 and ids[0] == ids[1]
    c = connect()
    try:
        n = c.execute("SELECT COUNT(*) FROM jobs j JOIN job_inputs i ON i.job_id=j.id WHERE i.media_id=?"
                      " AND j.type='video.prepare'", (mid,)).fetchone()[0]
        assert n == 1
        c.execute("UPDATE jobs SET status='cancelled' WHERE id=?", (ids[0],))
    finally:
        c.close()
