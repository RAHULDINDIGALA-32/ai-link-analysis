# AI Link Analysis API

FastAPI service that safely fetches a public website, extracts grounded content, and returns validated competitor, search-query, SEO, service, and audience analysis. The API deliberately omits search-volume/ranking claims and labels competitors as AI-generated suggestions.

## Architecture

```mermaid
flowchart LR
 A[POST /link-analysis] --> B[Normalize + SSRF guard]
 B --> C[Bounded fetch + redirects]
 C --> D[HTML / metadata / JSON-LD extraction]
 D --> E[Clean and cap content]
 E --> F[Provider-neutral LLM JSON]
 F --> G[Pydantic + business-rule validation]
 G --> H[Post-process, cache, response]
```

## Setup

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 4000
```

Open `http://localhost:4000/docs`. Set `LLM_PROVIDER` to `gemini`, `groq`, or `openrouter` and provide the matching environment key. `mock` remains available only for offline tests.

Providers are asked for JSON objects only (`responseMimeType=application/json` on Gemini, `response_format=json_object` on Groq/OpenRouter). The output shape is described in the prompt. Pydantic then validates and fills omissions such as a missing `supporting_content.title`. Native provider JSON Schema APIs are not used because Gemini, Groq, and OpenRouter each reject a typical Pydantic schema.

Supported provider examples:

| Provider | Example model | Environment key | API mode |
|---|---|---|---|
| Gemini | `gemini-3.5-flash-lite` | `GEMINI_API_KEY` | `generateContent` JSON MIME |
| Groq | `openai/gpt-oss-20b` | `GROQ_API_KEY` | Chat Completions JSON object |
| OpenRouter | `openrouter/free` | `OPENROUTER_API_KEY` | Chat Completions JSON object |

## API

Request: `{"url":"https://example.com"}`. `POST /link-analysis` returns competitor analysis, five target queries, SEO improvements, top services, target audience, and model/cost/cache metadata. Send `Cache-Control: no-cache` to bypass the in-memory TTL cache.

Errors use `{ "success": false, "error": { "code": "...", "message": "...", "details": null } }`. Codes are `INVALID_URL`, `BLOCKED_URL`, `WEBSITE_UNREACHABLE`, `UNSUPPORTED_CONTENT`, `INSUFFICIENT_CONTENT`, `LLM_ERROR`, `LLM_INVALID_OUTPUT`, and `INTERNAL_ERROR`.

## Security and limits

Only HTTP(S), ports 80/443, public DNS answers, and public IPs are accepted. Credentials, localhost, private, loopback, link-local, multicast, reserved, CGNAT, metadata, `.local`, and `.internal` targets are blocked. Redirects are manual and revalidated hop-by-hop. Responses are bounded to 2 MB. Website text is wrapped as untrusted data in the prompt. The current implementation re-resolves each hop; connection-time IP pinning is a recommended hardening step for production.

No headless browser is used, so JS-only pages may return `INSUFFICIENT_CONTENT` or `content_quality: thin`. Cache is process-local; use Redis and request coalescing for multi-instance production. Add authentication and a distributed rate limiter before exposing an LLM-funded deployment publicly.

## LLM research and benchmark status

Official provider pricing and capabilities checked 2026-11-27:

| Candidate | Input / 1M | Output / 1M | Status |
|---|---:|---:|---|
| Gemini 3.5 Flash Lite | $0.30 | $2.50 | Pricing researched; benchmark when key is available |
| Groq `openai/gpt-oss-20b` | $0.075 | $0.30 | Pricing researched; benchmark when key is available |
| OpenRouter free route | $0.00 | $0.00 | Free route is rate-limited; benchmark when key is available |

Sources: [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing), [Groq API reference](https://console.groq.com/docs/api-reference), [Groq structured outputs](https://console.groq.com/docs/structured-outputs), [OpenRouter free models](https://openrouter.ai/collections/free-models). `scripts/benchmark_llms.py` measures first-pass JSON validity, rule-pass rate, p50/p95 latency, token usage, calculated cost, and recommends a primary plus different-provider fallback. It will never claim a winner without measured calls.

## Tests and manual verification

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Recommended manual runs: start Uvicorn and call `/health` and `/docs`; POST GitHub and two other public HTML sites with each configured provider; verify the brand, competitor analysis, five site-specific queries, SEO, services, audience, token/cost/latency metadata, and cache/no-cache behavior; exercise localhost, metadata IP, unreachable, and PDF URLs; then run `python scripts/benchmark_llms.py --sites https://github.com https://www.shopify.com https://stripe.com`. Never commit keys. Free routes can be rate-limited, so treat failures as measured availability constraints rather than zero-cost reliability.

## Docker

```powershell
docker build -t ai-link-analysis .
docker run --rm -p 4000:4000 --env-file .env ai-link-analysis
```

Deployment, public GitHub, screenshots, real benchmark evidence, and submission details are environment/account actions and are not claimed as completed here.
