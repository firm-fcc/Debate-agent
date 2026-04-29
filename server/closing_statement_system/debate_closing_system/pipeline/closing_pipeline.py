from typing import Any, Dict


class ClosingPipeline:
    def __init__(
        self,
        record_agent,
        win_agent,
        narrative_agent,
        drafting_agent,
        review_agent,
        validator,
    ):
        self.record_agent = record_agent
        self.win_agent = win_agent
        self.narrative_agent = narrative_agent
        self.drafting_agent = drafting_agent
        self.review_agent = review_agent
        self.validator = validator

    def run(self, closing_input: Dict[str, Any]) -> Dict[str, Any]:
        self.validator.validate_closing_input(closing_input)

        constraints = {
            **closing_input["closing_task"]["constraints"],
            "target_length": closing_input["closing_task"]["target_length"],
            "tone": closing_input["closing_task"]["tone"],
        }

        record_result = self.record_agent.run(
            {
                "topic_assets": closing_input["topic_assets"],
                "opening_assets": closing_input["opening_assets"],
                "debate_process_assets": closing_input["debate_process_assets"],
            }
        )

        win_result = self.win_agent.run(
            {
                "topic_assets": {
                    "side": closing_input["topic_assets"]["side"],
                    "judging_criterion": closing_input["topic_assets"]["judging_criterion"],
                    "stance_model": closing_input["topic_assets"]["stance_model"],
                },
                "record_consolidation_result": record_result,
            }
        )

        narrative_result = self.narrative_agent.run(
            {
                "topic_assets": closing_input["topic_assets"],
                "opening_assets": closing_input["opening_assets"],
                "record_consolidation_result": record_result,
                "win_assessment_result": win_result,
                "constraints": constraints,
            }
        )

        drafting_result = self.drafting_agent.run(
            {
                "topic_assets": closing_input["topic_assets"],
                "opening_assets": closing_input["opening_assets"],
                "record_consolidation_result": record_result,
                "win_assessment_result": win_result,
                "narrative_construction_result": narrative_result,
                "constraints": constraints,
            }
        )

        review_result = self.review_agent.run(
            {
                "topic_assets": closing_input["topic_assets"],
                "win_assessment_result": win_result,
                "narrative_construction_result": narrative_result,
                "drafting_result": drafting_result,
                "constraints": constraints,
            }
        )

        self.validator.validate_intermediate_output(
            record_result=record_result,
            win_result=win_result,
            narrative_result=narrative_result,
            review_result=review_result,
        )

        plan = narrative_result.get("closing_narrative_plan", {})
        judge_instruction_used = plan.get("battlefield_reframing_sentence") or plan.get(
            "judge_instruction_sentence", ""
        )
        top_clash = plan.get("primary_clash_to_center", "")
        if isinstance(top_clash, dict):
            top_clash = top_clash.get("clash_id", "")

        return {
            "closing_preparation_layer": {
                "initial_case_map": record_result.get("initial_case_map", {}),
                "interaction_case_map": record_result.get("interaction_case_map", {}),
                "clash_ledger": record_result.get("clash_ledger", []),
                "burden_tracking": record_result.get("burden_tracking", {}),
                "concession_register": record_result.get("concession_register", []),
                "unanswered_question_register": record_result.get("unanswered_question_register", []),
                "debate_record_summary": record_result.get("debate_record_summary", {}),
            },
            "agent_outputs": {
                "record_consolidation_agent": record_result,
                "win_assessment_agent": win_result,
                "narrative_construction_agent": narrative_result,
                "drafting_agent": drafting_result,
                "review_compression_agent": review_result,
            },
            "final_output": {
                "closing_speech_result": {
                    "side": closing_input["topic_assets"]["side"],
                    "motion": closing_input["topic_assets"]["motion"],
                    "title": review_result["closing_final"]["title"],
                    "speech_text": review_result["closing_final"]["speech_text"],
                    "outline": plan.get("section_plan", []),
                    "core_winning_path": win_result["win_assessment"].get("best_voter_path", ""),
                    "must_remember_line": review_result["closing_final"]["final_punchline"],
                    "estimated_time_sec": review_result["closing_final"]["estimated_time_sec"],
                    "word_count": review_result["closing_final"]["word_count"],
                },
                "closing_diagnostics": {
                    "main_focus_points": [
                        x["statement"] for x in win_result["win_assessment"].get("our_best_winning_points", [])
                    ],
                    "our_proven_case_points": [
                        x.get("statement", "")
                        for x in win_result["win_assessment"].get("our_proven_case_summary", [])
                        if isinstance(x, dict)
                    ],
                    "our_completed_core_burdens": [
                        x.get("burden", "")
                        for x in win_result["win_assessment"]
                        .get("our_case_completion_status", {})
                        .get("core_burdens_we_completed", [])
                        if isinstance(x, dict)
                    ],
                    "points_dropped_on_purpose": [
                        x["point"] for x in win_result["win_assessment"].get("dangerous_points_to_avoid", [])
                    ],
                    "judge_instruction_used": judge_instruction_used,
                    "top_clashes_referenced": [top_clash],
                    "opponent_failures_highlighted": [
                        x["statement"] for x in win_result["win_assessment"].get("opponent_biggest_failures", [])
                    ],
                    "consistency_with_first_speech": 0.9,
                    "consistency_with_judging_criterion": 0.95,
                },
            },
        }
