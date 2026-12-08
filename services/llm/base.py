"""
Provider abstraction for structured extraction.

A provider takes a system prompt, a user prompt, and the JSON Schema of the
desired output, and returns the model's raw JSON string. Validation against a
Pydantic model happens one layer up (AnalysisService) so the contract is the
same for every provider — which is what makes the eval harness provider-agnostic.
"""
from typing import Protocol, runtime_checkable


@runtime_checkable
class LLMProvider(Protocol):
    name: str
    model: str

    async def generate_json(self, *, system: str, user: str, json_schema: dict) -> str:
        """Return the model's response as a raw JSON string (may raise ProviderError)."""
        ...
