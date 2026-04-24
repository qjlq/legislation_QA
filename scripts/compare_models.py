import argparse
import csv
import json
from collections.abc import Callable, Sequence
from dataclasses import is_dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from cityu_ai.config import build_default_settings
from cityu_ai.crawler.manifest import load_programme_manifest
from cityu_ai.eval.runner import _retrieval_label, _score_case
from cityu_ai.qa.pipeline import answer_question


CSV_FIELDS = [
    "generation_model",
    "question_id",
    "question",
    "retrieval_label",
    "response_relevance_score",
    "task_completion_score",
    "answer",
    "formatted_answer",
    "source_page_ids",
    "source_urls",
]


def _settings_for_model(settings, generation_model: str):
    if is_dataclass(settings):
        return replace(settings, generation_model=generation_model)
    values = vars(settings).copy()
    values["generation_model"] = generation_model
    return SimpleNamespace(**values)


def _default_output_path(settings) -> Path:
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    return Path(settings.result_root) / f"model-comparison-{run_id}.csv"


def _validate_cases(benchmark: dict[str, object], manifest_path: str) -> None:
    manifest = load_programme_manifest(manifest_path)
    known_page_ids = {page_id for page_id, _url in manifest}
    for case in benchmark["cases"]:
        missing = set(case["expected_page_ids"]) - known_page_ids
        if missing:
            raise ValueError(f"Unknown page_id in benchmark case {case['question_id']}: {sorted(missing)}")


def _source_values(retrievals: list[dict[str, object]]) -> tuple[str, str]:
    page_ids = []
    urls = []
    seen_page_ids = set()
    seen_urls = set()
    for retrieval in retrievals:
        page_id = str(retrieval["page_id"])
        source_url = str(retrieval["source_url"])
        if page_id not in seen_page_ids:
            seen_page_ids.add(page_id)
            page_ids.append(page_id)
        if source_url not in seen_urls:
            seen_urls.add(source_url)
            urls.append(source_url)
    return ";".join(page_ids), ";".join(urls)


def run_model_comparison(
    settings,
    *,
    models: Sequence[str],
    output_path: Path | None = None,
    answer: Callable[[object, str], dict[str, object]] = answer_question,
    progress: Callable[[str], None] | None = None,
) -> Path:
    emit = progress or (lambda _message: None)
    benchmark = json.loads(Path(settings.benchmark_path).read_text())
    _validate_cases(benchmark, settings.manifest_path)
    output = output_path or _default_output_path(settings)
    output.parent.mkdir(parents=True, exist_ok=True)

    total_rows = len(models) * len(benchmark["cases"])
    row_index = 0
    emit("Model comparison pipeline")
    emit(f"Models: {', '.join(models)}")
    emit(f"Output CSV: {output}")

    with output.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for model in models:
            model_settings = _settings_for_model(settings, model)
            emit(f"[model] {model}")
            for case in benchmark["cases"]:
                row_index += 1
                result = answer(model_settings, case["question"])
                retrievals = list(result["retrievals"])
                retrieval_label = _retrieval_label(case["expected_page_ids"], retrievals)
                scores = _score_case(case, result, retrieval_label)
                source_page_ids, source_urls = _source_values(retrievals)
                emit(
                    f"  [{row_index}/{total_rows}] {case['question_id']} "
                    f"retrieval={retrieval_label} relevance={scores['response_relevance_score']} "
                    f"completion={scores['task_completion_score']:.2f}"
                )
                writer.writerow(
                    {
                        "generation_model": model,
                        "question_id": case["question_id"],
                        "question": case["question"],
                        "retrieval_label": retrieval_label,
                        "response_relevance_score": scores["response_relevance_score"],
                        "task_completion_score": f"{scores['task_completion_score']:.4f}",
                        "answer": result["answer"],
                        "formatted_answer": result["formatted_answer"],
                        "source_page_ids": source_page_ids,
                        "source_urls": source_urls,
                    }
                )

    emit(f"Comparison written: {output}")
    return output


def main(
    argv: Sequence[str] | None = None,
    *,
    build_settings=build_default_settings,
    run=run_model_comparison,
    progress_printer=print,
) -> Path:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", required=True, help="Generation model names to compare.")
    parser.add_argument("--output", type=Path, help="CSV output path. Defaults to artifacts/results/model-comparison-<timestamp>.csv.")
    args = parser.parse_args(argv)

    return run(
        build_settings(),
        models=args.models,
        output_path=args.output,
        progress=progress_printer,
    )


if __name__ == "__main__":
    print(main())
