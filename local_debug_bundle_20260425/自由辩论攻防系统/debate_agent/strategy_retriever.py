from __future__ import annotations

from dataclasses import asdict
from typing import Dict, List, Tuple

from .models import (
    DebateState,
    ResponseBudget,
    SituationAnalysis,
    StrategyCard,
    StrategyCardSummary,
    StrategyGroupRoutingResult,
    TurnActionDecision,
)
from .strategy_groups import (
    ADVANCEMENT_PRESSURE,
    get_group_for_strategy,
    normalize_strategy_name,
)
from .utils import read_json


class StrategyRetriever:
    def __init__(self, cards_path: str):
        self.cards_path = cards_path
        self._cards_cache: List[StrategyCard] | None = None

    def load_cards(self) -> List[StrategyCard]:
        if self._cards_cache is not None:
            return self._cards_cache

        data = read_json(self.cards_path)
        cards: List[StrategyCard] = []
        for item in data:
            strategy_id = item.get("strategy_id", "")
            group_id = get_group_for_strategy(
                strategy_id,
                item.get("function", ""),
                item.get("stage", []),
                item.get("tags", []),
            )
            cards.append(
                StrategyCard(
                    strategy_id=strategy_id,
                    name=item.get("name", ""),
                    stage=item.get("stage", []),
                    function=item.get("function", ""),
                    scheme_type=item.get("scheme_type", ""),
                    target_component=item.get("target_component", []),
                    goal=item.get("goal", ""),
                    applicable_when=item.get("applicable_when", []),
                    not_applicable_when=item.get("not_applicable_when", []),
                    triggers=item.get("triggers", []),
                    critical_questions=item.get("critical_questions", []),
                    execution_steps=item.get("execution_steps", []),
                    language_pattern=item.get("language_pattern", []),
                    counter_move_risk=item.get("counter_move_risk", []),
                    evidence_requirement=item.get("evidence_requirement", {}),
                    risks=item.get("risks", []),
                    success_signal=item.get("success_signal", []),
                    tags=item.get("tags", []),
                    group_id=group_id,
                )
            )

        self._cards_cache = cards
        return cards

    def retrieve(
        self,
        state: DebateState,
        analysis: SituationAnalysis,
        action_decision: TurnActionDecision,
        budget: ResponseBudget,
        routing_result: StrategyGroupRoutingResult,
        max_summary_cards: int = 20,
        max_detailed_cards: int = 8,
    ) -> tuple[List[StrategyCardSummary], List[StrategyCard]]:
        _ = budget
        cards = self.load_cards()
        group_scores = {g.group_id: g.score for g in routing_result.candidate_groups}
        candidate_groups = set(group_scores)

        summaries: List[StrategyCardSummary] = []
        ranked_cards: List[Tuple[float, StrategyCard]] = []

        for card in cards:
            if card.group_id not in candidate_groups:
                continue
            summary = StrategyCardSummary(
                strategy_id=card.strategy_id,
                name=card.name,
                stage=card.stage,
                function=card.function,
                scheme_type=card.scheme_type,
                target_component=card.target_component,
                goal=card.goal,
                applicable_when=card.applicable_when,
                tags=card.tags,
                group_id=card.group_id,
            )
            summaries.append(summary)
            ranked_cards.append((self._rank_card(card, state, analysis, action_decision, group_scores), card))

        ranked_cards.sort(key=lambda x: x[0], reverse=True)
        summary_ids = {card.strategy_id for _, card in ranked_cards[:max_summary_cards]}
        summaries = [s for s in summaries if s.strategy_id in summary_ids]

        detailed_cards = [card for _, card in ranked_cards[:max_detailed_cards]]
        detailed_cards = self._enforce_detailed_mix(detailed_cards, ranked_cards, action_decision, max_detailed_cards)

        must_keep = normalize_strategy_name(action_decision.advancement_type)
        if must_keep:
            extra = next((c for c in cards if c.strategy_id == must_keep), None)
            if extra and all(extra.strategy_id != c.strategy_id for c in detailed_cards):
                detailed_cards.append(extra)

        return summaries, detailed_cards

    def _rank_card(
        self,
        card: StrategyCard,
        state: DebateState,
        analysis: SituationAnalysis,
        action_decision: TurnActionDecision,
        group_scores: Dict[str, float],
    ) -> float:
        score = group_scores.get(card.group_id, 0.0)

        debate_format = (state.debate_format or "").lower()
        stage_map = {
            "opening": "opening",
            "free_debate": "argumentation",
            "closing": "concluding",
        }
        target_stage = stage_map.get(debate_format, "argumentation")
        if target_stage in {s.lower() for s in card.stage}:
            score += 0.15

        mode = (action_decision.turn_action_mode or "RESPOND_THEN_ADVANCE").upper()
        if mode in {"PURE_ADVANCE", "ADVANCE_WITH_BRIEF_RESPONSE"} and card.group_id == ADVANCEMENT_PRESSURE:
            score += 0.2

        if mode == "RESPOND_ONLY" and card.function in {"challenge", "undercut", "clarify", "frame"}:
            score += 0.08

        claim_type = (analysis.claim_type or "").upper()
        if "CAUSAL" in claim_type and card.scheme_type == "causal_argument":
            score += 0.1

        if (analysis.judge_priority_opportunity or "").upper() == "HIGH" and card.strategy_id == "SHIFT_TO_JUDGE_PRIORITY":
            score += 0.08

        if normalize_strategy_name(action_decision.advancement_type) == card.strategy_id:
            score += 0.25

        recent = {str(x).strip() for x in (state.recent_strategies or []) if str(x).strip()}
        if card.strategy_id in recent:
            score -= 0.18

        return score

    def _enforce_detailed_mix(
        self,
        detailed_cards: List[StrategyCard],
        ranked_cards: List[Tuple[float, StrategyCard]],
        action_decision: TurnActionDecision,
        max_detailed_cards: int,
    ) -> List[StrategyCard]:
        mode = (action_decision.turn_action_mode or "RESPOND_THEN_ADVANCE").upper()
        need_response = mode in {"RESPOND_ONLY", "RESPOND_THEN_ADVANCE", "ADVANCE_WITH_BRIEF_RESPONSE"}
        need_advancement = mode in {"RESPOND_THEN_ADVANCE", "ADVANCE_WITH_BRIEF_RESPONSE", "PURE_ADVANCE"}

        def has_response(cards: List[StrategyCard]) -> bool:
            return any(c.group_id != ADVANCEMENT_PRESSURE for c in cards)

        def has_advancement(cards: List[StrategyCard]) -> bool:
            return any(c.group_id == ADVANCEMENT_PRESSURE for c in cards)

        picked_ids = {c.strategy_id for c in detailed_cards}

        if need_response and not has_response(detailed_cards):
            candidate = next(
                (c for _, c in ranked_cards if c.group_id != ADVANCEMENT_PRESSURE and c.strategy_id not in picked_ids),
                None,
            )
            if candidate:
                if len(detailed_cards) >= max_detailed_cards:
                    for i in range(len(detailed_cards) - 1, -1, -1):
                        if detailed_cards[i].group_id == ADVANCEMENT_PRESSURE:
                            detailed_cards[i] = candidate
                            break
                else:
                    detailed_cards.append(candidate)
                picked_ids = {c.strategy_id for c in detailed_cards}

        if need_advancement and not has_advancement(detailed_cards):
            candidate = next(
                (c for _, c in ranked_cards if c.group_id == ADVANCEMENT_PRESSURE and c.strategy_id not in picked_ids),
                None,
            )
            if candidate:
                if len(detailed_cards) >= max_detailed_cards:
                    for i in range(len(detailed_cards) - 1, -1, -1):
                        if detailed_cards[i].group_id != ADVANCEMENT_PRESSURE:
                            detailed_cards[i] = candidate
                            break
                else:
                    detailed_cards.append(candidate)

        return detailed_cards

    def to_dict(self, summaries: List[StrategyCardSummary], detailed_cards: List[StrategyCard]) -> Dict[str, object]:
        return {
            "summary_cards": [asdict(x) for x in summaries],
            "detailed_cards": [asdict(x) for x in detailed_cards],
        }
