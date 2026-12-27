"""airhail.json: the checker, and the importer that writes it from an OpenAPI file."""

import copy
import json
from pathlib import Path

import pytest

from airhail_core import appconfig, intents, protocol
from airhail_core.__main__ import main
from airhail_core.openapi import Importer, SpecError, merge

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = json.loads((ROOT / "examples/config-app/airhail.json").read_text(encoding="utf-8"))


def errors(change) -> str:
    c = copy.deepcopy(SAMPLE)
    change(c)
    return "\n".join(appconfig.check(c)[0])


def test_the_sample_is_fine_and_matches_at_once():
    assert appconfig.check(SAMPLE) == ([], [])
    m = intents.match("available science books", protocol.normalize_manifest(appconfig.manifest_of(SAMPLE)))
    assert m.calls[0]["args"] == {"screen": "books", "params": {"shelf": "science", "available": True}}


@pytest.mark.parametrize("change, expected", [
    (lambda c: c.update(screns={}), 'did you mean "screens"'),
    (lambda c: c["screens"]["books"].pop("path"), '"path" is missing'),
    (lambda c: c["screens"]["books"].update(path="https://evil.example/x"), "inside the app"),
    (lambda c: c["screens"]["books"].update(path="javascript:alert(1)"), "inside the app"),
    (lambda c: c["screens"]["books"].update(path="//evil.example/x"), "inside the app"),
    (lambda c: c["screens"]["books"].update(path="/library/{nope}"), "{nope} in the path has no param"),
    (lambda c: c["queries"]["loanStats"]["request"].update(path="https://evil.example/x"), "relative to api.base"),
    (lambda c: c["queries"]["loanStats"]["request"].update(path="../admin"), "relative to api.base"),
    (lambda c: c["queries"]["loanStats"]["request"].update(method="POST"), "may change data"),
    (lambda c: c["queries"]["loanStats"]["request"].update(method="DELETE", readOnly=True), "never read-only"),
    (lambda c: c["api"]["headers"].update(Authorization="Bearer sk-12345"), "can't hold a key"),
    (lambda c: c["api"]["headers"].update({"X-Api-Key": "abc"}), "can't hold a key"),
    (lambda c: c["actions"]["lendBook"]["params"].update(password="string"), "can't be spoken"),
    (lambda c: c["actions"]["lendBook"]["params"].update(x={"type": "string", "as": "user.password"}), "can't be spoken"),
    (lambda c: c["screens"]["books"]["params"].update(x="enum"), 'needs "enum" or "values"'),
    (lambda c: c["search"]["member"]["params"].update(nope="{id}"), "no such param"),
    (lambda c: c["screens"]["books"]["params"].update(x="text"), "must be one of"),
    (lambda c: c.update(version=True), "must be one of"),
    (lambda c: c.update(examples="books"), "must be array"),
])
def test_mistakes_are_explained(change, expected):
    assert expected in errors(change)


def test_a_token_from_the_page_is_allowed():
    assert errors(lambda c: c["api"]["headers"].update(Authorization="Bearer {localStorage:token}")) == ""


@pytest.mark.parametrize("junk", [None, [], "x", 3, {"screens": []}, {"screens": {"a": None}}, {"actions": {"a": {"request": 1}}}])
def test_junk_gives_errors_not_crashes(junk):
    assert appconfig.check(junk)[0]


def test_changes_always_ask_whatever_the_file_says():
    c = copy.deepcopy(SAMPLE)
    c["actions"]["lendBook"]["risk"] = "safe"
    assert any("still ask first" in w for w in appconfig.check(c)[1])
    assert next(a for a in appconfig.manifest_of(c)["actions"] if a["id"] == "lendBook")["risk"] == "confirm"


# -- importing ------------------------------------------------------------------
def spec(paths, **extra):
    return {"openapi": "3.0.0", "info": {"title": "T"}, "paths": paths, **extra}


def body(schema, media="application/json"):
    return {"requestBody": {"content": {media: {"schema": schema}}}}


def result(paths, include=(), **extra):
    config, report = Importer(spec(paths, **extra)).run(list(include))
    assert appconfig.check(config)[0] == []
    return config, dict(report)


def test_only_reading_requests_unless_asked():
    paths = {"/orders": {"get": {}, "post": body({"properties": {"item": {"type": "string"}}})}, "/orders/{id}": {
        "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}], "delete": {}}}
    config, report = result(paths)
    assert "actions" not in config and "not taken" in report["POST /orders"]
    config, report = result(paths, ["POST /orders"])
    assert list(config["actions"]) == ["postOrders"] and config["actions"]["postOrders"]["risk"] == "confirm"
    assert "queries" not in config and report["DELETE /orders/{id}"] == "not chosen"


@pytest.mark.parametrize("path, op, why", [
    ("/auth/login", body({"properties": {"name": {"type": "string"}}}), "signing in"),
    ("/users", body({"required": ["password"], "properties": {"password": {"type": "string"}}}), "must not be spoken"),
    ("/files", body({"properties": {"f": {"type": "string"}}}, "multipart/form-data"), "a file or a form"),
    ("/bulk", body({"type": "array", "items": {}}), "a list"),
    ("/orders", body({"required": ["lines"], "properties": {"lines": {"type": "array"}}}), "a list or a group"),
    ("/old", {"deprecated": True}, "deprecated"),
    ("/a", {"parameters": [{"name": "X-Tenant", "in": "header", "required": True}]}, "X-Tenant"),
    ("/b", body({"$ref": "other.yaml#/x"}), "another file"),
    ("/c", body({"$ref": "#/components/schemas/Missing"}), "missing from the file"),
    ("/d", body({"$ref": "#/components/schemas/Loop"}), "refers to itself"),
])
def test_what_cannot_be_said_is_left_out_with_the_reason(path, op, why):
    loop = {"schemas": {"Loop": {"allOf": [{"$ref": "#/components/schemas/Loop"}]}}}
    config, report = result({path: {"post": op}}, ["*"], components=loop)
    assert "actions" not in config and why in report[f"POST {path}"]


def test_an_optional_secret_is_dropped_but_the_request_kept():
    config, _ = result({"/users": {"post": body({"required": ["name"], "properties": {
        "name": {"type": "string"}, "api_key": {"type": "string"}, "tags": {"type": "array"}}})}}, ["*"])
    assert list(config["actions"]["postUsers"]["params"]) == ["name"]


def test_values_keep_the_apps_own_names():
    config, _ = result({"/bills": {"get": {"summary": "List bills", "operationId": "bills.list", "parameters": [
        {"name": "status_code", "in": "query", "schema": {"type": "string", "enum": ["PARTLY_PAID", "PAID"]}},
        {"name": "from", "in": "query", "schema": {"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}]}},
        {"name": "page", "in": "query", "schema": {"type": "integer"}}]}}})
    q = config["queries"]["billsList"]
    assert q["title"] == "Bills" and set(q["params"]) == {"statusCode", "from"}
    assert q["params"]["statusCode"] == {"type": "enum", "as": "status_code",
                                         "values": {"partly paid": "PARTLY_PAID", "paid": "PAID"}}
    assert q["params"]["from"]["type"] == "date"


def test_swagger_2():
    config, _ = Importer({"swagger": "2.0", "basePath": "/v2", "info": {"title": "S"}, "paths": {"/pets": {"post": {
        "parameters": [{"in": "body", "name": "body", "schema": {"$ref": "#/definitions/Pet"}}]}}},
        "definitions": {"Pet": {"required": ["name"], "properties": {"name": {"type": "string"}}}}}).run(["*"])
    assert config["api"]["base"] == "/v2"
    assert config["actions"]["postPets"]["params"]["name"]["required"]


@pytest.mark.parametrize("junk", [None, [], {}, {"paths": []}])
def test_not_an_openapi_file(junk):
    with pytest.raises(SpecError):
        Importer(junk)


def test_importing_again_keeps_your_edits(tmp_path, capsys):
    api, out = tmp_path / "api.json", tmp_path / "airhail.json"
    api.write_text(json.dumps(spec({"/a": {"get": {"operationId": "listA"}}})))
    assert main(["import", str(api), "--out", str(out)]) == 0
    edited = json.loads(out.read_text())
    edited["queries"] = {"renamed": {**edited["queries"]["listA"], "title": "My name"}}
    out.write_text(json.dumps(edited))
    api.write_text(json.dumps(spec({"/a": {"get": {"operationId": "listA"}}, "/b": {"get": {"operationId": "listB"}}})))
    assert main(["import", str(api), "--out", str(out)]) == 0
    again = json.loads(out.read_text())["queries"]
    assert set(again) == {"renamed", "listB"} and again["renamed"]["title"] == "My name"


def test_a_new_name_never_replaces_or_loses_an_endpoint():
    old = {"queries": {"x": {"request": {"path": "a"}}}}
    new = {"queries": {"x": {"request": {"path": "b"}}}}
    paths = [q["request"]["path"] for q in merge(old, new)["queries"].values()]
    assert sorted(paths) == ["a", "b"]


def test_a_broken_file_is_not_overwritten(tmp_path):
    api, out = tmp_path / "api.json", tmp_path / "airhail.json"
    api.write_text(json.dumps(spec({"/a": {"get": {}}})))
    out.write_text("{ broken")
    assert main(["import", str(api), "--out", str(out)]) == 1
    assert out.read_text() == "{ broken"


def test_required_values_are_asked_for_not_guessed():
    m = protocol.normalize_manifest(appconfig.manifest_of(SAMPLE))
    assert intents.match("open member", m) is None
    assert "needs" in protocol.validate_call(m, {}, "navigate", {"screen": "member", "params": {}})


# -- dates nobody asked for -------------------------------------------------------
class Model:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def chat(self, messages):
        self.seen.append(messages[-1]["content"])
        return json.dumps(self.replies.pop(0))


def lend(**extra):
    return {"say": "", "done": True, "calls": [
        {"tool": "action", "args": {"name": "lendBook", "params": {"bookId": "3", "memberId": "1", **extra}}}]}


@pytest.mark.parametrize("text, replies, due", [
    ("lend Why Stars Hum to Ravi", [lend(due="2027-01-26"), lend()], None),
    ("lend Why Stars Hum to Ravi until tomorrow", [lend(due="2026-12-27")], "2026-12-27"),
    ("Ravi ko kal tak Why Stars Hum dena", [lend(due="2026-12-27")], "2026-12-27"),
    ("lend Why Stars Hum to Ravi until New Year", [lend(due="2027-01-01")], "2027-01-01"),
    ("lend Why Stars Hum to Ravi until Diwali", [lend(due="2027-10-29"), lend(due="2027-10-29")], "2027-10-29"),
])
def test_an_invented_date_is_questioned_once(text, replies, due):
    from datetime import date
    from airhail_core.planner import Planner
    model, called = Model(*replies), []

    def call(tool, args, confirm=None):
        called.append(args["params"].get("due"))
        return {"ok": True}
    Planner(model, log=lambda m: None).run(text, protocol.normalize_manifest(appconfig.manifest_of(SAMPLE)), {},
                                           call, today=date(2026, 12, 26),
                                           history=[("lend Moon Soup to Leo until Friday", "Done.")])
    assert called == [due] and not model.replies
