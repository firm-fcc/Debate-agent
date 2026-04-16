from dataclasses import asdict
from typing import Any, Dict

from .llm_client import LLMClient
from .models import DebateTurnInput, DebateState
from .utils import load_text, render_template


class DebateStateBuilder:
    def __init__(self, llm: LLMClient, system_prompt_path: str, user_prompt_path: str):
        self.llm = llm
        self.system_prompt = load_text(system_prompt_path)
        self.user_template = load_text(user_prompt_path)

    def build(self, turn_input: DebateTurnInput) -> DebateState:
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
            recent_strategies=result.get("recent_strategies", []),
            self_last_utterance=turn_input.self_last_utterance,
            opponent_utterance=turn_input.opponent_utterance,
        )

