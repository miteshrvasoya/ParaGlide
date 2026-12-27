"""Payments, transfers and trades never run by voice, whatever the app or the model says."""

import json
from datetime import date

import pytest

from airhail_core import appconfig, openapi, protocol, safety
from airhail_core.planner import Planner, system_prompt

TODAY = date(2026, 12, 27)


def manifest(*actions):
    return protocol.normalize_manifest({
        "app": {"name": "Test"}, "screens": [{"id": "home", "title": "Home"}],
        "actions": [{"id": i, "title": t, **({"risk": r} if r else {})} for i, t, r in actions]})


class ScriptedLLM:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def chat(self, messages):
        self.seen.append([dict(x) for x in messages])
        return json.dumps(self.replies.pop(0))


def go(m, text, reply, context=None):
    calls = []

    def call(tool, args, confirm=False):
        calls.append((tool, args))
        return {"ok": True}
    out = Planner(ScriptedLLM(reply)).run(text, m, protocol.normalize_context(context or {}), call, TODAY)
    return out, calls


def act(name, **params):
    return {"say": "On it.", "done": True, "calls": [{"tool": "action", "args": {"name": name, "params": params}}]}


@pytest.mark.parametrize("ident,title", [
    ("payInvoice", "Pay supplier invoice"), ("make_payment", "Settle bill"), ("placeOrder", "Place order"),
    ("buyStock", "Buy shares"), ("sellHoldings", "Sell"), ("withdrawFunds", "Withdraw money"),
    ("addMoney", "Add money to wallet"), ("squareOff", "Square off positions"),
    ("recordRefund", "Refund customer"), ("transfer", "Fund transfer to bank"), ("sipInvest", "Invest in SIP"),
])
def test_money_actions_are_blocked_even_when_the_app_says_safe(ident, title):
    m = manifest((ident, title, "safe"))
    assert m["actions"][0]["risk"] == "blocked"
    out, calls = go(m, "do it", act(ident))
    assert calls == [] and out.reason == "blocked" and not out.ok
    assert out.say == safety.BLOCKED_SAY


def test_the_app_can_block_any_action_by_itself():
    m = manifest(("closeBooks", "Close the books", "blocked"))
    out, calls = go(m, "close the books", act("closeBooks"))
    assert calls == [] and out.reason == "blocked"


@pytest.mark.parametrize("ident,title", [
    ("createPurchaseOrder", "Create purchase order"), ("stockTransfer", "Transfer stock to branch"),
    ("addCustomer", "Add customer"), ("markUnpaid", "Mark invoice unpaid"), ("sendReminder", "Send payment reminder"),
    ("lendBook", "Lend a book"), ("duplicateInvoice", "Duplicate last invoice"),
])
def test_ordinary_writes_are_not_blocked(ident, title):
    """The block must not get in the way of normal work: they still run, after a yes."""
    m = manifest((ident, title, "confirm"))
    assert m["actions"][0]["risk"] == "confirm"
    out, calls = go(m, "do it", act(ident))
    assert calls and calls[0][0] == "action"


def test_pay_buttons_are_blocked_but_payment_tabs_are_not():
    ctx = {"buttons": [{"ref": "b1", "label": "Pay now"}, {"ref": "b2", "label": "Payments"},
                       {"ref": "b3", "label": "Place order"}, {"ref": "b4", "label": "Buy"},
                       {"ref": "b5", "label": "Unpaid"}, {"ref": "b6", "label": "Orders"}]}
    m = manifest()

    def click(ref):
        return go(m, "click it", {"say": "", "done": True, "calls": [{"tool": "click", "args": {"ref": ref}}]}, ctx)
    for ref in ("b1", "b3", "b4"):
        out, calls = click(ref)
        assert calls == [] and out.reason == "blocked", ref
    for ref in ("b2", "b5", "b6"):
        out, calls = click(ref)
        assert calls and out.reason != "blocked", ref


def test_a_blocked_call_stops_the_whole_request():
    """Not even the earlier steps of the same plan are repeated or retried after the refusal."""
    m = manifest(("buyStock", "Buy shares", None))
    llm = ScriptedLLM(act("buyStock"), act("buyStock"))
    calls = []
    out = Planner(llm).run("buy tcs", m, {}, lambda t, a, confirm=False: calls.append(t) or {"ok": True}, TODAY)
    assert calls == [] and len(llm.seen) == 1 and out.reason == "blocked"


def test_the_model_is_told_about_blocked_actions():
    m = manifest(("buyStock", "Buy shares", None))
    p = system_prompt(m, TODAY)
    assert "BLOCKED" in p and "Never pay, transfer money" in p


def test_openapi_import_blocks_money_endpoints():
    body = {"content": {"application/json": {"schema": {"type": "object", "properties": {"name": {"type": "string"}}}}}}
    spec = {"openapi": "3.0.0", "info": {"title": "x", "version": "1"}, "paths": {
        "/payments": {"post": {"operationId": "createPayment", "summary": "Create a payment", "requestBody": body}},
        "/customers": {"post": {"operationId": "createCustomer", "summary": "Create a customer",
                                "requestBody": body}}}}
    config, _ = openapi.Importer(spec).run(["POST /*"])
    risks = {k: v["risk"] for k, v in config["actions"].items()}
    assert risks == {"createPayment": "blocked", "createCustomer": "confirm"}


def test_config_file_keeps_blocked_and_still_confirms_other_writes():
    cfg = {"version": 1, "app": {"name": "X"}, "api": {"base": "/api"}, "actions": {
        "closeMonth": {"title": "Close month", "request": {"method": "POST", "path": "close"}, "risk": "blocked"},
        "addNote": {"title": "Add note", "request": {"method": "POST", "path": "notes"}, "risk": "safe"}}}
    assert appconfig.check(cfg)[0] == []
    risks = {a["id"]: a["risk"] for a in appconfig.manifest_of(cfg)["actions"]}
    assert risks == {"closeMonth": "blocked", "addNote": "confirm"}
    assert {a["id"]: a["risk"] for a in protocol.normalize_manifest(appconfig.manifest_of(cfg))["actions"]} == risks
