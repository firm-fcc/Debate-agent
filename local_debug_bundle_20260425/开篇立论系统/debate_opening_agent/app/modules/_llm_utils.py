from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from app.llm.base import LLMJsonClient
from app.prompts.loader import build_user_prompt, load_system_prompt


def ask_model_for_schema(
    client: LLMJsonClient,
    module_name: str,
    prompt_name: str,
    payload: dict[str, Any],
    schema_model: type[BaseModel],
) -> dict[str, Any]:
    system_prompt = load_system_prompt(prompt_name)
    user_prompt = build_user_prompt(prompt_name, payload)
    return client.generate_json(
        module_name=module_name,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        json_schema=schema_model.model_json_schema(),
    )
