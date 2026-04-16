from __future__ import annotations

import json
from typing import Any

from openai import OpenAI

from .config import LLMSettings


def extract_json_object(text: str) -> dict[str, Any]:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in LLM output.")
    candidate = text[start : end + 1]
    payload = json.loads(candidate)
    if not isinstance(payload, dict):
        raise ValueError("LLM output was not a JSON object.")
    return payload


class OpenAICompatibleJsonClient:
    def __init__(self, settings: LLMSettings) -> None:
        self._settings = settings
        self._client = OpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=settings.timeout,
        )

    def generate_json(
        self,
        module_name: str,
        system_prompt: str,
        user_prompt: str,
        json_schema: dict,
    ) -> dict[str, Any]:
        schema_text = json.dumps(json_schema, ensure_ascii=False, indent=2)
        augmented_user_prompt = (
            f"{user_prompt}\n\n"
            "请严格输出一个 JSON 对象，不要输出任何解释、Markdown 或代码块。"
            f"\n该对象必须满足下面的 JSON Schema：\n{schema_text}"
        )
        kwargs: dict[str, Any] = {
            "model": self._settings.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": augmented_user_prompt},
            ],
            "temperature": self._settings.temperature,
            "top_p": self._settings.top_p,
        }
        if self._settings.max_tokens is not None:
            kwargs["max_tokens"] = self._settings.max_tokens

        completion = self._client.chat.completions.create(**kwargs)
        text = completion.choices[0].message.content or ""
        return extract_json_object(text)
