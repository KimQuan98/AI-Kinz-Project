"""
video.transcribe — speech to text (PHASE3_M6_PLAN.md §2.3–§2.5, §5.1):
a heavy-lane, data-only job.

  1. Re-checks: the engine is still usable at the versions in the request,
     the model bundle is still installed with the requested digest, and
     there is free space for twice the PCM.
  2. FFmpeg (tracked by the job, real progress from out_time_us) decodes the
     first audio stream to 16 kHz mono s16 PCM in the job's temporary folder.
  3. The child process (asr_worker.py) reads the PCM memory-mapped, block by
     block (S = 600 s, O = 30 s), and prints one JSON line per segment.
     Every line is validated here: closed keys, finite numbers, end > start,
     inside its block and in order, text limits. Anything else fails the job.
  4. The blocks are merged (transcript_merge.py) and the result is stored with
     the job's completion in one transaction; on_commit re-checks the file
     (live, not purged) and the bundle digest under the write lock, and the
     runner re-checks the cancel flag in the same transaction (so a Clear
     that came first wins).
  5. Progress is real: decoding 0–10 %, then block offset + segment end over
     the duration; 100 only on commit.

Request key = SHA-256 of the canonical JSON of {media_id, engine,
engine_versions, model, model_digest, requested_language, beam_size,
vad_filter, quiet_speech, vad_parameters, speech_regions, first_word_onset, audio_filter, chinese_script,
word_timestamps: true, block_stride_s, block_overlap_s, transcriber_version}: the same key returns
the stored transcript or the active job; a different key (e.g. a changed
bundle digest, another spoken language, Include quiet speech) makes a new job.

Transcription sessions (owner UI follow-up): a request may name the caption
track it is made for, session = {sequence_id, caption_track_id}. The session
is part of the request identity (added to the key only when present, so
requests without one keep their keys): each caption track has its own
transcript and jobs, a new track starts with none, and the same request for
the same track is still deduplicated (stored transcript or active job).
latest / job_status / clear take the session and see only that track's
transcripts and jobs; without one they behave as before (the whole file).

Language check (S4 review): the child reports the language it hears
(asr_worker.check_language) also when the user chose one; language_check()
turns that into match / mismatch / uncertain / not_checked. A chosen
language is always used as given — the result only carries the warning.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import sys
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Optional

from .. import models
from ..db import transaction, utcnow
from ..jobs import procs, repository as repo
from ..jobs.runner import JobType, register_job_type
from . import asr, probe, transcript_merge as tm, zh_script

TYPE = "video.transcribe"
QUALITY = {"standard": 5, "fast": 1}
SR = 16_000
LIMITS = {"json_bytes": 8 * 1024 * 1024, "words": 200_000, "segment_chars": 2_000, "word_chars": 200}
WORKER = Path(__file__).with_name("asr_worker.py")
DECODE_SPAN = (0.0, 10.0)


class TranscribeRefused(Exception):
    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code, self.status = code, status


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def session_of(sequence_id: Optional[str], caption_track_id: Optional[str]) -> Optional[dict]:
    if sequence_id is None and caption_track_id is None:
        return None
    return {"sequence_id": sequence_id, "caption_track_id": caption_track_id}


def request_params(media_id: str, engine: str, model: str, language: str, quality: str, vad_filter: bool,
                   quiet_speech: bool = False, session: Optional[dict] = None) -> dict:
    """The request identity (§5.1). Raises TranscribeRefused when the engine
    or model cannot run."""
    st = asr.engine_status(engine)
    if not st["installed"]:
        raise TranscribeRefused("engine_unavailable", st["reason"])
    if not st["usable"]:
        raise TranscribeRefused("untested_combination" if st["installed"] else "engine_unavailable", st["reason"])
    if model not in models.BUNDLES:
        raise TranscribeRefused("model_not_installed", "Unknown model.")
    info = asr.model_info(engine, model)
    if not info:
        raise TranscribeRefused("model_not_installed",
                                f"The {model} model is not installed. Download it in the Model Center.")
    return {"media_id": media_id, "engine": engine,
            "engine_versions": {k: v for k, v in sorted(st["versions"].items())},
            "model": model, "model_digest": info["digest"], "requested_language": language,
            "beam_size": QUALITY[quality], "vad_filter": bool(vad_filter),
            "quiet_speech": bool(quiet_speech), "vad_parameters": asr.vad_parameters(bool(quiet_speech)),
            "speech_regions": dict(asr.SPEECH_REGIONS) if vad_filter else None,
            "first_word_onset": dict(asr.FIRST_WORD_ONSET),
            "audio_filter": asr.audio_filter(bool(quiet_speech)), "chinese_script": asr.CHINESE_SCRIPT,
            "word_timestamps": True,
            "block_stride_s": asr.BLOCK_STRIDE_S, "block_overlap_s": asr.BLOCK_OVERLAP_S,
            "transcriber_version": asr.TRANSCRIBER_VERSION,
            "untested_combination": not st["tested_combination"], "session": session}


def request_key(params: dict) -> str:
    ident = {k: params[k] for k in ("media_id", "engine", "engine_versions", "model", "model_digest",
                                    "requested_language", "beam_size", "vad_filter", "quiet_speech",
                                    "vad_parameters", "speech_regions", "first_word_onset", "audio_filter", "chinese_script",
                                    "word_timestamps", "block_stride_s", "block_overlap_s",
                                    "transcriber_version")}
    if params.get("session") is not None:
        ident["session"] = params["session"]
    return hashlib.sha256(_canonical(ident)).hexdigest()


# ── child output validation (§2.5) ─────────────────────────────────────────

class BadOutput(RuntimeError):
    pass


def _reject_constant(c):
    raise BadOutput(f"the transcription engine produced a non-finite number ({c})")


def _clean(text, limit: int, what: str) -> str:
    if not isinstance(text, str):
        raise BadOutput(f"{what} is not text")
    t = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C" or ch == " ")
    if len(t) > limit:
        raise BadOutput(f"{what} is longer than {limit} characters")
    return t


def _int(v, what):
    if isinstance(v, bool) or not isinstance(v, int):
        raise BadOutput(f"{what} is not a whole number")
    return v


def _num(v, what, lo=None, hi=None, none_ok=True):
    if v is None and none_ok:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise BadOutput(f"{what} is not a finite number")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise BadOutput(f"{what} is out of range")
    return float(v)


_KEYS = {
    "ready": {"type", "versions"},
    "block": {"type", "block"},
    "language": {"type", "block", "language", "probability", "requested_probability", "method"},
    "segment": {"type", "block", "start", "end", "text", "avg_logprob", "no_speech_prob", "words"},
    "block_done": {"type", "block"},
    "done": {"type", "stats"},
}


class OutputReader:
    """Validates the child's lines in order and collects the blocks."""

    def __init__(self, blocks_ms, on_progress=None, duration_ms=1):
        self.blocks_ms = blocks_ms
        self.blocks = [{"start": s, "end": e, "segments": []} for s, e in blocks_ms]
        self.cur = -1
        self.closed = set()
        self.versions = None
        self.language = None
        self.language_probability = None
        self.requested_probability = None
        self.language_method = None
        self.stats = None
        self.words = 0
        self.on_progress = on_progress
        self.duration_ms = max(1, duration_ms)

    def line(self, raw: str) -> None:
        raw = raw.strip()
        if not raw:
            return
        try:
            obj = json.loads(raw, parse_constant=_reject_constant)
        except BadOutput:
            raise
        except ValueError:
            raise BadOutput("the transcription engine produced a malformed line")
        if not isinstance(obj, dict) or obj.get("type") not in _KEYS or set(obj) != _KEYS[obj["type"]]:
            raise BadOutput("the transcription engine produced an unexpected line")
        if self.stats is not None:
            raise BadOutput("output after the end")
        t = obj["type"]
        if t == "ready":
            if self.versions is not None or not isinstance(obj["versions"], dict):
                raise BadOutput("bad ready line")
            self.versions = {str(k): (None if v is None else str(v)) for k, v in obj["versions"].items()}
            return
        if self.versions is None:
            raise BadOutput("output before the engine was ready")
        if t == "done":
            if len(self.closed) != len(self.blocks) or not isinstance(obj["stats"], dict):
                raise BadOutput("the engine ended before every block was transcribed")
            self.stats = {str(k): _num(v, "a statistic") for k, v in obj["stats"].items()}
            return
        k = _int(obj["block"], "block")
        if t == "block":
            if k != self.cur + 1 or k >= len(self.blocks):
                raise BadOutput("blocks out of order")
            self.cur = k
            return
        if k != self.cur or k in self.closed:
            raise BadOutput("a line for the wrong block")
        if t == "block_done":
            self.closed.add(k)
            if self.on_progress:
                self.on_progress(self.blocks[k]["end"])
            return
        if t == "language":
            lang = obj["language"]
            if self.language is not None or lang not in asr.LANGUAGES:
                raise BadOutput("bad language line")
            if obj["method"] not in ("check", "engine"):
                raise BadOutput("bad language line")
            self.language = lang
            self.language_probability = _num(obj["probability"], "language probability", 0, 1)
            self.requested_probability = _num(obj["requested_probability"], "language probability", 0, 1)
            self.language_method = obj["method"]
            return
        # segment
        b0, b1 = self.blocks_ms[k]
        s, e = _int(obj["start"], "segment start"), _int(obj["end"], "segment end")
        if not (b0 <= s < e <= b1):
            raise BadOutput("a segment lies outside its block or has end <= start")
        segs = self.blocks[k]["segments"]
        if segs and s < segs[-1]["start"]:
            raise BadOutput("segment times go backwards")
        words = obj["words"]
        if not isinstance(words, list) or not words:
            raise BadOutput("a segment has no words")
        last = segs[-1]["words"][-1]["start"] if segs else b0
        out = []
        for w in words:
            if not isinstance(w, list) or len(w) != 4:
                raise BadOutput("bad word")
            ws, we = _int(w[0], "word start"), _int(w[1], "word end")
            if not (b0 <= ws < we <= b1) or not (s <= ws and we <= e):
                raise BadOutput("a word lies outside its segment or block, or has end <= start")
            if ws < last:
                raise BadOutput("word times go backwards")
            last = ws
            out.append({"start": ws, "end": we, "word": _clean(w[2], LIMITS["word_chars"], "a word"),
                        "p": _num(w[3], "word probability", 0, 1, none_ok=False)})
        self.words += len(out)
        if self.words > LIMITS["words"]:
            raise BadOutput(f"the transcript has more than {LIMITS['words']} words")
        segs.append({"start": s, "end": e, "text": _clean(obj["text"], LIMITS["segment_chars"], "a segment"),
                     "avg_logprob": _num(obj["avg_logprob"], "avg_logprob"),
                     "no_speech_prob": _num(obj["no_speech_prob"], "no_speech_prob", 0, 1), "words": out})
        if self.on_progress:
            self.on_progress(e)


def language_check(requested: str, reader: "OutputReader") -> dict:
    """What the child heard, against what the user chose (S4 review §2).
    status: auto (nothing chosen) · match · mismatch (a confident, different
    language: the UI warns and offers Use detected language) · uncertain (a
    different language, but not confident enough to say so definitely, or a
    closely related pair such as Malay/Indonesian) · not_checked (too little
    speech to check)."""
    out = {"requested": requested, "detected": reader.language, "probability": reader.language_probability,
           "requested_probability": reader.requested_probability, "method": reader.language_method,
           "min_probability": asr.MISMATCH_MIN_P}
    if reader.language is None:
        status = "not_checked"
    elif requested == "auto":
        status = "auto"
    elif reader.language == requested:
        status = "match"
    elif (reader.language_method == "check" and (reader.language_probability or 0) >= asr.MISMATCH_MIN_P
          and (reader.requested_probability or 0) <= asr.MISMATCH_MAX_REQUESTED_P
          and frozenset((requested, reader.language)) not in asr.CLOSE_LANGUAGES):
        status = "mismatch"
    else:
        status = "uncertain"
    out["status"] = status
    return out


# ── the job ────────────────────────────────────────────────────────────────

def _child_env() -> dict:
    keep = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "PATH", "TEMP", "TMP", "NUMBER_OF_PROCESSORS",
            "PROCESSOR_ARCHITECTURE", "LOCALAPPDATA", "USERPROFILE", "HOMEDRIVE", "HOMEPATH")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
               HF_HUB_DISABLE_IMPLICIT_TOKEN="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    if os.environ.get("AIKINZ_ASR_FAKE_ENGINE"):           # tests only
        env["AIKINZ_ASR_FAKE_ENGINE"] = os.environ["AIKINZ_ASR_FAKE_ENGINE"]
    return env


def child_command() -> list:
    return [sys.executable, "-I", str(WORKER)]


def decode_args(src, pcm, audio_filter=None, thread_args=()) -> list:
    """FFmpeg arguments: the first audio stream → 16 kHz mono s16le PCM in
    the job's temporary folder. The user's file is only read. An ASR-only
    filter (Include quiet speech) runs after the downmix and resampling, so
    its sample positions are the PCM's own (it must not delay the audio:
    tests/test_quiet_speech.py checks the alignment)."""
    if audio_filter:
        conv = ["-af", f"aformat=sample_fmts=fltp:channel_layouts=mono,aresample={SR},{audio_filter}"]
    else:
        conv = ["-ac", "1", "-ar", str(SR)]
    return ["-i", str(src), "-map", "0:a:0", "-vn", "-sn", "-dn", *conv,
            "-acodec", "pcm_s16le", "-f", "s16le", *thread_args, str(pcm)]


def worker_request(pcm, samples: int, params: dict, model_path: str, threads: int):
    """(request for asr_worker, blocks in ms) for a decoded PCM file."""
    dur_ms = samples * 1000 // SR
    blocks_ms = tm.plan_blocks(dur_ms, int(params["block_stride_s"] * 1000), int(params["block_overlap_s"] * 1000))
    blocks_samples = [[s * SR // 1000, min(samples, e * SR // 1000)] for s, e in blocks_ms]
    req = {"pcm": str(pcm), "sample_rate": SR, "blocks": blocks_samples, "engine": params["engine"],
           "model_dir": model_path, "model_digest": params["model_digest"],
           "language": params["requested_language"], "beam_size": params["beam_size"],
           "vad_filter": params["vad_filter"], "vad_parameters": params.get("vad_parameters"),
           "speech_regions": params.get("speech_regions"), "first_word_onset": params.get("first_word_onset"),
           "languages": list(asr.LANGUAGES), "threads": threads}
    return req, blocks_ms


def _handler(ctx):
    items = ctx.input_items()
    if len(items) != 1:
        raise RuntimeError("Transcription needs exactly one file.")
    mid, src = items[0]
    params = ctx.config["params"]
    # re-check the engine and model at start (they may have changed since queueing)
    st = asr.engine_status(params["engine"])
    if not st["usable"]:
        raise RuntimeError(st["reason"] or "The transcription engine is unavailable.")
    if {k: v for k, v in sorted(st["versions"].items())} != params["engine_versions"]:
        raise RuntimeError("The transcription engine's versions changed since this job was queued.")
    info = asr.model_info(params["engine"], params["model"])
    if not info or info["digest"] != params["model_digest"]:
        raise RuntimeError("The model changed or was removed since this job was queued.")
    facts = probe.describe(src)
    if not facts.get("audio"):
        raise RuntimeError("The file has no audio.")
    duration_s = float(facts.get("duration_s") or 0)
    if duration_s <= 0:
        raise RuntimeError("Could not read the file's duration.")
    need = int(2 * duration_s * SR * 2) + (16 << 20)
    if shutil.disk_usage(ctx.tmp_dir).free < need:
        raise RuntimeError(f"Not enough free disk space for transcription ({need // (1 << 20)} MB needed).")
    t0 = time.monotonic()
    pcm = ctx.tmp_dir / "audio16k.pcm"
    ctx.ffmpeg(decode_args(src, pcm, params.get("audio_filter"), ctx.thread_args()),
               duration_s=duration_s, step="Decoding audio", progress_span=DECODE_SPAN)
    if ctx.cancelled():
        raise procs.JobCancelled()
    samples = pcm.stat().st_size // 2
    if samples < SR // 10:
        raise RuntimeError("The file's audio is too short to transcribe.")
    dur_ms = samples * 1000 // SR
    req, blocks_ms = worker_request(pcm, samples, params, info["path"], ctx.threads)
    ctx.progress(DECODE_SPAN[1], "Transcribing")
    hi = 99.0

    def prog(end_ms):
        ctx.progress(min(hi, DECODE_SPAN[1] + (hi - DECODE_SPAN[1]) * end_ms / dur_ms))
    reader = OutputReader(blocks_ms, prog, dur_ms)
    run = procs.run_child(ctx.job_id, child_command(), stdin_text=json.dumps(req) + "\n",
                          on_line=reader.line, env=_child_env(), is_cancelled=ctx.cancelled, log=ctx.log,
                          timeout_s=ctx.remaining_s(), name="transcription process")
    if reader.stats is None:
        raise BadOutput("the transcription engine ended without finishing")
    language = reader.language if params["requested_language"] == "auto" else params["requested_language"]
    simplified = (zh_script.simplify_blocks(reader.blocks)
                  if language == "zh" and params.get("chinese_script") == "simplified" else 0)
    merged = tm.merge_blocks(reader.blocks)
    wall = time.monotonic() - t0
    result = {
        "engine": params["engine"], "engine_versions": params["engine_versions"],
        "model": params["model"], "model_digest": params["model_digest"], "compute_type": "int8",
        "beam_size": params["beam_size"], "vad_filter": params["vad_filter"], "word_timestamps": True,
        "speech_regions": params.get("speech_regions"), "first_word_onset": params.get("first_word_onset"),
        "quiet_speech": bool(params.get("quiet_speech")),
        "requested_language": params["requested_language"],
        "language_check": language_check(params["requested_language"], reader),
        "language": language, "chinese_script": params.get("chinese_script") if language == "zh" else None,
        "script_converted_chars": simplified,
        "language_probability": reader.language_probability if params["requested_language"] == "auto" else None,
        "duration_s": round(dur_ms / 1000, 3), "transcriber_version": asr.TRANSCRIBER_VERSION,
        "untested_combination": bool(params.get("untested_combination")),
        "segments": merged["segments"], "blocks": merged["blocks"],
        "summary": tm.summary(merged["blocks"]),
        "stats": {"wall_s": round(wall, 1), "rtf": round(wall / max(0.001, dur_ms / 1000), 3),
                  "threads": ctx.threads, "peak_rss_mb": max(filter(None, [reader.stats.get("peak_rss_mb"), run["peak_memory_mb"]]), default=None),
                  "boundary_flags": merged["boundary_flags"], "words": merged["words"],
                  "child": reader.stats},
    }
    if len(json.dumps(result)) > LIMITS["json_bytes"]:
        raise RuntimeError("The transcript is larger than 8 MB.")
    return {"media_id": mid, "request_key": ctx.config["request_key"], "params": params, "result": result}


def _on_commit(conn, job_row, out: dict) -> dict:
    owner = job_row["owner_user_id"]
    mid = out["media_id"]
    if not conn.execute("SELECT 1 FROM media_assets WHERE id=? AND owner_user_id=? AND purged_at IS NULL",
                        (mid, owner)).fetchone():
        raise RuntimeError("The file was deleted while it was being transcribed.")
    params, result = out["params"], out["result"]
    info = asr.model_info(params["engine"], params["model"])
    if not info or info["digest"] != params["model_digest"]:
        raise RuntimeError("The model changed while the file was being transcribed.")
    conn.execute("DELETE FROM transcripts WHERE owner_user_id=? AND media_id=? AND request_key=?",
                 (owner, mid, out["request_key"]))
    conn.execute(
        "INSERT INTO transcripts(id, owner_user_id, media_id, engine, model, language, result_json, created_at,"
        " request_key, params_json, transcriber_version, model_digest) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (uuid.uuid4().hex, owner, mid, params["engine"], params["model"], result["language"],
         json.dumps(result, ensure_ascii=False), utcnow(), out["request_key"], json.dumps(params),
         asr.TRANSCRIBER_VERSION, params["model_digest"]))
    return {"media_id": mid, "language": result["language"], "words": result["stats"]["words"],
            "boundary_flags": result["stats"]["boundary_flags"]}


def _max_runtime(ctx) -> int:
    r = ctx.worker.conn.execute(
        "SELECT MAX(m.duration_s) FROM job_inputs i JOIN media_assets m ON m.id=i.media_id"
        " AND m.owner_user_id=i.owner_user_id WHERE i.job_id=?", (ctx.job_id,)).fetchone()
    return asr.time_limit_s(ctx.config["params"]["model"], float(r[0] or 0))


JOB = JobType(name=TYPE, handler=_handler, output_media_type=None, lane="heavy",
              on_commit=_on_commit, max_runtime_s=_max_runtime)


def register() -> None:
    register_job_type(JOB)


# ── API helpers ────────────────────────────────────────────────────────────

def _session_where(column: str, path: str, session: Optional[dict]) -> tuple[str, list]:
    """SQL that keeps one caption track's rows (session given) or every row (None)."""
    if session is None:
        return "", []
    return (f" AND json_extract({column},'{path}.sequence_id')=? AND json_extract({column},'{path}.caption_track_id')=?",
            [session["sequence_id"], session["caption_track_id"]])


def _active_jobs(conn, owner: int, media_id: str, session: Optional[dict] = None):
    where, args = _session_where("j.config_json", "$.params.session", session)
    return conn.execute(
        f"SELECT j.* FROM jobs j JOIN job_inputs i ON i.job_id=j.id AND i.owner_user_id=j.owner_user_id"
        f" WHERE j.owner_user_id=? AND j.type=? AND i.media_id=?"
        f" AND j.status IN ('queued',{','.join(repr(s) for s in repo.ACTIVE)}){where}"
        f" ORDER BY j.created_at DESC", (owner, TYPE, media_id, *args)).fetchall()


def queue(conn, owner: int, media_row, params: dict):
    """('transcript', row) for a stored transcript with the same request key,
    ('job', id) for the active job with that key, or a new job — checked and
    created in one write transaction. May raise QueueFull / InputUnavailable."""
    key = request_key(params)
    with transaction(conn):
        hit = conn.execute("SELECT * FROM transcripts WHERE owner_user_id=? AND media_id=? AND request_key=?",
                           (owner, media_row["id"], key)).fetchone()
        if hit:
            return "transcript", hit
        for j in _active_jobs(conn, owner, media_row["id"]):
            if json.loads(j["config_json"]).get("request_key") == key:
                return "job", j["id"]
        jid = repo.create_job_in_tx(conn, owner, TYPE, {"params": params, "request_key": key},
                                    [media_row["id"]], media_row["project_id"])
        return "job", jid


def transcript_dict(row) -> Optional[dict]:
    if not row:
        return None
    result = json.loads(row["result_json"])
    params = json.loads(row["params_json"]) if row["params_json"] else {}
    return {"session": params.get("session"), "id": row["id"], "media_id": row["media_id"], "engine": row["engine"], "model": row["model"],
            "language": row["language"], "created_at": row["created_at"], "request_key": row["request_key"],
            "model_digest": row["model_digest"], "transcriber_version": row["transcriber_version"],
            "result": result}


def latest(conn, owner: int, media_id: str, session: Optional[dict] = None):
    """The newest transcript of the file; with a session, the newest of that caption track only."""
    where, args = _session_where("params_json", "$.session", session)
    return conn.execute(f"SELECT * FROM transcripts WHERE owner_user_id=? AND media_id=?{where}"
                        " ORDER BY created_at DESC, rowid DESC LIMIT 1", (owner, media_id, *args)).fetchone()


def latest_without_session(conn, owner: int, media_id: str):
    """The newest transcript made without a caption track (an older client or the API alone)."""
    return conn.execute("SELECT * FROM transcripts WHERE owner_user_id=? AND media_id=?"
                        " AND json_extract(params_json,'$.session') IS NULL"
                        " ORDER BY created_at DESC, rowid DESC LIMIT 1", (owner, media_id)).fetchone()


def by_id(conn, owner: int, media_id: str, transcript_id: str):
    return conn.execute("SELECT * FROM transcripts WHERE owner_user_id=? AND media_id=? AND id=?",
                        (owner, media_id, transcript_id)).fetchone()


def session_matches(row, session: dict) -> bool:
    params = json.loads(row["params_json"]) if row["params_json"] else {}
    return params.get("session") == session


def job_status(conn, owner: int, media_id: str, session: Optional[dict] = None) -> Optional[dict]:
    rows = _active_jobs(conn, owner, media_id, session)
    where, args = _session_where("j.config_json", "$.params.session", session)
    j = rows[0] if rows else conn.execute(
        "SELECT j.* FROM jobs j JOIN job_inputs i ON i.job_id=j.id AND i.owner_user_id=j.owner_user_id"
        f" WHERE j.owner_user_id=? AND j.type=? AND i.media_id=?{where} ORDER BY j.created_at DESC LIMIT 1",
        (owner, TYPE, media_id, *args)).fetchone()
    if not j:
        return None
    cfg = json.loads(j["config_json"])
    return {"id": j["id"], "status": j["status"], "progress": j["progress"], "step": j["current_step"],
            "error": j["error_summary"], "cancel_requested": bool(j["cancel_requested"]),
            "model": cfg.get("params", {}).get("model"), "session": cfg.get("params", {}).get("session")}


def clear(conn, owner: int, media_id: str, session: Optional[dict] = None) -> dict:
    """Clear transcript (§5.1): in ONE write transaction, cancel every active
    transcription job of the file and delete all of its transcripts. The
    job's commit re-checks its cancel flag under the same write lock, so
    whichever comes first a cleared transcript is never written back.
    Returns {cleared, cancelled_jobs, running}; the caller stops the running
    jobs' processes after the commit. With a session, only that caption
    track's jobs and transcripts."""
    where, args = _session_where("params_json", "$.session", session)
    with transaction(conn):
        jobs = _active_jobs(conn, owner, media_id, session)
        cancelled = [{"id": j["id"], "status": repo.cancel_in_tx(conn, j["id"], owner, "because the transcript was cleared")}
                     for j in jobs]
        n = conn.execute(f"DELETE FROM transcripts WHERE owner_user_id=? AND media_id=?{where}",
                         (owner, media_id, *args)).rowcount
    running = [c["id"] for c in cancelled if c["status"] not in ("cancelled", None, "queued")]
    return {"cleared": n, "cancelled_jobs": cancelled, "running": running}
