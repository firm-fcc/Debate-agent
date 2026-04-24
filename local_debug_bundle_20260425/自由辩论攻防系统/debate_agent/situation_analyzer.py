from dataclasses import asdict
import re

from .llm_client import LLMClient
from .models import DebateState, SituationAnalysis
from .utils import load_text, render_template


class SituationAnalyzer:
    def __init__(self, llm: LLMClient, system_prompt_path: str, user_prompt_path: str):
        self.llm = llm
        self.system_prompt = load_text(system_prompt_path)
        self.user_template = load_text(user_prompt_path)

    def analyze(self, state: DebateState) -> SituationAnalysis:
        payload = {"debate_state": asdict(state)}
        user_prompt = render_template(self.user_template, payload)
        result = self.llm.generate_json(self.system_prompt, user_prompt)

        recommended_word_budget = result.get("recommended_word_budget", {}) or {}
        word_min = self._safe_int(recommended_word_budget.get("min"), 30)
        word_max = self._safe_int(recommended_word_budget.get("max"), 80)
        if word_max < word_min:
            word_min, word_max = word_max, word_min
        open_burden = self._latest_open_burden(state.burden_ledger)

        explicit_questions = result.get("opponent_explicit_questions", []) or []
        if not explicit_questions:
            explicit_questions = self._extract_explicit_questions(state.opponent_utterance)

        must_answer_items = result.get("must_answer_items", []) or []
        if not must_answer_items:
            must_answer_items = explicit_questions[:2]
        # Must-answer is only valid when burden ledger has an open/warned item.
        if not open_burden:
            must_answer_items = []

        answer_debt_level = (result.get("answer_debt_level") or "LOW").upper()
        if must_answer_items and answer_debt_level == "LOW":
            # Do not aggressively escalate to HIGH only because a question exists.
            # Keep a milder default and escalate by burden ledger pressure.
            answer_debt_level = "MEDIUM"
        answer_debt_level = self._upgrade_debt_by_burden_ledger(answer_debt_level, state.burden_ledger)

        response_obligation = result.get("response_obligation", "BRIEF")
        if must_answer_items and str(response_obligation).upper() == "MINIMAL":
            response_obligation = "BRIEF"

        threat_level = str(result.get("threat_level", "MEDIUM")).upper()
        initiative_opportunity = str(result.get("initiative_opportunity", "MEDIUM")).upper()
        if threat_level == "HIGH" or str(response_obligation).upper() == "FULL":
            if initiative_opportunity == "HIGH":
                initiative_opportunity = "MEDIUM" if threat_level != "HIGH" else "LOW"

        opponent_unanswered_burden = str(result.get("opponent_unanswered_burden", "")).strip()
        if open_burden:
            opponent_unanswered_burden = open_burden
        else:
            # If ledger has history but no open items, clear stale pressure.
            # If ledger is empty, keep model-detected burden so first tracking item can be created.
            if isinstance(state.burden_ledger, list) and len(state.burden_ledger) > 0:
                opponent_unanswered_burden = ""

        return SituationAnalysis(
            state_summary=result.get("state_summary", ""),
            task_type=result.get("task_type", ""),
            opponent_core_claim=result.get("opponent_core_claim", ""),
            claim_type=result.get("claim_type", ""),
            main_clash_point=result.get("main_clash_point", ""),
            opponent_vulnerability=result.get("opponent_vulnerability", ""),
            self_priority=result.get("self_priority", ""),
            threat_level=threat_level,
            novelty_level=result.get("novelty_level", "MEDIUM"),
            urgency_level=result.get("urgency_level", "MEDIUM"),
            response_necessity=result.get("response_necessity", "MEDIUM"),
            recommended_response_mode=result.get("recommended_response_mode", "STANDARD"),
            recommended_max_points=self._safe_int(result.get("recommended_max_points"), 1),
            recommended_word_budget={"min": word_min, "max": word_max},
            response_obligation=response_obligation,
            initiative_opportunity=initiative_opportunity,
            initiative_risk=result.get("initiative_risk", "MEDIUM"),
            self_best_advancement_point=result.get("self_best_advancement_point", ""),
            opponent_unanswered_burden=opponent_unanswered_burden,
            framing_opportunity=result.get("framing_opportunity", "NONE"),
            judge_priority_opportunity=result.get("judge_priority_opportunity", "MEDIUM"),
            opponent_explicit_questions=self._to_str_list(explicit_questions),
            must_answer_items=self._to_str_list(must_answer_items),
            answer_debt_level=answer_debt_level,
        )

    def _safe_int(self, value, default: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def _extract_explicit_questions(self, text: str) -> list[str]:
        if not text:
            return []
        chunks = [c.strip() for c in re.split(r"[？?]", text) if c.strip()]
        questions = []
        for c in chunks:
            # Tightened: only count clear interrogatives, avoid broad triggers like "请/证明".
            if any(k in c for k in ["为什么", "如何", "怎么", "凭什么", "是否", "能否", "吗", "呢"]):
                questions.append(c + "？")
        return questions[:3]

    def _to_str_list(self, value) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(x).strip() for x in value if str(x).strip()]

    def _upgrade_debt_by_burden_ledger(self, current_level: str, burden_ledger) -> str:
        order = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
        level = current_level if current_level in order else "LOW"

        if not isinstance(burden_ledger, list) or not burden_ledger:
            return level

        has_warned = any(isinstance(x, dict) and str(x.get("status", "")).strip() == "warned" for x in burden_ledger)
        has_closed_nonresponse = any(
            isinstance(x, dict) and str(x.get("status", "")).strip() == "closed_for_nonresponse"
            for x in burden_ledger
        )

        if has_closed_nonresponse:
            target = "HIGH"
        elif has_warned:
            target = "MEDIUM"
        else:
            target = level

        return target if order[target] > order[level] else level

    def _latest_open_burden(self, burden_ledger) -> str:
        if not isinstance(burden_ledger, list):
            return ""
        candidates = []
        for x in burden_ledger:
            if not isinstance(x, dict):
                continue
            status = str(x.get("status", "")).strip()
            if status not in {"open", "warned"}:
                continue
            q = str(x.get("question_text", "")).strip()
            if not q:
                continue
            candidates.append((int(x.get("first_asked_round", 0) or 0), q))
        if not candidates:
            return ""
        candidates.sort(key=lambda t: t[0], reverse=True)
        return candidates[0][1]
