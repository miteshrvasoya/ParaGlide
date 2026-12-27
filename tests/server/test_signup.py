"""A company makes its own account in the customer portal and starts using AirHail."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))

from test_keys import connect, hello  # noqa: E402
from test_session import until  # noqa: E402

from airhail_server.app import create_app  # noqa: E402
from airhail_server.config import Settings  # noqa: E402

SITE = "https://app.acme.example"
FORM = {"owner": "Priya Shah", "email": "Priya@Acme.example", "name": "Acme Billing", "password": "a good long password",
        "origins": [SITE], "signed": True}


def server(**settings):
    s = Settings(stt=False, llm=False, demo=False, keys={}, secrets={}, **settings)
    return TestClient(create_app(s, llm=None, log=lambda m: None))


def test_a_company_signs_up_and_is_signed_in_with_a_free_limit():
    with server(free_limit=300) as c:
        assert c.get("/portal/api/config").json()["signup"] is True
        r = c.post("/portal/api/sign-up", json=FORM)
        assert r.status_code == 200, r.text
        made = r.json()
        assert made["key"].startswith("pk_acme_billing_") and made["secret"].startswith("sk_") and made["free_limit"] == 300
        me = c.get("/portal/api/me").json()                                  # already signed in
        assert me["email"] == "priya@acme.example" and me["owner"] == "Priya Shah" and me["name"] == "Acme Billing"
        a = c.get("/portal/api/app").json()
        assert a["plan"] == "free" and a["monthly_limit"] == 300 and a["origins"] == [SITE] and a["editable"]
        assert "secret" not in a and "admin_hash" not in a
        assert any("signed up by priya@acme.example" in x["note"] for x in a["changes"])


def test_the_new_account_signs_in_by_email_or_by_key_and_the_password_is_theirs():
    with server() as c:
        key = c.post("/portal/api/sign-up", json=FORM).json()["key"]
        c.post("/portal/api/sign-out")
        assert c.get("/portal/api/app").status_code == 401
        assert c.post("/portal/api/sign-in", json={"key": "priya@acme.example", "password": "wrong password!"}).status_code == 403
        assert c.post("/portal/api/sign-in", json={"key": "nobody@acme.example", "password": FORM["password"]}).status_code == 403
        assert c.post("/portal/api/sign-in", json={"key": " PRIYA@acme.example ", "password": FORM["password"]}).status_code == 200
        c.post("/portal/api/sign-out")
        assert c.post("/portal/api/sign-in", json={"key": key, "password": FORM["password"]}).status_code == 200


def test_the_secret_from_sign_up_works_for_a_real_connection():
    with server() as c:
        made = c.post("/portal/api/sign-up", json=FORM).json()
        with connect(c, made["key"], SITE) as ws:
            assert hello(ws, made["secret"], made["key"])["type"] == "ready"
        checks = {x["id"]: x["state"] for x in c.get("/portal/api/app").json()["checks"]}
        assert checks["connected"] == "ok" and checks["tokens"] == "ok"


def test_the_same_email_cannot_sign_up_twice_even_in_another_case():
    with server() as c:
        assert c.post("/portal/api/sign-up", json=FORM).status_code == 200
        r = c.post("/portal/api/sign-up", json={**FORM, "email": "PRIYA@ACME.EXAMPLE", "name": "Other"})
        assert r.status_code == 409 and "already exists" in r.json()["detail"]


@pytest.mark.parametrize("change, why", [
    ({"email": "not an email"}, "valid email"),
    ({"password": "short"}, "at least 10"),
    ({"owner": "  "}, "your name"),
    ({"name": ""}, "name of up to 80"),
    ({"origins": []}, "at least one"),
    ({"origins": ["*"]}, "bare *"),
    ({"origins": ["https://app.acme.example/path"]}, "path"),
])
def test_bad_forms_are_explained_and_make_nothing(change, why):
    with server() as c:
        r = c.post("/portal/api/sign-up", json={**FORM, **change})
        assert r.status_code == 422 and why in str(r.json()["detail"]).lower().replace("*", "*"), r.text
        assert c.get("/portal/api/app").status_code == 401                    # nobody was signed in


def test_signing_up_can_be_switched_off():
    with server(signup=False) as c:
        assert c.get("/portal/api/config").json()["signup"] is False
        assert c.post("/portal/api/sign-up", json=FORM).status_code == 403


def test_one_address_cannot_make_accounts_without_end():
    with server() as c:
        codes = [c.post("/portal/api/sign-up", json={**FORM, "email": f"p{i}@acme.example"}).status_code for i in range(8)]
        assert codes[:5] == [200] * 5 and set(codes[5:]) == {429}


def test_other_websites_cannot_sign_people_up():
    with server() as c:
        assert c.post("/portal/api/sign-up", json=FORM, headers={"origin": "https://evil.example"}).status_code == 403


def test_signing_up_leaves_room_for_the_operator(monkeypatch):
    import airhail_server.keystore as ks
    monkeypatch.setattr(ks, "MAX_APPS", ks.SIGNUP_RESERVE + 1)
    with server() as c:
        assert c.post("/portal/api/sign-up", json=FORM).status_code == 200
        r = c.post("/portal/api/sign-up", json={**FORM, "email": "b@acme.example"})
        assert r.status_code == 422 and "can't take new sign-ups" in r.json()["detail"]


def test_without_a_signing_secret_only_on_this_computer():
    with server() as c:
        made = c.post("/portal/api/sign-up", json={**FORM, "signed": False}).json()
        assert made["secret"] == "" and made["signed"] is False
    with server(host="0.0.0.0") as c:                                      # reachable from other computers
        assert c.get("/portal/api/config").json()["may_skip_tokens"] is False
        assert c.post("/portal/api/sign-up", json={**FORM, "signed": False}).status_code == 422


def test_the_free_limit_stops_commands_and_a_new_account_is_not_an_operator_app():
    with server(free_limit=1) as c:
        made = c.post("/portal/api/sign-up", json=FORM).json()
        stats = c.app.state.stats
        stats.record(made["key"], "u1", True, "")
        stats.summary(made["key"], 1)
        stats._month.clear()
        with connect(c, made["key"], SITE) as ws:
            hello(ws, made["secret"], made["key"])
            ws.send_json({"type": "text", "text": "open invoices"})
            done = until(ws, "done")[0]
            assert not done["ok"] and "month" in done["say"]
        assert c.post("/admin/api/sign-in", json={"key": made["key"], "password": FORM["password"]}).status_code in (403, 503)


def test_the_operator_sees_who_signed_up():
    from airhail_server.admin import hash_password
    with server(operator=hash_password("boss", rounds=1000)) as c:
        c.post("/portal/api/sign-up", json=FORM)
        op = TestClient(c.app)
        assert op.post("/admin/api/sign-in", json={"key": "operator", "password": "boss"}).status_code == 200
        row = op.get("/admin/api/apps").json()["apps"][0]
        assert row["email"] == "priya@acme.example" and row["plan"] == "free"
