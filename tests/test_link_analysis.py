import httpx
import pytest
import respx
from fastapi.testclient import TestClient

import app.main as main_module
from app.main import app
from app.services.analysis_service import AnalysisService
from app.services.llm_service import MockLLMClient


HTML = b'''<html><head><title>Acme Studio</title><meta name="description" content="A digital studio for businesses."></head>
<body><main><h1>Digital studio</h1><p>We design websites and growth campaigns for businesses.</p></main></body></html>'''


@pytest.fixture
def client() -> TestClient:
    main_module.analysis_service = AnalysisService(llm=MockLLMClient())
    return TestClient(app)


def test_root_returns_api_welcome(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["message"] == "Welcome to the AI Link Analysis API"
    assert response.json()["analysis"] == {"method": "POST", "path": "/link-analysis"}


@pytest.mark.asyncio
@respx.mock
async def test_success_and_cache(client: TestClient) -> None:
    respx.get("https://example.com/").mock(return_value=httpx.Response(200, headers={"content-type": "text/html"}, content=HTML))
    first = client.post("/link-analysis", json={"url": "https://example.com"})
    second = client.post("/link-analysis", json={"url": "https://example.com"})
    assert first.status_code == 200
    body = first.json()
    assert body["brand"]["name"] == "Acme Studio"
    assert {"competitor_analysis", "target_search_queries", "seo_improvements", "top_services", "target_audience"} <= set(body["analysis"])
    assert {"model", "provider", "latency_ms", "input_tokens", "output_tokens", "estimated_cost_usd"} <= set(body["meta"])
    assert len(body["analysis"]["target_search_queries"]) == 5
    assert second.json()["meta"]["cached"] is True


def test_invalid_and_ssrf_errors(client: TestClient) -> None:
    invalid = client.post("/link-analysis", json={"url": "ftp://example.com"})
    blocked = client.post("/link-analysis", json={"url": "http://127.0.0.1"})
    assert invalid.json()["error"]["code"] == "INVALID_URL"
    assert blocked.json()["error"]["code"] == "BLOCKED_URL"


def test_rate_limit_returns_envelope(client: TestClient, monkeypatch) -> None:
    from app.utils.rate_limit import SlidingWindowLimiter
    import app.main as module

    monkeypatch.setattr(module, "limiter", SlidingWindowLimiter(1))
    first = client.post("/link-analysis", json={"url": "ftp://example.com"})
    second = client.post("/link-analysis", json={"url": "ftp://example.com"})
    assert first.status_code == 400
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "RATE_LIMITED"
