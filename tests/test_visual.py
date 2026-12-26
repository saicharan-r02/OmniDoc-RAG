from src.rag import pipeline
from src.rag.visual import fallback_visual, parse_visual


def test_parse_accepts_fenced_json_and_rejects_bad_shapes():
    raw = '```json\n{"type":"flow","title":"T","nodes":[{"label":"**1NF** [S1]"},{"label":"2NF"}]}\n```'
    assert [n["label"] for n in parse_visual(raw)["nodes"]] == ["1NF", "2NF"]
    for bad in ("", "not json", '{"type":"pie","nodes":[]}', '{"type":"flow","nodes":3}', "}{"):
        assert parse_visual(bad) is None


def test_fallback_draws_numbered_steps():
    spec = fallback_visual("How does TCP connect?", "1. SYN: client asks.\n2. SYN-ACK: server agrees.\n3. ACK: client confirms.")
    assert spec["type"] == "flow" and [n["label"] for n in spec["nodes"]] == ["SYN", "SYN-ACK", "ACK"]


def test_pipeline_sends_a_diagram_even_when_the_model_reply_is_unusable(monkeypatch):
    class Found:
        passages, note, dense_used, lexical_used = ["p"], None, False, True
        top_similarity, context, search_query = None, "ctx", "q"

        def sources(self):
            return [{"id": "S1"}]

    monkeypatch.setattr(pipeline, "retrieve", lambda *a, **k: Found())
    monkeypatch.setattr(pipeline, "assess_relevance", lambda r: (True, None))
    monkeypatch.setattr(pipeline, "stream_chat", lambda *a, **k: iter([{"type": "token", "content": "1. Parse the query: the engine checks the syntax and the table names before anything else runs.\n2. Plan it: the optimiser compares ways to read the data and picks one.\n3. Run the plan and return the rows."}]))
    monkeypatch.setattr(pipeline, "complete_chat", lambda *a, **k: "sorry")
    events = list(pipeline.run_chat(question="Explain query execution", subject="DBMS", history=[]))
    kinds = [e["type"] for e in events]
    assert kinds.index("visual_pending") < kinds.index("visual") < kinds.index("done")
