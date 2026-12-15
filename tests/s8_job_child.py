"""
Child process for tests/test_m8_restart_analysis_transcribe.py (M8 S8, plan §7.3 "restart during prepare,
analysis or transcription"). It runs ONE queued job through the real Worker.run_one against the test
session's data folder and database (the AIKINZ_* environment is inherited from pytest), so the test can kill
this process (the interpreter itself: its pid is printed, since sys.executable in a venv is a launcher that
starts the interpreter as its child) with TerminateProcess while the job is active: no `finally`, no shutdown code runs, exactly
as when the server process dies.

  argv[1] = JSON {"job_id": ..., "type": ..., "fake_asr_model_dir": optional path}

With fake_asr_model_dir, the same two stand-ins as tests/test_transcribe_job.py's `fake` fixture are applied
(the engine versions are the tested ones; the model bundle "is installed" in that folder with its expected
digest). The speech engine inside asr_worker.py is replaced through AIKINZ_ASR_FAKE_ENGINE, which the test sets
and this process inherits. No ASR package or model is installed or downloaded.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

args = json.loads(sys.argv[1])

import web_server  # noqa: E402,F401  registers the job types; AIKINZ_DISABLE_WORKER=1 is inherited

if args.get("fake_asr_model_dir"):
    from studio_api import models
    from studio_api.video import asr

    model_dir = args["fake_asr_model_dir"]
    asr._version = lambda dist: asr.TESTED.get(dist)
    asr.model_info = lambda engine, model: (
        {"path": model_dir, "digest": models.bundle_digest(models.BUNDLES[model])}
        if model in models.BUNDLES else None)

from studio_api.jobs import repository as repo  # noqa: E402
from studio_api.jobs.runner import Worker  # noqa: E402

w = Worker()
row = repo.claim_next(w.conn, include_types=[args["type"]])
if row is None or row["id"] != args["job_id"]:
    sys.exit(f"expected to claim {args['job_id']}, got {row['id'] if row else None}")
print("claimed", os.getpid(), flush=True)   # the real interpreter, not the venv launcher
w.run_one(row)
print("finished", flush=True)
