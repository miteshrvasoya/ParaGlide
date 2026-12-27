import json
import threading
from contextlib import contextmanager

import pytest
from PIL import Image

from airhail.agent import Agent, ParseError, extract_json, parse_plan
from airhail.executor import Executor, parse_keys
from airhail.safety import needs_confirmation
from airhail.screen import Monitor, Screenshot
from airhail.uitree import Element, UISnapshot


# -- parsing --------------------------------------------------------------
def test_extract_json_with_fence_and_chatter():
    text = 'Sure!\n```json\n{"thought": "a {brace} in text", "actions": []}\n```\nbye'
    assert extract_json(text)["thought"] == "a {brace} in text"


def test_extract_json_plain_with_trailing_text():
    assert extract_json('{"a": {"b": 1}} trailing')["a"]["b"] == 1


def test_parse_plan_rejects_unknown_action():
    with pytest.raises(ParseError):
        parse_plan('{"actions": [{"type": "format_disk"}]}')


def test_parse_plan_caps_actions_and_fixes_status():
    acts = [{"type": "wait", "seconds": 0}] * 12
    plan = parse_plan(json.dumps({"actions": acts, "status": "weird", "look": True}))
    assert len(plan.actions) == 8 and plan.status == "continue" and plan.look


def test_parse_plan_no_json():
    with pytest.raises(ParseError):
        parse_plan("I will click the button.")


# -- keys / safety --------------------------------------------------------
def test_parse_keys_aliases():
    assert parse_keys("Ctrl + Shift + Esc") == ["ctrl", "shift", "escape"]
    assert parse_keys("win") == ["winleft"]
    with pytest.raises(ValueError):
        parse_keys("ctrl+banana", valid={"ctrl"})


def test_needs_confirmation():
    assert needs_confirmation({"type": "click"}, "Send") is not None
    assert needs_confirmation({"type": "click"}, "Delete permanently") is not None
    assert needs_confirmation({"type": "click"}, "File") is None
    assert needs_confirmation({"type": "key", "keys": "Shift+Delete"}) is not None
    assert needs_confirmation({"type": "click", "confirm": True, "reason": "x"}) == "x"


# -- coordinates ----------------------------------------------------------
def test_screenshot_coordinate_round_trip():
    shot = Screenshot(Image.new("RGB", (1280, 720)), 0.5, Monitor(100, 50, 2560, 1440))
    assert shot.to_physical(640, 360) == (1380, 770)
    assert shot.to_model(1380, 770) == (640, 360)


# -- agent loop with fakes -------------------------------------------------
class FakeGuard:
    def __init__(self):
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()

    stopped = property(lambda s: s.stop_event.is_set())
    paused = property(lambda s: s.pause_event.is_set())

    @contextmanager
    def acting(self):
        yield


class FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, messages):
        self.calls.append(messages)
        return self.replies.pop(0)


def make_ui():
    return UISnapshot("Notepad", ["Notepad"], [
        Element(1, "EditControl", "Text editor", (0, 0, 800, 600)),
        Element(2, "ButtonControl", "Send", (800, 0, 900, 40)),
        Element(3, "EditControl", "Password", (0, 600, 200, 640), is_password=True),
    ])


def make_agent(replies, confirm_answer=True):
    shot = Screenshot(Image.new("RGB", (640, 360)), 0.5, Monitor(0, 0, 1280, 720))
    ui = make_ui()
    asked = []

    def confirm(desc, reason):
        asked.append(desc)
        return confirm_answer

    ex = Executor(FakeGuard(), confirm, lambda: True, dry_run=True)
    llm = FakeLLM(replies)
    agent = Agent(llm, lambda: (shot, ui), ex, max_steps=5, log=lambda *a: None)
    return agent, llm, ex, asked


def test_agent_completes_task():
    agent, llm, _, _ = make_agent([
        '{"thought":"type","actions":[{"type":"type","element":1,"text":"hi"}],"status":"continue"}',
        '{"thought":"ok","actions":[],"status":"done","message":"Typed hi."}',
    ])
    assert agent.run("type hi") == "Typed hi."
    # second request includes the result of the first step
    assert "OK (dry run" in llm.calls[1][1]["content"][0]["text"]
    # the screenshot is sent as an image part
    assert llm.calls[0][1]["content"][1]["type"] == "image_url"


def test_agent_recovers_from_bad_json():
    agent, _, _, _ = make_agent(["no json here", '{"status":"done","message":"ok"}'])
    assert agent.run("x") == "ok"


def test_risky_click_asks_and_respects_no():
    agent, llm, _, asked = make_agent([
        '{"actions":[{"type":"click","element":2}],"status":"continue"}',
        '{"status":"done","message":"skipped"}',
    ], confirm_answer=False)
    agent.run("send it")
    assert asked == ['click "Send"']
    assert "SKIPPED" in llm.calls[1][1]["content"][0]["text"]


def test_password_field_refused():
    _, _, ex, _ = make_agent([])
    result = ex({"type": "type", "element": 3, "text": "secret"}, None, make_ui())
    assert result.startswith("REFUSED")


def test_missing_element_is_error():
    _, _, ex, _ = make_agent([])
    assert ex({"type": "click", "element": 99}, None, make_ui()).startswith("ERROR")


def test_stop_flag_ends_run():
    agent, _, ex, _ = make_agent(['{"actions":[{"type":"wait","seconds":1}]}'] * 5)
    ex.guard.stop_event.set()
    assert agent.run("x", should_stop=lambda: ex.guard.stopped) == "Stopped."
