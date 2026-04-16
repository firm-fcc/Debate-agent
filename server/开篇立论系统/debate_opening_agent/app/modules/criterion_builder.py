from __future__ import annotations

from app.llm.base import LLMJsonClient
from app.models.debate import JudgingCriterion, StanceModel, TopicAnalysis
from app.modules._llm_utils import ask_model_for_schema


def criterion_builder(
    motion: str,
    side: str,
    topic_analysis: TopicAnalysis,
    stance_model: StanceModel,
    client: LLMJsonClient,
) -> JudgingCriterion:
    """LLM-backed judging criterion builder."""
    payload = {
        "motion": motion,
        "side": side,
        "topic_analysis": topic_analysis.model_dump(),
        "stance_model": stance_model.model_dump(),
    }
    raw = ask_model_for_schema(
        client=client,
        module_name="criterion_builder",
        prompt_name="criterion_builder",
        payload=payload,
        schema_model=JudgingCriterion,
    )
    return JudgingCriterion.model_validate(raw)
