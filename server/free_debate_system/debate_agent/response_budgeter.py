from .models import DebateState, SituationAnalysis, ResponseBudget, TurnActionDecision


class ResponseBudgeter:
    def allocate(
        self,
        state: DebateState,
        analysis: SituationAnalysis,
        action_decision: TurnActionDecision,
        constraints: dict,
    ) -> ResponseBudget:
        constraints = constraints or {}
        max_time = constraints.get("max_time_sec")

        mode = (analysis.recommended_response_mode or "STANDARD").upper()
        if max_time is not None:
            try:
                t = float(max_time)
            except (TypeError, ValueError):
                t = None
            if t is not None:
                if t <= 8:
                    mode = "SNAP"
                elif t <= 18:
                    mode = "SHORT"
                elif t <= 40:
                    mode = "STANDARD"
                else:
                    mode = "EXPANDED"

        if state.debate_format == "opening" and mode in {"SNAP", "SHORT"}:
            mode = "STANDARD"
        if state.debate_format == "closing" and mode == "SNAP":
            mode = "SHORT"

        budget = self._mode_to_budget(mode, action_decision.turn_action_mode)
        budget = self._apply_action_hints(budget, action_decision)
        return self._apply_constraints(budget, analysis, constraints)

    def _mode_to_budget(self, mode: str, turn_action_mode: str) -> ResponseBudget:
        if mode == "SNAP":
            return ResponseBudget(
                response_mode="SNAP",
                word_min=15,
                word_max=40,
                max_points=1,
                max_sentences=2,
                estimated_time_sec=8,
                allow_example=False,
                allow_definition=False,
                allow_new_attack_line=False,
                allow_history_recap=False,
                verbosity_penalty="HIGH",
                budget_reason="对方发言威胁较低或重复旧点，本轮以快速拆解和节奏控制为主。",
                turn_action_mode=turn_action_mode,
                advancement_slot=False,
                response_share_hint="FULL",
                advancement_share_hint="NONE",
            )

        if mode == "SHORT":
            return ResponseBudget(
                response_mode="SHORT",
                word_min=35,
                word_max=80,
                max_points=1,
                max_sentences=3,
                estimated_time_sec=15,
                allow_example=False,
                allow_definition=False,
                allow_new_attack_line=False,
                allow_history_recap=False,
                verbosity_penalty="HIGH",
                budget_reason="本轮需要明确回应，但不值得投入完整长篇。",
                turn_action_mode=turn_action_mode,
                advancement_slot=False,
                response_share_hint="FULL",
                advancement_share_hint="NONE",
            )

        if mode == "EXPANDED":
            return ResponseBudget(
                response_mode="EXPANDED",
                word_min=180,
                word_max=320,
                max_points=2,
                max_sentences=7,
                estimated_time_sec=60,
                allow_example=True,
                allow_definition=True,
                allow_new_attack_line=True,
                allow_history_recap=True,
                verbosity_penalty="LOW",
                budget_reason="本轮关键性高，允许更完整展开。",
                turn_action_mode=turn_action_mode,
                advancement_slot=False,
                response_share_hint="FULL",
                advancement_share_hint="NONE",
            )

        return ResponseBudget(
            response_mode="STANDARD",
            word_min=80,
            word_max=180,
            max_points=2,
            max_sentences=5,
            estimated_time_sec=30,
            allow_example=True,
            allow_definition=False,
            allow_new_attack_line=False,
            allow_history_recap=False,
            verbosity_penalty="MEDIUM",
            budget_reason="本轮触及主战场，需要完整但克制的反驳。",
            turn_action_mode=turn_action_mode,
            advancement_slot=False,
            response_share_hint="FULL",
            advancement_share_hint="NONE",
        )

    def _apply_action_hints(self, budget: ResponseBudget, action_decision: TurnActionDecision) -> ResponseBudget:
        mode = action_decision.turn_action_mode
        if mode == "RESPOND_ONLY":
            budget.advancement_slot = False
            budget.response_share_hint = "FULL"
            budget.advancement_share_hint = "NONE"
        elif mode == "RESPOND_THEN_ADVANCE":
            budget.advancement_slot = True
            budget.response_share_hint = "FULL"
            budget.advancement_share_hint = "LIGHT"
            budget.max_points = min(2, max(1, budget.max_points))
        elif mode == "ADVANCE_WITH_BRIEF_RESPONSE":
            budget.advancement_slot = True
            budget.response_share_hint = "BRIEF"
            budget.advancement_share_hint = "PRIMARY"
            budget.max_points = min(2, max(1, budget.max_points))
            budget.max_sentences = min(budget.max_sentences, 4)
        elif mode == "PURE_ADVANCE":
            budget.advancement_slot = True
            budget.response_share_hint = "MINIMAL"
            budget.advancement_share_hint = "PRIMARY"
            budget.max_sentences = min(budget.max_sentences, 4)
        return budget

    def _apply_constraints(
        self,
        budget: ResponseBudget,
        analysis: SituationAnalysis,
        constraints: dict,
    ) -> ResponseBudget:
        max_focus_points = constraints.get("max_focus_points")
        if isinstance(max_focus_points, int) and max_focus_points > 0:
            budget.max_points = min(budget.max_points, max_focus_points)

        recommended_points = analysis.recommended_max_points
        if isinstance(recommended_points, int) and recommended_points > 0:
            budget.max_points = min(budget.max_points, recommended_points)

        recommended_words = analysis.recommended_word_budget or {}
        rec_max = recommended_words.get("max")
        if isinstance(rec_max, int) and rec_max > 0:
            budget.word_max = min(budget.word_max, rec_max)

        rec_min = recommended_words.get("min")
        if isinstance(rec_min, int) and rec_min > 0:
            budget.word_min = min(budget.word_max, rec_min)

        if budget.response_mode in {"SNAP", "SHORT"}:
            budget.allow_example = False
            budget.allow_definition = False
            budget.allow_new_attack_line = False
            budget.allow_history_recap = False

        if self._is_truthy(constraints.get("endgame_full_time_response")):
            target_length = self._safe_int(constraints.get("target_length_chars"))
            max_time = self._safe_float(constraints.get("max_time_sec"))
            if target_length <= 0 and max_time is not None:
                target_length = int(max_time * 3.0)

            if target_length > 0:
                target_length = max(20, min(1200, target_length))
                if target_length >= 180:
                    budget.response_mode = "EXPANDED"
                budget.word_max = max(budget.word_max, target_length)
                budget.word_min = min(
                    budget.word_max,
                    max(budget.word_min, int(target_length * 0.72)),
                )
                budget.max_sentences = max(
                    budget.max_sentences,
                    max(4, min(18, round(target_length / 38))),
                )
                budget.max_points = max(
                    budget.max_points,
                    4 if target_length >= 520 else 3 if target_length >= 220 else 2,
                )
                if max_time is not None:
                    budget.estimated_time_sec = max(budget.estimated_time_sec, int(max_time))
                budget.allow_example = True
                budget.allow_definition = True
                budget.allow_new_attack_line = True
                budget.allow_history_recap = True
                budget.budget_reason = "对方自由辩时间已耗尽，本轮需用己方剩余时间完成终局收束。"

        return budget

    def _safe_int(self, value) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    def _safe_float(self, value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _is_truthy(self, value) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        return str(value).strip().lower() in {"1", "true", "yes", "on"}
