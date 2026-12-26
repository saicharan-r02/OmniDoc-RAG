"""Picks and validates one of five animated scenes for an answer."""
import json

from src.rag.life import build_life_messages
from src.rag.visual import _text

SYSTEM = (
    "Show the study answer as one real-life scene. Reply with JSON only, always with type, title and story (one sentence).\n"
    'journey (things moving between places): places[{name,icon}], steps[{from,to (place numbers from 0),label,say,lost}]\n'
    'queue (scheduling, who is served when): counter, policy "fcfs"|"sjf"|"rr", quantum, people[{name,icon,need}]\n'
    'shelf (sorting or binary search): task "sort"|"find", target, values[4 to 8 whole numbers]\n'
    'graph (how a quantity changes): shape "valley"|"line"|"square"|"sqrt"|"log"|"exp"|"s"|"inverse", xLabel, yLabel, steps[{x (0 to 1),say}]\n'
    'chat (two sides interacting): cast[two of {name,icon}], steps[{who (0 or 1),text,say}]\n'
    'If none fits truthfully reply {"type":"none"}. icon is one emoji, say is one plain sentence naming the concept.'
)


def build_scene_messages(question, answer, subject_title):
    return [{"role": "system", "content": SYSTEM}, build_life_messages(question, answer, subject_title)[1]]


def _int(value, low, high):
    return min(high, max(low, int(value)))


def parse_scene(raw):
    try:
        d = json.loads(raw[raw.index("{") : raw.rindex("}") + 1])
        kind = d["type"]
        out = {"type": kind, "scene": True, "title": _text(d.get("title"), 60), "story": _text(d.get("story"), 200)}

        def who(p, **more):
            return {"name": _text(p["name"], 20), "icon": _text(p.get("icon"), 4), **more}

        def steps(make):
            return [{**make(s), "say": _text(s.get("say"), 200)} for s in d["steps"][:8]]

        key = "steps"
        if kind == "journey":
            out["places"] = [who(p) for p in d["places"][:5]]
            last = len(out["places"]) - 1
            if last < 1:
                return None
            out["steps"] = steps(lambda s: {"from": _int(s["from"], 0, last), "to": _int(s["to"], 0, last),
                                            "label": _text(s.get("label"), 24), "lost": bool(s.get("lost"))})
        elif kind == "queue":
            key = "people"
            out["people"] = [who(p, need=_int(p["need"], 1, 12)) for p in d["people"][:6]]
            out.update(counter=_text(d.get("counter"), 24), quantum=_int(d.get("quantum") or 2, 1, 6),
                       policy=d["policy"] if d.get("policy") in ("fcfs", "sjf", "rr") else "fcfs")
            if len({p["name"] for p in out["people"]}) != len(out["people"]):
                return None
        elif kind == "shelf":
            key = "values"
            out["values"] = [_int(v, 1, 99) for v in d["values"][:8]]
            out.update(task="find" if d.get("task") == "find" else "sort", target=_int(d.get("target") or 0, 0, 99))
        elif kind == "graph" and d["shape"] in ("valley", "line", "square", "sqrt", "log", "exp", "s", "inverse"):
            out.update(shape=d["shape"], xLabel=_text(d.get("xLabel"), 30), yLabel=_text(d.get("yLabel"), 30))
            out["steps"] = steps(lambda s: {"x": min(1.0, max(0.0, float(s["x"])))})
        elif kind == "chat" and len(d["cast"]) >= 2:
            out["cast"] = [who(p) for p in d["cast"][:2]]
            out["steps"] = steps(lambda s: {"who": _int(s["who"], 0, 1), "text": _text(s["text"], 120)})
        else:
            return None
        return out if len(out[key]) >= 2 else None
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
