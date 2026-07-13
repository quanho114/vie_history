"""Wikipedia Normalization Parser and Schema Enricher."""

import re
import yaml
from datetime import datetime
from typing import Any

from app.core.logging import get_logger
from app.core.config import settings

logger = get_logger("wikipedia_parser")


def parse_frontmatter(markdown_content: str) -> tuple[dict[str, Any], str]:
    """
    Extract and parse YAML frontmatter from a markdown string.
    
    Returns:
        A tuple of (metadata_dict, clean_markdown_body)
    """
    # Match YAML frontmatter between --- and ---
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n", markdown_content, re.DOTALL)
    if match:
        yaml_content = match.group(1)
        body_content = markdown_content[match.end():]
        try:
            metadata = yaml.safe_load(yaml_content)
            if isinstance(metadata, dict):
                return metadata, body_content
        except Exception as e:
            logger.warning("failed_to_parse_frontmatter_yaml", error=str(e))
    return {}, markdown_content


class WikipediaParser:
    """
    Parses and enriches raw Wikipedia markdown into the Historical Markdown Schema.
    """

    async def normalize_to_schema(self, title: str, raw_markdown: str, url: str) -> str:
        """Return deterministic canonical text; LLM output is never canonical."""
        if settings.ENABLE_WIKI_LLM_NORMALIZATION:
            logger.info("wikipedia_llm_canonical_rewrite_blocked", title=title[:50])
        return raw_markdown

    def map_frontmatter_to_metadata(self, fm: dict[str, Any], url: str) -> dict[str, Any]:
        """
        Map the YAML frontmatter fields to Document database/metadata columns.
        """
        title = fm.get("title") or ""
        slug = fm.get("slug") or ""
        source_type = fm.get("type") or "wikipedia"
        aliases = fm.get("aliases") or []
        
        # Period start/end years
        period_data = fm.get("period") or {}
        start_year = None
        end_year = None
        if isinstance(period_data, dict):
            start_year = period_data.get("start")
            end_year = period_data.get("end")
        
        detected_years = []
        if isinstance(start_year, int):
            detected_years.append(start_year)
        elif isinstance(start_year, str) and start_year.isdigit():
            detected_years.append(int(start_year))
            
        if isinstance(end_year, int):
            detected_years.append(end_year)
        elif isinstance(end_year, str) and end_year.isdigit():
            detected_years.append(int(end_year))
            
        location = fm.get("location") or []
        if isinstance(location, str):
            location = [location]
        
        entities = fm.get("entities") or {}
        persons = entities.get("people") or []
        orgs = entities.get("organizations") or []
        events = entities.get("events") or []

        # Determine year (primary)
        year = None
        if detected_years:
            year = detected_years[0]

        # Determine period string
        period_str = None
        if start_year is not None and end_year is not None:
            period_str = f"{start_year}-{end_year}"
        elif start_year is not None:
            period_str = f"{start_year}-"
        elif end_year is not None:
            period_str = f"-{end_year}"

        # Geographical region
        region = ", ".join(location) if isinstance(location, list) else str(location)

        # Map to historical_metadata
        historical_metadata = {
            "slug": slug,
            "aliases": aliases,
            "type": source_type,
            "period": period_data,
            "location": location,
            "entities": entities,
            "sources": fm.get("sources") or ["Wikipedia Vietnamese"],
            "primary_events": events,
            "extracted_at": datetime.now().isoformat(),
        }

        # Event type heuristic
        event_type = "historical"
        if source_type == "event":
            event_type = "military" if any(kw in title.lower() for kw in ["chiến", "trận", "tấn công"]) else "political"

        return {
            "title": title,
            "source_url": url,
            "summary": fm.get("summary") or f"Bài viết Wikipedia về {title}.",
            "detected_years": detected_years or None,
            "entity_persons": persons or None,
            "entity_places": location or None,
            "entity_organizations": orgs or None,
            "entity_events": events or None,
            "tags": list(set([source_type] + aliases[:3] + location[:2])),
            "period": period_str,
            "year": year,
            "dynasty": fm.get("dynasty"),
            "geographical_region": region or None,
            "event_type": event_type,
            "confidence": 0.95,
            "historical_metadata": historical_metadata,
            "source_type": "wikipedia",
        }
