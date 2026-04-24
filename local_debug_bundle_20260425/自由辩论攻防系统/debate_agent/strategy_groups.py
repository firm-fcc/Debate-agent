from __future__ import annotations

from typing import Dict, List

FRAME_CONTROL = "FRAME_CONTROL"
REBUT_UNDERCUT = "REBUT_UNDERCUT"
ADVANCEMENT_PRESSURE = "ADVANCEMENT_PRESSURE"
SUMMARY_WEIGHING = "SUMMARY_WEIGHING"

STRATEGY_GROUPS: Dict[str, List[str]] = {
    FRAME_CONTROL: [
        "CLARIFY_DISPUTE_POINT",
        "LIMIT_SCOPE_OF_CLAIM",
        "DEMAND_DEFINITION",
        "DEMAND_CRITERION",
        "LOCK_BURDEN_OF_PROOF",
        "SEPARATE_FACT_VALUE",
    ],
    REBUT_UNDERCUT: [
        "ATTACK_CAUSAL_LINK",
        "RAISE_CONFOUNDER",
        "QUESTION_CAUSAL_DIRECTION",
        "DEMAND_CAUSAL_MECHANISM",
        "PROVIDE_ALTERNATIVE_EXPLANATION",
        "POINT_OUT_BOUNDARY_CONDITION",
        "ATTACK_FALSE_ANALOGY",
        "QUESTION_COMPARABILITY",
        "REPLACE_REFERENCE_CASE",
        "COUNTER_ANALOGY",
        "CHALLENGE_EXPERTISE",
        "QUESTION_EXPERT_CONSENSUS",
        "QUESTION_EXPERT_BIAS",
        "DEMAND_PRIMARY_EVIDENCE",
        "ATTACK_HASTY_GENERALIZATION",
        "ATTACK_ANECDOTAL_EVIDENCE",
        "QUESTION_SAMPLE_BIAS",
        "QUESTION_DATA_METRIC",
        "QUESTION_TEMPORAL_EXTRAPOLATION",
        "ATTACK_OVERSTATED_IMPACT",
        "RAISE_SIDE_EFFECTS",
        "QUESTION_FEASIBILITY",
        "DEMAND_ALTERNATIVE_COMPARISON",
    ],
    ADVANCEMENT_PRESSURE: [
        "PROVE_CHAIN_STEP",
        "REFOCUS_TO_STRONGEST_CLASH",
        "SHIFT_TO_JUDGE_PRIORITY",
        "ADVANCE_CORE_CLAIM",
        "FORCE_UNANSWERED_QUESTION",
        "EXTEND_OUR_IMPACT",
        "BUILD_POSITIVE_ALTERNATIVE",
        "FORCE_DILEMMA",
        "RESPOND_THEN_ADVANCE",
    ],
    SUMMARY_WEIGHING: [
        "SUMMARIZE_UNMET_BURDEN",
    ],
}

STRATEGY_ID_ALIASES: Dict[str, str] = {
    "ATTACK_CAUSAL_CHAIN": "ATTACK_CAUSAL_LINK",
    "SHIFT_JUDGE_STANDARD": "SHIFT_TO_JUDGE_PRIORITY",
}

_ADVANCEMENT_BY_NAME = {
    "PROVE_CHAIN_STEP",
    "ADVANCE_CORE_CLAIM",
    "FORCE_UNANSWERED_QUESTION",
    "EXTEND_OUR_IMPACT",
    "BUILD_POSITIVE_ALTERNATIVE",
    "FORCE_DILEMMA",
    "RESPOND_THEN_ADVANCE",
    "REFOCUS_TO_STRONGEST_CLASH",
    "SHIFT_TO_JUDGE_PRIORITY",
}


def normalize_strategy_name(strategy_name: str | None) -> str | None:
    if not strategy_name:
        return strategy_name
    key = strategy_name.strip()
    return STRATEGY_ID_ALIASES.get(key, key)


def get_group_for_strategy(strategy_id: str, function: str, stage: List[str], tags: List[str]) -> str:
    normalized = normalize_strategy_name(strategy_id) or ""
    for group_id, members in STRATEGY_GROUPS.items():
        if normalized in members:
            return group_id

    stage_set = {s.lower() for s in stage}
    tag_set = {t.lower() for t in tags}
    f = (function or "").lower()

    if f in {"construct"} or normalized in _ADVANCEMENT_BY_NAME or "advance" in tag_set:
        return ADVANCEMENT_PRESSURE

    if f == "summarize" or "weigh" in tag_set or "judge" in tag_set:
        return SUMMARY_WEIGHING

    if f in {"clarify", "frame"}:
        return FRAME_CONTROL

    if "opening" in stage_set and f in {"clarify", "frame"}:
        return FRAME_CONTROL

    return REBUT_UNDERCUT


def is_advancement_group(group_id: str) -> bool:
    return group_id == ADVANCEMENT_PRESSURE


def is_response_group(group_id: str) -> bool:
    return group_id in {FRAME_CONTROL, REBUT_UNDERCUT, SUMMARY_WEIGHING}


def strategy_ids_for_group(group_id: str) -> List[str]:
    return list(STRATEGY_GROUPS.get(group_id, []))
