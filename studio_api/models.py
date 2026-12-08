"""
Allow-listed model files that the Studio can download on request.

Rules:
  * Only models listed in MODELS can be downloaded — the browser sends a model
    name, never a URL.
  * HTTPS only, from the listed hosts (redirects are re-checked), with a size
    cap and a SHA-256 check. The file is written to a temp name and moved into
    place only after the hash matches.
  * Downloads start only from an explicit user action (Model Center), never
    automatically.
"""
from __future__ import annotations

import hashlib
import os
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import urlsplit

from . import config


@dataclass(frozen=True)
class ModelSpec:
    name: str
    title: str
    purpose: str
    filename: str
    url: str
    sha256: str
    size_bytes: int
    license: str
    hosts: tuple


MODELS: Dict[str, ModelSpec] = {
    "yunet_face": ModelSpec(
        name="yunet_face",
        title="YuNet face detector",
        purpose="Finds faces for Face blur and Auto retouch.",
        filename="face_detection_yunet_2023mar.onnx",
        url="https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/"
            "face_detection_yunet_2023mar.onnx",
        sha256="8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        size_bytes=232589,
        license="MIT (OpenCV Model Zoo)",
        hosts=("github.com", "media.githubusercontent.com", "raw.githubusercontent.com"),
    ),
    # Plan §6 / decision D2: speech detection for video analysis. Revision
    # pinned to the v5.1.2 tag; without it analysis reports energy only.
    "silero_vad": ModelSpec(
        name="silero_vad",
        title="Silero VAD speech detector",
        purpose="Finds speech in video analysis. Without it, analysis reports sound vs. quiet (energy-based) only.",
        filename="silero_vad_v5.1.2.onnx",
        url="https://github.com/snakers4/silero-vad/raw/v5.1.2/src/silero_vad/data/silero_vad.onnx",
        sha256="2623a2953f6ff3d2c1e61740c6cdb7168133479b267dfef114a4a3cc5bdd788f",
        size_bytes=2327524,
        license="MIT (Silero Team)",
        hosts=("github.com", "raw.githubusercontent.com"),
    ),
}

_state: Dict[str, dict] = {}
_lock = threading.Lock()


def models_dir() -> Path:
    d = config.data_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def model_path(name: str) -> Path:
    return models_dir() / MODELS[name].filename


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_verified: Dict[str, tuple] = {}     # name -> (mtime, size) of the last verified file


def is_installed(name: str) -> bool:
    spec = MODELS[name]
    p = model_path(name)
    try:
        st = p.stat()
    except OSError:
        return False
    key = (st.st_mtime, st.st_size)
    if _verified.get(name) == key:
        return True
    if st.st_size != spec.size_bytes or _sha256(p) != spec.sha256:
        return False
    _verified[name] = key
    return True


def status(name: str) -> dict:
    spec = MODELS[name]
    with _lock:
        st = dict(_state.get(name) or {})
    installed = is_installed(name)
    return {"name": spec.name, "title": spec.title, "purpose": spec.purpose,
            "size_bytes": spec.size_bytes, "license": spec.license,
            "installed": installed,
            "state": "installed" if installed else st.get("state", "not_installed"),
            "progress": st.get("progress", 0), "error": st.get("error")}


def all_status() -> list:
    """Single-file models (unchanged), then the multi-file bundles (§2.2).
    BUNDLES is defined further down this module."""
    return [status(n) for n in MODELS] + [bundle_status(n) for n in BUNDLES]


def _host_ok(url: str, spec: ModelSpec) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "") in spec.hosts


def _opener(spec: ModelSpec):
    class _Checked(urllib.request.HTTPRedirectHandler):
        max_redirections = 4

        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not _host_ok(newurl, spec):
                raise PermissionError("Model download redirected to a non-allowed host")
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    return urllib.request.build_opener(_Checked())


def download(name: str, timeout: int = 60, url_override: Optional[str] = None) -> Path:
    """Blocking download + verification. `url_override` exists for tests only
    (it must still satisfy the host allow-list)."""
    spec = MODELS[name]
    url = url_override or spec.url
    if not _host_ok(url, spec):
        raise PermissionError("Model URL is not an allowed HTTPS address")
    dest = model_path(name)
    tmp = dest.with_name(dest.name + f".part-{os.getpid()}-{threading.get_ident()}")
    total = 0
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AIKinz/2.0"})
        with _opener(spec).open(req, timeout=timeout) as resp, open(tmp, "wb") as fh:
            if not _host_ok(resp.geturl(), spec):
                raise PermissionError("Model download ended on a non-allowed host")
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > spec.size_bytes:
                    raise ValueError("Model file is larger than expected")
                fh.write(chunk)
                _set(name, state="downloading", progress=round(100 * total / spec.size_bytes, 1))
        if total != spec.size_bytes or _sha256(tmp) != spec.sha256:
            raise ValueError("Downloaded model failed its integrity check (SHA-256 mismatch)")
        os.replace(tmp, dest)
        return dest
    finally:
        tmp.unlink(missing_ok=True)


def _set(name: str, **kw) -> None:
    with _lock:
        _state.setdefault(name, {}).update(kw)


def start_download(name: str) -> dict:
    """Start a background download unless installed or already running."""
    if name not in MODELS:
        raise KeyError(name)
    with _lock:
        if (_state.get(name) or {}).get("state") == "downloading":
            return {"started": False, "reason": "already downloading"}
    if is_installed(name):
        return {"started": False, "reason": "already installed"}
    _set(name, state="downloading", progress=0, error=None)

    def run():
        try:
            download(name)
            _set(name, state="installed", progress=100, error=None)
        except Exception as exc:  # noqa: BLE001 — reported to the user
            _set(name, state="failed", error=str(exc) or type(exc).__name__)
    threading.Thread(target=run, name=f"model-{name}", daemon=True).start()
    return {"started": True}


# ═══════════════════════════════════════════════════════════════════════════
# Multi-file model bundles (PHASE3_M6_PLAN.md §2.2, correction 6): the Whisper
# models for transcription. The single-file models above (YuNet, Silero) keep
# their spec, path and code path unchanged.
#
#   * the API takes a bundle NAME only; every URL is built here as
#     https://huggingface.co/<source>/resolve/<revision>/<file> from the
#     allow-listed, revision-pinned manifest
#   * exact size per file (a larger body aborts at once), SHA-256 per file,
#     ≤ 2 GiB per bundle (owner amendment A2; 1 GiB before), free space ≥ bundle total + 10 % before starting
#   * HTTPS only; the first request goes to huggingface.co; at most 4
#     redirects, each only to huggingface.co or a host ending in ".hf.co"
#     (label boundary); no user-info, no non-default port
#   * every file goes to a fresh staging folder models/.staging/<name>-<pid>-
#     <random>/ and is renamed inside it only once verified; bundle.json (the
#     canonical digest and file list) is written last; the folder is then
#     renamed to models/<name>@<digest[:16]>/ (one same-volume move)
#   * one install per bundle: the in-process state lock plus a lock file
#     models/.locks/<name>.lock (msvcrt.locking) across processes
#   * leftovers in .staging and .trash are removed at start-up and after each
#     install; a folder with another digest is "superseded", never used, and
#     can be removed from the Model Center
# ═══════════════════════════════════════════════════════════════════════════

import json
import re
import secrets
import shutil
import sys
import time

BUNDLE_MAX_BYTES = 2 << 30
FREE_SPACE_FACTOR = 1.10
_FILE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SOURCE = re.compile(r"^[A-Za-z0-9._-]{1,96}/[A-Za-z0-9._-]{1,96}$")
_REVISION = re.compile(r"^[0-9a-f]{40}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
FIRST_HOST = "huggingface.co"
REDIRECT_SUFFIX = ".hf.co"
MAX_REDIRECTS = 4


class BundleError(ValueError):
    """A bundle download or install was refused or failed (message for the user)."""


class BundleBusy(BundleError):
    pass


@dataclass(frozen=True)
class ModelFile:
    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class ModelBundle:
    name: str
    title: str
    purpose: str
    engine: str
    source: str
    revision: str
    files: tuple
    license: str

    @property
    def size_bytes(self) -> int:
        return sum(f.size for f in self.files)

    def url(self, f: ModelFile) -> str:
        return f"https://{FIRST_HOST}/{self.source}/resolve/{self.revision}/{f.name}"


_TOKENIZER = ModelFile("tokenizer.json", 2_203_239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab")
_VOCAB = ModelFile("vocabulary.txt", 459_861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913")


def _whisper(size: str, revision: str, model: tuple, cfg: tuple, purpose: str) -> ModelBundle:
    return ModelBundle(
        name=f"whisper_{size}", title=f"Whisper {size} (speech to text)", purpose=purpose,
        engine="faster-whisper", source=f"Systran/faster-whisper-{size}", revision=revision,
        files=(ModelFile("config.json", *cfg), ModelFile("model.bin", *model), _TOKENIZER, _VOCAB),
        license="MIT (OpenAI Whisper weights, Systran CTranslate2 conversion)")


# Pinned revisions, sizes and SHA-256 values: PHASE3_M6_PLAN.md §2.2.
BUNDLES: Dict[str, ModelBundle] = {b.name: b for b in (
    _whisper("tiny", "d90ca5fe260221311c53c58e660288d3deb8d356",
             (75_538_270, "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1"),
             (2_249, "a73a28cdfe1c43ccc7202fa333d1f89c202477271407ae9a7f19afa52039cac8"),
             "Fastest transcription, lowest accuracy."),
    _whisper("base", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
             (145_217_532, "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"),
             (2_309, "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a"),
             "The default for transcription: balanced speed and accuracy."),
    _whisper("small", "536b0662742c02347bc0e980a01041f333bce120",
             (483_546_902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
             (2_370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
             "More accurate transcription, slower."),
    # Owner amendment A2 (2026-12-08): large-v3-turbo, the only offered model that clearly improves
    # Chinese film audio (owner recording, PHASE3_REPORT). Not a Systran conversion: its own
    # tokenizer and vocabulary, and preprocessor_config.json (128 mel bins, read by faster-whisper).
    ModelBundle(
        name="whisper_large_v3_turbo", title="Whisper large-v3-turbo (speech to text)",
        purpose="Most accurate transcription (best for Chinese and noisy audio); a 1.6 GB download, slower.",
        engine="faster-whisper", source="mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        revision="0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf",
        files=(ModelFile("config.json", 2_263, "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
               ModelFile("model.bin", 1_617_884_929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
               ModelFile("preprocessor_config.json", 340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
               ModelFile("tokenizer.json", 2_710_337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
               ModelFile("vocabulary.json", 1_068_114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1")),
        license="MIT (OpenAI Whisper weights, Mobius Labs CTranslate2 conversion)"),
)}
DEFAULT_BUNDLE = "whisper_base"


def check_bundle(b: ModelBundle) -> None:
    """The strict manifest rules (§2.2); raises ValueError. Run on every
    bundle when this module loads, and by the tests on hostile specs."""
    if not re.match(r"^[a-z0-9_]{1,40}$", b.name):
        raise ValueError(f"bad bundle name {b.name!r}")
    if not _SOURCE.match(b.source) or ".." in b.source:
        raise ValueError(f"{b.name}: bad source")
    if not _REVISION.match(b.revision):
        raise ValueError(f"{b.name}: the revision must be a 40-hex commit")
    names = [f.name for f in b.files]
    if not names or len(set(names)) != len(names):
        raise ValueError(f"{b.name}: file names must be unique")
    for f in b.files:
        if (not _FILE_NAME.match(f.name) or "/" in f.name or "\\" in f.name or ".." in f.name
                or f.name in ("bundle.json",)):
            raise ValueError(f"{b.name}: bad file name {f.name!r}")
        if not (isinstance(f.size, int) and f.size > 0) or not _HEX64.match(f.sha256):
            raise ValueError(f"{b.name}: bad size or hash for {f.name}")
    if b.size_bytes > BUNDLE_MAX_BYTES:
        raise ValueError(f"{b.name}: the bundle is larger than 2 GiB")


for _b in BUNDLES.values():
    check_bundle(_b)


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def bundle_manifest(b: ModelBundle) -> dict:
    return {"name": b.name, "source": b.source, "revision": b.revision,
            "files": [{"name": f.name, "size": f.size, "sha256": f.sha256}
                      for f in sorted(b.files, key=lambda f: f.name)]}


def bundle_digest(b: ModelBundle) -> str:
    """SHA-256 of the canonical JSON of the manifest (keys sorted, files sorted
    by name, no spaces, UTF-8). Any file changing changes the digest."""
    return hashlib.sha256(_canonical(bundle_manifest(b))).hexdigest()


def single_file_digest(spec: ModelSpec) -> str:
    """The same formula for a single-file model (reporting only)."""
    return hashlib.sha256(_canonical({"name": spec.name, "source": spec.url, "revision": "",
                                      "files": [{"name": spec.filename, "size": spec.size_bytes,
                                                 "sha256": spec.sha256}]})).hexdigest()


def bundle_dir(name: str) -> Path:
    b = BUNDLES[name]
    return models_dir() / f"{b.name}@{bundle_digest(b)[:16]}"


def _special(sub: str) -> Path:
    d = models_dir() / sub
    d.mkdir(parents=True, exist_ok=True)
    return d


_bundle_verified: Dict[str, tuple] = {}     # name -> ((file, mtime, size), ...)


def _verify_folder(b: ModelBundle, folder: Path, use_cache: bool = True) -> bool:
    try:
        meta = json.loads((folder / "bundle.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    digest = bundle_digest(b)
    if not isinstance(meta, dict) or meta.get("digest") != digest or meta.get("files") != bundle_manifest(b)["files"]:
        return False
    key = []
    for f in b.files:
        try:
            st = (folder / f.name).stat()
        except OSError:
            return False
        if st.st_size != f.size:
            return False
        key.append((f.name, st.st_mtime, st.st_size))
    key = (str(folder), tuple(key))
    if use_cache and _bundle_verified.get(b.name) == key:
        return True
    for f in b.files:
        if _sha256(folder / f.name) != f.sha256:
            return False
    _bundle_verified[b.name] = key
    return True


def is_bundle_installed(name: str) -> bool:
    b = BUNDLES[name]
    d = bundle_dir(name)
    return d.is_dir() and _verify_folder(b, d)


def installed_bundle_path(name: str) -> Optional[Path]:
    """The verified folder of a bundle, or None. The only path transcription uses."""
    return bundle_dir(name) if is_bundle_installed(name) else None


def superseded(name: str) -> list:
    """Folders of this bundle with another digest: shown, never used."""
    cur = bundle_dir(name).name
    return sorted(p.name for p in models_dir().glob(f"{name}@*") if p.is_dir() and p.name != cur)


def remove_superseded(name: str) -> int:
    """Move every superseded folder of the bundle to .trash and delete it.
    Returns how many were removed; a folder in use is left for later."""
    if name not in BUNDLES:
        raise KeyError(name)
    n = 0
    for folder in superseded(name):
        src = models_dir() / folder
        dst = _special(".trash") / f"{folder.replace('@', '-')}-{int(time.time())}-{secrets.token_hex(3)}"
        try:
            os.rename(src, dst)
        except OSError:
            continue
        shutil.rmtree(dst, ignore_errors=True)
        n += 1
    return n


class _FileLock:
    """models/.locks/<name>.lock held with msvcrt.locking (fcntl elsewhere)
    for the whole install, so two processes cannot install one bundle at once."""

    def __init__(self, name: str):
        self.path = _special(".locks") / f"{name}.lock"
        self.fh = None

    def acquire(self) -> bool:
        self.fh = open(self.path, "a+")
        try:
            if sys.platform == "win32":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            self.fh.close()
            self.fh = None
            return False

    def release(self) -> None:
        if not self.fh:
            return
        try:
            if sys.platform == "win32":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        self.fh.close()
        self.fh = None


def bundle_url_ok(url: str, first: bool = False) -> bool:
    """HTTPS, no user-info, default port; the first request only to
    huggingface.co, a redirect to huggingface.co or a host ending in .hf.co."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.username is not None or parts.password is not None:
        return False
    if "@" in parts.netloc or port not in (None, 443):
        return False
    if first:
        return host == FIRST_HOST
    return host == FIRST_HOST or (host.endswith(REDIRECT_SUFFIX) and len(host) > len(REDIRECT_SUFFIX))


class _BundleRedirects(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not bundle_url_ok(newurl):
            raise PermissionError("Model download redirected to a non-allowed host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _bundle_open(url: str, timeout: int):
    """Open one file of a bundle (tests replace this)."""
    req = urllib.request.Request(url, headers={"User-Agent": "AIKinz/2.0"})
    return urllib.request.build_opener(_BundleRedirects()).open(req, timeout=timeout)


def _disk_free(path: Path) -> int:
    return shutil.disk_usage(path).free


def _fetch_file(b: ModelBundle, f: ModelFile, staging: Path, timeout: int, done_before: int) -> None:
    url = b.url(f)
    if not bundle_url_ok(url, first=True):
        raise PermissionError("Model URL is not an allowed HTTPS address")
    part = staging / (f.name + ".part")
    h = hashlib.sha256()
    total = 0
    with _bundle_open(url, timeout) as resp, open(part, "wb") as fh:
        if not bundle_url_ok(resp.geturl()):
            raise PermissionError("Model download ended on a non-allowed host")
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            total += len(chunk)
            if total > f.size:
                raise BundleError(f"{f.name} is larger than expected")
            h.update(chunk)
            fh.write(chunk)
            _set(b.name, state="downloading",
                 progress=round(100 * (done_before + total) / b.size_bytes, 1))
    if total != f.size:
        raise BundleError(f"{f.name} is smaller than expected")
    if h.hexdigest() != f.sha256:
        raise BundleError(f"{f.name} failed its integrity check (SHA-256 mismatch)")
    os.replace(part, staging / f.name)


def download_bundle(name: str, timeout: int = 60) -> Path:
    """Blocking download, verification and atomic install of one bundle.
    Returns the installed folder. Raises BundleError / PermissionError; on
    any failure nothing is installed and the staging folder is removed."""
    b = BUNDLES[name]
    check_bundle(b)
    if b.size_bytes > BUNDLE_MAX_BYTES:
        raise BundleError("The model is larger than 2 GiB.")
    root = models_dir()
    need = int(b.size_bytes * FREE_SPACE_FACTOR)
    if _disk_free(root) < need:
        raise BundleError(f"Not enough free disk space: {need // (1 << 20)} MB needed.")
    lock = _FileLock(name)
    if not lock.acquire():
        raise BundleBusy("This model is already being installed.")
    staging = _special(".staging") / f"{name}-{os.getpid()}-{secrets.token_hex(6)}"
    try:
        staging.mkdir()
        done = 0
        for f in sorted(b.files, key=lambda f: f.name):
            _fetch_file(b, f, staging, timeout, done)
            done += f.size
        digest = bundle_digest(b)
        meta = {"digest": digest, **bundle_manifest(b)}
        (staging / "bundle.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        target = bundle_dir(name)
        if target.exists():
            if _verify_folder(b, target, use_cache=False):
                return target                              # same digest, same content
            trash = _special(".trash") / f"{name}-{int(time.time())}-{secrets.token_hex(3)}"
            try:
                os.rename(target, trash)
            except PermissionError:
                raise BundleError("model folder in use; try again when no transcription is running")
            try:
                os.rename(staging, target)
            except OSError:
                os.rename(trash, target)                   # put the old folder back
                raise BundleError("model folder in use; try again when no transcription is running")
        else:
            try:
                os.rename(staging, target)
            except PermissionError:
                raise BundleError("model folder in use; try again when no transcription is running")
        _bundle_verified.pop(name, None)
        return target
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        lock.release()
        cleanup_leftovers()


def cleanup_leftovers() -> dict:
    """Remove .staging and .trash leftovers (start-up and after each install).
    A staging folder whose bundle is being installed (its lock file is held)
    is skipped; a folder still in use is left for the next run."""
    out = {"staging": 0, "trash": 0}
    root = models_dir()
    for sub in (".staging", ".trash"):
        d = root / sub
        if not d.is_dir():
            continue
        for p in d.iterdir():
            if sub == ".staging":
                bname = p.name.split("-", 1)[0]
                if bname in BUNDLES:
                    lk = _FileLock(bname)
                    if not lk.acquire():
                        continue                          # an install is running
                    lk.release()
            shutil.rmtree(p, ignore_errors=True)
            if not p.exists():
                out[sub.strip(".")] += 1
    return out


def bundle_status(name: str) -> dict:
    b = BUNDLES[name]
    with _lock:
        st = dict(_state.get(name) or {})
    installed = is_bundle_installed(name)
    return {"name": b.name, "title": b.title, "purpose": b.purpose, "kind": "bundle", "engine": b.engine,
            "size_bytes": b.size_bytes, "license": b.license, "digest": bundle_digest(b),
            "source": b.source, "revision": b.revision, "default": name == DEFAULT_BUNDLE,
            "installed": installed, "superseded": superseded(name),
            "state": "installed" if installed else st.get("state", "not_installed"),
            "progress": st.get("progress", 0), "error": st.get("error")}


def start_bundle_download(name: str) -> dict:
    if name not in BUNDLES:
        raise KeyError(name)
    with _lock:
        if (_state.get(name) or {}).get("state") == "downloading":
            return {"started": False, "reason": "already downloading"}
        _state.setdefault(name, {}).update(state="downloading", progress=0, error=None)
    if is_bundle_installed(name):
        _set(name, state="installed", progress=100)
        return {"started": False, "reason": "already installed"}

    def run():
        try:
            download_bundle(name)
            _set(name, state="installed", progress=100, error=None)
        except Exception as exc:  # noqa: BLE001 — reported to the user
            _set(name, state="failed", error=str(exc) or type(exc).__name__)
    threading.Thread(target=run, name=f"model-{name}", daemon=True).start()
    return {"started": True}
