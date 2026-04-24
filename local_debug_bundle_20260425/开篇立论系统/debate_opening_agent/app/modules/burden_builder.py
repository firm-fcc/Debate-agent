from __future__ import annotations

from app.llm.base import LLMJsonClient
from app.models.debate import StanceModel, TopicAnalysis
from app.modules._llm_utils import ask_model_for_schema


def burden_builder(
    motion: str, side: str, topic_analysis: TopicAnalysis, client: LLMJsonClient
) -> StanceModel:
    """LLM-backed burden builder."""
    payload = {
        "motion": motion,
        "side": side,
        "topic_analysis": topic_analysis.model_dump(),
    }
    raw = ask_model_for_schema(
        client=client,
        module_name="burden_builder",
        prompt_name="burden_builder",
        payload=payload,
        schema_model=StanceModel,
    )
    return StanceModel.model_validate(raw)
