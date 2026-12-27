"""A page reload, a full page load and a dropped connection must not lose the conversation."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from test_session import HELLO, FakeLLM, FakeTranscriber, client, connect, until  # noqa: E402

from airhail_server.memory import MemoryStore  # noqa: E402
from airhail_server.session import yes_or_no  # noqa: E402


def hello(ws, resume=None):
    ws.send_json({**HELLO, **({"resume": resume} if resume else {})})
    return until(ws, "ready")[0]


def say(ws, text):
    ws.send_json({"type": "text", "text": text})
    call, _ = until(ws, "call")
    ws.send_json({"type": "result", "id": call["id"], "ok": True, "data": {"say": "It is 5."}})
    return until(ws, "done")[0]


def test_history_survives_a_reload_and_reaches_the_model():
    llm = FakeLLM([{"say": "Which one?", "calls": [], "done": True}])
    with client(llm) as c:
        with connect(c) as ws:
            first = hello(ws)
            assert first["resumed"] is False and "history" not in first
            say(ws, "how much is outstanding")
        with connect(c) as ws:
            again = hello(ws, first["resume"])
            assert again["resumed"] is True and again["resume"] == first["resume"]
            assert again["history"] == [{"text": "how much is outstanding", "say": "It is 5."}]
            ws.send_json({"type": "text", "text": "compare that with the year before"})
            until(ws, "done")
    assert any("how much is outstanding" in m["content"] for m in llm.seen[0])


def test_reply_is_delivered_after_the_command_loaded_a_new_page():
    with client() as c:
        with connect(c) as ws:
            token = hello(ws)["resume"]
            ws.send_json({"type": "text", "text": "open sales invoices"})
            until(ws, "call")               # the page goes away instead of answering
        with connect(c) as ws:
            hello(ws, token)
            look = until(ws, "call")[0]     # the new page is asked what's on it
            ws.send_json({"type": "result", "id": look["id"], "ok": True, "data": {"context": {}}})
            done, _ = until(ws, "done")
            assert done["ok"] and "Sales invoices" in done["say"]


def test_sending_the_manifest_again_keeps_the_conversation():
    with client() as c, connect(c) as ws:
        a = hello(ws)
        say(ws, "how much is outstanding")
        assert hello(ws)["resume"] == a["resume"]


def test_unknown_token_starts_fresh():
    with client() as c, connect(c) as ws:
        assert hello(ws, "made-up")["resumed"] is False


def test_token_is_bound_to_key_and_origin_and_expires():
    now = [0.0]
    store = MemoryStore(ttl=600, clock=lambda: now[0])
    m, _ = store.open(None, "k1", "https://a.example")
    m.add("private", "answer")
    assert store.open(m.token, "k2", "https://a.example")[1] is False
    assert store.open(m.token, "k1", "https://b.example")[1] is False
    now[0] = 599
    assert store.open(m.token, "k1", "https://a.example") == (m, True)
    now[0] = 1300
    assert store.open(m.token, "k1", "https://a.example")[1] is False


def test_duplicated_tab_gets_a_copy_not_the_same_conversation():
    store = MemoryStore()
    a, _ = store.open(None, "k", None)
    a.attach(lambda m: None)
    a.add("one", "1")
    b, resumed = store.open(a.token, "k", None)
    assert resumed and b is not a and b.token != a.token
    b.add("two", "2")
    assert a.history == [("one", "1")]


def test_old_conversations_are_dropped_at_the_limit():
    store = MemoryStore(limit=3)
    made = [store.open(None, "k", None)[0] for _ in range(10)]
    assert len(store._items) <= 3
    assert store.open(made[-1].token, "k", None)[1] is True


def test_failed_speech_is_reported_and_the_session_goes_on():
    import numpy as np

    class Broken(FakeTranscriber):
        def transcribe(self, audio, context="", hint=None):
            raise RuntimeError("no memory")
    loud = (np.sin(np.arange(16000) / 5) * 12000).astype("<i2").tobytes()
    with client(transcriber=Broken("")) as c, connect(c) as ws:
        hello(ws)
        ws.send_json({"type": "audio_start"})
        until(ws, "listening")
        ws.send_bytes(bytes(16000) + loud + bytes(40000))
        until(ws, "error")
        assert say(ws, "how much is outstanding")["ok"]


def test_busy_speech_is_refused_politely():
    t = FakeTranscriber("x")
    t.overloaded = True
    with client(transcriber=t) as c, connect(c) as ws:
        hello(ws)
        ws.send_json({"type": "audio_start"})
        assert "Many people" in until(ws, "error")[0]["message"]


def test_yes_and_no_in_hindi():
    assert yes_or_no("हाँ") is True and yes_or_no("जी हां") is True
    assert yes_or_no("नहीं") is False and yes_or_no("हाँ... नहीं, रुको") is False
    assert yes_or_no("शायद") is None
