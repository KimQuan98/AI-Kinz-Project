"""
S7-F2: tools/run_audits.py must finish (exit 0) when --out is a relative path.

At S7 (2026-12-16) `run_audits.py --out docs/audits/m8-s7-audit-pre-relock.json`
wrote the JSON and then exited 1: the closing summary print called
`a.out.relative_to(ROOT)`, which raises ValueError for a relative path.

The audit steps themselves (npm, pip-audit, GitHub) are replaced by stubs here:
this test is only about how --out is handled, and it needs no network.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_audits  # noqa: E402


@pytest.fixture
def stubbed(monkeypatch, tmp_path):
    venv = tmp_path / "audit-venv"
    py = run_audits.venv_python(venv)
    py.parent.mkdir(parents=True)
    py.write_text("")

    def fake_run(cmd, *a, **k):
        if "--version" in cmd:
            return 0, f"pip-audit {run_audits.PIP_AUDIT_VERSION}\n", ""
        return 0, "", ""

    monkeypatch.setattr(run_audits, "run", fake_run)
    monkeypatch.setattr(run_audits, "resolve_ai", lambda py, tmp: ({"exit_code": 1}, None))
    monkeypatch.setattr(run_audits, "npm_audit",
                        lambda: {"whole_tree": {"vulnerabilities": {}}, "omit_dev": {"vulnerabilities": {}}})
    monkeypatch.setattr(run_audits, "pip_audit", lambda py, args: {})
    monkeypatch.setattr(run_audits, "manual_github", lambda installed: {"checked": []})
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setattr(run_audits, "ROOT", root)
    monkeypatch.chdir(root)
    return venv, root


def run_main(monkeypatch, venv, out):
    monkeypatch.setattr(sys, "argv", ["run_audits.py", "--venv", str(venv), "--out", str(out)])
    return run_audits.main()


def test_relative_out_inside_root(monkeypatch, capsys, stubbed):
    venv, root = stubbed
    rel = Path("docs") / "audits" / "x.json"
    assert run_main(monkeypatch, venv, rel) == 0
    assert (root / rel).is_file()
    json.loads((root / rel).read_text(encoding="utf-8"))
    printed = json.loads(capsys.readouterr().out)
    assert Path(printed["out"]) == rel


def test_out_outside_root(monkeypatch, capsys, stubbed, tmp_path):
    venv, root = stubbed
    out = tmp_path / "elsewhere" / "x.json"
    assert run_main(monkeypatch, venv, out) == 0
    assert out.is_file()
    printed = json.loads(capsys.readouterr().out)
    assert Path(printed["out"]) == out.resolve()
