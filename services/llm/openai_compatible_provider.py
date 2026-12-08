"""
Provider for any OpenAI chat-completions-compatible endpoint.

One adapter, many backends — switch by base URL:
  - OpenAI:     https://api.openai.com/v1
  - Groq:       https://api.groq.com/openai/v1      (free tier)
  - OpenRouter: https://openrouter.ai/api/v1        (some free models)
  - Ollama:     http://localhost:11434/v1           (local, free, no key)
  - LM Studio:  http://localhost:1234/v1            (local, free, no key)

Uses httpx (already a project dependency) rather than the openai SDK so no
extra dependency is needed and every compatible backend works uniformly.
"""
import httpx

from config.settings import settings
from exceptions.custom_exceptions import ProviderError
from logger import logger


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self):
        self.base_url = settings.LLM_BASE_URL.rstrip("/")
        self.model = settings.LLM_MODEL
        self._api_key = settings.LLM_API_KEY

    async def generate_json(self, *, system: str, user: str, json_schema: dict) -> str:
        # The schema is embedded in the system prompt and we request json_object
        # mode — the lowest common denominator that works across OpenAI, Groq,
        # Ollama, and OpenRouter. (Native json_schema response_format is not
        # universally supported by compatible servers.)
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0,
            "max_tokens": settings.ANALYZE_MAX_TOKENS,
        }

        try:
            async with httpx.AsyncClient(timeout=settings.LLM_TIMEOUT_SECONDS) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions", headers=headers, json=payload
                )
        except httpx.HTTPError as e:
            logger.error("LLM provider request failed (%s)", type(e).__name__)
            raise ProviderError("Could not reach LLM provider") from e

        if resp.status_code != 200:
            logger.error("LLM provider returned HTTP %s", resp.status_code)
            raise ProviderError(f"LLM provider returned HTTP {resp.status_code}")

        try:
            data = resp.json()
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as e:
            raise ProviderError(f"Unexpected LLM provider response shape: {e}")
