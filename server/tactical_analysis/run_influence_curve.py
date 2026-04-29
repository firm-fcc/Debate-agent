import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

from openai import OpenAI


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


def normalize_side(s: Any) -> str:
    t = str(s).strip().lower()
    if t in {"pro", "正方"}:
        return "pro"
    if t in {"con", "反方"}:
        return "con"
    return "unknown"


def clamp_0_100(x: Any) -> int:
    try:
        v = float(x)
    except Exception:
        v = 50.0
    return int(round(max(0.0, min(100.0, v))))


def normalize_debate_records(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise ValueError("Input JSON must be a list of debate turns.")

    rows: list[dict[str, Any]] = []
    for i, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            continue
        side = normalize_side(item.get("side", "unknown"))
        stage = str(item.get("stage", "unknown")).strip()
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        rows.append({"turn_id": i, "side": side, "stage": stage, "text": text})

    if not rows:
        raise ValueError("No valid debate content found in input JSON.")
    return rows


def build_rounds(turns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rounds: list[dict[str, Any]] = []
    rid = 1
    n = len(turns)

    # Force trailing closing turns to stay in the same interaction round.
    closing_start = n
    while closing_start > 0 and str(turns[closing_start - 1].get("stage", "")) == "closing":
        closing_start -= 1

    prefix = turns[:closing_start]
    suffix_closing = turns[closing_start:]

    # Build prefix rounds by 2-turn interactions; odd leftover is allowed as a single-side round.
    i = 0
    while i < len(prefix):
        chunk = prefix[i : i + 2]
        turn_ids = [int(x["turn_id"]) for x in chunk]
        stages = [str(x["stage"]) for x in chunk]
        sides_present = sorted({str(x["side"]) for x in chunk})
        stage = stages[-1] if stages else "unknown"
        if len(set(stages)) == 1 and stages:
            stage = stages[0]
        lines = [
            f"[turn_id={x['turn_id']}] side={x['side']} stage={x['stage']}\\n{x['text']}"
            for x in chunk
        ]
        rounds.append(
            {
                "round_id": rid,
                "turn_ids": turn_ids,
                "stage": stage,
                "sides_present": sides_present,
                "text": "\\n\\n".join(lines),
            }
        )
        rid += 1
        i += 2

    # Put all trailing closing speeches in one final round.
    if suffix_closing:
        turn_ids = [int(x["turn_id"]) for x in suffix_closing]
        sides_present = sorted({str(x["side"]) for x in suffix_closing})
        lines = [
            f"[turn_id={x['turn_id']}] side={x['side']} stage={x['stage']}\\n{x['text']}"
            for x in suffix_closing
        ]
        rounds.append(
            {
                "round_id": rid,
                "turn_ids": turn_ids,
                "stage": "closing",
                "sides_present": sides_present,
                "text": "\\n\\n".join(lines),
            }
        )

    return rounds


def build_round_text(rounds: list[dict[str, Any]]) -> str:
    lines = []
    for r in rounds:
        lines.append(
            f"[round_id={r['round_id']}] turn_ids={r['turn_ids']} stage={r['stage']}\\n{r['text']}"
        )
    return "\\n\\n".join(lines)


def call_model_and_parse_json(client: OpenAI, model_name: str, system_prompt: str, round_text: str) -> dict[str, Any]:
    user_payload = (
        "以下是按正反交互分组后的轮次文本，请输出按round统计的影响力曲线数据。\\n\\n"
        "=== ROUNDS_START ===\\n"
        f"{round_text}\\n"
        "=== ROUNDS_END ==="
    )

    resp = client.responses.create(
        model=model_name,
        input=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_payload},
        ],
    )

    raw = resp.output_text
    try:
        parsed = json.loads(extract_json_block(raw))
    except Exception:
        repair = client.responses.create(
            model=model_name,
            input=[
                {"role": "system", "content": "你是JSON修复器，只输出修复后的合法JSON对象。"},
                {"role": "user", "content": f"请修复以下JSON文本：\\n{raw}"},
            ],
        )
        parsed = json.loads(extract_json_block(repair.output_text))

    if not isinstance(parsed, dict):
        raise ValueError("Model output JSON must be an object")
    return parsed


def postprocess(raw: dict[str, Any], source_rounds: list[dict[str, Any]]) -> dict[str, Any]:
    winner = normalize_side(raw.get("winner", "unknown"))
    rounds_raw = raw.get("rounds", [])
    rounds_raw = rounds_raw if isinstance(rounds_raw, list) else []

    by_id: dict[int, dict[str, Any]] = {}
    for r in rounds_raw:
        if not isinstance(r, dict):
            continue
        try:
            rid = int(r.get("round_id", 0))
        except Exception:
            continue
        if rid > 0:
            by_id[rid] = r

    pro_running = 50
    con_running = 50
    rounds_out: list[dict[str, Any]] = []

    for src in source_rounds:
        rid = int(src["round_id"])
        mr = by_id.get(rid, {})
        # Keep round stage anchored to locally-built source rounds.
        # The model occasionally hallucinates a middle round as closing,
        # which breaks downstream labels like “第10轮 / 第11轮 / 总结”.
        stage = str(src.get("stage", "unknown")).strip() or "unknown"
        impact = clamp_0_100(mr.get("round_impact_score", 50.0))
        sides_present = set(src.get("sides_present", []))
        dominant = normalize_side(mr.get("dominant_side", "unknown"))
        if str(mr.get("dominant_side", "")).strip().lower() in {"balanced", "平衡"}:
            dominant = "balanced"

        # Prefer model-provided cumulative scores (independent judgment per round).
        pro_after = mr.get("pro_score_after_round")
        con_after = mr.get("con_score_after_round")
        if pro_after is not None and con_after is not None:
            pro_running = clamp_0_100(pro_after)
            con_running = clamp_0_100(con_after)
        else:
            # Fallback when model misses cumulative fields.
            shift = (impact - 50.0) / 4.0
            # Allow larger jumps on clearly pivotal rounds.
            if impact >= 80 or impact <= 20:
                shift *= 1.6
            if sides_present == {"pro"}:
                pro_running = clamp_0_100(pro_running + shift)
                con_running = clamp_0_100(con_running)
            elif sides_present == {"con"}:
                con_running = clamp_0_100(con_running + shift)
                pro_running = clamp_0_100(pro_running)
            elif dominant == "pro":
                pro_running = clamp_0_100(pro_running + shift)
                con_running = clamp_0_100(con_running - shift)
            elif dominant == "con":
                con_running = clamp_0_100(con_running + shift)
                pro_running = clamp_0_100(pro_running - shift)
            else:
                pro_running = clamp_0_100(pro_running)
                con_running = clamp_0_100(con_running)

        explanation = str(mr.get("explanation", "")).strip()
        if not explanation:
            explanation = "该轮次双方攻防对胜负判断路径的影响有限，整体势能变化较小。"

        rounds_out.append(
            {
                "round_id": rid,
                "turn_ids": src["turn_ids"],
                "stage": stage,
                "dominant_side": dominant if dominant in {"pro", "con", "balanced"} else "balanced",
                "round_impact_score": int(impact),
                "pro_score_after_round": clamp_0_100(pro_running),
                "con_score_after_round": clamp_0_100(con_running),
                "explanation": explanation,
            }
        )

    final_pro = rounds_out[-1]["pro_score_after_round"] if rounds_out else 50.0
    final_con = rounds_out[-1]["con_score_after_round"] if rounds_out else 50.0

    # Prefer natural final scores to determine winner; only do minimal tie-break.
    if final_pro == final_con:
        # use model winner as tie-break when available
        if winner == "con":
            final_con = clamp_0_100(final_con + 1)
            rounds_out[-1]["con_score_after_round"] = final_con
        else:
            final_pro = clamp_0_100(final_pro + 1)
            rounds_out[-1]["pro_score_after_round"] = final_pro
    winner = "pro" if final_pro > final_con else "con"

    return {
        "winner": winner,
        "final_scores": {"pro": final_pro, "con": final_con},
        "rounds": rounds_out,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate per-round influence curve data for both sides.")
    parser.add_argument("--input", default="input.json", help="Path to debate JSON file")
    parser.add_argument("--prompt", default="prompts/influence_curve_prompt.txt", help="Prompt file path")
    parser.add_argument("--output", default="output_influence_curve.json", help="Output JSON path")
    parser.add_argument("--config", default="model_config.json", help="Model config JSON path")
    parser.add_argument("--model", default=None, help="Model name (overrides config/env)")
    args = parser.parse_args()

    config = load_model_config(Path(args.config))
    api_key = config.get("api_key") or os.getenv("OPENAI_API_KEY") or os.getenv("LLM_API_KEY")
    if not api_key:
        raise EnvironmentError("Missing API key. Set it in model_config.json or OPENAI_API_KEY/LLM_API_KEY.")

    base_url = config.get("base_url") or os.getenv("OPENAI_BASE_URL") or os.getenv("LLM_BASE_URL")
    model_name = args.model or config.get("model") or os.getenv("LLM_MODEL") or "gpt-4.1-mini"

    input_path = Path(args.input)
    prompt_path = Path(args.prompt)
    output_path = Path(args.output)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    if not prompt_path.exists():
        raise FileNotFoundError(f"Prompt file not found: {prompt_path}")

    turns = normalize_debate_records(load_json_with_fallback(input_path))
    rounds = build_rounds(turns)
    round_text = build_round_text(rounds)
    prompt_text = read_text_with_fallback(prompt_path).strip()

    client = OpenAI(api_key=api_key, base_url=base_url)
    raw = call_model_and_parse_json(client, model_name, prompt_text, round_text)
    result = postprocess(raw, rounds)

    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done. Influence curve data saved to: {output_path}")


if __name__ == "__main__":
    main()
