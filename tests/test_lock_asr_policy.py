"""
The 14-day policy of tools/lock_asr.py (PHASE3_M8_PLAN.md §12 step 2, tests 1-9).

No network. Each test builds a throwaway git repository in tmp_path holding a
committed lock and report, points the tool at it, and drives the tool through
its command line (`main()`), with only these replaced:

  * the resolver            -> a fixed closure (what pip would select)
  * the installed set       -> a fixed `pip freeze`
  * PyPI's JSON API         -> fake upload times per (name, version, sha256)
  * "today"                 -> a fixed UTC date

The baseline must come from the repository's committed HEAD, so a local edit,
an installed package or a future cutoff cannot make a young artifact look old.
"""
import contextlib
import datetime as dt
import importlib.util
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

REAL_ROOT = Path(__file__).resolve().parents[1]
LOCK_REL = "requirements-asr.lock.txt"
REPORT_REL = "tests/fixtures/asr_lock_report.json"
LEGACY_COMMIT = "96352a0829480ffead3aff02734e92a660853cda"
LEGACY_BLOB = "16b5c19c0396770fb47d7af66f7e751bf096b08b"

CUTOFF = dt.datetime(2026, 6, 15, tzinfo=dt.timezone.utc)
TODAY = dt.date(2026, 6, 20)
OLD = dt.datetime(2026, 5, 1, 12, 0, tzinfo=dt.timezone.utc)      # 45 days before the cutoff
YOUNG = dt.datetime(2026, 6, 12, 12, 0, tzinfo=dt.timezone.utc)   # 3 days before the cutoff
ROOTS = ("pkg-a==1.0", "pkg-b==2.0")


def load_tool():
    spec = importlib.util.spec_from_file_location("lock_asr_under_test", REAL_ROOT / "tools" / "lock_asr.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def art(name, version, tag):
    return {"name": name, "version": version, "filename": f"{name.replace('-', '_')}-{version}-{tag}-py3-none-any.whl",
            "sha256": (tag * 64)[:64]}


A1 = art("pkg-a", "1.0", "a")          # baseline pkg-a
A1_NEW_WHEEL = art("pkg-a", "1.0", "b")  # same version, another wheel and hash
B2 = art("pkg-b", "2.0", "c")          # baseline pkg-b
B3 = art("pkg-b", "3.0", "d")          # pkg-b moved to 3.0


def canon(name):
    return name.lower().replace("_", "-").replace(".", "-")


def git(repo, *args, check=True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError(f"git {args}: {r.stderr}")
    return r.stdout.strip()


class World:
    """A throwaway repository plus the tool pointed at it."""

    def __init__(self, tmp_path, monkeypatch):
        self.repo = tmp_path / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        for k, v in (("user.name", "lock test"), ("user.email", "lock-test@example.invalid"),
                     ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
            git(self.repo, "config", k, v)
        (self.repo / "tests" / "fixtures").mkdir(parents=True)
        self.mp = monkeypatch
        self.tool = load_tool()
        self.closure = []          # what the fake resolver selects
        self.installed = {}        # fake pip freeze: canonical name -> version
        self.uploads = {}          # (name, version, sha256) -> datetime
        t = self.tool
        monkeypatch.setattr(t, "ROOT", self.repo)
        monkeypatch.setattr(t, "LOCK", self.repo / LOCK_REL)
        monkeypatch.setattr(t, "REPORT", self.repo / REPORT_REL)
        monkeypatch.setattr(t, "ROOTS", ROOTS)
        monkeypatch.setattr(t, "RELEASE_CUTOFF", CUTOFF)
        monkeypatch.setattr(t, "AGE_EXCEPTIONS", (), raising=False)
        monkeypatch.setattr(t, "utc_today", lambda: TODAY, raising=False)
        monkeypatch.setattr(t, "resolve", lambda *a, **k: [dict(r) for r in self.closure])
        monkeypatch.setattr(t, "installed", lambda *a, **k: dict(self.installed))
        monkeypatch.setattr(t.urllib.request, "urlopen", self._urlopen)

    # -- fakes ---------------------------------------------------------------
    def _urlopen(self, req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        parts = url.split("/pypi/", 1)[1].split("/")
        name, version = parts[0], parts[1]
        files = [{"digests": {"sha256": sha}, "filename": "x.whl",
                  "upload_time_iso_8601": when.strftime("%Y-%m-%dT%H:%M:%S.000000Z")}
                 for (n, v, sha), when in self.uploads.items() if canon(n) == canon(name) and v == version]
        return io.BytesIO(json.dumps({"urls": files}).encode())

    def upload(self, a, when):
        self.uploads[(a["name"], a["version"], a["sha256"])] = when

    # -- repository ----------------------------------------------------------
    def write(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)

    def read(self, rel):
        return (self.repo / rel).read_bytes()

    def commit(self, msg, *paths):
        git(self.repo, "add", *(paths or ["-A"]))
        git(self.repo, "commit", "-q", "--allow-empty", "-m", msg)
        return git(self.repo, "rev-parse", "HEAD")

    def baseline(self, closure, extra=None):
        """Commit a baseline lock + report (an initial commit B1)."""
        rows = [dict(r, new=False, uploaded=OLD.date().isoformat()) for r in closure]
        report = {"roots": list(ROOTS), "release_cutoff": CUTOFF.date().isoformat(),
                  "platform": "win_amd64 cp312", "closure": rows}
        report.update(extra or {})
        self.write(LOCK_REL, self.tool.render([dict(r) for r in closure]))
        self.write(REPORT_REL, json.dumps(report, indent=1) + "\n")
        for r in closure:
            self.installed[r["name"]] = r["version"]
            self.upload(r, OLD)
        return self.commit("baseline", LOCK_REL, REPORT_REL)

    def report(self):
        return json.loads(self.read(REPORT_REL))

    def head(self):
        return git(self.repo, "rev-parse", "HEAD")

    # -- the tool ------------------------------------------------------------
    def run(self, *args):
        """(exit code, message): 0 when the tool succeeded."""
        self.mp.setattr(sys, "argv", ["lock_asr.py", *args])
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                rc = self.tool.main()
        except SystemExit as e:
            rc = e.code
        if rc is None:
            rc = 0
        msg = rc if isinstance(rc, str) else out.getvalue()
        return (0 if rc == 0 else 1), str(msg) + out.getvalue()

    def generate_ok(self):
        rc, msg = self.run()
        assert rc == 0, msg

    def check(self):
        return self.run("--check")


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


# 1 -------------------------------------------------------------------------
def test_1_a_local_edit_cannot_reset_the_baseline(world):
    world.baseline([A1, B2])
    committed = world.read(REPORT_REL)
    # The working-copy report is edited so the young pkg-b 3.0 looks locked already,
    # and (as an attacker would) pkg-b 3.0 is installed first.
    rep = world.report()
    rep["closure"][1] = dict(B3, new=False, uploaded=OLD.date().isoformat())
    world.write(REPORT_REL, json.dumps(rep, indent=1) + "\n")
    world.installed["pkg-b"] = "3.0"
    world.closure = [A1, B3]
    world.upload(B3, YOUNG)
    before_lock = world.read(LOCK_REL)
    rc, msg = world.run()
    assert rc != 0, "the tool ran with a working-copy report that differs from HEAD"
    assert "HEAD" in msg, msg
    assert world.read(LOCK_REL) == before_lock
    # The baseline, read directly, is HEAD's content, not the edit.
    assert world.tool.baseline_report() == json.loads(committed)


# 2 -------------------------------------------------------------------------
def test_2_same_version_new_wheel_is_a_new_artifact(world):
    world.baseline([A1, B2])
    world.closure = [A1_NEW_WHEEL, B2]          # pkg-a 1.0 again, but file B / hash B
    world.upload(A1_NEW_WHEEL, YOUNG)
    rc, msg = world.run()
    assert rc != 0, "a young wheel of an unchanged version was accepted"
    assert "pkg-a" in msg, msg
    assert world.report()["closure"][0]["sha256"] == A1["sha256"]   # nothing written


# 3 -------------------------------------------------------------------------
def test_3_installing_first_does_not_bypass(world):
    world.baseline([A1, B2])
    world.installed["pkg-b"] = "3.0"            # the young version is already installed
    world.closure = [A1, B3]
    world.upload(B3, YOUNG)
    rc, msg = world.run()
    assert rc != 0, "a young version installed first was treated as already locked"
    assert "pkg-b" in msg, msg


# 4 -------------------------------------------------------------------------
def test_4_a_future_cutoff_is_refused(world):
    world.baseline([A1, B2])
    world.mp.setattr(world.tool, "utc_today", lambda: CUTOFF.date() - dt.timedelta(days=1), raising=False)
    world.closure = [A1, B3]
    world.upload(B3, OLD)
    rc, msg = world.run()
    assert rc != 0, "a RELEASE_CUTOFF after today was accepted"
    assert "cutoff" in msg.lower(), msg
    rc, msg = world.check()
    assert rc != 0 and "cutoff" in msg.lower(), msg


# 5 -------------------------------------------------------------------------
def exception_for(a, **over):
    e = {"package": a["name"], "version": a["version"], "filename": a["filename"], "sha256": a["sha256"],
         "reason": "test", "decision": "Q4 (B)", "date": "2026-06-20"}
    e.update(over)
    return e


def test_5_a_named_exception_is_recorded_and_enforced(world):
    world.baseline([A1, B2])
    world.closure = [A1, B3]
    world.upload(B3, YOUNG)
    ex = exception_for(B3)
    world.mp.setattr(world.tool, "AGE_EXCEPTIONS", (ex,), raising=False)
    world.generate_ok()
    rep = world.report()
    assert rep.get("age_exceptions") == [ex]
    lock = world.read(LOCK_REL).decode()
    assert B3["sha256"] in lock and "exception" in lock.lower()
    assert "Q4 (B)" in lock
    # Same package and version, another hash: the exception does not cover it.
    git(world.repo, "checkout", "-q", "--", ".")
    other = dict(B3, sha256="e" * 64, filename="pkg_b-3.0-e-py3-none-any.whl")
    world.closure = [A1, other]
    world.upload(other, YOUNG)
    rc, msg = world.run()
    assert rc != 0, "an exception covered another hash"
    # An unused exception stops the tool.
    world.closure = [A1, B2]
    rc, msg = world.run()
    assert rc != 0, "a stale exception was accepted"
    assert "exception" in msg.lower(), msg


# 6 -------------------------------------------------------------------------
def test_6_unchanged_closure_passes_and_needs_no_exception(world):
    world.baseline([A1, B2])
    world.upload(A1, YOUNG)                     # even young: they are not new artifacts
    world.upload(B2, YOUNG)
    world.closure = [A1, B2]
    world.generate_ok()
    assert world.report().get("age_exceptions") == []
    world.commit("regenerate", LOCK_REL, REPORT_REL)
    rc, msg = world.check()
    assert rc == 0, msg


def test_6_real_repository_provenance():
    """Offline part of 'the committed lock still passes --check' for this repository."""
    tool = load_tool()
    assert tool.provenance_failures() == []


# 7 -------------------------------------------------------------------------
def test_7_provenance_survives_the_commit(world):
    b1 = world.baseline([A1, B2])
    world.closure = [A1, B3]
    world.upload(B3, OLD)
    world.generate_ok()
    assert world.report()["baseline_commit"] == b1
    assert f"committed at {b1}" in world.read(LOCK_REL).decode()     # the lock records it too
    c1 = world.commit("generation 1", LOCK_REL, REPORT_REL)
    before = (world.read(LOCK_REL), world.read(REPORT_REL))
    rc, msg = world.check()
    assert rc == 0, msg
    assert (world.read(LOCK_REL), world.read(REPORT_REL)) == before        # wrote nothing
    assert world.report()["baseline_commit"] == b1 != c1

    # (i) a lock/report that differs from the fresh resolve fails
    world.closure = [A1, dict(B3, sha256="f" * 64)]
    rc, msg = world.check()
    assert rc != 0, msg
    world.closure = [A1, B3]
    # (ii) a moved artifact younger than the rule fails, though committed
    world.upload(B3, YOUNG)
    rc, msg = world.check()
    assert rc != 0, "a committed young artifact passed --check"
    world.upload(B3, OLD)

    # A second generation from C1 records C1.
    c_b = art("pkg-b", "3.1", "9")
    world.closure = [A1, c_b]
    world.upload(c_b, OLD)
    world.generate_ok()
    assert world.report()["baseline_commit"] == c1
    world.commit("generation 2", LOCK_REL, REPORT_REL)
    rc, msg = world.check()
    assert rc == 0, msg
    assert world.report()["baseline_commit"] == c1


# 8 -------------------------------------------------------------------------
def _generation(world, closure):
    world.closure = closure
    for r in closure:
        world.uploads.setdefault((r["name"], r["version"], r["sha256"]), OLD)
    world.generate_ok()


def test_8_rewriting_baseline_commit_later_is_refused(world):
    world.baseline([A1, B2])
    _generation(world, [A1, B3])
    c1 = world.commit("pair", LOCK_REL, REPORT_REL)
    rep = world.report()
    rep["baseline_commit"] = c1
    world.write(REPORT_REL, json.dumps(rep, indent=1) + "\n")
    world.commit("rewrite provenance", REPORT_REL)
    rc, msg = world.check()
    assert rc != 0, "a later commit rewriting baseline_commit passed"
    # Regenerating and committing the pair together passes again.
    world.generate_ok()
    world.commit("pair again", LOCK_REL, REPORT_REL)
    rc, msg = world.check()
    assert rc == 0, msg


def test_8_lock_changed_alone_is_refused(world):
    world.baseline([A1, B2])
    _generation(world, [A1, B3])
    world.commit("pair", LOCK_REL, REPORT_REL)
    good = world.read(LOCK_REL)
    # Two later commits that change only the lock and end with the same text,
    # so the lock still equals a fresh resolve and only its provenance is wrong.
    world.write(LOCK_REL, good + b"\n")
    world.commit("lock alone", LOCK_REL)
    world.write(LOCK_REL, good)
    world.commit("lock alone, back", LOCK_REL)
    rc, msg = world.check()
    assert rc != 0, "a lock changed on its own passed"


def test_8_pair_committed_after_an_unrelated_commit_is_refused(world):
    world.baseline([A1, B2])
    _generation(world, [A1, B3])
    world.write("README.txt", "unrelated\n")
    world.commit("unrelated", "README.txt")
    world.commit("pair", LOCK_REL, REPORT_REL)
    rc, msg = world.check()
    assert rc != 0, "a pair whose parent is not baseline_commit passed"


def test_8_baseline_commit_edited_to_another_ancestor_is_refused(world):
    world.write("README.txt", "first\n")
    a0 = world.commit("a0", "README.txt")
    world.baseline([A1, B2])
    _generation(world, [A1, B3])
    rep = world.report()
    rep["baseline_commit"] = a0
    world.write(REPORT_REL, json.dumps(rep, indent=1) + "\n")
    world.commit("pair", LOCK_REL, REPORT_REL)
    rc, msg = world.check()
    assert rc != 0, "baseline_commit edited to another ancestor passed"


def test_8_pair_in_a_merge_commit_is_refused(world):
    world.baseline([A1, B2])
    git(world.repo, "checkout", "-q", "-b", "side")
    world.write("SIDE.txt", "side\n")
    world.commit("side", "SIDE.txt")
    git(world.repo, "checkout", "-q", "main")
    _generation(world, [A1, B3])
    git(world.repo, "merge", "-q", "--no-commit", "--no-ff", "side")
    world.commit("merge with pair", LOCK_REL, REPORT_REL)
    assert len(git(world.repo, "rev-list", "--parents", "-n", "1", "HEAD").split()) == 3
    rc, msg = world.check()
    assert rc != 0, "a pair arriving in a merge commit passed"


# 9 -------------------------------------------------------------------------
def legacy_bytes(rel):
    return subprocess.run(["git", "-C", str(REAL_ROOT), "cat-file", "blob", f"{LEGACY_COMMIT}:{rel}"],
                          capture_output=True, check=True).stdout


def legacy_world(world):
    """The real tool constants, and the exact report and lock of 96352a0."""
    real = load_tool()
    for name in ("ROOTS", "RELEASE_CUTOFF"):
        world.mp.setattr(world.tool, name, getattr(real, name))
    world.mp.setattr(world.tool, "utc_today", lambda: dt.date(2026, 12, 11), raising=False)
    report = json.loads(legacy_bytes(REPORT_REL))
    world.closure = [{k: r[k] for k in ("name", "version", "filename", "sha256")} for r in report["closure"]]
    for r in report["closure"]:
        world.installed[r["name"]] = r["version"]
        world.upload(r, dt.datetime.fromisoformat(r["uploaded"]).replace(tzinfo=dt.timezone.utc))
    return report


def test_9_legacy_blob_constant():
    tool = load_tool()
    assert tool.LEGACY_REPORT_BLOB == LEGACY_BLOB
    data = legacy_bytes(REPORT_REL)
    blob = subprocess.run(["git", "hash-object", "--no-filters", "--stdin"], input=data,
                          capture_output=True, check=True).stdout.decode().strip()
    assert blob == LEGACY_BLOB


def test_9_exact_legacy_report_passes(world):
    legacy_world(world)
    world.write(LOCK_REL, legacy_bytes(LOCK_REL))
    world.write(REPORT_REL, legacy_bytes(REPORT_REL))
    world.commit("legacy pair", LOCK_REL, REPORT_REL)
    assert git(world.repo, "rev-parse", f"HEAD:{REPORT_REL}") == LEGACY_BLOB
    rc, msg = world.check()
    assert rc == 0, msg


@pytest.mark.parametrize("change", ["field", "reformat"])
def test_9_other_report_without_baseline_commit_is_rejected(world, change):
    report = legacy_world(world)
    if change == "field":
        report["closure"][0]["uploaded"] = "2026-01-01"
        data = json.dumps(report, indent=1) + "\n"
    else:
        data = json.dumps(report, indent=2) + "\n"
    world.write(LOCK_REL, legacy_bytes(LOCK_REL))
    world.write(REPORT_REL, data)
    world.commit("not the legacy report", LOCK_REL, REPORT_REL)
    rc, msg = world.check()
    assert rc != 0, f"a report without baseline_commit ({change}) passed"


def test_9_legacy_report_with_a_different_resolve_fails(world):
    legacy_world(world)
    world.write(LOCK_REL, legacy_bytes(LOCK_REL))
    world.write(REPORT_REL, legacy_bytes(REPORT_REL))
    world.commit("legacy pair", LOCK_REL, REPORT_REL)
    world.closure[0] = dict(world.closure[0], sha256="0" * 64)
    world.upload(world.closure[0], OLD)
    rc, msg = world.check()
    assert rc != 0, "the legacy report passed with a lock that differs from the resolve"
