"""Programmatic (non-HTTP) entry points to the RAG pipeline, handy for scripts and notebooks."""
from typing import Any, Dict, List, Optional

from src.rag.pipeline import run_chat_to_text


def query_pipeline(question: str, subject: str = "All Subjects",
                   history: Optional[List[Dict[str, str]]] = None, engine: str = "auto",
                   api_key: Optional[str] = None, strict: Optional[bool] = None) -> Dict[str, Any]:
    """Run retrieval + generation and return {'question', 'subject', 'answer', 'sources', 'error'}."""
    result = run_chat_to_text(question, subject, history, engine, api_key, strict)
    return {"question": question, "subject": subject, **result}


def answer_query(question: str, subject: str = "All Subjects") -> str:
    """Convenience helper returning just the text response."""
    return query_pipeline(question=question, subject=subject).get("answer", "")
