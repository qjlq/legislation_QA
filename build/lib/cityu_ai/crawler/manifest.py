import hashlib
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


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






