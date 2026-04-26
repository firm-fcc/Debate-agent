from __future__ import annotations

import argparse
import importlib
import json
import sys
import types
import uuid
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if "integrated_debate_app" not in sys.modules:
    package = types.ModuleType("integrated_debate_app")
    package.__path__ = [str(PROJECT_ROOT / "integrated_debate_app")]
    sys.modules["integrated_debate_app"] = package

config_module = importlib.import_module("integrated_debate_app.config")
report_analysis_module = importlib.import_module("integrated_debate_app.report_analysis")

RUNTIME_DIR = config_module.RUNTIME_DIR
generate_report_debug = report_analysis_module.generate_report_debug


def _default_input_path() -> Path:
    candidates = [
        (PROJECT_ROOT.parent / "temp" / "input.json").resolve(),
        (PROJECT_ROOT / "temp" / "input.json").resolve(),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="直接使用样例 input.json 跑后端战术分析与报告生成，不经过整场对战流程。"
    )
    parser.add_argument(
        "--input",
        default=str(_default_input_path()),
        help="样例 input.json 路径。默认优先使用工作区 temp/input.json。",
    )
    parser.add_argument(
        "--side",
        choices=["proposition", "opposition"],
        default="proposition",
        help="报告中的用户持方。默认 proposition。",
    )
    parser.add_argument(
        "--topic",
        default="",
        help="可选报告标题；为空时自动使用 input 文件名。",
    )
    parser.add_argument(
        "--report-id",
        default="",
        help="可选运行 ID；为空时自动生成 tactical-sample-xxxxxxxx。",
    )
    return parser.parse_args()


def _build_summary(result: dict[str, Any]) -> dict[str, Any]:
    report = result.get("report") if isinstance(result, dict) else {}
    report = report if isinstance(report, dict) else {}
    artifacts = report.get("artifacts") if isinstance(report.get("artifacts"), dict) else {}

    output_dir = Path(str(artifacts.get("outputDir") or (RUNTIME_DIR / "tactical_analysis_runs" / result.get("reportId", "")))).resolve()
    report_file = output_dir / "report_analysis.json"

    return {
        "ok": bool(result.get("ok")),
        "reportId": result.get("reportId"),
        "status": result.get("status"),
        "topic": report.get("topic"),
        "userSide": report.get("userSide"),
        "inputFile": artifacts.get("inputFile") or artifacts.get("sampleInputFile"),
        "outputDir": str(output_dir),
        "reportFile": str(report_file),
        "debugMode": artifacts.get("debugMode"),
        "winner": ((report.get("winnerTag") or {}) if isinstance(report.get("winnerTag"), dict) else {}).get("text"),
        "stylePortrait": ((report.get("stylePortrait") or {}) if isinstance(report.get("stylePortrait"), dict) else {}).get("title"),
        "outputs": artifacts.get("artifacts") if isinstance(artifacts.get("artifacts"), dict) else {},
    }


def main() -> int:
    args = _parse_args()
    input_path = Path(args.input).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"找不到样例 input.json: {input_path}")

    report_id = args.report_id.strip() or f"tactical-sample-{uuid.uuid4().hex[:8]}"
    topic = args.topic.strip() or f"{input_path.stem} 战术分析临时测试"

    result = generate_report_debug(
        {
            "reportId": report_id,
            "topic": topic,
            "userSide": args.side,
            "inputPath": str(input_path),
            "forceRefresh": True,
        }
    )

    summary = _build_summary(result)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())