# AI Kinz

A local-first AI image and video editor. It automatically fixes, edits and generates media on your own machine.

The repository currently contains:

| Part | What it is | Entry point |
|---|---|---|
| **Web app (v1)** | Flask web app: batch editing, AI generation, timeline editor | `python web_server.py` → http://127.0.0.1:5000/ |
| **AI Kinz Studio 2.0** *(in development)* | New React + TypeScript interface served at `/studio` | see `docs/PHASE1_PLAN.md` |
| **Desktop app (v1.0, frozen)** | PyQt6 desktop editor, packaged with PyInstaller | `python main.py`, build with `build/build.ps1` |

The processing engine (`processors.py`, `generator.py`) is shared by all three.

## Quick start (Windows)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python web_server.py
```

Open http://127.0.0.1:5000/, register a local account and sign in.

Optional local AI models (several GB: Stable Diffusion, CogVideoX, Whisper, Real-ESRGAN) are listed in `requirements-ai.txt`.

## Where data is stored

| Data | Location |
|---|---|
| Installation secret and Studio database | `%USERPROFILE%\.aikinz\` (or the folder in `AIKINZ_DATA_DIR`) |
| Presets | `%USERPROFILE%\.aikinz\presets.json` |
| Old web app outputs | `Desktop\aikinz_output\user_<id>\` and `Desktop\aikinz_gen\user_<id>\` |

None of these are committed to git.

## Documentation

- `docs/PHASE0_AUDIT.md`: audit of the existing codebase
- `docs/PHASE1_PLAN.md`: approved Phase 1 plan, with amendments
- `docs/PROJECT_REPORT.md`: original project report

## Licence

No licence has been chosen yet. All rights are reserved by the owner until a licence is added.
