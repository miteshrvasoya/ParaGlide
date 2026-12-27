"""What a conversation needs to survive a page reload or a dropped connection.

Each session gets a random resume token. The SDK keeps it for the browser tab and sends it
with the next hello. Conversations are held in memory only, for a short time, and a token
works only with the app key and page origin it was made for.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections import OrderedDict
from typing import Callable

HISTORY = 6


class Memory:
    def __init__(self, key: str, origin: str | None, history=()):
        self.token = secrets.token_urlsafe(24)
        self.key, self.origin = key, origin
        self.history: list[tuple[str, str]] = list(history)
        self.touched = 0.0
        self._lock = threading.Lock()
        self._deliver: Callable[[dict], None] | None = None     # the live connection, if any
        self._undelivered: dict | None = None
        self.session = None         # the live Session
        self.run = None             # the command being carried out, if any

    @property
    def live(self) -> bool:
        return self._deliver is not None

    def attach(self, deliver: Callable[[dict], None]) -> dict | None:
        """A connection takes over. Returns a reply that finished while nobody was there."""
        with self._lock:
            self._deliver = deliver
            msg, self._undelivered = self._undelivered, None
            return msg

    def detach(self) -> None:
        with self._lock:
            self._deliver = None
            self.session = None

    def add(self, said: str, answered: str) -> None:
        with self._lock:
            self.history = (self.history + [(said, answered)])[-HISTORY:]

    def finished(self, msg: dict) -> None:
        """Send a command's outcome, or keep it for the page that is still loading."""
        with self._lock:
            deliver = self._deliver
            if deliver is None:
                self._undelivered = msg
        if deliver:
            deliver(msg)


class MemoryStore:
    def __init__(self, ttl: float = 600.0, limit: int = 10_000,
                 clock: Callable[[], float] = time.monotonic):
        self.ttl, self.limit, self.clock = ttl, limit, clock
        self._items: OrderedDict[str, Memory] = OrderedDict()
        self._lock = threading.Lock()

    def open(self, token: str | None, key: str, origin: str | None) -> tuple[Memory, bool]:
        """Continue the conversation of this token, or start a new one: (memory, resumed?)."""
        with self._lock:
            self._expire()
            old = self._items.get(token) if token else None
            if old and (old.key != key or old.origin != origin):
                old = None
            if old and not old.live:
                memory = old
            else:
                # Still connected: a duplicated tab, or a dropped connection the server
                # hasn't noticed yet. Continue from a copy, so neither disturbs the other.
                memory = Memory(key, origin, old.history if old else ())
                self._items[memory.token] = memory
            self._touch(memory)
            return memory, old is not None

    def close(self, memory: Memory) -> None:
        memory.detach()
        with self._lock:
            self._touch(memory)

    def _touch(self, memory: Memory) -> None:
        memory.touched = self.clock()
        if memory.token in self._items:
            self._items.move_to_end(memory.token)

    def _expire(self) -> None:
        now = self.clock()
        for token, m in list(self._items.items()):
            over = len(self._items) >= self.limit
            if m.live:
                continue
            if not over and now - m.touched <= self.ttl:
                break                           # oldest first: the rest are newer
            del self._items[token]
