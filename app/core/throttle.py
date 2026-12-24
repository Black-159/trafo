"""Slows down guessing of the field access code.

Counts live in this process only. With several workers or servers, use a shared store or a proxy.
"""

import time
from collections import defaultdict
from collections.abc import Callable
from threading import Lock


class FailureThrottle:
    def __init__(
        self, limit: int, window_seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._attempts: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def start(self, client: str) -> bool:
        """Counts the attempt before the code is checked, so parallel guesses cannot slip by."""
        now = self._clock()
        with self._lock:
            self._drop_expired(now)
            if len(self._attempts[client]) >= self._limit:
                return False
            self._attempts[client].append(now)
            return True

    def succeed(self, client: str) -> None:
        with self._lock:
            self._attempts.pop(client, None)

    def _drop_expired(self, now: float) -> None:
        for client in list(self._attempts):
            recent = [t for t in self._attempts[client] if now - t < self._window]
            if recent:
                self._attempts[client] = recent
            else:
                del self._attempts[client]
