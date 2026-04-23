from cityu_ai.models import Settings, LegislationSettings


def build_default_settings() -> Settings:
    return Settings(
        manifest_path="docs/Programme URL.md",
        discovery_url="https://www.cityu.edu.hk/en/pg/taught-postgraduate-programmes/list",
        raw_html_root="artifacts/crawl/raw",
        markdown_root="artifacts/crawl/markdown",
        crawl_output="artifacts/crawl/pages.json",
        index_root="artifacts/indexes/fixed-programmes",
        result_root="artifacts/results",
        benchmark_path="benchmarks/cityu_programme_qa.json",
    )


def build_legislation_eval_settings() -> LegislationSettings:
    """构建法例评估专用配置"""
    return LegislationSettings(
        sitemap_path="https://www.elegislation.gov.hk/verifiedlistpdf.xml",
        raw_pdf_root="artifacts/legislation/raw",
        text_root="artifacts/legislation/text",
        crawl_output="artifacts/legislation/pages.json",
        index_root="artifacts/indexes/legislation",
        result_root="artifacts/results/legislation_eval",
        # benchmark_path="benchmarks/legislation_eval_qa.json",
        benchmark_path="benchmarks/legislation_qa.json",
        manifest_path="docs/Legislation URL.md",
        generation_model="qwen3.5:9b",
        generation_request_timeout=600.0,
    )


def build_legislation_settings() -> LegislationSettings:
    """构建法例PDF处理的配置"""
    return LegislationSettings(
        sitemap_path="https://www.elegislation.gov.hk/verifiedlistpdf.xml",  # 包含7683个PDF的已验证列表
        raw_pdf_root="artifacts/legislation/raw",
        text_root="artifacts/legislation/text",
        crawl_output="artifacts/legislation/pages.json",
        index_root="artifacts/indexes/legislation",
        result_root="artifacts/results/legislation",
        benchmark_path="benchmarks/legislation_qa.json",
    )
