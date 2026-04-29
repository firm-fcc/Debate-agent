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
    # Extra guard for rare BOM leakage from upstream-edited files.
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    return json.loads(text)


def normalize_debate_records(data: Any) -> str:
    if not isinstance(data, list):
        raise ValueError("Input JSON must be a list of debate turns.")

    lines: list[str] = []
    for i, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            continue
        side = str(item.get("side", "unknown")).strip()
        stage = str(item.get("stage", "unknown")).strip()
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        lines.append(f"[{i}] side={side} stage={stage}\\n{text}")

    if not lines:
        raise ValueError("No valid debate content found in input JSON.")

    return "\\n\\n".join(lines)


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


def call_model_and_parse_json(
    client: OpenAI,
    model_name: str,
    system_prompt: str,
    debate_text: str,
) -> dict[str, Any]:
    user_payload = (
        "以下是辩论逐回合文本，请依据系统提示完成提取任务。\n\n"
        "=== DEBATE START ===\n"
        f"{debate_text}\n"
        "=== DEBATE END ==="
    )

    resp = client.responses.create(
        model=model_name,
        input=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_payload},
        ],
    )

    raw_output = resp.output_text
    try:
        json_str = extract_json_block(raw_output)
        parsed = json.loads(json_str)
    except (json.JSONDecodeError, ValueError) as exc:
        repair_system = (
            "你是JSON修复器。"
            "你会收到一段可能语法错误的JSON文本，请修复为严格合法JSON。"
            "只输出JSON对象，不要输出任何解释。"
        )
        repair_user = (
            "请修复下面这段JSON，使其可被 Python json.loads 解析，且尽量保持原始字段和值不变。\n\n"
            f"原始错误：{str(exc)}\n\n"
            "=== BROKEN_JSON_START ===\n"
            f"{raw_output}\n"
            "=== BROKEN_JSON_END ==="
        )
        repair_resp = client.responses.create(
            model=model_name,
            input=[
                {"role": "system", "content": repair_system},
                {"role": "user", "content": repair_user},
            ],
        )
        parsed = json.loads(extract_json_block(repair_resp.output_text))

    if not isinstance(parsed, dict):
        raise ValueError("Model output JSON must be an object.")
    return parsed


def _normalize_side(side: Any) -> str:
    s = str(side).strip().lower()
    if s in {"pro", "正方"}:
        return "pro"
    if s in {"con", "反方"}:
        return "con"
    return "unknown"


def compact_claims(raw_claims: Any, max_per_side: int = 4) -> list[dict[str, Any]]:
    if not isinstance(raw_claims, list):
        return []

    buckets: dict[str, list[dict[str, Any]]] = {"pro": [], "con": []}
    seen: dict[str, set[str]] = {"pro": set(), "con": set()}

    for item in raw_claims:
        if not isinstance(item, dict):
            continue
        side = _normalize_side(item.get("side", "unknown"))
        if side not in buckets:
            continue
        claim_text = str(item.get("claim", "")).strip()
        if not claim_text:
            continue
        dedup_key = re.sub(r"\s+", "", claim_text)
        if dedup_key in seen[side]:
            continue
        seen[side].add(dedup_key)
        buckets[side].append(
            {
                "side": side,
                "claim": claim_text,
                "stage": str(item.get("stage", "unknown")).strip() or "unknown",
                "explain": str(item.get("explain", "")).strip(),
            }
        )

    compacted: list[dict[str, Any]] = []
    idx = 1
    for side in ("pro", "con"):
        for c in buckets[side][:max_per_side]:
            out = {"id": f"C{idx}", **c}
            compacted.append(out)
            idx += 1
    return compacted


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract clash points from debate transcript using an OpenAI-compatible LLM.")
    parser.add_argument("--input", default="input.json", help="Path to debate JSON file")
    parser.add_argument("--prompt", default="prompts/clashpoint_prompt.txt", help="Path to clash-point prompt file")
    parser.add_argument("--claim-prompt", default="prompts/claim_prompt.txt", help="Path to claim prompt file")
    parser.add_argument("--output", default="output_clashpoints.json", help="Path to save extracted clash points")
    parser.add_argument("--config", default="model_config.json", help="Path to model config JSON")
    parser.add_argument("--model", default=None, help="Model name (overrides config/env)")
    args = parser.parse_args()

    config_path = Path(args.config)
    config = load_model_config(config_path)

    api_key = (
        config.get("api_key")
        or os.getenv("OPENAI_API_KEY")
        or os.getenv("LLM_API_KEY")
    )
    if not api_key:
        raise EnvironmentError("Missing API key. Set it in model_config.json or OPENAI_API_KEY/LLM_API_KEY.")

    base_url = (
        config.get("base_url")
        or os.getenv("OPENAI_BASE_URL")
        or os.getenv("LLM_BASE_URL")
    )
    model_name = (
        args.model
        or config.get("model")
        or os.getenv("LLM_MODEL")
        or "gpt-4.1-mini"
    )

    input_path = Path(args.input)
    clash_prompt_path = Path(args.prompt)
    claim_prompt_path = Path(args.claim_prompt)
    output_path = Path(args.output)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    if not clash_prompt_path.exists():
        raise FileNotFoundError(f"Clash prompt file not found: {clash_prompt_path}")
    if not claim_prompt_path.exists():
        raise FileNotFoundError(f"Claim prompt file not found: {claim_prompt_path}")

    debate_data = load_json_with_fallback(input_path)
    debate_text = normalize_debate_records(debate_data)
    clash_prompt_text = read_text_with_fallback(clash_prompt_path).strip()
    claim_prompt_text = read_text_with_fallback(claim_prompt_path).strip()

    client = OpenAI(api_key=api_key, base_url=base_url)

    clash_result = call_model_and_parse_json(client, model_name, clash_prompt_text, debate_text)
    claim_result = call_model_and_parse_json(client, model_name, claim_prompt_text, debate_text)

    merged: dict[str, Any] = {}
    if "topic" in clash_result:
        merged["topic"] = clash_result["topic"]
    merged["clash_points"] = clash_result.get("clash_points", [])
    merged["claims"] = compact_claims(claim_result.get("claims", []), max_per_side=4)

    output_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done. Clash points + claims saved to: {output_path}")


if __name__ == "__main__":
    main()
