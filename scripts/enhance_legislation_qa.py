#!/usr/bin/env python3
"""增强法例QA数据集脚本"""

import sys
from pathlib import Path
from cityu_ai.eval.legislation_converter import convert_legislation_qa


def main():
    # 输入输出路径
    input_path = Path("benchmarks/legislation_qa.json")
    output_path = Path("benchmarks/legislation_eval_qa.json")
    
    if not input_path.exists():
        print(f"错误: 找不到输入文件 {input_path}")
        print("请先运行QA生成脚本: python scripts/generate_legislation_qa.py")
        return 1
    
    print(f"读取输入文件: {input_path}")
    print(f"输出文件: {output_path}")
    
    try:
        convert_legislation_qa(
            str(input_path),
            str(output_path),
            version="legislation-1.0",
            description="香港政府法例PDF QA评估数据集（自动增强版），包含50个法例问答对"
        )
        print("增强完成!")
        return 0
    except Exception as e:
        print(f"增强失败: {e}")
        return 1


if __name__ == "__main__":
    exit(main())