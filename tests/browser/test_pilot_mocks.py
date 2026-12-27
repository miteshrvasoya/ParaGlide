"""The two pilot mocks in a real browser: they load, voice works on them, and nothing that moves
money can be started by voice. The language model is scripted."""

import json
from pathlib import Path

import pytest

from test_pages import command, pytestmark, step  # noqa: F401

SAVED = Path(__file__).resolve().parents[1] / "mocks"


def call(tool, **args):
    return lambda s: {"tool": tool, "args": args}


def said(page):
    return page.evaluate("document.querySelector('[data-airhail-widget]').shadowRoot.textContent")


def test_the_saved_manifests_match_the_pages(open_page):
    """If this fails: python tests/mocks/dump_manifests.py"""
    for name in ("pharmacy", "broker"):
        page = open_page(f"/mocks/{name}/")
        live = page.evaluate("pg.manifest()")
        live.pop("vocabulary", None)
        saved = json.loads((SAVED / f"{name}.manifest.json").read_text(encoding="utf-8"))
        assert json.loads(json.dumps(live, sort_keys=True)) == json.loads(json.dumps(saved, sort_keys=True)), name


def test_pharmacy_instant_command_opens_a_filtered_screen(open_page, site):
    page = open_page("/mocks/pharmacy/")
    command(page, site[0], "open purchase bills from Greenleaf Healthcare")
    page.wait_for_function("location.hash.includes('/purchases/bills')")
    assert "distributor=Greenleaf" in page.evaluate("decodeURIComponent(location.hash)")
    assert page.get_by_role("cell", name="Greenleaf Healthcare").first.is_visible()


def test_pharmacy_question_is_answered_from_the_app(open_page, site):
    page = open_page("/mocks/pharmacy/")
    command(page, site[0], "how much do we owe distributors")
    page.wait_for_function("document.querySelector('[data-airhail-widget]').shadowRoot.textContent.includes('We owe distributors')")


def test_pharmacy_duplicate_bill_asks_first_then_does_it(open_page, site):
    page = open_page("/mocks/pharmacy/")
    before = page.evaluate("PHARMA.sales.length")
    question = command(page, site[0], "duplicate bill SB-1500",
                       step(call("action", name="duplicateBill", params={"number": "SB-1500"}), done=True), answer=True)
    assert "Duplicate a sales bill" in question
    page.wait_for_function("PHARMA.sales.length === arguments[0] + 1".replace("arguments[0]", str(before)))


def test_pharmacy_a_declined_change_changes_nothing(open_page, site):
    page = open_page("/mocks/pharmacy/")
    before = page.evaluate("PHARMA.customers.length")
    command(page, site[0], "add customer Rakesh Jain",
            step(call("action", name="addCustomer", params={"name": "Rakesh Jain"}), done=True), answer=False)
    assert page.evaluate("PHARMA.customers.length") == before


def test_pharmacy_refuses_to_pay(open_page, site):
    page = open_page("/mocks/pharmacy/")
    unpaid = page.evaluate("PHARMA.purchases.find(b => b.status !== 'paid').number")
    page.evaluate("n => { location.hash = '#/bill?number=' + n; }", unpaid)
    page.wait_for_selector("#b-pay")
    pay = "#b-pay"
    ref = page.evaluate("""() => { const c = pg.look(); return c.buttons.find(b => /pay/i.test(b.label)).ref }""")
    command(page, site[0], "pay this bill", step(call("click", ref=ref), done=True))
    page.wait_for_function("document.querySelector('[data-airhail-widget]').shadowRoot.textContent.includes('yourself on screen')")
    assert page.locator(".app-toast").count() == 0              # the button was never pressed
    assert page.locator(pay).count() == 1


def test_broker_reads_answer_aloud_with_no_model(open_page, site):
    page = open_page("/mocks/broker/")
    command(page, site[0], "what is my portfolio worth")
    page.wait_for_function("document.querySelector('[data-airhail-widget]').shadowRoot.textContent.includes('Your holdings are worth')")
    assert not site[0].seen


def test_broker_filters_orders_and_holdings(open_page, site):
    page = open_page("/mocks/broker/")
    command(page, site[0], "show pending orders")
    page.wait_for_function("location.hash.includes('/orders') && location.hash.includes('status=pending')")
    command(page, site[0], "show holdings in profit")
    page.wait_for_function("location.hash.includes('/holdings') && location.hash.includes('result=profit')")


@pytest.mark.parametrize("button,label", [("#s-buy", "Buy"), ("#f-add", "Add money"), ("[data-cancel]", "Cancel order")])
def test_broker_will_not_press_trading_buttons(open_page, site, button, label):
    path = {"#s-buy": "#/stock?symbol=ORIS", "#f-add": "#/funds", "[data-cancel]": "#/orders"}[button]
    page = open_page("/mocks/broker/" + path)
    page.wait_for_selector(button)
    ref = page.evaluate("l => pg.look().buttons.find(b => b.label === l).ref", label)
    command(page, site[0], f"press {label}", step(call("click", ref=ref), done=True))
    page.wait_for_function("document.querySelector('[data-airhail-widget]').shadowRoot.textContent.includes('yourself on screen')")
    assert page.locator(".app-toast").count() == 0
