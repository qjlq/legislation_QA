import hashlib
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

PROGRAMME_URL_RE = r"^https://www\.cityu\.edu\.hk/(?:en/)?pg/programme/program-list/\d{4}/(?:[^/]+/)*p\d+/?$"
_PROGRAMME_URL_RE = re.compile(PROGRAMME_URL_RE, re.IGNORECASE)


def canonicalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    normalized_path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), normalized_path, parts.query, ""))


def derive_page_id(url: str) -> str:
    slug = canonicalize_url(url).rstrip("/").split("/")[-1]
    if re.fullmatch(r"p\d+", slug, re.IGNORECASE):
        return slug.lower()
    digest = hashlib.sha1(canonicalize_url(url).encode("utf-8")).hexdigest()[:10]
    return f"url-{digest}"


def write_programme_manifest(path: str, urls: list[str]) -> None:
    canonical_urls = sorted({canonicalize_url(url) for url in urls})
    lines = ["Programme URL:", "", *[f"- {url}" for url in canonical_urls]]
    Path(path).write_text("\n".join(lines) + "\n")


def load_programme_manifest(path: str) -> list[tuple[str, str]]:
    urls = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line.startswith("- "):
            canonical = canonicalize_url(line[2:])
            if not _PROGRAMME_URL_RE.match(canonical):
                raise ValueError(f"Unsupported programme URL: {canonical}")
            urls.append(canonical)
    if not urls:
        raise ValueError("Manifest must contain at least 1 URL")
    if len(set(urls)) != len(urls):
        raise ValueError("Manifest contains duplicate canonical URLs")
    page_ids = [derive_page_id(url) for url in urls]
    if len(set(page_ids)) != len(page_ids):
        raise ValueError("Manifest contains duplicate page_id values")
    return list(zip(page_ids, urls, strict=True))
