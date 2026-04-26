from __future__ import annotations

import json
import re
import uuid
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT, RUNTIME_DIR, TACTICAL_ANALYSIS_DIR, ensure_runtime_dirs
from .tactical_analysis_bridge import (
    OUTPUT_FILENAMES,
    format_tactical_analysis_markdown,
    load_tactical_analysis_results,
    run_tactical_analysis_suite,
)


FRONTEND_TO_TACTICAL_SIDE = {
    "proposition": "pro",
    "opposition": "con",
}

TACTICAL_TO_FRONTEND_SIDE = {
    "pro": "proposition",
    "con": "opposition",
}

FRONTEND_SIDE_LABELS = {
    "proposition": "正方",
    "opposition": "反方",
}

FRONTEND_TO_TACTICAL_STAGE = {
    "opening": "opening",
    "freeDebate": "free_debate",
    "closing": "closing",
}

TACTICAL_TO_FRONTEND_STAGE = {
    "opening": "opening",
    "free_debate": "freeDebate",
    "closing": "closing",
}

PHASE_LABELS = {
    "opening": "开篇陈词",
    "freeDebate": "自由辩论",
    "closing": "总结陈词",
}

DIMENSION_ID_MAP = {
    "立论建构能力": "clarity",
    "逻辑推演能力": "reasoning",
    "证据运用能力": "evidence",
    "回应与反驳能力": "response",
    "攻防协同能力": "tempo",
    "总结升维能力": "closing",
}

DEFAULT_PROMPTS = {
    "clashpoint_prompt": "prompts/clashpoint_prompt.txt",
    "claim_prompt": "prompts/claim_prompt.txt",
    "strategy_prompt": "prompts/strategy_prompt.txt",
    "sixdim_radar_prompt": "prompts/sixdim_radar_prompt.txt",
    "influence_curve_prompt": "prompts/influence_curve_prompt.txt",
    "round_heat_matrix_prompt": "prompts/round_heat_matrix_prompt.txt",
    "stage_summary_prompt": "prompts/stage_summary_prompt.txt",
    "key_round_review_prompt": "prompts/key_round_review_prompt.txt",
    "match_style_prompt": "prompts/match_style_prompt.txt",
    "final_summary_prompt": "prompts/final_summary_prompt.txt",
}

DEFAULT_OPTIONAL_INPUTS = {
    "sixdim_docx": "../六位能力建构.docx",
    "strategy_cards": "strategy_cards_refined.json",
}


def _strip_text(value: Any) -> str:
    return str(value or "").strip()


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _truncate_text(value: Any, max_length: int = 140) -> str:
    compact = " ".join(_strip_text(value).split())
    if len(compact) <= max_length:
        return compact
    return f"{compact[: max_length - 1].rstrip()}…"


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _resolve_path(base_dir: Path, raw_path: Any, default_value: str) -> str:
    value = _strip_text(raw_path) or default_value
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = (base_dir / candidate).resolve()
    return str(candidate)


def _sanitize_filename(value: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "-", _strip_text(value))
    return cleaned or "debate-report"


def _frontend_side(value: Any) -> str:
    side = _strip_text(value)
    if side in FRONTEND_TO_TACTICAL_SIDE:
        return side
    raise ValueError(f"Unsupported side: {value!r}")


def _frontend_stage(value: Any) -> str:
    stage = _strip_text(value)
    if stage in FRONTEND_TO_TACTICAL_STAGE:
        return stage
    raise ValueError(f"Unsupported stage: {value!r}")


def _opposite_frontend_side(side: str) -> str:
    return "opposition" if side == "proposition" else "proposition"


def _frontend_side_label(side: str) -> str:
    return FRONTEND_SIDE_LABELS.get(side, "该方")


def _tactical_side_to_frontend(side: Any) -> str | None:
    value = _strip_text(side).lower()
    return TACTICAL_TO_FRONTEND_SIDE.get(value)


def _tactical_stage_to_frontend(stage: Any) -> str:
    value = _strip_text(stage).lower()
    return TACTICAL_TO_FRONTEND_STAGE.get(value, "freeDebate")


def _dominant_side_to_frontend(side: Any) -> str:
    value = _strip_text(side).lower()
    return _tactical_side_to_frontend(value) or "balanced"


def _load_base_tactical_config() -> tuple[Path, dict[str, Any]]:
    candidates = [
        TACTICAL_ANALYSIS_DIR / "tactical_config.json",
        TACTICAL_ANALYSIS_DIR / "tactical_config.example.json",
    ]
    for path in candidates:
        if not path.exists():
            continue
        data = _read_json(path)
        if isinstance(data, dict):
            return path, data
    raise FileNotFoundError("未找到战术分析配置文件 tactical_config.json。")


def _build_runtime_model_config(
    run_dir: Path,
    model_config: Any,
    fallback_model_config_path: Path | None = None,
) -> Path | None:
    fallback_payload: dict[str, Any] = {}
    if fallback_model_config_path and fallback_model_config_path.exists():
        loaded = _read_json(fallback_model_config_path)
        if isinstance(loaded, dict):
            fallback_payload = loaded

    provided_config = model_config if isinstance(model_config, dict) else {}
    runtime_payload = {
        "api_key": _strip_text(provided_config.get("apiKey")) or _strip_text(fallback_payload.get("api_key")),
        "model": _strip_text(provided_config.get("modelName")) or _strip_text(fallback_payload.get("model")),
        "base_url": _strip_text(provided_config.get("baseUrl")) or _strip_text(fallback_payload.get("base_url")),
    }
    if not any(runtime_payload.values()):
        return None

    output_path = run_dir / "model_config.runtime.json"
    _write_json(output_path, {key: value for key, value in runtime_payload.items() if value})
    return output_path


def _build_runtime_tactical_config(
    run_dir: Path,
    base_config_path: Path,
    base_config: dict[str, Any],
    focus_side: str,
    runtime_model_config_path: Path | None,
) -> Path:
    base_dir = base_config_path.parent
    prompts_raw = base_config.get("prompts", {}) if isinstance(base_config.get("prompts"), dict) else {}
    optional_inputs_raw = base_config.get("optional_inputs", {}) if isinstance(base_config.get("optional_inputs"), dict) else {}

    model_config_path = runtime_model_config_path
    if model_config_path is None:
        model_config_path = Path(
            _resolve_path(base_dir, base_config.get("model_config_path"), "model_config.json")
        )

    runtime_config = {
        "focus_side": focus_side,
        "model_config_path": str(model_config_path.resolve()),
        "analysis_modules": base_config.get("analysis_modules", {}),
        "output_format": base_config.get("output_format", {}),
        "caching": base_config.get("caching", {}),
        "logging": base_config.get("logging", {}),
        "prompts": {
            key: _resolve_path(base_dir, prompts_raw.get(key), default_value)
            for key, default_value in DEFAULT_PROMPTS.items()
        },
        "optional_inputs": {
            key: _resolve_path(base_dir, optional_inputs_raw.get(key), default_value)
            for key, default_value in DEFAULT_OPTIONAL_INPUTS.items()
        },
    }

    output_path = run_dir / "tactical_config.runtime.json"
    _write_json(output_path, runtime_config)
    return output_path


def _normalize_request_messages(messages: Any, user_side: str) -> list[dict[str, str]]:
    if not isinstance(messages, list):
        raise ValueError("报告分析请求中的 messages 必须是数组。")

    normalized: list[dict[str, str]] = []
    for item in messages:
        if not isinstance(item, dict):
            continue
        content = _strip_text(item.get("content"))
        if not content:
            continue

        side = _strip_text(item.get("side"))
        if side not in FRONTEND_TO_TACTICAL_SIDE:
            role = _strip_text(item.get("role"))
            side = user_side if role == "user" else _opposite_frontend_side(user_side)

        stage = _frontend_stage(item.get("stage"))
        normalized.append(
            {
                "side": FRONTEND_TO_TACTICAL_SIDE[side],
                "stage": FRONTEND_TO_TACTICAL_STAGE[stage],
                "text": content,
            }
        )

    if not normalized:
        raise ValueError("当前辩论没有可供分析的有效发言。")
    return normalized


def _import_tactical_modules() -> tuple[Any, Any]:
    from format_for_frontend import format_tactical_analysis_payload
    from run_unified_analysis import TacticalAnalysisPipeline

    return TacticalAnalysisPipeline, format_tactical_analysis_payload


def _winner_side(results: dict[str, Any], user_side: str) -> str:
    influence = results.get("analysis_results", {}).get("influence_curve", {})
    winner = _tactical_side_to_frontend(influence.get("winner")) if isinstance(influence, dict) else None
    if winner:
        return winner

    sixdim = results.get("analysis_results", {}).get("sixdim_radar", {})
    dimensions = sixdim.get("dimensions", []) if isinstance(sixdim, dict) else []
    user_tactical = FRONTEND_TO_TACTICAL_SIDE[user_side]
    agent_tactical = FRONTEND_TO_TACTICAL_SIDE[_opposite_frontend_side(user_side)]
    user_total = sum(_safe_float(item.get(f"{user_tactical}_score")) for item in dimensions if isinstance(item, dict))
    agent_total = sum(_safe_float(item.get(f"{agent_tactical}_score")) for item in dimensions if isinstance(item, dict))
    return user_side if user_total >= agent_total else _opposite_frontend_side(user_side)


def _score_dimensions(results: dict[str, Any], user_side: str) -> list[dict[str, Any]]:
    sixdim = results.get("analysis_results", {}).get("sixdim_radar", {})
    dimensions = sixdim.get("dimensions", []) if isinstance(sixdim, dict) else []
    user_tactical = FRONTEND_TO_TACTICAL_SIDE[user_side]
    agent_tactical = FRONTEND_TO_TACTICAL_SIDE[_opposite_frontend_side(user_side)]

    payload: list[dict[str, Any]] = []
    for index, item in enumerate(dimensions, start=1):
        if not isinstance(item, dict):
            continue
        label = _strip_text(item.get("name")) or f"能力维度{index}"
        user_score = round(_safe_float(item.get(f"{user_tactical}_score")), 1)
        agent_score = round(_safe_float(item.get(f"{agent_tactical}_score")), 1)
        user_explanation = _strip_text(item.get(f"{user_tactical}_explanation"))
        agent_explanation = _strip_text(item.get(f"{agent_tactical}_explanation"))

        if abs(user_score - agent_score) <= 0.2:
            insight = f"双方在“{label}”上的表现非常接近，后续提升重点在细节稳定度。"
        elif user_score > agent_score:
            insight = _truncate_text(f"你方在“{label}”上更占优。{user_explanation}", max_length=120)
        else:
            insight = _truncate_text(f"数字人在“{label}”上更占优。{agent_explanation}", max_length=120)

        payload.append(
            {
                "id": DIMENSION_ID_MAP.get(label, f"dimension-{index}"),
                "label": label,
                "userScore": user_score,
                "agentScore": agent_score,
                "userExplanation": user_explanation,
                "agentExplanation": agent_explanation,
                "insight": insight,
            }
        )
    return payload


def _strategy_payload(results: dict[str, Any], user_side: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    strategy_root = results.get("analysis_results", {}).get("strategy_analysis", {})
    strategy_analysis = strategy_root.get("strategy_analysis", {}) if isinstance(strategy_root, dict) else {}
    top_strategies = strategy_analysis.get("top4_strategies_overall", []) if isinstance(strategy_analysis, dict) else []
    top_combos = strategy_analysis.get("top4_strategy_combinations", []) if isinstance(strategy_analysis, dict) else []
    matches = strategy_root.get("matches", []) if isinstance(strategy_root, dict) else []

    user_tactical = FRONTEND_TO_TACTICAL_SIDE[user_side]
    agent_tactical = FRONTEND_TO_TACTICAL_SIDE[_opposite_frontend_side(user_side)]
    match_counts: dict[str, Counter[str]] = defaultdict(Counter)
    for match in matches if isinstance(matches, list) else []:
        if not isinstance(match, dict):
            continue
        strategy_id = _strip_text(match.get("strategy_id"))
        side = _strip_text(match.get("side")).lower()
        if strategy_id and side in {"pro", "con"}:
            match_counts[strategy_id][side] += 1

    strategies: list[dict[str, Any]] = []
    strategies_by_id: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(top_strategies, start=1):
        if not isinstance(item, dict):
            continue

        strategy_id = _strip_text(item.get("strategy_id")) or f"strategy-{index}"
        label = _strip_text(item.get("strategy_name")) or strategy_id
        user_count = _safe_int(item.get(f"{user_tactical}_count"), match_counts[strategy_id][user_tactical])
        agent_count = _safe_int(item.get(f"{agent_tactical}_count"), match_counts[strategy_id][agent_tactical])
        usage_description = _strip_text(item.get("usage_description"))

        if user_count == agent_count:
            contrast = f"双方都在高频使用“{label}”维持攻防。"
        elif user_count > agent_count:
            contrast = f"你方更频繁使用“{label}”，说明这一策略是你的主要发力点。"
        else:
            contrast = f"数字人更频繁使用“{label}”，说明这块是对方的稳定武器。"

        payload = {
            "id": strategy_id,
            "label": label,
            "userCount": user_count,
            "agentCount": agent_count,
            "usageDescription": usage_description,
            "userSummary": _truncate_text(f"你方使用 {user_count} 次。{usage_description}", max_length=150),
            "agentSummary": _truncate_text(f"数字人使用 {agent_count} 次。{usage_description}", max_length=150),
            "combinationHint": _truncate_text(
                f"复盘时优先看“{label}”和其他高频策略如何接力出现，是否把局部交锋拉回主线。",
                max_length=120,
            ),
            "contrast": contrast,
        }
        strategies.append(payload)
        strategies_by_id[strategy_id] = payload

    combos: list[dict[str, Any]] = []
    for index, item in enumerate(top_combos, start=1):
        if not isinstance(item, dict):
            continue
        strategy_ids = [str(strategy_id) for strategy_id in item.get("strategy_ids", []) if strategy_id]
        user_combo_count = min(
            [strategies_by_id.get(strategy_id, {}).get("userCount", 0) for strategy_id in strategy_ids] or [0]
        )
        agent_combo_count = min(
            [strategies_by_id.get(strategy_id, {}).get("agentCount", 0) for strategy_id in strategy_ids] or [0]
        )
        combos.append(
            {
                "id": f"combo-{index}",
                "label": _strip_text(item.get("combination_name")) or f"策略组合 {index}",
                "userCount": user_combo_count,
                "agentCount": agent_combo_count,
                "totalCount": _safe_int(item.get("count"), user_combo_count + agent_combo_count),
                "explanation": _truncate_text(
                    "这组组合通常表示攻防动作在短时间内连用，值得回看其串联效果。"
                ),
            }
        )

    return strategies, combos


def _derive_clash_catalog(results: dict[str, Any]) -> list[dict[str, Any]]:
    clash_root = results.get("analysis_results", {}).get("clash_points", {})
    clash_points = clash_root.get("clash_points", []) if isinstance(clash_root, dict) else []
    catalog: list[dict[str, Any]] = []
    for index, item in enumerate(clash_points, start=1):
        if not isinstance(item, dict):
            continue
        title = _strip_text(item.get("clash_point")) or f"核心争点{index}"
        normalized_title = title if title.endswith("之争") else f"{title}之争"
        sub_disagreements = item.get("sub_disagreements", [])
        keywords = [title]
        if isinstance(sub_disagreements, list):
            for sub in sub_disagreements:
                if not isinstance(sub, dict):
                    continue
                keywords.extend(
                    [
                        _strip_text(sub.get("topic")),
                        _strip_text(sub.get("pro")),
                        _strip_text(sub.get("con")),
                        _strip_text(sub.get("explain")),
                    ]
                )
        catalog.append(
            {
                "id": f"clash-{index}",
                "title": normalized_title,
                "raw": item,
                "keywords": [keyword for keyword in keywords if keyword],
            }
        )
    return catalog


def _select_focus_labels(
    text: Any,
    clash_catalog: list[dict[str, Any]],
    fallback_labels: list[str],
) -> list[str]:
    content = _strip_text(text)
    if not content:
        return fallback_labels[:2]

    scored: list[tuple[int, str]] = []
    for clash in clash_catalog:
        score = 0
        for keyword in clash["keywords"]:
            keyword_text = _strip_text(keyword)
            if keyword_text and keyword_text in content:
                score += 1
        if score > 0:
            scored.append((score, clash["title"]))

    scored.sort(key=lambda item: (-item[0], item[1]))
    labels = [label for _, label in scored[:2]]
    return labels or fallback_labels[:2]


def _clash_points_payload(
    results: dict[str, Any],
    user_side: str,
    winner_side: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    catalog = _derive_clash_catalog(results)
    user_tactical = FRONTEND_TO_TACTICAL_SIDE[user_side]
    agent_tactical = FRONTEND_TO_TACTICAL_SIDE[_opposite_frontend_side(user_side)]

    payload: list[dict[str, Any]] = []
    title_to_id: dict[str, str] = {}
    for index, clash in enumerate(catalog, start=1):
        raw = clash["raw"]
        sub_disagreements = raw.get("sub_disagreements", []) if isinstance(raw.get("sub_disagreements"), list) else []
        disagreement_parts: list[str] = []
        summary_parts: list[str] = []
        user_points: list[str] = []
        agent_points: list[str] = []

        for sub in sub_disagreements:
            if not isinstance(sub, dict):
                continue
            topic = _strip_text(sub.get("topic"))
            user_value = _strip_text(sub.get(user_tactical))
            agent_value = _strip_text(sub.get(agent_tactical))
            explain = _strip_text(sub.get("explain"))

            if topic and (user_value or agent_value):
                disagreement_parts.append(f"{topic}上，双方分别主张“{user_value or '待补充'}”与“{agent_value or '待补充'}”。")
            elif explain:
                disagreement_parts.append(explain)

            if topic and user_value:
                user_points.append(f"{topic}：{user_value}")
            if topic and agent_value:
                agent_points.append(f"{topic}：{agent_value}")
            if explain:
                summary_parts.append(explain)

        favored_side = winner_side if index == 1 else "balanced"
        payload.append(
            {
                "id": clash["id"],
                "title": clash["title"],
                "disagreement": "；".join(disagreement_parts) or _strip_text(raw.get("clash_point")),
                "userViewpoint": "；".join(user_points) or "你方在这一争点上的立场有待结合原始发言复核。",
                "agentViewpoint": "；".join(agent_points) or "数字人在这一争点上的立场有待结合原始发言复核。",
                "evidenceIds": [],
                "takeaway": _truncate_text("；".join(summary_parts) or _strip_text(raw.get("clash_point")), max_length=140),
                "heat": max(48, 90 - (index - 1) * 9),
                "favoredSide": favored_side,
                "phases": ["opening", "freeDebate", "closing"],
                "summary": _truncate_text("；".join(summary_parts) or _strip_text(raw.get("clash_point")), max_length=150),
            }
        )
        title_to_id[clash["title"]] = clash["id"]

    return payload, catalog, title_to_id


def _build_process_moments(
    results: dict[str, Any],
    user_side: str,
    clash_catalog: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]], dict[int, dict[str, Any]], list[str]]:
    influence = results.get("analysis_results", {}).get("influence_curve", {})
    heat_root = results.get("analysis_results", {}).get("round_heat_matrix", {})
    rounds = influence.get("rounds", []) if isinstance(influence, dict) else []
    heat_rows = heat_root.get("round_heat_matrix", []) if isinstance(heat_root, dict) else []

    user_tactical = FRONTEND_TO_TACTICAL_SIDE[user_side]
    agent_tactical = FRONTEND_TO_TACTICAL_SIDE[_opposite_frontend_side(user_side)]
    heat_by_round = {
        _safe_int(item.get("round_id")): item
        for item in heat_rows
        if isinstance(item, dict) and _safe_int(item.get("round_id")) > 0
    }

    fallback_labels = [clash["title"] for clash in clash_catalog[:2]]
    stage_counters: Counter[str] = Counter()
    process_moments: list[dict[str, Any]] = []
    rounds_by_id: dict[int, dict[str, Any]] = {}

    for item in rounds if isinstance(rounds, list) else []:
        if not isinstance(item, dict):
            continue
        round_id = _safe_int(item.get("round_id"))
        if round_id <= 0:
            continue
        stage = _tactical_stage_to_frontend(item.get("stage"))
        stage_counters[stage] += 1
        heat_entry = heat_by_round.get(round_id, {})
        focus_labels = _select_focus_labels(
            item.get("explanation") or heat_entry.get("explanation"),
            clash_catalog,
            fallback_labels,
        )
        if stage == "opening":
            round_label = "开篇"
        elif stage == "closing":
            round_label = "总结"
        else:
            round_label = f"第{stage_counters[stage]}轮"

        payload = {
            "id": f"process-round-{round_id}",
            "phase": stage,
            "groupLabel": PHASE_LABELS[stage],
            "label": round_label,
            "roundIndex": round_id,
            "userMomentum": _safe_int(item.get(f"{user_tactical}_score_after_round")),
            "agentMomentum": _safe_int(item.get(f"{agent_tactical}_score_after_round")),
            "clashHeat": _safe_int(heat_entry.get("heat_score"), _safe_int(item.get("round_impact_score"))),
            "dominantSide": _dominant_side_to_frontend(item.get("dominant_side")),
            "focusLabels": focus_labels,
            "summary": _strip_text(item.get("explanation") or heat_entry.get("explanation")),
        }
        process_moments.append(payload)
        rounds_by_id[round_id] = item

    return process_moments, rounds_by_id, heat_by_round, fallback_labels


def _build_timeline(
    results: dict[str, Any],
    process_moments: list[dict[str, Any]],
    clash_catalog: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    stage_summary_root = results.get("analysis_results", {}).get("stage_summary", {})
    stage_summaries = stage_summary_root.get("stage_summaries", {}) if isinstance(stage_summary_root, dict) else {}
    fallback_labels = [clash["title"] for clash in clash_catalog[:3]]
    payload: list[dict[str, Any]] = []

    for phase in ("opening", "freeDebate", "closing"):
        moments = [item for item in process_moments if item["phase"] == phase]
        stage_summary_key = "free_debate" if phase == "freeDebate" else phase
        summary_text = _strip_text(stage_summaries.get(stage_summary_key))
        last_moment = moments[-1] if moments else None
        focus_counter = Counter(label for moment in moments for label in moment.get("focusLabels", []))
        focus_labels = [label for label, _ in focus_counter.most_common(3)] or fallback_labels[:2]
        clash_heat = round(
            sum(item.get("clashHeat", 0) for item in moments) / max(len(moments), 1)
        ) if moments else 0
        dominant_counts = Counter(
            item.get("dominantSide")
            for item in moments
            if item.get("dominantSide") in {"proposition", "opposition"}
        )
        dominant_side = dominant_counts.most_common(1)[0][0] if dominant_counts else "balanced"

        payload.append(
            {
                "phase": phase,
                "label": PHASE_LABELS[phase],
                "userMomentum": (last_moment or {}).get("userMomentum", 0),
                "agentMomentum": (last_moment or {}).get("agentMomentum", 0),
                "clashHeat": clash_heat,
                "keyShift": summary_text or f"{PHASE_LABELS[phase]}阶段主要围绕“{'、'.join(focus_labels[:2])}”推进。",
                "focusLabels": focus_labels,
                "dominantSide": dominant_side,
                "clashMetrics": [
                    {
                        "clashPointId": clash["id"],
                        "label": clash["title"],
                        "score": max(0, clash_heat - index * 8),
                    }
                    for index, clash in enumerate(clash_catalog[:3])
                ],
            }
        )
    return payload


def _build_evidence_snippets(
    results: dict[str, Any],
    user_side: str,
    rounds_by_id: dict[int, dict[str, Any]],
    clash_catalog: list[dict[str, Any]],
    title_to_id: dict[str, str],
    fallback_labels: list[str],
) -> tuple[list[dict[str, Any]], dict[int, str]]:
    key_round_root = results.get("analysis_results", {}).get("key_round_review", {})
    claims_root = results.get("analysis_results", {}).get("clash_points", {})
    key_rounds = key_round_root.get("key_round_reviews", []) if isinstance(key_round_root, dict) else []
    claims = claims_root.get("claims", []) if isinstance(claims_root, dict) else []
    evidence: list[dict[str, Any]] = []
    evidence_by_round: dict[int, str] = {}
    user_tactical = FRONTEND_TO_TACTICAL_SIDE[user_side]

    for index, item in enumerate(key_rounds[:3], start=1):
        if not isinstance(item, dict):
            continue
        round_id = _safe_int(item.get("round_id"))
        round_payload = rounds_by_id.get(round_id, {})
        dominant_tactical = _strip_text(round_payload.get("dominant_side")).lower()
        if dominant_tactical not in {"pro", "con"}:
            dominant_tactical = user_tactical
        side = _tactical_side_to_frontend(dominant_tactical) or user_side
        speech_key = f"{dominant_tactical}_speech"
        excerpt = _strip_text(item.get(speech_key)) or _strip_text(item.get("pro_speech")) or _strip_text(item.get("con_speech"))
        focus_labels = _select_focus_labels(item.get("round_analysis"), clash_catalog, fallback_labels)
        clash_point_id = title_to_id.get(focus_labels[0]) if focus_labels else None
        snippet_id = f"evidence-turning-{index}"
        evidence.append(
            {
                "id": snippet_id,
                "phase": _tactical_stage_to_frontend(item.get("stage") or round_payload.get("stage")),
                "speaker": "user" if side == user_side else "agent",
                "side": side,
                "excerpt": _truncate_text(excerpt, max_length=120),
                "explanation": _truncate_text(item.get("round_analysis"), max_length=160),
                "clashPointId": clash_point_id,
                "impactLabel": f"关键转折 · 第{round_id}轮",
            }
        )
        if round_id > 0:
            evidence_by_round[round_id] = snippet_id

    if len(evidence) < 3:
        for claim in claims if isinstance(claims, list) else []:
            if not isinstance(claim, dict):
                continue
            claim_side = _tactical_side_to_frontend(claim.get("side"))
            if not claim_side:
                continue
            snippet_id = f"evidence-claim-{len(evidence) + 1}"
            evidence.append(
                {
                    "id": snippet_id,
                    "phase": _tactical_stage_to_frontend(claim.get("stage")),
                    "speaker": "user" if claim_side == user_side else "agent",
                    "side": claim_side,
                    "excerpt": _truncate_text(claim.get("claim"), max_length=120),
                    "explanation": _truncate_text(claim.get("explain"), max_length=160),
                    "impactLabel": "核心主张",
                }
            )
            if len(evidence) >= 5:
                break

    return evidence, evidence_by_round


def _attach_clash_evidence_ids(
    clash_points: list[dict[str, Any]],
    evidence_snippets: list[dict[str, Any]],
) -> None:
    evidence_by_clash: dict[str, list[str]] = defaultdict(list)
    for snippet in evidence_snippets:
        clash_point_id = _strip_text(snippet.get("clashPointId"))
        if clash_point_id:
            evidence_by_clash[clash_point_id].append(snippet["id"])

    for clash in clash_points:
        clash["evidenceIds"] = evidence_by_clash.get(clash["id"], [])


def _build_turning_points(
    results: dict[str, Any],
    process_moments: list[dict[str, Any]],
    rounds_by_id: dict[int, dict[str, Any]],
    heat_by_round: dict[int, dict[str, Any]],
    clash_catalog: list[dict[str, Any]],
    fallback_labels: list[str],
    evidence_by_round: dict[int, str],
) -> list[dict[str, Any]]:
    key_round_root = results.get("analysis_results", {}).get("key_round_review", {})
    key_rounds = key_round_root.get("key_round_reviews", []) if isinstance(key_round_root, dict) else []
    process_by_round = {
        item.get("roundIndex"): item
        for item in process_moments
        if isinstance(item.get("roundIndex"), int)
    }

    turning_points: list[dict[str, Any]] = []
    for index, item in enumerate(key_rounds[:3], start=1):
        if not isinstance(item, dict):
            continue
        round_id = _safe_int(item.get("round_id"))
        current_process = process_by_round.get(round_id)
        current_round = rounds_by_id.get(round_id, {})
        if not current_process:
            continue

        previous_round_id = max(round_id - 1, 1)
        previous_process = process_by_round.get(previous_round_id, current_process)
        previous_heat = heat_by_round.get(previous_round_id, {})
        current_heat = heat_by_round.get(round_id, {})
        current_focus = _select_focus_labels(
            item.get("round_analysis") or current_round.get("explanation"),
            clash_catalog,
            fallback_labels,
        )
        previous_focus = previous_process.get("focusLabels", fallback_labels[:2])

        turning_points.append(
            {
                "id": f"turning-point-{index}",
                "phase": current_process["phase"],
                "title": f"第{round_id}轮攻防成为局势分水岭",
                "favoredSide": current_process.get("dominantSide", "balanced"),
                "fromLabel": previous_process.get("label", f"第{previous_round_id}轮"),
                "toLabel": current_process.get("label", f"第{round_id}轮"),
                "fromUserMomentum": previous_process.get("userMomentum", 0),
                "toUserMomentum": current_process.get("userMomentum", 0),
                "fromAgentMomentum": previous_process.get("agentMomentum", 0),
                "toAgentMomentum": current_process.get("agentMomentum", 0),
                "fromHeat": _safe_int(previous_heat.get("heat_score"), previous_process.get("clashHeat", 0)),
                "toHeat": _safe_int(current_heat.get("heat_score"), current_process.get("clashHeat", 0)),
                "fromFocusLabels": previous_focus,
                "toFocusLabels": current_focus,
                "trigger": _truncate_text(item.get("round_analysis"), max_length=150),
                "impact": _truncate_text(current_process.get("summary"), max_length=170),
                "evidenceId": evidence_by_round.get(round_id),
            }
        )
    return turning_points


def _summary_payload(
    results: dict[str, Any],
    formatted_analysis: dict[str, Any],
    favored_side: str,
    clash_points: list[dict[str, Any]],
    strategies: list[dict[str, Any]],
    turning_points: list[dict[str, Any]],
) -> dict[str, Any]:
    match_style_root = results.get("analysis_results", {}).get("match_style", {})
    match_style = match_style_root.get("match_style", {}) if isinstance(match_style_root, dict) else {}
    style_name = _strip_text(match_style.get("style_name"))
    style_description = _strip_text(match_style.get("style_description"))
    final_summary_root = results.get("analysis_results", {}).get("final_summary_analysis", {})
    final_summary = final_summary_root.get("final_summary_analysis", {}) if isinstance(final_summary_root, dict) else {}
    overall_judgement = _strip_text(formatted_analysis.get("summary")) or _strip_text(final_summary.get("full_summary"))
    decisive_shift = turning_points[0]["impact"] if turning_points else "整场胜负更多来自持续累积，而不是单点爆发。"
    style_tags = [tag for tag in [style_name] + [item.get("label") for item in strategies[:2]] if tag]

    return {
        "favoredSide": favored_side,
        "overallJudgement": overall_judgement,
        "decisiveShift": decisive_shift,
        "styleTags": style_tags[:4],
        "styleNarrative": style_description or overall_judgement or "本场的风格画像还需要更多上下文支持。",
        "topClashLabels": [item["title"] for item in clash_points[:3]],
    }


def _build_recommendations(
    user_side: str,
    score_dimensions: list[dict[str, Any]],
    strategies: list[dict[str, Any]],
    clash_points: list[dict[str, Any]],
) -> list[str]:
    weakest_dimensions = sorted(score_dimensions, key=lambda item: _safe_float(item.get("userScore")))[:3]
    weakest_strategy = min(
        strategies,
        key=lambda item: _safe_int(item.get("userCount")),
        default=None,
    )
    hottest_clash = clash_points[0] if clash_points else None
    user_side_label = _frontend_side_label(user_side)
    weakest_dimension_label = _strip_text(weakest_dimensions[0].get("label")) if weakest_dimensions else "回应针对性"
    hottest_clash_title = _strip_text((hottest_clash or {}).get("title")).replace("之争", "") or "核心交锋点"
    weakest_strategy_label = _strip_text((weakest_strategy or {}).get("label")) or "结论回扣"

    return [
        f"下次模拟时先给{user_side_label}准备 3 条固定评判标准，让每轮发言都能主动回扣，不要只在总结阶段才补标准。",
        f"优先补强“{weakest_dimension_label}”这一维度，避免观点表达充分但裁判无法形成记忆点。",
        f"自由辩论阶段围绕“{hottest_clash_title}”集中追打一条最脆弱的前提，不要平均拆散多个小点。",
        f"把“{weakest_strategy_label}”做成固定动作，在每轮尾部重复一次最核心判断，减少说完就散的情况。",
        "总结陈词只回收已经出现过的关键胜负点，不再扩展新战线，让裁判记住你真正赢在哪里。",
    ]


def _winner_tag_payload(favored_side: str) -> dict[str, Any]:
    return {
        "side": favored_side,
        "label": _frontend_side_label(favored_side),
        "text": f"{_frontend_side_label(favored_side)}占优",
    }


def _report_clash_sections(results: dict[str, Any]) -> list[dict[str, Any]]:
    clash_root = results.get("analysis_results", {}).get("clash_points", {})
    clash_points = clash_root.get("clash_points", []) if isinstance(clash_root, dict) else []
    payload: list[dict[str, Any]] = []

    for index, item in enumerate(clash_points, start=1):
        if not isinstance(item, dict):
            continue
        disagreements = item.get("sub_disagreements", []) if isinstance(item.get("sub_disagreements"), list) else []
        payload.append(
            {
                "id": f"clash-section-{index}",
                "title": _strip_text(item.get("clash_point")) or f"交锋焦点 {index}",
                "items": [
                    {
                        "topic": _strip_text(sub.get("topic")),
                        "pro": _strip_text(sub.get("pro")),
                        "con": _strip_text(sub.get("con")),
                    }
                    for sub in disagreements
                    if isinstance(sub, dict)
                ],
            }
        )

    return payload


def _report_core_claims(results: dict[str, Any]) -> list[dict[str, Any]]:
    clash_root = results.get("analysis_results", {}).get("clash_points", {})
    claims = clash_root.get("claims", []) if isinstance(clash_root, dict) else []
    payload: list[dict[str, Any]] = []

    for item in claims if isinstance(claims, list) else []:
        if not isinstance(item, dict):
            continue
        side = _tactical_side_to_frontend(item.get("side"))
        if not side:
            continue
        payload.append(
            {
                "id": _strip_text(item.get("id")) or f"claim-{len(payload) + 1}",
                "side": side,
                "sideLabel": _frontend_side_label(side),
                "stage": _tactical_stage_to_frontend(item.get("stage")),
                "stageLabel": PHASE_LABELS[_tactical_stage_to_frontend(item.get("stage"))],
                "claim": _strip_text(item.get("claim")),
            }
        )

    return payload


def _style_portrait_payload(results: dict[str, Any]) -> dict[str, Any]:
    match_style_root = results.get("analysis_results", {}).get("match_style", {})
    match_style = match_style_root.get("match_style", {}) if isinstance(match_style_root, dict) else {}
    return {
        "title": _strip_text(match_style.get("style_name")) or "风格画像",
        "description": _strip_text(match_style.get("style_description")) or "当前样本暂无稳定风格描述。",
    }


def _sixdim_summary_payload(results: dict[str, Any], user_side: str) -> dict[str, Any]:
    sixdim_root = results.get("analysis_results", {}).get("sixdim_radar", {})
    summary = sixdim_root.get("summary", {}) if isinstance(sixdim_root, dict) else {}
    user_tactical = FRONTEND_TO_TACTICAL_SIDE[user_side]
    agent_side = _opposite_frontend_side(user_side)
    agent_tactical = FRONTEND_TO_TACTICAL_SIDE[agent_side]

    def _dimension_payload(item: Any, label: str, side: str) -> dict[str, Any]:
        if not isinstance(item, dict):
            return {
                "label": label,
                "side": side,
                "sideLabel": _frontend_side_label(side),
                "name": "待补充",
                "score": 0,
                "explanation": "当前样本暂无稳定判断。",
            }
        return {
            "label": label,
            "side": side,
            "sideLabel": _frontend_side_label(side),
            "name": _strip_text(item.get("name")) or "待补充",
            "score": round(_safe_float(item.get("score")), 1),
            "explanation": _strip_text(item.get("explanation")) or "当前样本暂无稳定判断。",
        }

    largest_gap = summary.get("largest_gap_dimension", {}) if isinstance(summary, dict) else {}
    return {
        "userStrongest": _dimension_payload(summary.get(user_tactical, {}).get("strongest_dimension"), "你方最强维度", user_side),
        "userNeedsImprovement": _dimension_payload(
            summary.get(user_tactical, {}).get("needs_improvement_dimension"),
            "你方需补强维度",
            user_side,
        ),
        "agentStrongest": _dimension_payload(summary.get(agent_tactical, {}).get("strongest_dimension"), "数字人最强维度", agent_side),
        "agentNeedsImprovement": _dimension_payload(
            summary.get(agent_tactical, {}).get("needs_improvement_dimension"),
            "数字人需补强维度",
            agent_side,
        ),
        "largestGap": {
            "label": "双方差距最大的维度",
            "name": _strip_text(largest_gap.get("name")) or "待补充",
            "userScore": round(_safe_float(largest_gap.get(f"{user_tactical}_score")), 1),
            "agentScore": round(_safe_float(largest_gap.get(f"{agent_tactical}_score")), 1),
            "gap": round(abs(_safe_float(largest_gap.get("gap"))), 1),
            "explanation": _strip_text(largest_gap.get("explanation")) or "当前样本暂无稳定判断。",
        },
    }


def _stage_summary_cards(results: dict[str, Any]) -> list[dict[str, Any]]:
    stage_summary_root = results.get("analysis_results", {}).get("stage_summary", {})
    stage_summaries = stage_summary_root.get("stage_summaries", {}) if isinstance(stage_summary_root, dict) else {}
    stage_order = [
        ("opening", "开篇陈词"),
        ("free_debate", "自由辩论"),
        ("closing", "总结陈词"),
    ]

    return [
        {
            "id": f"stage-summary-{index}",
            "stage": key,
            "label": label,
            "text": _strip_text(stage_summaries.get(key)) or f"{label}阶段暂无总结。",
        }
        for index, (key, label) in enumerate(stage_order, start=1)
    ]


def _key_round_review_payload(results: dict[str, Any]) -> list[dict[str, Any]]:
    key_round_root = results.get("analysis_results", {}).get("key_round_review", {})
    key_rounds = key_round_root.get("key_round_reviews", []) if isinstance(key_round_root, dict) else []
    payload: list[dict[str, Any]] = []

    for item in key_rounds if isinstance(key_rounds, list) else []:
        if not isinstance(item, dict):
            continue
        round_id = _safe_int(item.get("round_id"))
        payload.append(
            {
                "id": f"key-round-{round_id or len(payload) + 1}",
                "roundId": round_id,
                "stage": _tactical_stage_to_frontend(item.get("stage")),
                "stageLabel": PHASE_LABELS[_tactical_stage_to_frontend(item.get("stage"))],
                "selectionReason": _strip_text(item.get("selection_reason")) or "关键轮次",
                "proSpeech": _strip_text(item.get("pro_speech")),
                "conSpeech": _strip_text(item.get("con_speech")),
                "analysis": _strip_text(item.get("round_analysis")),
            }
        )

    return payload


def _final_summary_analysis_payload(results: dict[str, Any]) -> dict[str, Any]:
    final_summary_root = results.get("analysis_results", {}).get("final_summary_analysis", {})
    final_summary = final_summary_root.get("final_summary_analysis", {}) if isinstance(final_summary_root, dict) else {}
    improvement = final_summary.get("improvement_advice", {}) if isinstance(final_summary, dict) else {}

    return {
        "fullSummary": _strip_text(final_summary.get("full_summary")),
        "focusSide": _strip_text(final_summary.get("focus_side")),
        "advice": [
            {
                "id": "strategy-usage",
                "title": "策略使用",
                "content": _strip_text(improvement.get("strategy_usage")),
            },
            {
                "id": "argument-design",
                "title": "论证设计",
                "content": _strip_text(improvement.get("argument_design")),
            },
            {
                "id": "argument-expression",
                "title": "表达呈现",
                "content": _strip_text(improvement.get("argument_expression")),
            },
        ],
    }


def _report_artifacts_payload(results: dict[str, Any]) -> dict[str, Any]:
    meta = results.get("meta", {}) if isinstance(results, dict) else {}
    return {
        "outputDir": _strip_text(meta.get("output_dir")),
        "inputFile": _strip_text(meta.get("input_file")),
        "modelConfigFile": _strip_text(meta.get("model_config_file")),
        "artifacts": meta.get("artifacts", {}) if isinstance(meta.get("artifacts"), dict) else {},
    }


def build_report_from_analysis(
    *,
    report_id: str,
    topic: str,
    user_side: str,
    results: dict[str, Any],
    formatted_analysis: dict[str, Any],
) -> dict[str, Any]:
    generated_at = datetime.now().isoformat(timespec="seconds")
    favored_side = _winner_side(results, user_side)
    clash_points, clash_catalog, title_to_id = _clash_points_payload(results, user_side, favored_side)
    process_moments, rounds_by_id, heat_by_round, fallback_labels = _build_process_moments(results, user_side, clash_catalog)
    evidence_snippets, evidence_by_round = _build_evidence_snippets(
        results,
        user_side,
        rounds_by_id,
        clash_catalog,
        title_to_id,
        fallback_labels,
    )
    turning_points = _build_turning_points(
        results,
        process_moments,
        rounds_by_id,
        heat_by_round,
        clash_catalog,
        fallback_labels,
        evidence_by_round,
    )
    _attach_clash_evidence_ids(clash_points, evidence_snippets)
    strategies, strategy_combos = _strategy_payload(results, user_side)
    score_dimensions = _score_dimensions(results, user_side)
    recommendations = _build_recommendations(user_side, score_dimensions, strategies, clash_points)
    winner_tag = _winner_tag_payload(favored_side)
    report_clash_sections = _report_clash_sections(results)
    report_core_claims = _report_core_claims(results)
    style_portrait = _style_portrait_payload(results)
    sixdim_summary = _sixdim_summary_payload(results, user_side)
    stage_summary_cards = _stage_summary_cards(results)
    key_round_reviews = _key_round_review_payload(results)
    final_summary_analysis = _final_summary_analysis_payload(results)
    artifacts = _report_artifacts_payload(results)

    tactical_analysis = {
        "markdown": _strip_text(formatted_analysis.get("markdown")),
    }

    report = {
        "reportId": report_id,
        "status": "ready",
        "topic": topic,
        "userSide": user_side,
        "generatedAt": generated_at,
        "summary": _summary_payload(
            results,
            formatted_analysis,
            favored_side,
            clash_points,
            strategies,
            turning_points,
        ),
        "scoreDimensions": score_dimensions,
        "timeline": _build_timeline(results, process_moments, clash_catalog),
        "clashPoints": clash_points,
        "strategies": strategies,
        "strategyCombos": strategy_combos,
        "evidenceSnippets": evidence_snippets,
        "turningPoints": turning_points,
        "processMoments": process_moments,
        "recommendations": recommendations,
        "winnerTag": winner_tag,
        "reportClashSections": report_clash_sections,
        "reportCoreClaims": report_core_claims,
        "stylePortrait": style_portrait,
        "sixdimSummary": sixdim_summary,
        "stageSummaryCards": stage_summary_cards,
        "keyRoundReviews": key_round_reviews,
        "finalSummaryAnalysis": final_summary_analysis,
        "artifacts": artifacts,
        "pdf": {
            "filename": _sanitize_filename(topic),
            "generatedAt": generated_at,
            "ready": True,
        },
        "tacticalAnalysis": tactical_analysis,
    }
    return report


def _legacy_generate_report_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    ensure_runtime_dirs()
    topic = _strip_text(payload.get("topic")) or "未命名辩题"
    user_side = _frontend_side(payload.get("userSide"))
    report_id = _strip_text(payload.get("reportId")) or f"report_{uuid.uuid4().hex[:10]}"
    run_dir = (RUNTIME_DIR / "tactical_analysis_runs" / report_id).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)

    normalized_messages = _normalize_request_messages(payload.get("messages"), user_side)
    _write_json(run_dir / "frontend_request.json", payload)
    input_path = run_dir / "input.json"
    _write_json(input_path, normalized_messages)

    base_config_path, base_config = _load_base_tactical_config()
    focus_side = FRONTEND_TO_TACTICAL_SIDE[user_side]
    base_model_config_path = Path(
        _resolve_path(base_config_path.parent, base_config.get("model_config_path"), "model_config.json")
    )
    runtime_model_config_path = _build_runtime_model_config(
        run_dir,
        payload.get("modelConfig"),
        base_model_config_path,
    )
    runtime_config_path = _build_runtime_tactical_config(
        run_dir,
        base_config_path,
        base_config,
        focus_side,
        runtime_model_config_path,
    )

    TacticalAnalysisPipeline, format_tactical_analysis_payload = _import_tactical_modules()
    pipeline = TacticalAnalysisPipeline(
        config_path=runtime_config_path,
        input_path=input_path,
        focus_side=focus_side,
    )
    results = pipeline.run()
    pipeline.save_outputs(run_dir / "unified_analysis_output.json")

    formatted_analysis = format_tactical_analysis_payload(results, topic=f"{topic} · 战术分析报告")
    if not isinstance(formatted_analysis, dict):
        formatted_analysis = {}
    formatted_analysis = {
        "markdown": _strip_text(formatted_analysis.get("markdown")),
    }
    _write_json(run_dir / "formatted_frontend_payload.json", formatted_analysis)

    report = build_report_from_analysis(
        report_id=report_id,
        topic=topic,
        user_side=user_side,
        results=results,
        formatted_analysis=formatted_analysis,
    )
    _write_json(run_dir / "report_analysis.json", report)

    return {
        "ok": True,
        "reportId": report_id,
        "status": "ready",
        "report": report,
    }


def _default_debug_input_path() -> Path:
    candidates = [
        (PROJECT_ROOT.parent / "temp" / "input.json").resolve(),
        (PROJECT_ROOT / "temp" / "input.json").resolve(),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def _default_debug_output_dir() -> Path:
    candidates = [
        (PROJECT_ROOT.parent / "temp").resolve(),
        (PROJECT_ROOT / "temp").resolve(),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def _as_bool(value: Any) -> bool:
    return _strip_text(value).lower() in {"1", "true", "yes", "on"}


def _has_complete_output_bundle(output_dir: Path) -> bool:
    return all((output_dir / filename).exists() for filename in OUTPUT_FILENAMES.values())


def _load_debug_sample_messages(input_path: Path) -> list[dict[str, Any]]:
    raw = _read_json(input_path)
    if not isinstance(raw, list):
        raise ValueError("调试样例 input.json 必须是数组。")

    payload: list[dict[str, Any]] = []
    side_map = {
        "pro": "proposition",
        "proposition": "proposition",
        "con": "opposition",
        "opposition": "opposition",
    }

    for item in raw:
        if not isinstance(item, dict):
            continue

        content = _strip_text(item.get("text") or item.get("content"))
        if not content:
            continue

        side = side_map.get(_strip_text(item.get("side")).lower())
        if not side:
            continue

        stage_raw = _strip_text(item.get("stage"))
        stage = TACTICAL_TO_FRONTEND_STAGE.get(stage_raw, stage_raw)
        if stage not in FRONTEND_TO_TACTICAL_STAGE:
            raise ValueError(f"调试样例里存在不支持的 stage: {stage_raw!r}")

        payload.append(
            {
                "content": content,
                "side": side,
                "stage": stage,
            }
        )

    if not payload:
        raise ValueError("调试样例里没有可用于生成报告的有效发言。")
    return payload


def _build_debug_report_from_outputs(
    *,
    report_id: str,
    topic: str,
    user_side: str,
    input_path: Path,
    output_dir: Path,
    request_payload: dict[str, Any],
) -> dict[str, Any]:
    run_dir = (RUNTIME_DIR / "tactical_analysis_runs" / report_id).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)

    frontend_messages = _load_debug_sample_messages(input_path)
    normalized_messages = _normalize_request_messages(frontend_messages, user_side)
    _write_json(run_dir / "frontend_request.json", request_payload)
    _write_json(run_dir / "input.json", normalized_messages)

    focus_side = FRONTEND_TO_TACTICAL_SIDE[user_side]
    results = load_tactical_analysis_results(output_dir, focus_side=focus_side)
    meta = results.get("meta") if isinstance(results, dict) else None
    if isinstance(meta, dict):
        meta["input_file"] = str(input_path)
        meta["sample_output_dir"] = str(output_dir)

    _write_json(run_dir / "unified_analysis_output.json", results)

    formatted_analysis = {
        "markdown": format_tactical_analysis_markdown(results, topic=f"{topic} · 战术分析报告"),
    }
    _write_json(run_dir / "formatted_frontend_payload.json", formatted_analysis)

    report = build_report_from_analysis(
        report_id=report_id,
        topic=topic,
        user_side=user_side,
        results=results,
        formatted_analysis=formatted_analysis,
    )
    artifacts = report.setdefault("artifacts", {})
    if isinstance(artifacts, dict):
        artifacts["sampleInputFile"] = str(input_path)
        artifacts["sampleOutputDir"] = str(output_dir)
        artifacts["debugMode"] = "sample-outputs"

    _write_json(run_dir / "report_analysis.json", report)
    return {
        "ok": True,
        "reportId": report_id,
        "status": "ready",
        "report": report,
    }


def generate_report_debug(payload: dict[str, Any]) -> dict[str, Any]:
    ensure_runtime_dirs()
    input_path_raw = _strip_text(payload.get("inputPath"))
    input_path = Path(input_path_raw).resolve() if input_path_raw else _default_debug_input_path()
    if not input_path.exists():
        raise FileNotFoundError(f"找不到调试样例文件: {input_path}")

    output_dir_raw = _strip_text(payload.get("outputDir"))
    output_dir = Path(output_dir_raw).resolve() if output_dir_raw else _default_debug_output_dir()
    force_refresh = _as_bool(payload.get("forceRefresh"))

    topic = _strip_text(payload.get("topic")) or f"{input_path.stem} 调试报告"
    user_side = _frontend_side(payload.get("userSide") or "proposition")
    report_id = _strip_text(payload.get("reportId")) or f"report_{uuid.uuid4().hex[:10]}"

    request_payload = dict(payload)
    request_payload.setdefault("topic", topic)
    request_payload.setdefault("userSide", user_side)

    if not force_refresh and _has_complete_output_bundle(output_dir):
        return _build_debug_report_from_outputs(
            report_id=report_id,
            topic=topic,
            user_side=user_side,
            input_path=input_path,
            output_dir=output_dir,
            request_payload=request_payload,
        )

    request_payload["messages"] = _load_debug_sample_messages(input_path)
    result = generate_report_analysis(request_payload)
    report = result.get("report")
    if isinstance(report, dict):
        artifacts = report.setdefault("artifacts", {})
        if isinstance(artifacts, dict):
            artifacts["sampleInputFile"] = str(input_path)
            artifacts["debugMode"] = "rerun-analysis"
    return result


def generate_report_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    ensure_runtime_dirs()
    topic = _strip_text(payload.get("topic")) or "未命名辩题"
    user_side = _frontend_side(payload.get("userSide"))
    report_id = _strip_text(payload.get("reportId")) or f"report_{uuid.uuid4().hex[:10]}"
    run_dir = (RUNTIME_DIR / "tactical_analysis_runs" / report_id).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)

    normalized_messages = _normalize_request_messages(payload.get("messages"), user_side)
    _write_json(run_dir / "frontend_request.json", payload)
    input_path = run_dir / "input.json"
    _write_json(input_path, normalized_messages)

    focus_side = FRONTEND_TO_TACTICAL_SIDE[user_side]
    results = run_tactical_analysis_suite(
        run_dir=run_dir,
        input_path=input_path,
        focus_side=focus_side,
        model_config=payload.get("modelConfig"),
    )
    _write_json(run_dir / "unified_analysis_output.json", results)

    formatted_analysis = {
        "markdown": format_tactical_analysis_markdown(results, topic=f"{topic} · 战术分析报告"),
    }
    _write_json(run_dir / "formatted_frontend_payload.json", formatted_analysis)

    report = build_report_from_analysis(
        report_id=report_id,
        topic=topic,
        user_side=user_side,
        results=results,
        formatted_analysis=formatted_analysis,
    )
    _write_json(run_dir / "report_analysis.json", report)

    return {
        "ok": True,
        "reportId": report_id,
        "status": "ready",
        "report": report,
    }
