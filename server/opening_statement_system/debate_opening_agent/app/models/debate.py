from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DebateSide = Literal["pro", "con"]
MotionType = Literal["value", "policy", "comparative", "causal", "prediction", "mixed"]


class OpeningStatementInput(BaseModel):
    motion: str = Field(..., description="辩题")
    side: DebateSide = Field(..., description="持方：pro 或 con")


class TopicAnalysis(BaseModel):
    motion_type: MotionType
    keywords: list[str]
    key_phrases: list[str]
    ambiguities: list[str]
    core_clash: str
    opponent_paths: list[str]


class StanceModel(BaseModel):
    side_position: str
    burden_of_proof: list[str]
    unnecessary_burdens: list[str]
    strategic_focus: list[str]
    major_risks: list[str]


class JudgingCriterion(BaseModel):
    criterion_statement: str
    dimensions: list[str]
    explanation: list[str]


class CandidateArgument(BaseModel):
    id: str
    claim: str
    dimension: str
    warrant: str
    mechanism: str
    example_directions: list[str]
    likely_attack: str
    rebuttal: str
    strength_score: float


class FirstSpeech(BaseModel):
    title: str
    speech_text: str
    outline: list[str]


class RetrievedEvidence(BaseModel):
    evidence_id: str
    linked_argument_id: str
    type: str
    title: str
    summary: str
    core_statement: str
    source_title: str | None = None
    source_year: int | None = None
    source_url: str | None = None
    reliability_score: float | None = None
    relevance_score: float
    integration_hint: str


class OpeningStatementResult(BaseModel):
    motion: str
    side: DebateSide
    topic_analysis: TopicAnalysis
    stance_model: StanceModel
    judging_criterion: JudgingCriterion
    candidate_arguments: list[CandidateArgument]
    selected_arguments: list[CandidateArgument]
    retrieved_evidence: list[RetrievedEvidence]
    first_speech: FirstSpeech
