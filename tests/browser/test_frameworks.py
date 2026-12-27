"""The React, Vue and Angular packages in a real browser. Each sample app is the same small
invoice app wired up with its own package, so one set of checks runs against all three."""

import pytest

from test_pages import ROOT, command, step  # noqa: F401

FRAMEWORKS = ["react", "vue", "angular"]
pytestmark = pytest.mark.skipif(
    not all((ROOT / f"examples/frameworks/{f}/dist/app.js").is_file() for f in FRAMEWORKS)
    or not (ROOT / "sdk/web/dist/airhail.js").is_file(),
    reason="build sdk/web and the three examples/frameworks first")


@pytest.fixture(params=FRAMEWORKS)
def app(request, open_page):
    def open_(path=""):
        return open_page(f"/frameworks/{request.param}/{path}")
    return open_


def said(page):
    return page.evaluate("document.querySelector('[data-airhail-widget]').shadowRoot.textContent")


def ids(page, kind):
    return sorted(x["id"] for x in page.evaluate("pg.manifest()")[kind])


def wait_said(page, text):
    try:
        page.wait_for_function("t => document.querySelector('[data-airhail-widget]').shadowRoot.textContent.includes(t)", arg=text)
    except Exception:
        raise AssertionError(f"expected {text!r}; the panel says {said(page)!r}") from None


def test_starts_once_and_reports_its_state(app):
    page = app()
    assert page.locator("[data-airhail-widget]").count() == 1          # not twice, even in React's StrictMode
    page.wait_for_function("document.querySelector('#voice-state').textContent.trim() === 'idle'")


def test_screens_are_known_from_the_root_on_every_page(app):
    page = app("#/notes")
    assert [s["id"] for s in page.evaluate("pg.manifest()")["screens"] if not s.get("auto")] == ["invoices", "notes"]


def test_a_page_registers_what_it_knows_while_it_shows_and_takes_it_back(app):
    page = app()
    assert ids(page, "queries") == [] and ids(page, "actions") == []
    page.evaluate("location.hash = '#/invoices'")
    page.wait_for_function("document.querySelector('#count')")
    assert ids(page, "queries") == ["totalDue"] and ids(page, "actions") == ["flagInvoice", "payInvoice"]
    page.evaluate("location.hash = '#/notes'")
    page.wait_for_function("!document.querySelector('#count')")
    assert ids(page, "queries") == [] and ids(page, "actions") == []


def test_instant_command_opens_a_filtered_screen(app, site):
    page = app("#/notes")
    command(page, site[0], "open invoices for Apex")
    page.wait_for_function("document.querySelector('#count') && document.querySelector('#count').textContent.startsWith('2 ')")
    assert "customer=Apex" in page.evaluate("decodeURIComponent(location.hash)")
    assert not site[0].seen                                         # no language model needed


def test_a_handler_sees_the_latest_state_not_the_one_it_was_made_with(app, site):
    page = app("#/invoices")
    page.wait_for_selector("#count")
    command(page, site[0], "what is the total due")
    wait_said(page, "Total due on this page is 3950")
    command(page, site[0], "open invoices for Birch")                  # the page re-renders, the question stays
    page.wait_for_function("document.querySelector('#count').textContent.startsWith('1 ')")
    wait_said(page, "Opening Invoices: customer Birch")                # the first command has ended
    command(page, site[0], "what is the total due")
    wait_said(page, "Total due on this page is 450")


def test_a_change_asks_first_and_does_it(app, site):
    page = app("#/invoices")
    page.wait_for_selector("#count")
    question = command(page, site[0], "flag invoice INV-3",
                       step(lambda s: {"tool": "action", "args": {"name": "flagInvoice", "params": {"number": "INV-3"}}}, done=True),
                       answer=True)
    assert "Flag an invoice" in question
    page.wait_for_function("document.body.textContent.includes('unpaid (flagged)')")


def test_a_declined_change_changes_nothing(app, site):
    page = app("#/invoices")
    page.wait_for_selector("#count")
    command(page, site[0], "flag invoice INV-3",
            step(lambda s: {"tool": "action", "args": {"name": "flagInvoice", "params": {"number": "INV-3"}}}, done=True),
            answer=False)
    assert "(flagged)" not in page.evaluate("document.body.textContent")


def test_paying_is_refused_even_if_the_model_tries(app, site):
    page = app("#/invoices")
    page.wait_for_selector("#count")
    command(page, site[0], "pay invoice INV-1",
            step(lambda s: {"tool": "action", "args": {"name": "payInvoice", "params": {"number": "INV-1"}}}, done=True))
    wait_said(page, "yourself on screen")
    assert page.evaluate("window.PAID") is None
