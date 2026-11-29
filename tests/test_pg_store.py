"""Postgres store tests with a recording fake connection pool (no database or psycopg needed)."""
import os
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

from src.retrieval import retriever as r
from src.vectordb import pg_store
from src.vectordb.pg_store import PgVectorStore, build_tsquery_text, build_where, clean_text, vector_literal


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.conn.log.append(("execute", " ".join(sql.split()), list(params or [])))
        self.rowcount = self.conn.rowcount
        self._rows = self.conn.next_rows(sql)

    def executemany(self, sql, rows):
        self.conn.log.append(("executemany", " ".join(sql.split()), list(rows)))

    def fetchall(self):
        return self._rows


class FakeConn:
    def __init__(self):
        self.log = []
        self.rowcount = 0
        self.responses = []   # list of (substring, rows)

    def cursor(self):
        return FakeCursor(self)

    @contextmanager
    def transaction(self):
        self.log.append(("begin",))
        yield
        self.log.append(("commit",))

    def next_rows(self, sql):
        for needle, rows in self.responses:
            if needle in sql:
                return rows
        return []


class FakePool:
    def __init__(self):
        self.conn = FakeConn()

    @contextmanager
    def connection(self):
        yield self.conn


def make_store(count=5):
    pool = FakePool()
    pool.conn.responses = [("count(*)", [(count,)])]
    return PgVectorStore(pool=pool, dimension=3), pool.conn


class HelperTests(unittest.TestCase):
    def test_vector_literal(self):
        self.assertEqual(vector_literal([0.5, 1, -0.25]), "[0.5,1,-0.25]")
        self.assertEqual(vector_literal(SimpleNamespace(tolist=lambda: [1.0, 2.0])), "[1,2]")

    def test_nul_bytes_are_removed(self):
        self.assertEqual(clean_text("ab\x00c"), "abc")

    def test_where_translation(self):
        self.assertEqual(build_where(None), ("", []))
        self.assertEqual(build_where({"subject": "CN Notes"}), ("WHERE subject = %s", ["CN Notes"]))
        self.assertEqual(build_where({"subject": {"$in": ["A", "B"]}}, prefix="AND"), ("AND subject = ANY(%s)", [["A", "B"]]))
        with self.assertRaises(ValueError):
            build_where({"source": "x"})

    def test_tsquery_collapses_case_variants_quotes_phrases_and_strips_operators(self):
        self.assertEqual(build_tsquery_text(["OSI", "osi"]), "osi")
        self.assertEqual(build_tsquery_text(["OSI model", "osi model"]), '"osi model"')
        self.assertEqual(build_tsquery_text(["-tcp", 'say "hi"']), 'tcp or "say hi"')
        self.assertEqual(build_tsquery_text(["", "  "]), "")


class StoreTests(unittest.TestCase):
    def test_init_creates_schema_without_an_ann_index_and_with_configured_dimension(self):
        store, conn = make_store()
        ddl = " ".join(entry[1] for entry in conn.log if entry[0] == "execute")
        self.assertIn("CREATE EXTENSION IF NOT EXISTS vector", ddl)
        self.assertIn("vector(3)", ddl)
        self.assertIn("USING gin (tsv)", ddl)
        self.assertNotIn("hnsw", ddl.lower())
        self.assertIsNotNone(store.collection)
        self.assertEqual(store.collection.count(), 5)

    def test_unreachable_database_leaves_collection_empty_instead_of_raising(self):
        class Broken:
            def connection(self):
                raise RuntimeError("could not connect")
        store = PgVectorStore(pool=Broken(), dimension=3)
        self.assertIsNone(store.collection)
        self.assertEqual(store.query_dense([0, 0, 1]), [])
        self.assertEqual(store.search_contains(["osi"]), [])

    def test_query_dense_sql_filter_and_row_mapping(self):
        store, conn = make_store()
        conn.responses.insert(0, ("<=>", [("c1", "OSI has seven layers", {"source": "a.pptx", "slide": 4}, 0.12), ("c2", "", {}, 0.3)]))
        hits = store.query_dense([0.1, 0.2, 0.3], n_results=7, where={"subject": {"$in": ["CN Notes", "CN Lab"]}})
        sql, params = [(e[1], e[2]) for e in conn.log if e[0] == "execute" and "<=>" in e[1]][-1]
        self.assertIn("WHERE subject = ANY(%s)", sql)
        self.assertIn("ORDER BY embedding <=> %s::vector LIMIT %s", sql)
        self.assertEqual(params, ["[0.1,0.2,0.3]", ["CN Notes", "CN Lab"], "[0.1,0.2,0.3]", 7])
        self.assertEqual(hits, [{"id": "c1", "text": "OSI has seven layers", "metadata": {"source": "a.pptx", "slide": 4}, "distance": 0.12}])

    def test_search_contains_uses_full_text_rank_and_limit(self):
        store, conn = make_store()
        conn.responses.insert(0, ("websearch_to_tsquery", [("c9", "The OSI model", {"subject": "CN Notes"})]))
        hits = store.search_contains(["OSI", "osi"], limit=25, where={"subject": "CN Notes"})
        sql, params = [(e[1], e[2]) for e in conn.log if e[0] == "execute" and "websearch" in e[1]][-1]
        self.assertIn("tsv @@ websearch_to_tsquery('english', %s) AND subject = %s", sql)
        self.assertIn("ORDER BY ts_rank_cd(tsv, websearch_to_tsquery('english', %s)) DESC LIMIT %s", sql)
        self.assertEqual(params, ["osi", "CN Notes", "osi", 25])
        self.assertEqual(hits[0]["id"], "c9")
        self.assertIsNone(hits[0]["distance"])

    def test_search_terms_is_a_single_round_trip_for_the_whole_question(self):
        store, conn = make_store()
        conn.responses.insert(0, ("websearch_to_tsquery", [("c1", "TCP and UDP", {"subject": "CN Notes"})]))
        hits = store.search_terms(["TCP", "UDP", "tcp", "transport layer", "or"], limit=120, where={"subject": "CN Notes"})
        queries = [e for e in conn.log if e[0] == "execute" and "websearch" in e[1]]
        self.assertEqual(len(queries), 1)
        self.assertEqual(queries[0][2], ['tcp or udp or "transport layer"', "CN Notes", 'tcp or udp or "transport layer"', 120])
        self.assertEqual(hits[0]["id"], "c1")
        self.assertEqual(store.search_terms(["or", "   "]), [])

    def test_add_documents_batches_cleans_text_and_keeps_metadata(self):
        store, conn = make_store()
        docs = [SimpleNamespace(page_content=f"chunk {i}\x00", metadata={"subject": "CN Notes", "source": f"f{i}.pdf", "page": i}) for i in range(3)]
        embs = [[0.1, 0.2, 0.3]] * 3
        store.add_documents(docs, embs, batch_size=2)
        batches = [e for e in conn.log if e[0] == "executemany"]
        self.assertEqual([len(b[2]) for b in batches], [2, 1])
        first = batches[0][2][0]
        self.assertTrue(first[0].startswith("doc_"))
        self.assertEqual((first[1], first[2], first[4], first[5]), ("CN Notes", "f0.pdf", "chunk 0", "[0.1,0.2,0.3]"))
        self.assertIn('"content_length": 7', first[3])
        self.assertIn("ON CONFLICT (id) DO NOTHING", batches[0][1])
        self.assertEqual(conn.log.count(("begin",)), 2)
        with self.assertRaises(ValueError):
            store.add_documents(docs, embs[:2])

    def test_delete_and_indexed_sources(self):
        store, conn = make_store()
        conn.rowcount = 42
        self.assertEqual(store.delete_records(subject="CN Notes"), 42)
        self.assertEqual(store.delete_records(), 42)
        deletes = [e for e in conn.log if e[0] == "execute" and e[1].startswith("DELETE")]
        self.assertEqual(deletes[0][1:], ("DELETE FROM chunks WHERE subject = %s", ["CN Notes"]))
        self.assertEqual(deletes[1][1:], ("DELETE FROM chunks", []))
        conn.responses.insert(0, ("DISTINCT source", [("a.pdf",), ("b.pdf",), ("",)]))
        self.assertEqual(store.get_indexed_sources(), {"a.pdf", "b.pdf"})

    def test_cosine_similarity_conversion(self):
        store, _ = make_store()
        self.assertEqual(store.distance_space, "cosine")
        self.assertAlmostEqual(store.similarity_from_distance(0.3), 0.7)
        self.assertEqual(store.similarity_from_distance(1.7), 0.0)

    def test_retriever_asks_postgres_for_keyword_matches_only_once(self):
        store, conn = make_store()
        text = "The OSI model has seven layers: Physical, Data Link, Network, Transport, Session, Presentation and Application."
        conn.responses.insert(0, ("<=>", [("c1", text, {"subject": "CN Notes", "source": "a.pptx", "slide": 1}, 0.2)]))
        conn.responses.insert(0, ("websearch_to_tsquery", [("c1", text, {"subject": "CN Notes", "source": "a.pptx", "slide": 1})]))
        cfg = {"top_k": 5, "candidate_pool": 10, "dense": {"enabled": True}, "lexical": {"enabled": True, "per_term_limit": 10}}
        r.retrieve("Explain the OSI model layers and the transport layer", "CN Notes", store=store,
                   embed_fn=lambda t: [0.1, 0.2, 0.3], cfg=cfg)
        keyword = [e for e in conn.log if e[0] == "execute" and "websearch" in e[1]]
        dense = [e for e in conn.log if e[0] == "execute" and "<=>" in e[1]]
        self.assertEqual((len(keyword), len(dense)), (1, 1))

    def test_retriever_works_unchanged_on_top_of_the_postgres_store(self):
        store, conn = make_store()
        conn.responses.insert(0, ("<=>", [("c1", "The OSI model has seven layers: Physical, Data Link, Network, Transport, Session, Presentation and Application.",
                                            {"subject": "CN Notes", "source": "PDF_Data/CN Notes/unit2.pptx", "slide": 14}, 0.2)]))
        conn.responses.insert(0, ("websearch_to_tsquery", [("c1", "The OSI model has seven layers: Physical, Data Link, Network, Transport, Session, Presentation and Application.",
                                                            {"subject": "CN Notes", "source": "PDF_Data/CN Notes/unit2.pptx", "slide": 14})]))
        cfg = {"top_k": 5, "candidate_pool": 10, "dense": {"enabled": True}, "lexical": {"enabled": True, "per_term_limit": 10}}
        res = r.retrieve("Explain the OSI model", "CN Notes", store=store, embed_fn=lambda t: [0.1, 0.2, 0.3], cfg=cfg)
        self.assertTrue(res.dense_used and res.lexical_used)
        self.assertEqual(res.passages[0].file, "unit2.pptx")
        self.assertEqual(res.passages[0].location, "slide 14")
        self.assertAlmostEqual(res.passages[0].dense_sim, 0.8)
        ok, _ = r.assess_relevance(res)
        self.assertTrue(ok)


class SelectorTests(unittest.TestCase):
    def setUp(self):
        from src.vectordb import vector_store
        self.vs = vector_store
        self.vs._VECTOR_STORE_INSTANCE = None
        self.addCleanup(setattr, self.vs, "_VECTOR_STORE_INSTANCE", None)

    def test_database_url_selects_postgres(self):
        created = {}

        class Stub:
            def __init__(self, url, dimension=384, **kw):
                created.update(url=url, dimension=dimension)
                self.collection = object()
        with mock.patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@h/db"}), mock.patch.object(pg_store, "PgVectorStore", Stub):
            store = self.vs.get_vector_store()
        self.assertIsInstance(store, Stub)
        self.assertEqual(created, {"url": "postgresql://u:p@h/db", "dimension": 384})

    def test_failed_postgres_connection_is_not_cached(self):
        class Down:
            def __init__(self, *a, **k):
                self.collection = None
        with mock.patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@h/db"}), mock.patch.object(pg_store, "PgVectorStore", Down):
            self.assertIsNone(self.vs.get_vector_store())
        self.assertIsNone(self.vs._VECTOR_STORE_INSTANCE)

    def test_without_database_url_the_chroma_store_is_used(self):
        sentinel = object()
        with mock.patch.dict(os.environ, {"DATABASE_URL": ""}), mock.patch.object(self.vs, "VectorStoreManager", return_value=sentinel):
            self.assertIs(self.vs.get_vector_store(), sentinel)


if __name__ == "__main__":
    unittest.main()
