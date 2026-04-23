#!/usr/bin/env python3


import json
import sys
from dataclasses import replace
from inspect import signature
from pathlib import Path

from cityu_ai.config import build_legislation_eval_settings
from cityu_ai.eval.legislation_runner import run_legislation_evaluation
import cityu_ai.config
print("CONFIG MODULE:", cityu_ai.config.__file__)
print("build_legislation_eval_settings from:", build_legislation_eval_settings.__module__)


def build_legislation_eval_settings_enhanced():

    return replace(
        build_legislation_eval_settings(),

        generation_model="qwen3.5:9b",
        generation_request_timeout=600.0,
        retrieval_top_k=4,
    )


def _validate_benchmark_format(path: Path) -> tuple[int, str]:

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        raise ValueError(f"无法读取 benchmark 文件: {e}") from e

    if isinstance(data, dict):
        cases = data.get("cases")
        if not isinstance(cases, list):
            raise ValueError("benchmark 文件格式错误：对象格式下必须包含列表字段 'cases'")
        version = str(data.get("version", "unknown"))
        return len(cases), version

    if isinstance(data, list):
        return len(data), "generated-legislation-qa"

    raise ValueError("benchmark 文件格式错误：应为对象或列表")


def main(
    build_settings=build_legislation_eval_settings_enhanced,
    run=run_legislation_evaluation,
    progress_printer=print,
):

    settings = build_settings()
    if "progress" in signature(run).parameters:
        return run(settings, progress=progress_printer)
    return run(settings)


if __name__ == "__main__":
    print("=" * 60)
    print("legislation system")
    print("=" * 60)
    print()

    required_files = [
        ("法例清单文件", Path("docs/Legislation URL.md")),
        ("法例评估数据集", Path("benchmarks/legislation_qa.json")),
        ("法例索引目录", Path("artifacts/indexes/legislation")),
    ]

    missing_files = []
    for desc, path in required_files:
        if not path.exists():
            missing_files.append((desc, path))

    if missing_files:
        print("error: miss_file:")
        for desc, path in missing_files:
            print(f"  • {desc}: {path}")
        print()
        print("请确保以下步骤已完成:")
        print("  1. 运行爬虫: python scripts/crawl_legislation.py")
        print("  2. 构建索引: python scripts/build_legislation_indexes.py")
        print("  3. 生成清单: python scripts/generate_legislation_manifest.py")
        print("  4. 生成QA数据: python scripts/generate_legislation_qa.py")
        sys.exit(1)

    settings = build_legislation_eval_settings_enhanced()

    # 额外检查 benchmark 格式
    try:
        benchmark_count, benchmark_version = _validate_benchmark_format(Path(settings.benchmark_path))
    except ValueError as e:
        print(f"错误: {e}")
        sys.exit(1)

    print("配置信息:")
    print(f"  清单文件: {settings.manifest_path}")
    print(f"  基准测试: {settings.benchmark_path}")
    print(f"  Benchmark版本: {benchmark_version}")
    print(f"  Benchmark题目数: {benchmark_count}")
    print(f"  结果目录: {settings.result_root}")
    print(f"  索引目录: {settings.index_root}")
    print(f"  生成模型: {settings.generation_model}")
    print(f"  检索Top-K: {settings.retrieval_top_k}")
    print()

    print("开始评估...")
    print()

    try:
        result_dir = main()
    except Exception as e:
        print(f"评估失败: {e}")
        sys.exit(1)

    print()
    print(f"complete result at: {result_dir}")
    print()
    print("summery:")
    print(f"  • {result_dir}/summary.json ")
    print(f"  • {result_dir}/summary.csv ")
    print(f"  • {result_dir}/run-metadata.json ")
    print(f"  • {result_dir}/retrievals.jsonl ")
    print(f"  • {result_dir}/answers.jsonl ")