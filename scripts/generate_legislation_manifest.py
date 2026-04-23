#!/usr/bin/env python3
"""从爬取数据生成法例清单文件"""
import json
import sys
from pathlib import Path

from cityu_ai.crawler.legislation_manifest import write_legislation_manifest


def main() -> int:

    input_path = Path("artifacts/legislation/pages.json")

    output_path = Path("docs/Legislation URL.md")
    
    print(f"读取爬取数据: {input_path}")
    

    if not input_path.exists():
        print(f"错误: 输入文件不存在: {input_path}", file=sys.stderr)
        print("请先运行爬虫脚本: scripts/crawl_legislation.py", file=sys.stderr)
        return 1
    
    try:

        with input_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        print(f"错误: JSON 格式无效: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"错误: 读取文件失败: {e}", file=sys.stderr)
        return 1
    

    urls = []
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            print(f"警告: 第 {i} 项不是字典对象，已跳过", file=sys.stderr)
            continue
        source_url = item.get("source_url")
        if not source_url:
            print(f"need source_url ", file=sys.stderr)
            continue
        urls.append(source_url)
    
    if not urls:
        print("错误: 未找到任何 PDF URL", file=sys.stderr)
        return 1
    
    print(f"找到 {len(urls)} 个 PDF URL")
    

    unique_count = len(set(urls))
    if unique_count < len(urls):
        print(f"移除 {len(urls) - unique_count} 个重复 URL")
    
    try:

        print(f"生成清单文件: {output_path}")
        write_legislation_manifest(str(output_path), urls)
    except Exception as e:
        print(f"error: 生成清单文件失败: {e}", file=sys.stderr)
        return 1
    
    print(f" {unique_count} URL")
    return 0


if __name__ == "__main__":
    sys.exit(main())