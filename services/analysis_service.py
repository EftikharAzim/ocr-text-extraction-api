"""
Structured document extraction: OCR text in, schema-validated JSON out.

Boundary like OCRService — the rest of the app does not know which LLM provider
is behind it. The provider is built lazily on first use so importing this module
(and starting the app) never requires an LLM to be configured or reachable.
"""
import hashlib
import json
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import List, Optional

from pydantic import ValidationError

from exceptions.custom_exceptions import AnalysisError
from logger import logger
from models.analysis import get_schema_model
from utils import metrics
from utils.cache import build_cache

_SYSTEM_PROMPT = (
    "You are a precise document-data extraction engine. Extract the requested "
    "fields from the document text into a single JSON object matching the given "
    "JSON Schema.\n"
    "Rules:\n"
    "- Use null for any field that is not present in the document. Never guess, "
    "infer, or invent a value that is not written in the text.\n"
    "- Copy values exactly as written. Do not reformat numbers or dates.\n"
    "- Return ONLY the JSON object, with no surrounding prose or code fences."
)


@dataclass
class AnalysisResult:
    data: dict
    provider: str
    model: str
    processing_time_ms: int
    cache_hit: bool = False


class AnalysisService:
    def __init__(self):
        self._provider = None
        self.cache = build_cache()

    @property
    def provider(self):
        # Lazy: only build (and import the SDK / read keys) on first real use.
        if self._provider is None:
            from services.llm.factory import build_provider
            self._provider = build_provider()
        return self._provider

    @staticmethod
    def _build_user_prompt(text: str, schema_name: str, json_schema: dict,
                           blocks: Optional[List[dict]]) -> str:
        parts = [
            f"Document type: {schema_name}",
            "JSON Schema:",
            json.dumps(json_schema),
            "Document text:",
            text,
        ]
        if schema_name == "bank_statement":
            parts.append(
                "Extract only visible transaction rows in page order. Exclude opening and closing "
                "balance summaries, headers and totals. Keep debit and credit in their printed "
                "columns. Leave uncertain columns null. Do not calculate a running balance."
            )
        if blocks:
            # Keep full OCR text and add layout only when it fits the prompt budget.
            layout = json.dumps(blocks, ensure_ascii=False)
            if len(layout) > 6000:
                return "\n\n".join(parts)
            parts.append("Detected text blocks (with pixel positions):")
            parts.append(layout)
        return "\n\n".join(parts)

    async def analyze(self, text: str, schema_name: str,
                      blocks: Optional[List[dict]] = None) -> AnalysisResult:
        model_cls = get_schema_model(schema_name)
        if model_cls is None:
            raise AnalysisError(f"Unknown schema '{schema_name}'")

        json_schema = model_cls.model_json_schema()
        provider = self.provider

        user_prompt = self._build_user_prompt(text, schema_name, json_schema, blocks)
        prompt_input = json.dumps([_SYSTEM_PROMPT, user_prompt], ensure_ascii=False)
        cache_key = ":".join([
            "analyze",
            hashlib.sha256(prompt_input.encode("utf-8")).hexdigest(),
            schema_name.lower(),
            provider.name,
            provider.model,
        ])
        cached = await self.cache.get(cache_key)
        if cached is not None:
            metrics.record_cache_hit()
            return AnalysisResult(
                data=cached["data"], provider=cached["provider"],
                model=cached["model"], processing_time_ms=cached["processing_time_ms"],
                cache_hit=True,
            )
        metrics.record_cache_miss()

        start = time.time()
        raw = await provider.generate_json(
            system=_SYSTEM_PROMPT, user=user_prompt, json_schema=json_schema
        )
        processing_time_ms = int((time.time() - start) * 1000)

        data = self._parse_and_validate(raw, model_cls)
        logger.info(
            f"Extraction complete: schema={schema_name}, provider={provider.name}, "
            f"model={provider.model}, time={processing_time_ms}ms"
        )

        await self.cache.put(cache_key, {
            "data": data, "provider": provider.name,
            "model": provider.model, "processing_time_ms": processing_time_ms,
        })
        return AnalysisResult(
            data=data, provider=provider.name, model=provider.model,
            processing_time_ms=processing_time_ms,
        )

    @staticmethod
    def _parse_and_validate(raw: str, model_cls) -> dict:
        text = raw.strip()
        # Tolerate models that wrap JSON in ```json fences despite instructions.
        if text.startswith("```"):
            text = text.split("```", 2)[1]
            if text.startswith("json"):
                text = text[4:]
            text = text.strip()
        try:
            payload = json.loads(text, parse_float=Decimal)
        except json.JSONDecodeError as e:
            raise AnalysisError("LLM returned invalid JSON", details=str(e))
        try:
            validated = model_cls.model_validate(payload)
        except ValidationError as e:
            raise AnalysisError("Extraction did not match schema", details=str(e))
        return validated.model_dump(mode="json")
