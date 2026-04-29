from debate_closing_system.utils.llm_client import DeterministicLLMClient
from debate_closing_system.utils.openai_compatible_client import OpenAICompatibleClient
from debate_closing_system.utils.runtime_config import ModelRuntimeConfig


def create_llm_client(config: ModelRuntimeConfig):
    if config.provider == "deterministic":
        return DeterministicLLMClient()
    if config.provider == "openai_compatible":
        return OpenAICompatibleClient(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout_sec=config.timeout_sec,
            max_retries=config.max_retries,
            retry_backoff_sec=config.retry_backoff_sec,
        )
    raise ValueError(
        "Unsupported provider. Expected one of: ['deterministic', 'openai_compatible']"
    )
