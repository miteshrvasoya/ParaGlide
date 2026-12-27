"""Fair use: how much one person may ask of the server."""

from __future__ import annotations

import threading
import time
from collections import Counter
from typing import Callable


class Bucket:
    """Allows `burst` at once, refilled at `rate` per second."""

    def __init__(self, rate: float, burst: float, clock: Callable[[], float] = time.monotonic):
        self.rate, self.burst, self.clock = rate, burst, clock
        self.level, self.at = burst, clock()

    def take(self, amount: float = 1.0) -> bool:
        now = self.clock()
        self.level = min(self.burst, self.level + (now - self.at) * self.rate)
        self.at = now
        if amount > self.level:
            return False
        self.level -= amount
        return True

    @property
    def full(self) -> bool:
        return self.level + (self.clock() - self.at) * self.rate >= self.burst


class Limits:
    """Shared by all connections, so reconnecting doesn't reset anyone's allowance."""

    def __init__(self, commands_per_minute: float = 30, connections: int = 20,
                 clock: Callable[[], float] = time.monotonic):
        self.per_minute, self.connections, self.clock = commands_per_minute, connections, clock
        self._commands: dict[str, Bucket] = {}
        self._open: Counter[str] = Counter()
        self._lock = threading.Lock()

    def command(self, who: str) -> bool:
        with self._lock:
            if len(self._commands) > 1000:
                self._commands = {k: b for k, b in self._commands.items() if not b.full}
            b = self._commands.get(who)
            if b is None:
                b = self._commands[who] = Bucket(self.per_minute / 60, self.per_minute, self.clock)
            return b.take()

    def connect(self, who: str) -> bool:
        with self._lock:
            if self._open[who] >= self.connections:
                return False
            self._open[who] += 1
            return True

    def disconnect(self, who: str) -> None:
        with self._lock:
            self._open[who] -= 1
            if self._open[who] <= 0:
                del self._open[who]
