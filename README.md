# AI Kinz

A local-first AI image and video editor. It automatically fixes, edits and generates media on your own machine.

**AI Kinz Studio 2.0** is a React + TypeScript interface served by a Flask server on your own computer:

- **Image Studio**: analyse → plan → preview → apply → versions → export.
- **Video Studio** *(Phase 3, in development)*: upload and preview, a multi-track timeline, video analysis and AI-assisted editing. Captions and audio editing are being built (M6).
- **AI Generator**: shows which generators work on this computer. Generating inside the Studio arrives in Phase 4.

The processing engine (`processors.py`, `generator.py`) sits beside the server. The original v1 web app and the PyQt desktop app were removed on 2026-12-03; they remain in the git history.

## Quick start (Windows)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python web_server.py
```

Open http://127.0.0.1:5000/ (it opens the Studio), register a local account and sign in.

Optional local AI models (several GB: Stable Diffusion, CogVideoX, Whisper, Real-ESRGAN) are listed in `requirements-ai.txt`.

## Where data is stored

| Data | Location |
|---|---|
| Installation secret, Studio database, project media, versions, exports, downloaded models | `%USERPROFILE%\.aikinz\` (or the folder in `AIKINZ_DATA_DIR`) |
| Files made by the removed v1 web app (left in place, no longer used) | `Desktop\aikinz_output\user_<id>\` and `Desktop\aikinz_gen\user_<id>\` |

None of these are committed to git.

## Documentation

- `docs/PHASE0_AUDIT.md`: audit of the existing codebase
- `docs/PHASE1_PLAN.md`, `docs/PHASE1_REPORT.md`: Phase 1 (foundation) plan and report
- `docs/PHASE2_PLAN.md`, `docs/PHASE2_REPORT.md`: Phase 2 (AI Image Studio) plan and report
- `docs/PHASE3_PLAN.md`, `docs/PHASE3_REPORT.md`, `docs/PHASE3_M5_PLAN.md`, `docs/PHASE3_M6_PLAN.md`: Phase 3 (Video Studio) plans and report
- `docs/ADVANCED_EDITING.md`: design for OCR, text removal, inpainting and generative fill
- `docs/ARCHITECTURE.md`, `docs/SECURITY.md`: how it fits together and how it is protected
- `docs/PROJECT_REPORT.md`: original project report

## Licence

No licence has been chosen yet. All rights are reserved by the owner until a licence is added.
