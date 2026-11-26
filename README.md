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

Open `http://localhost:4000/docs`. The default `mock` provider is safe for local contract testing. Set `LLM_PROVIDER=openai`, `LLM_MODEL=gpt-4.1-mini`, and `OPENAI_API_KEY` for a real provider call.

## API

Request: `{"url":"https://example.com"}`. `POST /link-analysis` returns competitor analysis, five target queries, SEO improvements, top services, target audience, and model/cost/cache metadata. Send `Cache-Control: no-cache` to bypass the in-memory TTL cache.

Errors use `{ "success": false, "error": { "code": "...", "message": "...", "details": null } }`. Codes are `INVALID_URL`, `BLOCKED_URL`, `WEBSITE_UNREACHABLE`, `UNSUPPORTED_CONTENT`, `INSUFFICIENT_CONTENT`, `LLM_ERROR`, `LLM_INVALID_OUTPUT`, and `INTERNAL_ERROR`.

## Security and limits

Only HTTP(S), ports 80/443, public DNS answers, and public IPs are accepted. Credentials, localhost, private, loopback, link-local, multicast, reserved, CGNAT, metadata, `.local`, and `.internal` targets are blocked. Redirects are manual and revalidated hop-by-hop. Responses are bounded to 2 MB. Website text is wrapped as untrusted data in the prompt. The current implementation re-resolves each hop; connection-time IP pinning is a recommended hardening step for production.

No headless browser is used, so JS-only pages may return `INSUFFICIENT_CONTENT` or `content_quality: thin`. Cache is process-local; use Redis and request coalescing for multi-instance production. Add authentication and a distributed rate limiter before exposing an LLM-funded deployment publicly.

## LLM research and benchmark status

Official pricing checked 2026-11-21:

| Candidate | Input / 1M | Output / 1M | Status |
|---|---:|---:|---|
| Gemini 2.5 Flash | $0.30 | $2.50 | Pricing researched; not benchmarked |
| GPT-4.1 mini | $0.40 | $1.60 | Pricing researched; not benchmarked |

Sources: [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing), [GPT-4.1 mini](https://developers.openai.com/api/docs/models/gpt-4.1-mini). `scripts/benchmark_llms.py` reports `not_run` until keys and a varied corpus are supplied; no latency, accuracy, or winner is fabricated. Gemini is the estimated cost-first candidate and GPT-4.1 mini the fallback, pending measurement.

## Tests and manual verification

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Recommended manual runs: start Uvicorn and call `/health` and `/docs`; POST a real public HTML site with the mock provider; verify five queries, all five platforms, and cache/no-cache behavior; exercise localhost, metadata IP, unreachable, and PDF URLs; then run three site categories with a local untracked provider key and inspect grounding/labels. Never commit keys.

## Docker

```powershell
docker build -t ai-link-analysis .
docker run --rm -p 4000:4000 --env-file .env ai-link-analysis
```

Deployment, public GitHub, screenshots, real benchmark evidence, and submission details are environment/account actions and are not claimed as completed here.
