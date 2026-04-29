from dataclasses import asdict
from typing import List, Optional

from .llm_client import LLMClient
from .models import (
    DebateState,
    SituationAnalysis,
    StrategyCard,
    StrategyDecision,
    ResponseBudget,
    TurnActionDecision,
)
from .strategy_group_router import StrategyGroupRouter
from .strategy_retriever import StrategyRetriever
from .strategy_groups import ADVANCEMENT_PRESSURE, normalize_strategy_name
from .utils import load_text, render_template


class StrategySelector:
    def __init__(self, llm: LLMClient, system_prompt_path: str, user_prompt_path: str, cards_path: str):
        self.llm = llm
        self.system_prompt = load_text(system_prompt_path)
        self.user_template = load_text(user_prompt_path)
        self.cards_path = cards_path
        self.group_router = StrategyGroupRouter()
        self.retriever = StrategyRetriever(cards_path)

    def _load_cards(self) -> List[StrategyCard]:
        return self.retriever.load_cards()

    def select(
        self,
        state: DebateState,
        analysis: SituationAnalysis,
        action_decision: TurnActionDecision,
        budget: ResponseBudget,
    ) -> StrategyDecision:
        routing = self.group_router.route(state, analysis, action_decision)
        summary_cards, detailed_cards = self.retriever.retrieve(
            state,
            analysis,
            action_decision,
            budget,
            routing,
        )

        payload = {
            "debate_state": asdict(state),
            "situation_analysis": asdict(analysis),
            "turn_action_decision": asdict(action_decision),
            "response_budget": asdict(budget),
            "candidate_groups": [asdict(g) for g in routing.candidate_groups],
            "strategy_card_summaries": [asdict(c) for c in summary_cards],
            "available_strategies": [asdict(c) for c in detailed_cards],
        }
        user_prompt = render_template(self.user_template, payload)
        result = self.llm.generate_json(self.system_prompt, user_prompt)

        decision = StrategyDecision(
            candidate_strategies=result.get("candidate_strategies", []),
            selected_primary_strategy=self._normalize_pick(result.get("selected_primary_strategy") or result.get("primary_response_strategy")),
            selected_secondary_strategy=self._normalize_pick(result.get("selected_secondary_strategy") or result.get("secondary_response_strategy")),
            selected_advancement_strategy=self._normalize_pick(result.get("selected_advancement_strategy") or result.get("primary_advancement_strategy")),
            selected_secondary_advancement_strategy=self._normalize_pick(
                result.get("selected_secondary_advancement_strategy") or result.get("secondary_advancement_strategy")
            ),
            selection_reason=result.get("selection_reason", ""),
            execution_focus=result.get("execution_focus", []),
            avoid=result.get("avoid", []),
            candidate_groups=[asdict(g) for g in routing.candidate_groups],
            strategy_summary_pool=[asdict(c) for c in summary_cards],
        )
        return self._post_process(state, decision, detailed_cards, action_decision)

    def _normalize_pick(self, strategy_name: Optional[str]) -> Optional[str]:
        normalized = normalize_strategy_name(strategy_name)
        return normalized if normalized else None

    def _post_process(
        self,
        state: DebateState,
        decision: StrategyDecision,
        detailed_cards: List[StrategyCard],
        action_decision: TurnActionDecision,
    ) -> StrategyDecision:
        if not detailed_cards:
            return decision

        available_ids = {c.strategy_id for c in detailed_cards}

        def keep_or_none(value: Optional[str]) -> Optional[str]:
            if not value:
                return None
            return value if value in available_ids else None

        decision.selected_primary_strategy = keep_or_none(decision.selected_primary_strategy)
        decision.selected_secondary_strategy = keep_or_none(decision.selected_secondary_strategy)
        decision.selected_advancement_strategy = keep_or_none(decision.selected_advancement_strategy)
        decision.selected_secondary_advancement_strategy = keep_or_none(decision.selected_secondary_advancement_strategy)

        mode = (action_decision.turn_action_mode or "RESPOND_THEN_ADVANCE").upper()

        response_pool = [c.strategy_id for c in detailed_cards if c.group_id != ADVANCEMENT_PRESSURE]
        advancement_pool = [c.strategy_id for c in detailed_cards if c.group_id == ADVANCEMENT_PRESSURE]

        if decision.selected_advancement_strategy and decision.selected_advancement_strategy not in advancement_pool:
            decision.selected_advancement_strategy = None
        if (
            decision.selected_secondary_advancement_strategy
            and decision.selected_secondary_advancement_strategy not in advancement_pool
        ):
            decision.selected_secondary_advancement_strategy = None
        if decision.selected_primary_strategy and decision.selected_primary_strategy in advancement_pool:
            decision.selected_primary_strategy = None
        if decision.selected_secondary_strategy and decision.selected_secondary_strategy in advancement_pool:
            decision.selected_secondary_strategy = None

        if mode == "RESPOND_ONLY":
            if not decision.selected_primary_strategy and response_pool:
                decision.selected_primary_strategy = response_pool[0]
            decision.selected_advancement_strategy = None
            decision.selected_secondary_advancement_strategy = None

        elif mode == "RESPOND_THEN_ADVANCE":
            if not decision.selected_primary_strategy and response_pool:
                decision.selected_primary_strategy = response_pool[0]
            if not decision.selected_advancement_strategy and advancement_pool:
                decision.selected_advancement_strategy = advancement_pool[0]

        elif mode == "ADVANCE_WITH_BRIEF_RESPONSE":
            if not decision.selected_advancement_strategy and advancement_pool:
                decision.selected_advancement_strategy = advancement_pool[0]
            if not decision.selected_primary_strategy and response_pool:
                decision.selected_primary_strategy = response_pool[0]

        elif mode == "PURE_ADVANCE":
            if not decision.selected_advancement_strategy and advancement_pool:
                decision.selected_advancement_strategy = advancement_pool[0]
            if decision.selected_primary_strategy in advancement_pool:
                decision.selected_primary_strategy = None


        recent = {str(x).strip() for x in (state.recent_strategies or []) if str(x).strip()}
        if decision.selected_advancement_strategy in recent:
            alt = next((x for x in advancement_pool if x not in recent and x != decision.selected_advancement_strategy), None)
            if alt:
                decision.selected_advancement_strategy = alt
        if decision.selected_primary_strategy in recent:
            alt = next((x for x in response_pool if x not in recent and x != decision.selected_primary_strategy), None)
            if alt:
                decision.selected_primary_strategy = alt
        if (
            decision.selected_secondary_advancement_strategy
            and decision.selected_secondary_advancement_strategy == decision.selected_advancement_strategy
        ):
            decision.selected_secondary_advancement_strategy = None
        if decision.selected_secondary_strategy and decision.selected_secondary_strategy == decision.selected_primary_strategy:
            decision.selected_secondary_strategy = None

        return decision
