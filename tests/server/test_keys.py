"""Managing apps, keys and allowed addresses from the dashboard."""

import sys
from pathlib import Path

import secrets

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).parent))

from test_session import HELLO, until  # noqa: E402

from airhail_server.admin import hash_password  # noqa: E402
from airhail_server.app import create_app  # noqa: E402
from airhail_server.auth import make_token  # noqa: E402
from airhail_server.config import Settings  # noqa: E402
from airhail_server.db import test_url  # noqa: E402
from airhail_server.keystore import KeyStore, StoreError, check_origin  # noqa: E402

OPERATOR = hash_password("boss password", rounds=1000)
SITE = "https://app.evitalrx.example"
ENV_KEY = "pk_env"
SECRETS = {ENV_KEY: "e" * 40}        # the secrets of the apps made in a test


def server(schema="", **settings):
    if schema:                                  # a schema that stays, to start a second server on
        settings.update(database_url=test_url(), database_schema=schema)
    s = Settings(stt=False, llm=False, demo=False, keys={ENV_KEY: ["https://env.example"]},
                 secrets={ENV_KEY: "e" * 40}, operator=OPERATOR, **settings)
    return TestClient(create_app(s, llm=None, log=lambda m: None))


def operator(c):
    r = c.post("/admin/api/sign-in", json={"key": "operator", "password": "boss password"})
    assert r.status_code == 200
    return c


def make(c, name="eVitalRx", origins=(SITE,), **kw):
    r = c.post("/admin/api/apps", json={"name": name, "origins": list(origins), **kw})
    assert r.status_code == 200, r.text
    SECRETS[r.json()["key"]] = r.json()["secret"]
    return r.json()


def connect(c, key, origin=SITE):
    return c.websocket_connect(f"/v1/session?key={key}", headers={"origin": origin})


def hello(ws, secret, key, user="u1"):
    ws.send_json({**HELLO, "token": make_token(secret, key, user)})
    return ws.receive_json()


def refused(c, key, origin=SITE, secret=None) -> bool:
    """Is this key, from this website, turned away? (An allowed one gets as far as "ready".)"""
    secret = secret or SECRETS.get(key)
    try:
        with connect(c, key, origin) as ws:
            ws.send_json({**HELLO, **({"token": make_token(secret, key, "u1")} if secret else {})})
            return ws.receive_json()["type"] != "ready"
    except WebSocketDisconnect:
        return True


# -- who may manage ----------------------------------------------------------------

def test_only_the_operator_manages_apps():
    with server() as c:
        assert c.get("/admin/api/apps").status_code == 401                     # nobody
        assert c.post("/admin/api/apps", json={"name": "x", "origins": [SITE]}).status_code == 401
        assert c.post("/admin/api/sign-in", json={"key": "operator", "password": "nope"}).status_code == 403
        operator(c)
        assert c.get("/admin/api/me").json() == {"role": "operator", "key": "operator"}
        assert c.get("/admin/api/apps").status_code == 200


def test_a_customer_cannot_sign_in_to_the_team_dashboard_nor_the_operator_to_the_portal():
    with server() as c:
        made = make(operator(c))
        c.post("/admin/api/sign-out")
        assert c.post("/admin/api/sign-in", json={"key": made["key"], "password": made["password"]}).status_code == 403
        assert c.get("/admin/api/apps").status_code == 401
        assert c.post("/portal/api/sign-in", json={"key": made["key"], "password": made["password"]}).status_code == 200
        assert c.get("/portal/api/summary").status_code == 200                   # their own numbers
        assert c.get("/admin/api/me").status_code == 401                         # the portal cookie is no use here
        assert c.get("/admin/api/apps").status_code == 401
        assert c.get(f"/admin/api/summary?app={made['key']}").status_code == 401
        c.post("/portal/api/sign-out")
        assert c.post("/portal/api/sign-in", json={"key": "operator", "password": "boss password"}).status_code == 403
        operator(c)
        assert c.get("/portal/api/summary").status_code == 401                   # nor the other way
        assert c.get(f"/admin/api/summary?app={made['key']}").status_code == 200


def test_without_an_operator_nobody_can_manage_apps():
    s = Settings(stt=False, llm=False, demo=False)
    with TestClient(create_app(s, llm=None, log=lambda m: None)) as c:
        assert c.post("/admin/api/sign-in", json={"key": "operator", "password": "x"}).status_code == 503
        assert c.get("/admin/api/apps").status_code == 401


def test_other_websites_cannot_change_apps():
    with server() as c:
        operator(c)
        r = c.post("/admin/api/apps", json={"name": "x", "origins": [SITE]}, headers={"origin": "https://evil.example"})
        assert r.status_code == 403
        assert len(c.get("/admin/api/apps").json()["apps"]) == 1               # only the one from .env


# -- making an app -------------------------------------------------------------------

def test_a_new_app_works_at_once_and_secrets_are_shown_only_once():
    with server() as c:
        made = make(operator(c))
        assert made["key"].startswith("pk_evitalrx_") and made["secret"].startswith("sk_") and made["password"]
        listed = c.get("/admin/api/apps").json()
        text = str(listed)
        assert made["secret"] not in text and made["password"] not in text
        mine = next(a for a in listed["apps"] if a["key"] == made["key"])
        assert mine["origins"] == [SITE] and mine["signed"] and mine["source"] == "dashboard"
        assert next(a for a in listed["apps"] if a["key"] == ENV_KEY)["source"] == "env"
        with connect(c, made["key"]) as ws:
            assert hello(ws, made["secret"], made["key"])["type"] == "ready"
        assert refused(c, made["key"], "https://evil.example")                 # wrong website


def test_the_wrong_secret_is_refused():
    with server() as c:
        made = make(operator(c))
        with pytest.raises(WebSocketDisconnect):
            with connect(c, made["key"]) as ws:
                ws.send_json({**HELLO, "token": make_token("w" * 40, made["key"], "u1")})
                for _ in range(100):
                    ws.receive_json()


def test_settings_you_cannot_use_are_refused_with_a_reason():
    with server() as c:
        operator(c)
        for origins in (["*"], ["https://app.example.com/path"], ["http://shop.example.com"], ["https://*.com"],
                        ["not an address"], [], ["javascript:alert(1)"]):
            r = c.post("/admin/api/apps", json={"name": "x", "origins": origins})
            assert r.status_code == 422 and r.json()["detail"], origins
        assert c.post("/admin/api/apps", json={"name": "  ", "origins": [SITE]}).status_code == 422
        assert len(c.get("/admin/api/apps").json()["apps"]) == 1


@pytest.mark.parametrize("origin,ok", [
    ("https://app.example.com", True), ("HTTPS://App.Example.com/", True), ("http://localhost:3000", True),
    ("http://localhost:*", True), ("https://*.example.com", True), ("http://127.0.0.1:8080", True),
    ("chrome-extension://" + "a" * 32, True), ("*", False), ("", False), ("http://example.com", False),
    ("https://*.com", False), ("https://a.example.com/x", False), ("https://user@a.example.com", False),
    ("https://a.example.com:99999", False), ("ftp://a.example.com", False), ("https://a b.example.com", False),
])
def test_origin_rules(origin, ok):
    if ok:
        assert check_origin(origin)
    else:
        with pytest.raises(StoreError):
            check_origin(origin)


def test_a_key_without_a_secret_needs_a_local_server():
    with server(host="0.0.0.0") as c:
        r = c.post("/admin/api/sign-in", json={"key": "operator", "password": "boss password"})
        assert r.status_code == 200
        assert c.post("/admin/api/apps", json={"name": "x", "origins": [SITE], "signed": False}).status_code == 422
        assert c.post("/admin/api/apps", json={"name": "x", "origins": [SITE]}).status_code == 200
    with server() as c:
        made = make(operator(c), signed=False)
        assert made["secret"] == ""


# -- changing an app -----------------------------------------------------------------

def test_changing_addresses_and_disabling_take_effect_at_once():
    with server() as c:
        made = make(operator(c))
        key, other = made["key"], "https://other.example.com"
        assert refused(c, key, other)
        r = c.patch(f"/admin/api/apps/{key}", json={"origins": [SITE, other]})
        assert r.status_code == 200 and r.json()["origins"] == [SITE, other]
        assert not refused(c, key, other)
        c.patch(f"/admin/api/apps/{key}", json={"disabled": True})
        assert refused(c, key) and refused(c, key, other)
        c.patch(f"/admin/api/apps/{key}", json={"disabled": False, "name": "Renamed"})
        assert not refused(c, key)
        assert next(a for a in c.get("/admin/api/apps").json()["apps"] if a["key"] == key)["name"] == "Renamed"


def test_a_rotated_secret_ends_the_old_one():
    with server() as c:
        made = make(operator(c))
        key = made["key"]
        new = c.post(f"/admin/api/apps/{key}/rotate-secret").json()["secret"]
        SECRETS[key] = new
        assert new != made["secret"] and new.startswith("sk_")
        with connect(c, key) as ws:
            assert hello(ws, new, key)["type"] == "ready"
        with pytest.raises(WebSocketDisconnect):
            with connect(c, key) as ws:
                ws.send_json({**HELLO, "token": make_token(made["secret"], key, "u1")})
                for _ in range(100):
                    ws.receive_json()


def test_a_reset_password_replaces_the_old_one():
    with server() as c:
        made = make(operator(c))
        key = made["key"]
        new = c.post(f"/admin/api/apps/{key}/reset-password").json()["password"]
        c.post("/admin/api/sign-out")
        assert c.post("/portal/api/sign-in", json={"key": key, "password": made["password"]}).status_code == 403
        assert c.post("/portal/api/sign-in", json={"key": key, "password": new}).status_code == 200


def test_deleting_an_app_removes_the_key_and_its_dashboard_sign_in():
    with server() as c:
        made = make(operator(c))
        key = made["key"]
        assert c.delete(f"/admin/api/apps/{key}").status_code == 200
        assert refused(c, key)
        c.post("/admin/api/sign-out")
        assert c.post("/admin/api/sign-in", json={"key": key, "password": made["password"]}).status_code == 403
        operator(c)
        assert key not in str(c.get("/admin/api/apps").json()["apps"])


def test_keys_from_env_cannot_be_changed_or_deleted_here():
    with server() as c:
        operator(c)
        assert c.patch(f"/admin/api/apps/{ENV_KEY}", json={"disabled": True}).status_code == 422
        assert c.delete(f"/admin/api/apps/{ENV_KEY}").status_code == 422
        assert c.post(f"/admin/api/apps/{ENV_KEY}/rotate-secret").status_code == 422
        assert not refused(c, ENV_KEY, "https://env.example")


# -- remembered -----------------------------------------------------------------------

def test_apps_survive_a_restart():
    file = "keep_" + secrets.token_hex(6)
    with server(file) as c:
        made = make(operator(c))
        c.patch(f"/admin/api/apps/{made['key']}", json={"disabled": True})
        other = make(c, "Groww", ["https://groww.example"])
    with server(file) as c:                                      # a new process, the same database
        assert refused(c, made["key"])                           # still disabled
        with connect(c, other["key"], "https://groww.example") as ws:
            assert hello(ws, other["secret"], other["key"])["type"] == "ready"
        operator(c)
        assert {a["name"] for a in c.get("/admin/api/apps").json()["apps"]} >= {"eVitalRx", "Groww"}


def test_changes_are_logged_without_secrets():
    with server() as c:
        made = make(operator(c))
        c.post(f"/admin/api/apps/{made['key']}/rotate-secret")
        c.patch(f"/admin/api/apps/{made['key']}", json={"disabled": True})
        log = c.get("/admin/api/apps").json()["changes"]
        assert [x["action"] for x in log] == ["updated", "secret rotated", "created"]
        assert "sk_" not in str(log) and made["password"] not in str(log)


def test_the_operator_can_see_an_apps_numbers():
    with server() as c:
        made = make(operator(c))
        r = c.get(f"/admin/api/summary?app={made['key']}")
        assert r.status_code == 200 and r.json()["key"] == made["key"] and r.json()["signed"] is True


def test_the_store_limits_the_number_of_apps(monkeypatch):
    import airhail_server.keystore as ks
    monkeypatch.setattr(ks, "MAX_APPS", 2)
    s = Settings(stt=False, llm=False, demo=False)
    store = KeyStore(s)
    store.create("a", [SITE])
    store.create("b", [SITE])
    with pytest.raises(StoreError):
        store.create("c", [SITE])
