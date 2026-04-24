from typing import Any, Dict, List, Optional


MAX_JSON_RETRIES = 2


class VolcengineOpenAIClient:
    """OpenAI-compatible client for Volcengine (Doubao via Ark/LAS)."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        temperature: float = 0.7,
        top_p: float = 1.0,
        max_tokens: Optional[int] = None,
        timeout: Optional[float] = None,
        extra_body: Optional[Dict[str, Any]] = None,
    ) -> None:
        try:
            from openai import OpenAI
        except Exception as exc:  # pragma: no cover
            raise RuntimeError(
                "Missing dependency: openai. Install with `pip install --upgrade \"openai>=1.0\"`"
            ) from exc

        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)
        self._model = model
        self._temperature = temperature
        self._top_p = top_p
        self._max_tokens = max_tokens
        self._extra_body = extra_body or {}
        self._usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "request_count": 0,
        }

    def _build_messages(self, system_prompt: str, user_prompt: str) -> List[Dict[str, str]]:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})
        return messages

    def _extract_usage_value(self, usage: Any, field: str) -> int:
        if usage is None:
            return 0
        if isinstance(usage, dict):
            try:
                return int(usage.get(field, 0) or 0)
            except (TypeError, ValueError):
                return 0
        try:
            return int(getattr(usage, field, 0) or 0)
        except (TypeError, ValueError):
            return 0

    def _record_usage(self, completion: Any) -> None:
        usage = getattr(completion, "usage", None)
        prompt_tokens = self._extract_usage_value(usage, "prompt_tokens")
        completion_tokens = self._extract_usage_value(usage, "completion_tokens")
        total_tokens = self._extract_usage_value(usage, "total_tokens")

        if total_tokens == 0 and (prompt_tokens or completion_tokens):
            total_tokens = prompt_tokens + completion_tokens

        self._usage["prompt_tokens"] += prompt_tokens
        self._usage["completion_tokens"] += completion_tokens
        self._usage["total_tokens"] += total_tokens
        self._usage["request_count"] += 1

    def get_usage_metrics(self) -> Dict[str, int]:
        return dict(self._usage)

    def reset_usage_metrics(self) -> None:
        self._usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "request_count": 0,
        }

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        response_format: Optional[Dict[str, str]] = None,
        temperature: Optional[float] = None,
    ) -> str:
        messages = self._build_messages(system_prompt, user_prompt)
        kwargs: Dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": self._temperature if temperature is None else temperature,
            "top_p": self._top_p,
        }
        if self._max_tokens is not None:
            kwargs["max_tokens"] = self._max_tokens
        if response_format is not None:
            kwargs["response_format"] = response_format
        if self._extra_body:
            kwargs["extra_body"] = self._extra_body

        try:
            completion = self._client.chat.completions.create(**kwargs)
        except Exception as exc:
            # Some OpenAI-compatible gateways do not support JSON mode.
            if "response_format" not in str(exc):
                raise
            kwargs.pop("response_format", None)
            completion = self._client.chat.completions.create(**kwargs)

        self._record_usage(completion)
        return completion.choices[0].message.content or ""

    def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        from .utils import extract_json

        base_prompt = (
            f"{user_prompt}\n\n"
            "请严格输出一个合法 JSON 对象，不要输出解释、Markdown 或代码块。"
        )
        last_error: Exception | None = None
        last_raw = ""

        for attempt in range(MAX_JSON_RETRIES + 1):
            prompt = base_prompt
            if attempt > 0:
                prompt = (
                    f"{base_prompt}\n\n"
                    "上一轮输出不是合法 JSON。请只返回修正后的 JSON 对象，不要解释。\n"
                    f"上一轮解析错误: {last_error}\n"
                    f"上一轮原始输出:\n{last_raw[:6000]}"
                )

            last_raw = self.generate_text(
                system_prompt,
                prompt,
                response_format={"type": "json_object"},
                temperature=0 if attempt > 0 else min(self._temperature, 0.3),
            )
            try:
                return extract_json(last_raw)
            except Exception as exc:
                last_error = exc

        raise RuntimeError(f"模型连续返回非法 JSON，最后一次错误：{last_error}")
