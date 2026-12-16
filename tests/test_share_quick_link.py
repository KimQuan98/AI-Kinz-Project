"""tools/share_quick_link.py: the port preflight and the host it is made for.

When the port is already taken (for example by a Studio that is still running), nothing may be started: no
cloudflared, and no second server whose start-up would mark that server's running jobs as interrupted before its
own port check.

The preflight, the tunnel's target and the address the child server binds (AIKINZ_HOST) must be one and the same
address, IPv4 or IPv6 loopback. Any other address (a wildcard, a LAN address, a name such as "localhost") is
refused before anything starts, never checked on 127.0.0.1 while the server binds elsewhere.
"""
import importlib.util
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _ipv6_loopback_available():
    if not socket.has_ipv6:
        return False
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as s:
            s.bind(("::1", 0))
        return True
    except OSError:
        return False


needs_ipv6 = pytest.mark.skipif(not _ipv6_loopback_available(), reason="no IPv6 loopback on this machine")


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


class Started:
    def __init__(self):
        self.calls, self.envs, self.checked = [], [], []


@pytest.fixture
def started(tool, monkeypatch, tmp_path):
    exe = tmp_path / "cloudflared.exe"
    exe.write_bytes(b"")
    st = Started()

    def popen(argv, **kw):
        st.calls.append(argv)
        st.envs.append(kw.get("env"))
        return FakeProc(argv, **kw)

    real_check = tool.serving.port_in_use

    def port_in_use(host, port):
        st.checked.append((host, port))
        return real_check(host, port)

    monkeypatch.setattr(tool.subprocess, "Popen", popen)
    monkeypatch.setattr(tool.serving, "port_in_use", port_in_use)
    monkeypatch.delenv("AIKINZ_HOST", raising=False)

    def run(port, *extra):
        monkeypatch.setattr(sys, "argv", ["share_quick_link.py", "--port", str(port), "--cloudflared", str(exe),
                                          *extra])
        return tool.main()
    st.run = run
    return st


def held_port(host="127.0.0.1"):
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    s = socket.socket(family, socket.SOCK_STREAM)
    s.bind((host, 0))
    s.listen()
    return s, s.getsockname()[1]


def free_port(host="127.0.0.1"):
    s, port = held_port(host)
    s.close()
    return port


def test_port_in_use_starts_nothing(started, capsys):
    s, port = held_port()
    try:
        code = started.run(port)
    finally:
        s.close()
    assert started.calls == []
    assert code != 0
    assert f"Port {port} is already in use" in capsys.readouterr().err


def test_free_port_starts_the_tunnel_then_the_server(started):
    port = free_port()
    assert started.run(port) == 0
    assert len(started.calls) == 2
    assert started.calls[0][1:] == ["tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"]
    assert started.calls[1][1:] == ["web_server.py"]


def test_the_default_host_is_one_address_throughout(started):
    port = free_port()
    assert started.run(port) == 0
    assert started.checked == [("127.0.0.1", port)]
    assert started.calls[0][-1] == f"http://127.0.0.1:{port}"
    assert started.envs[1]["AIKINZ_HOST"] == "127.0.0.1"
    assert started.envs[1]["AIKINZ_PORT"] == str(port)


@pytest.mark.parametrize("given", ["127.0.0.1", "127.0.0.2"])
def test_a_configured_ipv4_loopback_is_one_address_throughout(started, monkeypatch, given):
    monkeypatch.setenv("AIKINZ_HOST", given)
    port = free_port()
    assert started.run(port) == 0
    assert started.checked == [(given, port)]
    assert started.calls[0][-1] == f"http://{given}:{port}"
    assert started.envs[1]["AIKINZ_HOST"] == given


@needs_ipv6
@pytest.mark.parametrize("given", ["::1", "[::1]", "0:0:0:0:0:0:0:1"])
def test_a_configured_ipv6_loopback_is_one_address_throughout(started, monkeypatch, given):
    monkeypatch.setenv("AIKINZ_HOST", given)
    port = free_port("::1")
    assert started.run(port) == 0
    assert started.checked == [("::1", port)]
    assert started.calls[0][-1] == f"http://[::1]:{port}"
    assert started.envs[1]["AIKINZ_HOST"] == "::1"


@needs_ipv6
def test_the_host_option_overrides_the_environment(started, monkeypatch):
    monkeypatch.setenv("AIKINZ_HOST", "127.0.0.1")
    port = free_port("::1")
    assert started.run(port, "--host", "::1") == 0
    assert started.checked == [("::1", port)]
    assert started.calls[0][-1] == f"http://[::1]:{port}"
    assert started.envs[1]["AIKINZ_HOST"] == "::1"


@needs_ipv6
def test_an_occupied_ipv6_port_starts_nothing(started, monkeypatch, capsys):
    monkeypatch.setenv("AIKINZ_HOST", "::1")
    s, port = held_port("::1")
    try:
        code = started.run(port)
    finally:
        s.close()
    assert code != 0
    assert started.checked == [("::1", port)]
    assert started.calls == []
    assert f"Port {port} is already in use" in capsys.readouterr().err


@pytest.mark.parametrize("given", ["0.0.0.0", "::", "[::]", "192.168.1.10", "10.0.0.5", "localhost", "studio.lan",
                                   "", " ", "[::1", "::1]", "127.0.0.1:5000", "fe80::1"])
def test_an_unsupported_host_starts_nothing(started, monkeypatch, capsys, given):
    monkeypatch.setenv("AIKINZ_HOST", given)
    code = started.run(free_port())
    assert code != 0
    assert started.calls == []
    assert started.checked == []
    assert "loopback" in capsys.readouterr().err
