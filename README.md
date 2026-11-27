# AI Link Analysis API

FastAPI service that safely fetches a public website, extracts grounded content, and returns validated competitor, search-query, SEO, service, and audience analysis.

The API does not invent search volumes or rankings. Competitors are labelled `ai_generated_suggestion`. Inferred services are labelled `inferred`.

Live demo URLs are filled after deployment (see [Submission](#submission-checklist)).

## Architecture

```mermaid
flowchart LR
 A[POST /link-analysis] --> B[Normalize + SSRF guard]
 B --> C[Bounded fetch + redirects]
 C --> D[HTML / metadata / JSON-LD extraction]
 D --> E[Clean and cap content]
 E --> F[JSON-mode LLM]
 F --> G[Pydantic + business-rule validation]
 G --> H[Post-process, cache, response]
```

## Setup

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `GROQ_API_KEY` in `.env` (recommended). Gemini and OpenRouter keys are optional fallbacks. Then:

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 4000
```

Open [http://localhost:4000/docs](http://localhost:4000/docs).

Default model: Groq `openai/gpt-oss-20b` (free-tier eligible). Switch with `LLM_PROVIDER` and `LLM_MODEL`.

| Provider | Model used for comparison | Environment key | Request mode |
|---|---|---|---|
| Groq | `openai/gpt-oss-20b`, `openai/gpt-oss-120b` | `GROQ_API_KEY` | Chat Completions JSON object |
| Gemini | `gemini-3.5-flash-lite` | `GEMINI_API_KEY` | `generateContent` JSON MIME |
| OpenRouter | `openrouter/free` | `OPENROUTER_API_KEY` | Free-model router, JSON object |

Providers receive JSON-object mode only. The output shape is in the prompt. Pydantic validates the result. Native provider JSON Schema APIs are not used.

## API

**Request:** `POST /link-analysis` with `{"url":"https://example.com"}`.

Send `Cache-Control: no-cache` to skip the in-memory TTL cache.

**Success** includes `brand`, five `analysis` sections, and `meta` (model, tokens, calculated cost, cache flag). Sample: [`docs/samples/shopify-success.json`](docs/samples/shopify-success.json).

**Errors** use `{ "success": false, "error": { "code", "message", "details" } }`. Codes: `INVALID_URL`, `BLOCKED_URL`, `WEBSITE_UNREACHABLE`, `UNSUPPORTED_CONTENT`, `INSUFFICIENT_CONTENT`, `LLM_ERROR`, `LLM_INVALID_OUTPUT`, `RATE_LIMITED`, `INTERNAL_ERROR`. Sample: [`docs/samples/error-blocked-url.json`](docs/samples/error-blocked-url.json).

```powershell
curl -s -X POST http://localhost:4000/link-analysis -H "Content-Type: application/json" -d "{\"url\":\"https://www.shopify.com\"}"
curl -s -X POST http://localhost:4000/link-analysis -H "Content-Type: application/json" -d "{\"url\":\"http://127.0.0.1\"}"
```

## Security and limits

Only HTTP(S), ports 80/443, public DNS answers, and public IPs are accepted. Credentials, localhost, private, loopback, link-local, multicast, reserved, CGNAT, metadata, `.local`, and `.internal` targets are blocked. Redirects are followed manually and re-checked each hop. Bodies are capped at 2 MB. Page text is wrapped as untrusted data in the prompt.

No headless browser: JS-only pages may return `INSUFFICIENT_CONTENT` or `content_quality: thin`. Cache is process-local. `POST /link-analysis` is limited to 10 requests per IP per minute (`RATE_LIMIT_PER_MINUTE=0` disables it).

## LLM research (assignment §6)

Full write-up: [`docs/llm-research.md`](docs/llm-research.md). Raw partial results: [`docs/benchmark_results.json`](docs/benchmark_results.json).

Sources checked **2026-11-27**: [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing), [Groq GPT-OSS 20B](https://console.groq.com/docs/model/openai/gpt-oss-20b), [Groq models/rate limits](https://console.groq.com/docs/models), [OpenRouter free models](https://openrouter.ai/collections/free-models), and [OpenRouter free router](https://openrouter.ai/openrouter/free).

Only free-tier/free-route candidates are configured by default. Free access is quota/rate limited and is not an availability or latency guarantee. The benchmark compares both Groq GPT-OSS sizes; Gemini 2.5 models and OpenRouter paid Llama Scout are not benchmark candidates.

### A. Comparison

| Criteria | Groq `openai/gpt-oss-20b` | Groq `openai/gpt-oss-120b` | Gemini `gemini-3.5-flash-lite` | OpenRouter `openrouter/free` |
|---|---|---|---|---|
| Free-tier cost / 1M tokens | $0 / $0 | $0 / $0 | $0 / $0 | $0 / $0 |
| Paid cost / 1M tokens | $0.075 / $0.30 | $0.15 / $0.60 | $0.30 / $2.50 | $0 / $0 |
| Speed | **Not measured** | **Not measured** | **Not measured** | **Not measured** |
| Accuracy | **Measured n=1** Shopify: brand, 3 competitors, 5 site services, useful SEO. Manual ~4/5. Not “maximum accuracy”. | **Not measured** | **Not measured** |
| Context | 131,072 | 1,048,576 | ~1.3M on the model page |
| JSON | `json_object` + Pydantic | JSON MIME + Pydantic | `json_object` + Pydantic |
| Cost at Shopify tokens | **Free-tier $0 within quota** | **Free-tier $0 within quota** | **Free-route $0** |
| Role | Candidate | Candidate | Candidate; dynamic routed model |

How metrics are decided:

- **Cost** = selected pricing tier × usage tokens. The default free tier reports $0; the historical Shopify Groq 120B sample is a **$0.00153 paid-tier projection** for 3,064 input + 1,780 output tokens.
- **Speed** = wall time of a real analysis (fetch + LLM), not brochure tokens/sec.
- **JSON reliability** = parse + Pydantic + business rules (5 queries, all five platforms, ≤5 services, labelled competitors).
- **Accuracy** = small manual rubric on real site output (brand, services grounded, competitor relevance, SEO). n=1 until the benchmark runs on more sites.
- **Selection score** in `scripts/benchmark_llms.py` = `0.45 * rule_pass + 0.35 * json_pass + 0.20 / p50_latency`. Used only on **Measured** rows.

### B. Selection

**Recommendation is pending a fresh benchmark.** The previous benchmark is invalid for promotion because it used deprecated/paid candidates and had zero successful Gemini/OpenRouter runs.

The valid comparison set is Groq `openai/gpt-oss-20b` and `openai/gpt-oss-120b`, Gemini `gemini-3.5-flash-lite`, and OpenRouter `openrouter/free`. All are intended for free-tier/free-route testing; rate limits and availability must be reported separately from quality.

### C. Cost optimization (in the app)

Clean HTML, drop duplicate/boilerplate text, cap ~5.5k content tokens (JSON-LD and metadata first), one LLM call, short prompt + JSON object mode, TTL cache, per-IP rate limit, repair only on validation failure, dated price table on real token counts.

### D. Final recommendation

| | |
|---|---|
| Provider / model | Pending fresh benchmark: Groq 20B vs Groq 120B vs Gemini vs OpenRouter free |
| Tokens | Not measured in this checkout |
| Cost / analysis | Free tier: $0; paid projections use the tiered registry |
| Latency | Not measured in this checkout |
| Fallback | Select a different provider after the benchmark |
| Third option | OpenRouter `openrouter/free` (dynamic free route) |
| Balance | Free-tier default → cache → different-provider fallback → rate-limit-aware routing |

## Tests

```powershell
.venv\Scripts\python.exe -m pytest -q
```

## Docker and deploy

```powershell
docker build -t ai-link-analysis .
docker run --rm -p 4000:4000 --env-file .env ai-link-analysis
```

`render.yaml` deploys the same image. Set `GROQ_API_KEY` as a platform secret. Confirm `/health`, `/docs`, a Shopify `POST /link-analysis`, and a blocked `http://127.0.0.1` request from outside your network.

Manual capture, three-provider benchmark, and screenshot commands: [`docs/manual-verification.md`](docs/manual-verification.md).

## Design limits

- No search-volume fields (assignment: do not invent them).
- Competitors are not verified research.
- JS-rendered sites may be thin.
- DNS rebinding: hops are re-resolved; connect-time IP pinning is future hardening.

## Submission checklist

- [ ] Public GitHub repository (no secrets in git history)
- [ ] Live demo URL, `POST /link-analysis`, `/docs`
- [ ] Screenshots in `docs/screenshots/` (Swagger, success, error, `pytest`) — commands in [`docs/manual-verification.md`](docs/manual-verification.md)
- [ ] Follow [Dxora Technologies on LinkedIn](https://www.linkedin.com/company/dxora-technologies) and [CREST on Instagram](https://www.instagram.com/crestspot/)
- [ ] Email `hr@chivoxai.com` with name, demo, repo, phone, location, discussion slot, LinkedIn, Instagram

Live demo: _not deployed from this checkout yet._
