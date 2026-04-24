import hashlib
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

LEGISLATION_URL_RE = r"^https://www\.elegislation\.gov\.hk/(?:hk/)?[^/]+\.pdf$"
_LEGISLATION_URL_RE = re.compile(LEGISLATION_URL_RE, re.IGNORECASE)


def canonicalize_legislation_url(url: str) -> str:
    parts = urlsplit(url.strip())
    normalized_path = parts.path.rstrip("/")
    canonical = urlunsplit((parts.scheme.lower(), parts.netloc.lower(), normalized_path, "", ""))
    if not _LEGISLATION_URL_RE.match(canonical):
        raise ValueError(f"Unsupported legislation URL: {canonical}")
    return canonical


def derive_legislation_page_id(url: str) -> str:
    canonical = canonicalize_legislation_url(url)
    digest = hashlib.sha1(canonical.encode("utf-8")).hexdigest()[:10]
    return f"pdf-{digest}"


def write_legislation_manifest(path: str, urls: list[str]) -> None:
    canonical_urls = sorted({canonicalize_legislation_url(url) for url in urls})
    lines = ["Legislation PDF URL:", "", *[f"- {url}" for url in canonical_urls]]
    Path(path).write_text("\n".join(lines) + "\n")


def load_legislation_manifest(path: str) -> list[tuple[str, str]]:
    urls = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line.startswith("- "):
            canonical = canonicalize_legislation_url(line[2:])
            urls.append(canonical)
    if not urls:
        raise ValueError("Manifest must contain at least 1 URL")
    if len(set(urls)) != len(urls):
        raise ValueError("Manifest contains duplicate canonical URLs")
    page_ids = [derive_legislation_page_id(url) for url in urls]
    if len(set(page_ids)) != len(page_ids):
        raise ValueError("Manifest contains duplicate page_id values")
    return list(zip(page_ids, urls, strict=True))