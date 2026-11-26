import httpx
import pytest
import respx

from app.services.website_extractor import WebsiteExtractor


HTML = b'''<!doctype html><html lang="en"><head><title>Acme Digital</title>
<meta name="description" content="A digital studio for growing companies.">
<script type="application/ld+json">{"@type":"Organization","name":"Acme Digital"}</script></head>
<body><nav><a href="/services">Services</a></nav><main><h1>Digital growth</h1>
<p>We help companies improve their websites and marketing with practical digital strategy and design services.</p>
<p>Contact our team to start a project.</p></main></body></html>'''


@pytest.mark.asyncio
@respx.mock
async def test_extracts_metadata_text_jsonld_and_links() -> None:
    respx.get("https://example.com/").mock(return_value=httpx.Response(200, headers={"content-type": "text/html"}, content=HTML))
    result = await WebsiteExtractor().extract("example.com")
    assert result.title == "Acme Digital"
    assert result.meta_description.startswith("A digital studio")
    assert result.headings == ["Digital growth"]
    assert result.json_ld[0]["name"] == "Acme Digital"
    assert result.internal_links == ["https://example.com/services"]


@pytest.mark.asyncio
@respx.mock
async def test_rejects_non_html() -> None:
    from app.exceptions import UnsupportedContent
    respx.get("https://example.com/").mock(return_value=httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"pdf"))
    with pytest.raises(UnsupportedContent):
        await WebsiteExtractor().extract("https://example.com")
