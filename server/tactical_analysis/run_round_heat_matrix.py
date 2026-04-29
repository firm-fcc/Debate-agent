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

    closing_start = n
    while closing_start > 0 and str(turns[closing_start - 1].get("stage", "")) == "closing":
        closing_start -= 1

    prefix = turns[:closing_start]
    suffix_closing = turns[closing_start:]

    i = 0
    while i < len(prefix):
        chunk = prefix[i : i + 2]
        turn_ids = [int(x["turn_id"]) for x in chunk]
        stages = [str(x["stage"]) for x in chunk]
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
                "text": "\\n\\n".join(lines),
            }
        )
        rid += 1
        i += 2

    if suffix_closing:
        turn_ids = [int(x["turn_id"]) for x in suffix_closing]
        lines = [
            f"[turn_id={x['turn_id']}] side={x['side']} stage={x['stage']}\\n{x['text']}"
            for x in suffix_closing
        ]
        rounds.append(
            {
                "round_id": rid,
                "turn_ids": turn_ids,
                "stage": "closing",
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


def compact_clash_claim(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {"clash_points": [], "claims": []}
    return {
        "clash_points": data.get("clash_points", []),
        "claims": data.get("claims", []),
    }


def call_model_and_parse_json(
    client: OpenAI,
    model_name: str,
    system_prompt: str,
    rounds_text: str,
    clash_claim: dict[str, Any],
) -> dict[str, Any]:
    user_payload = (
        "以下是轮次文本与核心冲突/主张信息，请输出每轮热度矩阵。\\n\\n"
        "=== CLASH_CLAIM_START ===\\n"
        f"{json.dumps(clash_claim, ensure_ascii=False)}\\n"
        "=== CLASH_CLAIM_END ===\\n\\n"
        "=== ROUNDS_START ===\\n"
        f"{rounds_text}\\n"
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
    raw_items = raw.get("round_heat_matrix", [])
    raw_items = raw_items if isinstance(raw_items, list) else []

    by_id: dict[int, dict[str, Any]] = {}
    for it in raw_items:
        if not isinstance(it, dict):
            continue
        try:
            rid = int(it.get("round_id", 0))
        except Exception:
            continue
        if rid > 0:
            by_id[rid] = it

    out: list[dict[str, Any]] = []
    for r in source_rounds:
        rid = int(r["round_id"])
        m = by_id.get(rid, {})
        interaction = clamp_0_100(m.get("interaction_score", 50))
        clash = clamp_0_100(m.get("clash_engagement_score", 50))
        claim = clamp_0_100(m.get("claim_engagement_score", 50))
        # Stage-aware weighting: free_debate emphasizes clash/claim engagement.
        stage = str(r.get("stage", "unknown"))
        if stage == "free_debate":
            heat = int(round(interaction * 0.30 + clash * 0.40 + claim * 0.30))
            if clash >= 75 and claim >= 75:
                heat += 8
            if clash <= 30 and claim <= 30:
                heat -= 8
        elif stage == "closing":
            heat = int(round(interaction * 0.35 + clash * 0.35 + claim * 0.30))
        else:
            # opening / unknown
            heat = int(round(interaction * 0.55 + clash * 0.25 + claim * 0.20))

        # If model gives a very high-confidence heat that diverges heavily, blend lightly.
        model_heat = m.get("heat_score")
        if model_heat is not None:
            mh = clamp_0_100(model_heat)
            if abs(mh - heat) >= 18:
                heat = int(round(heat * 0.7 + mh * 0.3))
        heat = clamp_0_100(heat)
        explanation = str(m.get("explanation", "")).strip()
        if not explanation:
            explanation = "该轮交互强度与核心论点讨论度均一般，热度处于中位水平。"

        out.append(
            {
                "round_id": rid,
                "turn_ids": r["turn_ids"],
                "stage": stage,
                "interaction_score": interaction,
                "clash_engagement_score": clash,
                "claim_engagement_score": claim,
                "heat_score": heat,
                "explanation": explanation,
            }
        )

    return {"round_heat_matrix": out}


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate round heat-matrix scores for debate interactions.")
    parser.add_argument("--input", default="input.json", help="Path to debate JSON file")
    parser.add_argument("--clash-claim", default="output_clashpoints.json", help="Path to clash/claim JSON file")
    parser.add_argument("--prompt", default="prompts/round_heat_matrix_prompt.txt", help="Prompt file path")
    parser.add_argument("--output", default="output_round_heat_matrix.json", help="Output JSON path")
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
    cc_path = Path(args.clash_claim)
    prompt_path = Path(args.prompt)
    output_path = Path(args.output)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    if not prompt_path.exists():
        raise FileNotFoundError(f"Prompt file not found: {prompt_path}")

    turns = normalize_debate_records(load_json_with_fallback(input_path))
    rounds = build_rounds(turns)
    rounds_text = build_round_text(rounds)

    clash_claim = {}
    if cc_path.exists():
        cc_data = load_json_with_fallback(cc_path)
        if isinstance(cc_data, dict):
            clash_claim = compact_clash_claim(cc_data)

    prompt_text = read_text_with_fallback(prompt_path).strip()

    client = OpenAI(api_key=api_key, base_url=base_url)
    raw = call_model_and_parse_json(client, model_name, prompt_text, rounds_text, clash_claim)
    result = postprocess(raw, rounds)

    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done. Round heat-matrix data saved to: {output_path}")


if __name__ == "__main__":
    main()
