from functools import lru_cache

from llama_index.embeddings.ollama import OllamaEmbedding


@lru_cache(maxsize=None)
def get_embed_model(model_name: str) -> OllamaEmbedding:
    return OllamaEmbedding(model_name=model_name)
