"""The panel's own helpers: undo, "that was wrong", what can be said, and earlier commands."""

from test_pages import command, fill, open_page, site, step  # noqa: F401

PANEL = "[data-airhail-widget=panel]"


def press(page, name):
    page.locator(PANEL).get_by_role("button", name=name, exact=True).last.click()


def test_undo_goes_back_and_puts_fields_as_they_were(open_page, site):
    page = open_page("/classic/")
    page.locator(f"{PANEL} .fab").click(button="right")
    page.evaluate("""() => document.body.insertAdjacentHTML("beforeend",
        '<label>Nickname <input id="nick" value="old"></label>')""")
    command(page, site[0], "change the nickname", step(fill("Nickname", "new"), done=True))
    assert page.input_value("#nick") == "new"
    press(page, "Undo")
    press(page, "Yes, do it")
    page.wait_for_function("document.getElementById('nick').value === 'old'")
    assert page.locator(f"{PANEL} .msg.bot").last.inner_text() == "Undone."

    command(page, site[0], "That was wrong button check")
    press(page, "That was wrong")
    assert page.locator(f"{PANEL} .after button:disabled").inner_text() == "Noted, thank you"


def test_an_action_is_undone_only_if_the_app_says_how(open_page, site):
    page = open_page("/classic/")
    page.locator(f"{PANEL} .fab").click(button="right")
    page.evaluate("""() => { window.notes = [];
        pg.action("addNote", { title: "Add a note", handler: () => notes.push("x"), undo: () => notes.pop() });
        pg.action("shred", { title: "Shred a note", handler: () => 1 }); }""")
    run = lambda name: step(lambda s: {"tool": "action", "args": {"name": name}}, done=True)
    page.wait_for_timeout(300)                          # the server hears about them
    command(page, site[0], "please do the note thing", run("addNote"))
    assert page.evaluate("notes.length") == 1
    press(page, "Undo")
    press(page, "Yes, do it")
    page.wait_for_function("notes.length === 0")
    command(page, site[0], "please do the shred thing", run("shred"))
    assert page.locator(f"{PANEL} .after .undo").count() == 0


def test_help_the_first_tip_and_earlier_commands(open_page, site):
    page = open_page("/classic/")
    page.locator(f"{PANEL} .fab").click(button="right")
    assert page.locator(f"{PANEL} .tour").is_visible()
    press(page, "Got it")
    command(page, site[0], "what can I say")
    assert page.locator(f"{PANEL} .list .item").count() > 0 and not site[0].seen
    command(page, site[0], "scroll down")
    box = page.locator(f"{PANEL} .row input")
    box.press("ArrowUp")
    assert box.input_value() == "scroll down"
    box.press("ArrowUp")
    assert box.input_value() == "what can I say"
    press(page, "History")
    assert page.locator(f"{PANEL} .list .item").all_inner_texts() == ["scroll down", "what can I say"]
    page.reload()
    page.wait_for_function("window.pg && pg.state === 'idle'")
    page.locator(f"{PANEL} .fab").click(button="right")
    assert page.locator(f"{PANEL} .tour").count() == 0                    # said once
    assert page.evaluate("pg.history()[0]") == "scroll down"


def test_the_tour_and_what_can_be_said_on_this_screen(open_page, site):
    page = open_page("/classic/")
    page.locator(f"{PANEL} .fab").click(button="right")
    press(page, "Next")
    press(page, "Next")
    assert "3 of 3" in page.locator(f"{PANEL} .tour .q").inner_text()
    page.evaluate("""() => {
        pg.screen("returns", { title: "Returns", open: () => {}, isActive: () => true,
          params: { status: { type: "enum", enum: ["open", "closed"] }, customer: "string" } }); }""")
    press(page, "What can I say?")
    assert page.locator(f"{PANEL} .group").all_inner_texts()[0].lower() == "on this screen"
    items = page.locator(f"{PANEL} .list .item").all_inner_texts()
    assert items[:3] == ["Returns: open", "Returns: closed", "Returns for a customer"]
    assert "Open Returns" not in items


def test_each_person_chooses_speech_and_shortcuts(open_page, site):
    page = open_page("/classic/")
    page.locator(f"{PANEL} .fab").click(button="right")
    press(page, "Settings")
    page.locator(f"{PANEL} .aloud").uncheck()
    page.locator(f"{PANEL} .rate").select_option("1.3")
    page.locator(f"{PANEL} .key-panel").click()
    page.keyboard.press("j")                                        # a plain letter is for typing
    assert "Ctrl or Alt" in page.locator(f"{PANEL} .note").inner_text()
    page.keyboard.press("Alt+j")
    assert page.locator(f"{PANEL} .key-panel").inner_text() == "Alt+J"
    assert "Alt+J to type" in page.locator(f"{PANEL} .hint").inner_text()

    page.reload()                                                   # kept for next time
    page.wait_for_function("window.pg && pg.state === 'idle'")
    panel = page.locator(f"{PANEL} .panel")
    page.keyboard.press("Control+k")
    assert not panel.is_visible()
    page.keyboard.press("Alt+j")
    assert panel.is_visible()
    press(page, "Settings")
    assert not page.locator(f"{PANEL} .aloud").is_checked()
    assert page.locator(f"{PANEL} .rate").input_value() == "1.3"
    press(page, "Reset shortcuts")
    assert page.locator(f"{PANEL} .key-panel").inner_text() == "Ctrl+K"


def test_search_boxes_that_only_look_secret_are_filled(open_page, site):
    page = open_page("/classic/")
    page.evaluate("""() => document.body.insertAdjacentHTML("beforeend",
        '<label>Mobile search <input id="m" autocomplete="new-password"></label>'
        + '<label>Pin Code <input id="p"></label><label>Login PIN <input id="s"></label>'
        + '<label>Key <input id="k" type="password"></label>'
        + '<input id="c" autocomplete="off" placeholder="Search by Mobile, Name, Card Number">'
        + '<label>Card Number <input id="card"></label>')""")
    command(page, site[0], "fill the order in",
            step(fill("Mobile search", "9000000000"), fill("Pin Code", "380001"),
                 fill("Search by Mobile, Name, Card Number", "9000000001"), done=True))
    assert page.input_value("#c") == "9000000001"
    assert (page.input_value("#m"), page.input_value("#p")) == ("9000000000", "380001")
    screen = site[0].seen[-1]
    assert screen.count("secret: the person must type it") == 3
