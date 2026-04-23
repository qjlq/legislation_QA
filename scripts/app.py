import time
from pathlib import Path

import streamlit as st

from cityu_ai.config import build_legislation_eval_settings
from cityu_ai.qa.pipeline import answer_question


from dataclasses import replace
from cityu_ai.config import build_legislation_eval_settings


def build_app_settings():
    base_settings = build_legislation_eval_settings()
    return replace(
        base_settings,
        retrieval_top_k=4,
        generation_model="qwen3.5:4b",
        generation_request_timeout=600.0,
    )


def get_retrieval_snippet(item: dict) -> str:
    """
    从 retrieval 项中提取最适合展示的片段
    根据你的项目返回字段进行兼容
    """
    for key in ["snippet", "content", "text", "chunk_text", "chunk"]:
        value = item.get(key)
        if value:
            return str(value).strip()
    return "无可显示片段"


def render_retrieval_card(item: dict, index: int):
    page_title = item.get("page_title", "未知标题")
    page_id = item.get("page_id", "未知 page_id")
    source_url = item.get("source_url", "")
    snippet = get_retrieval_snippet(item)

    with st.container(border=True):
        st.markdown(f"**证据 {index}**")
        st.markdown(f"**标题：** {page_title}")
        st.markdown(f"**页面 ID：** `{page_id}`")

        if source_url:
            st.markdown(f"**来源：** {source_url}")

        st.markdown("**片段：**")
        st.code(snippet, language="text")


def main():
    st.set_page_config(
        page_title="香港法例问答系统",
        page_icon="📘",
        layout="wide",
    )

    st.title("📘 香港法例问答系统")
    st.caption("输入问题，系统将根据法例文档生成答案，并展示引用页面与证据。")

    # 示例问题
    example_questions = [
        "《行政上訴規則》适用于哪些程序？",
        "《高等法院費用規則》对费用有什么要求？",
        "《法定語文條例》对司法程序有什么规定？",
        "Interpretation and General Clauses Ordinance 如何定义 declaration？",
    ]

    # 初始化 session state
    if "question_input" not in st.session_state:
        st.session_state.question_input = ""
    if "last_result" not in st.session_state:
        st.session_state.last_result = None
    if "last_error" not in st.session_state:
        st.session_state.last_error = None

    # 顶部输入区
    st.subheader("问问题")

    col1, col2 = st.columns([8, 1])

    with col1:
        question = st.text_area(
            "请输入问题",
            value=st.session_state.question_input,
            placeholder="例如：《行政上訴規則》适用于哪些程序？",
            height=100,
            key="question_box",
            label_visibility="collapsed",
        )

    with col2:
        ask_clicked = st.button("提问", use_container_width=True)
        clear_clicked = st.button("清空", use_container_width=True)

    if clear_clicked:
        st.session_state.question_input = ""
        st.session_state.last_result = None
        st.session_state.last_error = None
        st.rerun()

    st.markdown("**示例问题：**")
    example_cols = st.columns(len(example_questions))
    for i, q in enumerate(example_questions):
        with example_cols[i]:
            if st.button(q, key=f"example_{i}"):
                st.session_state.question_input = q
                st.rerun()

    # 同步输入框内容到 state
    st.session_state.question_input = question

    if ask_clicked:
        if not question.strip():
            st.warning("请输入问题后再提交。")
        else:
            try:
                settings = build_app_settings()

                with st.spinner("正在检索法规并生成答案，请稍候..."):
                    start = time.time()
                    result = answer_question(settings, question.strip())
                    elapsed = time.time() - start

                result["_elapsed_seconds"] = elapsed
                st.session_state.last_result = result
                st.session_state.last_error = None

            except Exception as e:
                st.session_state.last_result = None
                st.session_state.last_error = str(e)

    # 错误展示
    if st.session_state.last_error:
        st.error(f"请求失败：{st.session_state.last_error}")

    result = st.session_state.last_result

    # 答案展示
    st.divider()
    st.subheader("答案")

    if result:
        answer = result.get("formatted_answer") or result.get("answer") or "未返回答案"
        elapsed = result.get("_elapsed_seconds")

        st.markdown(answer)

        if elapsed is not None:
            st.caption(f"响应时间：{elapsed:.2f} 秒")
    else:
        st.info("提交问题后，这里会显示答案。")

    # 证据展示
    st.divider()
    st.subheader("引用页面 / 证据")

    if result:
        retrievals = result.get("retrievals", [])
        if retrievals:
            for idx, item in enumerate(retrievals, start=1):
                render_retrieval_card(item, idx)
        else:
            st.warning("未返回检索证据。")
    else:
        st.info("提交问题后，这里会显示引用页面与证据。")


if __name__ == "__main__":
    main()