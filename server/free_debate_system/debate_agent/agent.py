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
from .evidence_retriever import EvidenceRetriever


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
        evidence_retriever: EvidenceRetriever | None = None,
    ):
        self.state_builder = state_builder
        self.analyzer = analyzer
        self.action_decider = action_decider
        self.budgeter = budgeter
        self.selector = selector
        self.planner = planner
        self.generator = generator
        self.checker = checker
        self.evidence_retriever = evidence_retriever

    def run(self, turn_input: DebateTurnInput, tone: str = "firm") -> DebateResponse:
        use_llm_state_builder = self._resolve_use_llm_state_builder(turn_input.constraints)
        state = self.state_builder.build(turn_input, use_llm=use_llm_state_builder)
        analysis = self.analyzer.analyze(state)
        action_decision = self.action_decider.decide(state, analysis, turn_input.constraints)
        budget = self.budgeter.allocate(state, analysis, action_decision, turn_input.constraints)
        decision = self.selector.select(state, analysis, action_decision, budget)
        selected_cards = self._get_selected_cards(decision)
        evidence_pack = self._retrieve_evidence(state, analysis, selected_cards)
        plan = self.planner.plan(state, analysis, action_decision, decision, selected_cards, budget, evidence_pack)

        response = self.generator.generate(
            state, analysis, action_decision, decision, plan, selected_cards, budget, tone
        )
        check_report = self.checker.check(state, analysis, action_decision, budget, decision, selected_cards, plan, response)

        max_retries = self._resolve_max_retries(turn_input.constraints)
        for _ in range(max_retries):
            if not self._should_retry(check_report):
                break
            hint = self._build_revision_hint(check_report)
            retry_response = self.generator.generate(
                state,
                analysis,
                action_decision,
                decision,
                plan,
                selected_cards,
                budget,
                tone,
                revision_hint=hint,
            )
            retry_report = self.checker.check(
                state, analysis, action_decision, budget, decision, selected_cards, plan, retry_response
            )
            if self._score(retry_report) >= self._score(check_report):
                response = retry_response
                check_report = retry_report

        response.self_check_report = check_report
        response.turn_action_decision = asdict(action_decision)
        return response

    def run_with_diagnostics(self, turn_input: DebateTurnInput, tone: str = "firm") -> Dict[str, Any]:
        use_llm_state_builder = self._resolve_use_llm_state_builder(turn_input.constraints)
        state = self.state_builder.build(turn_input, use_llm=use_llm_state_builder)
        analysis = self.analyzer.analyze(state)
        action_decision = self.action_decider.decide(state, analysis, turn_input.constraints)
        budget = self.budgeter.allocate(state, analysis, action_decision, turn_input.constraints)
        decision = self.selector.select(state, analysis, action_decision, budget)
        selected_cards = self._get_selected_cards(decision)
        evidence_pack = self._retrieve_evidence(state, analysis, selected_cards)
        plan = self.planner.plan(state, analysis, action_decision, decision, selected_cards, budget, evidence_pack)

        response = self.generator.generate(
            state, analysis, action_decision, decision, plan, selected_cards, budget, tone
        )
        check_report = self.checker.check(state, analysis, action_decision, budget, decision, selected_cards, plan, response)

        revisions = []
        max_retries = self._resolve_max_retries(turn_input.constraints)
        for _ in range(max_retries):
            if not self._should_retry(check_report):
                break
            hint = self._build_revision_hint(check_report)
            retry_response = self.generator.generate(
                state,
                analysis,
                action_decision,
                decision,
                plan,
                selected_cards,
                budget,
                tone,
                revision_hint=hint,
            )
            retry_report = self.checker.check(
                state, analysis, action_decision, budget, decision, selected_cards, plan, retry_response
            )
            revisions.append({"hint": hint, "response": retry_response.final_text, "self_check": retry_report})
            if self._score(retry_report) >= self._score(check_report):
                response = retry_response
                check_report = retry_report

        response.self_check_report = check_report
        response.turn_action_decision = asdict(action_decision)

        result = {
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
        if revisions:
            result["revisions"] = revisions
        result["state_builder_mode"] = "LLM" if use_llm_state_builder else "FAST_RULE"
        return result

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

    def _should_retry(self, check_report: Dict[str, Any]) -> bool:
        if not check_report:
            return False
        # Retry only for hard failures to control latency.
        if check_report.get("directly_answered_opponent") is False:
            return True
        if check_report.get("must_answer_covered") is False:
            return True
        if check_report.get("response_obligation_satisfied") is False:
            return True
        if check_report.get("evidence_coverage_ok") is False:
            return True
        return False

    def _score(self, check_report: Dict[str, Any]) -> float:
        try:
            return float(check_report.get("overall_score", check_report.get("efficiency_score", 0.0)) or 0.0)
        except Exception:
            return 0.0

    def _build_revision_hint(self, check_report: Dict[str, Any]) -> str:
        problems = check_report.get("problems", []) or []
        if isinstance(problems, list):
            joined = "；".join(str(x) for x in problems[:3])
        else:
            joined = str(problems)
        if not joined:
            joined = "请先正面回答对方明确问题，再给出一个新增推进论点。"
        return f"强制修正：{joined}"

    def _retrieve_evidence(
        self,
        state,
        analysis,
        selected_cards: List[StrategyCard],
    ) -> List[Dict[str, Any]]:
        if not self.evidence_retriever:
            return []
        try:
            return self.evidence_retriever.retrieve(state, analysis, selected_cards)
        except Exception:
            return []

    def _resolve_max_retries(self, constraints: Dict[str, Any] | None) -> int:
        constraints = constraints or {}
        # Default to 0 for speed; can be overridden by constraints.max_retries.
        raw = constraints.get("max_retries", 0)
        try:
            val = int(raw)
        except (TypeError, ValueError):
            val = 0
        return max(0, min(2, val))

    def _resolve_use_llm_state_builder(self, constraints: Dict[str, Any] | None) -> bool:
        constraints = constraints or {}
        raw = constraints.get("use_llm_state_builder", False)
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, (int, float)):
            return bool(raw)
        return str(raw).strip().lower() in {"1", "true", "yes", "on"}
