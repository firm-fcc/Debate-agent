from __future__ import annotations

import copy
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

from debate_agent.agent import DebateAgent
from debate_agent.argument_pool_builder import prepare_argument_pool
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


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _resolve_history_window_messages(constraints: Dict[str, Any]) -> int:
    # Only affects model input; full history is always retained in session file.
    raw = constraints.get("model_history_window_messages", 12)
    val = _safe_int(raw, 12)
    return max(2, min(80, val))


def _truncate_history_for_model(history: List[Dict[str, Any]], max_messages: int) -> List[Dict[str, Any]]:
    if not isinstance(history, list):
        return []
    if max_messages <= 0:
        return list(history)
    if len(history) <= max_messages:
        return list(history)
    return list(history[-max_messages:])


def _compact_argument_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    keep = [
        "id",
        "claim",
        "dimension",
        "warrant",
        "mechanism",
        "rebuttal",
        "example_directions",
        "strength_score",
    ]
    out: Dict[str, Any] = {}
    for k in keep:
        if k in payload:
            out[k] = copy.deepcopy(payload[k])
    return out


def _compact_opening_case_for_context(opening_case: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(opening_case, dict):
        return {}

    out: Dict[str, Any] = {}
    for k in ["motion", "side", "judging_criterion"]:
        if k in opening_case:
            out[k] = copy.deepcopy(opening_case[k])

    selected = opening_case.get("selected_arguments") if isinstance(opening_case.get("selected_arguments"), list) else []
    compact_selected: List[Dict[str, Any]] = []
    for arg in selected[:2]:
        if not isinstance(arg, dict):
            continue
        compact_selected.append(_compact_argument_payload(arg))
    if compact_selected:
        out["selected_arguments"] = compact_selected

    evidence = opening_case.get("retrieved_evidence") if isinstance(opening_case.get("retrieved_evidence"), list) else []
    compact_evidence: List[Dict[str, Any]] = []
    for ev in evidence[:4]:
        if not isinstance(ev, dict):
            continue
        compact_evidence.append(
            {
                "evidence_id": str(ev.get("evidence_id", "")).strip() or str(ev.get("id", "")).strip(),
                "type": str(ev.get("type", "")).strip(),
                "title": str(ev.get("title", "")).strip(),
                "summary": str(ev.get("summary", "")).strip(),
                "core_statement": str(ev.get("core_statement", "")).strip(),
                "source_title": str(ev.get("source_title", "")).strip(),
                "source_year": ev.get("source_year"),
                "source_url": ev.get("source_url"),
                "reliability_score": float(ev.get("reliability_score", 0.0) or 0.0),
                "integration_hint": str(ev.get("integration_hint", "")).strip(),
            }
        )
    if compact_evidence:
        out["retrieved_evidence"] = compact_evidence

    return out


def _compact_argument_ledger_for_context(argument_ledger: Dict[str, Any]) -> Dict[str, Any]:
    ledger = argument_ledger if isinstance(argument_ledger, dict) else {}
    items = ledger.get("items", {}) if isinstance(ledger.get("items"), dict) else {}
    compact_items: Dict[str, Dict[str, Any]] = {}
    for arg_id, item in items.items():
        if not isinstance(item, dict):
            continue
        compact_items[str(arg_id)] = {
            "id": str(item.get("id", "")).strip(),
            "claim": str(item.get("claim", "")).strip(),
            "dimension": str(item.get("dimension", "")).strip(),
            "strength_score": float(item.get("strength_score", 0.0) or 0.0),
            "chain_cursor": int(item.get("chain_cursor", 0) or 0),
            "chain_done": bool(item.get("chain_done")),
            "introduced": bool(item.get("introduced")),
            "expanded_count": int(item.get("expanded_count", 0) or 0),
            "defended_count": int(item.get("defended_count", 0) or 0),
            "last_round": int(item.get("last_round", 0) or 0),
        }
    return {"items": compact_items}


def _compact_burden_ledger_for_context(burden_ledger: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(burden_ledger, list):
        return []
    out: List[Dict[str, Any]] = []
    for x in burden_ledger[-6:]:
        if not isinstance(x, dict):
            continue
        out.append(
            {
                "question_text": str(x.get("question_text", "")).strip(),
                "status": str(x.get("status", "")).strip(),
                "times_unanswered": int(x.get("times_unanswered", 0) or 0),
                "first_asked_round": x.get("first_asked_round"),
                "warned_round": x.get("warned_round"),
                "closed_round": x.get("closed_round"),
                "answered_round": x.get("answered_round"),
            }
        )
    return out


def _extract_opening_case(payload: Dict[str, Any]) -> Dict[str, Any]:
    if isinstance(payload.get("opening_case"), dict):
        return copy.deepcopy(payload["opening_case"])

    # Accept full opening_case schema copied directly at top-level.
    full_schema_keys = [
        "motion",
        "topic_analysis",
        "stance_model",
        "judging_criterion",
        "candidate_arguments",
        "selected_arguments",
        "retrieved_evidence",
        "first_speech",
    ]
    if any(k in payload for k in full_schema_keys):
        inferred: Dict[str, Any] = {}
        for k in ["motion", "side", *full_schema_keys[1:]]:
            if k in payload:
                inferred[k] = copy.deepcopy(payload[k])
        return inferred

    keys = ["motion", "side", "stance_model", "judging_criterion", "selected_arguments", "first_speech"]
    if any(k in payload for k in keys):
        return {k: copy.deepcopy(payload.get(k)) for k in keys if k in payload}
    return {}


def _normalize_opening_case(opening_case: Dict[str, Any], *, topic: str, side: str) -> Dict[str, Any]:
    data = copy.deepcopy(opening_case or {})
    if not isinstance(data, dict):
        data = {}

    if topic and not str(data.get("motion", "")).strip():
        data["motion"] = topic
    if side and not str(data.get("side", "")).strip():
        data["side"] = side

    selected = data.get("selected_arguments") if isinstance(data.get("selected_arguments"), list) else []
    if not selected:
        candidates = data.get("candidate_arguments") if isinstance(data.get("candidate_arguments"), list) else []
        ranked = sorted(
            [x for x in candidates if isinstance(x, dict)],
            key=lambda x: float(x.get("strength_score", 0.0) or 0.0),
            reverse=True,
        )
        selected = ranked[:2]
        if selected:
            data["selected_arguments"] = selected

    return data


def _build_chain_steps(arg: Dict[str, Any]) -> List[Dict[str, str]]:
    claim = str(arg.get("claim", "")).strip()
    warrant = str(arg.get("warrant", "")).strip()
    mechanism = str(arg.get("mechanism", "")).strip()
    rebuttal = str(arg.get("rebuttal", "")).strip()

    examples = arg.get("example_directions") if isinstance(arg.get("example_directions"), list) else []
    example_text = str(examples[0]).strip() if examples else ""

    steps: List[Dict[str, str]] = []
    for name, text in [
        ("claim", claim),
        ("warrant", warrant),
        ("mechanism", mechanism),
        ("example", example_text),
        ("rebuttal", rebuttal),
    ]:
        if text:
            steps.append({"name": name, "text": text})

    if not steps and claim:
        steps.append({"name": "claim", "text": claim})
    return steps


def _init_argument_ledger(opening_case: Dict[str, Any]) -> Dict[str, Any]:
    selected = opening_case.get("selected_arguments") if isinstance(opening_case.get("selected_arguments"), list) else []
    items: Dict[str, Dict[str, Any]] = {}

    for arg in selected:
        if not isinstance(arg, dict):
            continue
        arg_id = str(arg.get("id", "")).strip()
        if not arg_id:
            continue

        chain_steps = _build_chain_steps(arg)
        items[arg_id] = {
            "id": arg_id,
            "claim": str(arg.get("claim", "")).strip(),
            "dimension": str(arg.get("dimension", "")).strip(),
            "strength_score": float(arg.get("strength_score", 0.0) or 0.0),
            "payload": copy.deepcopy(arg),
            "chain_steps": chain_steps,
            "chain_cursor": 0,
            "chain_done": False,
            "introduced": False,
            "expanded_count": 0,
            "defended_count": 0,
            "last_round": 0,
        }

    return {"items": items}


def _upgrade_argument_ledger_shape(argument_ledger: Dict[str, Any], opening_case: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    changed = False
    ledger = argument_ledger if isinstance(argument_ledger, dict) else {}
    items = ledger.get("items", {}) if isinstance(ledger.get("items"), dict) else {}

    selected = opening_case.get("selected_arguments") if isinstance(opening_case.get("selected_arguments"), list) else []
    selected_map = {str(x.get("id", "")).strip(): x for x in selected if isinstance(x, dict)}

    for arg_id, item in list(items.items()):
        if not isinstance(item, dict):
            continue
        source = selected_map.get(str(arg_id).strip(), {}) if isinstance(selected_map.get(str(arg_id).strip(), {}), dict) else {}
        merged_payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        if source:
            merged_payload = {**source, **merged_payload}
        if "claim" not in merged_payload and item.get("claim"):
            merged_payload["claim"] = item.get("claim")

        if not isinstance(item.get("chain_steps"), list) or not item.get("chain_steps"):
            item["chain_steps"] = _build_chain_steps(merged_payload)
            changed = True
        if "chain_cursor" not in item:
            item["chain_cursor"] = 0
            changed = True
        if "chain_done" not in item:
            item["chain_done"] = False
            changed = True
        if "payload" not in item:
            item["payload"] = merged_payload
            changed = True
        if "strength_score" not in item:
            item["strength_score"] = float(source.get("strength_score", 0.0) or 0.0)
            changed = True

    return {"items": items}, changed


def _choose_active_argument_id(argument_ledger: Dict[str, Any]) -> str:
    items = (argument_ledger or {}).get("items", {})
    if not isinstance(items, dict) or not items:
        return ""

    ordered = sorted(
        items.values(),
        key=lambda x: (
            1 if x.get("chain_done") else 0,
            int(x.get("chain_cursor", 0)),
            int(x.get("expanded_count", 0)),
            int(x.get("last_round", 0)),
            -float(x.get("strength_score", 0.0) or 0.0),
        ),
    )
    return str(ordered[0].get("id", ""))


def _looks_answered(question_text: str, opponent_utterance: str) -> bool:
    if not question_text or not opponent_utterance:
        return False
    q_kws = [w for w in re.findall(r"[\u4e00-\u9fa5]{2,}|[A-Za-z]{3,}", question_text) if len(w) >= 2]
    if not q_kws:
        return False
    o_kws = set(re.findall(r"[\u4e00-\u9fa5]{2,}|[A-Za-z]{3,}", opponent_utterance or ""))
    if not o_kws:
        return False

    core = q_kws[:6]
    hit = sum(1 for k in core if k in o_kws)
    base_need = max(1, min(3, len(core)))
    if hit >= base_need:
        return True
    if hit >= 2 and len(core) >= 4:
        return True

    # Soft semantic fallback for criterion/standard-style responses.
    q_has_standard = any(k in question_text for k in ["标准", "判准", "利弊比较", "比较标准", "评判"])
    o_has_response_marker = any(k in opponent_utterance for k in ["回应", "回答", "澄清", "说明", "标准", "判准", "比较"])
    return q_has_standard and o_has_response_marker


def _update_burden_ledger_on_new_turn(session: Dict[str, Any], opponent_utterance: str, round_index: int) -> None:
    ledger = session.get("burden_ledger", [])
    if not isinstance(ledger, list):
        ledger = []

    for item in ledger:
        status = str(item.get("status", "open"))
        if status in {"answered", "closed_for_nonresponse"}:
            continue
        q = str(item.get("question_text", ""))
        q_keywords = item.get("question_keywords", []) if isinstance(item.get("question_keywords"), list) else []
        keyword_hit = any(str(k).strip() and str(k).strip() in opponent_utterance for k in q_keywords[:6])
        if _looks_answered(q, opponent_utterance) or keyword_hit:
            item["status"] = "answered"
            item["answered_round"] = round_index
        else:
            item["times_unanswered"] = int(item.get("times_unanswered", 0)) + 1
            if int(item.get("times_unanswered", 0)) >= 2:
                item["status"] = "closed_for_nonresponse"
                item["closed_round"] = round_index
            else:
                item["status"] = "warned"
                item["warned_round"] = round_index

    session["burden_ledger"] = ledger


def _update_ledgers_after_response(
    session: Dict[str, Any],
    round_index: int,
    response_text: str,
    turn_action_decision: Dict[str, Any],
    self_check_report: Dict[str, Any],
    active_argument_id: str,
) -> None:
    ledger = session.get("burden_ledger", [])
    if not isinstance(ledger, list):
        ledger = []

    adv_type = str(turn_action_decision.get("advancement_type", ""))
    adv_goal = str(turn_action_decision.get("advancement_goal", "")).strip()
    if adv_type == "FORCE_UNANSWERED_QUESTION" and adv_goal:
        exists = next(
            (
                x
                for x in ledger
                if str(x.get("question_text", "")).strip() == adv_goal and x.get("status") in {"open", "warned"}
            ),
            None,
        )
        if not exists:
            q_keywords = [w for w in re.findall(r"[\u4e00-\u9fa5]{2,}|[A-Za-z]{3,}", adv_goal) if len(w) >= 2][:8]
            ledger.append(
                {
                    "question_text": adv_goal,
                    "question_keywords": q_keywords,
                    "first_asked_round": round_index,
                    "times_unanswered": 0,
                    "status": "open",
                }
            )

    session["burden_ledger"] = ledger

    argument_ledger = session.get("argument_ledger", {})
    items = argument_ledger.get("items", {}) if isinstance(argument_ledger, dict) else {}

    if isinstance(items, dict) and active_argument_id in items:
        item = items[active_argument_id]
        item["introduced"] = True
        item["expanded_count"] = int(item.get("expanded_count", 0)) + 1
        item["last_round"] = round_index

        chain_steps = item.get("chain_steps") if isinstance(item.get("chain_steps"), list) else []
        advancement_substance_ok = bool(self_check_report.get("advancement_substance_ok"))
        closed_questions = [
            str(x.get("question_text", "")).strip()
            for x in ledger
            if isinstance(x, dict) and x.get("status") == "closed_for_nonresponse" and str(x.get("question_text", "")).strip()
        ]
        has_soft_close = any(
            any(k in (response_text or "") for k in re.findall(r"[\u4e00-\u9fa5]{2,}|[A-Za-z]{3,}", q)[:3]) for q in closed_questions
        )
        if chain_steps and (advancement_substance_ok or has_soft_close):
            cursor = int(item.get("chain_cursor", 0) or 0)
            if cursor < len(chain_steps) - 1:
                item["chain_cursor"] = cursor + 1
            else:
                item["chain_done"] = True

        if self_check_report.get("directly_answered_opponent"):
            item["defended_count"] = int(item.get("defended_count", 0)) + 1

    txt = response_text or ""
    for _, item in items.items():
        claim = str(item.get("claim", ""))
        kws = [w for w in re.findall(r"[\u4e00-\u9fa5]{2,}|[A-Za-z]{3,}", claim) if len(w) >= 2]
        if kws and any(k in txt for k in kws[:3]):
            item["introduced"] = True

    session["argument_ledger"] = {"items": items}


def _build_session_context(session: Dict[str, Any], active_argument_id: str, compact: bool = True) -> Dict[str, Any]:
    opening_case = session.get("opening_case", {}) if isinstance(session.get("opening_case"), dict) else {}
    argument_ledger = session.get("argument_ledger", {}) if isinstance(session.get("argument_ledger"), dict) else {}
    burden_ledger = session.get("burden_ledger", []) if isinstance(session.get("burden_ledger"), list) else []

    active_arg: Dict[str, Any] = {}
    items = argument_ledger.get("items", {}) if isinstance(argument_ledger, dict) else {}
    if isinstance(items, dict) and active_argument_id in items:
        active_arg = items[active_argument_id]

    chain_step: Dict[str, Any] = {}
    if isinstance(active_arg, dict):
        chain_steps = active_arg.get("chain_steps") if isinstance(active_arg.get("chain_steps"), list) else []
        cursor = int(active_arg.get("chain_cursor", 0) or 0)
        if chain_steps:
            cursor = max(0, min(cursor, len(chain_steps) - 1))
            chain_step = chain_steps[cursor]

    context = {
        "opening_case": opening_case,
        "argument_ledger": argument_ledger,
        "burden_ledger": burden_ledger,
        "recent_strategies": list(session.get("recent_strategies") or []),
        "active_argument_id": active_argument_id,
        "active_argument_claim": active_arg.get("claim", "") if isinstance(active_arg, dict) else "",
        "active_argument_payload": _compact_argument_payload(active_arg.get("payload", {})) if isinstance(active_arg, dict) else {},
        "active_argument_chain_step": chain_step,
    }
    if not compact:
        return context

    context["opening_case"] = _compact_opening_case_for_context(opening_case)
    context["argument_ledger"] = _compact_argument_ledger_for_context(argument_ledger)
    context["burden_ledger"] = _compact_burden_ledger_for_context(burden_ledger)
    context["recent_strategies"] = [str(x).strip() for x in list(session.get("recent_strategies") or []) if str(x).strip()][-8:]
    return context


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

        updated = False
        if not isinstance(session.get("opening_case"), dict) or not session.get("opening_case"):
            opening_case = _normalize_opening_case(
                _extract_opening_case(payload),
                topic=str(session.get("topic", "")).strip(),
                side=str(session.get("side", "")).strip(),
            )
            if opening_case:
                session["opening_case"] = opening_case
                session["argument_ledger"] = _init_argument_ledger(opening_case)
                updated = True

        upgraded_ledger, changed = _upgrade_argument_ledger_shape(
            session.get("argument_ledger", {}),
            session.get("opening_case", {}),
        )
        if changed:
            session["argument_ledger"] = upgraded_ledger
            updated = True

        if updated:
            session["updated_at"] = int(time.time())
            write_json(str(path), session)
        return session, path

    topic = str(payload.get("topic", "")).strip()
    side = str(payload.get("side", "con")).strip() or "con"
    if not topic:
        raise ValueError("new session requires topic")

    opening_case = _normalize_opening_case(_extract_opening_case(payload), topic=topic, side=side)
    argument_ledger = _init_argument_ledger(opening_case)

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
        "opening_case": opening_case,
        "argument_ledger": argument_ledger,
        "burden_ledger": [],
        "recent_strategies": [],
        "created_at": int(time.time()),
        "updated_at": int(time.time()),
    }
    write_json(str(path), session)
    return session, path


def _refresh_argument_pool(base_dir: Path, session: Dict[str, Any]) -> Dict[str, Any]:
    manifest = prepare_argument_pool(
        base_dir=base_dir,
        topic=str(session.get("topic", "")).strip(),
        side=str(session.get("side", "")).strip(),
        opening_case=session.get("opening_case", {}) if isinstance(session.get("opening_case"), dict) else {},
    )
    session["argument_pool"] = {
        "argument_json_path": manifest.get("argument_path"),
        "selection_manifest_path": manifest.get("manifest_path"),
        "selected_count": int(manifest.get("selected_count", 0) or 0),
        "selected_ids": list(manifest.get("selected_ids") or []),
        "updated_argument_json": bool(manifest.get("updated_argument_json")),
    }
    return manifest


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
    argument_pool_manifest = _refresh_argument_pool(base_dir, session)

    opponent_utterance = str(payload.get("opponent_utterance", "")).strip()
    if not opponent_utterance:
        raise ValueError("interactive turn payload requires opponent_utterance")

    round_index = int(payload.get("round_index", session.get("next_round_index", 1)))
    debate_format = payload.get("debate_format", session.get("debate_format", "free_debate"))

    _update_burden_ledger_on_new_turn(session, opponent_utterance, round_index)
    constraints = _merge_constraints(session.get("constraints"), payload.get("constraints"))
    history_window_messages = _resolve_history_window_messages(constraints)
    compact_session_context = bool(constraints.get("compact_session_context", True))
    active_argument_id = _choose_active_argument_id(session.get("argument_ledger", {}))
    session_context = _build_session_context(session, active_argument_id, compact=compact_session_context)
    constraints_for_model = dict(constraints)
    constraints_for_model["session_context"] = session_context
    target_length = payload.get("target_length", session.get("target_length"))
    tone = payload.get("tone", session.get("tone", "firm"))
    model_history = _truncate_history_for_model(list(session.get("history") or []), history_window_messages)

    turn_input = DebateTurnInput(
        topic=session["topic"],
        side=session["side"],
        round_index=round_index,
        debate_format=debate_format,
        opponent_utterance=opponent_utterance,
        self_last_utterance=session.get("self_last_utterance"),
        history=model_history,
        constraints=constraints_for_model,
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

    _update_ledgers_after_response(
        session=session,
        round_index=round_index,
        response_text=response_text,
        turn_action_decision=turn_action_decision,
        self_check_report=self_check_report,
        active_argument_id=active_argument_id,
    )
    recent = [str(x).strip() for x in list(session.get("recent_strategies") or []) if str(x).strip()]
    recent.extend([str(x).strip() for x in (strategy_used or []) if str(x).strip()])
    mode = str(turn_action_decision.get("turn_action_mode", "")).strip()
    adv_type = str(turn_action_decision.get("advancement_type", "")).strip()
    if mode:
        recent.append(mode)
    if adv_type:
        recent.append(adv_type)
    session["recent_strategies"] = recent[-10:]

    session["history"] = new_history
    session["self_last_utterance"] = response_text
    session["debate_format"] = debate_format
    session["constraints"] = _merge_constraints(session.get("constraints"), payload.get("constraints"))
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
            "model_history_size": len(model_history),
            "model_history_window_messages": history_window_messages,
            "session_context_compact": compact_session_context,
            "self_last_utterance": session["self_last_utterance"],
            "active_argument_id": active_argument_id,
            "active_argument_chain_step": session_context.get("active_argument_chain_step", {}),
            "burden_ledger": session.get("burden_ledger", []),
            "argument_pool": session.get("argument_pool", {}),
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
        "argument_pool_manifest": argument_pool_manifest,
    }

    return output_payload, diagnostics_payload, elapsed_sec, str(session_path)
