"""Turns a finished answer into a small, validated diagram spec."""
import json
import re
from typing import Any, Dict, List, Optional

TYPES = ("flow", "cycle", "tree", "compare", "map")

SYSTEM = (
    "Turn the study answer into ONE diagram that explains it. Reply with JSON only:\n"
    '{"type":"flow|cycle|tree|compare|map","title":"...","nodes":[{"label":"...","detail":"...","items":["..."]}]}\n'
    "flow = ordered steps or an algorithm; cycle = a repeating process; tree = types or a classification; "
    "compare = differences between 2 to 4 things (items = their points); map = one concept and its parts.\n"
    "Use 2 to 7 nodes, labels of at most 5 words, and one plain sentence as each detail. "
    "Use only facts stated in the answer. No citation markers."
)


def build_visual_messages(question: str, answer: str, subject_title: str) -> List[Dict[str, str]]:
    user = f"Subject: {subject_title}\nQuestion: {question.strip()}\n\nAnswer:\n{answer[:3500]}"
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def _text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    value = " ".join(re.sub(r"\[S\d+\]|[*`#]", "", value).split())
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def clean(spec: Any) -> Optional[Dict[str, Any]]:
    """Accept only the shape the browser knows how to draw."""
    if not isinstance(spec, dict) or spec.get("type") not in TYPES or not isinstance(spec.get("nodes"), list):
        return None
    nodes = []
    for node in spec["nodes"]:
        if not isinstance(node, dict) or not _text(node.get("label"), 48):
            continue
        items = node.get("items") if isinstance(node.get("items"), list) else []
        nodes.append({"label": _text(node["label"], 48), "detail": _text(node.get("detail"), 220),
                      "items": [t for t in (_text(i, 90) for i in items) if t][:5]})
    if len(nodes) < 2:
        return None
    return {"type": spec["type"], "title": _text(spec.get("title"), 80) or "How it fits together", "nodes": nodes[:7]}


def parse_visual(raw: str) -> Optional[Dict[str, Any]]:
    start, end = (raw or "").find("{"), (raw or "").rfind("}")
    if start < 0 or end < start:
        return None
    try:
        return clean(json.loads(raw[start : end + 1]))
    except ValueError:
        return None


NOT_COVERED = re.compile(r"(do|does) not (cover|define|mention|include)|not covered|couldn't find", re.I)


def fallback_visual(question: str, answer: str) -> Optional[Dict[str, Any]]:
    """No model needed: draw the answer's own steps, bullets, table rows or sentences."""
    lines = [line.strip() for line in answer.splitlines() if line.strip()]
    kind, parts = "flow", [m.group(1) for line in lines if (m := re.match(r"\d+[.)]\s+(.+)", line))]
    if len(parts) < 2:
        kind, parts = "map", [m.group(1) for line in lines if (m := re.match(r"(?:[-*•]|#{2,4})\s+(.+)", line))]
    if len(parts) < 2:
        rows = [[c.strip() for c in line.strip("|").split("|")] for line in lines if line.startswith("|")]
        parts = [f"{row[0]}: {', '.join(row[1:])}" for row in rows[2:]]
    nodes = []
    for part in parts:
        head = re.split(r":| - | — | \(|\. ", _text(part, 220), maxsplit=1)[0]
        if len(head.split()) <= 6:
            nodes.append({"label": head, "detail": part})
    return clean({"type": kind, "title": question.strip().rstrip("?. "), "nodes": nodes})
