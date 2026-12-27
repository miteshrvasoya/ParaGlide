"""The customer portal API: what an app's own admin (a customer) can see and do: their setup, a check that the
integration works, a voice switch, a monthly limit, and changes that need the password again."""

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from test_keys import ENV_KEY, SECRETS, SITE, connect, hello, make, operator, refused, server  # noqa: E402,F401
from test_session import HELLO, until  # noqa: E402

from airhail_server.auth import make_token  # noqa: E402


def customer(c, made):
    """A second client signed in as the app's own admin."""
    r = c.post("/portal/api/sign-in", json={"key": made["key"], "password": made["password"]})
    assert r.status_code == 200
    return c


@pytest.fixture
def app():
    with server() as c:
        made = make(operator(c))
        c.post("/admin/api/sign-out")
        customer(c, made)
        yield c, made


def checks(c):
    return {x["id"]: x for x in c.get("/portal/api/app").json()["checks"]}


def test_a_customer_sees_their_own_setup_and_nobody_elses(app):
    c, made = app
    a = c.get("/portal/api/app").json()
    assert a["key"] == made["key"] and a["name"] == "eVitalRx" and a["origins"] == [SITE]
    assert a["signed"] and not a["paused"] and a["monthly_limit"] == 0 and a["editable"] is True
    assert "secret" not in a and "admin_hash" not in a                      # the secret is shown once, at creation
    c.post("/portal/api/sign-out")
    assert c.get("/portal/api/app").status_code == 401


def test_the_connection_check_follows_the_integration_step_by_step(app):
    c, made = app
    state = {k: v["state"] for k, v in checks(c).items()}
    assert state == {"connected": "todo", "tokens": "todo", "described": "todo", "names": "todo", "worked": "todo"}

    with connect(c, made["key"]) as ws:
        assert hello(ws, made["secret"], made["key"])["type"] == "ready"
    state = {k: v["state"] for k, v in checks(c).items()}
    assert state["connected"] == "ok" and state["tokens"] == "ok" and state["described"] == "ok"
    assert "Last seen just now" in checks(c)["connected"]["detail"]
    assert state["names"] == "todo"                                       # the sample manifest lists no names


def test_a_refused_address_is_named_so_the_customer_can_add_it(app):
    c, made = app
    assert refused(c, made["key"], "https://staging.evitalrx.example")
    step = checks(c)["connected"]
    assert step["state"] == "wrong" and "https://staging.evitalrx.example" in step["detail"]


def test_a_bad_token_is_reported_with_its_reason(app):
    c, made = app
    with pytest.raises(Exception):
        with connect(c, made["key"]) as ws:
            ws.send_json({**HELLO, "token": make_token("x" * 40, made["key"], "u1")})   # signed with the wrong secret
            ws.receive_json()
    step = checks(c)["tokens"]
    assert step["state"] == "wrong" and "token was refused" in step["detail"]


def test_the_customer_can_switch_voice_off_and_on(app):
    c, made = app
    assert c.post("/portal/api/voice", json={"on": False}).json()["paused"] is True
    assert refused(c, made["key"])                                         # a new connection is turned away
    assert c.get("/portal/api/app").json()["paused"] is True
    assert c.post("/portal/api/voice", json={"on": True}).json()["paused"] is False
    assert not refused(c, made["key"])
    log = [x["action"] for x in c.get("/portal/api/app").json()["changes"]]
    assert log[:2] == ["voice resumed", "voice paused"]


def test_a_command_in_an_open_session_is_refused_while_paused(app):
    c, made = app
    with connect(c, made["key"]) as ws:
        assert hello(ws, made["secret"], made["key"])["type"] == "ready"
        c.post("/portal/api/voice", json={"on": False})
        ws.send_json({"type": "text", "text": "open sales invoices"})
        done = until(ws, "done")[0]
        assert not done["ok"] and "switched off" in done["say"]


def test_the_monthly_limit_stops_commands_and_the_customer_sees_the_use(app):
    c, made = app
    op = server.__globals__["TestClient"](c.app)                          # a second client for the operator
    operator(op)
    assert op.patch(f"/admin/api/apps/{made['key']}", json={"monthly_limit": 2}).json()["monthly_limit"] == 2
    stats = c.app.state.stats
    stats.days = 90
    for _ in range(2):
        stats.record(made["key"], "u1", True, "")
    stats.summary(made["key"], 1)                                          # waits for the writes
    stats._month.clear()
    with connect(c, made["key"]) as ws:
        hello(ws, made["secret"], made["key"])
        ws.send_json({"type": "text", "text": "open sales invoices"})
        done = until(ws, "done")[0]
        assert not done["ok"] and "all its voice commands for the month" in done["say"]
    a = c.get("/portal/api/app").json()
    assert a["monthly_limit"] == 2 and a["used_this_month"] >= 2


def test_changing_addresses_or_the_secret_needs_the_password_again(app):
    c, made = app
    body = {"origins": [SITE, "https://staging.evitalrx.example"]}
    assert c.patch("/portal/api/origins", json={**body, "password": "wrong"}).status_code == 403
    assert c.post("/portal/api/rotate-secret", json={"password": "wrong"}).status_code == 403
    r = c.patch("/portal/api/origins", json={**body, "password": made["password"]})
    assert r.status_code == 200 and "https://staging.evitalrx.example" in r.json()["origins"]
    assert not refused(c, made["key"], "https://staging.evitalrx.example")
    old = made["secret"]
    new = c.post("/portal/api/rotate-secret", json={"password": made["password"]}).json()["secret"]
    assert new != old and len(new) >= 32
    assert refused(c, made["key"], secret=old)                             # the old secret stops working at once
    log = [(x["action"], x["note"]) for x in c.get("/portal/api/app").json()["changes"]]
    assert ("secret rotated", "by customer") in log and any("by customer" in n for a, n in log if a == "updated")


def test_a_bad_address_is_explained_and_nothing_changes(app):
    c, made = app
    r = c.patch("/portal/api/origins", json={"origins": ["*"], "password": made["password"]})
    assert r.status_code == 422 and "bare *" in r.json()["detail"]
    assert c.get("/portal/api/app").json()["origins"] == [SITE]


def test_an_app_set_in_env_is_shown_but_can_only_be_changed_there():
    with server() as c:
        from airhail_server.admin import hash_password
        c.app.state.settings.admins[ENV_KEY] = hash_password("env password", rounds=1000)
        assert c.post("/portal/api/sign-in", json={"key": ENV_KEY, "password": "env password"}).status_code == 200
        a = c.get("/portal/api/app").json()
        assert a["editable"] is False and a["changes"] == []
        for method, url, body in (("post", "/portal/api/voice", {"on": False}),
                                  ("post", "/portal/api/rotate-secret", {"password": "env password"}),
                                  ("patch", "/portal/api/origins", {"origins": [SITE], "password": "env password"})):
            r = getattr(c, method)(url, json=body)
            assert r.status_code == 409 and ".env" in r.json()["detail"]


def test_changes_from_other_websites_are_refused(app):
    c, made = app
    r = c.post("/portal/api/voice", json={"on": False}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403


def test_databases_from_before_get_the_new_columns(tmp_path):
    file = str(tmp_path / "old.db")
    db = sqlite3.connect(file)
    db.executescript("""CREATE TABLE apps (key TEXT PRIMARY KEY, name TEXT NOT NULL, origins TEXT NOT NULL,
      secret TEXT NOT NULL DEFAULT '', admin_hash TEXT NOT NULL DEFAULT '', disabled INTEGER NOT NULL DEFAULT 0,
      created REAL NOT NULL, changed REAL NOT NULL);
      INSERT INTO apps VALUES ('pk_old', 'Old app', '["https://old.example"]', '', '', 0, 1, 1);""")
    db.commit()
    db.close()
    with server(file=file) as c:
        operator(c)
        old = next(a for a in c.get("/admin/api/apps").json()["apps"] if a["key"] == "pk_old")
        assert old["paused"] is False and old["monthly_limit"] == 0


def test_me_names_the_app(app):
    c, made = app
    assert c.get("/portal/api/me").json() == {"key": made["key"], "name": "eVitalRx", "editable": True, "email": "", "owner": ""}


def test_the_customer_can_change_their_own_password(app):
    c, made = app
    assert c.post("/portal/api/password", json={"password": "wrong", "new_password": "a long new password"}).status_code == 403
    assert c.post("/portal/api/password", json={"password": made["password"], "new_password": "short"}).status_code == 422
    r = c.post("/portal/api/password", json={"password": made["password"], "new_password": "a long new password"})
    assert r.status_code == 200
    assert c.get("/portal/api/app").status_code == 401                          # signed out, to sign in again
    assert c.post("/portal/api/sign-in", json={"key": made["key"], "password": made["password"]}).status_code == 403
    assert c.post("/portal/api/sign-in", json={"key": made["key"], "password": "a long new password"}).status_code == 200
    assert any(x["action"] == "dashboard password changed" for x in c.get("/portal/api/app").json()["changes"])


def test_the_numbers_can_be_downloaded_as_a_csv(app):
    c, made = app
    c.app.state.stats.record(made["key"], "u1", True, "")
    c.app.state.stats.summary(made["key"], 1)
    r = c.get("/portal/api/export.csv?days=7")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0] == "start (UTC),worked,failed,cancelled" and len(lines) == 8
    assert c.get("/portal/api/export.csv?days=5").status_code == 422
    c.post("/portal/api/sign-out")
    assert c.get("/portal/api/export.csv").status_code == 401


def test_the_portal_tells_the_page_where_the_voice_server_is(app):
    c, made = app
    a = c.get("/portal/api/app").json()
    assert a["server"].startswith("http") and a["keeps"]["on"] is not None and a["commands_per_minute"] > 0
