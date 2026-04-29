import json
import re
from typing import Any, Dict, Protocol

from debate_closing_system.utils.estimate_utils import estimate_time_sec_from_text


class LLMClientProtocol(Protocol):
    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model_name: str,
        temperature: float,
        max_tokens: int,
        response_format: str,
    ) -> str:
        ...


class DeterministicLLMClient:
    """A local deterministic client for demo and tests."""

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model_name: str,
        temperature: float,
        max_tokens: int,
        response_format: str,
    ) -> str:
        payload = self._extract_payload(user_prompt)
        if "record_consolidation_agent" in system_prompt:
            result = self._record(payload)
        elif "win_assessment_agent" in system_prompt:
            result = self._win(payload)
        elif "narrative_construction_agent" in system_prompt:
            result = self._narrative(payload)
        elif "drafting_agent" in system_prompt:
            result = self._draft(payload)
        elif "review_compression_agent" in system_prompt:
            result = self._review(payload)
        else:
            raise ValueError("Unknown agent prompt signature")
        return json.dumps(result, ensure_ascii=False)

    @staticmethod
    def _extract_payload(user_prompt: str) -> Dict[str, Any]:
        start = user_prompt.find("{")
        if start < 0:
            raise ValueError("Cannot parse payload from user prompt")

        depth = 0
        in_string = False
        escaped = False
        end = -1
        for i in range(start, len(user_prompt)):
            ch = user_prompt[i]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == "\"":
                    in_string = False
                continue

            if ch == "\"":
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break

        if end < 0:
            raise ValueError("Cannot parse payload from user prompt")
        return json.loads(user_prompt[start : end + 1])

    @staticmethod
    def _safe_list(value: Any) -> list[Any]:
        return value if isinstance(value, list) else []

    def _record(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        topic_assets = payload.get("topic_assets", {})
        opening_assets = payload.get("opening_assets", {})
        process_assets = payload.get("debate_process_assets", {})
        history = self._safe_list(process_assets.get("history"))
        selected_arguments = self._safe_list(opening_assets.get("selected_arguments"))
        core = topic_assets.get("judging_criterion", {}).get("criterion_statement", "")

        major_opponent_claims = []
        major_our_responses = []
        for turn in history:
            speaker = turn.get("speaker")
            text = (turn.get("text") or "").strip()
            if not text:
                continue
            if speaker == topic_assets.get("side"):
                major_our_responses.append(text[:120])
            else:
                major_opponent_claims.append(text[:120])

        clash_ledger = []
        for idx, pair in enumerate(zip(major_opponent_claims[:3], major_our_responses[:3]), start=1):
            opp, ours = pair
            clash_ledger.append(
                {
                    "clash_id": f"clash_{idx}",
                    "opponent_claim": opp,
                    "our_response": ours,
                    "status": "unresolved",
                }
            )

        return {
            "initial_case_map": {
                "side_position": topic_assets.get("stance_model", {}).get("side_position", ""),
                "definitions_used": topic_assets.get("topic_analysis", {}).get("key_phrases", []),
                "judging_standard_used": core,
                "selected_main_arguments": selected_arguments,
                "opening_narrative_line": opening_assets.get("first_speech", {}).get("title", ""),
                "opening_risks": topic_assets.get("stance_model", {}).get("major_risks", []),
            },
            "interaction_case_map": {
                "major_opponent_claims": major_opponent_claims[:6],
                "major_our_responses": major_our_responses[:6],
                "repeated_clashes": [x.get("clash_id") for x in clash_ledger],
                "high_frequency_disputes": topic_assets.get("topic_analysis", {}).get("opponent_paths", [])[:3],
                "turning_points": [history[-1].get("text", "")[:120]] if history else [],
                "agenda_control_status": "contested",
                "strategic_patterns": ["respond_then_reframe"],
            },
            "clash_ledger": clash_ledger,
            "burden_tracking": {
                "our_required_burdens": topic_assets.get("stance_model", {}).get("burden_of_proof", []),
                "opponent_required_burdens": ["证明我方标准不成立"],
                "our_unnecessary_burdens": topic_assets.get("stance_model", {}).get("unnecessary_burdens", []),
                "opponent_unmet_key_burdens": ["未证明其替代方案更优"],
                "our_unmet_risks": topic_assets.get("stance_model", {}).get("major_risks", [])[:1],
            },
            "concession_register": [],
            "unanswered_question_register": [],
            "debate_record_summary": {
                "core_judging_standard": core,
                "our_strongest_surviving_points": selected_arguments[:3],
                "opponent_strongest_surviving_points": major_opponent_claims[:2],
                "our_most_effective_attacks": major_our_responses[:2],
                "opponent_most_effective_attacks": major_opponent_claims[:2],
                "resolved_for_us": [],
                "resolved_for_opponent": [],
                "still_open_but_salient": [x.get("clash_id") for x in clash_ledger],
                "highest_value_closing_targets": [x.get("clash_id") for x in clash_ledger[:2]],
                "dangerous_points_to_avoid": topic_assets.get("stance_model", {}).get("major_risks", [])[:2],
            },
        }

    def _win(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        side = payload.get("topic_assets", {}).get("side", "pro")
        criterion = payload.get("topic_assets", {}).get("judging_criterion", {}).get("criterion_statement", "")
        record = payload.get("record_consolidation_result", {})
        points = self._safe_list(record.get("debate_record_summary", {}).get("our_strongest_surviving_points"))
        failures = self._safe_list(record.get("burden_tracking", {}).get("opponent_unmet_key_burdens"))
        risks = self._safe_list(record.get("debate_record_summary", {}).get("dangerous_points_to_avoid"))
        our_burdens = self._safe_list(record.get("burden_tracking", {}).get("our_required_burdens"))
        clash_ids = [c.get("clash_id", "") for c in self._safe_list(record.get("clash_ledger")) if c.get("clash_id")]

        best_points = points[:3] if points else ["我方在核心判准下完成举证"]
        proven_summary = []
        for idx, point in enumerate(best_points, start=1):
            proven_summary.append(
                {
                    "point_id": f"our_proof_{idx:02d}",
                    "statement": point if isinstance(point, str) else str(point),
                    "why_established": "该点在我方正面机制论证中完成闭环，且未被对方有效推翻。",
                    "linked_clashes": clash_ids[:2],
                    "importance": max(0.6, 1.0 - idx * 0.1),
                    "closing_priority": idx,
                }
            )

        return {
            "win_assessment": {
                "side": side,
                "judging_criterion_applied": criterion,
                "our_best_winning_points": [
                    {"statement": p if isinstance(p, str) else str(p), "why_judge_cares": "直接对应判准"}
                    for p in best_points
                ],
                "opponent_biggest_failures": [
                    {"statement": f if isinstance(f, str) else str(f), "impact": "无法满足裁判最低证明要求"}
                    for f in (failures[:3] or ["未完成关键反驳闭环"])
                ],
                "our_proven_case_summary": proven_summary,
                "our_case_completion_status": {
                    "core_burdens_we_completed": [
                        {
                            "burden": b if isinstance(b, str) else str(b),
                            "completion_reason": "我方已经给出机制、比较与可执行路径，并完成关键回应。",
                        }
                        for b in (our_burdens[:2] or ["证明我方路径在判准下具备更高净收益"])
                    ],
                    "positive_case_strengths": [
                        "核心主张与判准直接对齐",
                        "关键 clash 上形成可比较优势",
                    ],
                    "remaining_soft_spots": [
                        r if isinstance(r, str) else str(r) for r in risks[:2]
                    ],
                },
                "closing_priority_order": [
                    "先给判准",
                    "再做核心 clash 比较",
                    "最后给裁决指令",
                ],
                "best_voter_path": "在统一判准下，我方完成举证且对方关键负担未完成。",
                "dangerous_points_to_avoid": [
                    {"point": r if isinstance(r, str) else str(r)} for r in risks[:2]
                ],
            }
        }

    def _narrative(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        win = payload.get("win_assessment_result", {}).get("win_assessment", {})
        record = payload.get("record_consolidation_result", {})
        clashes = self._safe_list(record.get("clash_ledger"))
        primary = clashes[0].get("clash_id") if clashes else "core_clash"
        secondary = [c.get("clash_id") for c in clashes[1:3]]
        proven_case = self._safe_list(win.get("our_proven_case_summary"))
        must_mention = [p.get("statement", "") for p in proven_case[:3] if isinstance(p, dict) and p.get("statement")]
        if not must_mention:
            must_mention = [p.get("statement") for p in win.get("our_best_winning_points", [])[:3]]

        section_plan = [
            "裁判判准重申",
            f"主争点 {primary} 对比",
            "次争点收束与对方缺口",
            "结论与投票指令",
        ]
        return {
            "closing_narrative_plan": {
                "closing_thesis": "在统一判准下，我方完成关键举证而对方未完成关键负担。",
                "core_interpretive_frame": win.get("judging_criterion_applied", "以可比较影响决策"),
                "narrative_spine": "全场争议应回到同一判准下的完成度比较，而非口号强度比较。",
                "battlefield_reframing_sentence": "这场辩论真正该看的是：谁在同一判准下给出可比较且可落地的证明。",
                "value_elevation": {
                    "question_level_shift": "从单点攻防上升到裁决标准的一致性问题。",
                    "final_significance": "守住一致判准，才能保证辩论裁决具有可复制的公平性。",
                },
                "primary_clash_to_center": {
                    "clash_id": primary,
                    "reason": "该争点直接决定判准下的净收益归属。",
                },
                "secondary_clashes_to_cover": [
                    {"clash_id": clash_id, "reason": "用于补强主线并封堵对方逃逸路径。"}
                    for clash_id in secondary
                ],
                "must_mention_points": must_mention,
                "section_plan": section_plan,
            }
        }

    def _draft(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        plan = payload.get("narrative_construction_result", {}).get("closing_narrative_plan", {})
        wins = payload.get("win_assessment_result", {}).get("win_assessment", {}).get("our_best_winning_points", [])
        constraints = payload.get("constraints", {})

        focus_lines = []
        for item in wins[:3]:
            statement = item.get("statement", "") if isinstance(item, dict) else str(item)
            if statement:
                focus_lines.append(f"第一，我们已经证明：{statement}。")
        if not focus_lines:
            focus_lines = ["第一，我方在核心判准下完成了主要举证责任。"]

        instruction_line = plan.get("battlefield_reframing_sentence") or plan.get(
            "judge_instruction_sentence", "请把票投给完成举证的一方。"
        )
        speech_parts = [
            "各位评委，我们的总结很简单：请用同一判准看谁完成了证明。",
            *focus_lines,
            "第二，对方始终没有补上关键负担，他们的主张停留在断言。",
            "第三，在核心争点上，我方给出可比较、可落地的答案。",
            instruction_line,
            "因此在这场辩论中，应当判我方获胜。",
        ]
        speech_text = "".join(speech_parts)
        target_length = int(constraints.get("target_length", 450) or 450)
        words = len(re.findall(r"\S+", speech_text))
        if words < max(80, target_length // 2):
            speech_text += "我们不仅回应了攻击，更证明了标准、机制与结果的一致性。"
        return {
            "closing_draft": {
                "speech_text": speech_text,
                "tone": constraints.get("tone", "firm"),
                "target_length": target_length,
            }
        }

    def _review(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        constraints = payload.get("constraints", {})
        draft_text = payload.get("drafting_result", {}).get("closing_draft", {}).get("speech_text", "")
        max_time_sec = int(constraints.get("max_time_sec", 90) or 90)
        target_length = int(constraints.get("target_length", 450) or 450)

        speech_text = draft_text.strip()
        words = len(re.findall(r"\S+", speech_text))
        if words > int(target_length * 1.2):
            tokens = re.findall(r"\S+", speech_text)
            speech_text = " ".join(tokens[:target_length])

        estimated_time = estimate_time_sec_from_text(speech_text)
        if estimated_time > max_time_sec:
            tokens = re.findall(r"\S+", speech_text)
            ratio = max_time_sec / max(1, estimated_time)
            keep = max(20, int(len(tokens) * ratio))
            speech_text = " ".join(tokens[:keep])
            estimated_time = estimate_time_sec_from_text(speech_text)

        final_punchline = "请在同一判准下做出唯一合理裁决：我方获胜。"
        if final_punchline not in speech_text:
            speech_text = speech_text + final_punchline
        word_count = len(re.findall(r"\S+", speech_text))

        return {
            "closing_final": {
                "title": "总结陈词",
                "speech_text": speech_text,
                "final_punchline": final_punchline,
                "estimated_time_sec": estimate_time_sec_from_text(speech_text),
                "word_count": word_count,
            },
            "diagnostics": {
                "is_within_time": estimate_time_sec_from_text(speech_text) <= max_time_sec,
                "is_within_target_length": word_count <= int(target_length * 1.2),
            },
        }
