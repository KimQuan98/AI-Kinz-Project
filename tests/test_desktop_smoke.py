"""Frozen PyQt desktop app: the main window still builds (offscreen)."""
import os

import pytest


def test_desktop_main_window_builds():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    qtw = pytest.importorskip("PyQt6.QtWidgets")
    app = qtw.QApplication.instance() or qtw.QApplication([])
    import app as desktop_app
    win = desktop_app.MainWindow()
    assert win.tabs.count() == 2
    assert win.tabs.tabText(0).strip() == "Edit"
    win.close()
