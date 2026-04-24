from llama_index.core import PromptTemplate

LEGISLATION_QA_PROMPT = PromptTemplate(
    """You are answering questions about Hong Kong legislation (香港法例) (e.g., Cap. 1 Interpretation and General Clauses Ordinance).
Use only the retrieved legal context.
If the answer is not in the context, say that the information is not available.
Always include supporting source URLs.

Question:
{query_str}

Legal Context:
{context_str}
"""
)
