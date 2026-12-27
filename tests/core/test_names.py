"""Names in confirmations: right, or not there at all."""

import json
from datetime import date

import pytest

from airhail_core import protocol
from airhail_core.names import Names, kind_of
from airhail_core.openapi import Importer
from airhail_core.planner import Planner

MANIFEST = protocol.normalize_manifest({
    "app": {"name": "Library"},
    "search": [{"type": "member"}, {"type": "book"}],
    "queries": [{"id": i, "title": t} for i, t in [
        ("listBooks", "Book list"), ("bookLoans", "Book loans"), ("loansByMember", "Loans of a member"),
        ("salesOrders", "Sales orders"), ("purchaseOrders", "Purchase orders"), ("overview", "Overview")]],
    "actions": [{"id": "act", "title": "Act", "risk": "confirm", "params": {
        "bookId": "id", "memberId": "id", "orderId": "id", "purchaseOrderId": "id", "id": "id", "loan_no": "id",
        "who": {"type": "id", "of": "member"}, "quantity": "number", "title": "string"}}],
})
ACT = MANIFEST["actions"][0]


def names(params, *lookups):
    n = Names()
    for tool, what, data in lookups:
        n.learn(MANIFEST, tool, {"type" if tool == "search" else "name": what}, data)
    return n.of(ACT, params)


BOOKS = ("query", "listBooks", {"count": 2, "items": [{"id": 1, "title": "Moon Soup"}, {"id": 2, "title": "Paper Fox"}]})
MEMBERS = ("search", "member", [{"title": "Ravi Kulkarni", "screen": "member", "params": {"number": 1}}])


@pytest.mark.parametrize("params, lookups, expected", [
    # the same number for different things
    ({"bookId": "1", "memberId": 1}, [BOOKS, MEMBERS], {"bookId": "Moon Soup", "memberId": "Ravi Kulkarni"}),
    ({"memberId": "1"}, [BOOKS], {}),
    ({"bookId": "1"}, [MEMBERS], {}),
    # "book loans" are loans: loan 1 isn't book 1
    ({"bookId": "1"}, [("query", "bookLoans", [{"id": 1, "title": "Loan to Leo"}])], {}),
    ({"memberId": "1"}, [("query", "loansByMember", [{"id": 1, "name": "Paper Fox"}])], {}),
    ({"loan_no": "1"}, [("query", "loansByMember", [{"id": 1, "name": "Paper Fox"}])], {"loan_no": "Paper Fox"}),
    # two kinds of order with the same number
    ({"orderId": "5"}, [("query", "salesOrders", [{"id": 5, "title": "Chairs"}]),
                        ("query", "purchaseOrders", [{"id": 5, "title": "Paper"}])], {}),
    ({"purchaseOrderId": "5"}, [("query", "salesOrders", [{"id": 5, "title": "Chairs"}])], {}),
    # the app contradicts itself
    ({"bookId": "1"}, [BOOKS, ("query", "listBooks", [{"id": 1, "title": "Other"}])], {}),
    # ids nobody looked up, and params that aren't clearly ids of something
    ({"bookId": "9"}, [BOOKS], {}),
    ({"id": "1", "quantity": 1, "title": "1"}, [BOOKS, MEMBERS], {}),
    ({"who": "1"}, [BOOKS, MEMBERS], {"who": "Ravi Kulkarni"}),
    # inside other records
    ({"memberId": "4", "bookId": "7"}, [("query", "overview", {"id": 7, "name": "North branch", "members": [
        {"id": 4, "first_name": "Leo", "last_name": "Grant"}], "latest": {"book_id": 7, "book_title": "Red Hill"}})],
     {"memberId": "Leo Grant", "bookId": "Red Hill"}),
])
def test_the_right_name_or_none(params, lookups, expected):
    assert names(params, *lookups) == expected


def test_names_are_cleaned():
    got = names({"bookId": 1}, ("query", "listBooks", [{"id": 1, "title": 'A" (2)?\n\u202eevil ' + "x" * 200}]))["bookId"]
    assert '"' not in got and "\n" not in got and "\u202e" not in got and len(got) <= 60


@pytest.mark.parametrize("junk", [None, 5, "x", [None, 3, []], {"id": {}, "name": []}, {"items": {"id": True, "name": "x"}},
                                  [{"title": 3, "params": 4}], {"": {"": [{}]}}])
def test_odd_answers_do_no_harm(junk):
    assert names({"bookId": 1}, ("query", "listBooks", junk), ("search", "book", junk), ("search", "", junk)) == {}


def test_a_large_or_endless_answer_is_quick():
    deep = {"id": 1, "name": "a"}
    for _ in range(500):
        deep = {"data": deep}
    names({"bookId": 1}, ("query", "listBooks", [{"id": i, "title": f"t{i}"} for i in range(100_000)]),
          ("query", "listBooks", deep))


def test_kinds():
    assert kind_of("listOverdueBooks") == ("overdue", "book")
    assert kind_of("Loans by member") == ("loan",)
    assert kind_of("companies") == ("company",) and kind_of("Boxes") == ("box",)


def test_the_model_cannot_supply_the_name():
    """It says one book and passes the id of another: the question tells the truth."""
    replies = [{"say": "", "calls": [{"tool": "query", "args": {"name": "listBooks"}}], "done": False},
               {"say": "", "done": True, "calls": [        # refused: the action has no such param
                   {"tool": "action", "args": {"name": "act", "params": {"bookId": "2"}, "names": {"bookId": "Moon Soup"}}}]},
               {"say": "Lending Moon Soup.", "done": True, "calls": [
                   {"tool": "action", "args": {"name": "act", "params": {"bookId": "2"}}}]}]

    class Model:
        def chat(self, messages):
            return json.dumps(replies.pop(0))
    steps, answer = Planner(Model(), log=lambda m: None).steps("lend moon soup", MANIFEST, {}, today=date(2026, 12, 26)), None
    while True:
        s = steps.send(answer)
        if s.kind == "model":
            answer = Model().chat(s.messages)
        elif s.kind == "call" and s.confirm:
            break
        else:
            answer = {"ok": True, "data": BOOKS[2]} if s.kind == "call" else None
    assert s.names == {"bookId": "Paper Fox"} and s.args["params"] == {"bookId": "2"}


def test_imported_ids_know_what_they_belong_to():
    config, _ = Importer({"info": {"title": "T"}, "paths": {"/api/purchase-orders/{id}": {"delete": {"parameters": [
        {"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}]}}}}).run(["*"])
    assert next(iter(config["actions"].values()))["params"]["id"]["of"] == "purchase order"
