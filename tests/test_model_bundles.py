"""
Multi-file Model Center bundles (PHASE3_M6_PLAN.md §2.2, §10.2): a small fake
bundle served by a fake opener, in a throwaway models folder.

  * every file verified, then the digest-named folder created (bundle.json last)
  * one wrong hash, one oversized body → nothing installed, staging removed
  * over 2 GiB (owner amendment A2), or too little free space → refused before any download
  * redirects: *.hf.co and huggingface.co accepted; evil.com, hf.co.evil.com,
    http:// and user-info refused
  * file names with .., / or \\ rejected when the spec is checked
  * existing valid target → staging discarded; corrupt target → moved to
    .trash and replaced; target in use → refused, old folder intact
  * stale .staging / .trash cleaned; two concurrent installs → one refused
  * a superseded digest listed and never used, and removable
  * YuNet and Silero single-file models unchanged
"""
import hashlib
import io
import json
import os
import sys

import pytest

from conftest import BASE
from studio_api import models


class Resp(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(data)
        self.url = url
        self.reads = 0

    def geturl(self):
        return self.url

    def read(self, n=-1):
        self.reads += 1
        return super().read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


@pytest.fixture
def mdir(tmp_path, monkeypatch):
    d = tmp_path / "models"
    d.mkdir()
    monkeypatch.setattr(models, "models_dir", lambda: d)
    models._bundle_verified.clear()
    return d


def make_bundle(files, name="fakeb", revision="a" * 40):
    return models.ModelBundle(name=name, title="Fake", purpose="test", engine="faster-whisper",
                              source="Org/fake-model", revision=revision,
                              files=tuple(models.ModelFile(n, len(data), hashlib.sha256(data).hexdigest())
                                          for n, data in files.items()),
                              license="test")


@pytest.fixture
def fake_bundle(mdir, monkeypatch):
    payload = {"config.json": b'{"a": 1}', "model.bin": os.urandom(300_000), "vocabulary.txt": b"a\nb\n"}
    b = make_bundle(payload)
    monkeypatch.setitem(models.BUNDLES, b.name, b)
    served = dict(payload)
    calls = []

    def opener(url, timeout):
        calls.append(url)
        name = url.rsplit("/", 1)[-1]
        return Resp(served[name], served.get("__final__", url))
    monkeypatch.setattr(models, "_bundle_open", opener)
    return b, payload, served, calls


def test_digest_formula_and_the_three_whisper_bundles():
    b = models.BUNDLES["whisper_base"]
    canon = json.dumps(models.bundle_manifest(b), sort_keys=True, separators=(",", ":")).encode()
    assert models.bundle_digest(b) == hashlib.sha256(canon).hexdigest()
    assert [f["name"] for f in models.bundle_manifest(b)["files"]] == sorted(f.name for f in b.files)
    totals = {n: models.BUNDLES[n].size_bytes for n in ("whisper_tiny", "whisper_base", "whisper_small")}
    assert totals == {"whisper_tiny": 78_203_619, "whisper_base": 147_882_941, "whisper_small": 486_212_372}
    assert models.BUNDLES["whisper_small"].url(b.files[1]).startswith(
        "https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/")
    assert models.DEFAULT_BUNDLE == "whisper_base"


def test_large_v3_turbo_bundle_owner_amendment_a2():
    """Pinned at a commit; its own five files (128-mel preprocessor config, JSON vocabulary);
    1,621,665,983 B, under the 2 GiB cap; the canonical digest is fixed."""
    b = models.BUNDLES["whisper_large_v3_turbo"]
    assert sorted(f.name for f in b.files) == ["config.json", "model.bin", "preprocessor_config.json",
                                               "tokenizer.json", "vocabulary.json"]
    assert b.size_bytes == 1_621_665_983 < models.BUNDLE_MAX_BYTES == 2 << 30
    assert b.url(b.files[1]) == ("https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/"
                                 "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf/model.bin")
    assert models.bundle_digest(b) == "78205d5270f32160d139b004fa07589148ff3ee00df4267061c8f8b14a716f1d"
    models.check_bundle(b)


def test_all_files_verified_then_digest_folder(fake_bundle, mdir):
    b, payload, _, calls = fake_bundle
    target = models.download_bundle(b.name)
    assert target.name == f"{b.name}@{models.bundle_digest(b)[:16]}"
    for n, data in payload.items():
        assert (target / n).read_bytes() == data
    meta = json.loads((target / "bundle.json").read_text())
    assert meta["digest"] == models.bundle_digest(b) and meta["revision"] == b.revision
    assert models.is_bundle_installed(b.name) and models.installed_bundle_path(b.name) == target
    assert not any((mdir / ".staging").iterdir())
    assert all(u.startswith("https://huggingface.co/Org/fake-model/resolve/" + "a" * 40 + "/") for u in calls)


@pytest.mark.parametrize("case", ["wrong_hash", "oversized", "short"])
def test_a_bad_file_installs_nothing(fake_bundle, mdir, case):
    b, payload, served, _ = fake_bundle
    if case == "wrong_hash":
        served["model.bin"] = b"x" * len(payload["model.bin"])
    elif case == "oversized":
        served["model.bin"] = payload["model.bin"] + b"x" * 5_000_000
    else:
        served["model.bin"] = payload["model.bin"][:-1]
    with pytest.raises(models.BundleError):
        models.download_bundle(b.name)
    assert not models.bundle_dir(b.name).exists()
    assert not any((mdir / ".staging").iterdir())
    assert not models.is_bundle_installed(b.name)


def test_oversized_body_aborts_at_once(fake_bundle, monkeypatch):
    b, payload, served, _ = fake_bundle
    big = Resp(payload["model.bin"] + b"x" * 50_000_000, "https://huggingface.co/x")
    monkeypatch.setattr(models, "_bundle_open", lambda url, t: big if url.endswith("model.bin") else Resp(served[url.rsplit("/", 1)[-1]], url))
    with pytest.raises(models.BundleError, match="larger than expected"):
        models.download_bundle(b.name)
    assert big.reads <= 3                       # stopped after the first chunk past the size


def test_over_2_gib_or_low_disk_refused_before_downloading(mdir, monkeypatch, fake_bundle):
    b, _, _, calls = fake_bundle
    huge = models.ModelBundle(**{**b.__dict__, "name": "hugeb",
                                 "files": (models.ModelFile("model.bin", (2 << 30) + 1, "0" * 64),)})
    with pytest.raises(ValueError, match="2 GiB"):
        models.check_bundle(huge)
    monkeypatch.setitem(models.BUNDLES, "hugeb", huge)
    with pytest.raises(ValueError):
        models.download_bundle("hugeb")
    monkeypatch.setattr(models, "_disk_free", lambda p: int(b.size_bytes * 1.05))
    with pytest.raises(models.BundleError, match="free disk space"):
        models.download_bundle(b.name)
    assert calls == []


@pytest.mark.parametrize("url,first,ok", [
    ("https://huggingface.co/Systran/x/resolve/abc/model.bin", True, True),
    ("https://cdn-lfs.hf.co/x", True, False),                   # the first request must go to huggingface.co
    ("https://us.aws.cdn.hf.co/repos/x", False, True),
    ("https://cas-bridge.xethub.hf.co/x", False, True),
    ("https://huggingface.co/x", False, True),
    ("https://evil.com/x", False, False),
    ("https://hf.co.evil.com/x", False, False),
    ("https://evilhf.co/x", False, False),
    ("https://hf.co/x", False, False),
    ("http://huggingface.co/x", True, False),
    ("http://us.aws.cdn.hf.co/x", False, False),
    ("https://user:pw@huggingface.co/x", True, False),
    ("https://user@us.aws.cdn.hf.co/x", False, False),
    ("https://huggingface.co:8443/x", True, False),
    ("https://huggingface.co:443/x", True, True),
])
def test_url_rules(url, first, ok):
    assert models.bundle_url_ok(url, first=first) is ok


def test_redirect_to_a_bad_host_is_refused(fake_bundle, mdir):
    b, _, served, _ = fake_bundle
    h = models._BundleRedirects()
    with pytest.raises(PermissionError):
        h.redirect_request(None, None, 302, "Found", {}, "https://hf.co.evil.com/x")
    assert h.max_redirections == 4
    served["__final__"] = "https://evil.com/model.bin"           # ended on a bad host
    with pytest.raises(PermissionError):
        models.download_bundle(b.name)
    assert not models.bundle_dir(b.name).exists()


@pytest.mark.parametrize("bad", ["../x.bin", "a/b.bin", "a\\b.bin", "..", "bundle.json", "", "x" * 65, "a b"])
def test_bad_file_names_rejected(bad):
    b = models.ModelBundle(name="badb", title="x", purpose="x", engine="faster-whisper", source="O/r",
                           revision="b" * 40, files=(models.ModelFile(bad, 1, "0" * 64),), license="x")
    with pytest.raises(ValueError):
        models.check_bundle(b)


def test_duplicate_names_and_bad_revision_rejected():
    f = models.ModelFile("a.bin", 1, "0" * 64)
    base = dict(name="badb", title="x", purpose="x", engine="faster-whisper", source="O/r", license="x")
    with pytest.raises(ValueError):
        models.check_bundle(models.ModelBundle(**base, revision="b" * 40, files=(f, f)))
    with pytest.raises(ValueError):
        models.check_bundle(models.ModelBundle(**base, revision="main", files=(f,)))
    with pytest.raises(ValueError):
        models.check_bundle(models.ModelBundle(**{**base, "source": "../etc"}, revision="b" * 40, files=(f,)))


def test_existing_valid_target_discards_staging(fake_bundle, mdir):
    b, _, _, calls = fake_bundle
    target = models.download_bundle(b.name)
    before = {p.name: p.stat().st_mtime_ns for p in target.iterdir()}
    models.download_bundle(b.name)
    assert {p.name: p.stat().st_mtime_ns for p in target.iterdir()} == before
    assert not any((mdir / ".staging").iterdir())


def test_corrupt_target_moved_to_trash_and_replaced(fake_bundle, mdir):
    b, payload, _, _ = fake_bundle
    target = models.download_bundle(b.name)
    (target / "model.bin").write_bytes(b"corrupt")
    models._bundle_verified.clear()
    assert not models.is_bundle_installed(b.name)
    models.download_bundle(b.name)
    assert (target / "model.bin").read_bytes() == payload["model.bin"]
    assert models.is_bundle_installed(b.name)
    assert not any((mdir / ".trash").iterdir())                    # cleaned after the install


@pytest.mark.skipif(sys.platform != "win32", reason="Windows file-in-use semantics")
def test_target_in_use_is_refused_and_left_intact(fake_bundle, mdir):
    b, _, _, _ = fake_bundle
    target = models.download_bundle(b.name)
    (target / "model.bin").write_bytes(b"corrupt")
    models._bundle_verified.clear()
    fh = open(target / "model.bin", "rb")                           # a running transcription holds it
    try:
        with pytest.raises(models.BundleError, match="in use"):
            models.download_bundle(b.name)
    finally:
        fh.close()
    assert (target / "model.bin").read_bytes() == b"corrupt"        # untouched
    assert not any((mdir / ".staging").iterdir())


def test_stale_staging_and_trash_are_cleaned(mdir):
    for sub in (".staging/whisper_base-1-abc", ".trash/whisper_tiny-123-def"):
        d = mdir / sub
        d.mkdir(parents=True)
        (d / "model.bin.part").write_bytes(b"x")
    out = models.cleanup_leftovers()
    assert out == {"staging": 1, "trash": 1}
    assert not any((mdir / ".staging").iterdir()) and not any((mdir / ".trash").iterdir())


def test_two_concurrent_installs_one_refused(fake_bundle, mdir):
    b, _, _, calls = fake_bundle
    other = models._FileLock(b.name)                                # another process holds the lock
    assert other.acquire()
    try:
        with pytest.raises(models.BundleBusy):
            models.download_bundle(b.name)
        (mdir / ".staging" / f"{b.name}-999-x").mkdir(parents=True)
        models.cleanup_leftovers()
        assert (mdir / ".staging" / f"{b.name}-999-x").exists()     # an install is running: kept
    finally:
        other.release()
    assert calls == []
    models.download_bundle(b.name)
    assert models.is_bundle_installed(b.name)


def test_superseded_digest_listed_never_used_and_removable(fake_bundle, mdir, monkeypatch):
    b, payload, served, _ = fake_bundle
    old = models.download_bundle(b.name)
    # the manifest changes (a new revision): the old folder is superseded
    nb = models.ModelBundle(**{**b.__dict__, "revision": "c" * 40})
    monkeypatch.setitem(models.BUNDLES, b.name, nb)
    assert models.superseded(b.name) == [old.name]
    assert not models.is_bundle_installed(b.name) and models.installed_bundle_path(b.name) is None
    st = models.bundle_status(b.name)
    assert st["superseded"] == [old.name] and st["installed"] is False
    assert models.remove_superseded(b.name) == 1
    assert not old.exists() and models.superseded(b.name) == []


def test_single_file_models_are_unchanged(mdir):
    assert set(models.MODELS) == {"yunet_face", "silero_vad"}
    assert models.model_path("yunet_face") == mdir / "face_detection_yunet_2023mar.onnx"
    assert models.model_path("silero_vad") == mdir / "silero_vad_v5.1.2.onnx"
    st = models.status("silero_vad")
    assert set(st) == {"name", "title", "purpose", "size_bytes", "license", "installed", "state", "progress", "error"}
    names = [s["name"] for s in models.all_status()]
    assert names[:2] == ["yunet_face", "silero_vad"] and names[2:] == ["whisper_tiny", "whisper_base", "whisper_small", "whisper_large_v3_turbo"]
    assert len(models.single_file_digest(models.MODELS["yunet_face"])) == 64


def test_model_routes_list_and_start_bundles(make_user, mdir, monkeypatch):
    u = make_user()
    body = u.get("/api/v2/models", base_url=BASE).get_json()
    by = {m["name"]: m for m in body["models"]}
    assert by["whisper_base"]["kind"] == "bundle" and by["whisper_base"]["default"] is True
    assert by["whisper_base"]["digest"] == models.bundle_digest(models.BUNDLES["whisper_base"])
    started = []
    monkeypatch.setattr(models, "download_bundle", lambda name, timeout=60: started.append(name))
    r = u.post("/api/v2/models/whisper_tiny/download", base_url=BASE)
    assert r.status_code == 202 and r.get_json()["started"] is True
    import time
    for _ in range(50):
        if started:
            break
        time.sleep(0.02)
    assert started == ["whisper_tiny"]
    assert u.post("/api/v2/models/https%3A%2F%2Fevil.com%2Fx/download", base_url=BASE).status_code == 404
    assert u.post("/api/v2/models/nope/remove-superseded", base_url=BASE).status_code == 404
    r = u.post("/api/v2/models/whisper_small/remove-superseded", base_url=BASE)
    assert r.status_code == 200 and r.get_json()["removed"] == 0
