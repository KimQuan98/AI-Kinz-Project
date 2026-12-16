"""
Dependency and vulnerability audits (PHASE3_M8_PLAN.md §12; M8 S2, re-run at S7).

    .venv\\Scripts\\python tools\\run_audits.py --setup     # once: make the audit environment
    .venv\\Scripts\\python tools\\run_audits.py             # run, write docs/audits/m8-audit.json

pip-audit runs from a SEPARATE, version-pinned audit environment (Q5), never
from the application's .venv: by default %USERPROFILE%\\.aikinz-audit\\
pip-audit-<version>, made by --setup with `pip install pip-audit==<version>`.
Nothing is installed into the application's .venv.

Automated (only what the tools printed goes into the `pip_audit` and `npm`
sections):
  1. npm audit --json in frontend/, the whole tree and --omit=dev
  2. pip-audit of the installed packages: --path .venv/Lib/site-packages
  3. pip-audit of requirements-ai.txt (optional; not installed). It has
     unpinned specifiers, so it is first RESOLVED with
     `pip install --dry-run --ignore-installed --report` in the audit
     environment (nothing is installed anywhere), and the resolved pins are
     audited with --no-deps --disable-pip
  4. pip-audit of requirements-asr.lock.txt --require-hashes --disable-pip
  Each pip-audit run uses both vulnerability services, PyPI and OSV.

Manual (kept apart, in `manual_github_advisories`): the upstream repository's
published GitHub Security advisories, read through the GitHub REST API
(GET /repos/<owner>/<repo>/security-advisories), for filelock, the packages a
re-lock moves, and the direct pins of requirements.txt and the ASR ROOTS that
have a GitHub repository. Every other installed package is listed as "not
checked manually". An advisory found only here is never reported as detected
by pip-audit.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.metadata as md
import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import lock_asr  # noqa: E402  (ROOTS)

PIP_AUDIT_VERSION = "2.10.1"
DEFAULT_VENV = Path.home() / ".aikinz-audit" / f"pip-audit-{PIP_AUDIT_VERSION}"
OUT = ROOT / "docs" / "audits" / "m8-audit.json"
SERVICES = ("pypi", "osv")
UA = {"User-Agent": "aikinz-audit"}

# Where an upstream changelog is read for an advisory that affects a version we
# install or lock (raw file in the repository's default branch).
CHANGELOGS = {"tox-dev/filelock": "docs/changelog.rst"}


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def run(cmd, cwd=None, timeout=1800):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def setup(venv: Path) -> None:
    if not venv_python(venv).exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    subprocess.run([str(venv_python(venv)), "-m", "pip", "install", "--disable-pip-version-check",
                    f"pip-audit=={PIP_AUDIT_VERSION}"], check=True)


def get_json(url: str):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r), dict(r.headers)


def get_text(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read().decode("utf-8", "replace")


# -- automated -----------------------------------------------------------------
def npm_audit() -> dict:
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    out = {"npm_version": run([npm, "--version"])[1].strip(), "node_version": run(["node", "--version"])[1].strip()}
    for key, extra in (("whole_tree", []), ("omit_dev", ["--omit=dev"])):
        cmd = [npm, "audit", "--json", *extra]
        rc, so, se = run(cmd, cwd=ROOT / "frontend")
        data = json.loads(so)
        out[key] = {"command": "npm " + " ".join(cmd[1:]), "exit_code": rc,
                    "vulnerabilities": data.get("metadata", {}).get("vulnerabilities"),
                    "dependencies": data.get("metadata", {}).get("dependencies"),
                    "advisories": data.get("vulnerabilities", {})}
    return out


def pip_audit(py: Path, args: list) -> dict:
    """One pip-audit invocation per service; the JSON exactly as pip-audit printed it."""
    res = {}
    for svc in SERVICES:
        cmd = [str(py), "-m", "pip_audit", *args, "-s", svc, "-f", "json", "--progress-spinner", "off"]
        rc, so, se = run(cmd)
        try:
            printed = json.loads(so)
        except json.JSONDecodeError:
            printed = None
        vulns = [] if printed is None else [
            {"name": d["name"], "version": d.get("version"), "vulns": d["vulns"]}
            for d in printed.get("dependencies", []) if d.get("vulns")]
        res[svc] = {"command": "pip-audit " + " ".join(cmd[3:]), "exit_code": rc,
                    "packages_audited": None if printed is None else len(printed.get("dependencies", [])),
                    "skipped": None if printed is None else [d for d in printed.get("dependencies", []) if d.get("skip_reason")],
                    "advisory_count": sum(len(v["vulns"]) for v in vulns), "packages_with_advisories": vulns,
                    "stderr_tail": se.strip().splitlines()[-5:] if printed is None or rc not in (0, 1) else []}
    return res


def resolve_ai(py: Path, tmp: Path) -> tuple[dict, Path]:
    rep = tmp / "ai_report.json"
    cmd = [str(py), "-m", "pip", "install", "--dry-run", "--ignore-installed", "--disable-pip-version-check",
           "--quiet", "--report", str(rep), "-r", str(ROOT / "requirements-ai.txt")]
    rc, so, se = run(cmd, cwd=ROOT, timeout=3600)
    info = {"command": "pip " + " ".join(cmd[3:]).replace(str(rep), "<report>").replace(str(ROOT) + "\\", ""),
            "exit_code": rc, "resolved": []}
    pins = tmp / "ai_resolved.txt"
    if rc == 0:
        data = json.loads(rep.read_text(encoding="utf-8"))
        info["resolved"] = sorted(f"{i['metadata']['name']}=={i['metadata']['version']}" for i in data["install"])
        pins.write_text("\n".join(info["resolved"]) + "\n", encoding="utf-8")
    else:
        info["stderr_tail"] = se.strip().splitlines()[-10:]
    return info, pins


# -- manual: upstream GitHub Security advisories -----------------------------------
def requirement_pins() -> dict:
    """Direct pins of requirements.txt and the ASR ROOTS: canonical name -> (display name, pinned version, source)."""
    out = {}
    for raw in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if "==" in line:
            name, ver = line.split("==", 1)
            name = re.sub(r"\[.*\]", "", name).strip()
            out[canonical(name)] = (name, ver.strip(), "requirements.txt")
    for r in lock_asr.ROOTS:
        name, ver = r.split("==", 1)
        out.setdefault(canonical(name), (name, ver, "ASR ROOTS"))
    return out


def asr_locked() -> dict:
    out = {}
    for raw in (ROOT / "requirements-asr.lock.txt").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9_.\-]+)==(\S+) ", raw)
        if m:
            out[canonical(m.group(1))] = m.group(2)
    return out


def github_repo(name: str) -> str | None:
    try:
        info = get_json(f"https://pypi.org/pypi/{canonical(name)}/json")[0]["info"]
    except urllib.error.HTTPError:
        return None
    urls = list((info.get("project_urls") or {}).values()) + [info.get("home_page") or ""]
    for u in urls:
        m = re.match(r"https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/|$|#)", u or "")
        if m:
            return f"{m.group(1)}/{m.group(2)}"
    return None


def spec_of(rng: str) -> SpecifierSet | None:
    s = ",".join(p.strip().replace(" ", "") for p in rng.split(","))
    s = re.sub(r"(^|,)=(?!=)", r"\1==", s)
    try:
        return SpecifierSet(s)
    except InvalidSpecifier:
        return None


def affects(rng: str, version: str | None) -> bool | None:
    if not version:
        return None
    sp = spec_of(rng)
    return None if sp is None else Version(version) in sp


def at_or_after_patched(patched: str | None, version: str | None) -> bool:
    """True when `version` is at or after a single patched version ("2.4.0" or ">= 2.4.0")."""
    m = re.fullmatch(r"\s*(?:>=\s*)?(\d[\w.]*)\s*", patched or "")
    if not (m and version):
        return False
    try:
        return Version(version) >= Version(m.group(1))
    except Exception:
        return False


def changelog_entry(repo: str, version: str) -> str | None:
    path = CHANGELOGS.get(repo)
    if not path:
        return None
    if not hasattr(changelog_entry, "_cache"):
        changelog_entry._cache = {}
    if repo not in changelog_entry._cache:
        changelog_entry._cache[repo] = get_text(f"https://raw.githubusercontent.com/{repo}/main/{path}")
    text = changelog_entry._cache[repo]
    # towncrier RST: " 4.4.2 (2026-12-10)" under a ".. _release-4-4-2:" anchor; the entry runs to the
    # next release anchor
    m = re.search(rf"(?ms)^\s*{re.escape(version)} \(\d{{4}}-\d\d-\d\d\)\s*$.*?(?=^\.\. _release-\d+-\d+-\d+:\s*$|\Z)", text)
    return m.group(0).strip() if m else None


def manual_github(installed: dict) -> dict:
    pins, locked = requirement_pins(), asr_locked()
    scope = dict(pins)
    scope.setdefault("filelock", ("filelock", locked.get("filelock"), "always (§12)"))
    checked, no_repo = [], []
    for cname, (name, pinned, why) in sorted(scope.items()):
        repo = github_repo(name)
        entry = {"package": name, "scope": why, "pinned": pinned, "asr_locked": locked.get(cname),
                 "installed": installed.get(cname), "repository": repo}
        if not repo:
            no_repo.append(entry)
            continue
        url = f"https://api.github.com/repos/{repo}/security-advisories?per_page=100&state=published"
        try:
            data, headers = get_json(url)
        except urllib.error.HTTPError as e:
            entry.update(api_url=url, error=f"HTTP {e.code}")
            checked.append(entry)
            continue
        entry.update(api_url=url, rate_limit_remaining=headers.get("x-ratelimit-remaining"),
                     advisories_published=len(data), affecting=[], in_range_but_patched=[])
        for a in data:
            for v in a.get("vulnerabilities") or []:
                pkg = v.get("package") or {}
                if pkg.get("ecosystem") != "pip" or canonical(pkg.get("name") or "") != cname:
                    continue
                rng = v.get("vulnerable_version_range") or ""
                patched = v.get("patched_versions")
                vers = (("pinned", pinned), ("asr_locked", locked.get(cname)), ("installed", installed.get(cname)))
                in_range = {k: affects(rng, ver) for k, ver in vers}
                # An open-ended upstream range (">= 1.5.0") with a patched version we are past is
                # listed apart: in the range as written, but at or after the fix.
                hit = {k: bool(in_range[k]) and not at_or_after_patched(patched, ver) for k, ver in vers}
                if any(in_range.values()) and not any(hit.values()):
                    entry["in_range_but_patched"].append({
                        "ghsa_id": a["ghsa_id"], "cve_id": a.get("cve_id"), "severity": a.get("severity") or "not rated",
                        "summary": a.get("summary"), "affected_range": rng, "patched_versions": patched,
                        "url": a.get("html_url"), "versions": dict(vers)})
                if any(hit.values()):
                    entry["affecting"].append({
                        "ghsa_id": a["ghsa_id"], "cve_id": a.get("cve_id"), "severity": a.get("severity") or "not rated",
                        "summary": a.get("summary"), "affected_range": rng, "patched_versions": patched,
                        "published_at": a.get("published_at"), "url": a.get("html_url"), "affects": hit,
                        "changelog": f"changelog_entries[{patched!r}]" if patched else None})
                    if patched and patched not in entry.setdefault("changelog_entries", {}):
                        entry["changelog_entries"][patched] = (changelog_entry(repo, patched)
                                                               or f"not read automatically ({repo})")
        checked.append(entry)
    in_scope = {canonical(e["package"]) for e in checked + no_repo}
    return {"date_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "ran_by": "Claude (AI assistant) through tools/run_audits.py, unauthenticated GitHub REST API; "
                      "the output was then read by hand for the report",
            "method": "GET /repos/<owner>/<repo>/security-advisories (published); the repository comes from the "
                      "package's PyPI project URLs; ranges compared with packaging.specifiers",
            "checked": checked, "no_github_repository": no_repo,
            "not_checked_manually": sorted(n for n in installed if n not in in_scope)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--venv", type=Path, default=DEFAULT_VENV, help="the separate pip-audit environment")
    ap.add_argument("--setup", action="store_true", help="create the audit environment and exit")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    a.out = a.out.resolve()
    if a.setup:
        setup(a.venv)
        return 0
    py = venv_python(a.venv)
    if not py.exists():
        raise SystemExit(f"no audit environment at {a.venv}: run with --setup first")
    have = run([str(py), "-m", "pip_audit", "--version"])[1].strip()
    if have != f"pip-audit {PIP_AUDIT_VERSION}":
        raise SystemExit(f"the audit environment has {have!r}, expected pip-audit {PIP_AUDIT_VERSION}")
    installed = {canonical(d.metadata["Name"]): d.version for d in md.distributions()}
    site = Path(md.distribution("pip").locate_file("")).resolve()
    head = run(["git", "-C", str(ROOT), "rev-parse", "HEAD"])[1].strip()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ai_resolution, ai_pins = resolve_ai(py, tmp)
        result = {
            "meta": {"date_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                     "git_head": head, "machine": f"{platform.system()} {platform.release()} {platform.machine()}",
                     "app_python": platform.python_version(), "pip_audit": have,
                     "audit_environment": str(a.venv).replace(str(Path.home()), "%USERPROFILE%"),
                     "audit_environment_freeze": run([str(py), "-m", "pip", "freeze"])[1].split(),
                     "services": list(SERVICES), "installed_package_count": len(installed)},
            "npm": npm_audit(),
            "pip_audit": {
                "installed": pip_audit(py, ["--path", str(site)]),
                "requirements_ai": {"resolution": ai_resolution,
                                    **(pip_audit(py, ["-r", str(ai_pins), "--no-deps", "--disable-pip"])
                                       if ai_resolution["exit_code"] == 0 else {})},
                "asr_lock": pip_audit(py, ["-r", str(ROOT / "requirements-asr.lock.txt"), "--require-hashes",
                                           "--disable-pip"]),
            },
            "manual_github_advisories": manual_github(installed),
        }
    text = json.dumps(result, indent=1, ensure_ascii=False)
    text = re.sub(r'-r [^"\s]*ai_resolved\.txt', '-r <resolved requirements-ai.txt pins>', text)
    text = text.replace(str(site).replace("\\", "\\\\"), "<.venv site-packages>").replace(
        str(ROOT).replace("\\", "\\\\") + "\\\\", "")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text + "\n", encoding="utf-8")
    pa = result["pip_audit"]
    manual_errors = {e["package"]: e["error"] for e in result["manual_github_advisories"]["checked"]
                     if e.get("error")}
    print(json.dumps({
        "npm": {k: result["npm"][k]["vulnerabilities"] for k in ("whole_tree", "omit_dev")},
        "pip_audit": {k: {s: v.get(s, {}).get("advisory_count") for s in SERVICES} for k, v in pa.items()},
        "manual_affecting": {e["package"]: len(e.get("affecting", [])) for e in
                             result["manual_github_advisories"]["checked"] if e.get("affecting")},
        "manual_errors": manual_errors,
        "out": str(a.out.relative_to(ROOT) if a.out.is_relative_to(ROOT) else a.out)}, indent=1))
    if manual_errors:
        # S7-F4: the record is written, but a run whose manual check failed is not complete.
        print(f"the manual GitHub check failed for {len(manual_errors)} package(s); the run is not complete",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
