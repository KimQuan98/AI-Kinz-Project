# AI Kinz Editor: Project Report and Review Request

**Status:** Working prototype, paused since early June 2026. We are about to restart development.
**Ask for the reviewer:** Please review the product, the architecture and the plan below and suggest improvements. The questions we most want answered are listed at the end.

---

## 1. What the product is

AI Kinz Editor is a **local-first, automatic image and video editor**. The user drops in photos, videos or audio, picks what they want fixed (or picks a preset), and the app does the edits by itself in a batch queue. It also **generates** new content: AI images, and slideshow videos with motion, transitions and music picked to match the images.

Everything runs on the user's own machine. Only the optional cloud AI features (DALL·E 3, Kling, the Deezer music search) send data to an outside service.

**Target user (current assumption):** content creators and small businesses who want quick, good-enough edits without learning a professional editor.

---

## 2. Current architecture

There are two front ends that share one processing core.

| Layer | Technology | Files |
|---|---|---|
| Desktop app | PyQt6, packaged with PyInstaller (Windows x64, v1.0.0), Inno Setup installer script | `main.py`, `app.py`, `build/` |
| Web app | Flask + Flask-SocketIO (live progress), Flask-Login, single-page HTML/JS UI (~7,600 lines), interface in several languages | `web_server.py`, `templates/`, `static/js/i18n.js` |
| Accounts | SQLite user table, passwords hashed with Werkzeug | `auth.py`, `aikinz_users.db` |
| Job engine | Job queue, media-type detection, one worker thread per job; each job runs a chain of steps, and each step writes a temp file that the next step reads | `engine.py` (desktop), queue logic inside `web_server.py` (web) |
| Processing | FFmpeg (bundled via imageio-ffmpeg), OpenCV, Pillow, NumPy/SciPy, pydub | `processors.py` |
| AI models | Whisper "base" (captions), rembg/U2Net (background removal), Real-ESRGAN x4 via spandrel (upscaling), OpenCV Haar cascade (face detection) | `processors.py` |
| Generation | DALL·E 3 (OpenAI API), Stable Diffusion (local, diffusers), CogVideoX (local), Kling (cloud API), FFmpeg slideshow builder | `generator.py` |
| Presets | Built-in presets plus user-saved presets stored as JSON | `preset_manager.py` |

**Storage:** uploads go to the system temp folder; results go to `~/Desktop/aikinz_output` and `~/Desktop/aikinz_gen`.

---

## 3. Features that already work

### 3.1 Automatic batch editing

**Video** (steps run in this order, each one optional):
remove silence → normalize loudness (EBU R128 `loudnorm`) → reduce noise → auto white balance → stabilize (FFmpeg `vidstab`, 2-pass) → blur faces → auto-crop to an aspect ratio → AI subtitles (Whisper).
Also available: trim, resize, change speed, rotate, mute, set volume, extract audio, fade audio in/out, colour filters, watermark, export as GIF, burn in a subtitle file, low-resolution preview copies ("proxies").

**Image:** auto white balance → auto retouch → remove background → blur faces → auto-crop → upscale. Also: sharpen and text overlay.

**Audio:** reduce noise, normalize loudness, and lower background music automatically while someone speaks ("ducking").

### 3.2 AI generation
- Text-to-image with DALL·E 3 or local Stable Diffusion.
- Slideshow video from images: crossfade transitions (FFmpeg `xfade`), optional slow pan-and-zoom on each slide, and a motion style read from a text prompt.
- Automatic music: the colour and brightness of the images are turned into a "mood", which is used to search Deezer for a matching track.
- Pause, resume and cancel while generating.

### 3.3 Timeline editor (web app only)
Import clips, automatic cutting at silences (adjustable threshold, minimum silence length and padding), auto captions, merging several videos, and export.

---

## 4. Known gaps and problems

1. **Text-to-video is not connected.** The CogVideoX and Kling functions exist in `generator.py`, but the web API does not offer them as modes yet.
2. **Two front ends drift apart.** The desktop app and the web app each have their own job queue and step list. The web app received newer features, and the desktop build (May 24) is now older than the code (June 1–3).
3. **Security:**
   - The Flask secret key is hard-coded.
   - The user's API keys are sent from the browser with each request.
   - There is no limit on upload size or file type beyond the extension.
   - Most routes are protected, but not all of them.
4. **No version control:** the editor's code is not committed to git yet.
5. **No tests and no documentation.** Also, `requirements.txt` lists only the desktop packages; the web, torch, diffusers and Whisper packages are missing.
6. **Simple models in places:**
   - Face detection uses Haar cascades, which miss faces at an angle.
   - "Mood" detection only looks at colour and brightness.
   - Whisper "base" is slow on CPU and not very accurate.
7. **Scaling:** each job runs in a background thread inside the web server process. Running heavy models (Stable Diffusion, CogVideoX, Whisper) at the same time can run out of GPU memory. Jobs are lost if the server restarts.
8. **Many full re-encodes:** every step re-encodes the whole video, so quality drops and time grows with each step.

---

## 5. What we plan to build next (draft roadmap)

**Phase 1: Stabilize**
- Put the code in git and write a README.
- Complete `requirements.txt`.
- Move the secret key and API keys to environment variables or a config file.
- Make a fresh build and run a smoke test of every feature.

**Phase 2: One core**
- Pull the job engine and step pipeline into one shared module that both the desktop and web apps use.
- Consider making the web UI the only interface, wrapped as a desktop app.

**Phase 3: Finish features**
- Connect CogVideoX and Kling text-to-video.
- Better face detection (for example MediaPipe or YuNet).
- faster-whisper for captions.

**Phase 4: "Auto edit" intelligence**
- A one-click "make this good" mode that analyses the clip and chooses the steps by itself (for example: detect shaky footage → stabilize; detect low loudness → normalize).
- Smart highlight reels from long videos.
- Beat-synced cuts to the music.

**Phase 5: Distribution**
- An installer with optional model downloads, so the base install is smaller than the current 255 MB zip.
- Possibly a hosted version.

---

## 6. Questions for the reviewer

1. **Architecture:** Should we keep both a PyQt desktop app and a Flask web app, or merge them into one? If we merge, what is the best approach for a local-first AI app: Flask plus a desktop wrapper (pywebview, Tauri, Electron), or something else?
2. **Job processing:** Is a proper task queue (for example RQ, Celery or Huey, or a simple SQLite-backed queue) worth it for a local app? How should we schedule GPU-heavy models so that two of them don't run at once?
3. **Video pipeline:** How can we chain many steps without re-encoding after each one? For example, by building one combined FFmpeg filter graph, or by using lossless intermediate files.
4. **Automatic editing:** What signals and techniques would you use for a real "auto edit" mode that decides by itself which edits a clip needs? Examples: scene detection, speech and silence, motion and shake measurement, aesthetic scoring, beat detection.
5. **Model choices (late 2026):** Which open models would you recommend for captions, face detection, background removal, upscaling and local text-to-video, given consumer GPUs and CPU-only machines?
6. **Security and privacy:** What else is needed before other people use the web version, especially for logins, API key handling and uploaded files?
7. **Product:** Which features would matter most to creators? What is missing compared with tools such as CapCut's auto features or Descript?
8. **Packaging:** What is the best way to ship a Python app with large optional AI models on Windows, so the first download stays small?
9. Anything else in this plan that looks wrong, risky or overbuilt.
