"""
NVIDIA NIM client (OpenAI-compatible chat completions) for OmniDoc-RAG.

Features
- True token streaming over SSE (no buffering of the whole answer).
- Engine profiles from config.yaml (auto / deep / balanced / fast / code), each an
  ordered model chain. If a model is rate limited, missing, times out or returns a
  5xx, the next model is tried automatically.
- Per-model circuit breaker so a failing model is skipped for a short cooldown.
- Reasoning ("thinking") text is separated from the final answer, whether the model
  sends it as `reasoning_content` / `reasoning` or inline `<think>...</think>` tags.
- The API key is always passed per request. It is never written to os.environ.
- Optional offline fallback through a local Ollama server (OpenAI-compatible API).

Events yielded by stream_chat():
    {"type": "model",    "model": id, "label": str}
    {"type": "shift",    "from": id, "to": id, "reason": str}
    {"type": "reset"}                                   # discard text streamed so far
    {"type": "thinking", "content": str}
    {"type": "token",    "content": str}
    {"type": "finish",   "model": id, "finish_reason": str, "ms": int}
    {"type": "error",    "code": str, "message": str}   # terminal
"""
import hashlib
import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Generator, List, Optional, Tuple

import requests

from src.utils.helpers import get_nvidia_api_key, load_app_config

log = logging.getLogger("omnidoc.llm")

_COOLDOWNS: Dict[Tuple[str, str], float] = {}
_COOLDOWN_LOCK = threading.Lock()


# --------------------------------------------------------------------------- #
# Configuration helpers
# --------------------------------------------------------------------------- #
def _llm_cfg() -> Dict[str, Any]:
    return load_app_config().get("llm", {}) or {}


def list_models() -> List[Dict[str, Any]]:
    """Configured NVIDIA models (id, label, size, tier, description)."""
    return [
        {k: m.get(k, "") for k in ("id", "label", "size", "tier", "description")}
        for m in _llm_cfg().get("models", [])
    ]


def list_engines() -> List[Dict[str, Any]]:
    """Engine profiles for the UI picker."""
    labels = {m["id"]: m["label"] for m in list_models()}
    engines = []
    for key, eng in (_llm_cfg().get("engines") or {}).items():
        ids = list(eng.get("models", []))
        engines.append({
            "id": key,
            "label": eng.get("label", key.title()),
            "description": eng.get("description", ""),
            "models": [{"id": i, "label": labels.get(i, i)} for i in ids],
        })
    return engines


def all_model_ids() -> List[str]:
    return [m["id"] for m in list_models()]


def resolve_models(engine: Optional[str]) -> List[str]:
    """
    Turn an engine name into an ordered list of model ids.
    Accepts an engine key ("deep"), a concrete model id, or anything else (-> default).
    """
    cfg = _llm_cfg()
    engines = cfg.get("engines") or {}
    default_key = cfg.get("default_engine", "auto")
    wanted = (engine or "").strip()

    if wanted.lower() in engines:
        return list(engines[wanted.lower()].get("models", []))

    known = all_model_ids()
    if wanted in known:
        rest = [m for m in engines.get(default_key, {}).get("models", known) if m != wanted]
        return [wanted] + rest

    for key, eng in engines.items():  # tolerate labels such as "Deep"
        if eng.get("label", "").lower() == wanted.lower():
            return list(eng.get("models", []))

    return list(engines.get(default_key, {}).get("models", known))


def resolve_api_key(user_key: Optional[str] = None) -> str:
    """User-supplied key (Settings) wins over the server's NVIDIA_API_KEY."""
    return (user_key or "").strip() or get_nvidia_api_key()


def _model_cfg(model_id: str) -> Dict[str, Any]:
    for m in _llm_cfg().get("models", []):
        if m.get("id") == model_id:
            return m
    return {}


def _label(model_id: str) -> str:
    return _model_cfg(model_id).get("label") or model_id


# --------------------------------------------------------------------------- #
# Targets, circuit breaker, error classification
# --------------------------------------------------------------------------- #
@dataclass
class Target:
    model: str
    base_url: str
    api_key: str
    label: str
    extra_body: Dict[str, Any] = field(default_factory=dict)
    local: bool = False


class LLMRequestError(Exception):
    def __init__(self, message: str, status: Optional[int] = None, code: str = "api_error",
                 retry_after: Optional[float] = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.code = code
        self.retry_after = retry_after
        self.retryable = retryable


def _key_fp(api_key: str) -> str:
    return hashlib.sha1((api_key or "none").encode()).hexdigest()[:8]


def _is_cooling(target: Target) -> bool:
    with _COOLDOWN_LOCK:
        until = _COOLDOWNS.get((_key_fp(target.api_key), target.model), 0.0)
    return until > time.monotonic()


def _start_cooldown(target: Target, seconds: float) -> None:
    with _COOLDOWN_LOCK:
        _COOLDOWNS[(_key_fp(target.api_key), target.model)] = time.monotonic() + max(seconds, 0.0)


def reset_cooldowns() -> None:
    with _COOLDOWN_LOCK:
        _COOLDOWNS.clear()


def _parse_retry_after(resp: requests.Response) -> Optional[float]:
    raw = resp.headers.get("Retry-After")
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _error_text(resp: requests.Response) -> str:
    try:
        body = resp.json()
        err = body.get("error", body) if isinstance(body, dict) else body
        if isinstance(err, dict):
            return str(err.get("message") or err.get("detail") or err)[:300]
        return str(err)[:300]
    except Exception:
        return (resp.text or "")[:300]


def _classify_http(resp: requests.Response) -> LLMRequestError:
    status = resp.status_code
    text = _error_text(resp)
    retry_after = _parse_retry_after(resp)
    if status in (401, 403):
        return LLMRequestError(
            f"NVIDIA rejected the API key (HTTP {status}). Check the key in Settings or NVIDIA_API_KEY.",
            status, "auth")
    if status == 402:
        return LLMRequestError("The NVIDIA account has no remaining credits for this request.", status, "quota")
    if status == 404 or "model_not_found" in text.lower() or "not found" in text.lower():
        return LLMRequestError(f"Model unavailable: {text}", status, "model_unavailable")
    if status == 429:
        return LLMRequestError("Rate limit reached.", status, "rate_limit", retry_after=retry_after)
    if status in (408, 409, 425) or status >= 500:
        return LLMRequestError(f"NVIDIA service error (HTTP {status}): {text}", status, "server_error",
                               retry_after=retry_after, retryable=True)
    return LLMRequestError(f"Request rejected (HTTP {status}): {text}", status, "bad_request")


# --------------------------------------------------------------------------- #
# <think> tag splitter (some reasoning models inline their thoughts)
# --------------------------------------------------------------------------- #
class ThinkSplitter:
    """Routes text inside <think>...</think> to 'thinking' and the rest to 'token'."""
    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self) -> None:
        self.in_think = False
        self.buf = ""

    def _kind(self) -> str:
        return "thinking" if self.in_think else "token"

    def feed(self, text: str) -> List[Tuple[str, str]]:
        self.buf += text
        out: List[Tuple[str, str]] = []
        while True:
            tag = self.CLOSE if self.in_think else self.OPEN
            idx = self.buf.find(tag)
            if idx >= 0:
                if idx:
                    out.append((self._kind(), self.buf[:idx]))
                self.buf = self.buf[idx + len(tag):]
                self.in_think = not self.in_think
                continue
            keep = 0
            for n in range(min(len(tag) - 1, len(self.buf)), 0, -1):
                if tag.startswith(self.buf[-n:]):
                    keep = n
                    break
            emit = self.buf[:len(self.buf) - keep]
            if emit:
                out.append((self._kind(), emit))
            self.buf = self.buf[len(self.buf) - keep:]
            return out

    def flush(self) -> List[Tuple[str, str]]:
        rest, self.buf = self.buf, ""
        return [(self._kind(), rest)] if rest else []


def strip_think(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL)
    return text.replace("</think>", "").strip()


# --------------------------------------------------------------------------- #
# Low-level streaming request
# --------------------------------------------------------------------------- #
def _headers(api_key: str) -> Dict[str, str]:
    h = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    if api_key:
        h["Authorization"] = f"Bearer {api_key}"
    return h


def _timeouts(read_override: Optional[float] = None) -> Tuple[float, float]:
    cfg = _llm_cfg()
    return (float(cfg.get("connect_timeout_seconds", 10)),
            float(read_override or cfg.get("read_timeout_seconds", 120)))


def _stream_once(target: Target, messages: List[Dict[str, str]], temperature: float,
                 max_tokens: int, forward_reasoning: bool) -> Generator[Dict[str, Any], None, None]:
    """One streaming attempt against one model. Raises LLMRequestError on failure."""
    payload: Dict[str, Any] = {
        "model": target.model,
        "messages": messages,
        "stream": True,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    payload.update(target.extra_body or {})

    try:
        resp = requests.post(f"{target.base_url.rstrip('/')}/chat/completions",
                             headers=_headers(target.api_key), json=payload,
                             stream=True, timeout=_timeouts())
    except requests.exceptions.Timeout as exc:
        raise LLMRequestError("The model took too long to respond.", code="timeout", retryable=True) from exc
    except requests.exceptions.RequestException as exc:
        raise LLMRequestError(f"Could not reach {target.base_url}: {exc.__class__.__name__}",
                              code="network", retryable=True) from exc

    with resp:
        if resp.status_code != 200:
            raise _classify_http(resp)

        splitter = ThinkSplitter()
        finish_reason = ""
        got_anything = False
        try:
            for raw in resp.iter_lines(decode_unicode=False):
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue

                if isinstance(chunk, dict) and chunk.get("error"):
                    err = chunk["error"]
                    msg = err.get("message") if isinstance(err, dict) else str(err)
                    raise LLMRequestError(f"Stream error: {msg}", code="stream_error", retryable=True)

                for choice in (chunk.get("choices") or []):
                    delta = choice.get("delta") or {}
                    reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                    if reasoning and forward_reasoning:
                        got_anything = True
                        yield {"type": "thinking", "content": reasoning}
                    content = delta.get("content")
                    if content:
                        for kind, text in splitter.feed(content):
                            if kind == "thinking" and not forward_reasoning:
                                continue
                            got_anything = True
                            yield {"type": kind, "content": text}
                    if choice.get("finish_reason"):
                        finish_reason = choice["finish_reason"]
        except requests.exceptions.RequestException as exc:
            raise LLMRequestError(f"Connection lost while streaming: {exc.__class__.__name__}",
                                  code="network", retryable=True) from exc

        for kind, text in splitter.flush():
            if kind == "thinking" and not forward_reasoning:
                continue
            got_anything = True
            yield {"type": kind, "content": text}

        if not got_anything:
            raise LLMRequestError("The model returned an empty response.", code="empty", retryable=False)
        yield {"type": "finish", "model": target.model, "finish_reason": finish_reason or "stop"}


# --------------------------------------------------------------------------- #
# Public: cascading chat stream
# --------------------------------------------------------------------------- #
def _build_targets(engine: Optional[str], api_key: str) -> List[Target]:
    cfg = _llm_cfg()
    base = cfg.get("base_url", "https://integrate.api.nvidia.com/v1")
    targets = []
    for mid in resolve_models(engine):
        mc = _model_cfg(mid)
        targets.append(Target(model=mid, base_url=base, api_key=api_key, label=_label(mid),
                              extra_body=dict(mc.get("extra_body") or {})))
    local = cfg.get("local_fallback") or {}
    if local.get("enabled") and local.get("model"):
        targets.append(Target(model=local["model"], base_url=local.get("base_url", "http://localhost:11434/v1"),
                              api_key="", label=f"{local['model']} (local)", local=True))
    return targets


def stream_chat(messages: List[Dict[str, str]], engine: Optional[str] = None,
                api_key: Optional[str] = None, temperature: Optional[float] = None,
                max_tokens: Optional[int] = None) -> Generator[Dict[str, Any], None, None]:
    """Stream a chat completion, cascading through the engine's model chain."""
    cfg = _llm_cfg()
    key = resolve_api_key(api_key)
    targets = _build_targets(engine, key)

    if not key:
        targets = [t for t in targets if t.local]
        if not targets:
            yield {"type": "error", "code": "no_key",
                   "message": "No NVIDIA API key is configured. Add NVIDIA_API_KEY to .env or paste a key in Settings."}
            return

    temp = cfg.get("temperature", 0.2) if temperature is None else temperature
    limit = int(max_tokens or cfg.get("max_tokens", 4096))
    retries = int(cfg.get("max_retries", 2))
    base_wait = float(cfg.get("retry_base_seconds", 1.0))
    max_wait = float(cfg.get("retry_max_seconds", 8.0))
    cooldown = float(cfg.get("circuit_cooldown_seconds", 30))
    forward_reasoning = bool((load_app_config().get("features") or {}).get("stream_reasoning", True))

    last_error: Optional[LLMRequestError] = None
    errors_seen: List[str] = []
    started = time.monotonic()
    previous: Optional[Target] = None
    emitted_output = False

    queue = [t for t in targets if not _is_cooling(t)] or targets  # never end up with an empty queue

    for target in queue:
        if previous is not None:
            yield {"type": "shift", "from": previous.model, "to": target.model,
                   "reason": last_error.code if last_error else "error"}
            if emitted_output:
                yield {"type": "reset"}
                emitted_output = False
        yield {"type": "model", "model": target.model, "label": target.label}

        attempt = 0
        while True:
            try:
                for event in _stream_once(target, messages, temp, limit, forward_reasoning):
                    if event["type"] in ("token", "thinking"):
                        emitted_output = True
                    if event["type"] == "finish":
                        event["ms"] = int((time.monotonic() - started) * 1000)
                    yield event
                return
            except LLMRequestError as err:
                last_error = err
                errors_seen.append(f"{target.label}: {err.code}")
                log.warning("LLM attempt failed model=%s code=%s status=%s", target.model, err.code, err.status)

                if err.code in ("auth", "quota"):
                    yield {"type": "error", "code": err.code, "message": str(err)}
                    return

                if err.retryable and not emitted_output and attempt < retries:
                    wait = min(err.retry_after or base_wait * (2 ** attempt), max_wait)
                    attempt += 1
                    time.sleep(wait)
                    continue

                if err.code == "rate_limit":
                    _start_cooldown(target, err.retry_after or cooldown)
                elif err.code == "model_unavailable":
                    _start_cooldown(target, cooldown * 10)
                else:
                    _start_cooldown(target, cooldown)
                break

        previous = target

    code = last_error.code if last_error else "unavailable"
    if code == "rate_limit":
        message = "Every configured model is rate limited right now. Wait a minute and try again."
    elif code == "model_unavailable":
        message = ("None of the configured NVIDIA models are available for this key. "
                   "Check the model ids in config.yaml against build.nvidia.com.")
    else:
        message = f"All models failed. Last error: {last_error}" if last_error else "No model could answer."
    yield {"type": "error", "code": code, "message": message, "tried": errors_seen}


# --------------------------------------------------------------------------- #
# Public: small non-streaming helper (query rewrite, follow-up suggestions)
# --------------------------------------------------------------------------- #
def complete_chat(messages: List[Dict[str, str]], api_key: Optional[str] = None,
                  max_tokens: int = 300, temperature: float = 0.0,
                  timeout: float = 25.0) -> str:
    """Short, non-streaming completion using the utility models. Returns '' on any failure."""
    cfg = _llm_cfg()
    key = resolve_api_key(api_key)
    if not key:
        return ""
    base = cfg.get("base_url", "https://integrate.api.nvidia.com/v1").rstrip("/")
    for mid in cfg.get("utility_models", []):
        target = Target(model=mid, base_url=base, api_key=key, label=_label(mid))
        if _is_cooling(target):
            continue
        payload = {"model": mid, "messages": messages, "stream": False,
                   "temperature": temperature, "max_tokens": max_tokens}
        payload.update(_model_cfg(mid).get("extra_body") or {})
        try:
            resp = requests.post(f"{base}/chat/completions", headers={**_headers(key), "Accept": "application/json"},
                                 json=payload, timeout=(float(cfg.get("connect_timeout_seconds", 10)), timeout))
            if resp.status_code != 200:
                err = _classify_http(resp)
                if err.code in ("auth", "quota"):
                    return ""
                _start_cooldown(target, float(cfg.get("circuit_cooldown_seconds", 30)))
                continue
            message = (resp.json().get("choices") or [{}])[0].get("message") or {}
            text = strip_think(message.get("content") or "")
            if text:
                return text
        except (requests.exceptions.RequestException, ValueError):
            continue
    return ""


# --------------------------------------------------------------------------- #
# Public: connection test for the Settings screen
# --------------------------------------------------------------------------- #
def verify_key(api_key: Optional[str] = None) -> Dict[str, Any]:
    """GET <base>/models with the key and report which configured models are visible."""
    cfg = _llm_cfg()
    key = resolve_api_key(api_key)
    if not key:
        return {"ok": False, "code": "no_key", "message": "No API key provided."}
    base = cfg.get("base_url", "https://integrate.api.nvidia.com/v1").rstrip("/")
    try:
        resp = requests.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"}, timeout=(10, 15))
    except requests.exceptions.RequestException as exc:
        return {"ok": False, "code": "network", "message": f"Could not reach NVIDIA: {exc.__class__.__name__}"}
    if resp.status_code in (401, 403):
        return {"ok": False, "code": "auth", "message": "NVIDIA rejected this key."}
    if resp.status_code != 200:
        return {"ok": False, "code": "api_error", "message": f"NVIDIA returned HTTP {resp.status_code}."}
    try:
        visible = {m.get("id") for m in resp.json().get("data", [])}
    except ValueError:
        visible = set()
    configured = all_model_ids()
    found = [m for m in configured if m in visible]
    missing = [m for m in configured if m not in visible]
    return {"ok": True, "code": "ok", "message": "Key accepted.",
            "models_found": found, "models_missing": missing if visible else []}


# --------------------------------------------------------------------------- #
# Convenience helper used by the programmatic API in src/api/routes.py
# --------------------------------------------------------------------------- #
def collect_answer(messages: List[Dict[str, str]], engine: Optional[str] = None,
                   api_key: Optional[str] = None) -> str:
    parts: List[str] = []
    for event in stream_chat(messages, engine=engine, api_key=api_key):
        if event["type"] == "token":
            parts.append(event["content"])
        elif event["type"] == "reset":
            parts.clear()
        elif event["type"] == "error":
            return f"Error: {event['message']}"
    return "".join(parts)
