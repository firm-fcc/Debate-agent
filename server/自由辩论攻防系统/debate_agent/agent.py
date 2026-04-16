from dataclasses import asdict
from typing import List, Dict, Any

from .models import DebateTurnInput, DebateResponse, StrategyCard
from .state_builder import DebateStateBuilder
from .situation_analyzer import SituationAnalyzer
from .turn_action_decider import TurnActionDecider
from .response_budgeter import ResponseBudgeter
from .strategy_selector import StrategySelector
from .response_planner import ResponsePlanner
from .response_generator import ResponseGenerator
from .self_checker import SelfChecker


class DebateAgent:
    def __init__(
        self,
        state_builder: DebateStateBuilder,
        analyzer: SituationAnalyzer,
        action_decider: TurnActionDecider,
        budgeter: ResponseBudgeter,
        selector: StrategySelector,
        planner: ResponsePlanner,
        generator: ResponseGenerator,
        checker: SelfChecker,
    ):
        self.state_builder = state_builder
        self.analyzer = analyzer
        self.action_decider = action_decider
        self.budgeter = budgeter
        self.selector = selector
        self.planner = planner
        self.generator = generator
        self.checker = checker

    def run(self, turn_input: DebateTurnInput, tone: str = "firm") -> DebateResponse:
        state = self.state_builder.build(turn_input)
        analysis = self.analyzer.analyze(state)
        action_decision = self.action_decider.decide(state, analysis, turn_input.constraints)
        budget = self.budgeter.allocate(state, analysis, action_decision, turn_input.constraints)
        decision = self.selector.select(state, analysis, action_decision, budget)
        selected_cards = self._get_selected_cards(decision)
        plan = self.planner.plan(state, analysis, action_decision, decision, selected_cards, budget)
        response = self.generator.generate(state, analysis, action_decision, decision, plan, selected_cards, budget, tone)
        check_report = self.checker.check(state, analysis, action_decision, budget, decision, response)
        response.self_check_report = check_report
        response.turn_action_decision = asdict(action_decision)
        return response

    def run_with_diagnostics(self, turn_input: DebateTurnInput, tone: str = "firm") -> Dict[str, Any]:
        state = self.state_builder.build(turn_input)
        analysis = self.analyzer.analyze(state)
        action_decision = self.action_decider.decide(state, analysis, turn_input.constraints)
        budget = self.budgeter.allocate(state, analysis, action_decision, turn_input.constraints)
        decision = self.selector.select(state, analysis, action_decision, budget)
        selected_cards = self._get_selected_cards(decision)
        plan = self.planner.plan(state, analysis, action_decision, decision, selected_cards, budget)
        response = self.generator.generate(state, analysis, action_decision, decision, plan, selected_cards, budget, tone)
        check_report = self.checker.check(state, analysis, action_decision, budget, decision, response)
        response.self_check_report = check_report
        response.turn_action_decision = asdict(action_decision)

        return {
            "state": asdict(state),
            "analysis": asdict(analysis),
            "turn_action_decision": asdict(action_decision),
            "budget": asdict(budget),
            "decision": asdict(decision),
            "selected_cards": [asdict(c) for c in selected_cards],
            "plan": asdict(plan),
            "response": response.final_text,
            "self_check": check_report,
        }

    def _get_selected_cards(self, decision):
        cards = self.selector._load_cards()
        picked = {
            decision.selected_primary_strategy,
            decision.selected_secondary_strategy,
            decision.selected_advancement_strategy,
            decision.selected_secondary_advancement_strategy,
        }
        picked = {p for p in picked if p}

        selected: List[StrategyCard] = []
        for card in cards:
            if card.strategy_id in picked or card.name in picked:
                selected.append(card)
        return selected
