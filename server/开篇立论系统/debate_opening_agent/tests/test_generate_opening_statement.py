from app.models.debate import OpeningStatementInput
from app.orchestrator.generate_opening_statement import generate_opening_statement


class FakeClient:
    def generate_json(self, module_name, system_prompt, user_prompt, json_schema):  # noqa: D401
        _ = (system_prompt, user_prompt, json_schema)
        if module_name == "motion_parser":
            return {
                "motion_type": "comparative",
                "keywords": ["学习", "写作", "AI"],
                "key_phrases": ["大学生在学习和写作过程中应用AI的利大于弊"],
                "ambiguities": ["利弊衡量标准"],
                "core_clash": "AI是提升学习质量还是削弱学习能力",
                "opponent_paths": ["路径1", "路径2", "路径3"],
            }
        if module_name == "burden_builder":
            return {
                "side_position": "正方主张AI应用利大于弊",
                "burden_of_proof": ["b1", "b2", "b3"],
                "unnecessary_burdens": ["u1", "u2"],
                "strategic_focus": ["s1", "s2", "s3"],
                "major_risks": ["r1", "r2"],
            }
        if module_name == "criterion_builder":
            return {
                "criterion_statement": "看长期学习增益和可控性",
                "dimensions": ["效率", "能力发展", "风险可控"],
                "explanation": ["e1", "e2", "e3"],
            }
        if module_name == "argument_generator":
            items = []
            for i, d in enumerate(["效率", "能力发展", "风险可控", "公平性"], 1):
                items.append(
                    {
                        "id": f"A{i}",
                        "claim": f"{d}维度我方更优",
                        "dimension": d,
                        "warrant": "w",
                        "mechanism": "m",
                        "example_directions": ["ex"],
                        "likely_attack": "la",
                        "rebuttal": "rb",
                        "strength_score": 8.0,
                    }
                )
            return {"items": items}
        if module_name == "argument_selector":
            selected = []
            for i, d in enumerate(["效率", "能力发展", "风险可控"], 1):
                selected.append(
                    {
                        "id": f"A{i}",
                        "claim": f"{d}维度我方更优",
                        "dimension": d,
                        "warrant": "w",
                        "mechanism": "m",
                        "example_directions": ["ex"],
                        "likely_attack": "la",
                        "rebuttal": "rb",
                        "strength_score": 8.0,
                    }
                )
            return {"items": selected}
        if module_name == "speech_writer":
            return {
                "title": "正方一辩立论",
                "speech_text": "大家好，以下是我方一辩阐释内容。",
                "outline": ["开场", "定义", "标准", "论点", "总结"],
            }
        raise AssertionError("unexpected module")


def test_generate_opening_statement_end_to_end() -> None:
    result = generate_opening_statement(
        OpeningStatementInput(
            motion="大学生在学习和写作过程中应用AI的利大于弊",
            side="pro",
        ),
        client=FakeClient(),
    )
    assert result.motion.startswith("大学生在学习和写作过程中应用AI")
    assert result.side == "pro"
    assert len(result.candidate_arguments) >= 4
    assert 2 <= len(result.selected_arguments) <= 3
    assert isinstance(result.retrieved_evidence, list)
    assert "大家好" in result.first_speech.speech_text
    assert result.first_speech.title

