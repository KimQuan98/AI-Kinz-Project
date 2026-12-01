"""
AI Kinz Video & Image Editor — main PyQt6 application.
Tabs: Edit (batch processing pipeline) | Generate (AI image/video creation)
"""

import os
import sys
from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QProgressBar, QComboBox,
    QCheckBox, QFileDialog, QFrame, QSplitter, QStatusBar,
    QGroupBox, QLineEdit, QMessageBox, QInputDialog, QApplication,
    QSizePolicy, QSpacerItem, QTabWidget, QTextEdit, QSpinBox,
    QDoubleSpinBox, QSlider, QGridLayout, QFormLayout, QToolButton,
)
from PyQt6.QtCore import Qt, QSize, QUrl, QTimer, QMimeData, pyqtSignal
from PyQt6.QtGui import (
    QFont, QDragEnterEvent, QDropEvent, QColor, QPalette,
    QPixmap, QIcon, QDesktopServices,
)

from engine import ProcessingEngine, ProcessingJob, JobStatus, MediaType
from preset_manager import PresetManager
from generator import GenerationWorker, check_stable_diffusion


# ─────────────────────────────────────────────────────────────
# Dark theme stylesheet
# ─────────────────────────────────────────────────────────────

STYLE = """
* { font-family: 'Segoe UI', 'SF Pro Text', Arial, sans-serif; font-size: 13px; }

QMainWindow, QWidget#root { background: #0d1117; color: #c9d1d9; }

QTabWidget::pane  { border: 1px solid #30363d; background: #0d1117; border-radius: 4px; }
QTabBar::tab      { background: #161b22; color: #8b949e; padding: 8px 20px;
                    border: 1px solid #30363d; border-bottom: none;
                    border-top-left-radius: 6px; border-top-right-radius: 6px; }
QTabBar::tab:selected  { background: #0d1117; color: #f0f6fc; border-bottom: 2px solid #e94560; }
QTabBar::tab:hover     { background: #1c2128; color: #f0f6fc; }

QGroupBox { color: #8b949e; border: 1px solid #30363d; border-radius: 6px;
            margin-top: 14px; padding-top: 6px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 10px;
                   padding: 0 4px; color: #e94560; }

QPushButton { background: #21262d; color: #c9d1d9; border: 1px solid #30363d;
              border-radius: 6px; padding: 6px 14px; }
QPushButton:hover   { background: #30363d; color: #f0f6fc; border-color: #58a6ff; }
QPushButton:pressed { background: #388bfd22; }
QPushButton:disabled { background: #161b22; color: #484f58; border-color: #21262d; }

QPushButton#primaryBtn {
    background: #e94560; color: #fff; font-weight: 700;
    font-size: 14px; padding: 9px 28px; border: none; border-radius: 8px; }
QPushButton#primaryBtn:hover   { background: #c73652; }
QPushButton#primaryBtn:disabled { background: #3d1c26; color: #666; }

QPushButton#generateBtn {
    background: #1f6feb; color: #fff; font-weight: 700;
    font-size: 14px; padding: 9px 28px; border: none; border-radius: 8px; }
QPushButton#generateBtn:hover   { background: #388bfd; }
QPushButton#generateBtn:disabled { background: #1c2a3d; color: #555; }

QPushButton#dangerBtn {
    background: #b91c1c; color: #fff; border: none; border-radius: 6px; padding: 5px 12px; }
QPushButton#dangerBtn:hover { background: #dc2626; }

QLabel { color: #c9d1d9; }
QLabel#title  { font-size: 22px; font-weight: 700; color: #f0f6fc; }
QLabel#subtitle { color: #8b949e; font-size: 12px; }
QLabel#sectionHdr { font-size: 11px; font-weight: 700; color: #8b949e;
                    text-transform: uppercase; letter-spacing: 1px; }

QLineEdit, QTextEdit { background: #161b22; color: #c9d1d9;
    border: 1px solid #30363d; border-radius: 6px; padding: 6px 10px; }
QLineEdit:focus, QTextEdit:focus { border-color: #58a6ff; }

QComboBox { background: #161b22; color: #c9d1d9;
    border: 1px solid #30363d; border-radius: 6px; padding: 5px 10px; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView { background: #161b22; color: #c9d1d9;
    selection-background-color: #1f6feb; border: 1px solid #30363d; }

QCheckBox { color: #e6edf3; spacing: 10px; font-size: 13px; }
QCheckBox::indicator { width: 17px; height: 17px;
    border: 2px solid #484f58; border-radius: 4px; background: #21262d; }
QCheckBox::indicator:checked { background: #e94560; border-color: #e94560; }
QCheckBox::indicator:hover { border-color: #58a6ff; }
QCheckBox:disabled { color: #484f58; }

QProgressBar { border: 1px solid #30363d; border-radius: 4px;
    background: #161b22; color: #fff; text-align: center; font-size: 11px; }
QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
    stop:0 #e94560, stop:1 #f97316); border-radius: 3px; }

QScrollArea  { border: none; background: transparent; }
QScrollBar:vertical { background: #161b22; width: 6px; border-radius: 3px; }
QScrollBar::handle:vertical { background: #30363d; border-radius: 3px; min-height: 20px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }

QSplitter::handle { background: #30363d; width: 1px; }

QStatusBar { background: #161b22; color: #8b949e; border-top: 1px solid #30363d; }

QSpinBox, QDoubleSpinBox { background: #161b22; color: #c9d1d9;
    border: 1px solid #30363d; border-radius: 6px; padding: 4px 8px; }
QSlider::groove:horizontal { height: 4px; background: #30363d; border-radius: 2px; }
QSlider::handle:horizontal { width: 14px; height: 14px; background: #e94560;
    border-radius: 7px; margin: -5px 0; }
QSlider::sub-page:horizontal { background: #e94560; border-radius: 2px; }
"""


# ─────────────────────────────────────────────────────────────
# Drop area  (file import panel)
# ─────────────────────────────────────────────────────────────

class DropArea(QLabel):
    files_dropped = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(90)
        self._idle()

    def _idle(self):
        self.setText("Drag & drop video / image / audio files here")
        self.setStyleSheet(
            "QLabel { border: 2px dashed #30363d; border-radius: 8px;"
            " background: #161b22; color: #484f58; font-size: 13px; padding: 16px; }"
        )

    def _active(self):
        self.setStyleSheet(
            "QLabel { border: 2px dashed #e94560; border-radius: 8px;"
            " background: #1c2128; color: #e94560; font-size: 13px; padding: 16px; }"
        )

    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._active()

    def dragLeaveEvent(self, e):
        self._idle()

    def dropEvent(self, e: QDropEvent):
        self._idle()
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths)


# ─────────────────────────────────────────────────────────────
# Job card  (one row in the queue)
# ─────────────────────────────────────────────────────────────

class JobCard(QFrame):
    remove_requested = pyqtSignal(str)

    STATUS_COLOR = {
        JobStatus.PENDING:  "#8b949e",
        JobStatus.RUNNING:  "#f97316",
        JobStatus.COMPLETE: "#3fb950",
        JobStatus.ERROR:    "#f85149",
        JobStatus.SKIPPED:  "#8b949e",
    }

    def __init__(self, job: ProcessingJob, parent=None):
        super().__init__(parent)
        self.job_id = job.id
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            "QFrame { background: #161b22; border: 1px solid #30363d;"
            " border-radius: 8px; }"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.setSpacing(10)

        # Media type icon
        icon_map = {
            MediaType.VIDEO: "▶",
            MediaType.IMAGE: "🖼",
            MediaType.AUDIO: "♪",
            MediaType.UNKNOWN: "?",
        }
        icon = QLabel(icon_map.get(job.media_type, "?"))
        icon.setFixedWidth(20)
        layout.addWidget(icon)

        # File name + progress
        info = QVBoxLayout()
        info.setSpacing(3)

        self.name_lbl = QLabel(Path(job.input_path).name)
        self.name_lbl.setStyleSheet("font-weight: 600; color: #f0f6fc;")
        info.addWidget(self.name_lbl)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        info.addWidget(self.bar)

        self.msg_lbl = QLabel("Pending")
        self.msg_lbl.setObjectName("subtitle")
        info.addWidget(self.msg_lbl)

        layout.addLayout(info, stretch=1)

        # Status badge
        self.status_lbl = QLabel("PENDING")
        self.status_lbl.setFixedWidth(72)
        self.status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_lbl.setStyleSheet(
            f"color: {self.STATUS_COLOR[job.status]}; font-size: 11px;"
            " font-weight: 700; background: transparent; border: none;"
        )
        layout.addWidget(self.status_lbl)

        # Remove button
        rm_btn = QToolButton()
        rm_btn.setText("✕")
        rm_btn.setStyleSheet(
            "QToolButton { background: transparent; color: #484f58; border: none;"
            " font-size: 14px; } QToolButton:hover { color: #f85149; }"
        )
        rm_btn.clicked.connect(lambda: self.remove_requested.emit(self.job_id))
        layout.addWidget(rm_btn)

    def update_progress(self, pct: int, msg: str):
        self.bar.setValue(pct)
        self.msg_lbl.setText(msg)

    def update_status(self, status: JobStatus):
        color = self.STATUS_COLOR.get(status, "#8b949e")
        self.status_lbl.setText(status.value.upper())
        self.status_lbl.setStyleSheet(
            f"color: {color}; font-size: 11px; font-weight: 700;"
            " background: transparent; border: none;"
        )
        if status == JobStatus.COMPLETE:
            self.bar.setValue(100)
            self.bar.setStyleSheet(
                "QProgressBar::chunk { background: #3fb950; }"
            )
        elif status == JobStatus.ERROR:
            self.bar.setStyleSheet(
                "QProgressBar::chunk { background: #f85149; }"
            )


# ─────────────────────────────────────────────────────────────
# Settings panel (right side of Edit tab)
# ─────────────────────────────────────────────────────────────

class SettingsPanel(QWidget):
    settings_changed = pyqtSignal()

    def __init__(self, preset_mgr: PresetManager, parent=None):
        super().__init__(parent)
        self.presets = preset_mgr
        self._build_ui()
        self._load_preset("YouTube Ready")

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        # Preset selector
        preset_box = QGroupBox("Preset")
        pb_lay = QVBoxLayout(preset_box)
        pb_lay.setSpacing(6)

        self.preset_combo = QComboBox()
        self.preset_combo.addItems(self.presets.names())
        self.preset_combo.currentTextChanged.connect(self._load_preset)
        pb_lay.addWidget(self.preset_combo)

        btn_row = QHBoxLayout()
        save_btn = QPushButton("Save Preset")
        save_btn.clicked.connect(self._save_preset)
        del_btn  = QPushButton("Delete")
        del_btn.clicked.connect(self._delete_preset)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(del_btn)
        pb_lay.addLayout(btn_row)
        lay.addWidget(preset_box)

        # Feature toggles
        self._checks: Dict[str, QCheckBox] = {}

        video_box = QGroupBox("Video")
        vb_lay = QVBoxLayout(video_box)
        for key, label in [
            ("remove_silence",    "Remove Silence"),
            ("normalize_audio",   "Normalize Audio"),
            ("reduce_noise",      "Noise Reduction"),
            ("auto_white_balance","White Balance"),
            ("stabilize",         "Stabilize"),
            ("face_blur",         "Face Blur"),
            ("add_subtitles",     "Auto Subtitles"),
            ("auto_crop",         "Auto Crop"),
        ]:
            cb = QCheckBox(label)
            cb.stateChanged.connect(self.settings_changed)
            self._checks[key] = cb
            vb_lay.addWidget(cb)

        # Aspect ratio
        ratio_row = QHBoxLayout()
        ratio_row.addWidget(QLabel("Ratio:", styleSheet="color:#f0f6fc;"))
        self.ratio_combo = QComboBox()
        self.ratio_combo.addItems(["16:9", "9:16", "1:1", "4:3", "4:5", "21:9"])
        ratio_row.addWidget(self.ratio_combo)
        vb_lay.addLayout(ratio_row)
        lay.addWidget(video_box)

        img_box = QGroupBox("Image")
        ib_lay  = QVBoxLayout(img_box)
        for key, label in [
            ("remove_background", "Remove Background"),
            ("auto_retouch",      "Auto Retouch"),
            ("upscale",           "Upscale 2×"),
        ]:
            cb = QCheckBox(label)
            cb.stateChanged.connect(self.settings_changed)
            self._checks[key] = cb
            ib_lay.addWidget(cb)
        lay.addWidget(img_box)

        out_box = QGroupBox("Output")
        ob_lay  = QVBoxLayout(out_box)
        fmt_row = QHBoxLayout()
        fmt_row.addWidget(QLabel("Format:", styleSheet="color:#f0f6fc;"))
        self.fmt_combo = QComboBox()
        self.fmt_combo.addItems(["MP4", "MOV", "WEBM", "MKV", "JPEG", "PNG", "WEBP", "MP3", "WAV"])
        fmt_row.addWidget(self.fmt_combo)
        ob_lay.addLayout(fmt_row)
        lay.addWidget(out_box)

        lay.addStretch()

    def _load_preset(self, name: str):
        p = self.presets.get(name)
        if not p:
            return
        for key, cb in self._checks.items():
            cb.setChecked(bool(p.get(key, False)))
        ratio = p.get("aspect_ratio", "16:9")
        idx   = self.ratio_combo.findText(ratio)
        if idx >= 0:
            self.ratio_combo.setCurrentIndex(idx)
        fmt = p.get("output_format", "MP4")
        idx = self.fmt_combo.findText(fmt)
        if idx >= 0:
            self.fmt_combo.setCurrentIndex(idx)

    def _save_preset(self):
        name, ok = QInputDialog.getText(self, "Save Preset", "Preset name:")
        if ok and name.strip():
            self.presets.save(name.strip(), self.current_settings())
            if self.preset_combo.findText(name) < 0:
                self.preset_combo.addItem(name)
            self.preset_combo.setCurrentText(name)

    def _delete_preset(self):
        name = self.preset_combo.currentText()
        if self.presets.is_builtin(name):
            QMessageBox.warning(self, "Cannot Delete", f"'{name}' is a built-in preset.")
            return
        if self.presets.delete(name):
            self.preset_combo.removeItem(self.preset_combo.currentIndex())

    def current_settings(self) -> dict:
        s = {key: cb.isChecked() for key, cb in self._checks.items()}
        s["aspect_ratio"]   = self.ratio_combo.currentText()
        s["output_format"]  = self.fmt_combo.currentText()
        return s


# ─────────────────────────────────────────────────────────────
# Edit Tab
# ─────────────────────────────────────────────────────────────

class EditTab(QWidget):

    def __init__(self, engine: ProcessingEngine, preset_mgr: PresetManager, parent=None):
        super().__init__(parent)
        self.engine      = engine
        self.preset_mgr  = preset_mgr
        self.job_cards:  Dict[str, JobCard] = {}
        self.output_dir: str = str(Path.home() / "Desktop" / "aikinz_output")

        engine.job_added.connect(self._on_job_added)
        engine.progress_updated.connect(self._on_progress)
        engine.job_complete.connect(self._on_complete)
        engine.all_complete.connect(self._on_all_done)

        self._build_ui()

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(2)

        # ── Left: file import ────────────────────────────────
        left = QWidget()
        ll   = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(8)
        left.setFixedWidth(220)

        import_box = QGroupBox("File Import")
        ib_lay = QVBoxLayout(import_box)

        self.drop = DropArea()
        self.drop.files_dropped.connect(self._add_files)
        ib_lay.addWidget(self.drop)

        add_btn    = QPushButton("+ Add Files…")
        folder_btn = QPushButton("+ Add Folder…")
        add_btn.clicked.connect(self._browse_files)
        folder_btn.clicked.connect(self._browse_folder)
        ib_lay.addWidget(add_btn)
        ib_lay.addWidget(folder_btn)
        ll.addWidget(import_box)

        out_box = QGroupBox("Output")
        ob_lay  = QVBoxLayout(out_box)
        self.out_lbl = QLabel(self.output_dir)
        self.out_lbl.setWordWrap(True)
        self.out_lbl.setObjectName("subtitle")
        ob_lay.addWidget(self.out_lbl)
        out_browse = QPushButton("Browse…")
        out_browse.clicked.connect(self._browse_output)
        ob_lay.addWidget(out_browse)
        ll.addWidget(out_box)
        ll.addStretch()

        splitter.addWidget(left)

        # ── Center: job queue ────────────────────────────────
        center = QWidget()
        cl     = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(8)

        queue_hdr = QHBoxLayout()
        queue_hdr.addWidget(QLabel("Job Queue", styleSheet="font-weight:700;font-size:14px;color:#f0f6fc;"))
        queue_hdr.addStretch()
        clear_btn = QPushButton("Clear Done")
        clear_btn.clicked.connect(self._clear_done)
        queue_hdr.addWidget(clear_btn)
        cl.addLayout(queue_hdr)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setStyleSheet(
            "QScrollArea { background: #0d1117; border: 1px solid #30363d; border-radius: 6px; }"
            "QScrollArea > QWidget > QWidget { background: #0d1117; }"
        )

        self.queue_widget = QWidget()
        self.queue_widget.setStyleSheet("background: #0d1117;")
        self.queue_layout = QVBoxLayout(self.queue_widget)
        self.queue_layout.setContentsMargins(8, 8, 8, 8)
        self.queue_layout.setSpacing(6)

        self._empty_lbl = QLabel(
            "Drop files here or click  + Add Files  to get started",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        self._empty_lbl.setStyleSheet(
            "color: #484f58; font-size: 14px; padding: 40px;"
        )
        self.queue_layout.addWidget(self._empty_lbl)
        self.queue_layout.addStretch()
        self.scroll_area.setWidget(self.queue_widget)
        cl.addWidget(self.scroll_area, stretch=1)

        # Bottom action bar
        bar = QHBoxLayout()
        self.process_btn = QPushButton("Process All")
        self.process_btn.setObjectName("primaryBtn")
        self.process_btn.clicked.connect(self._start_processing)
        bar.addWidget(self.process_btn)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("dangerBtn")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop_processing)
        bar.addWidget(self.stop_btn)
        bar.addStretch()

        self.status_lbl = QLabel("Ready — add files to begin")
        self.status_lbl.setObjectName("subtitle")
        bar.addWidget(self.status_lbl)
        cl.addLayout(bar)

        splitter.addWidget(center)

        # ── Right: settings ──────────────────────────────────
        right = QWidget()
        rl    = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        right.setFixedWidth(260)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { background: #0d1117; border: none; }"
            "QScrollArea > QWidget > QWidget { background: #0d1117; }"
        )
        self.settings_panel = SettingsPanel(self.preset_mgr)
        self.settings_panel.setStyleSheet("background: #0d1117;")
        scroll.setWidget(self.settings_panel)
        rl.addWidget(scroll)

        splitter.addWidget(right)
        splitter.setSizes([220, 500, 260])
        root.addWidget(splitter)

    # ── file import ───────────────────────────────────────────

    def _add_files(self, paths: List[str]):
        s = self.settings_panel.current_settings()
        for p in paths:
            if os.path.isfile(p):
                self.engine.add_job(p, self.output_dir, s)

    def _browse_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add Files", "",
            "Media (*.mp4 *.mov *.avi *.mkv *.webm *.mp3 *.wav *.jpg *.jpeg *.png *.webp *.bmp *.tiff);;"
            "All Files (*)"
        )
        if paths:
            self._add_files(paths)

    def _browse_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder")
        if folder:
            files = []
            for f in Path(folder).iterdir():
                if f.is_file():
                    files.append(str(f))
            self._add_files(files)

    def _browse_output(self):
        folder = QFileDialog.getExistingDirectory(self, "Output Folder", self.output_dir)
        if folder:
            self.output_dir = folder
            self.out_lbl.setText(folder)

    # ── engine events ─────────────────────────────────────────

    def _on_job_added(self, job: ProcessingJob):
        self._empty_lbl.hide()
        card = JobCard(job)
        card.remove_requested.connect(self._remove_job)
        self.job_cards[job.id] = card
        layout = self.queue_layout
        layout.insertWidget(layout.count() - 1, card)
        n = len(self.engine.jobs)
        self.process_btn.setText(f"Process All ({n})")

    def _on_progress(self, jid: str, pct: int, msg: str):
        if jid in self.job_cards:
            self.job_cards[jid].update_progress(pct, msg)

    def _on_complete(self, jid: str, ok: bool, out_path: str):
        if jid in self.engine.jobs:
            status = self.engine.jobs[jid].status
            if jid in self.job_cards:
                self.job_cards[jid].update_status(status)

    def _on_all_done(self):
        self.status_lbl.setText("All jobs complete")
        self.process_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)

    def _remove_job(self, jid: str):
        self.engine.remove_job(jid)
        card = self.job_cards.pop(jid, None)
        if card:
            self.queue_layout.removeWidget(card)
            card.deleteLater()
        n = len(self.engine.jobs)
        self.process_btn.setText(f"Process All ({n})" if n else "Process All")

    def _clear_done(self):
        done_ids = [jid for jid, j in self.engine.jobs.items()
                    if j.status in (JobStatus.COMPLETE, JobStatus.ERROR)]
        for jid in done_ids:
            self._remove_job(jid)
        self.engine.clear_finished()

    def _start_processing(self):
        if not self.engine.jobs:
            self.status_lbl.setText("No files queued.")
            return
        self.process_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status_lbl.setText("Processing…")
        self.engine.start()

    def _stop_processing(self):
        self.engine.stop()
        self.process_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.status_lbl.setText("Stopped.")


# ─────────────────────────────────────────────────────────────
# Generate Tab
# ─────────────────────────────────────────────────────────────

class GenerateTab(QWidget):

    send_to_edit = pyqtSignal(list)  # send generated files to the Edit tab

    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker:   Optional[GenerationWorker] = None
        self._out_dir:  str = str(Path.home() / "Desktop" / "aikinz_gen")
        self._gen_paths: List[str] = []
        self._build_ui()

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        # ── Left: controls ───────────────────────────────────
        left = QWidget()
        left.setFixedWidth(380)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(10)

        # Mode selector
        mode_box = QGroupBox("Generation Mode")
        mb_lay   = QVBoxLayout(mode_box)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems([
            "DALL-E 3 (OpenAI API)",
            "Stable Diffusion (local GPU)",
            "Slideshow from Images",
            "Ken Burns (image → video)",
        ])
        self.mode_combo.currentIndexChanged.connect(self._on_mode_change)
        mb_lay.addWidget(self.mode_combo)
        ll.addWidget(mode_box)

        # Prompt area
        prompt_box = QGroupBox("Prompt")
        pb_lay     = QVBoxLayout(prompt_box)
        self.prompt_edit = QTextEdit()
        self.prompt_edit.setPlaceholderText("Describe what you want to generate…")
        self.prompt_edit.setFixedHeight(80)
        pb_lay.addWidget(self.prompt_edit)
        self.neg_edit = QTextEdit()
        self.neg_edit.setPlaceholderText("Negative prompt (SD only): blurry, watermark…")
        self.neg_edit.setFixedHeight(50)
        pb_lay.addWidget(self.neg_edit)
        ll.addWidget(prompt_box)

        # Model settings — QFormLayout auto-sizes labels vs fields correctly
        settings_box = QGroupBox("Settings")
        sb_lay = QFormLayout(settings_box)
        sb_lay.setSpacing(10)
        sb_lay.setContentsMargins(12, 16, 12, 12)
        sb_lay.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        sb_lay.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        def _lbl(text: str) -> QLabel:
            l = QLabel(text)
            l.setStyleSheet("color: #8b949e; font-size: 12px;")
            return l

        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("sk-…  (DALL-E 3 only)")
        sb_lay.addRow(_lbl("API Key"), self.api_key_edit)

        self.size_combo = QComboBox()
        self.size_combo.addItems(["1024x1024", "1792x1024", "1024x1792",
                                  "512x512", "768x768"])
        sb_lay.addRow(_lbl("Size"), self.size_combo)

        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 10)
        self.count_spin.setValue(1)
        sb_lay.addRow(_lbl("Count"), self.count_spin)

        self.quality_combo = QComboBox()
        self.quality_combo.addItems(["standard", "hd"])
        sb_lay.addRow(_lbl("Quality"), self.quality_combo)

        # Stable Diffusion controls
        sep1 = QLabel("── Stable Diffusion ──")
        sep1.setStyleSheet("color: #30363d; font-size: 11px;")
        sb_lay.addRow(sep1)

        self.steps_spin = QSpinBox()
        self.steps_spin.setRange(10, 100)
        self.steps_spin.setValue(25)
        sb_lay.addRow(_lbl("Steps"), self.steps_spin)

        self.cfg_spin = QDoubleSpinBox()
        self.cfg_spin.setRange(1.0, 20.0)
        self.cfg_spin.setValue(7.5)
        self.cfg_spin.setSingleStep(0.5)
        sb_lay.addRow(_lbl("CFG Scale"), self.cfg_spin)

        # Slideshow / Ken Burns controls
        sep2 = QLabel("── Slideshow / Ken Burns ──")
        sep2.setStyleSheet("color: #30363d; font-size: 11px;")
        sb_lay.addRow(sep2)

        self.dur_spin = QDoubleSpinBox()
        self.dur_spin.setRange(1.0, 60.0)
        self.dur_spin.setValue(3.0)
        self.dur_spin.setSingleStep(0.5)
        sb_lay.addRow(_lbl("Duration (s)"), self.dur_spin)

        self.trans_spin = QDoubleSpinBox()
        self.trans_spin.setRange(0.1, 2.0)
        self.trans_spin.setValue(0.5)
        self.trans_spin.setSingleStep(0.1)
        sb_lay.addRow(_lbl("Transition (s)"), self.trans_spin)

        self.zoom_combo = QComboBox()
        self.zoom_combo.addItems(["in", "out"])
        sb_lay.addRow(_lbl("Zoom direction"), self.zoom_combo)

        ll.addWidget(settings_box)

        # Input images (for slideshow/ken burns)
        self.img_box = QGroupBox("Input Images (Slideshow / Ken Burns)")
        ib_lay2 = QVBoxLayout(self.img_box)
        self.img_list_label = QLabel("No images selected")
        self.img_list_label.setObjectName("subtitle")
        ib_lay2.addWidget(self.img_list_label)
        pick_btn = QPushButton("Pick Images…")
        pick_btn.clicked.connect(self._pick_images)
        ib_lay2.addWidget(pick_btn)
        ll.addWidget(self.img_box)

        # Output dir
        out_row = QHBoxLayout()
        self.gen_out_lbl = QLabel(self._out_dir)
        self.gen_out_lbl.setObjectName("subtitle")
        out_row.addWidget(self.gen_out_lbl, stretch=1)
        browse_out = QPushButton("Browse…")
        browse_out.setFixedWidth(70)
        browse_out.clicked.connect(self._browse_gen_out)
        out_row.addWidget(browse_out)
        ll.addLayout(out_row)

        # SD status
        sd_status = check_stable_diffusion()
        if sd_status == "cuda":
            sd_lbl = QLabel("GPU detected — Stable Diffusion ready")
            sd_lbl.setStyleSheet("color: #3fb950;")
        elif sd_status == "cpu":
            sd_lbl = QLabel("No GPU — SD will run on CPU (slow)")
            sd_lbl.setStyleSheet("color: #d29922;")
        else:
            sd_lbl = QLabel("SD not installed (pip install diffusers torch)")
            sd_lbl.setStyleSheet("color: #f85149;")
        sd_lbl.setObjectName("subtitle")
        ll.addWidget(sd_lbl)

        # Generate button
        self.gen_btn = QPushButton("Generate")
        self.gen_btn.setObjectName("generateBtn")
        self.gen_btn.clicked.connect(self._start_generation)
        ll.addWidget(self.gen_btn)

        self.gen_progress = QProgressBar()
        self.gen_progress.setRange(0, 100)
        self.gen_progress.setValue(0)
        ll.addWidget(self.gen_progress)

        self.gen_msg = QLabel("")
        self.gen_msg.setObjectName("subtitle")
        ll.addWidget(self.gen_msg)

        ll.addStretch()
        root.addWidget(left)

        # ── Right: results ───────────────────────────────────
        right = QWidget()
        rl    = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)

        res_hdr = QHBoxLayout()
        res_hdr.addWidget(QLabel("Generated Output",
                                 styleSheet="font-weight:700;font-size:14px;color:#f0f6fc;"))
        res_hdr.addStretch()

        to_edit_btn = QPushButton("Send to Edit Queue")
        to_edit_btn.clicked.connect(self._send_to_edit)
        res_hdr.addWidget(to_edit_btn)

        open_folder_btn = QPushButton("Open Folder")
        open_folder_btn.clicked.connect(self._open_output_folder)
        res_hdr.addWidget(open_folder_btn)
        rl.addLayout(res_hdr)

        self.result_scroll = QScrollArea()
        self.result_scroll.setWidgetResizable(True)
        self.result_scroll.setStyleSheet(
            "QScrollArea { background: #0d1117; border: 1px solid #30363d; border-radius: 6px; }"
            "QScrollArea > QWidget > QWidget { background: #0d1117; }"
        )
        self.result_container = QWidget()
        self.result_container.setStyleSheet("background: #0d1117;")
        self.result_layout    = QVBoxLayout(self.result_container)
        self.result_layout.setContentsMargins(4, 4, 4, 4)
        self.result_layout.setSpacing(8)
        self.result_layout.addStretch()
        self.result_scroll.setWidget(self.result_container)
        rl.addWidget(self.result_scroll, stretch=1)

        self._no_result_lbl = QLabel(
            "Generated images / videos will appear here.",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        self._no_result_lbl.setObjectName("subtitle")
        self.result_layout.insertWidget(0, self._no_result_lbl)

        root.addWidget(right, stretch=1)
        self._on_mode_change(0)

    def _on_mode_change(self, idx: int):
        is_slideshow  = idx == 2
        is_ken_burns  = idx == 3
        is_dalle      = idx == 0
        is_sd         = idx == 1
        is_img_mode   = is_slideshow or is_ken_burns
        is_gen_mode   = is_dalle or is_sd

        self.img_box.setVisible(is_img_mode)
        self.prompt_edit.setEnabled(is_gen_mode)
        self.neg_edit.setEnabled(is_sd)
        self.api_key_edit.setEnabled(is_dalle)
        self.quality_combo.setEnabled(is_dalle)
        self.steps_spin.setEnabled(is_sd)
        self.cfg_spin.setEnabled(is_sd)
        self.count_spin.setEnabled(is_gen_mode)
        self.dur_spin.setEnabled(is_img_mode or is_ken_burns)
        self.trans_spin.setEnabled(is_slideshow)
        self.zoom_combo.setEnabled(is_ken_burns)

    def _pick_images(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Pick Images", "",
            "Images (*.jpg *.jpeg *.png *.webp *.bmp *.tiff)"
        )
        if paths:
            self._img_paths = paths
            self.img_list_label.setText(f"{len(paths)} image(s) selected")

    def _browse_gen_out(self):
        folder = QFileDialog.getExistingDirectory(self, "Output Folder", self._out_dir)
        if folder:
            self._out_dir = folder
            self.gen_out_lbl.setText(folder)

    def _start_generation(self):
        if self._worker and self._worker.isRunning():
            return

        idx  = self.mode_combo.currentIndex()
        modes = ["dalle3", "stable_diffusion", "slideshow", "ken_burns"]
        mode = modes[idx]

        out_dir = Path(self._out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        task: dict = {
            "mode":       mode,
            "output_dir": str(out_dir),
        }

        if mode == "dalle3":
            api_key = self.api_key_edit.text().strip()
            if not api_key:
                QMessageBox.warning(self, "API Key Required",
                                    "Enter your OpenAI API key to use DALL-E 3.")
                return
            task.update({
                "prompt":   self.prompt_edit.toPlainText().strip(),
                "api_key":  api_key,
                "size":     self.size_combo.currentText(),
                "quality":  self.quality_combo.currentText(),
                "count":    self.count_spin.value(),
            })
        elif mode == "stable_diffusion":
            task.update({
                "prompt":          self.prompt_edit.toPlainText().strip(),
                "negative_prompt": self.neg_edit.toPlainText().strip(),
                "steps":           self.steps_spin.value(),
                "guidance":        self.cfg_spin.value(),
                "count":           self.count_spin.value(),
                "width":           int(self.size_combo.currentText().split("x")[0]),
                "height":          int(self.size_combo.currentText().split("x")[1]),
            })
        elif mode == "slideshow":
            imgs = getattr(self, "_img_paths", [])
            if not imgs:
                QMessageBox.warning(self, "No Images", "Pick images first.")
                return
            import tempfile
            out_vid = str(out_dir / "slideshow.mp4")
            task.update({
                "image_paths":        imgs,
                "output_path":        out_vid,
                "duration_per_image": self.dur_spin.value(),
                "transition_duration":self.trans_spin.value(),
                "width":  1920, "height": 1080,
            })
        elif mode == "ken_burns":
            imgs = getattr(self, "_img_paths", [])
            if not imgs:
                QMessageBox.warning(self, "No Image", "Pick an image first.")
                return
            out_vid = str(out_dir / "ken_burns.mp4")
            task.update({
                "image_path":    imgs[0],
                "output_path":   out_vid,
                "duration":      self.dur_spin.value(),
                "zoom_direction":self.zoom_combo.currentText(),
                "width":  1920, "height": 1080,
            })

        self.gen_btn.setEnabled(False)
        self.gen_progress.setValue(0)
        self.gen_msg.setText("Starting…")

        self._worker = GenerationWorker(task)
        self._worker.progress_updated.connect(self._on_gen_progress)
        self._worker.generation_done.connect(self._on_gen_done)
        self._worker.start()

    def _on_gen_progress(self, pct: int, msg: str):
        self.gen_progress.setValue(pct)
        self.gen_msg.setText(msg)

    def _on_gen_done(self, ok: bool, paths: List[str], error: str):
        self.gen_btn.setEnabled(True)
        if not ok:
            self.gen_msg.setText(f"Error: {error}")
            QMessageBox.critical(self, "Generation Failed", error)
            return
        self._gen_paths = paths
        self.gen_msg.setText(f"Done — {len(paths)} file(s) saved")
        self._show_results(paths)

    def _show_results(self, paths: List[str]):
        # Clear old results except stretch
        while self.result_layout.count() > 1:
            item = self.result_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self._no_result_lbl.hide()

        for path in paths:
            card = QFrame()
            card.setStyleSheet(
                "QFrame { background: #161b22; border: 1px solid #30363d;"
                " border-radius: 8px; padding: 6px; }"
            )
            cl = QHBoxLayout(card)

            ext = Path(path).suffix.lower()
            if ext in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
                pix = QPixmap(path)
                if not pix.isNull():
                    thumb = QLabel()
                    thumb.setPixmap(pix.scaled(120, 90, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
                    cl.addWidget(thumb)

            info = QVBoxLayout()
            info.addWidget(QLabel(Path(path).name, styleSheet="font-weight:600;"))
            info.addWidget(QLabel(path, styleSheet="color:#484f58;font-size:11px;"))
            cl.addLayout(info, stretch=1)

            open_btn = QPushButton("Open")
            open_btn.setFixedWidth(55)
            open_btn.clicked.connect(lambda _, p=path: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
            cl.addWidget(open_btn)

            self.result_layout.insertWidget(self.result_layout.count() - 1, card)

    def _send_to_edit(self):
        if self._gen_paths:
            self.send_to_edit.emit(self._gen_paths)

    def _open_output_folder(self):
        Path(self._out_dir).mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(self._out_dir))


# ─────────────────────────────────────────────────────────────
# Main Window
# ─────────────────────────────────────────────────────────────

class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("AI Kinz Video & Image Editor")
        self.resize(1200, 760)
        self.setMinimumSize(900, 600)

        self.engine     = ProcessingEngine(self)
        self.preset_mgr = PresetManager()

        central = QWidget()
        central.setObjectName("root")
        self.setCentralWidget(central)
        ml = QVBoxLayout(central)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(0)

        # Header
        header = QWidget()
        header.setStyleSheet("background: #161b22; border-bottom: 1px solid #30363d;")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 10, 16, 10)

        title = QLabel("AI Kinz")
        title.setObjectName("title")
        hl.addWidget(title)

        sub = QLabel("Video & Image Editor — Batch Process + AI Generate")
        sub.setObjectName("subtitle")
        hl.addWidget(sub)
        hl.addStretch()

        badge = QLabel("v1.0")
        badge.setStyleSheet(
            "background: #e94560; color: white; border-radius: 10px;"
            " padding: 2px 10px; font-size: 11px; font-weight: 700;"
        )
        hl.addWidget(badge)
        ml.addWidget(header)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)

        self.edit_tab = EditTab(self.engine, self.preset_mgr)
        self.gen_tab  = GenerateTab()
        self.gen_tab.send_to_edit.connect(self.edit_tab._add_files)

        self.tabs.addTab(self.edit_tab, "  Edit  ")
        self.tabs.addTab(self.gen_tab,  "  Generate  ")
        ml.addWidget(self.tabs, stretch=1)

        # Status bar
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("Ready")

        self.engine.all_complete.connect(
            lambda: self.status.showMessage("All jobs complete — check output folder")
        )

        self.setStyleSheet(STYLE)
