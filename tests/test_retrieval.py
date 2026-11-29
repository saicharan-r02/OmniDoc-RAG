"""Retrieval tests with an in-memory stand-in for ChromaDB (no model download needed)."""
import math
import unittest

from src.retrieval import retriever as r
from src.vectordb.vector_store import VectorStoreManager

TOPICS = ["osi", "layer", "tcp", "udp", "java", "class", "sql", "normalization", "data", "cache"]


def embed(text: str):
    """Toy bag-of-topics embedding, L2-normalised like all-MiniLM-L6-v2."""
    low = text.lower()
    vec = [float(low.count(t)) for t in TOPICS] + [0.3]  # constant bias keeps every vector non-zero, like real embeddings
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec]


class FakeCollection:
    metadata = {"description": "test"}  # no hnsw:space -> Chroma default (squared L2)

    def __init__(self, rows):
        self.rows = rows

    def count(self):
        return len(self.rows)


class FakeStore:
    """Implements the subset of VectorStoreManager that retrieve() relies on."""

    def __init__(self, rows):
        self.rows = rows
        self.collection = FakeCollection(rows)

    def _match_where(self, row, where):
        if not where:
            return True
        cond = where["subject"]
        subject = row["metadata"].get("subject")
        return subject in cond["$in"] if isinstance(cond, dict) else subject == cond

    def query_dense(self, vector, n_results=20, where=None):
        hits = []
        for row in self.rows:
            if not self._match_where(row, where):
                continue
            v = embed(row["text"])
            dist = sum((a - b) ** 2 for a, b in zip(vector, v))  # squared L2
            hits.append({**row, "distance": dist})
        return sorted(hits, key=lambda h: h["distance"])[:n_results]

    def search_contains(self, variants, limit=40, where=None):
        out = []
        for row in self.rows:
            if self._match_where(row, where) and any(v in row["text"] for v in variants):
                out.append({**row, "distance": None})
        return out[:limit]

    similarity_from_distance = VectorStoreManager.similarity_from_distance
    distance_space = VectorStoreManager.distance_space


def row(i, text, subject="CN Notes", source="PDF_Data/CN Notes/unit2.pptx", **meta):
    return {"id": f"c{i}", "text": text, "metadata": {"subject": subject, "source": source, **meta}}


CORPUS = [
    row(1, "The OSI model has seven layers: Physical, Data Link, Network, Transport, Session, Presentation and Application. "
           "Each layer provides services to the layer above it in the OSI reference architecture.", slide=14),
    row(2, "TCP is a connection-oriented transport layer protocol that provides reliable delivery using acknowledgements. "
           "UDP is connectionless and does not guarantee delivery of datagrams.", slide=22),
    row(3, "A cache stores recently used data close to the processor to reduce average memory access time significantly.",
        subject="COA", source="PDF_Data/COA/unit5.pdf", page=3),
    row(4, "Java classes define the blueprint for objects. A class contains fields and methods and supports inheritance.",
        subject="Java", source="PDF_Data/Java/unit1.pdf", page=7),
    row(5, "Normalization in SQL databases removes redundancy using first, second and third normal forms and BCNF.",
        subject="DBMS", source="PDF_Data/DBMS/unit3.pdf", page=12),
    row(6, "The OSI model has seven layers: Physical, Data Link, Network, Transport, Session, Presentation and Application. "
           "Each layer provides services to the layer above it in the OSI reference architecture.", slide=15),  # duplicate
]
CFG = {"top_k": 5, "candidate_pool": 20, "keyword_min_length": 4,
       "dense": {"enabled": True, "weight": 1.0}, "lexical": {"enabled": True, "weight": 1.0, "per_term_limit": 20}}


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore(CORPUS)

    def run_retrieve(self, query, subject="CN Notes", embed_fn=embed, cfg=CFG):
        return r.retrieve(query, subject, store=self.store, embed_fn=embed_fn, cfg=cfg)

    def test_best_passage_first_with_citation_metadata(self):
        res = self.run_retrieve("Explain the OSI model layers")
        self.assertTrue(res.dense_used and res.lexical_used)
        self.assertIn("seven layers", res.passages[0].text)
        self.assertEqual(res.passages[0].file, "unit2.pptx")
        self.assertEqual(res.passages[0].location, "slide 14")
        self.assertTrue(res.context.startswith("[S1] unit2.pptx, slide 14 (CN Notes)"))
        self.assertEqual(res.sources()[0]["id"], "S1")

    def test_near_duplicate_passages_are_removed(self):
        res = self.run_retrieve("OSI model layers")
        texts = [p.text for p in res.passages]
        self.assertEqual(sum("seven layers" in t for t in texts), 1)

    def test_subject_filter_excludes_other_subjects(self):
        res = self.run_retrieve("cache memory", subject="CN Notes")
        self.assertTrue(all(p.subject.startswith("CN") for p in res.passages))

    def test_all_subjects_searches_everything(self):
        res = self.run_retrieve("cache memory access time", subject="All Subjects")
        self.assertEqual(res.passages[0].subject, "COA")
        self.assertEqual(res.passages[0].location, "p. 3")

    def test_acronym_is_found_regardless_of_typed_case(self):
        for q in ("what is osi", "what is OSI"):
            res = self.run_retrieve(q, embed_fn=lambda t: (_ for _ in ()).throw(RuntimeError("no embedder")))
            self.assertFalse(res.dense_used)
            self.assertTrue(res.lexical_used)
            self.assertIn("OSI", res.passages[0].text, q)

    def test_falls_back_to_lexical_when_embedder_fails(self):
        def broken(_):
            raise RuntimeError("torch missing")
        res = self.run_retrieve("TCP versus UDP", embed_fn=broken)
        self.assertFalse(res.dense_used)
        self.assertIn("TCP", res.passages[0].text)

    def test_case_variants_for_acronyms_avoid_substring_noise(self):
        self.assertEqual(r._case_variants("osi"), ["OSI", "osi"])
        self.assertNotIn("osi", [v for v in r._case_variants("OSI") if v != "OSI"])
        self.assertIn("Transport", r._case_variants("transport"))

    def test_bm25_prefers_rare_terms_and_phrases(self):
        docs = ["tcp tcp handshake", "the model of layers", "layers model osi osi"]
        weights = {"osi": 1.0, "layers": 1.0}
        scored = r._bm25_scores([d.split() for d in docs], weights, ["osi model"], docs)
        self.assertGreater(scored[2][0], scored[1][0])
        self.assertGreater(scored[2][1], scored[0][1])

    def test_garbled_ocr_chunks_are_ignored(self):
        junk = row(9, "$$#@!!%^& 12 3 ##@@ !!", slide=2)
        store = FakeStore(CORPUS + [junk])
        res = r.retrieve("OSI model", "CN Notes", store=store, embed_fn=embed, cfg=CFG)
        self.assertNotIn("c9", [p.id for p in res.passages])

    def test_missing_vector_store_returns_empty_result(self):
        class Empty:
            collection = None
        res = r.retrieve("anything", "CN Notes", store=Empty(), embed_fn=embed, cfg=CFG)
        self.assertEqual(res.passages, [])
        self.assertEqual(res.note, "vector_store_unavailable")


class RelevanceGateTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore(CORPUS)

    def gate(self, query, subject):
        res = r.retrieve(query, subject, store=self.store, embed_fn=embed, cfg=CFG)
        return res, r.assess_relevance(res)

    def test_on_topic_question_passes(self):
        res, (ok, msg) = self.gate("Explain the OSI model", "CN Notes")
        self.assertTrue(ok)
        self.assertIsNone(msg)

    def test_off_topic_question_is_redirected_with_subject_name(self):
        _, (ok, msg) = self.gate("Explain about Data Analysis", "Java")
        self.assertFalse(ok)
        self.assertIn("Java Programming", msg)

    def test_unrelated_question_has_no_evidence(self):
        _, (ok, msg) = self.gate("quantum chromodynamics gluon confinement", "CN Notes")
        self.assertFalse(ok)

    def test_all_subjects_passes_when_something_was_found(self):
        _, (ok, _) = self.gate("SQL normalization forms", "All Subjects")
        self.assertTrue(ok)


class SimilarityConversionTests(unittest.TestCase):
    def make(self, metadata):
        mgr = object.__new__(VectorStoreManager)
        mgr.collection = FakeCollection([])
        mgr.collection.metadata = metadata
        return mgr

    def test_default_space_is_l2_and_converts_squared_distance(self):
        mgr = self.make({"description": "x"})
        self.assertEqual(mgr.distance_space, "l2")
        self.assertAlmostEqual(mgr.similarity_from_distance(0.0), 1.0)
        self.assertAlmostEqual(mgr.similarity_from_distance(1.0), 0.5)
        self.assertAlmostEqual(mgr.similarity_from_distance(2.0), 0.0)

    def test_cosine_space(self):
        mgr = self.make({"hnsw:space": "cosine"})
        self.assertEqual(mgr.distance_space, "cosine")
        self.assertAlmostEqual(mgr.similarity_from_distance(0.3), 0.7)


if __name__ == "__main__":
    unittest.main()
