"""Language models shared by many users at once.

Every request starts with the best model that is working. When a model fails, only that
request moves on to the next one, and the failing model rests for a short time so other
users don't wait for it too. After the rest it's tried again by itself. A model the provider
says doesn't exist (404) is dropped until the server restarts.

(The desktop agent has one user, so it keeps the simpler llm.FallbackLLM.)
"""

from __future__ import annotations

import queue
import re
import threading
import time
from typing import Callable

from .llm import LLMError


def _why(error: Exception) -> str:
    """What the provider said, on one short line, with anything that looks like a key removed."""
    text = " ".join(str(error).split())
    text = re.sub(r"(AIza|sk-)[\w-]{8,}|(?<=key=)[\w-]+|(?<=Bearer )\S+", "[key]", text)
    return text[:240]


class ModelPool:
    REST = 20.0                 # seconds a failing model is left alone, the first time
    MAX_REST = 300.0            # doubled on each failure in a row, up to this
    GONE_REST = 3600.0          # the key was refused (401, 403)
    DEADLINE = 15.0             # stop trying further models for one request after this
    WARM_EVERY = 30.0           # don't reopen the connections more often than this

    def __init__(self, makers: list[tuple[str, Callable[[], object]]], log=print,
                 clock: Callable[[], float] = time.monotonic, hedge: float = 0.0):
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
        self.hedge = hedge            # seconds to wait before also asking the next model; 0 = never
        self._warmed: float | None = None

    def describe(self) -> str:
        return ", ".join(label for label, _ in self._makers)

    def _order(self) -> list[int]:
        """Working models first, best first; then resting ones, soonest back first."""
        now = self._clock()
        with self._lock:
            rest = dict(self._rest_until)
        every = [i for i in range(len(self._makers)) if rest.get(i, 0) != float("inf")]   # not dropped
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
            rest = float("inf") if status == 404 else self.GONE_REST if status in (401, 403) else \
                min(self.REST * 2 ** min(n - 1, 10), self.MAX_REST)
            self._rest_until[i] = now + rest
        then = "not using it again" if rest == float("inf") else f"resting it for {rest:.0f} s"
        self._log(f"  model {self._makers[i][0]} failed; {then}: {_why(error)}")

    def _worked(self, i: int) -> None:
        with self._lock:
            self._failures.pop(i, None)
            self._rest_until.pop(i, None)

    def warm_up(self) -> None:
        """Open the connections to the model and its backup now, so a command doesn't wait for it.
        Cheap to call often: it does nothing if it did this a moment ago. Nothing is asked."""
        with self._lock:
            now = self._clock()
            if self._warmed is not None and now - self._warmed < self.WARM_EVERY:
                return
            self._warmed = now
        for i in self._order()[:2]:
            try:
                getattr(self._client(i), "warm_up", lambda: None)()
            except LLMError:
                pass                      # the next real request will say what is wrong

    def chat(self, messages: list[dict]) -> str:
        """The first good reply. A model that fails moves the request on to the next one. With
        `hedge` set, a model that is only slow gets company: after that many seconds the next
        working one is asked too, and whichever answers first wins."""
        order = self._order()
        replies: queue.Queue = queue.Queue()

        def ask(i: int) -> None:
            try:
                reply = self._client(i).chat(messages, max_tokens=800, retries=0)
            except LLMError as e:
                self._failed(i, e)
                replies.put((False, e))
            except Exception as e:        # not the model's fault: hand it to the caller
                replies.put((False, e))
            else:
                self._worked(i)
                replies.put((True, reply))

        def launch() -> None:
            nonlocal asked, waiting
            threading.Thread(target=ask, args=(order[asked],), daemon=True).start()
            asked += 1
            waiting += 1

        start = self._clock()
        asked = waiting = 0
        hedged = not self.hedge
        last: Exception = LLMError("No language model is set up.")
        if order:
            launch()
        while waiting:
            may_hedge = not hedged and asked < len(order) and self._working(order[asked])
            try:
                ok, value = replies.get(timeout=self.hedge if may_hedge else None)
            except queue.Empty:
                hedged = True
                self._log(f"  model {self._makers[order[asked - 1]][0]} is slow; asking "
                          f"{self._makers[order[asked]][0]} too")
                launch()
                continue
            waiting -= 1
            if ok:
                return value
            if not isinstance(value, LLMError):
                raise value
            last = value
            if not waiting and asked < len(order) and self._clock() - start <= self.DEADLINE:
                launch()
        raise last

    def _working(self, i: int) -> bool:
        with self._lock:
            return self._rest_until.get(i, 0) <= self._clock()
