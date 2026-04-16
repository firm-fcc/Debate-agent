from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent
OPENING_AGENT_DIR = PROJECT_ROOT / "开篇立论系统" / "debate_opening_agent"
FREE_DEBATE_DIR = PROJECT_ROOT / "自由辩论攻防系统"
VIDEOS_DIR = PROJECT_ROOT / "视频"
STATIC_DIR = APP_DIR / "static"
RUNTIME_DIR = APP_DIR / "runtime"
FREE_DEBATE_CONFIG_PATH = FREE_DEBATE_DIR / "config.local.json"


def ensure_project_paths() -> None:
    for path in (PROJECT_ROOT, OPENING_AGENT_DIR, FREE_DEBATE_DIR):
        path_str = str(path)
        if path_str not in sys.path:
            sys.path.insert(0, path_str)


ensure_project_paths()


@dataclass
class LLMSettings:
    api_key: str
    model: str
    base_url: str | None = None
    temperature: float = 0.7
    top_p: float = 1.0
    max_tokens: int | None = None
    timeout: float | None = None


def ensure_runtime_dirs() -> None:
    for relative in (
        "opening_audio",
        "opening_runs",
        "free_debate_audio",
        "stage_video",
        "uploads",
        "transcripts",
        "diagnostics",
    ):
        (RUNTIME_DIR / relative).mkdir(parents=True, exist_ok=True)


def read_json_file(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _load_free_debate_local_config() -> dict[str, Any]:
    if not FREE_DEBATE_CONFIG_PATH.exists():
        return {}
    try:
        raw = read_json_file(FREE_DEBATE_CONFIG_PATH)
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def _read_env_or_local(env_keys: tuple[str, ...], local_cfg: dict[str, Any], local_key: str, default: Any = None) -> Any:
    for env_key in env_keys:
        value = os.environ.get(env_key)
        if value not in (None, ""):
            return value
    local_value = local_cfg.get(local_key, default)
    return default if local_value in (None, "") else local_value


def _to_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_int(value: Any) -> int | None:
    if value in (None, "", "null"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_timeout(value: Any) -> float | None:
    if value in (None, "", "null"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def get_free_debate_llm_settings() -> LLMSettings | None:
    local_cfg = _load_free_debate_local_config()
    api_key = str(_read_env_or_local(("ARK_API_KEY",), local_cfg, "ARK_API_KEY", "")).strip()
    model = str(
        _read_env_or_local(
            ("ARK_MODEL",),
            local_cfg,
            "ARK_MODEL",
            "doubao-seed-2-0-lite-260215",
        )
    ).strip()
    base_url = str(
        _read_env_or_local(
            ("ARK_BASE_URL",),
            local_cfg,
            "ARK_BASE_URL",
            "https://ark.cn-beijing.volces.com/api/v3",
        )
    ).strip()
    if not api_key or not model:
        return None
    return LLMSettings(
        api_key=api_key,
        model=model,
        base_url=base_url,
        temperature=_to_float(
            _read_env_or_local(("ARK_TEMPERATURE",), local_cfg, "ARK_TEMPERATURE", 0.7),
            0.7,
        ),
        top_p=_to_float(
            _read_env_or_local(("ARK_TOP_P",), local_cfg, "ARK_TOP_P", 1.0),
            1.0,
        ),
        max_tokens=_to_int(_read_env_or_local(("ARK_MAX_TOKENS",), local_cfg, "ARK_MAX_TOKENS")),
        timeout=_to_timeout(_read_env_or_local(("ARK_TIMEOUT",), local_cfg, "ARK_TIMEOUT")),
    )


def get_opening_llm_settings() -> LLMSettings | None:
    local_cfg = _load_free_debate_local_config()
    api_key = str(
        _read_env_or_local(
            ("OPENING_API_KEY", "OPENAI_API_KEY", "ARK_API_KEY"),
            local_cfg,
            "ARK_API_KEY",
            "",
        )
    ).strip()
    model = str(
        _read_env_or_local(
            ("OPENING_MODEL", "OPENAI_MODEL", "ARK_MODEL"),
            local_cfg,
            "ARK_MODEL",
            "doubao-seed-2-0-lite-260215",
        )
    ).strip()
    base_url = str(
        _read_env_or_local(
            ("OPENING_BASE_URL", "OPENAI_BASE_URL", "ARK_BASE_URL"),
            local_cfg,
            "ARK_BASE_URL",
            "https://ark.cn-beijing.volces.com/api/v3",
        )
    ).strip()
    if not api_key or not model:
        return None
    return LLMSettings(
        api_key=api_key,
        model=model,
        base_url=base_url or None,
        temperature=_to_float(os.environ.get("OPENING_TEMPERATURE", os.environ.get("ARK_TEMPERATURE", 0.4)), 0.4),
        top_p=_to_float(os.environ.get("OPENING_TOP_P", os.environ.get("ARK_TOP_P", 1.0)), 1.0),
        max_tokens=_to_int(os.environ.get("OPENING_MAX_TOKENS", os.environ.get("ARK_MAX_TOKENS"))),
        timeout=_to_timeout(os.environ.get("OPENING_TIMEOUT", os.environ.get("ARK_TIMEOUT"))),
    )
