"""tools/share_quick_link.py: the port preflight. When the port is already taken (for example by a Studio that is
still running), nothing may be started: no cloudflared, and no second server whose start-up would mark that
server's running jobs as interrupted before its own port check."""
import importlib.util
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def tool():
    spec = importlib.util.spec_from_file_location("share_quick_link", ROOT / "tools" / "share_quick_link.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeProc:
    def __init__(self, argv, **kw):
        self.argv, self.kw = argv, kw
        self.stdout = iter(["INF |  https://abc-def.trycloudflare.com  |\n"])
        self.terminated = False

    def poll(self):
        return 0 if self.terminated else None

    def wait(self, timeout=None):
        self.terminated = True
        return 0

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.terminated = True


@pytest.fixture
def started(tool, monkeypatch, tmp_path):
    exe = tmp_path / "cloudflared.exe"
    exe.write_bytes(b"")
    calls = []

    def popen(argv, **kw):
        calls.append(argv)
        return FakeProc(argv, **kw)

    monkeypatch.setattr(tool.subprocess, "Popen", popen)
    monkeypatch.delenv("AIKINZ_HOST", raising=False)

    def run(port):
        monkeypatch.setattr(sys, "argv", ["share_quick_link.py", "--port", str(port), "--cloudflared", str(exe)])
        return tool.main()
    return run, calls


def held_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    return s, s.getsockname()[1]


def test_port_in_use_starts_nothing(started, capsys):
    run, calls = started
    s, port = held_port()
    try:
        code = run(port)
    finally:
        s.close()
    assert calls == []
    assert code != 0
    assert f"Port {port} is already in use" in capsys.readouterr().err


def test_free_port_starts_the_tunnel_then_the_server(started):
    run, calls = started
    s, port = held_port()
    s.close()
    assert run(port) == 0
    assert len(calls) == 2
    assert calls[0][1:] == ["tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"]
    assert calls[1][1:] == ["web_server.py"]
