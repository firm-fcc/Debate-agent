from __future__ import annotations

import asyncio
import base64
import inspect
import json
import math
import os
import re
import struct
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import websockets


DEFAULT_REALTIME_URL = "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"
DEFAULT_TTS_MODEL = "qwen3-tts-flash-realtime"
DEFAULT_ASR_MODEL = "qwen3-asr-flash-realtime"
DEFAULT_TTS_SAMPLE_RATE = 24000
DEFAULT_ASR_SAMPLE_RATE = 16000
DEFAULT_TTS_FRAGMENT_CHAR_LIMIT = 1800
DEFAULT_MOCK_TRANSCRIPT = "这是模拟的真人语音输入，请围绕辩题继续回应。"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOCAL_CONFIG_PATH = PROJECT_ROOT / "自由辩论攻防系统" / "config.local.json"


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


def _hard_split_text(text: str, limit: int) -> list[str]:
    return [text[i : i + limit].strip() for i in range(0, len(text), limit) if text[i : i + limit].strip()]


def _split_text_for_tts(text: str, limit: int = DEFAULT_TTS_FRAGMENT_CHAR_LIMIT) -> list[str]:
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return []
    if len(normalized) <= limit:
        return [normalized]

    fragments: list[str] = []
    current = ""
    pieces = re.split(r"(?<=[。！？；;.!?\n])", normalized)

    for piece in pieces:
        candidate = piece.strip()
        if not candidate:
            continue
        if len(candidate) > limit:
            if current:
                fragments.append(current.strip())
                current = ""
            fragments.extend(_hard_split_text(candidate, limit))
            continue
        if not current:
            current = candidate
            continue
        if len(current) + len(candidate) <= limit:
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


def _connect_kwargs(headers: dict[str, str]) -> dict[str, Any]:
    signature = inspect.signature(websockets.connect)
    kwargs: dict[str, Any] = {"max_size": None}
    if "additional_headers" in signature.parameters:
        kwargs["additional_headers"] = headers
    else:
        kwargs["extra_headers"] = headers
    return kwargs


async def _tts_via_dashscope(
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
            message = json.loads(await websocket.recv())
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
                raise RuntimeError(error.get("message", "DashScope TTS request failed."))

    pcm_bytes = b"".join(pcm_chunks)
    if not pcm_bytes:
        raise RuntimeError("DashScope TTS returned no audio data.")
    duration_sec = round(len(pcm_bytes) / 2 / sample_rate, 3)
    return pcm_bytes, duration_sec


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
            message = json.loads(await websocket.recv())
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
    model: str = DEFAULT_TTS_MODEL,
    url: str = DEFAULT_REALTIME_URL,
    voice: str = "Cherry",
    sample_rate: int = DEFAULT_TTS_SAMPLE_RATE,
    api_key: str | None = None,
) -> TextToSpeechResult:
    wav_path, pcm_path = _normalize_wav_output_path(output_path)

    if _use_mock():
        duration_sec = max(1.0, round(len("".join(text.split())) / 4.2, 3))
        pcm_bytes = _make_mock_pcm(duration_sec, sample_rate)
        _write_pcm_and_wav(pcm_bytes, wav_path, pcm_path, sample_rate)
        return TextToSpeechResult(
            text=text,
            wav_path=str(wav_path),
            pcm_path=str(pcm_path),
            duration_sec=duration_sec,
            sample_rate=sample_rate,
            voice=voice,
            provider="mock",
        )

    resolved_api_key = _load_api_key(api_key)
    text_fragments = _split_text_for_tts(text)
    if not text_fragments:
        raise ValueError("Text for TTS cannot be empty.")

    pcm_parts: list[bytes] = []
    for fragment in text_fragments:
        fragment_pcm, _ = asyncio.run(
            _tts_via_dashscope(
                fragment,
                url=url,
                model=model,
                voice=voice,
                sample_rate=sample_rate,
                api_key=resolved_api_key,
            )
        )
        pcm_parts.append(fragment_pcm)

    pcm_bytes = b"".join(pcm_parts)
    duration_sec = round(len(pcm_bytes) / 2 / sample_rate, 3)
    _write_pcm_and_wav(pcm_bytes, wav_path, pcm_path, sample_rate)
    return TextToSpeechResult(
        text=text,
        wav_path=str(wav_path),
        pcm_path=str(pcm_path),
        duration_sec=duration_sec,
        sample_rate=sample_rate,
        voice=voice,
        provider="dashscope",
    )


def transcribe_audio_file(
    audio_path: str | os.PathLike[str],
    *,
    model: str = DEFAULT_ASR_MODEL,
    url: str = DEFAULT_REALTIME_URL,
    language: str = "zh",
    sample_rate: int = DEFAULT_ASR_SAMPLE_RATE,
    input_audio_format: str = "wav",
    transcript_path: str | os.PathLike[str] | None = None,
    api_key: str | None = None,
) -> SpeechToTextResult:
    source_path = Path(audio_path).resolve()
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
                url=url,
                model=model,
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
