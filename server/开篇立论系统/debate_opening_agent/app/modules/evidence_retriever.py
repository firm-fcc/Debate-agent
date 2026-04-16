from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.models.debate import CandidateArgument, RetrievedEvidence

TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9_]+")


def _tokens(text: str) -> set[str]:
    return {t.lower() for t in TOKEN_RE.findall(text or "")}


def _join_parts(parts: list[Any]) -> str:
    flat: list[str] = []
    for p in parts:
        if p is None:
            continue
        if isinstance(p, str):
            flat.append(p)
        elif isinstance(p, list):
            flat.extend(str(x) for x in p if x is not None)
        elif isinstance(p, dict):
            flat.extend(str(x) for x in p.values() if x is not None)
        else:
            flat.append(str(p))
    return " ".join(flat)


def _load_argument_library(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def retrieve_evidence_for_arguments(
    motion: str,
    selected_arguments: list[CandidateArgument],
    library_path: str | Path = "config/argument.json",
    max_per_argument: int = 2,
    max_total: int = 6,
) -> list[RetrievedEvidence]:
    """Retrieve matched evidence from local argument library for selected arguments."""
    lib = _load_argument_library(Path(library_path))
    if not lib or not selected_arguments:
        return []

    motion_tokens = _tokens(motion)
    used_ids: set[str] = set()
    results: list[RetrievedEvidence] = []

    for arg in selected_arguments:
        query_text = " ".join(
            [
                arg.claim,
                arg.dimension,
                arg.warrant,
                arg.mechanism,
                " ".join(arg.example_directions),
            ]
        )
        query_tokens = _tokens(query_text) | motion_tokens

        scored: list[tuple[float, dict[str, Any]]] = []
        for item in lib:
            doc_text = _join_parts(
                [
                    item.get("title"),
                    item.get("summary"),
                    item.get("type"),
                    item.get("topic_tags"),
                    item.get("mechanism_tags"),
                    item.get("argument_tags"),
                    item.get("usable_claims"),
                    item.get("content", {}).get("core_statement"),
                ]
            )
            doc_tokens = _tokens(doc_text)
            if not doc_tokens:
                continue
            overlap = len(query_tokens & doc_tokens)
            if overlap == 0:
                continue
            reliability = float(item.get("reliability", {}).get("score", 0.5))
            # Prioritize token overlap, then reliability score.
            score = overlap + reliability * 2.0
            scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        picked = 0
        for score, item in scored:
            evidence_id = str(item.get("id", ""))
            if not evidence_id or evidence_id in used_ids:
                continue
            source = item.get("source_info", {}) or {}
            core_statement = str(item.get("content", {}).get("core_statement", ""))
            retrieved = RetrievedEvidence(
                evidence_id=evidence_id,
                linked_argument_id=arg.id,
                type=str(item.get("type", "unknown")),
                title=str(item.get("title", "")),
                summary=str(item.get("summary", "")),
                core_statement=core_statement,
                source_title=source.get("title"),
                source_year=source.get("year"),
                source_url=source.get("url"),
                reliability_score=item.get("reliability", {}).get("score"),
                relevance_score=round(float(score), 3),
                integration_hint=f"用于支撑论点 {arg.id}（{arg.dimension}）：先给事实，再解释其如何证明“{arg.claim}”。",
            )
            results.append(retrieved)
            used_ids.add(evidence_id)
            picked += 1
            if picked >= max_per_argument or len(results) >= max_total:
                break
        if len(results) >= max_total:
            break
    return results

