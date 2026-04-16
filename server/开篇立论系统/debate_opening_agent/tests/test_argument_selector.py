from app.models.debate import CandidateArgument, JudgingCriterion
from app.modules.argument_selector import argument_selector


class FakeClient:
    def __init__(self, selected):
        self.selected = selected

    def generate_json(self, module_name, system_prompt, user_prompt, json_schema):  # noqa: D401
        _ = (system_prompt, user_prompt, json_schema)
        if module_name == "argument_selector":
            return {"items": self.selected}
        raise AssertionError("unexpected module")


def _arg(arg_id: str, dim: str, score: float) -> CandidateArgument:
    return CandidateArgument(
        id=arg_id,
        claim=f"{dim}论点",
        dimension=dim,
        warrant="因为机制成立",
        mechanism="具备稳定机制，且能解释多数情境。",
        example_directions=["教育", "职场"],
        likely_attack="这是个例",
        rebuttal="我们论证的是普遍机制",
        strength_score=score,
    )


def test_argument_selector_selects_2_to_3_non_redundant_args() -> None:
    criterion = JudgingCriterion(
        criterion_statement="可控、基础、持续即更重要",
        dimensions=["可控性", "基础性", "持续性"],
        explanation=["e1", "e2", "e3"],
    )
    candidates = [
        _arg("A1", "可控性", 8.0),
        _arg("A2", "基础性", 7.8),
        _arg("A3", "持续性", 8.2),
        _arg("A4", "可控性", 7.0),
    ]
    selected = argument_selector(
        motion="努力比选择更重要",
        side="pro",
        judging_criterion=criterion,
        candidate_arguments=candidates,
        client=FakeClient([x.model_dump() for x in candidates[:3]]),
    )
    assert 2 <= len(selected) <= 3
    assert len({x.dimension for x in selected}) == len(selected)
