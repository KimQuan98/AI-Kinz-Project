"""tools/m8_closeout.py (item C): every test builds its own temporary git
repository with fake suites, a fake S5 baseline and a fake owner home. Nothing
here touches the real repository, ~/.aikinz or the network."""
import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import m8_closeout as mc  # noqa: E402

PY = sys.executable
AFTER = dt.date(2026, 12, 25)
BEFORE = dt.date(2026, 12, 24)


def sh(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True).stdout.strip()


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def env(tmp_path):
    repo = tmp_path / "repo"
    (repo / "docs/screenshots/phase3").mkdir(parents=True)
    (repo / "docs/screenshots/phase1").mkdir(parents=True)
    (repo / "src").mkdir()
    sh(tmp_path, "init", "-q", str(repo))
    for k, v in (("user.name", "t"), ("user.email", "t@example.invalid"), ("core.autocrlf", "false")):
        sh(repo, "config", k, v)
    files = {"docs/screenshots/phase3/s5-a.png": b"S5-A", "docs/screenshots/phase3/s5-b.json": b'{"s5": 1}',
             "docs/screenshots/phase3/older.png": b"OLDER", "docs/screenshots/phase1/p1.png": b"P1",
             "src/app.py": b"print('app')\n"}
    for p, b in files.items():
        (repo / p).write_bytes(b)
    sh(repo, "add", "-A")
    sh(repo, "commit", "-q", "-m", "baseline")
    home = tmp_path / "home"
    (home / "media").mkdir(parents=True)
    (home / "models").mkdir()
    (home / "studio.db").write_bytes(b"DB")
    (home / "models" / "m.onnx").write_bytes(b"MODEL")
    (home / "media" / "clip.mp4").write_bytes(b"CLIP")
    (home / "cache").mkdir()
    (home / "cache" / "waveform.bin").write_bytes(b"WAVE")
    (home / "tmp").mkdir()
    (tmp_path / "users.db").write_bytes(b"USERS")
    return {"repo": repo, "home": home, "base": sh(repo, "rev-parse", "HEAD"), "tmp": tmp_path, "files": files}


def step(name, code, kind="e2e", timeout=60, **kw):
    return mc.Step(name, [PY, "-c", code], kind, timeout=timeout, **kw)


def cfg(e, steps, practice=True, today=AFTER, out=None, **kw):
    out = out or e["tmp"] / "out"
    log = []
    c = mc.Config(root=e["repo"], out=out, practice=practice, steps=steps,
                  owner_files=[e["repo"].parent / "users.db"], owner_dirs=[e["home"]],
                  owner_exclude=("tmp", "models"), models_dir=e["home"] / "models",
                  s5_paths=["docs/screenshots/phase3/s5-a.png", "docs/screenshots/phase3/s5-b.json"],
                  s5_commit=e["base"], today=today, log=log.append, **kw)
    return c


def manifest(c):
    return json.loads((c.out / "manifest.json").read_text(encoding="utf-8"))


WRITE = "from pathlib import Path; Path({p!r}).write_bytes({b!r})"


# 1, 8 ── a dirty worktree is refused and nothing is changed ──────────────────

@pytest.mark.parametrize("how", ["modified", "untracked", "staged"])
def test_dirty_worktree_is_refused_and_left_alone(env, how):
    r = env["repo"]
    if how == "modified":
        (r / "src/app.py").write_bytes(b"user edit\n")
    elif how == "untracked":
        (r / "notes.txt").write_bytes(b"user notes")
    else:
        (r / "src/new.py").write_bytes(b"x")
        sh(r, "add", "src/new.py")
    before = sh(r, "status", "--porcelain")
    c = cfg(env, [step("s", WRITE.format(p="docs/screenshots/phase3/older.png", b=b"NEW"))])
    with pytest.raises(mc.Refused, match="not clean"):
        mc.run(c)
    assert sh(r, "status", "--porcelain") == before
    assert (r / "docs/screenshots/phase3/older.png").read_bytes() == b"OLDER"     # the step never ran
    assert not c.out.exists()


# 2, 3 ── the evidence folder, the date and the practice folder ──────────────

def test_existing_evidence_folder_is_refused(env):
    out = env["repo"] / "docs/screenshots/phase3/m8-final"
    out.mkdir()
    (out / "old.png").write_bytes(b"earlier evidence")
    c = cfg(env, [], practice=False, out=out)
    with pytest.raises(mc.Refused, match="already exists"):
        mc.run(c)
    assert (out / "old.png").read_bytes() == b"earlier evidence"


def test_real_mode_before_december_25_is_refused(env):
    c = cfg(env, [], practice=False, today=BEFORE, out=env["repo"] / "docs/screenshots/phase3/m8-final")
    with pytest.raises(mc.Refused, match="Q-S7-1"):
        mc.run(c)


def test_practice_output_inside_the_repository_is_refused(env):
    c = cfg(env, [], practice=True, today=BEFORE, out=env["repo"] / "practice")
    with pytest.raises(mc.Refused, match="outside the repository"):
        mc.run(c)


def test_practice_mode_runs_before_december_25_outside_the_repository(env):
    c = cfg(env, [step("ok", "print('3/3  console errors: 0')")], today=BEFORE)
    assert mc.run(c) == 0
    assert manifest(c)["label"] == mc.LABEL_PRACTICE


def test_real_mode_writes_into_the_evidence_folder_and_leaves_it_untracked(env):
    out = env["repo"] / "docs/screenshots/phase3/m8-final"
    c = cfg(env, [step("s", WRITE.format(p="docs/screenshots/phase3/older.png", b=b"NEW") + "; print('1/1')")],
            practice=False, out=out)
    assert mc.run(c) == 0
    m = manifest(c)
    assert m["label"] == mc.LABEL_REAL and m["final_checks"]["clean_worktree"]
    assert (out / "s/docs/screenshots/phase3/older.png").read_bytes() == b"NEW"
    assert {l[3:] for l in sh(env["repo"], "status", "--porcelain", "-uall").splitlines()} == \
        {f"docs/screenshots/phase3/m8-final/{p}" for p in ("manifest.json", "logs/s.txt",
                                                          "s/docs/screenshots/phase3/older.png")}


# 4, 5 ── copy first, then restore by exact path ─────────────────────────────

def test_overwritten_screenshot_is_copied_then_restored(env):
    r = env["repo"]
    code = (WRITE.format(p="docs/screenshots/phase3/older.png", b=b"NEW OLDER") + "; "
            + WRITE.format(p="docs/screenshots/phase1/p1.png", b=b"NEW P1") + "; print('2/2  console errors: 0')")
    c = cfg(env, [step("suite-a", code)])
    assert mc.run(c) == 0
    assert (r / "docs/screenshots/phase3/older.png").read_bytes() == b"OLDER"
    assert (r / "docs/screenshots/phase1/p1.png").read_bytes() == b"P1"
    assert (c.out / "suite-a/docs/screenshots/phase3/older.png").read_bytes() == b"NEW OLDER"
    assert (c.out / "suite-a/docs/screenshots/phase1/p1.png").read_bytes() == b"NEW P1"
    rec = manifest(c)["steps"][0]
    assert sorted(rec["restored"]) == ["docs/screenshots/phase1/p1.png", "docs/screenshots/phase3/older.png"]
    assert sh(r, "status", "--porcelain", "-uall") == ""


def test_new_result_file_is_captured_and_removed(env):
    r = env["repo"]
    c = cfg(env, [step("suite-b", WRITE.format(p="docs/screenshots/phase3/new-results.json", b=b'{"ok": true}'))])
    assert mc.run(c) == 0
    assert not (r / "docs/screenshots/phase3/new-results.json").exists()
    assert (c.out / "suite-b/docs/screenshots/phase3/new-results.json").read_bytes() == b'{"ok": true}'
    cap = manifest(c)["steps"][0]["captured"]
    assert [x["kind"] for x in cap] == ["new"]
    assert sh(r, "status", "--porcelain", "-uall") == ""


def test_deleted_tracked_screenshot_is_restored(env):
    c = cfg(env, [step("del", "from pathlib import Path; Path('docs/screenshots/phase3/older.png').unlink()")])
    assert mc.run(c) == 0
    assert (env["repo"] / "docs/screenshots/phase3/older.png").read_bytes() == b"OLDER"


# 6 ── a change outside the allowlist stops the run and is left untouched ────

def test_change_outside_the_allowlist_stops_and_touches_nothing(env):
    r = env["repo"]
    code = (WRITE.format(p="src/app.py", b=b"changed by a suite\n") + "; "
            + WRITE.format(p="docs/screenshots/phase3/older.png", b=b"NEW"))
    c = cfg(env, [step("bad", code), step("never", WRITE.format(p="docs/screenshots/phase1/p1.png", b=b"X"))])
    assert mc.run(c) == 3
    assert (r / "src/app.py").read_bytes() == b"changed by a suite\n"           # not restored
    assert (r / "docs/screenshots/phase3/older.png").read_bytes() == b"NEW"     # nothing restored
    assert (r / "docs/screenshots/phase1/p1.png").read_bytes() == b"P1"         # the next step never ran
    m = manifest(c)
    assert "src/app.py" in m["stopped"] and [s["name"] for s in m["steps"]] == ["bad"]


def test_staged_change_stops_the_run(env):
    code = (WRITE.format(p="docs/screenshots/phase3/older.png", b=b"NEW")
            + "; import subprocess; subprocess.run(['git', 'add', 'docs/screenshots/phase3/older.png'])")
    c = cfg(env, [step("stages", code)])
    assert mc.run(c) == 3
    assert "staged" in manifest(c)["stopped"]


# 7 ── an S5 mismatch stops the run ──────────────────────────────────────────

def test_a_step_that_makes_a_commit_stops_the_run_at_once(env):
    code = (WRITE.format(p="docs/screenshots/phase3/older.png", b=b"REBASELINED") + "; import subprocess; "
            "subprocess.run(['git', 'commit', '-qam', 'sabotage'])")
    c = cfg(env, [step("rebaseline", code), step("never", "print('never')")])
    assert mc.run(c) == 3
    m = manifest(c)
    assert "HEAD moved" in m["stopped"] and [s["name"] for s in m["steps"]] == ["rebaseline"]
    assert m["stopped_during"] == "rebaseline"


def test_s5_mismatch_after_a_step_stops_the_run(env):
    r = env["repo"]
    (r / "docs/screenshots/phase3/s5-a.png").write_bytes(b"REBASELINED")
    sh(r, "commit", "-qam", "a later commit that changes an S5 file")
    c = cfg(env, [])
    with pytest.raises(mc.SafetyStop, match="S5"):
        mc.handle_changes(c, step("x", "pass"), sh(r, "rev-parse", "HEAD"), "x", {})


def test_s5_file_overwritten_by_a_suite_is_captured_and_restored(env):
    c = cfg(env, [step("full-flow", WRITE.format(p="docs/screenshots/phase3/s5-a.png", b=b"RUN OUTPUT"))])
    assert mc.run(c) == 0
    assert (env["repo"] / "docs/screenshots/phase3/s5-a.png").read_bytes() == b"S5-A"
    assert (c.out / "full-flow/docs/screenshots/phase3/s5-a.png").read_bytes() == b"RUN OUTPUT"
    assert manifest(c)["final_checks"][f"s5_13_equal_{env['base']}"] is True


# 9, 10 ── hangs and failures are recorded, never retried ─────────────────────

def test_hung_step_is_stopped_recorded_and_not_retried(env):
    c = cfg(env, [step("hangs", "import time; print('start', flush=True); time.sleep(60)", timeout=2),
                  step("next", "print('1/1  console errors: 0')")])
    assert mc.run(c) == 1
    hang, nxt = manifest(c)["steps"]
    assert hang["hung"] is True and hang["exit"] is None and hang["passed"] is False
    assert nxt["passed"] is True
    assert manifest(c)["failed_steps"] == ["hangs"]


def test_failing_step_is_recorded_and_the_run_goes_on(env):
    c = cfg(env, [step("fails", "print('15/18 FAIL'); raise SystemExit(1)"), step("after", "print('2/2')")])
    assert mc.run(c) == 1
    m = manifest(c)
    assert m["failed_steps"] == ["fails"] and m["steps"][1]["passed"] is True
    assert m["steps"][0]["result"]["checks"] == ["15/18"]


PERF_FILE = "docs/screenshots/phase3/perf.json"


def gates(p2max_pass):
    return json.dumps({"gates": {"P2_max_ms": {"value": 138.7, "threshold": 100, "pass": p2max_pass},
                                 "P2_p95_ms": {"value": 22.3, "threshold": 50, "pass": True}, "_kind": "gate"}},
                      indent=1)


def perf_step(code):
    return step("perf", code, kind="perf", result_file=PERF_FILE)


def test_failed_perf_gate_counts_as_a_failure_even_with_exit_0(env):
    g = gates(False)
    c = cfg(env, [perf_step(WRITE.format(p=PERF_FILE, b=g.encode()) + f"; print({g!r})")])
    assert mc.run(c) == 1
    rec = manifest(c)["steps"][0]
    assert rec["exit"] == 0 and rec["result"]["failed_gates"] == ["P2_max_ms"] and rec["passed"] is False


def test_failed_perf_gate_is_caught_when_output_follows_the_printed_json(env):
    g = gates(False)
    code = (WRITE.format(p=PERF_FILE, b=g.encode()) + f"; import sys; print({g!r}); "
            "print('Traceback (most recent call last):', file=sys.stderr); print('ResourceWarning: x', file=sys.stderr)")
    c = cfg(env, [perf_step(code)])
    assert mc.run(c) == 1
    assert manifest(c)["steps"][0]["result"]["failed_gates"] == ["P2_max_ms"]


def test_perf_step_with_no_gates_file_is_a_failure(env):
    c = cfg(env, [perf_step(f"print({gates(True)!r})")])        # printed, but no file written
    assert mc.run(c) == 1
    rec = manifest(c)["steps"][0]
    assert rec["result"]["gates_checked"] == 0 and rec["passed"] is False


def test_perf_gates_file_left_from_before_the_step_is_not_read(env):
    r = env["repo"]
    (r / PERF_FILE).write_text(gates(True), encoding="utf-8")
    sh(r, "add", PERF_FILE)
    sh(r, "commit", "-qm", "an older perf result")
    c = cfg(env, [perf_step("import os, time; os.utime(" + repr(PERF_FILE) + ", None); print('touched only')")])
    assert mc.run(c) == 1
    rec = manifest(c)["steps"][0]
    assert rec["result_file"]["written_by_this_step"] is False and rec["passed"] is False


def test_passing_perf_gates_pass(env):
    c = cfg(env, [perf_step(WRITE.format(p=PERF_FILE, b=gates(True).encode()))])
    assert mc.run(c) == 0
    assert manifest(c)["steps"][0]["result"]["gates_checked"] == 2


# 11 ── the manifest ─────────────────────────────────────────────────────────

def test_manifest_records_every_captured_file_with_matching_hash(env):
    code = (WRITE.format(p="docs/screenshots/phase3/older.png", b=b"A") + "; "
            + WRITE.format(p="docs/screenshots/phase3/r.json", b=b"B"))
    c = cfg(env, [step("suite", code)])
    assert mc.run(c) == 0
    m = manifest(c)
    assert m["commit"] == env["base"] and m["tool_sha256"] == sha(Path(mc.__file__))
    caps = m["steps"][0]["captured"]
    assert {x["path"] for x in caps} == {"docs/screenshots/phase3/older.png", "docs/screenshots/phase3/r.json"}
    for x in caps:
        assert x["suite"] == "suite" and x["commit"] == env["base"]
        dt.datetime.strptime(x["timestamp"], "%Y-%m-%dT%H:%M:%SZ")
        assert sha(c.out / x["stored_at"]) == x["sha256"] and x["size"] == (c.out / x["stored_at"]).stat().st_size


# 12 ── Chinese and symbols in a step's output ───────────────────────────────

def test_chinese_and_symbol_output_is_logged_without_a_crash(env):
    c = cfg(env, [step("zh", "print('字幕 ✓ 21/21  console errors: 0')")])
    assert mc.run(c) == 0
    assert "字幕 ✓" in (c.out / "logs/zh.txt").read_text(encoding="utf-8")


# 13 ── owner data ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("what", ["db", "users", "media", "model", "cache"])
def test_a_change_to_owner_data_is_a_failure(env, what):
    target = {"db": env["home"] / "studio.db", "users": env["tmp"] / "users.db", "media": env["home"] / "media/new.mp4",
              "model": env["home"] / "models/m.onnx", "cache": env["home"] / "cache/new.bin"}[what]
    c = cfg(env, [step("touches-home", WRITE.format(p=str(target), b=b"CHANGED"))])
    assert mc.run(c) == 3                                                   # stopped right after the step
    m = manifest(c)
    assert "owner data or models changed" in m["stopped"] and target.name in m["stopped"]


def test_a_same_size_rewrite_keeping_the_old_time_is_caught(env):
    f = env["home"] / "cache/waveform.bin"
    code = (f"import os; from pathlib import Path; p = Path({str(f)!r}); t = p.stat(); "
            "p.write_bytes(b'EVIL'); os.utime(p, ns=(t.st_atime_ns, t.st_mtime_ns))")
    c = cfg(env, [step("rewrites", code)])
    assert mc.run(c) == 1
    assert manifest(c)["final_checks"]["owner_data_unchanged"] is False


def test_owner_tmp_folder_is_not_judged(env):
    c = cfg(env, [step("uses-tmp", WRITE.format(p=str(env["home"] / "tmp/x.part"), b=b"T"))])
    assert mc.run(c) == 0


# 14 ── resume ───────────────────────────────────────────────────────────────

def test_resume_reruns_only_the_steps_that_did_not_pass(env, tmp_path):
    flag = tmp_path / "second-time"
    counter = tmp_path / "count.txt"
    count = f"from pathlib import Path; c = Path({str(counter)!r}); c.write_text(c.read_text() + 'x' if c.exists() else 'x'); "
    flaky = f"from pathlib import Path; raise SystemExit(0 if Path({str(flag)!r}).exists() else 1)"
    c = cfg(env, [step("passes", count + "print('1/1')"), step("fails-once", flaky)])
    assert mc.run(c) == 1
    flag.write_text("y")
    c2 = cfg(env, c.steps, resume=c.out / "manifest.json")
    assert mc.run(c2) == 0
    m = manifest(c2)
    assert counter.read_text() == "x"                                        # "passes" ran once
    assert [s["name"] for s in m["steps"]] == ["passes", "fails-once"] and m["failed_steps"] == []
    assert len(m["resumed"]) == 1
    first = [r for r in m["earlier_attempts"] if r["name"] == "fails-once"]   # the first attempt is kept
    assert len(first) == 1 and first[0]["exit"] == 1 and first[0]["attempt"] == 1
    assert m["steps"][1]["attempt"] == 2 and m["steps"][1]["log"] == "fails-once.attempt2.txt"
    assert (c.out / "logs/fails-once.txt").is_file() and (c.out / "logs/fails-once.attempt2.txt").is_file()


# 15 ── plan mode ────────────────────────────────────────────────────────────

def test_plan_mode_runs_nothing_and_writes_nothing(capsys):
    out = mc.ROOT / mc.FINAL_DIR
    existed = out.exists()
    mc.main([])
    printed = capsys.readouterr().out
    assert "PLAN ONLY" in printed and "pytest-2-asr_multilingual" in printed and "capture_screens" in printed
    assert out.exists() == existed


# ── result parsing and the real step list ──────────────────────────────────

def test_pytest_summary_skips_and_known_open_failure_are_parsed():
    text = ("SKIPPED [12] tests\\test_video_analysis.py:40: AIKINZ_TEST_SILERO not set (Silero VAD)\n"
            "SKIPPED [5] tests\\test_auto_edit_api.py:422: AIKINZ_TEST_YUNET not set (YuNet face model file)\n"
            "SKIPPED [1] tests\\test_m8_perf_harness.py:9: AIKINZ_M8_EVIDENCE not set\n"
            "FAILED " + mc.KNOWN_OPEN_FAILURES[0] + " - AssertionError\n"
            "1 failed, 10 passed, 18 skipped in 481.50s (0:08:01)\n")
    r = mc.parse_result("pytest", text)
    assert (r["passed"], r["failed"], r["skipped"]) == (10, 1, 18)
    assert r["known_open_failures"] == mc.KNOWN_OPEN_FAILURES
    rec = {"name": "pytest-1-main", "kind": "pytest", "result": r}
    assert mc.skip_buckets([rec]) == {"silero": 12, "yunet": 5, "evidence": 1, "other": 0}


def test_the_real_step_list_follows_the_checklist():
    steps = mc.closeout_steps(mc.ROOT)
    names = [s.name for s in steps]
    assert names[:3] == ["pytest-1-main", "pytest-2-asr_multilingual", "pytest-3-transcribe_job"]
    main = steps[0].cmd
    assert "--ignore=tests/test_asr_multilingual.py" in main and "--ignore=tests/test_transcribe_job.py" in main
    assert all(s.env.get("AIKINZ_TEST_ASR") == "whisper_base" for s in steps if s.kind in ("pytest", "e2e", "perf"))
    e2e = {n[4:] for n in names if n.startswith("e2e-")}
    existing = {Path(p).stem for p in subprocess.run(
        ["git", "-C", str(mc.ROOT), "ls-tree", "--name-only", "96352a0", "tests/e2e/"],
        capture_output=True, text=True, check=True).stdout.split()} - {"m5_timeline_perf"}
    assert len(existing) == 25 and existing <= e2e                           # each of the 25, once
    assert len(names) == len(set(names))
    assert {"phase3_m8_full_flow", "phase3_m8_recovery", "phase3_m8_keyboard_a11y", "phase3_m8_parity",
            *mc.M8_OTHER} <= e2e
    assert names[-1] == "e2e-capture_screens" and names[-2] == "perf-m8_perf-headed"
    drag = next(s for s in steps if s.name == "e2e-phase3_m6_caption_drag_live")
    assert drag.server and "{base}" in drag.cmd
    assert "Testing123" not in json.dumps([s.cmd for s in steps])


# ── review fixes (2nd commit): real pytest, errors, server, processes, build, verdict ──

FAKE_TESTS = """import pytest
def test_ok():
    pass
@pytest.mark.parametrize("n", [1, 2])
def test_param(n):
    assert n == 1
class TestGroup:
    def test_in_class(self):
        assert False
"""


def pytest_step(name, target):
    return mc.Step(name, [PY, "-m", "pytest", "-rs", "-q", "-p", "no:cacheprovider", target], "pytest", timeout=300)


def test_real_pytest_failures_are_named_exactly(env, tmp_path):
    t = tmp_path / "fake_tests"
    t.mkdir()
    (t / "base_mod.py").write_text("class Base:\n    def test_inherited(self):\n        assert False\n",
                                   encoding="utf-8")
    (t / "test_fake.py").write_text("from base_mod import Base\n" + FAKE_TESTS
                                    + "class TestChild(Base):\n    pass\n", encoding="utf-8")
    (t / "conftest.py").write_text("import sys, os\nsys.path.insert(0, os.path.dirname(__file__))\n",
                                   encoding="utf-8")
    c = cfg(env, [pytest_step("pt", str(t / "test_fake.py"))])
    assert mc.run(c) == 1
    r = manifest(c)["steps"][0]["result"]
    assert r["failed_tests_from"] == "plugin" and (r["passed"], r["failed"]) == (2, 3)
    assert sorted(r["failed_tests"]) == ["fake_tests/test_fake.py::TestChild::test_inherited",
                                         "fake_tests/test_fake.py::TestGroup::test_in_class",
                                         "fake_tests/test_fake.py::test_param[2]"]          # pytest's own ids
    assert len(r["unexpected_failures"]) == 3


def test_verdict_says_only_the_expected_outcomes_failed(env):
    known = "tests/test_k.py::test_known[x]"
    look = step("look", "print('FAIL login_pixel_identical'); print('2/3 FAIL'); raise SystemExit(1)")
    asr = step("asr", "print('1 failed, 3 passed in 1.0s'); raise SystemExit(1)", kind="pytest")
    expected = {"look": {"checks": "2/3", "failed_checks": ["login_pixel_identical"]},
                "asr": {"failed_tests": [known]}}
    c = cfg(env, [look, asr], expected_failures=expected)
    real = mc.plugin_failures
    mc.plugin_failures = lambda p: [known]
    try:
        assert mc.run(c) == 1
    finally:
        mc.plugin_failures = real
    m = manifest(c)
    assert m["verdict"].startswith("only the expected outcomes failed") and m["unexpected_failures"] == []


def test_verdict_flags_a_different_failure_in_an_expected_step(env):
    look = step("look", "print('FAIL other_check'); print('2/3 FAIL'); raise SystemExit(1)")
    c = cfg(env, [look], expected_failures={"look": {"checks": "2/3", "failed_checks": ["login_pixel_identical"]}})
    assert mc.run(c) == 1
    m = manifest(c)
    assert m["verdict"].startswith("NOT as expected") and m["unexpected_failures"] == ["look"]


def test_a_step_that_cannot_be_launched_is_a_failed_step_and_the_run_goes_on(env):
    c = cfg(env, [mc.Step("missing", ["no-such-program-m8-closeout"], "frontend"), step("after", "print('1/1')")])
    assert mc.run(c) == 1
    m = manifest(c)
    assert "could not start" in m["steps"][0]["error"] and m["steps"][1]["passed"] is True
    assert "stopped" not in m and m["failed_steps"] == ["missing"]


def test_an_unexpected_error_while_restoring_stops_and_says_what_is_left(env, monkeypatch):
    r = env["repo"]
    code = WRITE.format(p="docs/screenshots/phase3/older.png", b=b"NEW")
    c = cfg(env, [step("s", code), step("never", WRITE.format(p="docs/screenshots/phase1/p1.png", b=b"X"))])

    def broken(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(mc.shutil, "copy2", broken)
    assert mc.run(c) == 3
    m = manifest(c)
    assert "unexpected error" in m["stopped"] and "disk full" in m["stopped"] and m["stopped_during"] == "s"
    assert m["left_to_restore_by_hand"] == [" M docs/screenshots/phase3/older.png"] and "how_to_restore" in m
    assert (r / "docs/screenshots/phase3/older.png").read_bytes() == b"NEW"     # not restored without a copy
    assert (r / "docs/screenshots/phase1/p1.png").read_bytes() == b"P1"         # the next step never ran


def test_ctrl_c_is_recorded_as_a_stop(env, monkeypatch):
    c = cfg(env, [step("s", "print('1/1')")])

    def interrupted(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(mc, "handle_changes", interrupted)
    assert mc.run(c) == 3
    assert "KeyboardInterrupt" in manifest(c)["stopped"]


SERVER = ("import http.server, sys; http.server.HTTPServer(('127.0.0.1', int(sys.argv[1])), "
          "http.server.SimpleHTTPRequestHandler).serve_forever()")
CLIENT = ("import sys, urllib.request; urllib.request.urlopen(sys.argv[1] + '/', timeout=10).read(); "
          "print('1/1  console errors: 0')")


def server_step():
    return mc.Step("drag", [PY, "-c", CLIENT, "{base}"], "e2e", timeout=60, server=True)


def test_throwaway_server_is_started_used_and_stopped(env):
    seen = {}

    def make(tmp, port):
        seen["tmp"], seen["port"] = tmp, port
        return [PY, "-c", SERVER, str(port)], {}
    c = cfg(env, [server_step()], server_cmd=make)
    assert mc.run(c) == 0
    rec = manifest(c)["steps"][0]
    assert rec["cmd"][-1] == f"http://127.0.0.1:{seen['port']}" and not seen["tmp"].exists()
    import socket
    with socket.socket() as s:
        assert s.connect_ex(("127.0.0.1", seen["port"])) != 0                    # the server is gone


def test_a_server_that_does_not_start_fails_the_step_without_running_the_suite(env, tmp_path):
    marker = tmp_path / "suite-ran"
    st = mc.Step("drag", [PY, "-c", WRITE.format(p=str(marker), b=b"x")], "e2e", timeout=60, server=True)
    c = cfg(env, [st, step("after", "print('1/1')")], server_cmd=lambda tmp, port: ([PY, "-c", "raise SystemExit(4)"], {}),
            server_wait=180)
    import time
    t0 = time.time()
    assert mc.run(c) == 1
    assert time.time() - t0 < 90                                             # noticed at once, not after the wait
    m = manifest(c)
    assert "throwaway server exited" in m["steps"][0]["error"] and not marker.exists()
    assert m["steps"][1]["passed"] is True


def test_a_server_step_without_a_server_command_fails_cleanly(env):
    c = cfg(env, [server_step()])
    assert mc.run(c) == 1
    assert "no server command" in manifest(c)["steps"][0]["error"]


@pytest.mark.skipif(sys.platform != "win32", reason="job objects are Windows only")
def test_a_leftover_grandchild_is_stopped_before_the_files_are_handled(env):
    late = "docs/screenshots/phase3/late.png"
    grandchild = f"import time; from pathlib import Path; time.sleep(4); Path({late!r}).write_bytes(b'LATE')"
    child = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {grandchild!r}]); print('1/1')"
    c = cfg(env, [step("spawns", child)])
    assert mc.run(c) == 0
    assert manifest(c)["steps"][0]["leftover_processes_stopped"] >= 1
    assert manifest(c)["steps"][0]["process_tracking"] == "job object"
    import time
    time.sleep(6)
    assert not (env["repo"] / late).exists()


def test_the_existing_build_is_copied_aside_before_the_build_step(env, tmp_path):
    build = tmp_path / "studio"
    (build / "assets").mkdir(parents=True)
    (build / "index.html").write_bytes(b"OLD BUILD")
    (build / "assets/app.js").write_bytes(b"OLD JS")
    c = cfg(env, [mc.Step("build", [PY, "-c", WRITE.format(p=str(build / "index.html"), b=b"NEW BUILD")], "build")],
            build_dir=build, build_backup_root=tmp_path / "bk")
    assert mc.run(c) == 1                                                   # a different build is reported
    m = manifest(c)
    assert m["final_checks"]["build_dir_identical"] is False
    kept = Path(m["build_dir_backup"])
    assert kept == tmp_path / "bk/studio-before-build"
    assert (kept / "index.html").read_bytes() == b"OLD BUILD" and (kept / "assets/app.js").read_bytes() == b"OLD JS"
    assert (build / "index.html").read_bytes() == b"NEW BUILD"               # a passing build is kept


def test_a_failed_build_is_replaced_by_the_previous_build(env, tmp_path):
    build = tmp_path / "studio"
    build.mkdir()
    (build / "index.html").write_bytes(b"OLD BUILD")
    code = WRITE.format(p=str(build / "index.html"), b=b"HALF") + "; raise SystemExit(2)"
    c = cfg(env, [mc.Step("build", [PY, "-c", code], "build")], build_dir=build, build_backup_root=tmp_path / "bk")
    assert mc.run(c) == 1
    m = manifest(c)
    assert m["steps"][0]["build_put_back"] is True and (build / "index.html").read_bytes() == b"OLD BUILD"
    assert m["final_checks"]["build_dir_identical"] is True


def test_names_with_spaces_and_chinese_are_captured_and_restored(env):
    r = env["repo"]
    d = r / "docs/screenshots/phase3/字幕 [a]"
    d.mkdir()
    (d / "图 1.png").write_bytes(b"ORIG")
    sh(r, "add", "-A")
    sh(r, "commit", "-qm", "names")
    env["base"] = sh(r, "rev-parse", "HEAD")
    code = (WRITE.format(p="docs/screenshots/phase3/字幕 [a]/图 1.png", b=b"NEW") + "; "
            + WRITE.format(p="docs/screenshots/phase3/字幕 [a]/新 2.json", b=b"{}"))
    c = cfg(env, [step("zh", code)])
    assert mc.run(c) == 0
    assert (d / "图 1.png").read_bytes() == b"ORIG" and not (d / "新 2.json").exists()
    assert (c.out / "zh/docs/screenshots/phase3/字幕 [a]/图 1.png").read_bytes() == b"NEW"
    assert sh(r, "status", "--porcelain", "-uall") == ""


# ── review fixes (3rd commit) ──────────────────────────────────────────────

def test_known_chinese_failure_is_recognised_end_to_end(env):
    r = env["repo"]
    (r / "tests").mkdir()
    (r / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (r / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (r / "tests/test_asr_multilingual.py").write_text(
        "import pytest\n"
        "@pytest.mark.parametrize('case', ['clean', 'mixed_-25dB_noise'])\n"
        "def test_quiet_chinese_speech_with_and_without_include_quiet_speech(case):\n"
        "    assert case == 'clean'\n", encoding="utf-8")
    sh(r, "add", "-A")
    sh(r, "commit", "-qm", "fake asr test")
    env["base"] = sh(r, "rev-parse", "HEAD")
    st = mc.Step("pytest-2-asr_multilingual", [PY, "-m", "pytest", "-rs", "-q", "-p", "no:cacheprovider",
                                               "tests/test_asr_multilingual.py"], "pytest", timeout=300)
    c = cfg(env, [st])
    assert mc.run(c) == 1
    m = manifest(c)
    assert m["steps"][0]["result"]["failed_tests"] == mc.KNOWN_OPEN_FAILURES
    assert m["verdict"] == "only the expected outcomes failed: pytest-2-asr_multilingual"


def test_git_ignored_output_under_screenshots_is_captured_and_removed(env):
    r = env["repo"]
    (r / ".gitignore").write_text("*.log\n", encoding="utf-8")
    sh(r, "add", ".gitignore")
    sh(r, "commit", "-qm", "ignore logs")
    c = cfg(env, [step("writes-log", WRITE.format(p="docs/screenshots/phase3/run.log", b=b"RUN LOG"))])
    assert mc.run(c) == 0
    assert not (r / "docs/screenshots/phase3/run.log").exists()
    assert (c.out / "writes-log/docs/screenshots/phase3/run.log").read_bytes() == b"RUN LOG"


def test_an_ignored_file_already_under_screenshots_is_refused(env):
    r = env["repo"]
    (r / ".gitignore").write_text("*.log\n", encoding="utf-8")
    sh(r, "add", ".gitignore")
    sh(r, "commit", "-qm", "ignore logs")
    (r / "docs/screenshots/phase3/old.log").write_bytes(b"owner's file")
    with pytest.raises(mc.Refused, match="not clean"):
        mc.run(cfg(env, []))
    assert (r / "docs/screenshots/phase3/old.log").read_bytes() == b"owner's file"


def test_a_running_studio_is_refused(env):
    with pytest.raises(mc.Refused, match="Studio"):
        mc.run(cfg(env, [], studio_running=lambda: ["1234 python web_server.py"]))


def test_owner_data_changing_mid_run_stops_the_run(env, tmp_path):
    marker = tmp_path / "next-ran"
    gone = env["home"] / "models/m.onnx"
    c = cfg(env, [step("deletes-model", f"from pathlib import Path; Path({str(gone)!r}).unlink()"),
                  step("next", WRITE.format(p=str(marker), b=b"x"))])
    assert mc.run(c) == 3
    m = manifest(c)
    assert "owner data or models changed" in m["stopped"] and "m.onnx" in m["stopped"]
    assert not marker.exists() and [s["name"] for s in m["steps"]] == ["deletes-model"]


INTERRUPT_STEP = ("import time; from pathlib import Path; Path('docs/screenshots/phase3/older.png').write_bytes(b'MID'); "
                  "time.sleep(4); Path('docs/screenshots/phase3/late.png').write_bytes(b'LATE')")


def interrupt_first_wait(monkeypatch, repo):
    """Ctrl+C arrives while the step runs (after it has overwritten a screenshot)."""
    orig = mc.start_tracked
    state = {"done": False}

    def tracked(cmd, **kw):
        g = orig(cmd, **kw)
        real = g.p.wait

        def wait(timeout=None):
            if not state["done"]:
                state["done"] = True
                import time
                t = time.time() + 20
                while (repo / "docs/screenshots/phase3/older.png").read_bytes() != b"MID" and time.time() < t:
                    time.sleep(0.05)
                raise KeyboardInterrupt
            return real(timeout)
        g.p.wait = wait
        return g
    monkeypatch.setattr(mc, "start_tracked", tracked)


def test_ctrl_c_during_a_step_is_recorded_and_the_step_is_stopped(env, monkeypatch):
    r = env["repo"]
    interrupt_first_wait(monkeypatch, r)
    c = cfg(env, [step("s", INTERRUPT_STEP)])
    assert mc.run(c) == 3
    m = manifest(c)
    assert "KeyboardInterrupt" in m["stopped"] and m["stopped_during"] == "s"
    assert m["steps"][0]["status"] == "interrupted" and m["steps"][0]["log"] == "s.txt"
    assert m["left_to_restore_by_hand"] == [" M docs/screenshots/phase3/older.png"]
    assert "NO copy was made of:  M docs/screenshots/phase3/older.png" in m["how_to_restore"]
    assert "under the output folder" not in m["how_to_restore"]
    import time
    time.sleep(6)
    assert not (r / "docs/screenshots/phase3/late.png").exists()          # the step's process was stopped


def test_resuming_a_stopped_run_keeps_the_interrupted_attempt_and_its_log(env, monkeypatch):
    r = env["repo"]
    interrupt_first_wait(monkeypatch, r)
    c = cfg(env, [step("s", INTERRUPT_STEP)])
    assert mc.run(c) == 3
    first_log = (c.out / "logs/s.txt").read_bytes()
    sh(r, "checkout", "--", "docs/screenshots/phase3/older.png")            # the owner restores by hand
    monkeypatch.undo()
    c2 = cfg(env, [step("s", "print('1/1')")], resume=c.out / "manifest.json")
    assert mc.run(c2) == 0
    m = manifest(c2)
    assert (c.out / "logs/s.txt").read_bytes() == first_log                 # not overwritten
    assert m["steps"][0]["log"] == "s.attempt2.txt" and m["steps"][0]["passed"] is True
    assert [a["status"] for a in m["earlier_attempts"]] == ["interrupted"]
    assert "KeyboardInterrupt" in m["earlier_stops"][0]["stopped"] and "stopped" not in m
    assert m["verdict"] == "all passed"


def test_resuming_a_finished_run_moves_the_old_verdict_aside(env, tmp_path):
    flag = tmp_path / "ok"
    flaky = f"from pathlib import Path; raise SystemExit(0 if Path({str(flag)!r}).exists() else 1)"
    c = cfg(env, [step("f", flaky)])
    assert mc.run(c) == 1
    old = manifest(c)["verdict"]
    flag.write_text("y")
    c2 = cfg(env, c.steps, resume=c.out / "manifest.json")
    assert mc.run(c2) == 0
    m = manifest(c2)
    assert m["verdict"] == "all passed" and m["earlier_results"][0]["verdict"] == old


def test_an_error_in_the_final_checks_is_a_recorded_stop(env, monkeypatch):
    c = cfg(env, [step("s", "print('1/1')")])
    real, calls = mc.models_fingerprint, []

    def flaky(cfg_):
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("git broke")
        return real(cfg_)
    monkeypatch.setattr(mc, "models_fingerprint", flaky)
    assert mc.run(c) == 3
    m = manifest(c)
    assert m["stopped_during"] == "final checks" and "git broke" in m["stopped"]


def test_an_interrupted_server_wait_leaves_no_server_behind(env, monkeypatch, tmp_path):
    seen = {}

    def make(tmp, port):
        seen["tmp"] = tmp
        pidfile = tmp_path / "server.pid"
        seen["pidfile"] = pidfile
        return [PY, "-c", f"import os, time; open({str(pidfile)!r}, 'w').write(str(os.getpid())); time.sleep(60)"], {}
    real_sleep, state = mc.time.sleep, {"n": 0}

    def sleep(x):
        state["n"] += 1
        if state["n"] == 8:                                                 # during the wait for the server
            raise KeyboardInterrupt
        real_sleep(x)
    monkeypatch.setattr(mc.time, "sleep", sleep)
    c = cfg(env, [server_step()], server_cmd=make, server_wait=60)
    assert mc.run(c) == 3
    monkeypatch.undo()
    assert not seen["tmp"].exists()
    pid = int(seen["pidfile"].read_text())
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    assert str(pid) not in out


@pytest.mark.skipif(sys.platform != "win32", reason="job objects are Windows only")
def test_a_process_that_cannot_be_tracked_is_not_run(env, monkeypatch, tmp_path):
    marker = tmp_path / "ran"
    monkeypatch.setattr(mc._k32, "AssignProcessToJobObject", lambda job, h: 0)
    c = cfg(env, [step("untracked", WRITE.format(p=str(marker), b=b"x"))])
    assert mc.run(c) == 1
    import time
    time.sleep(1)
    assert "could not put the process in a job object" in manifest(c)["steps"][0]["error"] and not marker.exists()


def test_a_new_attempt_never_reuses_an_existing_log_or_copy_folder(env, tmp_path):
    c = cfg(env, [], out=tmp_path / "o")
    (c.out / "logs").mkdir(parents=True)
    assert mc.free_tag(c, "s", 1) == ("s", 1)
    (c.out / "logs/s.txt").write_text("first attempt")
    assert mc.free_tag(c, "s", 1) == ("s.attempt2", 2)
    (c.out / "s.attempt2").mkdir()
    assert mc.free_tag(c, "s", 1) == ("s.attempt3", 3)


# ── third-review fixes (3rd commit) ─────────────────────────────────────────

def ignore_in_repo(r, patterns):
    (r / ".gitignore").write_text(patterns, encoding="utf-8")
    sh(r, "add", ".gitignore")
    sh(r, "commit", "-qm", "ignore")
    return sh(r, "rev-parse", "HEAD")


def test_resume_after_an_owner_data_stop_is_never_all_passed(env, tmp_path):
    flag = tmp_path / "write-it"
    flag.write_text("y")
    target = env["home"] / "media/new.mp4"
    code = (f"from pathlib import Path; f = Path({str(flag)!r})\n"
            f"if f.exists(): Path({str(target)!r}).write_bytes(b'NEW')\nprint('1/1')")
    c = cfg(env, [step("touches-home", code), step("after", "print('1/1')")])
    assert mc.run(c) == 3
    m = manifest(c)
    assert m["steps"][0]["passed"] is False and "new.mp4" in " ".join(m["steps"][0]["owner_data_changed"])
    assert m["checks_at_stop"]["owner_data_unchanged"] is False
    target.unlink()                                                         # the owner cleans up and resumes
    flag.unlink()
    c2 = cfg(env, c.steps, resume=c.out / "manifest.json")
    assert mc.run(c2) == 1
    m = manifest(c2)
    assert [s["name"] for s in m["steps"]] == ["touches-home", "after"] and m["failed_steps"] == []
    assert m["final_checks"]["no_earlier_safety_problem"] is False
    assert m["verdict"].startswith("NOT as expected") and "changed owner data" in m["verdict"]


def test_resume_after_a_final_owner_data_failure_is_never_all_passed(env):
    f = env["home"] / "cache/waveform.bin"
    code = (f"import os; from pathlib import Path; p = Path({str(f)!r}); t = p.stat(); "
            "p.write_bytes(b'EVIL'); os.utime(p, ns=(t.st_atime_ns, t.st_mtime_ns))")
    c = cfg(env, [step("rewrites", code)])
    assert mc.run(c) == 1
    c2 = cfg(env, c.steps, resume=c.out / "manifest.json")                  # nothing left to rerun
    assert mc.run(c2) == 1
    m = manifest(c2)
    assert m["verdict"].startswith("NOT as expected") and "owner_data_unchanged was false" in m["verdict"]


def test_a_stop_that_did_not_touch_owner_data_does_not_taint_the_resume(env, monkeypatch, tmp_path):
    flag = tmp_path / "ok"
    c = cfg(env, [step("s", f"from pathlib import Path; raise SystemExit(0 if Path({str(flag)!r}).exists() else 1)")])
    real = mc.handle_changes

    def interrupted(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(mc, "handle_changes", interrupted)
    assert mc.run(c) == 3
    assert manifest(c)["checks_at_stop"] == {"head_unchanged": True, "repository_unchanged_outside_screenshots": True,
                                              "owner_data_unchanged": True, "models_unchanged": True,
                                              "ignored_outside_screenshots_unchanged": True}
    monkeypatch.setattr(mc, "handle_changes", real)
    flag.write_text("y")
    assert mc.run(cfg(env, c.steps, resume=c.out / "manifest.json")) == 0


@pytest.mark.parametrize("how", ["new", "rewritten"])
def test_an_ignored_file_outside_screenshots_that_changes_stops_the_run(env, tmp_path, how):
    r = env["repo"]
    env["base"] = ignore_in_repo(r, "*.log\n_asr_results.json\n")
    (r / "src/_asr_results.json").write_bytes(b'{"old": 1}')                # the owner's existing file
    marker = tmp_path / "next-ran"
    target = "src/run.log" if how == "new" else "src/_asr_results.json"
    c = cfg(env, [step("writes", WRITE.format(p=target, b=b'{"new": 2}')), step("next", WRITE.format(p=str(marker), b=b"x"))])
    assert mc.run(c) == 3
    m = manifest(c)
    assert "git-ignored files outside docs/screenshots/ changed" in m["stopped"] and target in m["stopped"]
    assert m["steps"][0]["passed"] is False and m["steps"][0]["ignored_changed"] == [target]
    assert (r / target).read_bytes() == b'{"new": 2}'                       # not touched by the tool
    assert not marker.exists() and m["checks_at_stop"]["ignored_outside_screenshots_unchanged"] is False


def test_pytest_steps_write_asr_results_into_the_logs_not_the_repository(env, tmp_path):
    r = env["repo"]
    env["base"] = ignore_in_repo(r, "__pycache__/\ntests/_asr_results.json\n")
    (r / "tests").mkdir()
    (r / "tests/_asr_results.json").write_bytes(b'{"owner": 1}')
    t = tmp_path / "fake_asr"
    t.mkdir()
    (t / "test_asr.py").write_text(
        "import os, json\nfrom pathlib import Path\n"
        "RESULTS = Path(os.environ.get('AIKINZ_ASR_RESULTS') or 'tests/_asr_results.json')\n"
        "def test_records():\n    RESULTS.write_text(json.dumps({'zh': 1}))\n", encoding="utf-8")
    c = cfg(env, [pytest_step("pt", str(t / "test_asr.py"))])
    assert mc.run(c) == 0
    assert (r / "tests/_asr_results.json").read_bytes() == b'{"owner": 1}'
    assert json.loads((c.out / "logs/pt.asr_results.json").read_text()) == {"zh": 1}
    assert manifest(c)["steps"][0]["redirected"] == {"AIKINZ_ASR_RESULTS": "pt.asr_results.json"}


def test_a_failed_studio_check_is_never_read_as_no_studio(env):
    class R:
        returncode, stdout, stderr = 1, "", "Get-CimInstance : Invalid class"
    got = mc.studio_query(lambda *a, **k: R())
    assert got and "could not check" in got[0] and "Invalid class" in got[0]

    def missing(*a, **k):
        raise FileNotFoundError("powershell")
    assert "could not check" in mc.studio_query(missing)[0]
    with pytest.raises(mc.Refused, match="Studio"):
        mc.run(cfg(env, [], studio_running=lambda: mc.studio_query(lambda *a, **k: R())))


@pytest.mark.skipif(sys.platform != "win32", reason="the Studio check uses PowerShell")
def test_the_real_studio_check_finds_a_running_web_server(tmp_path):
    fake = tmp_path / "web_server.py"
    fake.write_text("import time\ntime.sleep(120)\n", encoding="utf-8")
    p = subprocess.Popen([PY, str(fake)])
    try:
        import time
        time.sleep(1)
        found = mc.studio_processes()
        assert any(l.startswith(f"{p.pid} ") and "web_server.py" in l for l in found), found
    finally:
        p.kill()
        p.wait()
    assert not any(l.startswith(f"{p.pid} ") for l in mc.studio_processes())


@pytest.mark.skipif(sys.platform != "win32", reason="job objects are Windows only")
def test_a_process_that_cannot_be_resumed_is_ended_and_not_run(env, monkeypatch, tmp_path):
    marker = tmp_path / "ran"

    class FakeNtdll:
        @staticmethod
        def NtResumeProcess(h):
            return -1073741823                                              # STATUS_UNSUCCESSFUL
    monkeypatch.setattr(mc, "_ntdll", FakeNtdll)
    c = cfg(env, [step("never-resumed", WRITE.format(p=str(marker), b=b"x"), timeout=600)])
    import time
    t = time.time()
    assert mc.run(c) == 1
    assert time.time() - t < 60                                             # not at the step's time limit
    err = manifest(c)["steps"][0]["error"]
    assert "could not resume the process (NTSTATUS 0xC0000001)" in err and not marker.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="job objects are Windows only")
def test_the_steps_processes_end_when_the_tool_itself_is_killed(tmp_path):
    pidfile, ready = tmp_path / "child.pid", tmp_path / "ready"
    tools = Path(mc.__file__).resolve().parent
    driver = tmp_path / "driver.py"
    child_code = f"import os, time; open({pidfile.as_posix()!r}, 'w').write(str(os.getpid())); time.sleep(120)"
    driver.write_text(
        f"import sys, time\nsys.path.insert(0, {tools.as_posix()!r})\nimport m8_closeout as mc\n"
        f"g = mc.start_tracked([sys.executable, '-c', {child_code!r}])\n"
        f"open({ready.as_posix()!r}, 'w').write('x')\ntime.sleep(120)\n", encoding="utf-8")
    tool = subprocess.Popen([PY, str(driver)])
    import time
    try:
        for _ in range(300):
            if ready.exists() and pidfile.exists() and pidfile.read_text():
                break
            time.sleep(0.1)
        child = int(pidfile.read_text())
    except BaseException:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(tool.pid)], capture_output=True)
        raise
    alive = lambda pid: str(pid) in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                                                   capture_output=True, text=True).stdout
    assert alive(child)
    subprocess.run(["taskkill", "/F", "/PID", str(tool.pid)], capture_output=True)   # the tool only, not its tree
    tool.wait()
    for _ in range(50):
        if not alive(child):
            break
        time.sleep(0.2)
    assert not alive(child)


# ── fourth-review fixes: resume after a repository stop, and after a hard kill ──

def test_resume_after_a_repository_safety_stop_is_never_all_passed(env, tmp_path):
    flag = tmp_path / "do-it"
    flag.write_text("y")
    code = (f"from pathlib import Path\nif Path({str(flag)!r}).exists(): Path('src/app.py').write_bytes(b'edited')\n"
            "print('1/1')")
    c = cfg(env, [step("edits-code", code)])
    assert mc.run(c) == 3
    m = manifest(c)
    ch = m["checks_at_stop"]
    assert m["stop_kind"] == "safety" and ch["owner_data_unchanged"] and ch["models_unchanged"]   # owner data fine
    assert ch["repository_unchanged_outside_screenshots"] is False
    sh(env["repo"], "checkout", "--", "src/app.py")                                # the owner puts it back
    flag.unlink()
    c2 = cfg(env, c.steps, resume=c.out / "manifest.json")
    assert mc.run(c2) == 1
    m = manifest(c2)
    assert m["failed_steps"] == [] and m["verdict"].startswith("NOT as expected") and "safety stop" in m["verdict"]


def test_a_ctrl_c_stop_keeps_its_kind_and_does_not_taint(env, monkeypatch):
    c = cfg(env, [step("s", "print('1/1')")])
    real = mc.handle_changes

    def interrupted(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(mc, "handle_changes", interrupted)
    assert mc.run(c) == 3 and manifest(c)["stop_kind"] == "interrupted"
    monkeypatch.setattr(mc, "handle_changes", real)
    assert mc.run(cfg(env, c.steps, resume=c.out / "manifest.json")) == 0


KILL_DRIVER = """import json, sys
from pathlib import Path
a = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
sys.path.insert(0, a["tests"])
import test_m8_closeout_tool as t
e = {k: Path(v) if k in ("repo", "home", "tmp") else v for k, v in a["env"].items()}
mc = t.mc
c = t.cfg(e, [t.step("slow", a["code"], timeout=300)], out=Path(a["out"]))
mc.run(c)
"""


@pytest.mark.skipif(sys.platform != "win32", reason="hard kill via taskkill")
@pytest.mark.parametrize("what", ["ignored", "owner"])
def test_resume_after_a_hard_kill_finds_what_the_killed_step_changed(env, tmp_path, what):
    import time
    r = env["repo"]
    env["base"] = ignore_in_repo(r, "_asr_results.json\n")
    (r / "src/_asr_results.json").write_bytes(b'{"old": 1}')
    target = (r / "src/_asr_results.json") if what == "ignored" else (env["home"] / "media/extra.mp4")
    flag, done = tmp_path / "do-it", tmp_path / "written"
    flag.write_text("y")
    code = (f"import time\nfrom pathlib import Path\nif Path({flag.as_posix()!r}).exists():\n"
            f"    Path({target.as_posix()!r}).write_bytes(b'KILLED STEP')\n"
            f"    Path({done.as_posix()!r}).write_text('x')\n    time.sleep(120)\nprint('1/1')")
    out = tmp_path / "out"
    args = tmp_path / "args.json"
    args.write_text(json.dumps({"tests": str(Path(__file__).parent), "code": code, "out": str(out),
                                "env": {k: str(v) for k, v in env.items() if k != "files"}}), encoding="utf-8")
    drv = tmp_path / "drv.py"
    drv.write_text(KILL_DRIVER, encoding="utf-8")
    tool = subprocess.Popen([PY, str(drv), str(args)])
    try:
        for _ in range(600):
            if done.exists():
                break
            time.sleep(0.1)
        assert done.exists()
    finally:
        subprocess.run(["taskkill", "/F", "/PID", str(tool.pid)], capture_output=True)     # a hard kill
        tool.wait()
    m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert "stopped" not in m and m["steps"][0]["status"] == "running"                   # no stop record
    flag.unlink()
    c2 = cfg(env, [step("slow", code, timeout=300)], out=out, resume=out / "manifest.json")
    assert mc.run(c2) == 1
    m = manifest(c2)
    key = "ignored_outside_screenshots_unchanged" if what == "ignored" else "owner_data_unchanged"
    assert m["earlier_stops"][0]["stop_kind"] == "died" and m["earlier_stops"][0]["checks_at_stop"][key] is False
    assert m["failed_steps"] == [] and m["verdict"].startswith("NOT as expected") and f"{key} was false" in m["verdict"]


def test_resume_after_a_hard_kill_that_changed_nothing_can_pass(env, tmp_path):
    c = cfg(env, [step("s", "print('1/1')")])
    assert mc.run(c) == 0
    m = manifest(c)                                          # make it look like a part that died mid-step
    for k in mc.RESULT_KEYS:
        m.pop(k, None)
    m["steps"][0]["status"], m["steps"][0]["passed"] = "running", None
    (c.out / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    assert mc.run(cfg(env, c.steps, resume=c.out / "manifest.json")) == 0
    assert manifest(c)["earlier_stops"][0]["stop_kind"] == "died"


# ── resume-review fixes: repository changes at a Ctrl+C or error stop, and at a hard kill ──

def edit_code_step(flag, what):
    act = ("Path('src/app.py').write_bytes(b'edited')" if what == "edit" else
           "import subprocess; subprocess.run(['git', 'commit', '-qam', 'x', '--allow-empty'], check=True)")
    return step("edits", f"from pathlib import Path\nif Path({flag.as_posix()!r}).exists():\n    {act}\nprint('1/1')")


@pytest.mark.parametrize("what", ["edit", "commit"])
@pytest.mark.parametrize("how", [KeyboardInterrupt, OSError])
def test_a_repository_change_at_a_non_safety_stop_taints_the_resume(env, monkeypatch, tmp_path, what, how):
    flag = tmp_path / "do-it"
    flag.write_text("y")
    c = cfg(env, [edit_code_step(flag, what)])

    def stop(*a, **k):
        raise how("stopped")
    monkeypatch.setattr(mc, "handle_changes", stop)
    assert mc.run(c) == 3
    m = manifest(c)
    key = "repository_unchanged_outside_screenshots" if what == "edit" else "head_unchanged"
    assert m["stop_kind"] in ("interrupted", "error") and m["checks_at_stop"][key] is False
    monkeypatch.undo()
    if what == "edit":
        sh(env["repo"], "checkout", "--", "src/app.py")                      # the owner puts it back
    else:
        sh(env["repo"], "reset", "-q", "--hard", env["base"])
    flag.unlink()
    c2 = cfg(env, c.steps, resume=c.out / "manifest.json")
    assert mc.run(c2) == 1
    m = manifest(c2)
    assert m["failed_steps"] == [] and m["verdict"].startswith("NOT as expected") and f"{key} was false" in m["verdict"]


def test_a_screenshot_only_change_at_a_ctrl_c_stop_does_not_taint(env, monkeypatch):
    c = cfg(env, [step("s", WRITE.format(p="docs/screenshots/phase3/older.png", b=b"NEW") + "; print('1/1')")])

    def stop(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(mc, "handle_changes", stop)
    assert mc.run(c) == 3
    assert manifest(c)["checks_at_stop"]["repository_unchanged_outside_screenshots"] is True
    monkeypatch.undo()
    sh(env["repo"], "checkout", "--", "docs/screenshots/phase3/older.png")
    assert mc.run(cfg(env, c.steps, resume=c.out / "manifest.json")) == 0


@pytest.mark.parametrize("what", ["edit", "commit"])
def test_a_killed_part_that_changed_the_repository_is_recorded_before_the_refusal(env, tmp_path, what):
    flag = tmp_path / "do-it"
    flag.write_text("y")
    c = cfg(env, [edit_code_step(flag, what)])
    assert mc.run(c) == 3                                     # (a safety stop) - now make it look like a kill
    m = manifest(c)
    for k in mc.STOP_KEYS + ("stop_kind",):
        m.pop(k, None)
    m["steps"][0]["status"] = "running"
    (c.out / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    c2 = cfg(env, c.steps, resume=c.out / "manifest.json")
    with pytest.raises(mc.Refused):                          # the worktree or HEAD is not as it was
        mc.run(c2)
    m = manifest(c)
    key = "repository_unchanged_outside_screenshots" if what == "edit" else "head_unchanged"
    assert m["stop_kind"] == "died" and m["checks_at_stop"][key] is False
    if what == "edit":
        sh(env["repo"], "checkout", "--", "src/app.py")
    else:
        sh(env["repo"], "reset", "-q", "--hard", env["base"])
    flag.unlink()
    assert mc.run(cfg(env, c.steps, resume=c.out / "manifest.json")) == 1
    m = manifest(c)
    assert len(m["earlier_stops"]) == 1 and m["earlier_stops"][0]["stop_kind"] == "died"   # recorded once
    assert m["verdict"].startswith("NOT as expected") and f"{key} was false" in m["verdict"]


@pytest.mark.skipif(sys.platform != "win32", reason="hard kill via taskkill")
def test_a_real_hard_kill_after_a_code_edit_taints_the_resume(env, tmp_path):
    import time
    flag, done = tmp_path / "do-it", tmp_path / "written"
    flag.write_text("y")
    code = (f"import time\nfrom pathlib import Path\nif Path({flag.as_posix()!r}).exists():\n"
            f"    Path('src/app.py').write_bytes(b'edited')\n    Path({done.as_posix()!r}).write_text('x')\n"
            "    time.sleep(120)\nprint('1/1')")
    out = tmp_path / "out"
    args = tmp_path / "args.json"
    args.write_text(json.dumps({"tests": str(Path(__file__).parent), "code": code, "out": str(out),
                                "env": {k: str(v) for k, v in env.items() if k != "files"}}), encoding="utf-8")
    drv = tmp_path / "drv.py"
    drv.write_text(KILL_DRIVER, encoding="utf-8")
    tool = subprocess.Popen([PY, str(drv), str(args)])
    try:
        for _ in range(600):
            if done.exists():
                break
            time.sleep(0.1)
        assert done.exists()
    finally:
        subprocess.run(["taskkill", "/F", "/PID", str(tool.pid)], capture_output=True)
        tool.wait()
    c2 = cfg(env, [step("slow", code, timeout=300)], out=out, resume=out / "manifest.json")
    with pytest.raises(mc.Refused, match="not clean"):
        mc.run(c2)
    sh(env["repo"], "checkout", "--", "src/app.py")
    flag.unlink()
    assert mc.run(c2) == 1
    m = manifest(c2)
    assert m["verdict"].startswith("NOT as expected") and "repository_unchanged_outside_screenshots was false" in m["verdict"]


# ── c2932ba: P2_max_ms as a known open issue of the perf step ──

def two_gates_failed():
    return json.dumps({"gates": {"P2_max_ms": {"value": 303.3, "threshold": 100, "pass": False},
                                 "P2_p95_ms": {"value": 80.0, "threshold": 50, "pass": False}, "_kind": "gate"}})


def test_the_real_list_expects_only_p2_max_from_the_perf_step():
    assert mc.EXPECTED_FAILURES["perf-m8_perf-headed"] == {"failed_gates": ["P2_max_ms"]}
    assert "perf-m8_perf-headed" in mc.EXPECTED_OUTCOMES


def test_a_failed_p2_max_alone_is_an_expected_outcome_but_still_a_failure(env):
    c = cfg(env, [perf_step(WRITE.format(p=PERF_FILE, b=gates(False).encode()))],
            expected_failures={"perf": {"failed_gates": ["P2_max_ms"]}})
    assert mc.run(c) == 1                                   # still a failure, never a pass
    m = manifest(c)
    assert m["failed_steps"] == ["perf"] and m["steps"][0]["passed"] is False
    assert m["verdict"] == "only the expected outcomes failed: perf" and m["unexpected_failures"] == []


def test_another_failed_gate_besides_p2_max_is_unexpected(env):
    c = cfg(env, [perf_step(WRITE.format(p=PERF_FILE, b=two_gates_failed().encode()))],
            expected_failures={"perf": {"failed_gates": ["P2_max_ms"]}})
    assert mc.run(c) == 1
    m = manifest(c)
    assert m["unexpected_failures"] == ["perf"] and m["verdict"].startswith("NOT as expected")


def test_a_perf_step_with_no_gates_read_is_never_expected(env):
    c = cfg(env, [perf_step("print('no file')")], expected_failures={"perf": {"failed_gates": ["P2_max_ms"]}})
    assert mc.run(c) == 1
    assert manifest(c)["unexpected_failures"] == ["perf"]


@pytest.mark.parametrize("code", [1, 3])
def test_a_perf_step_that_crashed_is_never_expected(env, code):
    code = WRITE.format(p=PERF_FILE, b=gates(False).encode()) + f"; raise SystemExit({code})"
    c = cfg(env, [perf_step(code)], expected_failures={"perf": {"failed_gates": ["P2_max_ms"]}})
    assert mc.run(c) == 1
    assert manifest(c)["unexpected_failures"] == ["perf"]


def test_a_failed_gate_in_a_step_that_does_not_expect_it_is_unexpected(env):
    c = cfg(env, [perf_step(WRITE.format(p=PERF_FILE, b=gates(False).encode()))],
            expected_failures={"perf": {"failed_gates": ["P2_p95_ms"]}})
    assert mc.run(c) == 1
    assert manifest(c)["unexpected_failures"] == ["perf"]
