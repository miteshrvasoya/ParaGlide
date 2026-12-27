"""Language models shared by many users at once.

Every request starts with the best model that is working. When a model fails, only that
request moves on to the next one, and the failing model rests for a short time so other
users don't wait for it too. After the rest it's tried again by itself.

(The desktop agent has one user, so it keeps the simpler llm.FallbackLLM.)
"""

from __future__ import annotations

import threading
import time
from typing import Callable

from .llm import LLMError


class ModelPool:
    REST = 20.0                 # seconds a failing model is left alone, the first time
    MAX_REST = 300.0            # doubled on each failure in a row, up to this
    GONE_REST = 3600.0          # the model or key was refused (401, 403, 404)
    DEADLINE = 15.0             # stop trying further models for one request after this

    def __init__(self, makers: list[tuple[str, Callable[[], object]]], log=print,
                 clock: Callable[[], float] = time.monotonic):
        """makers: (label, function that creates the client), best first. Clients are
        created on first use, because creating one may call the provider."""
        self._makers = makers
        self._clients: dict[int, object] = {}
        self._failures: dict[int, int] = {}
        self._rest_until: dict[int, float] = {}
        self._lock = threading.Lock()
        self._creating = threading.Lock()
        self._log = log
        self._clock = clock

    def describe(self) -> str:
        return ", ".join(label for label, _ in self._makers)

    def _order(self) -> list[int]:
        """Working models first, best first; then resting ones, soonest back first."""
        now = self._clock()
        with self._lock:
            rest = dict(self._rest_until)
        every = range(len(self._makers))
        return [i for i in every if rest.get(i, 0) <= now] + \
            sorted((i for i in every if rest.get(i, 0) > now), key=lambda i: rest[i])

    def _client(self, i: int):
        client = self._clients.get(i)
        if client is None:
            with self._creating:
                client = self._clients.get(i)
                if client is None:
                    client = self._clients[i] = self._makers[i][1]()
        return client

    def _failed(self, i: int, error: Exception) -> None:
        with self._lock:
            now = self._clock()
            if self._rest_until.get(i, 0) > now:
                return                    # several requests failed together: count it once
            n = self._failures[i] = self._failures.get(i, 0) + 1
            status = getattr(error, "status", None)
            rest = self.GONE_REST if status in (401, 403, 404) else \
                min(self.REST * 2 ** min(n - 1, 10), self.MAX_REST)
            self._rest_until[i] = now + rest
        self._log(f"  model {self._makers[i][0]} failed "
                  f"({f'HTTP {status}' if status else type(error).__name__}); "
                  f"resting it for {rest:.0f} s")

    def _worked(self, i: int) -> None:
        with self._lock:
            self._failures.pop(i, None)
            self._rest_until.pop(i, None)

    def chat(self, messages: list[dict]) -> str:
        start = self._clock()
        last: Exception | None = None
        for i in self._order():
            if last and self._clock() - start > self.DEADLINE:
                break
            try:
                reply = self._client(i).chat(messages, max_tokens=800, retries=0)
            except LLMError as e:
                last = e
                self._failed(i, e)
                continue
            self._worked(i)
            return reply
        raise last or LLMError("No language model is set up.")
