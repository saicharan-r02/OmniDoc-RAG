"""
Retrieval for OmniDoc-RAG.

Pipeline (see retrieve()):
  1. expand_query()      subject-aware abbreviation / topic expansion
  2. dense search        embeds the query with the SAME model used at ingestion
                         (all-MiniLM-L6-v2) and runs a nearest-neighbour search in ChromaDB
  3. lexical search      exact-term candidates (case variants, so "OSI" and "osi" both hit)
                         re-scored locally with BM25 using word-boundary matching
  4. fusion              Reciprocal Rank Fusion of both ranked lists
  5. clean-up            OCR-noise filter, near-duplicate removal, context size cap
  6. relevance gate      decides whether the notes really cover the question

Everything degrades gracefully: if the embedding model cannot load (for example on a very
small server) retrieval continues with the lexical ranker only.
"""
import logging
import math
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from src.vectordb.vector_store import get_vector_store
from src.prompts.prompt_templates import OUT_OF_SCOPE_TEMPLATE
from src.utils.helpers import (
    SUBJECT_ABBREV,
    SUBJECT_NAME_ABBREV,
    SUBJECT_METADATA,
    SUBJECT_SCOPE_CONTEXT,
    is_short_query,
    load_app_config,
    normalize_subject_name,
)

log = logging.getLogger("omnidoc.retrieval")


def _subject_scope_fallback(subject: str) -> str:
    """Provide minimal selected-subject evidence when its notes have no readable text."""
    if subject in SUBJECT_SCOPE_CONTEXT:
        return SUBJECT_SCOPE_CONTEXT[subject]

    metadata=SUBJECT_METADATA.get(subject, {})
    title=metadata.get("title",subject)
    kind=metadata.get("type","course")
    return (
        f"Selected subject scope: {title}. This is the {kind.lower()} collection "
        "selected by the student. Use the subject title as the topic boundary and "
        "state clearly when the indexed notes do not provide further detail."
    )


def expand_query(query: str,active_subject: str="All Subjects") -> str:
    """
    Intelligently expands student queries using active-subject context without cross-polluting.
    Handles subject-specific abbreviations, common typos, and subject/lab overview questions.
    """
    active_subject=normalize_subject_name(active_subject) or "All Subjects"
    raw=query.strip()
    cleaned=raw.lower()

    typos={
        "regreesion": "regression",
        "algorithem": "algorithm",
        "dimentionality": "dimensionality",
        "supervized": "supervised",
        "unsupervized": "unsupervised",
        "classifcation": "classification"
    }
    for wrong, right in typos.items():
        cleaned=cleaned.replace(wrong,right)

    if active_subject in {"CN Notes","CN Lab"} and re.search(r"\b(tcp/?ip|tcp ip)\b",cleaned):
        return f"{raw} TCP/IP model application transport internet network access layers protocols"

    subj_abbrevs=SUBJECT_ABBREV.get(active_subject,{})
    for word in re.findall(r'\b[a-zA-Z0-9*]+\b',cleaned):
        if word in subj_abbrevs:
            expansion=subj_abbrevs[word]
            return f"{raw} ({expansion})"

    subject_direct_overrides = {
        ("MSF", ("msf", "management science", "what is management science", "define management science")):
            "Management Science and Finance management science decision making operations research financial management",
        ("POE", ("poe", "economics", "what is economics", "define economics", "principles of economics")):
            "Principles of Economics economic principles demand supply markets microeconomics macroeconomics",
        ("CNS Lab", ("cns lab", "cns experiments", "list all cns lab experiments", "experiments")):
            "Cryptography and Network Security lab experiments practical programs Caesar cipher RSA DES AES hashing",
        ("CN Notes", ("cn", "define cn", "what is cn", "explain cn")):
            "Computer Networks architecture OSI TCP/IP model layers protocols",
        ("CN Lab", ("cn", "define cn", "what is cn", "cn lab", "experiments")):
            "Computer Networks lab experiments socket programming networking",
        ("AI", ("ai", "define ai", "what is ai", "explain ai")):
            "Artificial Intelligence definitions agents turing test heuristic search",
        ("AI-NLP Lab", ("ai", "nlp", "ai lab", "nlp lab", "experiments")):
            "Artificial Intelligence NLP lab experiments programs",
        ("ML notes", ("ml", "define ml", "what is ml", "types ml", "types of ml")):
            "Machine Learning types supervised unsupervised reinforcement learning classification regression",
        ("ML Lab", ("ml lab", "experiments", "list of experiments", "ml programs")):
            "Machine Learning lab experiments algorithms dataset classification regression",
        ("DAA Notes", ("da", "daa", "define da", "what is da", "what is daa")):
            "Design and Analysis of Algorithms asymptotic notations time complexity divide and conquer",
        ("ACS Lab", ("acs", "define acs", "what is acs", "acs lab", "what is acs lab", "experiments", "list of experiments")):
            "Advanced Communication Systems lab experiments modulation transmission fiber optics microwave",
        ("Neural network and deep learning", ("nnd", "nndl", "types of nnd", "what is nnd")):
            "Neural Networks Deep Learning types feed-forward recurrent RNN CNN autoencoders",
        ("STM Notes", ("stm", "what is stm", "define stm")):
            "Software Testing Methodologies testing types coverage white box black box",
        ("DBMS", ("dbms", "what is dbms", "define dbms")):
            "Database Management Systems relational database schema SQL normalization",
        ("DBMS Lab", ("dbms lab", "experiments", "sql queries", "programs")):
            "Database Management Systems lab queries triggers normalization tables",
        ("OS", ("os", "what is os", "define os")):
            "Operating Systems process management scheduling memory virtualization",
        ("Java", ("java", "what is java", "oop java")):
            "Java Programming OOP concepts classes objects inheritance polymorphism exception handling",
        ("Java Lab", ("java lab", "programs", "experiments")):
            "Java Programming lab experiments programs multithreading socket file handling",
    }

    for (target_subj,triggers),expanded_text in subject_direct_overrides.items():
        if active_subject==target_subj:
            for trigger in triggers:
                if trigger==cleaned or trigger in cleaned:
                    return expanded_text

        if active_subject in {"CN Notes","CN Lab"}:
            if re.search(r"\b(osi|seven layers|7 layers|osi model)\b",cleaned):
                return (
                    f"{raw} Open Systems Interconnection OSI model seven layers "
                    "Application Presentation Session Transport Network Data Link Physical"
                )
    subject_title=SUBJECT_METADATA.get(active_subject,{}).get("title",active_subject)
    if active_subject!="All Subjects" and re.search(
        r"\b(what is|define|explain|list|experiments|programs|overview)\b",cleaned
    ):
        return f"{raw} {subject_title}"

    if active_subject=="All Subjects":
        for word in cleaned.split():
            if word in SUBJECT_NAME_ABBREV:
                full_name=SUBJECT_NAME_ABBREV[word]
                return f"{raw} ({full_name})"

    return raw

def get_related_subjects(subject: str) -> List[str]:
    """
    Returns related subject labels for multi-collection/subject retrieval filtering.
    For instance, linking Lab and Theory notes together.
    """
    subject=normalize_subject_name(subject)
    if not subject or subject=="All Subjects":
        return []

    related=[subject]
    if "Notes" in subject:
        related.append(subject.replace("Notes","Lab").strip())
    elif "Lab" in subject:
        related.append(subject.replace("Lab","Notes").strip())

    curriculum_links = {
        "AI": ["AI-NLP Lab","NLP","ML notes"],
        "AI-NLP Lab": ["AI","NLP"],
        "ML notes": ["ML Lab","Neural network and deep learning","AI"],
        "ML Lab": ["ML notes","Neural network and deep learning"],
        "Neural network and deep learning": ["ML notes","ML Lab","Reinforcement Learning"],
        "Reinforcement Learning": ["Neural network and deep learning", "ML notes"],
        "NLP": ["AI", "AI-NLP Lab"],
        "DBMS": ["DBMS Lab"],
        "DBMS Lab": ["DBMS"],
        "Devops": ["Devops lab"],
        "Devops lab": ["Devops"],
        "Java": ["Java Lab"],
        "Java Lab": ["Java"],
        "Data structure": ["DAA Notes"],
        "DAA Notes": ["Data structure"],
        "CD Notes": ["FLAT"],
        "FLAT": ["CD Notes"],
        "CN Notes": ["CN Lab"],
        "CN Lab": ["CN Notes"],
        "CNS": ["CNS Lab"],
        "CNS Lab": ["CNS"],
    }

    if subject in curriculum_links:
        related.extend(curriculum_links[subject])

    return list(set(related))


def is_garbled_ocr(text: str) -> bool:
    """
    Detects OCR artifact noise chunks with multiple heuristics:
    - Too short (single chars, page numbers, stray OCR fragments)
    - Contains unicode replacement chars (\ufffd = broken OCR character)
    - Very few real English words (word density)
    - Low alphanumeric ratio
    """
    if not text:
        return True
    cleaned=text.strip()

    if len(cleaned)<30:
        return True

    if cleaned.count('\ufffd')>2:
        return True

    alpha_chars=sum(c.isalnum() or c.isspace() for c in cleaned)
    ratio=alpha_chars/max(len(cleaned),1)
    if ratio<0.60:
        return True

    tokens=cleaned.split()
    if len(tokens)<5:
        return True
    real_words=sum(1 for t in tokens if sum(c.isalpha() for c in t)>=3)
    word_ratio=real_words / max(len(tokens),1)
    if word_ratio<0.35:
        return True

    return False




# =========================================================================== #
# Hybrid retrieval
# =========================================================================== #
STOP_WORDS: Set[str] = {
    "what", "which", "when", "where", "who", "whom", "why", "how", "is", "are", "was", "were", "be", "been",
    "the", "a", "an", "of", "in", "on", "at", "to", "for", "from", "by", "with", "about", "and", "or", "not",
    "this", "that", "these", "those", "it", "its", "as", "do", "does", "did", "can", "could", "would", "should",
    "me", "you", "your", "my", "i", "we", "tell", "give", "show", "explain", "describe", "define", "discuss",
    "list", "write", "state", "mention", "brief", "short", "detail", "detailed", "please", "notes", "note",
    "different", "types", "type", "many", "some", "all", "each", "every", "any", "between", "difference",
    "differences", "vs", "versus", "example", "examples", "briefly", "elaborate", "meaning", "concept",
}

_WORD_RE = re.compile(r"[a-z0-9]+(?:[-'+#][a-z0-9]+)*")
_DENSE_STATE: Dict[str, Any] = {"disabled": False, "error": None}
_DENSE_LOCK = threading.Lock()


@dataclass
class Passage:
    id: str
    text: str
    path: str = ""
    subject: str = ""
    page: Optional[int] = None
    unit: str = ""                 # "page" or "slide"
    dense_sim: Optional[float] = None
    lexical: float = 0.0
    score: float = 0.0
    via: List[str] = field(default_factory=list)

    @property
    def file(self) -> str:
        return self.path.replace("\\", "/").rsplit("/", 1)[-1] if self.path else "Subject overview"

    @property
    def location(self) -> str:
        if self.page is None:
            return ""
        return f"{self.unit} {self.page}".strip() if self.unit == "slide" else f"p. {self.page}"


@dataclass
class RetrievalResult:
    query: str
    search_query: str
    subject: str
    passages: List[Passage] = field(default_factory=list)
    context: str = ""
    dense_used: bool = False
    lexical_used: bool = False
    top_similarity: Optional[float] = None
    coverage: float = 0.0
    note: str = ""

    def sources(self, snippet_chars: int = 420) -> List[Dict[str, Any]]:
        out = []
        for i, p in enumerate(self.passages, start=1):
            text = re.sub(r"\s+", " ", p.text).strip()
            out.append({
                "id": f"S{i}",
                "file": p.file,
                "subject": p.subject,
                "location": p.location,
                "snippet": text[:snippet_chars] + ("..." if len(text) > snippet_chars else ""),
                "score": round(p.score, 3),
            })
        return out


def _tokens(text: str) -> List[str]:
    return _WORD_RE.findall((text or "").lower())


def _content_terms(text: str) -> List[str]:
    seen, out = set(), []
    for t in _tokens(text):
        if t in STOP_WORDS or len(t) < 2 or t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out


def _case_variants(term: str) -> List[str]:
    """Chroma's $contains is case sensitive. Generate the spellings worth trying."""
    t = term.strip()
    if not t:
        return []
    alnum = re.sub(r"[^A-Za-z0-9]", "", t)
    if len(alnum) <= 3 or (t.isupper() and len(alnum) <= 5):
        return list(dict.fromkeys([t.upper(), t]))          # acronym: avoid 'osi' inside 'position'
    variants = [t, t.lower(), t.capitalize(), t.title(), t.upper() if len(alnum) <= 5 else t]
    return list(dict.fromkeys(variants))


def _weighted_terms(raw_query: str, search_query: str) -> Dict[str, float]:
    """Terms the lexical ranker looks for. Words the student typed outweigh expansion padding."""
    weights: Dict[str, float] = {}
    for t in _content_terms(search_query):
        weights[t] = 0.5
    for t in _content_terms(raw_query):
        weights[t] = 1.0
    return weights


def _raw_terms_for_fetch(raw_query: str, search_query: str, min_len: int) -> List[str]:
    """Surface forms to fetch from Chroma (original casing preserved for acronym detection)."""
    seen, out = set(), []
    for source in (raw_query, search_query):
        for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9+#/_-]*", source):
            low = w.lower()
            if low in STOP_WORDS or low in seen:
                continue
            is_acronym = w.isupper() and 2 <= len(w) <= 6
            if len(w) >= min_len or is_acronym or (len(w) == 3 and source is raw_query):
                seen.add(low)
                out.append(w)
    return out[:10]


def _phrases(raw_query: str) -> List[str]:
    words = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9+#-]*", raw_query) if w.lower() not in STOP_WORDS]
    return [f"{a} {b}" for a, b in zip(words, words[1:])][:3]


def _bm25_scores(docs_tokens: List[List[str]], weights: Dict[str, float], phrases: List[str],
                 texts: List[str], k1: float = 1.4, b: float = 0.75) -> List[Tuple[float, float]]:
    """Return [(bm25_score, weighted_term_coverage)] per document."""
    n = len(docs_tokens)
    if n == 0 or not weights:
        return [(0.0, 0.0)] * n
    avgdl = sum(len(d) for d in docs_tokens) / n or 1.0
    counters = [Counter(d) for d in docs_tokens]
    df = {t: sum(1 for c in counters if t in c) for t in weights}
    total_weight = sum(weights.values()) or 1.0
    results = []
    for tokens, counter, text in zip(docs_tokens, counters, texts):
        dl = len(tokens) or 1
        score, matched = 0.0, 0.0
        for term, w in weights.items():
            tf = counter.get(term, 0)
            if not tf:
                continue
            idf = math.log(1.0 + (n - df[term] + 0.5) / (df[term] + 0.5))
            score += w * idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / avgdl))
            matched += w
        low = text.lower()
        score += sum(1.5 for ph in phrases if ph.lower() in low)
        results.append((score, matched / total_weight))
    return results


def _doc_meta(hit: Dict[str, Any]) -> Tuple[str, str, Optional[int], str]:
    meta = hit.get("metadata") or {}
    page, unit = None, ""
    if meta.get("slide") is not None:
        page, unit = meta.get("slide"), "slide"
    elif meta.get("page") is not None:
        page, unit = meta.get("page"), "page"
    try:
        page = int(page) if page is not None else None
    except (TypeError, ValueError):
        page = None
    return str(meta.get("source", "")), str(meta.get("subject", "")), page, unit


def _build_where(subject_filter: str, query: str) -> Optional[Dict[str, Any]]:
    if not subject_filter or subject_filter == "All Subjects":
        return None
    targets = get_related_subjects(subject_filter)
    is_lab = SUBJECT_METADATA.get(subject_filter, {}).get("type") == "Lab"
    if is_lab and re.search(r"\b(list|experiment|experiments|programs|practical)\b", query.lower()):
        targets = [subject_filter]
    if len(targets) == 1:
        return {"subject": targets[0]}
    if len(targets) > 1:
        return {"subject": {"$in": targets}}
    return None


def _default_embed(text: str) -> List[float]:
    from src.embeddings.embedder import get_embedding_model
    return get_embedding_model().encode_single(text)


def dense_available() -> bool:
    return not _DENSE_STATE["disabled"]


def reset_dense_state() -> None:
    with _DENSE_LOCK:
        _DENSE_STATE.update({"disabled": False, "error": None})


def warm_up() -> Dict[str, Any]:
    """Load the vector store and the embedding model ahead of the first question."""
    status: Dict[str, Any] = {"vector_store": False, "embedder": False}
    store = get_vector_store()
    status["vector_store"] = bool(store and store.collection)
    cfg = (load_app_config().get("retrieval") or {}).get("dense", {})
    if cfg.get("enabled", True):
        try:
            _default_embed("warm up")
            status["embedder"] = True
        except Exception as exc:  # torch / sentence-transformers missing or out of memory
            with _DENSE_LOCK:
                _DENSE_STATE.update({"disabled": True, "error": str(exc)[:200]})
            log.warning("Dense retrieval disabled: %s", exc)
    return status


def _rrf(rank_lists: List[Tuple[List[str], float]], k: int = 60) -> Dict[str, float]:
    scores: Dict[str, float] = {}
    for ids, weight in rank_lists:
        for rank, pid in enumerate(ids, start=1):
            scores[pid] = scores.get(pid, 0.0) + weight / (k + rank)
    return scores


def _near_duplicate(a: Set[str], b: Set[str], threshold: float = 0.82) -> bool:
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= threshold


def retrieve(query: str, subject_filter: str = "All Subjects", k: Optional[int] = None, *,
             store: Any = None, embed_fn: Optional[Callable[[str], List[float]]] = None,
             cfg: Optional[Dict[str, Any]] = None) -> RetrievalResult:
    """Hybrid retrieval returning ranked passages plus a ready-to-send, numbered context block."""
    cfg = cfg if cfg is not None else (load_app_config().get("retrieval") or {})
    subject_filter = normalize_subject_name(subject_filter) or "All Subjects"
    raw_query = query.strip()
    top_k = int(k or cfg.get("top_k", 10))
    pool = int(cfg.get("candidate_pool", 40))
    max_chars = int(cfg.get("max_context_chars", 14000))
    broad = bool(re.search(r"\b(all|each|every|complete|entire|step[- ]by[- ]step|experiments?)\b", raw_query.lower()))
    if broad:
        top_k, max_chars = max(top_k, 20), int(max_chars * 1.6)

    search_query = expand_query(raw_query, active_subject=subject_filter)
    result = RetrievalResult(query=raw_query, search_query=search_query, subject=subject_filter)

    store = store if store is not None else get_vector_store()
    if not store or not getattr(store, "collection", None):
        result.note = "vector_store_unavailable"
        return result

    where = _build_where(subject_filter, raw_query)
    candidates: Dict[str, Passage] = {}

    def register(hit: Dict[str, Any], via: str) -> Optional[Passage]:
        text = (hit.get("text") or "").strip()
        if not text or is_garbled_ocr(text):
            return None
        pid = str(hit.get("id") or hash(text[:200]))
        passage = candidates.get(pid)
        if passage is None:
            path, subject, page, unit = _doc_meta(hit)
            passage = Passage(id=pid, text=text, path=path, subject=subject, page=page, unit=unit)
            candidates[pid] = passage
        if via not in passage.via:
            passage.via.append(via)
        return passage

    # ---- dense ranking -------------------------------------------------- #
    dense_ranked: List[str] = []
    dense_cfg = cfg.get("dense", {}) or {}
    if dense_cfg.get("enabled", True) and (embed_fn is not None or dense_available()):
        try:
            vector = (embed_fn or _default_embed)(search_query)
            for hit in store.query_dense(vector, n_results=pool, where=where):
                passage = register(hit, "dense")
                if passage is not None:
                    passage.dense_sim = store.similarity_from_distance(hit["distance"])
                    dense_ranked.append(passage.id)
            result.dense_used = True
        except Exception as exc:
            if embed_fn is None:
                with _DENSE_LOCK:
                    _DENSE_STATE.update({"disabled": True, "error": str(exc)[:200]})
            log.warning("Dense retrieval unavailable, using lexical only: %s", exc)

    # ---- lexical ranking ------------------------------------------------ #
    lexical_ranked: List[str] = []
    lex_cfg = cfg.get("lexical", {}) or {}
    weights = _weighted_terms(raw_query, search_query)
    if lex_cfg.get("enabled", True) and weights:
        per_term = int(lex_cfg.get("per_term_limit", 40))
        fetch_terms = _raw_terms_for_fetch(raw_query, search_query, int(cfg.get("keyword_min_length", 4)))
        lexical_hits: List[Tuple[Dict[str, Any], None]] = []
        seen_ids: Set[str] = set()
        all_terms = fetch_terms + _phrases(raw_query)
        if hasattr(store, "search_terms"):  # hosted Postgres: one round trip for the whole question
            batches = [store.search_terms(all_terms, limit=per_term * 3, where=where)]
        else:                               # Chroma: one substring lookup per term
            batches = [store.search_contains(_case_variants(term), limit=per_term, where=where) for term in all_terms]
        for batch in batches:
            for hit in batch:
                if hit["id"] not in seen_ids:
                    seen_ids.add(hit["id"])
                    lexical_hits.append((hit, None))
        for hit in (h for h, _ in lexical_hits):
            register(hit, "lexical")
        lex_pool = [candidates[i] for i in seen_ids if i in candidates]
        if lex_pool:
            result.lexical_used = True
            scored = _bm25_scores([_tokens(p.text) for p in lex_pool], weights, _phrases(raw_query),
                                  [p.text for p in lex_pool])
            for passage, (bm25, cov) in zip(lex_pool, scored):
                passage.lexical = bm25 * (0.5 + 0.5 * cov)
            lexical_ranked = [p.id for p in sorted(lex_pool, key=lambda p: p.lexical, reverse=True) if p.lexical > 0]

    if not candidates:
        if re.search(r"\b(what is|define|explain|overview)\b", raw_query.lower()):
            fallback = _subject_scope_fallback(subject_filter)
            scope = Passage(id="scope", text=fallback, subject=subject_filter, score=0.1, via=["scope"])
            result.passages = [scope]
            result.context = format_context([scope])
            result.note = "scope_fallback"
        return result

    # ---- fusion ---------------------------------------------------------- #
    fused = _rrf([(dense_ranked, float(dense_cfg.get("weight", 1.0))),
                  (lexical_ranked, float(lex_cfg.get("weight", 1.0)))])
    best = max(fused.values()) if fused else 1.0
    for pid, passage in candidates.items():
        base = fused.get(pid, 0.0) / best if best else 0.0
        if subject_filter != "All Subjects" and passage.subject == subject_filter:
            base *= 1.1
        if len(passage.text) < 120:
            base *= 0.8
        passage.score = base
    ordered = sorted(candidates.values(), key=lambda p: p.score, reverse=True)

    # ---- clean-up: near duplicates + size cap ---------------------------- #
    selected: List[Passage] = []
    shingles: List[Set[str]] = []
    used_chars = 0
    for passage in ordered:
        token_set = set(_tokens(passage.text))
        if any(_near_duplicate(token_set, other) for other in shingles):
            continue
        if used_chars + len(passage.text) > max_chars and selected:
            continue
        selected.append(passage)
        shingles.append(token_set)
        used_chars += len(passage.text)
        if len(selected) >= top_k:
            break

    result.passages = selected
    result.context = format_context(selected)

    sims = [p.dense_sim for p in selected if p.dense_sim is not None]
    result.top_similarity = max(sims) if sims else None
    query_terms = [t for t in _content_terms(raw_query)]
    if query_terms and selected:
        joined = " ".join(p.text.lower() for p in selected[:6])
        joined_tokens = set(_tokens(joined))
        result.coverage = sum(1 for t in query_terms if t in joined_tokens) / len(query_terms)
    return result


def format_context(passages: List[Passage]) -> str:
    """Numbered excerpts. The [S#] tags are what the model cites and what the UI links to."""
    blocks = []
    for i, p in enumerate(passages, start=1):
        where = f", {p.location}" if p.location else ""
        subject = f" ({p.subject})" if p.subject else ""
        blocks.append(f"[S{i}] {p.file}{where}{subject}\n{p.text}")
    return "\n\n".join(blocks)


def retrieve_context(query: str, subject_filter: str = "All Subjects", k: int = 12) -> str:
    """Backward-compatible helper: returns the retrieved notes as one string."""
    return "\n\n---\n\n".join(p.text for p in retrieve(query, subject_filter, k=k).passages)


STRONG_SIMILARITY = 0.45


def assess_relevance(result: RetrievalResult) -> Tuple[bool, Optional[str]]:
    """
    Anti-hallucination gate that uses retrieval evidence instead of keywords alone.

    - strong semantic match            -> answer
    - weak match + keyword evidence    -> answer
    - nothing close                    -> guide the student instead of letting the model improvise
    """
    subject = result.subject
    if subject == "All Subjects":
        return (bool(result.passages), None if result.passages else _out_of_scope(result))
    if not result.passages:
        return False, _out_of_scope(result)
    if result.note == "scope_fallback":
        return True, None

    plain_context = "\n\n".join(p.text for p in result.passages)
    legacy_ok, _ = is_context_relevant(result.query, plain_context, subject)
    threshold = float((load_app_config().get("retrieval") or {}).get("relevance_threshold", 0.25))
    sim = result.top_similarity

    if sim is not None:
        if sim >= STRONG_SIMILARITY:
            return True, None
        if sim >= threshold and legacy_ok:
            return True, None
        return False, _out_of_scope(result)
    return (True, None) if legacy_ok else (False, _out_of_scope(result))


def _out_of_scope(result: RetrievalResult) -> str:
    title = SUBJECT_METADATA.get(result.subject, {}).get("title", result.subject)
    return OUT_OF_SCOPE_TEMPLATE.format(query=result.query, subject_title=title)


def is_context_relevant(query: str,context: str,active_subject: str) -> Tuple[bool,Optional[str]]:
    """
    Pre-LLM Relevance & Anti-Hallucination Gate.
    Verifies if the retrieved context actually covers the requested concept for the active subject.
    If completely out-of-scope (e.g. asking "Data Analysis" in "Java Programming"), returns a clear
    subject-specific guidance message rather than letting the LLM hallucinate general knowledge.
    """
    active_subject=normalize_subject_name(active_subject) or active_subject

    if active_subject=="All Subjects":
        return True,None

    subj_meta=SUBJECT_METADATA.get(active_subject,{})
    subj_title=subj_meta.get("title",active_subject)

    stop_words = {
        "what","is","the","in","of","and","or","to","a","an","explain",
        "describe","define","about","give","list","types","different",
        "how","many","does","do","for","with","from","by","on","notes",
        "all","some","can","you","me","tell","show","please"
    }
    words=re.findall(r'\b[a-zA-Z0-9_-]+\b',query.lower())
    query_keywords=[w for w in words if w not in stop_words and len(w)>1]

    if not query_keywords:
        return True,None

    subj_tokens=set(re.findall(r'\b[a-zA-Z0-9_-]+\b',f"{active_subject} {subj_title}".lower()))
    common_lab_terms={"lab","experiment","experiments","manual","syllabus","overview","programs","list"}
    subject_self_query=any(
        w in subj_tokens or w in common_lab_terms or 
        any(w.startswith(t) or t.startswith(w) for t in subj_tokens if len(t)>3)
        for w in query_keywords
    )
    context_subject_evidence=any(
        re.search(r"\b"+re.escape(token)+r"\b",context.lower())
        for token in subj_tokens
        if len(token)>3
    )
    if subject_self_query and context_subject_evidence and len(context.strip())>25:
        return True,None

    if not context or len(context.strip())<50:
        fallback=OUT_OF_SCOPE_TEMPLATE.format(query=query,subject_title=subj_title)
        return False,fallback

    context_lower=context.lower()
    expanded=expand_query(query, active_subject=active_subject).lower()
    expanded_words=[w for w in re.findall(r'\b[a-zA-Z0-9_-]+\b',expanded) if w not in stop_words and len(w)>1]

    match_count=sum(1 for kw in query_keywords if re.search(r'\b'+re.escape(kw)+r'\b',context_lower))
    expanded_match_count=sum(1 for kw in expanded_words if re.search(r'\b'+re.escape(kw)+r'\b',context_lower))

    is_subject_mismatch=False
    if active_subject in ["Java","Java Lab"] and "data analysis" in query.lower():
        is_subject_mismatch=True
    elif active_subject in ["CN Notes","CN Lab"] and "normal distribution" in query.lower():
        is_subject_mismatch=True
    elif active_subject in ["DBMS","DBMS Lab"] and "turing machine" in query.lower():
        is_subject_mismatch=True

    if is_subject_mismatch or (match_count==0 and expanded_match_count==0):
        fallback=OUT_OF_SCOPE_TEMPLATE.format(query=query,subject_title=subj_title)
        return False,fallback

    return True,None