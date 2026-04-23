#!/usr/bin/env python3


import sys
from pathlib import Path
from cityu_ai.eval.legislation_converter import convert_legislation_qa


def main():
    input_path = Path("benchmarks/legislation_qa.json")
    output_path = Path("benchmarks/legislation_eval_qa.json")
    
    if not input_path.exists():
  
        print("run: python scripts/generate_legislation_qa.py")
        return 1
    
    print(f"read file: {input_path}")
    print(f"output file: {output_path}")
    
    try:
        convert_legislation_qa(
            str(input_path),
            str(output_path),
            version="legislation-1.0",
            description="dataset is pdf"
        )

        return 0
    except Exception as e:
        print(f": {e}")
        return 1


if __name__ == "__main__":
    exit(main())