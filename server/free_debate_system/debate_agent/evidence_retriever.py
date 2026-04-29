from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from .argument_pool_builder import _extract_terms as extract_terms
from .models import DebateState, SituationAnalysis, StrategyCard
from .utils import read_json


class EvidenceRetriever:
    def __init__(self, argument_db_path: str):
        self.argument_db_path = argument_db_path
        self._cache: List[Dict[str, Any]] | None = None
        self._cache_mtime_ns: int | None = None

    def retrieve(
        self,
        state: DebateState,
        analysis: SituationAnalysis,
        selected_cards: List[StrategyCard],
        top_k: int = 2,
    ) -> List[Dict[str, Any]]:
        req = self._aggregate_requirement(selected_cards)
        if not req["need_any_evidence"]:
            return []

        query = self._build_query_text(state, analysis)
        query_terms = self._extract_terms(query)
        opening_evidence = self._from_opening_case(state)
        db_items = self._load_argument_db()

        candidates = opening_evidence + db_items
        scored: List[tuple[float, Dict[str, Any]]] = []
        for item in candidates:
            score = self._score_item(item, query_terms, req)
            if score > 0:
                scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        picked = [self._compact_item(item, score) for score, item in scored[: max(1, top_k)]]

        if req["need_empirical_support"] == "required":
            empirical = [x for x in picked if x.get("type") in {"study", "statistic", "report", "paper"}]
            if empirical:
                picked = empirical[:top_k]
        return picked[:top_k]

    def _load_argument_db(self) -> List[Dict[str, Any]]:
        path = Path(self.argument_db_path)
        mtime_ns = path.stat().st_mtime_ns if path.exists() else None
        if self._cache is None or self._cache_mtime_ns != mtime_ns:
            data = read_json(self.argument_db_path)
            self._cache = [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
            self._cache_mtime_ns = mtime_ns
        return list(self._cache)

    def _from_opening_case(self, state: DebateState) -> List[Dict[str, Any]]:
        opening = state.opening_case if isinstance(state.opening_case, dict) else {}
        items = opening.get("retrieved_evidence", []) if isinstance(opening.get("retrieved_evidence"), list) else []
        out: List[Dict[str, Any]] = []
        for x in items:
            if not isinstance(x, dict):
                continue
            out.append(
                {
                    "id": str(x.get("evidence_id", "")).strip() or str(x.get("id", "")).strip(),
                    "type": str(x.get("type", "")).strip(),
                    "title": str(x.get("title", "")).strip(),
                    "summary": str(x.get("summary", "")).strip(),
                    "content": {"core_statement": str(x.get("core_statement", "")).strip()},
                    "source_info": {
                        "title": str(x.get("source_title", "")).strip(),
                        "year": x.get("source_year"),
                        "url": x.get("source_url"),
                    },
                    "reliability": {"score": float(x.get("reliability_score", 0.0) or 0.0)},
                    "integration_hint": str(x.get("integration_hint", "")).strip(),
                    "_opening_boost": 1.0,
                }
            )
        return out

    def _aggregate_requirement(self, cards: List[StrategyCard]) -> Dict[str, Any]:
        req_emp = "none"
        need_source = False
        need_counterexample = False
        for c in cards:
            er = c.evidence_requirement if isinstance(c.evidence_requirement, dict) else {}
            lvl = str(er.get("need_empirical_support", "none")).lower()
            if lvl == "required":
                req_emp = "required"
            elif lvl == "preferred" and req_emp != "required":
                req_emp = "preferred"
            need_source = need_source or bool(er.get("need_source_check"))
            need_counterexample = need_counterexample or bool(er.get("need_counterexample"))
        need_any = req_emp != "none" or need_source or need_counterexample
        return {
            "need_any_evidence": need_any,
            "need_empirical_support": req_emp,
            "need_source_check": need_source,
            "need_counterexample": need_counterexample,
        }

    def _build_query_text(self, state: DebateState, analysis: SituationAnalysis) -> str:
        parts = [
            state.topic,
            state.active_argument_claim,
            str(state.active_argument_chain_step.get("text", "")) if isinstance(state.active_argument_chain_step, dict) else "",
            analysis.main_clash_point,
            analysis.self_best_advancement_point,
            analysis.opponent_core_claim,
        ]
        return " ".join([str(x).strip() for x in parts if str(x).strip()])

    def _extract_terms(self, text: str) -> List[str]:
        return extract_terms(text, limit=20)

    def _score_item(self, item: Dict[str, Any], query_terms: List[str], req: Dict[str, Any]) -> float:
        text = " ".join(
            [
                str(item.get("title", "")).strip(),
                str(item.get("summary", "")).strip(),
                str((item.get("content") or {}).get("core_statement", "")).strip(),
                " ".join(item.get("usable_claims", []) if isinstance(item.get("usable_claims"), list) else []),
                " ".join(item.get("topic_tags", []) if isinstance(item.get("topic_tags"), list) else []),
                " ".join(item.get("mechanism_tags", []) if isinstance(item.get("mechanism_tags"), list) else []),
                " ".join(item.get("argument_tags", []) if isinstance(item.get("argument_tags"), list) else []),
            ]
        )
        hit = sum(1 for t in query_terms if t and t in text)
        if hit == 0:
            return 0.0

        reliability = float(((item.get("reliability") or {}).get("score", 0.0)) or 0.0)
        source = item.get("source_info") if isinstance(item.get("source_info"), dict) else {}
        has_source = bool(str(source.get("title", "")).strip() or str(source.get("url", "")).strip())
        typ = str(item.get("type", "")).strip().lower()

        score = float(hit) + reliability
        if req["need_empirical_support"] == "required" and typ in {"study", "statistic", "report", "paper"}:
            score += 1.2
        elif req["need_empirical_support"] == "preferred" and typ in {"study", "statistic", "report", "paper"}:
            score += 0.6
        if req["need_source_check"] and has_source:
            score += 0.5
        if req["need_counterexample"] and isinstance(item.get("anti_claims"), list) and item.get("anti_claims"):
            score += 0.4
        score += float(item.get("_opening_boost", 0.0) or 0.0)
        return score

    def _compact_item(self, item: Dict[str, Any], score: float) -> Dict[str, Any]:
        source = item.get("source_info") if isinstance(item.get("source_info"), dict) else {}
        reliability = item.get("reliability") if isinstance(item.get("reliability"), dict) else {}
        return {
            "id": str(item.get("id", "")).strip(),
            "type": str(item.get("type", "")).strip(),
            "title": str(item.get("title", "")).strip(),
            "summary": str(item.get("summary", "")).strip(),
            "core_statement": str((item.get("content") or {}).get("core_statement", "")).strip(),
            "source_title": str(source.get("title", "")).strip(),
            "source_year": source.get("year"),
            "source_url": source.get("url"),
            "reliability_score": float(reliability.get("score", 0.0) or 0.0),
            "integration_hint": str(item.get("integration_hint", "")).strip(),
            "retrieval_score": round(score, 3),
        }
