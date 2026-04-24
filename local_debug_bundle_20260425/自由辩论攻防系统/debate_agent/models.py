from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any


@dataclass
class DebateTurnInput:
    topic: str
    side: str  # "pro" or "con"
    round_index: int
    debate_format: str  # "opening", "free_debate", "closing"
    opponent_utterance: str
    self_last_utterance: Optional[str]
    history: List[Dict[str, str]]
    constraints: Dict[str, Any]
    target_length: Optional[int] = None
    tone: Optional[str] = None


@dataclass
class DebateState:
    topic: str
    side: str
    round_index: int
    debate_format: str
    history: List[Dict[str, str]]
    opponent_main_claims: List[str]
    self_main_claims: List[str]
    unresolved_issues: List[str]
    judge_criteria: List[str]
    resolved_issues: List[str]
    opponent_vulnerabilities: List[str]
    self_vulnerabilities: List[str]
    repeated_points: List[str]
    missed_attacks: List[str]
    recent_strategies: List[str]
    self_last_utterance: Optional[str]
    opponent_utterance: str
    opening_case: Dict[str, Any] = field(default_factory=dict)
    argument_ledger: Dict[str, Any] = field(default_factory=dict)
    burden_ledger: List[Dict[str, Any]] = field(default_factory=list)
    active_argument_id: str = ""
    active_argument_claim: str = ""
    active_argument_payload: Dict[str, Any] = field(default_factory=dict)
    active_argument_chain_step: Dict[str, Any] = field(default_factory=dict)


@dataclass
class StrategyCard:
    strategy_id: str
    name: str
    stage: List[str]
    function: str
    scheme_type: str
    target_component: List[str]
    goal: str
    applicable_when: List[str]
    not_applicable_when: List[str]
    triggers: List[str]
    critical_questions: List[str]
    execution_steps: List[str]
    language_pattern: List[str]
    counter_move_risk: List[str]
    evidence_requirement: Dict[str, Any]
    risks: List[str]
    success_signal: List[str]
    tags: List[str]
    group_id: str = ""


@dataclass
class StrategyCardSummary:
    strategy_id: str
    name: str
    stage: List[str]
    function: str
    scheme_type: str
    target_component: List[str]
    goal: str
    applicable_when: List[str]
    tags: List[str]
    group_id: str


@dataclass
class SituationAnalysis:
    state_summary: str
    task_type: str
    opponent_core_claim: str
    claim_type: str
    main_clash_point: str
    opponent_vulnerability: str
    self_priority: str
    threat_level: str
    novelty_level: str
    urgency_level: str
    response_necessity: str
    recommended_response_mode: str
    recommended_max_points: int
    recommended_word_budget: Dict[str, int]
    response_obligation: str  # "FULL" | "BRIEF" | "MINIMAL"
    initiative_opportunity: str  # "LOW" | "MEDIUM" | "HIGH"
    initiative_risk: str  # "LOW" | "MEDIUM" | "HIGH"
    self_best_advancement_point: str
    opponent_unanswered_burden: str
    framing_opportunity: str  # "NONE" | "MAIN_CLASH" | "JUDGE_CRITERION"
    judge_priority_opportunity: str  # "LOW" | "MEDIUM" | "HIGH"
    opponent_explicit_questions: List[str] = field(default_factory=list)
    must_answer_items: List[str] = field(default_factory=list)
    answer_debt_level: str = "LOW"  # "LOW" | "MEDIUM" | "HIGH"


@dataclass
class TurnActionDecision:
    turn_action_mode: str  # "RESPOND_ONLY" | "RESPOND_THEN_ADVANCE" | "ADVANCE_WITH_BRIEF_RESPONSE" | "PURE_ADVANCE"
    initiative_level: str  # "LOW" | "MEDIUM" | "HIGH"
    should_introduce_new_pressure: bool
    advancement_type: Optional[str]
    advancement_goal: Optional[str]
    response_obligation: str  # "FULL" | "BRIEF" | "MINIMAL"
    rationale: str
    direct_answer_required: bool = False
    must_answer_items: List[str] = field(default_factory=list)


@dataclass
class ResponseBudget:
    response_mode: str  # "SNAP" | "SHORT" | "STANDARD" | "EXPANDED"
    word_min: int
    word_max: int
    max_points: int
    max_sentences: int
    estimated_time_sec: int
    allow_example: bool
    allow_definition: bool
    allow_new_attack_line: bool
    allow_history_recap: bool
    verbosity_penalty: str  # "LOW" | "MEDIUM" | "HIGH"
    budget_reason: str
    turn_action_mode: str
    advancement_slot: bool
    response_share_hint: str  # "FULL" | "BRIEF" | "MINIMAL"
    advancement_share_hint: str  # "NONE" | "LIGHT" | "PRIMARY"


@dataclass
class StrategyDecision:
    candidate_strategies: List[Dict[str, Any]]
    selected_primary_strategy: Optional[str]
    selected_secondary_strategy: Optional[str]
    selected_advancement_strategy: Optional[str]
    selected_secondary_advancement_strategy: Optional[str]
    selection_reason: str
    execution_focus: List[str]
    avoid: List[str]
    candidate_groups: List[Dict[str, Any]] = field(default_factory=list)
    strategy_summary_pool: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class StrategyGroupCandidate:
    group_id: str
    score: float
    reason: str


@dataclass
class StrategyGroupRoutingResult:
    candidate_groups: List[StrategyGroupCandidate]


@dataclass
class ResponsePlan:
    opening_move: str
    direct_response: Optional[str]
    target_points: List[str]
    advancement_move: Optional[str]
    burden_push: Optional[str]
    judge_frame_shift: Optional[str]
    rebuttal_structure: List[str]
    closing_move: str
    avoid: List[str]
    response_track: List[str] = field(default_factory=list)
    advancement_track: List[str] = field(default_factory=list)
    advancement_assertion: Optional[str] = None
    evidence_to_use: List[Dict[str, Any]] = field(default_factory=list)
    evidence_line: Optional[str] = None


@dataclass
class DebateResponse:
    final_text: str
    strategy_used: List[str]
    self_check_report: Optional[Dict[str, Any]] = None
    turn_action_decision: Optional[Dict[str, Any]] = None
