"""Measure the same analysis workload across Gemini, Groq, and OpenRouter.

Example:
    .venv\\Scripts\\python.exe scripts/benchmark_llms.py

Providers without an environment key are recorded as ``not_benchmarked``.
Latency, validity, rule compliance, and cost are never estimated as measured.
"""
import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.prompts.analysis_prompt import build_prompts, schema_description
from app.schemas import LLMOutput, normalize_llm_payload
from app.services.llm_service import BENCHMARK_MODELS, COMPARISON_MODELS, estimate_cost, get_llm_client
from app.services.website_extractor import WebsiteExtractor


def rule_passes(data: dict[str, Any]) -> bool:
    try:
        output = LLMOutput.model_validate(normalize_llm_payload(data))
        platforms = {
            platform
            for query in output.target_search_queries
            for platform in query.platforms
        }
        return (
            len(output.target_search_queries) == 5
            and 1 <= len(output.top_services) <= 5
            and platforms == {"Google", "Facebook", "Instagram", "LinkedIn", "X"}
            and len(output.seo_improvements.recommended_title) <= 60
            and len(output.seo_improvements.meta_description) <= 160
            and all(item.source in {"website", "inferred"} for item in output.top_services)
            and all(
                item.source == "ai_generated_suggestion"
                for item in output.competitor_analysis.competitors
            )
        )
    except Exception:
        return False


def structural_quality(data: dict[str, Any]) -> dict[str, Any]:
    """Cheap, honest checks. This is not a human accuracy score."""
    try:
        output = LLMOutput.model_validate(normalize_llm_payload(data))
    except Exception as exc:
        return {"ok": False, "reason": f"{type(exc).__name__}: {str(exc)[:240]}"}
    competitors = len(output.competitor_analysis.competitors)
    return {
        "ok": True,
        "brand_named": bool(output.brand.name.strip()),
        "competitor_count": competitors,
        "min_three_competitors": competitors >= 3,
        "service_count": len(output.top_services),
        "supporting_content_count": len(output.seo_improvements.supporting_content),
        "query_count": len(output.target_search_queries),
    }


def percentile(values: list[int], p: float) -> float | None:
    if not values:
        return None
    return (
        round(statistics.quantiles(values, n=100, method="inclusive")[int(p) - 1], 2)
        if len(values) > 1
        else float(values[0])
    )


async def benchmark_provider(
    provider: str, model: str, sites: list[str], runs: int, settings: Settings
) -> dict[str, Any]:
    key = {
        "gemini": settings.gemini_api_key,
        "groq": settings.groq_api_key,
        "openrouter": settings.openrouter_api_key,
    }[provider]
    if not key:
        env_name = {
            "gemini": "GEMINI_API_KEY",
            "groq": "GROQ_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
        }[provider]
        return {
            "provider": provider,
            "model": model,
            "pricing_tier": settings.llm_pricing_tier,
            "status": "not_benchmarked",
            "reason": f"{env_name} is not configured",
        }
    client_settings = Settings(
        llm_provider=provider,
        llm_model=model,
        gemini_api_key=settings.gemini_api_key,
        groq_api_key=settings.groq_api_key,
        openrouter_api_key=settings.openrouter_api_key,
        llm_pricing_tier=settings.llm_pricing_tier,
        llm_max_output_tokens=min(settings.llm_max_output_tokens, 4096),
    )
    client, extractor = get_llm_client(client_settings), WebsiteExtractor(client_settings)
    latencies: list[int] = []
    input_tokens = output_tokens = first_pass = rule_pass = calls = 0
    errors: list[str] = []
    quality: list[dict[str, Any]] = []
    for site in sites:
        try:
            content = await extractor.extract(site)
            system, user = build_prompts(content)
            for _ in range(runs):
                calls += 1
                started = time.perf_counter()
                try:
                    result = await client.generate_json(
                        system, user, schema_description()
                    )
                    latencies.append(int((time.perf_counter() - started) * 1000))
                    input_tokens += result.input_tokens
                    output_tokens += result.output_tokens
                    first_pass += 1
                    rule_pass += int(rule_passes(result.data))
                    quality.append(structural_quality(result.data))
                except Exception as exc:
                    errors.append(f"{type(exc).__name__}: {str(exc)[:240]}")
        except Exception as exc:
            errors.append(f"extract:{type(exc).__name__}: {str(exc)[:240]}")
    if calls == 0:
        status = "not_benchmarked"
    elif first_pass == 0:
        status = "failed"
    elif first_pass < calls:
        status = "partial"
    else:
        status = "measured"
    return {
        "provider": provider,
        "model": model,
        "pricing_tier": settings.llm_pricing_tier,
        "status": status,
        "calls": calls,
        "successful_calls": first_pass,
        "first_pass_json_rate": round(first_pass / calls, 4) if calls else 0.0,
        "rule_pass_rate": round(rule_pass / first_pass, 4) if first_pass else 0.0,
        "latency_ms_p50": percentile(latencies, 50),
        "latency_ms_p95": percentile(latencies, 95),
        "input_tokens_total": input_tokens,
        "output_tokens_total": output_tokens,
        "estimated_cost_usd_total": round(
            estimate_cost(model, input_tokens, output_tokens, settings.llm_pricing_tier), 8
        ),
        "estimated_cost_usd_per_1000": round(
            estimate_cost(model, input_tokens, output_tokens, settings.llm_pricing_tier) / calls * 1000, 8
        )
        if calls
        else None,
        "structural_quality": quality,
        "errors": errors,
    }


def recommend(metrics: list[dict[str, Any]]) -> dict[str, Any]:
    measured = [
        item
        for item in metrics
        if item.get("successful_calls", 0) > 0
    ]
    if not measured:
        return {
            "status": "not_available",
            "message": "No provider was benchmarked; configure keys and run the script.",
        }
    eligible = [item for item in measured if item.get("rule_pass_rate", 0) > 0]
    scoring_pool = eligible or measured
    for item in scoring_pool:
        item["recommendation_score"] = round(
            0.45 * item["rule_pass_rate"]
            + 0.35 * item["first_pass_json_rate"]
            + 0.20 * (1 / max(item["latency_ms_p50"] or 1, 1)),
            6,
        )
    winner = max(scoring_pool, key=lambda item: item["recommendation_score"])
    fallback = max(
        (item for item in scoring_pool if item["provider"] != winner["provider"]),
        key=lambda item: item["recommendation_score"],
        default=None,
    )
    recommendation_status = (
        "measured"
        if all(item.get("status") == "measured" for item in metrics)
        else "partial"
    )
    return {
        "status": recommendation_status,
        "primary": {"provider": winner["provider"], "model": winner["model"]},
        "fallback": {"provider": fallback["provider"], "model": fallback["model"]}
        if fallback
        else None,
        "basis": (
            "Measured first-pass JSON validity, business-rule pass rate, and p50 latency. "
            "Providers with zero successful calls are excluded; candidates with no rule-passing "
            "successful output are excluded from primary selection when possible. Not a formal accuracy benchmark."
        ),
        "caveat": (
            "Partial benchmark: repeat with stable provider quotas before treating the primary/fallback "
            "pair as production-proven."
            if recommendation_status == "partial"
            else None
        ),
    }


async def main_async(args: argparse.Namespace) -> None:
    settings = Settings()
    groq_models = args.groq_model or [model for provider, model in BENCHMARK_MODELS if provider == "groq"]
    models = [
        ("gemini", args.gemini_model),
        *(("groq", model) for model in groq_models),
        ("openrouter", args.openrouter_model),
    ]
    metrics = [
        await benchmark_provider(provider, model, args.sites, args.runs, settings)
        for provider, model in models
    ]
    result = {
        "status": "completed",
        "pricing_as_of": settings.pricing_as_of,
        "measurement_label": (
            "Measured metrics are from this run; pricing is provider-listed and cost "
            "is calculated from measured token usage."
        ),
        "sites": args.sites,
        "runs_per_site": args.runs,
        "max_output_tokens": min(settings.llm_max_output_tokens, 4096),
        "models": metrics,
        "recommendation": recommend(metrics),
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--sites",
        nargs="+",
        default=[
            "https://www.shopify.com",
            "https://github.com",
            "https://stripe.com",
        ],
    )
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--gemini-model", default=COMPARISON_MODELS["gemini"])
    parser.add_argument(
        "--groq-model",
        action="append",
        default=None,
        help="Groq model to benchmark; repeat to select multiple models (default: 20B and 120B).",
    )
    parser.add_argument("--openrouter-model", default=COMPARISON_MODELS["openrouter"])
    parser.add_argument("--output", default="docs/benchmark_results.json")
    asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    main()
