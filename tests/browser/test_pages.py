"""The SDK in a real browser, on three kinds of app: a registered one (Acme Books), a React
single-page app and a classic app with full page loads. The language model is scripted, so
these check reading and operating pages, not the model.

Needs Playwright and an installed Edge or Chrome; skipped otherwise.
"""

import json
import re
import socket
import threading
import time

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

import uvicorn  # noqa: E402

from airhail_server.app import ROOT, create_app  # noqa: E402
from airhail_server.config import Settings  # noqa: E402

pytestmark = pytest.mark.skipif(not (ROOT / "sdk/web/dist/airhail.js").is_file()
                                or not (ROOT / "examples/react-app/dist/app.js").is_file(),
                                reason="build sdk/web and examples/react-app first")


class Script:
    """Plays the model: each step gets the screen it was shown and returns calls."""

    def __init__(self):
        self.steps, self.seen = [], []

    def chat(self, messages):
        screen = messages[-1]["content"]
        self.seen.append(screen)
        calls, done = self.steps.pop(0)(screen)
        return json.dumps({"say": "ok", "calls": calls, "done": done})


def ref(screen: str, label: str, row: str = "") -> str:
    """The ref of a control, found the way a model would: by reading."""
    if row:
        line = next(x for x in screen.splitlines() if row in x and "[" in x)
        return re.search(rf"\b([bf]\d+) {re.escape(label)}", line)[1]
    return re.search(rf'- ([bf]\d+)[^"\n]*"{re.escape(label)}"', screen)[1]


def fill(label, value, **kw):
    return lambda s: {"tool": "fill", "args": {"ref": ref(s, label), "value": value, **kw}}


def click(label, row=""):
    return lambda s: {"tool": "click", "args": {"ref": ref(s, label, row)}}


def go(screen):
    return lambda s: {"tool": "navigate", "args": {"screen": screen}}


def step(*calls, done=False):
    return lambda s: ([c(s) for c in calls], done)


@pytest.fixture(scope="module")
def site():
    model = Script()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(Settings(stt=False, commands_per_minute=1000), llm=model, log=lambda m: None)
    model.app = app
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    with sync_api.sync_playwright() as p:
        browser = None
        for channel in ("msedge", "chrome"):
            try:
                browser = p.chromium.launch(channel=channel, headless=True)
                break
            except sync_api.Error:
                continue
        if browser is None:
            pytest.skip("no Edge or Chrome here")
        yield model, browser, f"http://127.0.0.1:{port}"
        browser.close()
    server.should_exit = True


@pytest.fixture
def open_page(site):
    model, browser, url = site
    model.steps.clear()
    model.seen.clear()
    context = browser.new_context()
    # A page set up by the script tag alone has no `pg` of its own.
    context.add_init_script("""let own; Object.defineProperty(window, "pg", { configurable: true,
      get: () => own || (window.AirHail && window.AirHail.instance), set: (v) => { own = v; } });""")
    page = context.new_page()
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def open_(path):
        page.goto(url + path)
        page.wait_for_function("window.pg && pg.state === 'idle'")
        return page
    yield open_
    context.close()
    assert not errors


def command(page, model, text, *steps, answer=None):
    """Give a command and wait for its end, over page loads. Returns the last reply."""
    model.steps[:] = steps
    before = page.locator("[data-airhail-widget]").count()
    assert before
    # Wait for the command's own end (pg.run resolves then). Polling for "idle" alone can see the
    # state before the command has started. A page load wipes the flag: then idle is the signal.
    page.evaluate("t => { window.__ended = false; pg.run(t).then(() => { window.__ended = true; }); }", text)
    if answer is not None:
        yes_or_no = page.get_by_role("button", name="Yes" if answer else "No", exact=False).first
        yes_or_no.wait_for()
        question = page.evaluate("document.querySelector('[data-airhail-widget]').shadowRoot.textContent")
        yes_or_no.click()
    else:
        question = ""
    until = time.time() + 12
    while time.time() < until:
        try:
            if not model.steps and page.evaluate(
                    "window.__ended === true || (window.__ended === undefined && window.pg && pg.state === 'idle')"):
                break
        except sync_api.Error:
            pass                                 # between two pages
        page.wait_for_timeout(50)
    assert not model.steps, f"stopped early: {model.seen[-1]}"
    return question


def look(page):
    return page.evaluate("pg.look()")


# -- classic app: full page loads --------------------------------------------------

def test_classic_reading(open_page):
    page = open_page("/classic/")
    home = look(page)
    text = json.dumps(home)
    assert "margin 38" not in text                              # hidden on the page
    assert "24 bookings" in home["text"]
    assert any(f["label"] == "Write a note" for f in home["fields"])      # inside a frame
    page.goto(page.url + "bookings")
    page.wait_for_function("window.pg && pg.state === 'idle'")
    c = look(page)
    assert [f["label"] for f in c["fields"]] == ["Customer", "Status", "Due by"]   # layout table
    assert len(c["tables"]) == 1
    t = c["tables"][0]
    assert t["columns"][:3] == ["No.", "Customer", "Tool"] and t["total"] == 24
    assert t["rows"][0][:2] == ["501", "Asha Verma"]
    delete = [b for b in c["buttons"] if b["label"] == "Delete"]
    assert len(delete) == 24 and "501" in delete[0]["row"] and delete[0]["changes"]
    assert not next(b for b in c["buttons"] if b["label"] == "Filter").get("changes")


def test_classic_private_columns_and_card_fields(open_page):
    page = open_page("/classic/customers")
    assert all(r[2] == "(private)" for r in look(page)["tables"][0]["rows"])
    assert "4007" not in json.dumps(look(page))
    page = open_page("/classic/bookings/new")
    fields = {f["label"]: f for f in look(page)["fields"]}
    assert fields["Card number"]["type"] == "password"
    assert fields["Pay by"]["options"] == ["Cash", "Card"] and fields["Pay by"]["value"] == "Cash"


def test_classic_one_command_across_page_loads(open_page, site):
    page = open_page("/classic/")
    command(page, site[0], "which bookings of Asha are back",
            step(go("bookings")),
            step(fill("Customer", "asha"), fill("Status", "returned"), click("Filter")),
            step(done=True))
    assert "customer=asha&status=Returned" in page.url
    assert "Asha Verma" in site[0].seen[-1] and "Ben Carter" not in site[0].seen[-1].split("Table")[1]
    assert page.evaluate("pg.state") == "idle"


def test_classic_delete_asks_and_names_the_row(open_page, site):
    page = open_page("/classic/bookings")
    question = command(page, site[0], "delete booking 503", step(click("Delete", "503 |"), done=True),
                       answer=False)
    assert "503" in question
    assert page.locator("td", has_text="503").count() == 1
    command(page, site[0], "delete booking 503", step(click("Delete", "503 |")), step(done=True),
            answer=True)
    assert "Booking 503 deleted" in site[0].seen[-1]
    assert page.locator(".data td", has_text="503").count() == 0


def test_classic_create(open_page, site):
    page = open_page("/classic/bookings/new")
    command(page, site[0], "book a ladder for Dev until new year",
            step(fill("Customer", "dev"), fill("Tool", "Ladder"), fill("Return on", "2027-01-01"),
                 fill("Pay by", "card"), click("Save booking")),
            step(done=True))                                     # saving isn't asked about
    assert "saved" in site[0].seen[-1]
    row = page.locator(".data tr").nth(1).inner_text()
    assert "Dev Malik" in row and "Ladder" in row and "2027-01-01" in row


def test_a_command_of_my_own_runs_its_steps_across_page_loads(open_page, site):
    model = site[0]
    saved = model.app.state.routines
    ident = saved.save("pk_local_dev", "chase {name}", ["show me where {name} has bookings", "now open the customers for {name}"])
    try:
        page = open_page("/classic/")
        command(page, model, "chase Asha",
                step(go("bookings")), step(done=True),
                step(go("customers")), step(done=True))
        assert page.url.endswith("/classic/customers")
        page.evaluate("pg.showHelp()")
        assert "chase {name}" in page.evaluate("document.querySelector('[data-airhail-widget]').shadowRoot.textContent")
    finally:
        saved.delete("pk_local_dev", ident)


# -- React app: client-side routing and home-made controls -------------------------

def test_react_reading(open_page, site):
    page = open_page("/react/")
    command(page, site[0], "go look at everything to do", step(go("tasks")), step(done=True))
    c = look(page)
    assert page.url.endswith("/react/tasks")
    t = c["tables"][0]
    assert t["title"] == "Task list" and t["columns"][1] == "Title" and t["total"] == 18
    assert "Loading" not in site[0].seen[-1] and "T-101" in site[0].seen[-1]     # waited for the data
    kinds = {f["label"]: f["type"] for f in c["fields"]}
    assert kinds == {"Find a task": "search", "Status": "choice"}
    assert sum(b.get("kind") == "row" for b in c["buttons"]) == 18


def test_react_filter_with_a_home_made_dropdown(open_page, site):
    page = open_page("/react/tasks")
    page.wait_for_selector("[role=table]")
    command(page, site[0], "only blocked ones", step(fill("Status", "blocked")), step(done=True))
    assert {r[3] for r in look(page)["tables"][0]["rows"]} == {"Blocked"}
    command(page, site[0], "the wrong one", step(fill("Status", "Sleeping")), step(done=True))
    assert "there are: Any, To do, In progress, Blocked, Done" in site[0].seen[-1]
    assert page.locator("[role=listbox]:visible").count() == 0                   # closed again


def test_react_dialog_with_late_suggestions(open_page, site):
    page = open_page("/react/tasks")
    page.wait_for_selector("[role=table]")
    command(page, site[0], "make a new urgent thing for priya", step(click("New task")),
            step(done=True), answer=None)
    c = look(page)
    assert c["dialog"] == "New task" and "tables" not in c                       # the rest is covered
    assert {b["label"] for b in c["buttons"]} == {"Save task", "Cancel"}
    command(page, site[0], "fill it in",
            step(fill("Title", "Fix icons"), fill("Owner", "priya"), fill("Status", "In progress"),
                 fill("Urgent", "on"), click("Save task")),
            step(done=True))
    assert look(page)["tables"][0]["rows"][0][:4] == ["T-119", "Fix icons", "Priya Nair", "In progress"]


def test_react_row_press_and_icon_button(open_page, site):
    page = open_page("/react/tasks")
    page.wait_for_selector("[role=table]")
    command(page, site[0], "open the third", step(click("open row", "T-103 |")), step(done=True))
    assert "Opened T-103" in look(page)["text"]
    q = command(page, site[0], "remove T-104", step(click("Delete", "T-104 |")), step(done=True), answer=True)
    assert "T-104" in q and "T-104" not in json.dumps(look(page))


def test_react_settings(open_page, site):
    page = open_page("/react/settings")
    c = look(page)
    text = json.dumps(c)
    assert "hunter2" not in text and "Hidden Lane" not in text
    assert next(b for b in c["buttons"] if b["label"] == "Profile")["state"] == "selected"
    command(page, site[0], "daily mails please", step(click("Notifications")),
            step(fill("Email me every day", "on")), step(done=True))
    assert page.get_by_role("switch").get_attribute("aria-checked") == "true"
    command(page, site[0], "the mood is great", step(click("Team")), step(click("Great")), step(done=True))
    assert "Mood is Great" in look(page)["text"]                                 # shadow root


def test_a_rich_text_box_takes_what_is_dictated(open_page, site):
    """A box that is no input at all, as post and message editors are."""
    page = open_page("/classic/bookings")
    page.evaluate("""() => { const d = document.createElement('div'); d.contentEditable = 'true';
        d.setAttribute('role', 'textbox'); d.setAttribute('aria-label', 'What do you want to talk about?');
        d.style.minHeight = '40px'; document.body.prepend(d);
        d.addEventListener('input', () => window.heard = d.innerText); }""")
    command(page, site[0], "write hello team, we shipped it today",
            step(fill("What do you want to talk about?", "Hello team, we shipped it today.")), step(done=True))
    assert page.evaluate("window.heard") == "Hello team, we shipped it today."


def test_searching_a_suggestion_box_searches_the_words_said(open_page, site):
    page = open_page("/classic/bookings")
    page.evaluate("""() => { document.body.insertAdjacentHTML('afterbegin',
            '<input role="combobox" aria-label="Search people"><ul role="listbox"><li role="option">python developer jobs</li></ul>');
        const i = document.querySelector('[aria-label="Search people"]');
        i.addEventListener('keydown', (e) => { if (e.key === 'Enter') window.searched = i.value; }); }""")
    command(page, site[0], "search for python developer",
            step(fill("Search people", "python developer", enter=True)), step(done=True))
    assert page.evaluate("window.searched") == "python developer"


# -- Acme Books: registered screens still win --------------------------------------

def test_acme_still_instant(open_page, site):
    page = open_page("/demo/")
    command(page, site[0], "open unpaid sales invoices last month")
    assert "status=unpaid" in page.url and not site[0].seen
    assert look(page)["tables"][0]["rows"]


# -- refs and secrets --------------------------------------------------------------

def test_old_refs_never_mean_something_else(open_page):
    page = open_page("/classic/bookings")
    old = {b["ref"] for b in look(page)["buttons"]}
    page.click("text=New booking")
    page.wait_for_function("window.pg && pg.state === 'idle'")
    assert not old & {x["ref"] for x in look(page)["buttons"] + look(page)["fields"]}


def test_a_secret_is_never_typed(open_page):
    page = open_page("/react/settings")
    r = next(f["ref"] for f in look(page)["fields"] if f["type"] == "password")
    out = page.evaluate("r => pg.execute({tool: 'fill', args: {ref: r, value: 'x'}})", r)
    assert not out["ok"] and page.locator("input[type=password]").input_value() == "hunter2"


def test_reading_a_big_page_is_quick(open_page):
    page = open_page("/classic/bookings")
    ms = page.evaluate("""() => {
      const t = document.querySelector('.data tbody'), rows = [...t.rows].slice(1);
      for (let i = 0; i < 60; i++) rows.forEach((r) => t.append(r.cloneNode(true)));
      const a = performance.now(); const c = pg.look(); return [performance.now() - a, c.tables[0].total]; }""")
    print("big page:", ms)
    assert ms[1] > 1300 and ms[0] < 1500


def test_stopping_while_the_microphone_opens_turns_it_off(open_page):
    page = open_page("/demo/")
    page.evaluate("""() => {
      window.opened = [];
      navigator.mediaDevices.getUserMedia = async () => {
        const s = new AudioContext().createMediaStreamDestination().stream;
        opened.push(...s.getTracks());
        await new Promise((r) => setTimeout(r, 300));       // the browser takes its time
        return s;
      };
      pg.toggleListening(); pg.toggleListening();
    }""")
    page.wait_for_function("opened.length > 0")
    page.evaluate("pg.cancel()")
    page.wait_for_timeout(900)
    assert page.evaluate("opened.map((t) => t.readyState)") == ["ended"]      # opened once, now off
    assert "blocked" not in page.locator("[data-airhail-widget]").first.inner_text()
