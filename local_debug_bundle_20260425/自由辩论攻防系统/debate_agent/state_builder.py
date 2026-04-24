import re
from typing import Any, Dict

from .llm_client import LLMClient
from .models import DebateTurnInput, DebateState
from .utils import load_text, render_template


class DebateStateBuilder:
    def __init__(self, llm: LLMClient, system_prompt_path: str, user_prompt_path: str):
        self.llm = llm
        self.system_prompt = load_text(system_prompt_path)
        self.user_template = load_text(user_prompt_path)

    def build(self, turn_input: DebateTurnInput, use_llm: bool = False) -> DebateState:
        if not use_llm:
            return self._build_fast(turn_input)

        payload = {
            "topic": turn_input.topic,
            "side": turn_input.side,
            "round_index": turn_input.round_index,
            "debate_format": turn_input.debate_format,
            "history": turn_input.history,
            "self_last_utterance": turn_input.self_last_utterance or "",
            "opponent_utterance": turn_input.opponent_utterance,
        }
        user_prompt = render_template(self.user_template, payload)
        result = self.llm.generate_json(self.system_prompt, user_prompt)
        session_context = (turn_input.constraints or {}).get("session_context", {}) if isinstance(turn_input.constraints, dict) else {}
        recent_from_context = session_context.get("recent_strategies", []) if isinstance(session_context, dict) else []
        recent_from_context = recent_from_context if isinstance(recent_from_context, list) else []

        return DebateState(
            topic=turn_input.topic,
            side=turn_input.side,
            round_index=turn_input.round_index,
            debate_format=turn_input.debate_format,
            history=turn_input.history,
            opponent_main_claims=result.get("opponent_main_claims", []),
            self_main_claims=result.get("self_main_claims", []),
            unresolved_issues=result.get("unresolved_issues", []),
            judge_criteria=result.get("judge_criteria", []),
            resolved_issues=result.get("resolved_issues", []),
            opponent_vulnerabilities=result.get("opponent_vulnerabilities", []),
            self_vulnerabilities=result.get("self_vulnerabilities", []),
            repeated_points=result.get("repeated_points", []),
            missed_attacks=result.get("missed_attacks", []),
            recent_strategies=result.get("recent_strategies", []) or recent_from_context,
            self_last_utterance=turn_input.self_last_utterance,
            opponent_utterance=turn_input.opponent_utterance,
            opening_case=session_context.get("opening_case", {}),
            argument_ledger=session_context.get("argument_ledger", {}),
            burden_ledger=session_context.get("burden_ledger", []),
            active_argument_id=str(session_context.get("active_argument_id", "") or ""),
            active_argument_claim=str(session_context.get("active_argument_claim", "") or ""),
            active_argument_payload=session_context.get("active_argument_payload", {}),
            active_argument_chain_step=session_context.get("active_argument_chain_step", {}),
        )

    def _build_fast(self, turn_input: DebateTurnInput) -> DebateState:
        session_context = (turn_input.constraints or {}).get("session_context", {}) if isinstance(turn_input.constraints, dict) else {}
        opening_case = session_context.get("opening_case", {}) if isinstance(session_context, dict) else {}
        recent_from_context = session_context.get("recent_strategies", []) if isinstance(session_context, dict) else []
        recent_from_context = recent_from_context if isinstance(recent_from_context, list) else []

        return DebateState(
            topic=turn_input.topic,
            side=turn_input.side,
            round_index=turn_input.round_index,
            debate_format=turn_input.debate_format,
            history=turn_input.history,
            opponent_main_claims=self._pick_key_sentences(turn_input.opponent_utterance, limit=2),
            self_main_claims=self._pick_key_sentences(turn_input.self_last_utterance or "", limit=2),
            unresolved_issues=self._extract_question_like_items(turn_input.opponent_utterance, limit=2),
            judge_criteria=self._extract_judge_criteria(opening_case),
            resolved_issues=[],
            opponent_vulnerabilities=[],
            self_vulnerabilities=[],
            repeated_points=[],
            missed_attacks=[],
            recent_strategies=[str(x).strip() for x in recent_from_context if str(x).strip()][-8:],
            self_last_utterance=turn_input.self_last_utterance,
            opponent_utterance=turn_input.opponent_utterance,
            opening_case=opening_case,
            argument_ledger=session_context.get("argument_ledger", {}),
            burden_ledger=session_context.get("burden_ledger", []),
            active_argument_id=str(session_context.get("active_argument_id", "") or ""),
            active_argument_claim=str(session_context.get("active_argument_claim", "") or ""),
            active_argument_payload=session_context.get("active_argument_payload", {}),
            active_argument_chain_step=session_context.get("active_argument_chain_step", {}),
        )

    def _pick_key_sentences(self, text: str, limit: int = 2) -> list[str]:
        parts = [x.strip() for x in re.split(r"[。！？!?；;\n]+", text or "") if x.strip()]
        out: list[str] = []
        for p in parts:
            if len(p) < 6:
                continue
            out.append(p[:120])
            if len(out) >= limit:
                break
        if not out and (text or "").strip():
            out = [str(text).strip()[:120]]
        return out

    def _extract_question_like_items(self, text: str, limit: int = 2) -> list[str]:
        parts = [x.strip() for x in re.split(r"[？?]", text or "") if x.strip()]
        out: list[str] = []
        for p in parts:
            if any(k in p for k in ["为什么", "如何", "怎么", "是否", "能否", "请", "证明"]):
                out.append((p + "？")[:120])
            if len(out) >= limit:
                break
        return out

    def _extract_judge_criteria(self, opening_case: Dict[str, Any]) -> list[str]:
        if not isinstance(opening_case, dict):
            return []
        jc = opening_case.get("judging_criterion", {})
        if isinstance(jc, dict):
            dims = jc.get("dimensions", [])
            if isinstance(dims, list):
                return [str(x).strip() for x in dims if str(x).strip()][:4]
            stmt = str(jc.get("criterion_statement", "")).strip()
            if stmt:
                return [stmt[:120]]
        return []
