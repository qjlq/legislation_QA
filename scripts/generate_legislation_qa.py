#!/usr/bin/env python3
import hashlib
import json
import random
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from cityu_ai.config import build_legislation_settings


RANDOM_SEED = 42
# both rule setting base on the observation on raw pdf
NOISE_PHRASES = {
    "page",
    "page 1",
    "page 2",
    "page 3",
    "page 4",
    "version date",
    "last updated date",
    "gazette number",
    "enacted by",
    "repealed by",
    "chapter:",
    "cap.",
    "appendix",
    "附註",
    "附注",
    "註釋",
    "注释",
    "已取消",
    "cancelled",
    "关于",
    "本法",
    "香港法例",
    "e-legislation",
}

STRICT_EXCLUDED_TITLE_PATTERNS = [
    r"\bSuspense Account\b",
    r"\bReserve Fund\b",
    r"\bCapital Investment Fund\b",
    r"\bLoan Fund\b",
    r"\bLotteries Fund\b",
    r"\bFund\b",
    r"暫記帳",
    r"基金",
    r"\bNotice\b",
    r"權力及職責.?公告",
    r"Powers and Duties",
]

KEEP_TITLE_HINTS = [
    r"Ordinance",
    r"Regulation",
    r"Rules",
    r"Order",
    r"By-law",
    r"條例",
    r"規例",
    r"規則",
    r"令",
    r"附例",
    r"公告",
]

DIRTY_PHRASE_PATTERNS = [
    r"須在",
    r"所指",
    r"的一方",
    r"不得",
    r"可以",
    r"應",
    r"凡",
    r"如.*所述",
    r"按照.*規則",
    r"依據.*條",
    r"根據.*條",
    r"第\s*[IVXLCM]+\s*號命令",
    r"rule\s+\d+",
]

ENGLISH_STOP_PHRASE_ENDINGS = {
    "by", "of", "and", "or", "upon", "in", "on", "with", "also", "to", "for", "from", "under"
}

TASK_PRIORITY = [
    "definitions",
    "applicability",
    "procedure",
    "conditions",
    "powers",
    "penalty",
    "exception",
    "summary",
]


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_title(raw_title: str) -> str:
    title = normalize_whitespace(raw_title)
    title = re.sub(r"\s+\(\s+", " (", title)
    title = re.sub(r"\s+\)\s+", ") ", title)
    return title.strip()


def extract_chinese_title(title: str) -> str:
    m = re.search(r"(《[^》]+》)", title)
    return m.group(1) if m else ""


def extract_english_title(title: str) -> str:
    title = normalize_title(title)
    title = re.sub(r"《[^》]+》", "", title).strip()
    title = re.sub(r"\s{2,}", " ", title)
    if re.search(r"(Ordinance|Rules|Regulation|Order|By-law|Notice)$", title, re.IGNORECASE):
        return title
    return ""


def canonical_title_key(title: str) -> str:
    title = normalize_title(title)
    zh = extract_chinese_title(title)
    en = extract_english_title(title)

    if zh:
        base = zh
    elif en:
        base = en
    else:
        base = title

    base = base.lower()
    base = re.sub(r"[《》()（）\-_,.;:]", " ", base)
    base = re.sub(r"\b(ordinance|rules|regulation|order|by law|by-law|notice)\b", "", base)
    base = re.sub(r"\s+", " ", base).strip()
    return base


def choose_display_title(title: str) -> str:
    title = normalize_title(title)
    zh = extract_chinese_title(title)
    en = extract_english_title(title)

    if zh and en:
        return f"{zh} {en}"
    if zh:
        return zh
    if en:
        return en
    return title


def load_legislation_pages(crawl_output: str) -> List[Dict]:
    with open(crawl_output, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("爬取数据格式错误：顶层应为列表")
    return data


def clean_text_for_analysis(text: str) -> str:
    text = text or ""
    text = re.sub(r"\bPage\s+\d+\b", " ", text, flags=re.IGNORECASE)

    meta_line_patterns = [
        r"^Version Date:.*$",
        r"^Last updated date:.*$",
        r"^Gazette Number:.*$",
        r"^Enacted by.*$",
        r"^Repealed by.*$",
        r"^Chapter:.*$",
        r"^Cap\.\s*\d+.*$",
        r"^Status:.*$",
        r"^Remarks:.*$",
        r"^已取消.*$",
        r"^Cancelled.*$",
    ]
    for pattern in meta_line_patterns:
        text = re.sub(pattern, " ", text, flags=re.IGNORECASE | re.MULTILINE)

    return text.strip()


def title_has_keep_hint(title: str) -> bool:
    return any(re.search(p, title, re.IGNORECASE) for p in KEEP_TITLE_HINTS)


def is_noise_phrase(phrase: str) -> bool:
    p = normalize_whitespace(phrase).strip("：:;；,.，。()（）[]【】\"'").lower()
    if not p:
        return True
    if p in NOISE_PHRASES:
        return True
    if re.fullmatch(r"page\s*\d+", p):
        return True
    if re.fullmatch(r"第?\s*\d+\s*頁", p):
        return True
    if re.fullmatch(r"\d+", p):
        return True
    if len(p) <= 1:
        return True
    if p in {"规定", "內容", "内容", "情况", "条件", "对象", "问题", "条文", "關於", "关于"}:
        return True
    return False


def is_bad_english_term(term: str) -> bool:
    t = normalize_whitespace(term).strip(".,;:()[]\"'").lower()
    if not t:
        return True

    words = t.split()
    if len(words) > 4:
        return True

    if words[-1] in ENGLISH_STOP_PHRASE_ENDINGS:
        return True

    if any(w in ENGLISH_STOP_PHRASE_ENDINGS for w in words):
        # 引号术语若包含停用尾词，通常也不可靠
        if len(words) >= 2 and words[-1] in ENGLISH_STOP_PHRASE_ENDINGS:
            return True

    if re.fullmatch(r"(and|or|also|by|of|upon|in|on|with|under|to|for|from)", t):
        return True

    return False


def is_dirty_phrase(phrase: str) -> bool:
    p = normalize_whitespace(phrase).strip("：:;；,.，。()（）[]【】\"'")
    if not p:
        return True

    if len(p) > 30:
        return True

    if any(re.search(pattern, p, re.IGNORECASE) for pattern in DIRTY_PHRASE_PATTERNS):
        return True

    if p.count(" ") >= 5 and not re.search(r"(Ordinance|Rules|Regulation|Order|By-law)", p, re.IGNORECASE):
        return True

    if re.search(r"(所|時|时|須|须|應|应|可|不得|為|为)$", p):
        return True

    function_words = ["的", "所", "須", "应", "應", "在", "由", "按", "依", "就"]
    fw_count = sum(p.count(w) for w in function_words)
    if fw_count >= 4:
        return True

    if re.search(r"第\s*[IVXLCM]+\s*號命令", p, re.IGNORECASE):
        return True

    if re.fullmatch(r"[A-Za-z ]+", p) and is_bad_english_term(p):
        return True

    return False


def has_substantive_legal_structure(text: str) -> bool:
    if not text or len(text) < 250:
        return False

    positive_patterns = [
        r"第[0-9零一二三四五六七八九十百千]+条",
        r"\bsection\s+\d+[a-z]?\b",
        r"\barticle\s+\d+[a-z]?\b",
        r"\bregulation\s+\d+[a-z]?\b",
        r"\brule\s+\d+[a-z]?\b",
        r"释义",
        r"定義",
        r"定义",
        r"罪行",
        r"罰則",
        r"处罚",
        r"罰款",
        r"監禁",
        r"豁免",
        r"適用",
        r"适用",
        r"上訴",
        r"上诉",
        r"程序",
        r"權力",
        r"权力",
        r"責任",
        r"职责",
        r"不得",
        r"可處",
        r"可处",
        r"須",
        r"应",
        r"應",
    ]

    matches = sum(1 for p in positive_patterns if re.search(p, text, re.IGNORECASE))
    refs = (
        len(re.findall(r"第[0-9零一二三四五六七八九十百千]+条", text))
        + len(re.findall(r"\b[Ss]ection\s+\d+[A-Za-z]?\b", text))
        + len(re.findall(r"\b[Rr]ule\s+\d+[A-Za-z]?\b", text))
        + len(re.findall(r"\b[Rr]egulation\s+\d+[A-Za-z]?\b", text))
    )
    return matches >= 3 or refs >= 3


def looks_like_cross_reference_heavy_text(text: str) -> bool:
    lines = [normalize_whitespace(x) for x in text.splitlines() if normalize_whitespace(x)]
    if not lines:
        return True

    ref_like = 0
    substantive = 0

    for line in lines[:80]:
        if re.search(r"\b(section|rule|regulation|article)\s+\d+[a-z]?\b", line, re.IGNORECASE):
            if any(x in line.lower() for x in ["under", "deemed under", "pursuant to", "within the meaning of"]):
                ref_like += 1
        if any(x in line for x in ["是指", "指", "不得", "可處", "可处", "須", "应", "應", "罰款", "監禁", "適用", "适用"]):
            substantive += 1

    return ref_like >= 3 and substantive == 0


def is_strictly_excluded_by_title(page: Dict) -> bool:
    title = normalize_title(page.get("page_title", ""))
    if not title:
        return False

    if title_has_keep_hint(title):
        if re.search(r"\bSuspense Account\b", title, re.IGNORECASE):
            return True
        if re.search(r"\bReserve Fund\b", title, re.IGNORECASE):
            return True
        return False

    return any(re.search(p, title, re.IGNORECASE) for p in STRICT_EXCLUDED_TITLE_PATTERNS)


def is_likely_non_ordinance_document(page: Dict) -> bool:
    title = normalize_title(page.get("page_title", ""))
    content = (page.get("content") or "").strip()
    combined = f"{title}\n{content[:3000]}"

    if is_strictly_excluded_by_title(page):
        return True

    risky_patterns = [
        r"\bSuspense Account\b",
        r"\bReserve Fund\b",
        r"\bCapital Investment Fund\b",
        r"\bLoan Fund\b",
        r"\bLotteries Fund\b",
        r"暫記帳",
        r"基金",
        r"\bNotice\b",
        r"權力及職責.?公告",
        r"Powers and Duties",
        r"\bCancelled\b",
        r"已取消",
    ]

    hit_risky = any(re.search(p, combined, re.IGNORECASE) for p in risky_patterns)
    if not hit_risky:
        return False

    if not has_substantive_legal_structure(content):
        return True

    if looks_like_cross_reference_heavy_text(content):
        return True

    return False


def is_mostly_metadata(text: str) -> bool:
    if not text:
        return True

    meta_markers = [
        "Version Date",
        "Last updated date",
        "Gazette Number",
        "Enacted by",
        "Repealed by",
        "Remarks",
        "已取消",
        "Cancelled",
        "Chapter:",
        "Cap.",
    ]
    meta_hits = sum(text.count(m) for m in meta_markers)
    article_hits = len(re.findall(r"第[0-9零一二三四五六七八九十百千]+条", text))
    section_hits = len(re.findall(r"\b[Ss]ection\s+\d+[A-Za-z]?\b", text))

    return meta_hits >= 3 and (article_hits + section_hits) == 0


def is_good_qa_source(page: Dict) -> bool:
    content = page.get("content", "")
    if not isinstance(content, str) or len(content.strip()) < 250:
        return False
    if is_likely_non_ordinance_document(page):
        return False
    if is_mostly_metadata(content):
        return False
    if not has_substantive_legal_structure(content):
        return False
    return True


def deduplicate_pages_by_title(pages: List[Dict]) -> List[Dict]:
    grouped: Dict[str, List[Dict]] = {}
    for page in pages:
        key = canonical_title_key(page.get("page_title", ""))
        grouped.setdefault(key, []).append(page)

    selected = []
    for _, group in grouped.items():
        group_sorted = sorted(
            group,
            key=lambda p: (
                len(p.get("content", "") or ""),
                len(normalize_title(p.get("page_title", ""))),
                1 if extract_chinese_title(normalize_title(p.get("page_title", ""))) else 0,
                1 if extract_english_title(normalize_title(p.get("page_title", ""))) else 0,
            ),
            reverse=True,
        )
        selected.append(group_sorted[0])

    return selected


def split_sentences(text: str) -> List[str]:
    if not text:
        return []
    parts = re.split(r"(?<=[。；！？!?])\s+|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


def extract_defined_terms(text: str, max_terms: int = 10) -> List[str]:
    text = clean_text_for_analysis(text)
    terms = []

    patterns = [
        r"“([^”]{2,24})”\s*(?:是指|指|means)",
        r"'([^']{2,24})'\s*means",
        r'"([^"]{2,24})"\s*means',
        r"([\u4e00-\u9fffA-Za-z（）()\-]{2,18})是指",
    ]

    for pattern in patterns:
        for m in re.findall(pattern, text, re.IGNORECASE):
            term = normalize_whitespace(m).strip("：:;；,.，。()（）[]【】\"'")
            if not term or is_noise_phrase(term) or is_dirty_phrase(term):
                continue
            if term not in terms:
                terms.append(term)
            if len(terms) >= max_terms:
                return terms

    # 对英文未加引号定义项采取更严格规则
    for m in re.findall(r"\b([A-Z][A-Za-z\-]{2,20}(?: [A-Z][A-Za-z\-]{2,20}){0,2})\s+means\b", text):
        term = normalize_whitespace(m).strip("：:;；,.，。()（）[]【】\"'")
        if not term or is_noise_phrase(term) or is_dirty_phrase(term) or is_bad_english_term(term):
            continue
        if term not in terms:
            terms.append(term)
        if len(terms) >= max_terms:
            return terms

    return terms


def extract_structural_refs(text: str, max_refs: int = 6) -> List[str]:
    refs = []
    patterns = [
        r"第[0-9零一二三四五六七八九十百千]+条",
        r"\b[Ss]ection\s+\d+[A-Za-z]?\b",
        r"\b[Rr]ule\s+\d+[A-Za-z]?\b",
        r"\b[Rr]egulation\s+\d+[A-Za-z]?\b",
    ]
    for pattern in patterns:
        for m in re.findall(pattern, text):
            ref = normalize_whitespace(m)
            if ref not in refs:
                refs.append(ref)
            if len(refs) >= max_refs:
                return refs
    return refs


def extract_candidate_sentences(text: str) -> List[Tuple[str, str]]:
    sentences = split_sentences(clean_text_for_analysis(text))
    candidates: List[Tuple[str, str]] = []

    for s in sentences:
        if len(s) < 12:
            continue
        s_norm = normalize_whitespace(s)

        if re.search(r"(是指|means)", s_norm, re.IGNORECASE):
            candidates.append(("definitions", s_norm))

        if re.search(r"(適用於|适用于|適用|适用)", s_norm):
            candidates.append(("applicability", s_norm))

        if re.search(r"(申請|申请|上訴|上诉|程序|提交|送達|送达|送交|呈交|登記|登记|發出|发出|通知)", s_norm):
            candidates.append(("procedure", s_norm))

        if re.search(r"(除非|不得|只有|方可|限額|限额|期限|不少於|不少于|不超逾|不超過|不得超逾|不得超過)", s_norm):
            candidates.append(("conditions", s_norm))

        if re.search(r"(有權|有权|權力|权力|職責|职责|須|必须|應|应)", s_norm):
            candidates.append(("powers", s_norm))

        if re.search(r"(罪行|罰款|罚款|監禁|监禁|可處|可处|定罪)", s_norm):
            candidates.append(("penalty", s_norm))

        if re.search(r"(豁免|例外|except|unless)", s_norm, re.IGNORECASE):
            candidates.append(("exception", s_norm))

    return candidates


def extract_subject_from_sentence(sentence: str, task_type: str) -> Optional[str]:
    s = normalize_whitespace(sentence)

    if task_type == "definitions":
        patterns = [
            r"“([^”]{2,24})”\s*(?:是指|指|means)",
            r"'([^']{2,24})'\s*means",
            r'"([^"]{2,24})"\s*means',
            r"([\u4e00-\u9fffA-Za-z（）()\-]{2,18})是指",
        ]
        for pattern in patterns:
            m = re.search(pattern, s, re.IGNORECASE)
            if m:
                term = normalize_whitespace(m.group(1)).strip("：:;；,.，。()（）[]【】\"'")
                if term and not is_noise_phrase(term) and not is_dirty_phrase(term):
                    return term
        return None

    topic_patterns = [
        r"(司法程序)",
        r"(法律程序)",
        r"(上訴程序|上诉程序)",
        r"(申請程序|申请程序)",
        r"(登記程序|登记程序)",
        r"(費用|收费|費用事項|费用事项)",
        r"(法定語文|法定语文)",
        r"(陪審團|陪审团)",
        r"(陪審員|陪审员)",
        r"(申請人|申请人)",
        r"(公職|公职)",
        r"(法官|裁判官|司法人員|司法人员)",
        r"(委員會|委员会)",
    ]
    for pattern in topic_patterns:
        m = re.search(pattern, s, re.IGNORECASE)
        if m:
            subject = normalize_whitespace(m.group(1))
            if subject and not is_noise_phrase(subject) and not is_dirty_phrase(subject):
                return subject

    if task_type == "procedure":
        patterns = [
            r"([\u4e00-\u9fffA-Za-z]{2,12}程序)",
            r"([\u4e00-\u9fffA-Za-z]{2,12}申請)",
            r"([\u4e00-\u9fffA-Za-z]{2,12}上訴)",
            r"([\u4e00-\u9fffA-Za-z]{2,12}费用)",
            r"([\u4e00-\u9fffA-Za-z]{2,12}費用)",
        ]
        for pattern in patterns:
            m = re.search(pattern, s)
            if m:
                subject = normalize_whitespace(m.group(1))
                if subject and not is_noise_phrase(subject) and not is_dirty_phrase(subject):
                    return subject

    if task_type == "applicability":
        patterns = [
            r"適用於([\u4e00-\u9fffA-Za-z]{2,16})",
            r"适用于([\u4e00-\u9fffA-Za-z]{2,16})",
        ]
        for pattern in patterns:
            m = re.search(pattern, s)
            if m:
                subject = normalize_whitespace(m.group(1))
                if subject and not is_noise_phrase(subject) and not is_dirty_phrase(subject):
                    return subject

    return None


def make_question_from_sentence(task_type: str, sentence: str, title: str) -> Optional[Dict]:
    title = choose_display_title(title)
    sentence = normalize_whitespace(sentence)
    subject = extract_subject_from_sentence(sentence, task_type)

    if task_type == "definitions":
        if not subject:
            return None
        return {
            "task_type": "definitions",
            "question": f"{title}如何定义“{subject}”？",
            "anchor": subject,
            "anchor_type": "defined-term",
            "trigger_sentence": sentence,
        }

    if task_type == "applicability":
        if subject:
            return {
                "task_type": "applicability",
                "question": f"{title}适用于哪些{subject}？",
                "anchor": subject,
                "anchor_type": "applicability-subject",
                "trigger_sentence": sentence,
            }
        return {
            "task_type": "applicability",
            "question": f"{title}适用于哪些对象或情况？",
            "anchor": "适用",
            "anchor_type": "applicability-sentence",
            "trigger_sentence": sentence,
        }

    if task_type == "procedure":
        if subject:
            return {
                "task_type": "procedure",
                "question": f"{title}对{subject}有什么要求？",
                "anchor": subject,
                "anchor_type": "procedure-subject",
                "trigger_sentence": sentence,
            }
        return {
            "task_type": "procedure",
            "question": f"{title}对程序有什么要求？",
            "anchor": "程序",
            "anchor_type": "procedure-sentence",
            "trigger_sentence": sentence,
        }

    if task_type == "conditions":
        if subject:
            return {
                "task_type": "conditions",
                "question": f"根据{title}，{subject}需要符合哪些条件或限制？",
                "anchor": subject,
                "anchor_type": "conditions-subject",
                "trigger_sentence": sentence,
            }
        return {
            "task_type": "conditions",
            "question": f"根据{title}，必须符合哪些条件或限制？",
            "anchor": "条件",
            "anchor_type": "conditions-sentence",
            "trigger_sentence": sentence,
        }

    if task_type == "powers":
        if subject:
            return {
                "task_type": "powers",
                "question": f"{title}对{subject}规定了哪些权力或职责？",
                "anchor": subject,
                "anchor_type": "powers-subject",
                "trigger_sentence": sentence,
            }
        return {
            "task_type": "powers",
            "question": f"{title}规定了哪些权力或职责？",
            "anchor": "权力职责",
            "anchor_type": "powers-sentence",
            "trigger_sentence": sentence,
        }

    if task_type == "penalty":
        if subject:
            return {
                "task_type": "penalty",
                "question": f"违反{title}中关于{subject}的规定可能承担什么后果？",
                "anchor": subject,
                "anchor_type": "penalty-subject",
                "trigger_sentence": sentence,
            }
        return {
            "task_type": "penalty",
            "question": f"违反{title}可能承担什么后果？",
            "anchor": "处罚",
            "anchor_type": "penalty-sentence",
            "trigger_sentence": sentence,
        }

    if task_type == "exception":
        if subject:
            return {
                "task_type": "exception",
                "question": f"{title}对{subject}规定了哪些豁免或例外情况？",
                "anchor": subject,
                "anchor_type": "exception-subject",
                "trigger_sentence": sentence,
            }
        return {
            "task_type": "exception",
            "question": f"{title}规定了哪些豁免或例外情况？",
            "anchor": "豁免",
            "anchor_type": "exception-sentence",
            "trigger_sentence": sentence,
        }

    return None


def generate_realistic_questions(text: str, page_title: str, num_questions: int = 3) -> List[Dict]:
    title = normalize_title(page_title)
    candidates = extract_candidate_sentences(text)

    by_type: Dict[str, List[str]] = {k: [] for k in TASK_PRIORITY}
    for task_type, sentence in candidates:
        if sentence not in by_type[task_type]:
            by_type[task_type].append(sentence)

    questions: List[Dict] = []
    seen_questions = set()

    for task_type in TASK_PRIORITY:
        if len(questions) >= num_questions:
            break

        for sentence in by_type.get(task_type, []):
            item = make_question_from_sentence(task_type, sentence, title)
            if not item:
                continue
            q = item["question"]
            if not is_valid_question(q):
                continue
            if q in seen_questions:
                continue

            questions.append(item)
            seen_questions.add(q)
            break

    if len(questions) < num_questions:
        title_disp = choose_display_title(title)
        fallback_questions = [
            ("summary", f"{title_disp}主要规范什么事项？", title_disp, "title-summary"),
            ("summary", f"{title_disp}的主要内容是什么？", title_disp, "title-provisions"),
            ("applicability", f"{title_disp}适用于哪些对象或情况？", "适用", "title-applicability"),
        ]
        for task_type, q, anchor, anchor_type in fallback_questions:
            if q not in seen_questions and is_valid_question(q):
                questions.append({
                    "task_type": task_type,
                    "question": q,
                    "anchor": anchor,
                    "anchor_type": anchor_type,
                    "trigger_sentence": "",
                })
                seen_questions.add(q)
            if len(questions) >= num_questions:
                break

    return questions[:num_questions]


def generate_fallback_structural_questions(text: str, page_title: str, num_questions: int = 1) -> List[Dict]:
    title = choose_display_title(page_title)
    refs = extract_structural_refs(text, max_refs=8)

    questions = []
    seen = set()

    for ref in refs:
        if re.fullmatch(r"第[0-9零一二三四五六七八九十百千]+条", ref):
            q = f"{title}中，{ref}主要涉及什么内容？"
            task_type = "summary"
        elif re.fullmatch(r"[Ss]ection\s+\d+[A-Za-z]?", ref):
            q = f"{title}中，{ref}主要涉及什么内容？"
            task_type = "summary"
        elif re.fullmatch(r"[Rr]ule\s+\d+[A-Za-z]?", ref):
            q = f"{title}中，{ref}主要规定了什么程序要求？"
            task_type = "procedure"
        elif re.fullmatch(r"[Rr]egulation\s+\d+[A-Za-z]?", ref):
            q = f"{title}中，{ref}主要规定了什么？"
            task_type = "summary"
        else:
            continue

        if q not in seen and is_valid_question(q):
            questions.append({
                "task_type": task_type,
                "question": q,
                "anchor": ref,
                "anchor_type": "structural-ref",
                "trigger_sentence": "",
            })
            seen.add(q)

        if len(questions) >= num_questions:
            break

    return questions[:num_questions]


def deduplicate_questions(questions: List[Dict]) -> List[Dict]:
    result = []
    seen_q = set()
    seen_signature = set()

    for item in questions:
        q = normalize_whitespace(item["question"])
        sig = (item.get("task_type", ""), item.get("anchor_type", ""), item.get("anchor", ""))

        if q in seen_q:
            continue
        if sig in seen_signature and item.get("anchor_type") != "defined-term":
            continue

        seen_q.add(q)
        seen_signature.add(sig)
        result.append(item)

    return result


def generate_questions(text: str, page_title: str, num_questions: int = 2) -> List[Dict]:
    realistic = generate_realistic_questions(text, page_title=page_title, num_questions=max(3, num_questions))
    fallback = generate_fallback_structural_questions(text, page_title=page_title, num_questions=1)
    combined = deduplicate_questions(realistic + fallback)
    return combined[: max(2, num_questions)]


def is_valid_question(question: str) -> bool:
    q = normalize_whitespace(question).lower()

    bad_patterns = [
        r"page\s*\d+",
        r"关于page",
        r"page \d+的",
        r"该法例的主要目的是什么",
        r"本法规定了哪些主要内容",
        r"什么是《.+》",
        r"什么是.+ordinance",
        r"什么是.+rules",
        r"什么是.+regulation",
        r"什么是.+order",
        r"如何定义有关术语",
    ]
    if any(re.search(p, q) for p in bad_patterns):
        return False

    if len(q) < 8:
        return False

    return True


def extract_query_keywords(question: str, anchor: str = "") -> List[str]:
    keywords: List[str] = []

    if anchor:
        keywords.append(anchor)

    quoted = re.findall(r"“([^”]+)”", question)
    keywords.extend(quoted)

    structural = []
    structural.extend(re.findall(r"第[0-9零一二三四五六七八九十百千]+条", question))
    structural.extend(re.findall(r"\b[Ss]ection\s+\d+[A-Za-z]?\b", question))
    structural.extend(re.findall(r"\b[Rr]ule\s+\d+[A-Za-z]?\b", question))
    structural.extend(re.findall(r"\b[Rr]egulation\s+\d+[A-Za-z]?\b", question))
    keywords.extend(structural)

    semantic_terms = [
        "适用", "定義", "定义", "处罚", "罪行", "豁免",
        "权力", "權力", "职责", "程序", "条件", "限制",
        "内容", "內容", "术语", "上诉", "上訴", "申请", "申請",
        "司法程序", "法律程序", "費用", "费用", "法定語文", "法定语文",
        "申請人", "申请人", "公職", "公职", "委員會", "委员会",
    ]
    keywords.extend([t for t in semantic_terms if t in question])

    result = []
    seen = set()
    for k in keywords:
        kk = normalize_whitespace(k)
        if kk and kk not in seen and not is_noise_phrase(kk) and not is_dirty_phrase(kk):
            seen.add(kk)
            result.append(kk)

    return result


def score_sentence(question: str, sentence: str, keywords: List[str]) -> int:
    score = 0
    s = normalize_whitespace(sentence)
    s_lower = s.lower()
    q_lower = question.lower()

    for kw in keywords:
        if kw and kw in s:
            score += 3

    substantive_terms = [
        "是指", "指", "means", "不得", "可處", "可处",
        "除非", "适用", "適用", "豁免", "罰款", "監禁",
        "須", "应", "應", "可", "包括", "申請", "申请", "上訴", "上诉",
        "程序", "權力", "权力", "職責", "职责"
    ]
    if any(x in s for x in substantive_terms):
        score += 2

    if re.search(r"^(第[0-9零一二三四五六七八九十百千]+条|\(?[0-9]+\)|\([a-z]\))", s):
        score += 2

    cross_ref_terms = ["under section", "deemed under", "pursuant to", "within the meaning of"]
    if any(x in s_lower for x in cross_ref_terms):
        score -= 2

    if re.search(r"\b(section|rule|regulation)\s+\d+", q_lower):
        if re.search(r"\b(section|rule|regulation)\s+\d+", s_lower):
            if not any(x in s for x in substantive_terms):
                score -= 1

    if len(s) < 8:
        score -= 2

    return score


def retrieve_relevant_sentences(question: str, context: str, anchor: str = "", top_k: int = 3) -> List[str]:
    sentences = split_sentences(context)
    keywords = extract_query_keywords(question, anchor)
    scored: List[Tuple[int, str]] = []

    for s in sentences:
        score = score_sentence(question, s, keywords)
        if score > 0:
            scored.append((score, s))

    scored.sort(key=lambda x: x[0], reverse=True)

    results = []
    seen = set()
    for _, sent in scored:
        norm = normalize_whitespace(sent)
        if norm not in seen:
            seen.add(norm)
            results.append(sent)
        if len(results) >= top_k:
            break

    return results


def extract_ordinance_like_names(text: str) -> List[str]:
    names = []

    patterns = [
        r"《[^》]{2,40}》",
        r"\b[A-Z][A-Za-z ,()\-]{2,60}(?:Ordinance|Rules|Regulation|Order|By-law|Notice)\b",
    ]
    for pattern in patterns:
        for m in re.findall(pattern, text):
            name = normalize_whitespace(m)
            if name and name not in names:
                names.append(name)

    return names


def evidence_matches_document(page_title: str, evidence: List[str]) -> bool:
    # 第五轮：更宽松，仅在明确主体是另一法规时否决
    title_key = canonical_title_key(page_title)
    joined = "\n".join(evidence)
    names = extract_ordinance_like_names(joined)

    if not names:
        return True

    mismatch_count = 0
    for name in names:
        name_key = canonical_title_key(name)
        if not name_key:
            continue
        if name_key != title_key and name_key not in title_key and title_key not in name_key:
            mismatch_count += 1

    return mismatch_count < 2


def has_substantive_evidence(question: str, evidence: List[str], page_title: str = "", task_type: str = "") -> bool:
    if not evidence:
        return False

    joined = "\n".join(evidence)
    q_lower = question.lower()

    if page_title and not evidence_matches_document(page_title, evidence):
        if task_type not in {"summary", "applicability"}:
            return False

    substantive_markers = [
        "是指", "指", "means", "不得", "可處", "可处",
        "須", "应", "應", "罰款", "監禁", "適用", "适用",
        "包括", "上訴", "上诉", "申請", "申请", "程序", "權力", "权力"
    ]

    if task_type == "definitions":
        return any(x in joined for x in ["是指", "指", "means"])

    if task_type in {"penalty", "exception"}:
        return any(x in joined for x in ["罰款", "罚款", "監禁", "监禁", "罪行", "豁免", "例外", "except", "unless"])

    if task_type in {"procedure", "conditions", "powers"}:
        return any(x in joined for x in substantive_markers)

    if task_type in {"summary", "applicability"}:
        return len(evidence) >= 1

    if re.search(r"\b(section|rule|regulation)\s+\d+", q_lower):
        if looks_like_cross_reference_heavy_text(joined):
            return False

    return any(x in joined for x in substantive_markers)


def generate_answer_from_context_simple(question: str, context: str, anchor: str = "") -> str:
    relevant = retrieve_relevant_sentences(question, context, anchor=anchor, top_k=3)
    if relevant:
        return "\n".join(f"- {s}" for s in relevant)
    return "根据提供的上下文无法确定。"


def try_llama_generation(question: str, context: str, anchor: str = "", model: str = "qwen3.5:4b") -> Optional[str]:
    try:
        import ollama

        evidence = retrieve_relevant_sentences(question, context, anchor=anchor, top_k=5)
        if not evidence:
            return None
        # use chinese since the legislation file is chinese
        prompt = f"""你是一个法律问答助手。请严格依据以下证据回答问题，不要补充外部知识，不要编造。
如果证据不足，请明确回答：根据提供的上下文无法确定。

问题：
{question}

证据：
{chr(10).join(f"- {x}" for x in evidence)}

要求：
1. 回答准确、简洁
2. 尽量直接概括条文内容
3. 若涉及条件、例外、处罚、程序，请分点列出
4. 不要提及“根据以上证据”之类套话
"""

        response = ollama.chat(
            model=model,
            messages=[{"role": "user", "content": prompt}]
        )
        content = response.get("message", {}).get("content", "").strip()
        return content or None

    except ImportError:
        print("error: ollama need")
        return None
    except Exception as e:
        print(f"Ollama error: {e}")
        return None


def answer_is_inconsistent(answer: str, page_title: str) -> bool:
    if not answer:
        return True

    bad_markers = [
        "无法确定该条款与",
        "与本条例相关性",
        "主要涉及另一部条例",
        "文本内容主要涉及另一部条例",
    ]
    if any(marker in answer for marker in bad_markers):
        return True

    return False


def estimate_difficulty(task_type: str, evidence: List[str]) -> str:
    total_len = sum(len(x) for x in evidence)

    if task_type in {"definitions"} and len(evidence) <= 2:
        return "easy"

    if task_type in {"applicability", "procedure", "conditions", "powers", "penalty", "exception"}:
        return "medium" if total_len < 260 else "hard"

    if len(evidence) >= 3:
        return "medium"

    return "easy"


def build_question_id(page: Dict, index: int) -> str:
    source_url = page.get("source_url", "") or ""
    page_title = page.get("page_title", "") or ""
    raw = f"{page_title}|{source_url}|{index}"
    digest = hashlib.md5(raw.encode("utf-8")).hexdigest()[:8]

    cap_match = re.search(r"(cap\.?\s*[0-9a-z\-]+)", f"{page_title} {source_url}", re.IGNORECASE)
    cap_part = cap_match.group(1).lower().replace(" ", "").replace(".", "") if cap_match else "leg"

    return f"{cap_part}-{digest}-{index:03d}"


def build_key_points(anchor: str, evidence: List[str]) -> List[str]:
    points = []
    if anchor:
        points.append(f"核心概念: {anchor}")

    for sent in evidence[:2]:
        snippet = normalize_whitespace(sent)
        if len(snippet) > 90:
            snippet = snippet[:90] + "..."
        points.append(f"证据句: {snippet}")

    return points


def is_valid_qa(question: str, answer: str, evidence: List[str], page_title: str, task_type: str) -> bool:
    if not is_valid_question(question):
        return False
    if not evidence:
        return False
    if not has_substantive_evidence(question, evidence, page_title=page_title, task_type=task_type):
        return False
    if "page 1" in question.lower() or "page 2" in question.lower():
        return False
    if answer_is_inconsistent(answer, page_title):
        return False

    # 第五轮：不同类型采用不同容错
    if answer.strip() == "根据提供的上下文无法确定。":
        return task_type in {"summary"}

    return True


def main():
    random.seed(RANDOM_SEED)
    settings = build_legislation_settings()

    crawl_output_path = Path(settings.crawl_output)
    if not crawl_output_path.exists():
        print(f"error: {crawl_output_path}")
        print("请先运行: python scripts/crawl_legislation.py")
        return 1

    try:
        pages = load_legislation_pages(settings.crawl_output)
    except Exception as e:
        print(f"error: {e}")
        return 1

    valid_pages = []
    skipped_pages = []

    for page in pages:
        content = page.get("content", "")
        if not isinstance(content, str):
            skipped_pages.append((page.get("page_title", "未知文档"), "content不是字符串"))
            continue

        if is_good_qa_source(page):
            valid_pages.append(page)
        else:
            skipped_pages.append((page.get("page_title", "未知文档"), "不适合生成法规QA"))

    deduped_pages = deduplicate_pages_by_title(valid_pages)

    if not deduped_pages:
        print("错误: 没有适合生成QA的法例文档")
        return 1

    # max_pages = min(10, len(deduped_pages))
    max_pages = len(deduped_pages)
    selected_pages = random.sample(deduped_pages, max_pages)

    print(f"原始文档数: {len(pages)}")
    print(f"过滤后保留: {len(valid_pages)}")
    print(f"标题去重后: {len(deduped_pages)}")
    print(f"跳过文档数: {len(skipped_pages)}")
    print(f"抽样生成QA的文档数: {len(selected_pages)}")

    qa_pairs = []
    qa_index = 1

    for i, page in enumerate(selected_pages, 1):
        content = page.get("content", "")
        page_title = choose_display_title(page.get("page_title", f"文档{i}"))

        print(f"\n处理文档 {i}/{len(selected_pages)}: {page_title}")

        num_questions = random.randint(1, 2)
        question_items = generate_questions(
            content,
            page_title=page_title,
            num_questions=num_questions,
        )

        generated_for_page = 0

        for item in question_items:
            question = item["question"]
            task_type = item["task_type"]
            anchor = item.get("anchor", "")
            anchor_type = item.get("anchor_type", "")

            evidence = retrieve_relevant_sentences(question, content, anchor=anchor, top_k=3)
            if not evidence:
                print(f"  - 跳过问题（无证据）: {question}")
                continue

            if not has_substantive_evidence(question, evidence, page_title=page_title, task_type=task_type):
                print(f"  - 跳过问题（证据不足）: {question}")
                continue

            llm_answer = try_llama_generation(
                question=question,
                context=content,
                anchor=anchor,
                model=getattr(settings, "generation_model", "qwen3.5:4b"),
            )

            answer = llm_answer or generate_answer_from_context_simple(
                question=question,
                context=content,
                anchor=anchor,
            )

            if not is_valid_qa(question, answer, evidence, page_title=page_title, task_type=task_type):
                print(f"  - 跳过低质量QA: {question}")
                continue

            qa_pairs.append({
                "question_id": build_question_id(page, qa_index),
                "task_type": task_type,
                "programme_name": page_title,
                "expected_page_ids": [page.get("page_id", "")] if page.get("page_id") else [],
                "expected_sections": [anchor] if anchor else [],
                "question": question,
                "key_points": build_key_points(anchor, evidence),
                "reference_answer": answer,
                "evidence": evidence,
                "context": content[:1500],
                "source_url": page.get("source_url", ""),
                "difficulty": estimate_difficulty(task_type, evidence),
                "notes": f"自动生成的第五轮平衡版法例QA案例，anchor_type: {anchor_type}",
            })
            print(f"  + 已生成QA: {question}")
            qa_index += 1
            generated_for_page += 1

        # at least 1 question for 1 file
        if generated_for_page == 0:
            fallback_question = f"{page_title}主要规范什么事项？"
            evidence = retrieve_relevant_sentences(fallback_question, content, anchor=page_title, top_k=3)
            if not evidence:
                evidence = split_sentences(content)[:2]

            if evidence:
                answer = try_llama_generation(
                    question=fallback_question,
                    context=content,
                    anchor=page_title,
                    model=getattr(settings, "generation_model", "qwen3.5:4b"),
                ) or generate_answer_from_context_simple(
                    question=fallback_question,
                    context=content,
                    anchor=page_title,
                )

                if not answer_is_inconsistent(answer, page_title):
                    qa_pairs.append({
                        "question_id": build_question_id(page, qa_index),
                        "task_type": "summary",
                        "programme_name": page_title,
                        "expected_page_ids": [page.get("page_id", "")] if page.get("page_id") else [],
                        "expected_sections": [],
                        "question": fallback_question,
                        "key_points": build_key_points(page_title, evidence),
                        "reference_answer": answer,
                        "evidence": evidence,
                        "context": content[:1500],
                        "source_url": page.get("source_url", ""),
                        "difficulty": "easy",
                        "notes": "自动生成的第五轮平衡版保底概览题",
                    })
                    print(f"  + 已生成保底QA: {fallback_question}")
                    qa_index += 1

    output_path = Path(settings.benchmark_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(qa_pairs, f, indent=2, ensure_ascii=False)

    print(f"\n生成完成，共 {len(qa_pairs)} 个QA对")
    print(f"保存到: {output_path}")

    if skipped_pages:
        print("\n部分被跳过的文档示例:")
        for title, reason in skipped_pages[:10]:
            print(f"- {title} ({reason})")

    if qa_pairs:
        print("\n示例QA对:")
        for i, qa in enumerate(qa_pairs[:3], 1):
            print(f"{i}. 问题: {qa['question']}")
            print(f"   答案: {qa['reference_answer'][:150]}...")
            print(f"   证据: {qa['evidence'][:2]}")
            print()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())