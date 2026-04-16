from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import (
    FREE_DEBATE_DIR,
    VIDEOS_DIR,
    ensure_project_paths,
    get_free_debate_llm_settings,
    get_opening_llm_settings,
    read_json_file,
)
from .media import media_url, unique_runtime_path
from .opening_runs import OpeningRunArtifacts, create_opening_run_workspace, run_opening_attempt
from .video_tools import create_duration_matched_speaking_video, locate_ffmpeg
from speech_tools.speech_io import _load_api_key, synthesize_text_to_audio, transcribe_audio_file


ensure_project_paths()

from debate_agent.interactive_session_runner import run_interactive_turn
from debate_agent.volcengine_client import VolcengineOpenAIClient
from run_pipeline import _compact_strategies, _safe_usage_metrics, build_agent


SPEAKING_VIDEO_URL = "/assets/speaking.mp4"
SILENT_VIDEO_URL = "/assets/silent.mp4"


def _opponent_side(side: str) -> str:
    return "con" if side == "pro" else "pro"


def ensure_showcase_ready() -> None:
    missing: list[str] = []
    if get_opening_llm_settings() is None:
        missing.append("开篇立论模型配置")
    if get_free_debate_llm_settings() is None:
        missing.append("自由辩论模型配置")
    try:
        _load_api_key()
    except RuntimeError:
        missing.append("语音识别/合成配置")

    if missing:
        raise RuntimeError(
            "启动失败，缺少以下必要配置："
            + "、".join(missing)
            + "。请检查“自由辩论攻防系统/config.local.json”及相关环境变量。"
        )


def _raise_friendly_model_error(exc: Exception) -> None:
    message = str(exc)
    if "SetLimitExceeded" in message or "Safe Experience Mode" in message:
        raise RuntimeError(
            "当前配置的方舟模型不可用：该模型已触发推理额度限制或被平台暂停。"
            "请在火山方舟控制台调整 Safe Experience Mode，或把 ARK_MODEL 改成当前账户可用的 endpoint/model。"
        ) from exc
    if "429" in message or "TooManyRequests" in message:
        raise RuntimeError("当前配置的方舟模型请求过载或额度受限，请更换可用模型后再试。") from exc
    if "Connection error" in message or "ConnectError" in message:
        raise RuntimeError("当前环境无法连通大模型服务，请检查网络、代理或防火墙设置。") from exc
    raise RuntimeError(f"模型调用失败：{message}") from exc


def _build_opening_agent() -> OpeningStatementAgent:
    settings = get_opening_llm_settings()
    if settings is None:
        raise RuntimeError("缺少开篇立论模型配置。")
    client = OpenAICompatibleJsonClient(settings)
    return OpeningStatementAgent(client=client)


def _build_free_debate_llm() -> VolcengineOpenAIClient:
    settings = get_free_debate_llm_settings()
    if settings is None:
        raise RuntimeError("缺少自由辩论模型配置。")
    return VolcengineOpenAIClient(
        api_key=settings.api_key,
        base_url=settings.base_url or "https://ark.cn-beijing.volces.com/api/v3",
        model=settings.model,
        temperature=settings.temperature,
        top_p=settings.top_p,
        max_tokens=settings.max_tokens,
        timeout=settings.timeout,
    )


def _audio_payload_from_result(result: Any) -> dict[str, Any]:
    wav_path = Path(result.wav_path)
    pcm_path = Path(result.pcm_path)
    return {
        "available": True,
        "wav_url": media_url(wav_path),
        "pcm_url": media_url(pcm_path),
        "duration_sec": result.duration_sec,
        "sample_rate": result.sample_rate,
        "provider": result.provider,
        "voice": getattr(result, "voice", None),
    }


def _make_stage_payload() -> dict[str, Any]:
    return {
        "speaking_video_url": SPEAKING_VIDEO_URL,
        "silent_video_url": SILENT_VIDEO_URL,
        "playback_mode": "loop_video_until_audio_ends",
        "speaking_video_loop": True,
        "duration_matched": False,
    }


def _create_speaking_video_payload(duration_sec: float, stem: str) -> dict[str, Any]:
    source_video_path = VIDEOS_DIR / "speaking.mp4"
    output_path = unique_runtime_path("stage_video", stem, ".mp4")
    rendered_path = create_duration_matched_speaking_video(
        source_video_path=source_video_path,
        output_path=output_path,
        duration_sec=duration_sec,
    )
    return {
        "available": True,
        "video_url": media_url(rendered_path),
        "duration_sec": duration_sec,
        "source_asset_url": SPEAKING_VIDEO_URL,
        "generated": True,
        "ffmpeg_path": str(locate_ffmpeg()) if locate_ffmpeg() else None,
    }


def _make_stage_payload_for_video(video_payload: dict[str, Any] | None) -> dict[str, Any]:
    if video_payload and video_payload.get("available"):
        return {
            "speaking_video_url": video_payload["video_url"],
            "silent_video_url": SILENT_VIDEO_URL,
            "playback_mode": "exact_clip",
            "speaking_video_loop": False,
            "duration_matched": True,
        }
    return _make_stage_payload()


def _synthesize_response_audio(text: str, folder: str, stem: str, voice: str) -> dict[str, Any]:
    output_path = unique_runtime_path(folder, stem, ".wav")
    result = synthesize_text_to_audio(text, output_path, voice=voice)
    return _audio_payload_from_result(result)


def _video_payload_from_path(video_path: Path, duration_sec: float) -> dict[str, Any]:
    return {
        "available": True,
        "video_url": media_url(video_path),
        "duration_sec": duration_sec,
        "source_asset_url": SPEAKING_VIDEO_URL,
        "generated": True,
        "ffmpeg_path": str(locate_ffmpeg()) if locate_ffmpeg() else None,
    }


def _opening_artifacts_payload(artifacts: OpeningRunArtifacts) -> dict[str, Any]:
    return {
        "run_id": artifacts.workspace.run_id,
        "attempt_id": artifacts.attempt_id,
        "run_dir": str(artifacts.workspace.run_dir),
        "attempt_dir": str(artifacts.attempt_dir),
        "process_log_path": str(artifacts.workspace.process_log_path),
        "process_log_url": media_url(artifacts.workspace.process_log_path),
        "result_json_path": str(artifacts.result_path),
        "result_json_url": media_url(artifacts.result_path),
        "manifest_path": str(artifacts.manifest_path),
        "manifest_url": media_url(artifacts.manifest_path),
    }


def _save_uploaded_audio(audio_bytes: bytes, filename: str | None) -> Path:
    suffix = Path(filename or "opponent.wav").suffix.lower() or ".wav"
    output_path = unique_runtime_path("uploads", "opponent_audio", suffix)
    output_path.write_bytes(audio_bytes)
    return output_path


def _generate_opening_package_legacy(motion: str, side: str, voice: str = "Cherry") -> dict[str, Any]:
    motion = motion.strip()
    side = side.strip().lower()

    if side not in {"pro", "con"}:
        raise ValueError("side must be 'pro' or 'con'.")
    if not motion:
        raise ValueError("motion 不能为空。")

    agent = _build_opening_agent()
    try:
        opening_result = agent.run(OpeningStatementInput(motion=motion, side=side)).model_dump()
    except Exception as exc:
        _raise_friendly_model_error(exc)
    speech = opening_result["first_speech"]["speech_text"]

    warnings: list[str] = []
    video: dict[str, Any] = {
        "available": False,
        "video_url": SPEAKING_VIDEO_URL,
        "duration_sec": None,
        "source_asset_url": SPEAKING_VIDEO_URL,
        "generated": False,
        "ffmpeg_path": str(locate_ffmpeg()) if locate_ffmpeg() else None,
    }

    try:
        audio = _synthesize_response_audio(speech, "opening_audio", "opening_statement", voice)
    except Exception as exc:
        warnings.append(f"语音生成失败：{exc}")
        audio = {
            "available": False,
            "error": str(exc),
            "wav_url": None,
            "pcm_url": None,
            "duration_sec": None,
            "sample_rate": None,
            "provider": None,
            "voice": voice,
        }
    else:
        try:
            video = _create_speaking_video_payload(audio["duration_sec"], "opening_statement")
        except Exception as exc:
            warnings.append(f"匹配 speaking 视频失败：{exc}")

    return {
        "ok": True,
        "mode": "opening",
        "motion": motion,
        "side": side,
        "speech_text": speech,
        "outline": opening_result["first_speech"]["outline"],
        "opening_result": opening_result,
        "media": {
            "audio": audio,
            "video": video,
            "stage": _make_stage_payload_for_video(video),
        },
        "warnings": warnings,
    }

def generate_opening_package(motion: str, side: str, voice: str = "Cherry") -> dict[str, Any]:
    motion = motion.strip()
    side = side.strip().lower()

    if side not in {"pro", "con"}:
        raise ValueError("side must be 'pro' or 'con'.")
    if not motion:
        raise ValueError("motion 不能为空。")

    workspace = create_opening_run_workspace()
    workspace.logger.write("Starting web opening generation.")
    workspace.logger.write(f"Run directory: {workspace.run_dir}")
    workspace.logger.write(f"Motion: {motion}")
    workspace.logger.write(f"Side: {side}")
    workspace.logger.write(f"Voice: {voice}")

    try:
        artifacts = run_opening_attempt(
            motion=motion,
            side=side,
            voice=voice,
            workspace=workspace,
            attempt_index=1,
            raise_on_media_failure=False,
        )
    except Exception as exc:
        _raise_friendly_model_error(exc)

    warnings = list(artifacts.warnings)
    audio: dict[str, Any]
    if artifacts.audio_result is None:
        audio = {
            "available": False,
            "error": warnings[0] if warnings else "语音生成失败。",
            "wav_url": None,
            "pcm_url": None,
            "duration_sec": None,
            "sample_rate": None,
            "provider": None,
            "voice": voice,
        }
    else:
        audio = _audio_payload_from_result(artifacts.audio_result)

    video: dict[str, Any] = {
        "available": False,
        "video_url": SPEAKING_VIDEO_URL,
        "duration_sec": None,
        "source_asset_url": SPEAKING_VIDEO_URL,
        "generated": False,
        "ffmpeg_path": str(locate_ffmpeg()) if locate_ffmpeg() else None,
    }
    if artifacts.video_path is not None and artifacts.audio_duration_sec is not None:
        video = _video_payload_from_path(artifacts.video_path, artifacts.audio_duration_sec)

    return {
        "ok": True,
        "mode": "opening",
        "motion": motion,
        "side": side,
        "speech_text": artifacts.speech_text,
        "outline": artifacts.opening_result["first_speech"]["outline"],
        "opening_result": artifacts.opening_result,
        "media": {
            "audio": audio,
            "video": video,
            "stage": _make_stage_payload_for_video(video),
        },
        "artifacts": _opening_artifacts_payload(artifacts),
        "warnings": warnings,
    }


def run_free_debate_turn_package(
    *,
    session_id: str,
    topic: str,
    side: str,
    voice: str = "Cherry",
    debate_format: str = "free_debate",
    tone: str = "firm",
    target_length: int | None = 180,
    constraints: dict[str, Any] | None = None,
    audio_bytes: bytes | None = None,
    audio_filename: str | None = None,
    opponent_text: str = "",
    history: list[dict[str, str]] | None = None,
    self_last_utterance: str | None = None,
) -> dict[str, Any]:
    session_id = session_id.strip()
    topic = topic.strip()
    side = side.strip().lower()
    opponent_text = opponent_text.strip()
    constraints = constraints or {}

    if side not in {"pro", "con"}:
        raise ValueError("side must be 'pro' or 'con'.")
    if not session_id:
        raise ValueError("session_id 不能为空。")
    if not topic:
        raise ValueError("topic 不能为空。")

    if audio_bytes:
        uploaded_audio_path = _save_uploaded_audio(audio_bytes, audio_filename)
        transcript_path = unique_runtime_path("transcripts", f"{session_id}_transcript", ".txt")
        transcript_result = transcribe_audio_file(
            uploaded_audio_path,
            transcript_path=transcript_path,
            input_audio_format="wav" if uploaded_audio_path.suffix.lower() == ".wav" else "pcm",
        )
        opponent_text = transcript_result.text.strip()
        transcript_info = {
            "text": opponent_text,
            "provider": transcript_result.provider,
            "transcript_url": media_url(transcript_result.transcript_path) if transcript_result.transcript_path else None,
            "uploaded_audio_url": media_url(uploaded_audio_path),
            "uploaded_audio_duration_sec": transcript_result.duration_sec,
        }
    elif opponent_text:
        transcript_info = {
            "text": opponent_text,
            "provider": "manual_text",
            "transcript_url": None,
            "uploaded_audio_url": None,
            "uploaded_audio_duration_sec": None,
        }
    else:
        raise ValueError("请提供录音文件或对方发言文本。")

    llm = _build_free_debate_llm()
    agent = build_agent(llm)
    payload: dict[str, Any] = {
        "session_id": session_id,
        "topic": topic,
        "side": side,
        "debate_format": debate_format,
        "opponent_utterance": opponent_text,
        "constraints": constraints,
        "target_length": target_length,
        "tone": tone,
    }
    if history is not None:
        payload["history"] = history
    if self_last_utterance is not None:
        payload["self_last_utterance"] = self_last_utterance

    try:
        output_payload, _, _, session_file = run_interactive_turn(
            base_dir=FREE_DEBATE_DIR,
            agent=agent,
            llm=llm,
            payload=payload,
            diag_mode=False,
            safe_usage_metrics_fn=_safe_usage_metrics,
            compact_strategies_fn=_compact_strategies,
        )
    except Exception as exc:
        _raise_friendly_model_error(exc)

    warnings: list[str] = []
    video: dict[str, Any] = {
        "available": False,
        "video_url": SPEAKING_VIDEO_URL,
        "duration_sec": None,
        "source_asset_url": SPEAKING_VIDEO_URL,
        "generated": False,
        "ffmpeg_path": str(locate_ffmpeg()) if locate_ffmpeg() else None,
    }

    try:
        response_audio = _synthesize_response_audio(
            output_payload["self_response"],
            "free_debate_audio",
            f"{session_id}_round_{output_payload['round_index']}",
            voice,
        )
    except Exception as exc:
        warnings.append(f"语音生成失败：{exc}")
        response_audio = {
            "available": False,
            "error": str(exc),
            "wav_url": None,
            "pcm_url": None,
            "duration_sec": None,
            "sample_rate": None,
            "provider": None,
            "voice": voice,
        }
    else:
        try:
            video = _create_speaking_video_payload(
                response_audio["duration_sec"],
                f"{session_id}_round_{output_payload['round_index']}",
            )
        except Exception as exc:
            warnings.append(f"匹配 speaking 视频失败：{exc}")

    session_data = read_json_file(Path(session_file))
    return {
        "ok": True,
        "mode": "free_debate",
        "session_id": session_id,
        "topic": topic,
        "side": side,
        "round_index": output_payload["round_index"],
        "opponent_side": _opponent_side(side),
        "opponent_transcript": transcript_info["text"],
        "transcript": transcript_info,
        "response_text": output_payload["self_response"],
        "strategy_used": output_payload["strategy_used"],
        "turn_action_decision": output_payload["turn_action_decision"],
        "self_check_report": output_payload["self_check_report"],
        "history": session_data.get("history", []),
        "session_file": session_file,
        "session_state": output_payload["session_state"],
        "run_metrics": output_payload["run_metrics"],
        "diagnostics_url": None,
        "media": {
            "audio": response_audio,
            "video": video,
            "stage": _make_stage_payload_for_video(video),
        },
        "warnings": warnings,
    }
