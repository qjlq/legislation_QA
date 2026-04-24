import json
from functools import lru_cache
from pathlib import Path
import re

from llama_index.core import StorageContext, get_response_synthesizer, load_index_from_storage
from llama_index.llms.ollama import Ollama

from cityu_ai.embeddings import get_embed_model
from cityu_ai.qa.prompting import QA_PROMPT
from cityu_ai.qa.legislation_prompting import LEGISLATION_QA_PROMPT
from cityu_ai.qa.legislation_query import enhance_legislation_query
from cityu_ai.vector_store import build_vector_store, hybrid_retrieval_enabled


def _is_legislation_query(_question: str, app_settings) -> bool:
    manifest_path = getattr(app_settings, 'manifest_path', '') or ''
    return 'legislation' in manifest_path.lower()


_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOP_WORDS = {
    "what",
    "which",
    "when",
    "where",
    "who",
    "whom",
    "whose",
    "why",
    "how",
    "are",
    "is",
    "the",
    "for",
    "and",
    "with",
    "from",
    "that",
    "this",
    "these",
    "those",
    "about",
    "into",
    "onto",
    "their",
    "there",
    "have",
    "has",
    "had",
    "does",
    "doesnt",
    "did",
    "can",
    "could",
    "would",
    "should",
    "please",
    "tell",
    "me",
    "of",
}


def format_answer(answer_text: str, sources: list[dict[str, str]]) -> str:
    lines = [answer_text, "", "Sources:"]
    for source in sources:
        lines.append(f"- {source['page_id']}: {source['source_url']}")
    return "\n".join(lines)


@lru_cache(maxsize=None)
def _programme_names_by_crawl_output(crawl_output: str) -> tuple[str, ...]:
    records = json.loads(Path(crawl_output).read_text())
    return tuple(
        record["programme_name"]
        for record in records
        if isinstance(record, dict) and record.get("programme_name")
    )


def _matched_programme_name(question: str, crawl_output: str | None) -> str | None:
    if not crawl_output:
        return None

    question_folded = question.casefold()
    candidates = [
        programme_name
        for programme_name in _programme_names_by_crawl_output(crawl_output)
        if programme_name.casefold() in question_folded
    ]
    if not candidates:
        return None
    return max(candidates, key=len)


def _query_terms(question: str, matched_programme_name: str | None) -> tuple[str, ...]:
    search_question = question.casefold()
    if matched_programme_name:
        search_question = search_question.replace(matched_programme_name.casefold(), " ")

    terms = []
    for token in _TOKEN_RE.findall(search_question):
        if len(token) <= 2 or token in _STOP_WORDS:
            continue
        terms.append(token[:-1] if token.endswith("s") and len(token) > 4 else token)
    return tuple(dict.fromkeys(terms))


def _node_metadata(node_with_score) -> dict:
    if hasattr(node_with_score, "metadata"):
        return node_with_score.metadata
    if hasattr(node_with_score, "node") and hasattr(node_with_score.node, "metadata"):
        return node_with_score.node.metadata
    return {}


def _node_text(node_with_score) -> str:
    if hasattr(node_with_score, "text"):
        return getattr(node_with_score, "text", "") or ""
    if hasattr(node_with_score, "node"):
        if hasattr(node_with_score.node, "text"):
            return getattr(node_with_score.node, "text", "") or ""
        if hasattr(node_with_score.node, "get_content"):
            return node_with_score.node.get_content()
    return ""


def _build_retrievals(source_nodes: list[object]) -> list[dict[str, object]]:
    return [
        {
            "page_id": _node_metadata(node)["page_id"],
            "source_url": _node_metadata(node)["source_url"],
            "section_title": _node_metadata(node).get("section_title", "root"),
            "header_path": _node_metadata(node).get("header_path", "root"),
            "score": node.score,
            "snippet": _node_text(node),
        }
        for node in source_nodes
    ]


def _rerank_nodes_for_question(nodes: list[object], *, question: str, matched_programme_name: str | None) -> list[object]:
    query_terms = _query_terms(question, matched_programme_name)
    if not query_terms:
        return nodes

    def node_rank(node_with_score: object) -> tuple[float, float]:
        metadata = _node_metadata(node_with_score)
        section_title = str(metadata.get("section_title", "")).casefold()
        header_path = str(metadata.get("header_path", "")).casefold()
        text = _node_text(node_with_score).casefold()

        lexical_score = 0.0
        for term in query_terms:
            if term in section_title:
                lexical_score += 6.0
            if term in header_path:
                lexical_score += 3.0
            if term in text:
                lexical_score += 1.0

        return (lexical_score, getattr(node_with_score, "score", 0.0))

    return sorted(nodes, key=node_rank, reverse=True)


def _retriever_kwargs(app_settings) -> dict[str, object]:
    candidate_top_k = getattr(app_settings, "candidate_top_k", getattr(app_settings, "retrieval_top_k", 4))
    if hybrid_retrieval_enabled(app_settings):
        return {
            "vector_store_query_mode": "hybrid",
            "similarity_top_k": candidate_top_k,
            "sparse_top_k": candidate_top_k,
            "hybrid_top_k": candidate_top_k,
        }
    return {"similarity_top_k": candidate_top_k}


def answer_question(app_settings, question: str) -> dict[str, object]:
    vector_store = build_vector_store(app_settings)
    storage = StorageContext.from_defaults(
        persist_dir=app_settings.index_root,
        vector_store=vector_store,
    )
    index = load_index_from_storage(
        storage,
        embed_model=get_embed_model(app_settings.embedding_model),
    )
    llm = Ollama(
        model=app_settings.generation_model,
        request_timeout=getattr(app_settings, "generation_request_timeout", 120.0),
        thinking=False,
    )
    matched_programme_name = _matched_programme_name(question, getattr(app_settings, "crawl_output", None))
    retriever = index.as_retriever(**_retriever_kwargs(app_settings))
    if _is_legislation_query(question, app_settings):
        programme_name = getattr(app_settings, 'programme_name', None) or matched_programme_name
        enhanced_question = enhance_legislation_query(question, programme_name)
        candidate_nodes = retriever.retrieve(enhanced_question)
    else:
        candidate_nodes = retriever.retrieve(question)

    if matched_programme_name:
        matching_nodes = [
            node
            for node in candidate_nodes
            if _node_metadata(node).get("programme_name") == matched_programme_name
        ]
        candidate_nodes = matching_nodes or candidate_nodes

    rerank_enabled = getattr(app_settings, "rerank_enabled", True)
    if rerank_enabled:
        selected_nodes = _rerank_nodes_for_question(
            candidate_nodes,
            question=question,
            matched_programme_name=matched_programme_name,
        )[: app_settings.retrieval_top_k]
    else:
        selected_nodes = candidate_nodes[: app_settings.retrieval_top_k]

    if _is_legislation_query(question, app_settings):
        synthesizer = get_response_synthesizer(llm=llm, text_qa_template=LEGISLATION_QA_PROMPT)
    else:
        synthesizer = get_response_synthesizer(llm=llm, text_qa_template=QA_PROMPT)
    response = synthesizer.synthesize(question, selected_nodes)
    retrievals = _build_retrievals(response.source_nodes)
    unique_sources = []
    seen = set()
    for retrieval in retrievals:
        key = (retrieval["page_id"], retrieval["source_url"])
        if key not in seen:
            seen.add(key)
            unique_sources.append({"page_id": retrieval["page_id"], "source_url": retrieval["source_url"]})
    stages = [
        {"key": "question", "label": "Question received", "status": "complete"},
        {"key": "retrieval", "label": "Relevant chunks retrieved", "status": "complete"},
        {"key": "generation", "label": "Grounded answer generated", "status": "complete"},
    ]
    retrieval_summary = f"Retrieved {len(retrievals)} chunks across {len(unique_sources)} programme pages."
    return {
        "question": question,
        "answer": str(response),
        "formatted_answer": format_answer(str(response), unique_sources),
        "retrievals": retrievals,
        "sources": unique_sources,
        "trace": {
            "models": {
                "embedding": app_settings.embedding_model,
                "generation": app_settings.generation_model,
            },
            "settings": {
                "index_root": app_settings.index_root,
                "candidate_top_k": getattr(app_settings, "candidate_top_k", app_settings.retrieval_top_k),
                "retrieval_top_k": app_settings.retrieval_top_k,
                "retrieval_mode": getattr(app_settings, "retrieval_mode", "hybrid"),
                "rerank_enabled": rerank_enabled,
            },
            "stages": stages,
            "retrieval_summary": retrieval_summary,
        },
    }
