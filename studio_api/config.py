"""
AI Kinz Studio — runtime configuration.

Everything here is read from environment variables with safe local defaults.
Nothing in this module may contain a secret value; the installation secret is
generated on first run and stored in the data directory (outside the repo).
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def data_dir() -> Path:
    """Root for Studio data: secret, studio.db, media, tmp, logs, backups."""
    d = Path(os.environ.get("AIKINZ_DATA_DIR") or (Path.home() / ".aikinz"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_secret_key() -> str:
    """
    Return the persistent per-installation secret, creating it on first use.
    Stored in <data_dir>/secret_key, which lives in the user's profile and is
    never committed. Created with O_EXCL so two processes cannot race.
    """
    env = os.environ.get("AIKINZ_SECRET_KEY")
    if env:
        return env
    path = data_dir() / "secret_key"
    if not path.exists():
        try:
            fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(secrets.token_hex(32))
        except FileExistsError:
            pass
    key = path.read_text(encoding="utf-8").strip()
    if len(key) < 32:
        raise RuntimeError(f"Installation secret at {path} is invalid; delete it to regenerate.")
    return key


# ── Server binding / allowed origins ───────────────────────────────────────

HOST = os.environ.get("AIKINZ_HOST", "127.0.0.1")
PORT = _env_int("AIKINZ_PORT", 5000)
DEV_MODE = os.environ.get("AIKINZ_DEV") == "1"
VITE_DEV_ORIGIN = os.environ.get("AIKINZ_VITE_ORIGIN", "http://localhost:5173")


def allowed_hosts() -> set:
    """Values accepted in the HTTP Host header (DNS-rebinding protection)."""
    hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
    if PORT == 80:
        hosts |= {"127.0.0.1", "localhost"}
    extra = os.environ.get("AIKINZ_ALLOWED_HOSTS", "")
    hosts |= {h.strip() for h in extra.split(",") if h.strip()}
    return hosts


def allowed_origins() -> list:
    """Origins allowed for state-changing requests and Socket.IO."""
    origins = [f"http://{h}" for h in sorted(allowed_hosts())]
    if DEV_MODE:
        origins.append(VITE_DEV_ORIGIN)
    return origins


# ── Resource limits ────────────────────────────────────────────────────────

MAX_UPLOAD_MB = _env_int("AIKINZ_MAX_UPLOAD_MB", 4096)          # per request
MAX_MEDIA_DURATION_S = _env_int("AIKINZ_MAX_DURATION_S", 4 * 3600)
MAX_IMAGE_PIXELS = _env_int("AIKINZ_MAX_IMAGE_PIXELS", 120_000_000)
MAX_EDIT_PIXELS = _env_int("AIKINZ_MAX_EDIT_PIXELS", 60_000_000)      # Image Studio edits/upscales
PROBE_TIMEOUT_S = _env_int("AIKINZ_PROBE_TIMEOUT_S", 30)
MAX_SUBTITLE_BYTES = _env_int("AIKINZ_MAX_SUBTITLE_KB", 2048) * 1024
MAX_MUSIC_BYTES = _env_int("AIKINZ_MAX_MUSIC_MB", 20) * 1024 * 1024
FAILED_LOG_RETENTION_DAYS = _env_int("AIKINZ_FAILED_LOG_DAYS", 30)

# Job worker lanes (Phase 3, amendment A4): one process-wide worker, one jobs
# table, two threads. Each lane has a CPU-thread budget that its jobs pass to
# FFmpeg / OpenCV / ONNX Runtime, so together they never oversubscribe the CPU,
# and a maximum run time after which the job's processes are killed.
CPU_THREADS = os.cpu_count() or 4
HEAVY_THREADS = max(1, _env_int("AIKINZ_HEAVY_THREADS", max(1, CPU_THREADS * 3 // 4)))
LIGHT_THREADS = max(1, _env_int("AIKINZ_LIGHT_THREADS", max(1, CPU_THREADS - HEAVY_THREADS)))
LANE_THREADS = {"heavy": HEAVY_THREADS, "light": LIGHT_THREADS}
LANE_MAX_RUNTIME_S = {"heavy": _env_int("AIKINZ_HEAVY_MAX_RUNTIME_S", 6 * 3600),
                      "light": _env_int("AIKINZ_LIGHT_MAX_RUNTIME_S", 15 * 60)}


# ── Legacy (old UI) folders — unchanged defaults, overridable for tests ────

def auto_prepare() -> bool:
    """Queue video.prepare (preview copy, filmstrip, waveform) after every
    video/audio upload. On by default; AIKINZ_AUTO_PREPARE=0 turns it off
    (the shared pytest session does, so other suites' queues stay their own)."""
    return os.environ.get("AIKINZ_AUTO_PREPARE", "1") != "0"


def legacy_upload_root() -> Path:
    import tempfile
    return Path(os.environ.get("AIKINZ_UPLOAD_DIR") or (Path(tempfile.gettempdir()) / "aikinz_uploads"))


def legacy_output_root() -> Path:
    return Path(os.environ.get("AIKINZ_OUTPUT_DIR") or (Path.home() / "Desktop" / "aikinz_output"))


def legacy_gen_root() -> Path:
    return Path(os.environ.get("AIKINZ_GEN_DIR") or (Path.home() / "Desktop" / "aikinz_gen"))
