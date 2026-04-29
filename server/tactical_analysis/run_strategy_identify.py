import argparse
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

from openai import OpenAI

STRATEGY_PURPOSE_MAP: dict[str, str] = {
    "ADVANCE_CORE_CLAIM": "用于在回应对手后重申并推进己方核心主张",
    "CLARIFY_DISPUTE_POINT": "用于澄清争点边界并避免讨论跑偏",
    "LIMIT_SCOPE_OF_CLAIM": "用于压缩对方命题范围并削弱绝对化结论",
    "DEMAND_DEFINITION": "用于要求关键概念定义以防偷换概念",
    "DEMAND_CRITERION": "用于要求明确评判标准并争取比较优势",
    "LOCK_BURDEN_OF_PROOF": "用于固定举证责任并迫使对方承担证明义务",
    "POINT_OUT_BOUNDARY_CONDITION": "用于指出结论成立的边界条件并限制外推",
    "SUMMARIZE_UNMET_BURDEN": "用于在结辩阶段收束对方未完成的举证缺口",
    "FORCE_UNANSWERED_QUESTION": "用于持续追问未回应问题并制造回应压力",
    "REFOCUS_TO_STRONGEST_CLASH": "用于把讨论拉回最关键冲突点以巩固主战场",
}


def read_text_with_fallback(path: Path) -> str:
    encodings = ["utf-8-sig", "utf-8", "gb18030"]
    for enc in encodings:
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("unknown", b"", 0, 1, f"Cannot decode file: {path}")


def load_json_with_fallback(path: Path) -> Any:
    text = read_text_with_fallback(path)
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    return json.loads(text)


def extract_json_block(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        return stripped

    code_block = re.search(r"```(?:json)?\\s*(\{[\s\S]*?\})\\s*```", text, flags=re.IGNORECASE)
    if code_block:
        return code_block.group(1)

    brace_match = re.search(r"(\{[\s\S]*\})", text)
    if brace_match:
        return brace_match.group(1)

    raise ValueError("Model output does not contain JSON object.")


def load_model_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = load_json_with_fallback(path)
    if not isinstance(data, dict):
        raise ValueError("Config file must be a JSON object.")
    return data


def normalize_debate_records(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise ValueError("Input JSON must be a list of debate turns.")

    rows: list[dict[str, Any]] = []
    for i, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            continue
        side = str(item.get("side", "unknown")).strip().lower()
        stage = str(item.get("stage", "unknown")).strip()
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        rows.append({"turn_id": i, "side": side, "stage": stage, "text": text})

    if not rows:
        raise ValueError("No valid debate content found in input JSON.")

    return rows


def build_debate_text(rows: list[dict[str, Any]]) -> str:
    lines = []
    for r in rows:
        lines.append(f"[turn_id={r['turn_id']}] side={r['side']} stage={r['stage']}\\n{r['text']}")
    return "\\n\\n".join(lines)


def compact_strategy_cards(cards: Any) -> list[dict[str, Any]]:
    if not isinstance(cards, list):
        raise ValueError("strategy_cards must be a list")
    result: list[dict[str, Any]] = []
    for c in cards:
        if not isinstance(c, dict):
            continue
        sid = str(c.get("strategy_id", "")).strip()
        if not sid:
            continue
        result.append(
            {
                "strategy_id": sid,
                "name": str(c.get("name", "")).strip(),
                "function": str(c.get("function", "")).strip(),
                "stage": c.get("stage", []),
                "goal": str(c.get("goal", "")).strip(),
            }
        )
    if not result:
        raise ValueError("No valid strategy cards found")
    return result


def call_model_and_parse_json(
    client: OpenAI,
    model_name: str,
    system_prompt: str,
    strategy_cards: list[dict[str, Any]],
    debate_text: str,
) -> dict[str, Any]:
    user_payload = (
        "下面是策略卡列表（精简）与辩论文本。请严格按系统要求识别策略。\\n\\n"
        "=== STRATEGY_CARDS ===\\n"
        f"{json.dumps(strategy_cards, ensure_ascii=False)}\\n"
        "=== DEBATE_TEXT ===\\n"
        f"{debate_text}"
    )

    resp = client.responses.create(
        model=model_name,
        input=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_payload},
        ],
    )

    raw_text = resp.output_text
    try:
        parsed = json.loads(extract_json_block(raw_text))
        if not isinstance(parsed, dict):
            raise ValueError("Model output JSON must be an object")
        return parsed
    except (json.JSONDecodeError, ValueError) as e:
        # Fallback: ask model to repair malformed JSON only.
        repair_system = (
            "你是JSON修复器。"
            "你会收到一段可能语法错误的JSON文本，请修复为严格合法JSON。"
            "只输出JSON对象，不要输出任何解释。"
        )
        repair_user = (
            "请修复下面这段JSON，使其可被 Python json.loads 解析，且尽量保持原始字段和值不变。\n\n"
            f"原始错误：{str(e)}\n\n"
            "=== BROKEN_JSON_START ===\n"
            f"{raw_text}\n"
            "=== BROKEN_JSON_END ==="
        )
        repair_resp = client.responses.create(
            model=model_name,
            input=[
                {"role": "system", "content": repair_system},
                {"role": "user", "content": repair_user},
            ],
        )
        repaired = json.loads(extract_json_block(repair_resp.output_text))
        if not isinstance(repaired, dict):
            raise ValueError("Repaired output JSON must be an object")
        return repaired


def build_strategy_lookup(cards: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {c["strategy_id"]: c for c in cards}


def normalize_side(side: Any) -> str:
    s = str(side).strip().lower()
    if s in {"pro", "正方"}:
        return "pro"
    if s in {"con", "反方"}:
        return "con"
    return "unknown"


def clean_matches(raw_matches: Any, lookup: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(raw_matches, list):
        return []

    cleaned: list[dict[str, Any]] = []
    seen: set[tuple[int, str, str]] = set()

    for m in raw_matches:
        if not isinstance(m, dict):
            continue
        try:
            turn_id = int(m.get("turn_id", 0))
        except Exception:
            continue
        side = normalize_side(m.get("side", "unknown"))
        stage = str(m.get("stage", "unknown")).strip() or "unknown"
        strategy_id = str(m.get("strategy_id", "")).strip()
        if turn_id <= 0 or side not in {"pro", "con"} or strategy_id not in lookup:
            continue

        k = (turn_id, side, strategy_id)
        if k in seen:
            continue
        seen.add(k)

        cleaned.append(
            {
                "turn_id": turn_id,
                "side": side,
                "stage": stage,
                "strategy_id": strategy_id,
                "strategy_name": lookup[strategy_id].get("name", strategy_id),
                "evidence": str(m.get("evidence", "")).strip(),
            }
        )

    cleaned.sort(key=lambda x: (x["side"], x["turn_id"], x["strategy_id"]))
    return cleaned


def describe_usage(side: str, sid: str, name: str, count: int, matches: list[dict[str, Any]], lookup: dict[str, dict[str, Any]]) -> str:
    stages = [m.get("stage", "unknown") for m in matches if m.get("strategy_id") == sid and m.get("side") == side]
    stage_count = Counter(stages)
    stage_text = "、".join([f"{k}({v})" for k, v in stage_count.most_common(2)]) if stage_count else "未知阶段"
    goal = str(lookup.get(sid, {}).get("goal", "")).strip()
    goal_short = goal[:30] + "..." if len(goal) > 30 else goal
    side_cn = "正方" if side == "pro" else "反方"
    return f"{side_cn}共使用{name or sid}{count}次，主要集中在{stage_text}，核心意图是{goal_short or '推进其论证主线'}。"


def describe_usage_overall(
    sid: str,
    name: str,
    pro_count: int,
    con_count: int,
    matches: list[dict[str, Any]],
    lookup: dict[str, dict[str, Any]],
) -> str:
    stages = [m.get("stage", "unknown") for m in matches if m.get("strategy_id") == sid]
    stage_count = Counter(stages)
    top_stages = [k for k, _ in stage_count.most_common(2)] if stage_count else []
    stage_map = {
        "opening": "开篇",
        "free_debate": "自由辩",
        "closing": "结辩",
        "unknown": "未知阶段",
    }
    stage_text = "、".join(stage_map.get(s, s) for s in top_stages) if top_stages else "未知阶段"
    def summarize_from_evidence(side: str) -> str:
        evds = [
            str(m.get("evidence", "")).strip()
            for m in matches
            if m.get("strategy_id") == sid and m.get("side") == side and str(m.get("evidence", "")).strip()
        ]
        if not evds:
            return ""
        # Keep complete evidence text (no hard truncation) to avoid broken words/phrases.
        sample = re.sub(r"\s+", "", evds[0])
        return sample

    clauses: list[str] = [f"该策略主要出现在{stage_text}"]
    if pro_count > 0:
        pro_text = summarize_from_evidence("pro") or "围绕己方关键论点推进交锋"
        clauses.append(f"正方使用{pro_count}次，主要体现在{pro_text}")
    if con_count > 0:
        con_text = summarize_from_evidence("con") or "围绕己方关键论点推进交锋"
        clauses.append(f"反方使用{con_count}次，主要体现在{con_text}")
    return "，".join(clauses) + "。"


def top4_overall(matches: list[dict[str, Any]], lookup: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    total_counter = Counter(m["strategy_id"] for m in matches)
    pro_counter = Counter(m["strategy_id"] for m in matches if m.get("side") == "pro")
    con_counter = Counter(m["strategy_id"] for m in matches if m.get("side") == "con")

    result: list[dict[str, Any]] = []
    for sid, total in total_counter.most_common(4):
        name = str(lookup.get(sid, {}).get("name", sid))
        pro_count = int(pro_counter.get(sid, 0))
        con_count = int(con_counter.get(sid, 0))
        result.append(
            {
                "strategy_id": sid,
                "strategy_name": name,
                "total_count": int(total),
                "pro_count": pro_count,
                "con_count": con_count,
                "usage_description": describe_usage_overall(
                    sid=sid,
                    name=name,
                    pro_count=pro_count,
                    con_count=con_count,
                    matches=matches,
                    lookup=lookup,
                ),
            }
        )
    return result


def top_strategy_combinations(
    matches: list[dict[str, Any]],
    lookup: dict[str, dict[str, Any]],
    top_n: int = 4,
) -> list[dict[str, Any]]:
    # Group by one response segment: same side in same turn.
    grouped: dict[tuple[int, str], set[str]] = {}
    for m in matches:
        try:
            turn_id = int(m.get("turn_id", 0))
        except Exception:
            continue
        side = str(m.get("side", "")).strip()
        sid = str(m.get("strategy_id", "")).strip()
        if turn_id <= 0 or side not in {"pro", "con"} or not sid:
            continue
        k = (turn_id, side)
        if k not in grouped:
            grouped[k] = set()
        grouped[k].add(sid)

    combo_counter: Counter[tuple[str, ...]] = Counter()
    for sids in grouped.values():
        if len(sids) < 2:
            continue
        combo_counter[tuple(sorted(sids))] += 1

    if not combo_counter:
        return []

    # Tie-breaker: higher count > larger combo size > lexicographic id order
    ranked = sorted(
        combo_counter.items(),
        key=lambda x: (-x[1], -len(x[0]), x[0]),
    )

    out: list[dict[str, Any]] = []
    for combo, cnt in ranked[:top_n]:
        names = [str(lookup.get(sid, {}).get("name", sid)) for sid in combo]
        out.append(
            {
                "combination_name": " + ".join(names),
                "strategy_ids": list(combo),
                "strategy_names": names,
                "count": int(cnt),
            }
        )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Identify debate strategies and output top strategy usage by side.")
    parser.add_argument("--input", default="input.json", help="Path to debate JSON file")
    parser.add_argument("--strategy-cards", default="strategy_cards_refined.json", help="Path to strategy cards JSON")
    parser.add_argument("--prompt", default="prompts/strategy_prompt.txt", help="Path to strategy identification prompt")
    parser.add_argument("--output", default="output_strategy_analysis.json", help="Path to save strategy analysis")
    parser.add_argument("--config", default="model_config.json", help="Path to model config JSON")
    parser.add_argument("--model", default=None, help="Model name (overrides config/env)")
    args = parser.parse_args()

    config = load_model_config(Path(args.config))
    api_key = config.get("api_key") or os.getenv("OPENAI_API_KEY") or os.getenv("LLM_API_KEY")
    if not api_key:
        raise EnvironmentError("Missing API key. Set it in model_config.json or OPENAI_API_KEY/LLM_API_KEY.")

    base_url = config.get("base_url") or os.getenv("OPENAI_BASE_URL") or os.getenv("LLM_BASE_URL")
    model_name = args.model or config.get("model") or os.getenv("LLM_MODEL") or "gpt-4.1-mini"

    input_path = Path(args.input)
    cards_path = Path(args.strategy_cards)
    prompt_path = Path(args.prompt)
    output_path = Path(args.output)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    if not cards_path.exists():
        raise FileNotFoundError(f"Strategy cards file not found: {cards_path}")
    if not prompt_path.exists():
        raise FileNotFoundError(f"Prompt file not found: {prompt_path}")

    debate_rows = normalize_debate_records(load_json_with_fallback(input_path))
    debate_text = build_debate_text(debate_rows)
    cards = compact_strategy_cards(load_json_with_fallback(cards_path))
    prompt_text = read_text_with_fallback(prompt_path).strip()

    client = OpenAI(api_key=api_key, base_url=base_url)
    raw = call_model_and_parse_json(client, model_name, prompt_text, cards, debate_text)

    lookup = build_strategy_lookup(cards)
    matches = clean_matches(raw.get("matches", []), lookup)

    result = {
        "strategy_analysis": {
            "top4_strategies_overall": top4_overall(matches, lookup),
            "top4_strategy_combinations": top_strategy_combinations(matches, lookup, top_n=4),
        },
        "matches": matches,
    }

    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done. Strategy analysis saved to: {output_path}")


if __name__ == "__main__":
    main()
