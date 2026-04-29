import json
from pathlib import Path

from debate_closing_system.agents.drafting_agent import DraftingAgent
from debate_closing_system.agents.narrative_construction_agent import NarrativeConstructionAgent
from debate_closing_system.agents.record_consolidation_agent import RecordConsolidationAgent
from debate_closing_system.agents.review_compression_agent import ReviewCompressionAgent
from debate_closing_system.agents.win_assessment_agent import WinAssessmentAgent
from debate_closing_system.pipeline.closing_pipeline import ClosingPipeline
from debate_closing_system.pipeline.validators import ClosingValidator
from debate_closing_system.utils.model_factory import create_llm_client
from debate_closing_system.utils.runtime_config import ModelRuntimeConfig, load_runtime_config


def build_pipeline(config: ModelRuntimeConfig) -> ClosingPipeline:
    llm_client = create_llm_client(config)
    model_name = config.model_name
    temperature = config.temperature
    max_tokens = config.max_tokens
    return ClosingPipeline(
        record_agent=RecordConsolidationAgent(
            llm_client, model_name=model_name, temperature=temperature, max_tokens=max_tokens
        ),
        win_agent=WinAssessmentAgent(
            llm_client, model_name=model_name, temperature=temperature, max_tokens=max_tokens
        ),
        narrative_agent=NarrativeConstructionAgent(
            llm_client, model_name=model_name, temperature=temperature, max_tokens=max_tokens
        ),
        drafting_agent=DraftingAgent(
            llm_client, model_name=model_name, temperature=temperature, max_tokens=max_tokens
        ),
        review_agent=ReviewCompressionAgent(
            llm_client, model_name=model_name, temperature=temperature, max_tokens=max_tokens
        ),
        validator=ClosingValidator(),
    )


def main() -> None:
    config = load_runtime_config("model_config.json")
    input_path = Path(config.input_path)
    output_path = Path(config.output_path)
    data = json.loads(input_path.read_text(encoding="utf-8-sig"))

    pipeline = build_pipeline(config)
    result = pipeline.run(data)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Provider: {config.provider}")
    print(f"Model: {config.model_name}")
    print(f"Pipeline finished. Output written to: {output_path.resolve()}")


if __name__ == "__main__":
    main()
