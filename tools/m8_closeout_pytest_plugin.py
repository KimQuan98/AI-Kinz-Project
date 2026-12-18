"""Reporting only, for tools/m8_closeout.py: writes the exact pytest node id of
every failed or errored test (and failed collection) to the file named by
M8_CLOSEOUT_FAILURES, one per line, as it happens. It changes nothing else.

Loaded with: -p m8_closeout_pytest_plugin (tools/ on PYTHONPATH)."""
import os


def _write(nodeid: str):
    path = os.environ.get("M8_CLOSEOUT_FAILURES")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(nodeid.replace("\n", " ") + "\n")


def pytest_runtest_logreport(report):
    if report.failed:
        _write(report.nodeid)


def pytest_collectreport(report):
    if report.failed:
        _write(report.nodeid or "(collection)")
