"""Select the LLM provider from settings."""
from config.settings import settings
from exceptions.custom_exceptions import ProviderError
from logger import logger


def build_provider():
    """Instantiate the configured provider. Raises ProviderError on bad config."""
    provider = settings.LLM_PROVIDER.lower()
    if provider == "openai_compatible":
        from services.llm.openai_compatible_provider import OpenAICompatibleProvider
        logger.info(f"Using OpenAI-compatible LLM provider at {settings.LLM_BASE_URL}")
        return OpenAICompatibleProvider()
    if provider == "anthropic":
        from services.llm.anthropic_provider import AnthropicProvider
        logger.info("Using Anthropic LLM provider")
        return AnthropicProvider()
    raise ProviderError(
        f"Unknown LLM_PROVIDER '{settings.LLM_PROVIDER}'. "
        "Use 'openai_compatible' or 'anthropic'."
    )
