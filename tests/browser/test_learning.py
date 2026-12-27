"""Filters learned from the page itself, then used with no language model."""

import json

import pytest
from test_pages import command, fill, go, look, step

IDLE = "window.pg && pg.state === 'idle'"


def visit(page, path):
    """Look at a screen once, as a person would, until its filters are remembered."""
    page.goto(page.url.split("/", 3)[0] + "//" + page.url.split("/")[2] + path)
    page.wait_for_function(IDLE)
    page.wait_for_function("pg.learned().some(s => location.pathname.startsWith(s.path))")
    page.wait_for_timeout(200)


def instant(page, model, text):
    model.seen.clear()
    command(page, model, text)
    page.wait_for_timeout(300)
    assert not model.seen, f"asked the model: {text}"


def rows(page):
    return (look(page).get("tables") or [{"rows": []}])[0]["rows"]


def test_classic_learns_from_one_visit(open_page, site):
    page = open_page("/classic/")
    visit(page, "/classic/bookings")
    f = {x["param"]: x for x in page.evaluate("pg.learned()")[0]["filters"]}
    assert f["status"]["enum"] == ["Reserved", "Out", "Returned", "Late"]
    assert f["customer"]["type"] == "string" and f["due"]["match"] == "model"      # "due by" isn't a day
    page.goto(page.url.replace("/bookings", "/"))
    page.wait_for_function(IDLE)
    instant(page, site[0], "show Asha's returned bookings")                        # from another page
    assert "customer=Asha&status=Returned" in page.url
    assert rows(page) and all(r[1] == "Asha Verma" and r[4] == "Returned" for r in rows(page))
    instant(page, site[0], "late bookings")                                        # Asha is gone again
    assert "customer=&status=Late" in page.url
    instant(page, site[0], "open bookings")
    assert page.url.endswith("/bookings")


def test_react_dropdown_is_instant_once_its_choices_were_seen(open_page, site):
    page = open_page("/react/tasks")
    page.wait_for_selector("[role=table]")
    command(page, site[0], "only blocked tasks", step(go("tasks")), step(fill("Status", "Blocked")), step(done=True))
    page.wait_for_function("pg.learned()[0].filters.some(f => f.enum?.includes('In progress'))")
    page.wait_for_timeout(200)
    for text, status in (("tasks in progress", "In progress"), ("only blocked tasks", "Blocked"),
                         ("show me the done tasks", "Done")):
        instant(page, site[0], text)
        assert {r[3] for r in rows(page)} == {status}, text
    instant(page, site[0], "show all tasks")                                       # the filter is taken off
    assert len({r[3] for r in rows(page)}) == 4
    instant(page, site[0], "search tasks for billing")
    assert rows(page) and all("Billing" in r[1] for r in rows(page))


def test_a_person_opening_the_dropdown_teaches_it_too(open_page):
    page = open_page("/react/tasks")
    page.wait_for_selector("[role=table]")
    page.get_by_role("combobox").click()
    page.wait_for_function("pg.learned()[0]?.filters.some(f => f.enum?.includes('Blocked'))")


def test_names_do_not_go_into_a_search_box(open_page, site):
    page = open_page("/react/")
    visit(page, "/react/tasks")
    command(page, site[0], "tasks for Priya", step(done=True))
    assert site[0].seen                                                            # the model decides


def test_checked_filters_work_without_a_visit(open_page, site):
    page = open_page("/classic/")
    visit(page, "/classic/bookings")
    checked = page.evaluate("JSON.stringify(pg.learned())")
    page.evaluate("localStorage.clear()")
    page.add_init_script("""{ let real; Object.defineProperty(window, 'AirHail', { configurable: true,
      get: () => real, set: (v) => { real = { ...v, init: (o) => v.init({ ...o, learn: false, filters: %s }) }; } }); }""" % checked)
    page.goto(page.url.replace("/bookings", "/"))
    page.wait_for_function(IDLE)
    instant(page, site[0], "late bookings")
    assert {r[4] for r in rows(page)} == {"Late"}
    assert page.evaluate("localStorage.length") == 0


def test_a_changed_page_falls_back_to_the_model(open_page, site):
    page = open_page("/classic/")
    visit(page, "/classic/bookings")
    page.evaluate("""() => { const k = Object.keys(localStorage).find(k => k.endsWith('learned'));
      localStorage.setItem(k, localStorage[k].replace('"param":"status","label":"Status"', '"param":"state","label":"State"')); }""")
    page.goto(page.url.replace("/bookings", "/"))
    page.wait_for_function(IDLE)
    command(page, site[0], "late bookings", step(done=True))
    assert site[0].seen


def test_choices_from_a_damaged_store_are_harmless(open_page):
    page = open_page("/classic/")
    page.evaluate("localStorage.setItem(pg.slot('learned'), '{\"a\": [')")
    assert page.evaluate("pg.learned()") == []
    page.reload()
    page.wait_for_function(IDLE)


TABLE = "<table><tr><th>Name</th><th>State</th></tr><tr><td>Ann</td><td>Open</td></tr></table>"
SELECT = "<label>State <select><option>All<option>Open<option>Closed</select></label>"


@pytest.mark.parametrize("name, html, labels", [
    ("above its table", SELECT + TABLE, ["State"]),
    ("search form", f'<form role="search"><label>Name <input></label><button>Go</button></form>{TABLE}', ["Name"]),
    ("no table", SELECT, []),
    ("below the table", TABLE + SELECT, []),
    ("saves something", f"<form>{SELECT}<button>Save</button></form>{TABLE}", []),
    ("posts", f'<form method="post">{SELECT}<button>Filter</button></form>{TABLE}', []),
    ("adds a row", f"<div><label>Name <input></label><button>Add</button></div>{TABLE}", []),
    ("leave form", f"<form><label>State <select><option>Open</select></label><button>Apply</button></form>{TABLE}", []),
    ("bulk action", f"<label>Actions <select><option>Open<option>Closed</select></label>{TABLE}", []),
    ("dangerous choice", f"<label>State <select><option>All<option>Open<option>Delete selected</select></label>{TABLE}", []),
    ("page title being edited", f'<label>Name <input value="My list"></label>{TABLE}', []),
    ("setting", f"<label><input type=checkbox> Email me about these</label>{TABLE}", []),
    ("switch", f'<button role=switch aria-checked=false aria-label="Only open">x</button>{TABLE}', []),
    ("secret", f'<form role="search"><label>PIN <input></label><button>Find</button></form>{TABLE}', []),
    ("private", f"<div data-pg-private>{SELECT}</div>{TABLE}", []),
    ("a note", f'<form method="get"><label>Write a note <input></label><button>Show</button></form>{TABLE}', []),
    ("in the header", f"<header>{SELECT}</header>{TABLE}", []),
])
def test_only_real_filters_are_learned(open_page, name, html, labels):
    page = open_page("/classic/tools")
    page.evaluate("html => { document.getElementById('body').innerHTML = html; }", html)
    page.evaluate("pg.learnHere()")
    got = [f["label"] for s in page.evaluate("pg.learned()") for f in s["filters"]]
    assert got == labels, json.dumps(look(page))


def test_fields_in_frames_are_not_the_screens_filters(open_page):
    page = open_page("/classic/")
    page.frame_locator("iframe").locator("input").evaluate("e => { e.placeholder = 'Find a word'; }")
    assert any(f["label"] == "Find a word" for f in look(page)["fields"])
    page.evaluate("pg.learnHere()")
    assert page.evaluate("pg.learned()") == []


def test_from_and_to_become_a_period(open_page, site):
    page = open_page("/classic/")
    page.evaluate("""() => { document.getElementById('body').innerHTML = `<form method="get"><label>Date from <input type=date name=a></label>
      <label>Date to <input type=date name=b></label><button>Filter</button></form>`; }""")
    page.evaluate("pg.found.find(f => f.title === 'Home').href = location.pathname; pg.learnHere()")
    assert [(f["param"], f["type"]) for f in page.evaluate("pg.learned()[0].filters")] == [("from", "date"), ("to", "date")]
