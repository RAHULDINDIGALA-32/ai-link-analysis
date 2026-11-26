import json
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.config import Settings, get_settings
from app.exceptions import LLMError

PRICING = {
    # Official provider pricing, checked 2026-11-21. Prices are USD / 1M tokens.
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50, "source": "https://ai.google.dev/gemini-api/docs/pricing"},
    "gpt-4.1-mini": {"input": 0.40, "output": 1.60, "source": "https://developers.openai.com/api/docs/models/gpt-4.1-mini"},
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    price = PRICING.get(model)
    if not price:
        return 0.0
    return (input_tokens * price["input"] + output_tokens * price["output"]) / 1_000_000


@dataclass
class LLMResult:
    data: dict[str, Any]
    input_tokens: int
    output_tokens: int
    latency_ms: int


class LLMClient(Protocol):
    async def generate_json(self, system: str, user: str, schema: dict) -> LLMResult: ...


class MockLLMClient:
    async def generate_json(self, system: str, user: str, schema: dict) -> LLMResult:
        query_platforms = [["Google"], ["Facebook"], ["Instagram"], ["LinkedIn"], ["X"]]
        data = {
            "competitor_analysis": {"brand_overview": "Analysis based on supplied website content.", "main_products_services": [], "competitors": [], "comparison_table": [], "strengths": [], "opportunities": []},
            "target_search_queries": [{"query": "website services", "platforms": platforms, "intent": "Service Search", "business_relevance": "Find relevant services", "target_audience": "Prospective customers"} for platforms in query_platforms],
            "seo_improvements": {"primary_keyword": "website services", "secondary_keywords": [], "long_tail_keywords": [], "business_keywords": [], "recommended_title": "Website Services | Business Solutions", "title_notes": "Keep the title concise.", "meta_description": "Explore practical website services and business solutions tailored to customer needs and measurable growth.", "supporting_content": []},
            "top_services": [],
            "target_audience": {"primary_audience": [], "secondary_audience": [], "industries": [], "business_types": [], "customer_profiles": [], "geographic_focus": None, "customer_needs": [], "customer_challenges": [], "customer_interests": [], "recommended_marketing_segments": []},
        }
        return LLMResult(data, len(user) // 4, len(json.dumps(data)) // 4, 0)


class OpenAIClient:
    def __init__(self, settings: Settings):
        self.settings = settings

    async def generate_json(self, system: str, user: str, schema: dict) -> LLMResult:
        if not self.settings.openai_api_key:
            raise LLMError("OpenAI API key is not configured")
        started = time.perf_counter()
        payload = {"model": self.settings.llm_model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "response_format": {"type": "json_schema", "json_schema": {"name": "link_analysis", "strict": True, "schema": schema}}}
        try:
            async with httpx.AsyncClient(timeout=self.settings.fetch_timeout_seconds) as client:
                response = await client.post("https://api.openai.com/v1/chat/completions", headers={"Authorization": f"Bearer {self.settings.openai_api_key}"}, json=payload)
                response.raise_for_status()
                body = response.json()
            usage = body.get("usage", {})
            return LLMResult(json.loads(body["choices"][0]["message"]["content"]), usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), int((time.perf_counter() - started) * 1000))
        except (httpx.HTTPError, KeyError, IndexError, json.JSONDecodeError) as exc:
            raise LLMError("LLM provider request failed") from exc


def get_llm_client(settings: Settings | None = None) -> LLMClient:
    settings = settings or get_settings()
    if settings.llm_provider.lower() == "openai":
        return OpenAIClient(settings)
    return MockLLMClient()
