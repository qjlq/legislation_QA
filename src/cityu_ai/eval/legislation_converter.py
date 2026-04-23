import json
import re
from pathlib import Path
from typing import TypedDict, NotRequired
import hashlib

from cityu_ai.crawler.legislation_manifest import derive_legislation_page_id


class LegislationQACase(TypedDict):

    question: str
    answer: str
    context: str
    source_url: str
    page_title: str
    difficulty: str


class EnhancedLegislationCase(TypedDict):

    question_id: str
    task_type: str
    programme_name: NotRequired[str]
    expected_page_ids: list[str]
    expected_sections: list[str]
    question: str
    key_points: list[str]
    reference_answer: str
    notes: NotRequired[str]


def extract_key_points_from_context(context: str, question: str) -> list[str]:

    key_points = []
    

    sections = re.findall(r'^#\s+(.+)$', context, re.MULTILINE)
    if sections:
        key_points.append(f"涉及章节: {sections[0]}")
    

    provisions = re.findall(r'第\s*\d+\s*[条条款项]|[Ss]ection\s+\d+', context)
    if provisions:
        key_points.append(f"相关条款: {provisions[0]}")
    

    legal_terms = re.findall(r'(簡稱|適用|定義|規定|例外|條件|範圍)', question)
    if legal_terms:
        key_points.append(f"法律概念: {legal_terms[0]}")
    else:

        question_keywords = re.findall(r'[\u4e00-\u9fff]{2,}|[A-Za-z]{4,}', question)
        if question_keywords:
            key_points.append(f"核心概念: {question_keywords[0]}")
    
    return key_points if key_points else ["需要人工标注关键点"]


def generate_reference_answer(answer: str, context: str) -> str:

    if answer and not answer.startswith("根据相关法条规定"):
        return answer

    excerpt = context[:200].replace('\n', ' ').strip()
    return f"根据相关法条规定: {excerpt}..."


def determine_task_type(question: str) -> str:

    question_lower = question.lower()
    
    # some of pdf is cn
    if any(keyword in question for keyword in ['定义', '含义', '解释', '什么是']):
        return "definition"
    elif any(keyword in question for keyword in ['适用', '范围', '条件', '要求']):
        return "applicability"
    elif any(keyword in question for keyword in ['规定', '条款', '内容', '要求']):
        return "provisions"
    elif any(keyword in question for keyword in ['处罚', '罚则', '责任', '后果']):
        return "penalty"
    elif any(keyword in question for keyword in ['程序', '流程', '步骤', '申请']):
        return "procedure"
    else:
        return "general"


def generate_question_id(source_url: str, question: str, index: int) -> str:


    cap_match = re.search(r'cap(\d+[A-Z]?)', source_url, re.IGNORECASE)
    cap_code = cap_match.group(0).lower() if cap_match else "legislation"
    
    question_hash = hashlib.md5(question.encode('utf-8')).hexdigest()[:6]
    
    return f"{cap_code}-{question_hash}-{index:03d}"


def extract_sections_from_context(context: str) -> list[str]:

    sections = []

    page_match = re.match(r'^#\s+(Page\s+\d+|第\s*\d+\s*页)', context)
    if page_match:
        sections.append(page_match.group(1))
    
    law_match = re.search(r'《([^》]+)》', context)
    if law_match:
        sections.append(law_match.group(1))
    
    return sections if sections else ["法规正文"]


def convert_legislation_qa(
    input_path: str,
    output_path: str,
    version: str = "legislation-1.0",
    description: str = "dataset"
) -> None:

    with open(input_path, 'r', encoding='utf-8') as f:
        raw_cases = json.load(f)
    
    enhanced_cases = []
    
    for i, raw_case in enumerate(raw_cases):

        question = raw_case.get("question", "")
        answer = raw_case.get("answer", "")
        context = raw_case.get("context", "")
        source_url = raw_case.get("source_url", "")
        page_title = raw_case.get("page_title", "")
        

        question_id = generate_question_id(source_url, question, i)
        task_type = determine_task_type(question)
        expected_page_ids = [derive_legislation_page_id(source_url)]
        expected_sections = extract_sections_from_context(context)
        key_points = extract_key_points_from_context(context, question)
        reference_answer = generate_reference_answer(answer, context)
   
        enhanced_case: EnhancedLegislationCase = {
            "question_id": question_id,
            "task_type": task_type,
            "programme_name": page_title, 
            "expected_page_ids": expected_page_ids,
            "expected_sections": expected_sections,
            "question": question,
            "key_points": key_points,
            "reference_answer": reference_answer,
            "notes": f"chose: {raw_case.get('difficulty', 'unknown')}",
        }
        
        enhanced_cases.append(enhanced_case)
    
    dataset = {
        "version": version,
        "description": description,
        "cases": enhanced_cases,
    }
    
    # 写入输出文件
    output_dir = Path(output_path).parent
    output_dir.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(dataset, f, ensure_ascii=False, indent=2)
    
    print(f"finished: {len(enhanced_cases)} total")
    print(f"output path: {output_path}")