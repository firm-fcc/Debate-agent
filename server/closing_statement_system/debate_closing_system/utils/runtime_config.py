import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict


@dataclass
class ModelRuntimeConfig:
    provider: str
    model_name: str
    api_key: str
    base_url: str
    temperature: float
    max_tokens: int
    timeout_sec: int | None
    max_retries: int
    retry_backoff_sec: float
    input_path: str
    output_path: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ModelRuntimeConfig":
        has_ark_style = any(k in data for k in ("ARK_API_KEY", "ARK_BASE_URL", "ARK_MODEL"))

        provider = str(data.get("provider", "openai_compatible" if has_ark_style else "deterministic"))

        model_name = str(
            data.get("model_name")
            or data.get("ARK_MODEL")
            or "local-deterministic-v1"
        )

        api_key = str(data.get("api_key") or data.get("ARK_API_KEY") or "").strip()
        if not api_key:
            api_key = (
                os.getenv("ARK_API_KEY", "").strip()
                or os.getenv("OPENAI_API_KEY", "").strip()
            )

        base_url = str(
            data.get("base_url")
            or data.get("ARK_BASE_URL")
            or "https://api.openai.com/v1"
        )

        temperature_val = data.get("temperature", data.get("ARK_TEMPERATURE", 0.3))

        max_tokens_val = data.get("max_tokens", data.get("ARK_MAX_TOKENS", 2000))
        if max_tokens_val is None:
            max_tokens_val = 2000

        timeout_val = data.get("timeout_sec", data.get("ARK_TIMEOUT", 720))
        if timeout_val in (None, "", "null"):
            timeout_val = 720

        return cls(
            provider=provider,
            model_name=model_name,
            api_key=api_key,
            base_url=base_url,
            temperature=float(temperature_val),
            max_tokens=int(max_tokens_val),
            timeout_sec=int(timeout_val),
            max_retries=int(data.get("max_retries", 2)),
            retry_backoff_sec=float(data.get("retry_backoff_sec", 1.5)),
            input_path=str(data.get("input_path", "tests/fixtures/sample_case_ai_college.json")),
            output_path=str(data.get("output_path", "closing_output.json")),
        )


def load_runtime_config(path: str = "model_config.json") -> ModelRuntimeConfig:
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(
            f"Config file not found: {config_path.resolve()}\n"
            "Please create model_config.json before running."
        )
    data = json.loads(config_path.read_text(encoding="utf-8-sig"))
    return ModelRuntimeConfig.from_dict(data)
