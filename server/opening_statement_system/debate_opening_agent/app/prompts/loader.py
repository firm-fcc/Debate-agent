from __future__ import annotations

import json
from pathlib import Path


def _read_text(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


def load_system_prompt(module_name: str) -> str:
    prompt_path = Path(__file__).resolve().parent / module_name / "system.txt"
    return _read_text(prompt_path)


def build_user_prompt(module_name: str, payload: dict) -> str:
    prompt_path = Path(__file__).resolve().parent / module_name / "user.txt"
    user_template = _read_text(prompt_path)
    payload_json = json.dumps(payload, ensure_ascii=False, indent=2)
    return user_template.replace("{{INPUT_JSON}}", payload_json)
