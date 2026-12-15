"""
M8 S8 helpers (PHASE3_M8_PLAN.md §7.2, §7.3), shared by tests/test_historical_projects.py,
tests/test_m8_recovery.py and the S8 browser suites:

  * HistoricalFixture: a verified copy of one tests/fixtures/historical/<m>/ fixture;
  * TodayServer: today's web_server.py in its own process on a data folder (a fixture copy or empty);
  * Api: a signed-in HTTP client (CSRF, Origin), as the Studio uses the API;
  * snapshot / compare_rows: every row of studio.db, for the migration checks;
  * flatten / doc_diff: a document as {path: value}, lists of objects keyed by their id;
  * mp4_integrity: the §10.2 video-column checks for an mp4_h264 export.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path
from typing import Optional

import requests

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "historical"
NAMES = ("m3", "m5", "m6", "m7")
S = 1_000_000


def sha256(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def canonical(doc) -> str:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


# ── fixtures ──────────────────────────────────────────────────────────────

def fixture_status() -> dict:
    p = FIXTURES / "fixture_status.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


class HistoricalFixture:
    def __init__(self, name: str):
        self.name = name
        self.dir = FIXTURES / name
        self.manifest = json.loads((self.dir / "manifest.json").read_text(encoding="utf-8"))

    def verify(self) -> list:
        """Files whose bytes differ from the manifest (empty when the fixture is intact)."""
        bad = []
        on_disk = {p.relative_to(self.dir).as_posix() for p in self.dir.rglob("*")
                   if p.is_file() and p.name != "manifest.json"}
        if on_disk != set(self.manifest["files"]):
            bad.append(("file set", sorted(on_disk ^ set(self.manifest["files"]))))
        for rel, info in self.manifest["files"].items():
            p = self.dir / rel
            if p.exists() and sha256(p) != info["sha256"]:
                bad.append((rel, "sha256"))
        return bad

    def copy_to(self, dest: Path) -> Path:
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(self.dir / "data", dest / "data")
        shutil.copy2(self.dir / "users.db", dest / "users.db")
        return dest


# ── studio.db rows ────────────────────────────────────────────────────────

def snapshot(db: Path) -> dict:
    """{table: {"columns": [...], "rows": [tuple, ...]}} for every table, read-only."""
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        out = {}
        for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                                 "ORDER BY name"):
            cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{t}")')]
            rows = conn.execute(f'SELECT * FROM "{t}"').fetchall()
            out[t] = {"columns": cols, "rows": rows}
        out["_schema_version"] = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        out["_integrity"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
        out["_foreign_keys"] = conn.execute("PRAGMA foreign_key_check").fetchall()
        return out
    finally:
        conn.close()


def compare_rows(before: dict, after: dict) -> dict:
    """Per table: row counts, and every row present before still present after with the same values in
    the columns it had (columns a migration added are not compared). schema_migrations is reported apart."""
    report = {}
    for t, b in before.items():
        if t.startswith("_"):
            continue
        a = after.get(t)
        if a is None:
            report[t] = {"before": len(b["rows"]), "after": None, "missing_table": True}
            continue
        idx = [a["columns"].index(c) for c in b["columns"]]
        after_rows = {tuple(r[i] for i in idx) for r in a["rows"]}
        lost = [r for r in b["rows"] if tuple(r) not in after_rows]
        owner = None
        if "owner_user_id" in b["columns"]:
            oi = b["columns"].index("owner_user_id")
            owner = sorted({r[oi] for r in a["rows"]}) == sorted({r[oi] for r in b["rows"]}) if a["rows"] else True
        report[t] = {"before": len(b["rows"]), "after": len(a["rows"]), "changed_or_lost": len(lost),
                     "new_columns": [c for c in a["columns"] if c not in b["columns"]], "owners_same": owner}
    report["_new_tables"] = sorted(t for t in after if not t.startswith("_") and t not in before)
    return report


# ── documents ─────────────────────────────────────────────────────────────

def flatten(v, path="") -> dict:
    """{path: leaf}. A list of objects that all have an "id" is keyed by id (order is kept as its own
    path), so an edit shows as the fields it changed, not as a shifted list."""
    out = {}
    if isinstance(v, dict):
        if not v:
            out[path] = {}
        for k in sorted(v):
            out.update(flatten(v[k], f"{path}.{k}" if path else k))
    elif isinstance(v, list):
        if v and all(isinstance(x, dict) and "id" in x for x in v):
            out[f"{path}#order"] = [x["id"] for x in v]
            for x in v:
                out.update(flatten({k: y for k, y in x.items()}, f"{path}[{x['id']}]"))
        else:
            out[path] = json.loads(json.dumps(v))
    else:
        out[path] = v
    return out


def doc_diff(a, b) -> dict:
    fa, fb = flatten(a), flatten(b)
    return {"removed": sorted(set(fa) - set(fb)), "added": sorted(set(fb) - set(fa)),
            "changed": sorted(k for k in set(fa) & set(fb) if fa[k] != fb[k])}


# ── today's server ────────────────────────────────────────────────────────

class Api:
    def __init__(self, base: str):
        self.base, self.s, self.token = base, requests.Session(), None

    def sign_in(self, username: str, password: str):
        html = self.s.get(self.base + "/login", timeout=30).text
        t = re.search(r'name="csrf[-_]token"\s+(?:content|value)="([^"]+)"', html).group(1)
        r = self.s.post(self.base + "/login", headers={"Origin": self.base}, allow_redirects=False, timeout=30,
                        data={"csrf_token": t, "identifier": username, "password": password})
        if r.status_code != 302:
            raise RuntimeError(f"sign-in as {username} failed: {r.status_code}")
        self.token = self.s.get(self.base + "/api/v2/csrf", timeout=30).json()["token"]
        return self

    def sign_up(self, username: str, password: str = "secret123"):
        html = self.s.get(self.base + "/register", timeout=30).text
        t = re.search(r'name="csrf[-_]token"\s+(?:content|value)="([^"]+)"', html).group(1)
        self.s.post(self.base + "/register", headers={"Origin": self.base}, timeout=30, data={
            "csrf_token": t, "username": username, "email": f"{username}@example.test",
            "password": password, "confirm": password}).raise_for_status()
        return self.sign_in(username, password)

    def raw(self, method, path, **kw):
        return self.s.request(method, self.base + "/api/v2" + path, timeout=kw.pop("timeout", 120),
                              headers={"Origin": self.base, "X-CSRFToken": self.token or "", **kw.pop("headers", {})},
                              **kw)

    def call(self, method, path, expect=(200,), **kw):
        r = self.raw(method, path, **kw)
        if r.status_code not in expect:
            raise AssertionError(f"{method} {path} -> {r.status_code}: {r.text[:800]}")
        return r.json() if r.headers.get("content-type", "").startswith("application/json") else r

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, **kw):
        return self.call("POST", path, **kw)

    def put(self, path, **kw):
        return self.call("PUT", path, **kw)

    def job(self, jid):
        return self.get(f"/jobs/{jid}")["job"]

    def wait_job(self, jid, timeout=600, until=("completed", "failed", "cancelled", "interrupted")):
        t0 = time.time()
        while time.time() - t0 < timeout:
            j = self.job(jid)
            if j["status"] in until:
                return j
            time.sleep(0.25)
        raise AssertionError(f"job {jid} still {j['status']} after {timeout} s")

    def wait_idle(self, timeout=600):
        t0 = time.time()
        while time.time() - t0 < timeout:
            jobs = self.get("/jobs")["jobs"]
            if all(j["status"] in ("completed", "failed", "cancelled", "interrupted") for j in jobs):
                return jobs
            time.sleep(0.3)
        raise AssertionError("jobs still running")

    def download(self, mid) -> bytes:
        r = self.raw("GET", f"/media/{mid}/file")
        assert r.status_code == 200, (r.status_code, r.text[:300])
        return r.content


def kill_tree(proc) -> None:
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        proc.kill()
    proc.wait(30)


class TodayServer:
    """Today's web_server.py (this checkout, this venv) on `root`/data and `root`/users.db."""

    def __init__(self, root: Path, port: int, extra_env: Optional[dict] = None):
        self.root, self.port = Path(root), port
        self.base = f"http://127.0.0.1:{port}"
        self.proc = None
        self.extra_env = extra_env or {}
        self.log_path = self.root / f"server-{port}.log"
        self.starts = 0

    def env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIKINZ_")}
        env.update({"AIKINZ_PORT": str(self.port), "AIKINZ_DATA_DIR": str(self.root / "data"),
                    "AIKINZ_USERS_DB": str(self.root / "users.db"), "AIKINZ_UPLOAD_DIR": str(self.root / "uploads"),
                    "AIKINZ_OUTPUT_DIR": str(self.root / "output"), "AIKINZ_GEN_DIR": str(self.root / "gen"),
                    "AIKINZ_SECRET_KEY": "s8-today-" + "x" * 40, "PYTHONIOENCODING": "utf-8", **self.extra_env})
        return env

    def start(self, timeout=90):
        try:                                       # never talk to a server some other run left on this port
            requests.get(self.base + "/login", timeout=1)
            raise RuntimeError(f"port {self.port} already answers: a server from another run is still running")
        except requests.RequestException:
            pass
        self.starts += 1
        log = open(self.log_path, "a", encoding="utf-8")
        log.write(f"\n=== start {self.starts} {time.strftime('%H:%M:%S')}\n")
        log.flush()
        self.proc = subprocess.Popen([sys.executable, str(ROOT / "web_server.py")], cwd=str(ROOT), env=self.env(),
                                     stdout=log, stderr=subprocess.STDOUT)
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.proc.poll() is not None:
                raise RuntimeError(f"today's server exited with {self.proc.returncode}: {self.log_tail()}")
            try:
                if requests.get(self.base + "/login", timeout=2).status_code == 200:
                    return self
            except requests.RequestException:
                pass
            time.sleep(0.3)
        raise RuntimeError("today's server did not start: " + self.log_tail())

    def kill(self):
        """Ends the server at once: no shutdown code runs. The venv's python.exe is a launcher with the real
        interpreter as a child process, so on Windows the whole process tree is terminated
        (taskkill /T /F = TerminateProcess); Popen.kill() alone would end the launcher and leave the
        server running."""
        kill_tree(self.proc)
        self.proc = None
        t0 = time.time()
        while time.time() - t0 < 15:               # the port is free again
            try:
                requests.get(self.base + "/login", timeout=0.5)
                time.sleep(0.2)
            except requests.RequestException:
                return

    stop = kill

    def log_tail(self, n=3000) -> str:
        try:
            return self.log_path.read_text(encoding="utf-8", errors="replace")[-n:]
        except OSError:
            return ""


# ── §10.2, video column, for an mp4_h264 export ───────────────────────────

def mp4_integrity(out: Path, frames: int, duration_us: int, width: int, height: int, fps=(30, 1)) -> dict:
    import renderlib as rl
    ss = rl.streams(out)
    kinds = [s["kind"] for s in ss]
    v = [s for s in ss if s["kind"] == "video"]
    a = [s for s in ss if s["kind"] == "audio"]
    rc, msg = rl.full_decode(out)
    pk = rl.packets(out)
    vi, ai = v[0]["index"], a[0]["index"]
    v0, v1 = rl.stream_span_s(pk[vi])
    a_pts0 = min(p[1] for p in pk[ai]["packets"])
    priming_s = float(max(0, -a_pts0) * pk[ai]["tb"])
    n_samples, rate, ch = rl.decoded_samples(out)
    want = Fraction(duration_us * rate, 1_000_000)
    frame_s = fps[1] / fps[0]
    atoms = rl.top_atoms(out)
    n_dec = len(rl.read_gray(out, 64, 36))
    checks = {
        "streams": kinds.count("video") == 1 and kinds.count("audio") == 1 and len(kinds) == 2,
        "full_decode": rc == 0 and msg == "",
        "frame_count": n_dec == frames and len(pk[vi]["packets"]) == frames,
        "sample_count": abs(n_samples - want) <= 1024,
        "stream_durations": abs((v1 - v0) - n_samples / rate) <= frame_s + priming_s,
        "size_and_rate": (v[0]["width"], v[0]["height"]) == (width, height)
        and abs(len(pk[vi]["packets"]) / (v1 - v0) - fps[0] / fps[1]) < 0.01 and rate == 48000 and ch == 2,
        "codec": v[0]["codec"] == "h264" and a[0]["codec"] == "aac",
        "container_layout": atoms.index("moov") < atoms.index("mdat"),
    }
    return {"checks": checks, "frames_decoded": n_dec, "packets": len(pk[vi]["packets"]), "samples": n_samples,
            "expected_samples": float(want), "decode_output": msg, "streams": [s["line"] for s in ss]}


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()
