"""Content Extractor — fetches and extracts main content from web pages.

For Wikipedia URLs, uses the Wikipedia REST API to get clean, structured content.
For other pages, uses httpx + trafilatura with readability-lxml fallback.
"""

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote, urlparse

import httpx
import trafilatura

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger("content_extractor")

WIKIPEDIA_MAX_RESPONSE_BYTES = 5 * 1024 * 1024

# Wikipedia API endpoint pattern
_WIKI_VI_PATTERN = re.compile(
    r"https?://vi\.wikipedia\.org/wiki/([^#?]+)", re.IGNORECASE
)


def _extract_wikipedia_title_from_url(url: str) -> str | None:
    """Return the article title (URL-decoded) from a vi.wikipedia.org URL."""
    m = _WIKI_VI_PATTERN.match(url)
    if m:
        return unquote(m.group(1).replace("_", " "))
    return None


def _extract_url_fragment(url: str) -> str | None:
    """Return decoded URL fragment without the leading #."""
    fragment = urlparse(url).fragment
    return unquote(fragment) if fragment else None


def _normalize_wiki_anchor(value: str) -> str:
    """Normalize Wikipedia heading/fragment text for robust matching."""
    import unicodedata

    value = unquote(value or "")
    value = value.replace("_", " ")
    value = value.replace("–", "-").replace("—", "-").replace("−", "-")
    value = re.sub(r"\s+", " ", value)
    return unicodedata.normalize("NFC", value).strip().casefold()


class ContentExtractor:
    """
    Extract main content from web pages.

    Wikipedia pages are fetched via the REST API for clean content.
    Other pages use trafilatura with readability-lxml fallback.
    """

    def __init__(
        self,
        timeout: int | None = None,
        max_retries: int | None = None,
    ):
        self.timeout = timeout or settings.FETCH_TIMEOUT_SECONDS
        self.max_retries = max_retries or settings.FETCH_MAX_RETRIES

    async def fetch(self, url: str) -> dict[str, Any]:
        """
        Fetch and extract content from URL.

        Returns:
            Dict with 'html', 'text', 'title', 'author', 'date', 'url', 'source'
        """
        # Route Wikipedia URLs through the REST API for clean, fast extraction
        wiki_title = _extract_wikipedia_title_from_url(url)
        if wiki_title:
            return await self._fetch_wikipedia(wiki_title, url)

        return await self._fetch_generic(url)

    # ------------------------------------------------------------------
    # Wikipedia REST API path
    # ------------------------------------------------------------------

    async def _fetch_wikipedia(self, title: str, original_url: str) -> dict[str, Any]:
        """Use Wikipedia REST API to get clean article HTML.

        Returns full article HTML without navigation boilerplate.
        Wikipedia provenance is mandatory, so API failures fail closed.
        """
        from urllib.parse import quote

        encoded = quote(title, safe="")
        api_url = f"https://vi.wikipedia.org/api/rest_v1/page/html/{encoded}"

        logger.info("wikipedia_api_fetch", title=title[:80])
        try:
            timeout = httpx.Timeout(connect=10.0, read=30.0, write=10.0, pool=5.0)
            async with httpx.AsyncClient(
                timeout=timeout,
                follow_redirects=True,
                headers={"User-Agent": "HistoriAI/1.0 (contact@historiai.com)"},
            ) as client:
                resp = await client.get(api_url)
                resp.raise_for_status()
                content = await resp.aread()
                original_size_bytes = len(content)
                is_truncated = original_size_bytes > WIKIPEDIA_MAX_RESPONSE_BYTES
                raw_html_hash = hashlib.sha256(content).hexdigest()
                decoded_html = content[:WIKIPEDIA_MAX_RESPONSE_BYTES].decode(
                    "utf-8", errors="replace"
                )
                page_id_match = re.search(
                    r'<meta[^>]+property=["\']mw:pageId["\'][^>]+content=["\'](\d+)["\']',
                    decoded_html,
                    re.IGNORECASE,
                )
                raw_html = decoded_html
                if not is_truncated:
                    raw_html = self._sanitize_wikipedia_html(raw_html)

            revision_id = resp.headers.get("content-revision-id")
            revision_timestamp = resp.headers.get("last-modified")
            canonical_url = resp.headers.get("content-location") or original_url

            mode = "full_page"
            section_title = None
            section_anchor = None
            warnings: list[str] = []
            fragment = _extract_url_fragment(original_url)
            if fragment:
                section = self._extract_wikipedia_section_html(raw_html, fragment)
                if section:
                    raw_html = section["html"]
                    mode = "section_only"
                    section_title = section["title"]
                    section_anchor = fragment
                else:
                    warnings.append("section fragment not found, ingested full page")

            return {
                "html": raw_html,
                "raw_snapshot_html": decoded_html,
                "text": "",
                "title": title,
                "author": "Wikipedia",
                "date": None,
                "url": original_url,
                "source": "wikipedia_api",
                "source_type": "wikipedia",
                "mode": mode,
                "section_title": section_title,
                "section_anchor": section_anchor,
                "warnings": warnings,
                "is_truncated": is_truncated,
                "truncation_reason": "response_exceeds_max_bytes" if is_truncated else None,
                "original_size_bytes": original_size_bytes,
                "page_id": page_id_match.group(1) if page_id_match else None,
                "revision_id": revision_id,
                "revision_timestamp": revision_timestamp,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "canonical_url": canonical_url,
                "raw_html_hash": raw_html_hash,
            }

        except Exception as exc:
            logger.error(
                "wikipedia_api_failed", title=title[:60], error=str(exc)
            )
            raise ValueError(
                f"Wikipedia provenance fetch failed for {original_url}: {exc}"
            ) from exc

    def _sanitize_wikipedia_html(self, html: str) -> str:
        """Remove Wikipedia chrome, infoboxes, navboxes, and citation widgets before markdownify."""
        try:
            from bs4 import BeautifulSoup
        except Exception:
            return html

        soup = BeautifulSoup(html, "html.parser")
        selectors = [
            "style",
            "script",
            "link",
            "meta",
            "sup.reference",
            "span.mw-editsection",
            "table.infobox",
            "table.vertical-navbox",
            "table.sidebar",
            "table.navbox",
            "table.metadata",
            "table.ambox",
            "table.toccolours",
            "div.navbox",
            "div.metadata",
            "div.hatnote",
            "div.reflist",
            "section[data-mw-section-id='-1']",
        ]
        for selector in selectors:
            for node in soup.select(selector):
                node.decompose()

        for table in soup.find_all("table"):
            classes = " ".join(table.get("class", []))
            if any(name in classes for name in ("infobox", "navbox", "metadata", "ambox", "sidebar")):
                table.decompose()

        for heading in soup.find_all(re.compile(r"^h[1-6]$")):
            text = heading.get_text(" ", strip=True)
            if re.match(r"^(Tham khảo|Chú thích|Ghi chú|Liên kết ngoài|Xem thêm|Đọc thêm)$", text, re.I):
                for sibling in list(heading.find_next_siblings()):
                    sibling.decompose()
                heading.decompose()
                break

        return str(soup)

    def _extract_wikipedia_section_html(self, html: str, fragment: str) -> dict[str, str] | None:
        """Extract a Wikipedia section by fragment, including child subsections."""
        try:
            from bs4 import BeautifulSoup
        except Exception:
            logger.warning("beautifulsoup_unavailable_for_wikipedia_section")
            return None

        soup = BeautifulSoup(html, "html.parser")
        target = _normalize_wiki_anchor(fragment)
        headings = soup.find_all(re.compile(r"^h[1-6]$"))
        matched = None
        for heading in headings:
            heading_id = heading.get("id") or ""
            heading_text = heading.get_text(" ", strip=True)
            candidates = [
                heading_id,
                heading_text,
                heading.find("span", attrs={"id": True}).get("id") if heading.find("span", attrs={"id": True}) else "",
            ]
            if any(_normalize_wiki_anchor(str(candidate)) == target for candidate in candidates if candidate):
                matched = heading
                break

        if matched is None:
            return None

        level = int(matched.name[1])
        selected = [matched]
        for sibling in matched.next_siblings:
            name = getattr(sibling, "name", None)
            if name and re.match(r"^h[1-6]$", name):
                sibling_level = int(name[1])
                if sibling_level <= level:
                    break
            selected.append(sibling)

        section_html = "".join(str(node) for node in selected)
        return {
            "html": section_html,
            "title": matched.get_text(" ", strip=True),
        }

    # ------------------------------------------------------------------
    # Generic web page path
    # ------------------------------------------------------------------

    async def _fetch_generic(self, url: str) -> dict[str, Any]:
        """Fetch a generic web page using httpx + trafilatura."""
        logger.info("fetching_url", url=url[:100])

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects=True,
                headers={
                    "User-Agent": "HistoriAI/1.0 (contact@historiai.com)",
                },
            ) as client:
                response = await client.get(url)
                response.raise_for_status()
                html = response.text

            # Extract using trafilatura in thread pool to avoid blocking event loop
            import asyncio
            loop = asyncio.get_running_loop()
            extracted = await loop.run_in_executor(
                None,
                lambda: trafilatura.extract(
                    html,
                    include_comments=False,
                    include_tables=True,
                    include_images=False,
                    output_format="json",
                )
            )

            if extracted:
                data = json.loads(extracted)
                return {
                    "html": html,
                    "text": data.get("text", ""),
                    "title": data.get("title", ""),
                    "author": data.get("author"),
                    "date": data.get("date"),
                    "url": url,
                    "source": "trafilatura",
                }

            # Fallback to readability
            return await self._extract_readability(html, url)

        except httpx.TimeoutException:
            logger.error("fetch_timeout", url=url)
            raise ValueError(f"Timeout fetching URL: {url}")
        except httpx.HTTPStatusError as e:
            logger.error("fetch_http_error", url=url, status=e.response.status_code)
            raise ValueError(f"HTTP error {e.response.status_code} for URL: {url}")
        except Exception as e:
            logger.error("fetch_error", url=url, error=str(e))
            raise ValueError(f"Error fetching URL: {str(e)}")

    async def _extract_readability(self, html: str, url: str) -> dict[str, Any]:
        """Fallback extraction using readability."""
        try:
            from readability import Document
            doc = Document(html)
            return {
                "html": html,
                "text": doc.summary(),
                "title": doc.title(),
                "author": None,
                "date": None,
                "url": url,
                "source": "readability",
            }
        except Exception as e:
            logger.error("readability_error", error=str(e))
            return {
                "html": html,
                "text": "",
                "title": "",
                "author": None,
                "date": None,
                "url": url,
                "source": "none",
            }

    def detect_source_type(self, url: str, html: str | None = None) -> str:
        """
        Detect the type of content source.

        Returns:
            'wikipedia', 'article', 'pdf', 'doc', 'unknown'
        """
        url_lower = url.lower()

        if "wikipedia.org" in url_lower or "wikisource.org" in url_lower:
            return "wikipedia"
        if url_lower.endswith((".pdf", "?format=pdf")):
            return "pdf"
        if url_lower.endswith((".doc", ".docx")):
            return "doc"
        if "article" in url_lower or "news" in url_lower or "blog" in url_lower:
            return "article"

        return "unknown"
