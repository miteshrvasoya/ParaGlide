"""My commands, through the portal and a voice connection."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_dashboard import ORDER, server, sign_in  # noqa: E402
from test_resume import hello  # noqa: E402
from test_session import FakeLLM, connect, until  # noqa: E402

ORIGIN = {"Origin": "http://testserver"}


def add(c, phrase, *steps, **kw):
    return c.post("/portal/api/routines", json={"phrase": phrase, "steps": list(steps), **kw}, headers=ORIGIN)


def run(ws, text, *results):
    """(the reply, the calls made, what was said on the way)"""
    ws.send_json({"type": "text", "text": text})
    calls, said = [], []
    pending = list(results)
    while True:
        m = ws.receive_json()
        if m["type"] == "call":
            calls.append(m)
            ws.send_json({"type": "result", "id": m["id"], **{"ok": True, **(pending.pop(0) if pending else {})}})
        elif m["type"] == "say":
            said.append(m["text"])
        elif m["type"] == "done":
            return m, calls, said


def test_each_step_runs_in_turn_and_a_change_still_asks():
    llm = FakeLLM([ORDER])
    with server(llm) as c:
        assert sign_in(c).status_code == 200
        assert add(c, "restock {supplier}", "open purchase invoices", "order five pens from {supplier}").status_code == 200
        with connect(c) as ws:
            hello(ws)
            done, calls, said = run(ws, "Restock Apex.", {}, {})
            assert done["ok"], done
            assert [x["tool"] for x in calls] == ["navigate", "action"]
            assert calls[1]["confirm"] is True
            assert [s for s in said if s.startswith("Step")] == ["Step 1 of 2: open purchase invoices", "Step 2 of 2: order five pens from Apex"]
        assert "from Apex" in str(llm.seen[0])
        assert c.get("/portal/api/summary").json()["totals"]["commands"] == 2


def test_it_stops_at_the_first_no():
    with server(FakeLLM([ORDER, ORDER])) as c:
        sign_in(c)
        add(c, "double order", "order five pens from Apex", "open purchase invoices")
        with connect(c) as ws:
            hello(ws)
            done, calls, _ = run(ws, "double order", {"ok": False, "declined": True, "error": "the user said no"})
            assert done["say"].startswith("Stopped at step 1 of 2.") and len(calls) == 1


def test_the_page_is_told_the_phrases_and_they_can_be_changed_and_deleted():
    with server() as c:
        assert add(c, "morning check", "open purchase invoices").status_code == 401
        sign_in(c)
        ident = add(c, "morning check", "open purchase invoices").json()["id"]
        assert add(c, "Morning  Check", "x").status_code == 422                # said the same way
        assert add(c, "hi", "x").status_code == 422
        assert add(c, "evening check", "open purchase invoices", id=ident).status_code == 200
        assert [r["phrase"] for r in c.get("/portal/api/routines").json()["rows"]] == ["evening check"]
        with connect(c) as ws:
            ws.send_json({"type": "hello", "manifest": {"app": {"name": "x"}}})
            assert until(ws, "ready")[0]["routines"] == ["evening check"]
        assert c.app.state.routines.all("pk_someone_else") == []
        c.post("/portal/api/routines/delete", json={"id": ident}, headers=ORIGIN)
        assert c.get("/portal/api/routines").json()["rows"] == []


def test_it_stops_at_a_step_that_does_not_work():
    with server(FakeLLM([{"say": "I can't.", "calls": [], "done": True, "unable": True}])) as c:
        sign_in(c)
        add(c, "odd pair", "make me a sandwich now", "open purchase invoices")
        with connect(c) as ws:
            hello(ws)
            done, calls, _ = run(ws, "odd pair")
            assert not done["ok"] and done["say"].startswith("Step 1 of 2 didn't work.") and not calls

