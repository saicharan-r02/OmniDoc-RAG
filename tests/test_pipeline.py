"""Pipeline tests with retrieval and the LLM stubbed out."""
import json
import unittest
from unittest import mock

from src.rag import pipeline as pl
from src.retrieval.retriever import Passage, RetrievalResult


def fake_result(subject="CN Notes", sim=0.6, query="what is tcp"):
    p = Passage(id="c1", text="TCP is a reliable connection-oriented transport protocol used on the internet.",
                path="PDF_Data/CN Notes/unit2.pptx", subject=subject, page=22, unit="slide", dense_sim=sim, score=1.0)
    return RetrievalResult(query=query, search_query=query, subject=subject, passages=[p],
                           context="[S1] unit2.pptx, slide 22 (CN Notes)\n" + p.text,
                           dense_used=True, lexical_used=True, top_similarity=sim)


def llm_events(*texts):
    def gen(messages, engine=None, api_key=None):
        yield {"type": "model", "model": "m/x", "label": "X"}
        for t in texts:
            yield {"type": "token", "content": t}
        yield {"type": "finish", "model": "m/x", "finish_reason": "stop", "ms": 5}
    return gen


class PipelineTests(unittest.TestCase):
    def collect(self, question="What is TCP?", **kw):
        return list(pl.run_chat(question, kw.pop("subject", "CN Notes"), **kw))

    def test_happy_path_event_order(self):
        with mock.patch.object(pl, "retrieve", return_value=fake_result()), \
             mock.patch.object(pl, "stream_chat", llm_events("TCP is ", "reliable [S1].")), \
             mock.patch.object(pl, "complete_chat", return_value='["How does the TCP handshake work?", "TCP vs UDP?", "What is flow control?"]'):
            events = self.collect()
        kinds = [e["type"] for e in events]
        self.assertEqual(kinds[0], "status")
        self.assertLess(kinds.index("sources"), kinds.index("token"))
        self.assertEqual(kinds[-2:], ["followups", "done"])
        self.assertTrue({"meta", "model", "shift", "thinking", "finish"}.isdisjoint(kinds))
        self.assertEqual(events[-1]["answered"], True)
        sources = next(e for e in events if e["type"] == "sources")["items"]
        self.assertEqual((sources[0]["id"], sources[0]["file"], sources[0]["location"]), ("S1", "unit2.pptx", "slide 22"))

    def test_out_of_scope_never_calls_the_llm(self):
        res = fake_result(sim=0.05, query="explain data analysis")
        with mock.patch.object(pl, "retrieve", return_value=res), \
             mock.patch.object(pl, "stream_chat", side_effect=AssertionError("LLM must not be called")):
            events = self.collect("explain data analysis", subject="Java")
        self.assertEqual(events[-1]["reason"], "out_of_scope")
        self.assertTrue(any(e["type"] == "token" and "couldn't find" in e["content"] for e in events))

    def test_llm_error_ends_with_error_event_and_unanswered_done(self):
        def failing(messages, engine=None, api_key=None):
            yield {"type": "error", "code": "no_key", "message": "No NVIDIA API key is configured."}
        with mock.patch.object(pl, "retrieve", return_value=fake_result()), mock.patch.object(pl, "stream_chat", failing):
            events = self.collect()
        self.assertEqual([e["type"] for e in events[-2:]], ["error", "done"])
        self.assertFalse(events[-1]["answered"])
        self.assertEqual(events[-2]["code"], "unavailable")

    def test_students_never_see_models_keys_or_reasoning(self):
        def noisy(messages, engine=None, api_key=None):
            yield {"type": "model", "model": "nvidia/nemotron-3-ultra-550b-a55b", "label": "Nemotron 3 Ultra"}
            yield {"type": "thinking", "content": "internal reasoning about the notes"}
            yield {"type": "token", "content": "Part one. "}
            yield {"type": "shift", "from": "nvidia/nemotron-3-ultra-550b-a55b", "to": "nvidia/nemotron-3.5-bolt-e4b", "reason": "rate_limit"}
            yield {"type": "reset"}
            yield {"type": "token", "content": "Final answer [S1]."}
            yield {"type": "finish", "model": "nvidia/nemotron-3.5-bolt-e4b", "finish_reason": "stop", "ms": 3}
        with mock.patch.object(pl, "retrieve", return_value=fake_result()), mock.patch.object(pl, "stream_chat", noisy), \
             mock.patch.object(pl, "complete_chat", return_value="[]"):
            events = self.collect()
        blob = json.dumps(events).lower()
        for secret in ("nemotron", "nvidia", "api key", "internal reasoning", "rate_limit", "36412", "chunk"):
            self.assertNotIn(secret, blob)
        self.assertEqual({e["type"] for e in events}, {"status", "sources", "token", "reset", "done"})

    def test_error_messages_are_friendly_for_every_internal_code(self):
        for internal, public in (("rate_limit", "busy"), ("auth", "unavailable"), ("quota", "unavailable"),
                                 ("model_unavailable", "unavailable"), ("timeout", "failed"), ("anything_else", "failed")):
            event = pl.public_error(internal)
            self.assertEqual(event["code"], public)
            self.assertNotRegex(event["message"].lower(), r"nvidia|key|model|http|429|401")

    def test_retrieval_exception_becomes_friendly_error(self):
        with mock.patch.object(pl, "retrieve", side_effect=RuntimeError("chroma exploded: /secret/path")):
            events = self.collect()
        err = next(e for e in events if e["type"] == "error")
        self.assertNotIn("secret", err["message"])
        self.assertEqual(events[-1]["reason"], "retrieval_failed")

    def test_follow_up_is_rewritten_for_search_only(self):
        history = [{"role": "user", "content": "Explain the OSI model"}, {"role": "assistant", "content": "It has 7 layers..."}]
        seen = {}
        def fake_retrieve(query, subject, **kw):
            seen["query"] = query
            return fake_result(query=query)
        def fake_complete(messages, api_key=None, max_tokens=300, **kw):
            return "OSI model transport layer functions" if "Follow-up message" in messages[-1]["content"] else "[]"
        with mock.patch.object(pl, "retrieve", fake_retrieve), mock.patch.object(pl, "stream_chat", llm_events("ok")), \
             mock.patch.object(pl, "complete_chat", fake_complete):
            self.collect("explain the fourth one", history=history)
        self.assertEqual(seen["query"], "OSI model transport layer functions")

    def test_standalone_question_is_not_rewritten(self):
        called = []
        with mock.patch.object(pl, "retrieve", return_value=fake_result()), mock.patch.object(pl, "stream_chat", llm_events("ok")), \
             mock.patch.object(pl, "complete_chat", side_effect=lambda *a, **k: called.append(1) or "[]"):
            self.collect("Explain the complete three-way handshake used by TCP connections in detail", history=[])
        # only the follow-up suggestion call, never a rewrite
        self.assertEqual(len(called), 1)

    def test_database_outage_is_reported_as_unavailable_not_as_missing_notes(self):
        outage = RetrievalResult(query="what is tcp", search_query="what is tcp", subject="CN Notes", note="vector_store_unavailable")
        with mock.patch.object(pl, "retrieve", return_value=outage), \
             mock.patch.object(pl, "stream_chat", side_effect=AssertionError("LLM must not be called")):
            events = self.collect()
        self.assertEqual(events[-2]["code"], "unavailable")
        self.assertEqual(events[-1]["reason"], "unavailable")
        self.assertFalse(any("couldn't find" in e.get("content", "") for e in events))

    def test_small_talk_skips_retrieval(self):
        with mock.patch.object(pl, "retrieve", side_effect=AssertionError("no retrieval for greetings")):
            events = self.collect("hi")
        self.assertEqual(events[-1]["reason"], "small_talk")

    def test_reset_event_drops_partial_text_for_followups(self):
        def gen(messages, engine=None, api_key=None):
            yield {"type": "token", "content": "partial"}
            yield {"type": "reset"}
            yield {"type": "token", "content": "final answer"}
        captured = {}
        def fake_complete(messages, **kw):
            captured["answer"] = messages[-1]["content"]
            return "[]"
        with mock.patch.object(pl, "retrieve", return_value=fake_result()), mock.patch.object(pl, "stream_chat", gen), \
             mock.patch.object(pl, "complete_chat", fake_complete):
            self.collect()
        self.assertIn("final answer", captured["answer"])
        self.assertNotIn("partial", captured["answer"])

    def test_parse_followups(self):
        self.assertEqual(pl.parse_followups('Sure: ["What is flow control?", "TCP vs UDP?", "What is a SYN flood?"]', "x"),
                         ["What is flow control?", "TCP vs UDP?", "What is a SYN flood?"])
        self.assertEqual(pl.parse_followups("1. What is congestion control?\n2. Explain slow start algorithm\n", "x"),
                         ["What is congestion control?", "Explain slow start algorithm"])
        self.assertEqual(pl.parse_followups('["what is tcp?", "Explain sliding window protocol"]', "What is TCP?"),
                         ["Explain sliding window protocol"])
        self.assertEqual(pl.parse_followups("", "x"), [])


if __name__ == "__main__":
    unittest.main()
