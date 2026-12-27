from contextlib import contextmanager

from airhail.browser import pw_keys
from airhail.executor import Executor
from airhail.uitree import Element, UISnapshot


class Guard:
    stopped = False
    paused = False

    @contextmanager
    def acting(self):
        yield


class FakeBrowser:
    def __init__(self):
        self.calls = []
        self.active = True

    def goto(self, url):
        self.calls.append(("goto", url))
        return "OK (opened in the AirHail browser)"

    def execute(self, action, element, shot):
        self.calls.append((action["type"], element.id if element else None))
        return "OK"


def make(confirm=lambda d, r: True):
    b = FakeBrowser()
    return Executor(Guard(), confirm, lambda: True, browser=b), b


def page_ui():
    ui = UISnapshot("AirHail browser: Shop - https://x", ["tab 1: Shop (current)"], [
        Element(1, "EditControl", "Search", (0, 0, 100, 20)),
        Element(2, "CheckBoxControl", "Send me news", (0, 30, 20, 50)),
        Element(3, "EditControl", "Password", (0, 60, 100, 80), is_password=True),
        Element(4, "ButtonControl", "Send message", (0, 90, 100, 110)),
    ])
    ui.source = "browser"
    return ui


def test_page_actions_go_to_the_browser():
    ex, b = make()
    ui = page_ui()
    assert ex({"type": "type", "element": 1, "text": "shoes"}, None, ui) == "OK"
    assert ex({"type": "key", "keys": "ctrl+t"}, None, ui) == "OK"
    assert ex({"type": "tab", "index": 1}, None, ui) == "OK"
    assert b.calls == [("type", 1), ("key", None), ("tab", None)]


def test_open_url_uses_the_airhail_browser():
    ex, b = make()
    assert "AirHail browser" in ex({"type": "open_url", "url": "https://example.com"},
                                    None, UISnapshot())
    assert ex({"type": "open_url", "url": "file:///c:/x"}, None, UISnapshot()).startswith("ERROR")


def test_password_and_risky_rules_still_apply_in_browser():
    asked = []
    ex, b = make(confirm=lambda d, r: asked.append(d) or False)
    ui = page_ui()
    assert ex({"type": "type", "element": 3, "text": "x"}, None, ui).startswith("REFUSED")
    assert ex({"type": "click", "element": 4}, None, ui).startswith("SKIPPED")
    assert ex({"type": "click", "element": 2}, None, ui) == "OK"   # checkbox: no question
    assert asked == ['click "Send message"']


def test_tab_outside_browser_is_an_error():
    ex, _ = make()
    assert ex({"type": "tab", "index": 2}, None, UISnapshot()).startswith("ERROR")


def test_typing_right_after_open_url_goes_to_the_page():
    ex, b = make()
    ex({"type": "type", "text": "hello"}, None, UISnapshot())   # desktop snapshot, browser active
    assert b.calls == [("type", None)]


def test_open_app_leaves_the_browser(monkeypatch):
    import airhail.executor as m
    ex, b = make()
    # stub out the real Start-menu input so nothing happens on screen
    ex.pg = type("PG", (), {"press": lambda *a: None, "FailSafeException": Exception})()
    monkeypatch.setattr(m, "wait_until_stable", lambda *a, **k: True)
    monkeypatch.setattr(m, "wait_for_new_window", lambda *a, **k: True)
    monkeypatch.setattr(m, "foreground_window", lambda: 0)
    ex._type_text = lambda t: None
    ex({"type": "open_app", "name": "notepad"}, None, page_ui())
    assert b.active is False and b.calls == []


def test_pw_keys():
    assert pw_keys("ctrl+shift+t") == "Control+Shift+t"
    assert pw_keys("enter") == "Enter"
    assert pw_keys("alt+f4") == "Alt+F4"
    assert pw_keys("pagedown") == "PageDown"
