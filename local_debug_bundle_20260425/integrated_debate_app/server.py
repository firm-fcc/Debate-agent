from __future__ import annotations

import argparse
import json
import mimetypes
import os
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

try:
    import cgi
except ModuleNotFoundError:
    try:
        import legacy_cgi as cgi
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "缺少 cgi 兼容模块。Python 3.13+ 请先安装 legacy-cgi，或使用 local_debug_bundle_20260425/.venv 中的解释器启动后端。"
        ) from exc

from .config import RUNTIME_DIR, VIDEOS_DIR, ensure_runtime_dirs
from .orchestrator import (
    ensure_showcase_ready,
    generate_closing_package,
    generate_opening_package,
    run_free_debate_turn_package,
    transcribe_uploaded_audio_package,
)
from .report_analysis import generate_report_analysis, generate_report_debug


class DebateShowcaseHandler(BaseHTTPRequestHandler):
    server_version = "DebateShowcase/1.0"
    file_chunk_size = 64 * 1024

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        if path in {"/", "/index.html"}:
            self._send_json(
                {
                    "ok": True,
                    "message": "Frontend static files are served from web/dist; this backend now exposes APIs and media only.",
                }
            )
            return
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if path == "/api/health":
            self._send_json({"ok": True, "mode": "live"})
            return
        if path.startswith("/media/"):
            self._serve_under_root(RUNTIME_DIR, path.removeprefix("/media/"))
            return
        if path.startswith("/avatar-assets/"):
            self._serve_under_root(VIDEOS_DIR, path.removeprefix("/avatar-assets/"))
            return

        self._send_json({"ok": False, "error": "Not found"}, status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path == "/api/opening":
                self._handle_opening()
                return
            if path == "/api/transcribe":
                self._handle_transcribe()
                return
            if path == "/api/free-debate":
                self._handle_free_debate()
                return
            if path == "/api/closing":
                self._handle_closing()
                return
            if path == "/api/report-analysis":
                self._handle_report_analysis()
                return
            if path == "/api/report-debug":
                self._handle_report_debug()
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
            session_id=str(payload.get("session_id", "")) or None,
        )
        self._send_json(result)

    def _handle_transcribe(self) -> None:
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type:
            raise ValueError("语音转写接口需要 multipart/form-data。")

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

        audio_field = form["audio"] if "audio" in form else None
        if audio_field is None or not getattr(audio_field, "file", None):
            raise ValueError("语音转写接口缺少 audio 文件。")

        audio_bytes = audio_field.file.read()
        result = transcribe_uploaded_audio_package(
            session_id=str(form.getvalue("session_id", "") or "") or None,
            audio_bytes=audio_bytes,
            audio_filename=getattr(audio_field, "filename", None),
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

    def _handle_closing(self) -> None:
        payload = self._read_json_body()
        result = generate_closing_package(
            session_id=str(payload.get("session_id", "")),
            topic=str(payload.get("topic", "")),
            side=str(payload.get("side", "pro")),
            voice=str(payload.get("voice", "Cherry")),
            opening_result=payload.get("opening_result") if isinstance(payload.get("opening_result"), dict) else None,
            session_file=str(payload.get("session_file", "")) or None,
            history=payload.get("history") if isinstance(payload.get("history"), list) else None,
            target_length=int(payload.get("target_length", 450) or 450),
            tone=str(payload.get("tone", "firm")),
            constraints=payload.get("constraints") if isinstance(payload.get("constraints"), dict) else None,
        )
        self._send_json(result)

    def _handle_report_analysis(self) -> None:
        payload = self._read_json_body()
        result = generate_report_analysis(payload)
        self._send_json(result)

    def _handle_report_debug(self) -> None:
        payload = self._read_json_body()
        result = generate_report_debug(payload)
        self._send_json(result)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b"{}"
        payload = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(payload, dict):
            raise ValueError("JSON body 必须是对象。")
        return payload

    def _send_cors_headers(self) -> None:
        origin = self.headers.get("Origin", "").strip() or "*"
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, Range")
        self.send_header("Access-Control-Expose-Headers", "Content-Length, Content-Range, Accept-Ranges")

    def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _parse_byte_range(self, file_size: int) -> tuple[int, int] | None:
        range_header = self.headers.get("Range", "").strip()
        if not range_header or not range_header.startswith("bytes="):
            return None

        byte_range = range_header.removeprefix("bytes=").split(",", 1)[0].strip()
        if "-" not in byte_range:
            return None

        start_raw, end_raw = byte_range.split("-", 1)
        try:
            if not start_raw:
                suffix_length = int(end_raw)
                if suffix_length <= 0:
                    raise ValueError
                start = max(file_size - suffix_length, 0)
                end = file_size - 1
            else:
                start = int(start_raw)
                end = file_size - 1 if not end_raw else int(end_raw)
        except ValueError:
            return None

        if start < 0 or start >= file_size:
            raise ValueError("range_start_out_of_bounds")

        end = min(end, file_size - 1)
        if end < start:
            raise ValueError("range_end_before_start")

        return start, end

    def _serve_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self._send_json({"ok": False, "error": "Not found"}, status=404)
            return

        file_size = path.stat().st_size
        content_type, _ = mimetypes.guess_type(str(path))
        try:
            byte_range = self._parse_byte_range(file_size)
        except ValueError:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{file_size}")
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            return

        start = 0
        end = file_size - 1
        status_code = 200

        if byte_range is not None:
            start, end = byte_range
            status_code = 206

        content_length = end - start + 1
        self.send_response(status_code)
        self._send_cors_headers()
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(content_length))
        self.send_header("Accept-Ranges", "bytes")
        if status_code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()

        with path.open("rb") as file_obj:
            file_obj.seek(start)
            remaining = content_length
            while remaining > 0:
                chunk = file_obj.read(min(self.file_chunk_size, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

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
