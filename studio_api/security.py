"""
AI Kinz — request security for the Studio and the sign-in pages.

  * Host-header allow-list (DNS-rebinding protection)
  * Origin/Referer check on state-changing requests (no wildcard CORS)
  * CSRF tokens (Flask-WTF) on every POST/PUT/PATCH/DELETE, incl. login forms
  * Login required for all /api routes
  * Safe post-login redirect targets
"""
from __future__ import annotations

import urllib.parse
from typing import Optional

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


_FILE_PREFIXES = ("/static/", "/studio/")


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
            # "Origin: null" (sandboxed frames, file: pages, opaque redirects)
            # is refused outright (M8 S1, Q13): it names no site we can trust,
            # so a valid CSRF token alone must not let it through.
            if origin and origin.strip().lower() == "null":
                return jsonify({"ok": False, "error": "Cross-origin request blocked"}), 403
            if origin:
                if origin.lower() not in allowed:
                    return jsonify({"ok": False, "error": "Cross-origin request blocked"}), 403
            else:
                ref = request.headers.get("Referer")
                if ref and _origin_of(ref) not in allowed:
                    return jsonify({"ok": False, "error": "Cross-origin request blocked"}), 403

        if request.path.startswith(_PROTECTED_PREFIXES) and not current_user.is_authenticated:
            return jsonify({"ok": False, "error": "Login required"}), 401
        return None

    @app.before_request
    def _refuse_file_path_aliases():
        # /static/ and /studio/ serve files by name. On Windows "favicon.svg.",
        # "favicon.svg " and "favicon.svg::$DATA" open favicon.svg, so a name
        # that is not a plain file name answers 404 (M8 S1 F3; plan §6.3).
        if request.path.startswith(_FILE_PREFIXES):
            from .storage import unsafe_url_path
            if unsafe_url_path(request.path):
                return ("Not found", 404)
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
