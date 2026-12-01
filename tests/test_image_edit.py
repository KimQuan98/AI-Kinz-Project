"""Phase 2 / milestone 4: operations really improve real photographs, the
pipeline keeps image quality, and image.edit jobs create versions safely."""
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

import processors
from conftest import BASE, file_tuple
from imagelib import DEGRADATIONS, blur, cast, ev, flat, mute, noise, photo, save
from studio_api import config, models, storage
from studio_api.db import connect
from studio_api.image import analysis, planner
from studio_api.image.engine import OPERATIONS, EditError, ImageState, OpContext
from studio_api.image.pipeline import load_state, run_plan, save_state
from studio_api.jobs import repository as repo
from studio_api.jobs.runner import Worker


def st(arr, alpha=None):
    return ImageState(rgb=arr, alpha=alpha)


@pytest.fixture
def ctx(tmp_path):
    return OpContext(tmp_dir=tmp_path, resolve_media=lambda mid: (_ for _ in ()).throw(EditError("no media")))


def op(name, s, ctx, **params):
    from studio_api.image.plan import validate_plan
    plan = validate_plan({"version": 1, "steps": [{"op": name, "params": params}]}, media_ok=lambda m: False)
    return OPERATIONS[name](s, plan["steps"][0]["params"], ctx)


M = analysis.measure


# ── each operation moves its metric the right way, on real photos ──────────

@pytest.mark.parametrize("name", ["astronaut", "coffee"])
def test_white_balance_gray_edge_removes_cast(ctx, name):
    for g in [(0.82, 1.0, 1.25), (1.15, 1.0, 0.78), (0.88, 1.1, 0.88)]:
        bad = cast(photo(name), g)
        before = M(bad)["cast_angle_deg"]
        after = M(op("white_balance", st(bad), ctx, strength=1.0).rgb)["cast_angle_deg"]
        assert after < before * 0.5, (g, before, after)


def test_white_balance_gray_world_reuses_existing_processor(ctx):
    """The existing processor equalises channel means (its definition). It is
    not the default: on scenes dominated by one colour it barely moves the
    measured cast, which is why gray-edge is used by default."""
    bad = cast(photo("astronaut"), (0.82, 1.0, 1.25))
    out = op("white_balance", st(bad), ctx, strength=1.0, method="gray_world").rgb
    means = out.reshape(-1, 3).mean(0)
    assert means.max() - means.min() < 0.02 * means.mean()
    half = op("white_balance", st(bad), ctx, strength=0.5, method="gray_world").rgb
    assert np.abs(half.astype(int) - (bad.astype(int) + out.astype(int)) / 2).mean() < 1.0   # blended by strength


def test_white_balance_strength_is_proportional(ctx):
    bad = cast(photo("astronaut"), (0.82, 1.0, 1.25))
    angles = [M(op("white_balance", st(bad), ctx, strength=s).rgb)["cast_angle_deg"] for s in (0, 0.5, 1)]
    assert angles[0] > angles[1] > angles[2]


def test_exposure_brightens_without_new_clipping(ctx):
    dark = ev(photo("coffee"), -1.5)
    out = op("exposure", st(dark), ctx, ev=1.2).rgb
    b, a = M(dark), M(out)
    assert a["lightness"]["median"] > b["lightness"]["median"] + 12
    assert a["clipped_highlights_pct"] < 1.0
    darker = op("exposure", st(photo("coffee")), ctx, ev=-1.0).rgb
    assert M(darker)["lightness"]["median"] < M(photo("coffee"))["lightness"]["median"] - 10


def test_levels_and_contrast_restore_range(ctx):
    washed = flat(photo("astronaut"))
    s1 = op("auto_levels", st(washed), ctx, clip_low=0.5, clip_high=0.5)
    s2 = op("contrast", s1, ctx, amount=0.15)
    assert M(washed)["tonal_range"] < 50 < 85 < M(s2.rgb)["tonal_range"]
    assert M(s2.rgb)["rms_contrast"] > M(s1.rgb)["rms_contrast"]


def test_highlights_shadows(ctx):
    img = photo("rocket")
    out = op("highlights_shadows", st(img), ctx, highlights=-0.6, shadows=0.6).rgb
    b, a = M(img)["lightness"], M(out)["lightness"]
    assert a["p5"] > b["p5"] + 2 and a["median"] > b["median"]


def test_vibrance_restores_muted_colour(ctx):
    dull = mute(photo("coffee"))
    out = op("saturation", st(dull), ctx, amount=0.5).rgb
    assert M(out)["chroma_p90"] > M(dull)["chroma_p90"] * 1.25


def test_denoise_reduces_noise(ctx):
    grainy = noise(photo("astronaut"), 12)
    out = op("denoise", st(grainy), ctx, strength=11).rgb
    assert M(out)["noise_sigma"] < 0.5 * M(grainy)["noise_sigma"]


def test_sharpen_restores_edge_energy(ctx):
    soft = blur(photo("astronaut"), 1.5)
    out = op("sharpen", st(soft), ctx, amount=1.2, radius=1.6).rgb
    assert M(out)["sharpness_tile90"] > 2 * M(soft)["sharpness_tile90"]
    # luminance-only: hue/chroma barely move
    assert abs(M(out)["chroma_mean"] - M(soft)["chroma_mean"]) < 2


def test_geometry_ops(ctx, monkeypatch):
    img = photo("coffee")                                     # 600 × 400
    c = op("auto_crop", st(img), ctx, ratio="16:9").rgb
    assert abs(c.shape[1] / c.shape[0] - 16 / 9) < 0.01
    u = op("upscale", st(img), ctx, scale=2).rgb
    assert u.shape[:2] == (800, 1200)
    monkeypatch.setattr(config, "MAX_EDIT_PIXELS", 500_000)
    with pytest.raises(EditError, match="limit"):
        op("upscale", st(img), ctx, scale=2)


def test_alpha_survives_tonal_ops_and_crop(ctx):
    img = photo("coffee")
    alpha = np.full(img.shape[:2], 255, np.uint8)
    alpha[:, :150] = 0
    s = st(img, alpha)
    for name, params in [("exposure", {"ev": 0.5}), ("contrast", {"amount": 0.2}), ("saturation", {"amount": 0.3}),
                         ("white_balance", {"strength": 1.0}), ("sharpen", {})]:
        s = op(name, s, ctx, **params)
        assert s.alpha is not None and (s.alpha[:, :150] == 0).all()
    c = op("auto_crop", s, ctx, ratio="1:1")
    assert c.alpha is not None and c.alpha.shape == c.rgb.shape[:2]


@pytest.fixture
def yunet(tmp_root):
    src = Path.home() / ".aikinz" / "models" / models.MODELS["yunet_face"].filename
    if not src.exists():
        pytest.skip("YuNet model not downloaded on this machine")
    shutil.copy(src, models.model_path("yunet_face"))
    yield
    models.model_path("yunet_face").unlink(missing_ok=True)


def test_face_ops_reuse_processors(ctx, yunet):
    img = photo("astronaut")
    for name in ("face_blur", "auto_retouch"):
        out = op(name, st(img), ctx).rgb
        assert out.shape == img.shape and not np.array_equal(out, img)


u2net = pytest.mark.skipif(processors.rembg_model_path() is None, reason="U2Net model not downloaded")


@u2net
def test_background_removal_and_replacement(ctx):
    img = photo("astronaut")
    cut = op("remove_background", st(img), ctx)
    assert cut.alpha is not None and (cut.alpha < 10).mean() > 0.05
    red = op("replace_background", st(img), ctx, mode="color", color="#ff0000")
    assert red.alpha is None
    corner = red.rgb[:20, -20:].reshape(-1, 3).mean(0)          # sky corner → replaced
    assert corner[0] > 200 and corner[1] < 60 and corner[2] < 60
    face = red.rgb[90:150, 190:250].astype(int)                 # subject kept
    assert np.abs(face - img[90:150, 190:250].astype(int)).mean() < 12


# ── the full loop: analysis → plan → apply → measurably better ─────────────

@pytest.mark.parametrize("deg, finding", [
    ("blue_cast", "colour_cast"), ("green_cast", "colour_cast"), ("under", "underexposed"),
    ("over", "overexposed"), ("flat", "low_contrast"), ("blur", "blurry"), ("noise", "noisy"),
    ("muted", "muted_colour"),
])
def test_recommended_plan_fixes_the_problem(tmp_path, ctx, deg, finding):
    bad = DEGRADATIONS[deg](photo("astronaut"))
    p = save(bad, tmp_path / "bad.png")
    before = analysis.analyze_path(p)
    plan = planner.build_plan(before)
    out = run_plan(load_state(p), plan, ctx)
    q = save_state(out, tmp_path / "fixed")
    after = {f["id"]: f for f in analysis.analyze_path(q)["findings"]}
    b = {f["id"]: f for f in before["findings"]}[finding]
    a = after.get(finding)
    rank = {"good": 0, "info": 1, "minor": 2, "major": 3}
    # Either the problem is gone, or it is less severe, or (blur) much reduced.
    if a is not None:
        if finding == "blurry":
            assert a["metric"]["edge_energy"] > 2 * b["metric"]["edge_energy"]
        else:
            assert rank[a["severity"]] < rank[b["severity"]], (deg, b, a)
    # and nothing new became a major problem
    new_major = [f for f in after.values() if f["severity"] == "major" and f["id"] != finding]
    assert not new_major, new_major


# ── pipeline quality rules ─────────────────────────────────────────────────

def test_pipeline_quality_rules(tmp_path, ctx):
    from PIL import Image, ImageCms
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    im = Image.fromarray(photo("coffee"))
    exif = im.getexif(); exif[0x0112] = 6; exif[0x010F] = "TestCam"
    im.save(tmp_path / "in.jpg", quality=95, exif=exif.tobytes(), icc_profile=srgb)
    s = load_state(tmp_path / "in.jpg")
    assert s.rgb.shape[:2] == (600, 400)                          # orientation applied
    out = save_state(run_plan(s, {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 0.3},
                                                           "enabled": True}]}, ctx), tmp_path / "out")
    assert out.suffix == ".jpg"
    with Image.open(out) as o:
        assert o.size == (400, 600) and o.info.get("icc_profile") == srgb
        e = o.getexif()
        assert e.get(0x0112) == 1 and e.get(0x010F) == "TestCam"
        assert analysis.estimate_jpeg_quality(o.quantization) >= 93
        from PIL import JpegImagePlugin
        assert JpegImagePlugin.get_sampling(o) == 0                # 4:4:4
    # 16-bit greyscale → 8-bit RGB; transparency → PNG
    Image.fromarray((photo("camera")[..., 0].astype(np.uint16) * 257)).save(tmp_path / "g16.png")
    assert load_state(tmp_path / "g16.png").rgb.dtype == np.uint8
    rgba = np.dstack([photo("coffee"), np.full((400, 600), 128, np.uint8)])
    Image.fromarray(rgba, "RGBA").save(tmp_path / "a.png")
    s = load_state(tmp_path / "a.png")
    s.src_format = "JPEG"
    assert save_state(s, tmp_path / "alpha_out").suffix == ".png"


# ── image.edit jobs end to end ─────────────────────────────────────────────

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


@pytest.fixture
def worker():
    w = Worker()
    yield w
    drain(w)
    w.conn.close()


def drain(w):
    """Run every queued job (keeps the shared test queue empty)."""
    ids = []
    while True:
        row = repo.claim_next(w.conn)
        if row is None:
            return ids
        w.run_one(row)
        ids.append(row["id"])


def upload(u, path, kind="image"):
    pid = u.post("/api/v2/projects", base_url=BASE, json={"name": "Edit", "kind": kind}).get_json()["project"]["id"]
    r = u.post(f"/api/v2/projects/{pid}/media", base_url=BASE, data={"file": file_tuple(path)},
               content_type="multipart/form-data")
    assert r.status_code == 201
    return pid, r.get_json()["media"]


def original_path(u, media):
    c = connect()
    row = c.execute("SELECT storage_relpath, project_id FROM media_assets WHERE id=?", (media["id"],)).fetchone()
    c.close()
    return storage.resolve_media(row["storage_relpath"], u.id, row["project_id"])


EXPOSURE_PLAN = {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 1.0}},
                                         {"op": "white_balance", "params": {"strength": 0.8}}]}


def test_edit_job_creates_version_and_keeps_original(make_user, tmp_path, worker):
    a, b = make_user(), make_user()
    img = save(cast(ev(photo("coffee"), -1.2), (0.85, 1, 1.2)), tmp_path / "beach day.jpg", quality=94)
    pid, med = upload(a, img)
    orig = original_path(a, med)
    h0 = sha(orig)

    r = a.post(f"/api/v2/media/{med['id']}/edits", base_url=BASE, json={"plan": EXPOSURE_PLAN, "label": "Brighter"})
    assert r.status_code == 202, r.get_json()
    job = r.get_json()["job"]
    assert job["type"] == "image.edit" and job["status"] == "queued"
    # other users cannot edit, list or see it
    assert b.post(f"/api/v2/media/{med['id']}/edits", base_url=BASE, json={"plan": EXPOSURE_PLAN}).status_code == 404
    assert b.get(f"/api/v2/media/{med['id']}/versions", base_url=BASE).status_code == 404
    assert b.get(f"/api/v2/jobs/{job['id']}", base_url=BASE).status_code == 404

    assert drain(worker) == [job["id"]]
    j = a.get(f"/api/v2/jobs/{job['id']}", base_url=BASE).get_json()["job"]
    assert j["status"] == "completed", j
    vs = a.get(f"/api/v2/media/{med['id']}/versions", base_url=BASE).get_json()
    assert len(vs["versions"]) == 1
    v = vs["versions"][0]
    assert v["label"] == "Brighter" and v["parent_version_id"] is None and v["job_id"] == job["id"]
    assert v["plan"]["steps"][0]["op"] == "exposure"
    assert v["media"]["role"] == "version" and v["media"]["id"] == j["output_media_id"]
    assert v["media"]["filename"] is None or "beach" in (v["media"]["filename"] or "beach")
    # the version really is brighter and lives in versions/
    vpath = original_path(a, v["media"])
    assert "versions" in vpath.parts and vpath.name.startswith("beach_day_edit")
    assert M(load_state(vpath).rgb)["lightness"]["median"] > M(load_state(orig).rgb)["lightness"]["median"] + 8
    assert a.get(v["media"]["url"], base_url=BASE).status_code == 200
    assert b.get(v["media"]["url"], base_url=BASE).status_code == 404
    assert sha(orig) == h0                                          # original untouched

    # editing the version records lineage
    r = a.post(f"/api/v2/media/{v['media']['id']}/edits", base_url=BASE,
               json={"plan": {"version": 1, "steps": [{"op": "sharpen"}]}})
    assert r.status_code == 202
    drain(worker)
    vs = a.get(f"/api/v2/media/{v['media']['id']}/versions", base_url=BASE).get_json()
    assert [x["parent_version_id"] for x in vs["versions"]] == [None, v["id"]]
    c = connect()
    parent = c.execute("SELECT parent_media_id FROM media_assets WHERE id=?",
                       (vs["versions"][1]["media"]["id"],)).fetchone()["parent_media_id"]
    c.close()
    assert parent == v["media"]["id"]
    assert sha(orig) == h0


def test_edit_rejects_bad_plans_and_foreign_backgrounds(make_user, tmp_path, worker, monkeypatch):
    from studio_api.image import operations
    monkeypatch.setattr(operations, "_u2net", lambda: (True, ""))
    a, b = make_user(), make_user()
    _, mine = upload(a, save(photo("coffee"), tmp_path / "c.png"))
    _, theirs = upload(b, save(photo("chelsea"), tmp_path / "t.png"))
    bad = [{"plan": {"version": 1, "steps": [{"op": "exec", "params": {}}]}},
           {"plan": {"version": 1, "steps": [{"op": "exposure", "params": {"ev": 50}}]}},
           {"plan": {"version": 1, "steps": [{"op": "replace_background",
                                              "params": {"mode": "image", "background_media_id": theirs["id"]}}]}},
           {"plan": EXPOSURE_PLAN, "label": "x" * 500},
           {}]
    for body in bad:
        assert a.post(f"/api/v2/media/{mine['id']}/edits", base_url=BASE, json=body).status_code == 422, body
    assert a.client.post(f"/api/v2/media/{mine['id']}/edits", base_url=BASE, json={"plan": EXPOSURE_PLAN}
                         ).status_code in (400, 403)                # no CSRF token
    assert drain(worker) == []                                      # nothing was queued


@u2net
def test_background_image_from_own_project(make_user, tmp_path, worker):
    a = make_user()
    pid, subj = upload(a, save(photo("astronaut"), tmp_path / "s.png"))
    bg = a.post(f"/api/v2/projects/{pid}/media", base_url=BASE,
                data={"file": file_tuple(save(photo("coffee"), tmp_path / "bg.png"))},
                content_type="multipart/form-data").get_json()["media"]
    plan = {"version": 1, "steps": [{"op": "replace_background",
                                     "params": {"mode": "image", "background_media_id": bg["id"]}}]}
    assert a.post(f"/api/v2/media/{subj['id']}/edits", base_url=BASE, json={"plan": plan}).status_code == 202
    drain(worker)
    vs = a.get(f"/api/v2/media/{subj['id']}/versions", base_url=BASE).get_json()["versions"]
    assert len(vs) == 1 and vs[0]["media"]["width"] == 512


def _job(jid):
    c = connect()
    r = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    c.close()
    return r


def _versions_for(jid):
    c = connect()
    n = c.execute("SELECT COUNT(*) FROM versions WHERE created_by_job_id=?", (jid,)).fetchone()[0]
    c.close()
    return n


def test_failed_and_cancelled_edits_leave_no_version(make_user, tmp_path, worker, monkeypatch):
    a = make_user()
    _, med = upload(a, save(photo("coffee"), tmp_path / "c.png"))
    # a step that fails at run time (upscale beyond the limit)
    monkeypatch.setattr(config, "MAX_EDIT_PIXELS", 300_000)
    jid = a.post(f"/api/v2/media/{med['id']}/edits", base_url=BASE,
                 json={"plan": {"version": 1, "steps": [{"op": "upscale", "params": {"scale": 4}}]}}
                 ).get_json()["job"]["id"]
    drain(worker)
    j = _job(jid)
    assert j["status"] == "failed" and "limit" in j["error_summary"]
    assert _versions_for(jid) == 0 and not storage.job_tmp_dir(jid).exists() or not any(storage.job_tmp_dir(jid).iterdir())
    monkeypatch.undo()
    # cancelled before it starts
    jid = a.post(f"/api/v2/media/{med['id']}/edits", base_url=BASE, json={"plan": EXPOSURE_PLAN}).get_json()["job"]["id"]
    assert a.post(f"/api/v2/jobs/{jid}/cancel", base_url=BASE).get_json()["status"] == "cancelled"
    drain(worker)
    assert _job(jid)["status"] == "cancelled" and _versions_for(jid) == 0
    # retry of the failed one works and produces a version
    r = a.post(f"/api/v2/jobs/{jid}/retry", base_url=BASE)
    assert r.status_code == 201
    drain(worker)
    new = _job(r.get_json()["job_id"])
    assert new["status"] == "completed" and new["attempt"] == 2 and _versions_for(new["id"]) == 1


def test_restart_recovery_rules_for_edits(make_user, tmp_path, worker):
    a = make_user()
    _, med = upload(a, save(photo("coffee"), tmp_path / "c.png"))
    orig = original_path(a, med)
    h0 = sha(orig)

    # 1) crash mid-processing, no output → interrupted, no version; retry works
    jid = a.post(f"/api/v2/media/{med['id']}/edits", base_url=BASE, json={"plan": EXPOSURE_PLAN}).get_json()["job"]["id"]
    c = worker.conn
    row = repo.claim_next(c)
    assert row["id"] == jid
    repo.transition(c, jid, "scheduled"); repo.transition(c, jid, "processing", progress=40)
    summary = Worker().recover()
    assert summary["interrupted"] >= 1 and _job(jid)["status"] == "interrupted" and _versions_for(jid) == 0

    # 2) crash after the output was moved into place but before the commit →
    #    recovered as completed WITH its version row
    jid2 = a.post(f"/api/v2/media/{med['id']}/edits", base_url=BASE, json={"plan": EXPOSURE_PLAN}).get_json()["job"]["id"]
    row = repo.claim_next(c)
    assert row["id"] == jid2
    repo.transition(c, jid2, "scheduled"); repo.transition(c, jid2, "processing", progress=90)
    final = storage.unique_path(storage.project_subdir(a.id, med["project_id"], "versions"), "crash", ".png")
    save(ev(photo("coffee"), 0.8), final)
    repo.set_expected_output(c, jid2, storage.relpath_for(final))
    Worker().recover()
    j2 = _job(jid2)
    assert j2["status"] == "completed" and j2["output_media_id"] and _versions_for(jid2) == 1
    vs = a.get(f"/api/v2/media/{med['id']}/versions", base_url=BASE).get_json()["versions"]
    assert any(v["job_id"] == jid2 for v in vs)

    # 3) expected output exists but is corrupt → interrupted, no version
    jid3 = a.post(f"/api/v2/media/{med['id']}/edits", base_url=BASE, json={"plan": EXPOSURE_PLAN}).get_json()["job"]["id"]
    row = repo.claim_next(c)
    repo.transition(c, jid3, "scheduled"); repo.transition(c, jid3, "processing")
    bad = storage.unique_path(storage.project_subdir(a.id, med["project_id"], "versions"), "broken", ".png")
    bad.write_bytes(b"\x89PNG not really")
    repo.set_expected_output(c, jid3, storage.relpath_for(bad))
    Worker().recover()
    assert _job(jid3)["status"] == "interrupted" and _versions_for(jid3) == 0

    # retry of the interrupted job creates a new attempt that completes
    r = a.post(f"/api/v2/jobs/{jid}/retry", base_url=BASE)
    drain(worker)
    assert _job(r.get_json()["job_id"])["status"] == "completed"
    assert sha(orig) == h0


def test_cancel_kills_only_that_jobs_processor_ops(make_user):
    from studio_api.jobs import procs
    import threading, time
    keys = {procs.operation_key("a" * 32), procs.operation_key("b" * 32)}
    threads = []
    for k in keys:
        def run(k=k):
            with processors.operation(k):
                processors._run([processors.FFMPEG, "-v", "error", "-re", "-f", "lavfi", "-i",
                                 "testsrc=size=64x48:rate=5", "-t", "30", "-f", "null", "-"], timeout=60)
        t = threading.Thread(target=run, daemon=True); t.start(); threads.append(t)
    end = time.time() + 10
    while time.time() < end and not all(processors.running_operations().get(k) for k in keys):
        time.sleep(0.1)
    assert procs.kill_job("a" * 32) >= 1
    time.sleep(0.5)
    assert processors.running_operations().get(procs.operation_key("b" * 32)) == 1
    procs.kill_job("b" * 32)
    for t in threads:
        t.join(10)
