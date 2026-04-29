from __future__ import annotations

import json
import shutil
import subprocess
import time
import traceback
import wave
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import (
    FREE_DEBATE_CONFIG_PATH,
    FREE_DEBATE_DIR,
    RUNTIME_DIR,
    SHOWCASE_SAVE_DEBUG_ARTIFACTS,
    SHOWCASE_SAVE_PROCESS_LOGS,
    SHOWCASE_SESSION_DIR,
    VIDEOS_DIR,
    ensure_project_paths,
    get_closing_runtime_config_payload,
    get_free_debate_llm_settings,
    get_opening_llm_settings,
    read_json_file,
)
from .llm_adapters import OpenAICompatibleJsonClient
from .media import media_url, unique_runtime_path
from .opening_runs import OpeningRunArtifacts, create_opening_run_workspace, run_opening_attempt
from .video_tools import create_duration_matched_speaking_video, is_browser_compatible_video, locate_ffmpeg
from speech_tools.speech_io import _load_api_key, synthesize_text_to_audio, transcribe_audio_file


ensure_project_paths()

from app.agent import OpeningStatementAgent
from app.models.debate import OpeningStatementInput
from debate_closing_system.agents.drafting_agent import DraftingAgent
from debate_closing_system.agents.narrative_construction_agent import NarrativeConstructionAgent
from debate_closing_system.agents.record_consolidation_agent import RecordConsolidationAgent
from debate_closing_system.agents.review_compression_agent import ReviewCompressionAgent
from debate_closing_system.agents.win_assessment_agent import WinAssessmentAgent
from debate_closing_system.pipeline.closing_pipeline import ClosingPipeline
from debate_closing_system.pipeline.validators import ClosingValidator
from debate_closing_system.utils.model_factory import create_llm_client
from debate_closing_system.utils.runtime_config import ModelRuntimeConfig
from debate_agent.interactive_session_runner import run_interactive_turn
from debate_agent.volcengine_client import VolcengineOpenAIClient
from run_pipeline import _compact_strategies, _safe_usage_metrics, build_agent


SPEAKING_VIDEO_URL = "/avatar-assets/dalispeaking.mp4"
SILENT_VIDEO_URL = "/avatar-assets/dalisilent.mp4"
MAX_RENDERED_SPEAKING_VIDEO_SEC = 45.0
FREE_DEBATE_MODEL_ATTEMPTS = 3
FREE_DEBATE_MODEL_RETRY_WAIT_SEC = 1.5


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _path_str(path: Path | None) -> str | None:
    return str(path) if path else None


def _path_url(path: Path | None) -> str | None:
    return media_url(path) if path else None


def _opponent_side(side: str) -> str:
    return "con" if side == "pro" else "pro"


def ensure_showcase_ready() -> None:
    missing: list[str] = []
    if get_opening_llm_settings() is None:
        missing.append("开篇立论模型配置")
    if get_free_debate_llm_settings() is None:
        missing.append("自由辩论模型配置")
    if get_closing_runtime_config_payload() is None:
        missing.append("总结陈词模型配置")
    try:
        _load_api_key()
    except RuntimeError:
        missing.append("语音识别/合成配置")

    if missing:
        raise RuntimeError(
            "启动失败，缺少以下必要配置："
            + "、".join(missing)
            + "。请检查“free_debate_system/config.local.json”及相关环境变量。"
        )


def _raise_friendly_model_error(exc: Exception) -> None:
    message = str(exc)
    lower_message = message.lower()
    if "SetLimitExceeded" in message or "Safe Experience Mode" in message:
        raise RuntimeError(
            "当前配置的方舟模型不可用：该模型已触发推理额度限制或被平台暂停。"
            "请在火山方舟控制台调整 Safe Experience Mode，或把 ARK_MODEL 改成当前账户可用的 endpoint/model。"
        ) from exc
    if "429" in message or "TooManyRequests" in message or "capacity" in lower_message or "rate limit" in lower_message:
        raise RuntimeError("当前配置的方舟模型请求过载或额度受限，请更换可用模型后再试。") from exc
    if (
        "Connection error" in message
        or "ConnectError" in message
        or "LLM connection timeout/error" in message
        or "timeout/error" in message
    ):
        raise RuntimeError("当前环境无法连通大模型服务，请检查网络、代理或防火墙设置。") from exc
    raise RuntimeError(f"模型调用失败：{message}") from exc


def _is_retryable_model_error(exc: Exception) -> bool:
    message = str(exc).lower()
    retryable_markers = (
        "429",
        "too many requests",
        "toomanyrequests",
        "capacity",
        "rate limit",
        "connection error",
        "connecterror",
        "timeout",
        "temporarily",
        "overloaded",
        "expecting",
        "invalid json",
        "非法 json",
    )
    return any(marker in message for marker in retryable_markers)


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


def _build_closing_pipeline() -> tuple[ClosingPipeline, ModelRuntimeConfig]:
    config_payload = get_closing_runtime_config_payload()
    if config_payload is None:
        raise RuntimeError("缺少总结陈词模型配置。")

    runtime_config = ModelRuntimeConfig.from_dict(config_payload)
    llm_client = create_llm_client(runtime_config)
    pipeline = ClosingPipeline(
        record_agent=RecordConsolidationAgent(
            llm_client,
            model_name=runtime_config.model_name,
            temperature=runtime_config.temperature,
            max_tokens=runtime_config.max_tokens,
        ),
        win_agent=WinAssessmentAgent(
            llm_client,
            model_name=runtime_config.model_name,
            temperature=runtime_config.temperature,
            max_tokens=runtime_config.max_tokens,
        ),
        narrative_agent=NarrativeConstructionAgent(
            llm_client,
            model_name=runtime_config.model_name,
            temperature=runtime_config.temperature,
            max_tokens=runtime_config.max_tokens,
        ),
        drafting_agent=DraftingAgent(
            llm_client,
            model_name=runtime_config.model_name,
            temperature=runtime_config.temperature,
            max_tokens=runtime_config.max_tokens,
        ),
        review_agent=ReviewCompressionAgent(
            llm_client,
            model_name=runtime_config.model_name,
            temperature=runtime_config.temperature,
            max_tokens=runtime_config.max_tokens,
        ),
        validator=ClosingValidator(),
    )
    return pipeline, runtime_config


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


def _create_speaking_video_payload(
    duration_sec: float,
    stem: str,
    output_path: Path | None = None,
) -> dict[str, Any]:
    if duration_sec > MAX_RENDERED_SPEAKING_VIDEO_SEC:
        return {
            "available": True,
            "video_url": SPEAKING_VIDEO_URL,
            "duration_sec": duration_sec,
            "source_asset_url": SPEAKING_VIDEO_URL,
            "generated": False,
            "ffmpeg_path": str(locate_ffmpeg()) if locate_ffmpeg() else None,
        }

    source_video_path = VIDEOS_DIR / "dalispeaking.mp4"
    output_path = output_path or unique_runtime_path("stage_video", stem, ".mp4")
    rendered_path = create_duration_matched_speaking_video(
        source_video_path=source_video_path,
        output_path=output_path,
        duration_sec=duration_sec,
    )
    if not is_browser_compatible_video(rendered_path):
        return {
            "available": False,
            "video_url": None,
            "duration_sec": duration_sec,
            "source_asset_url": SPEAKING_VIDEO_URL,
            "generated": False,
            "ffmpeg_path": str(locate_ffmpeg()) if locate_ffmpeg() else None,
            "error": "Rendered speaking video codec is not browser-compatible.",
        }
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
        if not video_payload.get("generated"):
            return _make_stage_payload()
        return {
            "speaking_video_url": video_payload["video_url"],
            "silent_video_url": SILENT_VIDEO_URL,
            "playback_mode": "exact_clip",
            "speaking_video_loop": False,
            "duration_matched": True,
        }
    return _make_stage_payload()


def _synthesize_response_audio(
    text: str,
    folder: str,
    stem: str,
    voice: str,
    output_path: Path | None = None,
) -> dict[str, Any]:
    output_path = output_path or unique_runtime_path(folder, stem, ".wav")
    result = synthesize_text_to_audio(text, output_path, voice=voice)
    return _audio_payload_from_result(result)


def _video_payload_from_path(video_path: Path, duration_sec: float) -> dict[str, Any]:
    if not is_browser_compatible_video(video_path):
        return {
            "available": False,
            "video_url": None,
            "duration_sec": duration_sec,
            "source_asset_url": SPEAKING_VIDEO_URL,
            "generated": False,
            "ffmpeg_path": str(locate_ffmpeg()) if locate_ffmpeg() else None,
            "error": "Prepared video codec is not browser-compatible.",
        }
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
        "process_log_path": _path_str(artifacts.workspace.process_log_path),
        "process_log_url": _path_url(artifacts.workspace.process_log_path),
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


def _transcode_uploaded_audio_for_asr(
    source_path: Path,
    *,
    target_path: Path | None = None,
) -> Path:
    ffmpeg_path = locate_ffmpeg()
    if ffmpeg_path is None:
        raise RuntimeError("当前环境缺少 ffmpeg，无法将上传音频转为语音识别所需格式。")

    target_path = target_path or source_path.with_suffix(".wav")
    if target_path.resolve() == source_path.resolve():
        target_path = source_path.with_name(f"{source_path.stem}_normalized.wav")

    target_path.parent.mkdir(parents=True, exist_ok=True)
    staged_source_path = source_path
    staged_output_path = target_path

    if source_path.resolve() == target_path.resolve():
        staged_source_path = source_path.with_name(f"{source_path.stem}_source{source_path.suffix}")
        shutil.copy2(source_path, staged_source_path)
        staged_output_path = target_path.with_name(f"{target_path.stem}_tmp{target_path.suffix}")

    try:
        command = [
            str(ffmpeg_path),
            "-y",
            "-i",
            str(staged_source_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-sample_fmt",
            "s16",
            str(staged_output_path),
        ]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
        if result.returncode != 0 or not staged_output_path.exists():
            details = result.stderr.strip() or result.stdout.strip() or "unknown error"
            raise RuntimeError(f"ffmpeg 音频转换失败：{details}")

        if target_path.exists():
            target_path.unlink()
        shutil.move(str(staged_output_path), str(target_path))
    finally:
        if staged_source_path != source_path and staged_source_path.exists():
            staged_source_path.unlink(missing_ok=True)
        if staged_output_path != target_path and staged_output_path.exists():
            staged_output_path.unlink(missing_ok=True)

    return target_path


def _prepare_uploaded_audio_for_asr(
    source_path: Path,
    *,
    target_path: Path | None = None,
) -> tuple[Path, str]:
    suffix = source_path.suffix.lower()
    if suffix == ".pcm":
        return source_path, "pcm"

    if suffix == ".wav":
        try:
            with wave.open(str(source_path), "rb") as wav_file:
                is_asr_ready = (
                    wav_file.getnchannels() == 1
                    and wav_file.getsampwidth() == 2
                    and wav_file.getframerate() == 16000
                )
            if is_asr_ready:
                return source_path, "wav"
        except wave.Error:
            pass

        if locate_ffmpeg() is None:
            return source_path, "wav"

    normalized_path = target_path or source_path.with_suffix(".wav")
    return _transcode_uploaded_audio_for_asr(source_path, target_path=normalized_path), "wav"


def transcribe_uploaded_audio_package(
    *,
    session_id: str | None,
    audio_bytes: bytes,
    audio_filename: str | None = None,
) -> dict[str, Any]:
    uploaded_audio_path = _save_uploaded_audio(audio_bytes, audio_filename)
    transcript_path = unique_runtime_path(
        "transcripts",
        f"{_safe_session_token(session_id or 'user_turn')}_transcript",
        ".txt",
    )

    asr_source_path, input_audio_format = _prepare_uploaded_audio_for_asr(
        uploaded_audio_path,
        target_path=uploaded_audio_path.with_name(f"{uploaded_audio_path.stem}_normalized.wav"),
    )
    transcript_result = transcribe_audio_file(
        asr_source_path,
        transcript_path=transcript_path,
        input_audio_format=input_audio_format,
    )

    transcript_info = {
        "text": transcript_result.text.strip(),
        "provider": transcript_result.provider,
        "transcript_url": media_url(transcript_path),
        "transcript_path": str(transcript_path),
        "uploaded_audio_url": media_url(uploaded_audio_path),
        "uploaded_audio_path": str(uploaded_audio_path),
        "normalized_audio_url": media_url(asr_source_path),
        "normalized_audio_path": str(asr_source_path),
        "uploaded_audio_duration_sec": transcript_result.duration_sec,
    }

    return {
        "ok": True,
        "mode": "transcription",
        "session_id": session_id or "",
        "transcript": transcript_info["text"],
        "transcript_info": transcript_info,
        "warnings": [],
    }


def _write_json_file(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _safe_session_token(session_id: str) -> str:
    return "".join(ch for ch in session_id if ch.isalnum() or ch in {"_", "-"})[:64] or "session"


def _showcase_session_path(session_id: str) -> Path:
    return SHOWCASE_SESSION_DIR / f"{_safe_session_token(session_id)}.json"


def _load_showcase_session_context(session_id: str) -> dict[str, Any]:
    path = _showcase_session_path(session_id)
    if not path.exists():
        return {}
    try:
        raw = read_json_file(path)
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def _save_showcase_session_context(session_id: str, **updates: Any) -> Path:
    current = _load_showcase_session_context(session_id)
    current.update({key: value for key, value in updates.items() if value is not None})
    current["session_id"] = session_id
    current["updated_at"] = datetime.now().isoformat(timespec="seconds")
    path = _showcase_session_path(session_id)
    return _write_json_file(path, current)


def _append_process_log(log_path: Path | None, message: str) -> None:
    line = f"[{datetime.now().isoformat(timespec='seconds')}] {message}"
    print(line, flush=True)
    if log_path is None:
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def _create_run_workspace(folder_name: str, session_id: str) -> dict[str, Any]:
    safe_session = _safe_session_token(session_id)[:24]
    run_id = f"{_timestamp()}_{safe_session}"
    run_dir = (RUNTIME_DIR / folder_name / run_id).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    process_log_path = run_dir / f"process_{run_id}.log" if SHOWCASE_SAVE_PROCESS_LOGS else None
    return {
        "run_id": run_id,
        "run_dir": run_dir,
        "process_log_path": process_log_path,
    }


def _create_free_debate_run_workspace(session_id: str) -> dict[str, Any]:
    return _create_run_workspace("free_debate_runs", session_id)


def _create_closing_run_workspace(session_id: str) -> dict[str, Any]:
    return _create_run_workspace("closing_runs", session_id)


def _save_free_debate_artifacts(
    *,
    workspace: dict[str, Any],
    session_id: str,
    round_index: int,
    output_payload: dict[str, Any],
    diagnostics_payload: dict[str, Any],
    session_data: dict[str, Any],
    transcript_info: dict[str, Any],
    response_audio: dict[str, Any],
    video: dict[str, Any],
    warnings: list[str],
) -> dict[str, Any]:
    run_dir = Path(workspace["run_dir"])
    result_path = _write_json_file(run_dir / f"turn_result_{_timestamp()}.json", output_payload)
    diagnostics_path = (
        _write_json_file(run_dir / f"turn_diagnostics_{_timestamp()}.json", diagnostics_payload)
        if SHOWCASE_SAVE_DEBUG_ARTIFACTS
        else None
    )
    session_snapshot_path = (
        _write_json_file(run_dir / f"session_snapshot_{_timestamp()}.json", session_data)
        if SHOWCASE_SAVE_DEBUG_ARTIFACTS
        else None
    )
    manifest_payload = {
        "run_id": workspace["run_id"],
        "session_id": session_id,
        "round_index": round_index,
        "process_log_path": _path_str(workspace["process_log_path"]),
        "result_json_path": str(result_path),
        "diagnostics_path": _path_str(diagnostics_path),
        "session_snapshot_path": _path_str(session_snapshot_path),
        "transcript": transcript_info,
        "audio": response_audio,
        "video": video,
        "warnings": warnings,
    }
    manifest_path = _write_json_file(run_dir / f"turn_manifest_{_timestamp()}.json", manifest_payload)
    return {
        "run_id": workspace["run_id"],
        "run_dir": str(run_dir),
        "process_log_path": _path_str(workspace["process_log_path"]),
        "process_log_url": _path_url(workspace["process_log_path"]),
        "result_json_path": str(result_path),
        "result_json_url": media_url(result_path),
        "diagnostics_path": _path_str(diagnostics_path),
        "diagnostics_url": _path_url(diagnostics_path),
        "session_snapshot_path": _path_str(session_snapshot_path),
        "session_snapshot_url": _path_url(session_snapshot_path),
        "manifest_path": str(manifest_path),
        "manifest_url": media_url(manifest_path),
    }


def _free_debate_workflow_payload(diagnostics_payload: dict[str, Any]) -> dict[str, Any]:
    diagnostics = diagnostics_payload.get("diagnostics", {}) or {}
    return {
        "available": bool(diagnostics),
        "analysis": diagnostics.get("analysis", {}),
        "turn_action_decision": diagnostics_payload.get("turn_action_decision") or diagnostics.get("turn_action_decision", {}),
        "budget": diagnostics.get("budget", {}),
        "decision": diagnostics.get("decision", {}),
        "selected_cards": diagnostics.get("selected_cards", []),
        "plan": diagnostics.get("plan", {}),
        "self_check": diagnostics_payload.get("self_check_report") or diagnostics.get("self_check", {}),
    }


def _argument_texts(items: list[Any] | None) -> list[str]:
    results: list[str] = []
    for item in items or []:
        if isinstance(item, str):
            text = item.strip()
        elif isinstance(item, dict):
            text = ""
            for key in ("claim", "title", "argument", "point", "statement", "content"):
                value = item.get(key)
                if isinstance(value, str) and value.strip():
                    text = value.strip()
                    break
            if not text:
                text = json.dumps(item, ensure_ascii=False)
        else:
            text = str(item).strip()
        if text:
            results.append(text)
    return results


def _normalize_outline(outline: Any) -> list[str]:
    if not isinstance(outline, list):
        return []
    normalized: list[str] = []
    for item in outline:
        if isinstance(item, str) and item.strip():
            normalized.append(item.strip())
        elif isinstance(item, dict):
            section = str(item.get("section", "")).strip()
            goal = str(item.get("goal", "")).strip()
            if section and goal:
                normalized.append(f"{section}: {goal}")
            elif section:
                normalized.append(section)
            elif goal:
                normalized.append(goal)
    return normalized


def _normalize_history(history: list[dict[str, Any]] | None, side: str) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(history or [], start=1):
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "")).strip()
        speaker = str(item.get("speaker", "")).strip().lower()
        if not text:
            continue
        if speaker not in {"pro", "con"}:
            if speaker in {"ai", "assistant"}:
                speaker = side
            elif speaker in {"user", "human", "opponent"}:
                speaker = _opponent_side(side)
            else:
                speaker = side if index % 2 == 1 else _opponent_side(side)
        normalized.append(
            {
                "round_index": int(item.get("round_index", index) or index),
                "speaker": speaker,
                "text": text,
            }
        )
    return normalized


def _load_free_debate_session_data(session_id: str, session_file: str | None = None) -> tuple[dict[str, Any], Path | None]:
    candidates: list[Path] = []
    if session_file:
        candidates.append(Path(session_file))
    candidates.append(FREE_DEBATE_DIR / "sessions" / f"{session_id}.json")

    for candidate in candidates:
        if candidate.exists():
            try:
                raw = read_json_file(candidate)
            except Exception:
                continue
            if isinstance(raw, dict):
                return raw, candidate
    return {}, None


def _build_closing_input_payload(
    *,
    session_id: str,
    topic: str,
    side: str,
    opening_result: dict[str, Any],
    history: list[dict[str, Any]],
    session_file: str | None,
    session_data: dict[str, Any],
    target_length: int,
    tone: str,
    constraints: dict[str, Any],
) -> dict[str, Any]:
    topic_analysis = opening_result.get("topic_analysis", {}) if isinstance(opening_result, dict) else {}
    stance_model = opening_result.get("stance_model", {}) if isinstance(opening_result, dict) else {}
    judging_criterion = opening_result.get("judging_criterion", {}) if isinstance(opening_result, dict) else {}
    first_speech = opening_result.get("first_speech", {}) if isinstance(opening_result, dict) else {}

    merged_constraints = {
        "max_time_sec": 90,
        "max_focus_points": 3,
        "must_be_judge_friendly": True,
        "must_compare_overall_impacts": True,
        "must_reference_clashes": True,
        "must_not_introduce_new_major_claims": True,
        "must_not_over_repeat_first_speech": True,
    }
    merged_constraints.update(constraints)

    latest_text = history[-1]["text"] if history else str(session_data.get("self_last_utterance", "")).strip()
    latest_speaker = history[-1]["speaker"] if history else side
    latest_round = {
        "round_index": len(history),
        "speaker": latest_speaker,
        "text": latest_text,
    }

    return {
        "mode": "closing_speech",
        "session_id": session_id,
        "session_file": session_file or "",
        "closing_task": {
            "target_role": "closing_speaker",
            "side": side,
            "motion": topic,
            "debate_format": "free_debate",
            "closing_goal": "说服评委相信我方在核心评判标准下已经获胜",
            "target_length": target_length,
            "tone": tone,
            "constraints": merged_constraints,
        },
        "topic_assets": {
            "motion": topic,
            "side": side,
            "topic_analysis": topic_analysis,
            "stance_model": stance_model,
            "judging_criterion": judging_criterion,
        },
        "opening_assets": {
            "candidate_arguments": _argument_texts(opening_result.get("candidate_arguments")),
            "selected_arguments": _argument_texts(opening_result.get("selected_arguments")),
            "retrieved_evidence": opening_result.get("retrieved_evidence", []),
            "first_speech": {
                "title": str(first_speech.get("title", "")).strip(),
                "speech_text": str(first_speech.get("speech_text", "")).strip(),
                "outline": _normalize_outline(first_speech.get("outline")),
            },
        },
        "debate_process_assets": {
            "history": history,
            "latest_round": latest_round,
            "session_state": {
                "next_round_index": int(session_data.get("next_round_index", len(history) + 1) or len(history) + 1),
                "history_size": len(history),
                "self_last_utterance": str(session_data.get("self_last_utterance", latest_text)).strip(),
            },
            "run_metrics": {},
        },
    }


def _save_closing_artifacts(
    *,
    workspace: dict[str, Any],
    input_path: Path | None,
    closing_output: dict[str, Any],
    response_audio: dict[str, Any],
    video: dict[str, Any],
    warnings: list[str],
) -> dict[str, Any]:
    run_dir = Path(workspace["run_dir"])
    result_path = _write_json_file(run_dir / f"closing_result_{_timestamp()}.json", closing_output)
    manifest_payload = {
        "run_id": workspace["run_id"],
        "process_log_path": _path_str(workspace["process_log_path"]),
        "closing_input_path": _path_str(input_path),
        "result_json_path": str(result_path),
        "audio": response_audio,
        "video": video,
        "warnings": warnings,
    }
    manifest_path = _write_json_file(run_dir / f"closing_manifest_{_timestamp()}.json", manifest_payload)
    return {
        "run_id": workspace["run_id"],
        "run_dir": str(run_dir),
        "process_log_path": _path_str(workspace["process_log_path"]),
        "process_log_url": _path_url(workspace["process_log_path"]),
        "input_json_path": _path_str(input_path),
        "input_json_url": _path_url(input_path),
        "result_json_path": str(result_path),
        "result_json_url": media_url(result_path),
        "manifest_path": str(manifest_path),
        "manifest_url": media_url(manifest_path),
    }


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

def generate_opening_package(
    motion: str,
    side: str,
    voice: str = "Cherry",
    session_id: str | None = None,
) -> dict[str, Any]:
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

    payload = {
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
    if session_id:
        _save_showcase_session_context(
            session_id,
            topic=motion,
            side=side,
            voice=voice,
            opening_result=artifacts.opening_result,
            opening_artifacts=payload["artifacts"],
            history=[{"round_index": 1, "speaker": side, "text": artifacts.speech_text}],
            self_last_utterance=artifacts.speech_text,
        )
    return payload


def generate_closing_package(
    *,
    session_id: str,
    topic: str,
    side: str,
    voice: str = "Cherry",
    opening_result: dict[str, Any] | None = None,
    session_file: str | None = None,
    history: list[dict[str, Any]] | None = None,
    target_length: int = 450,
    tone: str = "firm",
    constraints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    session_id = session_id.strip()
    topic = topic.strip()
    side = side.strip().lower()
    constraints = constraints or {}

    if side not in {"pro", "con"}:
        raise ValueError("side must be 'pro' or 'con'.")
    if not session_id:
        raise ValueError("session_id cannot be empty.")
    if not topic:
        raise ValueError("topic cannot be empty.")

    workspace = _create_closing_run_workspace(session_id)
    run_dir = Path(workspace["run_dir"])
    process_log_path = workspace["process_log_path"]

    _append_process_log(process_log_path, "Starting closing statement generation.")
    _append_process_log(process_log_path, f"Run directory: {run_dir}")
    _append_process_log(process_log_path, f"Session ID: {session_id}")
    _append_process_log(process_log_path, f"Topic: {topic}")
    _append_process_log(process_log_path, f"Side: {side}")
    _append_process_log(process_log_path, f"Voice: {voice}")

    session_context = _load_showcase_session_context(session_id)
    if not opening_result and isinstance(session_context.get("opening_result"), dict):
        opening_result = session_context.get("opening_result")

    if not isinstance(opening_result, dict) or not opening_result:
        raise ValueError("请先生成开篇立论，再生成总结陈词。")

    session_data, resolved_session_file = _load_free_debate_session_data(
        session_id,
        session_file or str(session_context.get("session_file", "")).strip() or None,
    )
    normalized_history = _normalize_history(
        session_data.get("history") if isinstance(session_data, dict) and session_data.get("history") else history,
        side,
    )
    if not normalized_history:
        normalized_history = _normalize_history(session_context.get("history"), side)
    if not normalized_history:
        raise ValueError("请至少先完成一段可用辩论记录，再生成总结陈词。")

    closing_input = _build_closing_input_payload(
        session_id=session_id,
        topic=topic,
        side=side,
        opening_result=opening_result,
        history=normalized_history,
        session_file=str(resolved_session_file) if resolved_session_file else session_file,
        session_data=session_data,
        target_length=target_length,
        tone=tone,
        constraints=constraints,
    )
    input_path = (
        _write_json_file(run_dir / f"closing_input_{_timestamp()}.json", closing_input)
        if SHOWCASE_SAVE_DEBUG_ARTIFACTS
        else None
    )
    if input_path is not None:
        _append_process_log(process_log_path, f"Closing input saved: {input_path}")

    try:
        pipeline, runtime_config = _build_closing_pipeline()
        _append_process_log(
            process_log_path,
            f"Running closing pipeline with provider={runtime_config.provider}, model={runtime_config.model_name}.",
        )
        closing_output = pipeline.run(closing_input)
    except Exception as exc:
        _append_process_log(process_log_path, f"Closing pipeline failed: {exc}")
        error_path = run_dir / f"error_{_timestamp()}.txt"
        error_path.write_text(traceback.format_exc(), encoding="utf-8")
        _append_process_log(process_log_path, f"Error trace saved: {error_path}")
        _raise_friendly_model_error(exc)

    closing_speech_result = (
        closing_output.get("final_output", {}).get("closing_speech_result", {})
        if isinstance(closing_output, dict)
        else {}
    )
    speech_text = str(closing_speech_result.get("speech_text", "")).strip()
    if not speech_text:
        raise RuntimeError("Closing statement system returned no usable speech_text.")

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
        response_audio_path = run_dir / f"closing_audio_{_timestamp()}.wav"
        response_audio = _synthesize_response_audio(
            speech_text,
            "free_debate_audio",
            f"{session_id}_closing",
            voice,
            output_path=response_audio_path,
        )
        _append_process_log(process_log_path, f"Closing audio saved: {response_audio_path}")
    except Exception as exc:
        warnings.append(f"语音生成失败：{exc}")
        _append_process_log(process_log_path, f"TTS failed: {exc}")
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
            rendered_video_path = run_dir / f"closing_video_{_timestamp()}.mp4"
            video = _create_speaking_video_payload(
                response_audio["duration_sec"],
                f"{session_id}_closing",
                output_path=rendered_video_path,
            )
            _append_process_log(process_log_path, f"Closing video saved: {rendered_video_path}")
        except Exception as exc:
            warnings.append(f"匹配 speaking 视频失败：{exc}")
            _append_process_log(process_log_path, f"Speaking video render failed: {exc}")

    artifacts = _save_closing_artifacts(
        workspace=workspace,
        input_path=input_path,
        closing_output=closing_output,
        response_audio=response_audio,
        video=video,
        warnings=warnings,
    )
    _append_process_log(process_log_path, f"Closing artifacts saved under: {run_dir}")

    _save_showcase_session_context(
        session_id,
        topic=topic,
        side=side,
        voice=voice,
        opening_result=opening_result,
        history=normalized_history,
        session_file=str(resolved_session_file) if resolved_session_file else session_file,
        closing_result=closing_output,
        closing_artifacts=artifacts,
    )

    return {
        "ok": True,
        "mode": "closing",
        "session_id": session_id,
        "topic": topic,
        "side": side,
        "speech_text": speech_text,
        "closing_result": closing_output,
        "diagnostics": closing_output.get("final_output", {}).get("closing_diagnostics", {}),
        "artifacts": artifacts,
        "media": {
            "audio": response_audio,
            "video": video,
            "stage": _make_stage_payload_for_video(video),
        },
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
        raise ValueError("session_id cannot be empty.")
    if not topic:
        raise ValueError("topic cannot be empty.")

    workspace = _create_free_debate_run_workspace(session_id)
    run_dir = Path(workspace["run_dir"])
    process_log_path = workspace["process_log_path"]

    _append_process_log(process_log_path, "Starting free debate turn generation.")
    _append_process_log(process_log_path, f"Run directory: {run_dir}")
    _append_process_log(process_log_path, f"Session ID: {session_id}")
    _append_process_log(process_log_path, f"Topic: {topic}")
    _append_process_log(process_log_path, f"Side: {side}")
    _append_process_log(process_log_path, f"Voice: {voice}")

    if audio_bytes:
        suffix = Path(audio_filename or "opponent.wav").suffix.lower() or ".wav"
        uploaded_audio_path = run_dir / f"uploaded_audio{suffix}"
        uploaded_audio_path.write_bytes(audio_bytes)
        _append_process_log(process_log_path, f"Uploaded audio saved: {uploaded_audio_path}")
        transcript_result = transcribe_audio_file(
            uploaded_audio_path,
            transcript_path=(
                run_dir / f"opponent_transcript_{_timestamp()}.txt"
                if SHOWCASE_SAVE_DEBUG_ARTIFACTS
                else None
            ),
            input_audio_format="wav" if uploaded_audio_path.suffix.lower() == ".wav" else "pcm",
        )
        opponent_text = transcript_result.text.strip()
        transcript_path = Path(transcript_result.transcript_path) if transcript_result.transcript_path else None
        if transcript_path is not None:
            _append_process_log(process_log_path, f"Transcript saved: {transcript_path}")
        transcript_info = {
            "text": opponent_text,
            "provider": transcript_result.provider,
            "transcript_url": _path_url(transcript_path),
            "transcript_path": _path_str(transcript_path),
            "uploaded_audio_url": media_url(uploaded_audio_path),
            "uploaded_audio_path": str(uploaded_audio_path),
            "uploaded_audio_duration_sec": transcript_result.duration_sec,
        }
    elif opponent_text:
        transcript_path = None
        if SHOWCASE_SAVE_DEBUG_ARTIFACTS:
            transcript_path = run_dir / f"opponent_transcript_{_timestamp()}.txt"
            transcript_path.write_text(opponent_text, encoding="utf-8")
            _append_process_log(process_log_path, f"Manual transcript saved: {transcript_path}")
        transcript_info = {
            "text": opponent_text,
            "provider": "manual_text",
            "transcript_url": _path_url(transcript_path),
            "transcript_path": _path_str(transcript_path),
            "uploaded_audio_url": None,
            "uploaded_audio_path": None,
            "uploaded_audio_duration_sec": None,
        }
    else:
        raise ValueError("Please provide audio bytes or opponent text.")

    session_context = _load_showcase_session_context(session_id)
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
    if isinstance(session_context.get("opening_result"), dict) and session_context.get("opening_result"):
        payload["opening_case"] = session_context["opening_result"]

    input_path = (
        _write_json_file(run_dir / f"turn_input_{_timestamp()}.json", payload)
        if SHOWCASE_SAVE_DEBUG_ARTIFACTS
        else None
    )
    if input_path is not None:
        _append_process_log(process_log_path, f"Turn input saved: {input_path}")

    last_model_error: Exception | None = None
    for attempt in range(1, FREE_DEBATE_MODEL_ATTEMPTS + 1):
        llm = _build_free_debate_llm()
        agent = build_agent(llm)
        try:
            if SHOWCASE_SAVE_DEBUG_ARTIFACTS:
                _append_process_log(
                    process_log_path,
                    f"Running interactive debate agent with diagnostics. attempt={attempt}/{FREE_DEBATE_MODEL_ATTEMPTS}",
                )
            else:
                _append_process_log(
                    process_log_path,
                    f"Running interactive debate agent. attempt={attempt}/{FREE_DEBATE_MODEL_ATTEMPTS}",
                )
            output_payload, diagnostics_payload, _, session_file = run_interactive_turn(
                base_dir=FREE_DEBATE_DIR,
                agent=agent,
                llm=llm,
                payload=payload,
                diag_mode=SHOWCASE_SAVE_DEBUG_ARTIFACTS,
                safe_usage_metrics_fn=_safe_usage_metrics,
                compact_strategies_fn=_compact_strategies,
            )
            break
        except Exception as exc:
            last_model_error = exc
            _append_process_log(
                process_log_path,
                f"Model call failed on attempt {attempt}/{FREE_DEBATE_MODEL_ATTEMPTS}: {exc}",
            )
            if attempt >= FREE_DEBATE_MODEL_ATTEMPTS or not _is_retryable_model_error(exc):
                error_path = run_dir / f"error_{_timestamp()}.txt"
                error_path.write_text(traceback.format_exc(), encoding="utf-8")
                _append_process_log(process_log_path, f"Error trace saved: {error_path}")
                _raise_friendly_model_error(exc)
            wait_sec = FREE_DEBATE_MODEL_RETRY_WAIT_SEC * attempt
            _append_process_log(process_log_path, f"Retrying free debate model call after {wait_sec:.1f}s.")
            time.sleep(wait_sec)
    else:
        raise RuntimeError(f"模型调用失败：{last_model_error}")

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
        response_audio_path = run_dir / f"response_audio_{_timestamp()}.wav"
        response_audio = _synthesize_response_audio(
            output_payload["self_response"],
            "free_debate_audio",
            f"{session_id}_round_{output_payload['round_index']}",
            voice,
            output_path=response_audio_path,
        )
        _append_process_log(process_log_path, f"Response audio saved: {response_audio_path}")
    except Exception as exc:
        warnings.append(f"语音生成失败：{exc}")
        _append_process_log(process_log_path, f"TTS failed: {exc}")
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
            rendered_video_path = run_dir / f"response_video_{_timestamp()}.mp4"
            video = _create_speaking_video_payload(
                response_audio["duration_sec"],
                f"{session_id}_round_{output_payload['round_index']}",
                output_path=rendered_video_path,
            )
            _append_process_log(process_log_path, f"Speaking video saved: {rendered_video_path}")
        except Exception as exc:
            warnings.append(f"匹配 speaking 视频失败：{exc}")
            _append_process_log(process_log_path, f"Speaking video render failed: {exc}")

    session_data = read_json_file(Path(session_file))
    diagnostics_payload["turn_action_decision"] = output_payload.get("turn_action_decision", {})
    diagnostics_payload["self_check_report"] = output_payload.get("self_check_report", {})
    artifacts = _save_free_debate_artifacts(
        workspace=workspace,
        session_id=session_id,
        round_index=output_payload["round_index"],
        output_payload=output_payload,
        diagnostics_payload=diagnostics_payload,
        session_data=session_data,
        transcript_info=transcript_info,
        response_audio=response_audio,
        video=video,
        warnings=warnings,
    )
    _append_process_log(process_log_path, f"Artifacts saved under: {run_dir}")
    _save_showcase_session_context(
        session_id,
        topic=topic,
        side=side,
        voice=voice,
        history=session_data.get("history", []),
        self_last_utterance=session_data.get("self_last_utterance", ""),
        session_file=session_file,
        latest_free_debate_artifacts=artifacts,
    )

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
        "diagnostics_url": artifacts["diagnostics_url"],
        "workflow": _free_debate_workflow_payload(diagnostics_payload),
        "artifacts": artifacts,
        "media": {
            "audio": response_audio,
            "video": video,
            "stage": _make_stage_payload_for_video(video),
        },
        "warnings": warnings,
    }
