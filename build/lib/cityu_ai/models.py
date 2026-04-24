from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkingStrategy:
    name: str
    chunk_size: int
    chunk_overlap: int


@dataclass(frozen=True)
class ProgrammeRecord:
    college: str
    department: str
    code: str
    title: str
    detail_url: str


@dataclass(frozen=True)
class CrawlMode:
    kind: str
    college: str | None = None
    random_count: int | None = None
    random_seed: int = 42


@dataclass(frozen=True)
class CrawlRecord:
    page_id: str
    source_url: str
    page_title: str
    programme_name: str
    tuition_fee_url: str | None
    academic_unit: str
    page_type: str
    crawl_time: str
    raw_html_path: str
    markdown_path: str
    extraction_tier: str
    selected_selector: str
    content_length_chars: int
    content_length_lines: int
    markdown_heading_count: int
    markdown_table_count: int
    markdown_list_count: int
    diagnostic_notes: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Settings:
    manifest_path: str
    discovery_url: str
    raw_html_root: str
    markdown_root: str
    crawl_output: str
    index_root: str
    result_root: str
    benchmark_path: str
    embedding_model: str = "qwen3-embedding:0.6b"
    embedding_model_candidates: tuple[str, ...] = (
        "qwen3-embedding:0.6b",
        "qwen3-embedding:4b",
    )
    generation_model: str = "qwen3.5:4b"
    generation_request_timeout: float = 120.0
    tokenizer_name: str = "BAAI/bge-small-en-v1.5"
    retrieval_top_k: int = 4
    candidate_top_k: int = 20
    retrieval_mode: str = "hybrid"
    rerank_enabled: bool = True
    vector_store_backend: str = "qdrant"
    vector_store_collection: str = "cityu-programmes"
    max_chars_per_chunk: int = 2000
    chunk_char_overlap: int = 200
    chunk_token_limit: int = 512
    chunk_token_overlap: int = 51
    chunking_strategies: tuple[ChunkingStrategy, ...] = (
        ChunkingStrategy("chunk-1000-overlap-100", 1000, 100),
        ChunkingStrategy("chunk-2000-overlap-200", 2000, 200),
        ChunkingStrategy("chunk-4000-overlap-400", 4000, 400),
    )


@dataclass(frozen=True, kw_only=True)
class LegislationSettings:
    """法例PDF处理的专用配置"""
    sitemap_path: str
    raw_pdf_root: str
    text_root: str
    crawl_output: str
    index_root: str
    result_root: str
    benchmark_path: str
    # 兼容字段（为了复用现有代码）
    manifest_path: str = ""
    discovery_url: str = ""
    raw_html_root: str = ""  # 将自动设置为raw_pdf_root
    markdown_root: str = ""  # 将自动设置为text_root
    
    embedding_model: str = "qwen3-embedding:0.6b"
    embedding_model_candidates: tuple[str, ...] = (
        "qwen3-embedding:0.6b",
        "qwen3-embedding:4b",
    )
    generation_model: str = "qwen3.5:4b"
    generation_request_timeout: float = 120.0
    tokenizer_name: str = "BAAI/bge-small-en-v1.5"
    retrieval_top_k: int = 4
    candidate_top_k: int = 20
    retrieval_mode: str = "hybrid"
    rerank_enabled: bool = True
    vector_store_backend: str = "qdrant"
    vector_store_collection: str = "legislation"
    max_chars_per_chunk: int = 2000
    chunk_char_overlap: int = 200
    chunk_token_limit: int = 512
    chunk_token_overlap: int = 51
    chunking_strategies: tuple[ChunkingStrategy, ...] = (
        ChunkingStrategy("chunk-1000-overlap-100", 1000, 100),
        ChunkingStrategy("chunk-2000-overlap-200", 2000, 200),
        ChunkingStrategy("chunk-4000-overlap-400", 4000, 400),
    )
    
    def __post_init__(self):
        # 自动设置兼容字段
        if not self.raw_html_root:
            object.__setattr__(self, 'raw_html_root', self.raw_pdf_root)
        if not self.markdown_root:
            object.__setattr__(self, 'markdown_root', self.text_root)
