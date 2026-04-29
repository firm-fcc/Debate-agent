# Your Private Debate Coach

Your Private Debate Coach is a full-stack debate simulation application. It lets a user debate against an LLM-powered digital opponent, speak by voice, hear synthesized opponent speech, and receive a tactical analysis report after the match.

## Features

- End-to-end debate flow: opening statement, free debate, closing statement, and final tactical report.
- React + Vite frontend for the live debate room, transcript stream, timers, digital avatar stage, and report view.
- Python backend that orchestrates LLM agents, speech transcription, speech synthesis, avatar media, and tactical analysis.
- Browser speech recognition with backend audio transcription fallback.
- Local runtime isolation for generated audio, video, transcripts, session files, diagnostics, and reports.

## Project Structure

```text
Your Private Debate Coach/
|-- server/                       # Python backend and debate agent modules
|   |-- integrated_debate_app/     # API server and orchestration layer
|   |-- opening_statement_system/  # Opening statement agent
|   |-- free_debate_system/        # Free debate agent, prompts, and strategies
|   |-- closing_statement_system/  # Closing statement pipeline
|   |-- tactical_analysis/         # Tactical analysis pipeline and prompts
|   |-- speech_tools/              # Speech-to-text and text-to-speech utilities
|   |-- evidence_library/          # Debate evidence library
|   |-- videos/                    # Digital avatar source videos
|   `-- run_debate_showcase.py     # Backend entry point
|-- web/                           # React frontend
|-- scripts/                       # Local startup scripts
`-- README.md
```

## Requirements

- Python 3.11 or newer.
- Node.js 18 or newer.
- `pnpm` 8 or newer.
- `ffmpeg` available in `PATH`, or set `FFMPEG_PATH`.
- Valid API keys for the configured LLM and speech providers.

## Configuration

Create local config files from the examples and fill in real credentials:

```powershell
Copy-Item server\free_debate_system\config.example.json server\free_debate_system\config.local.json
Copy-Item server\closing_statement_system\model_config.example.json server\closing_statement_system\model_config.json
Copy-Item server\tactical_analysis\model_config.example.json server\tactical_analysis\model_config.json
```

Optional opening-agent credentials can be placed in:

```text
server/opening_statement_system/debate_opening_agent/.env
```

Local secrets and runtime artifacts are ignored by Git.

## Installation

Create one Python virtual environment at the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r server\requirements.txt
pip install -r server\opening_statement_system\debate_opening_agent\requirements.txt
pip install -r server\tactical_analysis\requirements.txt
```

Install frontend dependencies:

```powershell
cd web
pnpm install
```

## Running Locally

Start the backend from the project root:

```powershell
.\.venv\Scripts\python.exe -u server\run_debate_showcase.py --host 127.0.0.1 --port 8780
```

Or use the helper script:

```powershell
.\scripts\start_backend.ps1
```

Start the frontend in another terminal:

```powershell
cd web
pnpm exec vite --host 127.0.0.1 --port 5173
```

Or use the helper script:

```powershell
.\scripts\start_frontend.ps1
```

Open:

```text
http://127.0.0.1:5173/
```

The frontend proxies `/api`, `/media`, and `/avatar-assets` to `http://127.0.0.1:8780`.

## Runtime Artifacts

The following files are generated locally and should not be committed:

- `server/integrated_debate_app/runtime/`
- `server/free_debate_system/sessions/`
- `server/free_debate_system/argument.json`
- `server/free_debate_system/argument_selection_manifest.json`
- `web/dist/`
- `web/node_modules/`
- `web/*.tsbuildinfo`
- local config files such as `config.local.json`, `model_config.json`, `tactical_config.json`, and `.env`

## Troubleshooting

- If uploaded audio cannot be transcribed, confirm `ffmpeg` is installed and available through `FFMPEG_PATH` or `PATH`.
- If the backend reports missing model configuration, verify the local config files listed above.
- If the frontend cannot reach the backend, confirm the backend is running on `127.0.0.1:8780`.
- If using Python 3.13 or newer, install `legacy-cgi` or run the backend through the project root virtual environment.
