# AI Kinz Studio — frontend

React 19 + TypeScript (strict) + Vite. It is served by Flask at `/studio`.

## Production build

```powershell
npm install
npm run build        # type-check + build into ../static/studio/
```

Then start the server (`..\.venv\Scripts\python ..\web_server.py`) and open http://127.0.0.1:5000/studio.

## Development (hot reload)

```powershell
$env:AIKINZ_DEV = "1"; ..\.venv\Scripts\python ..\web_server.py   # terminal 1: allows the Vite origin
npm run dev                                                        # terminal 2: http://localhost:5173/studio/
```

Vite forwards `/api`, `/socket.io` and the login pages to Flask.

## Structure

| Path | Purpose |
|---|---|
| `src/app/` | Router, app context (current user, socket status) |
| `src/layouts/` | App shell: sidebar and top bar |
| `src/pages/` | The 8 screens |
| `src/components/` | Shared UI: buttons, cards, badges, states, dialogs, upload, studio workspace |
| `src/features/image/` | Image Studio: analysis panel, plan editor, preview/compare, versions, export, generative |
| `src/lib/` | Plain helpers (formatting, project paths) |
| `src/services/` | `api.ts` (all calls to `/api/v2`, CSRF), `socket.ts` (`studio:job` events) |
| `src/types/` | API types matching `studio_api/api.py` |
| `src/styles/` | Design tokens and global styles |

Fonts (Inter) and icons (lucide) are bundled into the build, so the Studio needs no CDN and works offline.
