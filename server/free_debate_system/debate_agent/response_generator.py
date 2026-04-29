from dataclasses import asdict
import re
from typing import List, Optional

from .llm_client import LLMClient
from .models import (
    DebateState,
    SituationAnalysis,
    StrategyDecision,
    ResponsePlan,
    StrategyCard,
    DebateResponse,
    ResponseBudget,
    TurnActionDecision,
)
from .utils import load_text, render_template


class ResponseGenerator:
    def __init__(
        self,
        llm: LLMClient,
        system_prompt_path: str,
        user_prompt_path: str,
        compressor_system_prompt_path: Optional[str] = None,
        compressor_user_prompt_path: Optional[str] = None,
        enable_secondary_compression: bool = False,
        compression_word_overflow_ratio: float = 1.25,
        compression_sentence_overflow: int = 2,
    ):
        self.llm = llm
        self.system_prompt = load_text(system_prompt_path)
        self.user_template = load_text(user_prompt_path)
        self.compressor_system_prompt = (
            load_text(compressor_system_prompt_path) if compressor_system_prompt_path else None
        )
        self.compressor_user_template = (
            load_text(compressor_user_prompt_path) if compressor_user_prompt_path else None
        )
        self.enable_secondary_compression = bool(enable_secondary_compression)
        self.compression_word_overflow_ratio = max(1.0, float(compression_word_overflow_ratio or 1.0))
        self.compression_sentence_overflow = max(0, int(compression_sentence_overflow or 0))

    def generate(
        self,
        state: DebateState,
        analysis: SituationAnalysis,
        action_decision: TurnActionDecision,
        decision: StrategyDecision,
        plan: ResponsePlan,
        selected_cards: List[StrategyCard],
        budget: ResponseBudget,
        tone: str,
        revision_hint: str = "",
    ) -> DebateResponse:
        payload = {
            "debate_state": asdict(state),
            "situation_analysis": asdict(analysis),
            "turn_action_decision": asdict(action_decision),
            "response_budget": asdict(budget),
            "strategy_decision": asdict(decision),
            "response_plan": asdict(plan),
            "selected_strategy_cards": [asdict(c) for c in selected_cards],
            "tone": tone,
            "revision_hint": revision_hint,
        }
        user_prompt = render_template(self.user_template, payload)
        text = self.llm.generate_text(self.system_prompt, user_prompt).strip()

        text = self._enforce_structure(text, state, plan, analysis, action_decision)
        text = self._humanize_text(text)

        if self.enable_secondary_compression and self._needs_compress(text, budget):
            compressed = self._compress(
                opponent_utterance=state.opponent_utterance,
                draft_response=text,
                word_max=budget.word_max,
            )
            if compressed:
                text = compressed

        strategies = [
            decision.selected_primary_strategy,
            decision.selected_secondary_strategy,
            decision.selected_advancement_strategy,
            decision.selected_secondary_advancement_strategy,
        ]
        strategies = [s for s in strategies if s]
        return DebateResponse(final_text=text.strip(), strategy_used=strategies)

    def _compress(self, opponent_utterance: str, draft_response: str, word_max: int) -> str:
        if not self.compressor_system_prompt or not self.compressor_user_template:
            return ""

        payload = {
            "opponent_utterance": opponent_utterance,
            "draft_response": draft_response,
            "word_max": word_max,
        }
        user_prompt = render_template(self.compressor_user_template, payload)
        return self.llm.generate_text(self.compressor_system_prompt, user_prompt).strip()

    def _needs_compress(self, text: str, budget: ResponseBudget) -> bool:
        word_limit = max(1, int(budget.word_max * self.compression_word_overflow_ratio))
        sentence_limit = max(1, int(budget.max_sentences) + self.compression_sentence_overflow)
        return self._count_words(text) > word_limit or self._count_sentences(text) > sentence_limit

    def _count_words(self, text: str) -> int:
        return len((text or "").strip())

    def _count_sentences(self, text: str) -> int:
        total = sum((text or "").count(p) for p in ["。", "！", "？", "!", "?", "."])
        return total or 1

    def _humanize_text(self, text: str) -> str:
        out = (text or "").strip()
        if not out:
            return out

        banned_phrases = [
            "你违反辩论基本规则",
            "根据辩论基本规则",
            "你违反辩论规则",
            "根据辩论规则",
            "按辩论规则",
            "结案计分",
            "按未完成举证处理",
            "该链环成立",
            "连续两轮未回答",
        ]
        for phrase in banned_phrases:
            out = out.replace(phrase, "")

        while "  " in out:
            out = out.replace("  ", " ")
        while "。。" in out:
            out = out.replace("。。", "。")
        while "??" in out:
            out = out.replace("??", "?")
        return out.strip()

    def _enforce_structure(
        self,
        text: str,
        state: DebateState,
        plan: ResponsePlan,
        analysis: SituationAnalysis,
        action_decision: TurnActionDecision,
    ) -> str:
        out = (text or "").strip()
        if not out:
            out = plan.direct_response or plan.opening_move or ""

        if action_decision.direct_answer_required and action_decision.turn_action_mode != "PURE_ADVANCE":
            direct = (plan.direct_response or "").strip()
            if not direct and action_decision.must_answer_items:
                direct = f"先直接回答你的问题：{action_decision.must_answer_items[0]}。我方结论仍然成立。"
            if direct and direct[:8] not in out[: max(20, len(direct))]:
                out = f"{direct}{'' if direct.endswith('。') else '。'}{out}"

        need_adv = action_decision.turn_action_mode in {"RESPOND_THEN_ADVANCE", "ADVANCE_WITH_BRIEF_RESPONSE", "PURE_ADVANCE"}
        if need_adv:
            adv_candidates = [
                x
                for x in [
                    plan.advancement_assertion,
                    plan.advancement_move,
                    plan.judge_frame_shift,
                    analysis.self_best_advancement_point,
                ]
                if x
            ]
            if adv_candidates and not any(str(c)[:8] in out for c in adv_candidates):
                add = str(adv_candidates[0]).strip()
                out = f"{out}{'' if out.endswith('。') else '。'}更关键的是，{add}{'' if add.endswith('。') else '。'}"
            if not self._has_question(out):
                soft_q = self._build_soft_question(state, plan, analysis)
                if soft_q:
                    out = f"{out}{'' if out.endswith('。') else '。'}{soft_q}"

        if self._needs_evidence(plan) and not self._has_evidence_trace(out, plan.evidence_to_use):
            line = (plan.evidence_line or "").strip()
            if not line and plan.evidence_to_use:
                line = self._build_evidence_line(plan.evidence_to_use[0])
            if line:
                out = f"{out}{'' if out.endswith('。') else '。'}{line}{'' if line.endswith('。') else '。'}"

        return out.strip()

    def _has_question(self, text: str) -> bool:
        return "？" in (text or "") or "?" in (text or "")

    def _build_soft_question(self, state: DebateState, plan: ResponsePlan, analysis: SituationAnalysis) -> str:
        step = state.active_argument_chain_step if isinstance(state.active_argument_chain_step, dict) else {}
        step_text = str(step.get("text", "")).strip()
        if step_text:
            seed = step_text[:18]
            return f"你这一步“{seed}”到底怎么成立？"
        if plan.burden_push:
            return "你到现在也没有正面回答这个关键点，对吧？"
        if analysis.self_best_advancement_point:
            return "这个点你准备怎么正面接？"
        return "这个关键问题你能正面回答吗？"

    def _needs_evidence(self, plan: ResponsePlan) -> bool:
        return bool(plan.evidence_to_use)

    def _has_evidence_trace(self, text: str, evidence_to_use: List[dict]) -> bool:
        t = text or ""
        for ev in evidence_to_use or []:
            if not isinstance(ev, dict):
                continue
            for field in ["title", "source_title", "core_statement", "summary"]:
                raw = str(ev.get(field, "")).strip()
                kws = re.findall(r"[\u4e00-\u9fa5]{2,}|[A-Za-z]{3,}", raw)
                if any(k in t for k in kws[:3]):
                    return True
        return False

    def _build_evidence_line(self, ev: dict) -> str:
        if not isinstance(ev, dict):
            return ""
        statement = str(ev.get("core_statement", "")).strip() or str(ev.get("summary", "")).strip()
        source = str(ev.get("source_title", "")).strip()
        year = ev.get("source_year")
        if statement and source and year:
            return f"相关研究也支持这一点：{statement}（{source}，{year}）"
        if statement and source:
            return f"相关研究也支持这一点：{statement}（{source}）"
        if statement:
            return f"有研究材料支持这一点：{statement}"
        title = str(ev.get("title", "")).strip()
        return f"至少从现有材料看，{title}也在支持这个方向。"
