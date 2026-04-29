from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from openai import OpenAI

from .config import LLMSettings, RUNTIME_DIR


MAX_JSON_RETRIES = 2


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


def _write_bad_json_output(module_name: str, text: str, error: Exception) -> Path:
    safe_name = "".join(ch for ch in module_name if ch.isalnum() or ch in {"_", "-"}) or "unknown"
    output_dir = RUNTIME_DIR / "llm_bad_json"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{safe_name}.txt"
    output_path.write_text(
        f"Parse error: {error}\n\nRaw model output:\n{text}",
        encoding="utf-8",
    )
    return output_path


class OpenAICompatibleJsonClient:
    def __init__(self, settings: LLMSettings) -> None:
        self._settings = settings
        self._client = OpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=settings.timeout,
        )

    def _create_completion(self, kwargs: dict[str, Any]) -> Any:
        try:
            return self._client.chat.completions.create(**kwargs)
        except Exception as exc:
            # Some OpenAI-compatible gateways do not support JSON mode.
            if "response_format" not in str(exc):
                raise
            fallback_kwargs = dict(kwargs)
            fallback_kwargs.pop("response_format", None)
            return self._client.chat.completions.create(**fallback_kwargs)

    def generate_json(
        self,
        module_name: str,
        system_prompt: str,
        user_prompt: str,
        json_schema: dict,
    ) -> dict[str, Any]:
        schema_text = json.dumps(json_schema, ensure_ascii=False, indent=2)
        base_prompt = (
            f"{user_prompt}\n\n"
            "请严格输出一个合法 JSON 对象，不要输出任何解释、Markdown 或代码块。"
            f"\n该对象必须满足下面的 JSON Schema:\n{schema_text}"
        )
        last_error: Exception | None = None
        last_text = ""

        for attempt in range(MAX_JSON_RETRIES + 1):
            prompt = base_prompt
            if attempt > 0:
                prompt = (
                    f"{base_prompt}\n\n"
                    "上一轮输出不是合法 JSON。请只返回修正后的 JSON 对象，不要解释。\n"
                    f"上一轮解析错误: {last_error}\n"
                    f"上一轮原始输出:\n{last_text[:6000]}"
                )

            kwargs: dict[str, Any] = {
                "model": self._settings.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0 if attempt > 0 else min(self._settings.temperature, 0.3),
                "top_p": self._settings.top_p,
                "response_format": {"type": "json_object"},
            }
            if self._settings.max_tokens is not None:
                kwargs["max_tokens"] = self._settings.max_tokens

            completion = self._create_completion(kwargs)
            last_text = completion.choices[0].message.content or ""
            try:
                return extract_json_object(last_text)
            except Exception as exc:
                last_error = exc
                _write_bad_json_output(module_name, last_text, exc)

        raise RuntimeError(f"模型连续返回非法 JSON，最后一次错误：{last_error}")
