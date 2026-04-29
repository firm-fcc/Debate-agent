from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import (
    LLMSettings,
    RUNTIME_DIR,
    SHOWCASE_SAVE_DEBUG_ARTIFACTS,
    SHOWCASE_SAVE_PROCESS_LOGS,
    VIDEOS_DIR,
    ensure_project_paths,
    get_opening_llm_settings,
)
from .llm_adapters import OpenAICompatibleJsonClient
from .video_tools import create_duration_matched_speaking_video, locate_ffmpeg
from speech_tools.speech_io import TextToSpeechResult, synthesize_text_to_audio


ensure_project_paths()

from app.models.debate import OpeningStatementInput, OpeningStatementResult
from app.modules.argument_generator import argument_generator
from app.modules.argument_selector import argument_selector
from app.modules.burden_builder import burden_builder
from app.modules.criterion_builder import criterion_builder
from app.modules.evidence_retriever import retrieve_evidence_for_arguments
from app.modules.motion_parser import motion_parser
from app.modules.speech_writer import speech_writer
from app.validators.input_validator import validate_input


MAX_RENDERED_SPEAKING_VIDEO_SEC = 45.0


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def iso_now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class TimestampLogger:
    log_path: Path | None

    def __post_init__(self) -> None:
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, message: str) -> None:
        line = f"[{iso_now()}] {message}"
        print(line, flush=True)
        if self.log_path is None:
            return
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


@dataclass
class OpeningRunWorkspace:
    run_id: str
    run_dir: Path
    process_log_path: Path | None
    save_debug_artifacts: bool
    logger: TimestampLogger


@dataclass
class OpeningRunArtifacts:
    workspace: OpeningRunWorkspace
    attempt_index: int
    attempt_id: str
    attempt_dir: Path
    input_path: Path | None
    result_path: Path
    manifest_path: Path
    opening_result: dict[str, Any]
    speech_text: str
    audio_result: TextToSpeechResult | None
    video_path: Path | None
    warnings: list[str]

    @property
    def audio_duration_sec(self) -> float | None:
        if self.audio_result is None:
            return None
        return self.audio_result.duration_sec


def save_json(path: Path, payload: Any, logger: TimestampLogger) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.write(f"Saved JSON: {path}")


def save_json_if_enabled(path: Path, payload: Any, logger: TimestampLogger, enabled: bool) -> Path | None:
    if not enabled:
        return None
    save_json(path, payload, logger)
    return path


def short_text(text: str, limit: int = 160) -> str:
    compact = " ".join(text.split())
    return compact if len(compact) <= limit else compact[: limit - 3] + "..."


def create_opening_run_workspace(run_id: str | None = None) -> OpeningRunWorkspace:
    resolved_run_id = run_id or timestamp()
    run_dir = (RUNTIME_DIR / "opening_runs" / resolved_run_id).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    process_log_path = run_dir / f"process_{resolved_run_id}.log" if SHOWCASE_SAVE_PROCESS_LOGS else None
    logger = TimestampLogger(process_log_path)
    return OpeningRunWorkspace(
        run_id=resolved_run_id,
        run_dir=run_dir,
        process_log_path=process_log_path,
        save_debug_artifacts=SHOWCASE_SAVE_DEBUG_ARTIFACTS,
        logger=logger,
    )


def write_error_trace(attempt_dir: Path, exc: Exception) -> Path:
    import traceback

    error_path = attempt_dir / f"error_{timestamp()}.txt"
    error_path.write_text(traceback.format_exc(), encoding="utf-8")
    return error_path


def is_non_retryable_opening_error(exc: Exception) -> bool:
    message = str(exc)
    hard_fail_markers = (
        "SetLimitExceeded",
        "Safe Experience Mode",
        "TooManyRequests",
        "401",
        "Incorrect API key",
        "api key",
    )
    return any(marker in message for marker in hard_fail_markers)


def _build_opening_client(timeout_sec: float | None, max_tokens: int | None) -> OpenAICompatibleJsonClient:
    settings = get_opening_llm_settings()
    if settings is None:
        raise RuntimeError("缺少开篇立论模型配置。")

    effective_settings: LLMSettings = settings
    if timeout_sec is not None or max_tokens is not None:
        effective_settings = replace(
            settings,
            timeout=timeout_sec if timeout_sec is not None else settings.timeout,
            max_tokens=max_tokens if max_tokens is not None else settings.max_tokens,
        )
    return OpenAICompatibleJsonClient(effective_settings)


def run_opening_attempt(
    *,
    motion: str,
    side: str,
    voice: str,
    workspace: OpeningRunWorkspace,
    attempt_index: int = 1,
    timeout_sec: float | None = None,
    max_tokens: int | None = None,
    raise_on_media_failure: bool = False,
) -> OpeningRunArtifacts:
    logger = workspace.logger
    attempt_id = f"attempt_{attempt_index:02d}_{timestamp()}"
    attempt_dir = workspace.run_dir / attempt_id
    attempt_dir.mkdir(parents=True, exist_ok=True)

    logger.write(f"Attempt {attempt_index} started. Directory: {attempt_dir}")

    client = _build_opening_client(timeout_sec, max_tokens)
    input_doc = OpeningStatementInput(motion=motion, side=side)

    logger.write("Validating input document.")
    validate_input(input_doc)
    input_path = save_json_if_enabled(
        attempt_dir / f"input_{timestamp()}.json",
        {"motion": motion, "side": side, "voice": voice},
        logger,
        workspace.save_debug_artifacts,
    )

    logger.write("Running step 1/6: motion_parser")
    topic_analysis = motion_parser(input_data=input_doc, client=client)
    save_json_if_enabled(
        attempt_dir / f"01_topic_analysis_{timestamp()}.json",
        topic_analysis.model_dump(),
        logger,
        workspace.save_debug_artifacts,
    )

    logger.write("Running step 2/6: burden_builder")
    stance_model = burden_builder(
        motion=input_doc.motion,
        side=input_doc.side,
        topic_analysis=topic_analysis,
        client=client,
    )
    save_json_if_enabled(
        attempt_dir / f"02_stance_model_{timestamp()}.json",
        stance_model.model_dump(),
        logger,
        workspace.save_debug_artifacts,
    )

    logger.write("Running step 3/6: criterion_builder")
    judging_criterion = criterion_builder(
        motion=input_doc.motion,
        side=input_doc.side,
        topic_analysis=topic_analysis,
        stance_model=stance_model,
        client=client,
    )
    save_json_if_enabled(
        attempt_dir / f"03_judging_criterion_{timestamp()}.json",
        judging_criterion.model_dump(),
        logger,
        workspace.save_debug_artifacts,
    )

    logger.write("Running step 4/6: argument_generator")
    candidate_arguments = argument_generator(
        motion=input_doc.motion,
        side=input_doc.side,
        topic_analysis=topic_analysis,
        stance_model=stance_model,
        judging_criterion=judging_criterion,
        client=client,
    )
    save_json_if_enabled(
        attempt_dir / f"04_candidate_arguments_{timestamp()}.json",
        [item.model_dump() for item in candidate_arguments],
        logger,
        workspace.save_debug_artifacts,
    )

    logger.write("Running step 5/6: argument_selector")
    selected_arguments = argument_selector(
        motion=input_doc.motion,
        side=input_doc.side,
        judging_criterion=judging_criterion,
        candidate_arguments=candidate_arguments,
        client=client,
    )
    save_json_if_enabled(
        attempt_dir / f"05_selected_arguments_{timestamp()}.json",
        [item.model_dump() for item in selected_arguments],
        logger,
        workspace.save_debug_artifacts,
    )

    logger.write("Running local evidence retrieval.")
    retrieved_evidence = retrieve_evidence_for_arguments(
        motion=input_doc.motion,
        selected_arguments=selected_arguments,
    )
    save_json_if_enabled(
        attempt_dir / f"06_retrieved_evidence_{timestamp()}.json",
        [item.model_dump() for item in retrieved_evidence],
        logger,
        workspace.save_debug_artifacts,
    )

    logger.write("Running final speech_writer step.")
    first_speech = speech_writer(
        motion=input_doc.motion,
        side=input_doc.side,
        topic_analysis=topic_analysis,
        stance_model=stance_model,
        judging_criterion=judging_criterion,
        selected_arguments=selected_arguments,
        retrieved_evidence=retrieved_evidence,
        client=client,
    )
    save_json_if_enabled(
        attempt_dir / f"07_first_speech_{timestamp()}.json",
        first_speech.model_dump(),
        logger,
        workspace.save_debug_artifacts,
    )

    result = OpeningStatementResult(
        motion=input_doc.motion,
        side=input_doc.side,
        topic_analysis=topic_analysis,
        stance_model=stance_model,
        judging_criterion=judging_criterion,
        candidate_arguments=candidate_arguments,
        selected_arguments=selected_arguments,
        retrieved_evidence=retrieved_evidence,
        first_speech=first_speech,
    )
    result_path = attempt_dir / f"opening_result_{timestamp()}.json"
    result_payload = result.model_dump()
    save_json(result_path, result_payload, logger)
    logger.write(f"Opening speech preview: {short_text(first_speech.speech_text)}")

    warnings: list[str] = []
    audio_result: TextToSpeechResult | None = None
    video_path: Path | None = None

    logger.write("Starting real TTS synthesis.")
    audio_output_path = attempt_dir / f"opening_audio_{timestamp()}.wav"
    try:
        audio_result = synthesize_text_to_audio(first_speech.speech_text, audio_output_path, voice=voice)
        logger.write(f"Audio saved: {audio_result.wav_path}")
    except Exception as exc:
        warnings.append(f"语音生成失败：{exc}")
        logger.write(f"TTS failed: {exc}")
        if raise_on_media_failure:
            raise

    if audio_result is not None and audio_result.duration_sec <= MAX_RENDERED_SPEAKING_VIDEO_SEC:
        logger.write("Starting speaking video rendering.")
        speaking_source = VIDEOS_DIR / "dalispeaking.mp4"
        rendered_video_path = attempt_dir / f"opening_video_{timestamp()}.mp4"
        try:
            create_duration_matched_speaking_video(
                source_video_path=speaking_source,
                output_path=rendered_video_path,
                duration_sec=audio_result.duration_sec,
            )
            video_path = rendered_video_path
            logger.write(f"Video saved: {video_path}")
        except Exception as exc:
            warnings.append(f"匹配 speaking 视频失败：{exc}")
            logger.write(f"Speaking video render failed: {exc}")
            if raise_on_media_failure:
                raise
    elif audio_result is not None:
        logger.write(
            "Skipping duration-matched speaking video rendering because audio is long; "
            "frontend will loop the speaking asset until audio ends."
        )

    manifest = {
        "run_completed_at": iso_now(),
        "run_id": workspace.run_id,
        "attempt_id": attempt_id,
        "motion": motion,
        "side": side,
        "voice": voice,
        "process_log_path": str(workspace.process_log_path) if workspace.process_log_path else None,
        "result_json_path": str(result_path),
        "audio_wav_path": str(Path(audio_result.wav_path)) if audio_result else None,
        "audio_pcm_path": str(Path(audio_result.pcm_path)) if audio_result else None,
        "audio_duration_sec": audio_result.duration_sec if audio_result else None,
        "audio_provider": audio_result.provider if audio_result else None,
        "video_mp4_path": str(video_path) if video_path else None,
        "ffmpeg_path": str(locate_ffmpeg()) if locate_ffmpeg() else None,
        "warnings": warnings,
    }
    manifest_path = attempt_dir / f"opening_manifest_{timestamp()}.json"
    save_json(manifest_path, manifest, logger)

    return OpeningRunArtifacts(
        workspace=workspace,
        attempt_index=attempt_index,
        attempt_id=attempt_id,
        attempt_dir=attempt_dir,
        input_path=input_path,
        result_path=result_path,
        manifest_path=manifest_path,
        opening_result=result_payload,
        speech_text=first_speech.speech_text,
        audio_result=audio_result,
        video_path=video_path,
        warnings=warnings,
    )
