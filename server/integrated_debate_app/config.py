from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent
OPENING_AGENT_DIR = PROJECT_ROOT / "opening_statement_system" / "debate_opening_agent"
FREE_DEBATE_DIR = PROJECT_ROOT / "free_debate_system"
CLOSING_SYSTEM_DIR = PROJECT_ROOT / "closing_statement_system"
TACTICAL_ANALYSIS_DIR = PROJECT_ROOT / "tactical_analysis"
CLOSING_MODEL_CONFIG_PATH = CLOSING_SYSTEM_DIR / "model_config.json"
VIDEOS_DIR = PROJECT_ROOT / "videos"
RUNTIME_DIR = APP_DIR / "runtime"
FREE_DEBATE_CONFIG_PATH = FREE_DEBATE_DIR / "config.local.json"
SHOWCASE_SESSION_DIR = RUNTIME_DIR / "session_state"


def ensure_project_paths() -> None:
    for path in (PROJECT_ROOT, OPENING_AGENT_DIR, FREE_DEBATE_DIR, CLOSING_SYSTEM_DIR, TACTICAL_ANALYSIS_DIR):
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
        "free_debate_runs",
        "free_debate_audio",
        "closing_runs",
        "stage_video",
        "uploads",
        "transcripts",
        "diagnostics",
        "session_state",
        "tactical_analysis_runs",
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


def _load_closing_model_config_file() -> dict[str, Any]:
    if not CLOSING_MODEL_CONFIG_PATH.exists():
        return {}
    try:
        raw = read_json_file(CLOSING_MODEL_CONFIG_PATH)
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def _read_env_or_local(
    env_keys: tuple[str, ...],
    local_cfg: dict[str, Any],
    local_key: str,
    default: Any = None,
) -> Any:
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


def _to_bool(value: Any, default: bool) -> bool:
    if value in (None, ""):
        return default
    return str(value).strip().lower() not in {"0", "false", "no", "off"}


SHOWCASE_SAVE_PROCESS_LOGS = _to_bool(os.environ.get("SHOWCASE_SAVE_PROCESS_LOGS"), True)
SHOWCASE_SAVE_DEBUG_ARTIFACTS = _to_bool(os.environ.get("SHOWCASE_SAVE_DEBUG_ARTIFACTS"), True)
DEFAULT_MODEL_TIMEOUT_SEC = int(_to_timeout(os.environ.get("SHOWCASE_MODEL_TIMEOUT_SEC")) or 600)
DEFAULT_CLOSING_MODEL_TIMEOUT_SEC = int(_to_timeout(os.environ.get("SHOWCASE_CLOSING_MODEL_TIMEOUT_SEC")) or 720)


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
        timeout=_to_timeout(_read_env_or_local(("ARK_TIMEOUT",), local_cfg, "ARK_TIMEOUT", DEFAULT_MODEL_TIMEOUT_SEC)),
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
        temperature=_to_float(
            os.environ.get("OPENING_TEMPERATURE", os.environ.get("ARK_TEMPERATURE", 0.4)),
            0.4,
        ),
        top_p=_to_float(os.environ.get("OPENING_TOP_P", os.environ.get("ARK_TOP_P", 1.0)), 1.0),
        max_tokens=_to_int(os.environ.get("OPENING_MAX_TOKENS", os.environ.get("ARK_MAX_TOKENS"))),
        timeout=_to_timeout(os.environ.get("OPENING_TIMEOUT", os.environ.get("ARK_TIMEOUT", str(DEFAULT_MODEL_TIMEOUT_SEC)))),
    )


def get_closing_runtime_config_payload() -> dict[str, Any] | None:
    local_cfg = _load_free_debate_local_config()
    merged = dict(_load_closing_model_config_file())

    provider = str(
        os.environ.get("CLOSING_PROVIDER")
        or merged.get("provider")
        or "openai_compatible"
    ).strip()
    merged["provider"] = provider

    if provider == "deterministic":
        merged.setdefault("model_name", "local-deterministic-v1")
        merged.setdefault("temperature", 0.3)
        merged.setdefault("max_tokens", 2000)
        merged.setdefault("timeout_sec", DEFAULT_CLOSING_MODEL_TIMEOUT_SEC)
        merged.setdefault("max_retries", 2)
        merged.setdefault("retry_backoff_sec", 1.5)
        return merged

    merged["api_key"] = str(
        os.environ.get("CLOSING_API_KEY")
        or merged.get("api_key")
        or _read_env_or_local(("OPENAI_API_KEY", "ARK_API_KEY"), local_cfg, "ARK_API_KEY", "")
    ).strip()

    merged["model_name"] = str(
        os.environ.get("CLOSING_MODEL")
        or merged.get("model_name")
        or _read_env_or_local(("OPENAI_MODEL", "ARK_MODEL"), local_cfg, "ARK_MODEL", "doubao-seed-2-0-lite-260215")
    ).strip()

    merged["base_url"] = str(
        os.environ.get("CLOSING_BASE_URL")
        or merged.get("base_url")
        or _read_env_or_local(("OPENAI_BASE_URL", "ARK_BASE_URL"), local_cfg, "ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
    ).strip()

    merged["temperature"] = merged.get(
        "temperature",
        _to_float(
            os.environ.get("CLOSING_TEMPERATURE", os.environ.get("ARK_TEMPERATURE", 0.3)),
            0.3,
        ),
    )

    max_tokens = os.environ.get("CLOSING_MAX_TOKENS", os.environ.get("ARK_MAX_TOKENS"))
    if max_tokens not in (None, ""):
        merged["max_tokens"] = 2000 if _to_int(max_tokens) is None else _to_int(max_tokens)
    else:
        merged.setdefault("max_tokens", 2000)

    timeout_sec = os.environ.get("CLOSING_TIMEOUT", os.environ.get("ARK_TIMEOUT"))
    if timeout_sec not in (None, ""):
        parsed_timeout = _to_timeout(timeout_sec)
        merged["timeout_sec"] = DEFAULT_CLOSING_MODEL_TIMEOUT_SEC if parsed_timeout is None else int(parsed_timeout)
    else:
        parsed_timeout = _to_timeout(merged.get("timeout_sec"))
        merged["timeout_sec"] = DEFAULT_CLOSING_MODEL_TIMEOUT_SEC if parsed_timeout is None else int(parsed_timeout)

    retry_count = os.environ.get("CLOSING_MAX_RETRIES")
    retry_backoff = os.environ.get("CLOSING_RETRY_BACKOFF_SEC")
    if retry_count not in (None, ""):
        merged["max_retries"] = int(retry_count)
    else:
        merged.setdefault("max_retries", 2)
    if retry_backoff not in (None, ""):
        merged["retry_backoff_sec"] = float(retry_backoff)
    else:
        merged.setdefault("retry_backoff_sec", 1.5)

    if not str(merged.get("api_key", "")).strip() or not str(merged.get("model_name", "")).strip():
        return None
    return merged
