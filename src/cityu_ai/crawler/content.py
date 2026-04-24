from __future__ import annotations

from dataclasses import dataclass
import re

from bs4 import BeautifulSoup
from markdownify import markdownify as to_markdown

_FEE_LINE_RE = re.compile(
    r"(?P<label>local students|non-local students)\s*:\s*(?P<value>.+)",
    re.IGNORECASE,
)
_FEE_SENTENCE_RE = re.compile(
    r"(?P<local>(?:HK[$D]\s*[\d,]+|[\d,]+\s*(?:HKD|HK\$))(?:[^.\n]*?))\s+for\s+local students"
    r".*?"
    r"(?P<non_local>(?:HK[$D]\s*[\d,]+|[\d,]+\s*(?:HKD|HK\$))(?:[^.\n]*?))\s+for\s+non-local students",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class MarkdownExtraction:
    markdown: str
    extraction_tier: str
    selected_selector: str
    content_length_chars: int
    content_length_lines: int
    markdown_heading_count: int
    markdown_table_count: int
    markdown_list_count: int
    diagnostic_notes: tuple[str, ...]


def extract_markdown_content(html: str) -> MarkdownExtraction:
    soup = BeautifulSoup(html, "html.parser")
    selectors = [
        ("semantic-main", "main"),
        ("semantic-article", "article"),
        ("semantic-role-main", '[role="main"]'),
    ]
    selected = None
    tier = "body-fallback"
    selector = "body"
    for candidate_tier, css in selectors:
        node = soup.select_one(css)
        if node is not None:
            selected = node
            tier = candidate_tier
            selector = css
            break
    if selected is None:
        selected = soup.body or soup
        for unwanted in selected.select("nav, footer, script, style, header, .breadcrumb"):
            unwanted.decompose()

    markdown = to_markdown(str(selected), heading_style="ATX").strip()
    lines = [line for line in markdown.splitlines() if line.strip()]
    return MarkdownExtraction(
        markdown=markdown,
        extraction_tier=tier,
        selected_selector=selector,
        content_length_chars=len(markdown),
        content_length_lines=len(lines),
        markdown_heading_count=sum(line.startswith("#") for line in lines),
        markdown_table_count=_count_markdown_table_blocks(markdown),
        markdown_list_count=_count_markdown_list_items(lines),
        diagnostic_notes=(),
    )


def parse_tuition_fees(markdown: str) -> tuple[str | None, str | None]:
    local_fee = None
    non_local_fee = None
    current_label = None
    first_unlabeled_fee = None

    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        normalized_line = line.strip("*").strip()

        if normalized_line.lower() == "local students":
            current_label = "local"
            continue
        if normalized_line.lower() == "non-local students":
            current_label = "non_local"
            continue

        match = _FEE_LINE_RE.search(line)
        if match is None:
            if (
                line.startswith("|")
                and "tuition fee" not in line.lower()
                and "academic year" not in line.lower()
                and "---" not in line
            ):
                cells = [cell.strip() for cell in line.strip("|").split("|")]
                if len(cells) >= 2 and cells[1]:
                    if current_label == "local" and local_fee is None:
                        local_fee = cells[1]
                    elif current_label == "non_local" and non_local_fee is None:
                        non_local_fee = cells[1]
                    elif current_label is None and first_unlabeled_fee is None:
                        first_unlabeled_fee = cells[1]
            continue

        label = match.group("label").lower()
        value = match.group("value").strip()
        if label == "local students":
            local_fee = value
        elif label == "non-local students":
            non_local_fee = value

    if local_fee is not None and non_local_fee is not None:
        return local_fee, non_local_fee

    sentence_match = _FEE_SENTENCE_RE.search(" ".join(markdown.split()))
    if sentence_match is not None:
        local_fee = local_fee or sentence_match.group("local").strip(" .;:")
        non_local_fee = non_local_fee or sentence_match.group("non_local").strip(" .;:")

    if first_unlabeled_fee is not None:
        local_fee = local_fee or first_unlabeled_fee
        non_local_fee = non_local_fee or first_unlabeled_fee

    return local_fee, non_local_fee


def append_tuition_fee_section(
    markdown: str,
    *,
    local_fee: str | None,
    non_local_fee: str | None,
    source_url: str,
) -> str:
    fee_lines = []
    if local_fee:
        fee_lines.append(f"- Local Students: {local_fee}")
    if non_local_fee:
        fee_lines.append(f"- Non-local Students: {non_local_fee}")
    if not fee_lines:
        return markdown

    tuition_section = "\n".join(["## Tuition Fee", *fee_lines, f"- Source: {source_url}"])
    base_markdown = markdown.rstrip()
    if not base_markdown:
        return tuition_section
    return f"{base_markdown}\n\n{tuition_section}"


def markdown_metrics(markdown: str) -> tuple[int, int, int, int]:
    lines = [line for line in markdown.splitlines() if line.strip()]
    heading_count = sum(line.startswith("#") for line in lines)
    list_count = sum(line.lstrip().startswith("- ") for line in lines)
    return len(markdown), len(lines), heading_count, list_count


def _count_markdown_table_blocks(markdown: str) -> int:
    blocks = [block for block in re.split(r"\n\s*\n", markdown.strip()) if block.strip()]
    count = 0
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 2:
            continue
        if not all("|" in line for line in lines):
            continue
        if not re.fullmatch(r"\|[\s:|-]+\|", lines[1]):
            continue
        count += 1
    return count


def _count_markdown_list_items(lines: list[str]) -> int:
    return sum(
        bool(re.match(r"^(?:[-*]|\d+\.)\s+", line.lstrip()))
        for line in lines
    )
