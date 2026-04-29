from __future__ import annotations

from app.llm.base import LLMJsonClient
from app.models.debate import OpeningStatementInput, OpeningStatementResult
from app.modules.argument_generator import argument_generator
from app.modules.argument_selector import argument_selector
from app.modules.burden_builder import burden_builder
from app.modules.criterion_builder import criterion_builder
from app.modules.evidence_retriever import retrieve_evidence_for_arguments
from app.modules.motion_parser import motion_parser
from app.modules.speech_writer import speech_writer
from app.validators.input_validator import validate_input


def generate_opening_statement(
    input_data: OpeningStatementInput, client: LLMJsonClient
) -> OpeningStatementResult:
    """Orchestrate workflow for opening-statement generation."""
    validate_input(input_data)
    topic_analysis = motion_parser(input_data=input_data, client=client)
    stance_model = burden_builder(
        motion=input_data.motion,
        side=input_data.side,
        topic_analysis=topic_analysis,
        client=client,
    )
    judging_criterion = criterion_builder(
        motion=input_data.motion,
        side=input_data.side,
        topic_analysis=topic_analysis,
        stance_model=stance_model,
        client=client,
    )
    candidate_arguments = argument_generator(
        motion=input_data.motion,
        side=input_data.side,
        topic_analysis=topic_analysis,
        stance_model=stance_model,
        judging_criterion=judging_criterion,
        client=client,
    )
    selected_arguments = argument_selector(
        motion=input_data.motion,
        side=input_data.side,
        judging_criterion=judging_criterion,
        candidate_arguments=candidate_arguments,
        client=client,
    )
    retrieved_evidence = retrieve_evidence_for_arguments(
        motion=input_data.motion,
        selected_arguments=selected_arguments,
    )
    first_speech = speech_writer(
        motion=input_data.motion,
        side=input_data.side,
        topic_analysis=topic_analysis,
        stance_model=stance_model,
        judging_criterion=judging_criterion,
        selected_arguments=selected_arguments,
        retrieved_evidence=retrieved_evidence,
        client=client,
    )

    return OpeningStatementResult(
        motion=input_data.motion,
        side=input_data.side,
        topic_analysis=topic_analysis,
        stance_model=stance_model,
        judging_criterion=judging_criterion,
        candidate_arguments=candidate_arguments,
        selected_arguments=selected_arguments,
        retrieved_evidence=retrieved_evidence,
        first_speech=first_speech,
    )
