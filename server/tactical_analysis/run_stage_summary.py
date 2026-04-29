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
    code_block = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text, flags=re.IGNORECASE)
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


def build_stage_text(rows: list[dict[str, Any]]) -> str:
    stage_order = ["opening", "free_debate", "closing"]
    lines: list[str] = []
    for stage in stage_order:
        lines.append(f"=== STAGE: {stage} ===")
        stage_rows = [r for r in rows if r.get("stage") == stage]
        if not stage_rows:
            lines.append("(no content)")
            lines.append("")
            continue
        for r in stage_rows:
            lines.append(
                f"[turn_id={r['turn_id']}] side={r['side']} stage={r['stage']}\n{r['text']}"
            )
            lines.append("")
    return "\n".join(lines).strip()


def compact_optional_context(path: Path, key: str) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = load_json_with_fallback(path)
    if not isinstance(data, dict):
        return {}
    if key in data:
        return {key: data.get(key)}
    return data


def call_model_and_parse_json(
    client: OpenAI,
    model_name: str,
    system_prompt: str,
    stage_text: str,
    clash_claim: dict[str, Any],
    strategy: dict[str, Any],
    influence: dict[str, Any],
    heat: dict[str, Any],
) -> dict[str, Any]:
    user_payload = (
        "请基于以下材料输出三阶段总结。\n\n"
        "=== CONTEXT_CLASH_CLAIM ===\n"
        f"{json.dumps(clash_claim, ensure_ascii=False)}\n\n"
        "=== CONTEXT_STRATEGY ===\n"
        f"{json.dumps(strategy, ensure_ascii=False)}\n\n"
        "=== CONTEXT_INFLUENCE ===\n"
        f"{json.dumps(influence, ensure_ascii=False)}\n\n"
        "=== CONTEXT_HEAT ===\n"
        f"{json.dumps(heat, ensure_ascii=False)}\n\n"
        "=== DEBATE_STAGE_TEXT ===\n"
        f"{stage_text}"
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
                {"role": "user", "content": f"请修复以下JSON文本：\n{raw}"},
            ],
        )
        parsed = json.loads(extract_json_block(repair.output_text))

    if not isinstance(parsed, dict):
        raise ValueError("Model output JSON must be an object.")
    return parsed


def postprocess(raw: dict[str, Any]) -> dict[str, Any]:
    stage_summaries = raw.get("stage_summaries", {})
    if not isinstance(stage_summaries, dict):
        stage_summaries = {}

    result = {
        "stage_summaries": {
            "opening": str(stage_summaries.get("opening", "")).strip(),
            "free_debate": str(stage_summaries.get("free_debate", "")).strip(),
            "closing": str(stage_summaries.get("closing", "")).strip(),
        }
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate stage summaries for opening/free_debate/closing.")
    parser.add_argument("--input", default="input.json", help="Path to debate JSON file")
    parser.add_argument("--prompt", default="prompts/stage_summary_prompt.txt", help="Path to prompt file")
    parser.add_argument("--clash-claim", default="output_clashpoints.json", help="Path to clash/claim JSON")
    parser.add_argument("--strategy", default="output_strategy_analysis.json", help="Path to strategy JSON")
    parser.add_argument("--influence", default="output_influence_curve.json", help="Path to influence JSON")
    parser.add_argument("--heat", default="output_round_heat_matrix.json", help="Path to heat JSON")
    parser.add_argument("--output", default="output_stage_summary.json", help="Output path")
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

    rows = normalize_debate_records(load_json_with_fallback(input_path))
    stage_text = build_stage_text(rows)
    prompt_text = read_text_with_fallback(prompt_path).strip()

    clash_claim = compact_optional_context(Path(args.clash_claim), key="clash_points")
    strategy = compact_optional_context(Path(args.strategy), key="strategy_analysis")
    influence = compact_optional_context(Path(args.influence), key="influence_curve")
    heat = compact_optional_context(Path(args.heat), key="round_heat_matrix")

    client = OpenAI(api_key=api_key, base_url=base_url)
    raw = call_model_and_parse_json(
        client=client,
        model_name=model_name,
        system_prompt=prompt_text,
        stage_text=stage_text,
        clash_claim=clash_claim,
        strategy=strategy,
        influence=influence,
        heat=heat,
    )
    result = postprocess(raw)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done. Stage summary saved to: {output_path}")


if __name__ == "__main__":
    main()
