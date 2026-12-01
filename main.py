"""
AI Kinz Video & Image Editor — entry point.
Run: python main.py
"""

import sys
import os

# Ensure the video_editor package directory is on the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt
from app import MainWindow

APP_VERSION = "1.0.0"


def _close_splash():
    """Dismiss the PyInstaller splash screen (no-op in dev mode)."""
    try:
        import pyi_splash          # type: ignore
        pyi_splash.update_text("Starting UI…")
        pyi_splash.close()
    except ImportError:
        pass


def main():
    _close_splash()

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("AI Kinz Editor")
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("AI Kinz")

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
