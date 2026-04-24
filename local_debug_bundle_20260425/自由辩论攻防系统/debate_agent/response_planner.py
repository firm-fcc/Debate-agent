from dataclasses import asdict
from typing import List, Tuple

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
        evidence_pack: List[dict] | None = None,
    ) -> ResponsePlan:
        evidence_pack = evidence_pack or []
        payload = {
            "debate_state": asdict(state),
            "situation_analysis": asdict(analysis),
            "turn_action_decision": asdict(action_decision),
            "response_budget": asdict(budget),
            "strategy_decision": asdict(decision),
            "selected_strategy_cards": [asdict(c) for c in selected_cards],
            "evidence_pack": evidence_pack,
        }
        user_prompt = render_template(self.user_template, payload)
        result = self.llm.generate_json(self.system_prompt, user_prompt)

        chain_step_name, chain_assertion = self._build_chain_advancement(state)
        active_argument_claim = self._get_active_argument_claim(state)
        burden_mode_push = self._build_burden_mode_push(state)

        target_points = result.get("target_points", [])
        if isinstance(target_points, list):
            target_points = target_points[: max(1, budget.max_points)]

        response_track = self._to_str_list(result.get("response_track", []))
        advancement_track = self._to_str_list(result.get("advancement_track", []))
        direct_response = result.get("direct_response")

        if action_decision.must_answer_items and not response_track:
            response_track = action_decision.must_answer_items[:2]
        if action_decision.direct_answer_required and not direct_response and action_decision.must_answer_items:
            direct_response = f"先直接回答你的问题：{action_decision.must_answer_items[0]}。我方结论仍然成立。"

        advancement_assertion = (
            result.get("advancement_assertion")
            or chain_assertion
            or active_argument_claim
            or analysis.self_best_advancement_point
            or None
        )

        need_advancement = action_decision.turn_action_mode in {
            "RESPOND_THEN_ADVANCE",
            "ADVANCE_WITH_BRIEF_RESPONSE",
            "PURE_ADVANCE",
        }
        if need_advancement:
            if not advancement_track:
                if chain_step_name:
                    advancement_track = [f"logic_chain_step:{chain_step_name}"]
                else:
                    candidates = [
                        x
                        for x in [
                            result.get("advancement_move"),
                            result.get("judge_frame_shift"),
                            result.get("burden_push"),
                        ]
                        if x
                    ]
                    advancement_track = candidates[:2]
            elif chain_step_name:
                advancement_track = [f"logic_chain_step:{chain_step_name}"] + advancement_track

        evidence_to_use = self._normalize_evidence_to_use(result.get("evidence_to_use", []), evidence_pack)
        if not evidence_to_use and self._cards_need_evidence(selected_cards):
            evidence_to_use = evidence_pack[:2]
        evidence_line = result.get("evidence_line")
        if (not evidence_line) and evidence_to_use:
            evidence_line = self._build_evidence_line(evidence_to_use[0])

        return ResponsePlan(
            opening_move=result.get("opening_move", ""),
            direct_response=direct_response,
            target_points=target_points,
            advancement_move=result.get("advancement_move"),
            burden_push=burden_mode_push or result.get("burden_push"),
            judge_frame_shift=result.get("judge_frame_shift"),
            rebuttal_structure=result.get("rebuttal_structure", []),
            closing_move=result.get("closing_move", ""),
            avoid=result.get("avoid", []),
            response_track=response_track,
            advancement_track=advancement_track,
            advancement_assertion=advancement_assertion,
            evidence_to_use=evidence_to_use,
            evidence_line=evidence_line,
        )

    def _get_active_argument_claim(self, state: DebateState) -> str:
        if state.active_argument_claim:
            return str(state.active_argument_claim).strip()
        arg_id = (state.active_argument_id or "").strip()
        ledger = state.argument_ledger if isinstance(state.argument_ledger, dict) else {}
        items = ledger.get("items", {}) if isinstance(ledger, dict) else {}
        if arg_id and isinstance(items, dict) and isinstance(items.get(arg_id), dict):
            return str(items[arg_id].get("claim", "")).strip()
        return ""

    def _build_chain_advancement(self, state: DebateState) -> Tuple[str, str]:
        step = state.active_argument_chain_step if isinstance(state.active_argument_chain_step, dict) else {}
        step_name = str(step.get("name", "")).strip()
        step_text = str(step.get("text", "")).strip()

        if not step_text and isinstance(state.active_argument_payload, dict):
            payload = state.active_argument_payload
            for key, name in [
                ("claim", "claim"),
                ("warrant", "warrant"),
                ("mechanism", "mechanism"),
                ("rebuttal", "rebuttal"),
            ]:
                val = str(payload.get(key, "")).strip()
                if val:
                    step_name = name
                    step_text = val
                    break

        if not step_text:
            return "", ""

        prefix = {
            "claim": "我方先把核心主张落地：",
            "warrant": "这条主张成立的理由是：",
            "mechanism": "具体机制是：",
            "example": "放到具体场景里就是：",
            "rebuttal": "这也直接回应你方可能反击：",
        }.get(step_name, "进一步推进我方链条：")
        return step_name, f"{prefix}{step_text}"

    def _build_burden_mode_push(self, state: DebateState) -> str:
        ledger = state.burden_ledger if isinstance(state.burden_ledger, list) else []
        closed = [x for x in ledger if isinstance(x, dict) and x.get("status") == "closed_for_nonresponse"]
        if closed:
            top = sorted(closed, key=lambda x: int(x.get("closed_round", 0)), reverse=True)[0]
            q = str(top.get("question_text", "")).strip()
            if q:
                return f"你到现在也没正面回应“{q}”，所以这一步你其实还是没给出来。"

        warned = [x for x in ledger if isinstance(x, dict) and x.get("status") == "warned"]
        if warned:
            top = sorted(warned, key=lambda x: int(x.get("times_unanswered", 0)), reverse=True)[0]
            q = str(top.get("question_text", "")).strip()
            if q:
                return f"你这点还在绕，先把“{q}”正面说清楚。"
        return ""

    def _to_str_list(self, value) -> List[str]:
        if not isinstance(value, list):
            return []
        return [str(x).strip() for x in value if str(x).strip()]

    def _cards_need_evidence(self, cards: List[StrategyCard]) -> bool:
        for c in cards:
            req = c.evidence_requirement if isinstance(c.evidence_requirement, dict) else {}
            if str(req.get("need_empirical_support", "none")).lower() in {"required", "preferred"}:
                return True
            if bool(req.get("need_source_check")) or bool(req.get("need_counterexample")):
                return True
        return False

    def _build_evidence_line(self, ev: dict) -> str:
        title = str(ev.get("title", "")).strip()
        statement = str(ev.get("core_statement", "")).strip() or str(ev.get("summary", "")).strip()
        source = str(ev.get("source_title", "")).strip()
        year = ev.get("source_year")
        tail = ""
        if source and year:
            tail = f"（{source}，{year}）"
        elif source:
            tail = f"（{source}）"
        if statement:
            return f"有材料直接指向这一点：{statement}{tail}"
        if title:
            return f"有相关研究提到：{title}{tail}"
        return ""

    def _normalize_evidence_to_use(self, value, evidence_pack: List[dict]) -> List[dict]:
        if not isinstance(value, list):
            return []
        out: List[dict] = []
        for item in value:
            if isinstance(item, dict):
                out.append(item)
                continue
            key = str(item).strip()
            if not key:
                continue
            matched = next(
                (
                    ev
                    for ev in evidence_pack
                    if isinstance(ev, dict)
                    and (
                        str(ev.get("id", "")).strip() == key
                        or str(ev.get("title", "")).strip() == key
                        or key in str(ev.get("title", "")).strip()
                    )
                ),
                None,
            )
            if matched:
                out.append(matched)
        return out
