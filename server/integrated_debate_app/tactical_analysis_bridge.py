from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from .config import TACTICAL_ANALYSIS_DIR


OUTPUT_FILENAMES: dict[str, str] = {
    "clash_points": "output_clashpoints.json",
    "strategy_analysis": "output_strategy_analysis.json",
    "sixdim_radar": "output_sixdim_radar.json",
    "influence_curve": "output_influence_curve.json",
    "round_heat_matrix": "output_round_heat_matrix.json",
    "stage_summary": "output_stage_summary.json",
    "key_round_review": "output_key_round_review.json",
    "match_style": "output_match_style.json",
    "final_summary_analysis": "output_final_summary_analysis.json",
}

SIDE_LABELS = {
    "pro": "正方",
    "con": "反方",
}

FALLBACK_SIXDIM_RUBRIC = "\n".join(
    [
        "六维能力建构",
        "立论建构能力：是否清晰表明立场、界定核心概念与判准，并搭建切题且完整的论点结构。",
        "逻辑推演能力：是否形成前提到结论的完整推理链，保持概念一致，并正确使用因果/比较/条件推理且避免明显谬误。",
        "证据运用能力：是否提供充足且相关的证据，并把证据有效转化为论证，同时呈现来源与代表性可靠性。",
        "回应与反驳能力：是否准确复现并针对对方核心主张进行深度拆解，且对关键攻击给出完整闭环回应。",
        "攻防协同能力：是否在推进己方的同时压制对方，并在跨轮次中持续经营关键争点。",
        "总结升维能力：是否在总结阶段提炼决定性争点、整合全场攻防并建立清晰胜负框架，同时完成原则或机制层面的升维解释。",
    ]
)
try:
    TACTICAL_STEP_TIMEOUT_SEC = int(os.environ.get("TACTICAL_STEP_TIMEOUT_SEC", "900") or "900")
except ValueError:
    TACTICAL_STEP_TIMEOUT_SEC = 900


def _strip_text(value: Any) -> str:
    return str(value or "").strip()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_model_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = _read_json(path)
    return data if isinstance(data, dict) else {}


def _build_runtime_model_config(run_dir: Path, model_config: Any) -> Path:
    provided = model_config if isinstance(model_config, dict) else {}
    fallback = _load_model_config(TACTICAL_ANALYSIS_DIR / "model_config.json")

    payload = {
        "api_key": _strip_text(provided.get("apiKey")) or _strip_text(fallback.get("api_key")),
        "model": _strip_text(provided.get("modelName")) or _strip_text(fallback.get("model")) or "gpt-4.1-mini",
        "base_url": _strip_text(provided.get("baseUrl")) or _strip_text(fallback.get("base_url")),
    }
    if not payload["api_key"]:
        raise ValueError("战术分析缺少 API Key，请先在前端模型配置中填写，或补充 tactical_analysis/model_config.json。")

    output_path = run_dir / "model_config.runtime.json"
    _write_json(output_path, {key: value for key, value in payload.items() if value})
    return output_path


def _extract_sixdim_rubric_from_prompt(prompt_text: str) -> str:
    lines: list[str] = []
    capture = False
    for raw_line in prompt_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("1. 维度固定为") or line.startswith("2. 六维定义"):
            capture = True
        if line.startswith("输出格式"):
            break
        if capture:
            lines.append(line)
    return "\n".join(lines).strip()


def _write_minimal_docx(path: Path, text: str) -> None:
    paragraphs = [line.strip() for line in text.splitlines() if line.strip()]
    if not paragraphs:
        paragraphs = [line for line in FALLBACK_SIXDIM_RUBRIC.splitlines() if line.strip()]

    body = "".join(
        f'<w:p><w:r><w:t xml:space="preserve">{escape(paragraph)}</w:t></w:r></w:p>'
        for paragraph in paragraphs
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body>"
        "</w:document>"
    )

    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", document_xml)


def _ensure_sixdim_rubric_docx(run_dir: Path) -> Path:
    prompt_path = TACTICAL_ANALYSIS_DIR / "prompts" / "sixdim_radar_prompt.txt"
    prompt_text = prompt_path.read_text(encoding="utf-8-sig") if prompt_path.exists() else ""
    rubric_text = _extract_sixdim_rubric_from_prompt(prompt_text) or prompt_text.strip() or FALLBACK_SIXDIM_RUBRIC

    output_path = run_dir / "sixdim_rubric.runtime.docx"
    _write_minimal_docx(output_path, rubric_text)
    return output_path


def _run_script(step_name: str, script_name: str, args: list[str], run_dir: Path) -> None:
    script_path = (TACTICAL_ANALYSIS_DIR / script_name).resolve()
    if not script_path.exists():
        raise FileNotFoundError(f"未找到战术分析脚本: {script_path}")

    command = [sys.executable, str(script_path), *args]
    try:
        completed = subprocess.run(
            command,
            cwd=str(TACTICAL_ANALYSIS_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TACTICAL_STEP_TIMEOUT_SEC,
        )
    except subprocess.TimeoutExpired as exc:
        log_lines = [
            f"Command: {subprocess.list2cmdline(command)}",
            f"Timeout: {TACTICAL_STEP_TIMEOUT_SEC}s",
            "",
            "STDOUT:",
            (exc.stdout or "").strip() if isinstance(exc.stdout, str) else "",
            "",
            "STDERR:",
            (exc.stderr or "").strip() if isinstance(exc.stderr, str) else "",
        ]
        (run_dir / f"{step_name}.log").write_text("\n".join(log_lines), encoding="utf-8")
        raise RuntimeError(f"战术分析步骤 {step_name} 执行超过 {TACTICAL_STEP_TIMEOUT_SEC // 60} 分钟，已停止等待。") from exc

    log_lines = [
        f"Command: {subprocess.list2cmdline(command)}",
        f"Return code: {completed.returncode}",
        "",
        "STDOUT:",
        completed.stdout.strip(),
        "",
        "STDERR:",
        completed.stderr.strip(),
    ]
    (run_dir / f"{step_name}.log").write_text("\n".join(log_lines), encoding="utf-8")

    if completed.returncode != 0:
        error_text = _strip_text(completed.stderr) or _strip_text(completed.stdout) or "未知错误"
        raise RuntimeError(f"战术分析步骤 {step_name} 执行失败：{error_text[:500]}")


def load_tactical_analysis_results(output_dir: Path, *, focus_side: str | None = None) -> dict[str, Any]:
    analysis_results: dict[str, Any] = {}
    artifacts: dict[str, str] = {}

    for key, filename in OUTPUT_FILENAMES.items():
        file_path = (output_dir / filename).resolve()
        artifacts[key] = str(file_path)
        analysis_results[key] = _read_json(file_path) if file_path.exists() else {}

    resolved_focus_side = (
        _strip_text(focus_side)
        or _strip_text(
            analysis_results.get("final_summary_analysis", {})
            .get("final_summary_analysis", {})
            .get("focus_side")
        )
        or "con"
    )

    return {
        "meta": {
            "module_dir": str(TACTICAL_ANALYSIS_DIR.resolve()),
            "output_dir": str(output_dir.resolve()),
            "focus_side": resolved_focus_side,
            "artifacts": artifacts,
        },
        "analysis_results": analysis_results,
    }


def run_tactical_analysis_suite(
    *,
    run_dir: Path,
    input_path: Path,
    focus_side: str,
    model_config: Any,
) -> dict[str, Any]:
    if focus_side not in {"pro", "con"}:
        raise ValueError(f"Unsupported tactical focus side: {focus_side!r}")

    run_dir.mkdir(parents=True, exist_ok=True)
    model_config_path = _build_runtime_model_config(run_dir, model_config)
    rubric_path = _ensure_sixdim_rubric_docx(run_dir)
    resolved_input_path = input_path.resolve()

    outputs = {key: (run_dir / filename).resolve() for key, filename in OUTPUT_FILENAMES.items()}

    steps: list[tuple[str, str, list[str]]] = [
        (
            "clash_points",
            "run_clashpoint_extract.py",
            [
                "--input",
                str(resolved_input_path),
                "--output",
                str(outputs["clash_points"]),
                "--config",
                str(model_config_path.resolve()),
            ],
        ),
        (
            "strategy_analysis",
            "run_strategy_identify.py",
            [
                "--input",
                str(resolved_input_path),
                "--output",
                str(outputs["strategy_analysis"]),
                "--config",
                str(model_config_path.resolve()),
            ],
        ),
        (
            "sixdim_radar",
            "run_sixdim_radar.py",
            [
                "--input",
                str(resolved_input_path),
                "--rubric",
                str(rubric_path.resolve()),
                "--output",
                str(outputs["sixdim_radar"]),
                "--config",
                str(model_config_path.resolve()),
            ],
        ),
        (
            "influence_curve",
            "run_influence_curve.py",
            [
                "--input",
                str(resolved_input_path),
                "--output",
                str(outputs["influence_curve"]),
                "--config",
                str(model_config_path.resolve()),
            ],
        ),
        (
            "round_heat_matrix",
            "run_round_heat_matrix.py",
            [
                "--input",
                str(resolved_input_path),
                "--clash-claim",
                str(outputs["clash_points"]),
                "--output",
                str(outputs["round_heat_matrix"]),
                "--config",
                str(model_config_path.resolve()),
            ],
        ),
        (
            "stage_summary",
            "run_stage_summary.py",
            [
                "--input",
                str(resolved_input_path),
                "--clash-claim",
                str(outputs["clash_points"]),
                "--strategy",
                str(outputs["strategy_analysis"]),
                "--influence",
                str(outputs["influence_curve"]),
                "--heat",
                str(outputs["round_heat_matrix"]),
                "--output",
                str(outputs["stage_summary"]),
                "--config",
                str(model_config_path.resolve()),
            ],
        ),
        (
            "key_round_review",
            "run_key_round_review.py",
            [
                "--input",
                str(resolved_input_path),
                "--heat",
                str(outputs["round_heat_matrix"]),
                "--influence",
                str(outputs["influence_curve"]),
                "--output",
                str(outputs["key_round_review"]),
                "--config",
                str(model_config_path.resolve()),
            ],
        ),
        (
            "match_style",
            "run_match_style.py",
            [
                "--input",
                str(resolved_input_path),
                "--strategy",
                str(outputs["strategy_analysis"]),
                "--stage-summary",
                str(outputs["stage_summary"]),
                "--output",
                str(outputs["match_style"]),
                "--config",
                str(model_config_path.resolve()),
            ],
        ),
        (
            "final_summary_analysis",
            "run_final_summary.py",
            [
                "--input",
                str(resolved_input_path),
                "--focus-side",
                focus_side,
                "--clash-claim",
                str(outputs["clash_points"]),
                "--strategy",
                str(outputs["strategy_analysis"]),
                "--sixdim",
                str(outputs["sixdim_radar"]),
                "--influence",
                str(outputs["influence_curve"]),
                "--heat",
                str(outputs["round_heat_matrix"]),
                "--stage-summary",
                str(outputs["stage_summary"]),
                "--key-round",
                str(outputs["key_round_review"]),
                "--match-style",
                str(outputs["match_style"]),
                "--output",
                str(outputs["final_summary_analysis"]),
                "--config",
                str(model_config_path.resolve()),
            ],
        ),
    ]

    for step_name, script_name, args in steps:
        _run_script(step_name, script_name, args, run_dir)

    results = load_tactical_analysis_results(run_dir, focus_side=focus_side)
    results["meta"]["input_file"] = str(resolved_input_path)
    results["meta"]["model_config_file"] = str(model_config_path.resolve())
    results["meta"]["sixdim_rubric_file"] = str(rubric_path.resolve())
    _write_json(run_dir / "analysis_results.index.json", results)
    return results


def _side_label(side: Any) -> str:
    return SIDE_LABELS.get(_strip_text(side).lower(), "当前方")


def format_tactical_analysis_markdown(results: dict[str, Any], *, topic: str = "") -> str:
    analysis_results = results.get("analysis_results", {}) if isinstance(results, dict) else {}
    match_style = analysis_results.get("match_style", {}).get("match_style", {})
    final_summary = analysis_results.get("final_summary_analysis", {}).get("final_summary_analysis", {})
    stage_summaries = analysis_results.get("stage_summary", {}).get("stage_summaries", {})
    key_rounds = analysis_results.get("key_round_review", {}).get("key_round_reviews", [])

    lines: list[str] = []
    if topic:
        lines.extend([topic, ""])

    style_name = _strip_text(match_style.get("style_name"))
    style_description = _strip_text(match_style.get("style_description"))
    full_summary = _strip_text(final_summary.get("full_summary"))
    focus_side = _strip_text(final_summary.get("focus_side"))
    improvement = final_summary.get("improvement_advice", {}) if isinstance(final_summary.get("improvement_advice"), dict) else {}

    if style_name or style_description:
        lines.append("[比赛风格]")
        if style_name:
            lines.append(style_name)
        if style_description:
            lines.append(style_description)
        lines.append("")

    if full_summary:
        lines.extend(["[综合结论]", full_summary, ""])

    if focus_side or improvement:
        lines.append(f"[聚焦改进] {_side_label(focus_side)}")
        if _strip_text(improvement.get("strategy_usage")):
            lines.extend(["1. 策略使用", _strip_text(improvement.get("strategy_usage")), ""])
        if _strip_text(improvement.get("argument_design")):
            lines.extend(["2. 论证设计", _strip_text(improvement.get("argument_design")), ""])
        if _strip_text(improvement.get("argument_expression")):
            lines.extend(["3. 表达优化", _strip_text(improvement.get("argument_expression")), ""])

    stage_items = [
        ("opening", "开篇立论"),
        ("free_debate", "自由辩论"),
        ("closing", "总结陈词"),
    ]
    if any(_strip_text(stage_summaries.get(key)) for key, _ in stage_items):
        lines.append("[阶段复盘]")
        for key, label in stage_items:
            summary_text = _strip_text(stage_summaries.get(key))
            if not summary_text:
                continue
            lines.append(f"- {label}")
            lines.append(summary_text)
            lines.append("")

    if isinstance(key_rounds, list) and key_rounds:
        lines.append("[关键回合]")
        for index, item in enumerate(key_rounds, start=1):
            if not isinstance(item, dict):
                continue
            lines.append(
                f"{index}. 第{_strip_text(item.get('round_id')) or '?'}轮"
                f"（{_strip_text(item.get('selection_reason')) or '关键回合'}）"
            )
            if _strip_text(item.get("pro_speech")):
                lines.append(f"正方：{_strip_text(item.get('pro_speech'))}")
            if _strip_text(item.get("con_speech")):
                lines.append(f"反方：{_strip_text(item.get('con_speech'))}")
            if _strip_text(item.get("round_analysis")):
                lines.append(f"分析：{_strip_text(item.get('round_analysis'))}")
            lines.append("")

    return "\n".join(lines).strip()
