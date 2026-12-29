"""Running commands from what was learned: releases, the merge with the page, and locator records."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_accounts import personal  # noqa: E402
from test_extension_api import token  # noqa: E402
from test_keys import connect  # noqa: E402
from test_session import FakeLLM, until  # noqa: E402
from test_signup import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from airhail_core import protocol  # noqa: E402
from airhail_server import learned  # noqa: E402
from airhail_server.app import create_app  # noqa: E402
from airhail_server.config import EXTENSION, Settings  # noqa: E402
from airhail_server.modelstore import ModelStore  # noqa: E402

WS = "app:pk_a"
NAMED = {"by": "role", "role": "button", "name": "Save booking"}
ATTR = {"by": "attr", "attr": "name", "value": "save"}


def screen(url="/bookings/new", title="New booking", button="Save booking", host="shop.example"):
    return {"v": 1, "host": host, "url": url, "title": title, "nav_path": [title], "tables": [], "elements": [
        {"kind": "field", "label": "Tool", "type": "choice", "options": ["Drill", "Ladder"],
         "locators": [{"by": "label", "value": "Tool"}]},
        {"kind": "button", "label": button, "locators": [NAMED, ATTR]}]}


def learnt(*screens, ws=WS):
    model = ModelStore()
    product = model.product_for(ws, "shop.example")
    for s in screens or [screen()]:
        assert model.ingest(ws, {**s, "product": product})["accepted"]
    return model, product


def page(*screens):
    return protocol.normalize_manifest({"app": {"name": "shop"}, "screens": list(screens)})


def button_of(release):
    return release["targets"]["actions"]["bookings.new.save-booking"]["button"]


def test_learned_screens_and_buttons_join_what_the_page_shows():
    model, product = learnt()
    manifest, targets = learned.merge(page({"id": "home", "title": "Home"}), model.release(product, WS))
    assert [s["id"] for s in manifest["screens"]] == ["home", "learned.bookings.new"]
    assert targets[("navigate", "learned.bookings.new")]["route"] == "/bookings/new"
    action = protocol.find(manifest, "actions", "learned.bookings.new.save-booking")
    assert action["risk"] == "safe" and ("action", action["id"]) in targets


def test_a_screen_the_page_already_has_gets_only_what_it_lacks():
    model, product = learnt()
    release = model.release(product, WS)
    manifest, targets = learned.merge(page({"id": "new", "title": "new  BOOKING"}), release)
    assert len(manifest["screens"]) == 1 and manifest["screens"][0]["params"]["tool"]["enum"] == ["Drill", "Ladder"]
    assert ("navigate", "new") in targets
    own = page({"id": "new", "title": "New booking", "params": {"size": {"type": "string"}}})
    manifest, targets = learned.merge(own, release)
    assert list(manifest["screens"][0]["params"]) == ["size"] and ("navigate", "new") not in targets


def test_addresses_that_act_or_need_an_id_are_never_opened():
    for route in ("/logout", "/bookings/{id}", "//evil.example", "/items/5/delete", "https://evil.example/x"):
        assert not learned.usable(route), route
    model, product = learnt(screen(url="/account/logout", title="Leave"))
    manifest, targets = learned.merge(page(), model.release(product, WS))
    assert not manifest["screens"] and not manifest["actions"] and not targets


def test_money_buttons_get_no_directions():
    model, product = learnt(screen(button="Pay now"))
    release = model.release(product, WS)
    assert not release["targets"]["actions"]
    assert not learned.merge(page(), release)[0]["actions"]


def test_a_new_version_only_when_something_changed_and_it_can_be_taken_back():
    model, product = learnt()
    assert model.release(product, WS)["version"] == 1
    assert model.release(product, WS)["version"] == 1
    model.ingest(WS, {**screen(button="Save it"), "product": product})
    changed = model.release(product, WS)
    assert changed["version"] == 2 and any("save-it" in a for a in changed["targets"]["actions"])
    assert model.retire_release(product, WS)
    back = model.release(product, WS)
    assert back["version"] == 1 and not any("save-it" in a for a in back["targets"]["actions"])


def test_the_locator_that_works_is_tried_first():
    model, product = learnt()
    item = button_of(model.release(product, WS))
    assert item["locators"] == [NAMED, ATTR]
    model.record_outcomes(WS, [(item["element"], learned.spec(NAMED), False), (item["element"], learned.spec(ATTR), True)])
    assert button_of(model.release(product, WS))["locators"] == [ATTR, NAMED]


def test_another_customer_gets_nothing_of_it():
    model, product = learnt()
    assert not model.release(product, "app:pk_b")["screens"]
    model.forget_workspace(WS)
    assert "Save booking" not in model.db.dump()


def test_a_command_carries_directions_and_only_they_can_be_reported_on():
    llm = FakeLLM([{"calls": [{"tool": "action", "args": {"name": "learned.bookings.new.save-booking"}}], "done": True,
                   "say": "Saved."}])
    settings = Settings(stt=False, llm=False, demo=False, keys={}, secrets={})
    with TestClient(create_app(settings, llm=llm, log=lambda m: None)) as c:
        key = personal(c)["key"]
        h = token(c)
        assert c.post("/v1/model/observations", json={"observations": [screen()]}, headers=h).json()["accepted"] == 1
        with connect(c, key, EXTENSION) as ws:
            ws.send_json({"type": "hello", "manifest": {"app": {"name": "shop"}}, "token": h["Authorization"][7:],
                          "site": "https://shop.example"})
            until(ws, "ready")
            ws.send_json({"type": "text", "text": "please save this booking for me"})
            call = until(ws, "call")[0]
            assert not call["confirm"] and call["target"]["route"] == "/bookings/new"
            item = call["target"]["button"]
            ws.send_json({"type": "result", "id": call["id"], "ok": True, "data": {}, "used": [
                {"element": item["element"], "locator": NAMED, "ok": True},
                {"element": item["element"], "locator": {"by": "label", "value": "made up"}, "ok": True},
                {"element": 999999, "locator": NAMED, "ok": True}]})
            until(ws, "done")
        with c.app.state.model.db.tx() as db:
            rows = db.execute("SELECT element_id, locator FROM locator_outcomes").fetchall()
        assert [(r[0], json.loads(r[1])) for r in rows] == [(item["element"], NAMED)]


def test_what_a_browser_cannot_find_is_listed_emailed_once_and_cleared():
    save = {"tool": "action", "args": {"name": "learned.bookings.new.save-booking"}}
    plan = {"calls": [save], "done": True, "say": "Saved."}
    llm = FakeLLM([plan, {"calls": [], "done": True, "say": "I could not."}, plan])     # fails, then works
    settings = Settings(stt=False, llm=False, demo=False, keys={}, secrets={}, smtp_url="smtp://127.0.0.1:9",
                        mail_from="no-reply@example.com", public_url="https://voice.example.com")
    with TestClient(create_app(settings, llm=llm, log=lambda m: None)) as c:
        sent = []
        c.app.state.mail.send = lambda to, subject, text: sent.append(subject)
        key = personal(c)["key"]
        settings.unverified.discard(key)
        h = token(c)
        c.post("/v1/model/observations", json={"observations": [screen()]}, headers=h)
        with connect(c, key, EXTENSION) as ws:
            ws.send_json({"type": "hello", "manifest": {"app": {"name": "shop"}}, "token": h["Authorization"][7:],
                          "site": "https://shop.example"})
            until(ws, "ready")

            def press(*used, ok=False):
                ws.send_json({"type": "text", "text": "please save this booking for me"})
                call = until(ws, "call")[0]
                element = call["target"]["button"]["element"]
                ws.send_json({"type": "result", "id": call["id"], "ok": ok, "error": "" if ok else "not found",
                              "used": [u if "screen" in u else {"element": element, **u} for u in used]})
                until(ws, "done")

            def problems():
                return [(p["screen"], p["label"]) for p in c.get("/portal/api/learned").json()["apps"][0]["problems"]]

            press({"missing": True}, {"screen": "made up", "missing": True})
            assert problems() == [("New booking", "Save booking")]
            assert sent.count("AirHail: a site you use has changed") == 1
            press({"found": True}, ok=True)
            assert problems() == []

