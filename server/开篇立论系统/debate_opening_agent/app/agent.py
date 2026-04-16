from __future__ import annotations

from app.llm.base import LLMJsonClient
from app.models.debate import OpeningStatementInput, OpeningStatementResult
from app.orchestrator.generate_opening_statement import generate_opening_statement


class OpeningStatementAgent:
    """Standard agent facade with strict JSON input/output contracts."""

    def __init__(self, client: LLMJsonClient) -> None:
        self.client = client

    def run(self, input_doc: OpeningStatementInput) -> OpeningStatementResult:
        return generate_opening_statement(input_doc, client=self.client)

