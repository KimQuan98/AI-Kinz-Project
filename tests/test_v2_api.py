"""/api/v2: auth, projects, media, ownership isolation, settings, capabilities, /studio."""
import pytest

from conftest import BASE, file_tuple

V2_GETS = ["/api/v2/me", "/api/v2/capabilities", "/api/v2/projects", "/api/v2/jobs",
           "/api/v2/settings", "/api/v2/activity"]


@pytest.mark.parametrize("url", V2_GETS)
def test_v2_requires_login(anon, url):
    assert anon.get(url, base_url=BASE).status_code == 401


def _new_project(u, name="Holiday", kind="image"):
    r = u.post("/api/v2/projects", base_url=BASE, json={"name": name, "kind": kind})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["project"]


def test_project_crud_and_search(make_user):
    u = make_user()
    p = _new_project(u, "Beach trip", "image")
    _new_project(u, "Product video", "video")
    names = [x["name"] for x in u.get("/api/v2/projects", base_url=BASE).get_json()["projects"]]
    assert {"Beach trip", "Product video"} <= set(names)
    assert [x["name"] for x in u.get("/api/v2/projects?q=beach", base_url=BASE).get_json()["projects"]] == ["Beach trip"]
    assert [x["name"] for x in u.get("/api/v2/projects?kind=video", base_url=BASE).get_json()["projects"]] == ["Product video"]
    # wildcard characters in search are literal
    assert u.get("/api/v2/projects?q=%25", base_url=BASE).get_json()["projects"] == []

    r = u.client.patch(f"/api/v2/projects/{p['id']}", base_url=BASE, headers=u.h, json={"name": "Beach 2026"})
    assert r.get_json()["project"]["name"] == "Beach 2026"
    assert u.delete(f"/api/v2/projects/{p['id']}", base_url=BASE).get_json() == {"ok": True}
    assert u.get(f"/api/v2/projects/{p['id']}", base_url=BASE).status_code == 404


def test_project_validation(make_user):
    u = make_user()
    assert u.post("/api/v2/projects", base_url=BASE, json={"name": ""}).status_code == 400
    assert u.post("/api/v2/projects", base_url=BASE, json={"name": "x", "kind": "evil"}).status_code == 400


def test_owner_comes_from_session_not_body(make_user):
    u = make_user()
    p = u.post("/api/v2/projects", base_url=BASE,
               json={"name": "Mine", "owner_user_id": 999999}).get_json()["project"]
    from studio_api.db import connect
    c = connect()
    assert c.execute("SELECT owner_user_id FROM projects WHERE id=?", (p["id"],)).fetchone()[0] == u.id
    c.close()


def test_media_upload_validate_and_serve(make_user, media):
    u = make_user()
    p = _new_project(u)
    r = u.post(f"/api/v2/projects/{p['id']}/media", base_url=BASE,
               data={"file": file_tuple(media["image"])}, content_type="multipart/form-data")
    assert r.status_code == 201
    m = r.get_json()["media"]
    assert m["media_type"] == "image" and m["width"] == 64 and m["role"] == "original"
    assert "storage_relpath" not in m          # server paths never leave the server
    f = u.get(m["url"], base_url=BASE)
    assert f.status_code == 200 and f.data[:4] == b"\x89PNG"

    rv = u.post(f"/api/v2/projects/{p['id']}/media", base_url=BASE,
                data={"file": file_tuple(media["video"])}, content_type="multipart/form-data")
    assert rv.status_code == 201 and rv.get_json()["media"]["duration_s"] > 1.5

    bad = u.post(f"/api/v2/projects/{p['id']}/media", base_url=BASE,
                 data={"file": file_tuple(media["fake"])}, content_type="multipart/form-data")
    assert bad.status_code == 422

    proj = u.get(f"/api/v2/projects/{p['id']}", base_url=BASE).get_json()
    assert len(proj["media"]) == 2 and proj["project"]["cover_media_id"] == m["id"]


def test_v2_ownership_isolation(make_user, media):
    a, b = make_user(), make_user()
    p = _new_project(a)
    m = a.post(f"/api/v2/projects/{p['id']}/media", base_url=BASE,
               data={"file": file_tuple(media["image"])}, content_type="multipart/form-data").get_json()["media"]
    assert b.get(f"/api/v2/projects/{p['id']}", base_url=BASE).status_code == 404
    assert b.get(f"/api/v2/media/{m['id']}", base_url=BASE).status_code == 404
    assert b.get(m["url"], base_url=BASE).status_code == 404
    assert b.post(f"/api/v2/projects/{p['id']}/media", base_url=BASE,
                  data={"file": file_tuple(media["image"])}, content_type="multipart/form-data").status_code == 404
    assert b.client.patch(f"/api/v2/projects/{p['id']}", base_url=BASE, headers=b.h,
                          json={"name": "hacked"}).status_code == 404
    assert b.delete(f"/api/v2/projects/{p['id']}", base_url=BASE).status_code == 404
    assert b.delete(f"/api/v2/media/{m['id']}", base_url=BASE).status_code == 404
    assert all(x["id"] != p["id"] for x in b.get("/api/v2/projects", base_url=BASE).get_json()["projects"])
    assert a.get(f"/api/v2/projects/{p['id']}", base_url=BASE).status_code == 200


def test_settings_validation(make_user):
    u = make_user()
    s = u.get("/api/v2/settings", base_url=BASE).get_json()["settings"]
    assert s["language"] == "en"
    r = u.client.put("/api/v2/settings", base_url=BASE, headers=u.h, json={"reduce_motion": True})
    assert r.get_json()["settings"]["reduce_motion"] is True
    assert u.client.put("/api/v2/settings", base_url=BASE, headers=u.h,
                        json={"openai_api_key": "sk-x"}).status_code == 400
    assert u.client.put("/api/v2/settings", base_url=BASE, headers=u.h,
                        json={"language": "klingon"}).status_code == 400


def test_capabilities_are_honest(make_user):
    u = make_user()
    body = u.get("/api/v2/capabilities", base_url=BASE).get_json()
    caps = {c["id"]: c for c in body["capabilities"]}
    assert caps["ffmpeg"]["status"] == "available"
    assert caps["text_to_video"]["status"] == "not_implemented"
    assert caps["image_to_image"]["status"] == "not_implemented"
    assert caps["dalle3"]["status"] == "disabled" and caps["kling"]["status"] == "disabled"
    assert {c["status"] for c in caps.values()} <= {"available", "untested", "missing", "disabled", "not_implemented"}
    assert "cpu_threads" in body["hardware"]
    # M6 S5 capability corrections (PHASE3_M6_PLAN.md §2.7): M4 analysis is built; Ken Burns is not built in the
    # Studio; the old openai-whisper entry is replaced by the transcription report.
    # M8 S2: M7 built caption burn-in, so `subtitles` reports the libass check (tests/test_scope_labels.py).
    assert caps["video_analysis"]["status"] == "available"
    assert caps["subtitles"]["status"] in ("available", "missing") and "arrives in M7" not in caps["subtitles"]["detail"]
    assert caps["ken_burns"]["status"] == "not_implemented" and caps["ken_burns"]["phase"] == 4
    assert "whisper" not in caps and "transcription" in caps
    assert not any("original app" in c["detail"] or "desktop" in c["detail"] for c in caps.values())


@pytest.mark.parametrize("asr_status,expected", [("available", "available"), ("untested", "untested"),
                                                 ("unavailable", "missing")])
def test_transcription_capability_follows_the_asr_report(monkeypatch, asr_status, expected):
    from studio_api import capabilities
    from studio_api.video import asr
    report = {"status": asr_status, "reason": "Untested combination: ctranslate2 9 ≠ 4" if asr_status == "untested"
              else ("Unavailable: faster-whisper is not installed." if asr_status == "unavailable" else None),
              "engines": [{"versions": {"faster-whisper": "1.2.1", "ctranslate2": "4.6.0"}}],
              "models": [{"name": "whisper_base", "installed": asr_status != "unavailable"},
                         {"name": "whisper_small", "installed": False}]}
    monkeypatch.setattr(asr, "report", lambda: report)
    cap = capabilities._transcription_cap()
    assert cap["id"] == "transcription" and cap["status"] == expected
    if expected == "available":
        assert "faster-whisper 1.2.1" in cap["detail"] and "whisper_base" in cap["detail"]
    elif expected == "untested":
        assert cap["detail"].startswith("Untested combination")
    else:
        assert "not installed" in cap["detail"]


def test_transcription_capability_matches_the_transcription_endpoint(make_user):
    u = make_user()
    caps = {c["id"]: c for c in u.get("/api/v2/capabilities?refresh=1", base_url=BASE).get_json()["capabilities"]}
    tr = u.get("/api/v2/video/transcription", base_url=BASE).get_json()
    assert caps["transcription"]["status"] == {"available": "available", "untested": "untested"}.get(tr["status"], "missing")


def test_path_containment(make_user):
    from studio_api import storage
    pid = "a" * 32
    for bad in ("../../secret.txt", "media/2/" + pid + "/x.png", "C:/Windows/win.ini", "/etc/passwd"):
        with pytest.raises((PermissionError, ValueError)):
            storage.resolve_media(bad, 1, pid)


def test_default_hosts_include_loopback():
    from studio_api import config
    assert {"127.0.0.1:5000", "localhost:5000"} <= config.allowed_hosts()
    assert "*" not in config.allowed_origins()


def test_studio_route_requires_login(anon):
    r = anon.get("/studio/projects", base_url=BASE)
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_studio_serves_spa_and_deep_links(make_user):
    from studio_api import STUDIO_DIST
    u = make_user()
    r = u.get("/studio", base_url=BASE)
    if not (STUDIO_DIST / "index.html").exists():
        assert r.status_code == 503
        pytest.skip("frontend not built")
    assert r.status_code == 200 and b'<div id="root">' in r.data
    for deep in ("/studio/projects", "/studio/video", "/studio/settings"):
        d = u.get(deep, base_url=BASE)
        assert d.status_code == 200 and b'<div id="root">' in d.data
    assert u.get("/studio/assets/missing-file.js", base_url=BASE).status_code == 404
    # Traversal never serves files outside the build folder: either a 404 or
    # the SPA's own index page — never the server source.
    for bad in ("/studio/../web_server.py", "/studio/assets/../../web_server.py",
                "/studio/..%2Fweb_server.py"):
        r = u.get(bad, base_url=BASE)
        assert b"socketio" not in r.data and b"import " not in r.data
        assert r.status_code == 404 or b'<div id="root">' in r.data
