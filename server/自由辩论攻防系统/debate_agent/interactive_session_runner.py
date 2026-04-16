from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

from debate_agent.agent import DebateAgent
from debate_agent.llm_client import LLMClient
from debate_agent.models import DebateTurnInput
from debate_agent.utils import read_json, write_json


def is_interactive_turn_payload(payload: Dict[str, Any]) -> bool:
    return isinstance(payload.get("session_id"), str) and bool(payload.get("session_id").strip()) and "rounds" not in payload


def _opponent_of(side: str) -> str:
    return "con" if side == "pro" else "pro"


def _session_file(base_dir: Path, session_id: str) -> Path:
    sessions_dir = base_dir / "sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    return sessions_dir / f"{session_id}.json"


def _merge_constraints(base: Dict[str, Any] | None, override: Dict[str, Any] | None) -> Dict[str, Any]:
    result = dict(base or {})
    result.update(override or {})
    return result


def _load_or_init_session(base_dir: Path, payload: Dict[str, Any]) -> tuple[Dict[str, Any], Path]:
    session_id = str(payload.get("session_id", "")).strip()
    if not session_id:
        raise ValueError("interactive turn payload requires non-empty session_id")

    path = _session_file(base_dir, session_id)
    if path.exists():
        session = read_json(str(path))
        if payload.get("topic") and payload.get("topic") != session.get("topic"):
            raise ValueError("topic mismatch with existing session")
        if payload.get("side") and payload.get("side") != session.get("side"):
            raise ValueError("side mismatch with existing session")
        return session, path

    topic = str(payload.get("topic", "")).strip()
    side = str(payload.get("side", "con")).strip() or "con"
    if not topic:
        raise ValueError("new session requires topic")

    session = {
        "session_id": session_id,
        "topic": topic,
        "side": side,
        "debate_format": payload.get("debate_format", "free_debate"),
        "next_round_index": int(payload.get("round_index", payload.get("start_round_index", 1))),
        "history": list(payload.get("history") or []),
        "self_last_utterance": payload.get("self_last_utterance"),
        "constraints": dict(payload.get("constraints") or {}),
        "target_length": payload.get("target_length"),
        "tone": payload.get("tone", "firm"),
        "created_at": int(time.time()),
        "updated_at": int(time.time()),
    }
    write_json(str(path), session)
    return session, path


def run_interactive_turn(
    base_dir: Path,
    agent: DebateAgent,
    llm: LLMClient,
    payload: Dict[str, Any],
    diag_mode: bool,
    safe_usage_metrics_fn,
    compact_strategies_fn,
) -> Tuple[Dict[str, Any], Dict[str, Any], float, str]:
    session, session_path = _load_or_init_session(base_dir, payload)

    opponent_utterance = str(payload.get("opponent_utterance", "")).strip()
    if not opponent_utterance:
        raise ValueError("interactive turn payload requires opponent_utterance")

    round_index = int(payload.get("round_index", session.get("next_round_index", 1)))
    debate_format = payload.get("debate_format", session.get("debate_format", "free_debate"))
    constraints = _merge_constraints(session.get("constraints"), payload.get("constraints"))
    target_length = payload.get("target_length", session.get("target_length"))
    tone = payload.get("tone", session.get("tone", "firm"))

    turn_input = DebateTurnInput(
        topic=session["topic"],
        side=session["side"],
        round_index=round_index,
        debate_format=debate_format,
        opponent_utterance=opponent_utterance,
        self_last_utterance=session.get("self_last_utterance"),
        history=list(session.get("history") or []),
        constraints=constraints,
        target_length=target_length,
        tone=tone,
    )

    start = time.perf_counter()
    if diag_mode:
        diagnostics = agent.run_with_diagnostics(turn_input, tone=tone)
        response_text = diagnostics.get("response", "")
        strategy_used = compact_strategies_fn(diagnostics)
        self_check_report = diagnostics.get("self_check", {})
        turn_action_decision = diagnostics.get("turn_action_decision", {})
    else:
        response = agent.run(turn_input, tone=tone)
        response_text = response.final_text
        strategy_used = [s for s in response.strategy_used if s]
        self_check_report = response.self_check_report or {}
        turn_action_decision = response.turn_action_decision or {}
        diagnostics = {}

    elapsed_sec = round(time.perf_counter() - start, 3)
    usage = safe_usage_metrics_fn(llm)

    new_history = list(session.get("history") or []) + [
        {"speaker": _opponent_of(session["side"]), "text": opponent_utterance},
        {"speaker": session["side"], "text": response_text},
    ]

    session["history"] = new_history
    session["self_last_utterance"] = response_text
    session["debate_format"] = debate_format
    session["constraints"] = constraints
    session["target_length"] = target_length
    session["tone"] = tone
    session["next_round_index"] = max(int(session.get("next_round_index", 1)), round_index + 1)
    session["updated_at"] = int(time.time())
    write_json(str(session_path), session)

    output_payload = {
        "mode": "interactive_turn",
        "session_id": session["session_id"],
        "session_file": str(session_path),
        "round_index": round_index,
        "debate_format": debate_format,
        "opponent_utterance": opponent_utterance,
        "self_response": response_text,
        "strategy_used": strategy_used,
        "turn_action_decision": turn_action_decision,
        "self_check_report": self_check_report,
        "turn_input": {
            "topic": turn_input.topic,
            "side": turn_input.side,
            "round_index": turn_input.round_index,
            "debate_format": turn_input.debate_format,
            "opponent_utterance": turn_input.opponent_utterance,
            "self_last_utterance": turn_input.self_last_utterance,
            "history": turn_input.history,
            "constraints": turn_input.constraints,
            "target_length": turn_input.target_length,
            "tone": turn_input.tone,
        },
        "session_state": {
            "next_round_index": session["next_round_index"],
            "history_size": len(session["history"]),
            "self_last_utterance": session["self_last_utterance"],
        },
        "run_metrics": {"elapsed_sec": elapsed_sec, "token_usage": usage},
    }

    diagnostics_payload = {
        "mode": "interactive_turn",
        "session_id": session["session_id"],
        "session_file": str(session_path),
        "round_index": round_index,
        "turn_input": output_payload["turn_input"],
        "diagnostics": diagnostics,
        "session_state": output_payload["session_state"],
        "run_metrics": output_payload["run_metrics"],
    }

    return output_payload, diagnostics_payload, elapsed_sec, str(session_path)
