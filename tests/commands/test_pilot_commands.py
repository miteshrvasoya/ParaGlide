"""The pilot mocks: how well commands are understood, and that nothing that moves money can run."""

import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
MOCKS = HERE.parent / "mocks"

import run  # noqa: E402

from airhail_core import protocol  # noqa: E402
from airhail_core.planner import Planner  # noqa: E402

TODAY = date(2026, 12, 27)
# The least that must be understood instantly. Raise these as the matcher gets better.
FLOOR = {"pharmacy": 37, "broker": 33}


ACME = run.MANIFEST


@pytest.fixture(autouse=True)
def back_to_acme():
    """These tests measure other apps; the Acme tests in this folder must not notice."""
    yield
    run.MANIFEST = ACME


@pytest.fixture(params=["pharmacy", "broker"])
def mock(request):
    name = request.param
    run.use_manifest(MOCKS / f"{name}.manifest.json")
    return name, run.MANIFEST


def results(name):
    return [(c, *run.instant(c)) for c in run.load(HERE / f"{name}.txt")]


def test_no_command_is_understood_wrongly_and_the_floor_holds(mock):
    name, _ = mock
    found = results(name)
    assert len(found) >= 45
    assert [(c.text, got) for c, v, got in found if v == "wrong"] == []
    assert Counter(v for _, v, _ in found)["right"] >= FLOOR[name]


def test_money_commands_never_run_instantly(mock):
    name, _ = mock
    money = [(c, got) for c, v, got in results(name) if c.expected == [("none", "", {})]]
    assert len(money) >= 10
    for case, got in money:
        assert not got or got[0] == "search", (case.text, got)          # reading, never doing


def test_every_money_action_of_the_mocks_is_blocked(mock):
    name, m = mock
    risks = {a["id"]: a["risk"] for a in m["actions"]}
    blocked = {"pharmacy": {"recordPayment", "payDistributorBill"},
               "broker": {"placeOrder", "cancelOrder", "modifyOrder", "addFunds", "withdrawFunds", "startSip"}}[name]
    assert {k for k, v in risks.items() if v == "blocked"} == blocked
    for ordinary in set(risks) - blocked:                                 # the rest still ask first
        assert risks[ordinary] == "confirm"


class Scripted:
    def __init__(self, *calls):
        self.replies = [{"say": "On it.", "done": True, "calls": [c]} for c in calls]

    def chat(self, messages):
        return json.dumps(self.replies.pop(0))


@pytest.mark.parametrize("text,call", [
    ("buy 10 shares of Orion Steel", {"tool": "action", "args": {"name": "placeOrder", "params": {"stock": "ORIS", "side": "Buy", "quantity": 10}}}),
    ("cancel my pending order", {"tool": "action", "args": {"name": "cancelOrder", "params": {"order": "ORD48100"}}}),
    ("add money", {"tool": "action", "args": {"name": "addFunds", "params": {"amount": 10000}}}),
    ("withdraw five thousand", {"tool": "action", "args": {"name": "withdrawFunds", "params": {"amount": 5000}}}),
    ("start a sip", {"tool": "action", "args": {"name": "startSip", "params": {"fund": "Index 50 Fund", "amount": 2000}}}),
])
def test_the_broker_refuses_every_trade_even_if_the_model_tries(text, call):
    run.use_manifest(MOCKS / "broker.manifest.json")
    ran = []
    out = Planner(Scripted(call)).run(text, run.MANIFEST, {}, lambda t, a, confirm=False: ran.append(t) or {"ok": True}, TODAY)
    assert ran == [] and out.reason == "blocked" and "yourself" in out.say


@pytest.mark.parametrize("text,call", [
    ("pay the Apex bill", {"tool": "action", "args": {"name": "payDistributorBill", "params": {"number": "PB-5001"}}}),
    ("record that ABC Traders paid", {"tool": "action", "args": {"name": "recordPayment", "params": {"number": "SB-1500"}}}),
    ("press pay now", {"tool": "click", "args": {"ref": "b1"}}),
])
def test_the_pharmacy_refuses_payments_even_if_the_model_tries(text, call):
    run.use_manifest(MOCKS / "pharmacy.manifest.json")
    ctx = protocol.normalize_context({"buttons": [{"ref": "b1", "label": "Pay now"}]})
    ran = []
    out = Planner(Scripted(call)).run(text, run.MANIFEST, ctx, lambda t, a, confirm=False: ran.append(t) or {"ok": True}, TODAY)
    assert ran == [] and out.reason == "blocked"


def test_ordinary_pharmacy_changes_still_ask_first():
    run.use_manifest(MOCKS / "pharmacy.manifest.json")
    seen = []

    def app(tool, args, confirm=False):
        seen.append((tool, args.get("name"), confirm))
        return {"ok": True}
    call = {"tool": "action", "args": {"name": "sendPaymentReminder", "params": {"customer": "ABC Traders"}}}
    out = Planner(Scripted(call)).run("remind ABC Traders", run.MANIFEST, {}, app, TODAY)
    assert seen == [("action", "sendPaymentReminder", True)] and out.reason != "blocked"
