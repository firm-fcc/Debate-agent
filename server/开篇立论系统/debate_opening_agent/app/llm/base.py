from __future__ import annotations

from typing import Protocol


class LLMJsonClient(Protocol):
    def generate_json(self, module_name: str, system_prompt: str, user_prompt: str, json_schema: dict) -> dict:
        """Generate strict JSON payload for a module."""

