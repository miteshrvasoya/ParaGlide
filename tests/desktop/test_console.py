import queue
import threading
import time

from airhail.console import ANSWER, TALK, Console


def bare_console():
    c = object.__new__(Console)   # no stdin reader or hotkey thread
    c._q = queue.Queue()
    return c


def test_button_answer_arrives_through_feed():
    c = bare_console()
    threading.Timer(0.1, c.feed, args=["y"]).start()
    assert c.ask("", timeout=2) == ANSWER + "y"


def test_typed_answer_still_works_and_talk_is_ignored():
    c = bare_console()
    c._q.put(TALK)
    c._q.put("n")
    assert c.ask("") == "n"


def test_timeout_and_cancel_return_none():
    c = bare_console()
    t = time.monotonic()
    assert c.ask("", timeout=0.3) is None
    assert 0.25 < time.monotonic() - t < 1.0
    assert c.ask("", cancel=lambda: True) is None


def test_late_button_click_is_not_taken_as_a_command():
    c = bare_console()
    c.feed("y")              # arrives after the question timed out
    c._q.put("open notepad")
    assert c.next() == "open notepad"
