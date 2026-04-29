# Your Private Debate Coach Frontend

React + Vite frontend for the live debate room, digital avatar stage, transcript stream, timers, model configuration panel, and tactical report view.

## Scripts

```powershell
pnpm install
pnpm exec vite --host 127.0.0.1 --port 5173
pnpm run build
```

During local development, Vite proxies `/api`, `/media`, and `/avatar-assets` to the backend at `http://127.0.0.1:8780`.
