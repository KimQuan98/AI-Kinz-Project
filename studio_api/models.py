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
    return [status(n) for n in MODELS]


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
