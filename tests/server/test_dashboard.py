"""The customer portal's numbers: honest numbers, one app each, and nothing private stored."""

import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))

from test_resume import hello  # noqa: E402
from test_session import FakeLLM, FakeTranscriber, connect, until  # noqa: E402

from airhail_server.admin import hash_password, password_ok  # noqa: E402
from airhail_server.app import create_app  # noqa: E402
from airhail_server.config import Settings  # noqa: E402
from airhail_server.db import Database  # noqa: E402
from airhail_server.metrics import DAY, Stats, percentile  # noqa: E402

KEY = "pk_local_dev"
HASH = hash_password("right horse", rounds=1000)


def server(llm=None, transcriber=None, stats=None, **settings):
    s = Settings(stt=False, llm=False, demo=False, **{"admins": {KEY: HASH}, **settings})
    return TestClient(create_app(s, llm=llm, transcriber=transcriber, log=lambda m: None, stats=stats))


def sign_in(c, key=KEY, password="right horse", **kw):
    return c.post("/portal/api/sign-in", json={"key": key, "password": password}, **kw)


def numbers(c, days=7):
    assert sign_in(c).status_code == 200
    r = c.get(f"/portal/api/summary?days={days}")
    assert r.status_code == 200, r.text
    return r.json()


def command(ws, text, *results):
    """Say something, answer each call with the next result, and return the reply."""
    ws.send_json({"type": "text", "text": text})
    for r in results:
        call = until(ws, "call")[0]
        ws.send_json({"type": "result", "id": call["id"], "ok": True, **r})
    return until(ws, "done")[0]


def reasons(n):
    return {r["reason"]: r["count"] for r in n["reasons"]}


ORDER = {"say": "Creating.", "done": True, "calls": [{"tool": "action", "args": {
    "name": "createPurchaseOrder", "params": {"supplier": "Apex", "product": "Pens", "quantity": 5}}}]}


# -- stage B: phrase memory, unmet requests and cost ---------------------------------
NAVIGATE = {"say": "Opening.", "done": True, "calls": [
    {"tool": "navigate", "args": {"screen": "purchaseInvoices", "params": {}}}]}
PHRASE = "take me where the supplier bills live"


def test_a_phrase_the_model_worked_out_runs_without_it_next_time():
    llm = FakeLLM([NAVIGATE, NAVIGATE])
    with server(llm) as c:
        with connect(c) as ws:
            hello(ws)
            assert command(ws, PHRASE, {})["path"] == "model"
            again = command(ws, PHRASE, {})
            assert (again["path"], again["ok"]) == ("memory", True) and len(llm.seen) == 1
            ws.send_json({"type": "wrong", "ref": again["ref"]})          # forgotten if it was wrong
            assert command(ws, PHRASE, {})["path"] == "model" and len(llm.seen) == 2
        assert "supplier bills" not in c.app.state.database.dump()        # the words are never kept


def test_what_changes_data_or_names_someone_is_never_remembered():
    named = {"say": "Looking.", "done": True, "calls": [
        {"tool": "navigate", "args": {"screen": "purchaseInvoices", "params": {"supplier": "Apex"}}}]}
    llm = FakeLLM([ORDER, ORDER, named, named])
    with server(llm) as c:
        with connect(c) as ws:
            hello(ws)
            for text in ("please restock the pens", "please restock the pens",
                         "dig up what Apex sent us", "dig up what Apex sent us"):
                assert command(ws, text, {})["path"] == "model"


def test_unmet_requests_are_kept_only_when_the_account_asks(tmp_path):
    from test_customer import customer
    llm = FakeLLM([{"say": "I can't.", "calls": [], "done": True, "unable": True}] * 3)
    s = Settings(stt=False, llm=False, demo=False, free_limit=0)
    with TestClient(create_app(s, llm=llm, log=lambda m: None)) as c:
        made = c.app.state.store.create("Shop", ["http://localhost"], False, password="a long password 1")
        key = made["key"]
        assert sign_in(c, key, "a long password 1").status_code == 200
        ask = lambda: c.app.state.stats.record(key, "a", True, "unable", text="Make me a sandwich.")
        ask()
        assert c.get("/portal/api/unmet").json() == {"on": False, "days": 14, "rows": []}
        assert c.post("/portal/api/unmet", json={"keep": True}).status_code == 200
        ask()
        ask()
        rows = c.get("/portal/api/unmet").json()["rows"]
        assert [(r["text"], r["count"]) for r in rows] == [("Make me a sandwich.", 2)]
        c.app.state.stats._cleaned = 0
        ask()                                                             # the hourly tidying keeps them
        assert c.get("/portal/api/unmet").json()["rows"][0]["count"] == 3
        c.post("/portal/api/unmet", json={"keep": False})
        assert "sandwich" not in c.app.state.database.dump()


def test_the_model_cost_of_each_command_is_counted():
    stats = Stats(Database())
    stats.record(KEY, "a", True, path="model", tokens=(1000, 200), model="m1")
    stats.record(KEY, "a", True, path="memory")
    with server(stats=stats):
        free = stats.spend(KEY, 7, {})
        paid = stats.spend(KEY, 7, {"*": (1.0, 5.0)})
    assert (free["tokens_in"], free["tokens_out"], free["remembered"], free["cost"]) == (1000, 200, 1, None)
    assert paid["cost"] == pytest.approx(0.002) and paid["per_command"] == pytest.approx(0.001)


# -- what is counted ---------------------------------------------------------------
def test_voice_and_typed_hours_weekdays_failures_and_time_saved():
    monday = 1_767_571_200.0                                  # 2026-01-05 00:00 UTC, a Monday
    stats = Stats(Database(), clock=lambda: monday + 12 * 3600)
    add = lambda hour, ok, why="", **kw: stats.record(KEY, "a", ok, why, at=monday + hour * 3600, **kw)
    add(1, True, voice=True, ms=2000, kind="screen", target="Stock")
    add(1, False, "app_error", voice=True, ms=900, kind="action", target="Record payment")
    add(9, True, voice=False, ms=60_000, kind="screen", target="Stock")            # slower than by hand
    add(9, True, "nothing_found", voice=False, ms=100, kind="search")              # saved nobody anything
    add(9, False, "declined", voice=False, kind="action", target="Record payment")
    with server(stats=stats):
        d = stats.summary(KEY, 1, tz_minutes=60)
    assert d["input"]["voice"]["commands"] == 2 and d["input"]["voice"]["rate"] == 0.5
    assert d["input"]["typed"]["commands"] == 3 and d["input"]["typed"]["rate"] == 1
    assert d["hours"][2] == {"worked": 1, "failed": 1, "cancelled": 0}       # 01:00 UTC is 02:00 there
    assert d["hours"][10] == {"worked": 2, "failed": 0, "cancelled": 1}
    assert d["weekdays"][0] == {"worked": 3, "failed": 1, "cancelled": 1}
    assert d["failing"] == [{"kind": "action", "target": "Record payment", "failed": 1, "count": 2}]
    assert (d["saved"]["seconds"], d["saved"]["commands"]) == (8, 2)        # 10-2, and nothing for the slow one



def test_worked_failed_and_not_understood():
    with server() as c:
        with connect(c) as ws:
            hello(ws)
            assert command(ws, "open purchase invoices", {})["ok"]
            assert not command(ws, "open purchase invoices", {"ok": False, "error": "no access"})["ok"]
            assert not command(ws, "make me a sandwich")["ok"]
        n = numbers(c)
        t = n["totals"]
        assert (t["commands"], t["worked"], t["failed"], t["cancelled"]) == (3, 1, 2, 0)
        assert t["rate"] == pytest.approx(1 / 3) and t["people"] == 1 and t["voice"] == 0
        assert reasons(n) == {"app_error": 1, "not_understood": 1}
        assert n["used"] == [{"kind": "screen", "target": "Purchase invoices", "count": 2,
                              "worked": 1, "failed": 1, "cancelled": 0}]
        assert n["buckets"][-1]["worked"] == 1 and n["buckets"][-1]["failed"] == 2
        assert [r["reason"] for r in n["recent"]] == ["not_understood", "app_error"]


def test_a_polite_failure_by_the_model_is_a_failure():
    """The model says sorry in a normal reply, so the session calls it ok. The admin shouldn't."""
    llm = FakeLLM([ORDER, {"say": "Sorry, that supplier is blocked.", "calls": [], "done": True}])
    with server(llm) as c:
        with connect(c) as ws:
            hello(ws)
            assert command(ws, "order 5 pens from Apex", {"ok": False, "error": "blocked"})["ok"]
        n = numbers(c)
        assert n["totals"]["failed"] == 1 and reasons(n) == {"app_error": 1}


def test_a_second_try_that_works_is_a_success():
    llm = FakeLLM([ORDER, ORDER])
    with server(llm) as c:
        with connect(c) as ws:
            hello(ws)
            command(ws, "order 5 pens from Apex", {"ok": False, "error": "busy"}, {})
        n = numbers(c)
        assert n["totals"]["worked"] == 1 and n["totals"]["failed"] == 0


def test_saying_no_is_neither_success_nor_failure_and_thinking_time_is_not_ours():
    llm = FakeLLM([ORDER, ORDER])
    with server(llm) as c:
        with connect(c) as ws:
            hello(ws)
            command(ws, "order 5 pens from Apex", {"ok": False, "declined": True})
            ws.send_json({"type": "text", "text": "order 5 pens from Apex"})
            call = until(ws, "call")[0]
            assert call["confirm"]
            time.sleep(0.6)                              # the person thinks about it
            ws.send_json({"type": "result", "id": call["id"], "ok": True})
            assert until(ws, "done")[0]["timing"]["server_ms"] >= 600
        n = numbers(c)
        t = n["totals"]
        assert (t["worked"], t["failed"], t["cancelled"], t["rate"]) == (1, 0, 1, 1.0)
        assert reasons(n) == {"declined": 1} and t["typical_ms"] < 400


def test_model_down_and_answers_in_words_only():
    with server(FakeLLM([{"say": "I can't sing.", "calls": [], "done": True}])) as c:
        with connect(c) as ws:
            hello(ws)
            command(ws, "sing me a song")
            command(ws, "sing me another song")           # the fake model has run out of replies
        n = numbers(c)
        assert n["totals"]["words_only"] == 1 and reasons(n) == {"model_down": 1}


def test_a_refusal_the_model_marks_is_a_failure():
    llm = FakeLLM([{"say": "I can't book flights.", "calls": [], "done": True, "unable": True},
                   {**ORDER, "unable": True}])           # doing it anyway: the mark means nothing
    with server(llm) as c:
        with connect(c) as ws:
            hello(ws)
            assert command(ws, "book a flight")["say"] == "I can't book flights."
            command(ws, "order 5 pens from Apex", {})
        n = numbers(c)
        assert reasons(n) == {"unable": 1} and n["totals"]["worked"] == 1


def speak(ws, kind):
    ws.send_json({"type": "audio_start"})
    until(ws, "listening")
    ws.send_bytes(bytes(16000) + b"\x00\x30\x00\xd0" * 8000 + bytes(48000))
    return until(ws, kind)[0]


def test_spoken_commands_and_recordings_without_speech():
    ears = FakeTranscriber("make me a sandwich")
    with server(transcriber=ears) as c:
        with connect(c) as ws:
            hello(ws)
            speak(ws, "done")
            ears.text = ""
            speak(ws, "no_speech")
        t = numbers(c)["totals"]
        assert (t["commands"], t["voice"], t["unheard"]) == (1, 1, 1)


def test_a_flood_of_refused_commands_is_one_row():
    with server(commands_per_minute=1) as c:
        with connect(c) as ws:
            hello(ws)
            for _ in range(20):
                command(ws, "make me a sandwich")
        assert reasons(numbers(c)) == {"not_understood": 1, "too_many": 1}


# -- privacy -----------------------------------------------------------------------
@pytest.mark.parametrize("keep", [False, True])
def test_words_are_kept_only_when_asked_and_only_for_failures(keep):
    with server(stats_text=keep) as c:
        with connect(c) as ws:
            hello(ws)
            command(ws, "open purchase invoices from Zebedee", {})
            command(ws, "ring Mrs Quimby about it")
        n = numbers(c)
        stored = c.app.state.database.dump()
    assert "Zebedee" not in stored and "testclient" not in stored       # nor the address
    assert ("Quimby" in stored) == keep
    assert n["recent"][0]["text"] == ("ring Mrs Quimby about it" if keep else None)
    assert sum(line.startswith("commands: ") for line in stored.splitlines()) == 2


def test_titles_read_off_a_page_are_not_stored():
    page = {"type": "hello", "today": "2026-12-19", "manifest": {"app": {"name": "x"}, "screens": [
        {"id": "asha", "title": "Asha Verma", "auto": True}]}}
    with server() as c:
        with connect(c) as ws:
            ws.send_json(page)
            until(ws, "ready")
            assert command(ws, "open Asha Verma", {})["ok"]
        used = numbers(c)["used"]
        assert used[0]["kind"] == "screen" and used[0]["target"] == ""


def test_old_numbers_and_words_are_deleted():
    now = [1_000 * DAY]
    s = Stats(days=30, text=True, clock=lambda: now[0])
    s.record("a", "p", False, "app_error", text="old words", at=now[0] - 20 * DAY)
    s.record("a", "p", False, "app_error", text="new words")
    s.record("a", "p", True, at=now[0] - 31 * DAY)
    assert s.summary("a", 90)["totals"]["commands"] == 3        # and waits for the writing
    now[0] += 3700
    s.record("a", "p", True)
    n = s.summary("a", 90)
    assert n["totals"]["commands"] == 3
    assert [r["text"] for r in n["recent"]] == ["new words", None]
    s.close()


def test_switched_off_keeps_nothing():
    with server(stats_days=0) as c:
        with connect(c) as ws:
            hello(ws)
            command(ws, "make me a sandwich")
        n = numbers(c)
        assert n["on"] is False and n["totals"]["commands"] == 0


def test_a_database_that_is_down_never_breaks_a_command():
    nowhere = Database("postgresql://nobody:x@127.0.0.1:1/none")
    with server(stats=Stats(nowhere, log=lambda m: None)) as c, connect(c) as ws:
        hello(ws)
        assert command(ws, "open purchase invoices", {})["ok"]


# -- sums --------------------------------------------------------------------------
def test_days_follow_the_viewers_clock_and_the_comparison_is_fair():
    # 20:00 UTC on day 1000 is 01:30 on day 1001 in India.
    s = Stats(clock=lambda: 1000 * DAY + 20 * 3600)
    s.record("a", "p", True, ms=100, at=1000 * DAY + 18 * 3600)           # 23:30 "yesterday" there
    s.record("a", "p", False, "app_error", at=1000 * DAY + 19 * 3600)     # 00:30 "today" there
    s.record("a", "p", True, ms=50, at=999 * DAY + 18.75 * 3600)          # 00:15 the day before
    assert s.summary("a", 1, 330)["totals"]["failed"] == 1
    assert s.summary("a", 1, 330)["totals"]["worked"] == 0
    assert s.summary("a", 1, 330)["before"]["worked"] == 1                # by the same time, not 23:30
    assert s.summary("a", 1, 0)["totals"]["commands"] == 2
    week = s.summary("a", 7, 330)
    assert [b["worked"] + b["failed"] for b in week["buckets"]][-2:] == [2, 1] and week["before"] is None
    s.close()


def test_percentiles():
    assert percentile([], 0.5) is None and percentile([7], 0.95) == 7
    assert percentile(list(range(1, 101)), 0.95) == 95 and percentile([1, 2, 3], 0.5) == 2


# -- who may look ------------------------------------------------------------------
def test_nothing_without_signing_in_and_each_admin_sees_one_app():
    other = "pk_other"
    stats = Stats()
    stats.record(KEY, "p", True)
    stats.record(other, "p", False, "app_error")
    with server(stats=stats, keys={KEY: ["*"], other: ["*"]},
                admins={KEY: HASH, other: hash_password("other pass", 1000)}) as c:
        assert c.get("/portal/api/summary").status_code == 401
        assert sign_in(c, password="wrong").status_code == 403
        assert sign_in(c, key="pk_nobody").status_code == 403
        assert sign_in(c, key=other).status_code == 403                 # the other app's password
        assert c.get("/portal/api/summary").status_code == 401
        n = numbers(c)
        assert n["key"] == KEY and n["totals"]["failed"] == 0 and n["totals"]["worked"] == 1
        assert c.get("/portal/api/summary?days=7&key=pk_other").json()["key"] == KEY
        old = dict(c.cookies)
        assert c.post("/portal/api/sign-out").status_code == 200
        c.cookies.update(old)
        assert c.get("/portal/api/summary").status_code == 401           # ended on the server too


def test_cookie_headers_guessing_and_other_websites():
    with server() as c:
        r = sign_in(c)
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie and "path=/portal" in cookie
        assert "secure" not in cookie
        assert "secure" in sign_in(c, headers={"x-forwarded-proto": "https"}).headers["set-cookie"].lower()
        assert sign_in(c, headers={"origin": "https://evil.example"}).status_code == 403
        page = c.get("/admin")
        assert "script-src 'self'" in page.headers["content-security-policy"]
        assert c.get("/admin/..%2fadmin.py").status_code == 404 and c.get("/admin/admin.py").status_code == 404
        assert c.post("/admin/api/sign-in", json={"key": KEY, "password": "x"}).status_code in (403, 503)   # not here
        sign_in(c)                                      # without the https-only cookie
        assert c.get("/portal/api/summary?days=5").status_code == 422
        assert {sign_in(c, password="wrong").status_code for _ in range(12)} == {403, 429}
    with server(admins={}) as c:
        assert sign_in(c).status_code == 503


def test_passwords_and_settings():
    h = hash_password("x y", 1000)
    assert password_ok("x y", h) and not password_ok("x", h) and "x y" not in h
    bad = Settings(admins={KEY: "plain text", "pk_gone": h}).problems()
    assert len(bad) == 2 and "--new-admin" in bad[0] and "pk_gone" in bad[1]
    assert Settings(admins={KEY: h}).problems() == []


def test_new_admin_command(capsys):
    from airhail_server.__main__ import main
    from airhail_server.config import parse_secrets
    assert main(["--new-admin", "pk_acme"]) == 0
    lines = capsys.readouterr().out.splitlines()
    line = next(x for x in lines if x.startswith("AIRHAIL_SERVER_ADMINS="))
    stored = parse_secrets(line.partition("=")[2])["pk_acme"]
    assert password_ok(next(x for x in lines if x.startswith("  ")).strip(), stored)


def test_adoption_counts_people_without_listing_them():
    now = 20_000 * 86400 + 15 * 3600
    s = Stats(Database(), clock=lambda: now)
    s.record("a", "asha", True)
    s.record("a", "asha", True, at=now - 86400)
    s.record("a", "ben", True)
    s.record("a", "ben", False, "unheard")
    d = s.summary("a", 7)
    assert [b["people"] for b in d["buckets"]][-2:] == [1, 2]
    assert [o["people"] for o in d["often"]] == [1, 1, 0, 0] and d["returning"] == 1 and d["active_days"] == 2
    assert "asha" not in str(d)


def test_a_reply_can_be_marked_wrong_and_asking_for_help_costs_nothing():
    with server() as c:
        with connect(c) as ws:
            hello(ws)
            done = command(ws, "open purchase invoices", {})
            assert command(ws, "What can I say?")["help"]
            ws.send_json({"type": "wrong", "ref": "nonsense"})
            ws.send_json({"type": "wrong", "ref": done["ref"]})
            assert command(ws, "help me")["help"]           # the messages before it were read
        n = numbers(c)
        assert n["totals"]["commands"] == 1 and n["wrong"] == 1


def test_only_the_person_who_gave_a_command_can_mark_it():
    s = Stats(Database())
    at = s.record("a", "asha", True)
    s.mark_wrong("a", "ben", at)
    s.mark_wrong("b", "asha", at)
    assert s.summary("a", 7)["wrong"] == 0
    s.mark_wrong("a", "asha", at)
    assert s.summary("a", 7)["wrong"] == 1
