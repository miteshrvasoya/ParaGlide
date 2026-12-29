"""The extension signs in through the portal and uploads structure; the portal shows and deletes it."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from test_signup import server  # noqa: E402

OBS = {"v": 1, "host": "app.groww.in", "url": "/stocks/user/watchlist", "title": "Watchlist", "kind": "list",
       "nav_path": ["Stocks", "Watchlist"], "tables": [{"columns": ["Name", "Price"]}],
       "elements": [{"kind": "field", "label": "Sort by", "type": "choice", "options": ["Name", "Price"], "locators": []},
                    {"kind": "button", "label": "Buy", "locators": []},
                    {"kind": "field", "label": "Password", "type": "password", "locators": []}]}


PERSON = {"kind": "personal", "owner": "Priya Shah", "email": "priya@home.example", "password": "a good long password"}


def signed_up(c):
    assert c.post("/portal/api/sign-up", json=PERSON).status_code == 200


def token(c, label="Edge"):
    code = c.post("/portal/api/extension/code").json()["code"]
    r = c.post("/v1/ext/connect", json={"code": code, "label": label})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_code_is_needed_and_works_once():
    with server() as c:
        assert c.post("/portal/api/extension/code").status_code == 401           # not signed in
        signed_up(c)
        code = c.post("/portal/api/extension/code").json()["code"]
        assert c.post("/v1/ext/connect", json={"code": "nonsense1"}).status_code == 403
        assert c.post("/v1/ext/connect", json={"code": code}).status_code == 200
        assert c.post("/v1/ext/connect", json={"code": code}).status_code == 403   # used up


def test_uploads_need_a_token():
    with server() as c:
        assert c.post("/v1/model/observations", json={"observations": []}).status_code == 401
        assert c.post("/v1/model/observations", json={"observations": []}, headers={"Authorization": "Bearer axt_x"}).status_code == 401


def test_upload_learns_structure_and_drops_secrets_and_blocks_money():
    with server() as c:
        signed_up(c)
        h = token(c)
        r = c.post("/v1/model/observations", json={"observations": [OBS]}, headers=h).json()
        assert r["accepted"] == 1 and any(d["what"] == "Password" for d in r["dropped"])
        m = c.get("/v1/model/app-groww-in", headers=h).json()
        assert m["screens"][0]["params"]["sortBy"]["enum"] == ["Name", "Price"]
        assert {a["title"]: a["risk"] for a in m["actions"]} == {"Buy": "blocked"}


def test_the_server_picks_the_product_not_the_browser():
    with server() as c:
        signed_up(c)
        h = token(c)
        c.post("/v1/model/observations", json={"observations": [{**OBS, "product": "someone-elses"}]}, headers=h)
        apps = c.get("/portal/api/learned").json()["apps"]
        assert [a["product"] for a in apps] == ["app-groww-in"] and not apps[0]["private"] and apps[0]["screens"] == 1


def test_bad_hosts_and_junk_are_refused_not_crashed():
    with server() as c:
        signed_up(c)
        h = token(c)
        r = c.post("/v1/model/observations", json={"observations": [{**OBS, "host": "not a host"}, {**OBS, "host": ""}, {"v": 9}]},
                   headers=h).json()
        assert r["accepted"] == 0
        assert c.post("/v1/model/observations", json={"observations": ["x" * 5]}, headers=h).status_code == 422
        assert c.post("/v1/model/observations", json={"observations": [{}] * 201}, headers=h).status_code == 422


def test_two_customers_never_see_each_other():
    with server() as c:
        signed_up(c)
        h1 = token(c)
        c.post("/v1/model/observations", json={"observations": [OBS]}, headers=h1)
        c.post("/portal/api/sign-out")
        c.post("/portal/api/sign-up", json={**PERSON, "email": "b@other.example"})
        h2 = token(c)
        assert c.get("/portal/api/learned").json()["apps"] == []
        assert not c.get("/v1/model/app-groww-in", headers=h2).json()["screens"]      # one person's sight isn't enough


def test_the_manifest_is_cached_by_etag():
    with server() as c:
        signed_up(c)
        h = token(c)
        c.post("/v1/model/observations", json={"observations": [OBS]}, headers=h)
        r = c.get("/v1/model/app-groww-in", headers=h)
        again = c.get("/v1/model/app-groww-in", headers={**h, "If-None-Match": r.headers["etag"]})
        assert again.status_code == 304


def test_the_customer_can_list_revoke_and_forget():
    with server() as c:
        signed_up(c)
        h = token(c)
        c.post("/v1/model/observations", json={"observations": [OBS]}, headers=h)
        [b] = c.get("/portal/api/extension").json()["browsers"]
        assert b["label"] == "Edge"
        assert c.post("/portal/api/learned/sharing", json={"share": False}).json() == {"sharing": False}
        assert c.post("/portal/api/learned/forget", json={"password": "wrong password!"}).status_code == 403
        r = c.post("/portal/api/learned/forget", json={"password": PERSON["password"], "product": "app-groww-in"})
        assert r.json()["screens"] == 1 and c.get("/portal/api/learned").json()["apps"] == []
        assert c.delete(f"/portal/api/extension/{b['id']}").status_code == 200
        assert c.post("/v1/model/observations", json={"observations": []}, headers=h).status_code == 401
        assert c.delete(f"/portal/api/extension/{b['id']}").status_code == 404


def test_only_extensions_may_call_from_a_browser_page():
    with server() as c:
        ok = c.options("/v1/model/observations", headers={"Origin": "chrome-extension://" + "a" * 32,
                                                          "Access-Control-Request-Method": "POST"})
        assert ok.headers.get("access-control-allow-origin") == "chrome-extension://" + "a" * 32
        bad = c.options("/v1/model/observations", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        assert "access-control-allow-origin" not in bad.headers
