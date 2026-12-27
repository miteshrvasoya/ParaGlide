"""Apps with hundreds of screens: the model sees what fits, can look further, and nothing is
dropped in silence."""

import json
import sys
import time
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from big_app import BIG, OTHER_WORDS, TUNED, UNSEEN, manifest  # noqa: E402
from demo_manifest import MANIFEST  # noqa: E402
from airhail_core import intents, protocol, retrieval  # noqa: E402
from airhail_core.planner import Planner, system_prompt  # noqa: E402

TODAY = date(2026, 12, 19)


class ScriptedLLM:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def chat(self, messages):
        self.seen.append([dict(x) for x in messages])
        return json.dumps(self.replies.pop(0))


def run(text, *replies, history=None, context=None):
    llm, calls = ScriptedLLM(*replies), []

    def call(tool, args, confirm=False):
        calls.append((tool, args, confirm))
        return {"ok": True, "data": {}}
    out = Planner(llm).run(text, BIG, context or {}, call, today=TODAY, history=history)
    return out, calls, llm.seen


def seven_times():
    raw = manifest()
    raw["screens"] = [{**s, "id": f"{s['id']}{n}", "title": f"{s['title']} {n}"} for n in range(7)
                      for s in raw["screens"]][:2000]
    return raw


def offered(text, before="", screen=""):
    return [s["id"] for s in retrieval.pick(BIG, text, before, screen)["screens"]]


@pytest.mark.parametrize("text, wanted", TUNED + UNSEEN)
def test_the_right_screen_is_among_the_first_ten(text, wanted):
    assert set(wanted.split()) & set(offered(text)[:10])


def test_the_prompt_stays_small_however_large_the_app():
    raw = manifest()
    small = protocol.normalize_manifest({**raw, "screens": raw["screens"][:30], "queries": raw["queries"][:15],
                                         "actions": raw["actions"][:15]})
    assert not retrieval.is_large(small)
    most = max(len(system_prompt(retrieval.pick(BIG, t), TODAY)) for t, _ in TUNED + UNSEEN + OTHER_WORDS)
    # The names of the 270 other screens come on top.
    assert most < len(system_prompt(small, TODAY)) * 2.2 and most < len(system_prompt(BIG, TODAY)) * 0.6
    huge = protocol.normalize_manifest(seven_times())
    p = system_prompt(retrieval.pick(huge, "show the tyres"), TODAY)
    assert len(p) < 18_000 and "Areas of the app: Sales, " in p and "Other screens" not in p


def test_every_screen_of_a_300_screen_app_is_at_least_named():
    p = system_prompt(retrieval.pick(BIG, "which of our folks resigned recently"), TODAY)
    assert all(s["id"] in p for s in BIG["screens"])
    odd = {**BIG, "screens": [*BIG["screens"], {**BIG["screens"][0], "id": "s17", "title": "Night watch"}]}
    assert "s17 (Night watch)" in system_prompt(retrieval.pick(odd, "open fleet"), TODAY)


def test_small_apps_are_sent_whole():
    assert retrieval.pick(MANIFEST, "anything") is MANIFEST
    assert retrieval.TOOL not in system_prompt(MANIFEST, TODAY)


def test_what_is_on_screen_and_what_was_said_before_count():
    assert "tyres" not in offered("change the second one")
    here = offered("change the second one", screen="tyres")
    assert "tyres" in here and "vehicles" in here                 # and its neighbours
    assert "tyres" in offered("change the second one", screen="Tyres")
    assert "warrantyClaims" in offered("only the unpaid ones", before="open the warranty claims")[:5]
    assert offered("open the tyres", before="open the warranty claims")[0] == "tyres"


def test_the_model_can_look_further():
    look = {"say": "Let me look.", "done": False, "calls": [
        {"tool": "find_functions", "args": {"words": "leave requests"}}]}
    go = {"say": "Opening leave requests.", "done": True, "calls": [
        {"tool": "navigate", "args": {"screen": "leaveRequests"}}]}
    out, calls, seen = run("मुझे कर्मचारियों की छुट्टियां देखनी हैं और रद्द करनी हैं", look, go)
    assert out.ok and out.calls == 1 and calls == [("navigate", {"screen": "leaveRequests"}, False)]
    assert "leaveRequests: " not in seen[0][0]["content"] and "leaveRequests, " in seen[0][0]["content"]
    assert "leaveRequests: Attendance > Leave requests; params: from(date)" in seen[1][-1]["content"]


def test_looking_is_never_the_end():
    look = {"say": "", "done": True, "calls": [{"tool": "find_functions", "args": {"words": "xyzzy"}}]}
    out, calls, seen = run("do the xyzzy", look, {"say": "This app can't do that.", "calls": [], "done": True,
                                                  "unable": True})
    assert not calls and out.reason == "unable" and "Nothing has these words" in seen[1][-1]["content"]


def test_an_area_is_listed_whole():
    found = retrieval.find(BIG, "Fleet")
    assert len(found["screens"]) == 15 and {s["group"] for s in found["screens"]} == {"Fleet"}


def test_risky_actions_that_were_not_listed_still_ask():
    act = {"say": "Approving.", "done": True, "calls": [
        {"tool": "action", "args": {"name": "approvePayslips", "params": {"id": "7"}}}]}
    hidden = "approveSalaryStructures"
    act["calls"][0]["args"]["name"] = hidden
    out, calls, seen = run("please sign off number 7", act)
    assert hidden + ": " not in seen[0][0]["content"]
    assert calls[0][2] is True


def test_limits_are_said_aloud(monkeypatch):
    assert BIG["warnings"] == [] and len(BIG["screens"]) == 300
    monkeypatch.setattr(protocol, "MAX_ITEMS", 100)
    raw = manifest()
    raw["screens"][0]["params"] = {"city": {"type": "enum", "enum": [f"c{i}" for i in range(80)]}}
    m = protocol.normalize_manifest(raw)
    assert len(m["screens"]) == 100
    assert "screens: only the first 100 of 300 are used" in m["warnings"]
    assert any("quotations.city has 80 values" in w for w in m["warnings"])


def test_two_thousand_screens_are_quick():
    raw = seven_times()
    m = protocol.normalize_manifest(raw)
    assert len(m["screens"]) == 2000
    intents.match("show the tyres of truck 9", m, TODAY)            # the first time is slower
    t = time.perf_counter()
    for _ in range(5):
        intents.match("show the tyres of truck 9 except the old ones", m, TODAY)
        part = retrieval.pick(m, "show the tyres of truck 9 except the old ones")
    assert (time.perf_counter() - t) / 5 < 0.15
    assert part["screens"][0]["title"].startswith("Tyres") and len(part["screens"]) == 30
