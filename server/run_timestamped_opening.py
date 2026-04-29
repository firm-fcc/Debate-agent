from __future__ import annotations

import argparse
import json
import os
import time
import traceback
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from integrated_debate_app.config import LLMSettings, RUNTIME_DIR, VIDEOS_DIR, get_opening_llm_settings
from integrated_debate_app.llm_adapters import OpenAICompatibleJsonClient
from integrated_debate_app.video_tools import create_duration_matched_speaking_video, locate_ffmpeg
from speech_tools.speech_io import synthesize_text_to_audio


PROJECT_ROOT = Path(__file__).resolve().parent
OPENING_AGENT_DIR = PROJECT_ROOT / "opening_statement_system" / "debate_opening_agent"

import sys

for path in (PROJECT_ROOT, OPENING_AGENT_DIR):
    path_str = str(path)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)

from app.models.debate import OpeningStatementInput, OpeningStatementResult
from app.modules.argument_generator import argument_generator
from app.modules.argument_selector import argument_selector
from app.modules.burden_builder import burden_builder
from app.modules.criterion_builder import criterion_builder
from app.modules.evidence_retriever import retrieve_evidence_for_arguments
from app.modules.motion_parser import motion_parser
from app.modules.speech_writer import speech_writer
from app.validators.input_validator import validate_input


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _iso_now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class TimestampLogger:
    def __init__(self, log_path: Path) -> None:
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, message: str) -> None:
        line = f"[{_iso_now()}] {message}"
        print(line, flush=True)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def _save_json(path: Path, payload: Any, logger: TimestampLogger) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.write(f"Saved JSON: {path}")


def _short_text(text: str, limit: int = 160) -> str:
    compact = " ".join(text.split())
    return compact if len(compact) <= limit else compact[: limit - 3] + "..."


def _is_non_retryable(exc: Exception) -> bool:
    message = str(exc)
    hard_fail_markers = (
        "SetLimitExceeded",
        "Safe Experience Mode",
        "TooManyRequests",
        "401",
        "Incorrect API key",
        "api key",
        "当前配置的方舟模型不可用",
        "请求过载或额度受限",
    )
    return any(marker in message for marker in hard_fail_markers)


def _build_opening_client(timeout_sec: float, max_tokens: int | None) -> OpenAICompatibleJsonClient:
    settings = get_opening_llm_settings()
    if settings is None:
        raise RuntimeError("缺少开篇立论模型配置。")
    effective_settings: LLMSettings = replace(settings, timeout=timeout_sec, max_tokens=max_tokens)
    return OpenAICompatibleJsonClient(effective_settings)


def _run_opening_pipeline(
    *,
    motion: str,
    side: str,
    voice: str,
    timeout_sec: float,
    max_tokens: int | None,
    attempt_dir: Path,
    logger: TimestampLogger,
) -> dict[str, Any]:
    client = _build_opening_client(timeout_sec, max_tokens)
    input_doc = OpeningStatementInput(motion=motion, side=side)

    logger.write("Validating input document.")
    validate_input(input_doc)
    _save_json(
        attempt_dir / f"input_{_timestamp()}.json",
        {"motion": motion, "side": side, "voice": voice},
        logger,
    )

    logger.write("Running step 1/6: motion_parser")
    topic_analysis = motion_parser(input_data=input_doc, client=client)
    _save_json(attempt_dir / f"01_topic_analysis_{_timestamp()}.json", topic_analysis.model_dump(), logger)

    logger.write("Running step 2/6: burden_builder")
    stance_model = burden_builder(
        motion=input_doc.motion,
        side=input_doc.side,
        topic_analysis=topic_analysis,
        client=client,
    )
    _save_json(attempt_dir / f"02_stance_model_{_timestamp()}.json", stance_model.model_dump(), logger)

    logger.write("Running step 3/6: criterion_builder")
    judging_criterion = criterion_builder(
        motion=input_doc.motion,
        side=input_doc.side,
        topic_analysis=topic_analysis,
        stance_model=stance_model,
        client=client,
    )
    _save_json(
        attempt_dir / f"03_judging_criterion_{_timestamp()}.json",
        judging_criterion.model_dump(),
        logger,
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
    _save_json(
        attempt_dir / f"04_candidate_arguments_{_timestamp()}.json",
        [item.model_dump() for item in candidate_arguments],
        logger,
    )

    logger.write("Running step 5/6: argument_selector")
    selected_arguments = argument_selector(
        motion=input_doc.motion,
        side=input_doc.side,
        judging_criterion=judging_criterion,
        candidate_arguments=candidate_arguments,
        client=client,
    )
    _save_json(
        attempt_dir / f"05_selected_arguments_{_timestamp()}.json",
        [item.model_dump() for item in selected_arguments],
        logger,
    )

    logger.write("Running local evidence retrieval.")
    retrieved_evidence = retrieve_evidence_for_arguments(
        motion=input_doc.motion,
        selected_arguments=selected_arguments,
    )
    _save_json(
        attempt_dir / f"06_retrieved_evidence_{_timestamp()}.json",
        [item.model_dump() for item in retrieved_evidence],
        logger,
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
    _save_json(attempt_dir / f"07_first_speech_{_timestamp()}.json", first_speech.model_dump(), logger)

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
    result_path = attempt_dir / f"opening_result_{_timestamp()}.json"
    _save_json(result_path, result.model_dump(), logger)
    logger.write(f"Opening speech preview: {_short_text(first_speech.speech_text)}")

    logger.write("Starting real TTS synthesis.")
    audio_output_path = attempt_dir / f"opening_audio_{_timestamp()}.wav"
    audio_result = synthesize_text_to_audio(first_speech.speech_text, audio_output_path, voice=voice)
    logger.write(f"Audio saved: {audio_result.wav_path}")

    logger.write("Starting speaking video rendering.")
    speaking_source = VIDEOS_DIR / "dalispeaking.mp4"
    rendered_video_path = attempt_dir / f"opening_video_{_timestamp()}.mp4"
    create_duration_matched_speaking_video(
        source_video_path=speaking_source,
        output_path=rendered_video_path,
        duration_sec=audio_result.duration_sec,
    )
    logger.write(f"Video saved: {rendered_video_path}")

    manifest = {
        "run_completed_at": _iso_now(),
        "motion": motion,
        "side": side,
        "voice": voice,
        "result_json_path": str(result_path),
        "audio_wav_path": str(Path(audio_result.wav_path)),
        "audio_pcm_path": str(Path(audio_result.pcm_path)),
        "audio_duration_sec": audio_result.duration_sec,
        "audio_provider": audio_result.provider,
        "video_mp4_path": str(rendered_video_path),
        "ffmpeg_path": str(locate_ffmpeg()) if locate_ffmpeg() else None,
    }
    manifest_path = attempt_dir / f"opening_manifest_{_timestamp()}.json"
    _save_json(manifest_path, manifest, logger)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a real opening-statement generation with timestamped logs.")
    parser.add_argument("--motion", default="大学生玩游戏时利大于弊还是弊大于利")
    parser.add_argument("--side", default="pro")
    parser.add_argument("--voice", default="Cherry")
    parser.add_argument("--attempts", type=int, default=5)
    parser.add_argument("--timeout-sec", type=float, default=90.0)
    parser.add_argument("--retry-wait-sec", type=float, default=3.0)
    parser.add_argument("--max-tokens", type=int, default=2200)
    args = parser.parse_args()

    os.environ.pop("USE_MOCK", None)

    run_id = _timestamp()
    run_dir = (RUNTIME_DIR / "opening_runs" / run_id).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    process_log_path = run_dir / f"process_{run_id}.log"
    logger = TimestampLogger(process_log_path)

    logger.write("Starting timestamped opening run.")
    logger.write(f"Run directory: {run_dir}")
    logger.write(f"Motion: {args.motion}")
    logger.write(f"Side: {args.side}")
    logger.write(f"Voice: {args.voice}")
    logger.write(f"Configured attempts: {args.attempts}")
    logger.write(f"Per-request timeout: {args.timeout_sec}s")
    logger.write(f"Per-request max tokens: {args.max_tokens}")

    last_error: Exception | None = None

    for attempt in range(1, args.attempts + 1):
        attempt_id = f"attempt_{attempt:02d}_{_timestamp()}"
        attempt_dir = run_dir / attempt_id
        attempt_dir.mkdir(parents=True, exist_ok=True)
        logger.write(f"Attempt {attempt}/{args.attempts} started. Directory: {attempt_dir}")

        try:
            manifest = _run_opening_pipeline(
                motion=args.motion,
                side=args.side,
                voice=args.voice,
                timeout_sec=args.timeout_sec,
                max_tokens=args.max_tokens,
                attempt_dir=attempt_dir,
                logger=logger,
            )
            logger.write("Opening run succeeded.")
            logger.write(f"Final manifest: {manifest['result_json_path']}")
            logger.write(f"Audio file: {manifest['audio_wav_path']}")
            logger.write(f"Video file: {manifest['video_mp4_path']}")
            return 0
        except Exception as exc:
            last_error = exc
            error_path = attempt_dir / f"error_{_timestamp()}.txt"
            error_path.write_text(traceback.format_exc(), encoding="utf-8")
            logger.write(f"Attempt {attempt} failed: {exc}")
            logger.write(f"Saved error trace: {error_path}")

            if _is_non_retryable(exc):
                logger.write("Detected non-retryable error. Stopping further attempts.")
                break

            if attempt < args.attempts:
                logger.write(f"Waiting {args.retry_wait_sec}s before retry.")
                time.sleep(args.retry_wait_sec)

    logger.write("Opening run finished without success.")
    if last_error is not None:
        raise SystemExit(f"Failed to complete opening run. Last error: {last_error}")
    raise SystemExit("Failed to complete opening run for an unknown reason.")


if __name__ == "__main__":
    raise SystemExit(main())
