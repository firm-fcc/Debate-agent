import json
from pathlib import Path
from typing import Any, Dict


def load_text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def render_template(template: str, data: Dict[str, Any]) -> str:
    # Simple safe substitution: only replace exact {key} tokens.
    rendered = template
    for key, value in data.items():
        rendered = rendered.replace("{" + key + "}", str(value))
    return rendered


def extract_json(text: str) -> Dict[str, Any]:
    # Best-effort: grab the first top-level JSON object in the output.
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in LLM output.")
    candidate = text[start : end + 1]
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError as exc:
        preview = candidate[:1200]
        raise ValueError(f"LLM output was not valid JSON: {exc}. Preview: {preview}") from exc
    if not isinstance(payload, dict):
        raise ValueError("LLM output was not a JSON object.")
    return payload


def read_json(path: str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path: str, payload: Any) -> None:
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
