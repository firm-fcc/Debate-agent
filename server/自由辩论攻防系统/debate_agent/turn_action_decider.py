from .models import DebateState, SituationAnalysis, TurnActionDecision


class TurnActionDecider:
    def decide(
        self,
        state: DebateState,
        analysis: SituationAnalysis,
        constraints: dict | None = None,
    ) -> TurnActionDecision:
        _ = state
        _ = constraints or {}
        response_obligation = (analysis.response_obligation or "BRIEF").upper()
        initiative_opportunity = (analysis.initiative_opportunity or "MEDIUM").upper()

        if response_obligation == "FULL" and initiative_opportunity == "LOW":
            return TurnActionDecision(
                turn_action_mode="RESPOND_ONLY",
                initiative_level="LOW",
                should_introduce_new_pressure=False,
                advancement_type=None,
                advancement_goal=None,
                response_obligation="FULL",
                rationale="对方本轮攻击必须优先完整回应，当前不适合主动推进。",
            )

        if response_obligation == "FULL" and initiative_opportunity in {"MEDIUM", "HIGH"}:
            advancement_type = self._choose_advancement_type(analysis)
            return TurnActionDecision(
                turn_action_mode="RESPOND_THEN_ADVANCE",
                initiative_level="MEDIUM",
                should_introduce_new_pressure=advancement_type is not None,
                advancement_type=advancement_type,
                advancement_goal=self._build_advancement_goal(analysis, advancement_type),
                response_obligation="FULL",
                rationale="本轮需先回应，但仍存在可利用的推进窗口。",
            )

        if response_obligation == "BRIEF" and initiative_opportunity == "HIGH":
            advancement_type = self._choose_advancement_type(analysis)
            return TurnActionDecision(
                turn_action_mode="ADVANCE_WITH_BRIEF_RESPONSE",
                initiative_level="HIGH",
                should_introduce_new_pressure=advancement_type is not None,
                advancement_type=advancement_type,
                advancement_goal=self._build_advancement_goal(analysis, advancement_type),
                response_obligation="BRIEF",
                rationale="对方本轮只需简短处理，更适合把主体资源用于主动推进。",
            )

        if response_obligation == "MINIMAL" and initiative_opportunity == "HIGH":
            advancement_type = self._choose_advancement_type(analysis)
            return TurnActionDecision(
                turn_action_mode="PURE_ADVANCE",
                initiative_level="HIGH",
                should_introduce_new_pressure=advancement_type is not None,
                advancement_type=advancement_type,
                advancement_goal=self._build_advancement_goal(analysis, advancement_type),
                response_obligation="MINIMAL",
                rationale="对方本轮没有形成实质回应压力，可直接主动设置议程。",
            )

        advancement_type = self._choose_advancement_type(analysis)
        return TurnActionDecision(
            turn_action_mode="RESPOND_THEN_ADVANCE",
            initiative_level="MEDIUM",
            should_introduce_new_pressure=advancement_type is not None,
            advancement_type=advancement_type,
            advancement_goal=self._build_advancement_goal(analysis, advancement_type),
            response_obligation=response_obligation,
            rationale="本轮适合兼顾回应与推进。",
        )

    def _choose_advancement_type(self, analysis: SituationAnalysis) -> str | None:
        if analysis.opponent_unanswered_burden:
            return "FORCE_UNANSWERED_QUESTION"
        if analysis.framing_opportunity == "MAIN_CLASH":
            return "REFOCUS_TO_STRONGEST_CLASH"
        if analysis.judge_priority_opportunity == "HIGH":
            return "SHIFT_TO_JUDGE_PRIORITY"
        if analysis.self_best_advancement_point:
            return "ADVANCE_CORE_CLAIM"
        return None

    def _build_advancement_goal(self, analysis: SituationAnalysis, advancement_type: str | None) -> str | None:
        if advancement_type == "FORCE_UNANSWERED_QUESTION":
            return analysis.opponent_unanswered_burden
        if advancement_type == "REFOCUS_TO_STRONGEST_CLASH":
            return analysis.main_clash_point
        if advancement_type == "SHIFT_TO_JUDGE_PRIORITY":
            return "将裁判判断重心拉回更高优先级标准"
        if advancement_type == "ADVANCE_CORE_CLAIM":
            return analysis.self_best_advancement_point
        return None
