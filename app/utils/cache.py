import time
from dataclasses import dataclass
from typing import Any


@dataclass
class _Entry:
    expires_at: float
    value: Any


class TTLCache:
    def __init__(self, ttl_seconds: int):
        self.ttl_seconds = ttl_seconds
        self._values: dict[str, _Entry] = {}

    def get(self, key: str) -> Any | None:
        entry = self._values.get(key)
        if not entry:
            return None
        if entry.expires_at <= time.monotonic():
            self._values.pop(key, None)
            return None
        return entry.value

    def set(self, key: str, value: Any) -> None:
        self._values[key] = _Entry(time.monotonic() + self.ttl_seconds, value)
