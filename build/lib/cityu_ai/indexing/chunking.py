from __future__ import annotations

import re

from llama_index.core import Document
from llama_index.core import Settings
from llama_index.core.node_parser import MarkdownNodeParser
from llama_index.core.schema import TextNode
from transformers import AutoTokenizer


_SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?])\s+")
_HEADING_PREFIX_RE = re.compile(r"^(#{1,6}\s+)")
_LIST_PREFIX_RE = re.compile(r"^(\s*(?:[-*+]|\d+\.)\s+)")


def _extract_section_heading(text: str) -> str:
    first_line = text.splitlines()[0].strip() if text else ""
    if first_line.startswith("#"):
        return first_line.lstrip("#").strip()
    return "root"


def _header_sort_key(key: str) -> int:
    return int(key.split(" ", maxsplit=1)[1])


def _deepest_header(metadata: dict) -> str:
    header_items = [
        (key, value)
        for key, value in metadata.items()
        if key.startswith("Header ") and value
    ]
    if not header_items:
        return "root"
    return max(header_items, key=lambda item: _header_sort_key(item[0]))[1]


def _with_header_metadata(metadata: dict, text: str) -> dict:
    parent_sections = [part for part in metadata.get("header_path", "").split("/") if part]
    section_title = _extract_section_heading(text)
    headers = {f"Header {index}": value for index, value in enumerate(parent_sections, start=1)}
    if section_title != "root":
        headers[f"Header {len(parent_sections) + 1}"] = section_title
    return {**metadata, **headers}


def _header_path(metadata: dict) -> str:
    header_values = [
        value
        for key, value in sorted(
            ((key, value) for key, value in metadata.items() if key.startswith("Header")),
            key=lambda item: int(item[0].split(" ", maxsplit=1)[1]),
        )
    ]
    return " > ".join(header_values)


def _is_heading_only_node(text: str) -> bool:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return len(lines) == 1 and lines[0].startswith("#")


def _markdown_line_prefix(text: str) -> str:
    if "\n" in text:
        return ""

    for pattern in (_HEADING_PREFIX_RE, _LIST_PREFIX_RE):
        match = pattern.match(text)
        if match:
            return match.group(1)
    return ""


def _resolve_legacy_tokenizer(tokenizer_name: str | None):
    if tokenizer_name:
        return AutoTokenizer.from_pretrained(tokenizer_name)
    return Settings.tokenizer.func.__self__


def _encode_tokens(tokenizer, text: str) -> list[int]:
    try:
        return tokenizer.encode(text, add_special_tokens=False)
    except TypeError:
        return tokenizer.encode(text)


def _decode_tokens(tokenizer, tokens: list[int]) -> str:
    return tokenizer.decode(tokens)


def _token_count(text: str, tokenizer) -> int:
    return len(_encode_tokens(tokenizer, text))


def _split_paragraph_blocks(text: str) -> list[str]:
    return [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]


def _split_sentence_spans(text: str) -> list[str]:
    stripped_text = text.strip()
    if not stripped_text:
        return []

    sentences = [part.strip() for part in _SENTENCE_BOUNDARY_RE.split(stripped_text) if part.strip()]
    if len(sentences) <= 1:
        return [stripped_text]

    raw_text = stripped_text
    spans: list[str] = []
    cursor = 0
    for index, sentence in enumerate(sentences):
        sentence_start = raw_text.find(sentence, cursor)
        if sentence_start == -1:
            sentence_start = cursor

        if index + 1 < len(sentences):
            next_sentence = sentences[index + 1]
            next_start = raw_text.find(next_sentence, sentence_start + len(sentence))
            if next_start == -1:
                next_start = len(raw_text)
        else:
            next_start = len(raw_text)

        span = raw_text[cursor:next_start]
        if span.strip():
            spans.append(span)
        cursor = next_start

    return spans or [stripped_text]


def _pack_segments(segments: list[str], *, max_chars_per_chunk: int, separator: str) -> list[str]:
    packed_segments: list[str] = []
    current_segments: list[str] = []
    current_length = 0

    for segment in segments:
        segment_length = len(segment)
        separator_cost = len(separator) if current_segments else 0
        candidate_length = current_length + separator_cost + segment_length

        if current_segments and candidate_length > max_chars_per_chunk:
            packed_segments.append(separator.join(current_segments))
            current_segments = [segment]
            current_length = segment_length
            continue

        current_segments.append(segment)
        current_length = candidate_length

    if current_segments:
        packed_segments.append(separator.join(current_segments))

    return packed_segments


def _pack_segments_by_tokens(
    segments: list[str],
    *,
    max_tokens_per_chunk: int,
    separator: str,
    tokenizer,
) -> list[str]:
    packed_segments: list[str] = []
    current_segments: list[str] = []

    for segment in segments:
        candidate_segments = current_segments + [segment]
        candidate_text = separator.join(candidate_segments)

        if current_segments and _token_count(candidate_text, tokenizer) > max_tokens_per_chunk:
            packed_segments.append(separator.join(current_segments))
            current_segments = [segment]
            continue

        current_segments = candidate_segments

    if current_segments:
        packed_segments.append(separator.join(current_segments))

    return packed_segments


def _split_character_windows(text: str, *, max_chars_per_chunk: int, chunk_char_overlap: int) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars_per_chunk:
        return [text]

    prefix = _markdown_line_prefix(text)
    if prefix:
        prefix_length = len(prefix)
        body = text[prefix_length:]
        body_budget = max(1, max_chars_per_chunk - prefix_length)
        body_step = max(1, body_budget - chunk_char_overlap)
        windows: list[str] = []
        start = 0

        while start < len(body):
            end = min(len(body), start + body_budget)
            chunk_body = body[start:end]
            if chunk_body:
                windows.append(prefix + chunk_body)
            if end == len(body):
                break
            start += body_step

        return windows

    step = max(1, max_chars_per_chunk - chunk_char_overlap)
    windows: list[str] = []
    start = 0

    while start < len(text):
        end = min(len(text), start + max_chars_per_chunk)
        chunk = text[start:end]
        if chunk:
            windows.append(chunk)
        if end == len(text):
            break
        start += step

    return windows


def _split_token_windows(
    text: str,
    *,
    max_tokens_per_chunk: int,
    tokenizer,
) -> list[str]:
    text = text.strip()
    if not text:
        return []
    tokens = _encode_tokens(tokenizer, text)
    if len(tokens) <= max_tokens_per_chunk:
        return [text]

    prefix = _markdown_line_prefix(text)
    if prefix:
        prefix_token_count = _token_count(prefix, tokenizer)
        body = text[len(prefix) :]
        if not body:
            return [prefix]

        body_tokens = _encode_tokens(tokenizer, body)
        body_budget = max(1, max_tokens_per_chunk - prefix_token_count)
        step = body_budget
        windows: list[str] = []
        start = 0

        while start < len(body_tokens):
            end = min(len(body_tokens), start + body_budget)
            chunk_body = _decode_tokens(tokenizer, body_tokens[start:end])
            if chunk_body.strip():
                windows.append(prefix + chunk_body)
            if end == len(body_tokens):
                break
            start += step

        return windows

    step = max_tokens_per_chunk
    windows: list[str] = []
    start = 0

    while start < len(tokens):
        end = min(len(tokens), start + max_tokens_per_chunk)
        chunk = _decode_tokens(tokenizer, tokens[start:end])
        if chunk.strip():
            windows.append(chunk)
        if end == len(tokens):
            break
        start += step

    return windows


def _split_by_sentence_windows(text: str, *, max_chars_per_chunk: int, chunk_char_overlap: int) -> list[str]:
    spans = _split_sentence_spans(text)
    if not spans:
        return []

    chunks: list[str] = []
    current_spans: list[str] = []
    current_length = 0

    for span in spans:
        span_length = len(span)
        if span_length > max_chars_per_chunk:
            if current_spans:
                chunks.append("".join(current_spans))
                current_spans = []
                current_length = 0
            chunks.extend(
                _split_character_windows(
                    span,
                    max_chars_per_chunk=max_chars_per_chunk,
                    chunk_char_overlap=chunk_char_overlap,
                )
            )
            continue

        candidate_length = span_length if not current_spans else current_length + span_length
        if current_spans and candidate_length > max_chars_per_chunk:
            chunks.append("".join(current_spans))
            current_spans = [span]
            current_length = span_length
            continue

        current_spans.append(span)
        current_length = candidate_length

    if current_spans:
        chunks.append("".join(current_spans))

    return [chunk for chunk in chunks if chunk.strip()]


def _split_by_sentence_windows_tokens(text: str, *, max_tokens_per_chunk: int, tokenizer) -> list[str]:
    spans = _split_sentence_spans(text)
    if not spans:
        return []

    chunks: list[str] = []
    current_spans: list[str] = []

    for span in spans:
        span_tokens = _token_count(span, tokenizer)
        if span_tokens > max_tokens_per_chunk:
            if current_spans:
                chunks.append("".join(current_spans))
                current_spans = []
            chunks.extend(
                _split_token_windows(
                    span,
                    max_tokens_per_chunk=max_tokens_per_chunk,
                    tokenizer=tokenizer,
                )
            )
            continue

        candidate_text = span if not current_spans else "".join(current_spans) + span
        if current_spans and _token_count(candidate_text, tokenizer) > max_tokens_per_chunk:
            chunks.append("".join(current_spans))
            current_spans = [span]
            continue

        current_spans.append(span)

    if current_spans:
        chunks.append("".join(current_spans))

    return [chunk for chunk in chunks if chunk.strip()]


def _split_structurally(text: str, *, max_chars_per_chunk: int, chunk_char_overlap: int) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars_per_chunk:
        return [text]

    paragraph_blocks = _split_paragraph_blocks(text)
    paragraph_groups = _pack_segments(
        paragraph_blocks,
        max_chars_per_chunk=max_chars_per_chunk,
        separator="\n\n",
    )

    chunks: list[str] = []
    for paragraph_group in paragraph_groups:
        if len(paragraph_group) <= max_chars_per_chunk:
            chunks.append(paragraph_group)
            continue

        chunks.extend(
            _split_by_sentence_windows(
                paragraph_group,
                max_chars_per_chunk=max_chars_per_chunk,
                chunk_char_overlap=chunk_char_overlap,
            )
        )

    return [chunk for chunk in chunks if chunk.strip()]


def _split_structurally_tokens(
    text: str,
    *,
    max_tokens_per_chunk: int,
    tokenizer,
) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if _token_count(text, tokenizer) <= max_tokens_per_chunk:
        return [text]

    paragraph_blocks = _split_paragraph_blocks(text)
    paragraph_groups = _pack_segments_by_tokens(
        paragraph_blocks,
        max_tokens_per_chunk=max_tokens_per_chunk,
        separator="\n\n",
        tokenizer=tokenizer,
    )

    chunks: list[str] = []
    for paragraph_group in paragraph_groups:
        if _token_count(paragraph_group, tokenizer) <= max_tokens_per_chunk:
            chunks.append(paragraph_group)
            continue

        chunks.extend(
            _split_by_sentence_windows_tokens(
                paragraph_group,
                max_tokens_per_chunk=max_tokens_per_chunk,
                tokenizer=tokenizer,
            )
        )

    return [chunk for chunk in chunks if chunk.strip()]


def _apply_token_overlap(chunks: list[str], *, chunk_token_overlap: int, tokenizer) -> list[str]:
    if chunk_token_overlap <= 0 or len(chunks) <= 1:
        return chunks

    overlapped_chunks = [chunks[0]]
    for previous_chunk, chunk in zip(chunks, chunks[1:]):
        stripped_previous = previous_chunk.rstrip()
        previous_lines = stripped_previous.splitlines(keepends=True)
        if not previous_lines:
            overlapped_chunks.append(chunk)
            continue

        if "\n" not in previous_chunk and not _markdown_line_prefix(stripped_previous):
            overlapped_chunks.append(chunk)
            continue

        overlap_lines = [previous_lines[-1]]

        for line in reversed(previous_lines[:-1]):
            candidate_text = line + "".join(overlap_lines)
            overlap_lines.insert(0, line)
            if _token_count(candidate_text, tokenizer) > chunk_token_overlap:
                break

        overlap_prefix = "".join(overlap_lines)
        separator = "" if overlap_prefix.endswith("\n") or chunk.startswith("\n") else "\n"
        overlapped_chunks.append(overlap_prefix + separator + chunk)

    return overlapped_chunks


def _apply_chunk_overlap(chunks: list[str], *, chunk_char_overlap: int) -> list[str]:
    if chunk_char_overlap <= 0 or len(chunks) <= 1:
        return chunks

    overlapped_chunks = [chunks[0]]
    for previous_chunk, chunk in zip(chunks, chunks[1:]):
        stripped_previous = previous_chunk.rstrip()
        previous_lines = stripped_previous.splitlines(keepends=True)
        if not previous_lines:
            overlapped_chunks.append(chunk)
            continue

        if "\n" not in previous_chunk and not _markdown_line_prefix(stripped_previous):
            overlapped_chunks.append(chunk)
            continue

        overlap_lines = [previous_lines[-1]]
        overlap_length = len(overlap_lines[0])

        for line in reversed(previous_lines[:-1]):
            candidate_length = overlap_length + len(line)
            overlap_lines.insert(0, line)
            overlap_length = candidate_length
            if candidate_length > chunk_char_overlap:
                break

        overlap_prefix = "".join(overlap_lines)

        if overlap_prefix:
            separator = "" if overlap_prefix.endswith("\n") or chunk.startswith("\n") else "\n"
            overlapped_chunks.append(overlap_prefix + separator + chunk)
        else:
            overlapped_chunks.append(chunk)
    return overlapped_chunks


def build_chunks(
    records: list[dict],
    *,
    max_chars_per_chunk: int | None = None,
    chunk_char_overlap: int | None = None,
    tokenizer_name: str | None = None,
    token_limit: int | None = None,
    token_overlap: int | None = None,
) -> list[TextNode]:
    if max_chars_per_chunk is None and token_limit is None:
        raise TypeError("build_chunks() missing required keyword argument: 'max_chars_per_chunk'")

    legacy_token_mode = token_limit is not None or token_overlap is not None or tokenizer_name is not None
    if token_limit is not None and max_chars_per_chunk is not None and token_limit != max_chars_per_chunk:
        raise TypeError("build_chunks() received conflicting values for max_chars_per_chunk and token_limit")
    if chunk_char_overlap is not None and token_overlap is not None and token_overlap != chunk_char_overlap:
        raise TypeError("build_chunks() received conflicting values for chunk_char_overlap and token_overlap")

    if chunk_char_overlap is None:
        chunk_char_overlap = token_overlap if token_overlap is not None else 0

    if max_chars_per_chunk is None:
        max_chars_per_chunk = token_limit if token_limit is not None else 0

    legacy_tokenizer = _resolve_legacy_tokenizer(tokenizer_name) if legacy_token_mode else None

    documents = [
        Document(
            text=record["markdown"],
            metadata={
                "page_id": record["page_id"],
                "source_url": record["source_url"],
                "page_title": record["page_title"],
                "programme_name": record["programme_name"],
                "academic_unit": record["academic_unit"],
                "page_type": record["page_type"],
                "crawl_time": record["crawl_time"],
            },
        )
        for record in records
    ]
    parser = MarkdownNodeParser()
    markdown_nodes = parser.get_nodes_from_documents(documents)

    final_nodes: list[TextNode] = []
    for node in markdown_nodes:
        if _is_heading_only_node(node.text):
            continue

        node_metadata = _with_header_metadata(node.metadata, node.text)
        section_title = _deepest_header(node_metadata)
        header_path = _header_path(node_metadata) or section_title

        if legacy_token_mode:
            chunk_texts = _apply_token_overlap(
                _split_structurally_tokens(
                    node.text,
                    max_tokens_per_chunk=max_chars_per_chunk,
                    tokenizer=legacy_tokenizer,
                ),
                chunk_token_overlap=chunk_char_overlap,
                tokenizer=legacy_tokenizer,
            )
        else:
            chunk_texts = _apply_chunk_overlap(
                _split_structurally(
                    node.text,
                    max_chars_per_chunk=max_chars_per_chunk,
                    chunk_char_overlap=chunk_char_overlap,
                ),
                chunk_char_overlap=chunk_char_overlap,
            )

        for chunk_text in chunk_texts:
            if not chunk_text.strip():
                continue
            final_nodes.append(
                TextNode(
                    text=chunk_text,
                    metadata={
                        **node_metadata,
                        "section_title": section_title,
                        "header_path": header_path,
                        "chunk_index": len(final_nodes),
                    },
                )
            )

    return final_nodes
