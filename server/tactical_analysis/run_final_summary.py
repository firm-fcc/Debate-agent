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


def normalize_debate_records(data: Any) -> str:
    if not isinstance(data, list):
        raise ValueError("Input JSON must be a list of debate turns.")
    lines: list[str] = []
    for i, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            continue
        side = normalize_side(item.get("side", "unknown"))
        stage = str(item.get("stage", "unknown")).strip()
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        lines.append(f"[turn_id={i}] side={side} stage={stage}\n{text}")
    if not lines:
        raise ValueError("No valid debate content found in input JSON.")
    return "\n\n".join(lines)


def load_optional(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = load_json_with_fallback(path)
    return data if isinstance(data, dict) else {}


def call_model_and_parse_json(
    client: OpenAI,
    model_name: str,
    system_prompt: str,
    focus_side: str,
    debate_text: str,
    clash_claim: dict[str, Any],
    strategy: dict[str, Any],
    sixdim: dict[str, Any],
    influence: dict[str, Any],
    heat: dict[str, Any],
    stage_summary: dict[str, Any],
    key_round: dict[str, Any],
    match_style: dict[str, Any],
) -> dict[str, Any]:
    user_payload = (
        f"focus_side={focus_side}\n\n"
        "=== DEBATE_TEXT ===\n"
        f"{debate_text}\n\n"
        "=== CLASH_CLAIM ===\n"
        f"{json.dumps(clash_claim, ensure_ascii=False)}\n\n"
        "=== STRATEGY_ANALYSIS ===\n"
        f"{json.dumps(strategy, ensure_ascii=False)}\n\n"
        "=== SIXDIM_RADAR ===\n"
        f"{json.dumps(sixdim, ensure_ascii=False)}\n\n"
        "=== INFLUENCE_CURVE ===\n"
        f"{json.dumps(influence, ensure_ascii=False)}\n\n"
        "=== ROUND_HEAT_MATRIX ===\n"
        f"{json.dumps(heat, ensure_ascii=False)}\n\n"
        "=== STAGE_SUMMARY ===\n"
        f"{json.dumps(stage_summary, ensure_ascii=False)}\n\n"
        "=== KEY_ROUND_REVIEW ===\n"
        f"{json.dumps(key_round, ensure_ascii=False)}\n\n"
        "=== MATCH_STYLE ===\n"
        f"{json.dumps(match_style, ensure_ascii=False)}"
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


def postprocess(raw: dict[str, Any], focus_side: str) -> dict[str, Any]:
    x = raw.get("final_summary_analysis", {})
    if not isinstance(x, dict):
        x = {}
    imp = x.get("improvement_advice", {})
    if not isinstance(imp, dict):
        imp = {}
    out = {
        "final_summary_analysis": {
            "full_summary": str(x.get("full_summary", "")).strip(),
            "focus_side": focus_side,
            "improvement_advice": {
                "strategy_usage": str(imp.get("strategy_usage", "")).strip(),
                "argument_design": str(imp.get("argument_design", "")).strip(),
                "argument_expression": str(imp.get("argument_expression", "")).strip(),
            },
        }
    }
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate final holistic summary and focused-side improvements.")
    parser.add_argument("--input", default="input.json", help="Path to debate JSON file")
    parser.add_argument("--prompt", default="prompts/final_summary_prompt.txt", help="Path to prompt file")
    parser.add_argument("--focus-side", default="con", choices=["pro", "con"], help="Side to improve")
    parser.add_argument("--clash-claim", default="output_clashpoints.json", help="Path to clash/claim JSON")
    parser.add_argument("--strategy", default="output_strategy_analysis.json", help="Path to strategy JSON")
    parser.add_argument("--sixdim", default="output_sixdim_radar.json", help="Path to six-dim JSON")
    parser.add_argument("--influence", default="output_influence_curve.json", help="Path to influence JSON")
    parser.add_argument("--heat", default="output_round_heat_matrix.json", help="Path to heat JSON")
    parser.add_argument("--stage-summary", default="output_stage_summary.json", help="Path to stage summary JSON")
    parser.add_argument("--key-round", default="output_key_round_review.json", help="Path to key round review JSON")
    parser.add_argument("--match-style", default="output_match_style.json", help="Path to match style JSON")
    parser.add_argument("--output", default="output_final_summary_analysis.json", help="Output JSON path")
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
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    if not prompt_path.exists():
        raise FileNotFoundError(f"Prompt file not found: {prompt_path}")

    debate_text = normalize_debate_records(load_json_with_fallback(input_path))
    prompt_text = read_text_with_fallback(prompt_path).strip()

    clash_claim = load_optional(Path(args.clash_claim))
    strategy = load_optional(Path(args.strategy))
    sixdim = load_optional(Path(args.sixdim))
    influence = load_optional(Path(args.influence))
    heat = load_optional(Path(args.heat))
    stage_summary = load_optional(Path(args.stage_summary))
    key_round = load_optional(Path(args.key_round))
    match_style = load_optional(Path(args.match_style))

    client = OpenAI(api_key=api_key, base_url=base_url)
    raw = call_model_and_parse_json(
        client=client,
        model_name=model_name,
        system_prompt=prompt_text,
        focus_side=args.focus_side,
        debate_text=debate_text,
        clash_claim=clash_claim,
        strategy=strategy,
        sixdim=sixdim,
        influence=influence,
        heat=heat,
        stage_summary=stage_summary,
        key_round=key_round,
        match_style=match_style,
    )
    result = postprocess(raw, focus_side=args.focus_side)
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done. Final summary analysis saved to: {args.output}")


if __name__ == "__main__":
    main()
