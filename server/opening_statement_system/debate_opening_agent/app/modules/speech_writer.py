from __future__ import annotations

import re

from app.llm.base import LLMJsonClient
from app.models.debate import (
    CandidateArgument,
    FirstSpeech,
    JudgingCriterion,
    RetrievedEvidence,
    StanceModel,
    TopicAnalysis,
)
from app.modules._llm_utils import ask_model_for_schema

TARGET_SPEECH_CHARS = 1000
MAX_SPEECH_CHARS = 1100


def _cn_char_len(text: str) -> int:
    return len(re.sub(r"\s+", "", text))


def _clamp_speech_text(text: str, target: int = TARGET_SPEECH_CHARS, max_chars: int = MAX_SPEECH_CHARS) -> str:
    if _cn_char_len(text) <= max_chars:
        return text

    # 优先按句截断，尽量保留完整语义段落
    pieces = re.split(r"(?<=[。！？；])", text)
    kept: list[str] = []
    for piece in pieces:
        if not piece.strip():
            continue
        candidate = "".join(kept) + piece
        if _cn_char_len(candidate) > target:
            break
        kept.append(piece)

    if kept:
        trimmed = "".join(kept).strip()
    else:
        trimmed = text[:target].strip()

    if not re.search(r"[。！？]$", trimmed):
        trimmed = trimmed.rstrip("，、；：") + "。"
    return trimmed


def speech_writer(
    motion: str,
    side: str,
    topic_analysis: TopicAnalysis,
    stance_model: StanceModel,
    judging_criterion: JudgingCriterion,
    selected_arguments: list[CandidateArgument],
    retrieved_evidence: list[RetrievedEvidence],
    client: LLMJsonClient,
) -> FirstSpeech:
    """LLM-backed speech writer."""
    payload = {
        "motion": motion,
        "side": side,
        "topic_analysis": topic_analysis.model_dump(),
        "stance_model": stance_model.model_dump(),
        "judging_criterion": judging_criterion.model_dump(),
        "selected_arguments": [x.model_dump() for x in selected_arguments],
        "retrieved_evidence": [x.model_dump() for x in retrieved_evidence],
    }
    raw = ask_model_for_schema(
        client=client,
        module_name="speech_writer",
        prompt_name="speech_writer",
        payload=payload,
        schema_model=FirstSpeech,
    )
    if isinstance(raw, dict) and isinstance(raw.get("speech_text"), str):
        raw["speech_text"] = _clamp_speech_text(raw["speech_text"])
    return FirstSpeech.model_validate(raw)
