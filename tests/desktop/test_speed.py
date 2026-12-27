import pytest
from PIL import Image

from airhail import fastpath
from airhail_core import timing
from airhail.agent import Agent
from airhail.screen import Monitor, Screenshot
from airhail.uitree import Element, UISnapshot


# -- fast path ------------------------------------------------------------------
@pytest.mark.parametrize("cmd, expected", [
    ("open notepad", [{"type": "open_app", "name": "notepad"}]),
    ("Please open Notepad and type hello world.",
     [{"type": "open_app", "name": "notepad"}, {"type": "type", "text": "hello world"}]),
    ("type milk and eggs", [{"type": "type", "text": "milk and eggs"}]),
    ("open youtube.com", [{"type": "open_url", "url": "https://youtube.com"}]),
    ("search google for weather in Ahmedabad",
     [{"type": "open_url", "url": "https://www.google.com/search?q=weather+in+Ahmedabad"}]),
    ("scroll down", [{"type": "scroll", "direction": "down", "amount": 5}]),
    ("scroll up a lot", [{"type": "scroll", "direction": "up", "amount": 15}]),
    ("open file explorer", [{"type": "key", "keys": "win+e"}]),
    ("open a new tab", [{"type": "key", "keys": "ctrl+t"}]),
    ("minimize this window", [{"type": "key", "keys": "win+down"}]),
    ("close this window", [{"type": "key", "keys": "alt+f4"}]),
    ("press ctrl+shift+t", [{"type": "key", "keys": "ctrl+shift+t"}]),
    ("open chrome then search for cricket score",
     [{"type": "open_app", "name": "chrome"},
      {"type": "open_url", "url": "https://www.google.com/search?q=cricket+score"}]),
])
def test_fastpath_understands(cmd, expected):
    assert fastpath.parse(cmd) == expected


@pytest.mark.parametrize("cmd", [
    "reply to the last email from Ravi",
    "open the last downloaded file",
    "start a timer for 5 minutes",
    "what is on my screen",
    "open notepad and write a poem about rain in the style of Gulzar and email it",
    "lock the computer",
    "",
])
def test_fastpath_leaves_hard_commands_to_the_model(cmd):
    assert fastpath.parse(cmd) is None


# -- adaptive screenshots ---------------------------------------------------------
def _agent(mode="auto"):
    return Agent(llm=None, observe=None, execute=None, screenshot_mode=mode, log=lambda *a: None)


def _ui(window="Notepad", n=20):
    return UISnapshot(window, [window],
                      [Element(i, "ButtonControl", f"b{i}", (0, 0, 10, 10)) for i in range(1, n + 1)])


SHOT = Screenshot(Image.new("RGB", (10, 10)), 1.0, Monitor(0, 0, 10, 10))


def test_auto_screenshot_rules():
    a = _agent()
    assert a._want_image(1, SHOT, _ui(), None, False, False)[0]            # first step
    assert not a._want_image(2, SHOT, _ui(), "Notepad", False, False)[0]   # rich tree, same window
    assert a._want_image(2, SHOT, _ui("Chrome"), "Notepad", False, False)[0]  # new window
    assert a._want_image(2, SHOT, _ui(n=3), "Notepad", False, False)[0]    # few elements
    assert a._want_image(2, SHOT, _ui(), "Notepad", True, False)[0]        # last action failed
    assert a._want_image(2, SHOT, _ui(), "Notepad", False, True)[0]        # model asked
    assert _agent("always")._want_image(5, SHOT, _ui(), "Notepad", False, False)[0]
    assert not _agent("never")._want_image(1, SHOT, _ui(), None, False, False)[0]


# -- timing ---------------------------------------------------------------------
def test_timing_collects_into_active_timer():
    t = timing.StepTimer()
    timing.add("ignored", 1.0)          # no active timer: no error
    with timing.active(t):
        timing.add("llm", 1.5)
        timing.add("llm", 0.5)
        with timing.measure("observe"):
            pass
        timing.note("📷 first step")
    assert t.parts["llm"] == 2.0 and "observe" in t.parts
    assert "llm 2.00s" in t.summary() and "📷 first step" in t.summary()
