"""What the extension may send: structure only. Everything that looks like data must be dropped."""
import json

import pytest

from airhail_core import appmodel as am


def obs(elements=None, **kw):
    base = {"v": 1, "product": "groww", "host": "groww.in", "url": "/stocks/user/watchlist?sort=day",
            "title": "Watchlist", "kind": "list", "nav_path": ["Stocks", "Watchlist"],
            "elements": elements or [], "tables": [{"columns": ["Name", "Price"]}]}
    base.update(kw)
    return am.sanitize_observation(base)


def field(label, **kw):
    return {"kind": "field", "label": label, "type": "text", "locators": [], **kw}


@pytest.mark.parametrize("url,pattern", [
    ("/orders/4521", "/orders/{id}"),
    ("/orders/4521/items/9?status=open", "/orders/{id}/items/{id}"),
    ("/u/3f2b9c1e-1111-2222-3333-444455556666/home", "/u/{id}/home"),
    ("/invoices/INV2024x9f3", "/invoices/{id}"),
    ("/app/#/invoices/7", "/app#/invoices/{id}"),
    ("/", "/"),
])
def test_route_patterns_replace_ids(url, pattern):
    assert am.route_pattern(url) == pattern


def test_screen_keys_are_stable_and_named_from_the_route():
    assert am.screen_key("/stocks/user/watchlist") == "stocks.user.watchlist"
    assert am.screen_key("/orders/{id}") == "orders.id"
    assert am.screen_key("/") == "home"


def test_query_names_but_never_values():
    assert am.query_names("/x?status=open&q=john@acme.com") == ["q", "status"]


@pytest.mark.parametrize("text", ["john@acme.com", "Invoice #4521", "₹1,200.50", "2024-03-01", "9876543210",
                                  "a1b2c3d4e5f6a7b8", "+91 98765 43210"])
def test_data_is_recognised(text):
    assert am.data_like(text)


@pytest.mark.parametrize("text", ["Customer name", "Sort by", "Status", "Add to watchlist", "Day change"])
def test_labels_are_not_data(text):
    assert not am.data_like(text)


def test_values_and_rows_never_survive():
    clean, report = obs([field("Customer", value="Mr Patel", checked=True)])
    assert "Patel" not in json.dumps(clean)
    clean2, rep2 = am.sanitize_observation({"v": 1, "product": "x", "url": "/a", "elements": [],
                                            "tables": [{"columns": ["Name"], "rows": [["Mr Patel"]]}]})
    assert "Patel" not in json.dumps(clean2)
    assert any("rows" in w for w, _ in rep2)
    assert any(w == "value" for w, _ in report)


def test_secret_and_private_fields_are_left_out_entirely():
    clean, report = obs([field("Password", type="password"), field("Card number"), field("OTP"),
                         field("Notes", private=True), field("Search", type="search")])
    assert [e["label"] for e in clean["elements"]] == ["Search"]
    assert len(report) >= 4


def test_hidden_type_and_name_attribute_secrets_are_left_out():
    clean, _ = obs([field("Code", locators=[{"by": "attr", "attr": "name", "value": "api_key"}])])
    assert clean["elements"] == []


def test_data_looking_labels_and_titles_are_dropped():
    clean, report = obs([field("john@acme.com"), field("Order #123")], title="Invoice 20240301123")
    assert clean["elements"] == [] and clean["title"] == ""


def test_a_customer_list_is_not_kept_as_choices():
    names = [f"Customer {i}" for i in range(40)]
    clean, _ = obs([field("Customer", type="choice", options=names), field("Status", type="choice", options=["Open", "Closed"])])
    by = {e["label"]: e for e in clean["elements"]}
    assert "options" not in by["Customer"]
    assert by["Status"]["options"] == ["Open", "Closed"]


def test_choices_that_look_like_data_are_not_kept():
    clean, _ = obs([field("Account", type="choice", options=["Mr Shah 9876543210", "Open"])])
    assert "options" not in clean["elements"][0]


def test_generated_ids_are_not_locators():
    loc = [{"by": "attr", "attr": "id", "value": "react-select-3-input"},
           {"by": "attr", "attr": "id", "value": "search"}, {"by": "attr", "attr": "onclick", "value": "x"}]
    clean, _ = obs([field("Find", locators=loc)])
    assert clean["elements"][0]["locators"] == [{"by": "attr", "attr": "id", "value": "search"}]


@pytest.mark.parametrize("label,risk", [
    ("Search", "safe"), ("Apply filter", "safe"), ("Next", "safe"), ("Export", "safe"),
    ("Save", "safe"), ("Delete", "confirm"), ("Submit", "confirm"), ("Do the thing", "safe"), ("Send message", "confirm"),
    ("Connect", "confirm"), ("Change password", "confirm"),
    ("Buy", "blocked"), ("Sell now", "blocked"), ("Place order", "blocked"), ("Pay now", "blocked"),
    ("Withdraw", "blocked"), ("Add money", "blocked"),
])
def test_button_risk(label, risk):
    assert am.risk_of("button", label) == risk


def test_fields_only_look_but_money_fields_are_blocked():
    assert am.risk_of("field", "Customer") == "safe"
    assert am.risk_of("link", "Payments") == "safe"            # a menu entry still opens


def test_signature_ignores_order_but_notices_change():
    a, _ = obs([field("A"), field("B")])
    b, _ = obs([field("B"), field("A")])
    c, _ = obs([field("A"), field("C")])
    assert a["signature"] == b["signature"] != c["signature"]


def test_wrong_version_or_missing_product_is_refused():
    assert am.sanitize_observation({"v": 2})[0] is None
    assert am.sanitize_observation({"v": 1, "url": "/"})[0] is None
    assert am.sanitize_observation("x")[0] is None


def test_limits():
    many = [field(f"Field {chr(97 + i % 26)}{'x' * (i // 26)}") for i in range(500)]
    clean, _ = obs(many)
    assert len(clean["elements"]) <= am.MAX_ELEMENTS


def test_a_persons_page_is_not_named_after_them():
    assert am.route_pattern("/in/asha-verma") == "/in/{who}" and am.route_pattern("/users/settings") == "/users/settings"
    clean, _ = obs([field("Note", type="text")], url="/in/asha-verma", title="Asha Verma", nav_path=["Asha Verma"])
    assert "Asha" not in str(clean) and "asha" not in str(clean)


def test_the_menu_names_screens_but_not_data():
    clean, _ = obs([], menu=[{"url": "/jobs", "title": "Jobs", "group": ""}, {"url": "/orders/4521", "title": "Latest"},
                             {"url": "/mail", "title": "asha@example.com"}])
    assert [m["route"] for m in clean["menu"]] == ["/jobs"]

