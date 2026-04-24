#!/usr/bin/env python3
"""从法例文档生成QA评估数据集"""
import json
import random
import re
from pathlib import Path
from typing import List, Dict, Optional

from cityu_ai.config import build_legislation_settings


def load_legislation_pages(crawl_output: str) -> List[Dict]:
    with open(crawl_output, 'r', encoding='utf-8') as f:
        return json.load(f)


def extract_key_phrases(text: str, max_phrases: int = 5) -> List[str]:
    """从文本中提取关键短语（简化版）"""
    # 查找标题（以#开头）
    headings = re.findall(r'^#+\s+(.+)$', text, re.MULTILINE)
    # 查找大写单词序列（可能为法律术语）
    capital_sequences = re.findall(r'\b[A-Z][A-Z\s]+\b', text)
    # 查找"第X条"模式
    article_patterns = re.findall(r'第[零一二三四五六七八九十百]+条', text)
    
    phrases = headings + capital_sequences + article_patterns
    # 去重并限制长度
    unique_phrases = []
    seen = set()
    for phrase in phrases:
        phrase = phrase.strip()
        if phrase and phrase not in seen and len(phrase) < 50:
            seen.add(phrase)
            unique_phrases.append(phrase)
    
    return unique_phrases[:max_phrases]


def generate_questions_from_text_simple(text: str, num_questions: int = 3) -> List[str]:
    """使用简单规则从文本生成问题（无需LLM）"""
    key_phrases = extract_key_phrases(text, max_phrases=num_questions * 2)
    questions = []
    
    question_templates = [
        "什么是{}？",
        "{}的定义是什么？",
        "{}的适用条件是什么？",
        "关于{}有哪些规定？",
        "{}的例外情况有哪些？",
    ]
    
    for phrase in key_phrases[:num_questions]:
        template = random.choice(question_templates)
        question = template.format(phrase)
        questions.append(question)
    
    # 如果关键短语不足，添加一些通用问题
    if len(questions) < num_questions:
        generic_questions = [
            "该法例的主要目的是什么？",
            "本法规定了哪些主要内容？",
            "违反本法规定会有什么后果？",
            "本法何时生效？",
            "本法适用于哪些对象？",
        ]
        questions.extend(random.sample(generic_questions, min(num_questions - len(questions), len(generic_questions))))
    
    return questions[:num_questions]


def generate_answer_from_context_simple(question: str, context: str) -> str:
    """从上下文生成简单答案（模拟）"""
    # 在实际实现中，这里应该使用LLM生成答案
    # 为了简化，我们返回一个占位符答案
    return f"根据相关法条规定，{question}的答案可在上述文本中找到具体说明。"
    
    # 如果想要更真实的实现，可以在这里集成Ollama
    # 但为了测试目的，我们使用简单版本


def try_llama_generation(prompt: str, model: str = 'qwen3.5:4b') -> Optional[str]:
    """尝试使用Ollama生成内容（如果可用）"""
    try:
        import ollama
        response = ollama.chat(
            model=model,
            messages=[{'role': 'user', 'content': prompt}]
        )
        return response['message']['content']
    except ImportError:
        print("警告: ollama库未安装，使用简单生成模式")
        return None
    except Exception as e:
        print(f"Ollama生成失败: {e}")
        return None


def main():
    settings = build_legislation_settings()
    
    # 检查是否有爬取数据
    crawl_output_path = Path(settings.crawl_output)
    if not crawl_output_path.exists():
        print(f"错误: 爬取数据不存在: {crawl_output_path}")
        print("请先运行: python scripts/crawl_legislation.py")
        return 1
    
    pages = load_legislation_pages(settings.crawl_output)
    
    # 过滤有效页面
    valid_pages = [p for p in pages if p.get('content') and len(p.get('content', '')) > 100]
    if not valid_pages:
        print("错误: 没有有效的文档内容")
        return 1
    
    # 选择部分文档生成QA（最多10个）
    max_pages = min(10, len(valid_pages))
    selected_pages = random.sample(valid_pages, max_pages)
    
    print(f"从 {len(selected_pages)} 个文档生成QA对...")
    
    qa_pairs = []
    for i, page in enumerate(selected_pages, 1):
        content = page.get('content', '')
        page_title = page.get('page_title', f"文档{i}")
        
        print(f"处理文档 {i}/{len(selected_pages)}: {page_title}")
        
        # 生成问题（每个文档1-2个问题）
        num_questions = random.randint(1, 2)
        questions = generate_questions_from_text_simple(content, num_questions=num_questions)
        
        for question in questions:
            # 尝试使用LLM生成答案，否则使用简单答案
            answer = None
            llm_answer = try_llama_generation(
                f"问题: {question}\n\n基于以下上下文回答：\n{content[:1500]}\n\n请提供准确、简洁的答案。",
                model=settings.generation_model
            )
            
            if llm_answer:
                answer = llm_answer
            else:
                answer = generate_answer_from_context_simple(question, content)
            
            qa_pairs.append({
                "question": question,
                "answer": answer,
                "context": content[:1000],  # 保留部分上下文
                "source_url": page.get('source_url', ''),
                "page_title": page_title,
                "difficulty": random.choice(["easy", "medium", "hard"]),
            })
    
    # 保存QA数据集
    output_path = Path(settings.benchmark_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(qa_pairs, f, indent=2, ensure_ascii=False)
    
    print(f"\n生成 {len(qa_pairs)} 个QA对")
    print(f"保存到: {output_path}")
    
    # 显示示例
    if qa_pairs:
        print("\n示例QA对:")
        for i, qa in enumerate(qa_pairs[:2], 1):
            print(f"{i}. 问题: {qa['question'][:50]}...")
            print(f"   答案: {qa['answer'][:50]}...")
            print()
    
    return 0


if __name__ == "__main__":
    exit(main())