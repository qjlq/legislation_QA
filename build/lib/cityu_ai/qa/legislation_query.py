import re


def extract_law_name_from_programme(programme_name: str) -> str:
    """Extract law name from programme_name field."""
    chinese_match = re.search(r'《([^》]+)》', programme_name)
    if chinese_match:
        return chinese_match.group(1)
    english_match = re.search(r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\s+Ordinance)', programme_name)
    if english_match:
        return english_match.group(1)
    return programme_name


def enhance_legislation_query(question: str, programme_name: str | None) -> str:
    if not programme_name:
        return question
    law_name = extract_law_name_from_programme(programme_name)
    if law_name in question:
        return question
    return f"{law_name} {question}"
