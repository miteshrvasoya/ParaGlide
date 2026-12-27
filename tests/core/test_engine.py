"""Shared engine: manifest checks, the instant matcher, the planner's model loop, wake words."""

import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from demo_manifest import MANIFEST  # noqa: E402
from airhail_core import intents, protocol  # noqa: E402
from airhail_core.planner import Planner, parse_reply, system_prompt  # noqa: E402
from airhail_core.stt import wake_matcher  # noqa: E402

TODAY = date(2026, 12, 19)


def m(text):
    return intents.match(text, MANIFEST, TODAY)


def first(text):
    found = m(text)
    assert found, f"no instant match for {text!r}"
    return found.calls[0]


# -- manifest ----------------------------------------------------------------------

def test_manifest_rejects_bad_ids_and_duplicates():
    with pytest.raises(protocol.ManifestError):
        protocol.normalize_manifest({"app": {"name": "x"}, "screens": [{"id": "has space"}]})
    with pytest.raises(protocol.ManifestError):
        protocol.normalize_manifest({"app": {"name": "x"},
                                     "screens": [{"id": "a"}, {"id": "a"}]})


def test_validate_call_catches_wrong_ids_and_params():
    v = lambda tool, args, ctx=None: protocol.validate_call(MANIFEST, ctx or {}, tool, args)  # noqa: E731
    assert v("navigate", {"screen": "stock", "params": {"low": True}}) is None
    assert "no screen" in v("navigate", {"screen": "nope"})
    assert "no params" in v("navigate", {"screen": "stock", "params": {"colour": "red"}})
    assert "needs" in v("action", {"name": "createPurchaseOrder", "params": {"supplier": "x"}})
    assert "no search type" in v("search", {"type": "planet", "text": "x"})
    ctx = {"fields": [{"ref": "f1"}], "buttons": [{"ref": "b1"}]}
    assert v("fill", {"ref": "f1", "value": "x"}, ctx) is None
    assert v("fill", {"ref": "b1", "value": "x"}, ctx)          # a button isn't a field
    assert v("teleport", {})


# -- instant matcher ---------------------------------------------------------------

def test_navigate_with_name_and_dates():
    c = first("Open purchase invoices from Apex Traders for last month")
    assert c["tool"] == "navigate"
    assert c["args"]["screen"] == "purchaseInvoices"
    assert c["args"]["params"] == {"supplier": "Apex Traders", "from": "2026-11-01",
                                   "to": "2026-11-30"}


@pytest.mark.parametrize("text,screen,params", [
    ("unpaid sales invoices this month", "salesInvoices",
     {"status": "unpaid", "from": "2026-12-01", "to": "2026-12-19"}),
    ("show low stock", "stock", {"low": True}),
    ("open bills from Apex", "purchaseInvoices", {"supplier": "Apex"}),
    ("open stock", "stock", {}),
    ("go to the dashboard", "dashboard", {}),
    ("open company profile", "company", {}),
    ("take me to the overdue bills from Metro Wholesale", "purchaseInvoices",
     {"status": "overdue", "supplier": "Metro Wholesale"}),
    ("purchase invoices last 7 days", "purchaseInvoices", {"from": "2026-12-13", "to": "2026-12-19"}),
])
def test_navigate(text, screen, params):
    c = first(text)
    assert (c["tool"], c["args"]["screen"], c["args"].get("params", {})) == ("navigate", screen, params)


def test_financial_year_runs_april_to_march():
    c = first("sales invoices this financial year")
    assert c["args"]["params"] == {"from": "2026-04-01", "to": "2026-12-19"}


def test_search_and_query():
    c = first("find invoice 1042")
    assert c == {"tool": "search", "args": {"type": "invoice", "query": "1042"}}
    c = first("What were total sales this month?")
    assert c["tool"] == "query" and c["args"]["name"] == "salesSummary"
    assert c["args"]["params"] == {"from": "2026-12-01", "to": "2026-12-19"}
    assert first("how much is outstanding")["args"]["name"] == "outstanding"


def test_hindi_question():
    c = first("kitni sales hui aaj")
    assert c["args"]["name"] == "salesSummary"
    assert c["args"]["params"] == {"from": "2026-12-19", "to": "2026-12-19"}


@pytest.mark.parametrize("text", [
    "open settings",                                   # Users or Company profile? Ask the model.
    "create a purchase order for 50 pens",             # changes something
    "send the outstanding report to my accountant",
    "show me the invoices of customers who never paid on time",   # words it can't explain
])
def test_unclear_or_changing_requests_go_to_the_model(text):
    assert m(text) is None


def test_boolean_params_read_naturally():
    assert "True" not in m("show low stock").say


# -- planner, model path -----------------------------------------------------------

class ScriptedLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.seen = []

    def chat(self, messages):
        self.seen.append([dict(x) for x in messages])
        return json.dumps(self.replies.pop(0))


def run(llm, text, results=None, declined=()):
    calls = []

    def call(tool, args, confirm=False):
        calls.append((tool, args, confirm))
        if tool in declined:
            return {"ok": False, "declined": True}
        return {"ok": True, "data": (results or {}).get(tool, {})}

    out = Planner(llm).run(text, MANIFEST, {}, call, today=TODAY)
    return out, calls


def test_model_reply_shapes_from_light_models_are_accepted():
    llm = ScriptedLLM({"say": "Opening.", "done": True, "calls": [
        {"tool": "salesInvoices", "args": {"customer": "Ravi Shah", "status": "unpaid"}}]})
    out, calls = run(llm, "show me Ravi Shah's invoices that are still unpaid")
    assert out.ok and out.path == "model"
    assert calls == [("navigate", {"screen": "salesInvoices",
                                   "params": {"customer": "Ravi Shah", "status": "unpaid"}}, False)]


def test_risky_action_asks_first_and_stops_when_declined():
    llm = ScriptedLLM({"say": "Creating it.", "done": True, "calls": [
        {"tool": "action", "args": {"name": "createPurchaseOrder", "params": {
            "supplier": "Apex Traders", "product": "A4 paper ream", "quantity": 50}}}]})
    out, calls = run(llm, "create a purchase order for 50 A4 paper reams from Apex", declined={"action"})
    assert calls[0][2] is True                        # confirm=True
    assert "didn't" in out.say


def test_invalid_call_is_sent_back_to_the_model_not_run():
    llm = ScriptedLLM(
        {"say": "", "done": True, "calls": [{"tool": "navigate", "args": {"screen": "planets"}}]},
        {"say": "Opening stock.", "done": True,
         "calls": [{"tool": "navigate", "args": {"screen": "stock"}}]})
    out, calls = run(llm, "show me the invoices of customers who never paid on time")
    assert [c[1]["screen"] for c in calls] == ["stock"]
    assert "no screen" in llm.seen[1][-1]["content"]


def test_system_prompt_lists_the_app_and_an_example():
    p = system_prompt(MANIFEST, TODAY)
    assert "Acme Books" in p and "purchaseInvoices" in p and "2026-12-19" in p
    assert "Example reply" in p


def test_parse_reply_tolerates_code_fences():
    plan = parse_reply('```json\n{"say": "hi", "calls": [], "done": true}\n```')
    assert plan["say"] == "hi" and plan["done"] is True


# -- wake word ---------------------------------------------------------------------

def test_wake_matcher_is_forgiving():
    split = wake_matcher(["Acme", "Hey Acme"])
    assert split("Acme, show low stock") == (True, "show low stock")
    assert split("hey acne open the dashboard")[0] is True
    assert split("open the dashboard") == (False, "open the dashboard")
    assert split("Acme's bill is late")[0] is False              # about it, not to it


def test_short_wake_words_are_strict():
    split = wake_matcher(["Hey RX"])
    for said in ("Hey RX, open stock", "hey r.x. open stock", "Hey Rx open stock", "Okay RX: open stock",
                 "He or X, open stock"):
        assert split(said) == (True, "open stock"), said
    assert split("Hey RX.") == (True, "")
    for said in ("RX, open stock", "The RX for this patient", "Hey Alex, call me", "Hey, relax", "Hey, open the door",
                 "Pay RX", "He exported it", "Hey Rex, sit", "He or she", "Hey", "", "Our export is late"):
        assert split(said)[0] is False, said
    hey = wake_matcher(["Hey Maya"])
    assert hey("Hey Maya, open stock")[0] and not hey("Maya is on leave today")[0]
    assert not hey("Hey Riya, call me")[0] and not hey("Hey Maya's bill is late")[0]
    assert wake_matcher(["Hey", " ", "x"]) is None and wake_matcher([]) is None


def test_a_question_the_query_answers_takes_one_model_call():
    llm = ScriptedLLM({"say": "Checking.", "done": True, "calls": [
        {"tool": "query", "args": {"name": "salesSummary", "params": {}}}]})
    out, calls = run(llm, "roughly how are we doing lately", results={"query": {"total": 40}})
    assert out.ok and out.timing["model_rounds"] == 1
    assert out.say.endswith("total 40.")


def test_a_result_that_needs_putting_into_words_goes_back_to_the_model():
    llm = ScriptedLLM(
        {"say": "", "done": True, "calls": [{"tool": "query", "args": {"name": "salesSummary", "params": {}}}]},
        {"say": "Two batches.", "done": True, "calls": []})
    out, _ = run(llm, "roughly how are we doing lately", results={"query": [{"batch": 1}, {"batch": 2}]})
    assert out.say == "Two batches." and out.timing["model_rounds"] == 2


def test_a_query_the_model_wants_to_see_goes_back_to_the_model():
    llm = ScriptedLLM(
        {"say": "", "done": False, "calls": [{"tool": "query", "args": {"name": "salesSummary", "params": {}}}]},
        {"say": "Yes, plenty.", "done": True, "calls": []})
    out, _ = run(llm, "roughly how are we doing lately", results={"query": {"total": 40}})
    assert out.say == "Yes, plenty." and out.timing["model_rounds"] == 2
