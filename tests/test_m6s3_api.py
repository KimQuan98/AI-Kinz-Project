"""
M6 S3: video.extract_audio and the two new routes (PHASE3_M6_PLAN.md §5.1,
§6.3, §10.3 "Extract audio", §10.5 security).

  * AAC → .m4a stream copy (bit-identical packets), PCM → FLAC, MP3 → .mp3;
    a file with no sound → 422 no_audio; the original's SHA-256 is unchanged
    (checked before and after by the job, and again here); the new file is in
    the same project, linked to its source, and prepared like an upload;
  * cancel leaves nothing; a crash after the rename is recovered (on_commit
    runs); a source purged mid-job stores nothing; one active job per source;
  * owner-only (404 for another user), CSRF / Origin, closed bodies;
  * GET /sequences/<sid>/duck-envelope: needs_analysis with no envelope, then
    ready once the dialogue is analysed; revision; unknown parameters.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import threading
import time

import pytest

from conftest import BASE, ORIGIN, file_tuple
from processors import FFMPEG
from studio_api import media_delete, storage
from studio_api.db import connect
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import Worker
from studio_api.media_validation import audio_channels
from studio_api.video import duck, extract_audio, probe

EX, PREP, ANALYZE = [extract_audio.TYPE], ["video.prepare"], ["video.analyze"]


def ff(*args):
    subprocess.run([FFMPEG, "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("s3clips")
    c = {}
    c["aac"] = d / "talk.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=3", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(c["aac"]))
    c["pcm"] = d / "pcm.mov"
    ff("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=3", "-f", "lavfi", "-i", "sine=frequency=330:duration=3",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
       str(c["pcm"]))
    c["mp3"] = d / "voice.mp3"
    ff("-f", "lavfi", "-i", "sine=frequency=220:duration=3", "-c:a", "libmp3lame", str(c["mp3"]))
    c["silent"] = d / "silent.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=2", "-c:v", "libx264", "-preset", "ultrafast",
       "-pix_fmt", "yuv420p", str(c["silent"]))
    c["long"] = d / "long.mov"
    ff("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=60", "-f", "lavfi", "-i", "anoisesrc=d=60:a=0.1",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "pcm_s24le",
       str(c["long"]))
    c["speech"] = d / "speech.wav"
    ff("-i", str(__import__("pathlib").Path(__file__).parent / "fixtures" / "audio" / "speech_tts.wav"),
       "-ar", "48000", str(c["speech"]))
    c["bed"] = d / "bed.wav"
    ff("-f", "lavfi", "-i", "sine=frequency=300:duration=25", "-ar", "48000", "-ac", "2", str(c["bed"]))
    return c


@pytest.fixture
def worker():
    w = Worker()
    yield w
    w.conn.close()


@pytest.fixture
def auto_prepare(monkeypatch):
    monkeypatch.setenv("AIKINZ_AUTO_PREPARE", "1")


def drain(w, types):
    ran = []
    while (row := repo.claim_next(w.conn, include_types=types)) is not None:
        w.run_one(row)
        ran.append(row["id"])
    return ran


def project(u, name="S3"):
    return u.post("/api/v2/projects", base_url=BASE, json={"name": name, "kind": "video"}).get_json()["project"]["id"]


def upload(u, pid, path):
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()["media"]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def src_path(w, mid):
    r = w.conn.execute("SELECT storage_relpath, owner_user_id, project_id FROM media_assets WHERE id=?", (mid,)).fetchone()
    return storage.resolve_media(r["storage_relpath"], r["owner_user_id"], r["project_id"])


def extract(u, mid):
    return u.post(f"/api/v2/media/{mid}/extract-audio", base_url=BASE, json={})


def packets(path):
    """(size, md5) of every audio packet, read with stream copy (framemd5)."""
    r = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-map", "0:a:0", "-c", "copy", "-f", "framemd5", "-"],
                       capture_output=True, text=True)
    rows = [ln.split(",") for ln in r.stdout.splitlines() if ln and not ln.startswith("#")]
    assert rows
    return [(x[4].strip(), x[5].strip()) for x in rows]


# ── extraction ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name,ext,mode,codec", [("aac", ".m4a", "copy", "aac"), ("pcm", ".flac", "flac", "flac"),
                                                 ("mp3", ".mp3", "copy", "mp3")])
def test_extract_copy_or_flac_same_project_original_unchanged(make_user, worker, auto_prepare, clips,
                                                             name, ext, mode, codec):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips[name])
    drain(worker, PREP)
    src = src_path(worker, m["id"])
    before = sha(src)
    r = extract(u, m["id"])
    assert r.status_code == 202, r.get_json()
    jid = r.get_json()["job_id"]
    assert extract(u, m["id"]).get_json()["job_id"] == jid          # one active job per source
    drain(worker, EX)
    job = worker.conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    assert job["status"] == "completed", job["error_summary"]
    out = worker.conn.execute("SELECT * FROM media_assets WHERE id=?", (job["output_media_id"],)).fetchone()
    assert out["project_id"] == pid and out["owner_user_id"] == u.id and out["media_type"] == "audio"
    assert out["parent_media_id"] == m["id"] and out["role"] == "generated"
    assert out["original_filename"] == f"{clips[name].stem} (audio){ext}"
    path = src_path(worker, out["id"])
    assert path.suffix == ext and path.parent.name == "generated"
    assert probe.describe(path)["audio"]["codec"] == codec and probe.describe(path).get("video") is None
    assert sha(src) == before                                        # the original is unchanged
    if mode == "copy":
        assert packets(path) == packets(src)                          # stream copy: identical packets
    else:
        a = subprocess.run([FFMPEG, "-v", "error", "-i", str(src), "-map", "0:a:0", "-f", "s16le", "-"],
                           capture_output=True).stdout
        b = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-f", "s16le", "-"], capture_output=True).stdout
        assert a == b and len(a) > 0                                  # lossless
    # prepared through the normal flow (auto-prepare queues video.prepare for the new file)
    pj = worker.conn.execute("SELECT j.id FROM jobs j JOIN job_inputs i ON i.job_id=j.id WHERE j.type='video.prepare'"
                             " AND i.media_id=?", (out["id"],)).fetchone()
    assert pj is not None
    drain(worker, PREP)
    st = u.get(f"/api/v2/media/{out['id']}/derivatives", base_url=BASE).get_json()
    assert st["state"] == "ready", st
    got = u.get(f"/api/v2/media/{out['id']}", base_url=BASE).get_json()
    got = got.get("media", got)
    assert got["audio_channels"] == 1                                 # the lavfi sine sources are mono


def test_no_sound_is_422_and_queues_nothing(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["silent"])
    r = extract(u, m["id"])
    assert r.status_code == 422 and r.get_json()["code"] == "no_audio"
    assert drain(worker, EX) == []


def test_original_changed_during_the_job_stores_nothing(make_user, worker, clips, monkeypatch):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["aac"])
    jid = extract(u, m["id"]).get_json()["job_id"]
    real = extract_audio.sha256_file
    calls = []

    def changing(path):
        calls.append(path)
        return real(path) if len(calls) == 1 else "0" * 64          # the second hash differs
    monkeypatch.setattr(extract_audio, "sha256_file", changing)
    drain(worker, EX)
    job = worker.conn.execute("SELECT status, error_summary FROM jobs WHERE id=?", (jid,)).fetchone()
    assert job["status"] == "failed" and "changed" in job["error_summary"]
    assert worker.conn.execute("SELECT COUNT(*) FROM media_assets WHERE project_id=? AND role='generated'",
                               (pid,)).fetchone()[0] == 0
    gen = storage.project_dir(u.id, pid) / "generated"
    assert not gen.exists() or list(gen.iterdir()) == []


def test_cancel_leaves_nothing(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["long"])
    jid = extract(u, m["id"]).get_json()["job_id"]
    row = repo.claim_next(worker.conn, include_types=EX)
    t = threading.Thread(target=worker.run_one, args=(row,))
    t.start()
    c = connect()
    try:
        for _ in range(400):
            if c.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "processing":
                break
            time.sleep(0.01)
        assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
        t.join(timeout=60)
        assert c.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == "cancelled"
    finally:
        c.close()
    assert worker.conn.execute("SELECT COUNT(*) FROM media_assets WHERE project_id=? AND role='generated'",
                               (pid,)).fetchone()[0] == 0
    gen = storage.project_dir(u.id, pid) / "generated"
    assert not gen.exists() or list(gen.iterdir()) == []
    assert not (storage.tmp_root() / jid).exists()


def test_recovery_after_a_crash_runs_on_commit(make_user, worker, clips):
    """The file was moved into place but the process died before the media row:
    restart recovery validates it, inserts the row and runs on_commit (name)."""
    import shutil
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["mp3"])
    jid = extract(u, m["id"]).get_json()["job_id"]
    final = storage.project_subdir(u.id, pid, "generated") / "voice_audio.mp3"
    shutil.copy(clips["mp3"], final)
    c = connect()
    try:
        c.execute("UPDATE jobs SET status='processing', started_at='2026-12-04T00:00:00Z' WHERE id=?", (jid,))
        repo.set_expected_output(c, jid, storage.relpath_for(final))
    finally:
        c.close()
    worker.recover()
    job = worker.conn.execute("SELECT status, output_media_id FROM jobs WHERE id=?", (jid,)).fetchone()
    assert job["status"] == "completed"
    out = worker.conn.execute("SELECT * FROM media_assets WHERE id=?", (job["output_media_id"],)).fetchone()
    assert out["original_filename"] == "voice (audio).mp3" and out["parent_media_id"] == m["id"]


def test_source_purged_mid_job_stores_nothing(make_user, worker, clips, monkeypatch):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["aac"])
    jid = extract(u, m["id"]).get_json()["job_id"]
    real = extract_audio.JOB.handler

    def handler_then_purge(ctx):
        out = real(ctx)
        c = connect()
        try:
            media_delete.purge_media(c, u.id, m["id"])
        finally:
            c.close()
        return out
    monkeypatch.setattr(extract_audio.JOB, "handler", handler_then_purge)
    drain(worker, EX)
    assert worker.conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] in ("cancelled", "failed")
    assert worker.conn.execute("SELECT COUNT(*) FROM media_assets WHERE project_id=? AND role='generated'",
                               (pid,)).fetchone()[0] == 0
    gen = storage.project_dir(u.id, pid) / "generated"
    assert not gen.exists() or list(gen.iterdir()) == []


# ── security ──────────────────────────────────────────────────────────────

def test_extract_owner_only_csrf_and_closed_body(make_user, anon, worker, clips):
    u, other = make_user(), make_user()
    pid = project(u)
    m = upload(u, pid, clips["aac"])
    assert extract(other, m["id"]).status_code == 404                 # another user: not found
    assert extract(other, "0" * 32).status_code == 404
    r = anon.post(f"/api/v2/media/{m['id']}/extract-audio", base_url=BASE, headers=ORIGIN, json={})
    assert r.status_code in (400, 401, 403)                           # refused (CSRF before login)
    r = u.client.post(f"/api/v2/media/{m['id']}/extract-audio", base_url=BASE, headers=ORIGIN, json={})
    assert r.status_code in (400, 403)                                # no CSRF token
    r = u.client.post(f"/api/v2/media/{m['id']}/extract-audio", base_url=BASE,
                      headers={"X-CSRFToken": u.token, "Origin": "http://evil.example"}, json={})
    assert r.status_code in (400, 403)                                # foreign Origin
    for body in ({"codec": "flac"}, [], {"x": 1}):
        assert u.post(f"/api/v2/media/{m['id']}/extract-audio", base_url=BASE, json=body).status_code == 400
    assert drain(worker, EX) == []                                    # nothing was queued by any of these


# ── duck-envelope ─────────────────────────────────────────────────────────

def test_duck_envelope_route(make_user, anon, worker, clips):
    u, other = make_user(), make_user()
    pid = project(u)
    sp = upload(u, pid, clips["speech"])
    bed = upload(u, pid, clips["bed"])
    r = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "Mix"})
    assert r.status_code == 201
    seq = r.get_json()
    sid = seq["sequence"]["id"]
    tl = json.loads(json.dumps(seq["timeline"]))
    audio = [t for t in tl["tracks"] if t["kind"] == "audio"]
    audio[0]["items"] = [{"id": "c_d", "media_id": sp["id"], "start_us": 1_000_000, "in_us": 0,
                          "out_us": 20_000_000}]
    music = {"id": "t_mu", "kind": "audio", "name": "Music", "role": "music", "gain_db": 0.0, "muted": False,
             "solo": False, "locked": False,
             "duck": {"under": audio[0]["role"], "amount_db": 12.0, "attack_ms": 20, "release_ms": 400},
             "items": [{"id": "c_m", "media_id": bed["id"], "start_us": 0, "in_us": 0, "out_us": 10_000_000,
                        "loop": {"length_us": 24_000_000, "phase_us": 0}}]}
    tl["tracks"].append(music)
    rev = seq["sequence"]["revision"]
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE, json={"base_revision": rev, "timeline": tl})
    assert r.status_code == 200, r.get_json()
    rev = r.get_json()["revision"]
    # not analysed yet → needs_analysis, no envelope
    g = u.get(f"/api/v2/sequences/{sid}/duck-envelope", base_url=BASE)
    assert g.status_code == 200
    body = g.get_json()
    assert body["status"] == "needs_analysis" and body["missing"] == [sp["id"]] and body["tracks"] == {}
    assert body["revision"] == rev
    # analyse the dialogue → ready, the same envelope as duck.duck_envelope on the saved document
    assert u.post(f"/api/v2/media/{sp['id']}/video-analyze", base_url=BASE).status_code == 202
    drain(worker, ANALYZE)
    body = u.get(f"/api/v2/sequences/{sid}/duck-envelope?revision={rev}", base_url=BASE).get_json()
    assert body["status"] == "ready", body
    assert body["tracks"]["t_mu"]["ranges"] and body["tracks"]["t_mu"]["steps"]
    from studio_api.video import analyze
    saved = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["timeline"]
    planning = analyze.cached(worker.conn, u.id, sp["id"])["planning"]
    assert planning["sound"]["energy_active"] and "noise_floor_db" in planning["sound"]
    want = duck.duck_envelope(saved, {sp["id"]: planning, bed["id"]: None})
    assert {k: v for k, v in body.items() if k != "revision"} == json.loads(json.dumps(want))
    # params, other users, anonymous
    assert u.get(f"/api/v2/sequences/{sid}/duck-envelope?rev=1", base_url=BASE).status_code == 400
    assert u.get(f"/api/v2/sequences/{sid}/duck-envelope?revision=x", base_url=BASE).status_code == 422
    assert u.get(f"/api/v2/sequences/{sid}/duck-envelope?revision=999", base_url=BASE).status_code == 404
    assert other.get(f"/api/v2/sequences/{sid}/duck-envelope", base_url=BASE).status_code == 404
    assert anon.get(f"/api/v2/sequences/{sid}/duck-envelope", base_url=BASE).status_code in (401, 403)


# ── channel counts ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("desc,ch", [
    ("Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, stereo, fltp, 128 kb/s", 2),
    ("Audio: pcm_s16le, 44100 Hz, mono, s16, 705 kb/s", 1),
    ("Audio: ac3, 48000 Hz, 5.1(side), fltp, 384 kb/s", 6),
    ("Audio: pcm_s24le, 48000 Hz, 4 channels, s32 (24 bit)", 4),
    ("Audio: opus, 48000 Hz, 7.1, fltp", 8),
    ("Audio: weird, 48000 Hz", None)])
def test_audio_channels_from_the_stream_line(desc, ch):
    assert audio_channels(desc) == ch
