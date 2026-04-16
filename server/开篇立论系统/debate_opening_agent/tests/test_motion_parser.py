from app.models.debate import OpeningStatementInput
from app.modules.motion_parser import motion_parser


class FakeClient:
    def generate_json(self, module_name, system_prompt, user_prompt, json_schema):  # noqa: D401
        _ = (system_prompt, user_prompt, json_schema)
        if module_name == "motion_parser":
            return {
                "motion_type": "comparative",
                "keywords": ["努力", "选择", "重要"],
                "key_phrases": ["努力比选择更重要"],
                "ambiguities": ["重要的标准"],
                "core_clash": "谁更具有普遍决定性",
                "opponent_paths": ["路径1", "路径2", "路径3"],
            }
        raise AssertionError("unexpected module")


def test_motion_parser_returns_required_fields() -> None:
    data = OpeningStatementInput(motion="努力比选择更重要", side="pro")
    parsed = motion_parser(data, client=FakeClient())
    assert parsed.motion_type in {"comparative", "mixed", "value"}
    assert len(parsed.keywords) >= 1
    assert isinstance(parsed.ambiguities, list)
    assert len(parsed.opponent_paths) == 3
