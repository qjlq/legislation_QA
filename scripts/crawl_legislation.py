#!/usr/bin/env python3
"""爬取香港政府法例PDF文档"""
import asyncio
import argparse
from dataclasses import replace
from pathlib import Path

from cityu_ai.config import build_legislation_settings
from cityu_ai.crawler.legislation import crawl_legislation_pdfs


def main():
    parser = argparse.ArgumentParser(description="爬取香港政府法例PDF文档")
    parser.add_argument("--limit", type=int, default=50, help="处理的PDF数量限制")
    parser.add_argument("--sitemap", type=str, help="sitemap文件路径（覆盖默认）")
    args = parser.parse_args()
    
    settings = build_legislation_settings()
    
    # 如果有自定义sitemap路径，更新设置
    if args.sitemap:
        settings = replace(settings, sitemap_path=args.sitemap)
    
    print(f"开始爬取法例PDF（限制: {args.limit}个）")
    print(f"Sitemap: {settings.sitemap_path}")
    print(f"PDF存储: {settings.raw_pdf_root}")
    print(f"文本存储: {settings.text_root}")
    
    # 创建输出目录
    Path(settings.raw_pdf_root).mkdir(parents=True, exist_ok=True)
    Path(settings.text_root).mkdir(parents=True, exist_ok=True)
    
    # 运行爬虫
    pages = asyncio.run(crawl_legislation_pdfs(settings, limit=args.limit))
    
    print(f"完成爬取 {len(pages)} 个PDF文档")
    print(f"结果保存到: {settings.crawl_output}")
    
    # 统计成功和失败的数量
    success = sum(1 for p in pages if p["extraction_tier"] not in ["error", "pdf-error"])
    errors = len(pages) - success
    if errors > 0:
        print(f"警告: {errors} 个文档处理失败")
    
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    exit(main())