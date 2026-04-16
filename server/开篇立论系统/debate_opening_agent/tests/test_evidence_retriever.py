import json

from app.models.debate import CandidateArgument
from app.modules.evidence_retriever import retrieve_evidence_for_arguments


def test_retrieve_evidence_for_arguments_matches_items(tmp_path) -> None:
    lib = [
        {
            "id": "e1",
            "type": "study",
            "title": "AI反馈可提升写作修订质量",
            "summary": "在学习写作中，AI即时反馈可帮助学生迭代修订。",
            "topic_tags": ["学习", "写作", "AI"],
            "mechanism_tags": ["反馈", "修订"],
            "argument_tags": ["研究"],
            "usable_claims": ["AI反馈提升修订效率"],
            "content": {"core_statement": "通过反馈循环提升写作质量。"},
            "source_info": {"title": "study", "year": 2024, "url": None},
            "reliability": {"score": 0.8, "level": "high"},
        }
    ]
    path = tmp_path / "argument.json"
    path.write_text(json.dumps(lib, ensure_ascii=False), encoding="utf-8")

    selected = [
        CandidateArgument(
            id="A1",
            claim="AI提升写作效率",
            dimension="效率",
            warrant="w",
            mechanism="通过即时反馈降低修改成本",
            example_directions=["写作修订"],
            likely_attack="la",
            rebuttal="rb",
            strength_score=8.0,
        )
    ]

    out = retrieve_evidence_for_arguments(
        motion="大学生在学习和写作过程中应用AI的利大于弊",
        selected_arguments=selected,
        library_path=path,
        max_per_argument=2,
    )
    assert len(out) >= 1
    assert out[0].linked_argument_id == "A1"
    assert out[0].evidence_id == "e1"

