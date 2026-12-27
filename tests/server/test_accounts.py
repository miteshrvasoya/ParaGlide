"""Two kinds of account: a business that integrates the SDK, and a customer who uses the extension."""
import sys
from pathlib import Path

import pytest
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).parent))
from test_extension_api import PERSON, token  # noqa: E402
from test_keys import connect  # noqa: E402
from test_session import until  # noqa: E402
from test_signup import FORM, server  # noqa: E402

from airhail_server.config import EXTENSION  # noqa: E402

HELLO = {"type": "hello", "manifest": {"app": {"name": "a site"}}}


def personal(c):
    made = c.post("/portal/api/sign-up", json=PERSON)
    assert made.status_code == 200, made.text
    return made.json()


def test_a_customer_signs_up_with_no_app_or_secret():
    with server(free_limit=200) as c:
        made = personal(c)
        assert made["kind"] == "personal" and made["secret"] == "" and made["free_limit"] == 200
        me = c.get("/portal/api/me").json()
        assert me["kind"] == "personal" and me["name"] == "Priya Shah"


def test_a_business_still_needs_an_app_and_an_address():
    with server() as c:
        assert c.post("/portal/api/sign-up", json={**FORM, "origins": []}).status_code == 422
        assert c.post("/portal/api/sign-up", json={**FORM, "name": ""}).status_code == 422
        assert c.post("/portal/api/sign-up", json={**FORM, "kind": "admin"}).status_code == 422


@pytest.mark.parametrize("form,right,wrong", [(FORM, "business", "personal"), (PERSON, "personal", "business")])
def test_each_kind_has_its_own_sign_in(form, right, wrong):
    with server() as c:
        c.post("/portal/api/sign-up", json=form)
        c.post("/portal/api/sign-out")
        who = {"key": form["email"], "password": form["password"]}
        r = c.post("/portal/api/sign-in", json={**who, "kind": wrong})
        assert r.status_code == 403 and "account" in r.json()["detail"]
        assert c.get("/portal/api/me").status_code == 401
        bad = c.post("/portal/api/sign-in", json={**who, "password": "not the password", "kind": wrong})
        assert bad.json()["detail"] == "wrong key or password"          # nothing is told without the password
        assert c.post("/portal/api/sign-in", json={**who, "kind": right}).json()["kind"] == right


def test_a_customer_cannot_change_business_settings_and_a_business_has_no_extension():
    with server() as c:
        personal(c)
        pw = PERSON["password"]
        assert c.patch("/portal/api/origins", json={"origins": ["https://x.example"], "password": pw}).status_code == 403
        assert c.post("/portal/api/rotate-secret", json={"password": pw}).status_code == 403
        assert c.post("/portal/api/voice", json={"on": False}).status_code == 403
        c.post("/portal/api/sign-out")
        c.post("/portal/api/sign-up", json=FORM)
        for path in ("/portal/api/sites", "/portal/api/learned", "/portal/api/extension"):
            assert c.get(path).status_code == 403
        assert c.post("/portal/api/extension/code").status_code == 403


def test_the_extension_connects_as_the_customer_only_with_its_own_token():
    with server() as c:
        key = personal(c)["key"]
        code = c.post("/portal/api/extension/code").json()["code"]
        r = c.post("/v1/ext/connect", json={"code": code}).json()
        assert r["key"] == key
        with connect(c, key, EXTENSION) as ws:
            ws.send_json({**HELLO, "token": r["token"]})
            assert until(ws, "ready")
        for bad in ({}, {"token": "axt_nope"}):
            with pytest.raises(WebSocketDisconnect) as e:
                with connect(c, key, EXTENSION) as ws:
                    ws.send_json({**HELLO, **bad})
                    ws.receive_json()
            assert e.value.code == 4403
        with pytest.raises(WebSocketDisconnect):                # another website, even with the key
            with connect(c, key, "https://evil.example") as ws:
                ws.receive_json()


def test_another_customers_token_does_not_open_my_account():
    with server() as c:
        key = personal(c)["key"]
        c.post("/portal/api/sign-out")
        c.post("/portal/api/sign-up", json={**PERSON, "email": "b@other.example"})
        theirs = token(c)["Authorization"][7:]
        with pytest.raises(WebSocketDisconnect) as e:
            with connect(c, key, EXTENSION) as ws:
                ws.send_json({**HELLO, "token": theirs})
                ws.receive_json()
        assert e.value.code == 4403


def test_the_customer_sees_the_sites_they_switched_on():
    with server() as c:
        personal(c)
        h = token(c)
        r = c.post("/v1/ext/sites", json={"sites": ["https://app.example.com", "http://localhost:3000", "javascript:alert(1)",
                                                    "https://x.example/path"]}, headers=h)
        assert r.status_code == 200
        sites = c.get("/portal/api/sites").json()["sites"]
        assert [(s["site"], s["on"]) for s in sites] == [("http://localhost:3000", True), ("https://app.example.com", True)]
        c.post("/v1/ext/sites", json={"sites": []}, headers=h)          # switched off again
        assert c.get("/portal/api/sites").json()["sites"] == []
        assert c.post("/v1/ext/sites", json={"sites": []}).status_code == 401


def test_a_business_sees_how_it_integrated():
    with server() as c:
        c.post("/portal/api/sign-up", json=FORM)
        a = c.get("/portal/api/app").json()
        assert a["kind"] == "business" and a["integration"] == {"last_connected": None, "described": None}
