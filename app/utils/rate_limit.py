import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    """In-memory per-key limiter. ``max_requests <= 0`` disables limiting."""

    def __init__(self, max_requests: int, window_seconds: float = 60.0):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        if self.max_requests <= 0:
            return True
        now = time.monotonic()
        queue = self._hits[key]
        cutoff = now - self.window_seconds
        while queue and queue[0] <= cutoff:
            queue.popleft()
        if len(queue) >= self.max_requests:
            return False
        queue.append(now)
        return True
