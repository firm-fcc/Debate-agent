from __future__ import annotations

from dataclasses import asdict
from typing import Dict, List

from .models import DebateState, SituationAnalysis, TurnActionDecision, StrategyGroupCandidate, StrategyGroupRoutingResult
from .strategy_groups import (
    ADVANCEMENT_PRESSURE,
    FRAME_CONTROL,
    REBUT_UNDERCUT,
    SUMMARY_WEIGHING,
    is_advancement_group,
    is_response_group,
)


class StrategyGroupRouter:
    def route(
        self,
        state: DebateState,
        analysis: SituationAnalysis,
        action_decision: TurnActionDecision,
        top_k: int = 3,
    ) -> StrategyGroupRoutingResult:
        scores: Dict[str, float] = {
            FRAME_CONTROL: 0.2,
            REBUT_UNDERCUT: 0.2,
            ADVANCEMENT_PRESSURE: 0.2,
            SUMMARY_WEIGHING: 0.05,
        }
        reasons: Dict[str, List[str]] = {k: [] for k in scores}

        mode = (action_decision.turn_action_mode or "RESPOND_THEN_ADVANCE").upper()
        claim_type = (analysis.claim_type or "").upper()
        debate_format = (state.debate_format or "").lower()

        if mode == "RESPOND_ONLY":
            scores[FRAME_CONTROL] += 0.3
            scores[REBUT_UNDERCUT] += 0.25
            reasons[FRAME_CONTROL].append("本轮以回应为主，框架控制收益更高")
            reasons[REBUT_UNDERCUT].append("本轮以回应为主，拆解反驳应优先进入候选")
        elif mode == "RESPOND_THEN_ADVANCE":
            scores[FRAME_CONTROL] += 0.2
            scores[REBUT_UNDERCUT] += 0.2
            scores[ADVANCEMENT_PRESSURE] += 0.3
            reasons[ADVANCEMENT_PRESSURE].append("本轮需同时推进，推进施压组应进入候选")
        elif mode == "ADVANCE_WITH_BRIEF_RESPONSE":
            scores[ADVANCEMENT_PRESSURE] += 0.45
            scores[FRAME_CONTROL] += 0.12
            scores[REBUT_UNDERCUT] += 0.1
            reasons[ADVANCEMENT_PRESSURE].append("本轮推进优先，应优先召回推进施压组")
        elif mode == "PURE_ADVANCE":
            scores[ADVANCEMENT_PRESSURE] += 0.55
            reasons[ADVANCEMENT_PRESSURE].append("本轮纯推进，应主打推进施压组")

        if "CAUSAL" in claim_type:
            scores[REBUT_UNDERCUT] += 0.3
            reasons[REBUT_UNDERCUT].append("当前是因果型主张，拆解因果链更关键")
        elif any(x in claim_type for x in ["ANALOGY", "COMPARISON", "EXPERT", "STAT", "PREDICTION"]):
            scores[REBUT_UNDERCUT] += 0.2
            reasons[REBUT_UNDERCUT].append("当前对方论证可被结构性反驳，适合 undercut 组")

        if (analysis.framing_opportunity or "NONE").upper() != "NONE":
            scores[FRAME_CONTROL] += 0.2
            reasons[FRAME_CONTROL].append("当前存在框架机会，适合框架控制组")

        if (analysis.judge_priority_opportunity or "MEDIUM").upper() == "HIGH":
            scores[FRAME_CONTROL] += 0.2
            reasons[FRAME_CONTROL].append("裁判优先标准可争夺，框架控制组加权")

        if action_decision.advancement_type:
            scores[ADVANCEMENT_PRESSURE] += 0.25
            reasons[ADVANCEMENT_PRESSURE].append("行动决策已给出推进目标，推进组需保留")

        if isinstance(state.active_argument_chain_step, dict) and str(state.active_argument_chain_step.get("text", "")).strip():
            scores[ADVANCEMENT_PRESSURE] += 0.15
            reasons[ADVANCEMENT_PRESSURE].append("存在可推进的当前链环，推进组价值上升")

        if debate_format == "closing":
            scores[SUMMARY_WEIGHING] += 0.35
            reasons[SUMMARY_WEIGHING].append("结辩阶段适合权重收束与胜负条件晶化")

        ordered = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        picked = [
            StrategyGroupCandidate(
                group_id=group_id,
                score=round(score, 3),
                reason="；".join(reasons[group_id][:2]) or "与当前回合目标匹配",
            )
            for group_id, score in ordered[: max(2, top_k)]
        ]

        picked = self._enforce_mode_constraints(picked, mode, ordered)
        return StrategyGroupRoutingResult(candidate_groups=picked[:top_k])

    def _enforce_mode_constraints(
        self,
        picked: List[StrategyGroupCandidate],
        mode: str,
        ordered: List[tuple[str, float]],
    ) -> List[StrategyGroupCandidate]:
        has_adv = any(is_advancement_group(x.group_id) for x in picked)
        has_resp = any(is_response_group(x.group_id) for x in picked)

        if mode in {"RESPOND_THEN_ADVANCE", "ADVANCE_WITH_BRIEF_RESPONSE", "PURE_ADVANCE"} and not has_adv:
            picked.append(self._from_ordered(ordered, ADVANCEMENT_PRESSURE, "需要保留推进组以满足行动模式"))

        if mode in {"RESPOND_ONLY", "RESPOND_THEN_ADVANCE", "ADVANCE_WITH_BRIEF_RESPONSE"} and not has_resp:
            fallback = FRAME_CONTROL
            picked.append(self._from_ordered(ordered, fallback, "需要保留至少一个回应型策略组"))

        merged: Dict[str, StrategyGroupCandidate] = {}
        for item in picked:
            prev = merged.get(item.group_id)
            if prev is None or item.score > prev.score:
                merged[item.group_id] = item
        return sorted(merged.values(), key=lambda x: x.score, reverse=True)

    def _from_ordered(self, ordered: List[tuple[str, float]], group_id: str, reason: str) -> StrategyGroupCandidate:
        for gid, score in ordered:
            if gid == group_id:
                return StrategyGroupCandidate(group_id=group_id, score=round(score, 3), reason=reason)
        return StrategyGroupCandidate(group_id=group_id, score=0.15, reason=reason)

    def to_dict(self, routing: StrategyGroupRoutingResult) -> Dict[str, List[Dict[str, object]]]:
        return {"candidate_groups": [asdict(x) for x in routing.candidate_groups]}
