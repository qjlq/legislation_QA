from importlib.util import find_spec
from pathlib import Path


def _qdrant_classes():
    from llama_index.vector_stores.qdrant import QdrantVectorStore
    from qdrant_client import QdrantClient

    return QdrantClient, QdrantVectorStore


def _vector_store_path(index_root: str) -> str:
    return str(Path(index_root) / "qdrant")


def _fastembed_available() -> bool:
    return find_spec("fastembed") is not None


def hybrid_retrieval_enabled(app_settings) -> bool:
    return getattr(app_settings, "retrieval_mode", "hybrid") == "hybrid" and _fastembed_available()


def _prepare_qdrant_vector_store_class(qdrant_vector_store_class) -> object:
    path_field = getattr(qdrant_vector_store_class, "model_fields", {}).get("path")
    if path_field is not None and path_field.is_required():
        path_field.default = None
        qdrant_vector_store_class.model_rebuild(force=True)
    return qdrant_vector_store_class


def build_vector_store(app_settings):
    backend = getattr(app_settings, "vector_store_backend", "qdrant")
    if backend != "qdrant":
        raise ValueError(f"Unsupported vector store backend: {backend}")

    QdrantClient, QdrantVectorStore = _qdrant_classes()
    QdrantVectorStore = _prepare_qdrant_vector_store_class(QdrantVectorStore)
    enable_hybrid = hybrid_retrieval_enabled(app_settings)
    sparse_model = "Qdrant/bm25" if enable_hybrid else None
    local_path = _vector_store_path(app_settings.index_root)
    client = QdrantClient(path=local_path)
    return QdrantVectorStore(
        path=local_path,
        client=client,
        collection_name=getattr(app_settings, "vector_store_collection", "cityu-programmes"),
        enable_hybrid=enable_hybrid,
        fastembed_sparse_model=sparse_model,
    )
