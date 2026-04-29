from __future__ import annotations

import json
from typing import Any

from app.llm.base import LLMJsonClient


class OpenAIResponsesJsonClient(LLMJsonClient):
    """OpenAI Responses API client that enforces JSON schema output."""

    def __init__(self, model: str, api_key: str | None = None, base_url: str | None = None) -> None:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("openai package is required. Run: pip install openai") from exc

        self.model = model
        self.client = OpenAI(api_key=api_key, base_url=base_url)

    def generate_json(
        self, module_name: str, system_prompt: str, user_prompt: str, json_schema: dict
    ) -> dict[str, Any]:
        response = self.client.responses.create(
            model=self.model,
            input=[
                {"role": "system", "content": [{"type": "input_text", "text": system_prompt}]},
                {"role": "user", "content": [{"type": "input_text", "text": user_prompt}]},
            ],
            text={
                "format": {
                    "type": "json_schema",
                    "name": f"{module_name}_output",
                    "strict": True,
                    "schema": json_schema,
                }
            },
        )
        text_output = getattr(response, "output_text", None)
        if not text_output:
            raise RuntimeError(f"{module_name} failed: empty model output")
        return json.loads(text_output)

