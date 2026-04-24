#!/usr/bin/env python3
"""为法例PDF文档构建向量索引"""
import json
from pathlib import Path
from typing import List, Dict

from cityu_ai.config import build_legislation_settings
from cityu_ai.indexing.builder import build_indexes


def load_legislation_pages(crawl_output: str) -> List[Dict]:
    """加载爬取的法例页面数据"""
    with open(crawl_output, 'r', encoding='utf-8') as f:
        return json.load(f)


def convert_to_programme_format(pages: List[Dict]) -> List[Dict]:
    """将法例页面数据转换为程序页面格式（兼容现有索引构建）"""
    converted = []
    for page in pages:
        content = page.get("content", "")
        converted_page = {
            "page_id": page["page_id"],
            "source_url": page["source_url"],
            "page_title": page.get("page_title", ""),
            "programme_name": page.get("page_title", ""),  # 使用page_title作为programme_name
            "tuition_fee_url": None,  # 法例没有学费URL
            "academic_unit": "legislation",  # 固定值
            "page_type": "legislation",  # 固定值
            "crawl_time": page["crawl_time"],
            "raw_html_path": page.get("raw_pdf_path", ""),  # PDF路径
            "markdown_path": page.get("text_path", ""),  # 文本路径
            "markdown": content,  # 使用content作为markdown
            "extraction_tier": page.get("extraction_tier", "pdf"),
            "selected_selector": "pdf",  # 固定值
            "content_length_chars": len(content),
            "content_length_lines": content.count('\n') + 1,
            "markdown_heading_count": content.count('#'),
            "markdown_table_count": 0,  # PDF通常没有表格
            "markdown_list_count": content.count('\n- ') + content.count('\n* '),  # 粗略计数
            "diagnostic_notes": page.get("diagnostic_notes", []),
        }
        converted.append(converted_page)
    return converted


def main():
    settings = build_legislation_settings()
    
    # 确保输出目录存在
    Path(settings.index_root).mkdir(parents=True, exist_ok=True)
    
    print(f"加载法例文档数据: {settings.crawl_output}")
    pages = load_legislation_pages(settings.crawl_output)
    
    # 过滤掉提取失败的文档
    valid_pages = [p for p in pages if p.get('extraction_tier') not in ['error', 'pdf-error'] and p.get('content')]
    print(f"有效文档: {len(valid_pages)}/{len(pages)}")
    
    if not valid_pages:
        print("错误: 没有有效的文档可索引")
        return 1
    
    # 转换为程序页面格式
    print("转换数据格式以兼容索引构建...")
    programme_pages = convert_to_programme_format(valid_pages)
    
    # 保存转换后的数据到临时文件，供build_indexes使用
    temp_crawl_output = Path(settings.crawl_output).parent / "programme_format_pages.json"
    with open(temp_crawl_output, 'w', encoding='utf-8') as f:
        json.dump(programme_pages, f, indent=2, ensure_ascii=False)
    
    # 创建临时设置对象，指向临时文件
    # 我们需要修改settings的crawl_output，但settings是frozen的
    # 使用dataclasses.replace创建新对象
    from dataclasses import replace
    temp_settings = replace(settings, crawl_output=str(temp_crawl_output))
    
    print("开始构建向量索引...")
    try:
        build_indexes(temp_settings)
    except Exception as e:
        print(f"索引构建失败: {e}")
        # 清理临时文件
        if temp_crawl_output.exists():
            temp_crawl_output.unlink()
        return 1
    
    print(f"索引构建完成: {settings.index_root}")
    
    # 清理临时文件
    if temp_crawl_output.exists():
        temp_crawl_output.unlink()
    
    return 0


if __name__ == "__main__":
    exit(main())