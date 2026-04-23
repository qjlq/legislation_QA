#!/usr/bin/env python3

import json
from pathlib import Path
from typing import List, Dict

from cityu_ai.config import build_legislation_settings
from cityu_ai.indexing.builder import build_indexes


def load_legislation_pages(crawl_output: str) -> List[Dict]:
    with open(crawl_output, 'r', encoding='utf-8') as f:
        return json.load(f)


def convert_to_programme_format(pages: List[Dict]) -> List[Dict]:
    converted = []
    for page in pages:
        content = page.get("content", "")
        converted_page = {
            "page_id": page["page_id"],
            "source_url": page["source_url"],
            "page_title": page.get("page_title", ""),
            "programme_name": page.get("page_title", ""),  
            "tuition_fee_url": None,  
            "academic_unit": "legislation", 
            "page_type": "legislation", 
            "crawl_time": page["crawl_time"],
            "raw_html_path": page.get("raw_pdf_path", ""), 
            "markdown_path": page.get("text_path", ""), 
            "markdown": content,  
            "extraction_tier": page.get("extraction_tier", "pdf"),
            "selected_selector": "pdf",  
            "content_length_chars": len(content),
            "content_length_lines": content.count('\n') + 1,
            "markdown_heading_count": content.count('#'),
            "markdown_table_count": 0,  
            "markdown_list_count": content.count('\n- ') + content.count('\n* '),  
            "diagnostic_notes": page.get("diagnostic_notes", []),
        }
        converted.append(converted_page)
    return converted


def main():
    settings = build_legislation_settings()
    
    
    Path(settings.index_root).mkdir(parents=True, exist_ok=True)
    
    print(f"total file: {settings.crawl_output}")
    pages = load_legislation_pages(settings.crawl_output)
    
    valid_pages = [p for p in pages if p.get('extraction_tier') not in ['error', 'pdf-error'] and p.get('content')]
    print(f"vail file: {len(valid_pages)}/{len(pages)}")
    
    if not valid_pages:
        print("error: no vail file")
        return 1
    
    
    programme_pages = convert_to_programme_format(valid_pages)
    
    temp_crawl_output = Path(settings.crawl_output).parent / "programme_format_pages.json"
    with open(temp_crawl_output, 'w', encoding='utf-8') as f:
        json.dump(programme_pages, f, indent=2, ensure_ascii=False)
    
    from dataclasses import replace
    temp_settings = replace(settings, crawl_output=str(temp_crawl_output))
    
    print("indexing...")
    try:
        build_indexes(temp_settings)
    except Exception as e:
        print(f"indexing : {e}")
        if temp_crawl_output.exists():
            temp_crawl_output.unlink()
        return 1
    
    print(f"index complete: {settings.index_root}")
    
    if temp_crawl_output.exists():
        temp_crawl_output.unlink()
    
    return 0


if __name__ == "__main__":
    exit(main())