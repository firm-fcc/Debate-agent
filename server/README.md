# Your Private Debate Coach Backend

This directory contains the Python backend for Your Private Debate Coach, including the API server, debate-agent pipelines, speech utilities, avatar media assets, and tactical analysis modules.

## Run

From the repository root:

```powershell
.\.venv\Scripts\python.exe -u server\run_debate_showcase.py --host 127.0.0.1 --port 8780
```

The backend exposes `/api/*`, `/media/*`, and `/avatar-assets/*`. Generated files are written to `server/integrated_debate_app/runtime/` and are ignored by Git.
