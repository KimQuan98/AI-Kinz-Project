# Phase 3 / M6: Captions and Audio — implementation plan and test strategy

Status: **revision 4, formally approved (2026-12-03); M6 formally accepted by the owner (2026-12-10, S1–S5 and A1–A3, closeout `16fd1ea`). M7 now builds on it.** S1 and S2 (captions without transcription, with the `regex` core dependency) are formally accepted. The owner-requested S2 UX follow-up (caption resize handles, a Language menu, 12 bundled caption fonts; `85b7aff`, `2137e3e`, and S2 UX review 2: `e7a5178`, `af1e813`, `e979e92`) is **formally accepted (2026-12-03)**, including owner amendment A1 below. **S3 (audio) is formally accepted** (accepted HEAD `815490a`; `PHASE3_REPORT.md`, "S3: Audio" and "S3: formally accepted"). **S4 (transcription) is accepted** (owner statement on 2026-12-09 that the independent S4 review was accepted; it had not been recorded in this plan before, and no accepted HEAD was given). S4 was implemented in `7d7f58b`; the first review did not accept it, and the corrections, the owner-testing follow-ups (including owner amendment A2), the caption synchronisation and caption workflow follow-up, the owner UI follow-up and the corrections from the owner's S4 testing followed; the history is kept in `PHASE3_REPORT.md`, "S4: Transcription", "S4 review corrections", "S4 follow-ups from owner testing", "S4 owner follow-up: caption synchronisation and the caption workflow", "S4 owner UI follow-up", "S4 owner testing", "S4 owner review" and "S4 review follow-up". Caption synchronisation is still not satisfactory in owner testing; it is a deferred open issue outside the current work. **Owner amendment A3 (caption position, before S5) is accepted** (independent review of round 2, 2026-12-09; no accepted HEAD was given). Committed: dragging a single caption (`d23a3f6`); a position for all captions in its own Caption position section (`e0b32f8`, `2bf1229`, `0430940`); readable caption numbers (`5509ac0`); caption list row fixes (`bd5cbe5`, `0e01e3a`). The independent review of these returned findings, approved by the owner on 2026-12-09, and the first-round corrections were committed and submitted for review: (1) Position and Vertical margin moved from Caption style into a Default placement subsection of Caption position; (2) automated responsive tests for the caption list at 1100, 1280, 1400, 1600 and 2200 px; (3) this status and the report's limitations corrected (`PHASE3_REPORT.md`, "A3 review corrections"; commits `4faffa5`, `be0a157`, `a51b0a0`). The review of `a51b0a0` did not accept them yet (Default placement accepted in principle) and asked for round 2: timecode coverage at 30 and 240 fps, including the widest valid timecode (it found a sub-pixel clip at 240 fps in the narrow panel, fixed with 4 px time-field padding), and the feature table's S4 status; round 2 (`1163327`, `3d0f668`; `PHASE3_REPORT.md`, "A3 review corrections, round 2") was accepted by the independent review on 2026-12-09, and with it A3 (`PHASE3_REPORT.md`, "A3 accepted"). S5 was authorised by the owner on 2026-12-09 (start HEAD `78b37a0`); it is implemented and awaits independent review (`PHASE3_REPORT.md`, "S5: Closeout"). One §10.7 row is not met: T1, the word-timing p95 gate, fails since the S4 region decoding (`9205a5c`) and needs the owner's decision. M6 is accepted only after S5 is reviewed and accepted. M7 has not started.
- **Owner amendment (2026-12-03, S2 UX follow-up):** §4.1's font set grows from three families to 12 (Inter, Roboto, Open Sans, Lato, Montserrat, Poppins, Nunito Sans, Noto Sans, Oswald, Merriweather, Playfair Display, Noto Sans SC), all SIL OFL 1.1, Regular and Bold, each measured with libass; `FONTS` equals the manifest's 12 families and Inter stays the default. §3.3's language field becomes a menu of common languages plus "Other…" for any BCP 47 code. The ±3% overlay gate now covers all 12 families, Regular and Bold. Details: `PHASE3_REPORT.md`, "S2 UX follow-up". No speech-to-text package has been installed and no model downloaded (S4). Progress and test results: `PHASE3_REPORT.md`, "M6".
- **Owner amendment A1 (2026-12-03, S2 UX review 2): no per-caption maximum.** The hard 20 s limit per cue is removed from the timeline validator (`timeline.py`), the caption commands (`captionCommands.ts`), this plan and the tests. A cue must last at least 0.2 s, stay inside 0 … 4 h (the sequence limit), sit on the frame grid and not overlap another cue on its track, so one cue may run up to the whole 4 hours. Typed times, lane drags and keyboard trims, merging, SRT/VTT import, saving, restoring and export all follow this rule. The text (≤ 500 code points, ≤ 3 lines), cue-count (10,000) and sequence-duration (4 h) limits are unchanged. Reading guidance stays separate from validation: 1–7 s and 17 characters per second remain warnings for typed and imported cues, and generated cues (§3.2) keep the planned 1–7 s grouping. This amendment did not start S3, S4, S5 or M7. **Accepted with the S2 UX follow-up (2026-12-03); part of the accepted caption behaviour.** Details: `PHASE3_REPORT.md`, "S2 UX review 2".
- **Owner amendment A2 (2026-12-08, owner testing of the S4 follow-ups): Whisper large-v3-turbo as an optional model.** The owner's Chinese film recording, checked against its burned-in subtitles (0:25–2:05, 18 lines), showed recognition errors that no offered model fixed (base 65 % of characters, small 71 %). large-v3-turbo reached 80 % at 0.076 × real time on the owner's CPU, so it is added to the Model Center as `whisper_large_v3_turbo` (§2.2): `huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo` pinned at `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf`, five files with exact sizes and SHA-256 values, MIT. The bundle cap rises from 1 GiB to **2 GiB** to fit it (1,621,665,983 B); every other Model Center rule (HTTPS, exact host and redirect check, per-file size and hash, atomic install, user-started) is unchanged. `whisper_base` stays the default; no new dependency, no schema change. This amendment did not start S5, M7 or M8. Details: `PHASE3_REPORT.md`, "S4 follow-ups from owner testing".
- **Owner amendment A3 (2026-12-09, before S5): caption position in the video frame.** A caption cue may carry an optional `pos: {x, y}`, the centre of its text block as fractions of the video frame (0 … 1, independent of screen pixels and output size); without it the track style places the caption as before. The timeline validator accepts the field (closed, finite numbers in 0 … 1); the ASS writer prefixes `{\an5\pos(X,Y)}` at the sequence size, so the file M7 burns in places the caption where Quick Preview draws it; SRT and VTT carry no position. The owner drags the selected caption in Quick Preview (kept inside the frame, one Undo step, autosaved); "Default position" removes `pos`. Text, timing, duration and track are unchanged by a move. No database schema change, no new dependency; transcription and caption synchronisation are unchanged. **Additions (2026-12-09):** a position for all captions. Each caption track's style may carry an optional `pos: {x, y, anchor?}` (frame fractions; `anchor` 1–9 numbered like ASS `\an`, which point of the caption block sits there; centre if absent). Precedence: a caption's own `pos` (dragged, centred), else its track's `style.pos`, else Position and Vertical margin, the same in the preview and the ASS file (`{\anN\pos(X,Y)}`). The Captions tab shows the caption track, then **Caption style** (appearance only), then a separate **Caption position** section (since the A3 review corrections it also holds the style's Position and Vertical margin as **Default placement**, disabled and marked "Not in use" while a position is set), then the other caption tools in their previous order. Caption position applies to all captions in the sequence: nine presets in a 3 × 3 grid put the block's corner, edge or centre at the safe margins (5 % of the width, the style's vertical margin) so captions stay inside the frame; Horizontal (X) and Vertical (Y) sliders with number fields fine-tune the point (a slider drag is one Undo step); Reset position restores the default. Each change is one undoable edit that writes the position to every unlocked caption track and removes the captions' own places; dragging a caption afterwards moves it alone. Locked tracks are not changed. Also a bug fix: the caption numbers in the caption list are readable (contrast at least 4.5 : 1 in every state). Still no database schema change and no dependency change. This amendment did not start S5, M7 or M8. Commits `d23a3f6` (single caption), `e0b32f8` and `2bf1229` (first steps), `0430940` (final Caption position), `5509ac0` (caption numbers), `bd5cbe5` and `0e01e3a` (caption list rows); review findings approved 2026-12-09; corrections in two rounds; A3 accepted 2026-12-09 (see the status line). Details: `PHASE3_REPORT.md`, "Caption position in the video frame" and "Caption position for all captions, and readable caption numbers".
- **Revision 1** (`79f0c36`) was approved in principle, including its five-stage structure.
  - The review answered C1–C12 and Q1–Q5; the answers are recorded in §12.
- **Revision 2** (`f8b9348`) made the requested corrections to dependencies and ASR, long-recording boundaries, the loop lifecycle, ducking, transcripts and captions, Model Center safeguards, and release gates. The review accepted them and C1–C12 and Q1–Q5.
- **Revision 3** (`d96e80f`) made the three final corrections, which the review accepted:
  - `regex` becomes a pinned **core** dependency, so captions never need the ASR install (§3.1, §9);
  - the block merge checks **every** discarded word, not one matched pair (§2.4);
  - ducking requires analysis only for dialogue that can actually be heard under the music (§6.3).
- **Revision 4** (this one) closes two edge cases in the block merge (§2.4):
  - an anchor cut can no longer produce a word with `end ≤ start`; a retained word that would start at or after the cut is discarded and counted in the risk;
  - the midpoint fallback classifies matched pairs as well as unmatched words, so a pair it loses or duplicates is listed.

  The change logs are at the end.
- **Implementation** starts only after this revision is independently reviewed and formally approved.
- **Basis:** M5 was formally accepted at `c41b8a5`, `d890552`, `ea4f9e9`, `ca8945f` and `d035a5b`. This plan covers the M6 scope in `PHASE3_PLAN.md` §8, the M6 row of §10 (including the additions approved after M3), and decisions D1 and D3 (§12).

**What M6 is:**
- speech-to-text as an **optional** engine;
- captions that work **with or without** transcription;
- the audio controls and their saved settings;
- the keyboard, track-management and accessibility work approved after M3.

**What M6 is not:** rendering. Where a control needs the M7 renderer before it can be heard or seen in an exported file, this plan says so (§6.6). M6 never claims rendering exists.

---

## 1. Source audit: what exists and what is missing

Audited on `phase3/video-studio` at `d035a5b`, by reading the code and running checks.

### 1.1 Backend

| Existing piece | Where | State | How M6 uses it |
|---|---|---|---|
| **Timeline schema v1, captions:** caption tracks (`language`, `hidden`, `locked`, `style`, `cues`); the full caption style (`font`, `size`, `color`, `outline`, `outline_px`, `bold`, `box`, `box_color`, `box_opacity`, `position`, `margin_v`, `max_chars_per_line`); cues of at least 0.2 s (no maximum of their own since amendment A1; at most the 4 h sequence limit), ≤ 500 code points, ≤ 3 lines | `studio_api/video/timeline.py` | Implemented (M1) | Captions are stored here. The only schema changes are C5 (`loop`) and C9 (one more allowed font). |
| **Audio items:** `gain_db` (−60…+24), `muted`, `fade_in_us`, `fade_out_us`, `effects: [{op: "denoise", params: {method, strength 1–30}}]`. They sit on the **sample grid** (`frame_of(t, sample_rate, 1)`, halves round up). | same | Implemented (M1, validator only) | Per-clip controls; the loop arithmetic uses this grid (§5.3). |
| **Audio tracks:** `role`, `gain_db`, `muted`, `solo`, `duck {under, amount_db, attack_ms, release_ms}`; **master:** `master {gain_db, loudness_target, limiter}` | same | Implemented (M1, validator only) | Mixer settings. No UI yet. |
| `FONTS = ("Inter", "Noto Sans")` allow-list | same | List only: **no font files in the repo** | D3 plus C9 fonts (§4). |
| Text cleaning: control and format characters removed, including bidi overrides | `timeline._text` | Implemented | Kept; ASS escaping is added in the writer (§3.6). |
| `transcripts` table | migration `0003` | **Empty, never written.** No request key, no version. | Migration 0006 (§5.2). |
| Purge and project delete clean up `video_analyses` and `cut_plans` | `media_delete.py` | **Transcripts are not removed** | Fixed in M6 (§5.2). Not a live bug yet, because nothing writes transcripts. |
| **Job runner:** two lanes, thread budgets, deadline and watchdog; data-only jobs with `on_commit` re-checks under the write lock; media outputs | `jobs/runner.py` | Implemented (M1) | `video.transcribe`, `video.extract_audio` |
| Per-job process tracking and kill | `jobs/procs.py` | FFmpeg only | Generalised to the transcription child process (C1) |
| **Model Center:** allow-list; HTTPS; exact-host check including redirects; size cap; SHA-256; atomic rename; started only by a user click | `studio_api/models.py` | **Single file per model** | Extended to verified multi-file bundles (§2.2) |
| **Subtitle upload validation:** ≤ 2 MB, UTF-8, recognisable structure | `media_validation.validate_subtitle` | Implemented (Phase 1). It does not parse the file. | Import uses the new strict parser (§3.4). |
| Waveform peaks (100 per second) for every audio and video file | `video/prepare.py` | Implemented (M2) | Reused for every waveform, including loops and extracted audio |
| M4 speech ranges (Silero) or sound ranges (energy), in source seconds | `video_analyses` | Implemented (M4) | Ducking envelope (§6.3) |
| Capability report: `whisper` says "Install openai-whisper"; **`video_analysis` still says "Arrives in Phase 3"** | `capabilities.py` | The second has been stale since M4 | Both corrected (§2.7) |
| **Legacy processors:** single-pass `loudnorm`, `anlmdn`, fixed −15 dB `duck_music`, `extract_audio`, `add_subtitles` | `processors.py` | Legacy UI | Filter settings reused where stated; their behaviour is unchanged |
| Speech-to-text packages | venv | **None installed.** Checked: `faster_whisper`, `ctranslate2`, `av`, `whisper`, `torch`, `regex` all absent. | Optional hash-locked install (§9). `regex` alone becomes a core dependency in S2 (§9). |

### 1.2 Frontend

| Existing piece | Where | State | How M6 uses it |
|---|---|---|---|
| **Edit commands** (vitest): add, move, trim, split, lift and ripple delete, link and unlink, `setClipProps`, `setTrackProps`, `addTrack` (video and audio only), `removeTrack`, snapping | `commands.ts` | Implemented (M3) | New commands are added beside these (§7.1). The locked-track rule applies to all of them. |
| Caption lane drawn with `visibleCues` | `TimelinePanel.tsx` | **Read-only** | Becomes editable (§3.3) |
| **Quick Preview:** clip and track gain, mute, solo and linear fades on one Web Audio graph, with meters | `QuickPreview.tsx`, `playback.ts`, `audioEngine.ts` | Implemented (M3) | Adds master gain, loops, ducking and the caption overlay (§6.6) |
| Captions and Audio tabs | `VideoStudioPage.tsx` | "not built yet" | Become live |
| Clip inspector | `ClipInspector.tsx` | **No start, in or out time fields** (trimming is pointer-only) | Time fields added (§8.4) |
| **Keyboard:** Ctrl+S, Ctrl+Z, Ctrl+Y and Ctrl+Shift+Z, Space, S, Delete, Shift+Delete, Escape; ←/→, Home and End **only on the focused ruler** | page, timeline | Implemented (M3) | Extended (§8.1). Every existing key is kept. |
| Click selection; Shift or Ctrl+click toggles | `TimelinePanel.tsx` | Implemented | Kept; box selection is added (§8.2) |
| Empty-lane drag and Alt+drag on a clip move the playhead; bin drops work at the playhead | `playheadDrag.ts` | Accepted in M5 | Unchanged; box selection uses Shift+drag (§8.2) |
| **Accessibility:** global `:focus-visible` ring; ruler `role="slider"`; resize handle; track-button labels; clips are `role="button"` with `tabIndex={-1}` | various | Partial | The accessibility build (§8.4) |
| `TrackInspector`, `CaptionEditor`, `CaptionStyle`, `TranscribePanel`, `AudioMixer` | `PHASE3_PLAN.md` §2.3 | Planned, not created | Created in M6 |

---

## 2. Transcription (D1)

### 2.1 Engines

| Engine | When it is used | Status on this machine |
|---|---|---|
| **faster-whisper 1.2.1** on CTranslate2 4.9.0, CPU, `compute_type="int8"` | First choice when installed **at exactly the locked versions** (§9) | **Unavailable** until the lock and a model are installed in S4 (Q2, approved for then). Benchmarked in M6. |
| **openai-whisper** | Only when the package **and** a checkpoint are already present, the checkpoint SHA-256-verified against the hash in its own model URL; **no downloads for it** (C3) | **Unavailable**: no PyTorch. The adapter is tested with a fake module and labelled **Untested**. |
| None | | **Unavailable**, with the reason and the install instructions. Import, editing and export still work (§3). |

**Version check:** `available()` compares the installed versions of `faster-whisper`, `ctranslate2`, `av`, `tokenizers`, `onnxruntime` and `numpy` (via `importlib.metadata`) with the lock. Any difference gives "Unavailable: installed versions differ from the tested set (ctranslate2 4.9.1 ≠ 4.9.0)".
- `AIKINZ_ASR_ALLOW_UNTESTED=1` overrides this. The panel and every transcript then carry **Untested combination**.

### 2.2 Models and the multi-file Model Center

| Name | Source (revision-pinned) | `model.bin` | `config.json` | Total |
|---|---|---|---|---|
| `whisper_tiny` | `huggingface.co/Systran/faster-whisper-tiny` @ `d90ca5fe260221311c53c58e660288d3deb8d356` | 75,538,270 B, `dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1` | 2,249 B, `a73a28cdfe1c43ccc7202fa333d1f89c202477271407ae9a7f19afa52039cac8` | 78,203,619 B |
| `whisper_base` (**default**) | `…/faster-whisper-base` @ `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66` | 145,217,532 B, `d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9` | 2,309 B, `56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a` | 147,882,941 B |
| `whisper_small` | `…/faster-whisper-small` @ `536b0662742c02347bc0e980a01041f333bce120` | 483,546,902 B, `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671` | 2,370 B, `b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828` | 486,212,372 B |
| `whisper_large_v3_turbo` (A2) | `huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo` @ `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf` | 1,617,884,929 B, `e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da` | 2,263 B, `b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e` | 1,621,665,983 B |

**Files the three Systran bundles also have** (identical in all three):
- `tokenizer.json`: 2,203,239 B, `fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab`
- `vocabulary.txt`: 459,861 B, `34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913`

**Origin of the values and choices:**
- The values come from the Hugging Face API (LFS ids) plus a hash of the small files at the pinned revisions on 2026-12-02. The copies were deleted afterwards; **no model was downloaded**.
- **Licence:** MIT (the Systran conversions and the OpenAI weights).
- **Not offered:** `.en`, `medium` and the other `large` models (§12 C3 note).
- **`whisper_large_v3_turbo` (owner amendment A2)** has its own files instead: `preprocessor_config.json` 340 B, `7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711` (128 mel bins, read by faster-whisper); `tokenizer.json` 2,710,337 B, `297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd`; `vocabulary.json` 1,068,114 B, `c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1`. The `model.bin` hash equals the Hugging Face LFS id and was re-hashed from a download on 2026-12-08; the small files were hashed from that download at the pinned revision. Licence: MIT (OpenAI weights, Mobius Labs conversion). Digest: `78205d5270f32160d139b004fa07589148ff3ee00df4267061c8f8b14a716f1d`.

**Bundle digest (correction 5).** Each bundle has a **canonical digest**:

```
digest = SHA-256( canonical JSON of
  {"name": "whisper_base", "source": "Systran/faster-whisper-base",
   "revision": "ebe41f70…",
   "files": [{"name": "config.json", "size": 2309, "sha256": "56a6…"},
             {"name": "model.bin", …}, {"name": "tokenizer.json", …}, {"name": "vocabulary.txt", …}]} )
```

- **Canonical JSON:** keys sorted, files sorted by name, no spaces, UTF-8.
- **Where it is used:**
  - it is computed from the allow-list entry;
  - it is written into the installed folder's `bundle.json`;
  - it is used in the transcription request key and stored in every transcript (`model_digest`).
- **Effect:** any file changing changes the digest.
- Single-file models get the same digest formula (one file) for reporting. Their files keep their current paths.

**Model Center safeguards (correction 6):**

| Rule | How |
|---|---|
| Only allow-listed bundles | The API takes a model **name** only. No URL, path or file name ever comes from a request. |
| Strict manifest | Each entry is a `ModelBundle(name, source, revision, files=(ModelFile(name, url, size, sha256), …), license, hosts)`. File names must match `^[A-Za-z0-9._-]{1,64}$`, contain no `/`, `\` or `..`, and be unique. URLs are built only as `https://huggingface.co/<source>/resolve/<revision>/<name>`. |
| Size limits | **Exact** size per file (a larger body aborts at once); bundle total = the sum of the sizes; **≤ 2 GiB per bundle** (A2; 1 GiB before); free space must be ≥ bundle total + 10% before starting. |
| HTTPS and hosts | The first request must be `https://huggingface.co/…`. **Redirects** (at most 4, each re-checked) may go only to `huggingface.co` or a host ending in **`.hf.co`**, matched on a label boundary (C2). There must be no user-info and no non-default port. Observed on 2026-12-02: `us.aws.cdn.hf.co`. |
| Verify everything first | Every file is downloaded into a fresh **staging folder** `models/.staging/<name>-<pid>-<random>/`, written as `<file>.part`, and renamed inside staging only after its size and SHA-256 match. `bundle.json` (the digest and file list) is written last. Any failure deletes the whole staging folder, and nothing is installed. |
| Atomic install on Windows | The target folder is **named by the digest**: `models/<name>@<digest[:16]>/`. |
| | If the target **does not exist**, the staging folder is renamed to it (`os.rename`, one same-volume NTFS directory move). |
| | If it **exists and verifies**, staging is discarded: the same digest means the same content. |
| | If it **exists but fails verification**, it is first renamed to `models/.trash/<name>-<timestamp>/`, then staging is renamed into place. |
| | If a rename fails because a file is in use (`PermissionError`), the install stops with "model folder in use; try again when no transcription is running". Staging is deleted, and the existing folder is left untouched. |
| Leftovers | `.staging` and `.trash` are cleaned at startup and after each install. A folder still in use is retried later. |
| Concurrency | One download per bundle (the existing state lock) plus a lock file `models/.locks/<name>.lock` (`msvcrt.locking`), so two processes cannot install at once. |
| `is_installed` | The digest-named folder exists, `bundle.json` holds the expected digest, and every file's size and SHA-256 match. The result is cached by (mtime, size) per file, as today. |
| Older digests | A folder of the same name with another digest is shown as "superseded" and is never used. The user can remove it in the Model Center. |
| Existing single-file models | YuNet and Silero keep their spec, path and code path **unchanged**. Regression tests check that they are still detected, downloaded and verified exactly as before. |

### 2.3 Workflow

1. **Captions tab → Transcribe.**
   - **Source:** a video or audio file used in the sequence.
   - **Language:** Automatic, or one of Whisper's 99 codes (a constant; a test checks it against faster-whisper's list when installed).
   - **Engine and model:** only installed ones can be chosen.
   - **Quality:** Standard (beam 5) or Fast (greedy).
   - **Skip non-speech:** on by default.
2. **Queue.** `POST /media/<mid>/transcribe` creates a `video.transcribe` job (heavy lane, data-only). The same request key (§5.1) returns the stored transcript or the running job.
3. **Engine call.** The worker calls `WhisperModel.transcribe(audio, …)` with these options:
   - `audio` is a **NumPy `float32` 1-D array at 16 kHz** (correction 1);
   - **`word_timestamps=True`** (explicit, since the library default is `False`);
   - `language` (`None` only for detection, §2.4), `beam_size`;
   - `vad_filter`;
   - `condition_on_previous_text=True` within a block.
4. **Real progress.** Progress is block offset + segment end over the duration. Decoding progress comes from FFmpeg's `out_time_us`. Nothing is estimated from elapsed time.
5. **Cancel.** The owner-only job cancel kills the job's FFmpeg and its child process (C1). Nothing is stored.
6. **Persist.** The transcript is written with the job's completion in one transaction. Times are in **source seconds** (3 decimals).
7. **Display.** The transcript is listed with its times. Clicking a word seeks there. Low-confidence words (p < 0.5) are underlined. **Clear transcript** cancels and deletes in one transaction (§5.1).
8. **Captions from the transcript.** §3.2.

**Stored result (`result_json`):**

```json
{"engine": "faster-whisper", "engine_versions": {"faster-whisper": "1.2.1", "ctranslate2": "4.9.0", "av": "19.0.2"},
 "model": "whisper_base", "model_digest": "<64 hex>", "compute_type": "int8",
 "beam_size": 5, "vad_filter": true, "word_timestamps": true,
 "requested_language": "auto", "language": "en", "language_probability": 0.97,
 "duration_s": 1000.4, "transcriber_version": 1, "untested_combination": false,
 "segments": [{"start": 1.30, "end": 3.92, "text": "Hello and welcome.", "avg_logprob": -0.21,
               "no_speech_prob": 0.02, "trimmed": false,
               "words": [{"start": 1.30, "end": 1.61, "word": " Hello", "p": 0.98}, …]}],
 "blocks": [{"start": 0.0, "end": 630.0, "cut_after": 614.85, "cut_method": "joint_gap", "reliable": true,
             "uncertain_words": [], "edge_dropped": []}, …],
 "stats": {"wall_s": 212.0, "rtf": 0.212, "threads": 12, "peak_rss_mb": 610, "boundary_flags": 0}}
```

**Limits:** ≤ 8 MB of JSON, ≤ 200,000 words, ≤ 2,000 characters per segment. All text is cleaned by the timeline rule.

### 2.4 Long recordings: overlapping blocks and deduplication (correction 2)

**Decode.** FFmpeg, tracked by the job, decodes to 16 kHz mono s16 PCM in the job's temporary folder: 1.92 MB per minute, 460 MB for 4 h.
- The job checks first that there is free space for twice that amount.
- The PCM is memory-mapped; each block is converted to float32 only when it is processed.

**Blocks.** The stride is S = 600 s and the overlap O = 30 s.
- Block *k* covers `[k·S, min(D, (k+1)·S + O))`, so each consecutive pair shares 30 s of audio.
- A block is at most 630 s of float32, which is 40 MB.
- Each block is transcribed independently with word timestamps, offset by its start.
- Words whose start lies outside the block's audio are discarded.
- S and O are parameters, so the tests use S = 60 s and O = 10 s to stay fast.

**Language.** Automatic detection runs **once**, on the first block that contains speech. Every block then uses that language, so one recording is never split across languages. Below a probability of 0.5, the panel suggests choosing the language.

**Merging one overlap (revision 3: every discarded word is accounted for).** Each overlap `[s₁, e₀)`, between block 0 ending at e₀ and block 1 starting at s₁, is merged at **one cut**. Block 0's words before the cut are kept; block 1's words from the cut on are kept. A single matched pair does not prove the discarded words are duplicates, so the merge does not trust any one pair. It aligns the **whole** overlap, then classifies **every** word the cut would discard.

*Step 1: the words.*
- **Overlap words:** the words of each block whose midpoint lies in `[s₁, e₀)`. W0 = block 0's overlap words and W1 = block 1's, each in time order.
- **Normalisation:** lower case, Unicode NFKC, punctuation stripped. A word that normalises to nothing (pure punctuation) stays attached to its neighbour and is never aligned on its own.
- **Inner overlap:** `[s₁ + 5 s, e₀ − 5 s]`. Outside it, one block is near its edge, where Whisper is least reliable, so the other block is **authoritative** there:
  - block 0 is authoritative in `[s₁, s₁ + 5 s)`;
  - block 1 in `(e₀ − 5 s, e₀)`.

*Step 2: one deterministic alignment of the whole overlap.*
- Word a in W0 and word b in W1 **may match** only if their normalised texts are equal **and** `|start_a − start_b| ≤ 0.5 s`. The same text more than 0.5 s apart never matches. Those words stay unmatched and are handled by step 3.
- The alignment is the monotone (order-preserving) matching chosen by dynamic programming, with this exact order of preference:
  1. the most matched pairs;
  2. then the smallest total `|Δstart|`, in whole milliseconds;
  3. then the lexicographically earliest list of pairs (i, j).

  So repeated words ("the the") and every other case with several possible alignments give **one** result, the same on every run. Each word has at most one partner.

*Step 3: candidate cuts and what each would discard.* Every candidate is evaluated the same way:
- **Gap candidates:** the centre of every **joint gap** (a span covered by no word of either block) inside the inner overlap. Block 0 keeps its words that end at or before p, and block 1 keeps its words that start at or after p.
- **Anchor candidates:** every matched pair (i, j) in the inner overlap. Block 0 keeps W0 before i; block 1 keeps j and the words after it, with block 1's timestamps. To be a candidate, a pair must have:
  - matched neighbours on **both** sides (i−1↔j−1 and i+1↔j+1), so it sits inside a run of at least three agreeing words;
  - a word that is not repeated next to itself in either block.

  **The anchor boundary (revision 4).** The cut time is p = block 1's start of word j. With timing drift inside the 0.5 s tolerance, block 0 words before i can start **at or after** p, so block 0's kept set is settled in this order:
  1. **Tentative keep:** W0 before i.
  2. **Late starts discarded:** every tentatively kept block 0 word whose start is **≥ p** is **reclassified as discarded**. It then gets its outcome from the table below like any discarded word: its partner, if it has one, lies before j and is discarded too, so the result is a **loss**; without a partner it is a **possible loss**. Either way it adds to the candidate's risk.
  3. **Clamp:** the last remaining kept block 0 word, if it ends after p, has its end set to p and is marked `clamped`. Its start is < p, so the clamped interval is valid.

  So an anchor whose cut would make any retained word's interval invalid is never silently accepted: the affected words are discarded **and** counted, and such a candidate cannot have risk 0 or be `reliable: true`.

For a candidate, every overlap word gets one outcome:

| Outcome | Meaning | Effect |
|---|---|---|
| Kept, partner discarded | The same spoken word survives once, from one block | Fine |
| Discarded, partner kept | Its copy survives | Fine |
| Kept, unmatched | Only this block heard it; it survives | Fine |
| **Discarded, unmatched, inner overlap** | Only this block heard it, and the cut would drop it | **Possible loss** |
| **Both partners kept** | The same word twice (a gap cut between two jittered copies) | **Duplicate** |
| **Both partners discarded** | The word disappears | **Loss** |
| Discarded, unmatched, outside the inner overlap | Heard only by the block that is unreliable there | Recorded in `edge_dropped`, not flagged (the authoritative block is kept) |

The candidate's **risk** is the number of possible losses + duplicates + losses. For an anchor, monotone order keeps the pairs **after** the anchor intact, so its risk is the inner-overlap unmatched words it discards **plus** every word reclassified by the late-start rule above, with its outcome.

**Output invariant (all cut kinds).** Every emitted word has `end > start`. The merge asserts this after every boundary. A violation is a bug: it fails the job with nothing stored, and it is never repaired silently. Input words with `end ≤ start` are already rejected when the child's output is validated (§2.5).

*Step 4: choosing the cut.* The candidate with the **lowest risk** wins. Ties are broken in this order:
1. a gap candidate before an anchor;
2. among gaps, the widest gap;
3. among anchors, the longest run of agreeing words around it;
4. then the candidate nearest the overlap centre;
5. then the earliest.

*Step 5: reliable or uncertain.* Each boundary records `cut_method` and `reliable`:
- **Risk 0:** `reliable: true`, with `cut_method` `"joint_gap"` or `"aligned"`. No word was silently dropped or repeated.
- **Risk > 0:** `reliable: false`, `cut_method` `"joint_gap_uncertain"` or `"aligned_uncertain"`, and `boundary_flags + 1`.
  - The boundary stores `uncertain_words`: each word at risk, with its block, text, times and outcome. An example is "block 0 heard 'really' at 10:14.20; block 1 did not".
  - The transcript text is **not** silently altered: the chosen cut stands.
  - The panel lists those words with their times and a seek link, so the user can listen and fix the caption.
  - A cue generated over that time carries an "uncertain join" warning in the caption editor.
- **No candidate at all: the midpoint fallback** (no joint gap and no qualifying anchor in the inner overlap; revision 4).
  - **Cut:** p is the overlap centre. Block 0 keeps its words whose **midpoint is < p**; block 1 keeps its words whose midpoint is **≥ p**.
  - **Clamping:** a kept block 0 word ending after p has its end set to p, and a kept block 1 word starting before p has its start set to p. Both are marked `clamped`. The intervals stay valid: a kept block 0 word starts before its midpoint, which is < p; a kept block 1 word ends after its midpoint, which is ≥ p.
  - **Classification:** the **same outcome table** as for every candidate, applied to **every** overlap word, matched pairs included. A pair whose two copies fall on opposite sides of p is a **loss** (both discarded) or a **duplicate** (both kept).
  - **Recorded:** `cut_method: "midpoint"` and `boundary_flags + 1`. `uncertain_words` lists every possible loss, loss and duplicate. It also lists every kept unmatched word, with the outcome `single_pass`, because with no qualifying candidate even kept words are unconfirmed.
  - **Always unreliable:** `reliable: false` **whatever the calculated risk**, even 0, because no qualifying cut was found.

**Panel and summary.** The panel notice and the transcript summary report each unreliable boundary with its **counts by outcome**, taken from `uncertain_words`. For example: "Uncertain join near 10:15 (no reliable cut found): 1 word may be lost, 1 may be repeated, 2 heard by only one pass". A midpoint boundary with risk 0 still says "no reliable cut found". **An uncertain boundary is never reported as reliable.** A transcript with any of them says so in its summary, with the totals.

*Step 6: final check.* After the merge, a check runs across the cut. If the last three kept words of block 0 equal the first three kept words of block 1 (normalised), the boundary is marked unreliable as a **possible repeat**, even when the risk was 0. This catches a timing drift larger than 0.5 s.

**Segments** are rebuilt from the kept words.
- A segment cut by p is split, and its text recomputed from its kept words (`trimmed: true`).
- Segments end up in time order with no overlap. The text of the whole transcript equals the concatenation of the kept words, and a test checks this.

**Other settings:**
- **Skip non-speech:** faster-whisper's `vad_filter`, using `silero_vad_v6.onnx`, which **ships inside the hash-locked wheel**, so there is no extra download. A test feeds music and noise and expects no text, or only segments the engine flags as no-speech.
- **Threads:** `cpu_threads` = the heavy lane's budget (12 of 16 here), `num_workers=1`. One job at a time, so one model is loaded at a time.
- **Time limit:**
  - **Before the benchmark:** 15 min + 2 × duration.
  - **After it:** 15 min + 3 × the measured real-time factor × duration, per model.
  - **When it passes:** a watchdog kills the child process and the job **fails** with "exceeded its time limit".

### 2.5 The transcription child process (C1: kept unchanged)

- **Process:** `studio_api/video/asr_worker.py`, started with the same interpreter and a minimal environment that includes `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`.
- **Model loading:** the model folder's path is passed to `WhisperModel`. No network, and no Hugging Face cache is used.
- **Input:** one JSON object on stdin with the PCM path, blocks, model folder and digest, language, beam, VAD and threads. The child reads blocks itself from the memory-mapped PCM and passes **arrays only** to `transcribe`. It never passes a path or file object, so faster-whisper's PyAV decoder (`decode_audio`) is never reached (§10.2 proves it).
- **Output:** one JSON line per segment, per block. The **parent** performs the block merge (§2.4) and validates every line:
  - closed keys;
  - finite numbers;
  - every word and segment has `end > start` (revision 4);
  - times inside the block and in order;
  - text limits.

  Anything else fails the job.
- **Lifecycle:** the process is registered with `procs` under the job id, so cancel, time limit and shutdown kill it. Its stderr tail goes to the job log.
- **Memory:** the parent records the child's peak memory (`GetProcessMemoryInfo` via `ctypes` on Windows), and the model's memory goes back to the OS when the job ends.
- **Crash isolation:** a native crash fails only that job.

### 2.6 CPU benchmark (`tests/perf_transcribe.py`, reported honestly)

| Measure | How |
|---|---|
| Real-time factor | `tiny`, `base` and `small`, int8, 12 threads, Standard and Fast, on the 10-minute speech fixture. `base` also on 60 minutes. |
| Child peak memory | Per model, plus 4 h with `tiny` (flatness across blocks) |
| Temporary disk | PCM size per hour |
| Word-time accuracy, WER | Against the fixture's ground truth (gates in §10.2) |
| Boundary behaviour | Number of joint-gap, alignment and midpoint cuts on the long runs |
| Environment | CPU, threads, RAM, OS build, package versions, commit |

**Use of the results:**
- They set the per-model time-limit constants and the panel's estimate ("about N min per 10 min of audio", from the measurement).
- Speed and memory are **reported as measured**. They are not gates (Q4).

### 2.7 Capability report

- **`transcription`:** available, unavailable with the reason, or untested combination, with the engine, versions and installed models.
- **`video_analysis`:** corrected to **available** (it was implemented in M4).

---

## 3. Captions (they work without transcription)

### 3.1 Reading rules and character counting

| Rule | Generated cues (§3.2) | Imported or hand-edited cues |
|---|---|---|
| ≤ 42 characters per line (the track's `max_chars_per_line`) | Enforced | Warning |
| ≤ 2 lines per cue | Enforced | Warning (hard limit stays 3 lines) |
| 1–7 s per cue | Enforced where the speech and the clip allow it | Warning (hard limit: at least 0.2 s, within the 4 h sequence; no maximum since amendment A1) |
| ≤ 17 characters per second | Enforced where the speech allows it | Warning |

Generated cues follow the rules strictly. Typed and imported cues keep the validator's hard limits, and every reading-rule breach is shown as a warning, never silently changed (C7, approved).

**Character counting (correction 5): one method, defined exactly.** A "character" in the reading rules is one **extended grapheme cluster** as defined by Unicode UAX #29.
- **Python** (cue generation, warnings, import reports): `regex` with `\X`, pinned at `regex==2026.11.15` as a **core runtime dependency** in `requirements.txt` (revision 3, §9.4).
  - Captions, cue generation from a stored transcript, import, export and the ASS writer therefore work **without** the optional ASR install: no faster-whisper, no CTranslate2, no Whisper model.
  - A test proves this from a core-only environment (§10.2).
- **TypeScript** (warnings in the editor): `Intl.Segmenter(undefined, {granularity: "grapheme"})`.
- **What counts:**
  - each cluster counts **1**, whatever its display width: a CJK ideograph, an emoji ZWJ sequence, a flag pair, a Hangul syllable built from jamo, a Devanagari conjunct with its marks, and a base letter with any number of combining marks are each 1;
  - the line break is not counted;
  - characters per second = clusters ÷ duration.
- **Cross-check:** the browser test checks that the two implementations agree on a fixed corpus covering all of the above. If the two Unicode versions ever differ on that corpus, the test fails and lists the strings.
- **Hard limits:** the validator's 500-character limit stays a **code-point** limit. It is a storage bound, not a reading rule, and is unchanged.
- **CJK:** for tracks whose language is `zh`, `ja` or `ko`, the generator offers `max_chars_per_line` preset to 16 (the schema allows 16–80). Breaks fall between clusters, never before closing punctuation.

### 3.2 Cues from a transcript (`captions.py`, pure, server-side)

**Inputs:**
- the transcript's words;
- the sequence revision and the audio track whose clips use the transcribed file;
- the target caption track;
- the rules: `max_chars_per_line`, `max_lines` = 2, `min_s` = 1, `max_s` = 7, `max_cps` = 17, `pause_s` = 0.5, each range-checked.

1. **Clip-bounded mapping (correction 5).** For each clip on the chosen track that uses the transcribed file, with source range `[in, out)` and timeline range `[start, end)`:
   - a word `[ws, we)` is **taken only if its midpoint is inside `[in, out)`**;
   - its times are then **clamped** to `[in, out)` and mapped with `start + (t − in) / speed`. A looped clip maps through its loop body (§5.3), so each pass repeats its words;
   - words of muted clips are included, because a caption shows what was said;
   - every resulting word lies inside its clip's timeline range.
2. **Grouping.** A cue never spans two clips: **a clip boundary always ends a cue**, because the source jumps there. Within a clip, a cue closes when the next word would:
   - break the 2-line limit (balanced wrapping, below);
   - pass `max_s`; or
   - follow a pause of at least `pause_s`.

   After a sentence end (`. ? ! 。 ？ ！`) the cue closes if it is ≥ `min_s`; after a comma, if it is over 60% full.
3. **Fixing timing:**
   - **Extension:** a cue that is too short or too fast is extended into the following gap, but never past its own **clip's timeline end**, never into the next cue (minus 2 frames), and never beyond `max_s`.
   - **Merging:** then it may merge with a neighbour **in the same clip** if the result fits every rule.
   - **Reporting:** anything still out of range is kept and reported, for example "cue 14: 19 cps". Nothing that was said is cut, and no cue ever extends outside its clip.
4. **Wrapping:**
   - Lines break at the space closest to the middle such that both lines fit, preferring a break after punctuation, and never inside a word or a grapheme cluster.
   - CJK breaks between clusters.
5. **Snapping** to sequence frames with `timebase` (halves round up). Snapping may move an edge by at most half a frame, and it is then clamped back inside the clip.

**Output:** `{cues, report}`. **Nothing is written.**
- The browser applies the result as one command (replace the track's cues, or only those inside a range), with confirmation if it replaces cues.
- A labelled, pinned manual checkpoint follows: "Captions from transcript" (C8, approved).

### 3.3 Caption editor

**Caption lane (pointer):**
- select a cue (Shift or Ctrl toggles);
- drag a cue's body or edges, with snapping to frames, the playhead and edges;
- neighbours clamp the drag, so cues never overlap;
- a locked track refuses every edit.

**Cue list (virtualised; up to 10,000 cues):**
- **Each row has:**
  - start and end timecode fields (↑/↓ one frame; Shift+↑/↓ one second);
  - a two-line text area with a per-line **grapheme** count and the cps;
  - its warnings;
  - Split, Merge with next, Delete.
- "Add caption at playhead".

**Commands** (`captionCommands.ts`, vitest):

| Command | Rule |
|---|---|
| `addCue(track, at, text?)` | 2 s by default, clamped to the gap; refused if the gap is under 0.2 s |
| `deleteCues(ids)` | |
| `setCueText(id, text)` | Cleaned by the timeline rule; refused if empty (use Delete) |
| `setCueTimes(id, start, end)` | Frame-snapped; at least 0.2 s, within 0 … 4 h (no maximum since amendment A1); no overlap |
| `splitCue(id, at, caret?)` | Time at the playhead, or at the middle. The text splits at the caret, or at the word boundary nearest the time-proportional position, **never inside a grapheme cluster**. Each part must be ≥ 0.2 s. |
| `mergeCues(a, b)` | Neighbours only; the merged text must stay within 500 code points and 3 lines (no length limit since amendment A1) |
| `replaceCues(track, cues, range?)` | Used by generation and import |
| `nudge(ids, delta)` | Shared with clips (§8.1) |
| `addTrack('caption')`, `setCaptionStyle(track, patch)` | At most 4 caption tracks |

Undo, redo, autosave and the 409 conflict dialog are M3's, unchanged.

**Style panel (`CaptionStyle`):**
- **Fields:** font (Inter, Noto Sans, Noto Sans SC), size, bold, text colour, outline colour and width, box with colour and opacity, position, vertical margin, characters per line.
- **Ranges:** the schema's.
- **Side margins:** fixed at 5% of the output width.

### 3.4 SRT/VTT import: a strict parser (`subtitles.py`, pure)

**Input:** the stored project subtitle file (Phase 1 checks: ≤ 2 MB, UTF-8). No path or text ever comes from the request body.

**Parsing:**
- **Lines:** UTF-8 with an optional BOM; CRLF and LF; NUL bytes rejected; ≤ 2,000 characters per line.
- **No backtracking:** a line-by-line state machine with fixed-shape timestamp patterns, so hostile input cannot cause slow regex backtracking.
- **SRT:** an optional numeric index; `HH:MM:SS,mmm --> HH:MM:SS,mmm` (`.` accepted and reported); text up to a blank line.
- **VTT:** a `WEBVTT` header is required; `NOTE`, `STYLE` and `REGION` blocks are skipped; identifiers are optional; timestamps can be `mm:ss.ttt` or `hh:mm:ss.ttt`; cue settings are ignored and reported.
- **Markup:** tags (`<i> <b> <u> <font> <c> <v> <ruby>`, inline timestamps) and SRT `{\anN}` codes are removed, leaving the plain text; this is reported. `&amp; &lt; &gt; &nbsp;` are decoded; the timeline text rule is applied.

**Limits and fixes**, each listed in the report:

| Case | Result |
|---|---|
| More than 10,000 cues | Refused |
| Hours > 99, or an end after 4 h | Refused, with the line number |
| End ≤ start | Refused, with the line number |
| Shorter than 0.2 s | Extended if there is room, otherwise dropped |
| More than 3 lines | Extra lines joined with spaces |
| Text over 500 characters | Refused, with the line number |
| Overlap | The earlier cue's end is trimmed to the next start; dropped if that leaves it under 0.2 s |

**Errors:**
- Errors name the line.
- A structural error refuses the whole import; it is never partly applied.
- ASS import is **not implemented**, and the dialog says so.

**Applying:** `POST /sequences/<sid>/captions/parse` returns `{cues, report}` without writing. The user chooses **Replace track** or **Add at offset**, and the result is applied with `replaceCues` plus a checkpoint. In Add mode, overlaps with existing cues are listed and refused.

### 3.5 SRT/VTT export

`GET /sequences/<sid>/captions/<track_id>.srt|.vtt?revision=N` exports a **saved** revision:
- **SRT:** numbered cues, `HH:MM:SS,mmm`, CRLF.
- **VTT:** a `WEBVTT` header, `HH:MM:SS.mmm`, and `& < >` escaped as entities.
- **Headers:** `attachment` with a sanitised file name, the correct type, `nosniff` and `no-store`.
- **Round trip:** export → parse gives identical cues (within 1 ms).
- **Literal `<…>`:** a cue whose text contains `<…>` is exported unchanged in SRT, which has no escaping, with a warning in the export report.

### 3.6 ASS writer and sanitising (`captions.write_ass`, pure)

- **Purpose:** this is the file M7 gives to libass. It is built and tested in M6, but burn-in stays M7.
- **Header:** `PlayResX/Y` = the output size; `WrapStyle: 2`; `ScaledBorderAndShadow: yes`.
- **Style lines** use only validated values:
  - the font from the allow-list;
  - `&H00BBGGRR` colours;
  - the box as `BorderStyle=3`;
  - `Alignment` 8, 5 or 2;
  - `MarginV`.
- **Dialogue text**, in this order:
  1. Timeline cleaning.
  2. Every `\` is followed by U+2060 (WORD JOINER), so no escape sequence can form.
  3. `{` and `}` become libass's literal-brace escapes `\{` and `\}`.
  4. Line breaks become `\N`.
  5. **Font fallback runs (C9).** Runs of characters that the style font cannot show but **Noto Sans SC** can are wrapped by the writer in `{\fnNoto Sans SC}…{\fn}`. These are the only override tags in a dialogue line, and they are generated after sanitising, from the font's cmap, never from user text.
- **Proof** (pytest, test-only FFmpeg): `{\fs200}Hi \N there {\pos(0,0)} {\fnArial}` renders literally, on one line, at the style's size and position.
  - **Negative control:** the same text unsanitised produces the large text.
  - **Fallback tags:** a cue mixing Latin and 中文 shows both, and libass's `fontselect` log names the bundled Inter and Noto Sans SC files.
  - **Fallback if unsupported:** if libass lacks the brace escapes, the test fails, and the recorded fallback shows braces as U+FF5B and U+FF5D.

---

## 4. Caption typography and fonts (D3 + C9)

### 4.1 Bundled files

| Family | Version | Files | Scripts covered (from each file's cmap at implementation) | Licence |
|---|---|---|---|---|
| **Inter** | 4.1 (`rsms/inter` release `v4.1`, 2024-11-16) | `Inter-Regular.ttf`, `Inter-Bold.ttf` (static) | Latin including Vietnamese, Greek, Cyrillic | SIL OFL 1.1 |
| **Noto Sans** | 2.015 (`notofonts/latin-greek-cyrillic` release `NotoSans-v2.015`, 2024-11-20) | `NotoSans-Regular.ttf`, `NotoSans-Bold.ttf` (static, unhinted) | Latin including Vietnamese, Greek, Cyrillic | SIL OFL 1.1 |
| **Noto Sans SC** (C9, approved for **Simplified Chinese only**) | `notofonts/noto-cjk` release `Sans2.004`, the region subset `Sans/SubsetOTF/SC/` at the release's pinned commit | `NotoSansSC-Regular.otf`, `NotoSansSC-Bold.otf` | Simplified Chinese | SIL OFL 1.1 |

**Where the files live:**
- In **`video_editor/assets/fonts/`**, with each family's `OFL.txt` unchanged, a `FONTS.md` notice (family, version, copyright, licence, Reserved Font Names kept), and `fonts.json`.
- `fonts.json` records, for each file: family name (from the font's `name` table), weight, version, source URL, size, SHA-256, and a coverage summary generated by `fonts.py`.
- **Static** files are used: libass takes the default instance of a variable font, so bold would not match.
- **Sizes:** Inter plus Noto Sans come to about 2 MB. The two Noto Sans SC subsets are much larger (several MB each). The exact sizes and hashes are recorded when the files are added in S2.

**The same folder** is served to the browser and given to libass as `fontsdir`. No other font is loaded or downloaded, and no system font is used on purpose.

**What C9 does and does not provide (stated in the UI and the report):**
- **Supported:** Simplified Chinese captions.
- **Japanese, Traditional Chinese (Taiwan and Hong Kong) and Korean:**
  - They are **not** claimed as supported.
  - Characters the SC file happens to contain are drawn with **Simplified Chinese glyph shapes**, which can be wrong for those regions.
  - Characters it does not contain (expected for most Hangul) show as boxes.
- **How this is flagged:**
  - **Track language:** when a caption track's language is `ja`, `ko`, `zh-TW`, `zh-HK` or `zh-Hant`, the track shows "Regional glyph forms: only the Simplified Chinese font is bundled".
  - **Cue warnings:** cues with kana or Hangul get the same warning, plus the box warning for anything not covered.
- **Font menu label:** "Noto Sans SC (Simplified Chinese)".

### 4.2 Validation, coverage and fallback (`fonts.py`)

**At startup:**
- every manifest file must exist with its SHA-256;
- `FONTS` must equal the manifest's families (`("Inter", "Noto Sans", "Noto Sans SC")`).

If either fails, captions report **Unavailable**; editing and export still work.

**Coverage.** A pure `cmap` reader (formats 4 and 12) builds each file's code-point set.
- **Fallback order** per character: the style's font, then **Noto Sans SC**, then **not covered**.
- **The same chain everywhere:** the ASS writer (§3.6, writer-generated `\fn` runs) and the browser (`font-family: "<style font>", "Noto Sans SC"`) follow the same chain.
- **Characters covered by neither** produce a cue warning, "shown as boxes or as a system font: …". The browser or libass may substitute a system font for those characters; the warning says the result is not guaranteed.

**Limits:** the schema's: size 12–200, outline 0–12, regular or bold. No italic.

### 4.3 Browser preview

- **Serving:**
  - `GET /api/v2/video/fonts` returns the manifest;
  - files are served at `GET /studio-assets/fonts/<file>`: manifest names only, `font/ttf` or `font/otf`, `immutable` caching, `nosniff`, no login (public OFL files);
  - `@font-face` rules are generated from the manifest, and the overlay waits for `document.fonts.load()` of each face.
- **Load failure:** a face that fails to load shows "Caption font did not load: preview uses a fallback".
- **Size match:** the overlay's **`ASS_TO_CSS`** size ratio is measured per family, from libass cap height against browser cap height at 1080p. It is checked in the browser within **±3%** for each of the three families (a Q4 gate).
- **Honest label:** "Caption preview: final rendering (M7) uses the same font files".

---

## 5. Data, jobs and API

### 5.1 Jobs

| Type | Lane | Output | Deduplication | Re-checks (at start, and in `on_commit` under the write lock) |
|---|---|---|---|---|
| `video.transcribe` | heavy | data → `transcripts` | **Request key** = SHA-256 of the canonical JSON of `{media_id, engine, engine_versions, model, model_digest, requested_language, beam_size, vad_filter, word_timestamps: true, block_stride_s, block_overlap_s, TRANSCRIBER_VERSION}`. Same key → the stored transcript or the active job; a different key → a new job. Created atomically. | Owner; media live and not purged; **cancel flag**; bundle digest still verified |
| `video.extract_audio` | heavy | media: a `generated` audio file in the same project | One active job per source | Owner, project, not purged; output validated by Phase 1 `validate_audio` |

**Clear transcript** (`DELETE /media/<mid>/transcript`) uses the M5 analysis-clear pattern:
- in **one `BEGIN IMMEDIATE` transaction**, it calls `cancel_in_tx` on every active transcription job of the file and deletes all of its `transcripts` rows;
- the job's `on_commit` re-checks `cancel_requested` under the same write lock.

So whichever comes first, a cleared transcript can never be written back. Tested in both orders (§10.2).

**Extract audio:**
- **Codec copy:** the first audio stream is copied without re-encoding for AAC (→ `.m4a`), MP3, Opus and FLAC.
- **Re-encode:** anything else is encoded to FLAC (C10, approved).
- **The original:** opened read-only; its SHA-256 is compared before and after.
- **New file:** prepared like any upload.

**Recovery** follows the Phase 1 rules (interrupted, verified on disk, tmp sweep).

### 5.2 Database: migration `0006_transcripts.sql` (additive; C4, approved)

```sql
ALTER TABLE transcripts ADD COLUMN request_key TEXT;
ALTER TABLE transcripts ADD COLUMN params_json TEXT;
ALTER TABLE transcripts ADD COLUMN transcriber_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE transcripts ADD COLUMN model_digest TEXT;
CREATE UNIQUE INDEX ux_transcripts_request ON transcripts(owner_user_id, media_id, request_key);
```

**Why:**
- The request identity and the bundle digest must be queryable and unique.
- The table is empty today.
- `media_delete.py` also deletes `transcripts` on purge and on project delete (tested).

There are no other table changes.

### 5.3 The looped audio item: complete lifecycle (C5, approved in principle; correction 3)

**Fields** (audio items only, optional):

```json
"loop": {"length_us": 180000000, "phase_us": 2500000}
```

**Definitions,** all in **integer samples** at the sequence rate `R` (48,000), using the existing audio grid: `n(t) = frame_of(t_us, R, 1)` with halves rounding up, and `t(n) = time_of(n, R, 1)`.

| Symbol | Meaning |
|---|---|
| `B = n(out_us) − n(in_us)` | The **loop body**: the source range `[in, out)`, in samples |
| `L = n(length_us)` | The item's **total length on the timeline** |
| `φ = n(phase_us)` | The **phase**: where in the body playback begins |
| `S = n(start_us)` | The item's start on the timeline |
| Output sample at timeline sample `S + k`, for `0 ≤ k < L` | `source_sample( n(in_us) + ((φ + k) mod B) )` |

This is the reviewer's `source(t) = in + ((phase + t − start) mod body)`, stated exactly on the sample grid.

**Validation** (`timeline.py`; mirrored in `commands.ts`):

| Rule | Value |
|---|---|
| Allowed on | Audio items with `speed == 1` and `link == null`, any role (the UI offers it on music) |
| Body `B` | 1 s ≤ B ≤ 10 min. Inside the source: the existing `out_us ≤ duration + 1 frame`. A tail beyond the real end is padded with silence (§6.5), never read past. |
| Phase `φ` | `0 ≤ φ < B` |
| Length `L` | 1 video frame ≤ L ≤ 4 h. **L may be less than B − φ**: the item then plays one partial pass, a valid state reached by trimming. |
| Timeline extent | `[start, start + t(L))`. This extent replaces `item_length_us` for looped items in the overlap check, the sequence end and duration (max end), the 4 h limit, ripple and snapping. |
| Fades | `fade_in + fade_out ≤ t(L)`, applied once over the whole item, not per pass |
| `transition_in` | Not allowed on a looped item (M7 crossfades; refused with a reason) |
| Normalising | `length_us`, `phase_us`, `in_us`, `out_us` and `start_us` are snapped to the sample grid (the existing audio rule) |
| **Memory budget** | `aloop` buffers each body in memory as 48 kHz float. For each looped item, cost = `B × channels × 4` bytes, using the media facts' channel count, or 2 if unknown. **Total across all looped items in a sequence ≤ 512 MiB** (about 23 min of stereo loop bodies). Above that, the save is refused: "looped music uses too much memory (612 MiB of 512 MiB): shorten a loop body". The graph builder checks the same total. |

**Every edit reduces to one pure helper,** shared by TS and Python (`loopPiece` / `loop_piece`, with shared fixtures):

```
loop_piece(item, a, b)  →  the part of the item covering timeline samples [a, b), S ≤ a < b ≤ S+L:
    start = a,  L' = b − a,  φ' = (φ + (a − S)) mod B,  in/out unchanged
```

| Edit | Result |
|---|---|
| **Move** | `start` changes; φ is unchanged (the content moves with the item) |
| **Trim end** by d (±) | `L' = L + d` (≥ 1 frame). Extending simply plays more passes. |
| **Trim start** by d (±; extending to the left is allowed down to `start ≥ 0`) | `start' = S + d`, `L' = L − d`, `φ' = (φ + d) mod B`, using a non-negative `mod` for negative d |
| **Split** at timeline sample p (S < p < S + L) | Left = `loop_piece(item, S, p)`, keeping fade in; right = `loop_piece(item, p, S+L)` with a new id, keeping fade out (the existing split rule for fades) |
| **Lift delete** of a range [a, b) inside the item | `loop_piece(S, a)` and `loop_piece(b, S+L)`, the second unmoved |
| **Ripple delete** of [a, b) | As lift, then the right piece's `start` = a. φ comes from `loop_piece`, so the audio after the cut continues exactly where it would have been at b. |
| **CutPlan** `remove_range` (when the music track is in `ripple_tracks`), `split_at`, `keep_only_ranges` | The M5 applier maps every kept piece through its base-coordinate mapping `m`. Each piece is a `loop_piece` of its kept range, shifted by `m`. A fixture covers a looped music item cut by two ranges with phase ≠ 0. |
| **Remove loop** | Allowed only when `L ≤ B − φ`; the item becomes a plain item with `in' = in + φ`, `out' = in' + L` (identical audio). Otherwise the button explains it would change the sound. |
| **Loop to fill** | `L` = the end of the picture (the last video item's end), or the sequence end, minus `start`. "Plays 4.6 times". |
| **Sample-grid alignment** | All derived values are integers in samples. Edit points from the video frame grid (e.g. a split at the playhead) are converted with `n(t)` once, before `loop_piece`, so no rounding accumulates. |
| **Waveform** | `loopSegments(item, a, b)` → `[(timeline_start, timeline_end, source_start)]`, one entry per pass inside the visible range. The clip draws each pass from the existing M2 peaks (100/s), with a thin marker at each pass boundary. |
| **Quick Preview** | §6.6: the same `loopSegments` schedule, two audio elements per looped clip swapped at each wrap (the M5 two-player approach), so the next pass is pre-seeked and paused before the seam. The seam timing is measured and reported. |
| **Ducking and captions** | Speech ranges and transcript words inside the body repeat on every pass, through `loopSegments` (§3.2, §6.3) |

The schema number stays **1**: older documents are unchanged and valid.

### 5.4 API (all under `/api/v2`; login, CSRF, same Origin, owner and project checks; 404 for anything not the caller's)

| Method and path | Request → response |
|---|---|
| `GET /video/transcription` | → `{engines: [{id, installed, versions, tested_combination, reason}], models: [{name, engine, installed, size_bytes, digest, licence, superseded: [...]}], languages, status, reason}` |
| `POST /media/<mid>/transcribe` | `{engine, model, language: "auto"\|code, quality: "standard"\|"fast", vad_filter}` → **202** `{job}`; **200** `{transcript}` (same key); **422** `engine_unavailable` / `model_not_installed` / `untested_combination` / `no_audio`; **429** |
| `GET /media/<mid>/transcript` | → the latest transcript (or `null`), plus `{job}` with `cancel_requested` |
| `DELETE /media/<mid>/transcript` | → `{cleared, cancelled_jobs}` (§5.1) |
| `POST /sequences/<sid>/captions/from-transcript` | `{base_revision, audio_track_id, caption_track_id, media_id, rules, range?}` → `{cues, report}`. No write. **409** if the revision is stale; **422** for a wrong track kind or no transcript. |
| `POST /sequences/<sid>/captions/parse` | `{media_id}` (a subtitle file in the project) → `{cues, report}` or **422** `{line, reason}`. No write. |
| `GET /sequences/<sid>/captions/<track_id>.srt` · `.vtt` | `?revision=N` |
| `GET /sequences/<sid>/duck-envelope` | `?revision=N` → `{status: "ready"\|"needs_analysis", kind: "speech"\|"sound", missing: [media ids], tracks: {track_id: {breakpoints, steps}}}`. Used by the tests and by M7. |
| `POST /media/<mid>/extract-audio` | `{}` → **202** `{job}`, or the existing job; **422** `no_audio` |
| `GET /video/fonts` · `GET /studio-assets/fonts/<file>` | §4.3 |
| existing job cancel, timeline save, Model Center routes | Unchanged in behaviour; Model Center now lists bundles |

All bodies are closed schemas: unknown fields are rejected, every number is typed and ranged, and booleans are not accepted as integers. Every `media_id` must be the caller's, live, and in the sequence's project.

---

## 6. Audio editing and mixing

### 6.1 Controls

| Control | Stored in | Quick Preview (M6) | Final output |
|---|---|---|---|
| Clip gain, mute | item | **Heard** (exists) | M7 |
| Clip fades | item | **Heard**: linear amplitude ramps | M7, `afade curve=tri` (the same shape) |
| Clip denoise | item `effects` | **Not heard**: "heard in Rendered preview (M7)" | M7 |
| Loop to fill | item `loop` (§5.3) | **Heard**, two elements swapped at each wrap; seam measured | M7, `aloop` (§6.5) |
| Track gain, mute, solo; role | track | **Heard** (exists) | M7 |
| **Analysis-based ducking** | track `duck` | **Heard**: the same envelope steps (§6.3) | M7, the same steps |
| Master gain | `master.gain_db` | **Heard** (master `GainNode`) | M7 |
| Loudness target, limiter | `master` | **Not heard** | M7, two-pass `loudnorm`, `alimiter` |
| Extract audio | new media | — | **Complete in M6** |
| Meters | — | Live, per track and master | — |

- **Fully functional in M6:** every setting can be edited, saved, undone and validated; extract audio; what Quick Preview plays (above); and the audio graph proven by FFmpeg in tests.
- **Needs M7 to be heard:** denoise, loudness, the limiter, and any exported mix. Each control says so, and the report marks them **Partial (settings saved and tested; audible from M7)**.

### 6.2 Mixer UI (`AudioMixer.tsx`)

- **Track strips:** name and role; fader −60…+12 dB; mute and solo; meter.
- **Ducking:** the section is titled **"Lower under dialogue (analysis-based)"** and holds under-role, amount 0–40 dB, attack 1–2000 ms, release 10–5000 ms, and its status ("Ready: follows analysed speech" / "Follows analysed sound (no speech model)" / "Off: 2 dialogue files not analysed [Analyse]").
- **Master:** gain −30…+12; loudness target; limiter; meter.
- **Source tools:** Extract audio, Loop to fill.
- **Accessibility:** faders are labelled ranges with `aria-valuetext`; meters are `role="meter"` with text values, updated at most 4 times a second.

### 6.3 Ducking: analysis-based, not a live compressor (C6, approved; correction 4)

**Terminology.** The UI, the report and `SECURITY.md` say **"analysis-based ducking: the music is lowered where the M4 analysis found speech in audible dialogue"**. It is never called a sidechain compressor.

**Envelope inputs,** for a track T with `duck = {under: role, amount_db, attack_ms, release_ms}`:

1. **Candidate clips:** every audio item on every **other** track whose role equals `under`.
2. **Effective audibility,** the same as what the mix plays. It is computed from the timeline alone, **before any analysis is read**:
   - A clip counts only where it would be **heard**: the clip is not muted, its track is not muted, and, **if any track is soloed, its track is soloed**. So soloing the music alone stops the ducking, because no dialogue is heard; the panel says so.
   - **Gain and fades:** a clip is audible at time t only where **clip gain + track gain + fade gain (dB) > −60 dB**, using the same linear fade as `gainAt`. A clip at −60 dB is silent, and so are the first and last 0.1% of a fade.
   - The result is each clip's **audible span** on the timeline: `[start, start + L)` (with `loopSegments` for a loop), minus its silent parts.
   - T's own mute or solo does not change the envelope, only whether T is heard.
3. **Relevant clips (revision 3).** The **target range** of T is the union of T's own items on the timeline, `[start, start + L)` each. A candidate clip is **relevant to T** only if its audible span **overlaps T's target range**. Only relevant clips can change T's envelope, so only they are checked in steps 5–7. A clip is **not relevant**, and never blocks ducking, if it is:
   - muted, or on a muted track;
   - on a track excluded by effective solo;
   - silent throughout (at or below −60 dB);
   - audible only where T has no item.
4. **Speech ranges:**
   - Each relevant clip's **current-version** M4 analysis gives ranges in source seconds.
   - The ranges are **clipped to `[in, out)`** and mapped to the timeline with `start + (s − in) / speed` (through `loopSegments` for a looped dialogue clip).
   - They are then intersected with that clip's audible set from step 2.
5. **Kind.** If **every relevant** clip's analysis has Silero speech ranges, **speech** ranges are used. Otherwise the energy-based **sound** ranges are used **for all of them** (never mixed), and the panel says "follows sound, not speech" (the D2 rule).
6. **Missing analysis.** If **any relevant** clip's file lacks a current-version analysis, the envelope's status is **`needs_analysis`**, listing those files, and **no ducking is applied anywhere** in the sequence. There is no partial envelope, not even for other tracks or for the analysed clips.
   - Quick Preview plays without ducking, with a visible "Ducking off: 2 dialogue files not analysed [Analyse]".
   - M7 will refuse to render with 409 `needs_analysis` unless ducking is switched off.
   - Files that are only candidates (not relevant) are **not** listed and do not block. The panel can still show them as "not analysed (not heard under the music now)", for information only.
7. **Recomputed on every edit.** Relevance depends on the timeline, so unmuting a clip, changing a solo or moving a clip under the music can turn a `ready` envelope into `needs_analysis`, and the reverse. Both implementations recompute it from the same document, and the shared fixtures cover each transition.

**The envelope:**
- **Union:** the union of all relevant clips' audible speech ranges on the timeline. Gaps shorter than 300 ms are merged, so the music does not pump between words.
- **Shape:** the gain is 0 dB outside, and −`amount_db` inside each merged range. Linear ramps in dB run over `attack_ms` before each range and `release_ms` after it. Where ramps of neighbouring ranges overlap, the **lower** gain wins.
- **Grid:** breakpoints are integers in µs on the audio sample grid.
- **Steps:** both players apply the envelope as **steps**: `envelopeSteps(breakpoints)` gives a value every 10 ms on the ramps (on the sample grid) and the held values between ramps, with dB rounded to 0.01.

**One result everywhere:**
- `duck_envelope()` (Python) and `duckEnvelope()` (TS) are pure, and must produce **identical breakpoints and steps** on the shared fixtures in `tests/fixtures/duck/`.
- `GET /sequences/<sid>/duck-envelope` returns the Python result for a saved revision. The browser test compares it with the TS result for the same document.
- Quick Preview uses `setValueAtTime` at the step times. The M6 graph test (and M7) applies the same steps with an `asendcmd` script of `volume` commands, written by the server and containing numbers only.

**What follows from this design:** ducking follows the analysed speech, not the live signal. It needs no re-analysis unless a source file changes, and source files never change.

### 6.4 Denoise

- **`afftdn`:** `nr = strength` (dB).
- **`anlmdn`:** `s = 1 + (strength − 1) × 0.3`, clamped to 1–10. The legacy setting (`s=7:p=0.002:r=0.002:m=15`) is the default at strength 21.
- **Where it runs:** per clip, before gain and fades.

### 6.5 The audio graph builder (`audiograph.py`, pure; run only by tests in M6)

**Interface:** `build(timeline, media_facts, range, envelopes) → {inputs, filter_script, sendcmd_scripts, notes}`. Numbers are formatted by the builder, names come from allow-lists, and **no user text enters the graph**.

**Per clip:**
1. **Seek:** a coarse input seek to `max(0, in − 2 s)`; then `aresample=48000`, stereo.
2. **Exact start:** `atrim=start_sample=<n(in) − n(seek)>:end_sample=<… + B>` (sample-exact), then `asetpts=N/SR/TB`.
3. **Looped items only:**
   - `apad=whole_len=B`, so the body is **exactly B samples** even when the source ends up to one frame early; the tail is silence;
   - `aloop=loop=-1:size=B:start=0`: the input is exactly the body, so `start=0` and `size=B` make the stream `body, body, body, …`;
   - `atrim=start_sample=φ:end_sample=φ+L`, then `asetpts=N/SR/TB`;
   - output sample k is therefore `body[(φ + k) mod B]`, the §5.3 formula.
4. **Every clip:** denoise, `volume` (gain), `afade` in and out (`curve=tri`), and `adelay` to the start (samples).

**Per track:** `amix=inputs=N:normalize=0`, track `volume`; mute and solo resolved at build time; the ducking `volume` controlled by `asendcmd` with the envelope steps.

**Master:** the sum, master `volume`, then loudness and limiter as specified for M7.

**Memory:** the builder sums every looped body's `aloop` buffer (`B × channels × 4` bytes) and refuses a graph over **512 MiB**, matching the validator.

**Scope:** M6 runs this graph only from pytest on generated signals (§10.3). M7 calls it from the render job. It is not wired to any route in M6.

### 6.6 What Quick Preview can and cannot represent (stated in the panel and the report)

| Plays accurately | Plays approximately | Does not play (M7) |
|---|---|---|
| Clip and track gain, mute, solo; linear fades; master gain; analysis-based ducking (the same steps as the graph); caption overlay with the same fonts | Looped music: two elements swapped at each wrap, with the seam timing measured and reported; caption metrics (`ASS_TO_CSS` ±3%) | Denoise; loudness target; limiter; transitions, looks, transforms; burned-in captions; any exported file |

---

## 7. Commands, undo and conflicts

### 7.1 New pure commands (TS, vitest; the Python validator agrees on shared fixtures)

`nudge`, `boxSelect` (geometry), `moveTrack`, `renameTrack`, `setTrackRole`, `setTrackDuck`, `setMaster`, `setItemLoop`, `removeLoop`, `loopToFill`, `setItemDenoise`, `setItemTimes`, and the caption commands (§3.3).

**Changed for loops:** `trimClip`, `splitAt`, `liftDelete`, `rippleDelete`, `moveClips` and the CutPlan applier (Python) gain the `loop_piece` rules (§5.3).

Every command:
- refuses on locked tracks;
- keeps linked partners together;
- returns a document that passes `validate_timeline`.

### 7.2 Undo, revisions and conflicts

- **Undo and redo:** the M3 stack (200 steps). Consecutive nudges of the same selection within 1 s form one undo step.
- **Revisions:** autosave, Ctrl+S checkpoints, the 409 dialog and Restore are unchanged.
- **Generate and import:** one command plus a labelled pinned checkpoint (C8).
- **Not timeline edits:** transcripts, extracted audio, fonts and models. Undo never removes them; they are removed with their own Clear or Remove actions.

---

## 8. Keyboard, track management and accessibility (approved additions)

### 8.1 Keys

| Keys | Action | Notes |
|---|---|---|
| Space | Play / pause | Existing |
| **L / K / J** | Forward (L again: 2×, 4×) / pause / backward (J again: 2×, 4×) | Backward is **stepped**: a frame is seeked about every 40 ms, without sound, and the UI says so. K+J and K+L (with K held) step one frame. |
| **← / →** | One frame | Anywhere, except in text, number and slider fields, which keep their own arrows |
| **Shift+← / →** | One second | |
| Home / End | Start / end | Now anywhere |
| **, / .** | Nudge the selected clips or cues one frame | Shared `nudge`. Locked or colliding moves are refused atomically, with a message. |
| **Shift+, / Shift+.** (`<` `>`) | Nudge one second | Matched by `e.key`, so it works on non-US layouts |
| **= (+) / −** (also on the number pad) | Zoom around the playhead | **Ctrl+= / Ctrl+− / Ctrl+0 stay with the browser** |
| **Shift+drag** on an empty lane | Box selection; Ctrl+Shift+drag adds | §8.2 |
| **Ctrl+A** | Select every clip and cue | Only when focus is in the timeline, the cue list or the page body |
| **Ctrl+← / →**, **Ctrl+↑ / ↓** (in the timeline) | Move focus between clips on a track, and between tracks | Roving focus |
| **Enter** | Toggle the selection of the focused clip or cue | |
| **?** | Keyboard help | |
| S, Delete / Backspace, Shift+Delete, Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z, Ctrl+S, Escape | Unchanged | |

**Avoided:**
- Alt+← / → (browser Back and Forward);
- Alt alone (it opens the browser menu; Alt+drag on a clip is kept);
- Ctrl+± and Ctrl+0 (page zoom), Ctrl+L, Ctrl+T, Ctrl+W, F5, F11.

No key acts while the user is typing, or while a dialog is open. A test checks the key map for duplicates and reserved combinations.

### 8.2 Box selection and the M5 playhead interaction

| Gesture on an empty lane | Result |
|---|---|
| Press and drag | **Moves the playhead** (M5, unchanged) |
| **Shift**+press and drag | **Box selection** of every clip and cue the rectangle touches; Ctrl+Shift adds |
| Shift+click (moving < 3 px) | Nothing |
| Plain click | Deselects on release (M5, unchanged) |

- **Clips** keep their M3 and M5 behaviour.
- **Bin drops** are untouched: no overlay element is added; the rectangle comes from the lane's own pointer handlers with pointer capture.
- **During the drag:** the view auto-scrolls, and Escape cancels.
- **Tests:** `boxSelect` is pure geometry over times (so items outside the virtualised view are included). The M5 playhead e2e checks run again unchanged.

### 8.3 Track management (`TrackInspector.tsx`)

- **Fields:** name (1–60), kind, role (audio), gain, mute, solo, lock, hide, ducking, caption language and style, add or remove (when the track is empty), **Move up / Move down**.
- **Reordering** happens within a track's kind. For video, the order is the stacking order, and the inspector says so.
- **Locked tracks:** **reordering is refused; renaming is allowed.**
- **Edits:** each change is one undoable command.

### 8.4 Accessibility build

| Area | Implementation |
|---|---|
| Names | Every icon button has an `aria-label`. Clips and cues have full names ("Clip interview.mp4 on Video 1, 0:12.03 to 0:19.10, linked, selected") with `aria-pressed`. Track headers are `role="group"`. The cue list has labelled fields. |
| Focus | Roving `tabindex` per track (Ctrl+arrows). The `:focus-visible` ring has ≥ 3:1 contrast in both themes and is **not clipped** by clip isolation or overflow. Dialogs trap focus and return it on close. |
| Keyboard equivalents | Add to timeline (exists); **start, in and out fields** in the Clip inspector; cue time fields; track Move up/down; faders; Ctrl+A and Enter as the keyboard alternative to box selection |
| Announcements | A polite live region for the save state, job progress at 10% steps, nudges, the selection count and the playhead after keyboard steps (debounced). Refusals and errors are announced assertively. |
| Roles and states | `slider`, `meter`, `tablist`/`tab` with `aria-selected`, `separator`, `aria-pressed` |
| Contrast and motion | Text ≥ 4.5:1 and UI ≥ 3:1; `prefers-reduced-motion` respected |

**M8 keeps its gates.** M6 builds and tests the keyboard-only workflow and the automated accessibility scan (§10.5). **M8 repeats both as final release gates**, as approved in `PHASE3_PLAN.md` §10: the keyboard-only edit, and the automated scan over the whole integrated flow.

---

## 9. Dependencies and licensing (correction 1)

**Nothing has been installed and no dependency file was changed.** The lock below was produced on 2026-12-02 with **dry runs only**:

```
pip install --dry-run --ignore-installed --only-binary=:all: \
    -c <pip freeze of this venv> --report <json> \
    faster-whisper==1.2.1 av==19.0.2 tokenizers==0.23.3 hf-xet==1.8.0 fsspec==2026.9.0 \
    ctranslate2==4.9.0 huggingface_hub==2.4.0 PyYAML==6.0.3 filelock==4.2.11
```

`--ignore-installed` makes the resolver list the **complete** closure, including packages that are already installed. The `-c` constraint holds every already-installed package at its current version.

**Release age:** a package must have been released at least 14 days before 2026-12-02. That is why ctranslate2 is 4.9.0 and not 4.9.1, huggingface_hub 2.4.0 and not 2.5.0, PyYAML 6.0.3, filelock 4.2.11 and regex 2026.11.15: those are the latest releases older than 14 days.

### 9.1 The hash lock: `requirements-asr.lock.txt` (to be created in S4)

**What the file is:**
- **It does not include `requirements.txt`.** It is a complete, standalone list, which is what makes `--require-hashes` work (revision 1's `-r requirements.txt` could not).
- **Every line** is `name==version` followed by `--hash=sha256:…` for the exact wheel: `win_amd64`/`cp312`, `abi3`, or pure Python.
- **Platform:** this machine's platform (Windows x64, Python 3.12). Other platforms are not locked, and ASR there is **Untested**.

**Install:**

```
pip install --require-hashes --only-binary=:all: --no-deps -r requirements-asr.lock.txt
pip check
```

- `--no-deps` stops pip from fetching anything **not** in the file. The file is the full closure, so nothing is missing, and `pip check` proves it.
- Packages already installed at the locked version are skipped by pip, and pip does not re-hash files already on disk. The hash guarantee covers **every file this command downloads**, which is all 10 new packages. The report states this limit.

**Lock contents** (25 packages; ★ = new to this venv, the rest are already installed at exactly this version):

```
anyio==4.16.0             --hash=sha256:c66ae634e0b8228396b801741beb3294326d4b6102f7bba4041c0dfb58c29026
av==19.0.2              ★ --hash=sha256:3ce5a1d7b916d13c16ac58f1756f0fee4af2d53f02bc1403e18550b50d375a22
click==8.5.1              --hash=sha256:8bb5376d2006950386f8c6427613334a2acadc5f559cb80e638d00b4df957e37
colorama==0.4.6           --hash=sha256:4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6
ctranslate2==4.9.0      ★ --hash=sha256:ee930e984679ad16c5fb7bc8da2eaca8c269f86d02cb9eeec087baa1837b5bd2
faster-whisper==1.2.1   ★ --hash=sha256:79a66ad50688c0b794dd501dc340a736992a6342f7f95e5811be60b5224a26a7
filelock==4.2.11        ★ --hash=sha256:020e229e4bb9d410fc799c07ddf45fa217cba970278f40b30751d94f309b69e2
flatbuffers==25.12.19     --hash=sha256:7634f50c427838bb021c2d66a3d1168e9d199b0607e6329399f04846d42e20b4
fsspec==2026.9.0        ★ --hash=sha256:8dd6e646e99ea382bd85f97a45e6b526a442d79423a7dc673f1e2756d05fcb5f
h11==0.16.0               --hash=sha256:63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86
hf-xet==1.8.0           ★ --hash=sha256:92188598dedc1e1f5609bd718d4db8687a6c89915553912571e2f587892eecec
httpcore2==2.17.0         --hash=sha256:72e3674317e5d6bdfc4ca5ea52e4b05302b0b185f95eecfb7dd9399230c51a6f
httpx2==2.17.0            --hash=sha256:4345a932391496a082b65929f72260dbc9ce5cd2d21bcb28d00f0569935a6eb1
huggingface_hub==2.4.0  ★ --hash=sha256:42ecfd93ede47bdd333daebbf66a32d7bfe2e18752754fe4d2d4f98a0179d801
idna==3.20                --hash=sha256:ab7ae7122974553370f0bdb919e1a960b2cd1bc1ef0276416d896db81c14582c
numpy==2.5.5              --hash=sha256:919eb420662b0b4ba34889df503f3d5329775b0c1d5f7e5f5af4fba8315b1e30
onnxruntime==1.32.0       --hash=sha256:efe7456952c243a05a53d5b8732953625144642c2f3989094277f6217f0c0c40
packaging==26.4           --hash=sha256:81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2
protobuf==7.36.2          --hash=sha256:a300819d441e078a5608c0d3c709796bb548136058fda017ae51d425b44fd353
PyYAML==6.0.3           ★ --hash=sha256:5fcd34e47f6e0b794d17de1b4ff496c00986e1c83f7ab2fb8fcfe9616ff7477b
regex==2026.11.15       ★ --hash=sha256:3b896ba13443de0048e7adc18632ea04a163641a77e977a010cc178f45b2352c
tokenizers==0.23.3      ★ --hash=sha256:1f0823bb00c5fdc98e487354d54dd55a03848d61a1a0bf29a68c77f24f3b26c3
tqdm==4.70.1              --hash=sha256:c293e525e6fef9c20e8728fd4612df02a0aa31bb5fe91ecd93e123b1b7bffa73
truststore==0.10.5        --hash=sha256:9aaaedaefaf06d8b206278cf8b5012bc897f485a874503501e12d776df78951c
typing_extensions==4.16.0 --hash=sha256:481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8
```

(The ★ and the column alignment are for reading only. The committed file will use pip's exact syntax.)

**Keeping it reproducible:**
- `tools/lock_asr.py` (S4) re-runs the dry run above, applies the 14-day rule, and writes the file.
- `tests/test_asr_lock.py` checks:
  - every line has a hash;
  - there are no `-r`, `-e` or URL lines;
  - every package also pinned in `requirements.txt` (numpy, onnxruntime) has the **same** version in both files;
  - the set equals the resolver's closure, through a recorded report kept in `tests/fixtures/asr_lock_report.json`.
- **Upgrades:** an upgrade is an explicit regeneration, never a drift.
- **`regex` in this lock:** it stays listed, because the lock is a standalone closure. Since revision 3 it is also a core pin (§9.4), so `test_asr_lock.py` checks it like numpy and onnxruntime: the **same version** in both files. It is already installed by the time S4 runs, so the ASR install skips it. (Revision 2's separate `requirements-dev.txt` line is dropped: `requirements-dev.txt` starts with `-r requirements.txt` and inherits it.)

### 9.2 The tested combination and the PyAV question

- **Exact versions.** The **tested** combination is faster-whisper 1.2.1, CTranslate2 4.9.0, PyAV 19.0.2, tokenizers 0.23.3, onnxruntime 1.32.0 and numpy 2.5.5, exactly as locked. `available()` enforces these versions (§2.1).
- **Why PyAV is installed anyway:** faster-whisper 1.2.1 `import av` at load time (`faster_whisper/audio.py`), so PyAV must be installed and importable.
- **Why PyAV is never used:** its `transcribe()` calls `decode_audio()`, the PyAV path, **only when the audio is not a NumPy array** (`if not isinstance(audio, np.ndarray)`, read from the v1.2.1 source on 2026-12-02). We always pass a `float32` array. §10.2 proves it at run time.
- **Licence:** PyAV is BSD-3-Clause, but its wheel bundles FFmpeg libraries (LGPL). It is optional and not redistributed by this repository.

### 9.3 Dependency table

| Package | Pin | Licence | Mandatory? | Model download? | CPU / memory | Windows + Py 3.12 |
|---|---|---|---|---|---|---|
| faster-whisper | 1.2.1 | MIT | Optional (lock) | Yes, via the Model Center (§2.2) | Engine | Pure Python |
| ctranslate2 | 4.9.0 | MIT | Optional | No | int8 CPU inference on heavy-lane threads; model RAM measured | `cp312-win_amd64` |
| av (PyAV) | 19.0.2 | BSD-3-Clause; bundles LGPL FFmpeg | Optional (imported by faster-whisper) | No | **Imported, never called** (§9.2) | `abi3-win_amd64` |
| tokenizers | 0.23.3 | Apache-2.0 | Optional | No | Small | `abi3-win_amd64` |
| huggingface_hub, hf-xet | 2.4.0, 1.8.0 | Apache-2.0 | Optional (imported) | **Never used to download** (offline) | — | wheel |
| PyYAML, filelock, fsspec | 6.0.3, 4.2.11, 2026.9.0 | MIT, MIT, BSD-3 | Optional | No | — | wheel |
| regex | 2026.11.15 | Apache-2.0 AND CNRI-Python | **Core runtime** (`requirements.txt`, from S2; revision 3); also listed in the ASR lock at the same version | No | Small; grapheme counting only | `cp312-win_amd64` |
| openai-whisper | unchanged, already-installed only | MIT | Optional | Uses only verified checkpoints already on disk | Needs PyTorch | Unavailable here |
| Whisper models | §2.2 | MIT | Optional, user-initiated | They are the downloads | 78 / 148 / 486 MB | — |
| Inter, Noto Sans, Noto Sans SC | §4.1 | OFL 1.1 | Bundled | No | — | — |
| axe-core | 4.14.1 | MPL-2.0 | **Dev only** (npm), injected by the Playwright tests | No | — | — |
| FFmpeg filters: `aloop`, `asendcmd`, `afftdn`, `anlmdn`, `amix`, `loudnorm`, `alimiter`, `volume`, `afade`, `atempo`, `adelay`, `apad`, `atrim`, `subtitles`, `ass` | existing FFmpeg 9.0.2 | as today | Existing | No | `aloop` budget 512 MiB (§5.3) | `ffmpeg -filters` listed them all on 2026-12-02 |

**Installation timing (Q2, approved).** Installing the lock and downloading `whisper_base` (and `tiny` and `small` for the benchmark) on this machine is allowed **once M6 implementation is authorised**, at the start of S4. Nothing is installed before that.

### 9.4 `regex` as a core runtime dependency (revision 3)

Caption generation and editing must work without the optional transcription engine, so the grapheme counter cannot live in the ASR install.

- **Decision:** `regex==2026.11.15` is added to **`requirements.txt`** (core runtime), in S2. This is the review's recommended approach; a home-made UAX #29 implementation was not chosen, because it would need its own Unicode tables kept up to date.
- **Licence and version:** Apache-2.0 AND CNRI-Python; release 2026.11.15, older than 14 days on 2026-12-02. Wheel `cp312-win_amd64`, SHA-256 `3b896ba13443de0048e7adc18632ea04a163641a77e977a010cc178f45b2352c` (the same file as in §9.1). It has **no dependencies**.
- **Install, at the start of S2** (after implementation is authorised; nothing before):

  ```
  pip install --require-hashes --only-binary=:all: --no-deps -r tools/regex.hash.txt
  pip check
  ```

  `tools/regex.hash.txt` is one line: `regex==2026.11.15 --hash=sha256:<the hash above>`. So this install is hash-checked even though `requirements.txt` itself carries no hashes (as today). A test checks that the version in that file, in `requirements.txt` and in the ASR lock is the same.
- **Where it is used:** only `studio_api/video/graphemes.py`, a small module with `count(text)` and `split_points(text)`. Captions, the import report, the generator and the ASS writer call it. Nothing in it imports any ASR package.
- **What it changes in the stages:** S2 now has one new core dependency. S1 and S3 still need none, and S4 still installs the ASR lock.
- **Unicode versions:** the browser's `Intl.Segmenter` and `regex` may use different Unicode versions. The shared-corpus cross-check (§3.1) fails, listing the strings, if they ever disagree.

---

## 10. Test strategy and acceptance checklist

### 10.1 Speech fixtures (C12, approved)

- **Windows SAPI** (`System.Speech`) speaks known scripts at test time. `SpeakProgress` gives the ground-truth start of every word. **Nothing is committed.**
- **Scripts:**
  - **10-minute:** sentences and commas with 0.4, 0.8 and 2 s pauses.
  - **21-minute continuous-speech assembly:** speech **runs straight across** the 600 s and 1200 s block strides, with no pause within ±20 s of either.
  - **60-minute and 4-hour** performance assemblies.
  - **Music-only and noise-only** clips, and a speech-over-music clip.
- **Other languages:** if a second SAPI voice is installed (e.g. zh-CN), a detection test uses it. Otherwise it is skipped, and the report says only English was tested.
- **The user's `Testing123.mp4`:** **not** processed unless you explicitly approve it at the time (correction 5). If approved, only numbers are recorded.

### 10.2 pytest

- **Engine and job (fake engine; always run):**
  - **Availability:**
    - no package → Unavailable;
    - package but no model → `model_not_installed`;
    - a version different from the lock → `untested_combination`, unless the override is set, in which case it runs and is labelled.
  - **Request key:**
    - same request → same transcript or job;
    - a changed parameter → new;
    - **a changed bundle digest** (one file's hash in the spec changed) → a new key.
  - **Progress, cancel, time limit:**
    - progress increases monotonically and reaches 100 only on commit;
    - cancel during decode and during transcription: the child is gone, nothing is stored, and another user's job is untouched;
    - the time limit kills the child.
  - **Bad child output:** each of these fails the job, with nothing stored:
    - a malformed line;
    - NaN;
    - times going backwards;
    - text over the limit.
  - **Purge:** purge during the job → nothing stored; purge and project delete remove transcripts.
  - **Clear-versus-commit race** (correction 5): the fake job pauses at a barrier just before `on_commit`, and DELETE runs on another thread, in both orders:
    - (a) clear first → the commit finds the cancel flag and stores nothing;
    - (b) commit first → clear deletes the row.

    Both end with no transcript and the job `cancelled` or `completed` respectively, as in the M5 analysis test.
- **Block merging (fake engine with jitter; S = 60 s, O = 10 s; ground-truth word lists):**
  - **No loss:** every ground-truth word appears in the result.
  - **No duplication:** no ground-truth word appears twice, checked as multisets of (normalised text, ground-truth index).
  - **A word crossing the stride boundary** (e.g. 59.8–60.4 s) is kept once, with block 1's correctly offset timestamps (±1 ms of the fake's output).
  - **Jitter:** the two blocks report the same words with ±80 ms jitter; the joint-gap cut still gives exactly one copy.
  - **Continuous speech:** no joint gap exists in the inner overlap, so an **anchor** cut is used, with no loss or duplication and `reliable: true`.
  - **Disagreement:** the blocks disagree in the overlap with no match, so the **midpoint** fallback is used, `reliable: false`, and flagged in `boundary_flags` and the panel.
  - **Edges:** words the fake truncates at a block's edge are never chosen as anchors, and an edge-only unmatched word goes to `edge_dropped` without a flag.
  - **Segments:** rebuilt segment texts equal the concatenation of their words; no two segments overlap.
- **Partial disagreement in the overlap (revision 3; fake engine, each fixture with its expected `cut_method`, `reliable`, `uncertain_words` and kept words):**
  - **Extra word in block 0** (block 1 missed it):
    - where a cut can keep it (an anchor or gap after it) → that cut is chosen, the word is kept, `reliable: true`;
    - where every candidate discards it → `reliable: false`, the word is listed in `uncertain_words` with block 0, and it is never reported as reliable.
  - **Extra word in block 1** (block 0 missed it): the mirror case, both variants.
  - **Insertions and deletions on both sides of the anchor:** an extra word in block 0 **after** the best anchor and an extra word in block 1 **before** it. An LCS match exists, but unmatched words remain on **both** discarded sides. Every candidate has risk ≥ 1, so the result is `aligned_uncertain` with both words listed.
  - **Repeated words** ("the the", "no no no") with timestamps 100–200 ms apart, in one block or both:
    - the alignment is the same on every run (the tie-break order);
    - a repeated word is never an anchor;
    - one copy missing in one block → risk 1 and flagged, unless a cut keeps it.
  - **Several possible alignments:** two equally long matchings → the one with the smaller total `|Δstart|` is chosen; equal again → the earliest pairs. A permutation test feeds the same words in shuffled dictionary order and expects an identical result.
  - **Same text, different times:** "okay" at 612.0 s in block 0 and 612.8 s in block 1 (Δ 0.8 s > 0.5 s) → not matched. Both are unmatched, and the result is flagged when either would be discarded.
  - **Gap cut with a split pair:** jitter puts a matched word's copies on both sides of a joint gap. The gap candidate's risk counts the duplicate, so a risk-0 anchor wins instead; a fixture with no such anchor → flagged.
  - **Possible repeat across the cut** (step 6): block 1's timing drifts by 0.7 s, so three words appear on both kept sides → `reliable: false` with "possible repeat".
  - **Tie-break order:** fixtures for each rule of step 4 (gap before anchor, widest gap, longest run, nearest centre, earliest).
  - **Exact boundary:** with an anchor cut, block 0's last kept word ending after p is clamped to p and marked `clamped`; no kept word of block 1 starts before p.
  - **Anchor with positive drift (revision 4):**
    - **Fixture:** a qualifying run of at least three matched words. Block 0's times run 0.3–0.45 s **later** than block 1's (inside the 0.5 s tolerance), so the retained block 0 word before the anchor starts at or after p.
    - **Expected:**
      - that word is reclassified as discarded and listed as a loss (its partner is discarded too);
      - the candidate's risk is ≥ 1, so it is not chosen as a zero-risk reliable cut;
      - if it is still the lowest-risk candidate, the boundary is `aligned_uncertain` with `reliable: false`.
    - **Every case:** every emitted word has `end > start`, checked over the whole transcript.
    - **Variant:** drift of 0.2 s, where the retained word starts before p but ends after it. It is clamped, valid, and still risk 0.
  - **Midpoint with a matched pair split (revision 4):** no qualifying gap or anchor exists, in each of these ways:
    - (a) only two adjacent matches, so there is no run of three;
    - (b) a run of three whose middle word is repeated ("no no no"), so that anchor is excluded.

    In each, the midpoint cut separates a matched pair:
    - **Loss:** block 0's copy has its midpoint at p + 0.1 s and block 1's at p − 0.2 s. Both copies are discarded, so the pair is listed as a **loss**.
    - **Duplicate:** the mirror case. Both copies are kept, so it is listed as a **duplicate**.
    - **Assertions:** the pair's outcome is in `uncertain_words`, with both copies' blocks and times. `reliable` is false. The panel and summary counts include it. All intervals are valid after clamping.
  - **Midpoint with zero risk:** no qualifying candidate, and the midpoint splits no pair and drops no unmatched word. The boundary is still `reliable: false` with "no reliable cut found".
  - **Reporting:** every unreliable boundary appears in `boundary_flags`, in the transcript summary and in the panel (checked through the API), and its `uncertain_words` match the fixture exactly.
- **Real engine** (skipped unless the lock and a model are installed; `AIKINZ_TEST_ASR=<model>`):
  - **No PyAV decoding (correction 1):**
    - `faster_whisper.transcribe.decode_audio` and `av.open` are patched to raise, and a transcription of a `float32` array **succeeds**;
    - negative control: the same call with a file path triggers the patch, which proves it is effective;
    - the worker asserts `dtype == float32`, `ndim == 1`, 16 kHz.
  - **`word_timestamps=True`:** every segment with text has words, and each word lies within its segment.
  - **Gates (Q4):** median \|Δstart\| **≤ 150 ms** and the 95th percentile **≤ 400 ms** against the SAPI times; **WER ≤ 10%** with `base`.
  - **Language:** Automatic gives `en`; a chosen language is used as given.
  - **Non-speech:** music and noise give no text, or only flagged segments.
  - **Real blocks** on the 21-minute continuous assembly: no ground-truth word lost or duplicated within ±30 s of each stride (aligned against the script), and the timestamp gates hold there too.
  - **Performance:** 60-minute and 4-hour runs in `perf_transcribe.py` (reported, not gated).
- **Model Center bundles:**
  - all four files verified, then the digest folder created;
  - one wrong hash, or one oversized body → nothing installed, staging removed;
  - a bundle over 2 GiB (A2) or with too little free space → refused before downloading;
  - redirects: `*.hf.co` and `huggingface.co` accepted; `evil.com`, `hf.co.evil.com`, `http://` and user-info URLs refused;
  - file names with `..`, `/` or `\` rejected when the spec loads;
  - existing valid target → staging discarded;
  - corrupt target → moved to `.trash`, then replaced;
  - target in use (a handle held open) → install refused, old folder intact;
  - stale `.staging` and `.trash` cleaned at startup;
  - two concurrent installs → one refused;
  - a superseded digest listed and never used;
  - **YuNet and Silero single-file models unchanged** (existing tests plus a path check).
- **Cue generation** (≥ 45 fixtures):
  - **Each rule at and around its limit,** measured in graphemes (including emoji ZWJ, a flag, combining marks and Hangul jamo in a line);
  - **Breaks:** pause, sentence and comma breaks; wrapping;
  - **CJK:** at 16 clusters;
  - **Timing:** extension, merging, and reporting what cannot be fixed;
  - **Clip-bounded mapping:**
    - a word straddling `in` with its midpoint inside → clamped to `in`;
    - midpoint outside → dropped;
    - a word straddling `out` → clamped;
    - **no cue starts before or ends after its clip**, even when extension would want to;
    - **a clip boundary always ends a cue**;
    - speed 2;
    - two clips of the same file;
    - a looped clip repeating its words;
  - **Frames:** snapping at 30 and 30000/1001 fps;
  - **Validity:** every result passes `validate_timeline`.
- **Captions without ASR (revision 3; `test_captions_core_only.py`):**
  - **Always run, in a core-only child interpreter.** It starts with `-I` and an import hook that makes `faster_whisper`, `ctranslate2`, `av`, `tokenizers`, `huggingface_hub`, `whisper` and `torch` raise `ImportError`. It also gets an empty models folder. A negative control first checks the hook really blocks those imports.
  - **Checks in that interpreter:**
    - `graphemes.count` gives the expected counts on the shared corpus (emoji ZWJ, flags, combining marks, Hangul jamo, Devanagari, CJK);
    - cue generation from a **stored transcript fixture** gives the golden cues;
    - SRT/VTT import and export round-trip;
    - the ASS writer produces its golden file;
    - the capability report says transcription is Unavailable and captions are available.
  - **Clean installation, once per release (S2 and S5, reported):** `tools/check_core_install.py` creates a **fresh** venv in a temporary folder and installs only `requirements.txt`, plus `regex` through its hash file. It confirms that none of the ASR packages is present, then runs the test above in that venv. The report records the result and the package list (`pip freeze`).
  - The **browser** half of the cross-check (`Intl.Segmenter` equals Python on the shared corpus) runs in e2e step 1, also with no ASR engine (§10.5).
- **SRT/VTT parser (≥ 50 cases):**
  - **Valid files:**
    - SRT and VTT samples;
    - BOM; CRLF and LF; missing indices;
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
    - Unicode bidi overrides;
    - an ASS file given as SRT.
  - **Pathological input:** a timing-line flood finishes in under 1 s (no backtracking).
  - **Overlaps:** trimmed, or dropped.
  - **Ownership:** another user's or project's file → 404 / 422.
  - **Round trip:** export → parse gives identical cues.
- **ASS writer:**
  - golden files;
  - colour conversion;
  - `{ } \` escaping;
  - `\N` line breaks;
  - writer-generated `\fn` runs only where a character is not covered and Noto Sans SC covers it;
  - user text containing `{\fnArial}` stays literal.
  - **libass test:** literal rendering, the negative control, and the `fontselect` log naming the bundled files.
- **Fonts:**
  - manifest hashes;
  - a missing or changed file → captions Unavailable;
  - `FONTS` equals the manifest;
  - the cmap reader on all six files;
  - coverage warnings for 你好 in Inter (covered by the SC fallback), Hangul (boxes) and Arabic (boxes);
  - the regional-forms warning for a `ja` or `ko` track;
  - the font route: names only, traversal → 404, headers.
- **Loop schema and lifecycle (correction 3)**, with fixtures shared by vitest and pytest:
  - **Validation:**
    - B at 1 s and 10 min, ± 1 sample;
    - φ = B rejected;
    - speed ≠ 1 and link rejected;
    - L less than B − φ allowed;
    - overlap at the looped end;
    - the 4 h limit with L;
    - **the 512 MiB aggregate** (stereo and mono facts) at the limit, ±1 item.
  - **`loop_piece` fixtures:** move; trim end ±; trim start ± (including negative d wrapping φ); split at a pass boundary and inside a pass; lift; ripple; Remove loop allowed and refused; Loop to fill. Every result is checked by evaluating the §5.3 formula on all samples of a short fixture (the edited item sounds identical to the original over the kept ranges).
  - **CutPlan:** a looped music item, φ ≠ 0, cut by two ranges with music listed.
  - **Sample grid:** frame-grid edit points at 30000/1001 fps convert once, with no drift after 100 alternating splits and trims.
- **Ducking envelope (correction 4)**, with fixtures shared by vitest and pytest, `tests/fixtures/duck/`:
  - **Union and mapping:**
    - the union across two dialogue tracks;
    - mapping with speed 2 and a partial `[in, out)` (a speech range outside it ignored);
    - a looped dialogue clip;
    - gaps under 300 ms merged.
  - **Audibility:**
    - a muted clip → excluded;
    - a muted track → excluded;
    - solo on the music only → no ducking;
    - solo on dialogue → ducking;
    - clip + track gain = −60 dB → excluded;
    - during a fade, the < −60 dB portion excluded.
  - **Ramps:** overlapping ramps take the lower gain.
  - **Kind:** speech when all clips have Silero; sound for all when any lacks it.
  - **Missing analysis:** one relevant file without a current analysis → `needs_analysis` and **no envelope at all**; an older `ANALYZER_VERSION` counts as missing.
  - **Which clips need analysis (revision 3):**
    - **muted** dialogue clip (and, separately, a clip on a muted track) without analysis, everything else analysed → `ready`; the envelope ignores it;
    - dialogue on a track **excluded by effective solo** (another dialogue track soloed), without analysis → `ready`;
    - dialogue **outside the music's time range**, without analysis → `ready`; moving it under the music → `needs_analysis`; moving it out again → `ready`;
    - dialogue silent throughout (−60 dB) without analysis → `ready`;
    - **audible, overlapping** dialogue without analysis → `needs_analysis`, listing that file, and no envelope at all;
    - **three relevant clips, only one lacking analysis** → `needs_analysis`, listing only that file, and no partial envelope for the other two or for any other ducked track;
    - unmuting the muted clip of the first case → `needs_analysis`.
  - **Equality:** Python and TS breakpoints, steps, **status and `missing` list** are identical on every fixture, including all of the above.
- **Extract audio:**
  - AAC copy and PCM → FLAC;
  - no sound → 422;
  - the original's SHA-256 unchanged;
  - the new file prepared;
  - same project;
  - cancel and recovery;
  - owner checks.
- **API and security:** every new route:
  - another user → 404;
  - anonymous refused;
  - CSRF and Origin required;
  - closed bodies;
  - a stale revision → 409;
  - export and duck-envelope of another user's sequence → 404.
- **Dependency lock:** `test_asr_lock.py` (§9.1).

### 10.3 Audio graph (pytest running `audiograph` through FFmpeg on generated signals)

| Check | Fixture | Pass |
|---|---|---|
| Clip gain | 1 kHz at −20 dBFS, +6 dB | −14 ± 0.1 dBFS |
| Mute, track mute, solo | Two tones on two tracks | The muted or un-soloed band ≤ −90 dBFS |
| Track gain | −6 dB | −6 ± 0.1 dB |
| Fades | 2 s in and out | Within 0.5 dB of linear amplitude at 25/50/75% |
| **Loop, phase ≠ 0** (correction 3) | A **sample-index-coded** 48 kHz s16 stereo WAV: left = `(n mod 65536) − 32768`, right = `⌊n/65536⌋ − 32768`, so every source sample is uniquely identifiable. Item: `in` = 3.000 s, `out` = 10.000 s (B = 336,000), **φ = 2.5 s (120,000)**, L = 30 s, start = 1 s; gain 0 dB, no fades, no denoise, loudness off, limiter off; output s16 WAV. | **Every** output sample k in [0, L) decodes to source index `n(in) + ((φ + k) mod B)`, exactly (bit-exact s16 → float → s16), **across all four loop boundaries**. The samples before `start` are exactly 0, and the output length is exact. |
| Loop, phase 0 and tail padding | The same source with `out` set 1 frame past the real end | The padded tail is silence; the period is still exactly B |
| Loop after edits | The split and trim-start fixtures from §10.2 rendered | Bit-exact against the formula over the kept ranges |
| Loop memory budget | Bodies totalling 513 MiB | The builder refuses |
| **Ducking** (Q4 gate) | TTS dialogue (A1), a 300 Hz music bed (A2), 12 dB | The music band is −12 **± 0.5 dB** under speech and 0 ± 0.5 dB away from it; ramps match attack and release ± 10 ms; a muted dialogue clip → no ducking; `needs_analysis` → the builder refuses |
| Master loudness | Target −16 | −16 ± 1 LU, true peak ≤ −1 dBTP |
| Limiter | +3 dBFS peaks | ≤ −1 dBTP |
| Denoise | Tone plus noise at −40 dBFS | Noise floor −6 dB or better; tone ± 1 dB |
| No user text in graphs | Hostile track and file names | Absent from the graph and scripts |

### 10.4 vitest

- `nudge` (frames, seconds, clips, cues, mixed, atomic refusal, locks, links, 30000/1001, undo grouping);
- `boxSelect`;
- `moveTrack` and `renameTrack` (locked reorder refused, rename allowed);
- caption commands, with grapheme-safe split;
- `loopPiece`, `loopSegments` and the loop scheduler (shared fixtures);
- `duckEnvelope` and `envelopeSteps` (shared fixtures);
- the key map (no duplicates or reserved combinations);
- J/K/L;
- overlay geometry and the `ASS_TO_CSS` table;
- cue lookup;
- the focus-ring CSS rules.

### 10.5 Browser (Edge, real worker)

**`tests/e2e/phase3_m6_flow.py` (port 5069):**
1. **No engine:** Unavailable is shown; import, edit and export still work; the grapheme cross-check (Python `\X` against `Intl.Segmenter` on the shared corpus) passes with no ASR package installed.
2. **VTT import** with the report; undo and redo.
3. **Lane and list editing:** drag, trim, split, merge, delete, add, nudge, time fields.
4. **Styles:**
   - Inter, Noto Sans and Noto Sans SC, with a mixed Latin and 中文 cue: overlay cap height within **±3%** of libass for each family (gate);
   - the regional-forms warning on a `ja` track;
   - **grapheme cross-check:** Python `\X` equals `Intl.Segmenter` on the corpus.
5. **Export:** SRT and VTT equal the server's round trip.
6. **Transcription** (only with `AIKINZ_TEST_ASR`):
   - real progress, then the transcript;
   - captions generated within the rules, every cue inside its clip;
   - cancel mid-run: the child is gone;
   - Clear transcript during a run: nothing appears afterwards.
7. **Audio:**
   - faders, mute and solo change the meters;
   - master gain is within ±1 dB;
   - **ducking gate:** the music element's level drops 12 **± 1.5 dB** during speech, and the TS envelope equals `GET …/duck-envelope`;
   - `needs_analysis` banner with an audible dialogue file not analysed; muting that clip clears the banner, and the other, analysed dialogue clip ducks the music;
   - Loop to fill with φ ≠ 0: the seam timing is measured and reported;
   - extract audio.
8. **Box selection:** Shift+drag selects 3 clips on 2 tracks. A plain drag still moves the playhead. A bin drop at the playhead still works.
9. **Tracks:** rename and reorder; a locked reorder is refused; reload restores everything.
10. **Revisions:** the two-tab 409 conflict on a caption edit.
11. **Checks:** another user → 404; 0 console errors; screenshots.

**`tests/e2e/phase3_m6_keyboard_a11y.py` (port 5070):**
- **Keyboard only, no pointer calls:**
  - add a clip from the bin;
  - J/K/L, the arrows, =/−;
  - focus and select a clip; nudge it; trim it with the time fields;
  - add and type a caption;
  - rename and move a track;
  - change a fader; Ctrl+S.

  The resulting document is checked against an expected fixture.
- **Focus:** every Tab stop shows a visible, unclipped ring.
- **axe-core 4.14.1** on every editor state (empty, with clips, each tab, the TrackInspector, the import report, the help dialog, each confirm dialog). Gate: **0 serious and 0 critical**; moderate and minor ones are listed with a decision each.
- **Announcements:** the live-region text after a nudge, a save and job progress.

### 10.6 Regression

- **Suites:** full pytest (with and without Silero, YuNet and ASR), vitest, tsc, oxlint with 0 warnings, the build.
- **Every earlier browser test:** M1–M5, M3 closeout, M5 UX (37 checks), Phase 1 and 2, upload and delete.
- **Process:** restart the server after every rebuild, and never rebuild during a browser run.
- **Known timing sensitivity, kept in view:** `phase3_m3_flow`'s `zoom_stops_at_limit` can fail under load (a 300 ms gesture window; recorded in `PHASE3_REPORT.md`). It is re-run before anything is called a regression. The same note is carried into the **M8 regression checklist** (`PHASE3_PLAN.md` §10).

### 10.7 Acceptance checklist (one row each, each with its test, in the report)

- **Transcription:**
  - word and segment timestamps (`word_timestamps=True`), within the gates;
  - Automatic and chosen language;
  - cancel, failure and child kill;
  - overlapping blocks with no loss or duplication, every discarded word accounted for (anchor late starts and midpoint pairs included), every emitted word with `end > start`, and uncertain boundaries flagged, never reported as reliable;
  - flat memory;
  - CPU benchmark reported;
  - missing engine or model → Unavailable;
  - untested versions → refused or labelled;
  - **no PyAV decoding**;
  - hash-locked install with `pip check` clean;
  - bundle digest in the key and the result;
  - clear-versus-commit race.
- **Captions:**
  - the four rules in graphemes;
  - editing commands;
  - import and export with round trip;
  - hostile files;
  - multilingual coverage, including Simplified Chinese and the regional-forms warning;
  - ASS injection inert;
  - frame-grid timing;
  - **clip-bounded cues**;
  - ownership;
  - works with no engine: core-only interpreter test and the clean-venv check, with `regex` as the only new core package.
- **Fonts:**
  - the same files for the browser and libass;
  - manifest, hashes and OFL notices;
  - visible fallbacks;
  - no external font;
  - overlay ±3% per family.
- **Audio:**
  - clip and track controls;
  - **analysis-based ducking ±0.5 dB (graph) and ±1.5 dB (browser)**, with `needs_analysis` only for relevant (audible, overlapping) dialogue and no partial envelope;
  - **bit-exact loop with φ ≠ 0 across boundaries**;
  - the loop lifecycle and memory budget;
  - loudness and limiter (graph);
  - denoise;
  - extract audio with the original unchanged;
  - Quick Preview's scope stated.
- **Timeline:**
  - nudges;
  - box selection;
  - J/K/L;
  - arrows;
  - +/−;
  - track rename and reorder;
  - links;
  - locks;
  - undo, redo, autosave and 409;
  - keyboard-only.
- **Accessibility:**
  - the axe gate;
  - the keyboard-only flow;
  - focus;
  - names and announcements. M8 repeats the keyboard-only edit and the scan as release gates.
- **Model Center:** bundle safeguards; single-file models unchanged.
- **Regression:** all suites, with the M3 timing note.
- **Labels:** every M7 item is still labelled.

---

## 11. Milestone boundaries: not in M6

| Item | Where it goes |
|---|---|
| Any rendered file: mix, burned-in or muxed captions; Rendered preview; the compiler's video half; segment cache | **M7** |
| Hearing denoise, loudness and the limiter | **M7** (settings saved and graph-tested in M6) |
| Manual transitions, effects and looks, transform, crop and position editing | **M7** |
| **Video stabilisation** (`video.stabilize`) | **M7** (Q5, approved). `jobs.py`'s comment will read M7 when it is next touched. |
| The whole-flow E2E, the security sweep, the 4 h / 2,000-clip gate, `npm audit` and `pip-audit`; **the final keyboard-only edit and accessibility scan** | **M8** |
| Caption translation, diarisation, karaoke styling, per-cue style or position, italic, ASS import; full Japanese, Traditional Chinese and Korean typography | Not in Phase 3, or "not implemented" |
| Smooth reverse playback with sound | Not possible with browser video elements; J is stepped and silent |

---

## 12. Decisions (status after the revision 1 review)

| # | Decision | Status |
|---|---|---|
| C1 | Transcription in a child process (cancel, time limit, memory, crash isolation) | **Approved**; unchanged (§2.5) |
| C2 | Multi-file Model Center bundles; `huggingface.co` first, redirects to `huggingface.co` or `*.hf.co` | **Approved**, with the safeguards in §2.2 |
| C3 | openai-whisper only with already-present, verified checkpoints; no downloads for it | **Approved** |
| C4 | Migration 0006 | **Approved**; now includes `model_digest` (§5.2) |
| C5 | Additive `loop` field | **Approved in principle**; the full lifecycle in §5.3 and §6.5 |
| C6 | Ducking from a measured-speech envelope | **Approved as analysis-based ducking, not a live sidechain compressor**; defined in §6.3 |
| C7 | Rules enforced on generated cues, warnings on typed and imported ones | **Approved** |
| C8 | Generate and import as one edit plus a pinned checkpoint | **Approved** |
| C9 | **Noto Sans SC** | **Approved for Simplified Chinese only.** No complete CJK claim; Japanese, Traditional Chinese and Korean regional forms are flagged (§4.1) |
| C10 | Extract audio: copy, or FLAC | **Approved** |
| C11 | axe-core 4.14.1, dev-only | **Approved** |
| C12 | SAPI speech fixtures, none committed | **Approved** |

| # | Question | Answer |
|---|---|---|
| Q1 | CJK font | Noto Sans SC, Simplified Chinese only (C9) |
| Q2 | Install the ASR packages and models | **Approved, once M6 implementation is authorised** (start of S4). Nothing before. |
| Q3 | Commits | **Separate commits for S1, S2, S3, S4 and S5**, each with its test results. M6 is accepted as one complete milestone. |
| Q4 | Thresholds | **Acceptance gates:** word times (median 150 ms, p95 400 ms), WER 10%, ducking ±0.5 dB (graph) and ±1.5 dB (browser), overlay ±3%. CPU and memory are **reported honestly**, not gated. |
| Q5 | Stabilisation | **M7** |

**Revision 2 review** (`f8b9348`): the technical corrections and C1–C12, Q1–Q5 were accepted. Three final corrections were requested and are made in revision 3:
- `regex` as a core runtime dependency (§9.4), the review's recommended option;
- whole-overlap accounting in the block merge (§2.4);
- analysis required only for relevant dialogue (§6.3).

**Revision 3 review** (`d96e80f`): the three corrections were accepted, and C1–C12 and Q1–Q5 remain accepted. Two edge cases in §2.4 are closed in revision 4: the anchor boundary with positive drift, and matched-pair accounting in the midpoint fallback.

## 13. Risks

| Risk | Mitigation |
|---|---|
| CPU transcription is slow on long files | Measured; limits derived from the measurement; Fast mode and `tiny`; real progress and cancel |
| Whisper invents text over non-speech | VAD on by default; the music fixture test |
| A word lost or repeated at a block boundary | Overlap; whole-overlap alignment; every discarded word classified (also for drifted anchors and the midpoint fallback); lowest-risk cut; valid intervals asserted; any remaining risk flagged and shown, never reported as reliable; dedicated fixtures (§2.4, §10.2) |
| Captions depending on the optional engine | `regex` is core (§9.4); core-only interpreter test and a clean-venv check |
| The installed package versions drift | Exact-version check in `available()`; the hash lock; `pip check` |
| libass and the browser differ | Same files; measured ratio; explicit breaks; label |
| Missing brace escapes in libass | The test decides; recorded fallback |
| Large CJK font files in a public repo | Region subset only (SC); size recorded; OFL permits it |
| Ducking depends on analysis | Only relevant (audible, overlapping) dialogue needs it; `needs_analysis` is visible, with Analyse in place; never a partial envelope |
| `aloop` memory | Per-item and 512 MiB aggregate limits, checked twice |
| Keyboard conflicts | Reserved combinations avoided and tested; `?` help |
| M6 grows into M7 | §11; the audio graph runs only in tests |

## 14. Order of work (one commit per stage; Q3)

| Stage | Contents | Commit includes |
|---|---|---|
| **S1** Keyboard, tracks, accessibility base | Key map, J/K/L, frame steps everywhere, `nudge`, box selection, TrackInspector, Clip inspector time fields, roving focus, live region, focus-ring fixes; axe-core harness; keyboard e2e skeleton | vitest; M5 UX and M3 browser flows; axe baseline |
| **S2** Captions without transcription | **New core dependency:** `regex==2026.11.15` added to `requirements.txt` and installed hash-checked (§9.4). Fonts (including Noto Sans SC) with the manifest and cmap; font route; caption commands, lane and list editing, style panel, overlay with measured ratios; grapheme counting (`graphemes.py`); SRT/VTT parser, import, export; ASS writer with `\fn` runs and the libass test | Parser, writer and font pytest; the core-only caption test and the clean-venv check; vitest; e2e steps 1–5 |
| **S3** Audio | `loop` schema and `loop_piece` (TS, Python, CutPlan); memory budget; mixer UI; denoise, duck and master; `duck_envelope` (both languages, shared fixtures, endpoint); Quick Preview master gain, loop and ducking; `audiograph.py` with the §10.3 tests including the bit-exact phase test; `video.extract_audio` | §10.3 table; e2e step 7 |
| **S4** Transcription | Install the hash lock and models (Q2); `tools/lock_asr.py` and the lock test; Model Center bundles and safeguards; migration 0006 and the purge fix; `asr_worker.py` and the `procs` generalisation; overlapping blocks and merge; `video.transcribe`; API; panel; cue generation; SAPI fixtures; benchmark | §10.2 transcription, block and bundle tests; e2e step 6; benchmark in the report |
| **S5** Closeout | Full e2e and keyboard/axe runs; all regression; capability corrections; `PHASE3_REPORT.md`, `ARCHITECTURE.md`, `SECURITY.md`; screenshots | The §10.7 checklist, every row proven |

S1 and S3 need no new package. S2 adds one core package, `regex` (§9.4). S4 starts with the approved ASR install. Each stage is pushed with its test results for review; **M6 is accepted once, as a whole**.

---

## Change log (revision 2, answering the revision 1 review)

1. **Dependencies and ASR:**
   - The lock is now a **standalone, fully hash-locked** `requirements-asr.lock.txt` of the complete 25-package closure. It is resolved with `--ignore-installed` against this venv, and **does not include `requirements.txt`**.
   - It installs with `--require-hashes --only-binary=:all: --no-deps`, followed by `pip check`, and is regenerated by a script with a consistency test (§9.1).
   - Packages under 14 days old were replaced with older releases (ctranslate2 4.9.0, huggingface_hub 2.4.0, PyYAML 6.0.3, filelock 4.2.11).
   - The tested combination (faster-whisper 1.2.1 + PyAV 19.0.2 + CTranslate2 4.9.0 …) is enforced at run time.
   - The NumPy-array path is verified in the v1.2.1 source and proven by a patched-decoder test with a negative control.
   - **`word_timestamps=True`** is explicit.
   - The child-process design (C1) is unchanged.
2. **Long recordings:**
   - Overlapping blocks (600 s stride, 30 s overlap) with **one cut per overlap**: a joint gap, then text alignment, then a flagged midpoint.
   - Tests for no loss, no duplication, a word crossing the boundary, jitter, continuous speech and disagreement, plus a real-engine continuous-speech assembly (§2.4, §10.2).
3. **Loop:**
   - The complete lifecycle in integer samples (§5.3): body, total length, phase, every edit through one `loop_piece` helper, ripple and CutPlan, sample grid, validation, waveform and Quick Preview.
   - A **512 MiB aggregate `aloop` budget**.
   - Exact `aloop` semantics (`size = B`, `start = 0`, then `atrim` from φ) with tail padding (§6.5).
   - A **bit-exact, sample-index-coded fixture with φ = 2.5 s** checked across every loop boundary (§10.3).
4. **Ducking:**
   - Renamed and defined as **analysis-based ducking**.
   - Defined exactly: the union of audible dialogue speech, mapping through in/out and speed, mute, effective solo, the gain and fade floor, one range kind for all clips, and **`needs_analysis` with no partial envelope**.
   - Identical Python and TS envelopes on shared fixtures, plus a server endpoint for comparison (§6.3).
5. **Transcripts and captions:**
   - A canonical **bundle digest** over all files, used in the key and the metadata.
   - Word mapping **clipped** to the clip's source range, with cues never crossing or leaving a clip.
   - Characters are **extended grapheme clusters** (Python `regex` `\X`, TS `Intl.Segmenter`, cross-checked).
   - A clear-versus-commit race test.
   - `Testing123.mp4` processed only with your explicit approval.
6. **Model Center:**
   - strict manifest with per-file hashes;
   - exact sizes and a 2 GiB bundle cap (A2; 1 GiB before);
   - free-space check;
   - validated hosts, with no user URLs or paths;
   - staging plus a digest-named folder, with a Windows-safe rename, trash for corrupt folders, and in-use handling;
   - single-file models unchanged (§2.2).
7. **Decisions recorded:**
   - C1–C12 and Q1–Q5 as reviewed (§12);
   - C9 is limited to Simplified Chinese, with the regional limits stated (§4.1);
   - one commit per stage (§14).
8. **Gates:**
   - M8 still repeats the keyboard-only edit and the accessibility scan;
   - the M3 zoom timing note is kept in the report and added to the M8 regression checklist.

## Change log (revision 3, answering the revision 2 review)

1. **Grapheme counting without ASR (§3.1, §9.4, §10.2, §14):**
   - `regex==2026.11.15` becomes a pinned **core runtime** dependency in `requirements.txt`. The licence (Apache-2.0 AND CNRI-Python), wheel hash and 14-day age are recorded.
   - It is installed hash-checked at the start of S2, once implementation is authorised. It stays in the ASR lock at the same version, and a test keeps the two equal.
   - A core-only interpreter test (ASR imports blocked, no models) covers grapheme counting, cue generation from a stored transcript, import, export and the ASS writer. A clean-venv check installs only the core requirements and runs the same test.
   - The browser `Intl.Segmenter` cross-check runs with no engine.
   - S2 now lists this new core dependency.
2. **Block merge (§2.4, §10.2):**
   - The whole overlap is aligned by one deterministic dynamic programme. Matches need the same normalised text and a start within 0.5 s, with an exact tie-break order.
   - Every candidate cut (joint gaps and anchors inside a run of three agreeing, non-repeated words) is scored by classifying **every** word it would discard: possible loss, loss or duplicate.
   - The lowest-risk cut wins, using stated tie-breaks. The exact boundary and clamping are defined.
   - Any remaining risk gives `reliable: false`, the words at risk listed, `boundary_flags`, a panel notice and a cue warning. Edge-only words are recorded but not flagged. A final check catches a repeat across the cut.
   - New fake-engine fixtures cover: an extra word in either block, insertions and deletions on both sides of a match, repeated words, several equal alignments, the same text at different times, a gap splitting a pair, drift, each tie-break and the exact boundary.
3. **Ducking analysis requirement (§6.3, §10.2, §10.5):**
   - Only **relevant** dialogue needs analysis: audible (not muted, not excluded by solo, above −60 dB) **and** overlapping the music track's items. Audibility is computed from the timeline before any analysis is read.
   - Any relevant clip without current analysis still gives `needs_analysis` and no partial envelope. Status changes with edits.
   - New shared fixtures cover: muted, solo-excluded, out-of-range and silent dialogue without analysis (all `ready`); audible overlapping dialogue without analysis; three relevant clips with one missing (`needs_analysis`, only that file listed). Python and TS also agree on the status and the `missing` list.

## Change log (revision 4, answering the revision 3 review)

Documentation only; the five stages and every approved decision are unchanged.

1. **Anchor boundary (§2.4, §10.2):**
   - After an anchor cut at p, any tentatively kept block 0 word starting at or after p is reclassified as discarded and counted in the risk: a loss with its partner, or a possible loss without one.
   - Only then is the last kept word clamped. Its start is < p, so its interval stays valid.
   - Such a candidate can never have risk 0 or be `reliable: true`.
   - An output invariant (`end > start` for every emitted word) is asserted after each boundary.
   - New fixtures: a run of three matches with 0.3–0.45 s positive block 0 drift, and a 0.2 s variant that is clamped and stays risk 0.
2. **Midpoint fallback (§2.4, §10.2):**
   - Words are kept by midpoint, with clamping that keeps every interval valid.
   - The same outcome table classifies every overlap word, matched pairs included, so a pair it loses or duplicates is listed in `uncertain_words`.
   - The boundary is always `reliable: false`, even at risk 0.
   - The panel and summary report counts by outcome.
   - New fixtures: two adjacent matches only, and an excluded repeated-word anchor, each with a pair lost and a pair duplicated; plus a zero-risk midpoint that is still unreliable.
