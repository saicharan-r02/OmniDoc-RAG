"""Tests for the NVIDIA NIM client against a local mock server (no network, no API key needed)."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from src.llm import llm_client as llm

BEHAVIOR = {}          # model id -> callable(handler) that writes the response
SEEN = []              # (model, auth header) for every request received


def sse(handler, chunks, done=True):
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.end_headers()
    for c in chunks:
        handler.wfile.write(f"data: {json.dumps(c)}\n\n".encode())
        handler.wfile.flush()
    if done:
        handler.wfile.write(b"data: [DONE]\n\n")
        handler.wfile.flush()


def delta(content=None, reasoning=None, finish=None):
    d = {}
    if content is not None:
        d["content"] = content
    if reasoning is not None:
        d["reasoning_content"] = reasoning
    return {"choices": [{"delta": d, "finish_reason": finish}]}


def error(handler, status, body=None, headers=None):
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        handler.send_header(k, v)
    handler.end_headers()
    handler.wfile.write(json.dumps(body or {"error": {"message": f"status {status}"}}).encode())


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        SEEN.append(("GET " + self.path, self.headers.get("Authorization")))
        if self.headers.get("Authorization") != "Bearer nvapi-good":
            return error(self, 401)
        body = {"data": [{"id": "m/ultra"}, {"id": "m/bolt"}]}
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append((payload["model"], self.headers.get("Authorization")))
        BEHAVIOR[payload["model"]](self, payload)


TEST_CFG = {
    "base_url": None,
    "temperature": 0.2, "max_tokens": 256,
    "connect_timeout_seconds": 2, "read_timeout_seconds": 5,
    "max_retries": 1, "retry_base_seconds": 0.01, "retry_max_seconds": 0.02,
    "circuit_cooldown_seconds": 30, "default_engine": "auto",
    "models": [
        {"id": "m/ultra", "label": "Ultra"},
        {"id": "m/lightning", "label": "Lightning"},
        {"id": "m/bolt", "label": "Bolt"},
    ],
    "engines": {
        "auto": {"label": "Auto", "models": ["m/ultra", "m/lightning", "m/bolt"]},
        "fast": {"label": "Fast", "models": ["m/bolt"]},
    },
    "utility_models": ["m/bolt"],
}


class ClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        TEST_CFG["base_url"] = f"http://127.0.0.1:{cls.server.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        BEHAVIOR.clear()
        SEEN.clear()
        llm.reset_cooldowns()
        p1 = mock.patch.object(llm, "_llm_cfg", lambda: TEST_CFG)
        p2 = mock.patch.object(llm, "load_app_config", lambda *a, **k: {"features": {"stream_reasoning": True}})
        p3 = mock.patch.object(llm, "get_nvidia_api_key", lambda: "")
        for p in (p1, p2, p3):
            p.start()
            self.addCleanup(p.stop)

    def run_stream(self, engine="auto", key="nvapi-good"):
        return list(llm.stream_chat([{"role": "user", "content": "hi"}], engine=engine, api_key=key))

    def text(self, events):
        return "".join(e["content"] for e in events if e["type"] == "token")

    def test_streams_tokens_and_separates_reasoning(self):
        BEHAVIOR["m/ultra"] = lambda h, p: sse(h, [
            delta(reasoning="Let me think. "), delta(content="Hello"), delta(content=" world", finish="stop")])
        events = self.run_stream()
        self.assertEqual(self.text(events), "Hello world")
        self.assertEqual([e["content"] for e in events if e["type"] == "thinking"], ["Let me think. "])
        self.assertEqual(events[0], {"type": "model", "model": "m/ultra", "label": "Ultra"})
        self.assertEqual(events[-1]["type"], "finish")
        self.assertEqual(SEEN[0][1], "Bearer nvapi-good")

    def test_inline_think_tags_split_across_chunks(self):
        BEHAVIOR["m/ultra"] = lambda h, p: sse(h, [
            delta(content="<thi"), delta(content="nk>plan it</th"), delta(content="ink>Answer: 42")])
        events = self.run_stream()
        self.assertEqual(self.text(events), "Answer: 42")
        self.assertEqual("".join(e["content"] for e in events if e["type"] == "thinking"), "plan it")

    def test_rate_limit_cascades_to_next_model(self):
        BEHAVIOR["m/ultra"] = lambda h, p: error(h, 429, headers={"Retry-After": "0"})
        BEHAVIOR["m/lightning"] = lambda h, p: sse(h, [delta(content="from lightning")])
        events = self.run_stream()
        self.assertEqual(self.text(events), "from lightning")
        shift = [e for e in events if e["type"] == "shift"][0]
        self.assertEqual((shift["from"], shift["to"], shift["reason"]), ("m/ultra", "m/lightning", "rate_limit"))

    def test_server_error_is_retried_then_cascades(self):
        BEHAVIOR["m/ultra"] = lambda h, p: error(h, 503)
        BEHAVIOR["m/lightning"] = lambda h, p: sse(h, [delta(content="ok")])
        events = self.run_stream()
        self.assertEqual(self.text(events), "ok")
        ultra_calls = [s for s in SEEN if s[0] == "m/ultra"]
        self.assertEqual(len(ultra_calls), 2)  # first attempt + 1 configured retry

    def test_model_not_found_cascades(self):
        BEHAVIOR["m/ultra"] = lambda h, p: error(h, 404, {"error": {"message": "model_not_found"}})
        BEHAVIOR["m/lightning"] = lambda h, p: sse(h, [delta(content="fine")])
        self.assertEqual(self.text(self.run_stream()), "fine")

    def test_auth_error_stops_without_cascade(self):
        BEHAVIOR["m/ultra"] = lambda h, p: error(h, 401)
        BEHAVIOR["m/lightning"] = lambda h, p: self.fail("must not cascade on auth errors")
        events = self.run_stream()
        self.assertEqual(events[-1]["type"], "error")
        self.assertEqual(events[-1]["code"], "auth")
        self.assertEqual([s[0] for s in SEEN], ["m/ultra"])

    def test_mid_stream_failure_resets_and_switches_model(self):
        def broken(h, p):
            sse(h, [delta(content="partial ")], done=False)
            h.wfile.write(b'data: {"error": {"message": "boom"}}\n\n')
            h.wfile.flush()
        BEHAVIOR["m/ultra"] = broken
        BEHAVIOR["m/lightning"] = lambda h, p: sse(h, [delta(content="complete answer")])
        events = self.run_stream()
        types = [e["type"] for e in events]
        self.assertIn("reset", types)
        self.assertLess(types.index("reset"), len(types) - 1)
        after_reset = events[types.index("reset"):]
        self.assertEqual(self.text(after_reset), "complete answer")

    def test_all_models_rate_limited_reports_clear_error(self):
        for m in ("m/ultra", "m/lightning", "m/bolt"):
            BEHAVIOR[m] = lambda h, p: error(h, 429)
        events = self.run_stream()
        self.assertEqual(events[-1]["type"], "error")
        self.assertEqual(events[-1]["code"], "rate_limit")
        self.assertIn("rate limited", events[-1]["message"])

    def test_cooldown_skips_a_recently_failed_model(self):
        BEHAVIOR["m/ultra"] = lambda h, p: error(h, 429)
        BEHAVIOR["m/lightning"] = lambda h, p: sse(h, [delta(content="x")])
        self.run_stream()
        SEEN.clear()
        self.run_stream()
        self.assertEqual([s[0] for s in SEEN], ["m/lightning"])

    def test_missing_key_gives_actionable_error(self):
        events = self.run_stream(key="")
        self.assertEqual(events, [{"type": "error", "code": "no_key", "message": events[0]["message"]}])
        self.assertIn("NVIDIA_API_KEY", events[0]["message"])
        self.assertEqual(SEEN, [])

    def test_explicit_model_id_is_tried_first(self):
        BEHAVIOR["m/bolt"] = lambda h, p: sse(h, [delta(content="bolt")])
        events = self.run_stream(engine="m/bolt")
        self.assertEqual(self.text(events), "bolt")
        self.assertEqual(SEEN[0][0], "m/bolt")

    def test_complete_chat_strips_think_and_returns_text(self):
        def ok(h, p):
            body = {"choices": [{"message": {"content": "<think>hmm</think>rewritten query"}}]}
            h.send_response(200)
            h.send_header("Content-Type", "application/json")
            h.end_headers()
            h.wfile.write(json.dumps(body).encode())
        BEHAVIOR["m/bolt"] = ok
        self.assertEqual(llm.complete_chat([{"role": "user", "content": "x"}], api_key="nvapi-good"), "rewritten query")

    def test_complete_chat_returns_empty_string_on_failure(self):
        BEHAVIOR["m/bolt"] = lambda h, p: error(h, 500)
        self.assertEqual(llm.complete_chat([{"role": "user", "content": "x"}], api_key="nvapi-good"), "")

    def test_verify_key(self):
        ok = llm.verify_key("nvapi-good")
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["models_found"], ["m/ultra", "m/bolt"])
        self.assertEqual(ok["models_missing"], ["m/lightning"])
        bad = llm.verify_key("nvapi-bad")
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["code"], "auth")

    def test_resolve_models_accepts_keys_labels_and_unknown(self):
        self.assertEqual(llm.resolve_models("fast"), ["m/bolt"])
        self.assertEqual(llm.resolve_models("Fast"), ["m/bolt"])
        self.assertEqual(llm.resolve_models("Auto Cascading Pool"), ["m/ultra", "m/lightning", "m/bolt"])
        self.assertEqual(llm.resolve_models("m/bolt")[0], "m/bolt")


class ThinkSplitterTests(unittest.TestCase):
    def test_partial_tag_at_end_is_held_back_until_resolved(self):
        s = llm.ThinkSplitter()
        self.assertEqual(s.feed("abc<"), [("token", "abc")])
        self.assertEqual(s.feed("b>not a tag"), [("token", "<b>not a tag")])

    def test_flush_returns_remaining_text(self):
        s = llm.ThinkSplitter()
        s.feed("tail<thi")
        self.assertEqual(s.flush(), [("token", "<thi")])


if __name__ == "__main__":
    unittest.main()
