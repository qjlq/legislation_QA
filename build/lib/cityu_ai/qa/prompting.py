from llama_index.core import PromptTemplate

QA_PROMPT = PromptTemplate(
    """You are answering questions about CityU taught postgraduate programmes.
Use only the retrieved context.
If the answer is not in the context, say that the information is not available.
Always include supporting source URLs.

Query:
{query_str}

Context:
{context_str}
"""
)
