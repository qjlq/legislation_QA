import json
from datetime import UTC, datetime
from pathlib import Path
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from tqdm import tqdm

from cityu_ai.crawler.content import (
    append_tuition_fee_section,
    extract_markdown_content,
    markdown_metrics,
    parse_tuition_fees,
)
from cityu_ai.crawler.playwright_client import PlaywrightFetcher


_PROGRAMME_TITLE_SUFFIX_RE = re.compile(r"\s*\|\s*CityUHK Postgraduate Admissions\s*$", re.IGNORECASE)




def _programme_name_from_page(page_title: str, soup: BeautifulSoup, markdown: str) -> str:
    title_candidate = _PROGRAMME_TITLE_SUFFIX_RE.sub("", page_title).strip()
    if title_candidate and title_candidate.lower() != "cityuhk postgraduate admissions":
        return title_candidate

    heading = soup.find(["h1", "h2"])
    if heading is not None:
        heading_text = heading.get_text(" ", strip=True)
        if heading_text:
            return heading_text

    return next((line[2:].strip() for line in markdown.splitlines() if line.startswith("# ")), page_title)

