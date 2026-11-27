import httpx
import pytest
import respx

from app.config import Settings
from app.prompts.analysis_prompt import schema_description
from app.schemas import LLMOutput, normalize_llm_payload
from app.services.analysis_service import AnalysisService
from app.services.llm_service import (
    ChatCompletionsClient,
    GeminiClient,
    estimate_cost,
    get_llm_client,
)
from app.exceptions import LLMError


JSON = '{"brand":{"name":"Acme","category":"Software","summary":"Tools"},"competitor_analysis":{"brand_overview":"Acme","main_products_services":[],"competitors":[],"strengths":[],"opportunities":[]},"target_search_queries":[{"query":"q1","platforms":["Google"],"intent":"Service Search","business_relevance":"r","target_audience":"a"},{"query":"q2","platforms":["Facebook"],"intent":"Business Discovery","business_relevance":"r","target_audience":"a"},{"query":"q3","platforms":["Instagram"],"intent":"Inspiration","business_relevance":"r","target_audience":"a"},{"query":"q4","platforms":["LinkedIn"],"intent":"B2B Search","business_relevance":"r","target_audience":"a"},{"query":"q5","platforms":["X"],"intent":"Service Discovery","business_relevance":"r","target_audience":"a"}],"seo_improvements":{"primary_keyword":"Acme","secondary_keywords":[],"long_tail_keywords":[],"business_keywords":[],"recommended_title":"Acme","title_notes":"","meta_description":"Acme","supporting_content":[{"type":"faq","rationale":"Answers common questions"}]},"top_services":[{"name":"Hosting","description":"d","target_industry":"i","target_customer":"c","main_benefit":"b","source":"website"}],"target_audience":{"primary_audience":[],"secondary_audience":[],"industries":[],"business_types":[],"customer_profiles":[],"geographic_focus":null,"customer_needs":[],"customer_challenges":[],"customer_interests":[],"recommended_marketing_segments":[]}}'


def _payload() -> dict:
    return {
        "brand": {"name": "Acme", "category": "Software", "summary": "Tools"},
        "competitor_analysis": {
            "brand_overview": "Acme",
            "main_products_services": [],
            "competitors": [],
            "strengths": [],
            "opportunities": [],
        },
        "target_search_queries": [
            {"query": "q1", "platforms": ["Google"], "intent": "Service Search", "business_relevance": "r", "target_audience": "a"},
            {"query": "q2", "platforms": ["Facebook"], "intent": "Business Discovery", "business_relevance": "r", "target_audience": "a"},
            {"query": "q3", "platforms": ["Instagram"], "intent": "Inspiration", "business_relevance": "r", "target_audience": "a"},
            {"query": "q4", "platforms": ["LinkedIn"], "intent": "B2B Search", "business_relevance": "r", "target_audience": "a"},
            {"query": "q5", "platforms": ["twitter"], "intent": "Service Discovery", "business_relevance": "r", "target_audience": "a"},
        ],
        "seo_improvements": {
            "primary_keyword": "Acme",
            "secondary_keywords": [],
            "long_tail_keywords": [],
            "business_keywords": [],
            "recommended_title": "Acme",
            "title_notes": "",
            "meta_description": "Acme tools for teams.",
            "supporting_content": [
                {"type": "faq", "rationale": "Improving SERP visibility."},
                {"type": "blog", "rationale": "Captures long-tail traffic."},
            ],
        },
        "top_services": [
            {
                "name": "Hosting",
                "description": "d",
                "target_industry": "i",
                "target_customer": "c",
                "main_benefit": "b",
                "source": "website",
            }
        ],
        "target_audience": {
            "primary_audience": [],
            "secondary_audience": [],
            "industries": [],
            "business_types": [],
            "customer_profiles": [],
            "geographic_focus": None,
            "customer_needs": [],
            "customer_challenges": [],
            "customer_interests": [],
            "recommended_marketing_segments": [],
        },
    }


def test_estimate_cost_is_zero_for_free_tier_candidates() -> None:
    assert estimate_cost("openai/gpt-oss-20b", 3064, 1780) == 0.0
    assert estimate_cost("openai/gpt-oss-120b", 3064, 1780) == 0.0
    assert estimate_cost("gemini-3.5-flash-lite", 3064, 1780) == 0.0
    assert estimate_cost("openrouter/free", 3064, 1780) == 0.0


def test_estimate_cost_supports_paid_tier_registry() -> None:
    assert estimate_cost("openai/gpt-oss-120b", 3064, 1780, "paid_tier") == pytest.approx(0.0015276)
    assert estimate_cost("gemini-3.5-flash-lite", 3064, 1780, "paid_tier") == pytest.approx(0.0053692)


def test_missing_supporting_content_title_is_accepted() -> None:
    output = AnalysisService._validate(_payload())
    assert output.seo_improvements.supporting_content[0].title == "Faq"
    assert output.seo_improvements.supporting_content[1].title == "Blog"
    assert {p for q in output.target_search_queries for p in q.platforms} == {
        "Google",
        "Facebook",
        "Instagram",
        "LinkedIn",
        "X",
    }


def test_wrapped_analysis_envelope_is_unwrapped() -> None:
    wrapped = {"success": True, "brand": {"name": "Acme"}, "analysis": _payload()}
    data = normalize_llm_payload(wrapped)
    LLMOutput.model_validate(data)


@pytest.mark.asyncio
@respx.mock
async def test_gemini_uses_json_mime_without_provider_schema() -> None:
    route = respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": JSON}]}}],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 34},
            },
        )
    )
    result = await GeminiClient(
        Settings(gemini_api_key="test", llm_model="gemini-3.5-flash-lite")
    ).generate_json("system", "user", schema_description())
    assert route.called
    request_payload = route.calls[0].request.content
    assert b"application/json" in request_payload
    assert b"responseJsonSchema" not in request_payload
    assert b"responseSchema" not in request_payload
    assert b"supporting_content" in request_payload
    assert result.data["brand"]["name"] == "Acme"
    assert (result.input_tokens, result.output_tokens) == (12, 34)


@pytest.mark.asyncio
@respx.mock
async def test_groq_and_openrouter_use_json_object_mode() -> None:
    route = respx.post("https://api.groq.com/openai/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "model": "llama",
                "choices": [{"message": {"content": JSON}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 20},
            },
        )
    )
    result = await ChatCompletionsClient(
        Settings(groq_api_key="test", llm_model="llama"),
        "groq",
        "https://api.groq.com/openai/v1/chat/completions",
        "test",
    ).generate_json("system", "user", schema_description())
    assert route.called
    assert b"json_object" in route.calls[0].request.content
    assert b"json_schema" not in route.calls[0].request.content
    assert result.provider_model == "llama"
    assert isinstance(
        get_llm_client(Settings(openrouter_api_key="test", llm_provider="openrouter")),
        ChatCompletionsClient,
    )


@pytest.mark.asyncio
@respx.mock
async def test_provider_400_exposes_safe_provider_reason() -> None:
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
    ).mock(
        return_value=httpx.Response(
            400, json={"error": {"message": "request rejected"}}
        )
    )
    client = GeminiClient(
        Settings(
            gemini_api_key="test",
            llm_model="gemini-3.5-flash-lite",
            llm_max_retries=0,
        )
    )
    with pytest.raises(LLMError, match="request rejected"):
        await client.generate_json("system", "user", schema_description())
