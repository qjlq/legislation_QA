import re


_LEGAL_TERMS_PATTERN = re.compile(r'(簡稱|適用|定義|規定|例外|條件|範圍)')
_LAW_ARTICLES_PATTERN = re.compile(r'第\s*\d+\s*[条條]')
_PAGE_REF_PATTERN = re.compile(r'Page\s+\d+|[第]\s*\d+\s*[頁页]')


def extract_key_points_enhanced(context: str, question: str) -> list[str]:
    """Improved key point extraction for legal text."""
    key_points = []
    
    # Extract legal terms from question
    legal_terms = _LEGAL_TERMS_PATTERN.findall(question)
    if legal_terms:
        key_points.append(f"法律概念: {legal_terms[0]}")
    
    # Extract law articles
    articles = _LAW_ARTICLES_PATTERN.findall(context)
    if articles:
        key_points.append(f"相關條文: {articles[0]}")
    
    # Extract page/section references
    pages = _PAGE_REF_PATTERN.findall(context)
    if pages:
        key_points.append(f"頁面參考: {pages[0]}")
    
    return key_points if key_points else ["需要人工標註關鍵點"]