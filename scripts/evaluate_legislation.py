#!/usr/bin/env python3
"""法例评估入口脚本"""

from dataclasses import replace
from inspect import signature

from cityu_ai.config import build_legislation_eval_settings
from cityu_ai.eval.legislation_runner import run_legislation_evaluation


def build_legislation_eval_settings_enhanced():
    """构建增强的法例评估设置"""
    return replace(
        build_legislation_eval_settings(),
        # 可以在此覆盖特定配置
        generation_model="qwen3.5:4b",
        generation_request_timeout=600.0,
        retrieval_top_k=4,
    )


def main(build_settings=build_legislation_eval_settings_enhanced, 
         run=run_legislation_evaluation, 
         progress_printer=print):
    """法例评估主函数"""
    settings = build_settings()
    if "progress" in signature(run).parameters:
        return run(settings, progress=progress_printer)
    return run(settings)


if __name__ == "__main__":
    print("=" * 60)
    print("法例评估系统")
    print("=" * 60)
    print()
    
    # 验证前置条件
    import sys
    from pathlib import Path
    
    # 检查必需文件
    required_files = [
        ("法例清单文件", Path("docs/Legislation URL.md")),
        ("法例评估数据集", Path("benchmarks/legislation_eval_qa.json")),
        ("法例索引目录", Path("artifacts/indexes/legislation")),
    ]
    
    missing_files = []
    for desc, path in required_files:
        if not path.exists():
            missing_files.append((desc, path))
    
    if missing_files:
        print("错误: 缺少必需文件:")
        for desc, path in missing_files:
            print(f"  • {desc}: {path}")
        print()
        print("请确保以下步骤已完成:")
        print("  1. 运行爬虫: python scripts/crawl_legislation.py")
        print("  2. 构建索引: python scripts/build_legislation_indexes.py")
        print("  3. 生成清单: python scripts/generate_legislation_manifest.py")
        print("  4. 增强QA数据: python scripts/enhance_legislation_qa.py")
        sys.exit(1)
    
    # 显示配置信息
    settings = build_legislation_eval_settings_enhanced()
    print("配置信息:")
    print(f"  清单文件: {settings.manifest_path}")
    print(f"  基准测试: {settings.benchmark_path}")
    print(f"  结果目录: {settings.result_root}")
    print(f"  索引目录: {settings.index_root}")
    print(f"  生成模型: {settings.generation_model}")
    print()
    
    # 运行评估
    print("开始评估...")
    print()
    result_dir = main()
    print()
    print(f"评估完成! 结果保存在: {result_dir}")
    print()
    print("评估摘要文件:")
    print(f"  • {result_dir}/summary.json - JSON格式摘要")
    print(f"  • {result_dir}/summary.csv - CSV格式摘要")
    print(f"  • {result_dir}/run-metadata.json - 运行元数据")
    print(f"  • {result_dir}/retrievals.jsonl - 检索结果")
    print(f"  • {result_dir}/answers.jsonl - 答案结果")