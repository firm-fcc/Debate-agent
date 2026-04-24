from typing import Any, Dict, List

from debate_closing_system.schemas.enums import SIDE


class ValidationError(ValueError):
    pass


class ClosingValidator:
    def validate_closing_input(self, closing_input: Dict[str, Any]) -> None:
        required_top = [
            "mode",
            "session_id",
            "closing_task",
            "topic_assets",
            "opening_assets",
            "debate_process_assets",
        ]
        for key in required_top:
            if key not in closing_input:
                raise ValidationError(f"Missing required top-level field: {key}")

        topic_assets = closing_input["topic_assets"]
        side = topic_assets.get("side")
        if side not in SIDE:
            raise ValidationError("topic_assets.side must be 'pro' or 'con'")

        target_length = closing_input["closing_task"].get("target_length")
        if not isinstance(target_length, int) or target_length <= 0:
            raise ValidationError("closing_task.target_length must be a positive integer")

        history = closing_input["debate_process_assets"].get("history")
        if not isinstance(history, list) or not history:
            raise ValidationError("debate_process_assets.history must be non-empty")

        selected_arguments = closing_input["opening_assets"].get("selected_arguments")
        if selected_arguments is None:
            raise ValidationError("opening_assets.selected_arguments must exist")

        if "judging_criterion" not in topic_assets:
            raise ValidationError("topic_assets.judging_criterion must exist")

    def validate_intermediate_output(
        self,
        record_result: Dict[str, Any],
        win_result: Dict[str, Any],
        narrative_result: Dict[str, Any],
        review_result: Dict[str, Any],
    ) -> None:
        clash_ledger = record_result.get("clash_ledger", [])
        if not isinstance(clash_ledger, list) or len(clash_ledger) < 1:
            raise ValidationError("clash_ledger must contain at least one clash")

        closing_priority = win_result.get("win_assessment", {}).get("closing_priority_order", [])
        if not closing_priority:
            raise ValidationError("win_assessment.closing_priority_order must be non-empty")
        proven_case = win_result.get("win_assessment", {}).get("our_proven_case_summary", [])
        if not isinstance(proven_case, list):
            raise ValidationError("win_assessment.our_proven_case_summary must be a list")
        case_completion = win_result.get("win_assessment", {}).get("our_case_completion_status", {})
        if not isinstance(case_completion, dict):
            raise ValidationError("win_assessment.our_case_completion_status must be an object")

        section_plan = narrative_result.get("closing_narrative_plan", {}).get("section_plan", [])
        if not isinstance(section_plan, list) or len(section_plan) < 3:
            raise ValidationError("closing_narrative_plan.section_plan must have at least 3 sections")

        plan = narrative_result.get("closing_narrative_plan", {})
        interpretive_frame = plan.get("core_interpretive_frame") or plan.get("adjudication_frame")
        if not isinstance(interpretive_frame, str) or not interpretive_frame.strip():
            raise ValidationError(
                "closing_narrative_plan.core_interpretive_frame (or legacy adjudication_frame) must be non-empty"
            )

        reframing_sentence = plan.get("battlefield_reframing_sentence") or plan.get(
            "judge_instruction_sentence"
        )
        if not isinstance(reframing_sentence, str) or not reframing_sentence.strip():
            raise ValidationError(
                "closing_narrative_plan.battlefield_reframing_sentence (or legacy judge_instruction_sentence) must be non-empty"
            )

        speech_text = review_result.get("closing_final", {}).get("speech_text", "")
        if not isinstance(speech_text, str) or not speech_text.strip():
            raise ValidationError("closing_final.speech_text must be non-empty")
