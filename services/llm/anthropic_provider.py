"""
Native Anthropic provider using the official SDK.

The `anthropic` package is an optional dependency — it is imported lazily so the
OCR API (and the free Ollama path) need not install it. Install with
`pip install anthropic` and set LLM_PROVIDER=anthropic to use it.
"""
from config.settings import settings
from exceptions.custom_exceptions import ProviderError
from logger import logger


class AnthropicProvider:
    name = "anthropic"

    def __init__(self):
        try:
            import anthropic
        except ImportError:
            raise ProviderError(
                "LLM_PROVIDER=anthropic requires the 'anthropic' package. "
                "Install it with: pip install anthropic"
            )
        if not settings.ANTHROPIC_API_KEY:
            raise ProviderError("ANTHROPIC_API_KEY is not set.")
        self._client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        self.model = settings.ANTHROPIC_MODEL

    async def generate_json(self, *, system: str, user: str, json_schema: dict) -> str:
        try:
            # output_config.format with a json_schema constrains the response to
            # valid JSON matching the schema (supported on Opus 4.8 / Sonnet 4.6
            # / Haiku 4.5). The first text block is the JSON payload.
            response = await self._client.messages.create(
                model=self.model,
                max_tokens=settings.ANALYZE_MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": json_schema}},
            )
        except Exception as e:
            logger.error(f"Anthropic request failed: {e}")
            raise ProviderError(f"Anthropic request failed: {e}")

        for block in response.content:
            if getattr(block, "type", None) == "text":
                return block.text
        raise ProviderError("Anthropic response contained no text block.")
