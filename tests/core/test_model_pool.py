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


class Slow(Model):
    """Answers only when let go."""
    def __init__(self, name):
        super().__init__(name)
        self.go = threading.Event()

    def chat(self, messages, max_tokens, retries):
        self.calls += 1
        self.go.wait(5)
        return self.name


def hedging(*models, seconds=0.05):
    return ModelPool([(m.name, lambda m=m: m) for m in models], log=lambda s: None, hedge=seconds)


def test_a_slow_model_gets_company_and_the_first_reply_wins():
    a, b = Slow("a"), Model("b")
    try:
        assert hedging(a, b).chat([]) == "b"
        assert a.calls == b.calls == 1
    finally:
        a.go.set()


def test_a_quick_model_is_asked_alone():
    a, b = Model("a"), Model("b")
    assert hedging(a, b, seconds=2).chat([]) == "a" and b.calls == 0


def test_the_slow_model_still_wins_if_the_backup_fails():
    a, b = Slow("a"), Model("b", broken=True)
    threading.Timer(0.3, a.go.set).start()
    assert hedging(a, b).chat([]) == "a" and b.calls == 1


def test_only_one_backup_is_asked_however_slow():
    a, b, c = Slow("a"), Slow("b"), Model("c")
    threading.Timer(0.3, a.go.set).start()
    try:
        assert hedging(a, b, c).chat([]) == "a" and c.calls == 0
    finally:
        b.go.set()


def test_without_hedging_a_slow_model_is_waited_for():
    a, b = Slow("a"), Model("b")
    threading.Timer(0.2, a.go.set).start()
    assert hedging(a, b, seconds=0).chat([]) == "a" and b.calls == 0


def test_an_error_that_is_not_the_models_is_passed_on():
    class Bug(Model):
        def chat(self, messages, max_tokens, retries):
            raise KeyError("oops")
    with pytest.raises(KeyError):
        hedging(Bug("a"), Model("b")).chat([])


def test_warming_up_is_not_repeated_at_once():
    class Warm(Model):
        warmed = 0

        def warm_up(self):
            self.warmed += 1
    a, b, c = Warm("a"), Warm("b"), Warm("c")
    p, now = pool(a, b, c)
    p.warm_up()
    p.warm_up()
    assert (a.warmed, b.warmed, c.warmed) == (1, 1, 0)
    now[0] = 31
    p.warm_up()
    assert a.warmed == 2 and a.calls == 0


def test_a_model_that_does_not_exist_is_dropped_for_good():
    class Retired(Model):
        def chat(self, messages, max_tokens, retries):
            self.calls += 1
            raise LLMError("API error 404: no longer available", status=404)
    a, b = Retired("a"), Model("b", broken=True)
    said = []
    now = [0.0]
    p = ModelPool([("a", lambda: a), ("b", lambda: b)], log=said.append, clock=lambda: now[0])
    for t in (0, 10_000, 10_000_000):
        now[0] = t
        with pytest.raises(LLMError):
            p.chat([])
    assert a.calls == 1
    assert "not using it again" in said[0] and "no longer available" in said[0]


def test_the_log_says_why_and_never_shows_a_key():
    class Leaky(Model):
        def chat(self, messages, max_tokens, retries):
            raise LLMError("Network error: Authorization Bearer abc123secret\n url ?key=zzz999 AIzaSyABCDEFGHIJ", status=None)
    said = []
    p = ModelPool([("a", lambda: Leaky("a"))], log=said.append)
    with pytest.raises(LLMError):
        p.chat([])
    assert "Network error" in said[0] and "\n" not in said[0]
    for secret in ("abc123secret", "zzz999", "AIzaSyABCDEFGHIJ"):
        assert secret not in said[0]
