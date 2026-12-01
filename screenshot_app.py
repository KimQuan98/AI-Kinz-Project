"""
Launches the editor, captures Edit tab then Generate tab, saves both PNGs.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer
from app import MainWindow

app = QApplication(sys.argv)
app.setStyle("Fusion")

win = MainWindow()
win.showMaximized()

BUILD = os.path.join(os.path.dirname(__file__), "build")

def grab(filename):
    screen = app.primaryScreen()
    pix = screen.grabWindow(int(win.winId()))
    path = os.path.join(BUILD, filename)
    pix.save(path)
    print(f"Saved: {path}")

def step1():
    grab("preview_edit_tab.png")
    win.tabs.setCurrentIndex(1)       # switch to Generate tab
    QTimer.singleShot(600, step2)

def step2():
    grab("preview_generate_tab.png")
    app.quit()

QTimer.singleShot(1500, step1)
sys.exit(app.exec())
