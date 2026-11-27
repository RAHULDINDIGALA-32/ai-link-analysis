import json
import time

from app.config import Settings, get_settings
from app.exceptions import LLMInvalidOutput
from app.prompts.analysis_prompt import PROMPT_VERSION, build_prompts, schema_description
from app.schemas import Analysis, Brand, LLMOutput, Meta, SuccessResponse, normalize_llm_payload
from app.services.competitor_service import post_process
from app.services.llm_service import LLMClient, estimate_cost, get_llm_client
from app.services.website_extractor import WebsiteExtractor
from app.utils.cache import TTLCache
from app.utils.validators import normalize_url


class AnalysisService:
    def __init__(self, settings: Settings | None = None, llm: LLMClient | None = None, extractor: WebsiteExtractor | None = None):
        self.settings = settings or get_settings()
        self.llm = llm or get_llm_client(self.settings)
        self.extractor = extractor or WebsiteExtractor(self.settings)
        self.cache = TTLCache(self.settings.cache_ttl_seconds)

    @staticmethod
    def _validate(data: dict) -> LLMOutput:
        data = normalize_llm_payload(data)
        try:
            analysis = LLMOutput.model_validate(data)
        except Exception as exc:
            raise LLMInvalidOutput("LLM output did not match the response schema", str(exc)) from exc
        if len(analysis.target_search_queries) != 5:
            raise LLMInvalidOutput("LLM output must contain exactly five search queries")
        if len(analysis.top_services) > 5:
            raise LLMInvalidOutput("LLM output must contain at most five services")
        platforms = {platform for query in analysis.target_search_queries for platform in query.platforms}
        if platforms != {"Google", "Facebook", "Instagram", "LinkedIn", "X"}:
            raise LLMInvalidOutput("Search queries must cover all supported platforms")
        title = analysis.seo_improvements.recommended_title
        if len(title) > 60 or len(analysis.seo_improvements.meta_description) > 160:
            raise LLMInvalidOutput("SEO title or meta description is too long")
        return analysis

    async def analyze(self, url: str, bypass_cache: bool = False) -> SuccessResponse:
        normalized = normalize_url(url)
        key = f"{normalized}|{self.settings.llm_provider}|{self.settings.llm_model}|{PROMPT_VERSION}"
        if not bypass_cache and (cached := self.cache.get(key)):
            return cached.model_copy(update={"meta": cached.meta.model_copy(update={"cached": True})})
        started = time.perf_counter()
        content = await self.extractor.extract(normalized)
        system, user = build_prompts(content)
        result = await self.llm.generate_json(system, user, schema_description())
        try:
            output = self._validate(result.data)
        except LLMInvalidOutput as error:
            details = error.details or error.message
            repair = (
                "Repair this JSON so every supporting_content item has type, title, and rationale. "
                f"Validation error: {details}\nJSON: {json.dumps(result.data, default=str)}"
            )
            repaired = await self.llm.generate_json(system, repair, schema_description())
            output = self._validate(repaired.data)
            result = repaired
        analysis = post_process(Analysis.model_validate(output.model_dump(exclude={"brand"})), content.final_url, content.title)
        brand = output.brand
        if not brand.name:
            brand = Brand(name=content.title, summary=content.meta_description)
        notes = ["competitors are AI-generated suggestions, not verified research"]
        if len(analysis.top_services) < 5:
            notes.append("fewer than five services were returned because fewer were clearly supported by the website content")
        response = SuccessResponse(website=content.final_url, brand=brand, analysis=analysis, meta=Meta(model=result.provider_model or self.settings.llm_model, provider=self.settings.llm_provider, prompt_version=PROMPT_VERSION, latency_ms=int((time.perf_counter() - started) * 1000), input_tokens=result.input_tokens, output_tokens=result.output_tokens, estimated_cost_usd=estimate_cost(result.provider_model or self.settings.llm_model, result.input_tokens, result.output_tokens, self.settings.llm_pricing_tier), pricing_tier=self.settings.llm_pricing_tier, content_quality=content.content_quality, notes=notes))
        self.cache.set(key, response)
        return response
