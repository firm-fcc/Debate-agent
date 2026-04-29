from dataclasses import asdict
import re

from .llm_client import LLMClient
from .models import (
    DebateState,
    SituationAnalysis,
    StrategyDecision,
    DebateResponse,
    ResponseBudget,
    TurnActionDecision,
    StrategyCard,
    ResponsePlan,
)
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
        selected_cards: list[StrategyCard],
        plan: ResponsePlan,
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

        formulaic_score = self._formulaic_language_score(text)
        if formulaic_score > 0.55:
            problems.append("????????????????")

        direct_answer_ok = self._check_must_answer_coverage(action_decision.must_answer_items, text)
        if action_decision.direct_answer_required and not direct_answer_ok:
            problems.append("未正面回应对方明确追问")

        advancement_substance_ok = self._check_advancement_substance(state, action_decision, analysis, text)
        if not advancement_substance_ok:
            problems.append("推进动作缺少实质新增论点/判准推进")
        evidence_needed = self._cards_need_evidence(selected_cards)
        evidence_coverage_ok = self._check_evidence_coverage(text, plan.evidence_to_use) if evidence_needed else True
        if evidence_needed and not evidence_coverage_ok:
            problems.append("本轮策略需要论据支撑，但输出未有效使用论据")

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
        if action_decision.direct_answer_required and not direct_answer_ok:
            efficiency_score -= 0.16
        if not advancement_substance_ok:
            efficiency_score -= 0.12
        if evidence_needed and not evidence_coverage_ok:
            efficiency_score -= 0.14
        if formulaic_score > 0.55:
            efficiency_score -= 0.10
        efficiency_score = max(0.0, min(1.0, round(efficiency_score, 2)))

        advancement_relevance = llm_report.get("advancement_relevance", "MEDIUM")
        if not advancement_substance_ok:
            advancement_relevance = "LOW"

        report = {
            "directly_answered_opponent": llm_report.get("directly_answered_opponent", True) and direct_answer_ok,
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
            "advancement_relevance": advancement_relevance,
            "initiative_execution_quality": llm_report.get("initiative_execution_quality", "MEDIUM"),
            "agenda_shift_success_likelihood": llm_report.get("agenda_shift_success_likelihood", "MEDIUM"),
            "problems": problems,
            "suggested_fix": "先正面回答对方明确追问，再推进单一新增主张。" if problems else "",
            "must_answer_items": action_decision.must_answer_items,
            "must_answer_covered": direct_answer_ok,
            "advancement_substance_ok": advancement_substance_ok,
            "formulaic_language_score": round(formulaic_score, 2),
            "evidence_needed": evidence_needed,
            "evidence_coverage_ok": evidence_coverage_ok,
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

    def _formulaic_language_score(self, text: str) -> float:
        if not text:
            return 0.0
        markers = [
            "??????",
            "??????",
            "?????",
            "?????",
            "?????????",
            "??????",
        ]
        hit = sum(1 for m in markers if m in text)
        repeat_penalty = 0.0
        # same sentence repetition penalty
        clauses = [c.strip() for c in re.split(r"[???!?]", text) if c.strip()]
        if len(clauses) >= 2 and len(set(clauses)) <= max(1, len(clauses) - 1):
            repeat_penalty = 0.2
        return min(1.0, hit / 5 + repeat_penalty)

    def _check_must_answer_coverage(self, must_answer_items: list[str], text: str) -> bool:
        if not must_answer_items:
            return True
        t = text or ""
        # Soft keyword overlap to prevent complete evasion.
        for item in must_answer_items:
            keywords = [w for w in re.findall(r"[\u4e00-\u9fa5]{2,}|[A-Za-z]{3,}", item) if len(w) >= 2]
            if not keywords:
                continue
            if any(k in t for k in keywords[:3]):
                return True
        return False

    def _check_advancement_substance(
        self,
        state: DebateState,
        action_decision: TurnActionDecision,
        analysis: SituationAnalysis,
        text: str,
    ) -> bool:
        mode = action_decision.turn_action_mode
        if mode not in {"RESPOND_THEN_ADVANCE", "ADVANCE_WITH_BRIEF_RESPONSE", "PURE_ADVANCE"}:
            return True
        t = text or ""
        if any(
            p in t
            for p in [
                "结案计分",
                "按未完成举证处理",
                "该链环成立",
                "连续两轮未回答",
            ]
        ):
            return False

        has_question = "？" in t or "?" in t
        step = state.active_argument_chain_step if isinstance(state.active_argument_chain_step, dict) else {}
        step_text = str(step.get("text", "")).strip()
        step_keywords = [w for w in re.findall(r"[\u4e00-\u9fa5]{2,}|[A-Za-z]{3,}", step_text) if len(w) >= 2]
        has_step_hit = bool(step_keywords) and any(k in t for k in step_keywords[:3])

        candidates = [
            action_decision.advancement_goal,
            analysis.self_best_advancement_point,
            "裁判",
            "标准",
            "主战场",
            "进一步",
        ]
        has_candidate_hit = any(c and str(c)[:4] in t for c in candidates)
        return has_question and (has_step_hit or has_candidate_hit)

    def _cards_need_evidence(self, selected_cards: list[StrategyCard]) -> bool:
        for c in selected_cards:
            req = c.evidence_requirement if isinstance(c.evidence_requirement, dict) else {}
            if str(req.get("need_empirical_support", "none")).lower() in {"required", "preferred"}:
                return True
            if bool(req.get("need_source_check")) or bool(req.get("need_counterexample")):
                return True
        return False

    def _check_evidence_coverage(self, text: str, evidence_to_use: list[dict]) -> bool:
        if not evidence_to_use:
            return False
        t = text or ""
        for ev in evidence_to_use:
            if not isinstance(ev, dict):
                continue
            for field in ["title", "source_title", "core_statement", "summary"]:
                raw = str(ev.get(field, "")).strip()
                kws = [x for x in re.findall(r"[\u4e00-\u9fa5]{2,}|[A-Za-z]{3,}", raw) if len(x) >= 2]
                if any(k in t for k in kws[:3]):
                    return True
        return False
