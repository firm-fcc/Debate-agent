from dataclasses import asdict

from .llm_client import LLMClient
from .models import DebateState, SituationAnalysis, StrategyDecision, DebateResponse, ResponseBudget, TurnActionDecision
from .utils import load_text, render_template


class SelfChecker:
    def __init__(self, llm: LLMClient, system_prompt_path: str, user_prompt_path: str):
        self.llm = llm
        self.system_prompt = load_text(system_prompt_path)
        self.user_template = load_text(user_prompt_path)

    def check(
        self,
        state: DebateState,
        analysis: SituationAnalysis,
        action_decision: TurnActionDecision,
        budget: ResponseBudget,
        decision: StrategyDecision,
        response: DebateResponse,
    ) -> dict:
        text = (response.final_text or "").strip()
        word_count = len(text)
        sentence_count = self._count_sentences(text)
        estimated_points = self._estimate_points(text)

        within_word_budget = word_count <= budget.word_max
        within_sentence_budget = sentence_count <= budget.max_sentences
        within_point_budget = estimated_points <= budget.max_points

        problems = []
        over_explained = False

        if not within_word_budget:
            problems.append("超出字数预算")
            over_explained = True
        if not within_sentence_budget:
            problems.append("超出句数预算")
            over_explained = True
        if not within_point_budget:
            problems.append("可能展开了超出预算的多个点")
            over_explained = True

        mode_report = self._check_action_mode(action_decision, text, sentence_count)
        problems.extend(mode_report["problems"])
        over_explained = over_explained or mode_report["over_explained"]

        if analysis.threat_level == "LOW" and word_count > int(budget.word_max * 0.9):
            problems.append("对低威胁输入使用了高成本回应")
            over_explained = True

        llm_report = self._run_llm_check(state, analysis, action_decision, budget, decision, response)

        redundancy_level = "LOW" if not over_explained else "MEDIUM"
        new_information_density = "HIGH" if within_word_budget else "MEDIUM"
        if over_explained and not within_word_budget:
            new_information_density = "LOW"

        efficiency_score = 0.92
        if over_explained:
            efficiency_score -= 0.22
        if not within_point_budget:
            efficiency_score -= 0.12
        if mode_report["mode_followed"] is False:
            efficiency_score -= 0.12
        efficiency_score = max(0.0, min(1.0, round(efficiency_score, 2)))

        report = {
            "directly_answered_opponent": llm_report.get("directly_answered_opponent", True),
            "strategy_alignment": llm_report.get("strategy_alignment", "MEDIUM"),
            "within_word_budget": within_word_budget,
            "within_sentence_budget": within_sentence_budget,
            "within_point_budget": within_point_budget,
            "estimated_word_count": word_count,
            "estimated_sentence_count": sentence_count,
            "estimated_speaking_time_sec": max(1, int(word_count / 3.5)),
            "redundancy_level": redundancy_level,
            "new_information_density": new_information_density,
            "over_explained": over_explained,
            "efficiency_score": efficiency_score,
            "turn_action_mode_followed": mode_report["mode_followed"],
            "response_obligation_satisfied": mode_report["response_obligation_satisfied"],
            "advancement_move_present": mode_report["advancement_move_present"],
            "advancement_relevance": llm_report.get("advancement_relevance", "MEDIUM"),
            "initiative_execution_quality": llm_report.get("initiative_execution_quality", "MEDIUM"),
            "agenda_shift_success_likelihood": llm_report.get("agenda_shift_success_likelihood", "MEDIUM"),
            "problems": problems,
            "suggested_fix": "按 turn_action_mode 重排结构：先完成最低回应义务，再聚焦单一推进动作。" if problems else "",
        }

        report.update(
            {
                "responded_to_core_claim": report["directly_answered_opponent"],
                "primary_strategy_executed": llm_report.get("primary_strategy_executed", True),
                "secondary_strategy_executed": llm_report.get("secondary_strategy_executed", False),
                "focus_ok": llm_report.get("focus_ok", True),
                "off_topic": llm_report.get("off_topic", False),
                "repetitive": llm_report.get("repetitive", over_explained),
                "overall_score": efficiency_score,
                "revision_suggestions": llm_report.get("revision_suggestions", problems),
            }
        )
        return report

    def _check_action_mode(self, action_decision: TurnActionDecision, text: str, sentence_count: int) -> dict:
        mode = action_decision.turn_action_mode
        problems = []
        lower_text = text.replace("\n", "")
        has_transition = any(x in lower_text for x in ["进一步", "更关键的是", "回到主战场", "我方要推进"])
        has_unanswered_push = any(x in lower_text for x in ["你还没有回答", "请正面回答", "请证明"])
        has_min_response_signal = any(x in lower_text for x in ["先回应一点", "你这点不成立", "这一步不成立"])

        mode_followed = True
        response_obligation_satisfied = True
        advancement_move_present = has_transition or has_unanswered_push
        over_explained = False

        if mode == "RESPOND_ONLY" and advancement_move_present:
            mode_followed = False
            problems.append("RESPOND_ONLY 模式下出现了额外推进动作")
        elif mode == "RESPOND_THEN_ADVANCE" and not advancement_move_present:
            mode_followed = False
            problems.append("RESPOND_THEN_ADVANCE 缺少明确推进动作")
        elif mode == "ADVANCE_WITH_BRIEF_RESPONSE" and sentence_count > 4:
            mode_followed = False
            problems.append("ADVANCE_WITH_BRIEF_RESPONSE 模式下回应占比偏高")
            over_explained = True
        elif mode == "PURE_ADVANCE" and sentence_count > 4 and not advancement_move_present:
            mode_followed = False
            problems.append("PURE_ADVANCE 未形成有效推进，反而回到长回应")

        obligation = action_decision.response_obligation
        if obligation == "FULL" and sentence_count < 2:
            response_obligation_satisfied = False
            problems.append("FULL 回应义务可能未满足")
        if obligation == "BRIEF" and sentence_count > 4:
            response_obligation_satisfied = False
            problems.append("BRIEF 回应义务下回应偏长")
        if obligation == "MINIMAL" and sentence_count > 5 and not has_min_response_signal:
            response_obligation_satisfied = False
            problems.append("MINIMAL 回应义务下仍消耗过多篇幅")
            over_explained = True

        return {
            "mode_followed": mode_followed,
            "response_obligation_satisfied": response_obligation_satisfied,
            "advancement_move_present": advancement_move_present,
            "problems": problems,
            "over_explained": over_explained,
        }

    def _run_llm_check(
        self,
        state: DebateState,
        analysis: SituationAnalysis,
        action_decision: TurnActionDecision,
        budget: ResponseBudget,
        decision: StrategyDecision,
        response: DebateResponse,
    ) -> dict:
        payload = {
            "debate_state": asdict(state),
            "situation_analysis": asdict(analysis),
            "turn_action_decision": asdict(action_decision),
            "response_budget": asdict(budget),
            "strategy_decision": asdict(decision),
            "generated_response": response.final_text,
        }
        user_prompt = render_template(self.user_template, payload)
        try:
            return self.llm.generate_json(self.system_prompt, user_prompt)
        except Exception:
            return {}

    def _count_sentences(self, text: str) -> int:
        total = sum(text.count(p) for p in ["。", "！", "？", "!", "?", "."])
        return total or 1

    def _estimate_points(self, text: str) -> int:
        markers = ["第一", "第二", "第三", "首先", "其次", "再者"]
        points = sum(1 for marker in markers if marker in text)
        return max(1, min(3, points if points else 1))
