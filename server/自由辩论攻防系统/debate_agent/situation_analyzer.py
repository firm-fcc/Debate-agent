from dataclasses import asdict

from .llm_client import LLMClient
from .models import DebateState, SituationAnalysis
from .utils import load_text, render_template


class SituationAnalyzer:
    def __init__(self, llm: LLMClient, system_prompt_path: str, user_prompt_path: str):
        self.llm = llm
        self.system_prompt = load_text(system_prompt_path)
        self.user_template = load_text(user_prompt_path)

    def analyze(self, state: DebateState) -> SituationAnalysis:
        payload = {"debate_state": asdict(state)}
        user_prompt = render_template(self.user_template, payload)
        result = self.llm.generate_json(self.system_prompt, user_prompt)

        recommended_word_budget = result.get("recommended_word_budget", {}) or {}
        word_min = self._safe_int(recommended_word_budget.get("min"), 30)
        word_max = self._safe_int(recommended_word_budget.get("max"), 80)
        if word_max < word_min:
            word_min, word_max = word_max, word_min

        return SituationAnalysis(
            state_summary=result.get("state_summary", ""),
            task_type=result.get("task_type", ""),
            opponent_core_claim=result.get("opponent_core_claim", ""),
            claim_type=result.get("claim_type", ""),
            main_clash_point=result.get("main_clash_point", ""),
            opponent_vulnerability=result.get("opponent_vulnerability", ""),
            self_priority=result.get("self_priority", ""),
            threat_level=result.get("threat_level", "MEDIUM"),
            novelty_level=result.get("novelty_level", "MEDIUM"),
            urgency_level=result.get("urgency_level", "MEDIUM"),
            response_necessity=result.get("response_necessity", "MEDIUM"),
            recommended_response_mode=result.get("recommended_response_mode", "STANDARD"),
            recommended_max_points=self._safe_int(result.get("recommended_max_points"), 1),
            recommended_word_budget={"min": word_min, "max": word_max},
            response_obligation=result.get("response_obligation", "BRIEF"),
            initiative_opportunity=result.get("initiative_opportunity", "MEDIUM"),
            initiative_risk=result.get("initiative_risk", "MEDIUM"),
            self_best_advancement_point=result.get("self_best_advancement_point", ""),
            opponent_unanswered_burden=result.get("opponent_unanswered_burden", ""),
            framing_opportunity=result.get("framing_opportunity", "NONE"),
            judge_priority_opportunity=result.get("judge_priority_opportunity", "MEDIUM"),
        )

    def _safe_int(self, value, default: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
