"""
Auto Edit end to end (PHASE3_M5_PLAN.md §4, §7.1): the video.plan job with
the real worker, the API, ownership, revisions, races, purge, short-form
sequences, the extra silence pass, static portrait framing (with YuNet when
AIKINZ_TEST_YUNET points to the model) and the R1 reference-cut check.
"""
import hashlib
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import numpy as np
import pytest

import videolib
from calibrate_video_analysis import analyse_file
from conftest import BASE, file_tuple
from processors import FFMPEG
from studio_api import media_delete, models
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import JOB_TYPES, Worker
from studio_api.video import analyze, cutplan as cp, faces, plan_job, planner
from studio_api.video.timeline import validate_timeline

S = 1_000_000
ANALYZE, PLAN = ["video.analyze"], ["video.plan"]
YUNET = os.environ.get("AIKINZ_TEST_YUNET")


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("m5clips")
    return {n: videolib.build(n, d) for n in ("long_silence", "hiss", "clean")}


@pytest.fixture
def worker():
    w = Worker()
    yield w
    drain(w, None)
    w.conn.close()


def drain(w, types):
    while (row := repo.claim_next(w.conn, include_types=types)) is not None:
        w.run_one(row)


def project(u):
    return u.post("/api/v2/projects", base_url=BASE, json={"name": "M5", "kind": "video"}).get_json()["project"]["id"]


def upload(u, pid, path):
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()["media"]["id"]


def make_seq(u, pid, tracks, name="Cut"):
    s = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": name}).get_json()
    sid = s["sequence"]["id"]
    tl = s["timeline"]
    for t in tl["tracks"]:
        if t["id"] in tracks:
            t["items"] = tracks[t["id"]]
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
              json={"base_revision": 1, "timeline": tl, "reason": "manual"})
    assert r.status_code == 200, r.get_json()
    return sid, r.get_json()["revision"]


def av(mid, a, b, start=0, link="l_1", prefix="c"):
    v = {"id": f"{prefix}_v", "media_id": mid, "link": link, "start_us": start, "in_us": a, "out_us": b}
    x = {"id": f"{prefix}_a", "media_id": mid, "link": link, "start_us": start, "in_us": a, "out_us": b}
    return {"t_v1": [v], "t_a1": [x]}


def analyse(u, w, *mids):
    for m in mids:
        u.post(f"/api/v2/media/{m}/video-analyze", base_url=BASE)
    drain(w, ANALYZE)


def plan_now(u, w, sid, rev, goal="remove_silences", **params):
    r = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json={"goal": goal, "params": params,
                                                                      "base_revision": rev})
    assert r.status_code in (200, 202), r.get_json()
    drain(w, PLAN)
    plans = u.get(f"/api/v2/sequences/{sid}/plans", base_url=BASE).get_json()["plans"]
    return plans[0]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def media_path(w, mid):
    from studio_api import storage
    r = w.conn.execute("SELECT storage_relpath, owner_user_id, project_id FROM media_assets WHERE id=?",
                       (mid,)).fetchone()
    return storage.resolve_media(r["storage_relpath"], r["owner_user_id"], r["project_id"])


def test_job_type_is_light_data_and_a_cache_job():
    jt = JOB_TYPES["video.plan"]
    assert jt.lane == "light" and jt.output_kind == "data"
    assert "video.plan" in media_delete.CACHE_JOB_TYPES


def test_full_flow_plan_preview_apply_undo(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["long_silence"])
    before = sha(media_path(worker, mid))
    sid, rev = make_seq(u, pid, av(mid, 0, 20 * S))
    original = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["timeline"]
    # 1. not analysed yet → 409 needs_analysis listing exactly that file
    r = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json={"goal": "remove_silences", "base_revision": rev})
    assert r.status_code == 409 and r.get_json()["code"] == "needs_analysis" and r.get_json()["media"] == [mid]
    analyse(u, worker, mid)
    # 2. queued once; an identical request returns the same job
    body = {"goal": "remove_silences", "params": {"min_pause_s": 1.0}, "base_revision": rev}
    r1 = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json=body)
    r2 = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json=body)
    assert r1.status_code == 202 and r1.get_json()["job_id"] == r2.get_json()["job_id"]
    # a stale base revision is refused
    assert u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE,
                  json={**body, "base_revision": rev - 1}).status_code == 409
    drain(worker, PLAN)
    plans = u.get(f"/api/v2/sequences/{sid}/plans", base_url=BASE).get_json()["plans"]
    assert len(plans) == 1 and plans[0]["status"] == "proposed"
    p = plans[0]
    ops = p["plan"]["ops"]
    assert ops and all(o["op"] == "remove_range" and o["evidence"][0]["media_id"] == mid for o in ops)
    assert any(o["start_us"] <= int(8.3 * S) and o["end_us"] >= int(11.1 * S) for o in ops)   # the 8–11.5 s pause
    # 3. same parameters after completion → the existing plan (200); a changed parameter → a new job
    r = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json=body)
    assert r.status_code == 200 and r.get_json()["plan"]["id"] == p["id"]
    r = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json={**body, "params": {"min_pause_s": 2.0}})
    assert r.status_code == 202
    drain(worker, PLAN)
    # 4. preview: nothing written
    ids = [o["id"] for o in ops]
    pv = u.post(f"/api/v2/plans/{p['id']}/preview", base_url=BASE, json={"enabled": ids}).get_json()
    assert pv["duration_us"] < 20 * S and pv["report"]["removed_us"] > 3 * S
    assert u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["sequence"]["revision"] == rev
    for bad in ([], ["o_99"], [ids[0], ids[0]]):
        assert u.post(f"/api/v2/plans/{p['id']}/preview", base_url=BASE, json={"enabled": bad}).status_code == 422
    # 5. apply: explicit confirmation and the current base revision are required
    assert u.post(f"/api/v2/plans/{p['id']}/apply", base_url=BASE,
                  json={"enabled": ids, "base_revision": rev}).status_code == 422
    assert u.post(f"/api/v2/plans/{p['id']}/apply", base_url=BASE,
                  json={"enabled": [], "base_revision": rev, "confirm": True}).status_code == 422
    r = u.post(f"/api/v2/plans/{p['id']}/apply", base_url=BASE, json={"enabled": ids, "base_revision": rev,
                                                                       "confirm": True})
    assert r.status_code == 200, r.get_json()
    new_rev = r.get_json()["revision"]
    assert new_rev == rev + 1 and r.get_json()["sequence"]["sequence"]["duration_us"] == pv["duration_us"]
    revs = u.get(f"/api/v2/sequences/{sid}/revisions", base_url=BASE).get_json()["revisions"]
    assert revs[0]["reason"] == "plan" and revs[0]["pinned"] and revs[0]["label"].startswith("Remove silences")
    assert u.get(f"/api/v2/plans/{p['id']}", base_url=BASE).get_json()["plan"]["status"] == "applied"
    # a second apply or a discard after applying is refused
    assert u.post(f"/api/v2/plans/{p['id']}/apply", base_url=BASE,
                  json={"enabled": ids, "base_revision": new_rev, "confirm": True}).status_code == 409
    assert u.post(f"/api/v2/plans/{p['id']}/discard", base_url=BASE).status_code == 409
    # 6. undo = restore the previous revision: the exact original document
    r = u.post(f"/api/v2/sequences/{sid}/restore", base_url=BASE, json={"revision": rev, "base_revision": new_rev})
    assert r.status_code == 200 and r.get_json()["timeline"] == original
    # 7. the media file was never written
    assert sha(media_path(worker, mid)) == before


def test_plan_becomes_stale_when_the_sequence_changes_while_planning(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["long_silence"])
    sid, rev = make_seq(u, pid, av(mid, 0, 20 * S))
    analyse(u, worker, mid)
    assert u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE,
                  json={"goal": "remove_silences", "base_revision": rev}).status_code == 202
    tl = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["timeline"]
    tl["markers"] = [{"id": "m_1", "at_us": S, "label": "x"}]
    assert u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
                 json={"base_revision": rev, "timeline": tl, "reason": "manual"}).status_code == 200
    drain(worker, PLAN)
    p = u.get(f"/api/v2/sequences/{sid}/plans", base_url=BASE).get_json()["plans"][0]
    assert p["status"] == "stale"
    r = u.post(f"/api/v2/plans/{p['id']}/apply", base_url=BASE,
               json={"enabled": ["o_1"], "base_revision": rev + 1, "confirm": True})
    assert r.status_code == 409


def test_changed_threshold_runs_the_extra_pass_and_changes_the_result(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["hiss"])                  # hiss ≈ −42 dBFS; the speaker pauses 9–11 s
    sid, rev = make_seq(u, pid, av(mid, 0, 20 * S))
    analyse(u, worker, mid)
    p30 = plan_now(u, worker, sid, rev, threshold_db=-30)
    p45 = plan_now(u, worker, sid, rev, threshold_db=-45)
    covers = lambda p: any(o["start_us"] <= 9.3 * S and o["end_us"] >= 10.7 * S for o in p["plan"]["ops"])  # noqa: E731
    assert covers(p30) and not covers(p45)              # at −45 dB the hiss is not silence
    assert p45["report"]["threshold_db"] == -45 and "−45" in json.dumps(p45["plan"], ensure_ascii=False) \
        or "-45" in json.dumps(p45["plan"])


def test_goal_specific_422_and_images_never_reach_m4(make_user, worker, clips, media, monkeypatch):
    calls = []
    real = analyze.queue
    monkeypatch.setattr(analyze, "queue", lambda *a, **k: calls.append(a[2]["id"]) or real(*a, **k))
    u = make_user()
    pid = project(u)
    img = upload(u, pid, media["image"])
    sid, rev = make_seq(u, pid, {"t_v1": [{"id": "c_i", "media_id": img, "start_us": 0, "in_us": 0,
                                           "out_us": 5 * S}]})
    r = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json={"goal": "scene_markers", "base_revision": rev})
    assert r.status_code == 422 and r.get_json()["code"] == "no_video_to_analyse"
    r = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json={"goal": "remove_silences", "base_revision": rev})
    assert r.status_code == 422 and r.get_json()["code"] == "no_measurable_audio"
    assert "Music is not used" in r.get_json()["error"]
    # video-only sequence (picture without its sound): no measurable audio either
    mid = upload(u, pid, clips["clean"])
    sid2, rev2 = make_seq(u, pid, {"t_v1": [{"id": "c_v", "media_id": mid, "start_us": 0, "in_us": 0,
                                             "out_us": 10 * S}]})
    r = u.post(f"/api/v2/sequences/{sid2}/plans", base_url=BASE, json={"goal": "remove_silences",
                                                                       "base_revision": rev2})
    assert r.status_code == 422 and r.get_json()["code"] == "no_measurable_audio"
    # image + dialogue: only the dialogue is requested for analysis
    sid3, rev3 = make_seq(u, pid, {"t_v1": [{"id": "c_i", "media_id": img, "start_us": 0, "in_us": 0, "out_us": 5 * S}],
                                   "t_a1": [{"id": "c_a", "media_id": mid, "start_us": 0, "in_us": 0, "out_us": 5 * S}]})
    r = u.post(f"/api/v2/sequences/{sid3}/plans", base_url=BASE, json={"goal": "dead_air", "base_revision": rev3})
    assert r.status_code == 409 and r.get_json()["media"] == [mid]
    assert img not in calls
    assert u.post(f"/api/v2/media/{img}/video-analyze", base_url=BASE).status_code == 404
    assert img not in calls


def test_plans_are_owner_only(make_user, anon, worker, clips):
    a, b = make_user(), make_user()
    pid = project(a)
    mid = upload(a, pid, clips["long_silence"])
    sid, rev = make_seq(a, pid, av(mid, 0, 20 * S))
    analyse(a, worker, mid)
    r = a.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json={"goal": "remove_silences", "base_revision": rev})
    jid = r.get_json()["job_id"]
    assert b.get(f"/api/v2/jobs/{jid}", base_url=BASE).status_code == 404
    assert b.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 404
    drain(worker, PLAN)
    p = a.get(f"/api/v2/sequences/{sid}/plans", base_url=BASE).get_json()["plans"][0]
    pid_ = p["id"]
    ids = [o["id"] for o in p["plan"]["ops"]]
    calls = [("post", f"/api/v2/sequences/{sid}/plans", {"goal": "remove_silences", "base_revision": rev}),
             ("get", f"/api/v2/sequences/{sid}/plans", None), ("get", f"/api/v2/plans/{pid_}", None),
             ("post", f"/api/v2/plans/{pid_}/preview", {"enabled": ids}),
             ("post", f"/api/v2/plans/{pid_}/apply", {"enabled": ids, "base_revision": rev, "confirm": True}),
             ("post", f"/api/v2/plans/{pid_}/discard", {}), ("post", f"/api/v2/plans/{pid_}/sequences",
                                                             {"suggestions": ids})]
    for method, url, body in calls:
        r = getattr(b, method)(url, base_url=BASE, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (url, r.status_code)
        r = getattr(anon, method)(url, base_url=BASE, **({"json": body} if body is not None else {}))
        assert r.status_code in (400, 401, 302, 403), (url, r.status_code)   # refused (CSRF or login)
    for headers in ({}, {"X-CSRFToken": a.token, "Origin": "http://evil.example"}):
        r = a.client.post(f"/api/v2/plans/{pid_}/apply", base_url=BASE, headers=headers,
                          json={"enabled": ids, "base_revision": rev, "confirm": True})
        assert r.status_code in (400, 403)
    assert a.get(f"/api/v2/plans/{pid_}", base_url=BASE).get_json()["plan"]["status"] == "proposed"
    assert a.get(f"/api/v2/plans/{'0' * 32}", base_url=BASE).status_code == 404
    assert a.get("/api/v2/plans/not-an-id", base_url=BASE).status_code == 404


def test_apply_and_discard_racing_cannot_both_succeed(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["long_silence"])
    sid, rev = make_seq(u, pid, av(mid, 0, 20 * S))
    analyse(u, worker, mid)
    p = plan_now(u, worker, sid, rev)
    ids = [o["id"] for o in p["plan"]["ops"]]
    results, start = [], threading.Barrier(2)

    def run(fn):
        w = Worker()
        start.wait()
        try:
            fn(w.conn)
            results.append("ok")
        except (plan_job.StateConflict, cp.PlanError, Exception) as exc:  # noqa: BLE001
            results.append(type(exc).__name__)
        finally:
            w.conn.close()
    t1 = threading.Thread(target=run, args=(lambda c: plan_job.apply(c, u.id, p["id"], ids, rev),))
    t2 = threading.Thread(target=run, args=(lambda c: plan_job.discard(c, u.id, p["id"]),))
    t1.start(), t2.start()
    t1.join(), t2.join()
    assert results.count("ok") == 1, results
    status = u.get(f"/api/v2/plans/{p['id']}", base_url=BASE).get_json()["plan"]["status"]
    rev_now = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["sequence"]["revision"]
    assert (status, rev_now) in (("applied", rev + 1), ("discarded", rev))


def test_purge_and_sequence_delete_remove_plans(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["long_silence"])
    sid, rev = make_seq(u, pid, av(mid, 0, 20 * S))
    sid2, rev2 = make_seq(u, pid, av(mid, 0, 20 * S), name="Two")
    analyse(u, worker, mid)
    plan_now(u, worker, sid, rev)
    plan_now(u, worker, sid2, rev2)
    count = lambda s: worker.conn.execute("SELECT COUNT(*) FROM cut_plans WHERE sequence_id=?", (s,)).fetchone()[0]  # noqa: E731
    assert count(sid) == 1 and count(sid2) == 1
    assert u.delete(f"/api/v2/sequences/{sid2}", base_url=BASE).status_code == 200
    assert count(sid2) == 0
    # purge of a file in the sequence: its plans go too
    u.delete(f"/api/v2/sequences/{sid}", base_url=BASE)
    r = u.delete(f"/api/v2/media/{mid}?permanent=1", base_url=BASE)
    assert r.status_code == 200, r.get_json()
    assert worker.conn.execute("SELECT COUNT(*) FROM cut_plans WHERE plan_json LIKE ?", (f"%{mid}%",)).fetchone()[0] == 0


def test_purge_while_planning_stores_nothing(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["long_silence"])
    sid, rev = make_seq(u, pid, av(mid, 0, 20 * S))
    analyse(u, worker, mid)
    r = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json={"goal": "remove_silences", "base_revision": rev})
    jid = r.get_json()["job_id"]
    row = repo.claim_next(worker.conn, include_types=PLAN)
    worker.conn.execute("UPDATE media_assets SET purged_at='2026-01-01T00:00:00.000000Z' WHERE id=?", (mid,))
    worker.conn.commit() if worker.conn.in_transaction else None
    worker.run_one(row)
    job = worker.conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()["status"]
    assert job == "failed"
    assert worker.conn.execute("SELECT COUNT(*) FROM cut_plans WHERE sequence_id=?", (sid,)).fetchone()[0] == 0


def test_cancelled_plan_job_stores_nothing(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["hiss"])
    sid, rev = make_seq(u, pid, av(mid, 0, 20 * S))
    analyse(u, worker, mid)
    r = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json={"goal": "remove_silences",
                                                                       "params": {"threshold_db": -40},
                                                                       "base_revision": rev})
    jid = r.get_json()["job_id"]
    assert u.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).status_code == 200
    drain(worker, PLAN)
    assert worker.conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()["status"] == "cancelled"
    assert worker.conn.execute("SELECT COUNT(*) FROM cut_plans WHERE sequence_id=?", (sid,)).fetchone()[0] == 0


def test_short_form_creates_new_sequences_and_never_touches_the_source(make_user, worker, clips):
    u = make_user()
    pid = project(u)
    a, b = upload(u, pid, clips["long_silence"]), upload(u, pid, clips["clean"])
    tracks = av(a, 0, 20 * S)
    second = av(b, 0, 20 * S, start=20 * S, link="l_2", prefix="d")
    for k in tracks:
        tracks[k] += second[k]
    sid, rev = make_seq(u, pid, tracks)
    src = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()
    analyse(u, worker, a, b)
    p = plan_now(u, worker, sid, rev, goal="short_form", window_s=15, count=2, aspect="9:16")
    ops = p["plan"]["ops"]
    assert ops and all(o["op"] == "keep_only_ranges" for o in ops)
    assert all("Heuristic scoring" in o["reason"] for o in ops)
    # the face model is not installed in the test data dir → centred, and the suggestion says so
    assert all(f["basis"] == "centred_no_model" for o in ops for f in o["framing"])
    assert any("face model not installed" in n for o in ops for n in o["notes"])
    assert u.post(f"/api/v2/plans/{p['id']}/apply", base_url=BASE,
                  json={"enabled": [ops[0]["id"]], "base_revision": rev, "confirm": True}).status_code == 400
    r = u.post(f"/api/v2/plans/{p['id']}/sequences", base_url=BASE, json={"suggestions": [o["id"] for o in ops]})
    assert r.status_code == 201, r.get_json()
    made = r.get_json()["sequences"]
    assert len(made) == len(ops)
    for m, o in zip(made, ops):
        s = u.get(f"/api/v2/sequences/{m['id']}", base_url=BASE).get_json()
        assert s["timeline"]["settings"]["width"] == 1080 and s["timeline"]["settings"]["height"] == 1920
        v = [it for t in s["timeline"]["tracks"] if t["kind"] == "video" for it in t["items"]]
        assert v and all(it["fit"] == "cover" for it in v) and min(it["start_us"] for it in v) == 0
        a0, b0 = o["ranges"][0]
        assert abs(s["sequence"]["duration_us"] - (b0 - a0)) <= S // 30 + 1
        assert m["name"].startswith("Cut – clip")
    after = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()
    assert after["sequence"]["revision"] == rev and after["timeline"] == src["timeline"]


# ── static portrait framing with the real YuNet model (optional) ───────────

@pytest.fixture
def yunet(monkeypatch, tmp_path):
    if not YUNET or not Path(YUNET).is_file():
        pytest.skip("AIKINZ_TEST_YUNET not set (YuNet face model file)")
    d = tmp_path / "models"
    d.mkdir()
    shutil.copy(YUNET, d / models.MODELS["yunet_face"].filename)
    monkeypatch.setattr(models, "models_dir", lambda: d)
    assert faces.available()


def _face_frame(tmp, x_frac, name):
    """A 1920×1080 frame with the astronaut photo's face centred at x_frac of the width."""
    import cv2
    from skimage import data
    face = cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)          # face centre ≈ (237, 130) of 512×512
    canvas = np.full((1080, 1920, 3), 40, np.uint8)
    x0 = int(x_frac * 1920 - 237)
    x0 = max(0, min(1920 - 512, x0))
    canvas[200:712, x0:x0 + 512] = face
    p = tmp / f"{name}.png"
    cv2.imwrite(str(p), canvas)
    return p, (x0 + 237) / 1920


@pytest.mark.parametrize("where,x", [("left", 0.2), ("centre", 0.5), ("right", 0.8)])
def test_face_centre_left_centre_right(yunet, tmp_path, where, x):
    img, true_cx = _face_frame(tmp_path, x, where)
    cx, found, n = faces.face_centre(img, 0, 1, True)
    assert found == 1 and abs(cx - true_cx) < 0.03
    off = cp.portrait_offset(cx, 1920, 1080)
    assert (off > 0.3) if where == "left" else (off < -0.3) if where == "right" else abs(off) < 0.1


def test_no_face_means_centred(yunet, tmp_path):
    import cv2
    p = tmp_path / "noface.png"
    cv2.imwrite(str(p), np.full((1080, 1920, 3), 90, np.uint8))
    assert faces.face_centre(p, 0, 1, True) == (None, 0, 1)


def test_same_media_twice_with_different_ranges_gets_two_offsets(yunet, tmp_path):
    left, _ = _face_frame(tmp_path, 0.2, "l")
    right, _ = _face_frame(tmp_path, 0.8, "r")
    out = tmp_path / "moving.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-loop", "1", "-t", "10", "-i", str(left), "-loop", "1", "-t", "10",
                    "-i", str(right), "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", "-r", "10",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast", str(out)], check=True)
    a, *_ = faces.face_centre(out, 0.5, 9.5, False)
    b, *_ = faces.face_centre(out, 10.5, 19.5, False)
    assert a < 0.35 and b > 0.65
    assert cp.portrait_offset(a, 1920, 1080) > 0 > cp.portrait_offset(b, 1920, 1080)


# ── R1: reference cut re-analysed (validates cut semantics, NOT the M7 renderer) ──

SILERO = os.environ.get("AIKINZ_TEST_SILERO")


@pytest.fixture(params=["silencedetect", "silero"])
def speech_mode(request, monkeypatch, tmp_path):
    if request.param == "silero":
        if not SILERO or not Path(SILERO).is_file():
            pytest.skip("AIKINZ_TEST_SILERO not set (Silero VAD model file)")
        from studio_api.video import vad
        d = tmp_path / "models_vad"
        d.mkdir()
        shutil.copy(SILERO, d / models.MODELS["silero_vad"].filename)
        monkeypatch.setattr(models, "models_dir", lambda: d)
        assert vad.available()
    return request.param


def test_reference_cut_removes_exactly_the_planned_silences(tmp_path, speech_mode):
    """Apply the silence plan, cut the kept SOURCE ranges with FFmpeg trim and
    concat (a test helper, not a product renderer), re-analyse with M4 and
    compare speech intervals one by one with the original analysis."""
    src = videolib.build("long_silence", tmp_path)
    orig = analyse_file(src, tmp_path)
    mid = "a" * 32
    from studio_api.video.timeline import MediaFacts, new_timeline
    facts = {mid: MediaFacts("video", int(orig["duration_s"] * S), True, True)}
    doc = new_timeline()
    doc["tracks"][0]["items"] = [{"id": "c_v", "media_id": mid, "link": "l_1", "start_us": 0, "in_us": 0,
                                  "out_us": 20 * S}]
    doc["tracks"][1]["items"] = [{"id": "c_a", "media_id": mid, "link": "l_1", "start_us": 0, "in_us": 0,
                                  "out_us": 20 * S}]
    doc, dur, _w = validate_timeline(doc, facts.get)
    params = cp.normalise_params("remove_silences", {"min_pause_s": 1.0, "padding_s": 0.2})
    plan, _rep = planner.make_plan("remove_silences", params, doc, "f" * 32, 1, {mid: {"type": "video"}},
                                   {mid: orig["planning"]})
    plan = cp.validate_plan(plan, doc, dur, lambda m: m in facts)
    out, rep = cp.apply_plan(doc, plan, [o["id"] for o in plan["ops"]], {mid: "video"})
    res, res_dur, _w = validate_timeline(out, facts.get)
    kept = [(it["in_us"] / S, it["out_us"] / S) for it in next(t for t in res["tracks"] if t["id"] == "t_a1")["items"]]
    parts = "".join(f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS[v{i}];[0:a]atrim=start={a}:end={b},"
                    f"asetpts=PTS-STARTPTS[a{i}];" for i, (a, b) in enumerate(kept))
    joins = "".join(f"[v{i}][a{i}]" for i in range(len(kept)))
    ref = tmp_path / "reference_cut.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-i", str(src), "-filter_complex",
                    parts + f"{joins}concat=n={len(kept)}:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "pcm_s16le", str(ref.with_suffix(".mkv"))],
                   check=True)
    r = analyse_file(ref.with_suffix(".mkv"), tmp_path)
    # duration within one frame (+ the container's audio padding tolerance)
    assert abs(r["duration_s"] - res_dur / S) <= 1 / 30 + 0.03, (r["duration_s"], res_dur / S)
    # no silence ≥ the minimum remains beyond the kept padding
    remaining = [b - a for a, b in r["planning"]["sound"]["silences"]]
    assert all(x < params["min_pause_s"] for x in remaining), remaining
    # Speech intervals, one by one, with ABSOLUTE measures (energy-based "sound" is relative to
    # each file's level spread, so it cannot be compared across files): non-silent intervals at
    # −30 dB always, and Silero speech when it is installed. Every original interval (mapped
    # through m) lies inside exactly one output interval — not split, not lost — and every output
    # edge matches an original edge (nothing invented). Two intervals may merge across a cut,
    # because the kept padding (2 × 0.2 s) is shorter than the 0.5 s detection minimum.
    m = cp.Mapping([(a, b) for a, b in rep["removed"]])

    cut_points = [m(a) / S for a, _b in rep["removed"]]

    def compare(orig_iv, out_iv, tol, near_cut_tol=None):
        def t(x):                    # Silero is stateful: right after a cut its context differs
            if near_cut_tol and any(abs(x - c) <= 0.5 for c in cut_points):
                return near_cut_tol
            return tol
        want = [(m(int(a * S)) / S, m(int(b * S)) / S) for a, b in orig_iv if b - a >= 0.3]
        for a, b in want:
            holders = [g for g in out_iv if g[0] <= a + t(a) and g[1] >= b - t(b)]
            assert len(holders) == 1, ("lost or split", (a, b), out_iv)
        for g0, g1 in out_iv:
            if g1 - g0 < 0.3:
                continue
            assert any(abs(g0 - a) <= t(g0) for a, _b in want), ("invented start", g0, want)
            assert any(abs(g1 - b) <= t(g1) for _a, b in want), ("invented end", g1, want)

    def nonsilent(an):
        return [list(x) for x in planner._complement(an["planning"]["sound"]["silences"], an["duration_s"])]
    compare(nonsilent(orig), nonsilent(r), 0.06)
    if speech_mode == "silero":
        assert str(orig["planning"]["sound"]["active_engine"]).startswith("Silero")
        compare(orig["planning"]["sound"]["active"], r["planning"]["sound"]["active"], 0.06, near_cut_tol=0.25)


def test_plan_preflight_is_a_read_with_the_same_answer(make_user, worker, clips, media):
    u, other = make_user(), make_user()
    pid = project(u)
    mid = upload(u, pid, clips["long_silence"])
    img = upload(u, pid, media["image"])
    sid, rev = make_seq(u, pid, av(mid, 0, 20 * S))
    q = lambda s, goal, params="{}": u.get(f"/api/v2/sequences/{s}/plan-preflight", base_url=BASE,  # noqa: E731
                                          query_string={"goal": goal, "params": params})
    r = q(sid, "remove_silences")
    assert r.status_code == 200 and r.get_json()["needs_analysis"] == [mid] and r.get_json()["code"] is None
    analyse(u, worker, mid)
    assert q(sid, "remove_silences").get_json()["needs_analysis"] == []
    sid2, _ = make_seq(u, pid, {"t_v1": [{"id": "c_i", "media_id": img, "start_us": 0, "in_us": 0, "out_us": 5 * S}]})
    for goal, code in (("scene_markers", "no_video_to_analyse"), ("remove_silences", "no_measurable_audio")):
        body = q(sid2, goal).get_json()
        assert body["code"] == code and body["needs_analysis"] == [] and body["error"]
    assert q(sid, "remove_silences", '{"threshold_db": -99}').status_code == 422
    assert q(sid, "explode").status_code == 422
    assert other.get(f"/api/v2/sequences/{sid}/plan-preflight", base_url=BASE,
                     query_string={"goal": "remove_silences"}).status_code == 404


def test_locked_track_refuses_the_plan_through_the_api(make_user, worker, clips):
    """M8 S2 unit inventory U8: a locked dialogue track is refused through the API, not narrowed.

    The planner and cutplan unit tests prove the rule; this drives it through the routes: the plan
    job fails with the "locked" reason, no plan is stored, and the sequence and its media are unchanged.
    (A track locked AFTER planning changes the revision, so apply then refuses with 409 conflict,
    covered by test_plan_becomes_stale_when_the_sequence_changes_while_planning.)"""
    u = make_user()
    pid = project(u)
    mid = upload(u, pid, clips["long_silence"])
    before = sha(media_path(worker, mid))
    s = u.post(f"/api/v2/projects/{pid}/sequences", base_url=BASE, json={"name": "Locked"}).get_json()
    sid, tl = s["sequence"]["id"], s["timeline"]
    for t in tl["tracks"]:
        if t["id"] in ("t_v1", "t_a1"):
            t["items"] = av(mid, 0, 20 * S)[t["id"]]
        if t["id"] == "t_a1":
            t["locked"] = True
    r = u.put(f"/api/v2/sequences/{sid}/timeline", base_url=BASE,
              json={"base_revision": 1, "timeline": tl, "reason": "manual"})
    assert r.status_code == 200, r.get_json()
    rev = r.get_json()["revision"]
    doc = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()["timeline"]
    analyse(u, worker, mid)
    r = u.post(f"/api/v2/sequences/{sid}/plans", base_url=BASE, json={"goal": "remove_silences", "base_revision": rev})
    assert r.status_code == 202, r.get_json()
    drain(worker, PLAN)
    job = u.get(f"/api/v2/jobs/{r.get_json()['job_id']}", base_url=BASE).get_json()["job"]
    assert job["status"] == "failed"
    assert "Dialogue" in job["error_summary"] and "locked" in job["error_summary"]
    assert u.get(f"/api/v2/sequences/{sid}/plans", base_url=BASE).get_json()["plans"] == []
    after = u.get(f"/api/v2/sequences/{sid}", base_url=BASE).get_json()
    assert after["sequence"]["revision"] == rev and after["timeline"] == doc
    assert sha(media_path(worker, mid)) == before
