from __future__ import annotations

import threading
import time
from typing import Protocol


class Clock(Protocol):
    def now(self) -> float: ...


class SystemClock:
    def now(self) -> float:
        return time.time()


class FakeClock:
    def __init__(self, initial_time: float = 0.0) -> None:
        self._current = float(initial_time)
        self._lock = threading.Lock()

    def now(self) -> float:
        with self._lock:
            return self._current

    def advance(self, seconds: float) -> float:
        if seconds < 0:
            raise ValueError("Cannot move FakeClock backwards.")
        with self._lock:
            self._current += seconds
            return self._current

    def set(self, timestamp: float) -> float:
        with self._lock:
            self._current = float(timestamp)
            return self._current
