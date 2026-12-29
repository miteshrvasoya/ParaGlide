"""Commands that go on over page loads, and what asks first on pages nobody described."""

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fastapi.testclient import TestClient  # noqa: E402
from test_session import HELLO, FakeLLM, until  # noqa: E402

from airhail_core.planner import describe_screen, needs_confirmation  # noqa: E402
from airhail_core.protocol import normalize_context, validate_call  # noqa: E402
from airhail_server.app import create_app  # noqa: E402
from airhail_server.config import Settings  # noqa: E402

URL = "/v1/session?key=pk_local_dev"
SCREEN = {"title": "Bookings", "buttons": [{"ref": "b7", "label": "Next"}]}


def make(*replies):
    return TestClient(create_app(Settings(stt=False, llm=False, demo=False),
                                 llm=FakeLLM(list(replies)), log=lambda m: None))


def plan(*calls, done=False):
    return {"say": "", "calls": [{"tool": t, "args": a} for t, a in calls], "done": done}


def hello(ws, page, resume=None):
    ws.send_json({**HELLO, "page": page, "resume": resume})
    return until(ws, "ready")[0]


PRESS = plan(("click", {"ref": "b1"}))
END = {"say": "Finished.", "calls": [], "done": True}
START = {"type": "text", "text": "please do the unusual thing",
         "context": {"buttons": [{"ref": "b1", "label": "Next"}]}}


def test_a_command_goes_on_after_a_page_load():
    with make(PRESS, plan(("click", {"ref": "b7"})), END) as c:
        with c.websocket_connect(URL) as ws:
            token = hello(ws, "one")["resume"]
            ws.send_json(START)
            until(ws, "call")
            ws.send_json({"type": "leaving"})
        with c.websocket_connect(URL) as ws:
            assert hello(ws, "two", token)["running"] == {"text": START["text"], "voice": False}
            look = until(ws, "call")[0]
            assert look["tool"] == "look"
            ws.send_json({"type": "result", "id": look["id"], "ok": True, "data": {"context": SCREEN}})
            call = until(ws, "call")[0]                 # the new page's own button
            assert call["args"]["ref"] == "b7"
            ws.send_json({"type": "result", "id": call["id"], "ok": True})
            assert until(ws, "done")[0]["say"] == "Finished."
            ws.send_json({**START, "context": {}})      # and it's free for the next one
            assert until(ws, "thinking")


def test_a_dropped_connection_is_not_called_a_success():
    llm = FakeLLM([PRESS, END])
    app = create_app(Settings(stt=False, llm=False, demo=False), llm=llm, log=lambda m: None)
    seen = []
    chat = llm.chat
    llm.chat = lambda messages: (seen.append(messages[-1]["content"]), chat(messages))[1]
    with TestClient(app) as c:
        with c.websocket_connect(URL) as ws:
            token = hello(ws, "one")["resume"]
            ws.send_json(START)
            until(ws, "call")
        with c.websocket_connect(URL) as ws:
            hello(ws, "one", token)                     # the same page, reconnected
            look = until(ws, "call")[0]
            ws.send_json({"type": "result", "id": look["id"], "ok": True, "data": {"context": SCREEN}})
            until(ws, "done")
    assert "connection was lost" in seen[-1] and '"ok": false' in seen[-1]


def test_stop_works_on_the_next_page():
    with make(PRESS, END) as c:
        with c.websocket_connect(URL) as ws:
            token = hello(ws, "one")["resume"]
            ws.send_json(START)
            until(ws, "call")
            ws.send_json({"type": "leaving"})
        with c.websocket_connect(URL) as ws:
            hello(ws, "two", token)
            until(ws, "call")
            t = time.perf_counter()
            ws.send_json({"type": "cancel"})
            until(ws, "done")
            assert time.perf_counter() - t < 1


def test_closing_the_page_ends_the_command():
    with make(PRESS, END, END) as c:
        with c.websocket_connect(URL) as ws:
            token = hello(ws, "one")["resume"]
            ws.send_json(START)
            until(ws, "call")
            ws.send_json({"type": "leaving"})
        time.sleep(1)                                   # longer than PAGE_LOAD in tests
        with c.websocket_connect(URL) as ws:
            assert "running" not in hello(ws, "two", token)


@pytest.mark.parametrize("label, asks", [
    ("Save booking", False), ("Delete", True), ("Cancel invoice", True), ("Cancel", False),
    ("Approve", True), ("रद्द करें", True), ("સાચવો", False), ("Send", True), ("Add item", False), ("Next", False), ("Reset filters", False),
    ("Open", False), ("Search", False)])
def test_buttons_that_change_data_ask_first(label, asks):
    ctx = {"buttons": [{"ref": "b1", "label": label}]}
    assert needs_confirmation({}, ctx, "click", {"ref": "b1"}) is asks


def test_typing_never_asks_and_only_security_switches_do():
    ctx = {"fields": [{"ref": "f1", "label": "Two-factor sign in", "type": "switch"},
                      {"ref": "f2", "label": "Comment", "type": "text"},
                      {"ref": "f3", "label": "Find a task", "type": "text"}]}
    ask = lambda **a: needs_confirmation({}, ctx, "fill", a)  # noqa: E731
    assert ask(ref="f1", value="on") and not ask(ref="f2", value="x", enter=True)
    assert not ask(ref="f2", value="x") and not ask(ref="f3", value="x", enter=True)


def test_the_page_cannot_send_odd_or_huge_screens():
    ctx = normalize_context({
        "fields": [{"ref": "f1", "label": "x" * 999, "type": "text", "at": ["a", None]}, 5, None],
        "buttons": [{"ref": f"b{i}", "label": "Go", "at": [0, i]} for i in range(5000)],
        "tables": [{"title": "T", "columns": "no", "rows": [["c" * 500] * 50] * 500, "total": "many"}, "x"],
        "text": "t" * 99999, "dialog": {"a": 1}})
    assert len(ctx["buttons"]) == 120 and "at" not in ctx["fields"][0]
    assert len(describe_screen(ctx)) < 9100
    for junk in (None, [], {"fields": 5, "buttons": "x", "tables": {}}):
        describe_screen(normalize_context(junk))


def test_the_model_cannot_ask_to_look():
    assert validate_call({}, {}, "look", {})
