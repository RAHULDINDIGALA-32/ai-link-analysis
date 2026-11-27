import asyncio
import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.config import Settings, get_settings
from app.exceptions import LLMError

logger = logging.getLogger(__name__)

# Dated registry used for estimated_cost_usd. Prices are provider list rates
# as of 2026-11-27. Unknown models report 0.0 rather than a guessed price.
# Token pricing in USD per 1,000,000 (1M) tokens
PRICING = {
    "gemini-3.5-flash-lite": {
        "free_tier": {"input": 0.0, "output": 0.0},
        "paid_tier": {"input": 0.30, "output": 2.50},
        "source": "https://ai.google.dev/gemini-api/docs/pricing",
    },
     "openai/gpt-oss-20b": {
        "free_tier": {"input": 0.0, "output": 0.0},  # Rate-limited developer tier on Groq
        "paid_tier": {"input": 0.075, "output": 0.30},
        "source": "https://console.groq.com/docs/model/openai/gpt-oss-20b",
    },
    "openai/gpt-oss-120b": {
        "free_tier": {
            "input": 0.0,
            "output": 0.0,
        },  # Rate-limited developer tier on Groq
        "paid_tier": {"input": 0.15, "output": 0.60},
        "source": "https://console.groq.com/docs/model/openai/gpt-oss-120b",
    },
    "openrouter/free": {
        "free_tier": {"input": 0.0, "output": 0.0},
        "paid_tier": {
            "input": 0.0,
            "output": 0.0,
        },  # Rate-limited (20 RPM / 50 RPD free; 1,000 RPD with $10+ credit)
        "source": "https://openrouter.ai",
    },
}


# The three models compared for the assignment. Defaults for the app and benchmark.
COMPARISON_MODELS = {
    "gemini": "gemini-3.5-flash-lite",
    "groq": "openai/gpt-oss-20b",
    "openrouter": "openrouter/free",
}

# Benchmark candidates.  Groq intentionally includes both model sizes so the
# recommendation compares speed/cost/quality trade-offs rather than silently
# selecting one model.
BENCHMARK_MODELS = (
    ("gemini", "gemini-3.5-flash-lite"),
    ("groq", "openai/gpt-oss-20b"),
    ("groq", "openai/gpt-oss-120b"),
    ("openrouter", "openrouter/free"),
)


def _schema_skeleton(node: Any) -> Any:
    """Compact example object built from the (ref-free) JSON schema."""
    if "enum" in node:
        return "|".join(str(v) for v in node["enum"])
    if "anyOf" in node:
        non_null = [n for n in node["anyOf"] if n.get("type") != "null"]
        return _schema_skeleton(non_null[0]) if non_null else None
    kind = node.get("type")
    if kind == "object":
        return {k: _schema_skeleton(v) for k, v in node.get("properties", {}).items()}
    if kind == "array":
        return [_schema_skeleton(node.get("items", {}))]
    if kind in ("integer", "number"):
        return 0
    if kind == "boolean":
        return False
    return "string"


def _json_schema_without_refs(schema: dict) -> dict:
    """Inline Pydantic refs so a compact example can be shown in the prompt."""
    definitions = schema.get("$defs", {})

    def visit(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return visit(definitions.get(node["$ref"].rsplit("/", 1)[-1], {}))
            return {
                key: visit(value)
                for key, value in node.items()
                if key not in {"$defs", "$ref"}
            }
        if isinstance(node, list):
            return [visit(item) for item in node]
        return node

    return visit(schema)


def with_output_shape(system: str, schema: dict) -> str:
    skeleton = _schema_skeleton(_json_schema_without_refs(schema))
    return (
        f"{system}\n\nReturn ONLY one JSON object with exactly this structure. "
        "Use these exact key names and nesting. Every key shown must be present. "
        "'a|b' means pick one of those values. Objects stay objects, arrays stay arrays. "
        "Each supporting_content item must include type, title, and rationale:\n"
        f"{json.dumps(skeleton, indent=1)}"
    )


def _price_for_model(model: str) -> dict | None:
    if model in PRICING:
        return PRICING[model]
    for key, price in PRICING.items():
        if key in model:
            return price
    return None


def estimate_cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    pricing_tier: str = "free_tier",
) -> float:
    price = _price_for_model(model)
    if not price or pricing_tier not in {"free_tier", "paid_tier"}:
        return 0.0
    tier_price = price[pricing_tier]
    return (
        input_tokens * tier_price["input"]
        + output_tokens * tier_price["output"]
    ) / 1_000_000


@dataclass
class LLMResult:
    data: dict[str, Any]
    input_tokens: int
    output_tokens: int
    latency_ms: int
    provider_model: str | None = None


class LLMClient(Protocol):
    async def generate_json(
        self, system: str, user: str, schema: dict
    ) -> LLMResult: ...


def _parse_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("provider returned a non-object JSON value")
    return parsed


class MockLLMClient:
    """Deterministic offline client for tests only; never selected by a real provider."""

    async def generate_json(self, system: str, user: str, schema: dict) -> LLMResult:
        source = user.split("<website_content>", 1)[-1].split("</website_content>", 1)[
            0
        ]
        title = next(
            (
                line.split(":", 1)[1].strip()
                for line in source.splitlines()
                if line.startswith("Title:")
            ),
            "Website",
        )
        summary = next(
            (
                line.split(":", 1)[1].strip()
                for line in source.splitlines()
                if line.startswith("Meta description:")
            ),
            "",
        )
        terms = [
            term
            for term in (
                "web design",
                "digital strategy",
                "SEO",
                "content marketing",
                "website development",
            )
            if term.lower() in source.lower()
        ]
        services = [
            {
                "name": term.title(),
                "description": f"{term.title()} identified from the supplied website content.",
                "target_industry": "Not stated",
                "target_customer": "Website visitors",
                "main_benefit": "Addresses a stated website need",
                "source": "website",
            }
            for term in terms[:5]
        ]
        data = {
            "brand": {"name": title, "category": "", "summary": summary},
            "competitor_analysis": {
                "brand_overview": summary
                or f"{title} is described by the supplied website content.",
                "main_products_services": [item["name"] for item in services],
                "competitors": [],
                "comparison_table": [],
                "strengths": [],
                "opportunities": [],
            },
            "target_search_queries": [
                {
                    "query": f"{title} {term}",
                    "platforms": [platform],
                    "intent": "Business Discovery",
                    "business_relevance": "Discover the website's offering",
                    "target_audience": "Prospective customers",
                }
                for term, platform in zip(
                    ("services", "solutions", "pricing", "company", "reviews"),
                    ("Google", "Facebook", "Instagram", "LinkedIn", "X"),
                )
            ],
            "seo_improvements": {
                "primary_keyword": title,
                "secondary_keywords": [],
                "long_tail_keywords": [],
                "business_keywords": [],
                "recommended_title": title[:60],
                "title_notes": "Derived from the page title.",
                "meta_description": (
                    summary or f"Learn about {title} and its services."
                )[:160],
                "supporting_content": [],
            },
            "top_services": services,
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
        return LLMResult(data, len(user) // 4, len(json.dumps(data)) // 4, 0, "mock-v1")


class GeminiClient:
    """Gemini generateContent with JSON MIME only. Shape is enforced in-app."""

    def __init__(self, settings: Settings):
        self.settings = settings

    async def generate_json(self, system: str, user: str, schema: dict) -> LLMResult:
        if not self.settings.gemini_api_key:
            raise LLMError("Gemini API key is not configured")
        payload = {
            "systemInstruction": {
                "parts": [{"text": with_output_shape(system, schema)}]
            },
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.1,
                "maxOutputTokens": min(self.settings.llm_max_output_tokens, 4096),
            },
        }
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.llm_model}:generateContent"
        )
        headers = {"x-goog-api-key": self.settings.gemini_api_key}
        body = await _post_with_retry(url, headers, payload, self.settings)
        try:
            candidate = body["candidates"][0]
            text = "".join(
                part.get("text", "") for part in candidate["content"]["parts"]
            )
            usage = body.get("usageMetadata", {})
            return LLMResult(
                _parse_json(text),
                usage.get("promptTokenCount", 0),
                usage.get("candidatesTokenCount", 0),
                body.get("_latency_ms", 0),
                self.settings.llm_model,
            )
        except (
            KeyError,
            IndexError,
            TypeError,
            ValueError,
            json.JSONDecodeError,
        ) as exc:
            raise LLMError("Gemini returned an unusable response") from exc


class ChatCompletionsClient:
    """Groq and OpenRouter both expose the OpenAI chat-completions HTTP shape.

    They are not OpenAI. This class is only a shared HTTP adapter: JSON object
    mode plus the output shape in the prompt. Application Pydantic models remain
    the source of truth.
    """

    def __init__(
        self, settings: Settings, provider: str, base_url: str, api_key: str | None
    ):
        self.settings = settings
        self.provider = provider
        self.base_url = base_url
        self.api_key = api_key

    async def generate_json(self, system: str, user: str, schema: dict) -> LLMResult:
        if not self.api_key:
            raise LLMError(f"{self.provider} API key is not configured")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if self.provider == "openrouter":
            headers["X-Title"] = self.settings.openrouter_app_name
            if self.settings.openrouter_http_referer:
                headers["HTTP-Referer"] = self.settings.openrouter_http_referer
        payload = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": with_output_shape(system, schema)},
                {"role": "user", "content": user},
            ],
            "temperature": 0.1,
            "max_tokens": min(self.settings.llm_max_output_tokens, 4096),
            "response_format": {"type": "json_object"},
        }
        body = await _post_with_retry(self.base_url, headers, payload, self.settings)
        try:
            message = body["choices"][0]["message"].get("content") or ""
            if isinstance(message, list):
                message = "".join(
                    item.get("text", "") for item in message if isinstance(item, dict)
                )
            usage = body.get("usage", {})
            return LLMResult(
                _parse_json(message),
                usage.get("prompt_tokens", 0),
                usage.get("completion_tokens", 0),
                body.get("_latency_ms", 0),
                body.get("model", self.settings.llm_model),
            )
        except (
            KeyError,
            IndexError,
            TypeError,
            ValueError,
            json.JSONDecodeError,
        ) as exc:
            raise LLMError(f"{self.provider} returned an unusable response") from exc


async def _post_with_retry(
    url: str, headers: dict[str, str], payload: dict, settings: Settings
) -> dict:
    last_error: Exception | None = None
    for attempt in range(settings.llm_max_retries + 1):
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                timeout=settings.llm_timeout_seconds
            ) as client:
                response = await client.post(url, headers=headers, json=payload)
            if response.status_code == 429 or response.status_code >= 500:
                response.raise_for_status()
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, dict):
                raise LLMError("LLM provider returned a non-object response")
            body["_latency_ms"] = int((time.perf_counter() - started) * 1000)
            return body
        except (
            httpx.TimeoutException,
            httpx.NetworkError,
            httpx.HTTPStatusError,
            json.JSONDecodeError,
            LLMError,
        ) as exc:
            last_error = exc
            status = (
                exc.response.status_code
                if isinstance(exc, httpx.HTTPStatusError) and exc.response
                else None
            )
            if (
                isinstance(exc, httpx.HTTPStatusError)
                and exc.response is not None
                and 400 <= exc.response.status_code < 500
                and exc.response.status_code != 429
            ):
                try:
                    provider_body = exc.response.json()
                    provider_message = (
                        provider_body.get("error", {}).get(
                            "message", "request rejected"
                        )
                        if isinstance(provider_body, dict)
                        else "request rejected"
                    )
                except (ValueError, json.JSONDecodeError):
                    provider_message = "request rejected"
                raise LLMError(
                    f"LLM provider rejected the request (HTTP {exc.response.status_code}): {provider_message}"
                ) from exc
            if attempt >= settings.llm_max_retries or (
                status is not None and 400 <= status < 500 and status != 429
            ):
                raise LLMError("LLM provider request failed") from exc
            await asyncio.sleep(min(2**attempt, 4))
    raise LLMError("LLM provider request failed") from last_error


def get_llm_client(settings: Settings | None = None) -> LLMClient:
    settings = settings or get_settings()
    provider = settings.llm_provider.lower()
    if provider == "gemini":
        return GeminiClient(settings)
    if provider == "groq":
        return ChatCompletionsClient(
            settings,
            "groq",
            "https://api.groq.com/openai/v1/chat/completions",
            settings.groq_api_key,
        )
    if provider == "openrouter":
        return ChatCompletionsClient(
            settings,
            "openrouter",
            "https://openrouter.ai/api/v1/chat/completions",
            settings.openrouter_api_key,
        )
    if provider == "mock":
        return MockLLMClient()
    raise LLMError(f"Unsupported LLM provider: {settings.llm_provider}")
