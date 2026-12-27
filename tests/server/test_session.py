"""The voice server end to end over its WebSocket, with a fake model and fake speech."""

import json
import sys
import threading
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
from demo_manifest import MANIFEST  # noqa: E402

from airhail_server.app import create_app  # noqa: E402
from airhail_server.config import Settings  # noqa: E402

HELLO = {"type": "hello", "manifest": MANIFEST, "today": "2026-12-19"}


class FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    def chat(self, messages):
        self.seen.append([dict(m) for m in messages])   # a copy: the list keeps growing
        return json.dumps(self.replies.pop(0))


class FakeTranscriber:
    def __init__(self, text):
        self.text = text
        self.ready = threading.Event()
        self.ready.set()
        self.error = None

    def transcribe(self, audio, context="", hint=None):
        return self.text


def client(llm=None, transcriber=None):
    app = create_app(Settings(stt=False, llm=False, demo=False), llm=llm,
                     transcriber=transcriber, log=lambda m: None)
    return TestClient(app)


def until(ws, kind):
    """Receive messages until one of this type arrives; return it and those before."""
    seen = []
    while True:
        msg = ws.receive_json()
        seen.append(msg)
        if msg["type"] == kind:
            return msg, seen


def connect(c):
    ws = c.websocket_connect("/v1/session?key=pk_local_dev")
    return ws


def test_rejects_unknown_key_and_foreign_origin():
    c = client()
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/v1/session?key=nope") as ws:
            ws.receive_json()
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/v1/session?key=pk_local_dev",
                                 headers={"origin": "https://evil.example"}) as ws:
            ws.receive_json()


def test_bad_manifest_is_reported():
    with connect(client()) as ws:
        ws.send_json({"type": "hello", "manifest": {"screens": [{"id": "1bad"}]}})
        msg = ws.receive_json()
        assert msg["type"] == "error" and "manifest" in msg["message"]


def test_instant_navigation_with_filters():
    with connect(client()) as ws:
        ws.send_json(HELLO)
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "text", "text": "open purchase invoices from Apex last month",
                      "context": {"screen": "dashboard"}})
        call, _ = until(ws, "call")
        assert call["tool"] == "navigate" and call["confirm"] is False
        assert call["args"] == {"screen": "purchaseInvoices", "params": {
            "supplier": "Apex", "from": "2026-11-01", "to": "2026-11-30"}}
        ws.send_json({"type": "result", "id": call["id"], "ok": True})
        done, _ = until(ws, "done")
        assert done["ok"] and done["path"] == "fast"
        assert done["say"] == "Opening Purchase invoices: supplier Apex, last month."


def test_search_opens_the_single_match():
    with connect(client()) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        ws.send_json({"type": "text", "text": "find invoice 4521"})
        call, _ = until(ws, "call")
        assert call["tool"] == "search" and call["args"] == {"type": "invoice", "query": "4521"}
        ws.send_json({"type": "result", "id": call["id"], "ok": True, "data": [
            {"title": "Invoice INV-4521", "screen": "salesInvoices", "params": {"customer": "X"}}]})
        nav, _ = until(ws, "call")
        assert nav["tool"] == "navigate" and nav["args"]["screen"] == "salesInvoices"
        ws.send_json({"type": "result", "id": nav["id"], "ok": True})
        done, _ = until(ws, "done")
        assert done["say"] == "Opening Invoice INV-4521."


def test_question_answered_from_query_result():
    with connect(client()) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        ws.send_json({"type": "text", "text": "what were total sales last month?"})
        call, _ = until(ws, "call")
        assert call["tool"] == "query" and call["args"]["name"] == "salesSummary"
        ws.send_json({"type": "result", "id": call["id"], "ok": True,
                      "data": {"say": "Sales last month were 4.2 lakh rupees from 96 invoices."}})
        done, _ = until(ws, "done")
        assert done["say"].startswith("Sales last month were 4.2 lakh")


def test_model_plans_risky_action_and_user_declines():
    llm = FakeLLM([{"say": "Creating the order.", "done": True, "calls": [
        {"tool": "action", "args": {"name": "createPurchaseOrder", "params": {
            "supplier": "Apex", "product": "Paracetamol", "quantity": 50}}}]}])
    with connect(client(llm)) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        ws.send_json({"type": "text",
                      "text": "create a purchase order for 50 paracetamol from Apex"})
        call, _ = until(ws, "call")
        assert call["tool"] == "action" and call["confirm"] is True
        ws.send_json({"type": "result", "id": call["id"], "ok": False, "declined": True})
        done, _ = until(ws, "done")
        assert done["path"] == "model" and done["say"] == "Okay, I didn't do that."
    system = llm.seen[0][0]["content"]
    assert "createPurchaseOrder" in system and "asks the person first" in system


def test_model_gets_results_then_answers():
    llm = FakeLLM([
        {"say": "", "done": False, "calls": [{"tool": "query", "args": {"name": "outstanding"}}]},
        {"say": "You have 12 unpaid invoices worth 1.1 lakh.", "done": True, "calls": []},
    ])
    with connect(client(llm)) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        ws.send_json({"type": "text", "text": "who owes us money and how much in total"})
        call, _ = until(ws, "call")
        ws.send_json({"type": "result", "id": call["id"], "ok": True,
                      "data": {"count": 12, "amount": 110000}})
        done, _ = until(ws, "done")
        assert done["say"] == "You have 12 unpaid invoices worth 1.1 lakh."
    assert '"count": 12' in llm.seen[1][-1]["content"]


def test_model_cannot_call_unknown_screens_or_fill_passwords():
    llm = FakeLLM([
        {"say": "", "done": False, "calls": [{"tool": "navigate", "args": {"screen": "admin"}}]},
        {"say": "", "done": False, "calls": [{"tool": "fill", "args": {"ref": "f2",
                                                                       "value": "hunter2"}}]},
        {"say": "I can't do that.", "done": True, "calls": []},
    ])
    ctx = {"fields": [{"ref": "f2", "label": "Password", "type": "password"}]}
    with connect(client(llm)) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        ws.send_json({"type": "text", "text": "log me in as admin", "context": ctx})
        done, seen = until(ws, "done")
        assert not [m for m in seen if m["type"] == "call"]
    assert "no screen called 'admin'" in llm.seen[1][-1]["content"]
    assert "password" in llm.seen[2][-1]["content"]


def speech_pcm(seconds_quiet=0.3, seconds_voice=0.8, seconds_after=1.0) -> bytes:
    rng = np.random.default_rng(1)
    quiet = rng.normal(0, 0.002, int(16000 * seconds_quiet))
    t = np.arange(int(16000 * seconds_voice)) / 16000
    voice = 0.3 * np.sin(2 * np.pi * 220 * t)
    after = rng.normal(0, 0.002, int(16000 * seconds_after))
    audio = np.concatenate([quiet, voice, after])
    audio = np.concatenate([audio, np.zeros(8000)])      # silence, past the cutoff
    return (audio * 32767).astype("<i2").tobytes()


def test_streamed_voice_becomes_a_command():
    with connect(client(transcriber=FakeTranscriber("Open stock."))) as ws:
        ws.send_json(HELLO)
        assert ws.receive_json()["stt"] is True
        ws.send_json({"type": "audio_start", "context": {}})
        assert ws.receive_json()["type"] == "listening"
        pcm = speech_pcm()
        for i in range(0, len(pcm), 3200):          # 100 ms frames, like the SDK
            ws.send_bytes(pcm[i:i + 3200])
        heard, _ = until(ws, "heard")
        assert heard["text"] == "Open stock."
        call, _ = until(ws, "call")
        assert call["args"]["screen"] == "stock"
        ws.send_json({"type": "result", "id": call["id"], "ok": True})
        assert until(ws, "done")[0]["ok"]


def test_wake_mode_ignores_other_talk():
    t = FakeTranscriber("I'll call you back later.")
    with connect(client(transcriber=t)) as ws:
        ws.send_json({**HELLO, "wake": ["Acme"]})
        ws.receive_json()
        ws.send_json({"type": "audio_start", "wake": True})
        assert ws.receive_json()["wake"] is True
        for i, frame in enumerate([speech_pcm()]):
            ws.send_bytes(frame)
        ignored, _ = until(ws, "ignored")
        assert "call you back" in ignored["text"]
        t.text = "Acme, open suppliers."
        ws.send_bytes(speech_pcm())
        heard, _ = until(ws, "heard")
        assert heard["text"] == "open suppliers."
        call, _ = until(ws, "call")
        assert call["args"]["screen"] == "suppliers"
        ws.send_json({"type": "result", "id": call["id"], "ok": True})
        until(ws, "done")


def test_spoken_answer_to_a_confirmation():
    from airhail_server.session import yes_or_no
    assert yes_or_no("Yes, do it.") is True and yes_or_no("haan") is True
    assert yes_or_no("No.") is False and yes_or_no("yes... no wait") is False
    assert yes_or_no("hmm what") is None
    t = FakeTranscriber("Yes please.")
    with connect(client(transcriber=t)) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        ws.send_json({"type": "audio_start", "purpose": "answer"})
        assert ws.receive_json()["answer"] is True
        ws.send_bytes(speech_pcm())
        answer, seen = until(ws, "answer")
        assert answer["yes"] is True
        assert not [m for m in seen if m["type"] in ("heard", "thinking", "call")]


def test_flat_params_from_the_model_are_tidied():
    from airhail_core.planner import normalize_args
    assert normalize_args("navigate", {"screen": "salesInvoices", "status": "unpaid"}) == \
        {"screen": "salesInvoices", "params": {"status": "unpaid"}}
    assert normalize_args("query", {"name": "x", "params": {"a": 1}}) == {"name": "x", "params": {"a": 1}}
    assert normalize_args("fill", {"ref": "f1", "value": "v"}) == {"ref": "f1", "value": "v"}


def test_light_model_reply_shapes_are_understood():
    from airhail_core.planner import normalize_call, parse_reply
    plan = parse_reply('{"say": "", "calls": [{"tool": "navigate", "screen": "stock"}], "done": true}')
    assert plan["calls"][0] == {"tool": "navigate", "args": {"screen": "stock"}}
    assert normalize_call(MANIFEST, "salesInvoices", {"customer": "Ravi", "status": "unpaid"}) == \
        ("navigate", {"screen": "salesInvoices", "params": {"customer": "Ravi", "status": "unpaid"}})
    assert normalize_call(MANIFEST, "outstanding", {}) == ("query", {"name": "outstanding", "params": {}})


def test_missing_task_name_is_inferred_from_its_params():
    from airhail_core.planner import normalize_call
    assert normalize_call(MANIFEST, "task", {"report": "gst", "from": "2026-11-01"}) == \
        ("task", {"name": "generateReport", "params": {"report": "gst", "from": "2026-11-01"}})


def test_a_manifest_over_the_limits_gets_a_warning():
    from airhail_core import protocol
    many = {**MANIFEST, "vocabulary": [f"Name {i}" for i in range(protocol.MAX_NAMES + 1)]}
    with TestClient(create_app(Settings(stt=False), log=lambda m: None)) as c, connect(c) as ws:
        ws.send_json({**HELLO, "manifest": many})
        ready = until(ws, "ready")[0]
        assert ready["warnings"] == ["vocabulary: only the first 500 of 501 are used"]
        ws.send_json(HELLO)
        assert "warnings" not in until(ws, "ready")[0]
