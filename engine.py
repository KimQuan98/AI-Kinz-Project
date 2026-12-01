"""
Orchestration engine: media detection, job model, worker threads, job scheduler.
"""

import os
import shutil
import tempfile
import uuid
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QObject, QThread, pyqtSignal


# ─────────────────────────────────────────────────────────────
# Media type detection
# ─────────────────────────────────────────────────────────────

class MediaType(Enum):
    VIDEO   = auto()
    IMAGE   = auto()
    AUDIO   = auto()
    UNKNOWN = auto()


_VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".m4v", ".flv", ".3gp"}
_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif", ".heic"}
_AUDIO_EXT = {".mp3", ".wav", ".aac", ".m4a", ".ogg", ".flac", ".opus", ".wma"}


def detect_media_type(filepath: str) -> MediaType:
    ext = Path(filepath).suffix.lower()
    if ext in _VIDEO_EXT:
        return MediaType.VIDEO
    if ext in _IMAGE_EXT:
        return MediaType.IMAGE
    if ext in _AUDIO_EXT:
        return MediaType.AUDIO
    return MediaType.UNKNOWN


# ─────────────────────────────────────────────────────────────
# Job model
# ─────────────────────────────────────────────────────────────

class JobStatus(Enum):
    PENDING  = "Pending"
    RUNNING  = "Running"
    COMPLETE = "Complete"
    ERROR    = "Error"
    SKIPPED  = "Skipped"


@dataclass
class ProcessingJob:
    id:          str
    input_path:  str
    output_dir:  str
    settings:    Dict[str, Any]
    status:      JobStatus = field(default=JobStatus.PENDING)
    progress:    int       = field(default=0)
    message:     str       = field(default="Waiting…")
    output_path: str       = field(default="")
    media_type:  MediaType = field(init=False)

    def __post_init__(self):
        self.media_type = detect_media_type(self.input_path)


# ─────────────────────────────────────────────────────────────
# Worker thread
# ─────────────────────────────────────────────────────────────

Step = Tuple[str, Callable[[str, str], bool]]


class WorkerThread(QThread):
    progress_updated = pyqtSignal(str, int, str)   # id, %, message
    job_complete     = pyqtSignal(str, bool, str)  # id, success, out_path

    def __init__(self, job: ProcessingJob, parent=None):
        super().__init__(parent)
        self.job = job

    def run(self):
        job = self.job
        s   = job.settings
        tmp = tempfile.mkdtemp(prefix="aikinz_")
        current = job.input_path

        try:
            if job.media_type == MediaType.VIDEO:
                steps = self._video_steps(s)
            elif job.media_type == MediaType.IMAGE:
                steps = self._image_steps(s)
            elif job.media_type == MediaType.AUDIO:
                steps = self._audio_steps(s)
            else:
                steps = []

            total = len(steps) or 1

            for idx, (name, fn) in enumerate(steps, 1):
                pct = int(idx / total * 88)
                self.progress_updated.emit(job.id, pct, name + "…")

                ext     = self._step_ext(name, Path(current).suffix)
                tmp_out = os.path.join(tmp, f"step_{idx:02d}{ext}")

                try:
                    ok = fn(current, tmp_out)
                    if ok and os.path.exists(tmp_out) and os.path.getsize(tmp_out) > 0:
                        current = tmp_out
                except Exception as e:
                    print(f"[Step '{name}'] {e}")

            # Write to output dir
            out_dir  = Path(job.output_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            stem     = Path(job.input_path).stem
            suffix   = self._final_ext(job.media_type, s, Path(current).suffix)
            out_path = str(out_dir / f"{stem}_edited{suffix}")

            shutil.copy2(current, out_path)
            self.progress_updated.emit(job.id, 100, "Done")
            self.job_complete.emit(job.id, True, out_path)

        except Exception as e:
            self.progress_updated.emit(job.id, 0, f"Error: {e}")
            self.job_complete.emit(job.id, False, "")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ── step builders ─────────────────────────────────────────

    def _video_steps(self, s: dict) -> List[Step]:
        from processors import VideoProcessor as VP
        steps: List[Step] = []

        if s.get("remove_silence"):
            steps.append(("Remove Silence",    VP.remove_silence))
        if s.get("normalize_audio"):
            steps.append(("Normalize Audio",   VP.normalize_audio))
        if s.get("reduce_noise"):
            steps.append(("Reduce Noise",      VP.reduce_noise_video))
        if s.get("auto_white_balance"):
            steps.append(("White Balance",     VP.auto_white_balance))
        if s.get("stabilize"):
            steps.append(("Stabilize",         VP.stabilize))
        if s.get("face_blur"):
            steps.append(("Face Blur",         VP.face_blur))
        if s.get("auto_crop"):
            ratio = s.get("aspect_ratio", "16:9")
            steps.append(("Auto Crop", lambda i, o, r=ratio: VP.auto_crop(i, o, r)))
        if s.get("add_subtitles"):
            steps.append(("Add Subtitles",     VP.add_subtitles))

        return steps

    def _image_steps(self, s: dict) -> List[Step]:
        from processors import ImageProcessor as IP
        steps: List[Step] = []

        if s.get("auto_white_balance"):
            steps.append(("White Balance",     IP.auto_white_balance))
        if s.get("auto_retouch"):
            steps.append(("Auto Retouch",      IP.auto_retouch))
        if s.get("remove_background"):
            steps.append(("Remove Background", IP.remove_background))
        if s.get("face_blur"):
            steps.append(("Face Blur",         IP.face_blur))
        if s.get("auto_crop"):
            ratio = s.get("aspect_ratio", "1:1")
            steps.append(("Auto Crop", lambda i, o, r=ratio: IP.auto_crop(i, o, r)))
        if s.get("upscale"):
            steps.append(("Upscale 2×",        IP.upscale))

        return steps

    def _audio_steps(self, s: dict) -> List[Step]:
        from processors import AudioProcessor as AP
        steps: List[Step] = []

        if s.get("reduce_noise"):
            steps.append(("Reduce Noise",  AP.reduce_noise))
        if s.get("normalize_audio"):
            steps.append(("Normalize",     AP.normalize))

        return steps

    @staticmethod
    def _step_ext(step_name: str, current_ext: str) -> str:
        if step_name == "Remove Background":
            return ".png"
        return current_ext or ".tmp"

    @staticmethod
    def _final_ext(media_type: MediaType, s: dict, fallback: str) -> str:
        fmt = s.get("output_format", "").upper()
        if media_type == MediaType.VIDEO:
            return {"MP4": ".mp4", "MOV": ".mov", "WEBM": ".webm", "MKV": ".mkv"}.get(fmt, fallback)
        if media_type == MediaType.IMAGE:
            return {"JPEG": ".jpg", "JPG": ".jpg", "PNG": ".png", "WEBP": ".webp"}.get(fmt, fallback)
        if media_type == MediaType.AUDIO:
            return {"MP3": ".mp3", "WAV": ".wav", "AAC": ".aac", "FLAC": ".flac"}.get(fmt, fallback)
        return fallback


# ─────────────────────────────────────────────────────────────
# Processing engine
# ─────────────────────────────────────────────────────────────

class ProcessingEngine(QObject):
    job_added        = pyqtSignal(object)           # ProcessingJob
    progress_updated = pyqtSignal(str, int, str)    # id, %, msg
    job_complete     = pyqtSignal(str, bool, str)   # id, success, out_path
    all_complete     = pyqtSignal()

    MAX_PARALLEL = 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.jobs:    Dict[str, ProcessingJob] = {}
        self.workers: Dict[str, WorkerThread]  = {}
        self._running = False

    def add_job(self, input_path: str, output_dir: str, settings: dict) -> str:
        jid = uuid.uuid4().hex[:8]
        job = ProcessingJob(id=jid, input_path=input_path,
                            output_dir=output_dir, settings=dict(settings))
        self.jobs[jid] = job
        self.job_added.emit(job)
        return jid

    def remove_job(self, jid: str):
        if jid in self.workers:
            self.workers[jid].terminate()
            del self.workers[jid]
        self.jobs.pop(jid, None)

    def clear_finished(self):
        done = [jid for jid, j in self.jobs.items()
                if j.status in (JobStatus.COMPLETE, JobStatus.ERROR)]
        for jid in done:
            self.jobs.pop(jid, None)

    def start(self):
        self._running = True
        self._schedule()

    def stop(self):
        self._running = False
        for w in list(self.workers.values()):
            w.terminate()
        self.workers.clear()

    def _schedule(self):
        if not self._running:
            return
        active  = sum(1 for w in self.workers.values() if w.isRunning())
        pending = [j for j in self.jobs.values() if j.status == JobStatus.PENDING]

        if not pending:
            if active == 0:
                self._running = False
                self.all_complete.emit()
            return

        for job in pending[: self.MAX_PARALLEL - active]:
            self._launch(job)

    def _launch(self, job: ProcessingJob):
        job.status = JobStatus.RUNNING
        w = WorkerThread(job)
        w.progress_updated.connect(self._on_progress)
        w.job_complete.connect(self._on_complete)
        self.workers[job.id] = w
        w.start()

    def _on_progress(self, jid: str, pct: int, msg: str):
        if jid in self.jobs:
            self.jobs[jid].progress = pct
            self.jobs[jid].message  = msg
        self.progress_updated.emit(jid, pct, msg)

    def _on_complete(self, jid: str, success: bool, out_path: str):
        if jid in self.jobs:
            j = self.jobs[jid]
            j.status      = JobStatus.COMPLETE if success else JobStatus.ERROR
            j.output_path = out_path
        self.workers.pop(jid, None)
        self.job_complete.emit(jid, success, out_path)
        self._schedule()
