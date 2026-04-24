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


def normalize_turns(data: Any) -> dict[int, dict[str, Any]]:
    if not isinstance(data, list):
        raise ValueError("Input JSON must be a list of debate turns.")
    out: dict[int, dict[str, Any]] = {}
    for i, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        out[i] = {
            "turn_id": i,
            "side": normalize_side(item.get("side", "unknown")),
            "stage": str(item.get("stage", "unknown")).strip(),
            "text": text,
        }
    if not out:
        raise ValueError("No valid debate content found in input JSON.")
    return out


def select_candidate_rounds(
    heat_data: dict[str, Any],
    influence_data: dict[str, Any],
    turns_by_id: dict[int, dict[str, Any]],
    top_n: int,
) -> list[dict[str, Any]]:
    heat_rows = heat_data.get("round_heat_matrix", [])
    inf_rows = influence_data.get("rounds", [])
    if not isinstance(heat_rows, list):
        heat_rows = []
    if not isinstance(inf_rows, list):
        inf_rows = []

    inf_by_round: dict[int, dict[str, Any]] = {}
    for r in inf_rows:
        if not isinstance(r, dict):
            continue
        try:
            rid = int(r.get("round_id", 0))
        except Exception:
            continue
        if rid > 0:
            inf_by_round[rid] = r

    free_rounds: list[dict[str, Any]] = []
    for r in heat_rows:
        if not isinstance(r, dict):
            continue
        stage = str(r.get("stage", "")).strip()
        if stage != "free_debate":
            continue
        try:
            rid = int(r.get("round_id", 0))
        except Exception:
            continue
        turn_ids = r.get("turn_ids", [])
        if not isinstance(turn_ids, list):
            continue

        pro_text = ""
        con_text = ""
        for tid in turn_ids:
            try:
                t = turns_by_id.get(int(tid))
            except Exception:
                t = None
            if not t:
                continue
            if t["side"] == "pro":
                pro_text = t["text"]
            elif t["side"] == "con":
                con_text = t["text"]

        # Keep only true interaction rounds for this task.
        if not pro_text or not con_text:
            continue

        heat = int(r.get("heat_score", 0))
        inf = inf_by_round.get(rid, {})
        pro_after = int(inf.get("pro_score_after_round", 50))
        con_after = int(inf.get("con_score_after_round", 50))
        prev = inf_by_round.get(rid - 1, {})
        prev_gap = int(prev.get("pro_score_after_round", 50)) - int(prev.get("con_score_after_round", 50))
        curr_gap = pro_after - con_after
        swing = abs(curr_gap - prev_gap)

        free_rounds.append(
            {
                "round_id": rid,
                "stage": "free_debate",
                "turn_ids": turn_ids,
                "heat_score": heat,
                "gap_swing": swing,
                "pro_speech": pro_text,
                "con_speech": con_text,
                "heat_explanation": str(r.get("explanation", "")).strip(),
                "influence_explanation": str(inf.get("explanation", "")).strip(),
            }
        )

    if not free_rounds:
        return []

    # High heat pool and turning pool.
    high_heat_sorted = sorted(free_rounds, key=lambda x: (-x["heat_score"], x["round_id"]))
    turning_sorted = sorted(free_rounds, key=lambda x: (-x["gap_swing"], -x["heat_score"], x["round_id"]))

    selected: dict[int, dict[str, Any]] = {}
    heat_quota = max(1, top_n // 2)
    turn_quota = top_n - heat_quota

    for row in high_heat_sorted:
        if len([1 for v in selected.values() if v.get("_reason_tag") == "high_heat"]) >= heat_quota:
            break
        x = dict(row)
        x["_reason_tag"] = "high_heat"
        selected[x["round_id"]] = x

    for row in turning_sorted:
        if len([1 for v in selected.values() if v.get("_reason_tag") == "turning_point"]) >= turn_quota:
            break
        rid = row["round_id"]
        if rid in selected:
            selected[rid]["_reason_tag"] = "both"
            continue
        x = dict(row)
        x["_reason_tag"] = "turning_point"
        selected[rid] = x

    # Fill remainder by heat.
    if len(selected) < top_n:
        for row in high_heat_sorted:
            rid = row["round_id"]
            if rid in selected:
                continue
            x = dict(row)
            x["_reason_tag"] = "high_heat"
            selected[rid] = x
            if len(selected) >= top_n:
                break

    out = list(selected.values())
    out.sort(key=lambda x: (-x["heat_score"], -x["gap_swing"], x["round_id"]))
    return out[:top_n]


def call_model_and_parse_json(
    client: OpenAI,
    model_name: str,
    system_prompt: str,
    candidates: list[dict[str, Any]],
    top_n: int,
) -> dict[str, Any]:
    user_payload = (
        f"请从以下候选关键回合中选出最值得复盘的 {top_n} 个（仅限 free_debate）。\n\n"
        "=== CANDIDATE_ROUNDS_START ===\n"
        f"{json.dumps(candidates, ensure_ascii=False)}\n"
        "=== CANDIDATE_ROUNDS_END ==="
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


def postprocess(raw: dict[str, Any], candidates: list[dict[str, Any]], top_n: int) -> dict[str, Any]:
    items = raw.get("key_round_reviews", [])
    if not isinstance(items, list):
        items = []

    by_round = {int(c["round_id"]): c for c in candidates}
    cleaned: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        try:
            rid = int(it.get("round_id", 0))
        except Exception:
            continue
        if rid not in by_round:
            continue
        cand = by_round[rid]
        reason = str(it.get("selection_reason", "")).strip()
        if reason not in {"high_heat", "turning_point", "both"}:
            reason = str(cand.get("_reason_tag", "high_heat"))
            if reason not in {"high_heat", "turning_point", "both"}:
                reason = "high_heat"

        cleaned.append(
            {
                "round_id": rid,
                "stage": "free_debate",
                "selection_reason": reason,
                "pro_speech": str(it.get("pro_speech", "")).strip() or cand["pro_speech"],
                "con_speech": str(it.get("con_speech", "")).strip() or cand["con_speech"],
                "round_analysis": str(it.get("round_analysis", "")).strip(),
            }
        )

    # Backfill missing rounds if model under-returns.
    used = {x["round_id"] for x in cleaned}
    for cand in candidates:
        rid = int(cand["round_id"])
        if rid in used:
            continue
        cleaned.append(
            {
                "round_id": rid,
                "stage": "free_debate",
                "selection_reason": str(cand.get("_reason_tag", "high_heat")).replace("_reason_tag", "high_heat"),
                "pro_speech": cand["pro_speech"],
                "con_speech": cand["con_speech"],
                "round_analysis": "该回合热度或转折性较强，建议结合双方定义攻防与回应质量进行重点复盘。",
            }
        )
        if len(cleaned) >= top_n:
            break

    cleaned.sort(key=lambda x: x["round_id"])
    return {"key_round_reviews": cleaned[:top_n]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate key-round reviews from free-debate stage.")
    parser.add_argument("--input", default="input.json", help="Path to debate JSON file")
    parser.add_argument("--heat", default="output_round_heat_matrix.json", help="Path to round heat matrix JSON")
    parser.add_argument("--influence", default="output_influence_curve.json", help="Path to influence curve JSON")
    parser.add_argument("--prompt", default="prompts/key_round_review_prompt.txt", help="Path to prompt file")
    parser.add_argument("--output", default="output_key_round_review.json", help="Output JSON path")
    parser.add_argument("--top-n", type=int, default=4, help="Number of key rounds to output")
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
    heat_path = Path(args.heat)
    inf_path = Path(args.influence)
    prompt_path = Path(args.prompt)
    output_path = Path(args.output)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    if not heat_path.exists():
        raise FileNotFoundError(f"Heat matrix file not found: {heat_path}")
    if not inf_path.exists():
        raise FileNotFoundError(f"Influence curve file not found: {inf_path}")
    if not prompt_path.exists():
        raise FileNotFoundError(f"Prompt file not found: {prompt_path}")

    turns_by_id = normalize_turns(load_json_with_fallback(input_path))
    heat_data = load_json_with_fallback(heat_path)
    inf_data = load_json_with_fallback(inf_path)
    prompt_text = read_text_with_fallback(prompt_path).strip()

    top_n = max(1, int(args.top_n))
    candidates = select_candidate_rounds(heat_data, inf_data, turns_by_id, top_n=top_n)
    if not candidates:
        output_path.write_text(json.dumps({"key_round_reviews": []}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Done. No valid free-debate paired rounds found. Output saved to: {output_path}")
        return

    client = OpenAI(api_key=api_key, base_url=base_url)
    raw = call_model_and_parse_json(client, model_name, prompt_text, candidates, top_n=top_n)
    result = postprocess(raw, candidates, top_n=top_n)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done. Key-round review saved to: {output_path}")


if __name__ == "__main__":
    main()
