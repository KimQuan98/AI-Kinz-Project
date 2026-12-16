"""
Share the studio through a Cloudflare quick tunnel (a temporary https://<random>.trycloudflare.com link).

Starts `cloudflared tunnel --url http://<host>:<port>`, reads the link it is given, then starts web_server.py with
AIKINZ_PUBLIC_ORIGINS set to that link, and AIKINZ_HOST and AIKINZ_PORT set to the same host and port (and
AIKINZ_DATA_DIR if --data-dir is given). Ctrl+C stops both.

The host is --host, else AIKINZ_HOST, else 127.0.0.1, and must be a loopback address: IPv4 (127.0.0.1) or IPv6
(::1). The port check, the tunnel's target and the server's bind address are that one address. Anything else (a
wildcard such as 0.0.0.0, a LAN address, a name such as localhost) is refused before anything starts.

Anyone with the link can open the sign-in page and register an account (approved by the owner); after that the
usual sign-in and per-user ownership checks apply. Accounts are kept in aikinz_users.db in the project folder (or
AIKINZ_USERS_DB), not in the data folder, so --data-dir does not separate them. See docs/SHARING.md.

The link changes every time. A quick tunnel has no access control: anyone with the link reaches the sign-in page.
Cloudflare limits one upload to 100 MB. Do not run a second server on the same data folder as one already running:
on start-up the server marks running jobs as interrupted. So the port is checked first, and if it is taken (for
example by a Studio that is still running) nothing is started.

Usage:  .venv\\Scripts\\python tools\\share_quick_link.py [--port 5000] [--host 127.0.0.1] [--data-dir PATH]
                                                    [--cloudflared PATH]
"""
import argparse
import ipaddress
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from studio_api import serving  # noqa: E402
LINK = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
DEFAULT_EXE = r"C:\Program Files (x86)\cloudflared\cloudflared.exe"


def find_cloudflared(given):
    for c in (given, shutil.which("cloudflared"), DEFAULT_EXE):
        if c and Path(c).is_file():
            return c
    sys.exit("cloudflared not found. Install it (winget install Cloudflare.cloudflared) or pass --cloudflared.")


def loopback_host(given):
    """The canonical loopback address for `given` ("127.0.0.1", "::1", "[::1]"), or None for anything else."""
    h = given.strip()
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return None
    return ip.compressed if ip.is_loopback else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5000)
    ap.add_argument("--host", help="loopback address to serve on (default: AIKINZ_HOST, else 127.0.0.1)")
    ap.add_argument("--data-dir", help="a separate data folder (default: the usual one, %%USERPROFILE%%\\.aikinz)")
    ap.add_argument("--cloudflared")
    a = ap.parse_args()

    given = a.host if a.host is not None else os.environ.get("AIKINZ_HOST", "127.0.0.1")
    host = loopback_host(given)
    if host is None:
        print(f"Cannot share on host {given!r}: only a loopback address (127.0.0.1 or ::1) is supported, so the port"
              f" check, the tunnel and the server use one address. Nothing was started.", file=sys.stderr)
        return 2
    target = f"http://[{host}]:{a.port}" if ":" in host else f"http://{host}:{a.port}"

    # Preflight, before anything is started: web_server.py checks its port only after the app is initialised.
    try:
        taken = serving.port_in_use(host, a.port)
    except serving.HostError as e:
        print(f"Cannot use port {a.port}: {e}", file=sys.stderr)
        return 1
    if taken:
        print(f"Port {a.port} is already in use, probably by an AI Kinz Studio that is still running. Stop it first"
              f" (or use another --port). Nothing was started.", file=sys.stderr)
        return 1

    tunnel = subprocess.Popen([find_cloudflared(a.cloudflared), "tunnel", "--no-autoupdate", "--url", target],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                              errors="replace")
    found = threading.Event()
    link = []

    def read():                                    # keep draining the output so cloudflared never blocks
        for line in tunnel.stdout:
            m = LINK.search(line)
            if m and not link:
                link.append(m.group(0)); found.set()
            if " ERR " in line:
                print("cloudflared:", line.rstrip(), flush=True)
        found.set()

    threading.Thread(target=read, daemon=True).start()
    if not found.wait(60) or not link:
        tunnel.terminate()
        print("No link from cloudflared within 60 s.", file=sys.stderr)
        return 1

    env = dict(os.environ, AIKINZ_PUBLIC_ORIGINS=link[0], AIKINZ_HOST=host, AIKINZ_PORT=str(a.port))
    if a.data_dir:
        env["AIKINZ_DATA_DIR"] = a.data_dir
    server = subprocess.Popen([sys.executable, "web_server.py"], cwd=ROOT, env=env)
    print(f"\n  Share this link: {link[0]}\n  (it may take up to a minute to start working; Ctrl+C stops sharing)\n",
          flush=True)
    try:
        return server.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        for p in (server, tunnel):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()


if __name__ == "__main__":
    sys.exit(main())
