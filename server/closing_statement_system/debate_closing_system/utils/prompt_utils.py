import json
from pathlib import Path
from typing import Any, Dict

PROMPT_ROOT = Path(__file__).resolve().parent.parent / "prompts"


def load_system_prompt(agent_name: str) -> str:
    path = PROMPT_ROOT / agent_name / "system.txt"
    return path.read_text(encoding="utf-8-sig").strip()


def render_user_prompt(agent_name: str, payload: Dict[str, Any]) -> str:
    path = PROMPT_ROOT / agent_name / "user.txt"
    template = path.read_text(encoding="utf-8-sig")
    payload_json = json.dumps(payload, ensure_ascii=False)
    return template.replace("{{payload_json}}", payload_json).strip()
