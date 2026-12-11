"""
AI Kinz — Authentication blueprint
Handles login, registration, logout, and forgot-password.
Users are stored in a local SQLite database (aikinz_users.db).
"""
import os
import sqlite3
from datetime import timedelta
from pathlib import Path

from flask import Blueprint, render_template, request, redirect, url_for, session
from flask_login import (
    LoginManager, UserMixin,
    login_user, logout_user, login_required, current_user,
)
from werkzeug.security import generate_password_hash, check_password_hash

from studio_api.security import safe_next_url

auth_bp    = Blueprint("auth", __name__)
login_mgr  = LoginManager()
login_mgr.login_view       = "auth.login"
login_mgr.login_message    = ""

# Location unchanged; AIKINZ_USERS_DB lets tests use a throwaway copy.
DB_PATH = Path(os.environ.get("AIKINZ_USERS_DB") or (Path(__file__).parent / "aikinz_users.db"))


# ── Database ─────────────────────────────────────────────────

def init_db():
    with sqlite3.connect(str(DB_PATH)) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                username      TEXT    UNIQUE NOT NULL,
                email         TEXT    UNIQUE NOT NULL,
                password_hash TEXT           NOT NULL,
                created_at    TIMESTAMP      DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()


# ── User model ────────────────────────────────────────────────

class User(UserMixin):
    def __init__(self, id_, username, email):
        self.id       = id_
        self.username = username
        self.email    = email


@login_mgr.user_loader
def load_user(user_id):
    with sqlite3.connect(str(DB_PATH)) as conn:
        row = conn.execute(
            "SELECT id, username, email FROM users WHERE id = ?",
            (int(user_id),),
        ).fetchone()
    if row:
        return User(row[0], row[1], row[2])
    return None


# ── Routes ────────────────────────────────────────────────────

@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    error = None
    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password   = request.form.get("password", "")
        remember   = bool(request.form.get("remember"))

        with sqlite3.connect(str(DB_PATH)) as conn:
            row = conn.execute(
                "SELECT id, username, email, password_hash FROM users "
                "WHERE username = ? OR email = ?",
                (identifier, identifier),
            ).fetchone()

        if row and check_password_hash(row[3], password):
            login_user(User(row[0], row[1], row[2]),
                       remember=remember,
                       duration=timedelta(days=30))
            # Only same-site relative paths are accepted (no open redirect).
            return redirect(safe_next_url(request.args.get("next"), url_for("index")))

        error = "Invalid username / email or password."

    return render_template("login.html", error=error)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    error   = None
    success = None

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email    = request.form.get("email",    "").strip()
        password = request.form.get("password", "")
        confirm  = request.form.get("confirm",  "")

        if not username or not email or not password:
            error = "All fields are required."
        elif len(username) < 3:
            error = "Username must be at least 3 characters."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif password != confirm:
            error = "Passwords do not match."
        else:
            try:
                with sqlite3.connect(str(DB_PATH)) as conn:
                    conn.execute(
                        "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                        (username, email, generate_password_hash(password)),
                    )
                    conn.commit()
                success = "Account created! You can now sign in."
            except sqlite3.IntegrityError:
                error = "Username or email is already taken."

    return render_template("register.html", error=error, success=success)


# POST only, CSRF-protected (M8 S1): a GET sign-out could be triggered by any
# cross-site link or image, since SameSite=Lax sends the cookie on top-level GETs.
@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("auth.login"))


@auth_bp.route("/forgot-password", methods=["GET"])
def forgot_password():
    # No email service exists in the local app; the page says so honestly
    # instead of pretending a reset link was sent.
    return render_template("forgot_password.html")
