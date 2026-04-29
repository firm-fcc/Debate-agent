import json
import socket
import time
from urllib import request
from urllib.error import HTTPError, URLError


class OpenAICompatibleClient:
    """Minimal OpenAI-compatible chat-completions client (no extra deps)."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout_sec: int | None = 720,
        max_retries: int = 2,
        retry_backoff_sec: float = 1.5,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_sec = timeout_sec
        self.max_retries = max(0, max_retries)
        self.retry_backoff_sec = max(0.1, retry_backoff_sec)

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model_name: str,
        temperature: float,
        max_tokens: int,
        response_format: str,
    ) -> str:
        if not self.api_key:
            raise ValueError("api_key is required for openai_compatible provider")
        self._validate_api_key()

        endpoint = f"{self.base_url}/chat/completions"
        payload = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format == "json":
            payload["response_format"] = {"type": "json_object"}

        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = request.Request(
            endpoint,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )

        body = self._request_with_retry(req)
        parsed = json.loads(body)
        choices = parsed.get("choices", [])
        if not choices:
            raise RuntimeError("LLM response has no choices")

        message = choices[0].get("message", {})
        content = message.get("content", "")
        if isinstance(content, list):
            parts = [x.get("text", "") for x in content if isinstance(x, dict)]
            return "".join(parts)
        return str(content)

    def _validate_api_key(self) -> None:
        key = self.api_key.strip()
        if not key:
            raise ValueError("api_key is empty for openai_compatible provider")
        if key.startswith("<") and key.endswith(">"):
            raise ValueError("api_key looks like a placeholder. Please set a real API key.")
        if any(ch.isspace() for ch in key):
            raise ValueError("api_key contains whitespace. Please remove spaces/newlines.")

    def _request_with_retry(self, req: request.Request) -> str:
        total_attempts = self.max_retries + 1
        last_error: Exception | None = None

        for attempt in range(1, total_attempts + 1):
            try:
                if self.timeout_sec is None:
                    with request.urlopen(req) as resp:
                        return resp.read().decode("utf-8")
                with request.urlopen(req, timeout=self.timeout_sec) as resp:
                    return resp.read().decode("utf-8")
            except HTTPError as exc:
                details = exc.read().decode("utf-8", errors="ignore")
                retryable = exc.code in (408, 409, 429, 500, 502, 503, 504)
                if retryable and attempt < total_attempts:
                    time.sleep(self.retry_backoff_sec * attempt)
                    last_error = RuntimeError(f"LLM HTTP error {exc.code}: {details}")
                    continue
                raise RuntimeError(f"LLM HTTP error {exc.code}: {details}") from exc
            except (URLError, TimeoutError, socket.timeout) as exc:
                if attempt < total_attempts:
                    time.sleep(self.retry_backoff_sec * attempt)
                    last_error = RuntimeError(f"LLM connection timeout/error: {exc}")
                    continue
                raise RuntimeError(f"LLM connection timeout/error: {exc}") from exc

        raise last_error or RuntimeError("LLM request failed after retries")
