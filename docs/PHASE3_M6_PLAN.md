# Phase 3 / M6: Captions and Audio — implementation plan and test strategy

Status: **revision 1, for review. Planning only: no M6 code, dependency, migration or package change has been made.**
- It builds on M5, which was formally accepted at `c41b8a5`, `d890552`, `ea4f9e9`, `ca8945f` and `d035a5b`.
- It covers the M6 scope in `PHASE3_PLAN.md` §8, the M6 row of §10 (including the additions approved after M3), and decisions D1 and D3 (§12).
- Three proposals change something already approved. Each is marked **Proposed change** where it appears and is listed in §12: ducking by a measured speech envelope instead of `sidechaincompress` (C6), a new `loop` field on audio clips (C5), and an optional CJK caption font (C9). Nothing else changes approved scope.

**What M6 is:**
- speech-to-text as an **optional** engine;
- captions that work **with or without** transcription;
- the audio controls and their saved settings;
- the keyboard, track-management and accessibility work approved after M3.

**What M6 is not:** rendering. Where a control needs the M7 renderer before it can be heard or seen in an exported file, this plan says so (§6.6). M6 never claims rendering exists.

---

## 1. Source audit: what exists and what is missing

Audited on `phase3/video-studio` at `d035a5b`, by reading the code and running checks, not from the documents.

### 1.1 Backend

| Existing piece | Where | State | How M6 uses it |
|---|---|---|---|
| Timeline schema v1: caption tracks (`language`, `hidden`, `locked`, `style`, `cues`), the full caption style (`font`, `size`, `color`, `outline`, `outline_px`, `bold`, `box`, `box_color`, `box_opacity`, `position`, `margin_v`, `max_chars_per_line`), cues of 0.2–20 s with at most 500 characters and 3 lines | `studio_api/video/timeline.py` | Implemented (M1) | Captions are stored here. No change, apart from C5 below. |
| Audio clips: `gain_db` (−60…+24), `muted`, `fade_in_us`, `fade_out_us`, `effects: [{op: "denoise", params: {method: afftdn\|anlmdn, strength 1–30}}]` | same | Implemented (M1, validator only) | The per-clip controls. Denoise has no UI yet. |
| Audio tracks: `role`, `gain_db` (−60…+12), `muted`, `solo`, `duck {under, amount_db 0–40, attack_ms, release_ms}`; `master {gain_db, loudness_target off/−14/−16/−23, limiter}` | same | Implemented (M1, validator only) | The mixer settings. Duck and master have no UI yet. |
| `FONTS = ("Inter", "Noto Sans")` allow-list | same | List only: **no font files exist** in the repo | D3 fonts (§4). |
| Text cleaning: control and format characters removed, including bidi overrides | `timeline._text` | Implemented | Kept. ASS escaping is added in the writer (§3.6). |
| `transcripts` table (`engine`, `model`, `language`, `result_json`) | migration `0003` | **Empty, never written.** No request key, no version. | Stores transcripts. Needs migration 0006 (§5.2). |
| Purge and project delete clean up `video_analyses` and `cut_plans` | `media_delete.py` | **Does not delete `transcripts`** | Fixed in M6 (§5.2). It is not a live bug today, because nothing writes transcripts yet. |
| Job runner: two lanes, thread budgets (`LANE_THREADS`), per-job deadline and watchdog, data-only jobs with `on_commit` re-checks under the write lock, media outputs | `jobs/runner.py` | Implemented (M1) | `video.transcribe` (data, heavy) and `video.extract_audio` (media, heavy). |
| Per-job process tracking and kill (`procs._register`, `kill_job`) | `jobs/procs.py` | FFmpeg only | Generalised so the transcription child process is killed the same way (C1). |
| Job type list with `video.transcribe` and `video.extract_audio` reserved for M6 | `video/jobs.py` | Reserved, not registered | Registered in M6. |
| Model Center: allow-listed, HTTPS, exact-host check including redirects, size cap, SHA-256 check, atomic rename, started only by a user click | `studio_api/models.py` | Implemented, **single file per model** | Extended to multi-file model folders (C2). |
| Subtitle upload validation: ≤ 2 MB (`MAX_SUBTITLE_BYTES`), UTF-8, contains `-->` (SRT/VTT) or `[Script Info]` (ASS) | `media_validation.validate_subtitle` | Implemented (Phase 1). It checks the file looks like a subtitle file but does **not** parse it. | Import reads these files with the new strict parser (§3.4). |
| Waveform peaks (100 per second) made by `video.prepare` for every audio or video file | `video/prepare.py` | Implemented (M2) | Reused for every waveform, including extracted audio, which is prepared like any upload. No second waveform system. |
| M4 analysis: speech ranges (Silero) or sound ranges (energy), in source seconds | `video_analyses` | Implemented (M4) | The ducking envelope (C6) and transcription block boundaries (§2.4). |
| Capability report: `whisper` says "Install openai-whisper"; **`video_analysis` still says "Arrives in Phase 3"** | `capabilities.py` | The second is stale since M4 | Both corrected in M6 (§2.7). |
| Legacy processors: `normalize` (single-pass `loudnorm`), `anlmdn` denoise, `duck_music` (a fixed −15 dB, not real ducking), `extract_audio`, `add_subtitles` | `processors.py` | Legacy UI | Their filter settings are reused where stated. Their behaviour is not changed. |
| Speech-to-text packages | venv | **None installed** (`faster_whisper`, `ctranslate2`, `av`, `whisper` and `torch` all absent; checked) | Optional install (§9). |

### 1.2 Frontend

| Existing piece | Where | State | How M6 uses it |
|---|---|---|---|
| Edit commands: add, append, move, trim, split, lift and ripple delete, link and unlink, `setClipProps` (gain, mute, fades), `setTrackProps` (hidden, locked, muted, solo, gain, name), `addTrack` (video and audio only), `removeTrack`, snapping | `commands.ts` (vitest) | Implemented (M3) | New commands are added beside these (§7.1). The locked-track rule applies to all of them. |
| Caption lane drawn with `visibleCues` (virtualised) | `TimelinePanel.tsx` | **Read-only:** cues cannot be selected, dragged or edited | Becomes editable (§3.3). |
| Quick Preview: clip and track gain, mute, solo and fades on one Web Audio graph (`gainAt`, linear fades), with meters | `QuickPreview.tsx`, `playback.ts`, `audioEngine.ts` | Implemented (M3) | Adds master gain, the loop mapping, ducking and the caption overlay (§6.6). |
| Captions and Audio tabs | `VideoStudioPage.tsx` | "Captions are not built yet" and "Audio tools are not built yet" | Become live. |
| Clip inspector: speed, clip volume, mute, fades, track volume, opacity, "Add to timeline" | `ClipInspector.tsx` | **No start, in or out time fields:** trimming and moving need a pointer | Time fields added for keyboard-only work (§8.4). |
| Keyboard: Ctrl+S, Ctrl+Z, Ctrl+Y and Ctrl+Shift+Z, Space, S, Delete, Shift+Delete, Escape (page); ←/→, Home and End **only while the ruler has focus** | `VideoStudioPage.tsx`, `TimelinePanel.tsx` | Implemented (M3) | Extended (§8.1). Every existing key is kept. |
| Clip selection: click; Shift or Ctrl+click toggles | `TimelinePanel.tsx` | Implemented | Kept. Box selection is added (§8.2). |
| Empty-lane drag moves the playhead; Alt+drag on a clip moves the playhead; bin drops work at the playhead | `playheadDrag.ts` | Accepted in M5 | Unchanged. Box selection uses **Shift+drag** (§8.2). |
| Accessibility: global `:focus-visible` ring, ruler `role="slider"` with `aria-valuetext`, resize handle with `aria-valuenow`, `aria-label`s on track buttons; clips are `role="button"` with `tabIndex={-1}` (not reachable by Tab) | various | Partial | The accessibility build (§8.4). |
| `TrackInspector`, `CaptionEditor`, `CaptionStyle`, `TranscribePanel`, `AudioMixer` | `PHASE3_PLAN.md` §2.3 | **Planned, not created** | Created in M6. |

---

## 2. Transcription (D1)

### 2.1 Engines

| Engine | When it is used | Status on this machine |
|---|---|---|
| **faster-whisper** 1.2.1 on CTranslate2 4.9.1, CPU, `compute_type="int8"` | First choice when installed | **Unavailable** until `requirements-asr.txt` and a model are installed. Benchmarked in M6 (§2.6). |
| **openai-whisper** | Only when the package is **already installed** and one of its checkpoints is **already on disk** (C3) | **Unavailable**: it needs PyTorch, which this machine does not have. The adapter is unit-tested with a fake module and labelled **Untested** in the report. |
| None | | The panel shows **Unavailable**, the reason and how to install. Import, editing and export of captions keep working (§3). |

Both engines go through one interface, `transcribe.Engine`: `available() -> (bool, reason)`, `models() -> [...]` and `run(audio_blocks, options, on_segment)`. The job never imports an engine in the web process.

### 2.2 Models (Model Center, C2)

| Name | Source (revision-pinned) | Files and SHA-256 | Total | Licence |
|---|---|---|---|---|
| `whisper_tiny` | `huggingface.co/Systran/faster-whisper-tiny` @ `d90ca5fe260221311c53c58e660288d3deb8d356` | `model.bin` 75,538,270 B `dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1`; `config.json` 2,249 B `a73a28cdfe1c43ccc7202fa333d1f89c202477271407ae9a7f19afa52039cac8` | 78.2 MB | MIT |
| `whisper_base` (**default**) | `…/faster-whisper-base` @ `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66` | `model.bin` 145,217,532 B `d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9`; `config.json` 2,309 B `56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a` | 147.9 MB | MIT |
| `whisper_small` | `…/faster-whisper-small` @ `536b0662742c02347bc0e980a01041f333bce120` | `model.bin` 483,546,902 B `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671`; `config.json` 2,370 B `b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828` | 486.2 MB | MIT |

**Files every model also needs** (identical in all three at the pinned revisions):
- `tokenizer.json`: 2,203,239 B, `fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab`
- `vocabulary.txt`: 459,861 B, `34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913`

**Where the values came from:**
- The `model.bin` hashes and all sizes come from the Hugging Face API (LFS object ids).
- The hashes of the three small text files were computed on 2026-12-02 from the pinned revisions; the downloaded copies were then deleted.
- Each file is downloaded from `https://huggingface.co/<repo>/resolve/<revision>/<file>`, so a later push to the repository cannot change what is installed.

**Choices:**
- Only the **multilingual** models are listed: no `.en` variants, so language detection always works.
- `medium` and `large-v3` (1.5 GB and 3 GB) are not offered. On a CPU-only machine they are too slow for long recordings. They can be added later as further allow-list rows, with no code change.
- The OpenAI Whisper weights are MIT-licensed, and so are the converted Systran repositories (the model card's `license: mit`).

### 2.3 Workflow

1. **Captions tab → Transcribe.**
   - **Source:** a video or audio file used in the sequence. The default is the media under the first `dialogue` track.
   - **Language:** **Automatic** or one of Whisper's 99 language codes. The list is a constant in `transcribe.py`; a test checks it equals faster-whisper's list when the package is installed.
   - **Engine and model:** only installed ones can be chosen. The others show "Download in Model Center (148 MB)".
   - **Quality:** *Standard* (beam 5) or *Fast* (greedy).
   - **Skip non-speech**, on by default (§2.4).
2. **Queue.** `POST /media/<mid>/transcribe` creates a `video.transcribe` job (heavy lane, data-only). The same request key returns the stored transcript or the running job (§5.1).
3. **Real progress.** Each segment the engine returns carries its end time in the source. Progress is `(block offset + segment end) / duration`, and the step reads "Transcribing 3:12 of 16:40". Decoding the audio is reported from FFmpeg's `out_time_us`. Nothing is estimated from elapsed time.
4. **Cancel.** The existing owner-only `POST /jobs/<id>/cancel`. It kills only that job's FFmpeg and its transcription child process (C1). A cancelled job stores nothing, re-checked under the write lock as in M4.
5. **Persist.** The result is written to `transcripts` together with the job's completion, in one transaction. Word and segment times are in **source seconds** (3 decimals, as in M4), so one transcript serves every clip and every sequence that uses the file.
6. **Display.** The transcript viewer lists segments with their times. Each word's position on the timeline is found by mapping source time through the clips that use the file. Clicking a word moves the playhead there. Words with probability < 0.5 are underlined as "low confidence". "Clear transcript" cancels and deletes in one transaction, as Clear analysis does.
7. **Generate captions.** §3.2.

**Stored result** (`result_json`):

```json
{"engine": "faster-whisper", "engine_version": "1.2.1", "model": "whisper_base",
 "model_sha256": "d01c3014…", "compute_type": "int8", "beam_size": 5, "vad_filter": true,
 "requested_language": "auto", "language": "en", "language_probability": 0.97,
 "duration_s": 1000.4, "transcriber_version": 1,
 "segments": [{"start": 1.30, "end": 3.92, "text": "Hello and welcome.",
               "avg_logprob": -0.21, "no_speech_prob": 0.02,
               "words": [{"start": 1.30, "end": 1.61, "word": "Hello", "p": 0.98}, …]}],
 "stats": {"wall_s": 212.0, "rtf": 0.212, "threads": 12, "peak_rss_mb": 610, "blocks": 2}}
```

**Limits:**
- the result is at most 8 MB of JSON, or the job fails clearly (about 4 h of dense speech is ≈ 3 MB);
- at most 200,000 words;
- each segment's text is at most 2,000 characters.

All text is cleaned by the same rule as `timeline._text` before it is stored.

### 2.4 Long recordings: memory, blocks and time limits

1. **Decoding.** FFmpeg, tracked by the job, decodes the source to **16 kHz mono s16** PCM in the job's temporary folder: ≈ 1.9 MB per minute, 460 MB for 4 h. This is the M4 approach. Before starting, the job checks there is free disk space for twice that amount, and fails with a clear message if not.
2. **Blocks.** The PCM is memory-mapped and processed in **blocks of about 10 minutes**, each converted to float32 (≈ 38 MB). A block ends at the quietest 50 ms window in its last 30 s, so no word is cut in half. Timestamps are offset by the block start, and the block boundaries are stored in `stats`. Memory therefore does not grow with the recording's length; the M6 perf test measures this (§10.1).
3. **Language detection.**
   - Automatic language is detected **once**, on the first block that contains speech, and then used for every block, so one recording is never split across languages.
   - If its probability is below 0.5, the panel suggests choosing the language.
4. **Context across blocks.** `condition_on_previous_text` works within a block, not across one. A test shows the effect at block edges (no lost or duplicated words).
5. **Skip non-speech.** This is faster-whisper's `vad_filter`, using the Silero model **shipped inside the pinned faster-whisper wheel**, so there is no extra download. It is on by default, because Whisper invents text over music and silence. A test feeds 60 s of music and noise and expects no text, or only segments the engine itself flags as no-speech.
6. **Threads.**
   - `cpu_threads` is the heavy lane's budget (`LANE_THREADS["heavy"]`, 12 of 16 on this machine), with `num_workers=1`.
   - The heavy lane runs one job at a time, so only one model is ever loaded.
7. **Time limit.** 15 min, plus the measured real-time factor of the chosen model × 3 × the duration, with constants per model taken from §2.6. Before the benchmark runs, the limit is 15 min plus 2 × the duration. A watchdog kills the child process and the job **fails** with "exceeded its time limit".

### 2.5 The transcription child process (C1)

- **Where it runs.** The engine runs in a **separate Python process** (`studio_api/video/asr_worker.py`), not in the worker thread:
  - It is started with the same interpreter (`sys.executable`) and a minimal environment, including `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`.
  - It never touches the network: the model is loaded from its verified local folder, and faster-whisper is given that folder's path.
- **Input.** On stdin, the parent sends one JSON object: the PCM path, block boundaries, model folder, language, beam, VAD flag and thread count.
- **Output.** On stdout, one JSON line per segment, then a final line.
  - The parent **validates every line**: closed keys, finite numbers, times inside the block and increasing, text length limits. Anything else fails the job.
  - The child's stderr is kept (the last 40 lines) for the job log, as with FFmpeg.
- **Registration.** The process is registered with `procs` under the job id, so cancel, timeout and server shutdown kill it exactly as they kill FFmpeg.
- **Why a separate process:**
  - CTranslate2 work cannot be interrupted from Python, but a process can be killed. This gives a real cancel and a real time limit.
  - The model's memory (≈ 0.3–1 GB) is returned to the OS when the job ends.
  - A crash in native code cannot take the web server down.
  - The parent can measure the child's peak memory (`psutil` is not installed, so this uses Windows `GetProcessMemoryInfo` through `ctypes`, and `ru_maxrss` elsewhere).

### 2.6 CPU benchmark (`tests/perf_transcribe.py`, run in M6, results in the report)

No speed figure is claimed before it is measured on this machine. The script records:

| Measure | How |
|---|---|
| Real-time factor (wall ÷ audio length) | `tiny`, `base` and `small`, int8, 12 threads, Standard and Fast, on the 10-minute synthetic speech fixture (§10.1). `base` also on 60 minutes. |
| Peak memory of the child process | Per model. Also 4 h with `tiny`, to show memory stays flat across blocks. |
| Temporary disk | PCM size per hour. |
| Word-time accuracy | Median and 95th percentile of \|Δstart\| and \|Δend\| against the fixture's known word times. |
| Word error rate | Against the fixture's known text. |
| Environment | CPU model and thread count, RAM, OS build, package versions, commit. |

**Results:**
- The results set the per-model time-limit constants (§2.4).
- They also set what the panel shows: for example, "about 4 min per 10 min of audio with Base", taken from the measurement.
- If `small` turns out slower than real time on 12 threads, the panel says so next to the model.

---

## 3. Captions (they work without transcription)

### 3.1 Reading rules (approved) and how they apply

| Rule | Generated cues (§3.2) | Imported or hand-edited cues |
|---|---|---|
| ≤ 42 characters per line | Enforced, using the track's `max_chars_per_line` (default 42) | A **warning** on the cue, not an error |
| ≤ 2 lines per cue | Enforced | Warning. The validator's hard limit stays at 3 lines. |
| 1–7 s per cue | Enforced where the speech allows it (below) | Warning. The hard limit stays at 0.2–20 s. |
| ≤ 17 characters per second | Enforced where the speech allows it | Warning |

Generated cues follow the rules strictly. Cues that people type or import are checked against the validator's hard limits, and every reading-rule breach is shown as a visible warning ("2.4 s, 31 cps: too fast"), never silently changed. Imported professional subtitle files often break these rules deliberately, so rejecting them would make import unusable (C7).

**Counting characters:**
- The count is of user-perceived characters: combining marks are not counted, and the line break is not a character.
- **CJK:** the 42 default is too long for Chinese and Japanese (about 16 is usual). When the cue language is `zh`, `ja` or `ko`, the generator offers that track's `max_chars_per_line` (16–80, already in the schema) preset to 16. Line breaks then fall between characters, never before closing punctuation.

### 3.2 Cues from a transcript (`captions.py`, pure, server-side)

**Input:**
- the transcript's words;
- the sequence revision and the audio track to follow;
- the target caption track;
- the rules: `max_chars_per_line`, `max_lines` = 2, `min_s` = 1, `max_s` = 7, `max_cps` = 17, `pause_s` = 0.5. Each is range-checked, and the defaults are the approved values.

**Steps:**
1. **Map to the timeline.**
   - For each clip on the chosen track whose media is the transcribed file, every word whose **centre** lies in `[in, out)` is mapped to `start + (t − in) / speed`.
   - Words of muted clips are included, because a caption shows what was said, not what is heard.
   - Clips on one track never overlap, so the mapped words are already in order.
2. **Group words into cues.** Words are added one at a time until:
   - the text no longer fits 2 lines of `max_chars_per_line` (balanced wrapping, below);
   - the cue would pass `max_s`; or
   - the gap to the next word is at least `pause_s`.

   After a sentence end (`. ? ! 。 ？ ！`) the cue closes if it is ≥ `min_s`. After a comma it closes if it is over 60% full.
3. **Fix timing**, only within the gaps between neighbouring cues, always leaving at least 2 frames between cues:
   - too short (< `min_s`): extend the end into the following gap;
   - too fast (> `max_cps`): extend the end, up to `max_s`;
   - still too short: merge with a neighbour if the result fits every rule.

   Anything still out of range is kept and **reported**, for example "cue 14: 19 cps, speech too fast to fit". Nothing is cut from what was said.
4. **Wrap lines.**
   - Break at the space closest to the middle such that both lines fit, preferring a break after punctuation.
   - Never break inside a word.
   - CJK: between characters, with no break before closing punctuation.
5. **Snap.** Cue times snap to sequence frames with `timebase` (halves round up, the existing rule).

**Output:** `{cues, report}`, where the report gives the count, warnings and skipped words. **Nothing is written.**
- The browser applies the cues as **one edit command** (§3.3): replace all cues on the target track, or only those inside a chosen range.
- The panel asks for confirmation when this replaces existing cues ("Replace 112 captions on Captions 1?").
- The edit is followed by a **manual save checkpoint**, labelled "Captions from transcript" (pinned, as Ctrl+S is). One undo, or Restore, returns to before.
- There is no new revision reason (C8).

**Why on the server:** this keeps one implementation of the rules, as R5 did for CutPlan. The TS side only applies the returned cues; vitest covers applying them and the editing commands.

### 3.3 Caption editor

**Timeline caption lane (pointer):**
- click to select a cue (Shift or Ctrl toggles, as for clips);
- drag the body to move it, and drag an edge to change its start or end;
- snapping to frames, the playhead and cue edges;
- neighbouring cues block the drag: the cue clamps against them, so cues never overlap;
- a locked caption track refuses every edit, by the same rule as clips.

**Cue list (the Captions tab):**
- It is a virtualised list, because a sequence can hold 10,000 cues.
- **Each row has:**
  - start and end time fields, as timecode; **↑/↓ move by one frame and Shift+↑/↓ by one second**;
  - a two-line text area with a per-line character count and the cps;
  - the cue's warnings;
  - Split, Merge with next, Delete.
- "Add caption at playhead" (2 s, or what fits in the gap). Selecting a row selects the cue on the lane and moves the playhead to it.

**Editing commands** (new, pure TS in `captionCommands.ts`, vitest):

| Command | Rule |
|---|---|
| `addCue(track, at, text?)` | 2 s by default, clamped to the gap; refused if the gap is under 0.2 s |
| `deleteCues(ids)` | |
| `setCueText(id, text)` | Cleaned by the validator's rule; refused if empty (use Delete) |
| `setCueTimes(id, start, end)` | Frame-snapped; 0.2–20 s; no overlap |
| `splitCue(id, at, caret?)` | Time at the playhead, or at the middle. The text is split at the caret, or at the word boundary nearest the time-proportional position. Each part must be ≥ 0.2 s. |
| `mergeCues(a, b)` | Neighbours only: the text is joined with a line break, or a space if that would give 3 lines; the result must be ≤ 20 s |
| `replaceCues(track, cues, range?)` | Used by generation and import |
| `nudge(ids, delta)` | Shared with clips (§8.1) |
| `addTrack('caption')`, `setCaptionStyle(track, patch)` | At most 4 caption tracks (the validator's limit) |

Undo, redo, autosave and the 409 conflict dialog are the M3 ones, unchanged: caption edits are timeline edits.

**Track style (`CaptionStyle`):**
- **Fields:** font, size, bold, text colour, outline colour and width, box on/off with colour and opacity, position (top, middle, bottom), vertical margin and characters per line.
- **Ranges** are those of the schema: size 12–200 px at the **output** height, outline 0–12, margin 0–1000.
- **Side margins** are fixed at 5% of the output width (there is no schema field).
- **Live preview:** a sample cue over the viewer, and the real cues in Quick Preview (§4.3).

### 3.4 SRT/VTT import: a strict parser (`subtitles.py`, pure)

**Input:** a project subtitle file (uploaded through the Phase 1 route, which already checks it is ≤ 2 MB of UTF-8 text). The parser reads the stored file. It never takes a path or text from the request body.

**Parsing rules:**
- **Line handling:** UTF-8 with an optional BOM; CRLF and LF; NUL bytes rejected; each line at most 2,000 characters.
- **No backtracking:** a line-by-line state machine and fixed-shape timestamp patterns, so hostile input cannot cause slow regular-expression backtracking.
- **SRT:**
  - The cue number is digits and is optional (many files skip it).
  - The timing line is `HH:MM:SS,mmm --> HH:MM:SS,mmm`. `.` is accepted for milliseconds and reported.
  - The text lines run up to a blank line.
- **VTT:**
  - The `WEBVTT` header is required.
  - `NOTE`, `STYLE` and `REGION` blocks are skipped.
  - Cue identifiers are optional.
  - Timestamps can be `mm:ss.ttt` or `hh:mm:ss.ttt`.
  - Cue settings (`position:`, `align:`, …) are **ignored and reported**.
- **Markup:**
  - Styling tags (`<i> <b> <u> <font> <c> <v Name> <ruby>`, inline timestamps) and SRT `{\anN}` codes are **removed, leaving the plain text**. The removal is reported ("styling removed from 37 cues").
  - `&amp; &lt; &gt; &nbsp;` are decoded.
  - The text is then cleaned by the timeline rule.
- **Limits and fixes**, each one listed in the report:
  - more than 10,000 cues → refused;
  - an hour value > 99, or an end after 4 h → refused, with the line number;
  - end ≤ start → that cue is refused, with the line number;
  - a cue shorter than 0.2 s → extended to 0.2 s if there is room, otherwise dropped;
  - more than 3 lines → the extra lines are joined with spaces;
  - text over 500 characters → refused, with the line number;
  - **overlapping cues** (common in VTT): the earlier cue's end is trimmed to the next start, and it is dropped if that leaves it under 0.2 s.
- **Errors** name the line ("line 214: timing line is not valid"). The whole import is refused on a structural error; it is never partly applied.
- **ASS import** is **not implemented**, and the import dialog says so.

**Applying an import:** `POST /sequences/<sid>/captions/parse` returns `{cues, report}` and writes nothing. The browser shows the report, and the user chooses:
- **Replace track**, or
- **Add at offset** (the playhead, or 0).

The result is applied with `replaceCues` as one command plus a checkpoint (as in §3.2). Cues that would overlap existing ones in "Add" mode are listed and refused, never merged silently.

### 3.5 SRT/VTT export

`GET /sequences/<sid>/captions/<track_id>.srt|.vtt?revision=N` exports a **saved** revision; the browser saves first. The output:
- **SRT:** numbered cues, `HH:MM:SS,mmm`, lines with CRLF.
- **VTT:** a `WEBVTT` header, `HH:MM:SS.mmm`, and `& < >` escaped as entities, as the WebVTT format requires.
- **Download headers:** `Content-Disposition: attachment` with a sanitised file name (`<sequence name> - <track name>.srt`), the right `Content-Type`, `nosniff` and `no-store`.
- **Round trip:** export → parse gives the same cues, within 1 ms (tested).

**Note on SRT and `<`:** SRT has no escaping, and many players treat `<i>` as italics. A cue whose literal text contains `<…>` is exported unchanged, and the export report warns about it.

### 3.6 ASS writer and sanitising (`captions.write_ass`, pure)

- **Purpose.** This is the file the M7 renderer will give to libass. It is built and tested in M6. Burning captions into an exported video stays M7 (§11).
- **Header.** `PlayResX` and `PlayResY` equal the output size; `WrapStyle: 2` (the line breaks are the cue's own); `ScaledBorderAndShadow: yes`.
- **Style lines** come only from validated values:
  - the font name from the allow-list;
  - colours converted from `#RRGGBB` to `&H00BBGGRR`;
  - the box as `BorderStyle=3` with the box colour and its alpha;
  - `Alignment` 8, 5 or 2 for top, middle or bottom;
  - `MarginV`.
- **Dialogue text**, in this order:
  1. The validator's cleaning (control and bidi characters are already gone).
  2. A backslash `\` is followed by U+2060 WORD JOINER, so no `\N`, `\h`, `\fs…` or other escape can form.
  3. `{` and `}` use libass's literal-brace escapes `\{` and `\}`, inserted after step 2.
  4. The cue's own line breaks become `\N`.
  5. Commas need no escaping in the last field.

  A cue's text can therefore never start an override block or change the style, size, position or font.
- **Proof** (pytest, test-only FFmpeg, §10.2): a cue `{\fs200}Hi \N there {\pos(0,0)}` rendered by FFmpeg's `subtitles` filter with the bundled fonts.
  - Measured result: the text appears literally, on one line, at the style's size and position.
  - Negative control: the same text **without** sanitising produces the 200 px text.
- **Fallback.** If this FFmpeg build's libass lacks the brace escapes, the test fails. The fallback, decided and recorded during M6, would be to show braces as U+FF5B and U+FF5D. The report would state this.

---

## 4. Caption typography and fonts (D3)

### 4.1 Bundled files

| Family | Version | Files | Licence | Source |
|---|---|---|---|---|
| **Inter** | 4.1 (rsms/inter release `v4.1`, 2024-11-16) | `Inter-Regular.ttf`, `Inter-Bold.ttf`: static TTFs from the release zip | SIL OFL 1.1 | `github.com/rsms/inter/releases/tag/v4.1` |
| **Noto Sans** | 2.015 (notofonts `NotoSans-v2.015`, 2024-11-20) | `NotoSans-Regular.ttf`, `NotoSans-Bold.ttf`: static, unhinted TTFs from the release zip | SIL OFL 1.1 | `github.com/notofonts/latin-greek-cyrillic/releases/tag/NotoSans-v2.015` |

**Where they live:**
- The files go in **`video_editor/assets/fonts/`**, with:
  - each family's `OFL.txt`, unchanged;
  - `FONTS.md`, the notice: family, version, copyright and licence, with the font names kept as the licence requires;
  - a manifest, `fonts.json`, listing each file's family, weight, version, source URL, size and SHA-256.
- Together they come to about 2 MB. Exact sizes and hashes are recorded when the files are added in M6, from the official release archives.
- **Static** files are used, not the variable ones. libass picks the default instance of a variable font, so bold would not match between the browser and the export.

**One folder for both.** The same folder is:
- served to the browser (§4.3), and
- given to libass as `fontsdir` (the M7 renderer and the M6 sanitiser test).

There is no second copy, so the two can never differ.

**No other fonts:**
- No other fonts are loaded or downloaded.
- No system font is used for captions. libass is told the folder, and the M6 test checks libass's `fontselect` log line names the bundled file.

### 4.2 Validation and coverage (`fonts.py`)

**At startup:**
- each manifest file must exist with the recorded SHA-256; and
- the validator's `FONTS` must equal the families in the manifest.

If either check fails, captions report **Unavailable** ("caption fonts are missing or changed"). Editing and export still work.

**Coverage.** A small, pure `cmap` reader (formats 4 and 12, about 80 lines, unit-tested on the bundled files) builds the set of code points each font covers.
- The cue validator **warns**, but does not refuse, when a cue contains characters the chosen font cannot show: "6 characters are not in Inter and will show as boxes: 你好…".
- Inter and Noto Sans cover Latin (including Vietnamese), Greek and Cyrillic.
- **Not covered:** Chinese, Japanese, Korean, Arabic, Hebrew, Devanagari, Thai and others. Those cues are flagged, and the report lists the supported scripts. For CJK, see C9.

**Limits** are the schema's: size 12–200, outline 0–12, regular or bold. No italic: it is not in the schema and not added.

### 4.3 Browser preview

- **Loading.** `GET /api/v2/video/fonts` returns the manifest. The files themselves are served from `GET /studio-assets/fonts/<file>`:
  - only manifest names are accepted, with `font/ttf`, a long-lived `immutable` cache and `nosniff`;
  - no login is needed, because these are public OFL files;
  - no user data is involved.

  `@font-face` rules are generated from the manifest.
- **Overlay.** Quick Preview draws the cue at the playhead as an HTML overlay:
  - binary search over the sorted cues;
  - position, margin, box and outline from the style;
  - the outline is drawn with `paint-order: stroke` and `-webkit-text-stroke`, at the width scaled to the viewer.
- **Waiting for the font.** The overlay waits for `document.fonts.load()` of the exact face. If a face fails to load, the overlay shows "Caption font did not load: preview uses a fallback", never silently.
- **Matching libass sizes.** libass and CSS measure font size differently. M6 measures the cap height of "H" rendered by libass at size 100 at 1080p, and compares it with the browser at a known CSS size. The **measured** ratio becomes one constant, `ASS_TO_CSS`, checked by the e2e test within ±3%.
- **Honest label.** The browser wraps lines with its own engine, while the cue's line breaks are explicit (`WrapStyle 2`). The remaining differences are kerning and outline shape. The overlay is labelled "Caption preview: final rendering (M7) uses the same font files".

---

## 5. Data, jobs and API

### 5.1 Jobs

| Type | Lane | Output | Deduplication | Re-checks (at start, and in `on_commit` under the write lock) |
|---|---|---|---|---|
| `video.transcribe` | heavy | data → `transcripts` | Request key = SHA-256 of the canonical JSON of `{media_id, engine, engine_version, model, model_sha256, requested_language, beam_size, vad_filter, TRANSCRIBER_VERSION}`. The same key returns the stored transcript, or the waiting or running job; a different key makes a new job. Created atomically, as `video.analyze` is. | Owner; media live and not purged; cancel flag; the engine and model still verified |
| `video.extract_audio` | heavy | media: a new `generated` audio file in the **same project** | One active job per source file | Owner, project, not purged; output validated by Phase 1 `validate_audio` before commit |

**Extract audio:**
- **Codec copy:** the first audio stream (the one M2 shows) is **copied without re-encoding** when its codec is AAC (→ `.m4a`), MP3 (→ `.mp3`), Opus (→ `.opus`) or FLAC (→ `.flac`).
- **Re-encode:** anything else (PCM, AC-3, …) is encoded to **FLAC**, which is lossless (C10).
- **Name:** "<original name> (audio).<ext>".
- **The original:** it is opened read-only. A test compares its SHA-256 before and after.
- **New file:** the file is prepared automatically, like any upload, so its waveform comes from the existing `video.prepare`.

**Recovery** is the Phase 1 rule:
- a data job interrupted by a restart is marked `interrupted` and can be queued again;
- extract-audio output is verified on disk or the job is `interrupted`;
- a leftover child process or temporary PCM is removed by the existing tmp sweep.

### 5.2 Database: migration `0006_transcripts.sql` (additive)

```sql
ALTER TABLE transcripts ADD COLUMN request_key TEXT;                      -- the job's dedup key (§5.1)
ALTER TABLE transcripts ADD COLUMN params_json TEXT;                      -- requested language, beam, VAD
ALTER TABLE transcripts ADD COLUMN transcriber_version INTEGER NOT NULL DEFAULT 1;
CREATE UNIQUE INDEX ux_transcripts_request ON transcripts(owner_user_id, media_id, request_key);
```

**Why it is needed:**
- The 0003 table cannot tell a transcript made with `base`, Automatic language, from one made with `small` in French, without parsing JSON on every lookup.
- The unique index makes "same request, same transcript" a database rule.
- The table is empty today, so nothing needs migrating.

**`media_delete.py`:** purging a file, or deleting its project, also deletes its `transcripts`, in the same transaction as the analysis and plans (the audit gap in §1.1). A test covers both paths.

No other table changes: captions live in the timeline, and audio settings live in the timeline.

### 5.3 Timeline schema: one additive field (C5, **Proposed change**)

Audio items get an optional `loop`:

```json
"loop": {"length_us": 180000000, "phase_us": 0}
```

| Rule | Value |
|---|---|
| Meaning | The source range `[in_us, out_us)` is the **loop body**. The item lasts `length_us` on the timeline. The source time at timeline time t is `in + ((phase + (t − start)) mod body)`. |
| Where it is allowed | Audio items with `speed` = 1 and no `link`. Any role, but the UI offers it on music tracks. |
| Ranges | `length_us` from the body length to 4 h; `0 ≤ phase_us < body` |
| Body | Between 1 s and 10 min, because `aloop` holds the body in memory: 10 min of 48 kHz stereo float is 230 MB |
| Fades | Apply to the whole looped item, not to each pass |
| Other rules | The item's end (`start + length`) takes part in the overlap, duration and 4 h checks |

**Commands** (`trim`, `split`, ripple, CutPlan apply) handle it with pure arithmetic:
- splitting at t gives a left piece of length `t − start` with the same phase, and a right piece starting at t with phase `(phase + t − start) mod body`;
- trimming the start by d adds d to the phase.

These rules have fixtures shared by TS and Python, like the M3 timeline fixtures. The CutPlan applier gains the same rule, with a fixture.

**Render (M7) and tests (M6):** `aloop=loop=-1:size=<body samples>`, then `atrim` to the length, after seeking to `in + phase`. This is the approved `aloop` approach.

**Why a field, not repeated clips:**
- Repeating the clip would avoid the schema change, but it would not be `aloop`.
- A 3-hour loop of a 2-minute track would become 90 items, counting against the 2,000-item limit.
- Moving or trimming "the music" would become 90 edits.

The schema number stays **1**: old documents are unchanged and still valid, as with `transform.x` in M5.

**"Loop to fill"** (Audio tab, on a music clip) sets `length_us` so the item ends at the end of the picture (the last video item's end). With no video, it ends at the sequence end. A note says "loops 4.6 times".

### 5.4 API (all under `/api/v2`; login, CSRF, same Origin, owner and project checks; 404 for anything not the caller's)

| Method and path | Request → response |
|---|---|
| `GET /video/transcription` | → `{engines: [{id, installed, version, reason}], models: [{name, engine, installed, size_bytes, licence}], languages: [{code, name}], status: "available"\|"unavailable", reason}` |
| `POST /media/<mid>/transcribe` | `{engine, model, language: "auto"\|code, quality: "standard"\|"fast", vad_filter: bool}` → **202** `{job}`; **200** `{transcript}` (same key, stored); **422** `engine_unavailable` / `model_not_installed` / `no_audio`; **429** queue full |
| `GET /media/<mid>/transcript` | → the latest transcript for the file (or `null`), plus `{job}` status with `cancel_requested` (as for analysis) |
| `DELETE /media/<mid>/transcript` | Cancels active transcription jobs for the file and deletes its transcripts, in one transaction → `{cleared, cancelled_jobs}` |
| `POST /sequences/<sid>/captions/from-transcript` | `{base_revision, audio_track_id, caption_track_id, media_id, rules, range?}` → `{cues, report}`. No write. **409** if `base_revision` is not current; **422** for a track of the wrong kind or no transcript. |
| `POST /sequences/<sid>/captions/parse` | `{media_id}` (a subtitle file in the sequence's project) → `{cues, report}` or **422** `{line, reason}`. No write. |
| `GET /sequences/<sid>/captions/<track_id>.srt` · `.vtt` | `?revision=N` (default: current) → the file (§3.5) |
| `POST /media/<mid>/extract-audio` | `{}` → **202** `{job}`, or the existing active job; **422** `no_audio` |
| `GET /video/fonts` | → the manifest (families, weights, files, licence, coverage summary) |
| `GET /studio-assets/fonts/<file>` | Font file; manifest names only (§4.3) |
| existing `POST /jobs/<id>/cancel` | Unchanged; now also kills the transcription child process |
| existing `PUT /sequences/<sid>/timeline` | Unchanged; carries every caption and audio edit (409 conflict as in M3) |
| existing Model Center routes | Unchanged; list and download the whisper bundles |

All bodies are closed schemas: unknown fields are rejected, every number has a type and range, and booleans are not accepted as integers. Every `media_id` must be the caller's, live, and in the sequence's project.

---

## 6. Audio editing and mixing

### 6.1 Controls

| Control | Where | Stored in | Quick Preview (M6) | Final output |
|---|---|---|---|---|
| Clip gain, mute | Clip inspector (exists) | item `gain_db`, `muted` | **Heard** (exists) | M7 render |
| Clip fade in/out | Clip inspector (exists) | item `fade_in_us`, `fade_out_us` | **Heard**: linear ramps (exists) | M7, `afade curve=tri` (linear, the same shape) |
| Clip denoise (method, strength) | Clip inspector (new) | item `effects` (exists in schema) | **Not heard**: the panel says "heard in Rendered preview (M7)" | M7 |
| Loop to fill | Clip inspector and Audio tab (new) | item `loop` (C5) | **Heard**, approximately: the element seeks back at each pass, and the measured gap is reported (§10.3) | M7, `aloop` |
| Track gain, mute, solo | Track header and mixer (exists, plus a mixer strip) | track fields (exist) | **Heard** (exists) | M7 |
| Track role (dialogue, music, effects, other) | TrackInspector (new) | track `role` (exists) | Decides ducking | M7 |
| Ducking (under, amount, attack, release) | Mixer strip of a track (new) | track `duck` (exists) | **Heard** through the shared envelope (C6) | M7, the same envelope |
| Master gain | Mixer (new) | `master.gain_db` | **Heard**: wired to the existing master `GainNode` | M7 |
| Loudness target (off, −14, −16, −23 LUFS) | Mixer (new) | `master.loudness_target` | **Not heard**: needs the whole mix measured first | M7, two-pass `loudnorm` |
| Limiter (−1 dBTP) | Mixer (new) | `master.limiter` | **Not heard** | M7, `alimiter` |
| Extract audio | Media bin item menu and Audio tab (new) | new media file | — | **Complete in M6** (a real file) |
| Waveforms | Clips (exist) | M2 derivatives | Looped items repeat the body's waveform | — |
| Meters | Mixer (new): per-track and master levels from the existing analysers | — | **Live** | — |

**Fully functional in M6** (works end to end and is tested):
- every setting can be edited, saved, undone and validated;
- extract audio;
- what Quick Preview plays: gain, mute, solo, fades, master gain, the loop and ducking;
- the audio graph builder, proven by running FFmpeg in tests (§6.5).

**Needs M7 before it can be heard** in the app or an export: denoise, loudness normalisation, the limiter, and the mixed result in any file. The panel says so next to each control. The report marks them **Partial (settings saved and tested; audible from M7)**.

### 6.2 Mixer UI (`AudioMixer.tsx`, the Audio tab)

- **One strip per audio track:**
  - name and role;
  - gain fader (−60…+12 dB), mute and solo;
  - level meter;
  - ducking settings when the role is not dialogue: under which role, amount 0–40 dB, attack 1–2000 ms, release 10–5000 ms.
- **Master strip:** master gain (−30…+12), loudness target, limiter, master meter.
- **Source tools:** Extract audio from a selected video; Loop to fill.
- **Accessibility:** every fader is an `<input type="range">` with a label and `aria-valuetext` ("−6.0 dB"). Meters are `role="meter"` with a text value, updated at most 4 times a second for screen readers.

### 6.3 Ducking (C6, **Proposed change**)

**Approved text (§4.3):** `sidechaincompress` with the dialogue as the sidechain.

**Problem:** a compressor's gain reduction depends on how loud the dialogue is. "Lower the music by 12 dB" would give 4 dB under quiet speech and 20 dB under loud speech. The approved M6 acceptance test ("music level drops by the set amount under speech") could only pass loosely, and Quick Preview could not play it.

**Proposed:** a **gain envelope from the measured speech**.

1. **Speech times.** The speech ranges come from the M4 analysis of every **audible** clip on the tracks whose role matches `duck.under`. Muted clips, muted tracks and tracks silenced by solo count as silent.
   - Silero "speech" ranges are used when every relevant clip has them.
   - Otherwise the "sound" ranges (energy-based) are used, and the panel says "ducking follows sound, not speech" (the D2 rule).
2. **Mapping.** The ranges are mapped through each clip's in point and speed to timeline time. Gaps under 300 ms are merged, so the music does not pump between words.
3. **Envelope.** The music gain is 0 dB outside speech and −`amount_db` inside it. It ramps down over `attack_ms` before each range and back up over `release_ms` after it, using linear ramps in dB.
4. **One function.** `duckEnvelope(...)` is pure and has shared fixtures, so TS (Quick Preview) and Python (render, tests) give identical breakpoints.
5. **Render.** The envelope is compiled into an `asendcmd` script of `volume` steps, written by the server and containing numbers only, with ≤ 10 ms steps on the ramps. This avoids huge expressions on 4-hour edits.
6. **Missing analysis.** If a relevant clip has no analysis, the Audio tab offers **Analyse** (the M4 endpoint, deduplicated) and ducking is shown as "waiting for analysis". It is never guessed.

**Trade-off:** ducking follows the analysed speech, not the live signal. Re-analysis is needed only if a source file changes, and source files never change.

**Alternative:** keep `sidechaincompress` and accept an approximate amount; Quick Preview would then not play ducking. Not recommended.

### 6.4 Denoise

- **Methods:** `afftdn` with `nr = strength` dB, or `anlmdn`, where `strength` maps to `s = 1 + (strength − 1) × 0.3`, clamped to 1–10. The existing legacy `anlmdn` setting (`s=7:p=0.002:r=0.002:m=15`) is the default for strength 21.
- **Where it runs:** on the clip, before gain and fades. Measured in tests, not in Quick Preview.

### 6.5 The audio graph builder (`audiograph.py`, pure; executed only by tests in M6)

**What it is:** the §4.3 audio half of the future compiler, built in M6 so the M6 settings are proven now.

**Interface:** `build(timeline, media_facts, range) → {inputs, filter_script, sendcmd_scripts, notes}`.

**The graph:**
1. **Per clip:** input seek; `atempo` chain; `aresample=48000`; stereo; denoise; `volume` (gain); `afade` in and out; loop; `adelay`.
2. **Per track:** `amix=normalize=0`; track `volume`; mute and solo resolved at build time; the duck envelope.
3. **Master:** the sum; master `volume`; then the loudness passes and limiter as specified for M7.

**Rules:**
- Numbers are formatted by the builder. Names come only from allow-lists.
- **No user text enters the graph.** Track names and media names never appear in it.

**In M6** it is run only by pytest on generated fixtures (§10.4). **M7** calls it from the render job and adds the muxing and caching. It is not wired to any route in M6.

### 6.6 What Quick Preview can and cannot represent (stated in the panel and the report)

| Plays accurately | Plays approximately | Does not play (M7) |
|---|---|---|
| Clip and track gain, mute, solo; linear fades; master gain; ducking envelope; captions overlay (same fonts) | Looped music: a short seek gap at each pass, measured and reported; caption line metrics (the `ASS_TO_CSS` ratio, ±3%) | Denoise; loudness target; limiter; transitions, looks, transforms; captions burned into a file; any exported file |

---

## 7. Commands, undo and conflicts

### 7.1 New pure commands (TS, vitest; mirrored validator rules in Python)

`nudge`, `boxSelect` (geometry only), `moveTrack`, `renameTrack`, `setTrackRole`, `setTrackDuck`, `setMaster`, `setItemLoop`, `setItemDenoise`, `setItemTimes` (inspector time fields), and the caption commands in §3.3.

Every command:
- returns `{ok, doc}` or a refusal with a reason;
- refuses on a locked track;
- keeps linked partners together, as `moveClips` does;
- leaves the document valid under `validate_timeline`. Every vitest case is checked by the Python validator through the shared fixture folder, as in M3.

### 7.2 Undo, revisions and conflicts

- **Undo and redo:** the M3 in-memory stack (200 steps).
- **Grouping nudges:** consecutive nudges of the same selection within 1 s form **one** undo step, so holding `.` for 2 s undoes in one press.
- **Revisions:** autosave, Ctrl+S checkpoints, the 409 dialog, and Restore are the M3 ones, unchanged.
- **Large operations:** generating or importing captions applies one command and then a labelled pinned checkpoint (C8).
- **Not timeline edits:**
  - Transcripts and extracted audio are per-file data, so undo does not remove them. A transcript is removed with Clear transcript; an extracted file with the bin's Remove, which uses the existing safe delete.
  - Font files and model files are never part of a revision.

---

## 8. Keyboard, track management and accessibility (approved additions)

### 8.1 Keys

| Keys | Action | Notes |
|---|---|---|
| Space | Play / pause | Existing |
| **L** / **K** / **J** | Play forward (pressing L again goes 2×, then 4×) / pause / play backward (pressing J again goes 2×, then 4×) | Forward uses `playbackRate`. Backward is **stepped**: frames are seeked about every 40 ms, without sound. Browsers cannot play video backward smoothly, and the UI says "reverse: silent, stepped". K+J and K+L (with K held) step one frame. |
| **← / →** | Playhead one frame | **Anywhere in the editor**, except in text fields, number fields and sliders, which keep their own arrow keys (the ruler slider already steps a frame) |
| **Shift+← / →** | Playhead one second | |
| Home / End | Start / end | Now anywhere, not only on the ruler |
| **, / .** | **Nudge** the selected clips or cues one frame earlier or later | Shared `nudge` for clips and cues; locked and colliding moves are refused with a message, never applied partly |
| **Shift+, / Shift+.** (`<` `>`) | Nudge one second | Matched by `e.key` (`,` `.` `<` `>`), so it works on non-US layouts |
| **= (+) / −**, including the number pad | Zoom in / out around the playhead | **Ctrl+= / Ctrl+− / Ctrl+0 are left to the browser's page zoom** |
| **Shift+drag** on an empty lane | **Box selection** | §8.2 |
| **Ctrl+A** | Select every clip and cue | Only when focus is in the timeline, the cue list or the page body (not in text) |
| **Ctrl+← / →** (focus in the timeline) | Move focus to the previous or next clip on the track | Roving focus (§8.4) |
| **Ctrl+↑ / ↓** (focus in the timeline) | Move focus to the clip on the track above or below at the playhead | |
| **Enter** (on a focused clip or cue) | Toggle its selection | |
| **?** | Keyboard help dialog | |
| S, Delete / Backspace, Shift+Delete, Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z, Ctrl+S, Escape | Unchanged | |

**Conflicts avoided:**
- **Alt+← / →** is browser Back and Forward, so it is not used.
- **Alt alone** can open the browser menu in a normal window (an M5 note), so it is not used for keys; Alt+drag on a clip is kept.
- Ctrl+± and Ctrl+0 are page zoom; Ctrl+L, Ctrl+T, Ctrl+W, F5 and F11 are untouched.
- No key acts while the user is typing (the existing `typing(e)` guard), and none acts while a dialog is open.
- A test lists every handled key and asserts there are no duplicates and none of the reserved browser combinations.

### 8.2 Box selection (and the M5 playhead interaction)

| Gesture on an empty lane | Result |
|---|---|
| Press and drag | **Moves the playhead** (M5, unchanged) |
| **Shift**+press and drag | **Box selection.** A rectangle selects every clip and cue it touches; Ctrl+Shift adds to the current selection. |
| Shift+click (moves < 3 px) | Nothing; the selection is unchanged |
| Plain click | Deselects on release (M5, unchanged) |

**Details:**
- **Clips** keep their M3 and M5 behaviour: drag moves or trims; Shift or Ctrl+click toggles; Alt+drag moves the playhead.
- **Bin drops** are untouched: there is still no overlay element. The rectangle is drawn by the lane's own pointer handlers, using pointer capture as for the playhead.
- **Edges:** the view auto-scrolls at the left and right edges, and up and down across tracks. Escape cancels.
- **Testing:** `boxSelect` is pure geometry (rect → item ids, with virtualised items included by time, not by DOM). It is unit-tested, and the M5 e2e playhead checks run again unchanged.

### 8.3 Track management (`TrackInspector.tsx`)

**Opening it:** click or focus a track header, then Enter.

**What it holds:**
- **Name:** 1–60 characters, the validator's limit.
- **Kind:** shown, not editable.
- **Role** (audio).
- **Gain, mute, solo, lock, hide.**
- **Ducking** (audio) and **language and style** (caption).
- **Add track and Remove track:** remove only when the track is empty, as today.
- **Move up and Move down** buttons.

**Reordering rules:**
- Tracks reorder **within their kind**.
- For video, the order is the stacking order: the upper track wins in the picture, so the inspector says "moves above Video 1 in the picture".
- Pointer users can also drag the header's grip.
- **Reordering a locked track is refused,** because it changes the picture or mix, which locking forbids. **Renaming a locked track is allowed:** a name changes no content.

Every change is one undoable command and autosaves.

### 8.4 Accessibility build

| Area | Implementation |
|---|---|
| Accessible names | Every icon button gets an `aria-label`. Clips are named "Clip interview.mp4 on Video 1, 0:12.03 to 0:19.10, linked, selected" (`aria-pressed` for selection), and cues are named the same way. Track headers are `role="group"` with the track name. The cue list is a labelled list of labelled fields. |
| Focus | One tab stop per track's clip area, with roving `tabindex`: Ctrl+arrows move between clips (§8.1). The `:focus-visible` ring is checked for ≥ 3:1 contrast in both themes and is **not clipped** by the clips' `isolation` or overflow (an outline offset inside the clip). Dialogs trap focus and return it on close (audit of `Dialog.tsx`). |
| Keyboard-only equivalents | Add to timeline (exists); **start, in and out time fields** in the Clip inspector (new: moving and trimming without a pointer); cue time fields; track Move up and down; mixer faders; box selection's keyboard alternative is Ctrl+A, plus Enter on focused clips. |
| Announcements | A polite live region (`announce()`) for the save state, job progress (at 10% steps), nudges ("2 clips moved 1 frame later"), the selection count and the playhead time after keyboard steps (debounced). Errors and refusals use an assertive region. |
| Roles and states | Ruler `role="slider"` (exists); meters `role="meter"`; toggles `aria-pressed`; tabs `role="tablist"` with `aria-selected`; the resize handle `role="separator"` (exists) |
| Contrast and motion | Text ≥ 4.5:1 and UI ≥ 3:1 in both themes; `prefers-reduced-motion` turns off animated scrolling |

---

## 9. Dependencies and licensing

**Nothing has been installed. No requirements or package file was changed.** Versions were resolved on 2026-12-02 with `pip install --dry-run --report` (no install) against this venv: Python 3.12.10, Windows 11 AMD64. Every package has a `win_amd64` / `cp312` or `abi3` wheel, so no compiler is needed.

| Package | Pin | Licence | Mandatory? | Model download? | CPU / memory | Windows + Py 3.12 |
|---|---|---|---|---|---|---|
| **faster-whisper** | `1.2.1` | MIT | **Optional** (`requirements-asr.txt`) | Yes, through the Model Center (§2.2) | The engine; see CTranslate2 | Pure-Python wheel |
| **ctranslate2** | `4.9.1` | MIT | Optional (faster-whisper) | No | int8 inference on CPU; uses the heavy-lane threads; model RAM ≈ 0.3–1 GB, measured in M6 | `cp312-win_amd64` wheel, 23.1 MB |
| **av** (PyAV) | `19.0.2` | BSD-3-Clause; **the wheel bundles FFmpeg libraries (LGPL)** | Optional (a hard requirement of faster-whisper) | No | **Not used at run time:** audio is decoded by our own FFmpeg and passed as arrays | `cp312-abi3-win_amd64`, 28.2 MB |
| **tokenizers** | `0.23.3` | Apache-2.0 | Optional | No | Small | `abi3-win_amd64`, 2.9 MB |
| **huggingface_hub** | `2.5.0` | Apache-2.0 | Optional (imported by faster-whisper) | **Never used to download:** `HF_HUB_OFFLINE=1`, local model folders | — | Pure Python |
| hf-xet | `1.8.0` | Apache-2.0 | Optional (huggingface_hub) | No | — | `abi3-win_amd64`, 3.9 MB |
| PyYAML | `6.0.4` | MIT | Optional (ctranslate2) | No | — | wheel |
| filelock | `4.3.2` | MIT | Optional | No | — | Pure Python |
| fsspec | `2026.9.0` | BSD-3-Clause | Optional | No | — | Pure Python |
| *already installed and satisfied:* numpy 2.5.5, onnxruntime 1.32.0 (faster-whisper's VAD), tqdm 4.70.1, click 8.5.1, httpx2 2.17.0, packaging 26.4, typing_extensions 4.16.0 | unchanged | various (in `requirements.txt` or already present) | — | — | — | — |
| **openai-whisper** | not pinned by M6; supported only if already installed (C3) | MIT | Optional, unchanged in `requirements-ai.txt` | Uses only checkpoints already on disk, SHA-256 verified against the hash in its own model URL | Needs PyTorch | Not installable usefully here (no PyTorch) → **Unavailable** |
| **Whisper models** tiny, base, small (Systran CTranslate2 conversions) | revisions and SHA-256 in §2.2 | MIT | Optional, downloaded by a user click | They are the downloads | 78 / 148 / 486 MB on disk | — |
| **Inter** 4.1, **Noto Sans** 2.015 | files and SHA-256 in `fonts.json` (§4.1) | SIL OFL 1.1 | **Bundled** in the repo (D3) | No | — | — |
| **axe-core** | `4.14.1` | MPL-2.0 | **Dev-only** npm devDependency; injected by the Playwright tests; never shipped (C11) | No | — | — |
| libass, FFmpeg filters (`afftdn`, `anlmdn`, `aloop`, `asendcmd`, `volume`, `amix`, `loudnorm`, `alimiter`, `subtitles`) | the existing FFmpeg 9.0.2 (imageio-ffmpeg 0.8.2) | as today | Existing | No | — | All listed filters (plus `afade`, `atempo`, `adelay`, `ass`) confirmed present in this build with `ffmpeg -filters` on 2026-12-02 |

**`requirements-asr.txt`** (new in M6, optional):
- `-r requirements.txt` plus the pins above, with `--require-hashes`, using the wheel hashes from the same dry-run report;
- recorded in the report, not installed automatically.

**Installing on this machine** for the benchmark and the real-engine tests is an M6 implementation step that **needs your go-ahead at that time**. Without it, every transcription test that needs the real engine is skipped with a stated reason, and the fake-engine tests still run.

**Licence notes for the report and `SECURITY.md`:**
- PyAV's bundled FFmpeg is LGPL. It is an optional install and is not redistributed by this repository.
- The OFL fonts may be bundled and redistributed in a public repo with their licence. Font names are kept unchanged and the fonts are not modified, so the Reserved Font Name rules are respected.
- axe-core's MPL-2.0 applies only to the dev tooling.

---

## 10. Test strategy and acceptance checklist

### 10.1 Speech fixtures (C12)

There is no speech fixture today. M6 generates them at test time, like `tests/videolib.py`, and **commits none**.

**How they are made:**
- **Windows SAPI** (`System.Speech`, built into Windows 11) speaks a known script into a WAV file. Its `SpeakProgress` events give each word's start time, which becomes the **ground truth** for word timestamps.
- **Scripts** (fixed text):
  - an English paragraph with sentence and comma pauses;
  - inserted silences of 0.4, 0.8 and 2 s;
  - a 10-minute assembly, and 60-minute and 4-hour assemblies for the performance runs.

**Other languages:**
- If a second SAPI voice is installed (for example zh-CN), a test checks Automatic detection on it.
- If none is installed, the test is skipped and the report says only English detection was tested.

**Other fixtures:** music-only and noise-only clips (for skip-non-speech); a TTS clip with a music bed (for ducking).

**On non-Windows machines** the SAPI fixtures are skipped with a reason.

**Real clip:** the user's own clip (`Testing123.mp4`, divers, confirmed speech) gets one real transcription run. Only numbers are recorded (segment count, language, real-time factor). Its words and frames are never committed.

### 10.2 pytest

- **Engine and job (fake engine; always run):**
  - **Unavailable:**
    - no package → **Unavailable** with the reason;
    - package but no model → `model_not_installed`;
    - a model folder with one file changed → not installed (SHA-256).
  - **Requests:**
    - deduplication: same request → same transcript or job; one changed parameter → a new job;
    - language validation: an unknown code → 422.
  - **Progress:** increases monotonically from segment ends, and reaches 100 only on commit.
  - **Cancel and limits:**
    - cancel during decode and during transcription: the child process is gone (`procs.active_count` = 0), nothing is stored, and another user's job is untouched;
    - the time limit kills the child and the job **fails** with its message.
  - **Bad child output:** each fails the job, with nothing stored:
    - a malformed line;
    - a NaN time;
    - times going backwards;
    - text over the limit.
  - **Commit and clear:**
    - purge during the job → nothing stored;
    - clear while running → nothing written back (the M5 clear race);
    - purge and project delete remove transcripts.
  - **Long files:**
    - block boundaries at the quietest window;
    - timestamps offset correctly across 3 blocks;
    - memory-mapped reading, with no whole-file array.
- **Real engine** (skipped unless `requirements-asr.txt` and a model are installed; `AIKINZ_TEST_ASR=<model>`):
  - **Word times:** median \|Δstart\| ≤ 150 ms and the 95th percentile ≤ 400 ms against the SAPI ground truth. These thresholds are proposed, and the measured values are reported either way.
  - **Accuracy:** WER ≤ 10% on the TTS fixture with `base`.
  - **Language:** Automatic gives `en`; a chosen language is used as given.
  - **Non-speech:** music and noise give no text, or only segments flagged as no-speech.
  - **Long input:** the 60-minute `base` run and the 4-hour `tiny` memory-flatness run are in `perf_transcribe.py`, not in the default suite.
- **Model Center bundles:**
  - all files verified;
  - one wrong hash → nothing installed, and the `.part` folder removed;
  - redirects only to allowed hosts (C2);
  - a size cap per file;
  - a concurrent download is refused;
  - the existing single-file models still work.
- **Cue generation** (≥ 40 fixtures in `tests/fixtures/captions/`):
  - **Each rule at and around its limit:**
    - 42 and 43 characters;
    - 2 and 3 lines;
    - 0.9, 1, 7 and 7.1 s;
    - 17 and 18 cps.
  - **Where cues break:**
    - a pause at 0.49 and 0.5 s;
    - sentence and comma breaks;
    - balanced wrapping;
    - CJK at 16 characters with no break before closing punctuation.
  - **Timing fixes:**
    - extending into a gap;
    - merging;
    - an "unfixable" case reported, not cut.
  - **Mapping words to the timeline:**
    - speed 2;
    - a clip that uses part of the source;
    - two clips of the same file;
    - muted clips included;
    - words outside every clip skipped.
  - **Frames:** snapping at 30 and 30000/1001 fps.
  - **Validity:** every result passes `validate_timeline`.
- **SRT/VTT parser** (≥ 50 cases):
  - **Valid files:**
    - SRT and VTT samples;
    - BOM; CRLF and LF; missing cue numbers;
    - `.` milliseconds in SRT;
    - VTT `NOTE`, `STYLE` and `REGION` blocks, and cue settings;
    - every tag type removed;
    - entities decoded.
  - **Malformed and hostile files:**
    - bad timing lines;
    - end ≤ start;
    - hours > 99;
    - an end after 4 h;
    - over 10,000 cues;
    - a line over 2,000 characters;
    - NUL bytes;
    - deeply nested tags;
    - a 2 MB single line;
    - Unicode bidi overrides (removed);
    - an ASS file given as SRT.
  - **Pathological input:** a timing-line flood finishes in < 1 s (no backtracking).
  - **Overlaps:** trimmed; dropped when left under 0.2 s.
  - **Ownership:** a file from another user or project → 404 / 422.
  - **Round trip:** export → parse gives identical cues for SRT and VTT, including `& < >` in VTT.
- **ASS writer:**
  - golden files for each style option;
  - colour conversion;
  - `{` `}` `\` escaping;
  - newlines → `\N`.
  - **libass test** (test-only FFmpeg): `{\fs200}Hi \N there {\pos(0,0)}` renders literally:
    - text height within ±10% of the style size;
    - one line;
    - centred at the bottom margin;
    - the negative control renders large.
  - libass's log shows that the bundled Inter and Noto Sans files were selected.
- **Fonts:**
  - manifest hashes;
  - a missing or changed file → captions Unavailable;
  - `FONTS` equals the manifest;
  - the cmap reader on all four files (known code points in and out);
  - the coverage warning for 你好 and Arabic;
  - font route: manifest names only, path traversal and unknown names → 404, headers checked.
- **Timeline schema (C5):**
  - `loop` validation: body limits, phase range, speed 1 only, no link, overlap with the loop's end, the 4 h limit;
  - shared TS/Python fixtures for split and trim-start phase arithmetic;
  - the CutPlan applier with a looped music item.
- **Extract audio:**
  - AAC → `.m4a` copy (same codec, duration within 1 frame);
  - PCM → FLAC;
  - a video without sound → 422;
  - the original's SHA-256 unchanged;
  - the output prepared (waveform present);
  - same project, `generated` role;
  - cancel and recovery;
  - owner checks.
- **API and security:** every new route:
  - another user → 404;
  - anonymous refused;
  - CSRF and Origin required;
  - closed bodies (unknown fields, bool-as-int, NaN);
  - `base_revision` 409 on from-transcript;
  - export of another user's sequence → 404.

### 10.3 Audio (pytest running `audiograph` through FFmpeg on generated signals)

| Check | Fixture | Pass |
|---|---|---|
| Clip gain | 1 kHz tone at −20 dBFS, +6 dB | −14 dBFS ± 0.1 |
| Clip mute; track mute; solo | Two tones on two tracks | The muted or un-soloed tone's band is ≤ −90 dBFS |
| Track gain | −6 dB track | Level −6 ± 0.1 dB |
| Fades | 2 s fade in and out | Envelope at 25/50/75% matches linear amplitude within 0.5 dB, the same curve as Quick Preview's `gainAt` |
| **Ducking** | TTS dialogue (A1) and a 300 Hz music bed (A2), amount 12 dB | The music band, measured by FFT, is −12 ± 0.5 dB at the steady state under speech and 0 ± 0.5 dB away from it; ramp lengths equal attack and release ± 10 ms; a muted dialogue clip → no ducking |
| Music loop | 7 s body, 30 s item, phase 2 s | Sample-exact repeat: cross-correlation peaks at the expected offsets; length within 1 sample; no click above −60 dBFS at the joins (body edges chosen at zero crossings in the fixture) |
| Master loudness | Mixed fixture, target −16 | Integrated −16 ± 1 LU, true peak ≤ −1 dBTP (as specified for M7) |
| Limiter | Fixture with +3 dBFS peaks | True peak ≤ −1 dBTP |
| Denoise | 1 kHz tone with white noise at −40 dBFS | Noise floor reduced by ≥ 6 dB (afftdn, strength 12); tone level changed ≤ 1 dB |
| No user text in graphs | A track named `[a]volume=9;` and a media file named with `'` | The graph contains neither |

**Quick Preview (vitest, plus the e2e meters):**
- `duckEnvelope` breakpoints equal the Python ones on the shared fixtures;
- the loop mapping `sourceTimeLooped`;
- master gain applied once;
- the loop-seek gap is measured in the browser and reported.

### 10.4 vitest

- `nudge` by frame and by second, for clips and cues, mixed selections, collisions refused atomically, locked tracks, linked partners, the 30000/1001 frame grid, and grouping of repeated nudges;
- `boxSelect` geometry, including virtualised items off-screen and Ctrl+Shift adding;
- `moveTrack` and `renameTrack` (locked reorder refused, rename allowed);
- every caption command (§3.3);
- the key map: no duplicates and no reserved browser combinations;
- J/K/L state machine and rate steps;
- `ASS_TO_CSS` overlay geometry;
- the cue lookup by binary search;
- the CSS tests for the focus ring not being clipped (reading the stylesheet, as the M5 layer tests do).

### 10.5 Browser (Edge, real worker)

**`tests/e2e/phase3_m6_flow.py` (port 5069):**
1. **No engine installed** (the test server hides the package): the Captions tab shows **Unavailable** with the install text. Import of SRT, editing and export still work.
2. **Import:** a VTT with styling, overlaps and settings. The report is listed, the cues appear on the lane, and the result is undone and redone.
3. **Editing on the lane:**
   - drag a cue, trim its edge, split it at the playhead, merge it, delete it, add one at the playhead;
   - nudge it with `.` and `,`;
   - edit its times in the list with ↑/↓.
4. **Style:** change the font to Noto Sans, the size, box, position and margin. The Quick Preview overlay changes, and its measured cap height is within ±3% of the libass reference.
5. **Export:** SRT and VTT downloads equal the server's round trip.
6. **Transcription** (only when `AIKINZ_TEST_ASR` is set):
   - transcribe the TTS clip: real progress steps increase, and the transcript appears;
   - generate captions: they obey the rules, and the warnings are shown;
   - cancel a second run mid-way: the job is cancelled and the child process is gone.
7. **Audio:**
   - mixer faders, mute and solo change the Quick Preview meters;
   - master gain changes the master meter by the set dB ± 1;
   - duck 12 dB: during speech, the music element's measured level drops by 12 ± 1.5 dB;
   - Loop to fill: the music plays past its body, and the seek gap is recorded;
   - extract audio: a new file appears in the bin, is prepared, shows a waveform, and the original is unchanged.
8. **Box selection:** Shift+drag selects 3 clips across 2 tracks. A plain drag on the same spot still moves the playhead. A bin drop at the playhead still adds a clip there.
9. **Tracks:** rename and reorder from the TrackInspector. A locked track refuses the reorder. Reload, and everything is restored.
10. **Revisions:** a two-tab caption edit conflict gives 409 and the M3 dialog.
11. **Checks:** another user gets 404 on the transcript, export and extract routes; 0 console errors; screenshots.

**`tests/e2e/phase3_m6_keyboard_a11y.py` (port 5070):**
- **Keyboard only** (no mouse calls at all): build an edit by keyboard alone:
  - pick a bin file and add it to the timeline;
  - J/K/L, ←/→, Shift+←/→, =/−;
  - focus a clip with Ctrl+→ and select it with Enter;
  - nudge it; trim it with the inspector time fields;
  - add a caption at the playhead and type its text;
  - rename a track and move it;
  - change a mixer fader; save with Ctrl+S.

  The resulting document is checked against an expected fixture.
- **Focus:** on every Tab stop, the focused element has a visible, unclipped focus ring (computed style and a screenshot crop).
- **axe-core 4.14.1** scans these states:
  - an empty editor;
  - with clips;
  - each tab (Inspector, Analyze, Auto Edit, Captions, Audio);
  - the TrackInspector;
  - the import report;
  - the keyboard help dialog;
  - each confirm dialog.

  Gate: **0 serious and 0 critical violations**. Moderate and minor ones are listed in the report with a decision for each.
- **Announcements:** the live region text after a nudge, a save and a job's progress.

### 10.6 Regression

- **Automated suites:** full pytest, with and without Silero, YuNet and the ASR engine; vitest; tsc; oxlint with 0 warnings; the frontend build.
- **Every earlier browser test:** the M1–M5 flows, M3 closeout, M5 UX (37 checks: playhead, marks, analyse controls), Phase 1 and Phase 2, upload and delete.
- **Process:** the server is restarted after every frontend rebuild, and nothing is rebuilt while a browser run is in progress (lessons from M5).
- **Known flaky test:** `phase3_m3_flow`'s timing-sensitive zoom check is re-run before anything is called a regression, as documented.

### 10.7 Acceptance checklist (one row each, each with its test, in the report)

- **Transcription:**
  - word and segment timestamps;
  - Automatic and chosen language;
  - cancel and failure;
  - the child process killed;
  - long media blocks and flat memory;
  - CPU benchmark recorded;
  - missing engine and model → Unavailable.
- **Captions:**
  - the four reading rules;
  - text edit, nudge, split, merge, delete, add;
  - SRT/VTT import and export with round trip;
  - malformed and hostile files;
  - multilingual coverage warnings;
  - ASS injection proven inert in libass;
  - cue timing on the frame grid;
  - track and file ownership;
  - works with no engine.
- **Fonts:**
  - the same files for the browser and libass;
  - manifest, hashes and OFL notices;
  - fallback is visible;
  - no external font.
- **Audio:**
  - clip gain, mute and fades;
  - track gain, mute and solo;
  - ducking amount;
  - loop;
  - master loudness and limiter (graph-tested);
  - denoise;
  - extract audio with the original byte-identical;
  - Quick Preview's scope stated in the UI.
- **Timeline:**
  - frame and second nudges;
  - cue nudges;
  - box selection;
  - J/K/L;
  - arrow frame steps anywhere;
  - +/− zoom;
  - track rename and reorder;
  - linked clips;
  - locked tracks;
  - undo, redo, autosave and 409.
- **Accessibility:**
  - the axe gate;
  - the keyboard-only flow;
  - visible focus;
  - names, roles and announcements.
- **Regression:** all earlier suites and browser tests pass.
- **Labels:** every M7 item still labelled as not yet available (§6.6, §11).

---

## 11. Milestone boundaries: not in M6

| Item | Where it goes |
|---|---|
| Rendering any file with the mix, captions burned in, or soft subtitle tracks muxed in; Rendered preview; the compiler's video half; segment cache | **M7** |
| Hearing denoise, loudness normalisation and the limiter | **M7**: the M6 settings are saved and graph-tested |
| Manual transitions (TransitionInspector), effect and look controls, transform, crop and position editing | **M7** |
| Stabilisation (`video.stabilize`) | M6/M7 in `jobs.py`. **Not in this plan:** it is not in the §8 scope. Proposed for M7 with the other picture tools (Q5). |
| The whole-flow E2E, the security sweep, the 4 h / 2,000-clip release gate, `npm audit` and `pip-audit` | **M8** |
| Caption translation, speaker diarisation, karaoke or word-by-word styling, per-cue position or style, italic, ASS import | Not in Phase 3 (§11 of the Phase 3 plan), or "not implemented" |
| Smooth reverse playback with sound (J) | Not possible with browser video elements; J is stepped and silent (§8.1) |

---

## 12. Decisions for approval

| # | Decision | Recommendation | Why |
|---|---|---|---|
| **C1** | Run transcription in a separate child process | **Yes** | A real cancel and time limit (CTranslate2 cannot be interrupted in-thread), model memory released after each job, and crash isolation. It uses the existing per-job process tracking. |
| **C2** | Model Center: multi-file model folders (all files verified, then one atomic rename), and Hugging Face's CDN | **Yes.** The **first** URL must be `https://huggingface.co/...` with a pinned revision. **Redirects** may go to `huggingface.co` or any `*.hf.co` host (the CDN host is regional: `us.aws.cdn.hf.co` was observed on 2026-12-02). | A fixed list of CDN hosts would break downloads in other regions. Integrity rests on the size and SHA-256 of every file, which are checked before anything is installed. |
| **C3** | openai-whisper compatibility | Use it only if the package **and** a checkpoint are already present, verifying the checkpoint's SHA-256 against the hash in its own model URL; **no downloads for it** | Keeps D1's compatibility without a second download path. It is untestable here (no PyTorch), so it is labelled **Untested**. |
| **C4** | Migration 0006 (three columns and a unique index on `transcripts`) | **Yes** | Needed for request identity and deduplication (§5.2). The table is empty. |
| **C5** | **Proposed change:** an additive `loop` field on audio items | **Yes** | It is the only way to use the approved `aloop` without turning a loop into dozens of clips (§5.3). Schema number unchanged. |
| **C6** | **Proposed change:** ducking by a measured-speech gain envelope instead of `sidechaincompress` | **Yes** | An exact, testable amount, and identical in Quick Preview and the render (§6.3). The cost is that it needs the M4 analysis of the dialogue clips. |
| **C7** | Reading rules: enforced on generated cues; warnings (not errors) on imported and typed cues; the validator's hard limits unchanged | **Yes** | Professional files break the rules on purpose; refusing them would make import useless (§3.1). |
| **C8** | Generate and import apply as one edit, followed by a pinned, labelled manual checkpoint; no new revision reason | **Yes** | Reuses M3's undo, autosave and conflict handling; no schema change. |
| **C9** | **Proposed addition:** a CJK caption font | **Ask.** Options: (a) none: CJK is flagged as unsupported (the default if not approved); (b) **Noto Sans SC** (OFL), Regular and Bold, Simplified Chinese with basic Japanese kana, roughly 8–10 MB per weight even as a subset; size measured before adding | D3 approved Inter and Noto Sans only, and neither covers CJK. Adding it changes D3, so it needs your decision. |
| **C10** | Extract audio: codec copy for AAC, MP3, Opus and FLAC; FLAC otherwise | **Yes** | No quality loss and fast; lossless when it must re-encode. |
| **C11** | axe-core 4.14.1 as an npm **dev** dependency for the accessibility scan | **Yes** | The standard automated checker. MPL-2.0, dev-only, not shipped. |
| **C12** | Speech fixtures from Windows SAPI at test time (none committed) | **Yes** | Known text and known word times give real accuracy numbers, with no downloaded or recorded speech in a public repo. |

**Questions:**
- **Q1:** C9: add a CJK font, or leave CJK flagged as unsupported?
- **Q2:** may I install `requirements-asr.txt` and download `whisper_base` (and `tiny`/`small` for the benchmark) on this machine when M6 implementation starts? Without it, the real-engine tests are skipped and transcription stays labelled Untested.
- **Q3:** commits: one closeout commit as in M5, or **one commit per stage (§13)**, each with its own test results? I recommend per stage, because M6 is about twice M5's size; M6 would still be accepted as a whole.
- **Q4:** the proposed test thresholds (word times: median 150 ms, 95th percentile 400 ms; WER 10% on TTS; ducking ±0.5 dB in the graph and ±1.5 dB in the browser; overlay ±3%). Are these acceptable as gates, or should they be reported only?
- **Q5:** confirm that `video.stabilize` moves to M7 (it is listed "M6/M7" in `jobs.py`, but is not in the §8 scope).

## 13. Risks

| Risk | Mitigation |
|---|---|
| CPU transcription is slower than expected on long files | Measured first (§2.6); time limits derived from the measurement; Fast mode and the `tiny` model; real progress, so users can see it moving and cancel |
| Whisper invents text over music or silence | VAD filter on by default; no-speech segments flagged; the music fixture test |
| libass and browser text differ | The same files; a measured size ratio; explicit line breaks; the honest label (§4.3) |
| The brace escapes are not supported by this libass | The test decides; a recorded fallback (§3.6) |
| The PyAV wheel bundles LGPL FFmpeg | Optional install, not redistributed, documented |
| Ducking depends on analysis | The Analyse action is offered in place; "waiting for analysis" is shown, never guessed |
| Keyboard shortcuts conflict with the browser or with screen readers | Reserved combinations are avoided and tested; nothing acts while typing; `?` help |
| M6 grows into M7 | §11's table; the audio graph runs only in tests; every M7 item is labelled |

## 14. Order of work (stages)

| Stage | Contents | Ends with |
|---|---|---|
| **S1** Keyboard, tracks, accessibility base | Key map, J/K/L, frame steps everywhere, `nudge` (clips), box selection, TrackInspector (rename, reorder, role), Clip inspector time fields, roving focus, live region, focus-ring fixes; axe-core harness; keyboard e2e skeleton | vitest; e2e: M5 UX and M3 flows unchanged; axe baseline |
| **S2** Captions without transcription | Bundled fonts and manifest, `fonts.py` with cmap coverage, the font route; caption commands, lane editing, cue list, style panel, Quick Preview overlay with the measured ratio; SRT/VTT parser, import and export; ASS writer and the libass test | pytest (parser, writer, fonts); vitest; e2e steps 1–5 |
| **S3** Audio | `loop` schema (C5) and phase arithmetic; mixer UI; denoise, duck and master controls; `duckEnvelope` (C6) in TS and Python; Quick Preview master gain, loop and ducking; `audiograph.py` with the FFmpeg-measured tests; `video.extract_audio` | §10.3 table; e2e step 7 |
| **S4** Transcription | Model Center folders and redirect rule (C2); migration 0006 and the purge fix; `asr_worker.py` and `procs` generalisation; `video.transcribe`; API; Transcribe panel; cue generation; SAPI fixtures; benchmark (with Q2) | §10.2 transcription and cue tests; e2e step 6; benchmark in the report |
| **S5** Closeout | Full e2e and keyboard/axe runs, all regression, capability report corrections, `PHASE3_REPORT.md`, `ARCHITECTURE.md`, `SECURITY.md`, screenshots | The §10.7 checklist, with every row proven |

S1 and S2 do not depend on any new package, so they can start as soon as the plan is approved. S4 waits for Q2.
