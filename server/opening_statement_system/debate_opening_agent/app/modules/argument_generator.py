from __future__ import annotations

from pydantic import BaseModel, Field

from app.llm.base import LLMJsonClient
from app.models.debate import CandidateArgument, JudgingCriterion, StanceModel, TopicAnalysis
from app.modules._llm_utils import ask_model_for_schema


class CandidateArgumentList(BaseModel):
    items: list[CandidateArgument] = Field(min_length=4)


def argument_generator(
    motion: str,
    side: str,
    topic_analysis: TopicAnalysis,
    stance_model: StanceModel,
    judging_criterion: JudgingCriterion,
    client: LLMJsonClient,
) -> list[CandidateArgument]:
    """LLM-backed candidate argument generator."""
    payload = {
        "motion": motion,
        "side": side,
        "topic_analysis": topic_analysis.model_dump(),
        "stance_model": stance_model.model_dump(),
        "judging_criterion": judging_criterion.model_dump(),
    }
    raw = ask_model_for_schema(
        client=client,
        module_name="argument_generator",
        prompt_name="argument_generator",
        payload=payload,
        schema_model=CandidateArgumentList,
    )
    return CandidateArgumentList.model_validate(raw).items
