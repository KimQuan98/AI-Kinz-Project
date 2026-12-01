"""
AI Kinz — request security for both the old UI and the Studio.

  * Host-header allow-list (DNS-rebinding protection)
  * Origin/Referer check on state-changing requests (no wildcard CORS)
  * CSRF tokens (Flask-WTF) on every POST/PUT/PATCH/DELETE, incl. login forms
  * Login required for all /api, /files and /preview routes (legacy + v2)
  * Owner-scoped, random asset tokens instead of browser-supplied paths
  * Safe post-login redirect targets
  * Deezer preview download with HTTPS + host allow-list re-checked on every
    redirect, size cap and timeout (SSRF protection for `music_url`)
"""
from __future__ import annotations

import secrets
import threading
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, Optional, Tuple

from flask import Flask, jsonify, request
from flask_login import current_user
from flask_wtf.csrf import CSRFError, CSRFProtect

from . import config

csrf = CSRFProtect()

_PROTECTED_PREFIXES = ("/api/", "/files/", "/preview/")
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _origin_of(url: str) -> Optional[str]:
    try:
        p = urllib.parse.urlsplit(url)
    except ValueError:
        return None
    if not p.scheme or not p.netloc:
        return None
    return f"{p.scheme}://{p.netloc}".lower()


def init_security(app: Flask) -> None:
    app.config.setdefault("WTF_CSRF_TIME_LIMIT", None)   # valid for the session
    app.config.setdefault("WTF_CSRF_SSL_STRICT", False)  # local http only
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["REMEMBER_COOKIE_HTTPONLY"] = True
    app.config["REMEMBER_COOKIE_SAMESITE"] = "Lax"
    csrf.init_app(app)

    @app.before_request
    def _host_origin_and_login_guard():
        if request.host.lower() not in config.allowed_hosts():
            return jsonify({"ok": False, "error": "Host not allowed"}), 400

        if request.method in _UNSAFE_METHODS:
            allowed = {o.lower() for o in config.allowed_origins()}
            origin = request.headers.get("Origin")
            if origin and origin != "null":
                if origin.lower() not in allowed:
                    return jsonify({"ok": False, "error": "Cross-origin request blocked"}), 403
            else:
                ref = request.headers.get("Referer")
                if ref and _origin_of(ref) not in allowed:
                    return jsonify({"ok": False, "error": "Cross-origin request blocked"}), 403

        if request.path.startswith(_PROTECTED_PREFIXES) and not current_user.is_authenticated:
            return jsonify({"ok": False, "error": "Login required"}), 401
        return None

    @app.errorhandler(CSRFError)
    def _csrf_error(err):
        if request.path.startswith(_PROTECTED_PREFIXES):
            return jsonify({"ok": False, "error": "CSRF token missing or invalid. Reload the page."}), 400
        return (f"<p>Security token missing or expired. "
                f"<a href='{request.path}'>Reload the page</a> and try again.</p>"), 400

    @app.after_request
    def _security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp


def current_owner_id() -> int:
    """The authenticated user's id. Never taken from request data."""
    if not current_user.is_authenticated:
        raise PermissionError("not authenticated")
    return int(current_user.get_id())


def safe_next_url(target: Optional[str], default: str) -> str:
    """Only allow same-site relative paths as post-login redirects."""
    if not target:
        return default
    target = target.strip()
    p = urllib.parse.urlsplit(target)
    if p.scheme or p.netloc or not target.startswith("/") or target.startswith("//") \
            or "\\" in target:
        return default
    return target


# ── Owner-scoped asset tokens (replaces browser-supplied file paths) ───────

class AssetTokens:
    PREFIX = "asset_"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: Dict[str, Tuple[int, str, str]] = {}   # token → (owner, path, kind)

    def issue(self, owner_id: int, path: str, kind: str) -> str:
        token = self.PREFIX + secrets.token_hex(16)
        with self._lock:
            self._items[token] = (int(owner_id), str(path), kind)
        return token

    def resolve(self, owner_id: int, token: str, kind: Optional[str] = None) -> str:
        """Return the file path for this owner's token, or raise PermissionError."""
        if not token or not isinstance(token, str) or not token.startswith(self.PREFIX):
            raise PermissionError("Invalid asset reference")
        with self._lock:
            item = self._items.get(token)
        if not item or item[0] != int(owner_id) or (kind and item[2] != kind):
            raise PermissionError("Invalid asset reference")
        if not Path(item[1]).exists():
            raise PermissionError("Asset no longer exists; upload it again")
        return item[1]


asset_tokens = AssetTokens()


# ── Safe Deezer preview download (SSRF guard for music_url) ────────────────

ALLOWED_MUSIC_HOST_SUFFIXES = (".dzcdn.net",)


def _music_url_allowed(url: str) -> bool:
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    return (p.scheme == "https" and not p.username and not p.password
            and p.port in (None, 443)
            and any(host.endswith(s) for s in ALLOWED_MUSIC_HOST_SUFFIXES))


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _music_url_allowed(newurl):
            raise PermissionError("Music download redirected to a non-allowed host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_music_preview(url: str, dest: Path, timeout: int = 20) -> Path:
    """Download an allowed HTTPS Deezer preview to `dest` (size-capped)."""
    if not _music_url_allowed(url):
        raise PermissionError("Music URL is not an allowed Deezer preview address")
    opener = urllib.request.build_opener(_CheckedRedirects())
    req = urllib.request.Request(url, headers={"User-Agent": "AIKinz/1.0"})
    total = 0
    with opener.open(req, timeout=timeout) as resp, open(dest, "wb") as fh:
        if not _music_url_allowed(resp.geturl()):
            raise PermissionError("Music download ended on a non-allowed host")
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > config.MAX_MUSIC_BYTES:
                raise PermissionError("Music file is larger than allowed")
            fh.write(chunk)
    return dest
