"""
Video Studio job types, registered with the Phase 1 runner (one queue, two
lanes — see studio_api/jobs/runner.py).

Each type is added in the milestone that implements it, never earlier, so no
job type exists that cannot really run:

  type                 lane   output        milestone
  video.prepare        light  derivatives   M2
  video.analyze        light  data          M4
  video.plan           light  data          M5
  video.preview        light  data (cache)  M7
  video.transcribe     heavy  data          M6
  video.extract_audio  heavy  media         M6
  video.stabilize      heavy  media (a version)  M7 (M6 decision Q5)
  video.render         heavy  media         M7
"""
from __future__ import annotations

REGISTERED: list = []          # names registered so far


def register() -> None:
    """Called once by init_studio(). Milestones append their JobType here."""
    from . import analyze, extract_audio, plan_job, prepare, preview_job, render_job, stabilize, transcribe
    for mod in (prepare, analyze, plan_job, extract_audio, transcribe, preview_job, render_job, stabilize):
        mod.register()
        if mod.TYPE not in REGISTERED:
            REGISTERED.append(mod.TYPE)
