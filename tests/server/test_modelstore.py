"""The App Model store: learning from observations, layers, sharing only what many agree on,
forgetting, and compiling into the manifest the planner already understands."""
import json
from datetime import date

import pytest

from airhail_core import intents, protocol
from airhail_server.modelstore import ModelStore


class Clock:
    t = 1_000_000.0
    def __call__(self):
        return self.t


@pytest.fixture
def store():
    s = ModelStore(clock=Clock(), agree=3)
    s.add_product("groww", "Groww", ["groww.in", "*.groww.in"])
    yield s
    s.close()


def el(kind, label, **kw):
    return {"kind": kind, "label": label, "type": kw.pop("type", "text") if kind == "field" else None,
            "locators": kw.pop("locators", [{"by": "label", "value": label}]), **kw}


def obs(elements, url="/stocks/user/watchlist", title="Watchlist", **kw):
    return {"v": 1, "product": "groww", "host": "groww.in", "url": url, "title": title, "kind": "list",
            "nav_path": ["Stocks", title], "elements": elements, "tables": [{"columns": ["Name", "Price"]}], **kw}


BASE = [el("field", "Sort by", type="choice", options=["Name", "Price"]), el("button", "Add to watchlist"),
        el("button", "Next")]


def test_a_product_is_found_by_host(store):
    assert store.product_for_host("app.groww.in") == "groww"
    assert store.product_for_host("groww.in:443") == "groww"
    assert store.product_for_host("notgroww.in") is None
    assert store.product_for_host("evil.com") is None


def test_learning_builds_screens_and_elements_with_risk(store):
    r = store.ingest("w1", obs(BASE))
    assert r["accepted"] and r["screen"] == "stocks.user.watchlist"
    [screen] = store.view("groww", "w1")
    risks = {e["key"]: e["risk"] for e in screen["elements"]}
    assert risks == {"field:sort-by": "safe", "button:add-to-watchlist": "safe", "button:next": "safe"}
    assert screen["group_path"] == "Stocks" and screen["columns"] == ["Name", "Price"]


def test_unknown_or_switched_off_products_learn_nothing(store):
    bad = obs(BASE); bad["product"] = "nothere"
    assert not store.ingest("w1", bad)["accepted"]
    store.set_status("groww", "off")
    assert not store.ingest("w1", obs(BASE))["accepted"]
    assert store.view("groww", "w1") == []


def test_seeing_it_again_adds_confidence_not_duplicates(store):
    for _ in range(4):
        store.ingest("w1", obs(BASE))
    [screen] = store.view("groww", "w1")
    assert screen["seen"] == 4 and len(screen["elements"]) == 3
    assert screen["confidence"] == round(4 / 6, 2)


def test_an_element_that_goes_missing_goes_stale_after_three_looks(store):
    store.ingest("w1", obs(BASE))
    for _ in range(3):
        store.ingest("w1", obs(BASE[:2]))
    keys = {e["key"] for e in store.view("groww", "w1")[0]["elements"]}
    assert "button:next" not in keys and "button:add-to-watchlist" in keys
    store.ingest("w1", obs(BASE))                       # it came back
    assert "button:next" in {e["key"] for e in store.view("groww", "w1")[0]["elements"]}


def test_a_changed_screen_is_flagged_as_drift(store):
    assert not store.ingest("w1", obs(BASE))["drift"]
    assert not store.ingest("w1", obs(BASE))["drift"]
    assert store.ingest("w1", obs(BASE + [el("field", "Exchange")]))["drift"]


def test_a_stricter_risk_always_wins(store):
    store.ingest("w1", obs([el("button", "Delete")]))
    store.ingest("w1", obs([el("button", "Delete")]), source="sdk")
    [e] = store.view("groww", "w1")[0]["elements"]
    assert e["risk"] == "confirm"


def test_money_buttons_are_blocked_and_never_become_actions_that_run(store):
    store.ingest("w1", obs([el("button", "Buy"), el("button", "Place order"), el("button", "Add to watchlist")]))
    m = store.compile_manifest("groww", "w1")
    risk = {a["title"]: a["risk"] for a in m["actions"]}
    assert risk["Buy"] == "blocked" and risk["Place order"] == "blocked" and risk["Add to watchlist"] == "safe"


def test_secret_fields_never_reach_the_store(store):
    r = store.ingest("w1", obs([el("field", "Password", type="password"), el("field", "Search", type="search")]))
    assert any(d["what"] == "Password" for d in r["dropped"])
    assert "assword" not in json.dumps(store.view("groww", "w1"))


def test_no_value_or_row_is_in_the_database_file(store):
    store.ingest("w1", obs([el("field", "Customer", value="Mr Patel Holdings"), el("button", "Next")],
                           tables=[{"columns": ["Name"], "rows": [["Mr Patel Holdings"]]}]))
    dump = store.db.dump()
    assert "Patel" not in dump


def test_workspaces_do_not_see_each_other(store):
    store.ingest("w1", obs([el("field", "Our own filter", type="text"), el("button", "Next")]))
    store.ingest("w2", obs([el("button", "Next")]))
    assert "field:our-own-filter" not in json.dumps(store.view("groww", "w2"))
    assert "field:our-own-filter" in json.dumps(store.view("groww", "w1"))


def agree(store, n, elements=BASE, share=True):
    for i in range(n):
        store.set_sharing(f"w{i}", share)
        store.ingest(f"w{i}", obs(elements))


def test_nothing_is_shared_until_enough_workspaces_agree(store):
    agree(store, 2)
    assert store.promote("groww") == {"screens": 0, "elements": 0}
    assert store.view("groww", "brand-new") == []
    store.set_sharing("w2", True)
    store.ingest("w2", obs(BASE))
    assert store.promote("groww")["screens"] == 1
    new = store.view("groww", "brand-new")                  # a customer who has taught us nothing
    assert [s["key"] for s in new] == ["stocks.user.watchlist"] and len(new[0]["elements"]) == 3
    assert new[0]["tenants"] == 3


def test_only_what_they_agree_on_is_shared(store):
    for i in range(3):
        store.set_sharing(f"w{i}", True)
        store.ingest(f"w{i}", obs(BASE + ([el("field", "Internal code")] if i == 0 else [])))
    store.promote("groww")
    assert "internal-code" not in json.dumps(store.view("groww", "new"))


def test_choice_lists_are_shared_only_when_identical(store):
    for i in range(3):
        store.set_sharing(f"w{i}", True)
        store.ingest(f"w{i}", obs([el("field", "Customer", type="choice", options=[f"A{i}", "B"]),
                                   el("field", "Status", type="choice", options=["Open", "Closed"])]))
    store.promote("groww")
    by = {e["key"]: e for e in store.view("groww", "new")[0]["elements"]}
    assert by["field:status"]["options"] == ["Open", "Closed"]
    assert by["field:customer"]["options"] is None


def test_switching_sharing_off_keeps_a_workspace_out(store):
    assert store.sharing("w0") is True
    agree(store, 4, share=False)
    assert store.sharing("w0") is False and store.promote("groww") == {"screens": 0, "elements": 0}


def test_workspaces_that_do_not_share_are_not_counted(store):
    agree(store, 2)
    store.set_sharing("w9", False)
    store.ingest("w9", obs(BASE))
    assert store.promote("groww")["screens"] == 0


def test_private_products_are_never_shared(store):
    store.add_product("acme-erp", "Acme ERP", ["erp.acme.com"], visibility="private", owner_workspace="acme")
    for i in range(4):
        o = obs(BASE); o["product"] = "acme-erp"
        store.ingest(f"w{i}", o)
    assert store.promote("acme-erp") == {"screens": 0, "elements": 0}
    assert store.product_for_host("erp.acme.com", "other") is None
    assert store.product_for_host("erp.acme.com", "acme") == "acme-erp"


def test_shared_risk_is_the_strictest_of_those_who_agree(store):
    for i, label in enumerate(["Delete", "Delete", "Delete"]):
        store.set_sharing(f"w{i}", True)
        store.ingest(f"w{i}", obs([el("button", label)]))
    store.promote("groww")
    assert store.view("groww", "new")[0]["elements"][0]["risk"] == "confirm"


def test_a_workspace_can_add_its_own_on_top_of_the_shared_layer(store):
    agree(store, 3)
    store.promote("groww")
    store.ingest("mine", obs([el("field", "My custom field")]))
    keys = {e["key"] for e in store.view("groww", "mine")[0]["elements"]}
    assert {"field:sort-by", "field:my-custom-field"} <= keys
    assert "field:my-custom-field" not in {e["key"] for e in store.view("groww", "someone-else")[0]["elements"]}


def test_forgetting_removes_one_workspace_and_leaves_others(store):
    agree(store, 3)
    store.add_vocabulary("w0", "groww", "Reliance")
    store.promote("groww")
    gone = store.forget_workspace("w0")
    assert gone["screens"] == 1 and gone["observations"] == 1 and gone["vocabulary"] == 1
    assert store.vocabulary("w0", "groww") == []
    with store.db.tx() as db:
        assert db.execute("SELECT count(*) FROM screens WHERE workspace='w0'").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM elements WHERE screen_id NOT IN (SELECT id FROM screens)").fetchone()[0] == 0
    assert store.view("groww", "w1")                        # others keep theirs
    with pytest.raises(ValueError):
        store.forget_workspace("")


def test_old_observations_are_pruned(store):
    clock = store.clock
    store.ingest("w1", obs(BASE))
    clock.t += 31 * 86400
    store.ingest("w1", obs(BASE))                          # the next day's first upload tidies
    assert store.prune() == 0
    with store.db.tx() as db:
        assert db.execute("SELECT count(*) FROM observations").fetchone()[0] == 1


def test_compiled_manifest_is_valid_and_has_filters_and_actions(store):
    store.ingest("w1", obs(BASE + [el("field", "Search", type="search"), el("field", "Date", type="date")]))
    store.add_vocabulary("w1", "groww", "Reliance")
    m = store.compile_manifest("groww", "w1")
    assert protocol.normalize_manifest(m)["app"]["name"] == "Groww"
    [screen] = m["screens"]
    assert screen["id"] == "stocks.user.watchlist" and screen["group"] == "Stocks"
    assert screen["params"]["sortBy"] == {"type": "enum", "enum": ["Name", "Price"]}
    assert screen["params"]["search"]["type"] == "string" and screen["params"]["date"]["type"] == "date"
    assert m["vocabulary"] == ["Reliance"]
    assert {a["title"] for a in m["actions"]} >= {"Add to watchlist", "Next"}


def test_the_real_matcher_can_use_a_learned_app(store):
    store.ingest("w1", obs(BASE, url="/stocks/user/watchlist", title="Watchlist"))
    store.ingest("w1", obs([el("field", "Status", type="choice", options=["Open", "Closed"])],
                           url="/orders/history", title="Order history"))
    m = store.compile_manifest("groww", "w1")
    got = intents.match("open order history", m, date(2026, 12, 27))
    assert got and got.target["id"] == "orders.history"


def test_an_erp_manifest_teaches_the_store_at_the_highest_rank(store):
    store.add_product("acme", "Acme Books", ["books.acme.com"])
    n = store.ingest_manifest("w1", "acme", {
        "app": {"name": "Acme Books"}, "vocabulary": ["Apex Traders"],
        "screens": [{"id": "purchaseInvoices", "title": "Purchase invoices", "group": "Purchases",
                     "params": {"supplier": "string", "status": {"type": "enum", "enum": ["Open", "Paid"]}}}]})
    assert n == 1
    [s] = store.view("acme", "w1")
    assert s["source"] == "sdk" and s["group_path"] == "Purchases"
    assert store.vocabulary("w1", "acme") == ["Apex Traders"]
    out = store.compile_manifest("acme", "w1")
    assert out["screens"][0]["params"]["status"]["enum"] == ["Open", "Paid"]


def test_a_lower_source_never_overwrites_a_higher_one(store):
    store.add_product("acme", "Acme Books", ["books.acme.com"])
    store.ingest_manifest("w1", "acme", {"screens": [{"id": "sales", "title": "Sales orders", "group": "Sales"}]})
    o = obs([el("button", "Next")], url="/sales", title="Something else"); o["product"] = "acme"
    store.ingest("w1", o)
    [s] = store.view("acme", "w1")
    assert s["title"] == "Sales orders" and s["source"] == "sdk"


def test_going_back_serves_the_version_before_until_asked_for_the_latest(store):
    def labels():
        return json.dumps(store.release("groww", "w1"))
    store.ingest("w1", obs(BASE))
    first = store.release("groww", "w1")
    assert store.go_back("groww", "w1") is False                     # nothing earlier
    store.ingest("w1", obs(BASE + [el("button", "Brand new thing")]))
    assert "Brand new thing" in labels()
    assert store.go_back("groww", "w1") and "Brand new thing" not in labels()
    assert store.release("groww", "w1")["version"] == first["version"]
    store.ingest("w1", obs(BASE + [el("button", "Another one")]))     # newer learning waits
    assert "Another one" not in labels()
    assert store.summary("w1")[0]["went_back"] is True
    store.use_latest("groww", "w1")
    assert "Another one" in labels() and store.summary("w1")[0]["can_go_back"]
    assert "Brand new thing" not in json.dumps(store.release("groww", "w2"))       # theirs alone


def test_what_cannot_be_found_is_noted_once_and_cleared_when_found(store):
    store.ingest("w1", obs(BASE))
    assert store.add_problem("w1", "groww", "Watchlist", "Buy") is True
    assert store.add_problem("w1", "groww", "Watchlist", "Buy") is False
    assert store.add_problem("w1", "groww", "Watchlist", "Sell") is False       # one email a day
    assert [p["label"] for p in store.summary("w1")[0]["problems"]] and len(store.summary("w1")[0]["problems"]) == 2
    store.clear_problem("w1", "groww", "Watchlist", "Buy")
    assert [p["label"] for p in store.summary("w1")[0]["problems"]] == ["Sell"]
    store.forget_workspace("w1")
    with store.db.tx() as db:
        assert db.execute("SELECT count(*) FROM site_alerts").fetchone()[0] == 0


def visit(store, who, elements, **kw):
    """What the extension's upload does."""
    product = store.product_for(who, "www.jobs.example")
    r = store.ingest(who, {**obs(elements, **kw), "product": product, "host": "www.jobs.example"})
    assert r["accepted"], r
    store.promote(product, screen=r["screens"])
    return product


def test_a_website_is_kept_once_and_reaches_everyone_after_two_agree():
    store = ModelStore(clock=Clock())
    one = visit(store, "a", BASE)
    assert store.view(one, "stranger") == []
    assert visit(store, "b", BASE) == one and store.product_for("c", "jobs.example") == one
    assert len(store.view(one, "stranger")[0]["elements"]) == 3
    visit(store, "c", BASE)
    with store.db.tx() as db:                                     # no copies of what everyone has
        assert db.execute("SELECT count(*) FROM elements").fetchone()[0] == 3
    assert store.summary("c")[0]["elements"] == 3 and len(store.view(one, "c")[0]["elements"]) == 3


def test_a_change_to_the_site_replaces_what_is_shared():
    store = ModelStore(clock=Clock())
    product = visit(store, "a", BASE)
    visit(store, "b", BASE)
    new = BASE[:-1] + [el("button", "Brand new thing")]
    for _ in range(3):
        for who in ("a", "b"):
            visit(store, who, new)
    labels = {e["label"] for e in store.view(product, "stranger")[0]["elements"]}
    assert "Brand new thing" in labels and BASE[-1]["label"] not in labels


def test_screens_in_the_menu_are_known_before_they_are_opened():
    store = ModelStore(clock=Clock())
    menu = [{"url": "/jobs/saved", "title": "Saved jobs", "group": "Jobs"}]
    product = visit(store, "a", BASE, menu=menu)
    visit(store, "b", BASE, menu=menu)
    assert "Saved jobs" in [s["title"] for s in store.view(product, "stranger")]


def test_a_site_on_your_own_network_stays_yours():
    store = ModelStore()
    product = store.product_for("a", "erp.acme.internal")
    assert store.product_for_host("erp.acme.internal", "b") is None and store.product_for_host("erp.acme.internal", "a") == product

