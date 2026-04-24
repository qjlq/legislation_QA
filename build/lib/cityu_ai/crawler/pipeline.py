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
from cityu_ai.crawler.manifest import load_programme_manifest
from cityu_ai.crawler.playwright_client import PlaywrightFetcher


_PROGRAMME_TITLE_SUFFIX_RE = re.compile(r"\s*\|\s*CityUHK Postgraduate Admissions\s*$", re.IGNORECASE)


def _derive_page_metadata(page_id: str, url: str, html: str, markdown: str) -> tuple[str, str, str]:
    soup = BeautifulSoup(html, "html.parser")
    page_title = soup.title.get_text(" ", strip=True) if soup.title else page_id
    first_heading = _programme_name_from_page(page_title, soup, markdown)
    path_parts = url.rstrip("/").split("/")
    academic_unit_slug = path_parts[-3] if len(path_parts) >= 3 else "unknown"
    academic_unit = academic_unit_slug.replace("-", " ").title()
    return page_title, first_heading, academic_unit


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


def _extract_tuition_fee_url(programme_url: str, html: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for anchor in soup.select("a[href]"):
        label = anchor.get_text(" ", strip=True).lower()
        href = anchor.get("href", "").strip()
        if not href:
            continue
        if "tuition fee" not in label:
            continue
        return urljoin(programme_url, href)
    return None


async def crawl_site(settings, fetcher=None) -> list[dict]:
    fetcher = fetcher or PlaywrightFetcher()
    raw_root = Path(settings.raw_html_root)
    markdown_root = Path(settings.markdown_root)
    raw_root.mkdir(parents=True, exist_ok=True)
    markdown_root.mkdir(parents=True, exist_ok=True)

    pages: list[dict] = []
    manifest_entries = list(load_programme_manifest(settings.manifest_path))
    progress = tqdm(total=len(manifest_entries))
    try:
        for page_id, url in manifest_entries:
            progress.set_description(f"Fetching {page_id}")
            html = await fetcher.fetch_html(url)
            extraction = extract_markdown_content(html)
            crawl_time = datetime.now(UTC).isoformat()
            diagnostic_notes = list(extraction.diagnostic_notes)
            raw_path = raw_root / f"{page_id}.html"
            markdown_path = markdown_root / f"{page_id}.md"
            tuition_fee_url = _extract_tuition_fee_url(url, html)
            markdown = extraction.markdown
            if tuition_fee_url:
                try:
                    tuition_html = await fetcher.fetch_html(tuition_fee_url)
                    tuition_extraction = extract_markdown_content(tuition_html)
                    diagnostic_notes.extend(tuition_extraction.diagnostic_notes)
                    local_fee, non_local_fee = parse_tuition_fees(tuition_extraction.markdown)
                    markdown = append_tuition_fee_section(
                        markdown,
                        local_fee=local_fee,
                        non_local_fee=non_local_fee,
                        source_url=tuition_fee_url,
                    )
                    if local_fee is None:
                        diagnostic_notes.append("missing local tuition fee")
                    if non_local_fee is None:
                        diagnostic_notes.append("missing non-local tuition fee")
                except Exception as exc:
                    diagnostic_notes.append(f"tuition fetch failed for {tuition_fee_url}: {exc}")
            raw_path.write_text(html)
            markdown_path.write_text(markdown)
            page_title, programme_name, academic_unit = _derive_page_metadata(page_id, url, html, markdown)
            content_length_chars, content_length_lines, markdown_heading_count, markdown_list_count = markdown_metrics(markdown)
            pages.append(
                {
                    "page_id": page_id,
                    "source_url": url,
                    "page_title": page_title,
                    "programme_name": programme_name,
                    "tuition_fee_url": tuition_fee_url,
                    "academic_unit": academic_unit,
                    "page_type": "programme-detail",
                    "crawl_time": crawl_time,
                    "raw_html_path": str(raw_path),
                    "markdown_path": str(markdown_path),
                    "markdown": markdown,
                    "extraction_tier": extraction.extraction_tier,
                    "selected_selector": extraction.selected_selector,
                    "content_length_chars": content_length_chars,
                    "content_length_lines": content_length_lines,
                    "markdown_heading_count": markdown_heading_count,
                    "markdown_table_count": extraction.markdown_table_count,
                    "markdown_list_count": markdown_list_count,
                    "diagnostic_notes": diagnostic_notes,
                }
            )
            progress.update(1)
    finally:
        progress.close()
    output = Path(settings.crawl_output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(pages, indent=2))
    return pages
