"""Email links, the customer's own copy of their data, and deleting their account."""

import re

from fastapi.testclient import TestClient

from airhail_server.app import create_app
from airhail_server.config import Settings

PASSWORD = "a long password 1"
NEW = "another long password"


def app(**settings):
    s = Settings(stt=False, llm=False, demo=False, free_limit=0, **settings)
    return TestClient(create_app(s, log=lambda m: None))


def mailed(c):
    """Catch what would be sent."""
    sent = []
    c.app.state.mail.send = lambda to, subject, text: sent.append((to, subject, text))
    return sent


def token(mail):
    return re.search(r"/portal/\w+/#(\S+)", mail[2])[1]


def sign_up(c, email="ana@example.com"):
    r = c.post("/portal/api/sign-up", json={"kind": "business", "owner": "Ana", "email": email, "name": "Shop",
                                             "password": PASSWORD, "origins": ["http://localhost"]})
    assert r.status_code == 200, r.text
    return r.json()["key"]


def sign_in(c, password=PASSWORD):
    return c.post("/portal/api/sign-in", json={"key": "ana@example.com", "password": password}).status_code


MAIL = {"smtp_url": "smtp://127.0.0.1:9", "mail_from": "no-reply@example.com", "public_url": "https://voice.example.com"}


def test_a_new_address_has_to_be_confirmed_and_the_link_works_once():
    with app(**MAIL) as c:
        sent = mailed(c)
        key = sign_up(c)
        assert key in c.app.state.settings.unverified and c.get("/portal/api/me").json()["unverified"] is True
        assert sent[0][0] == "ana@example.com" and "https://voice.example.com/portal/verify/#" in sent[0][2]
        assert c.post("/portal/api/verify", json={"token": "made up"}).status_code == 403
        assert c.post("/portal/api/verify", json={"token": token(sent[0])}).status_code == 200
        assert key not in c.app.state.settings.unverified and "unverified" not in c.get("/portal/api/me").json()
        assert c.post("/portal/api/verify", json={"token": token(sent[0])}).status_code == 403


def test_a_forgotten_password_is_reset_by_email_and_signs_everyone_out():
    with app(**MAIL) as c:
        sent = mailed(c)
        sign_up(c)
        for email in ("nobody@example.com", "ana@example.com"):           # the same answer for both
            assert c.post("/portal/api/forgot", json={"email": email}).json() == {"ok": True}
        assert [m[0] for m in sent[1:]] == ["ana@example.com"]
        link = token(sent[1])
        assert c.post("/portal/api/reset", json={"token": link, "password": "short"}).status_code == 422
        assert c.post("/portal/api/reset", json={"token": link, "password": NEW}).status_code == 200
        assert c.get("/portal/api/me").status_code == 401
        assert sign_in(c) == 403 and sign_in(c, NEW) == 200
        assert c.post("/portal/api/reset", json={"token": link, "password": NEW}).status_code == 403


def test_without_a_mail_server_nothing_changes():
    with app() as c:
        key = sign_up(c)
        assert key not in c.app.state.settings.unverified
        assert c.get("/portal/api/config").json()["email"] is False
        assert c.post("/portal/api/forgot", json={"email": "ana@example.com"}).status_code == 403


def test_a_customer_can_take_their_data_and_delete_their_account():
    with app() as c:
        key = sign_up(c)
        stats, database = c.app.state.stats, c.app.state.database
        stats.record(key, "u1", True, kind="navigate", target="Sales bills")
        data = c.get("/portal/api/my-data")
        assert "attachment" in data.headers["content-disposition"]
        d = data.json()
        assert d["account"]["email"] == "ana@example.com" and d["commands"][0]["target"] == "Sales bills"
        assert "password" not in data.text and "sk_" not in data.text
        assert c.post("/portal/api/delete-account", json={"password": "wrong"}).status_code == 403
        assert c.post("/portal/api/delete-account", json={"password": PASSWORD}).status_code == 200
        stats.record(key, "u1", True)                       # a page that was still open
        assert c.get("/portal/api/me").status_code == 401 and sign_in(c) != 200
        dump = database.dump()
        assert "ana@example.com" not in dump and "Sales bills" not in dump and "Ana" not in dump
