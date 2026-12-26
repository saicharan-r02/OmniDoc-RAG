"""A tappable real-life example of an answer: an everyday app plus the data behind it."""
import json
from typing import Any, Dict, List, Optional

from src.rag.visual import _text

OPS = ("add", "update", "remove", "find")

SYSTEM = (
    "Teach the study answer through an everyday app the student already uses. Pick the setting that fits THIS concept best "
    "(food delivery, bank, bus tickets, hospital queue, chat, maps, streaming, exam portal ...). Reply with JSON only:\n"
    '{"app":"name","icon":"emoji","story":"the real-life situation in one sentence","table":"what is tracked behind the screen",'
    '"columns":["2 to 4 names"],"rows":[["starting cells"]],'
    '"actions":[{"label":"what the student taps","icon":"emoji","op":"add|update|remove|find","row":["cells, for add and update"],'
    '"keys":["first-column values, for remove and find"],"code":"the real command, formula or rule from the subject",'
    '"explain":"what just happened and which idea it shows"}],'
    '"compare":{"without":"slow way","with":"better way","unit":"checks","slow":50000,"fast":8}}\n'
    "Give 3 to 6 actions that tell one story in order. The first cell of a row identifies it. "
    "Include compare only if the concept really saves work or time. Stay faithful to the answer."
)


def build_life_messages(question: str, answer: str, subject_title: str) -> List[Dict[str, str]]:
    user = f"Subject: {subject_title}\nQuestion: {question.strip()}\n\nAnswer:\n{answer[:3500]}"
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def parse_life(raw: str) -> Optional[Dict[str, Any]]:
    """Return a spec the browser can safely play, or None."""
    try:
        data = json.loads(raw[raw.index("{") : raw.rindex("}") + 1])
        columns = [_text(str(c), 24) for c in data["columns"]][:4]

        def cells(row: Any) -> Optional[List[str]]:
            return [_text(str(c), 40) for c in row] if isinstance(row, list) and len(row) == len(columns) else None

        actions = []
        for a in data["actions"][:6]:
            op, row = a.get("op"), cells(a.get("row"))
            keys = [_text(str(k), 40) for k in a.get("keys") or []]
            if op not in OPS or not _text(a.get("label"), 40) or not (row if op in ("add", "update") else keys):
                continue
            actions.append({"label": _text(a["label"], 40), "icon": _text(a.get("icon"), 4), "op": op, "row": row,
                            "keys": keys, "code": str(a.get("code") or "")[:240], "explain": _text(a.get("explain"), 220)})
        if len(columns) < 2 or len(actions) < 2:
            return None
        spec = {"type": "life", "app": _text(data.get("app"), 30) or "Demo app", "icon": _text(data.get("icon"), 4),
                "story": _text(data.get("story"), 200), "table": _text(data.get("table"), 40), "columns": columns,
                "rows": [r for r in map(cells, data.get("rows") or []) if r][:5], "actions": actions}
        c = data.get("compare")
        if isinstance(c, dict) and isinstance(c.get("slow"), int) and isinstance(c.get("fast"), int) and c["slow"] > c["fast"] > 0:
            spec["compare"] = {"without": _text(c.get("without"), 50), "with": _text(c.get("with"), 50),
                               "unit": _text(c.get("unit"), 20), "slow": c["slow"], "fast": c["fast"]}
        return spec
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
