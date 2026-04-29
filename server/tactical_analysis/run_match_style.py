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


def load_optional_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = load_json_with_fallback(path)
    return data if isinstance(data, dict) else {}


def call_model_and_parse_json(
    client: OpenAI,
    model_name: str,
    prompt_text: str,
    debate_text: str,
    strategy: dict[str, Any],
    stage_summary: dict[str, Any],
) -> dict[str, Any]:
    user_payload = (
        "请判断整场比赛主导风格。\n\n"
        "=== DEBATE_TEXT ===\n"
        f"{debate_text}\n\n"
        "=== STRATEGY_ANALYSIS ===\n"
        f"{json.dumps(strategy, ensure_ascii=False)}\n\n"
        "=== STAGE_SUMMARY ===\n"
        f"{json.dumps(stage_summary, ensure_ascii=False)}"
    )
    resp = client.responses.create(
        model=model_name,
        input=[
            {"role": "system", "content": prompt_text},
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
    ms = raw.get("match_style", {})
    if not isinstance(ms, dict):
        ms = {}
    style_name = str(ms.get("style_name", "")).strip()
    style_desc = str(ms.get("style_description", "")).strip()
    allowed = {"框架主导型", "攻防压制型", "证据推进型", "价值升维型"}
    if style_name not in allowed:
        style_name = "框架主导型"
    if not style_desc:
        style_desc = "本场主要通过概念界定与比较标准争夺来推进攻防，整体呈现明显的框架主导倾向。"
    return {"match_style": {"style_name": style_name, "style_description": style_desc}}


def main() -> None:
    parser = argparse.ArgumentParser(description="Judge debate match style from four predefined style types.")
    parser.add_argument("--input", default="input.json", help="Path to debate JSON file")
    parser.add_argument("--prompt", default="prompts/match_style_prompt.txt", help="Path to style prompt")
    parser.add_argument("--strategy", default="output_strategy_analysis.json", help="Path to strategy analysis JSON")
    parser.add_argument("--stage-summary", default="output_stage_summary.json", help="Path to stage summary JSON")
    parser.add_argument("--output", default="output_match_style.json", help="Output JSON path")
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
    strategy = load_optional_json(Path(args.strategy))
    stage_summary = load_optional_json(Path(args.stage_summary))

    client = OpenAI(api_key=api_key, base_url=base_url)
    raw = call_model_and_parse_json(client, model_name, prompt_text, debate_text, strategy, stage_summary)
    result = postprocess(raw)

    output_path = Path(args.output)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done. Match style saved to: {output_path}")


if __name__ == "__main__":
    main()
