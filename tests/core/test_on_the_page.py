import pytest

from airhail_core import intents, protocol


@pytest.mark.parametrize("said, tool, args", [
    ("scroll down", "scroll", {"to": "down"}),
    ("Please scroll up a little.", "scroll", {"to": "up", "amount": "little"}),
    ("page down", "scroll", {"to": "down"}),
    ("scroll down in the table", "scroll", {"to": "down", "target": "table"}),
    ("scroll the page right", "scroll", {"to": "right"}),
    ("go to the bottom", "scroll", {"to": "bottom"}),
    ("scroll back to the top", "scroll", {"to": "top"}),
    ("scroll to payment details", "scroll", {"target": "payment details"}),
    ("close the popup", "close", {}),
    ("can you close this pop-up please", "close", {}),
    ("dismiss", "close", {}),
])
def test_scrolling_and_closing_are_understood_at_once(said, tool, args):
    found = intents.match(said, protocol.normalize_manifest({}))
    assert found and found.calls == [{"tool": tool, "args": args}]


@pytest.mark.parametrize("said", [
    "close the account", "cancel the order", "cancel it", "go down to the warehouse report",
    "top 10 customers", "close invoice 45", "scroll down and delete the row",
])
def test_anything_else_is_not_taken_for_it(said):
    found = intents.match(said, protocol.normalize_manifest({}))
    assert not found or found.kind != "page"


def test_the_model_can_only_scroll_in_known_ways():
    assert protocol.validate_call({}, {}, "scroll", {"to": "down"}) is None
    assert protocol.validate_call({}, {}, "scroll", {"to": "sideways"})
    assert protocol.validate_call({}, {}, "scroll", {})
    assert protocol.validate_call({}, {}, "close", {}) is None


@pytest.mark.parametrize("said", ["find Asha Verma's bookings", "search Asha Verma's bookings",
                                  "check Asha Verma's bookings", "Asha Verma's bookings"])
def test_the_asking_word_is_not_part_of_the_name(said):
    shop = protocol.normalize_manifest({"screens": [{"id": "bookings", "title": "Bookings",
                                                     "params": {"customer": {"type": "string"}}}]})
    found = intents.match(said, shop)
    assert found and found.calls[0]["args"]["params"] == {"customer": "Asha Verma"}


def test_the_model_is_told_the_dates_of_a_period():
    from datetime import date

    from airhail_core.planner import _period_note
    assert "2026-07-01 to 2026-09-30" in _period_note("make the purchases report for last quarter", date(2026, 12, 26))
    assert _period_note("open the tools", date(2026, 12, 26)) == ""
