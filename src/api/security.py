"""Small, dependency-free helpers for the HTTP layer."""
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional


class RateLimiter:
    """Sliding-window limiter: at most `limit` requests per `window` seconds per client key."""

    def __init__(self, limit: int = 30, window: float = 60.0, clock=time.monotonic):
        self.limit = limit
        self.window = window
        self.clock = clock
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._last_prune = clock()

    def _trim(self, hits: Deque[float], now: float) -> None:
        while hits and now - hits[0] >= self.window:
            hits.popleft()

    def allow(self, key: str) -> bool:
        if self.limit <= 0:
            return True
        now = self.clock()
        with self._lock:
            hits = self._hits[key]
            self._trim(hits, now)
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            if now - self._last_prune > self.window * 5:
                self._prune(now)
            return True

    def retry_after(self, key: str) -> int:
        now = self.clock()
        with self._lock:
            hits = self._hits.get(key)
            if not hits:
                return 1
            self._trim(hits, now)
            if len(hits) < self.limit:
                return 1
            return max(1, int(self.window - (now - hits[0])) + 1)

    def _prune(self, now: float) -> None:
        for key in [k for k, h in self._hits.items() if not h or now - h[-1] >= self.window]:
            del self._hits[key]
        self._last_prune = now


def client_ip(forwarded_for: Optional[str], direct_host: Optional[str]) -> str:
    """Render and most proxies put the real client first in X-Forwarded-For."""
    if forwarded_for:
        first = forwarded_for.split(",")[0].strip()
        if first:
            return first
    return direct_host or "unknown"
