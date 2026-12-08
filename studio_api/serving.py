"""Starting the web server safely on Windows.

Werkzeug binds its listening socket with SO_REUSEADDR. On Windows that lets a
SECOND server bind a port that is already listening: both processes then accept
connections, and the browser can reach either one. After the S4 UI follow-up
the owner's browser reached a server started before the new code (it rejected
the new per-track transcription fields) while a newer server listened on the
same port. On Windows the listening socket is therefore bound with
SO_EXCLUSIVEADDRUSE: a second server cannot share the port (it stops with
"Port … is in use"), and a running server cannot be joined by another.
Other systems do not have this problem (SO_REUSEADDR only reuses TIME_WAIT
ports there) and are left alone.
"""
from __future__ import annotations

import errno
import os
import socket
import subprocess
import sys
from pathlib import Path


def use_exclusive_port(server_cls=None) -> bool:
    """Make `server_cls` (default: werkzeug's BaseWSGIServer) bind exclusively on Windows. True if changed."""
    if sys.platform != "win32" or not hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        return False
    if server_cls is None:
        from werkzeug.serving import BaseWSGIServer as server_cls
    if getattr(server_cls, "_aikinz_exclusive", False):
        return True
    original = server_cls.server_bind

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        original(self)

    server_cls.allow_reuse_address = False
    server_cls.server_bind = server_bind
    server_cls._aikinz_exclusive = True
    return True


class HostError(ValueError):
    """AIKINZ_HOST / AIKINZ_PORT cannot be listened on, for a reason other than another server holding the port."""


def address_for(host: str, port: int) -> tuple[int, tuple]:
    """(family, sockaddr) the server will listen on, chosen as werkzeug chooses it: an IPv6 address when the host
    contains ':', otherwise IPv4 (a name such as "localhost" is looked up in that family)."""
    family = socket.AF_INET6 if ":" in host and socket.has_ipv6 else socket.AF_INET
    try:
        infos = socket.getaddrinfo(host, port, family, socket.SOCK_STREAM, socket.IPPROTO_TCP, socket.AI_PASSIVE)
    except (socket.gaierror, UnicodeError) as e:
        kind = "an IPv6" if family == socket.AF_INET6 else "an IPv4"
        raise HostError(f"{host!r} is not {kind} address or a name this computer can look up ({e})") from None
    return family, infos[0][4]


def port_in_use(host: str, port: int) -> bool:
    """True if another socket already holds host:port (checked with an exclusive bind on Windows), for an IPv4
    or an IPv6 host. Raises HostError when the address cannot be listened on at all (not a local address, an
    unknown name), so that is never reported as "port in use"."""
    family, addr = address_for(host, port)
    s = socket.socket(family, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s.bind(addr)
        return False
    except OSError as e:
        if e.errno == errno.EADDRINUSE:
            return True
        raise HostError(f"cannot listen on {host!r} port {port}: {e.strerror or e}") from None
    finally:
        s.close()


def code_version(root: Path) -> str:
    """The checkout's commit (with "+changes" when files differ from it), for the start-up line."""
    try:
        out = subprocess.run(["git", "describe", "--always", "--dirty=+changes"], cwd=str(root),
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def startup_line(root: Path, host: str, port: int) -> str:
    shown = f"[{host}]" if ":" in host else host                     # an IPv6 address in a URL
    return (f"  AI Kinz Studio  ->  http://{shown}:{port}/studio\n"
            f"  process {os.getpid()} · code {code_version(root)} · {root}")
