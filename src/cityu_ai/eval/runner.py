import csv
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from cityu_ai.qa.pipeline import answer_question


SUMMARY_FIELDS = [
    "num_cases",
    "retrieval_hit_count",
    "retrieval_miss_count",
    "retrieval_hit_rate",
    "response_relevance_sum",
    "response_relevance_rate",
    "task_completion_sum",
    "task_completion_rate",
]

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "how",
    "if",
    "in",
    "including",
    "is",
    "it",
    "its",
    "kind",
    "of",
    "on",
    "or",
    "provide",
    "question",
    "requirements",
    "should",
    "stated",
    "structure",
    "structured",
    "study",
    "that",
    "the",
    "their",
    "this",
    "to",
    "type",
    "what",
    "which",
    "with",
    "without",
}


def _retrieval_label(expected_page_ids: list[str], retrievals: list[dict[str, object]]) -> str:
    observed = {item["page_id"] for item in retrievals}
    return "hit" if observed.intersection(expected_page_ids) else "miss"


def _normalize_text(value: object) -> str:
    return re.sub(r"\s+", " ", str(value).casefold()).strip()


def _informative_tokens(text: str) -> list[str]:
    return [
        token
        for token in re.findall(r"[a-z0-9]+", _normalize_text(text))
        if len(token) > 2 and token not in STOPWORDS
    ]


def _token_coverage(answer: str, phrase: str) -> float:
    answer_text = _normalize_text(answer)
    phrase_text = _normalize_text(phrase)
    if not phrase_text:
        return 0.0
    if phrase_text in answer_text:
        return 1.0
    expected = _informative_tokens(phrase_text)
    if not expected:
        return 0.0
    answer_tokens = set(_informative_tokens(answer_text))
    matched = sum(token in answer_tokens for token in expected)
    return matched / len(expected)


def _key_point_score(answer: str, key_point: str) -> float:
    coverage = _token_coverage(answer, key_point)
    if coverage >= 0.8:
        return 1.0
    if coverage >= 0.35:
        return 0.5
    return 0.0


def _task_completion_score(case: dict[str, object], result: dict[str, object], retrieval_label: str) -> float:
    if retrieval_label == "miss":
        return 0.0
    key_points = [str(item) for item in case.get("key_points", []) if str(item).strip()]
    if not key_points:
        return 0.0
    answer = str(result["answer"])
    scores = [_key_point_score(answer, key_point) for key_point in key_points]
    return sum(scores) / len(scores)


def _response_relevance_score(
    case: dict[str, object],
    result: dict[str, object],
    retrieval_label: str,
    task_completion_score: float,
) -> int:
    if retrieval_label == "miss":
        return 0
    answer = str(result["answer"])
    expected_sections = [str(section) for section in case.get("expected_sections", [])]
    section_signal = max((_token_coverage(answer, section) for section in expected_sections), default=0.0)
    reference_signal = _token_coverage(answer, str(case.get("reference_answer", "")))
    focus_signal = max(section_signal, reference_signal)
    if task_completion_score >= 0.75 or focus_signal >= 0.45:
        return 2
    if task_completion_score > 0.0 or focus_signal >= 0.18:
        return 1
    return 0


def _score_case(case: dict[str, object], result: dict[str, object], retrieval_label: str) -> dict[str, float | int]:
    task_completion_score = _task_completion_score(case, result, retrieval_label)
    response_relevance_score = _response_relevance_score(case, result, retrieval_label, task_completion_score)
    return {
        "response_relevance_score": response_relevance_score,
        "task_completion_score": task_completion_score,
    }


def _answer_label(case: dict[str, object], result: dict[str, object], retrieval_label: str) -> str:
    scores = _score_case(case, result, retrieval_label)
    if scores["response_relevance_score"] == 2 and scores["task_completion_score"] >= 0.75:
        return "correct"
    if scores["response_relevance_score"] >= 1 or scores["task_completion_score"] > 0.0:
        return "partial"
    return "incorrect"


def summarize_labels(rows: list[dict[str, object]]) -> dict[str, float | int]:
    num_cases = len(rows)
    retrieval_hit_count = sum(row["retrieval_label"] == "hit" for row in rows)
    response_relevance_sum = sum(float(row["response_relevance_score"]) for row in rows)
    task_completion_sum = sum(float(row["task_completion_score"]) for row in rows)

    def rate(count: float) -> float:
        return count / num_cases if num_cases else 0.0

    return {
        "num_cases": num_cases,
        "retrieval_hit_count": retrieval_hit_count,
        "retrieval_miss_count": num_cases - retrieval_hit_count,
        "retrieval_hit_rate": rate(retrieval_hit_count),
        "response_relevance_sum": response_relevance_sum,
        "response_relevance_rate": response_relevance_sum / (2 * num_cases) if num_cases else 0.0,
        "task_completion_sum": task_completion_sum,
        "task_completion_rate": rate(task_completion_sum),
    }


def summarize_by_task_type(
    benchmark_cases: list[dict[str, object]], rows: list[dict[str, object]]
) -> dict[str, dict[str, float | int]]:
    task_type_by_question_id = {str(case["question_id"]): str(case["task_type"]) for case in benchmark_cases}
    grouped_rows: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        question_id = str(row["question_id"])
        task_type = task_type_by_question_id[question_id]
        grouped_rows.setdefault(task_type, []).append(row)
    return {task_type: summarize_labels(task_rows) for task_type, task_rows in sorted(grouped_rows.items())}


def _csv_value(value: float | int) -> str | int:
    if isinstance(value, float):
        return f"{value:.4f}"
    return value


def write_summary_files(
    run_dir: Path,
    summary: dict[str, float | int],
    by_task_type: dict[str, dict[str, float | int]] | None = None,
) -> None:
    payload: dict[str, object] = {"overall": summary}
    if by_task_type is not None:
        payload["by_task_type"] = by_task_type
    (run_dir / "summary.json").write_text(json.dumps(payload, indent=2))
    with (run_dir / "summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SUMMARY_FIELDS)
        writer.writeheader()
        writer.writerow({field: _csv_value(summary[field]) for field in SUMMARY_FIELDS})



