from dataclasses import asdict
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
        }
        user_prompt = render_template(self.user_template, payload)
        text = self.llm.generate_text(self.system_prompt, user_prompt).strip()

        if self._needs_compress(text, budget):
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
        return self._count_words(text) > budget.word_max or self._count_sentences(text) > budget.max_sentences

    def _count_words(self, text: str) -> int:
        return len((text or "").strip())

    def _count_sentences(self, text: str) -> int:
        total = sum((text or "").count(p) for p in ["。", "！", "？", "!", "?", "."])
        return total or 1
