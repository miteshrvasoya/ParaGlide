"""Lightweight stage timing, so we can see where the seconds go.

Code anywhere can call `timing.add("ui", secs)` or use `with timing.measure("llm"):`;
the numbers land in whichever StepTimer is active on this thread.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager

_local = threading.local()


class StepTimer:
    def __init__(self):
        self.parts: dict[str, float] = {}
        self.notes: list[str] = []
        self.start = time.perf_counter()

    def add(self, name: str, secs: float) -> None:
        self.parts[name] = self.parts.get(name, 0.0) + secs

    def note(self, text: str) -> None:
        self.notes.append(text)

    @property
    def total(self) -> float:
        return time.perf_counter() - self.start

    def summary(self) -> str:
        items = [f"{k} {v:.2f}s" for k, v in self.parts.items()]
        return " · ".join(items + self.notes)


@contextmanager
def active(timer: StepTimer):
    """Make `timer` the target of add()/measure() on this thread."""
    prev = getattr(_local, "timer", None)
    _local.timer = timer
    try:
        yield timer
    finally:
        _local.timer = prev


def current() -> StepTimer | None:
    return getattr(_local, "timer", None)


def add(name: str, secs: float) -> None:
    t = current()
    if t is not None:
        t.add(name, secs)


def note(text: str) -> None:
    t = current()
    if t is not None:
        t.note(text)


@contextmanager
def measure(name: str):
    start = time.perf_counter()
    try:
        yield
    finally:
        add(name, time.perf_counter() - start)
