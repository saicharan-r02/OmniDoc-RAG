import json

from src.rag.life import parse_life

GOOD = {"columns": ["Id", "Item"], "rows": [["1", "Tea"]], "actions": [
    {"label": "Order", "op": "add", "row": ["2", "Coffee"], "code": "SELECT * FROM t"},
    {"label": "Cancel", "op": "remove", "keys": ["1"]}]}


def test_keeps_code_and_rejects_unplayable_specs():
    assert parse_life("```json\n" + json.dumps(GOOD) + "\n```")["actions"][0]["code"] == "SELECT * FROM t"
    for bad in ("", "sorry", "{}", json.dumps({**GOOD, "actions": GOOD["actions"][:1]}), json.dumps({**GOOD, "columns": 3})):
        assert parse_life(bad) is None
