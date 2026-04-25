# Local Debug Bundle

This folder is a self-contained local debug package for the Debate Agent project.

It is intended for collaborators who need to run the frontend and backend locally for debugging.

## Included

- Python backend entry: `run_debate_showcase.py`
- Frontend source: `web/`
- Backend/source modules:
  - `integrated_debate_app/`
  - `speech_tools/`
  - `自由辩论攻防系统/`
  - `开篇立论系统/`
  - `总结陈词系统/`
  - `战术分析模块/`
  - `视频/`
  - `论据库/`

## Not Included

- `.venv`
- `web/node_modules`
- runtime logs/artifacts
- real API keys

## Requirements

- Python 3.11+
- Node.js 18+
- `ffmpeg` available in PATH, or set `FFMPEG_PATH`

## Quick Start

### 1. Create a Python virtual environment

```powershell
cd local_debug_bundle_20260425
python -m venv .venv
\.venv\Scripts\Activate.ps1
pip install -r requirements-local-debug.txt
pip install -r 开篇立论系统\debate_opening_agent\requirements.txt
pip install -r 战术分析模块\requirements.txt
```

### 2. Fill local config files

Edit these files and replace placeholder keys:

- `自由辩论攻防系统/config.local.json`
- `总结陈词系统/model_config.json`
- `战术分析模块/model_config.json`

Optional:

- `开篇立论系统/debate_opening_agent/.env.example`

### 3. Install frontend dependencies

```powershell
cd web
cmd /c npm.cmd install
```

### 4. Start backend

From the bundle root:

```powershell
.\.venv\Scripts\python.exe -u run_debate_showcase.py --host 127.0.0.1 --port 8780
```

### 5. Start frontend

In another terminal:

```powershell
cd web
cmd /c npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

### 6. Open in browser

```text
http://127.0.0.1:5173/
```

## Notes

- Frontend proxies `/api`, `/media`, and `/avatar-assets` to `http://127.0.0.1:8780`.
- If audio transcription fails for uploaded `webm`, install `ffmpeg`.
- The default TTS voice in this bundle is the male voice `Ethan`.
- If you use Python 3.13+, install `legacy-cgi` or always launch the backend via `.\.venv\Scripts\python.exe`.
