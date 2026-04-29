import os
import time
from pathlib import Path
from typing import Any, Dict

from debate_agent.agent import DebateAgent
from debate_agent.argument_pool_builder import prepare_argument_pool
from debate_agent.evidence_retriever import EvidenceRetriever
from debate_agent.interactive_session_runner import is_interactive_turn_payload, run_interactive_turn
from debate_agent.llm_client import LLMClient
from debate_agent.models import DebateTurnInput
from debate_agent.response_budgeter import ResponseBudgeter
from debate_agent.response_generator import ResponseGenerator
from debate_agent.response_planner import ResponsePlanner
from debate_agent.self_checker import SelfChecker
from debate_agent.situation_analyzer import SituationAnalyzer
from debate_agent.state_builder import DebateStateBuilder
from debate_agent.strategy_selector import StrategySelector
from debate_agent.turn_action_decider import TurnActionDecider
from debate_agent.utils import read_json, write_json
from debate_agent.volcengine_client import VolcengineOpenAIClient


BASE_DIR = Path(__file__).resolve().parent
PROMPTS_DIR = BASE_DIR / "prompts"
STRATEGY_CARDS = BASE_DIR / "strategies" / "strategy_cards.json"
ARGUMENT_DB = BASE_DIR / "argument.json"


class MockLLM(LLMClient):
    def __init__(self):
        self._usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "request_count": 0,
        }

    def get_usage_metrics(self) -> dict:
        return dict(self._usage)

    def reset_usage_metrics(self) -> None:
        self._usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "request_count": 0,
        }

    def _tick(self) -> None:
        self._usage["request_count"] += 1

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        self._tick()
        if "提取结构化状态" in user_prompt:
            return '{"self_main_claims":[],"opponent_main_claims":[],"resolved_issues":[],"unresolved_issues":[],"judge_criteria":[],"self_vulnerabilities":[],"opponent_vulnerabilities":[],"repeated_points":[],"missed_attacks":[],"recent_strategies":[]}'

        if "局势分析器" in system_prompt:
            return '{"state_summary":"当前争论聚焦效率与学习质量关系","task_type":"OFFENSE","opponent_core_claim":"效率提升可转化为高阶思考","claim_type":"CAUSAL_ARGUMENT","main_clash_point":"效率是否稳定转化学习效果","opponent_vulnerability":"缺少中间因果链","self_priority":"攻击因果跳跃并拉回教育目标","threat_level":"MEDIUM","novelty_level":"LOW","urgency_level":"MEDIUM","response_necessity":"MEDIUM","recommended_response_mode":"SHORT","recommended_max_points":1,"recommended_word_budget":{"min":40,"max":80},"response_obligation":"BRIEF","initiative_opportunity":"HIGH","initiative_risk":"LOW","self_best_advancement_point":"学习质量优先于完成速度","opponent_unanswered_burden":"请证明节省时间会稳定转化为高阶思考","framing_opportunity":"MAIN_CLASH","judge_priority_opportunity":"HIGH"}'

        if "策略选择器" in system_prompt:
            return '{"candidate_strategies":[{"name":"ATTACK_CAUSAL_CHAIN","score":0.9,"reason":"对方因果链缺失"},{"name":"SHIFT_JUDGE_STANDARD","score":0.82,"reason":"可把裁判标准拉回学习质量"}],"selected_primary_strategy":"ATTACK_CAUSAL_CHAIN","selected_secondary_strategy":"LOCK_BURDEN_OF_PROOF","selected_advancement_strategy":"SHIFT_JUDGE_STANDARD","selected_secondary_advancement_strategy":"FORCE_UNANSWERED_QUESTION","selection_reason":"先短回应因果漏洞，再推进裁判标准与举证责任","execution_focus":["短回应对方核心因果主张","推进学习质量优先的裁判标准","压出对方未回答的举证责任"],"avoid":["重复历史背景"]}'

        if "回应规划器" in system_prompt:
            return '{"opening_move":"你这个因果链最关键的一步还没有被证明。","direct_response":"效率提升不等于必然发生高阶思考。","target_points":["效率与质量之间缺中间机制"],"advancement_move":"把判断标准拉回学习质量与独立能力提升，而不是完成速度。","burden_push":"请你直接证明为什么节省时间会稳定转化为高阶思考。","judge_frame_shift":"评判应优先看能力成长，而非短期效率。","rebuttal_structure":["短回应","推进标准","压举证责任"],"closing_move":"在这个标准下，你的结论还站不住。","avoid":["长篇复述对方观点"]}'

        if "回应压缩器" in system_prompt:
            return "你没有证明效率提升会稳定转化为高阶思考。判断应回到学习质量与能力成长，请你正面回答这个关键举证责任。"

        if "质量检查器" in system_prompt:
            return '{"directly_answered_opponent":true,"strategy_alignment":"HIGH","primary_strategy_executed":true,"secondary_strategy_executed":true,"focus_ok":true,"off_topic":false,"repetitive":false,"advancement_relevance":"HIGH","initiative_execution_quality":"HIGH","agenda_shift_success_likelihood":"MEDIUM","revision_suggestions":[]}'

        if "发言生成器" in system_prompt:
            return "你这轮最大的缺口是没证明效率提升会稳定转化为高阶思考。我们把判断标准拉回学习质量与独立能力成长，请你正面回答这个关键举证责任。"

        return ""


def _read_bool_env(name: str, default: bool) -> bool:
    raw = str(os.environ.get(name, "1" if default else "0")).strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _read_float_env(name: str, default: float) -> float:
    raw = os.environ.get(name, "")
    if raw is None or str(raw).strip() == "":
        return float(default)
    try:
        return float(raw)
    except (TypeError, ValueError):
        return float(default)


def _read_int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "")
    if raw is None or str(raw).strip() == "":
        return int(default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(default)


def build_agent(llm: LLMClient) -> DebateAgent:
    state_builder = DebateStateBuilder(
        llm,
        str(PROMPTS_DIR / "state_builder_system.txt"),
        str(PROMPTS_DIR / "state_builder_user_template.txt"),
    )
    analyzer = SituationAnalyzer(
        llm,
        str(PROMPTS_DIR / "situation_analyzer_system.txt"),
        str(PROMPTS_DIR / "situation_analyzer_user_template.txt"),
    )
    action_decider = TurnActionDecider()
    budgeter = ResponseBudgeter()
    selector = StrategySelector(
        llm,
        str(PROMPTS_DIR / "strategy_selector_system.txt"),
        str(PROMPTS_DIR / "strategy_selector_user_template.txt"),
        str(STRATEGY_CARDS),
    )
    planner = ResponsePlanner(
        llm,
        str(PROMPTS_DIR / "response_planner_system.txt"),
        str(PROMPTS_DIR / "response_planner_user_template.txt"),
    )
    enable_secondary_compression = _read_bool_env("ENABLE_SECONDARY_COMPRESSION", True)
    compression_word_overflow_ratio = _read_float_env("COMPRESSION_WORD_OVERFLOW_RATIO", 1.8)
    compression_sentence_overflow = _read_int_env("COMPRESSION_SENTENCE_OVERFLOW", 6)
    generator = ResponseGenerator(
        llm,
        str(PROMPTS_DIR / "response_generator_system.txt"),
        str(PROMPTS_DIR / "response_generator_user_template.txt"),
        str(PROMPTS_DIR / "compression_system.txt"),
        str(PROMPTS_DIR / "compression_user_template.txt"),
        enable_secondary_compression=enable_secondary_compression,
        compression_word_overflow_ratio=compression_word_overflow_ratio,
        compression_sentence_overflow=compression_sentence_overflow,
    )
    checker = SelfChecker(
        llm,
        str(PROMPTS_DIR / "self_checker_system.txt"),
        str(PROMPTS_DIR / "self_checker_user_template.txt"),
    )
    evidence_retriever = EvidenceRetriever(str(ARGUMENT_DB))
    return DebateAgent(
        state_builder,
        analyzer,
        action_decider,
        budgeter,
        selector,
        planner,
        generator,
        checker,
        evidence_retriever=evidence_retriever,
    )


def _compact_strategies(diag: dict) -> list:
    d = diag.get("decision", {})
    values = [
        d.get("selected_primary_strategy", ""),
        d.get("selected_secondary_strategy", ""),
        d.get("selected_advancement_strategy", ""),
        d.get("selected_secondary_advancement_strategy", ""),
    ]
    return [s for s in values if s]


def _safe_usage_metrics(llm: LLMClient) -> dict:
    if hasattr(llm, "get_usage_metrics"):
        try:
            usage = getattr(llm, "get_usage_metrics")()
            if isinstance(usage, dict):
                return {
                    "prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
                    "completion_tokens": int(usage.get("completion_tokens", 0) or 0),
                    "total_tokens": int(usage.get("total_tokens", 0) or 0),
                    "request_count": int(usage.get("request_count", 0) or 0),
                }
        except Exception:
            pass
    return {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "request_count": 0,
    }


def _build_llm(payload: Dict[str, Any], local_config_path: Path) -> tuple[LLMClient, str, str]:
    if os.environ.get("USE_MOCK") == "1":
        return MockLLM(), "MOCK", "MockLLM"

    local_cfg = read_json(str(local_config_path)) if local_config_path.exists() else {}
    api_key = os.environ.get("ARK_API_KEY", local_cfg.get("ARK_API_KEY", "")).strip()
    base_url = os.environ.get("ARK_BASE_URL", local_cfg.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")).strip()
    model = os.environ.get("ARK_MODEL", local_cfg.get("ARK_MODEL", "doubao-seed-2-0-lite-260215")).strip()
    temperature = float(os.environ.get("ARK_TEMPERATURE", local_cfg.get("ARK_TEMPERATURE", payload.get("temperature", 0.7))))
    top_p = float(os.environ.get("ARK_TOP_P", local_cfg.get("ARK_TOP_P", payload.get("top_p", 1.0))))
    max_tokens_env = os.environ.get("ARK_MAX_TOKENS", local_cfg.get("ARK_MAX_TOKENS", ""))
    max_tokens = int(max_tokens_env) if max_tokens_env else payload.get("max_tokens")
    timeout_env = os.environ.get("ARK_TIMEOUT", local_cfg.get("ARK_TIMEOUT", ""))
    timeout = float(timeout_env) if timeout_env else None

    if not api_key or not base_url or not model:
        raise RuntimeError("Missing ARK_API_KEY / ARK_BASE_URL / ARK_MODEL.")

    llm = VolcengineOpenAIClient(
        api_key=api_key,
        base_url=base_url,
        model=model,
        temperature=temperature,
        top_p=top_p,
        max_tokens=max_tokens,
        timeout=timeout,
    )
    return llm, "REAL", model


def _run_one_turn_with_file_payload(
    agent: DebateAgent,
    llm: LLMClient,
    payload: Dict[str, Any],
    diag_mode: bool,
    output_path: Path,
    log_path: Path,
) -> float:
    tone = payload.get("tone", "firm")

    if is_interactive_turn_payload(payload):
        output_payload, diagnostics_payload, elapsed_sec, session_file = run_interactive_turn(
            base_dir=BASE_DIR,
            agent=agent,
            llm=llm,
            payload=payload,
            diag_mode=diag_mode,
            safe_usage_metrics_fn=_safe_usage_metrics,
            compact_strategies_fn=_compact_strategies,
        )
        write_json(str(output_path), output_payload)
        if diag_mode:
            write_json(str(log_path), diagnostics_payload)
        print(f"Session state updated: {session_file}")
        return elapsed_sec

    prepare_argument_pool(
        base_dir=BASE_DIR,
        topic=str(payload.get("topic", "")).strip(),
        side=str(payload.get("side", "")).strip(),
        opening_case=payload.get("opening_case") if isinstance(payload.get("opening_case"), dict) else None,
    )

    turn_input = DebateTurnInput(**payload)
    start = time.perf_counter()

    if diag_mode:
        diagnostics = agent.run_with_diagnostics(turn_input, tone=tone)
        elapsed_sec = round(time.perf_counter() - start, 3)
        usage = _safe_usage_metrics(llm)
        diagnostics["run_metrics"] = {"elapsed_sec": elapsed_sec, "token_usage": usage}
        write_json(str(log_path), diagnostics)
        write_json(
            str(output_path),
            {
                "final_text": diagnostics.get("response", ""),
                "strategy_used": _compact_strategies(diagnostics),
                "turn_action_decision": diagnostics.get("turn_action_decision", {}),
                "self_check_report": diagnostics.get("self_check", {}),
                "run_metrics": diagnostics.get("run_metrics", {}),
            },
        )
        return elapsed_sec

    response = agent.run(turn_input, tone=tone)
    elapsed_sec = round(time.perf_counter() - start, 3)
    usage = _safe_usage_metrics(llm)
    write_json(
        str(output_path),
        {
            "final_text": response.final_text,
            "strategy_used": [s for s in response.strategy_used if s],
            "turn_action_decision": response.turn_action_decision or {},
            "self_check_report": response.self_check_report,
            "run_metrics": {"elapsed_sec": elapsed_sec, "token_usage": usage},
        },
    )
    return elapsed_sec


def _run_interactive_cli_loop(
    agent: DebateAgent,
    llm: LLMClient,
    payload: Dict[str, Any],
    diag_mode: bool,
    output_path: Path,
    log_path: Path,
) -> float:
    session_id = str(payload.get("session_id", "")).strip()
    if not session_id:
        raise ValueError("interactive cli requires session_id in input file")

    print("Interactive mode started. Type opponent utterance each turn; type /exit to finish.")

    elapsed_total = 0.0
    first_utt = str(payload.get("opponent_utterance", "")).strip()
    pending = first_utt

    while True:
        if pending:
            opponent_utterance = pending
            pending = ""
        else:
            opponent_utterance = input("Opponent> ").strip()

        if not opponent_utterance:
            continue
        if opponent_utterance.lower() in {"/exit", "exit", "quit", "/quit"}:
            break

        # Keep the entire original payload so full opening_case schema can be copied in directly.
        turn_payload = dict(payload)
        turn_payload.update(
            {
                "session_id": session_id,
                "opponent_utterance": opponent_utterance,
                "topic": payload.get("topic"),
                "side": payload.get("side"),
                "debate_format": payload.get("debate_format"),
                "history": payload.get("history"),
                "self_last_utterance": payload.get("self_last_utterance"),
                "constraints": payload.get("constraints"),
                "target_length": payload.get("target_length"),
                "tone": payload.get("tone"),
                "opening_case": payload.get("opening_case"),
            }
        )
        output_payload, diagnostics_payload, elapsed_sec, session_file = run_interactive_turn(
            base_dir=BASE_DIR,
            agent=agent,
            llm=llm,
            payload=turn_payload,
            diag_mode=diag_mode,
            safe_usage_metrics_fn=_safe_usage_metrics,
            compact_strategies_fn=_compact_strategies,
        )
        elapsed_total += elapsed_sec

        write_json(str(output_path), output_payload)
        if diag_mode:
            write_json(str(log_path), diagnostics_payload)

        print(f"Round {output_payload.get('round_index')}")
        print(f"Agent> {output_payload.get('self_response', '')}")
        print(f"Session state updated: {session_file}")

    return round(elapsed_total, 3)


def main():
    input_file = os.environ.get("INPUT_FILE", "sample_input.json")
    input_path = BASE_DIR / input_file
    output_path = BASE_DIR / "sample_output.json"
    log_path = BASE_DIR / "sample_diagnostics.json"
    local_config_path = BASE_DIR / "config.local.json"

    payload = read_json(str(input_path))
    diag_mode = os.environ.get("DIAG") == "1"
    interactive_cli_mode = os.environ.get("INTERACTIVE_CHAT") == "1"

    if is_interactive_turn_payload(payload):
        output_path = BASE_DIR / "sample_turn_output.json"
        log_path = BASE_DIR / "sample_turn_diagnostics.json"

    llm, run_mode, run_model = _build_llm(payload, local_config_path)

    if hasattr(llm, "reset_usage_metrics"):
        try:
            getattr(llm, "reset_usage_metrics")()
        except Exception:
            pass

    agent = build_agent(llm)
    print(f"运行模式：{run_mode} | 模型：{run_model}")

    if interactive_cli_mode:
        elapsed_sec = _run_interactive_cli_loop(agent, llm, payload, diag_mode, output_path, log_path)
    else:
        elapsed_sec = _run_one_turn_with_file_payload(agent, llm, payload, diag_mode, output_path, log_path)

    generated = [str(output_path)]
    if diag_mode:
        generated.append(str(log_path))

    usage = _safe_usage_metrics(llm)
    print(
        "运行监控："
        f"耗时={elapsed_sec:.3f}s | prompt_tokens={usage['prompt_tokens']} | "
        f"completion_tokens={usage['completion_tokens']} | total_tokens={usage['total_tokens']} | "
        f"requests={usage['request_count']}"
    )
    print("运行完成：已生成文件 -> " + " , ".join(generated))


if __name__ == "__main__":
    main()
