import json
import re
import time
from dataclasses import replace
from pathlib import Path

import streamlit as st

from cityu_ai.config import build_legislation_eval_settings
from cityu_ai.qa.pipeline import answer_question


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


def build_app_settings():
    """Build app settings for the QA frontend."""
    base_settings = build_legislation_eval_settings()
    return replace(
        base_settings,
        retrieval_top_k=4,
        generation_model="qwen3.5:4b",
        generation_request_timeout=600.0,
    )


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


def title_has_keep_hint(title: str) -> bool:
    return any(re.search(p, title, re.IGNORECASE) for p in KEEP_TITLE_HINTS)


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
    lines = [normalize_whitespace(x) for x in (text or "").splitlines() if normalize_whitespace(x)]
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


def is_strictly_excluded_by_title(title: str) -> bool:
    title = normalize_title(title)
    if not title:
        return False

    if title_has_keep_hint(title):
        if re.search(r"\bSuspense Account\b", title, re.IGNORECASE):
            return True
        if re.search(r"\bReserve Fund\b", title, re.IGNORECASE):
            return True
        return False

    return any(re.search(p, title, re.IGNORECASE) for p in STRICT_EXCLUDED_TITLE_PATTERNS)


def is_likely_queryable_document(page: dict) -> bool:
    title = normalize_title(page.get("page_title", ""))
    content = (page.get("content") or "").strip()
    combined = f"{title}\n{content[:3000]}"

    if not isinstance(content, str) or len(content.strip()) < 250:
        return False

    if is_strictly_excluded_by_title(title):
        return False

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
    if hit_risky and not has_substantive_legal_structure(content):
        return False

    if not has_substantive_legal_structure(content):
        return False

    if looks_like_cross_reference_heavy_text(content):
        return False

    return True


def deduplicate_pages_by_title(pages: list[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = {}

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


@st.cache_data
def load_available_documents():
    """
    Load and filter queryable documents from pages.json.
    This does not depend on generate_legislation_qa.py.
    """
    settings = build_app_settings()
    pages_path = Path(settings.crawl_output)

    if not pages_path.exists():
        return [], f"Pages file not found: {pages_path}"

    try:
        with open(pages_path, "r", encoding="utf-8") as f:
            pages = json.load(f)

        if not isinstance(pages, list):
            return [], "pages.json must contain a top-level list."

        valid_pages = [page for page in pages if is_likely_queryable_document(page)]
        deduped_pages = deduplicate_pages_by_title(valid_pages)

        titles = []
        for page in deduped_pages:
            title = choose_display_title(page.get("page_title", "Untitled document"))
            if title:
                titles.append(title)

        titles = sorted(set(titles), key=lambda x: x.lower())
        return titles, None

    except Exception as e:
        return [], str(e)


def get_retrieval_snippet(item: dict) -> str:
    """Extract a readable snippet from a retrieval item."""
    for key in ["snippet", "content", "text", "chunk_text", "chunk"]:
        value = item.get(key)
        if value:
            return str(value).strip()
    return "No snippet available."


def render_retrieval_card(item: dict, index: int):
    page_title = item.get("page_title", "Unknown title")
    page_id = item.get("page_id", "Unknown page ID")
    source_url = item.get("source_url", "")
    snippet = get_retrieval_snippet(item)

    with st.container(border=True):
        st.markdown(f"**Evidence {index}**")
        st.markdown(f"**Title:** {page_title}")
        st.markdown(f"**Page ID:** `{page_id}`")

        if source_url:
            st.markdown(f"**Source URL:** {source_url}")

        st.markdown("**Snippet:**")
        st.code(snippet, language="text")


def main():
    st.set_page_config(
        page_title="Hong Kong Legislation QA",
        page_icon="📘",
        layout="wide",
    )

    st.title("📘 Hong Kong Legislation QA")
    st.caption("Ask questions about legislation and view answers with supporting evidence.")

    example_questions = [
        "Which procedures are covered by the Administrative Appeals Rules?",
        "What requirements does the High Court Fees Rules impose on fees?",
        "What does the Official Languages Ordinance provide for judicial proceedings?",
        "How does the Interpretation and General Clauses Ordinance define declaration?",
    ]

    if "question_input" not in st.session_state:
        st.session_state.question_input = ""
    if "last_result" not in st.session_state:
        st.session_state.last_result = None
    if "last_error" not in st.session_state:
        st.session_state.last_error = None

    st.subheader("Ask a Question")

    col1, col2 = st.columns([8, 1])

    with col1:
        question = st.text_area(
            "Question",
            value=st.session_state.question_input,
            placeholder="Enter a question about legislation...",
            height=100,
            key="question_box",
            label_visibility="collapsed",
        )

    with col2:
        ask_clicked = st.button("Ask", use_container_width=True)
        clear_clicked = st.button("Clear", use_container_width=True)

    if clear_clicked:
        st.session_state.question_input = ""
        st.session_state.last_result = None
        st.session_state.last_error = None
        st.rerun()

    st.markdown("**Example questions**")
    example_cols = st.columns(len(example_questions))
    for i, q in enumerate(example_questions):
        with example_cols[i]:
            if st.button(q, key=f"example_{i}"):
                st.session_state.question_input = q
                st.rerun()

    titles, doc_error = load_available_documents()
    with st.expander(f"Available documents ({len(titles)})", expanded=False):
        if doc_error:
            st.error(f"Failed to load available documents: {doc_error}")
        elif titles:
            st.markdown("These are the currently available legislation documents for querying:")
            for title in titles:
                st.markdown(f"- {title}")
        else:
            st.info("No available documents found.")

    st.session_state.question_input = question

    if ask_clicked:
        if not question.strip():
            st.warning("Please enter a question before submitting.")
        else:
            try:
                settings = build_app_settings()

                with st.spinner("Retrieving legislation and generating answer..."):
                    start = time.time()
                    result = answer_question(settings, question.strip())
                    elapsed = time.time() - start

                result["_elapsed_seconds"] = elapsed
                st.session_state.last_result = result
                st.session_state.last_error = None

            except Exception as e:
                st.session_state.last_result = None
                st.session_state.last_error = str(e)

    if st.session_state.last_error:
        st.error(f"Request failed: {st.session_state.last_error}")

    result = st.session_state.last_result

    st.divider()
    st.subheader("Answer")

    if result:
        answer = result.get("formatted_answer") or result.get("answer") or "No answer returned."
        elapsed = result.get("_elapsed_seconds")

        with st.container(border=True):
            st.markdown(answer)
            if elapsed is not None:
                st.caption(f"Response time: {elapsed:.2f} seconds")
    else:
        st.info("The answer will appear here after you submit a question.")

    st.divider()
    st.subheader("Sources / Evidence")

    if result:
        retrievals = result.get("retrievals", [])
        if retrievals:
            for idx, item in enumerate(retrievals, start=1):
                render_retrieval_card(item, idx)
        else:
            st.warning("No retrieval evidence was returned.")
    else:
        st.info("Supporting evidence will appear here after you submit a question.")


if __name__ == "__main__":
    main()