"""Several users sharing the language models: one bad reply must not affect everyone."""

import threading

import pytest

from airhail_core.llm import LLMError
from airhail_core.model_pool import ModelPool


class Model:
    def __init__(self, name, broken=False):
        self.name, self.broken, self.calls = name, broken, 0

    def chat(self, messages, max_tokens, retries):
        self.calls += 1
        if self.broken:
            raise LLMError("busy", status=503)
        return self.name


def pool(*models):
    now = [0.0]
    p = ModelPool([(m.name, lambda m=m: m) for m in models], log=lambda s: None,
                  clock=lambda: now[0])
    return p, now


def test_failing_model_rests_then_comes_back():
    a, b = Model("a", broken=True), Model("b")
    p, now = pool(a, b)
    assert p.chat([]) == "b"
    assert p.chat([]) == "b" and a.calls == 1          # resting: nobody waits for it
    a.broken = False
    now[0] = 21
    assert p.chat([]) == "a"                           # back by itself, no restart


def test_rest_grows_while_it_keeps_failing_and_resets_after_success():
    a, b = Model("a", broken=True), Model("b")
    p, now = pool(a, b)
    p.chat([])
    now[0] = 21
    p.chat([])                                         # second failure: 40 s
    now[0] = 50
    p.chat([])
    assert a.calls == 2
    now[0] = 62
    a.broken = False
    assert p.chat([]) == "a"
    a.broken = True
    p.chat([])
    now[0] = 83
    p.chat([])
    assert a.calls == 5                                # back to a 20 s rest


def test_all_resting_still_tries_and_reports_the_failure():
    a, b = Model("a", broken=True), Model("b", broken=True)
    p, _ = pool(a, b)
    with pytest.raises(LLMError):
        p.chat([])
    b.broken = False
    assert p.chat([]) == "b"


def test_backup_is_created_once_and_only_when_needed():
    made = []
    a = Model("a")

    def make_b():
        made.append(1)
        return Model("b")
    p = ModelPool([("a", lambda: a), ("b", make_b)], log=lambda s: None)
    p.chat([])
    assert not made
    a.broken = True
    threads = [threading.Thread(target=p.chat, args=([],)) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert made == [1]
