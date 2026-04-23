import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from tqdm import tqdm

from cityu_ai.crawler.sitemap_parser import load_sitemap_manifest
from cityu_ai.crawler.pdf_extractor import extract_pdf_content
from cityu_ai.crawler.playwright_client import PlaywrightFetcher


async def crawl_legislation_pdfs(settings, fetcher=None, limit: int = 50) -> list[dict]:

    # crawl PDF

    fetcher = fetcher or PlaywrightFetcher()
    await fetcher.start()
    
    raw_root = Path(settings.raw_pdf_root)
    text_root = Path(settings.text_root)
    raw_root.mkdir(parents=True, exist_ok=True)
    text_root.mkdir(parents=True, exist_ok=True)
    
    #add PDF URL
    pdf_entries = load_sitemap_manifest(settings.sitemap_path, limit=limit)
    
    pages: list[dict] = []
    progress = tqdm(total=len(pdf_entries))
    
    try:
        for page_id, pdf_url in pdf_entries:
            progress.set_description(f"Fetching {page_id}")
            
            try:
                # Downl
                pdf_bytes = await fetcher.fetch_pdf(pdf_url)
                crawl_time = datetime.now(UTC).isoformat()
                
                # backup raw
                raw_path = raw_root / f"{page_id}.pdf"
                raw_path.write_bytes(pdf_bytes)
                
                # extact pdf
                extraction = extract_pdf_content(pdf_bytes)
                
                # save text
                text_path = text_root / f"{page_id}.txt"
                text_path.write_text(extraction.content, encoding='utf-8')
                

                pdf_title = extraction.metadata.get('Title', '')
                if not pdf_title:

                    pdf_title = Path(pdf_url).stem.replace('-', ' ').title()
                
                pages.append({
                    "page_id": page_id,
                    "source_url": pdf_url,
                    "page_title": pdf_title,
                    "document_type": "legislation",
                    "crawl_time": crawl_time,
                    "raw_pdf_path": str(raw_path),
                    "text_path": str(text_path),
                    "content": extraction.content,
                    "extraction_tier": extraction.extraction_tier,
                    "page_count": extraction.page_count,
                    "metadata": extraction.metadata,
                    "diagnostic_notes": list(extraction.diagnostic_notes),
                })
                
            except Exception as exc:
                print(f"Error processing {pdf_url}: {exc}")
                pages.append({
                    "page_id": page_id,
                    "source_url": pdf_url,
                    "page_title": "",
                    "document_type": "legislation",
                    "crawl_time": datetime.now(UTC).isoformat(),
                    "raw_pdf_path": "",
                    "text_path": "",
                    "content": "",
                    "extraction_tier": "error",
                    "page_count": 0,
                    "metadata": {},
                    "diagnostic_notes": [f"Processing error: {exc}"],
                })
            
            progress.update(1)
            
    finally:
        progress.close()
        await fetcher.stop()
    
    output = Path(settings.crawl_output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(pages, indent=2, ensure_ascii=False))
    
    return pages