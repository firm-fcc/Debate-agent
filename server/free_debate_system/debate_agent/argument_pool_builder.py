from __future__ import annotations

import copy
import re
import time
from pathlib import Path
from typing import Any, Dict, List

from .utils import read_json, write_json


MAX_ARGUMENT_ITEMS = 15
MIN_ABSOLUTE_SCORE = 3.2
RELATIVE_SCORE_RATIO = 0.42

CONCEPT_EXPANSIONS: dict[str, list[str]] = {
    "AI": ["AI", "生成式AI", "大模型", "人工智能", "智能工具", "生成式系统", "ChatGPT"],
    "学习": ["学习", "学习质量", "知识内化", "理解", "记忆", "迁移", "独立思考", "主动加工"],
    "写作": ["写作", "学术写作", "文本生成", "润色", "改写", "论证质量", "引用", "文献"],
    "大学生": ["大学生", "学生", "高校", "高等教育", "学习者"],
    "效率": ["效率", "提速", "完成速度", "流程优化", "时间节省"],
    "能力": ["能力", "独立能力", "原创能力", "表达能力", "论证能力", "思维能力"],
    "风险": ["风险", "依赖", "错误", "伪造", "核验", "瓶颈", "代价", "失真"],
    "游戏": ["游戏", "电子游戏", "网络游戏", "娱乐", "沉迷", "成瘾", "时间分配", "社交"],
}

GENERIC_STOP_TERMS = {
    "是否",
    "还是",
    "可以",
    "应该",
    "不应该",
    "利大于弊",
    "弊大于利",
    "正方",
    "反方",
    "大学生在",
    "过程",
    "过程中",
    "使用",
    "应用",
    "进行",
    "的",
    "时候",
    "时",
}


def _resolve_master_library_path(base_dir: Path) -> Path:
    base_dir = base_dir.resolve()
    candidates = [
        base_dir.parent / "evidence_library" / "evidence_library.json",
        base_dir / "evidence_library" / "evidence_library.json",
        base_dir / "evidence_library.json",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError("无法找到论据库文件：evidence_library/evidence_library.json")


def _normalize_text(text: str) -> str:
    text = str(text or "").strip()
    if not text:
        return ""
    text = re.sub(r"(?i)chatgpt", " ChatGPT ", text)
    text = re.sub(r"(?i)\bai\b", " AI ", text)
    text = re.sub(r"[“”\"'‘’《》【】（）()，。！？、：；:;,.!?/\\|]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _dedupe_keep_order(items: List[str], limit: int | None = None) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for item in items:
        value = str(item or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        out.append(value)
        if limit is not None and len(out) >= limit:
            break
    return out


def _extract_terms(text: str, *, limit: int = 24) -> List[str]:
    cleaned = _normalize_text(text)
    if not cleaned:
        return []

    split_markers = [
        "是否",
        "还是",
        "不等于",
        "等于",
        "能否",
        "会不会",
        "有没有",
        "为什么",
        "如何",
        "利大于弊",
        "弊大于利",
        "应该",
        "不应该",
        "以及",
        "并且",
        "同时",
        "在",
        "与",
        "和",
        "及",
        "的",
        "对",
        "于",
        "中",
        "过程",
        "过程中",
        "使用",
        "应用",
        "进行",
    ]
    for marker in split_markers:
        cleaned = cleaned.replace(marker, " ")

    raw_terms = re.findall(r"[A-Za-z][A-Za-z0-9\-]{1,}|[\u4e00-\u9fff]{2,}", cleaned)
    expanded: List[str] = []
    for term in raw_terms:
        value = term.strip()
        if not value or value in GENERIC_STOP_TERMS:
            continue
        expanded.append(value)
        for concept, aliases in CONCEPT_EXPANSIONS.items():
            if value == concept or value in aliases or value.upper() == concept.upper():
                expanded.extend(aliases)
            elif value in concept or concept in value:
                expanded.extend(aliases)
            elif any(alias in value or value in alias for alias in aliases):
                expanded.extend(aliases)
    return _dedupe_keep_order(expanded, limit=limit)


def _compact_argument(arg: Dict[str, Any]) -> Dict[str, Any]:
    keep = ["id", "claim", "dimension", "warrant", "mechanism", "rebuttal", "example_directions", "strength_score"]
    return {k: copy.deepcopy(arg[k]) for k in keep if k in arg}


def _build_focus_points(topic: str, opening_case: Dict[str, Any]) -> List[str]:
    points: List[str] = []

    if isinstance(opening_case.get("topic_analysis"), dict):
        topic_analysis = opening_case["topic_analysis"]
        for key in ("core_clash", "definition_focus", "comparative_axis", "hidden_assumptions"):
            value = topic_analysis.get(key)
            if isinstance(value, str) and value.strip():
                points.append(value.strip())
            elif isinstance(value, list):
                points.extend(str(x).strip() for x in value if str(x).strip())

    criterion = opening_case.get("judging_criterion")
    if isinstance(criterion, dict):
        for key in ("criterion_name", "criterion_statement", "reason"):
            value = criterion.get(key)
            if isinstance(value, str) and value.strip():
                points.append(value.strip())
    elif isinstance(criterion, str) and criterion.strip():
        points.append(criterion.strip())

    selected = opening_case.get("selected_arguments") if isinstance(opening_case.get("selected_arguments"), list) else []
    for arg in selected[:3]:
        if not isinstance(arg, dict):
            continue
        for key in ("claim", "warrant", "mechanism", "rebuttal"):
            value = arg.get(key)
            if isinstance(value, str) and value.strip():
                points.append(value.strip())

    normalized_topic = _normalize_text(topic)
    if "AI" in normalized_topic and "学习" in normalized_topic:
        points.extend(
            [
                "效率提升是否真正转化为学习质量与独立能力提升",
                "外部支架会不会演变成认知卸载与能力依赖",
            ]
        )
    if "AI" in normalized_topic and "写作" in normalized_topic:
        points.extend(
            [
                "文本流畅度提升是否等于论证质量和事实准确性提升",
                "生成速度优势会不会被核验、引用与筛选成本抵消",
            ]
        )
    if "游戏" in normalized_topic:
        points.extend(
            [
                "短期娱乐收益与长期时间、注意力成本如何比较",
                "游戏行为对学习、社交和心理状态的净影响如何判断",
            ]
        )

    if "利大于弊" in normalized_topic or "弊大于利" in normalized_topic:
        points.append("短期效率收益与长期能力、风险代价之间如何做整体净值比较")

    return _dedupe_keep_order(points, limit=8)


def _analyze_topic(topic: str, side: str, opening_case: Dict[str, Any] | None = None) -> Dict[str, Any]:
    opening_case = opening_case if isinstance(opening_case, dict) else {}
    normalized_topic = _normalize_text(topic)
    focus_points = _build_focus_points(topic, opening_case)

    base_terms = _extract_terms(normalized_topic, limit=18)
    anchor_terms: List[str] = []
    for term in base_terms:
        anchor_terms.append(term)
        for concept, aliases in CONCEPT_EXPANSIONS.items():
            if term == concept or term in aliases or concept in term or any(alias in term or term in alias for alias in aliases):
                anchor_terms.extend(aliases)
    focus_terms: List[str] = []
    for point in focus_points:
        focus_terms.extend(_extract_terms(point, limit=10))

    selected = opening_case.get("selected_arguments") if isinstance(opening_case.get("selected_arguments"), list) else []
    argument_terms: List[str] = []
    compact_selected: List[Dict[str, Any]] = []
    for arg in selected[:3]:
        if not isinstance(arg, dict):
            continue
        compact_selected.append(_compact_argument(arg))
        for key in ("claim", "warrant", "mechanism", "rebuttal", "dimension"):
            value = arg.get(key)
            if isinstance(value, str) and value.strip():
                argument_terms.extend(_extract_terms(value, limit=8))

    query_terms = _dedupe_keep_order(base_terms + focus_terms + argument_terms, limit=36)
    anchor_terms = _dedupe_keep_order(anchor_terms, limit=18)

    if "AI" in normalized_topic or any(term in {"AI", "生成式AI", "人工智能", "大模型"} for term in query_terms):
        query_terms = _dedupe_keep_order(query_terms + CONCEPT_EXPANSIONS["AI"], limit=40)
        anchor_terms = _dedupe_keep_order(anchor_terms + CONCEPT_EXPANSIONS["AI"], limit=20)

    core_claim = ""
    if compact_selected:
        core_claim = "；".join(str(x.get("claim", "")).strip() for x in compact_selected if str(x.get("claim", "")).strip())
    elif focus_points:
        core_claim = focus_points[0]
    else:
        core_claim = normalized_topic

    return {
        "topic": topic,
        "side": side,
        "normalized_topic": normalized_topic,
        "core_claim": core_claim,
        "focus_points": focus_points,
        "anchor_terms": anchor_terms,
        "query_terms": query_terms,
        "selected_arguments": compact_selected,
    }


def _item_text(item: Dict[str, Any]) -> Dict[str, str]:
    title = str(item.get("title", "")).strip()
    summary = str(item.get("summary", "")).strip()
    core = str((item.get("content") or {}).get("core_statement", "")).strip()
    usable = " ".join(item.get("usable_claims", []) if isinstance(item.get("usable_claims"), list) else [])
    anti = " ".join(item.get("anti_claims", []) if isinstance(item.get("anti_claims"), list) else [])
    tags = " ".join(item.get("topic_tags", []) if isinstance(item.get("topic_tags"), list) else [])
    tags += " " + " ".join(item.get("mechanism_tags", []) if isinstance(item.get("mechanism_tags"), list) else [])
    tags += " " + " ".join(item.get("argument_tags", []) if isinstance(item.get("argument_tags"), list) else [])
    full = " ".join(x for x in [title, summary, core, usable, anti, tags] if x)
    return {"title": title, "summary": summary, "core": core, "usable": usable, "anti": anti, "tags": tags, "full": full}


def _score_item(item: Dict[str, Any], profile: Dict[str, Any]) -> Dict[str, Any]:
    text_map = _item_text(item)
    title = text_map["title"]
    tags = text_map["tags"]
    full = text_map["full"]

    matched_terms: List[str] = []
    matched_focus: List[str] = []
    matched_anchor_terms: List[str] = []
    score = 0.0

    for term in profile.get("anchor_terms", []):
        if not term:
            continue
        if term in title:
            score += 2.1
            matched_anchor_terms.append(term)
        elif term in tags:
            score += 1.6
            matched_anchor_terms.append(term)
        elif term in full:
            score += 0.85
            matched_anchor_terms.append(term)

    for term in profile.get("query_terms", []):
        if not term:
            continue
        if term in title:
            score += 2.0
            matched_terms.append(term)
        elif term in tags:
            score += 1.5
            matched_terms.append(term)
        elif term in full:
            score += 0.9
            matched_terms.append(term)

    for point in profile.get("focus_points", []):
        point_terms = _extract_terms(point, limit=8)
        hits = [term for term in point_terms if term in full]
        if len(hits) >= 2:
            score += 1.2 + 0.2 * min(len(hits), 4)
            matched_focus.append(point)

    reliability = float(((item.get("reliability") or {}).get("score", 0.0)) or 0.0)
    score += min(1.2, reliability * 1.2)

    source = item.get("source_info") if isinstance(item.get("source_info"), dict) else {}
    has_source = bool(str(source.get("title", "")).strip() or str(source.get("url", "")).strip())
    if has_source:
        score += 0.25

    hard_relevance = len(set(matched_terms)) + len(matched_focus)
    if not matched_anchor_terms or hard_relevance < 2:
        score = 0.0

    return {
        "item": item,
        "score": round(score, 4),
        "matched_anchor_terms": _dedupe_keep_order(matched_anchor_terms, limit=10),
        "matched_terms": _dedupe_keep_order(matched_terms, limit=12),
        "matched_focus": _dedupe_keep_order(matched_focus, limit=4),
    }


def _similarity_signature(item: Dict[str, Any]) -> set[str]:
    tokens: List[str] = []
    tokens.extend(item.get("topic_tags", []) if isinstance(item.get("topic_tags"), list) else [])
    tokens.extend(item.get("mechanism_tags", []) if isinstance(item.get("mechanism_tags"), list) else [])
    tokens.extend(item.get("argument_tags", []) if isinstance(item.get("argument_tags"), list) else [])
    tokens.extend(_extract_terms(str(item.get("title", "")), limit=6))
    return set(_dedupe_keep_order([str(x).strip() for x in tokens if str(x).strip()], limit=12))


def _is_too_similar(item: Dict[str, Any], selected: List[Dict[str, Any]]) -> bool:
    current = _similarity_signature(item)
    if not current:
        return False
    current_type = str(item.get("type", "")).strip().lower()
    for existing in selected:
        existing_type = str(existing.get("type", "")).strip().lower()
        shared = current & _similarity_signature(existing)
        if current_type == existing_type and len(shared) >= 5:
            return True
    return False


def _select_items(scored_items: List[Dict[str, Any]], profile: Dict[str, Any], top_k: int) -> List[Dict[str, Any]]:
    if not scored_items:
        return []

    top_score = max(x["score"] for x in scored_items)
    cutoff = max(MIN_ABSOLUTE_SCORE, round(top_score * RELATIVE_SCORE_RATIO, 4))

    selected: List[Dict[str, Any]] = []
    selected_ids: set[str] = set()

    for focus in profile.get("focus_points", []):
        best = None
        for scored in scored_items:
            item = scored["item"]
            item_id = str(item.get("id", "")).strip()
            if item_id in selected_ids or scored["score"] < cutoff:
                continue
            if focus not in scored["matched_focus"]:
                continue
            if _is_too_similar(item, selected):
                continue
            best = item
            break
        if best is None:
            continue
        selected.append(copy.deepcopy(best))
        selected_ids.add(str(best.get("id", "")).strip())
        if len(selected) >= top_k:
            return selected

    for scored in scored_items:
        item = scored["item"]
        item_id = str(item.get("id", "")).strip()
        if item_id in selected_ids or scored["score"] < cutoff:
            continue
        if _is_too_similar(item, selected):
            continue
        selected.append(copy.deepcopy(item))
        selected_ids.add(item_id)
        if len(selected) >= top_k:
            break

    return selected


def prepare_argument_pool(
    *,
    base_dir: Path,
    topic: str,
    side: str,
    opening_case: Dict[str, Any] | None = None,
    top_k: int = MAX_ARGUMENT_ITEMS,
) -> Dict[str, Any]:
    master_library_path = _resolve_master_library_path(base_dir)
    argument_path = base_dir / "argument.json"
    manifest_path = base_dir / "argument_selection_manifest.json"

    library = read_json(str(master_library_path))
    items = [x for x in library if isinstance(x, dict)] if isinstance(library, list) else []
    profile = _analyze_topic(topic=topic, side=side, opening_case=opening_case)

    previous_manifest = read_json(str(manifest_path)) if manifest_path.exists() else {}
    previous_topic = str(previous_manifest.get("topic", "")).strip() if isinstance(previous_manifest, dict) else ""
    previous_side = str(previous_manifest.get("side", "")).strip() if isinstance(previous_manifest, dict) else ""

    scored_items = [_score_item(item, profile) for item in items]
    scored_items = [x for x in scored_items if x["score"] > 0]
    scored_items.sort(key=lambda x: (x["score"], ((x["item"].get("reliability") or {}).get("score", 0.0))), reverse=True)

    selected_items = _select_items(scored_items, profile, max(1, min(int(top_k), MAX_ARGUMENT_ITEMS)))

    current_ids: List[str] = []
    if argument_path.exists():
        current = read_json(str(argument_path))
        if isinstance(current, list):
            current_ids = [str(x.get("id", "")).strip() for x in current if isinstance(x, dict)]
    selected_ids = [str(x.get("id", "")).strip() for x in selected_items]

    topic_changed = bool(previous_topic or previous_side) and (previous_topic != topic or previous_side != side)
    selection_changed = current_ids != selected_ids
    first_generation = not argument_path.exists() or not manifest_path.exists()
    updated = first_generation or topic_changed or selection_changed
    if updated:
        write_json(str(argument_path), selected_items)

    reasons = []
    for scored in scored_items:
        item = scored["item"]
        item_id = str(item.get("id", "")).strip()
        if item_id not in selected_ids:
            continue
        reasons.append(
            {
                "id": item_id,
                "title": str(item.get("title", "")).strip(),
                "type": str(item.get("type", "")).strip(),
                "score": scored["score"],
                "matched_anchor_terms": scored["matched_anchor_terms"],
                "matched_terms": scored["matched_terms"],
                "matched_focus": scored["matched_focus"],
            }
        )

    manifest = {
        "generated_at": int(time.time()),
        "topic": topic,
        "side": side,
        "master_library_path": str(master_library_path),
        "argument_path": str(argument_path),
        "updated_argument_json": updated,
        "first_generation": first_generation,
        "previous_topic": previous_topic,
        "previous_side": previous_side,
        "topic_changed": topic_changed,
        "selection_changed": selection_changed,
        "selected_count": len(selected_items),
        "analysis": profile,
        "selected_ids": selected_ids,
        "selected_items": reasons,
    }
    write_json(str(manifest_path), manifest)
    manifest["manifest_path"] = str(manifest_path)
    return manifest
