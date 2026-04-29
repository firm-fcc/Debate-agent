from __future__ import annotations

import asyncio
import base64
import http.client
import inspect
import io
import json
import math
import os
import re
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import websockets


DEFAULT_REALTIME_URL = "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"
DEFAULT_HTTP_API_URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
DEFAULT_TTS_MODEL = "qwen3-tts-instruct-flash"
DEFAULT_ASR_MODEL = "qwen3-asr-flash-realtime-2026-02-10"
DEFAULT_TTS_SAMPLE_RATE = 24000
DEFAULT_ASR_SAMPLE_RATE = 16000
DEFAULT_TTS_FRAGMENT_BYTE_LIMIT = 580
DEFAULT_MOCK_TRANSCRIPT = "This is a mock speech transcript for testing."
PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOCAL_CONFIG_PATH = PROJECT_ROOT / "free_debate_system" / "config.local.json"
ASR_MODEL_ALIASES = {
    "qwen3-asr-flash-2026-02-10": "qwen3-asr-flash-realtime-2026-02-10",
    "qwen3-asr-flash": "qwen3-asr-flash-realtime",
}


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


DEFAULT_HTTP_TIMEOUT_SEC = _env_float("DASHSCOPE_HTTP_TIMEOUT_SEC", 180.0)
DEFAULT_DOWNLOAD_TIMEOUT_SEC = _env_float("DASHSCOPE_DOWNLOAD_TIMEOUT_SEC", 180.0)
DEFAULT_WS_OPEN_TIMEOUT_SEC = _env_float("DASHSCOPE_WS_OPEN_TIMEOUT_SEC", 45.0)
DEFAULT_WS_RECV_TIMEOUT_SEC = _env_float("DASHSCOPE_WS_RECV_TIMEOUT_SEC", 180.0)
DEFAULT_SPEECH_MAX_RETRIES = _env_int("DASHSCOPE_MAX_RETRIES", 2)


@dataclass
class TextToSpeechResult:
    text: str
    wav_path: str
    pcm_path: str
    duration_sec: float
    sample_rate: int
    voice: str
    provider: str


@dataclass
class SpeechToTextResult:
    text: str
    transcript_path: str | None
    audio_path: str
    duration_sec: float
    sample_rate: int
    provider: str


def _event_id(prefix: str = "event") -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def _use_mock() -> bool:
    return os.environ.get("USE_MOCK") == "1"


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _normalize_wav_output_path(output_path: str | os.PathLike[str]) -> tuple[Path, Path]:
    wav_path = Path(output_path)
    if wav_path.suffix.lower() != ".wav":
        wav_path = wav_path.with_suffix(".wav")
    pcm_path = wav_path.with_suffix(".pcm")
    _ensure_parent(wav_path)
    return wav_path.resolve(), pcm_path.resolve()


def _write_pcm_and_wav(pcm_bytes: bytes, wav_path: Path, pcm_path: Path, sample_rate: int) -> None:
    _ensure_parent(wav_path)
    pcm_path.write_bytes(pcm_bytes)
    with wave.open(str(wav_path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_bytes)


def _make_mock_pcm(duration_sec: float, sample_rate: int) -> bytes:
    frame_count = max(1, int(duration_sec * sample_rate))
    samples = [int(1400 * math.sin(2.0 * math.pi * 440.0 * i / sample_rate)) for i in range(frame_count)]
    return struct.pack("<" + "h" * len(samples), *samples)


def _tts_size(text: str) -> int:
    return len(text.encode("utf-8"))


def _hard_split_text(text: str, limit: int) -> list[str]:
    fragments: list[str] = []
    current = ""
    for char in text:
        if not current:
            current = char
            continue
        candidate = current + char
        if _tts_size(candidate) <= limit:
            current = candidate
        else:
            fragments.append(current.strip())
            current = char
    if current.strip():
        fragments.append(current.strip())
    return fragments


def _split_text_for_tts(text: str, limit: int = DEFAULT_TTS_FRAGMENT_BYTE_LIMIT) -> list[str]:
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return []
    if _tts_size(normalized) <= limit:
        return [normalized]

    fragments: list[str] = []
    current = ""
    pieces = re.split(r"(?<=[。！？；;.!?\n])", normalized)

    for piece in pieces:
        candidate = piece.strip()
        if not candidate:
            continue
        if _tts_size(candidate) > limit:
            if current:
                fragments.append(current.strip())
                current = ""
            fragments.extend(_hard_split_text(candidate, limit))
            continue
        if not current:
            current = candidate
            continue
        if _tts_size(current + candidate) <= limit:
            current += candidate
        else:
            fragments.append(current.strip())
            current = candidate

    if current:
        fragments.append(current.strip())
    return fragments


def _load_local_config() -> dict[str, Any]:
    if not LOCAL_CONFIG_PATH.exists():
        return {}
    try:
        payload = json.loads(LOCAL_CONFIG_PATH.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _load_api_key(explicit_key: str | None = None) -> str:
    local_cfg = _load_local_config()
    key = (
        explicit_key
        or os.environ.get("DASHSCOPE_API_KEY")
        or os.environ.get("ALIYUN_API_KEY")
        or local_cfg.get("DASHSCOPE_API_KEY")
        or local_cfg.get("ALIYUN_API_KEY")
        or ""
    ).strip()
    if not key:
        raise RuntimeError("Missing DASHSCOPE_API_KEY (or ALIYUN_API_KEY) for speech synthesis/transcription.")
    return key


def _load_speech_setting(
    explicit_value: str | int | None,
    *,
    env_keys: tuple[str, ...],
    local_keys: tuple[str, ...],
    default: str | int,
) -> str | int:
    if explicit_value not in (None, ""):
        return explicit_value

    local_cfg = _load_local_config()
    for env_key in env_keys:
        value = os.environ.get(env_key)
        if value not in (None, ""):
            return value

    for local_key in local_keys:
        value = local_cfg.get(local_key)
        if value not in (None, ""):
            return value

    return default


def _normalize_asr_model_name(model: str) -> str:
    return ASR_MODEL_ALIASES.get(model, model)


def _resolve_tts_model(model: str | None) -> str:
    return str(
        _load_speech_setting(
            model,
            env_keys=("DASHSCOPE_TTS_MODEL",),
            local_keys=("DASHSCOPE_TTS_MODEL",),
            default=DEFAULT_TTS_MODEL,
        )
    ).strip()


def _resolve_asr_model(model: str | None) -> str:
    raw_model = str(
        _load_speech_setting(
            model,
            env_keys=("DASHSCOPE_ASR_MODEL",),
            local_keys=("DASHSCOPE_ASR_MODEL",),
            default=DEFAULT_ASR_MODEL,
        )
    ).strip()
    return _normalize_asr_model_name(raw_model)


def _resolve_tts_url(model: str, url: str | None) -> str:
    default_url = DEFAULT_REALTIME_URL if "realtime" in model else DEFAULT_HTTP_API_URL
    return str(
        _load_speech_setting(
            url,
            env_keys=("DASHSCOPE_TTS_URL",),
            local_keys=("DASHSCOPE_TTS_URL",),
            default=default_url,
        )
    ).strip()


def _resolve_asr_url(url: str | None) -> str:
    return str(
        _load_speech_setting(
            url,
            env_keys=("DASHSCOPE_ASR_URL",),
            local_keys=("DASHSCOPE_ASR_URL",),
            default=DEFAULT_REALTIME_URL,
        )
    ).strip()


def _connect_kwargs(headers: dict[str, str]) -> dict[str, Any]:
    signature = inspect.signature(websockets.connect)
    kwargs: dict[str, Any] = {"max_size": None}
    if "additional_headers" in signature.parameters:
        kwargs["additional_headers"] = headers
    else:
        kwargs["extra_headers"] = headers
    optional_timeouts = {
        "open_timeout": DEFAULT_WS_OPEN_TIMEOUT_SEC,
        "close_timeout": 10,
        "ping_interval": 20,
        "ping_timeout": 20,
    }
    for key, value in optional_timeouts.items():
        if key in signature.parameters:
            kwargs[key] = value
    return kwargs


async def _tts_via_dashscope_realtime(
    text: str,
    *,
    url: str,
    model: str,
    voice: str,
    sample_rate: int,
    api_key: str,
    language_type: str = "Chinese",
) -> tuple[bytes, float]:
    if not text.strip():
        raise ValueError("Text for TTS cannot be empty.")

    pcm_chunks: list[bytes] = []
    headers = {"Authorization": f"bearer {api_key}"}
    ws_url = f"{url}?model={model}"

    async with websockets.connect(ws_url, **_connect_kwargs(headers)) as websocket:
        await websocket.send(
            json.dumps(
                {
                    "event_id": _event_id(),
                    "type": "session.update",
                    "session": {
                        "voice": voice,
                        "mode": "commit",
                        "language_type": language_type,
                        "response_format": "pcm",
                        "sample_rate": sample_rate,
                    },
                },
                ensure_ascii=False,
            )
        )
        await websocket.send(
            json.dumps(
                {
                    "event_id": _event_id(),
                    "type": "input_text_buffer.append",
                    "text": text,
                },
                ensure_ascii=False,
            )
        )
        await websocket.send(json.dumps({"event_id": _event_id(), "type": "input_text_buffer.commit"}))
        await websocket.send(json.dumps({"event_id": _event_id(), "type": "session.finish"}))

        while True:
            raw_message = await asyncio.wait_for(websocket.recv(), timeout=DEFAULT_WS_RECV_TIMEOUT_SEC)
            message = json.loads(raw_message)
            event_type = str(message.get("type", ""))

            if event_type == "response.audio.delta":
                delta = str(message.get("delta", ""))
                if delta:
                    pcm_chunks.append(base64.b64decode(delta))
                continue

            if event_type == "session.finished":
                break

            if event_type == "error":
                error = message.get("error", {}) or {}
                raise RuntimeError(error.get("message", "DashScope realtime TTS request failed."))

    pcm_bytes = b"".join(pcm_chunks)
    if not pcm_bytes:
        raise RuntimeError("DashScope realtime TTS returned no audio data.")
    duration_sec = round(len(pcm_bytes) / 2 / sample_rate, 3)
    return pcm_bytes, duration_sec


def _request_json(url: str, payload: dict[str, Any], api_key: str) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=True).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    last_error: Exception | None = None
    for attempt in range(1, DEFAULT_SPEECH_MAX_RETRIES + 2):
        try:
            with urllib.request.urlopen(request, timeout=DEFAULT_HTTP_TIMEOUT_SEC) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            try:
                error_payload = json.loads(body) if body else {}
            except Exception:
                error_payload = {}
            message = error_payload.get("message") or error_payload.get("error", {}).get("message") or body or str(exc)
            if exc.code in {408, 429, 500, 502, 503, 504} and attempt <= DEFAULT_SPEECH_MAX_RETRIES:
                last_error = RuntimeError(f"DashScope HTTP request failed: HTTP {exc.code} {message}")
                time.sleep(0.8 * attempt)
                continue
            raise RuntimeError(f"DashScope HTTP request failed: HTTP {exc.code} {message}") from exc
        except (urllib.error.URLError, TimeoutError, http.client.IncompleteRead) as exc:
            last_error = exc
            if attempt <= DEFAULT_SPEECH_MAX_RETRIES:
                time.sleep(0.8 * attempt)
                continue
            raise RuntimeError(f"DashScope HTTP request failed: {exc}") from exc
    raise RuntimeError(f"DashScope HTTP request failed: {last_error}")


def _normalize_url_for_download(url: str) -> str:
    split = urllib.parse.urlsplit(url)
    path = urllib.parse.quote(urllib.parse.unquote(split.path), safe="/%")
    return urllib.parse.urlunsplit((split.scheme, split.netloc, path, split.query, split.fragment))


def _download_binary(url: str) -> bytes:
    request = urllib.request.Request(_normalize_url_for_download(url), method="GET")
    last_error: Exception | None = None
    for attempt in range(1, DEFAULT_SPEECH_MAX_RETRIES + 2):
        try:
            with urllib.request.urlopen(request, timeout=DEFAULT_DOWNLOAD_TIMEOUT_SEC) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in {408, 429, 500, 502, 503, 504} and attempt <= DEFAULT_SPEECH_MAX_RETRIES:
                time.sleep(0.8 * attempt)
                continue
            raise RuntimeError(f"Audio download failed: HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, http.client.IncompleteRead) as exc:
            last_error = exc
            if attempt <= DEFAULT_SPEECH_MAX_RETRIES:
                time.sleep(0.8 * attempt)
                continue
            raise RuntimeError(f"Audio download failed: {exc}") from exc
    raise RuntimeError(f"Audio download failed: {last_error}")


def _wav_bytes_to_pcm(wav_bytes: bytes) -> tuple[bytes, int, float]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wav_file:
        channels = wav_file.getnchannels()
        sample_width = wav_file.getsampwidth()
        sample_rate = wav_file.getframerate()
        frames = wav_file.getnframes()
        pcm_bytes = wav_file.readframes(frames)

    if channels != 1:
        raise RuntimeError(f"DashScope TTS returned unsupported channel count: {channels}")
    if sample_width != 2:
        raise RuntimeError(f"DashScope TTS returned unsupported sample width: {sample_width}")

    duration_sec = round(frames / sample_rate, 3)
    return pcm_bytes, sample_rate, duration_sec


def _tts_via_dashscope_http(
    text: str,
    *,
    url: str,
    model: str,
    voice: str,
    api_key: str,
    language_type: str = "Chinese",
) -> tuple[bytes, int, float]:
    if not text.strip():
        raise ValueError("Text for TTS cannot be empty.")

    payload = {
        "model": model,
        "input": {
            "text": text,
            "voice": voice,
            "language_type": language_type,
        },
    }
    response_payload = _request_json(url, payload, api_key)
    audio_info = response_payload.get("output", {}).get("audio", {}) or {}
    audio_url = str(audio_info.get("url", "")).strip()
    if not audio_url:
        message = response_payload.get("message") or "DashScope TTS returned no audio url."
        raise RuntimeError(message)

    wav_bytes = _download_binary(audio_url)
    return _wav_bytes_to_pcm(wav_bytes)


async def _asr_via_dashscope(
    pcm_bytes: bytes,
    *,
    url: str,
    model: str,
    language: str,
    sample_rate: int,
    api_key: str,
    chunk_size: int = 3200,
) -> str:
    if not pcm_bytes:
        raise ValueError("Audio for ASR cannot be empty.")

    headers = {
        "Authorization": f"bearer {api_key}",
        "OpenAI-Beta": "realtime=v1",
    }
    ws_url = f"{url}?model={model}"
    final_text = ""
    preview_text = ""

    async with websockets.connect(ws_url, **_connect_kwargs(headers)) as websocket:
        await websocket.send(
            json.dumps(
                {
                    "event_id": _event_id(),
                    "type": "session.update",
                    "session": {
                        "input_audio_format": "pcm",
                        "sample_rate": sample_rate,
                        "input_audio_transcription": {
                            "language": language,
                        },
                        "turn_detection": None,
                    },
                },
                ensure_ascii=False,
            )
        )

        for start in range(0, len(pcm_bytes), chunk_size):
            chunk = pcm_bytes[start : start + chunk_size]
            await websocket.send(
                json.dumps(
                    {
                        "event_id": _event_id(),
                        "type": "input_audio_buffer.append",
                        "audio": base64.b64encode(chunk).decode("ascii"),
                    }
                )
            )

        await websocket.send(json.dumps({"event_id": _event_id(), "type": "input_audio_buffer.commit"}))
        await websocket.send(json.dumps({"event_id": _event_id(), "type": "session.finish"}))

        while True:
            raw_message = await asyncio.wait_for(websocket.recv(), timeout=DEFAULT_WS_RECV_TIMEOUT_SEC)
            message = json.loads(raw_message)
            event_type = str(message.get("type", ""))

            if event_type == "conversation.item.input_audio_transcription.text":
                preview_text = f"{message.get('text', '')}{message.get('stash', '')}".strip()
                continue

            if event_type == "conversation.item.input_audio_transcription.completed":
                final_text = str(message.get("transcript", "")).strip()
                continue

            if event_type == "session.finished":
                break

            if event_type == "error":
                error = message.get("error", {}) or {}
                raise RuntimeError(error.get("message", "DashScope ASR request failed."))

    result = final_text or preview_text
    if not result:
        raise RuntimeError("DashScope ASR returned empty transcript.")
    return result


def _read_audio_as_pcm(
    audio_path: Path,
    *,
    input_audio_format: str,
    sample_rate: int,
) -> tuple[bytes, int, float]:
    fmt = input_audio_format.lower().strip()
    if fmt == "wav":
        with wave.open(str(audio_path), "rb") as wav_file:
            channels = wav_file.getnchannels()
            sample_width = wav_file.getsampwidth()
            wav_rate = wav_file.getframerate()
            frames = wav_file.getnframes()
            if channels != 1:
                raise ValueError("Only mono WAV files are supported for realtime ASR.")
            if sample_width != 2:
                raise ValueError("Only 16-bit PCM WAV files are supported for realtime ASR.")
            pcm_bytes = wav_file.readframes(frames)
        duration_sec = round(len(pcm_bytes) / 2 / wav_rate, 3)
        return pcm_bytes, wav_rate, duration_sec

    if fmt == "pcm":
        pcm_bytes = audio_path.read_bytes()
        duration_sec = round(len(pcm_bytes) / 2 / sample_rate, 3)
        return pcm_bytes, sample_rate, duration_sec

    raise ValueError(f"Unsupported input_audio_format: {input_audio_format}")


def synthesize_text_to_audio(
    text: str,
    output_path: str | os.PathLike[str],
    *,
    model: str | None = None,
    url: str | None = None,
    voice: str = "Cherry",
    sample_rate: int | None = None,
    api_key: str | None = None,
) -> TextToSpeechResult:
    wav_path, pcm_path = _normalize_wav_output_path(output_path)
    resolved_model = _resolve_tts_model(model)
    resolved_url = _resolve_tts_url(resolved_model, url)
    requested_sample_rate = int(sample_rate or DEFAULT_TTS_SAMPLE_RATE)

    if _use_mock():
        duration_sec = max(1.0, round(len("".join(text.split())) / 4.2, 3))
        pcm_bytes = _make_mock_pcm(duration_sec, requested_sample_rate)
        _write_pcm_and_wav(pcm_bytes, wav_path, pcm_path, requested_sample_rate)
        return TextToSpeechResult(
            text=text,
            wav_path=str(wav_path),
            pcm_path=str(pcm_path),
            duration_sec=duration_sec,
            sample_rate=requested_sample_rate,
            voice=voice,
            provider="mock",
        )

    resolved_api_key = _load_api_key(api_key)
    text_fragments = _split_text_for_tts(text)
    if not text_fragments:
        raise ValueError("Text for TTS cannot be empty.")

    pcm_parts: list[bytes] = []
    actual_sample_rate = requested_sample_rate

    for fragment in text_fragments:
        if "realtime" in resolved_model or resolved_url.startswith("wss://"):
            fragment_pcm, _ = asyncio.run(
                _tts_via_dashscope_realtime(
                    fragment,
                    url=resolved_url,
                    model=resolved_model,
                    voice=voice,
                    sample_rate=requested_sample_rate,
                    api_key=resolved_api_key,
                )
            )
            pcm_parts.append(fragment_pcm)
            continue

        fragment_pcm, actual_sample_rate, _ = _tts_via_dashscope_http(
            fragment,
            url=resolved_url,
            model=resolved_model,
            voice=voice,
            api_key=resolved_api_key,
        )
        pcm_parts.append(fragment_pcm)

    pcm_bytes = b"".join(pcm_parts)
    duration_sec = round(len(pcm_bytes) / 2 / actual_sample_rate, 3)
    _write_pcm_and_wav(pcm_bytes, wav_path, pcm_path, actual_sample_rate)
    return TextToSpeechResult(
        text=text,
        wav_path=str(wav_path),
        pcm_path=str(pcm_path),
        duration_sec=duration_sec,
        sample_rate=actual_sample_rate,
        voice=voice,
        provider="dashscope",
    )


def transcribe_audio_file(
    audio_path: str | os.PathLike[str],
    *,
    model: str | None = None,
    url: str | None = None,
    language: str = "zh",
    sample_rate: int = DEFAULT_ASR_SAMPLE_RATE,
    input_audio_format: str = "wav",
    transcript_path: str | os.PathLike[str] | None = None,
    api_key: str | None = None,
) -> SpeechToTextResult:
    source_path = Path(audio_path).resolve()
    resolved_model = _resolve_asr_model(model)
    resolved_url = _resolve_asr_url(url)
    pcm_bytes, detected_rate, duration_sec = _read_audio_as_pcm(
        source_path,
        input_audio_format=input_audio_format,
        sample_rate=sample_rate,
    )

    if _use_mock():
        transcript = os.environ.get("MOCK_TRANSCRIPT_TEXT", DEFAULT_MOCK_TRANSCRIPT).strip() or DEFAULT_MOCK_TRANSCRIPT
        provider = "mock"
    else:
        transcript = asyncio.run(
            _asr_via_dashscope(
                pcm_bytes,
                url=resolved_url,
                model=resolved_model,
                language=language,
                sample_rate=detected_rate,
                api_key=_load_api_key(api_key),
            )
        )
        provider = "dashscope"

    saved_transcript_path: str | None = None
    if transcript_path:
        output = Path(transcript_path).resolve()
        _ensure_parent(output)
        output.write_text(transcript, encoding="utf-8")
        saved_transcript_path = str(output)

    return SpeechToTextResult(
        text=transcript,
        transcript_path=saved_transcript_path,
        audio_path=str(source_path),
        duration_sec=duration_sec,
        sample_rate=detected_rate,
        provider=provider,
    )
