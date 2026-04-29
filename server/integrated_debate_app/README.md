# Integrated Debate App

This package contains the backend API server and orchestration layer for Your Private Debate Coach.

## Entry Point

Start the backend from the repository root:

```powershell
.\.venv\Scripts\python.exe -u server\run_debate_showcase.py --host 127.0.0.1 --port 8780
```

## Main APIs

- `POST /api/opening`
- `POST /api/transcribe`
- `POST /api/free-debate`
- `POST /api/closing`
- `POST /api/report-analysis`
- `GET /api/health`
- `GET /media/*`
- `GET /avatar-assets/*`

## Local Configuration

The backend reads provider settings from environment variables and local config files, including:

```text
server/free_debate_system/config.local.json
server/closing_statement_system/model_config.json
server/tactical_analysis/model_config.json
```

Generated media, reports, diagnostics, and intermediate files are written under `server/integrated_debate_app/runtime/`, which is ignored by Git.
