import pytest

from airhail.hotkey import DEFAULT_HOTKEY, HotkeyError, parse_hotkey, pretty


def test_default_hotkey():
    assert DEFAULT_HOTKEY == "ctrl+alt+shift+a"
    assert parse_hotkey(DEFAULT_HOTKEY) == (0x2 | 0x1 | 0x4, ord("A"))
    assert pretty(DEFAULT_HOTKEY) == "Ctrl+Alt+Shift+A"


def test_named_keys():
    assert parse_hotkey("Win + F9") == (0x8, 0x78)
    assert parse_hotkey("pause") == (0, 0x13)
    assert parse_hotkey("ctrl+shift+space") == (0x2 | 0x4, 0x20)


@pytest.mark.parametrize("bad", ["", "a", "ctrl+banana", "hyper+a", "space"])
def test_bad_hotkeys(bad):
    with pytest.raises(HotkeyError):
        parse_hotkey(bad)
