"""Scrolling by voice, and pop-ups: the panel stays usable and they can be closed."""

import pytest

from test_pages import command, open_page, site  # noqa: F401

# Longer than the window, with a part that scrolls by itself.
TALL = """() => {
  const main = document.querySelector("main") || document.body;
  main.insertAdjacentHTML("beforeend", '<div style="height:3000px"></div><h2>Payment details</h2>'
    + '<div style="height:2000px"></div>');
}"""
# What popup libraries do: everything beside the popup is switched off and focus is pulled back in.
TRAP = """() => {
  const d = document.createElement("div");
  d.id = "offer";
  d.setAttribute("role", "dialog"); d.setAttribute("aria-modal", "true"); d.setAttribute("aria-label", "Offer");
  d.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.4);z-index:2147483647";
  d.innerHTML = '<div style="background:#fff;width:300px"><button>Subscribe</button><button aria-label="Close">×</button></div>';
  document.body.append(d);
  for (const c of document.body.children) if (c !== d) c.inert = true;
  const trap = (e) => { if (!d.contains(e.target)) d.querySelector("button").focus(); };
  document.addEventListener("focusin", trap, true);
  window.outside = 0;
  document.addEventListener("click", (e) => { if (!d.contains(e.target)) window.outside++; });
  d.querySelector("[aria-label=Close]").onclick = () => {
    document.removeEventListener("focusin", trap, true);
    for (const c of document.body.children) c.inert = false;
    d.remove();
  };
}"""
NATIVE = """() => {
  const d = document.createElement("dialog");
  d.id = "offer";
  d.innerHTML = '<h2>Offer</h2><p>Nothing to press here.</p>';
  d.addEventListener("close", () => d.remove());
  document.body.append(d); d.showModal();
}"""
# A popup made of plain boxes, with nothing that says it is one.
PLAIN = """() => {
  document.body.insertAdjacentHTML("beforeend", '<div id="offer" style="position:fixed;inset:0;'
    + 'background:rgba(0,0,0,.5);z-index:2147483647"><div style="background:#fff;width:300px">'
    + '<button onclick="window.subscribed=1">Subscribe</button>'
    + '<button onclick="this.closest(\\'#offer\\').remove()">No thanks</button></div></div>');
}"""
PANEL = "[data-airhail-widget=panel]"


def said(page, model, text):
    command(page, model, text)
    return page.locator(f"{PANEL} .msg.bot").last.inner_text()


def y(page):
    return page.evaluate("Math.round(scrollY)")


def test_scrolling_by_voice_needs_no_model(open_page, site):
    model = site[0]
    page = open_page("/classic/")
    page.evaluate(TALL)
    assert "Scrolling down." in said(page, model, "scroll down")
    down = y(page)
    assert down > 200
    command(page, model, "scroll down a little")
    assert down < y(page) < down * 2
    command(page, model, "go to the bottom of the page")
    bottom = y(page)
    command(page, model, "scroll to the top")
    assert y(page) == 0 and bottom > 4000
    assert "already at the top" in said(page, model, "scroll up")
    command(page, model, "scroll to payment details")
    assert abs(page.evaluate("Math.round([...document.querySelectorAll('h2')].at(-1).getBoundingClientRect().top)")) < 5
    assert not model.seen


def test_a_part_that_scrolls_by_itself(open_page, site):
    page = open_page("/classic/")
    page.evaluate("""() => { document.body.style.cssText = "overflow:hidden;height:100vh";
      document.body.insertAdjacentHTML("afterbegin", '<div id="box" style="height:300px;overflow:auto">'
        + '<div style="height:2000px">rows</div></div>'); }""")
    command(page, site[0], "scroll down")
    assert page.evaluate("document.getElementById('box').scrollTop") > 100


@pytest.mark.parametrize("popup", [TRAP, NATIVE, PLAIN], ids=["focus-trap", "native", "plain-boxes"])
def test_the_panel_works_over_a_popup_and_closes_it(open_page, site, popup):
    page = open_page("/classic/")
    page.locator(f"{PANEL} .fab").click(button="right")
    page.evaluate(popup)
    box = page.locator(f"{PANEL} .row input")
    box.click()                                   # it was greyed out before
    box.type("close the popup")
    box.press("Enter")
    page.wait_for_function("!document.getElementById('offer')")
    page.wait_for_function("document.querySelector('[data-airhail-widget=panel]')?.parentElement === document.body")
    box.click()                                   # and still works afterwards
    if popup == TRAP:
        assert page.evaluate("window.outside") == 0     # the page never heard the panel's clicks
    assert not page.evaluate("window.subscribed")
    assert not site[0].seen
