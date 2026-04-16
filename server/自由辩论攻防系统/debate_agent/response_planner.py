from dataclasses import asdict
from typing import List

from .llm_client import LLMClient
from .models import (
    DebateState,
    SituationAnalysis,
    StrategyDecision,
    StrategyCard,
    ResponsePlan,
    ResponseBudget,
    TurnActionDecision,
)
from .utils import load_text, render_template


class ResponsePlanner:
    def __init__(self, llm: LLMClient, system_prompt_path: str, user_prompt_path: str):
        self.llm = llm
        self.system_prompt = load_text(system_prompt_path)
        self.user_template = load_text(user_prompt_path)

    def plan(
        self,
        state: DebateState,
        analysis: SituationAnalysis,
        action_decision: TurnActionDecision,
        decision: StrategyDecision,
        selected_cards: List[StrategyCard],
        budget: ResponseBudget,
    ) -> ResponsePlan:
        payload = {
            "debate_state": asdict(state),
            "situation_analysis": asdict(analysis),
            "turn_action_decision": asdict(action_decision),
            "response_budget": asdict(budget),
            "strategy_decision": asdict(decision),
            "selected_strategy_cards": [asdict(c) for c in selected_cards],
        }
        user_prompt = render_template(self.user_template, payload)
        result = self.llm.generate_json(self.system_prompt, user_prompt)

        target_points = result.get("target_points", [])
        if isinstance(target_points, list):
            target_points = target_points[: max(1, budget.max_points)]

        return ResponsePlan(
            opening_move=result.get("opening_move", ""),
            direct_response=result.get("direct_response"),
            target_points=target_points,
            advancement_move=result.get("advancement_move"),
            burden_push=result.get("burden_push"),
            judge_frame_shift=result.get("judge_frame_shift"),
            rebuttal_structure=result.get("rebuttal_structure", []),
            closing_move=result.get("closing_move", ""),
            avoid=result.get("avoid", []),
        )
