"""Old UI compatibility: routes keep their response contracts and still work."""
import time

from conftest import BASE, file_tuple


def test_old_ui_page_renders_with_csrf_shim(make_user):
    u = make_user()
    html = u.get("/", base_url=BASE).get_data(as_text=True)
    assert 'name="csrf-token"' in html and "X-CSRFToken" in html
    assert 'id="tab-edit"' in html and 'id="tab-veditor"' in html


def test_auth_pages_render(anon):
    for url in ("/login", "/register", "/forgot-password"):
        assert anon.get(url, base_url=BASE).status_code == 200


def test_presets_contract(make_user, ws, tmp_path):
    u = make_user()
    body = u.get("/api/presets", base_url=BASE).get_json()
    assert set(body) == {"presets", "data"} and "Instagram Reels" in body["presets"]
    # save/delete against a throwaway presets file, never the real one
    ws.preset_mgr._user_path = tmp_path / "presets.json"
    assert u.post("/api/presets", base_url=BASE,
                  json={"name": "T", "settings": {"sharpen": True}}).get_json() == {"status": "ok"}
    assert u.delete("/api/presets/T", base_url=BASE).get_json() == {"status": "ok"}
    assert u.delete("/api/presets/Custom", base_url=BASE).status_code == 400


def test_status_routes_contract(make_user):
    u = make_user()
    assert "transitions" in u.get("/api/xfade-transitions", base_url=BASE).get_json()
    assert "status" in u.get("/api/sd-status", base_url=BASE).get_json()
    assert "available" in u.get("/api/cogvideox-status", base_url=BASE).get_json()


def test_upload_contract_and_batch_video_processing(make_user, media, ws):
    u = make_user()
    r = u.post("/api/upload", base_url=BASE, data={"files": file_tuple(media["video"])},
               content_type="multipart/form-data").get_json()
    assert set(r) >= {"jobs"} and set(r["jobs"][0]) == {"id", "filename", "type"}
    assert r["jobs"][0]["type"] == "video"
    jid = r["jobs"][0]["id"]
    assert u.post("/api/process", base_url=BASE,
                  json={"normalize_audio": True, "rotate": True, "rotate_direction": "cw90"}
                  ).get_json() == {"status": "started"}
    end, job = time.time() + 120, None
    while time.time() < end:
        jobs = {j["id"]: j for j in u.get("/api/jobs", base_url=BASE).get_json()}
        job = jobs[jid]
        if job["status"] in ("complete", "error"):
            break
        time.sleep(0.5)
    assert job["status"] == "complete", job
    assert set(job) == {"id", "filename", "type", "status", "progress", "message", "output"}
    out = ws.OUTPUT_DIR / f"user_{u.id}" / job["output"]
    from studio_api.media_validation import is_valid_output
    assert is_valid_output(out, "video")
    assert u.post("/api/clear-done", base_url=BASE).get_json() == {"cleared": 1}


def test_batch_stop_is_owner_only(make_user, ws):
    a, b = make_user(), make_user()
    ws._queue_active.clear(); ws._queue_owner = a.id; ws._stop_flag.clear()
    try:
        b.post("/api/stop", base_url=BASE)
        assert not ws._stop_flag.is_set()
        a.post("/api/stop", base_url=BASE)
        assert ws._stop_flag.is_set()
    finally:
        ws._queue_active.set(); ws._queue_owner = 0; ws._stop_flag.clear()


def test_timeline_upload_contract(make_user, media):
    u = make_user()
    r = u.post("/api/veditor-upload", base_url=BASE, data={"files": file_tuple(media["video"])},
               content_type="multipart/form-data").get_json()
    clip = r["clips"][0]
    assert set(clip) == {"id", "filename", "duration", "url"}
    cut = u.post("/api/auto-cut", base_url=BASE, json={"clip_id": clip["id"]}).get_json()
    assert "ok" in cut


def test_upload_asset_contract(make_user, media):
    u = make_user()
    body = u.post("/api/upload-asset", base_url=BASE, data={"file": file_tuple(media["image"])},
                  content_type="multipart/form-data").get_json()
    assert set(body) == {"path"}


def test_failed_step_is_reported_not_faked(make_user, media):
    """A processor that cannot run (sharpen without PyTorch) must fail the job,
    not produce an empty file marked complete."""
    import importlib.util
    if importlib.util.find_spec("torch"):
        import pytest; pytest.skip("torch installed; sharpen would succeed")
    u = make_user()
    jid = u.post("/api/upload", base_url=BASE, data={"files": file_tuple(media["image"])},
                 content_type="multipart/form-data").get_json()["jobs"][0]["id"]
    u.post("/api/process", base_url=BASE, json={"sharpen": True})
    end, job = time.time() + 60, None
    while time.time() < end:
        job = {j["id"]: j for j in u.get("/api/jobs", base_url=BASE).get_json()}[jid]
        if job["status"] in ("complete", "error"):
            break
        time.sleep(0.3)
    assert job["status"] == "error" and "Sharpening failed" in job["message"]
    assert job["output"] == ""
