from __future__ import annotations

from pydantic import BaseModel, Field

from app.llm.base import LLMJsonClient
from app.models.debate import CandidateArgument, JudgingCriterion
from app.modules._llm_utils import ask_model_for_schema


class SelectedArgumentList(BaseModel):
    items: list[CandidateArgument] = Field(min_length=2, max_length=3)


def argument_selector(
    motion: str,
    side: str,
    judging_criterion: JudgingCriterion,
    candidate_arguments: list[CandidateArgument],
    client: LLMJsonClient,
) -> list[CandidateArgument]:
    """LLM-backed argument selector."""
    payload = {
        "motion": motion,
        "side": side,
        "judging_criterion": judging_criterion.model_dump(),
        "candidate_arguments": [x.model_dump() for x in candidate_arguments],
    }
    raw = ask_model_for_schema(
        client=client,
        module_name="argument_selector",
        prompt_name="argument_selector",
        payload=payload,
        schema_model=SelectedArgumentList,
    )
    return SelectedArgumentList.model_validate(raw).items
