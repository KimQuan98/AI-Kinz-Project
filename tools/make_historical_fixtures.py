"""
M8 S8: build the historical project fixtures (PHASE3_M8_PLAN.md §7.2).

For each accepted milestone (M3 7f551b1, M5 d035a5b, M6 16fd1ea, M7 96352a0) this tool:

  1. adds a temporary git worktree at that commit, outside the repository;
  2. creates a throwaway venv outside the repository with the same Python (3.12) and installs that
     commit's own requirements.txt (exact pins only; no ASR lock, no requirements-ai.txt);
  3. does not build the frontend: no milestone's server needs the build to start, and the fixtures are
     written through the API only;
  4. starts that commit's own web_server.py on its own port with its own throwaway data folder;
  5. records the environment (pip freeze, Python, FFmpeg, commit);
  6. through that version's own API: registers a user, creates a project, uploads generated media, and
     saves a sequence that uses the features of that milestone, leaving several revisions
     (M3: links, transitions, a marker; M5: + an applied cut plan; M6: + captions, a loop, ducking;
     M7: + a look, a position and a render);
  7. stops the server, checkpoints the SQLite WAL (stdlib sqlite3 of the throwaway venv; no row is
     changed) and copies the data folder and the user database into tests/fixtures/historical/<name>/.

Today's application code never writes a fixture. Today's checkout supplies only this driver and the
generated input media (frame-numbered pattern clips, tones). A milestone whose environment or fixture
cannot be produced is recorded as unproven (fixture_status.json) and is never replaced by another
milestone's fixture.

Usage:  .venv\\Scripts\\python tools\\make_historical_fixtures.py [--only m3,m5,m6,m7] [--keep]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import renderlib  # noqa: E402  (generated input media only: frame-numbered pattern frames)

OUT = ROOT / "tests" / "fixtures" / "historical"
S = 1_000_000
FPS = 30
W, H = 640, 360
PASSWORD = "secret123"

MILESTONES = {
    "m3": {"commit": "7f551b1", "port": 5093,
           "why": "The M3 closeout, accepted in review together with 8dcc178"},
    "m5": {"commit": "d035a5b", "port": 5094,
           "why": "The last of the accepted M5 follow-ups"},
    "m6": {"commit": "16fd1ea", "port": 5095, "why": "The formally accepted M6 baseline"},
    "m7": {"commit": "96352a0", "port": 5096, "why": "The formally accepted M7 HEAD"},
}
ORDER = ("m3", "m5", "m6", "m7")


def fr(n: int) -> int:
    """The start time of frame n at 30 fps, in µs (timebase.time_of for 30/1)."""
    return n * S // FPS


# ── generated input media ─────────────────────────────────────────────────

def tone(seconds: float, hz: float, sr: int = 48000, amp: float = 0.3, silent=()):
    t = np.arange(int(seconds * sr)) / sr
    x = amp * np.sin(2 * np.pi * hz * t)
    for a, b in silent:
        x[int(a * sr):int(b * sr)] = 0.0
    return np.stack([x, x], 1).astype(np.float32)


def make_inputs(d: Path) -> dict:
    """A: 6 s, pattern id 1, 1 kHz tone with digital silence 2–4 s (the cut plan's pause).
    B: 4 s, pattern id 2, 440 Hz tone. music.wav: 2 s, 330 Hz (looped on A2 from M6)."""
    d.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, sid, secs, hz, silent, colour in (("A.mp4", 1, 6, 1000, ((2.0, 4.0),), (40, 40, 40)),
                                                ("B.mp4", 2, 4, 440, (), (30, 60, 90))):
        wav = d / (name + ".wav")
        renderlib.write_wav(wav, tone(secs, hz, silent=silent))
        renderlib.encode_frames(d / name, (renderlib.pattern_frame(i, sid, colour=colour)
                                           for i in range(secs * FPS)),
                                renderlib.PW, renderlib.PH, f"{FPS}/1", audio=wav)
        wav.unlink()
        out[name] = d / name
    renderlib.write_wav(d / "music.wav", tone(2, 330, amp=0.2))
    out["music.wav"] = d / "music.wav"
    return out


# ── environment ───────────────────────────────────────────────────────────

def run(args, **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(args, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(map(str, args))[:200]} failed ({r.returncode}):\n"
                           f"{(r.stdout or '')[-2000:]}\n{(r.stderr or '')[-3000:]}")
    return r


def base_python() -> Path:
    """The interpreter the project's venv was made from (the same Python 3.12 for every milestone)."""
    exe = Path(sys.base_prefix) / ("python.exe" if os.name == "nt" else "bin/python3")
    if not exe.exists():
        raise RuntimeError(f"base Python not found at {exe}")
    return exe


def build_env(name: str, commit: str, work: Path, log) -> dict:
    src, venv = work / "src", work / "venv"
    run(["git", "-C", str(ROOT), "worktree", "add", "--detach", str(src), commit])
    full = run(["git", "-C", str(src), "rev-parse", "HEAD"]).stdout.strip()
    req = (src / "requirements.txt").read_text(encoding="utf-8")
    pins = [ln.strip() for ln in req.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    unpinned = [p for p in pins if not re.match(r"^[A-Za-z0-9_.\-\[\]]+==[^=<>~!*]+$", p)]
    if unpinned:
        raise RuntimeError(f"requirements.txt at {commit} has unpinned lines: {unpinned}")
    log(f"[{name}] venv from {base_python()}")
    run([str(base_python()), "-m", "venv", str(venv)])
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    t0 = time.time()
    log(f"[{name}] pip install -r requirements.txt ({len(pins)} pins) ...")
    run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
         "-r", str(src / "requirements.txt")], timeout=3600)
    log(f"[{name}] installed in {time.time() - t0:.0f} s")
    freeze = run([str(py), "-m", "pip", "freeze", "--all"]).stdout.splitlines()
    pyver = run([str(py), "-c", "import sys; print(sys.version)"]).stdout.strip()
    ff = run([str(py), "-c", "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"]).stdout.strip()
    ffver = run([ff, "-hide_banner", "-version"]).stdout.splitlines()[0]
    return {"commit": full, "python": pyver, "platform": platform.platform(), "ffmpeg": ffver,
            "requirements_txt": pins, "pip_freeze": freeze, "frontend_built": False,
            "py": str(py), "src": str(src)}


# ── that version's API ────────────────────────────────────────────────────

class Api:
    def __init__(self, base: str):
        self.base, self.s, self.token = base, requests.Session(), None

    def _h(self):
        return {"Origin": self.base, "X-CSRFToken": self.token or ""}

    def form_token(self, path):
        html = self.s.get(self.base + path, timeout=30).text
        m = re.search(r'name="csrf[-_]token"\s+(?:content|value)="([^"]+)"', html)
        if not m:
            raise RuntimeError(f"no CSRF token on {path}")
        return m.group(1)

    def sign_up(self, name):
        t = self.form_token("/register")
        r = self.s.post(self.base + "/register", headers={"Origin": self.base}, timeout=30, data={
            "csrf_token": t, "username": name, "email": f"{name}@example.test",
            "password": PASSWORD, "confirm": PASSWORD})
        r.raise_for_status()
        t = self.form_token("/login")
        r = self.s.post(self.base + "/login", headers={"Origin": self.base}, allow_redirects=False, timeout=30,
                        data={"csrf_token": t, "identifier": name, "password": PASSWORD})
        if r.status_code != 302:
            raise RuntimeError(f"login failed: {r.status_code}")
        self.token = self.s.get(self.base + "/api/v2/csrf", timeout=30).json()["token"]

    def call(self, method, path, expect=(200,), **kw):
        r = self.s.request(method, self.base + "/api/v2" + path, headers=self._h(), timeout=120, **kw)
        if r.status_code not in expect:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:600]}")
        return r.json() if r.content else {}

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, **kw):
        return self.call("POST", path, **kw)

    def put(self, path, **kw):
        return self.call("PUT", path, **kw)

    def wait_jobs(self, timeout=900):
        t0 = time.time()
        while time.time() - t0 < timeout:
            jobs = self.get("/jobs")["jobs"]
            busy = [j for j in jobs if j["status"] not in ("completed", "failed", "cancelled", "interrupted")]
            if not busy:
                bad = [j for j in jobs if j["status"] != "completed"]
                if bad:
                    raise RuntimeError(f"jobs did not complete: {[(j['type'], j['status']) for j in bad]}")
                return jobs
            time.sleep(0.5)
        raise RuntimeError("jobs still running after the timeout")


def wait_up(base, proc, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            raise RuntimeError(f"the server exited with {proc.returncode}")
        try:
            if requests.get(base + "/login", timeout=2).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.5)
    raise RuntimeError("the server did not start")


# ── the sequence each milestone saves ─────────────────────────────────────

def tracks_of(doc):
    return {t["id"]: t for t in doc["tracks"]}


def build_sequence(name: str, api: Api, media: dict, log) -> dict:
    """Saves the milestone's sequence through its own API; returns what was done (for the manifest)."""
    level = ORDER.index(name)
    steps = []
    p = api.post("/projects", json={"name": f"Historical {name.upper()}", "kind": "video"},
                 expect=(200, 201))["project"]
    pid = p["id"]
    mids = {}
    for fn in (("A.mp4", "B.mp4", "music.wav") if level >= 2 else ("A.mp4", "B.mp4")):
        with open(media[fn], "rb") as fh:
            mids[fn] = api.post(f"/projects/{pid}/media", files={"file": (fn, fh)}, expect=(201,))["media"]["id"]
    api.wait_jobs()                                         # that version's own prepare (proxy, filmstrip, waveform)
    s = api.post(f"/projects/{pid}/sequences", json={
        "name": f"Historical {name.upper()}",
        "settings": {"width": W, "height": H, "fps": {"num": FPS, "den": 1}}}, expect=(200, 201))
    sid, doc, rev = s["sequence"]["id"], s["timeline"], s["sequence"]["revision"]
    steps.append({"revision": rev, "reason": "created", "what": "new sequence 640x360 at 30 fps"})

    def save(d, reason, what, label=None):
        nonlocal doc, rev
        body = {"base_revision": rev, "timeline": d, "reason": reason}
        if label:
            body["label"] = label
        r = api.put(f"/sequences/{sid}/timeline", json=body)
        doc, rev = r["timeline"], r["revision"]
        steps.append({"revision": rev, "reason": reason, "what": what})
        log(f"[{name}] revision {rev}: {what}")

    A, B = mids["A.mp4"], mids["B.mp4"]
    # 1. A on V1 and A1, linked
    d = json.loads(json.dumps(doc))
    t = tracks_of(d)
    t["t_v1"]["items"] = [{"id": "c_va", "media_id": A, "link": "l_a", "start_us": 0, "in_us": 0, "out_us": 6 * S}]
    t["t_a1"]["items"] = [{"id": "c_aa", "media_id": A, "link": "l_a", "start_us": 0, "in_us": 0, "out_us": 6 * S}]
    save(d, "manual", "A on V1 and A1 (linked l_a)")

    if level >= 1:                                          # M5: an applied cut plan
        for m in (A, B):
            api.post(f"/media/{m}/video-analyze", expect=(200, 202))
        api.wait_jobs()
        r = api.post(f"/sequences/{sid}/plans", json={"goal": "remove_silences", "params": {"min_pause_s": 1.0},
                                                      "base_revision": rev}, expect=(200, 202))
        api.wait_jobs()
        plan = api.get(f"/sequences/{sid}/plans")["plans"][0]
        ops = [o["id"] for o in plan["plan"]["ops"]]
        if not ops:
            raise RuntimeError("the cut plan proposed nothing")
        r = api.post(f"/plans/{plan['id']}/apply", json={"enabled": ops, "base_revision": rev, "confirm": True})
        doc, rev = r["sequence"]["timeline"], r["revision"]
        steps.append({"revision": rev, "reason": "plan", "what": f"applied cut plan remove_silences ({len(ops)} ops)",
                      "plan_id": plan["id"]})
        log(f"[{name}] revision {rev}: applied cut plan ({len(ops)} ops)")

    # 2. B after A, linked, with a 10-frame dissolve and an audio crossfade; a marker
    d = json.loads(json.dumps(doc))
    t = tracks_of(d)
    end = max(it["start_us"] + it["out_us"] - it["in_us"] for it in t["t_v1"]["items"])
    t["t_v1"]["items"].append({"id": "c_vb", "media_id": B, "link": "l_b", "start_us": end, "in_us": 0,
                               "out_us": 4 * S, "transition_in": {"type": "dissolve", "duration_us": fr(10)}})
    t["t_a1"]["items"].append({"id": "c_ab", "media_id": B, "link": "l_b", "start_us": end, "in_us": 0,
                               "out_us": 4 * S, "transition_in": {"type": "crossfade", "duration_us": fr(10)}})
    d["markers"] = [{"id": "m_1", "at_us": S, "label": "Historical marker"}]
    save(d, "manual", "B after A (linked l_b), dissolve + crossfade 10 frames, marker m_1")

    # 3. a trim (autosave): B ends 0.5 s earlier, on both linked clips
    d = json.loads(json.dumps(doc))
    for tid, cid in (("t_v1", "c_vb"), ("t_a1", "c_ab")):
        for it in tracks_of(d)[tid]["items"]:
            if it["id"] == cid:
                it["out_us"] = int(3.5 * S)
    save(d, "autosave", "trim: B out 3.5 s")

    if level >= 2:                                          # M6: captions, a loop, ducking
        d = json.loads(json.dumps(doc))
        t = tracks_of(d)
        dur = max(it["start_us"] + it["out_us"] - it["in_us"] for it in t["t_v1"]["items"])
        c = t["t_c1"]
        c["style"] = {**c.get("style", {}), "font": "Poppins", "size": 40, "pos": {"x": 0.5, "y": 0.85, "anchor": 2}}
        c["cues"] = [{"id": "q_1", "start_us": fr(15), "end_us": fr(60), "text": "Historical caption one",
                      "pos": {"x": 0.5, "y": 0.2}},
                     {"id": "q_2", "start_us": fr(75), "end_us": fr(120), "text": "Caption two"}]
        a2 = t["t_a2"]
        a2["duck"] = {"under": "dialogue", "amount_db": 12.0, "attack_ms": 20, "release_ms": 400}
        a2["items"] = [{"id": "c_m", "media_id": mids["music.wav"], "start_us": 0, "in_us": 0, "out_us": 2 * S,
                        "gain_db": -6.0, "loop": {"length_us": dur, "phase_us": 0}}]
        save(d, "manual", "captions q_1 (cue pos) and q_2, track style Poppins 40 + style.pos; music loop on A2 "
                          "ducked under dialogue")
        api.get(f"/sequences/{sid}/duck-envelope?revision={rev}")

    renders = []
    if level >= 3:                                          # M7: a look, a position, a render
        d = json.loads(json.dumps(doc))
        for it in tracks_of(d)["t_v1"]["items"]:
            if it["id"] == "c_vb":
                it["effects"] = [{"op": "look", "params": {"preset": "warm"}}]
            elif it is tracks_of(d)["t_v1"]["items"][0]:
                it["transform"] = {"scale": 0.8, "x": 0.1, "y": 0.0, "rotate": 0}
        save(d, "manual", "look warm on B; first V1 clip scale 0.8, x 0.1")
        r = api.post(f"/sequences/{sid}/render", json={"revision": rev, "settings": {
            "format": "mp4_h264", "quality": "standard", "captions": "burn"}}, expect=(202,))
        api.wait_jobs(timeout=1800)
        hist = api.get(f"/sequences/{sid}/renders")["renders"]
        renders = [{"job_id": h["job"]["id"], "revision": h.get("revision"), "status": h["job"]["status"],
                    "output_media_id": (h.get("output") or {}).get("media_id"),
                    "output_filename": (h.get("output") or {}).get("filename")} for h in hist]
        log(f"[{name}] rendered revision {rev}: {renders}")
        steps.append({"revision": rev, "reason": "render", "what": "render mp4_h264 standard, captions burn",
                      "job_id": r["job_id"]})

    revs = api.get(f"/sequences/{sid}/revisions")["revisions"]
    final = api.get(f"/sequences/{sid}")
    return {"project_id": pid, "sequence_id": sid, "media": mids, "revision": rev, "steps": steps,
            "revisions": [{k: x.get(k) for k in ("revision", "reason", "label", "pinned", "duration_us")}
                          for x in revs],
            "timeline": final["timeline"], "renders": renders,
            "render_history": api.get(f"/sequences/{sid}/renders")["renders"] if level >= 3 else None}


def kill_tree(proc) -> None:
    """The venv's python.exe is a launcher with the server as a child process: end the whole tree."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        proc.kill()
    proc.wait(30)


# ── copy out ──────────────────────────────────────────────────────────────

def checkpoint(py: str, db: Path):
    """Fold the WAL into the database with the throwaway venv's stdlib sqlite3 (no row changes)."""
    run([py, "-c", "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); "
                   "print(c.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()); "
                   "print(c.execute('PRAGMA integrity_check').fetchone()[0]); c.close()", str(db)])


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def copy_out(name: str, work: Path, py: str) -> Path:
    data, dest = work / "data", OUT / name
    for db in (data / "studio.db", work / "users.db"):
        checkpoint(py, db)
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "data").mkdir(parents=True)
    # The database and the media folder (§7.2), nothing else: no secret, tmp, logs, lock, model manifest or
    # render cache. Without the cache, today's render of an M7 revision is made again, not reused.
    shutil.copy2(data / "studio.db", dest / "data" / "studio.db")
    shutil.copytree(data / "media", dest / "data" / "media")
    shutil.copy2(work / "users.db", dest / "users.db")
    return dest


def produce(name: str, keep: bool, log) -> dict:
    cfg = MILESTONES[name]
    work = Path(tempfile.gettempdir()) / "aikinz_hist" / name
    if work.exists():
        subprocess.run(["git", "-C", str(ROOT), "worktree", "remove", "--force", str(work / "src")],
                       capture_output=True)
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    server = logf = None
    try:
        env_rec = build_env(name, cfg["commit"], work, log)
        media = make_inputs(work / "inputs")
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("AIKINZ_") and k not in ("PYTHONPATH", "VIRTUAL_ENV")}
        env.update({"AIKINZ_PORT": str(cfg["port"]), "AIKINZ_DATA_DIR": str(work / "data"),
                    "AIKINZ_USERS_DB": str(work / "users.db"), "AIKINZ_UPLOAD_DIR": str(work / "uploads"),
                    "AIKINZ_OUTPUT_DIR": str(work / "output"), "AIKINZ_GEN_DIR": str(work / "gen"),
                    "AIKINZ_SECRET_KEY": "historical-fixture-" + "x" * 40, "PYTHONIOENCODING": "utf-8"})
        base = f"http://127.0.0.1:{cfg['port']}"
        logf = open(work / "server.log", "w", encoding="utf-8")
        server = subprocess.Popen([env_rec["py"], "web_server.py"], cwd=env_rec["src"], env=env,
                                  stdout=logf, stderr=subprocess.STDOUT)
        wait_up(base, server)
        api = Api(base)
        user = f"hist_{name}"
        api.sign_up(user)
        result = build_sequence(name, api, media, log)
        kill_tree(server)                                  # the venv launcher and the server under it
        server = None
        time.sleep(1)
        dest = copy_out(name, work, env_rec["py"])
        files = sorted(p for p in dest.rglob("*") if p.is_file() and p.name != "manifest.json")
        manifest = {
            "milestone": name.upper(), "commit": env_rec["commit"], "why": cfg["why"],
            "generated_by": "tools/make_historical_fixtures.py",
            "generator_commit": run(["git", "-C", str(ROOT), "rev-parse", "HEAD"]).stdout.strip(),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "user": {"username": user, "password": PASSWORD},
            "environment": {k: v for k, v in env_rec.items() if k not in ("py", "src")},
            **result,
            "files": {p.relative_to(dest).as_posix(): {"bytes": p.stat().st_size, "sha256": sha256(p)}
                      for p in files},
        }
        (dest / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8",
                                            newline="\n")
        log(f"[{name}] fixture written: {dest} ({sum(p.stat().st_size for p in files) / 1e6:.2f} MB)")
        return {"status": "produced", "commit": env_rec["commit"]}
    except Exception as exc:                               # recorded as unproven; never substituted
        log(f"[{name}] UNPROVEN: {exc}")
        return {"status": "unproven", "commit": cfg["commit"], "error": str(exc)[-4000:]}
    finally:
        if server is not None:
            kill_tree(server)
        if logf is not None:
            logf.close()
        if not keep:
            subprocess.run(["git", "-C", str(ROOT), "worktree", "remove", "--force", str(work / "src")],
                           capture_output=True)
            shutil.rmtree(work, ignore_errors=True)
            subprocess.run(["git", "-C", str(ROOT), "worktree", "prune"], capture_output=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=",".join(ORDER))
    ap.add_argument("--keep", action="store_true", help="keep the worktrees, venvs and data folders")
    a = ap.parse_args()
    names = [n.strip() for n in a.only.split(",") if n.strip()]
    for n in names:
        if n not in MILESTONES:
            ap.error(f"unknown milestone {n}")
    OUT.mkdir(parents=True, exist_ok=True)
    status_path = OUT / "fixture_status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}

    def log(msg):
        print(time.strftime("%H:%M:%S"), msg, flush=True)

    for n in names:
        status[n] = {**produce(n, a.keep, log), "why": MILESTONES[n]["why"]}
        status_path.write_text(json.dumps(status, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
    print(json.dumps(status, indent=1))
    return 0 if all(status[n]["status"] == "produced" for n in names) else 1


if __name__ == "__main__":
    sys.exit(main())
