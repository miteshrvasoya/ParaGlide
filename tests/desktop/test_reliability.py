import json

import pytest

from airhail_core import llm as llm_mod
from airhail.agent import PLAN_SCHEMA, Agent, action_signature
from airhail_core.llm import FallbackLLM, LLMClient, LLMError, parse_fallbacks
from airhail.uitree import Element, UISnapshot


# -- loop detection -----------------------------------------------------------------
class ScriptLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.last_usage = {}

    def chat(self, messages):
        self.calls.append(messages)
        return self.replies.pop(0) if self.replies else '{"status":"done","message":"end"}'


def run_with(replies, results):
    """Agent whose executor returns the given results in order."""
    ui = UISnapshot("App", ["App"], [Element(i, "ButtonControl", f"b{i}", (0, 0, 9, 9))
                                     for i in range(1, 20)])
    res = iter(results)
    llm = ScriptLLM(replies)
    agent = Agent(llm, lambda: (None, ui), lambda a, s, u: next(res, "OK"),
                  max_steps=10, screenshot_mode="never", log=lambda *a: None)
    return agent.run("task"), llm


CLICK = '{"thought":"t","actions":[{"type":"click","element":3}],"status":"continue"}'


def test_same_failing_action_gets_warning_then_stops():
    result, llm = run_with([CLICK] * 5, ["UNCHANGED: clicked"] * 5)
    assert result.startswith("Needs you: I'm stuck")
    assert len(llm.calls) == 3
    assert "LOOP WARNING" in llm.calls[2][1]["content"][0]["text"]


def test_repeating_a_working_action_is_fine():
    result, llm = run_with([CLICK] * 3, ["OK"] * 3)
    assert result == "end" and len(llm.calls) == 4


def test_signature_ignores_reason_text():
    a = [{"type": "click", "element": 1, "reason": "x"}]
    b = [{"type": "click", "element": 1, "reason": "y"}]
    assert action_signature(a) == action_signature(b)


def test_schema_is_valid_json_and_lists_all_actions():
    s = json.loads(json.dumps(PLAN_SCHEMA))
    types = s["properties"]["actions"]["items"]["properties"]["type"]["enum"]
    assert {"click", "type", "open_url"} <= set(types)


# -- LLM client: strict JSON downgrade and backups -----------------------------------
class Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body)
        self.headers = {}

    def json(self):
        return self._body


def ok(text):
    return Resp(200, {"choices": [{"message": {"content": text}}]})


@pytest.fixture
def custom(monkeypatch):
    monkeypatch.setenv("AIRHAIL_BASE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("AIRHAIL_MODEL", "m")
    monkeypatch.setattr(llm_mod.LLMClient, "_sleep", lambda self, s: None)
    return llm_mod.get_provider("custom")


def test_schema_rejected_falls_back_to_plain(custom, monkeypatch):
    sent = []

    def post(url, headers, json, timeout):
        sent.append(json)
        if "response_format" in json:
            return Resp(400, {"error": "response_format json_schema not supported"})
        return ok("{}")

    monkeypatch.setattr(llm_mod.requests.Session, "post", lambda self, *a, **k: post(*a, **k))
    c = LLMClient(custom, schema=PLAN_SCHEMA)
    assert c.chat([]) == "{}"
    assert sent[0]["response_format"]["type"] == "json_schema"
    assert sent[1]["response_format"]["type"] == "json_object"
    assert "response_format" not in sent[2]
    assert c.json_mode == "none"


def test_backup_model_takes_over(custom, monkeypatch):
    def post(url, headers, json, timeout):
        return ok("hi") if json["model"] == "backup" else Resp(503, {"error": "down"})

    monkeypatch.setattr(llm_mod.requests.Session, "post", lambda self, *a, **k: post(*a, **k))
    logs = []
    f = FallbackLLM(LLMClient(custom), [("custom", "backup")], log=logs.append)
    assert f.chat([]) == "hi"
    assert f.model == "backup" and "switching to backup" in logs[0]
    f.reset()
    assert f.model == "m"
    # without backups, the error surfaces
    with pytest.raises(LLMError):
        FallbackLLM(LLMClient(custom), []).chat([])


def test_parse_fallbacks():
    assert parse_fallbacks("openrouter:a/b:free, gemini") == [
        ("openrouter", "a/b:free"), ("gemini", None)]
    assert parse_fallbacks("") == []
    with pytest.raises(ValueError):
        parse_fallbacks("chatgpt")
