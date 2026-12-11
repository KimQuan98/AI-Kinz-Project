"""
AI Kinz Studio — filesystem layout, path containment and unique naming.

Layout under the data dir:
    media/<owner_id>/<project_id>/{originals,versions,exports,generated,assets}/
    tmp/<job_id>/            per-job scratch, removed when the job ends
    logs/jobs/<job_id>.log   per-job diagnostics (failed logs kept N days)

Every path derived from stored data is resolved and must stay inside the
owner's (and, where given, the project's) directory.
"""
from __future__ import annotations

import re
import secrets
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional

from werkzeug.utils import secure_filename

from . import config

_HEX32 = re.compile(r"^[0-9a-f]{32}$")
SUBDIRS = ("originals", "versions", "exports", "generated", "assets", "derived")


class PathOutsideOwnerError(PermissionError):
    pass


def _check_owner(owner_id) -> int:
    oid = int(owner_id)
    if oid <= 0:
        raise ValueError("invalid owner id")
    return oid


def _check_hex_id(value: str, what: str) -> str:
    if not isinstance(value, str) or not _HEX32.match(value):
        raise ValueError(f"invalid {what} id")
    return value


def media_root() -> Path:
    return config.data_dir() / "media"


def owner_dir(owner_id) -> Path:
    return media_root() / str(_check_owner(owner_id))


def project_dir(owner_id, project_id: str) -> Path:
    return owner_dir(owner_id) / _check_hex_id(project_id, "project")


def ensure_within(path: Path, base: Path) -> Path:
    """Resolve `path` and require it to be inside `base` (also resolved)."""
    rp = Path(path).resolve()
    rb = Path(base).resolve()
    if rp != rb and rb not in rp.parents:
        raise PathOutsideOwnerError(f"path escapes its allowed directory")
    return rp


# Windows device names: "CON", "nul.txt" and "COM1.log" all open the device.
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                   *(f"COM{c}" for c in "0123456789\u00b9\u00b2\u00b3"),
                   *(f"LPT{c}" for c in "0123456789\u00b9\u00b2\u00b3")}


def unsafe_segment(seg: str) -> bool:
    """True if one path segment is not a plain file or folder name (M8 S1 F3/F4).

    Refused: "", "." and ".."; a trailing dot or space (Windows drops them, so
    "x.png." opens "x.png"); ":" (drive letters and NTFS streams such as
    "x::$DATA"); a backslash; control characters; and the reserved device names.
    """
    if seg in ("", ".", "..") or seg != seg.rstrip(". "):
        return True
    if ":" in seg or "\\" in seg or any(ord(c) < 32 for c in seg):
        return True
    return seg.split(".")[0].rstrip(" ").upper() in _RESERVED_NAMES


def unsafe_url_path(path: str) -> bool:
    """True if any non-empty segment of a URL path (already percent-decoded) is unsafe."""
    return any(unsafe_segment(seg) for seg in path.split("/") if seg)


def relpath_for(path: Path) -> str:
    """Path relative to the data dir, with forward slashes (stored in DB)."""
    return Path(path).resolve().relative_to(config.data_dir().resolve()).as_posix()


def resolve_media(relpath: str, owner_id, project_id: Optional[str] = None) -> Path:
    """Turn a stored relpath back into a path, enforcing owner/project containment."""
    if not relpath or relpath.startswith(("/", "\\")) or ":" in relpath:
        raise PathOutsideOwnerError("invalid stored path")
    # Every segment must be a plain name: no "..", no trailing dot or space,
    # no stream or device name (M8 S1 F4: "x.png." opened x.png on Windows).
    if any(unsafe_segment(seg) for seg in relpath.split("/")):
        raise PathOutsideOwnerError("invalid stored path")
    full = config.data_dir() / relpath
    base = project_dir(owner_id, project_id) if project_id else owner_dir(owner_id)
    return ensure_within(full, base)


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def unique_path(directory: Path, stem: str, ext: str) -> Path:
    """`<stem>_<timestamp>_<random>.<ext>` that does not exist yet."""
    directory.mkdir(parents=True, exist_ok=True)
    stem = (secure_filename(stem) or "file")[:80]
    ext = ext if ext.startswith(".") else f".{ext}"
    ext = "." + re.sub(r"[^A-Za-z0-9]", "", ext)[:8].lower()
    for _ in range(20):
        cand = directory / f"{stem}_{timestamp()}_{secrets.token_hex(3)}{ext}"
        if not cand.exists():
            return cand
    raise RuntimeError("could not allocate a unique file name")


def project_subdir(owner_id, project_id: str, kind: str) -> Path:
    if kind not in SUBDIRS:
        raise ValueError(f"unknown storage kind {kind!r}")
    d = project_dir(owner_id, project_id) / kind
    d.mkdir(parents=True, exist_ok=True)
    return d


# ── Per-job scratch space and logs ─────────────────────────────────────────

def tmp_root() -> Path:
    d = config.data_dir() / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


def job_tmp_dir(job_id: str) -> Path:
    d = tmp_root() / _check_hex_id(job_id, "job")
    d.mkdir(parents=True, exist_ok=True)
    return d


def remove_job_tmp(job_id: str) -> None:
    shutil.rmtree(tmp_root() / _check_hex_id(job_id, "job"), ignore_errors=True)


def sweep_tmp(active_job_ids: Iterable[str]) -> int:
    """Remove scratch dirs that belong to no active job. Returns count removed."""
    keep = set(active_job_ids)
    n = 0
    for d in tmp_root().iterdir():
        if d.is_dir() and d.name not in keep:
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n


def job_log_path(job_id: str) -> Path:
    d = config.data_dir() / "logs" / "jobs"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{_check_hex_id(job_id, 'job')}.log"


def prune_job_logs(keep_ids: Iterable[str], max_age_days: int) -> int:
    """Delete logs older than max_age_days unless their job id is in keep_ids."""
    d = config.data_dir() / "logs" / "jobs"
    if not d.exists():
        return 0
    keep, cutoff, n = set(keep_ids), time.time() - max_age_days * 86400, 0
    for f in d.glob("*.log"):
        if f.stem not in keep and f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)
            n += 1
    return n
