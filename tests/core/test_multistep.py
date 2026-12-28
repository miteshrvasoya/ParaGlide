"""Commands that take several steps: they go in order, and stop where they must. The model is
scripted, so this tests what the engine does with a plan, not how well a real model plans."""

import json
from datetime import date

import pytest

from airhail_core import protocol
from airhail_core.planner import Planner

TODAY = date(2026, 12, 26)
MANIFEST = protocol.normalize_manifest({
    "screens": [{"id": "bills", "title": "Bills"}, {"id": "stock", "title": "Stock"}],
    "queries": [{"id": "lowStock", "title": "Low stock"}],
    "actions": [{"id": "createOrder", "title": "Create order", "risk": "confirm"},
                {"id": "remind", "title": "Send reminder", "risk": "confirm"},
                {"id": "pay", "title": "Pay bill", "risk": "blocked"}],
})
OPEN = {"tool": "navigate", "args": {"screen": "stock"}}
LOOK = {"tool": "query", "args": {"name": "lowStock"}}
ORDER = {"tool": "action", "args": {"name": "createOrder"}}
REMIND = {"tool": "action", "args": {"name": "remind"}}
PAY = {"tool": "action", "args": {"name": "pay"}}


def plan(*calls, done=True):
    return {"say": "On it.", "calls": list(calls), "done": done}


def run(replies, answers=(), **planner):
    """(what ran, with whether it was asked about first; the outcome; how often the model was asked)."""
    asked, ran, left = [], [], list(answers)

    class Model:
        def chat(self, messages):
            asked.append(messages)
            return json.dumps(replies[min(len(asked), len(replies)) - 1])

    def app(tool, args, confirm=False):
        ran.append((args.get("screen") or args.get("name"), confirm))
        return left.pop(0) if left else {"ok": True}

    out = Planner(Model(), **planner).run("sort out the stock for me", MANIFEST, {}, app, today=TODAY)
    return ran, out, len(asked)


def test_steps_run_in_order_and_each_change_asks_first():
    ran, out, _ = run([plan(OPEN, ORDER, REMIND)])
    assert ran == [("stock", False), ("createOrder", True), ("remind", True)] and out.ok and out.calls == 3


def test_what_one_step_found_is_shown_to_the_model_before_the_next():
    ran, out, rounds = run([plan(LOOK, done=False), plan(ORDER)], [{"ok": True, "data": {"item": "Pens"}}])
    assert [r[0] for r in ran] == ["lowStock", "createOrder"] and rounds == 2 and out.ok


@pytest.mark.parametrize("answer, reason", [({"ok": False, "declined": True}, "declined"),
                                            ({"ok": False, "error": "no such item"}, "app_error")])
def test_a_refused_or_failed_step_stops_the_ones_after_it(answer, reason):
    ran, out, _ = run([plan(ORDER, REMIND), plan()], [answer])
    assert [r[0] for r in ran] == ["createOrder"] and out.reason == reason


def test_money_in_the_middle_stops_there():
    ran, out, _ = run([plan(OPEN, PAY, REMIND)])
    assert [r[0] for r in ran] == ["stock"] and out.reason == "blocked"


def test_it_gives_up_rather_than_go_on_for_ever():
    ran, out, rounds = run([plan(LOOK, done=False)], max_rounds=3)
    assert rounds == 3 and len(ran) == 3 and not out.ok and out.reason == "gave_up"
