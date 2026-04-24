import json
from pathlib import Path

from llama_index.core import Settings, StorageContext, VectorStoreIndex

from cityu_ai.embeddings import get_embed_model
from cityu_ai.indexing.chunking import build_chunks
from cityu_ai.vector_store import build_vector_store


def build_indexes(app_settings) -> None:
    records = json.loads(Path(app_settings.crawl_output).read_text())
    nodes = build_chunks(
        records,
        max_chars_per_chunk=app_settings.max_chars_per_chunk,
        chunk_char_overlap=app_settings.chunk_char_overlap,
    )
    previous_embed_model = getattr(Settings, "_embed_model", None)
    try:
        Settings.embed_model = get_embed_model(app_settings.embedding_model)
        vector_store = build_vector_store(app_settings)
        clear = getattr(vector_store, "clear", None)
        if callable(clear):
            clear()
        storage_context = StorageContext.from_defaults(vector_store=vector_store)
        index = VectorStoreIndex(nodes=nodes, storage_context=storage_context)
        output_dir = Path(app_settings.index_root)
        output_dir.mkdir(parents=True, exist_ok=True)
        index.storage_context.persist(persist_dir=str(output_dir))
    finally:
        Settings._embed_model = previous_embed_model
