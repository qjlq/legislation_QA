import re
from urllib.parse import urlsplit, urlunsplit

from cityu_ai.models import Settings

PROGRAMME_DETAIL_RE = re.compile(
    r"^https://www\.cityu\.edu\.hk/(?:en/)?pg/programme/program-list/2026/.*/p\d+/?$"
)
TUITION_FEE_RE = re.compile(
    r"^https://www\.cityu\.edu\.hk/sgs/tuitionfee/sf_p\d+\.htm$"
)


def normalize_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), parts.query, ""))


def should_visit(settings: Settings, url: str) -> bool:
    normalized = normalize_url(url)
    parts = urlsplit(normalized)
    if parts.netloc != settings.allowed_host:
        return False
    if normalized == normalize_url(settings.seed_url):
        return True
    if not any(normalized.startswith(prefix) for prefix in settings.allowed_prefixes):
        return False
    return bool(PROGRAMME_DETAIL_RE.match(normalized) or TUITION_FEE_RE.match(normalized))
