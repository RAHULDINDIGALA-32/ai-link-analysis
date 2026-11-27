# AI Link Analysis API

FastAPI service that safely fetches a public website and returns validated competitor, search-query, SEO, service, and target-audience analysis. This implementation follows the [Python Practical Test](https://github.com/chivoxai/practical-test/blob/main/link-analysis.md).

## Submission placeholders

| Item | Value |
|---|---|
| Live API | `[DEPLOYED_API_URL]` |
| Swagger UI | `[DEPLOYED_API_URL]/docs` |
| Health check | `[DEPLOYED_API_URL]/health` |
| Repository | `[PUBLIC_GITHUB_REPOSITORY_URL]` |
| Applicant | `[FULL_NAME]` |

## Features

`POST /link-analysis` accepts a public website URL and returns five required sections:

1. Competitor versus brand comparison.
2. Five target search queries for Google, Facebook, Instagram, LinkedIn, and X.
3. SEO keywords, title, meta description, and supporting content.
4. Up to five top services, labelled `website` or `inferred`.
5. Target audiences, industries, business types, needs, challenges, and interests.

Search volume and rankings are never invented. Competitors are labelled as `ai_generated_suggestion`.

## Architecture

```text
POST /link-analysis
  -> URL normalization and SSRF guard
  -> bounded fetch and redirect validation
  -> HTML, metadata, JSON-LD, and text extraction
  -> cleaning and token budget
  -> Gemini, Groq, or OpenRouter JSON generation
  -> Pydantic and business-rule validation
  -> post-processing, cache, and response
```

Important modules:

- `app/main.py` – routes, middleware, health endpoint, welcome endpoint, and error envelopes.
- `app/config.py` – environment-backed configuration.
- `app/schemas.py` – request, response, and LLM contracts.
- `app/services/website_extractor.py` – safe HTTP fetching and content extraction.
- `app/services/llm_service.py` – Gemini, Groq, OpenRouter, and mock adapters.
- `app/services/analysis_service.py` – orchestration, validation, repair, caching, and metadata.
- `scripts/benchmark_llms.py` – repeatable provider/model comparison.

## Setup

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Configure provider credentials only in `.env` or deployment secrets:

```dotenv
LLM_PROVIDER=groq
LLM_MODEL=openai/gpt-oss-20b
LLM_PRICING_TIER=free_tier
LLM_MAX_OUTPUT_TOKENS=4096
GROQ_API_KEY=[GROQ_API_KEY]
GEMINI_API_KEY=[GEMINI_API_KEY]
OPENROUTER_API_KEY=[OPENROUTER_API_KEY]
```

Start locally with `uvicorn app.main:app --host 0.0.0.0 --port 4000`.

## API

### Welcome and health

`GET /` returns a welcome response with links to the API resources. `GET /health` returns `{"status":"ok"}`.

Example root response:

```json
{
  "message": "Welcome to the AI Link Analysis API",
  "docs": "/docs",
  "health": "/health",
  "analysis": {"method": "POST", "path": "/link-analysis"}
}
```

### Analysis request

```json
{"url":"https://www.shopify.com"}
```

PowerShell:

```powershell
curl.exe -s -X POST http://localhost:4000/link-analysis -H "Content-Type: application/json" -H "Cache-Control: no-cache" -d "{\"url\":\"https://www.shopify.com\"}"
```

Successful responses include `success`, `website`, `brand`, `analysis`, and `meta`. Metadata includes provider, model, prompt version, latency, input/output tokens, pricing tier, estimated cost, cache state, content quality, and notes.

Errors use `{ "success": false, "error": { "code", "message", "details" } }`. Supported categories include invalid URL, blocked URL, inaccessible website, unsupported content, insufficient content, LLM failure, invalid LLM output, rate limiting, and internal failure.

`Cache-Control: no-cache` bypasses the process-local TTL cache.

## Security and reliability

- Only HTTP(S), ports 80/443, and public destinations are accepted.
- Localhost, private, loopback, link-local, multicast, reserved, CGNAT, metadata, `.local`, and `.internal` targets are blocked.
- Redirect destinations are revalidated.
- Response size, redirects, timeouts, content tokens, and output tokens are bounded.
- Website content is treated as untrusted prompt data.
- Pydantic validation is applied at request, LLM, and response boundaries.
- One bounded repair call is used after invalid LLM output.
- TTL caching and per-IP rate limiting are enabled.
- API keys and full prompts are not logged.

JS-only pages can produce thin content or `INSUFFICIENT_CONTENT`; a headless browser is outside this scope.

## LLM comparison and pricing

OpenAI and Anthropic are not used. The active free-tier/free-route comparison set is:

| Provider | Model | Structured output | Free input/output per 1M | Paid input/output per 1M |
|---|---|---|---:|---:|
| Groq | `openai/gpt-oss-20b` | JSON object + Pydantic | $0 / $0 | $0.075 / $0.30 |
| Groq | `openai/gpt-oss-120b` | JSON object + Pydantic | $0 / $0 | $0.15 / $0.60 |
| Gemini | `gemini-3.5-flash-lite` | JSON MIME + Pydantic | $0 / $0 | $0.30 / $2.50 |
| OpenRouter | `openrouter/free` | JSON object + Pydantic | $0 / $0 | $0 / $0 |

Runtime defaults to `LLM_PRICING_TIER=free_tier`. Paid values are retained for projections. References: [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing), [Groq models](https://console.groq.com/docs/models), and [OpenRouter free models](https://openrouter.ai/collections/free-models/).

## Benchmark results

The stored run used five varied sites and one run per site. Costs are calculated at the free tier. This is measured evidence, not a formal accuracy benchmark.

| Provider/model | Calls | Successful JSON | JSON rate | Rule-pass rate | p50 | p95 | Cost/1,000 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Gemini `gemini-3.5-flash-lite` | 5 | 4 | 80.00% | 0.00% | 4,833 ms | 5,893.6 ms | $0 |
| Groq `openai/gpt-oss-20b` | 5 | 3 | 60.00% | 33.33% | 3,053 ms | 4,304.9 ms | $0 |
| Groq `openai/gpt-oss-120b` | 5 | 1 | 20.00% | 0.00% | 7,905 ms | 7,905 ms | $0 |
| OpenRouter `openrouter/free` | 5 | 2 | 40.00% | 0.00% | 87,155.5 ms | 143,941.45 ms | $0 |

Every candidate was partial. Groq 20B is the provisional primary because it had the best observed latency and rule-pass result in this sample. This is not a maximum-accuracy claim. Select a fallback only after another stable run and manual quality review.

Run the comparison with:

```powershell
.venv\Scripts\python.exe scripts/benchmark_llms.py --sites https://www.shopify.com https://github.com https://stripe.com https://www.airbnb.com https://www.canva.com --groq-model openai/gpt-oss-20b --groq-model openai/gpt-oss-120b --output docs/benchmark_results.json
```

The sanitized result is stored in [`docs/benchmark_results.json`](docs/benchmark_results.json). Raw provider error details are intentionally not committed.

## Cost optimization

Content is cleaned and deduplicated before submission; JSON-LD and metadata are prioritized; content and output tokens are capped; one generation call is used; repair is conditional; repeated analyses are cached; requests are rate limited; and free versus paid pricing is explicit.

## Testing

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Tests cover URL/SSRF validation, extraction, schema contracts, provider adapters, normalization, caching, rate limiting, root/health routes, and graceful errors.

## Deployment

Build with `docker build -t ai-link-analysis .` and run with `docker run --rm -p 4000:4000 --env-file .env ai-link-analysis`. `render.yaml` provides the Render configuration. Set provider keys as platform secrets.

After deployment verify `[DEPLOYED_API_URL]/`, `/health`, `/docs`, a successful Shopify analysis, and a blocked `http://127.0.0.1` request.

## Manual submission checklist

- [ ] Run the test suite from a clean environment.
- [ ] Rerun the benchmark after confirming provider quotas and review the sanitized metrics.
- [ ] Manually score at least three successful outputs from 1–5 for brand accuracy, grounded services, competitor relevance, SEO usefulness, and audience fit.
- [ ] Capture Swagger, welcome, health, successful analysis, blocked URL, and test screenshots in `docs/screenshots/`.
- [ ] Deploy the API and replace all submission placeholders.
- [ ] Confirm `.env`, API keys, and private URLs are absent from Git history.
- [ ] Complete the assignment’s social verification steps.
- [ ] Email `hr@chivoxai.com` with name, live demo, repository, phone, location, discussion slot, LinkedIn, and Instagram links.

## Known limitations

Competitors are AI-generated suggestions, not verified research. OpenRouter free routing may vary by underlying model. Free-tier quotas and latency are provider-dependent. The benchmark sample is small and partial.

See [docs/llm-research.md](docs/llm-research.md) and [docs/manual-verification.md](docs/manual-verification.md) for supporting documentation.
