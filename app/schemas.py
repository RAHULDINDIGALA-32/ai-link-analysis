from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, HttpUrl
from pydantic import field_validator, model_validator


class LinkAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=2048)


class Brand(BaseModel):
    name: str = ""
    category: str = ""
    summary: str = ""


class Competitor(BaseModel):
    name: str
    website: HttpUrl | None = None
    main_service: str = ""
    target_market: str = ""
    strengths: list[str] = Field(default_factory=list)
    weaknesses_or_gaps: list[str] = Field(default_factory=list)
    source: Literal["ai_generated_suggestion"] = "ai_generated_suggestion"

    @field_validator("website", mode="before")
    @classmethod
    def _normalize_website(cls, v):
        if not v:
            return None
        if isinstance(v, str) and not v.startswith(("http://", "https://")):
            return f"https://{v}"
        return v


class ComparisonRow(BaseModel):
    aspect: str
    your_brand: str = ""
    competitors: dict[str, str] = Field(default_factory=dict)


class CompetitorAnalysisCore(BaseModel):
    brand_overview: str = ""
    main_products_services: list[str] = Field(default_factory=list)
    competitors: list[Competitor] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    opportunities: list[str] = Field(default_factory=list)


class CompetitorAnalysis(CompetitorAnalysisCore):
    comparison_table: list[ComparisonRow] = Field(default_factory=list)


Platform = Literal["Google", "Facebook", "Instagram", "LinkedIn", "X"]


class SearchQuery(BaseModel):
    query: str
    platforms: list[Platform] = Field(default_factory=list)
    intent: str = ""
    business_relevance: str = ""
    target_audience: str = ""


class SupportingContent(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    type: Literal[
        "faq", "blog", "service_page", "industry_page", "location_page", "article"
    ] = "article"
    title: str = Field(
        default="",
        validation_alias=AliasChoices("title", "heading", "name", "topic"),
    )
    rationale: str = ""

    @model_validator(mode="before")
    @classmethod
    def _ensure_title(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        title = value.get("title") or value.get("heading") or value.get("name") or value.get("topic")
        if not title:
            kind = str(value.get("type") or "article").replace("_", " ").title()
            title = kind
        value = {**value, "title": title}
        return value


class SEOImprovements(BaseModel):
    primary_keyword: str = ""
    secondary_keywords: list[str] = Field(default_factory=list)
    long_tail_keywords: list[str] = Field(default_factory=list)
    business_keywords: list[str] = Field(default_factory=list)
    recommended_title: str = ""
    title_notes: str = ""
    meta_description: str = ""
    supporting_content: list[SupportingContent] = Field(default_factory=list)

    @field_validator("recommended_title", mode="before")
    @classmethod
    def _limit_title(cls, value: Any) -> str:
        return _clip_text(value, 60)

    @field_validator("meta_description", mode="before")
    @classmethod
    def _limit_meta_description(cls, value: Any) -> str:
        return _clip_text(value, 160)


class Service(BaseModel):
    name: str
    description: str = ""
    target_industry: str = ""
    target_customer: str = ""
    main_benefit: str = ""
    source: Literal["website", "inferred"] = "inferred"


class TargetAudience(BaseModel):
    primary_audience: list[str] = Field(default_factory=list)
    secondary_audience: list[str] = Field(default_factory=list)
    industries: list[str] = Field(default_factory=list)
    business_types: list[str] = Field(default_factory=list)
    customer_profiles: list[str] = Field(default_factory=list)
    geographic_focus: str | None = None
    customer_needs: list[str] = Field(default_factory=list)
    customer_challenges: list[str] = Field(default_factory=list)
    customer_interests: list[str] = Field(default_factory=list)
    recommended_marketing_segments: list[str] = Field(default_factory=list)


class Analysis(BaseModel):
    competitor_analysis: CompetitorAnalysis
    target_search_queries: list[SearchQuery]
    seo_improvements: SEOImprovements
    top_services: list[Service]
    target_audience: TargetAudience


class Meta(BaseModel):
    model: str = ""
    provider: str = ""
    prompt_version: str = "v1"
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    pricing_tier: Literal["free_tier", "paid_tier"] = "free_tier"
    cached: bool = False
    content_quality: Literal["good", "thin"] = "good"
    notes: list[str] = Field(default_factory=list)


class SuccessResponse(BaseModel):
    success: Literal[True] = True
    website: str
    brand: Brand
    analysis: Analysis
    meta: Meta


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: object | None = None


class ErrorResponse(BaseModel):
    success: Literal[False] = False
    error: ErrorDetail


class LLMOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    brand: Brand = Field(default_factory=Brand)
    competitor_analysis: CompetitorAnalysisCore
    target_search_queries: list[SearchQuery]
    seo_improvements: SEOImprovements
    top_services: list[Service]
    target_audience: TargetAudience


_PLATFORM_ALIASES = {
    "google": "Google",
    "google search": "Google",
    "facebook": "Facebook",
    "instagram": "Instagram",
    "linkedin": "LinkedIn",
    "x": "X",
    "twitter": "X",
    "x (twitter)": "X",
}


def _clip_text(value: Any, limit: int) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    clipped = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.-")
    return clipped or text[:limit].rstrip(" ,;:.-")


def normalize_llm_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Unwrap common envelopes and fill omissions before strict validation."""
    if not isinstance(data, dict):
        return data
    if isinstance(data.get("analysis"), dict):
        data = {
            **data["analysis"],
            **({"brand": data["brand"]} if isinstance(data.get("brand"), dict) else {}),
        }
    elif isinstance(data.get("data"), dict):
        data = data["data"]

    queries = data.get("target_search_queries")
    if isinstance(queries, list):
        normalized_queries = []
        for query in queries:
            if not isinstance(query, dict):
                continue
            platforms = []
            for platform in query.get("platforms") or []:
                mapped = _PLATFORM_ALIASES.get(str(platform).strip().lower())
                platforms.append(mapped or platform)
            normalized_queries.append({**query, "platforms": platforms})
        data = {**data, "target_search_queries": normalized_queries}
    return data
