from dataclasses import dataclass
from urllib.parse import urljoin

from bs4 import BeautifulSoup


@dataclass(frozen=True)
class ExtractedPage:
    url: str
    title: str
    text: str
    html: str


def extract_page(url: str, html: str) -> ExtractedPage:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else url
    text = " ".join(soup.get_text(" ", strip=True).split())
    return ExtractedPage(url=url, title=title, text=text, html=html)


def extract_links(base_url: str, html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for anchor in soup.select("a[href]"):
        links.append(urljoin(base_url, anchor["href"]))
    return links
