"""
Postgres + pgvector storage for OmniDoc-RAG (works with Neon, Supabase or any Postgres 14+).

It implements the same methods the rest of the app already uses on the Chroma store
(query_dense, search_contains, similarity_from_distance, add_documents, get_indexed_sources,
delete_records, collection.count), so retrieval and ingestion code does not change.

Search strategy
- Dense: exact cosine search with pgvector (`<=>`). For a few tens of thousands of chunks an exact
  scan takes milliseconds, gives perfect recall even with a subject filter, and needs no ANN index.
- Lexical: Postgres full-text search (GIN index on a generated tsvector), ranked with ts_rank_cd.
  It is case-insensitive, stems words ("layers" finds "layer") and supports exact phrases.

Select it by setting DATABASE_URL. Without that variable the app keeps using local ChromaDB.
"""
import json
import logging
import os
import re
import uuid
from typing import Any, Dict, List, Optional, Set, Tuple

log = logging.getLogger("omnidoc.pgstore")

TABLE = "chunks"
TS_CONFIG = "english"


def vector_literal(values: Any) -> str:
    """pgvector text format: '[0.1,0.2,...]' (cast with ::vector in SQL, no extra Python package needed)."""
    if hasattr(values, "tolist"):
        values = values.tolist()
    return "[" + ",".join(f"{float(v):.7g}" for v in values) + "]"


def clean_text(text: str) -> str:
    """Postgres text cannot hold NUL bytes, and PDF extraction sometimes produces them."""
    return (text or "").replace("\x00", "")


def build_where(where: Optional[Dict[str, Any]], prefix: str = "WHERE") -> Tuple[str, List[Any]]:
    """Translate the {'subject': ...} filters used by the retriever into SQL."""
    if not where:
        return "", []
    if set(where) != {"subject"}:
        raise ValueError(f"Unsupported filter for the Postgres store: {sorted(where)}")
    cond = where["subject"]
    if isinstance(cond, dict) and "$in" in cond:
        return f"{prefix} subject = ANY(%s)", [list(cond["$in"])]
    if isinstance(cond, str):
        return f"{prefix} subject = %s", [cond]
    raise ValueError("Unsupported subject filter")


def build_tsquery_text(variants: List[str]) -> str:
    """
    Turn case variants of one term (['OSI', 'osi']) or a phrase (['osi model']) into websearch syntax.
    Different spellings collapse to one lowercase term; several terms are OR-ed; phrases are quoted.
    """
    terms: List[str] = []
    for v in variants:
        t = re.sub(r'["\\]', " ", (v or "").lower()).strip().lstrip("-").strip()
        t = re.sub(r"\s+", " ", t)
        if t and t != "or" and t not in terms:
            terms.append(t)
    return " or ".join(f'"{t}"' if " " in t else t for t in terms)


class _Collection:
    """Small shim so code written for Chroma (`store.collection.count()`) keeps working."""

    def __init__(self, store: "PgVectorStore"):
        self._store = store

    def count(self) -> int:
        return self._store.count()


class PgVectorStore:
    def __init__(self, database_url: Optional[str] = None, dimension: int = 384, pool: Any = None,
                 create_schema: bool = True):
        self.dimension = int(dimension)
        self.pool = pool
        self.collection: Optional[_Collection] = None
        try:
            if self.pool is None:
                self.pool = self._open_pool(database_url or "")
            if create_schema:
                self.ensure_schema()
            self.collection = _Collection(self)
            log.info("PgVectorStore ready: chunks=%s", self.count())
        except Exception as exc:  # never include the connection string in logs
            log.error("Postgres vector store unavailable: %s", exc.__class__.__name__ + ": " + str(exc).split("\n")[0][:200])
            self.collection = None

    # ------------------------------------------------------------------ #
    # Connection
    # ------------------------------------------------------------------ #
    @staticmethod
    def _open_pool(database_url: str):
        if not database_url:
            raise ValueError("DATABASE_URL is empty")
        from psycopg_pool import ConnectionPool  # imported lazily so Chroma-only installs do not need it

        pool = ConnectionPool(
            conninfo=database_url,
            min_size=1,
            max_size=int(os.getenv("DB_POOL_MAX", "5")),
            open=True,
            name="omnidoc",
            timeout=30,
            # autocommit + no server-side prepared statements: required behind Neon/Supabase poolers (PgBouncer)
            kwargs={"autocommit": True, "prepare_threshold": None, "connect_timeout": 15},
            # Neon suspends idle compute; discard dead connections instead of failing the request
            check=ConnectionPool.check_connection,
        )
        pool.wait(timeout=20)
        return pool

    def _fetch(self, sql: str, params: Optional[List[Any]] = None) -> List[Tuple[Any, ...]]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params or [])
                return cur.fetchall()

    def _execute(self, sql: str, params: Optional[List[Any]] = None) -> int:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params or [])
                return cur.rowcount

    # ------------------------------------------------------------------ #
    # Schema
    # ------------------------------------------------------------------ #
    def schema_statements(self) -> List[str]:
        return [
            "CREATE EXTENSION IF NOT EXISTS vector",
            f"""CREATE TABLE IF NOT EXISTS {TABLE} (
                id        text PRIMARY KEY,
                subject   text NOT NULL,
                source    text NOT NULL DEFAULT '',
                metadata  jsonb NOT NULL DEFAULT '{{}}'::jsonb,
                content   text NOT NULL,
                embedding vector({self.dimension}) NOT NULL,
                tsv       tsvector GENERATED ALWAYS AS (to_tsvector('{TS_CONFIG}', content)) STORED
            )""",
            f"CREATE INDEX IF NOT EXISTS {TABLE}_subject_idx ON {TABLE} (subject)",
            f"CREATE INDEX IF NOT EXISTS {TABLE}_source_idx ON {TABLE} (source)",
            f"CREATE INDEX IF NOT EXISTS {TABLE}_tsv_idx ON {TABLE} USING gin (tsv)",
        ]

    def ensure_schema(self) -> None:
        for statement in self.schema_statements():
            self._execute(statement)

    # ------------------------------------------------------------------ #
    # Same surface as VectorStoreManager
    # ------------------------------------------------------------------ #
    def count(self) -> int:
        return int(self._fetch(f"SELECT count(*) FROM {TABLE}")[0][0])

    @property
    def distance_space(self) -> str:
        return "cosine"

    def similarity_from_distance(self, distance: float) -> float:
        return max(0.0, min(1.0, 1.0 - float(distance)))

    def get_indexed_sources(self) -> Set[str]:
        return {row[0] for row in self._fetch(f"SELECT DISTINCT source FROM {TABLE}") if row[0]}

    def delete_records(self, subject: Optional[str] = None) -> int:
        """Delete indexed rows only; source documents on disk are never touched."""
        if subject:
            return self._execute(f"DELETE FROM {TABLE} WHERE subject = %s", [subject])
        return self._execute(f"DELETE FROM {TABLE}")

    def add_documents(self, documents: List[Any], embeddings: Any, batch_size: int = 500) -> None:
        if len(documents) != len(embeddings):
            raise ValueError("Number of documents must match number of embeddings")
        if not documents:
            return
        sql = (f"INSERT INTO {TABLE} (id, subject, source, metadata, content, embedding) "
               f"VALUES (%s, %s, %s, %s::jsonb, %s, %s::vector) ON CONFLICT (id) DO NOTHING")
        for start in range(0, len(documents), batch_size):
            rows = []
            for i, (doc, emb) in enumerate(zip(documents[start:start + batch_size], embeddings[start:start + batch_size]), start=start):
                text = clean_text(doc.page_content)
                meta = {k: v for k, v in dict(doc.metadata or {}).items()}
                meta["content_length"] = len(text)
                rows.append((
                    f"doc_{uuid.uuid4().hex[:8]}_{i}",
                    str(meta.get("subject", "")),
                    str(meta.get("source", "")),
                    json.dumps(meta, default=str),
                    text,
                    vector_literal(emb),
                ))
            self.insert_rows(sql, rows)

    def insert_rows(self, sql: str, rows: List[Tuple[Any, ...]]) -> None:
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.executemany(sql, rows)

    def insert_raw(self, rows: List[Tuple[str, str, str, Dict[str, Any], str, Any]]) -> None:
        """Insert (id, subject, source, metadata, content, embedding) rows keeping their ids (used by the migration)."""
        sql = (f"INSERT INTO {TABLE} (id, subject, source, metadata, content, embedding) "
               f"VALUES (%s, %s, %s, %s::jsonb, %s, %s::vector) ON CONFLICT (id) DO NOTHING")
        self.insert_rows(sql, [(i, s, src, json.dumps(m, default=str), clean_text(c), vector_literal(e))
                               for i, s, src, m, c, e in rows])

    def query_dense(self, query_embedding: Any, n_results: int = 20, where: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Nearest chunks by cosine distance. Returns [{id, text, metadata, distance}] best first."""
        if not self.collection:
            return []
        try:
            if hasattr(query_embedding, "tolist"):
                query_embedding = query_embedding.tolist()
            if query_embedding and isinstance(query_embedding[0], (list, tuple)):
                query_embedding = list(query_embedding[0])
            vec = vector_literal(query_embedding)
            where_sql, where_params = build_where(where)
            sql = (f"SELECT id, content, metadata, embedding <=> %s::vector AS distance FROM {TABLE} {where_sql} "
                   f"ORDER BY embedding <=> %s::vector LIMIT %s")
            rows = self._fetch(sql, [vec, *where_params, vec, int(n_results)])
            return [{"id": r[0], "text": r[1], "metadata": r[2] or {}, "distance": float(r[3])} for r in rows if r[1]]
        except Exception as exc:
            log.error("Dense search failed: %s", exc.__class__.__name__)
            return []

    def _search_text(self, query_text: str, limit: int, where: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        try:
            where_sql, where_params = build_where(where, prefix="AND")
            sql = (f"SELECT id, content, metadata FROM {TABLE} "
                   f"WHERE tsv @@ websearch_to_tsquery('{TS_CONFIG}', %s) {where_sql} "
                   f"ORDER BY ts_rank_cd(tsv, websearch_to_tsquery('{TS_CONFIG}', %s)) DESC LIMIT %s")
            rows = self._fetch(sql, [query_text, *where_params, query_text, int(limit)])
            return [{"id": r[0], "text": r[1], "metadata": r[2] or {}, "distance": None} for r in rows if r[1]]
        except Exception as exc:
            log.error("Keyword search failed: %s", exc.__class__.__name__)
            return []

    def search_contains(self, variants: List[str], limit: int = 40, where: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Chunks matching a term or phrase (any case variant), best full-text rank first."""
        if not self.collection:
            return []
        query_text = build_tsquery_text(variants)
        return self._search_text(query_text, limit, where) if query_text else []

    def search_terms(self, terms: List[str], limit: int = 120, where: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """
        Every term and phrase of a question in ONE query (terms OR-ed, chunks matching more of them rank higher).
        A hosted database is a network hop away, so one round trip beats one query per term.
        """
        if not self.collection:
            return []
        parts = [build_tsquery_text([t]) for t in terms]
        query_text = " or ".join(dict.fromkeys(p for p in parts if p))
        return self._search_text(query_text, limit, where) if query_text else []

    def close(self) -> None:
        try:
            self.pool.close()
        except Exception:
            pass
