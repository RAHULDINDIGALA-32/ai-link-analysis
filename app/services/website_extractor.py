import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.config import Settings, get_settings
from app.exceptions import InsufficientContent, UnsupportedContent, WebsiteUnreachable
from app.utils.text_cleaning import clean_lines, compact_content
from app.utils.validators import normalize_url, validate_hostname


@dataclass
class ExtractedContent:
    url: str
    final_url: str
    domain: str
    language: str | None = None
    title: str = ""
    meta_description: str = ""
    meta_keywords: str = ""
    canonical: str | None = None
    open_graph: dict[str, str] = field(default_factory=dict)
    twitter_card: dict[str, str] = field(default_factory=dict)
    headings: list[str] = field(default_factory=list)
    nav_labels: list[str] = field(default_factory=list)
    main_text: str = ""
    cta_texts: list[str] = field(default_factory=list)
    json_ld: list[dict] = field(default_factory=list)
    contact_hints: list[str] = field(default_factory=list)
    internal_links: list[str] = field(default_factory=list)
    content_quality: str = "good"

    def prompt_parts(self) -> list[str]:
        parts = [f"URL: {self.final_url}", f"Language: {self.language or 'unknown'}"]
        for label, value in (("Title", self.title), ("Meta description", self.meta_description), ("Canonical", self.canonical or ""), ("Main text", self.main_text)):
            if value:
                parts.append(f"{label}: {value}")
        for label, values in (("Headings", self.headings), ("Navigation", self.nav_labels), ("Calls to action", self.cta_texts), ("Contact hints", self.contact_hints)):
            if values:
                parts.append(f"{label}: " + " | ".join(values))
        if self.json_ld:
            parts.append("JSON-LD: " + json.dumps(self.json_ld, ensure_ascii=False))
        return parts


class WebsiteExtractor:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    async def _fetch(self, url: str) -> tuple[str, str, bytes, str]:
        current = normalize_url(url)
        headers = {"User-Agent": "LinkAnalysisBot/1.0 (+https://example.invalid/bot)", "Accept": "text/html,application/xhtml+xml"}
        try:
            async with httpx.AsyncClient(timeout=self.settings.fetch_timeout_seconds, follow_redirects=False, headers=headers) as client:
                for _ in range(self.settings.max_redirects + 1):
                    parsed = urlsplit(current)
                    validate_hostname(parsed.hostname or "", parsed.port)
                    response = await client.get(current)
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            raise WebsiteUnreachable("Website returned an invalid redirect")
                        current = normalize_url(urljoin(current, location))
                        continue
                    if response.status_code >= 400:
                        raise WebsiteUnreachable(f"Website returned HTTP {response.status_code}")
                    content_type = response.headers.get("content-type", "").lower()
                    if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
                        raise UnsupportedContent("The target did not return HTML content")
                    if len(response.content) > self.settings.max_response_bytes:
                        raise WebsiteUnreachable("Website response exceeds the configured size limit")
                    return current, parsed.hostname or "", response.content, content_type
                raise WebsiteUnreachable("Too many redirects")
        except (WebsiteUnreachable, UnsupportedContent):
            raise
        except (httpx.HTTPError, TimeoutError) as exc:
            raise WebsiteUnreachable("The website could not be fetched") from exc

    @staticmethod
    def _parse(start_url: str, final_url: str, domain: str, body: bytes) -> ExtractedContent:
        soup = BeautifulSoup(body, "lxml")
        result = ExtractedContent(start_url, final_url, domain, language=(soup.html.get("lang") if soup.html else None))
        raw_title = soup.title.get_text(" ", strip=True) if soup.title else ""
        title_parts = []
        seen_title_parts: set[str] = set()
        for part in re.split(r"\s*[·•|]\s*", raw_title):
            cleaned_part = part.strip()
            if cleaned_part and cleaned_part.casefold() not in seen_title_parts:
                title_parts.append(cleaned_part)
                seen_title_parts.add(cleaned_part.casefold())
        result.title = " · ".join(title_parts)
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or script.get_text())
                values = data if isinstance(data, list) else [data]
                result.json_ld.extend(item for item in values if isinstance(item, dict) and (item.get("@type") or item.get("@graph")))
            except (json.JSONDecodeError, TypeError):
                pass
        for tag in soup.select("script, style, noscript, svg, iframe, form, footer"):
            tag.decompose()
        description = soup.find("meta", attrs={"name": "description"})
        keywords = soup.find("meta", attrs={"name": "keywords"})
        result.meta_description = description.get("content", "") if description else ""
        result.meta_keywords = keywords.get("content", "") if keywords else ""
        canonical = soup.find("link", rel="canonical")
        result.canonical = canonical.get("href") if canonical else None
        for tag in soup.find_all("meta"):
            key = tag.get("property") or tag.get("name")
            value = tag.get("content")
            if key and value and key.lower().startswith("og:"):
                result.open_graph[key.lower()] = value
            if key and value and key.lower().startswith("twitter:"):
                result.twitter_card[key.lower()] = value
        result.headings = clean_lines(tag.get_text(" ", strip=True) for tag in soup.select("h1, h2, h3"))
        result.nav_labels = clean_lines(tag.get_text(" ", strip=True) for tag in soup.select("nav a"))
        result.cta_texts = clean_lines(tag.get_text(" ", strip=True) for tag in soup.select("a, button") if any(word in tag.get_text(" ", strip=True).lower() for word in ("contact", "start", "book", "quote", "learn", "buy")))
        result.contact_hints = clean_lines(tag.get_text(" ", strip=True) for tag in soup.select("address"))
        links = []
        for link in soup.select("a[href]"):
            absolute = urljoin(final_url, link["href"])
            if urlsplit(absolute).hostname == domain and absolute not in links:
                links.append(absolute)
        result.internal_links = links[:50]
        content_root = soup.find("main") or soup.find("article") or soup.body or soup
        result.main_text = "\n".join(clean_lines(tag.get_text(" ", strip=True) for tag in content_root.select("p, li")))
        result.content_quality = "good" if len(result.main_text) >= 200 else "thin"
        return result

    async def extract(self, url: str) -> ExtractedContent:
        normalized = normalize_url(url)
        final_url, domain, body, _ = await self._fetch(normalized)
        result = self._parse(normalized, final_url, domain, body)
        result.main_text = compact_content([result.main_text], self.settings.max_content_tokens)
        if len(result.main_text) < 40 and not (result.title or result.meta_description or result.headings or result.json_ld):
            raise InsufficientContent("The page did not contain enough readable content")
        return result
