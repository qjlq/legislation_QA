import re
import random
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from cityu_ai.models import CrawlMode, ProgrammeRecord

PROGRAMME_DETAIL_PATH_RE = re.compile(
    r"^/(?:en/)?pg/programme/program-list/\d{4}/(?:[^/]+/)*p\d+/?$",
    re.IGNORECASE,
)
PROGRAMME_CODE_RE = re.compile(r"/(p\d+)/?$", re.IGNORECASE)


def _normalize_text(text: str) -> str:
    return " ".join(text.split())


def _is_college_heading(text: str) -> bool:
    return text.startswith(
        (
            "College of ",
            "School of ",
            "Academy of ",
            "CityUHK Academy of ",
            "Jockey Club College of ",
        )
    )


def _is_department_heading(text: str) -> bool:
    return text.startswith("Department of ")


def _is_supported_detail_path(path: str) -> bool:
    return bool(PROGRAMME_DETAIL_PATH_RE.match(path))


def parse_programmes(base_url: str, html: str) -> list[ProgrammeRecord]:
    soup = BeautifulSoup(html, "html.parser")
    records: list[ProgrammeRecord] = []
    current_college = ""
    current_department = ""

    for element in soup.find_all(True):
        text = _normalize_text(element.get_text(" ", strip=True))
        if not text:
            continue

        if element.name in {"h1", "h2", "h3", "h4", "h5", "h6"} and _is_college_heading(text):
            current_college = text
            current_department = ""
            continue

        if element.name in {"p", "div", "li"} and _is_department_heading(text):
            current_department = text
            continue

        if element.name != "a" or not element.has_attr("href"):
            continue

        href = urljoin(base_url, element["href"])
        parsed = urlsplit(href)
        if not _is_supported_detail_path(parsed.path):
            continue

        code_match = PROGRAMME_CODE_RE.search(parsed.path)
        if code_match is None:
            continue

        label = text.casefold()
        if label.startswith("apply") or "scholar" in label:
            continue

        records.append(
            ProgrammeRecord(
                college=current_college,
                department=current_department,
                code=code_match.group(1).lower(),
                title=text,
                detail_url=href,
            )
        )

    return records


def select_programmes(programmes: list[ProgrammeRecord], mode: CrawlMode) -> list[ProgrammeRecord]:
    if mode.kind == "all":
        return programmes

    if mode.kind == "college":
        if mode.college is None:
            raise ValueError("college mode requires a college")

        selected = [programme for programme in programmes if programme.college == mode.college]
        if selected:
            return selected

        available_colleges = ", ".join(sorted({programme.college for programme in programmes}))
        raise ValueError(
            f"No programmes found for college {mode.college!r}. Available colleges: {available_colleges}"
        )

    if mode.kind == "random":
        if mode.random_count is None:
            raise ValueError("random_count is required for random mode")
        if mode.random_count < 0:
            raise ValueError(f"random_count {mode.random_count} must be non-negative")
        if mode.random_count > len(programmes):
            raise ValueError(
                f"random_count {mode.random_count} exceeds available programmes: {len(programmes)}"
            )
        rng = random.Random(mode.random_seed)
        return rng.sample(programmes, mode.random_count)

    raise ValueError(f"Unsupported crawl mode: {mode.kind}")
