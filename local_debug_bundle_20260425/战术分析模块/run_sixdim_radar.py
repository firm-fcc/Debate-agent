import argparse
import json
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from openai import OpenAI

DIMENSIONS = [
    "立论建构能力",
    "逻辑推演能力",
    "证据运用能力",
    "回应与反驳能力",
    "攻防协同能力",
    "总结升维能力",
]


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
        lines.append(f"[turn={i}] side={side} stage={stage}\\n{text}")
    if not lines:
        raise ValueError("No valid debate content found in input JSON.")
    return "\\n\\n".join(lines)


def read_docx_text(path: Path) -> str:
    with zipfile.ZipFile(path, "r") as z:
        xml_bytes = z.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    texts: list[str] = []
    for t in root.findall(".//w:t", ns):
        if t.text and t.text.strip():
            texts.append(t.text.strip())
    return "\\n".join(texts)


def call_model_and_parse_json(
    client: OpenAI,
    model_name: str,
    system_prompt: str,
    rubric_text: str,
    debate_text: str,
) -> dict[str, Any]:
    user_payload = (
        "以下是六维能力建构的文档文本与辩论内容。请据此完成评分。\\n\\n"
        "=== RUBRIC_START ===\\n"
        f"{rubric_text}\\n"
        "=== RUBRIC_END ===\\n\\n"
        "=== DEBATE_START ===\\n"
        f"{debate_text}\\n"
        "=== DEBATE_END ==="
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
                {
                    "role": "system",
                    "content": "你是JSON修复器，只输出修复后的合法JSON对象。",
                },
                {
                    "role": "user",
                    "content": f"请修复以下JSON文本：\\n{raw}",
                },
            ],
        )
        parsed = json.loads(extract_json_block(repair.output_text))

    if not isinstance(parsed, dict):
        raise ValueError("Model output JSON must be an object")
    return parsed


def to_one_decimal(x: Any) -> float:
    try:
        v = float(x)
    except Exception:
        v = 3.0
    v = max(1.0, min(5.0, v))
    return round(v, 1)


def normalize_dimensions(raw: Any) -> list[dict[str, Any]]:
    items = raw if isinstance(raw, list) else []
    by_name = {str(i.get("name", "")).strip(): i for i in items if isinstance(i, dict)}

    out: list[dict[str, Any]] = []
    for name in DIMENSIONS:
        it = by_name.get(name, {})
        out.append(
            {
                "name": name,
                "pro_score": to_one_decimal(it.get("pro_score", 3.0)),
                "con_score": to_one_decimal(it.get("con_score", 3.0)),
                "pro_explanation": str(it.get("pro_explanation", "")).strip(),
                "con_explanation": str(it.get("con_explanation", "")).strip(),
            }
        )
    return out


def _clamp_score(v: float) -> float:
    return max(1.0, min(5.0, v))


def _spread_side_scores(scores: list[float], factor: float = 1.35) -> list[float]:
    if not scores:
        return scores
    mean = sum(scores) / len(scores)
    spread = max(scores) - min(scores)
    # Only stretch when scores are too concentrated.
    if spread >= 1.4:
        return [round(_clamp_score(s), 1) for s in scores]
    stretched = [mean + (s - mean) * factor for s in scores]
    return [round(_clamp_score(s), 1) for s in stretched]


def enhance_score_discrimination(dimensions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pro_scores = [float(d["pro_score"]) for d in dimensions]
    con_scores = [float(d["con_score"]) for d in dimensions]
    pro_new = _spread_side_scores(pro_scores)
    con_new = _spread_side_scores(con_scores)
    out: list[dict[str, Any]] = []
    for i, d in enumerate(dimensions):
        nd = dict(d)
        nd["pro_score"] = to_one_decimal(pro_new[i])
        nd["con_score"] = to_one_decimal(con_new[i])
        out.append(nd)
    return out


def pick_extreme(dimensions: list[dict[str, Any]], side: str, mode: str) -> dict[str, Any]:
    key = f"{side}_score"
    sorted_dims = sorted(dimensions, key=lambda d: float(d[key]), reverse=(mode == "max"))
    return sorted_dims[0]


def pick_max_gap(dimensions: list[dict[str, Any]]) -> dict[str, Any]:
    return max(dimensions, key=lambda d: abs(float(d["pro_score"]) - float(d["con_score"])))


def build_summary(dimensions: list[dict[str, Any]]) -> dict[str, Any]:
    pro_best = pick_extreme(dimensions, "pro", "max")
    pro_weak = pick_extreme(dimensions, "pro", "min")
    con_best = pick_extreme(dimensions, "con", "max")
    con_weak = pick_extreme(dimensions, "con", "min")
    gap = pick_max_gap(dimensions)

    return {
        "pro": {
            "strongest_dimension": {
                "name": pro_best["name"],
                "score": pro_best["pro_score"],
                "explanation": pro_best["pro_explanation"],
            },
            "needs_improvement_dimension": {
                "name": pro_weak["name"],
                "score": pro_weak["pro_score"],
                "explanation": pro_weak["pro_explanation"],
            },
        },
        "con": {
            "strongest_dimension": {
                "name": con_best["name"],
                "score": con_best["con_score"],
                "explanation": con_best["con_explanation"],
            },
            "needs_improvement_dimension": {
                "name": con_weak["name"],
                "score": con_weak["con_score"],
                "explanation": con_weak["con_explanation"],
            },
        },
        "largest_gap_dimension": {
            "name": gap["name"],
            "pro_score": gap["pro_score"],
            "con_score": gap["con_score"],
            "gap": round(abs(float(gap["pro_score"]) - float(gap["con_score"])), 1),
            "explanation": f"正方：{gap['pro_explanation']}；反方：{gap['con_explanation']}",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate six-dimension radar data for debate sides.")
    parser.add_argument("--input", default="input.json", help="Path to debate JSON file")
    parser.add_argument("--rubric", default="..\\六位能力建构.docx", help="Path to six-dimension rubric docx")
    parser.add_argument("--prompt", default="prompts/sixdim_radar_prompt.txt", help="Prompt file path")
    parser.add_argument("--output", default="output_sixdim_radar.json", help="Output JSON path")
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
    rubric_path = Path(args.rubric)
    prompt_path = Path(args.prompt)
    output_path = Path(args.output)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    if not rubric_path.exists():
        raise FileNotFoundError(f"Rubric file not found: {rubric_path}")
    if not prompt_path.exists():
        raise FileNotFoundError(f"Prompt file not found: {prompt_path}")

    debate_data = load_json_with_fallback(input_path)
    debate_text = normalize_debate_records(debate_data)
    rubric_text = read_docx_text(rubric_path)
    prompt_text = read_text_with_fallback(prompt_path).strip()

    client = OpenAI(api_key=api_key, base_url=base_url)
    raw = call_model_and_parse_json(client, model_name, prompt_text, rubric_text, debate_text)

    dimensions = normalize_dimensions(raw.get("dimensions", []))
    dimensions = enhance_score_discrimination(dimensions)
    summary = build_summary(dimensions)

    result = {
        "dimensions": dimensions,
        "summary": summary,
    }

    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done. Six-dimension radar data saved to: {output_path}")


if __name__ == "__main__":
    main()
