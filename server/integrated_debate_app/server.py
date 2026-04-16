from __future__ import annotations

import argparse
import cgi
import json
import mimetypes
import os
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from .config import RUNTIME_DIR, STATIC_DIR, VIDEOS_DIR, ensure_runtime_dirs
from .orchestrator import ensure_showcase_ready, generate_opening_package, run_free_debate_turn_package


class DebateShowcaseHandler(BaseHTTPRequestHandler):
    server_version = "DebateShowcase/1.0"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        if path in {"/", "/index.html"}:
            self._serve_file(STATIC_DIR / "index.html")
            return
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if path == "/api/health":
            self._send_json({"ok": True, "mode": "live"})
            return
        if path.startswith("/static/"):
            self._serve_under_root(STATIC_DIR, path.removeprefix("/static/"))
            return
        if path.startswith("/media/"):
            self._serve_under_root(RUNTIME_DIR, path.removeprefix("/media/"))
            return
        if path.startswith("/assets/"):
            self._serve_under_root(VIDEOS_DIR, path.removeprefix("/assets/"))
            return

        self._send_json({"ok": False, "error": "Not found"}, status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path == "/api/opening":
                self._handle_opening()
                return
            if path == "/api/free-debate":
                self._handle_free_debate()
                return
            self._send_json({"ok": False, "error": "Not found"}, status=404)
        except Exception as exc:
            traceback.print_exc()
            self._send_json({"ok": False, "error": str(exc)}, status=500)

    def _handle_opening(self) -> None:
        payload = self._read_json_body()
        result = generate_opening_package(
            motion=str(payload.get("motion", "")),
            side=str(payload.get("side", "pro")),
            voice=str(payload.get("voice", "Cherry")),
        )
        self._send_json(result)

    def _handle_free_debate(self) -> None:
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type:
            raise ValueError("自由辩论接口需要 multipart/form-data。")

        form = cgi.FieldStorage(
            fp=self.rfile,
            headers=self.headers,
            environ={
                "REQUEST_METHOD": "POST",
                "CONTENT_TYPE": content_type,
                "CONTENT_LENGTH": self.headers.get("Content-Length", "0"),
            },
            keep_blank_values=True,
        )

        audio_bytes: bytes | None = None
        audio_filename: str | None = None
        audio_field = form["audio"] if "audio" in form else None
        if audio_field is not None and getattr(audio_field, "file", None) and getattr(audio_field, "filename", None):
            audio_bytes = audio_field.file.read()
            audio_filename = audio_field.filename

        constraints_raw = form.getvalue("constraints_json", "")
        constraints: dict[str, Any] = {}
        if constraints_raw:
            constraints = json.loads(constraints_raw)

        history_raw = form.getvalue("history_json", "")
        history: list[dict[str, Any]] | None = None
        if history_raw:
            history = json.loads(history_raw)

        target_length_raw = str(form.getvalue("target_length", "")).strip()
        target_length = int(target_length_raw) if target_length_raw else None

        result = run_free_debate_turn_package(
            session_id=str(form.getvalue("session_id", "")),
            topic=str(form.getvalue("topic", "")),
            side=str(form.getvalue("side", "pro")),
            voice=str(form.getvalue("voice", "Cherry")),
            debate_format=str(form.getvalue("debate_format", "free_debate")),
            tone=str(form.getvalue("tone", "firm")),
            target_length=target_length,
            constraints=constraints,
            audio_bytes=audio_bytes,
            audio_filename=audio_filename,
            opponent_text=str(form.getvalue("opponent_text", "")),
            history=history,
            self_last_utterance=str(form.getvalue("self_last_utterance", "") or "") or None,
        )
        self._send_json(result)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b"{}"
        payload = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(payload, dict):
            raise ValueError("JSON body 必须是对象。")
        return payload

    def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self._send_json({"ok": False, "error": "Not found"}, status=404)
            return
        content = path.read_bytes()
        content_type, _ = mimetypes.guess_type(str(path))
        self.send_response(200)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _serve_under_root(self, root: Path, relative_path: str) -> None:
        target = (root / relative_path).resolve()
        root_resolved = root.resolve()
        if root_resolved not in target.parents and target != root_resolved:
            self._send_json({"ok": False, "error": "Forbidden"}, status=403)
            return
        self._serve_file(target)


def build_server(host: str, port: int) -> ThreadingHTTPServer:
    os.environ.pop("USE_MOCK", None)
    ensure_showcase_ready()
    ensure_runtime_dirs()
    return ThreadingHTTPServer((host, port), DebateShowcaseHandler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Debate showcase app server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    server = build_server(args.host, args.port)
    print(f"Debate showcase running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
