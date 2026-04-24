#!/usr/bin/env python3
"""从爬取数据生成法例清单文件"""
import json
import sys
from pathlib import Path

from cityu_ai.crawler.legislation_manifest import write_legislation_manifest


def main() -> int:
    # 输入文件路径
    input_path = Path("artifacts/legislation/pages.json")
    # 输出文件路径
    output_path = Path("docs/Legislation URL.md")
    
    print(f"读取爬取数据: {input_path}")
    
    # 检查输入文件是否存在
    if not input_path.exists():
        print(f"错误: 输入文件不存在: {input_path}", file=sys.stderr)
        print("请先运行爬虫脚本: scripts/crawl_legislation.py", file=sys.stderr)
        return 1
    
    try:
        # 读取 JSON 数据
        with input_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        print(f"错误: JSON 格式无效: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"错误: 读取文件失败: {e}", file=sys.stderr)
        return 1
    
    # 提取所有 source_url 字段
    urls = []
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            print(f"警告: 第 {i} 项不是字典对象，已跳过", file=sys.stderr)
            continue
        source_url = item.get("source_url")
        if not source_url:
            print(f"警告: 第 {i} 项缺少 source_url 字段，已跳过", file=sys.stderr)
            continue
        urls.append(source_url)
    
    # 验证至少找到一个 URL
    if not urls:
        print("错误: 未找到任何 PDF URL", file=sys.stderr)
        return 1
    
    print(f"找到 {len(urls)} 个 PDF URL")
    
    # 去重（write_legislation_manifest 会进行规范化并去重）
    unique_count = len(set(urls))
    if unique_count < len(urls):
        print(f"移除 {len(urls) - unique_count} 个重复 URL")
    
    try:
        # 写入清单文件
        print(f"生成清单文件: {output_path}")
        write_legislation_manifest(str(output_path), urls)
    except Exception as e:
        print(f"错误: 生成清单文件失败: {e}", file=sys.stderr)
        return 1
    
    print(f"成功生成清单文件，包含 {unique_count} 个唯一 URL")
    return 0


if __name__ == "__main__":
    sys.exit(main())