from typing import Any, Dict
from .utils import extract_json


class LLMClient:
    """Override generate_text to connect to your LLM provider."""

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        raise NotImplementedError("Please implement generate_text in a subclass.")

    def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        raw = self.generate_text(system_prompt, user_prompt)
        return extract_json(raw)

