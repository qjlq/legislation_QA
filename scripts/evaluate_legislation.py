#!/usr/bin/env python3


from dataclasses import replace
from inspect import signature

from cityu_ai.config import build_legislation_eval_settings
from cityu_ai.eval.legislation_runner import run_legislation_evaluation


def build_legislation_eval_settings_enhanced():

    return replace(
        build_legislation_eval_settings(),

        generation_model="qwen3.5:4b",
        generation_request_timeout=600.0,
        retrieval_top_k=4,
    )


def main(build_settings=build_legislation_eval_settings_enhanced, 
         run=run_legislation_evaluation, 
         progress_printer=print):

    settings = build_settings()
    if "progress" in signature(run).parameters:
        return run(settings, progress=progress_printer)
    return run(settings)


if __name__ == "__main__":
    print("=" * 60)
    print("legislation system")
    print("=" * 60)
    print()
    
    import sys
    from pathlib import Path
    
    required_files = [
        ("legislation list", Path("docs/Legislation URL.md")),
        ("legislation dataset", Path("benchmarks/legislation_eval_qa.json")),
        ("legislation index", Path("artifacts/indexes/legislation")),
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
        print("please run follow command:")
        print("  1. crawl: python scripts/crawl_legislation.py")
        print("  2. indexing: python scripts/build_legislation_indexes.py")
        print("  3. url list: python scripts/generate_legislation_manifest.py")
        print("  4. make QA set: python scripts/enhance_legislation_qa.py")
        sys.exit(1)
    
    settings = build_legislation_eval_settings_enhanced()
    print("setting:")
    print(f"  file: {settings.manifest_path}")
    print(f"  test file path: {settings.benchmark_path}")
    print(f"  result path: {settings.result_root}")
    print(f"  index path: {settings.index_root}")
    print(f"  ollama: {settings.generation_model}")
    print()
    
    print("start...")
    print()
    result_dir = main()
    print()
    print(f"complete result at: {result_dir}")
    print()
    print("summery:")
    print(f"  • {result_dir}/summary.json ")
    print(f"  • {result_dir}/summary.csv ")
    print(f"  • {result_dir}/run-metadata.json ")
    print(f"  • {result_dir}/retrievals.jsonl ")
    print(f"  • {result_dir}/answers.jsonl ")