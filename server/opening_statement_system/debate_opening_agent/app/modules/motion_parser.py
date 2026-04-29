from __future__ import annotations

from app.llm.base import LLMJsonClient
from app.models.debate import OpeningStatementInput, TopicAnalysis
from app.modules._llm_utils import ask_model_for_schema


def motion_parser(input_data: OpeningStatementInput, client: LLMJsonClient) -> TopicAnalysis:
    """LLM-backed motion parser."""
    payload = {"motion": input_data.motion, "side": input_data.side}
    raw = ask_model_for_schema(
        client=client,
        module_name="motion_parser",
        prompt_name="motion_parser",
        payload=payload,
        schema_model=TopicAnalysis,
    )
    return TopicAnalysis.model_validate(raw)
