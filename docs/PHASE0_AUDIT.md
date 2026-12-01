# AI Kinz Studio 2.0: Phase 0 Codebase Audit

**Status:** Audit only. No code has been changed. Waiting for product-owner approval before Phase 1.
**Prepared by:** Claude, following the "Master Development Brief" (Implementation Brief v2, section 11).
**Codebase audited:** `AI-Kinz-Project/Project AI Generate/video_editor/` (local working copy, last modified 3–4 June 2026).

**How this audit was done:**
- Every route and Socket.IO event was read directly in `web_server.py`.
- Frontend calls were extracted from `templates/index.html`.
- The packaged desktop build (v1.0.0) was launched and screenshotted.
- Python 3.12 and the core dependencies were installed into `video_editor/.venv`, and all imports load. The web server itself was **not** started, and no processing workflow was run during this audit.

---

## 1. Summary

The backend is more complete than the UI suggests. It already has a working FFmpeg/OpenCV/Pillow processing core, image-to-video generation (CogVideoX, Kling and Ken Burns), a timeline exporter, and Whisper captions with live progress.

The main problems are structural:
1. All job state is in memory.
2. There is no project/version model.
3. Most API routes have no login check.
4. Several features in the brief (text-to-video, image-to-image, image/video analysis, model management) **do not exist in the backend**. They must either be built new or be labelled unavailable.

**Correction to the earlier project report:** Kling and CogVideoX *are* connected in the web app. They run through `mode: "ken_burns"` with an `engine` field (`kling`, `cogvideox` or `ken_burns`). DALL·E 3 is only offered in the desktop app, not in the web UI.

---

## 2. Current architecture

```
                    ┌──────────────────────────────┐
 Browser ──HTTP──►  │ templates/index.html (7,590  │  vanilla JS + Bootstrap 5.3.3 (CDN)
         ◄─Socket── │ lines, 4 tabs) + i18n.js     │  socket.io-client 4.7.5 (CDN)
                    └──────────────┬───────────────┘
                                   │ /api/*, /files/*, /preview/*
                    ┌──────────────▼───────────────┐
                    │ web_server.py (Flask +       │  in-memory _jobs dict, 1 queue thread,
                    │ Flask-SocketIO, threading)   │  1 generation thread, global flags
                    │ auth.py (Flask-Login,SQLite) │
                    └───┬─────────────┬────────────┘
                        │             │
        ┌───────────────▼──┐   ┌──────▼──────────────┐   ┌───────────────────┐
        │ processors.py    │   │ generator.py        │   │ preset_manager.py │
        │ Video/Image/Audio│   │ DALL·E, SD, CogVX,  │   │ ~/.aikinz/        │
        │ FFmpeg, OpenCV,  │   │ Kling, slideshow,   │   │ presets.json      │
        │ rembg, ESRGAN,   │   │ Ken Burns, Deezer   │   └───────────────────┘
        │ Whisper          │   └─────────────────────┘
        └──────────────────┘
 Desktop (separate front end): main.py → app.py (PyQt6) → engine.py (own job queue) → processors.py / generator.py
```

**Storage locations:**

| Data | Location | Notes |
|---|---|---|
| Uploads and intermediate files | `%TEMP%\aikinz_uploads` | Cleaned only when a job is removed or cleared |
| Batch outputs and timeline exports | `~/Desktop/aikinz_output` | Never overwritten; adds `_1`, `_2`, … to the name |
| Generation inputs and outputs | `~/Desktop/aikinz_gen` | **Fixed names overwrite earlier results** (see §7) |
| Users | `video_editor/aikinz_users.db` | Lives inside the source folder |
| Presets | `~/.aikinz/presets.json` | |
| Real-ESRGAN weights | `~/.cache/aikinz/RealESRGAN_x4plus.pth` | |

---

## 3. Feature inventory

| Area | Feature | Web | Desktop | Notes |
|---|---|---|---|---|
| Batch edit, video | silence removal, white balance, stabilize, normalize, noise reduction, face blur, subtitles, auto-crop, trim, speed, rotate, resize, mute, volume, audio fade, extract audio, colour filter, watermark, burn subtitles, GIF export | ✅ all | 8 of them | |
| Batch edit, image | background removal, white balance, retouch, face blur, auto-crop, upscale, sharpen, text overlay | ✅ all | 6 of them | |
| Batch edit, audio | normalize, noise reduction | ✅ | ✅ | `duck_music` exists in processors but no route uses it |
| Presets | Instagram Reels, Product Photo, Portrait Retouch, Privacy Mode, Audio Cleanup, Custom, plus user-saved presets | ✅ | ✅ | The desktop UI also shows "YouTube Ready" |
| Generation | Stable Diffusion text-to-image | ✅ | ✅ | Needs diffusers + torch (not installed) |
| Generation | DALL·E 3 text-to-image | ❌ | ✅ | Desktop only |
| Generation | Slideshow (xfade, Ken Burns, music) | ✅ | ✅ | |
| Generation | Image-to-video: CogVideoX-5b-I2V / Kling / Ken Burns | ✅ | partial | CogVideoX requires a CUDA GPU |
| Generation | Text-to-video, image-to-image | ❌ | ❌ | **Not implemented anywhere** |
| Music | Deezer search; mood from image colour | ✅ | ❌ | Downloads the 30-second preview MP3 |
| Timeline editor | import, 480p proxy, Whisper captions, silence detection, per-clip trim/speed/colour/crop/volume/fade/reverse/freeze, transitions, export | ✅ | ❌ | Clip registry is in memory only |
| Merge | concatenate finished jobs | ✅ | ❌ | |
| Templates tab | client-side template gallery | ✅ | ❌ | |
| Accounts | login, register, logout | ✅ | ❌ | "Forgot password" pretends to send an email (§7) |

**Analysis capabilities that exist today:**
- `get_media_info` (ffprobe metadata)
- `detect_silence`
- `analyze_image_mood` (average colour and brightness only)
- Haar-cascade face detection, used inside the blur functions only

There is **no** analysis of exposure, colour cast, blur, scenes, camera shake, loudness, OCR or objects. Building the "AI analysis → editing plan" flow in the brief requires new analysis code.

---

## 4. Route map (`web_server.py` + `auth.py`)

🔒 = protected by `@login_required`. Every other route is reachable without logging in.

| Method | Path | Auth | Request | Response |
|---|---|---|---|---|
| GET | `/` | 🔒 | n/a | index.html |
| GET/POST | `/login` | n/a | form: identifier, password, remember | redirects to `?next=` |
| GET/POST | `/register` | n/a | form: username, email, password, confirm | page |
| GET | `/logout` | 🔒 | n/a | redirect |
| GET/POST | `/forgot-password` | n/a | form | page ("sent", but nothing is sent) |
| POST | `/api/upload` | ❌ | multipart `files[]` | `{jobs:[{id,filename,type}]}` |
| GET | `/api/jobs` | ❌ | n/a | `[{id,filename,type,status,progress,message,output}]`. Not used by the UI. |
| POST | `/api/process` | ❌ | JSON settings (one settings object for **all** pending jobs) | `{status:"started"\|"busy"}` |
| POST | `/api/stop` | ❌ | n/a | `{status:"stopped"}` |
| DELETE | `/api/remove-job/<jid>` | ❌ | n/a | `{status, was_running}` |
| POST | `/api/clear-done` | ❌ | n/a | `{cleared:n}` |
| GET | `/api/presets` | ❌ | n/a | `{presets:[names], data:{name:settings}}` |
| POST | `/api/presets` | ❌ | `{name, settings}` | `{status}` |
| DELETE | `/api/presets/<name>` | ❌ | n/a | `{status}` or 400 for a built-in preset |
| POST | `/api/open-output`, `/api/open-gen` | ❌ | n/a | opens Windows Explorer on the server |
| POST | `/api/gen-delete` | ❌ | `{files:[names]}` | `{deleted:[...]}` |
| GET | `/files/output/<f>`, `/files/gen/<f>` | ❌ | n/a | download |
| GET | `/preview/output/<f>`, `/preview/gen/<f>` | ❌ | n/a | inline file |
| POST | `/api/gen-upload` | ❌ | multipart `images[]` | `{files:[names]}` |
| POST | `/api/music-search` | ❌ | `{query}` | `{tracks:[...]}` |
| POST | `/api/music-analyze` | ❌ | `{images:[names]}` | `{mood, query, tracks}` |
| GET | `/api/xfade-transitions` | ❌ | n/a | `{transitions}`. Not used by the UI. |
| GET | `/api/sd-status` | ❌ | n/a | `{status: str}` |
| GET | `/api/cogvideox-status` | ❌ | n/a | `{available: bool}` |
| POST | `/api/gen-cancel`, `/api/gen-pause`, `/api/gen-resume` | ❌ | n/a | `{status}` |
| POST | `/api/generate` | ❌ | `{mode: dalle3\|stable_diffusion\|slideshow\|ken_burns, prompt, negative_prompt, size, count, steps, guidance, duration, transition, transition_type, aspect_ratio, ken_burns_each, music_url, zoom, motion_prompt, engine, kling_key_id, kling_key_secret, images[], api_key}` | `{status:"started"}`; the result arrives through `gen_done` |
| POST | `/api/veditor-upload` | 🔒 | multipart `files[]` | `{clips:[{id,filename,duration,url}]}`; starts a proxy build |
| GET | `/preview/veditor/<path>` | 🔒 | n/a | inline file from UPLOAD_DIR |
| POST | `/api/veditor-proxy` | 🔒 | `{clip_id}` | `{ok,url,ready}`. Not used by the UI. |
| POST | `/api/veditor-cc` | 🔒 | `{clip_id, model, language}` | `{ok}`; the result arrives through socket events |
| POST | `/api/auto-cut` | 🔒 | `{clip_id, noise_db, min_silence, padding}` | `{ok, segments:[...], count}` |
| POST | `/api/video-edit-export` | 🔒 | `{clips:[{id,trimStart,trimEnd,settings:{speed,colorPreset,brightness,contrast,saturation,volume,muted,fadeIn,fadeOut,reverse,freezeAt,crop:{x,y,w,h},transition:{type,duration}}}], format, resolution, crf}` | `{ok, output, download}`. Runs **synchronously** inside the HTTP request. |
| POST | `/api/upload-asset` | ❌ | multipart `file` | `{path: <absolute server path>}` |
| POST | `/api/merge-videos` | ❌ | `{job_ids:[...]}` | `{ok, output}` |

---

## 5. Socket.IO event map

All events are server-to-client broadcasts to **every** connected client. There are no rooms. The only client-to-server event is the built-in `disconnect`.

| Event | Payload | Emitted by |
|---|---|---|
| `job_progress` | `{id, pct, msg}` | batch queue (simulated "pulse" progress while a step runs) |
| `job_status` | `{id, status:"running"}` / `{id,status:"complete",output}` / `{id,status:"stopped",progress}` / `{id,status:"error",msg}` | batch queue |
| `job_stopping` | `{id}` | batch queue |
| `all_complete` | `{}` | batch queue |
| `gen_progress` | `{pct, msg}` | generation |
| `gen_done` | `{ok, files:[...], error?}` | generation |
| `ved_proxy_ready` | `{clip_id, url}` | proxy builder |
| `ved_cc_progress` | `{clip_id, pct, msg}` | Whisper |
| `ved_cc_ready` | `{clip_id, segments:[{start,end,text}]}` | Whisper |
| `ved_cc_error` | `{clip_id, error}` | Whisper |
| `disconnect` (from the client) | n/a | **Cancels whatever generation is running**, whichever client disconnects |

---

## 6. Processor and generator inventory

**`processors.py`**: every function takes `(input_path, output_path, …)` and returns `bool`.

- **VideoProcessor:**
  - `remove_silence`, `auto_white_balance`, `auto_crop(ratio)`, `stabilize` (vidstab, 2-pass)
  - `normalize_audio` (loudnorm), `reduce_noise_video`, `face_blur` (Haar), `add_subtitles` (Whisper base)
  - `trim`, `resize`, `speed`, `rotate`, `mute_audio`, `adjust_volume`, `extract_audio`, `audio_fade`
  - `color_filter`, `add_watermark`, `export_gif`, `burn_subtitles_file`
  - `make_proxy` (480p), `detect_silence` (returns segments), `generate_captions` (returns segments)
- **ImageProcessor:** `remove_background` (rembg U2Net), `auto_white_balance`, `auto_crop`, `upscale` (Real-ESRGAN x4 if the weights are present), `sharpen`, `auto_retouch`, `face_blur`, `add_text_overlay`
- **AudioProcessor:** `normalize`, `reduce_noise`, `duck_music` (unused)
- **Helpers:** `get_media_info` (ffprobe), `kill_active_proc` (terminates *the one* active FFmpeg process; module-global), `_whisper_lock`

**`generator.py`**:
- `generate_dalle3`, `generate_stable_diffusion` (plus `check_stable_diffusion`)
- `create_slideshow`, `ken_burns`, `compose_images`, `analyze_image_mood`, `search_deezer_music`
- `generate_cogvideox` (plus `check_cogvideox`; `THUDM/CogVideoX-5b-I2V`, CUDA only), `generate_kling` (`api.klingai.com/v1/videos/image2video`, JWT built from the user's key pair)
- `concat_clips`, `XFADE_TRANSITIONS`, and `GenerationWorker` (a QThread used by the desktop only)

**Model inventory available to a future Model Center:**
- The only functions are availability checks: `check_stable_diffusion()`, `check_cogvideox()`, `find_spec("whisper")`, and whether the ESRGAN weight file exists.
- There are **no** download, update or remove functions.
- Sizes, versions and licences are not recorded anywhere in the code.

---

## 7. Security and data findings

Severity is for a local-first app bound to 127.0.0.1. Anything marked High becomes critical if the app is ever exposed on a network.

| # | Severity | Finding | Where |
|---|---|---|---|
| S1 | High | `/api/upload-asset` returns an **absolute server path** to the browser. The browser sends it back as `watermark_path` / `srt_path`, and FFmpeg then reads whatever path the client supplies. | `web_server.py:1316`, `:164-173` |
| S2 | High | `srt_path` is inserted unescaped into an FFmpeg filter string (`subtitles={srt}`), so a crafted path can inject filter options. | `processors.py:445` |
| S3 | High | About 30 routes, including upload, process, generate, delete and every file download, have **no** login check. Only the page and the timeline routes are protected. | §4 |
| S4 | High | Socket.IO is set to `cors_allowed_origins="*"` and there is no CSRF protection. Any website open in the same browser can call the local API. | `web_server.py:44` |
| S5 | Medium | The Flask secret key is hard-coded, so anyone with the source code can forge session cookies. | `web_server.py:42` |
| S6 | Medium | Kling keys (and the DALL·E key on the generate route) are typed into the browser and sent with every request. They are not stored on the backend. | `index.html:3626`, `web_server.py:704,803` |
| S7 | Medium | Login `?next=` is not validated, so it can redirect to another site (open redirect). | `auth.py:86` |
| S8 | Medium | Uploads up to 4 GB are accepted, and the file type is checked by extension only. File content, duration and decoding are not checked. | `web_server.py:43,64` |
| S9 | Low | `music_url` lets the server download from any `http(s)` URL the client supplies. | `generator.py:468-474` |
| S10 | Low | "Forgot password" says an email was sent, but nothing is sent. This is dishonest UI. | `auth.py:138` |
| S11 | Low | One `subprocess.Popen(..., shell=True)` call; its path is a fixed constant, so the risk is low. | `web_server.py:535` |
| D1 | High | **Originals and earlier results get overwritten** in GEN_DIR: `gen-upload` saves under the original filename, and generation always writes `slideshow.mp4`, `kling_video.mp4`, `cogvx_video.mp4` and `ken_burns.mp4`. | `web_server.py:611,748,797,808,819` |
| D2 | High | Jobs, timeline clips and checkpoints exist only in memory. A server restart loses the whole queue and every imported timeline clip. | `_jobs`, `_ved_clips` |
| D3 | Medium | `/api/process` applies **one** settings object to every pending job, so different files can't have different plans. | `web_server.py:401-407` |
| D4 | Medium | Any socket disconnect (such as a second tab closing) cancels a generation that another tab started. | `web_server.py:652` |
| D5 | Medium | `/api/video-edit-export` renders synchronously inside the HTTP request: no progress, no cancel, and it can time out on long videos. | `web_server.py:1058` |
| D6 | Medium | `kill_active_proc` tracks only one FFmpeg process, so if two run at once (for example a proxy build during a batch job), "Stop" can kill the wrong one. | `processors.py:126` |
| D7 | Low | `%TEMP%\aikinz_uploads` is never cleaned automatically. Proxies and timeline uploads build up there. | |
| D8 | Low | Batch progress is simulated: it steadily creeps toward the next step's percentage rather than reporting FFmpeg's real progress. | `run_step_with_pulse` |
| D9 | Low | The desktop (`engine.py`) and web (`_process_job`) pipelines run steps in **different orders**. For example, web runs white balance before normalize; desktop runs normalize first. | |

---

## 8. Frontend and dependency assessment

**Frontend:**
- Everything is in one 7,590-line `index.html` with inline CSS and JS, plus `i18n.js` for translations.
- Bootstrap 5.3.3 and socket.io 4.7.5 load from public CDNs, so the app doesn't fully work offline.
- It has four tabs: Edit, Generate, Templates and Video Editor.
- Nothing can be reused directly in React. The request payloads in §4 are the contract the new UI must match.

**Build tools:** Node 24.14.0 and npm 11.9.0 are installed, so React + TypeScript + Vite can be built locally.

**Python:**
- Python 3.12.10 is installed in `video_editor/.venv`.
- `requirements.txt` is incomplete. It is missing flask, flask-socketio, flask-login, openai, PyJWT (Kling), `rembg[cpu]` (onnxruntime), spandrel/torch (ESRGAN), diffusers/transformers/accelerate (SD and CogVideoX) and openai-whisper.

**Version control:**
- A git repo exists at `AI-Kinz-Project/AI-Kinz-Project/` with only `.gitattributes` and no remote.
- The editor code sits in a **sibling** folder and is not tracked.
- `.venv` (989 MB), `dist` (894 MB) and `build` (54 MB) must go in `.gitignore`.

**Not supplied:** the "optional React starter ZIP" mentioned in the brief. Phase 1 will start from a fresh Vite template unless it is provided.

---

## 9. Proposed architecture for 2.0

```
 frontend/ (NEW: React + TS + Vite, strict)            video_editor/ (EXISTING, stays in place)
 ├─ src/app, layouts, pages/8 screens                  ├─ web_server.py  ← small additive edits only
 ├─ services/api.ts      ── /api/v2/* ──────────────►  ├─ studio_api/  (NEW Flask blueprint)
 ├─ services/legacy.ts   ── existing /api/* ────────►  │   ├─ projects.py  media.py  jobs.py
 ├─ services/socket.ts   ◄─ existing + new events ───  │   ├─ analysis.py (NEW: OpenCV/ffprobe analysis)
 └─ build → video_editor/static/studio/                │   ├─ models.py   settings.py  secrets.py
                                                       │   └─ studio.db  (NEW SQLite, separate from users db)
                                                       ├─ processors.py / generator.py  ← unchanged
                                                       └─ templates/index.html  ← old UI kept at "/"
```

**Key decisions (proposed):**

1. **Don't move existing files.** The brief suggests a `backend/` folder, but moving the files would break the PyInstaller spec, imports and the desktop app. The current folder becomes the backend.
2. **Add new routes; leave the old ones alone.** New `/api/v2/*` routes live in a new blueprint. The old UI and routes stay working at `/`, and the new UI is served at `/studio`. The old UI is retired only once the new one does everything it does.
3. **Persistent jobs.** A new `studio.db` stores projects, media, versions and jobs (`Queued → Validating → Scheduled → Processing → Completed / Failed / Cancelled`). A worker re-queues interrupted jobs on start-up. The existing processors run as the job steps, unchanged.
4. **Non-destructive storage.** Each project gets its own folder: `originals/` (read-only copies), `versions/`, `exports/` and `plan.json`. Every output gets a unique name.
5. **Analysis built honestly.** Phase 2–3 add OpenCV/ffprobe checks: exposure and clipping, colour cast, blur (Laplacian variance), resolution, faces, silence, loudness (ebur128), scene changes (FFmpeg `scdet`) and shake estimation. OCR, object detection, text-to-video and image-to-image are shown as **"Not available"** until a real model is added.
6. **Model Center** shows only the availability checks that exist, plus file presence and sizes the app can verify. It has no install buttons until download functions exist.
7. **Security baseline**, added in Phase 1 alongside the new routes:
   - a secret key generated per installation and stored outside the source code
   - `login_required` on all `/api/v2` routes
   - CSRF token plus a same-origin check
   - Socket.IO CORS limited to the app's own origin
   - provider keys stored on the backend (Windows Credential Manager via `keyring`) and never sent back to the browser
   - only server-side IDs accepted, never client-supplied file paths
8. **Socket events.** The existing event names stay the same. The new jobs system adds `studio:job` with the payload `{id, status, progress, step, output, error}`.

---

## 10. Staged plan (matches the brief's milestones)

| Phase | Scope | Exit condition |
|---|---|---|
| 0 | This audit | Approved by the owner |
| 1 | git + `.gitignore`; Vite app; design tokens; app shell; 8 routed screens with empty/loading/error states; `/studio` served by Flask; secret-key/CSRF/CORS baseline; complete `requirements.txt` | All screens navigable; `tsc` and `vite build` pass; the old UI still works |
| 2 | Image Studio: upload into a project, analysis, editable plan, before/after, apply as a new version, export | One real image goes through end to end with the original unchanged |
| 3 | Video Studio: player, timeline wired to the existing auto-cut, captions and export, video analysis, presets (YouTube, Reels, Podcast and so on) | One real video goes through end to end |
| 4 | AI Generator: unified UI over SD, DALL·E, slideshow, Ken Burns, CogVideoX and Kling; unavailable modes clearly labelled; keys stored on the backend; unique output names | One configured provider generates and saves |
| 5 | Projects, persistent queue (cancel/retry/restart recovery), Model Center | Jobs and projects survive a restart |
| 6 | Regression and security tests, production build served by Flask, packaging | Test report and list of known issues |

---

## 11. Files to preserve and expected changes

**Not modified:**
- `processors.py`, `generator.py`, `engine.py`, `preset_manager.py`
- `app.py`, `main.py` (the desktop app)
- `templates/*.html`, `static/js/i18n.js`
- `build/*`, `dist/*`, `aikinz_users.db`
- If a bug fix is needed in a processor (for example S2), it will be a minimal change made with your approval.

**Modified (small additions only):**
- `web_server.py`: register the new blueprint, load the secret key from config, tighten CORS, fix the disconnect-cancel behaviour (D4), and fix the GEN_DIR overwrites (D1)
- `requirements.txt`

**New:** `frontend/`, `studio_api/`, `docs/`, `.gitignore`, and tests.

**Likely breaking changes:**
- Changing the secret key logs out existing sessions once.
- Tightening CORS blocks any non-local page from calling the API. That is intended.
- With unique output names in GEN_DIR, the old UI receives new file names. It already reads names from the response, so it should keep working.

---

## 12. Decisions needed from the product owner

1. **Git location.** Recommended: start a new repo inside `video_editor/` with a `.gitignore`. The alternative is to move the code into the existing empty repo at `AI-Kinz-Project/AI-Kinz-Project/`.
2. **Accounts.** Keep login/register (multi-user) or switch to a single local profile? The brief's "local-first" points to a single profile. The current code has accounts.
3. **Old UI.** Keep it at `/` until the new UI does everything it does (recommended)?
4. **Desktop PyQt app.** Freeze it as it is (recommended), or plan to retire it once the web studio is wrapped as a desktop app?
5. **Starter ZIP.** If the React starter ZIP mentioned in the brief exists, please supply it. Otherwise Phase 1 starts from a fresh Vite template.
