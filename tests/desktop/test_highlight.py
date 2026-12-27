"""Target highlight: shown before the action, gone before it happens, Esc Esc works."""

from airhail.executor import Executor
from airhail.safety import Guard
from airhail.uitree import Element, UISnapshot


class FakeHighlighter:
    def __init__(self, log):
        self.log = log

    def highlight(self, rect, label=""):
        self.log.append(("show", rect, label))
        return True

    def unhighlight(self):
        self.log.append(("hide",))


class FakeBrowser:
    def __init__(self, log):
        self.log, self.active = log, True

    def highlight(self, action, element, shot):
        self.log.append(("page-show", element.id if element else None))
        return "frame"

    def unhighlight(self, frame):
        self.log.append(("page-hide", frame))

    def execute(self, action, element, shot):
        self.log.append(("execute", action["type"]))
        return "OK"


def desktop_ui():
    return UISnapshot("Notepad", [], [Element(1, "ButtonControl", "Save", (100, 200, 180, 230)),
                                      Element(2, "EditControl", "Text", (10, 10, 400, 300))])


def test_dry_run_shows_target_then_hides_it():
    log = []
    ex = Executor(Guard(), lambda d, r: True, lambda: True, dry_run=True,
                  highlighter=FakeHighlighter(log), highlight_ms=10)
    assert ex({"type": "click", "element": 1}, None, desktop_ui()).startswith("OK")
    assert log == [("show", (100, 200, 180, 230), 'click "Save"'), ("hide",)]


def test_no_highlight_for_keys_or_when_off():
    log = []
    hl = FakeHighlighter(log)
    ex = Executor(Guard(), lambda d, r: True, lambda: True, dry_run=True, highlighter=hl,
                  highlight_ms=10)
    ex({"type": "key", "keys": "ctrl+s"}, None, desktop_ui())
    ex({"type": "type", "text": "hi"}, None, desktop_ui())      # focused field: no target
    ex.highlight_ms = 0
    ex({"type": "click", "element": 1}, None, desktop_ui())
    assert log == []


def test_esc_esc_during_highlight_stops_before_acting():
    log = []
    guard = Guard()

    class StopWhileShown(FakeHighlighter):
        def highlight(self, rect, label=""):
            super().highlight(rect, label)
            guard.stop_event.set()        # user presses Esc Esc while the frame shows
            return True

    ex = Executor(guard, lambda d, r: True, lambda: True, dry_run=True,
                  highlighter=StopWhileShown(log), highlight_ms=200)
    assert ex({"type": "click", "element": 1}, None, desktop_ui()).startswith("STOPPED")
    assert log[-1] == ("hide",)           # frame removed even when stopping


def test_browser_target_outlined_in_page_and_removed_before_click():
    log = []
    browser = FakeBrowser(log)
    ui = UISnapshot("AirHail browser: Shop", [], [
        Element(7, "ButtonControl", "Add to cart", (5, 5, 50, 20))], source="browser")
    ex = Executor(Guard(), lambda d, r: True, lambda: True, browser=browser,
                  highlighter=FakeHighlighter(log), highlight_ms=10)
    ex.pg = None
    assert ex({"type": "click", "element": 7}, None, ui) == "OK"
    assert log == [("page-show", 7), ("page-hide", "frame"), ("execute", "click")]
