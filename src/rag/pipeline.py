"""
End-to-end RAG pipeline as a plain (synchronous) generator of events.

    run_chat(...) yields dicts for the browser:
      status    {"stage": "searching" | "reading" | "writing", "message": str}
      sources   {"items": [{"id": "S1", "file", "subject", "location", "snippet", "score"}]}
      token     {"content": str}          reset {}  (discard text streamed so far)
      followups {"items": [str, str, str]}
      error     {"code": "unavailable" | "busy" | "failed", "message": str}   (always student-friendly)
      done      {"ms": int, "answered": bool, "reason": str}

    Which model answered, retries, reasoning text, retrieval scores and API errors are internal:
    they go to the server log only and are never part of the event stream.

It has no web-framework dependency, so it can be unit-tested and reused from scripts.
"""
import json
import logging
import re
import time
from typing import Any, Dict, Generator, List, Optional

from src.llm.llm_client import complete_chat, stream_chat
from src.prompts.prompt_templates import (
    build_followup_messages,
    build_messages,
    build_rewrite_messages,
)
from src.retrieval.retriever import assess_relevance, retrieve
from src.utils.helpers import SUBJECT_METADATA, load_app_config, normalize_subject_name

log = logging.getLogger("omnidoc.pipeline")

_SMALL_TALK = re.compile(r"^\s*(hi|hello|hey|hii+|yo|thanks|thank you|thx|ok|okay|cool|bye|good (morning|evening|afternoon))\s*[!.?]*\s*$", re.I)
_REFERENCE = re.compile(
    r"\b(it|its|this|that|these|those|they|them|their|above|previous|earlier|former|latter|same|"
    r"first|second|third|fourth|last|more|another|also|why|how about|what about)\b", re.I)


FRIENDLY_ERRORS = {
    "unavailable": "The study assistant is not available right now. Please try again a little later.",
    "busy": "The assistant is getting a lot of questions right now. Please try again in a minute.",
    "failed": "Something went wrong while preparing your answer. Please try again.",
}
_INTERNAL_CODE_TO_PUBLIC = {
    "unavailable": "unavailable", "no_key": "unavailable", "auth": "unavailable", "quota": "unavailable", "model_unavailable": "unavailable",
    "rate_limit": "busy",
}


def public_error(internal_code: str) -> Dict[str, str]:
    """Map an internal failure code to a message that is safe and useful for a student."""
    code = _INTERNAL_CODE_TO_PUBLIC.get(internal_code, "failed")
    return {"type": "error", "code": code, "message": FRIENDLY_ERRORS[code]}


def subject_title(subject: str) -> str:
    if subject == "All Subjects":
        return "All subjects"
    return SUBJECT_METADATA.get(subject, {}).get("title", subject)


def looks_like_followup(question: str, history: List[Dict[str, str]]) -> bool:
    if not history:
        return False
    words = question.split()
    return len(words) <= 8 or bool(_REFERENCE.search(question))


def rewrite_query(question: str, history: List[Dict[str, str]], title: str, api_key: Optional[str]) -> str:
    """Turn a follow-up such as 'explain the second point' into a standalone search query."""
    out = complete_chat(build_rewrite_messages(question, history, title), api_key=api_key, max_tokens=80)
    out = (out or "").strip().splitlines()[0].strip().strip('"\'`') if out else ""
    return out if 3 <= len(out) <= 300 else question


def parse_followups(raw: str, original_question: str) -> List[str]:
    """Accept a JSON array (preferred) or a plain list; return up to 3 clean questions."""
    items: List[str] = []
    match = re.search(r"\[.*\]", raw or "", re.S)
    if match:
        try:
            data = json.loads(match.group(0))
            items = [str(x) for x in data if isinstance(x, (str, int, float))]
        except ValueError:
            items = []
    if not items:
        items = [re.sub(r"^\s*(?:[-*\d.)]+\s*)", "", line) for line in (raw or "").splitlines()]
    cleaned, seen = [], {original_question.strip().lower()}
    for item in items:
        item = item.strip().strip('"\'`').strip()
        if len(item) < 8 or len(item) > 140 or item.lower() in seen:
            continue
        seen.add(item.lower())
        cleaned.append(item)
        if len(cleaned) == 3:
            break
    return cleaned


def run_chat(question: str, subject: str = "All Subjects", history: Optional[List[Dict[str, str]]] = None,
             engine: Optional[str] = None, api_key: Optional[str] = None, strict: Optional[bool] = None
             ) -> Generator[Dict[str, Any], None, None]:
    started = time.monotonic()
    cfg = load_app_config()
    retrieval_cfg = cfg.get("retrieval") or {}
    limits = cfg.get("limits") or {}
    features = cfg.get("features") or {}
    if strict is None:  # deployment-wide default; students do not see this switch
        strict = bool(features.get("notes_only", True))

    subject = normalize_subject_name(subject) or "All Subjects"
    title = subject_title(subject)
    history = [h for h in (history or []) if h.get("role") in ("user", "assistant") and (h.get("content") or "").strip()]
    history = history[-int(limits.get("max_history_messages", 8)):]

    def done(answered: bool, reason: str) -> Dict[str, Any]:
        return {"type": "done", "ms": int((time.monotonic() - started) * 1000), "answered": answered, "reason": reason}

    if _SMALL_TALK.match(question):
        yield {"type": "token", "content": "Hi! Pick a subject and ask me about any topic from your course. "
                                           "I will explain it and show which notes it came from."}
        yield done(False, "small_talk")
        return

    yield {"type": "status", "stage": "searching", "message": f"Looking through your {title} notes"}

    search_text = question
    if retrieval_cfg.get("rewrite_followups", True) and looks_like_followup(question, history):
        search_text = rewrite_query(question, history, title, api_key)

    try:
        result = retrieve(search_text, subject)
    except Exception as exc:  # never leak stack traces to the browser
        log.exception("Retrieval failed")
        yield public_error("retrieval_failed")
        yield done(False, "retrieval_failed")
        return

    if result.note == "vector_store_unavailable":
        log.error("Vector store is unavailable (check DATABASE_URL / the pdf_db folder)")
        yield public_error("unavailable")
        yield done(False, "unavailable")
        return

    log.info("retrieval subject=%s passages=%d dense=%s lexical=%s top_sim=%s query=%r", subject, len(result.passages),
             result.dense_used, result.lexical_used,
             round(result.top_similarity, 3) if result.top_similarity is not None else None, result.search_query)

    relevant, fallback = assess_relevance(result)
    if not relevant:
        yield {"type": "token", "content": fallback}
        yield done(False, "out_of_scope")
        return

    if result.passages:
        yield {"type": "sources", "items": result.sources()}
        yield {"type": "status", "stage": "reading", "message": "Reading the relevant material"}

    messages = build_messages(title, question, result.context, history, strict=strict,
                              max_history=int(limits.get("max_history_messages", 8)))
    yield {"type": "status", "stage": "writing", "message": "Preparing your explanation"}

    answer: List[str] = []
    failed = False
    for event in stream_chat(messages, engine=engine, api_key=api_key):
        kind = event["type"]
        if kind == "token":
            answer.append(event["content"])
            yield event
        elif kind == "reset":
            answer.clear()
            yield event
        elif kind == "error":
            failed = True
            log.error("LLM failure code=%s detail=%s tried=%s", event.get("code"), event.get("message"), event.get("tried"))
            yield public_error(event.get("code", ""))
        elif kind == "shift":
            log.info("model fallback %s -> %s (%s)", event.get("from"), event.get("to"), event.get("reason"))
        elif kind == "model":
            log.info("answering with %s", event.get("model"))
        # "thinking" and "finish" stay on the server

    text = "".join(answer).strip()
    if failed or not text:
        yield done(False, "error")
        return

    if features.get("followups", True):
        try:
            raw = complete_chat(build_followup_messages(question, text, title), api_key=api_key, max_tokens=200)
            items = parse_followups(raw, question)
            if items:
                yield {"type": "followups", "items": items}
        except Exception:
            log.debug("Follow-up suggestions skipped", exc_info=True)

    yield done(True, "ok")


def run_chat_to_text(question: str, subject: str = "All Subjects", history: Optional[List[Dict[str, str]]] = None,
                     engine: Optional[str] = None, api_key: Optional[str] = None, strict: Optional[bool] = None) -> Dict[str, Any]:
    """Blocking helper for scripts and tests: returns the final answer text and sources."""
    answer: List[str] = []
    sources: List[Dict[str, Any]] = []
    error: Optional[str] = None
    for event in run_chat(question, subject, history, engine, api_key, strict):
        if event["type"] == "token":
            answer.append(event["content"])
        elif event["type"] == "reset":
            answer.clear()
        elif event["type"] == "sources":
            sources = event["items"]
        elif event["type"] == "error":
            error = event["message"]
    return {"answer": "".join(answer).strip(), "sources": sources, "error": error}
