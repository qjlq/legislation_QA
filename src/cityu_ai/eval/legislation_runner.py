import csv
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cityu_ai.crawler.legislation_manifest import load_legislation_manifest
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

LEGISLATION_STOPWORDS = STOPWORDS.union({
    # Chinese legal stopwords
    "条",
    "款",
    "项",
    "本法",
    "第",
    "之",
    "的",
    "和",
    "与",
    "及",
    "或",
    "等",
    "包括",
    "规定",
    "任何",
    "所有",
    "部分",
    "内容",
    "相关",
    "根据",
    "依据",
})


def _load_benchmark_cases(path: Path) -> tuple[list[dict[str, Any]], str]:
    """
    兼容两种 benchmark 格式：
    1. 旧格式: {"version": "...", "cases": [...]}
    2. 新格式: [{...}, {...}]
    """
    raw = json.loads(path.read_text())

    if isinstance(raw, dict):
        cases = raw.get("cases", [])
        version = str(raw.get("version", "unknown"))
        if not isinstance(cases, list):
            raise ValueError("Benchmark JSON 格式错误：'cases' 必须是列表")
        return cases, version

    if isinstance(raw, list):
        return raw, "generated-legislation-qa"

    raise ValueError("Benchmark JSON 格式错误：应为对象或列表")


def _normalize_case(case: dict[str, Any]) -> dict[str, Any]:
    """
    规范化 case 字段，保证后续评估逻辑可用。
    对新生成的 legislation_qa.json 中可能缺失的字段提供默认值。
    """
    normalized = dict(case)

    normalized.setdefault("question_id", "")
    normalized.setdefault("task_type", "unknown")
    normalized.setdefault("question", "")
    normalized.setdefault("expected_page_ids", [])
    normalized.setdefault("expected_sections", [])
    normalized.setdefault("key_points", [])
    normalized.setdefault("reference_answer", "")

    # 保证类型正确
    if not isinstance(normalized["expected_page_ids"], list):
        normalized["expected_page_ids"] = []
    if not isinstance(normalized["expected_sections"], list):
        normalized["expected_sections"] = []
    if not isinstance(normalized["key_points"], list):
        normalized["key_points"] = []

    return normalized


def _retrieval_label(expected_page_ids: list[str], retrievals: list[dict[str, object]]) -> str:
    observed = {item["page_id"] for item in retrievals}
    return "hit" if observed.intersection(expected_page_ids) else "miss"


def _normalize_text(value: object) -> str:
    return re.sub(r"\s+", " ", str(value).casefold()).strip()


def _normalize_key_point_text(key_point: object) -> str:
    text = str(key_point).strip()
    prefixes = [
        "核心概念:",
        "证据句:",
        "涉及章节:",
        "相关条款:",
        "核心概念：",
        "证据句：",
        "涉及章节：",
        "相关条款：",
    ]
    for prefix in prefixes:
        if text.startswith(prefix):
            return text[len(prefix):].strip()
    return text


def _informative_tokens(text: str) -> list[str]:
    normalized = _normalize_text(text)
    # Match English alphanumeric sequences OR Chinese character sequences (any length)
    tokens = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", normalized)
    filtered = []
    for token in tokens:
        # Skip stopwords (whole token)
        if token in LEGISLATION_STOPWORDS:
            continue
        # Check if token contains Chinese characters
        if re.search(r"[\u4e00-\u9fff]", token):
            # For Chinese tokens, split into individual characters
            for ch in token:
                # Skip single-character stopwords
                if ch in LEGISLATION_STOPWORDS:
                    continue
                filtered.append(ch)
        else:
            # English alphanumeric token: require length > 2
            if len(token) > 2:
                filtered.append(token)
    return filtered


def _token_coverage(answer: str, phrase: str) -> float:
    answer_text = _normalize_text(answer)
    phrase_text = _normalize_text(phrase)
    if not phrase_text:
        return 0.0

    # Remove all spaces for substring matching (helps with Chinese spacing)
    answer_no_spaces = re.sub(r"\s+", "", answer_text)
    phrase_no_spaces = re.sub(r"\s+", "", phrase_text)
    if phrase_no_spaces in answer_no_spaces:
        return 1.0

    expected = _informative_tokens(phrase_text)
    if not expected:
        return 0.0

    answer_tokens = set(_informative_tokens(answer_text))
    matched = sum(token in answer_tokens for token in expected)
    return matched / len(expected)


def _key_point_score(answer: str, key_point: str) -> float:
    coverage = _token_coverage(answer, key_point)
    if coverage >= 0.95:
        return 1.0
    if coverage >= 0.7:
        return 0.5
    return 0.0


def _task_completion_score(case: dict[str, object], result: dict[str, object], retrieval_label: str) -> float:
    if retrieval_label == "miss":
        return 0.0

    key_points = [
        _normalize_key_point_text(item)
        for item in case.get("key_points", [])
        if str(item).strip()
    ]

    # 若无 key_points，则退化到 reference_answer 信号
    answer = str(result["answer"])
    if not key_points:
        ref = str(case.get("reference_answer", "")).strip()
        if not ref:
            return 0.0
        ref_signal = _token_coverage(answer, ref)
        if ref_signal >= 0.7:
            return 1.0
        if ref_signal >= 0.4:
            return 0.5
        return 0.0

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
    expected_sections = [str(section) for section in case.get("expected_sections", []) if str(section).strip()]
    section_signal = max((_token_coverage(answer, section) for section in expected_sections), default=0.0)
    reference_signal = _token_coverage(answer, str(case.get("reference_answer", "")))
    focus_signal = max(section_signal, reference_signal)

    if task_completion_score >= 0.9 or focus_signal >= 0.7:
        return 2
    if task_completion_score > 0.0 or focus_signal >= 0.4:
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
    task_type_by_question_id = {str(case["question_id"]): str(case.get("task_type", "unknown")) for case in benchmark_cases}
    grouped_rows: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        question_id = str(row["question_id"])
        task_type = task_type_by_question_id.get(question_id, "unknown")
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


def run_legislation_evaluation(app_settings, progress: Callable[[str], None] | None = None) -> Path:
    emit = progress or (lambda _message: None)

    emit("Legislation evaluation pipeline")
    emit("[1/4] Load benchmark")

    benchmark_path = Path(app_settings.benchmark_path)
    benchmark_cases_raw, benchmark_version = _load_benchmark_cases(benchmark_path)
    benchmark_cases = [_normalize_case(case) for case in benchmark_cases_raw]

    emit(f"  Loaded {len(benchmark_cases)} benchmark cases (version={benchmark_version})")

    emit("[2/4] Validate manifest and expected page ids")
    manifest = load_legislation_manifest(app_settings.manifest_path)
    embedding_backend = getattr(app_settings, "embedding_backend", "ollama")
    chunking_mode = getattr(app_settings, "chunking_mode", "structural-char-threshold")
    known_page_ids = {page_id for page_id, _url in manifest}

    for case in benchmark_cases:
        missing = set(case["expected_page_ids"]) - known_page_ids
        if missing:
            raise ValueError(f"Unknown page_id in benchmark case {case['question_id']}: {sorted(missing)}")

    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    run_dir = Path(app_settings.result_root) / run_id
    run_dir.mkdir(parents=True, exist_ok=False)

    retrieval_path = run_dir / "retrievals.jsonl"
    answer_path = run_dir / "answers.jsonl"
    total_cases = len(benchmark_cases)
    label_rows = []

    emit("[3/4] Run benchmark cases through QA pipeline")
    with retrieval_path.open("x") as retrieval_handle, answer_path.open("x") as answer_handle:
        for index, case in enumerate(benchmark_cases, start=1):
            result = answer_question(app_settings, case["question"])
            retrieval_label = _retrieval_label(case["expected_page_ids"], result["retrievals"])
            scores = _score_case(case, result, retrieval_label)
            answer_label = _answer_label(case, result, retrieval_label)

            label_rows.append(
                {
                    "question_id": case["question_id"],
                    "retrieval_label": retrieval_label,
                    "response_relevance_score": scores["response_relevance_score"],
                    "task_completion_score": scores["task_completion_score"],
                    "answer_label": answer_label,
                }
            )

            emit(
                f"  [{index}/{total_cases}] {case['question_id']} "
                f"retrieval={retrieval_label} relevance={scores['response_relevance_score']} "
                f"completion={scores['task_completion_score']:.2f} label={answer_label}"
            )

            retrieval_handle.write(
                json.dumps(
                    {
                        "question_id": case["question_id"],
                        "question": case["question"],
                        "expected_page_ids": case["expected_page_ids"],
                        "retrieval_label": retrieval_label,
                        "retrievals": result["retrievals"],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

            answer_handle.write(
                json.dumps(
                    {
                        "question_id": case["question_id"],
                        "question": case["question"],
                        "answer": result["answer"],
                        "formatted_answer": result["formatted_answer"],
                        "response_relevance_score": scores["response_relevance_score"],
                        "task_completion_score": scores["task_completion_score"],
                        "answer_label": answer_label,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

    emit("[4/4] Write run metadata")
    summary = summarize_labels(label_rows)
    by_task_type = summarize_by_task_type(benchmark_cases, label_rows)
    write_summary_files(run_dir, summary, by_task_type)

    (run_dir / "run-metadata.json").write_text(
        json.dumps(
            {
                "timestamp": run_id,
                "manifest_path": app_settings.manifest_path,
                "benchmark_path": app_settings.benchmark_path,
                "canonical_urls": [url for _page_id, url in manifest],
                "page_ids": [page_id for page_id, _url in manifest],
                "embedding_backend": embedding_backend,
                "embedding_model": app_settings.embedding_model,
                "generation_model": app_settings.generation_model,
                "chunking_mode": chunking_mode,
                "max_chars_per_chunk": app_settings.max_chars_per_chunk,
                "chunk_char_overlap": app_settings.chunk_char_overlap,
                "retrieval_top_k": app_settings.retrieval_top_k,
                "benchmark_version": benchmark_version,
                "num_cases": len(benchmark_cases),
            },
            indent=2,
            ensure_ascii=False,
        )
    )

    emit(f"[4/4] Output written: {run_dir}")
    return run_dir