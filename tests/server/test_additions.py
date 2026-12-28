"""Limit warnings, the list of changes made by voice, and the portal's try-a-command box."""

from fastapi.testclient import TestClient

from airhail_server.app import create_app
from airhail_server.config import Settings
from airhail_server.usage import warn
from test_privacy import MAIL, mailed, sign_up, token
from test_session import HELLO, FakeLLM, connect, until

ORDER = {"say": "Ordering.", "done": True, "calls": [
    {"tool": "action", "args": {"name": "createPurchaseOrder", "params": {"supplier": "Apex", "product": "Pens", "quantity": 5}}}]}


def app(llm=None, **settings):
    s = Settings(stt=False, llm=False, demo=False, **settings)
    return TestClient(create_app(s, llm=llm, log=lambda m: None))


def test_the_owner_is_warned_once_at_80_and_once_at_100_percent():
    with app(free_limit=10, **MAIL) as c:
        sent = mailed(c)
        key = sign_up(c)
        state = c.app.state

        def use(n):
            for _ in range(n):
                state.stats.record(key, "a", True)
            state.stats._month.clear()
            warn(state.settings, state.stats, state.store, state.mail, key)
            return [m[1] for m in sent[1:]]                # after the confirmation email

        assert use(9) == []                                # not to an address nobody confirmed
        c.post("/portal/api/verify", json={"token": token(sent[0])})
        assert use(0) == ["AirHail: most of your monthly commands are used"]
        assert len(use(0)) == 1
        assert use(1)[1:] == ["AirHail: your monthly commands are used up"]
        assert len(use(1)) == 2


def test_a_change_made_by_voice_is_listed_and_a_declined_one_is_not():
    with app(FakeLLM([ORDER, ORDER]), free_limit=0) as c:
        key = sign_up(c)
        c.app.state.settings.keys[key] = ["http://testserver"]
        c.app.state.settings.secrets.pop(key)
        with c.websocket_connect(f"/v1/session?key={key}", headers={"origin": "http://testserver"}) as ws:
            ws.send_json(HELLO)
            until(ws, "ready")
            for answer in ({"ok": True}, {"ok": False, "declined": True}):
                ws.send_json({"type": "text", "text": "please restock the pens"})
                call = until(ws, "call")[0]
                ws.send_json({"type": "result", "id": call["id"], **answer})
                until(ws, "done")
        d = c.get("/portal/api/changes").json()
        assert [r["title"] for r in d["rows"]] == ["Create purchase order"]
        assert "Apex" not in str(d) and c.get("/portal/api/my-data").json()["changes_by_voice"] == d["rows"]


def test_try_a_command_shows_what_would_happen_and_counts_nothing():
    with app(free_limit=0) as c:
        assert c.post("/portal/api/try", json={"text": "open customers"}).status_code == 401
        key = sign_up(c)
        for text in c.get("/portal/api/try").json()["examples"]:
            assert c.post("/portal/api/try", json={"text": text}).json()["understood"], text
        assert c.post("/portal/api/try", json={"text": "pay all the bills"}).json()["calls"] == []
        assert c.app.state.stats.summary(key, 7)["totals"]["worked"] == 0
