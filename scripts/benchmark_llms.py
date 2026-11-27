"""Measure the same analysis workload across Gemini, Groq, and OpenRouter.

Example:
    python scripts/benchmark_llms.py --sites https://site-a.example https://site-b.example --runs 1

Providers without an environment key are recorded as ``not_benchmarked``.
Latency, validity, rule compliance, and cost are never estimated as measured.
"""
import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

# Make ``python scripts/benchmark_llms.py`` work from a clean checkout.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.prompts.analysis_prompt import build_prompts, schema_description
from app.schemas import LLMOutput
from app.services.llm_service import estimate_cost, get_llm_client
from app.services.website_extractor import WebsiteExtractor


def rule_passes(data: dict[str, Any]) -> bool:
    try:
        output = LLMOutput.model_validate(data)
        platforms = {platform for query in output.target_search_queries for platform in query.platforms}
        return (len(output.target_search_queries) == 5 and len(output.top_services) <= 5 and platforms == {"Google", "Facebook", "Instagram", "LinkedIn", "X"} and len(output.seo_improvements.recommended_title) <= 70 and len(output.seo_improvements.meta_description) <= 180 and all(item.source in {"website", "inferred"} for item in output.top_services) and all(item.source == "ai_generated_suggestion" for item in output.competitor_analysis.competitors))
    except Exception:
        return False


def percentile(values: list[int], p: float) -> float | None:
    if not values:
        return None
    return round(statistics.quantiles(values, n=100, method="inclusive")[int(p) - 1], 2) if len(values) > 1 else float(values[0])


async def benchmark_provider(provider: str, model: str, sites: list[str], runs: int) -> dict[str, Any]:
    key_name = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "openrouter": "OPENROUTER_API_KEY"}[provider]
    if not os.getenv(key_name):
        return {"provider": provider, "model": model, "status": "not_benchmarked", "reason": f"{key_name} is not configured"}
    settings = Settings(llm_provider=provider, llm_model=model, gemini_api_key=os.getenv("GEMINI_API_KEY"), groq_api_key=os.getenv("GROQ_API_KEY"), openrouter_api_key=os.getenv("OPENROUTER_API_KEY"))
    client, extractor = get_llm_client(settings), WebsiteExtractor(settings)
    latencies: list[int] = []
    input_tokens = output_tokens = first_pass = rule_pass = calls = 0
    errors: list[str] = []
    for site in sites:
        try:
            content = await extractor.extract(site)
            system, user = build_prompts(content)
            for _ in range(runs):
                calls += 1
                started = time.perf_counter()
                try:
                    result = await client.generate_json(system, user, schema_description())
                    latencies.append(int((time.perf_counter() - started) * 1000))
                    input_tokens += result.input_tokens
                    output_tokens += result.output_tokens
                    first_pass += 1
                    rule_pass += int(rule_passes(result.data))
                except Exception as exc:
                    errors.append(type(exc).__name__)
        except Exception as exc:
            errors.append(f"extract:{type(exc).__name__}")
    return {"provider": provider, "model": model, "status": "measured", "calls": calls, "successful_calls": first_pass, "first_pass_json_rate": round(first_pass / calls, 4) if calls else 0.0, "rule_pass_rate": round(rule_pass / calls, 4) if calls else 0.0, "latency_ms_p50": percentile(latencies, 50), "latency_ms_p95": percentile(latencies, 95), "input_tokens_total": input_tokens, "output_tokens_total": output_tokens, "estimated_cost_usd_total": round(estimate_cost(model, input_tokens, output_tokens), 8), "estimated_cost_usd_per_1000": round(estimate_cost(model, input_tokens, output_tokens) / calls * 1000, 8) if calls else None, "errors": errors}


def recommend(metrics: list[dict[str, Any]]) -> dict[str, Any]:
    measured = [item for item in metrics if item.get("status") == "measured" and item.get("calls", 0)]
    if not measured:
        return {"status": "not_available", "message": "No provider was benchmarked; configure keys and run the script."}
    # A transparent, tunable quality-first score. This is a recommendation, not accuracy proof.
    for item in measured:
        item["recommendation_score"] = round(0.45 * item["rule_pass_rate"] + 0.35 * item["first_pass_json_rate"] + 0.20 * (1 / max(item["latency_ms_p50"] or 1, 1)), 6)
    winner = max(measured, key=lambda item: item["recommendation_score"])
    fallback = max((item for item in measured if item["provider"] != winner["provider"]), key=lambda item: item["recommendation_score"], default=None)
    return {"status": "measured", "primary": {"provider": winner["provider"], "model": winner["model"]}, "fallback": {"provider": fallback["provider"], "model": fallback["model"]} if fallback else None, "basis": "Measured first-pass JSON validity, rule-pass rate, and p50 latency; not a formal accuracy benchmark."}


async def main_async(args: argparse.Namespace) -> None:
    models = {"gemini": args.gemini_model, "groq": args.groq_model, "openrouter": args.openrouter_model}
    metrics = [await benchmark_provider(provider, model, args.sites, args.runs) for provider, model in models.items()]
    result = {"status": "completed", "measurement_label": "Measured metrics are from this run; pricing is provider-listed and cost is calculated from measured token usage.", "sites": args.sites, "runs_per_site": args.runs, "models": metrics, "recommendation": recommend(metrics)}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sites", nargs="+", required=True)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--gemini-model", default="gemini-3.5-flash-lite")
    parser.add_argument("--groq-model", default="openai/gpt-oss-20b")
    parser.add_argument("--openrouter-model", default="openrouter/free")
    parser.add_argument("--output", default="docs/benchmark_results.json")
    asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    main()
