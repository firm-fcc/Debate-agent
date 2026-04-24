from .models import DebateState, SituationAnalysis, TurnActionDecision


class TurnActionDecider:
    def decide(
        self,
        state: DebateState,
        analysis: SituationAnalysis,
        constraints: dict | None = None,
    ) -> TurnActionDecision:
        constraints = constraints or {}
        response_obligation = (analysis.response_obligation or "BRIEF").upper()
        initiative_opportunity = (analysis.initiative_opportunity or "MEDIUM").upper()
        threat_level = (analysis.threat_level or "MEDIUM").upper()

        must_answer_items = list(analysis.must_answer_items or [])
        direct_answer_required = bool(must_answer_items)
        answer_debt_level = (analysis.answer_debt_level or "LOW").upper()

        # Hard guard: if there is unresolved explicit question debt, never go pure advance.
        if direct_answer_required and response_obligation == "MINIMAL":
            response_obligation = "BRIEF"

        if not self._allow_proactive_push(
            response_obligation=response_obligation,
            threat_level=threat_level,
            direct_answer_required=direct_answer_required,
            answer_debt_level=answer_debt_level,
            initiative_opportunity=initiative_opportunity,
        ):
            fallback_obligation = "FULL" if (direct_answer_required or response_obligation == "FULL") else "BRIEF"
            return TurnActionDecision(
                turn_action_mode="RESPOND_ONLY",
                initiative_level="LOW",
                should_introduce_new_pressure=False,
                advancement_type=None,
                advancement_goal=None,
                response_obligation=fallback_obligation,
                rationale="当前对方威胁或回应义务偏高，本轮先稳住回应，不强行推进。",
                direct_answer_required=direct_answer_required,
                must_answer_items=must_answer_items,
            )

        if direct_answer_required and answer_debt_level == "HIGH":
            if initiative_opportunity == "LOW":
                return TurnActionDecision(
                    turn_action_mode="RESPOND_ONLY",
                    initiative_level="LOW",
                    should_introduce_new_pressure=False,
                    advancement_type=None,
                    advancement_goal=None,
                    response_obligation="FULL",
                    rationale="对方明确追问未被回答，需先完成正面回应义务。",
                    direct_answer_required=True,
                    must_answer_items=must_answer_items,
                )
            advancement_type = self._choose_advancement_type(state, analysis)
            return TurnActionDecision(
                turn_action_mode="RESPOND_THEN_ADVANCE",
                initiative_level="MEDIUM",
                should_introduce_new_pressure=advancement_type is not None,
                advancement_type=advancement_type,
                advancement_goal=self._build_advancement_goal(analysis, advancement_type),
                response_obligation="FULL",
                rationale="先答清对方关键追问，再做单一推进。",
                direct_answer_required=True,
                must_answer_items=must_answer_items,
            )

        if response_obligation == "FULL" and initiative_opportunity == "LOW":
            return TurnActionDecision(
                turn_action_mode="RESPOND_ONLY",
                initiative_level="LOW",
                should_introduce_new_pressure=False,
                advancement_type=None,
                advancement_goal=None,
                response_obligation="FULL",
                rationale="对方本轮攻击必须优先完整回应，当前不适合主动推进。",
                direct_answer_required=direct_answer_required,
                must_answer_items=must_answer_items,
            )

        if response_obligation == "FULL" and initiative_opportunity in {"MEDIUM", "HIGH"}:
            advancement_type = self._choose_advancement_type(state, analysis)
            return TurnActionDecision(
                turn_action_mode="RESPOND_THEN_ADVANCE",
                initiative_level="MEDIUM",
                should_introduce_new_pressure=advancement_type is not None,
                advancement_type=advancement_type,
                advancement_goal=self._build_advancement_goal(analysis, advancement_type),
                response_obligation="FULL",
                rationale="本轮需先回应，但仍存在可利用的推进窗口。",
                direct_answer_required=direct_answer_required,
                must_answer_items=must_answer_items,
            )

        if response_obligation == "BRIEF" and initiative_opportunity == "HIGH":
            advancement_type = self._choose_advancement_type(state, analysis)
            return TurnActionDecision(
                turn_action_mode="ADVANCE_WITH_BRIEF_RESPONSE",
                initiative_level="HIGH",
                should_introduce_new_pressure=advancement_type is not None,
                advancement_type=advancement_type,
                advancement_goal=self._build_advancement_goal(analysis, advancement_type),
                response_obligation="BRIEF",
                rationale="对方本轮只需简短处理，更适合把主体资源用于主动推进。",
                direct_answer_required=direct_answer_required,
                must_answer_items=must_answer_items,
            )

        if response_obligation == "MINIMAL" and initiative_opportunity == "HIGH":
            advancement_type = self._choose_advancement_type(state, analysis)
            return TurnActionDecision(
                turn_action_mode="PURE_ADVANCE",
                initiative_level="HIGH",
                should_introduce_new_pressure=advancement_type is not None,
                advancement_type=advancement_type,
                advancement_goal=self._build_advancement_goal(analysis, advancement_type),
                response_obligation="MINIMAL",
                rationale="对方本轮没有形成实质回应压力，可直接主动设置议程。",
                direct_answer_required=direct_answer_required,
                must_answer_items=must_answer_items,
            )

        advancement_type = self._choose_advancement_type(state, analysis)
        return TurnActionDecision(
            turn_action_mode="RESPOND_THEN_ADVANCE",
            initiative_level="MEDIUM",
            should_introduce_new_pressure=advancement_type is not None,
            advancement_type=advancement_type,
            advancement_goal=self._build_advancement_goal(analysis, advancement_type),
            response_obligation=response_obligation,
            rationale="本轮适合兼顾回应与推进。",
            direct_answer_required=direct_answer_required,
            must_answer_items=must_answer_items,
        )

    def _choose_advancement_type(self, state: DebateState, analysis: SituationAnalysis) -> str | None:
        recent = {str(x).strip() for x in (state.recent_strategies or []) if str(x).strip()}

        candidates = []
        if analysis.opponent_unanswered_burden:
            candidates.append("FORCE_UNANSWERED_QUESTION")
        step = state.active_argument_chain_step if isinstance(state.active_argument_chain_step, dict) else {}
        if str(step.get("text", "")).strip():
            candidates.append("PROVE_CHAIN_STEP")
        if analysis.framing_opportunity == "MAIN_CLASH":
            candidates.append("REFOCUS_TO_STRONGEST_CLASH")
        if analysis.judge_priority_opportunity == "HIGH":
            candidates.append("SHIFT_TO_JUDGE_PRIORITY")
        if analysis.self_best_advancement_point:
            candidates.append("ADVANCE_CORE_CLAIM")

        for c in candidates:
            if c not in recent:
                return c
        return candidates[0] if candidates else None

    def _build_advancement_goal(self, analysis: SituationAnalysis, advancement_type: str | None) -> str | None:
        if advancement_type == "PROVE_CHAIN_STEP":
            return "沿当前论证链条给出本环证明，并抛出可核验追问"
        if advancement_type == "FORCE_UNANSWERED_QUESTION":
            return analysis.opponent_unanswered_burden
        if advancement_type == "REFOCUS_TO_STRONGEST_CLASH":
            return analysis.main_clash_point
        if advancement_type == "SHIFT_TO_JUDGE_PRIORITY":
            return "将裁判判断重心拉回更高优先级标准"
        if advancement_type == "ADVANCE_CORE_CLAIM":
            return analysis.self_best_advancement_point
        return None

    def _allow_proactive_push(
        self,
        response_obligation: str,
        threat_level: str,
        direct_answer_required: bool,
        answer_debt_level: str,
        initiative_opportunity: str,
    ) -> bool:
        if initiative_opportunity == "LOW":
            return False
        if threat_level == "HIGH":
            return False
        if response_obligation == "FULL" and threat_level != "LOW":
            return False
        if direct_answer_required and answer_debt_level == "HIGH":
            return False
        return True
