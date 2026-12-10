"""M7 render lifecycle through the API and the job runner (PHASE3_PLAN §4.6–§4.8).

  * render: a frozen saved revision (pinned), exports media row + renders row,
    named "<sequence> (rev N).ext", history, stats in the job result;
  * refusals: 404 other user / unknown sequence, 400 closed body, 422 bad
    settings, 409 needs_analysis (ducking) and media_removed, CSRF;
  * Rendered preview: light-lane job, owner-only GET with no-store and Range,
    an unchanged revision is reused segment for segment;
  * cancel kills only that job's FFmpeg — another user's render finishes;
  * a crash after some segments → restart recovery marks it interrupted →
    retry reuses the cached segments;
  * video.stabilize: a version row, the original's bytes unchanged (GET /media/<mid>/stabilize).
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
from studio_api import storage
from studio_api.db import connect
from studio_api.jobs import procs, repository as repo
from studio_api.jobs.runner import Worker
from studio_api.video import preview_job, render, render_job, stabilize

RENDER, PREVIEW, STAB = [render_job.TYPE], [preview_job.TYPE], [stabilize.TYPE]


def ff(*args):
    subprocess.run([FFMPEG, "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("m7clips")
    c = {"talk": d / "talk.mp4", "long": d / "long.mp4", "shaky": d / "shaky.mp4"}
    ff("-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=6", "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(c["talk"]))
    ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=40", "-f", "lavfi", "-i", "sine=frequency=330:duration=40",
       "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(c["long"]))
    # a moving test card cropped from a jittering window: something for vidstab to track
    ff("-f", "lavfi", "-i", "testsrc2=s=480x360:r=30:d=3", "-vf",
       "crop=320:240:80+40*sin(n*1.7):60+30*cos(n*2.3)", "-c:v", "libx264", "-preset", "ultrafast",
       "-pix_fmt", "yuv420p", str(c["shaky"]))
    return c


@pytest.fixture
def worker():
    w = Worker()
    yield w
    w.conn.close()


def drain(w, types):
    ran = []
    while (row := repo.claim_next(w.conn, include_types=types)) is not None:
        w.run_one(row)
        ran.append(row["id"])
    return ran


def clear_queue(conn, keep=()):
    """Cancel queued M7 jobs other tests left behind, so a claim picks this test's job."""
    marks = ",".join("?" * len(keep)) or "''"
    conn.execute(f"UPDATE jobs SET status='cancelled' WHERE status='queued' AND type IN (?,?,?)"
                 f" AND id NOT IN ({marks})", (*RENDER, *PREVIEW, *STAB, *keep))


def project(u, name="M7"):
    return u.post("/api/v2/projects", base_url=BASE, json={"name": name, "kind": "video"}).get_json()["project"]["id"]


def upload(u, pid, path):
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()["media"]


def sequence(u, pid, mid, seconds=3.0, name="Main", w=640, h=360, duck=False):
    r = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": name})
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    seq = r.get_json()
    sid, t = seq["sequence"]["id"], seq["timeline"]
    t["settings"]["width"], t["settings"]["height"] = w, h
    out = int(seconds * 1_000_000)
    t["tracks"][0]["items"].append({"id": "c_v", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": out,
                                    "link": "l_1"})
    t["tracks"][1]["items"].append({"id": "c_a", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": out,
                                    "link": "l_1"})
    if duck:
        t["tracks"][1]["role"] = "dialogue"
        t["tracks"].append({"id": "t_m", "kind": "audio", "name": "Music", "role": "music", "gain_db": 0.0,
                            "muted": False, "solo": False, "locked": False,
                            "duck": {"under": "dialogue", "amount_db": 12},
                            "items": [{"id": "c_m", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": out}]})
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
              json={"base_revision": seq["sequence"]["revision"], "timeline": t})
    assert r.status_code == 200, r.get_data(as_text=True)[:400]
    return sid, r.get_json()["revision"]


def start(u, sid, rev, **settings):
    return u.post(f"/api/v2/sequences/{sid}/render", base_url=BASE,
                  json={"revision": rev, "settings": {"format": "mp4_h264", "captions": "none", **settings}})


def job(w, jid):
    return w.conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def media_path(w, mid):
    r = w.conn.execute("SELECT storage_relpath, owner_user_id, project_id FROM media_assets WHERE id=?",
                       (mid,)).fetchone()
    return storage.resolve_media(r["storage_relpath"], r["owner_user_id"], r["project_id"])


# ── render lifecycle ───────────────────────────────────────────────────────

def test_render_a_saved_revision_into_exports(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["talk"])
    sid, rev = sequence(u, pid, m["id"], name="My cut")
    before = sha(media_path(worker, m["id"]))
    r = start(u, sid, rev, quality="small")
    assert r.status_code == 202, r.get_data(as_text=True)
    jid = r.get_json()["job_id"]
    assert r.get_json()["settings"]["quality"] == "small"
    pinned = worker.conn.execute("SELECT pinned FROM sequence_revisions WHERE sequence_id=? AND revision=?",
                                 (sid, rev)).fetchone()
    assert pinned and pinned[0]
    drain(worker, RENDER)
    j = job(worker, jid)
    assert j["status"] == "completed", j["error_summary"]
    out = worker.conn.execute("SELECT * FROM media_assets WHERE id=?", (j["output_media_id"],)).fetchone()
    assert out["role"] == "export" and out["project_id"] == pid and out["media_type"] == "video"
    assert out["original_filename"] == f"My cut (rev {rev}).mp4"
    p = media_path(worker, out["id"])
    assert p.is_file() and storage.project_dir(u.id, pid) in p.parents
    rr = worker.conn.execute("SELECT * FROM renders WHERE job_id=?", (jid,)).fetchone()
    assert rr["sequence_id"] == sid and rr["revision"] == rev and rr["output_media_id"] == out["id"]
    res = json.loads(j["result_json"])
    assert res["frames"] == 90 and res["output"]["frames"] == 90 and "segment_keys" not in res
    assert sha(media_path(worker, m["id"])) == before                     # the original is never touched
    h = u.get(f"/api/v2/sequences/{sid}/renders", base_url=BASE).get_json()["renders"]
    assert h[0]["job"]["id"] == jid and h[0]["revision"] == rev and h[0]["output"]["media_id"] == out["id"]
    assert u.get(h[0]["output"]["url"], base_url=BASE).status_code == 200


def test_render_runs_the_pinned_revision_not_the_latest(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["talk"])
    sid, rev = sequence(u, pid, m["id"], seconds=2.0)
    jid = start(u, sid, rev).get_json()["job_id"]
    t = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["timeline"]
    t["tracks"][0]["items"][0]["out_us"] = t["tracks"][1]["items"][0]["out_us"] = 4_000_000
    assert u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
                 json={"base_revision": rev, "timeline": t}).status_code == 200
    drain(worker, RENDER)
    assert json.loads(job(worker, jid)["result_json"])["frames"] == 60      # 2 s, as when it was queued


def test_render_refusals(make_user, worker, clips):
    u, other = make_user(), make_user()
    pid = project(u)
    m = upload(u, pid, clips["talk"])
    sid, rev = sequence(u, pid, m["id"])
    assert start(other, sid, rev).status_code == 404
    assert start(u, "0" * 32, rev).status_code == 404
    assert u.post(f"/api/v2/sequences/{sid}/render", base_url=BASE, json={"revision": rev}).status_code == 400
    assert u.post(f"/api/v2/sequences/{sid}/render", base_url=BASE,
                  json={"revision": rev, "settings": {}, "x": 1}).status_code == 400
    assert start(u, sid, rev, format="avi").status_code == 422
    assert start(u, sid, rev, format="wav", captions="burn").status_code == 422
    assert start(u, sid, 99).status_code == 404
    assert start(u, sid, True).status_code == 422
    assert other.get(f"/api/v2/sequences/{sid}/renders", base_url=BASE).status_code == 404
    r = u.client.post(f"/api/v2/sequences/{sid}/render", base_url=BASE, headers={"Origin": ORIGIN},
                      json={"revision": rev, "settings": {"format": "mp4_h264"}})
    assert r.status_code in (400, 403)                                       # no CSRF token
    fm = u.get("/api/v2/video/render-formats", base_url=BASE).get_json()
    assert {f["id"] for f in fm["formats"]} == set(render.FORMATS) and fm["gif"]["max_s"] == 60


def test_ducking_without_analysis_is_409_needs_analysis(make_user, clips):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["talk"])
    sid, rev = sequence(u, pid, m["id"], duck=True)
    r = start(u, sid, rev)
    assert r.status_code == 409 and r.get_json()["code"] == "needs_analysis"
    assert r.get_json()["missing"]
    assert start(u, sid, rev, format="gif").status_code == 202                # no sound, no ducking needed


def test_a_removed_clip_is_409_media_removed(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["talk"])
    sid, rev = sequence(u, pid, m["id"])
    worker.conn.execute("UPDATE media_assets SET deleted_at='2026-12-10T00:00:00Z' WHERE id=?", (m["id"],))
    r = start(u, sid, rev)
    assert r.status_code == 409 and r.get_json()["code"] == "media_removed"


# ── Rendered preview ───────────────────────────────────────────────────────

def test_rendered_preview_is_owner_only_no_store_and_reused(make_user, worker, clips):
    u, other = make_user(), make_user()
    pid = project(u)
    m = upload(u, pid, clips["talk"])
    sid, rev = sequence(u, pid, m["id"])
    r = u.post(f"/api/v2/sequences/{sid}/preview", base_url=BASE, json={"revision": rev})
    assert r.status_code == 202
    jid = r.get_json()["job_id"]
    assert u.post(f"/api/v2/sequences/{sid}/preview", base_url=BASE,
                  json={"revision": rev}).get_json()["job_id"] == jid             # the same request, one job
    assert other.post(f"/api/v2/sequences/{sid}/preview", base_url=BASE, json={"revision": rev}).status_code == 404
    drain(worker, PREVIEW)
    j = job(worker, jid)
    assert j["status"] == "completed", j["error_summary"]
    assert j["output_media_id"] is None
    res = json.loads(j["result_json"])
    assert res["frames"] == 90 and res["rendered"] >= 1 and res["height"] == 360
    g = u.get(res["url"], base_url=BASE)
    assert g.status_code == 200 and g.headers["Cache-Control"] == "no-store" and g.mimetype == "video/mp4"
    part = u.get(res["url"], base_url=BASE, headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.data) == 100
    assert other.get(res["url"], base_url=BASE).status_code == 404                # the cache is split by owner
    assert u.get("/api/v2/previews/" + "x" * 64, base_url=BASE).status_code == 404
    assert u.get("/api/v2/previews/..%2f..%2fdb", base_url=BASE).status_code == 404
    again = u.post(f"/api/v2/sequences/{sid}/preview", base_url=BASE, json={"revision": rev}).get_json()["job_id"]
    drain(worker, PREVIEW)
    assert job(worker, again)["status"] == "completed", job(worker, again)["error_summary"]
    res2 = json.loads(job(worker, again)["result_json"])
    assert res2["key"] == res["key"] and res2["rendered"] == 0 and res2["reused"] == res["segments"]
    rng = u.post(f"/api/v2/sequences/{sid}/preview", base_url=BASE,
                 json={"revision": rev, "range": {"in_us": 1_000_000, "out_us": 2_000_000}})
    assert rng.status_code == 202
    drain(worker, PREVIEW)
    assert json.loads(job(worker, rng.get_json()["job_id"])["result_json"])["frames"] == 30
    assert u.post(f"/api/v2/sequences/{sid}/preview", base_url=BASE,
                  json={"revision": rev, "range": {"in_us": 9_000_000, "out_us": 10_000_000}}).status_code == 422


# ── cancel: only that job's FFmpeg ─────────────────────────────────────────

def test_cancelling_one_render_leaves_another_users_ffmpeg_running(make_user, clips):
    ua, ub = make_user(), make_user()
    jobs = {}
    for name, u in (("a", ua), ("b", ub)):
        pid = project(u)
        m = upload(u, pid, clips["long"])
        sid, rev = sequence(u, pid, m["id"], seconds=30.0, w=1920, h=1080)
        jobs[name] = (u, start(u, sid, rev, quality="high").get_json()["job_id"])
    workers = [Worker(), Worker()]
    clear_queue(workers[0].conn, [jobs["a"][1], jobs["b"][1]])
    threads = []
    try:
        for w, name in zip(workers, ("a", "b")):
            row = repo.claim_next(w.conn, include_types=RENDER)
            assert row["id"] in {jobs["a"][1], jobs["b"][1]}
            threads.append(threading.Thread(target=w.run_one, args=(row,)))
        for t in threads:
            t.start()
        ja, jb = jobs["a"][1], jobs["b"][1]
        end = time.time() + 60
        while time.time() < end and not (procs.active_count(ja) and procs.active_count(jb)):
            time.sleep(0.05)
        assert procs.active_count(ja) >= 1 and procs.active_count(jb) >= 1
        assert jobs["b"][0].post(f"/api/v2/jobs/{ja}/cancel", base_url=BASE).status_code == 404   # not B's job
        assert jobs["a"][0].post(f"/api/v2/jobs/{ja}/cancel", base_url=BASE).status_code == 200
        end = time.time() + 30
        while time.time() < end and procs.active_count(ja):
            time.sleep(0.05)
        assert procs.active_count(ja) == 0
        assert procs.active_count(jb) >= 1                                   # B's FFmpeg is still running
        for t in threads:
            t.join(300)
        c = connect()
        try:
            sa = c.execute("SELECT status FROM jobs WHERE id=?", (ja,)).fetchone()[0]
            sb = c.execute("SELECT status, error_summary FROM jobs WHERE id=?", (jb,)).fetchone()
        finally:
            c.close()
        assert sa == "cancelled"
        assert sb["status"] == "completed", sb["error_summary"]
        assert not (storage.tmp_root() / ja).exists()
    finally:
        for w in workers:
            w.conn.close()


# ── crash → recovery → retry reuses segments ───────────────────────────────

class Crash(BaseException):
    """Stands in for the process dying (not an Exception: nothing catches it)."""


def test_restart_recovery_then_retry_reuses_rendered_segments(make_user, worker, clips, monkeypatch):
    monkeypatch.setattr(render_job.compiler, "FINAL_SEGMENT_S", 2)
    monkeypatch.setattr(render_job.compiler, "MIN_SEGMENT_S", 0)
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["talk"])
    sid, rev = sequence(u, pid, m["id"], seconds=6.0)
    jid = start(u, sid, rev).get_json()["job_id"]
    clear_queue(worker.conn, [jid])
    real_env = render_job.job_env
    k = 2

    def crashing_env(ctx, cache):
        env = real_env(ctx, cache)
        done = {"n": 0}

        def progress(pct, step=None):
            if step is None:                                   # render_segments: a segment just finished
                done["n"] += 1
                if done["n"] == k:
                    raise Crash()
            env_progress(pct, step)
        env_progress = env.progress
        env.progress = progress
        return env

    monkeypatch.setattr(render_job, "job_env", crashing_env)
    row = repo.claim_next(worker.conn, include_types=RENDER)
    with pytest.raises(Crash):
        worker.run_one(row)
    assert job(worker, jid)["status"] == "processing"           # as the dead process left it
    monkeypatch.setattr(render_job, "job_env", real_env)
    worker.recover()
    assert job(worker, jid)["status"] == "interrupted"
    r = u.post(f"/api/v2/jobs/{jid}/retry", base_url=BASE)
    assert r.status_code in (200, 201, 202), r.get_data(as_text=True)
    new = r.get_json().get("job_id") or r.get_json()["job"]["id"]
    drain(worker, RENDER)
    j = job(worker, new)
    assert j["status"] == "completed", j["error_summary"]
    res = json.loads(j["result_json"])
    assert res["segments"] == 3 and res["reused"] >= k and res["rendered"] == res["segments"] - res["reused"]
    assert worker.conn.execute("SELECT COUNT(*) FROM renders WHERE sequence_id=?", (sid,)).fetchone()[0] == 1


# ── stabilise: a version, never the original ───────────────────────────────

def test_stabilize_makes_a_version_and_leaves_the_original(make_user, worker, clips):
    if not stabilize.vidstab_available():
        pytest.skip("this FFmpeg has no vidstab")
    u, other = make_user(), make_user()
    pid = project(u)
    m = upload(u, pid, clips["shaky"])
    before = sha(media_path(worker, m["id"]))
    assert other.post(f"/api/v2/media/{m['id']}/stabilize", base_url=BASE, json={}).status_code == 404
    assert u.post(f"/api/v2/media/{m['id']}/stabilize", base_url=BASE, json={"x": 1}).status_code == 400
    r = u.post(f"/api/v2/media/{m['id']}/stabilize", base_url=BASE, json={})
    assert r.status_code == 202, r.get_data(as_text=True)
    jid = r.get_json()["job_id"]
    v = u.get(f"/api/v2/media/{m['id']}/stabilize", base_url=BASE).get_json()
    assert v["available"] is True and v["job"]["id"] == jid
    drain(worker, STAB)
    j = job(worker, jid)
    assert j["status"] == "completed", j["error_summary"]
    assert sha(media_path(worker, m["id"])) == before
    out = worker.conn.execute("SELECT * FROM media_assets WHERE id=?", (j["output_media_id"],)).fetchone()
    assert out["project_id"] == pid and out["id"] != m["id"]
    vs = u.get(f"/api/v2/media/{m['id']}/stabilize", base_url=BASE).get_json()["stabilised"]
    assert [x["media_id"] for x in vs] == [out["id"]]
    assert other.get(f"/api/v2/media/{m['id']}/stabilize", base_url=BASE).status_code == 404


def test_stabilize_unavailable_is_422(make_user, clips, monkeypatch):
    monkeypatch.setattr(stabilize, "vidstab_available", lambda: False)
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["shaky"])
    r = u.post(f"/api/v2/media/{m['id']}/stabilize", base_url=BASE, json={})
    assert r.status_code == 422 and r.get_json()["code"] == "unavailable"


# ── deletion while a render runs (review of 304d07a, item 1) ───────────────

def _no_export_left(w, jid, sid, pid):
    """The job failed or was interrupted and left nothing: no file, no media row, no renders row."""
    j = job(w, jid)
    owner = j["owner_user_id"]
    rel = j["expected_output_relpath"]
    assert rel, "the output had been moved into exports before the commit"
    assert not storage.resolve_media(rel, owner, pid).exists()
    assert w.conn.execute("SELECT COUNT(*) FROM media_assets WHERE storage_relpath=?", (rel,)).fetchone()[0] == 0
    assert w.conn.execute("SELECT COUNT(*) FROM media_assets WHERE project_id=? AND role='export'",
                          (pid,)).fetchone()[0] == 0
    assert w.conn.execute("SELECT COUNT(*) FROM renders WHERE sequence_id=? OR job_id=?",
                          (sid, jid)).fetchone()[0] == 0
    exports = storage.project_subdir(owner, pid, "exports")
    assert not any(exports.iterdir())
    assert not (storage.tmp_root() / jid).exists()            # job_tmp_dir() would create it


def test_a_sequence_deleted_while_it_renders_leaves_no_export(make_user, worker, clips, monkeypatch):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["talk"])
    sid, rev = sequence(u, pid, m["id"])
    jid = start(u, sid, rev).get_json()["job_id"]
    clear_queue(worker.conn, [jid])
    real = render_job.produce

    def produce_then_delete(*a, **k):
        out = real(*a, **k)                                      # the render itself finishes...
        assert u.delete(f"/api/v2/sequences/{sid}", base_url=BASE).status_code == 200   # ...then the delete
        return out

    monkeypatch.setattr(render_job, "produce", produce_then_delete)
    drain(worker, RENDER)
    j = job(worker, jid)
    assert j["status"] == "failed" and "deleted" in j["error_summary"], (j["status"], j["error_summary"])
    assert j["output_media_id"] is None
    _no_export_left(worker, jid, sid, pid)
    assert u.get(f"/api/v2/sequences/{sid}/renders", base_url=BASE).status_code == 404
    # the source file is untouched and still in the project
    assert worker.conn.execute("SELECT deleted_at FROM media_assets WHERE id=?", (m["id"],)).fetchone()[0] is None


def test_a_project_cannot_be_deleted_under_a_render_and_a_deleted_project_gets_no_export(
        make_user, worker, clips, monkeypatch):
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["talk"])
    sid, rev = sequence(u, pid, m["id"])
    jid = start(u, sid, rev).get_json()["job_id"]
    clear_queue(worker.conn, [jid])
    real = render_job.produce
    seen = {}

    def produce_and_try_delete(*a, **k):
        out = real(*a, **k)
        seen["soft"] = u.delete(f"/api/v2/projects/{pid}", base_url=BASE).status_code
        seen["permanent"] = u.delete(f"/api/v2/projects/{pid}?permanent=1", base_url=BASE).status_code
        return out

    monkeypatch.setattr(render_job, "produce", produce_and_try_delete)
    drain(worker, RENDER)
    assert seen == {"soft": 409, "permanent": 409}               # the running render blocks both deletes
    j = job(worker, jid)
    assert j["status"] == "completed", j["error_summary"]
    assert worker.conn.execute("SELECT COUNT(*) FROM renders WHERE job_id=?", (jid,)).fetchone()[0] == 1

    # A project marked deleted by any other path before the commit: the commit still refuses it.
    jid2 = start(u, sid, rev).get_json()["job_id"]
    clear_queue(worker.conn, [jid2])

    def produce_then_mark_deleted(*a, **k):
        out = real(*a, **k)
        c = connect()
        c.execute("UPDATE projects SET deleted_at=datetime('now') WHERE id=?", (pid,))
        c.commit()
        c.close()
        return out

    monkeypatch.setattr(render_job, "produce", produce_then_mark_deleted)
    drain(worker, RENDER)
    j2 = job(worker, jid2)
    assert j2["status"] == "failed" and "deleted" in j2["error_summary"]
    rel = j2["expected_output_relpath"]
    assert not storage.resolve_media(rel, j2["owner_user_id"], pid).exists()
    assert worker.conn.execute("SELECT COUNT(*) FROM media_assets WHERE storage_relpath=?", (rel,)).fetchone()[0] == 0
    assert worker.conn.execute("SELECT COUNT(*) FROM renders WHERE job_id=?", (jid2,)).fetchone()[0] == 0


def test_recovery_after_a_crash_does_not_register_a_deleted_sequences_export(make_user, worker, clips, monkeypatch):
    """The crash comes after the atomic move and before the commit; the sequence is deleted while the app
    is down. Recovery must not register the export, must remove the file, and must not fail start-up."""
    from studio_api.jobs import runner
    u = make_user()
    pid = project(u)
    m = upload(u, pid, clips["talk"])
    sid, rev = sequence(u, pid, m["id"])
    jid = start(u, sid, rev).get_json()["job_id"]
    clear_queue(worker.conn, [jid])
    real_insert = runner.insert_media_row

    def crash(*a, **k):
        raise Crash()

    monkeypatch.setattr(runner, "insert_media_row", crash)
    row = repo.claim_next(worker.conn, include_types=RENDER)
    with pytest.raises(Crash):
        worker.run_one(row)
    j = job(worker, jid)
    assert j["status"] == "processing"
    assert storage.resolve_media(j["expected_output_relpath"], j["owner_user_id"], pid).is_file()
    monkeypatch.setattr(runner, "insert_media_row", real_insert)
    assert u.delete(f"/api/v2/sequences/{sid}", base_url=BASE).status_code == 200
    summary = worker.recover()                                    # does not raise
    assert summary["interrupted"] >= 1
    assert job(worker, jid)["status"] == "interrupted"
    rel = j["expected_output_relpath"]
    assert not storage.resolve_media(rel, j["owner_user_id"], pid).exists()
    assert worker.conn.execute("SELECT COUNT(*) FROM media_assets WHERE storage_relpath=?", (rel,)).fetchone()[0] == 0
    assert worker.conn.execute("SELECT COUNT(*) FROM renders WHERE job_id=?", (jid,)).fetchone()[0] == 0
    # a retry is refused at run time: the sequence is gone
    r = u.post(f"/api/v2/jobs/{jid}/retry", base_url=BASE)
    if r.status_code in (200, 201, 202):
        new = r.get_json().get("job_id") or r.get_json()["job"]["id"]
        drain(worker, RENDER)
        assert job(worker, new)["status"] == "failed"
        assert worker.conn.execute("SELECT COUNT(*) FROM renders WHERE sequence_id=?", (sid,)).fetchone()[0] == 0
