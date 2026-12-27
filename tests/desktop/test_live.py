"""Live mode against a scripted fake Live API session (no network)."""

import asyncio
from types import SimpleNamespace as NS

import numpy as np
import pytest
from PIL import Image

from airhail import live as live_mod
from airhail.uitree import UISnapshot


def call(id, name, **args):
    return NS(id=id, name=name, args=args)


def tool_msg(*calls):
    return NS(tool_call=NS(function_calls=list(calls)), server_content=None,
              session_resumption_update=None, go_away=None, tool_call_cancellation=None)


def content_msg(**kw):
    sc = NS(interrupted=False, input_transcription=None, output_transcription=None,
            model_turn=None, turn_complete=False)
    for k, v in kw.items():
        setattr(sc, k, v)
    return NS(tool_call=None, server_content=sc, session_resumption_update=None,
              go_away=None, tool_call_cancellation=None)


class FakeSession:
    """Replies to each client turn / tool response with the next scripted messages."""

    def __init__(self, script):
        self.script = list(script)
        self.sent = []           # (kind, payload)
        self.q = None

    async def __aenter__(self):
        self.q = asyncio.Queue()
        return self

    async def __aexit__(self, *a):
        return False

    def _reply(self):
        if self.script:
            for m in self.script.pop(0):
                self.q.put_nowait(m)

    async def send_client_content(self, turns, turn_complete=True):
        self.sent.append(("text", turns["parts"][0]["text"]))
        self._reply()

    async def send_realtime_input(self, **kw):
        if "video" in kw:
            self.sent.append(("video", kw["video"].mime_type))
        elif "audio" in kw:
            self.sent.append(("audio", len(kw["audio"].data)))
        elif kw.get("audio_stream_end"):
            self.sent.append(("audio_end", None))
            self._reply()

    async def send_tool_response(self, function_responses):
        self.sent.append(("tool_response", [(r.name, r.response) for r in function_responses]))
        self._reply()

    async def receive(self):
        while True:
            m = await self.q.get()
            if m is None:
                return
            yield m

    async def close(self):
        self.q.put_nowait(None)


def shot():
    return NS(image=Image.new("RGB", (1024, 576), "white"))


def make_agent(script, executed):
    session = FakeSession(script)
    snap = UISnapshot(active_window="Notepad", elements=[])

    def execute(action, s, ui):
        executed.append(action)
        return "OK"

    agent = live_mod.LiveAgent(lambda: (shot(), snap), execute, speak=False,
                               session_factory=lambda *a: session, idle_timeout=5)
    return agent, session


def test_text_command_runs_tools_and_finishes():
    executed = []
    script = [
        [tool_msg(call("1", "do_actions", actions=[{"type": "open_app", "name": "notepad"},
                                                   {"type": "type", "text": "hi"}]))],
        [tool_msg(call("2", "finish", status="done", message="Typed hi in Notepad."))],
    ]
    agent, session = make_agent(script, executed)
    try:
        result = agent.run("open notepad and type hi")
    finally:
        agent.close()
    assert result == "Typed hi in Notepad."
    assert [a["type"] for a in executed] == ["open_app", "type"]
    kinds = [k for k, _ in session.sent]
    assert kinds[0] == "video"            # marked frame first, then the task
    assert session.sent[1][0] == "text" and "open notepad" in session.sent[1][1]
    responses = [p for k, p in session.sent if k == "tool_response"]
    assert responses[0][0][1]["results"] == ["OK", "OK"]
    assert "screen" in responses[0][0][1]


def test_voice_goes_straight_in_and_need_user():
    executed = []
    script = [
        [content_msg(input_transcription=NS(text="reply to Ravi")),
         tool_msg(call("1", "finish", status="need_user", message="Which Ravi?"))],
    ]
    agent, session = make_agent(script, executed)
    try:
        result = agent.run(audio=np.zeros(16000, dtype=np.float32))
    finally:
        agent.close()
    assert result == "Needs you: Which Ravi?"
    assert ("audio_end", None) in session.sent
    assert sum(n for k, n in session.sent if k == "audio") == 32000   # 1 s of 16-bit PCM
    assert executed == []


def test_repeated_failing_actions_stop():
    executed = []
    bad = [{"type": "click", "x": 5, "y": 5}]
    script = [[tool_msg(call(str(i), "do_actions", actions=bad))] for i in range(5)]
    session = FakeSession(script)
    snap = UISnapshot(active_window="X", elements=[])
    agent = live_mod.LiveAgent(lambda: (shot(), snap),
                               lambda a, s, u: (executed.append(a), "UNCHANGED: nothing")[1],
                               speak=False, session_factory=lambda *a: session, idle_timeout=5)
    try:
        result = agent.run("click the thing")
    finally:
        agent.close()
    assert "stuck" in result
    assert len(executed) == 3


def test_stop_and_closed_connection():
    executed = []
    agent, session = make_agent([[]], executed)   # model never answers
    try:
        assert agent.run("anything", should_stop=lambda: True) == "Stopped."
        session.q.put_nowait(None)                 # server hangs up
        import time
        time.sleep(0.3)
        assert not agent._connected.is_set()
    finally:
        agent.close()


def test_real_sdk_config_builds():
    pytest.importorskip("google.genai")
    cfg = live_mod.live_config()
    names = [f.name for f in cfg.tools[0].function_declarations]
    assert names == ["look", "do_actions", "finish"]
    assert all(f.behavior.value == "BLOCKING" for f in cfg.tools[0].function_declarations)
    assert cfg.response_modalities == ["AUDIO"]


def test_live_available_needs_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert "GEMINI_API_KEY" in live_mod.live_available()


def test_pcm16():
    out = live_mod.pcm16(np.array([0.0, 1.0, -1.0, 2.0], dtype=np.float32))
    assert np.frombuffer(out, "<i2").tolist() == [0, 32767, -32767, 32767]


# -- reconnecting ---------------------------------------------------------------

class DroppingSession(FakeSession):
    """Hangs up instead of accepting the first tool response."""

    async def send_tool_response(self, function_responses):
        self.q.put_nowait(None)
        raise ConnectionError("socket closed")


def server(*sessions):
    """Session factory handing out the given sessions in order; records handles."""
    handles, pool = [], list(sessions)

    def factory(handle):
        handles.append(handle)
        if not pool:
            raise ConnectionError("server unavailable")
        return pool.pop(0)
    return factory, handles


def run_agent(factory, task, executed, result="OK"):
    snap = UISnapshot(active_window="Notepad", elements=[])
    agent = live_mod.LiveAgent(lambda: (shot(), snap),
                               lambda a, s, u: (executed.append(a), result)[1],
                               speak=False, session_factory=factory, idle_timeout=5,
                               log=lambda *a: None)
    try:
        return agent.run(task), agent
    finally:
        agent.close()


def test_dropped_connection_reconnects_and_sends_results_as_text():
    executed = []
    first = DroppingSession([
        [tool_msg(call("1", "do_actions", actions=[{"type": "open_app", "name": "notepad"}]))]])
    second = FakeSession([[tool_msg(call("9", "finish", status="done", message="Opened."))]])
    factory, handles = server(first, second)
    result, agent = run_agent(factory, "open notepad", executed)
    assert result == "Opened."
    assert agent.reconnects == 1
    assert len(executed) == 1                    # the action was not repeated
    catch_up = [t for k, t in second.sent if k == "text"][0]
    assert "connection was renewed" in catch_up
    assert "Task: open notepad" in catch_up      # no resume handle: task is re-sent
    assert '"results": ["OK"]' in catch_up and "Current screen" in catch_up
    assert handles == [None, None]


def test_go_away_switches_connection_with_resume_handle():
    executed = []
    upd = tool_msg()
    upd.tool_call = None
    upd.session_resumption_update = NS(new_handle="h-123", resumable=True)
    bye = tool_msg()
    bye.tool_call = None
    bye.go_away = NS(time_left="30s")
    first = FakeSession([[upd, bye]])
    second = FakeSession([[tool_msg(call("2", "finish", status="done", message="All set."))]])
    factory, handles = server(first, second)
    result, agent = run_agent(factory, "do it", executed)
    assert result == "All set."
    assert handles == [None, "h-123"]            # the second connection resumed the session
    catch_up = [t for k, t in second.sent if k == "text"][0]
    assert "Task:" not in catch_up               # resumed session remembers the task
    assert agent.reconnects == 1


def test_gives_up_when_server_stays_down():
    executed = []
    first = DroppingSession([
        [tool_msg(call("1", "do_actions", actions=[{"type": "key", "keys": "ctrl+s"}]))]])
    factory, handles = server(first)             # nothing to reconnect to
    result, agent = run_agent(factory, "save", executed)
    assert "couldn't be renewed" in result
    assert len(handles) == 4                     # first connect + 3 retries


def test_voice_is_streamed_while_recording():
    executed = []
    script = [[tool_msg(call("1", "finish", status="done", message="Heard you."))]]
    agent, session = make_agent(script, executed)
    try:
        feed = agent.begin_stream()
        for _ in range(5):                       # 5 x 100 ms of "speech" while recording
            feed(np.zeros(1600, dtype=np.float32))
        import time
        time.sleep(0.2)
        audio_before_end = [n for k, n in session.sent if k == "audio"]
        result = agent.run(audio=np.zeros(8000, np.float32), streamed=True)
    finally:
        agent.close()
    assert result == "Heard you."
    assert len(audio_before_end) == 5            # sent before recording ended
    assert sum(n for k, n in session.sent if k == "audio") == 5 * 3200   # not sent twice
    assert ("audio_end", None) in session.sent
