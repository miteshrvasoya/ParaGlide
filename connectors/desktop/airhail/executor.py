"""Turns the model's actions into real mouse and keyboard input."""

from __future__ import annotations

import re
import time
import webbrowser

from airhail_core import timing
from . import uitree
from .browser import BrowserUnavailable
from .safety import needs_confirmation
from .screen import (changed_fraction, foreground_window, thumbnail, wait_for_new_window,
                     wait_until_stable)

KEY_ALIASES = {
    "win": "winleft", "windows": "winleft", "super": "winleft", "cmd": "winleft",
    "esc": "escape", "return": "enter", "del": "delete", "ins": "insert",
    "pgdn": "pagedown", "pgup": "pageup", "control": "ctrl", "option": "alt",
    "spacebar": "space", " ": "space",
}


def parse_keys(spec: str, valid=None) -> list[str]:
    keys = []
    for raw in str(spec).lower().replace(" ", "").split("+"):
        k = KEY_ALIASES.get(raw, raw)
        if not k:
            continue
        if valid is not None and k not in valid:
            raise ValueError(f"unknown key {raw!r}")
        keys.append(k)
    if not keys:
        raise ValueError("no keys given")
    return keys


class Executor:
    def __init__(self, guard, confirm, on_pause, dry_run: bool = False, browser=None,
                 log=print, highlighter=None, highlight_ms: int = 350):
        # highlighter: overlay.Overlay (draws a frame around desktop targets), or None.
        self.highlighter = highlighter
        self.highlight_ms = highlight_ms
        self.browser = browser      # browser.Browser or None (then URLs use the default browser)
        self.log = log
        self.guard = guard          # safety.Guard
        self.confirm = confirm      # (description, reason) -> bool
        self.on_pause = on_pause    # () -> bool  (True = resume, False = stop)
        self.dry_run = dry_run
        if not dry_run:
            import pyautogui
            pyautogui.FAILSAFE = True   # slam the mouse into a corner to abort
            pyautogui.PAUSE = 0.03
            self.pg = pyautogui
            self.valid_keys = set(pyautogui.KEYBOARD_KEYS)
        else:
            self.pg = None
            self.valid_keys = None

    # -- helpers ---------------------------------------------------------
    def _target(self, action, shot, ui):
        """Resolve an action's target to (x, y, element) in physical pixels."""
        if "element" in action and action["element"] is not None:
            try:
                el = ui.by_id(int(action["element"]))
            except (TypeError, ValueError):
                el = None
            if el is None:
                raise ValueError(f"element {action['element']} is not on screen")
            return (*el.center, el)
        if "x" in action and "y" in action:
            if shot is None:
                raise ValueError("x/y given but there is no screenshot")
            x, y = shot.to_physical(float(action["x"]), float(action["y"]))
            mon = shot.monitor
            if not (mon.left <= x < mon.left + mon.width and mon.top <= y < mon.top + mon.height):
                raise ValueError(f"point ({action['x']}, {action['y']}) is off screen")
            return x, y, None
        return None

    def _type_text(self, text: str) -> None:
        if text.isascii() and len(text) <= 40:
            self.pg.write(text, interval=0.008)
            return
        # Long text is pasted (much faster than typing it key by key).
        # pyautogui can't type non-ASCII text (Hindi, emoji ...): paste it instead,
        # then put the user's clipboard back.
        import pyperclip
        try:
            old = pyperclip.paste()
        except Exception:
            old = None
        pyperclip.copy(text)
        self.pg.hotkey("ctrl", "v")
        time.sleep(0.15)
        if old is not None:
            pyperclip.copy(old)

    def _sleep(self, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.guard.stopped:
                return False
            time.sleep(0.05)
        return True

    def _flash(self, action, element, target, ui, shot) -> bool:
        """Show the target briefly before acting, so the user can see where it's
        going and press Esc Esc in time. Gone again before the action happens.
        Returns False if the user stopped meanwhile."""
        if self.highlight_ms <= 0 or action.get("type") not in ("click", "type"):
            return True
        if element is None and target is None:
            return True        # typing into whatever has focus: nothing to point at
        label = self.describe(action, element.name if element else "")
        if getattr(ui, "source", "") == "browser":
            if self.browser is None or not hasattr(self.browser, "highlight"):
                return True
            frame = self.browser.highlight(action, element, shot)
            if frame is None:
                return True
            ok = self._sleep(self.highlight_ms / 1000)
            self.browser.unhighlight(frame)
            return ok
        if self.highlighter is None:
            return True
        rect = element.rect if element is not None else (target[0], target[1],
                                                          target[0], target[1])
        if not self.highlighter.highlight(rect, label):
            return True
        ok = self._sleep(self.highlight_ms / 1000)
        self.highlighter.unhighlight()
        time.sleep(0.03)       # let the screen repaint without the frame
        return ok

    # -- main entry ------------------------------------------------------
    def __call__(self, action: dict, shot, ui) -> str:
        if self.guard.stopped:
            return "STOPPED by user (Esc Esc)"
        if self.guard.paused:
            self.guard.pause_event.clear()
            if not self.on_pause():
                self.guard.stop_event.set()
                return "STOPPED by user"
            return "PAUSED: the user took control; look at the screen again"

        kind = action.get("type")
        try:
            target = self._target(action, shot, ui) if kind in ("click", "type", "scroll") else None
        except ValueError as e:
            return f"ERROR: {e}"
        element = target[2] if target else None
        name = element.name if element else ""

        if kind == "type" and element is not None and element.is_password:
            return "REFUSED: that is a password field. Ask the user to type it."

        # Ticking a box or picking a tab named "Send me news" doesn't send anything.
        harmless = element is not None and element.type in (
            "CheckBoxControl", "RadioButtonControl", "TabItemControl")
        reason = needs_confirmation(action, "" if harmless else name)
        if reason:
            desc = self.describe(action, name)
            if not self.confirm(desc, reason):
                return "SKIPPED: the user said no to this action"

        if self.dry_run:
            if not self._flash(action, element, target, ui, shot):
                return "STOPPED by user (Esc Esc)"
            return "OK (dry run, nothing executed)"

        # -- the AirHail browser: act through the page, not the mouse -------------
        browser = self.browser
        if kind == "open_url" and browser is not None:
            url = str(action.get("url", "")).strip()
            if not re.match(r"^https?://", url, re.I):
                return "ERROR: only http(s) URLs can be opened"
            try:
                with timing.measure("act"):
                    return browser.goto(url)
            except BrowserUnavailable as e:
                self.log(f"  ({e}; using your default browser instead)")
                self.browser = None
            except Exception as e:
                return f"ERROR: couldn't open the page: {str(e).splitlines()[0][:150]}"
        elif kind == "tab" and getattr(ui, "source", "") != "browser":
            return "ERROR: tab only works in the AirHail browser"
        elif browser is not None and (getattr(ui, "source", "") == "browser" or (
                # right after open_url in the same batch: typing/keys go to the new page
                browser.active and element is None and "x" not in action
                and kind in ("type", "key", "scroll"))):
            keys = str(action.get("keys", "")).lower().replace(" ", "")
            leaves = kind == "open_app" or (kind == "key" and (
                keys in ("win", "winleft", "alt+tab", "win+d") or keys.startswith("win+")))
            if leaves:
                browser.active = False   # back to the desktop
            elif kind in ("click", "type", "key", "scroll", "tab"):
                if not self._flash(action, element, target, ui, shot):
                    return "STOPPED by user (Esc Esc)"
                try:
                    return browser.execute(action, element, shot)
                except Exception as e:
                    return f"ERROR: {type(e).__name__}: {str(e).splitlines()[0][:150]}"

        pg = self.pg
        how = ""          # how the action was done, reported back to the model
        pic_before = None  # picture before the action, to check something changed
        try:
            if kind in ("click", "scroll"):
                pic_before = thumbnail()
            if element is not None and kind in ("click", "type"):
                # Reliability: right window in front, fresh position, nothing on top.
                uitree.bring_to_front(element)
                try:
                    x, y = uitree.refresh_point(element)
                    check_cover = not (kind == "type" and self._can_set_value(element, action))
                    if check_cover:
                        uitree.check_not_covered(element, x, y)
                except LookupError as e:
                    return f"ERROR: {e}; look at the screen again"
                except uitree.Occluded as e:
                    return f"BLOCKED: {e}. Close or move it first"
                target = (x, y, element)

            if not self._flash(action, element, target, ui, shot):
                return "STOPPED by user (Esc Esc)"
            with self.guard.acting():
                if kind == "click":
                    x, y, _ = target
                    simple = not action.get("double") and action.get("button", "left") == "left"
                    if simple and element is not None and (uitree.try_toggle(element)
                                                           or uitree.try_select_tab(element)):
                        how = " (done directly via UI Automation)"
                    else:
                        pg.moveTo(x, y, duration=0.08)
                        clicks = 2 if action.get("double") else 1
                        pg.click(x, y, clicks=clicks, interval=0.06,
                                 button=action.get("button", "left"))
                elif kind == "type":
                    text = str(action.get("text", ""))
                    if element is not None and self._can_set_value(element, action) \
                            and uitree.try_set_value(element, text):
                        how = " (filled directly via UI Automation)"
                    else:
                        if target:
                            pg.click(target[0], target[1])
                            time.sleep(0.1)
                        if action.get("clear"):
                            pg.hotkey("ctrl", "a")
                        self._type_text(text)
                    if action.get("enter"):
                        pg.press("enter")
                elif kind == "key":
                    keys = parse_keys(action.get("keys", ""), self.valid_keys)
                    pg.hotkey(*keys) if len(keys) > 1 else pg.press(keys[0])
                elif kind == "scroll":
                    if target:
                        pg.moveTo(target[0], target[1], duration=0.05)
                    amount = max(1, min(int(action.get("amount", 3)), 20))
                    sign = 1 if action.get("direction", "down") == "up" else -1
                    pg.scroll(sign * amount * 120)
                elif kind == "open_app":
                    before = foreground_window()
                    pg.press("winleft")
                    wait_until_stable(0.25, 1.2, self.guard)
                    self._type_text(str(action.get("name", "")))
                    wait_until_stable(0.35, 1.5, self.guard)   # search results appear
                    search_ui = foreground_window()
                    pg.press("enter")
                elif kind == "open_url":
                    url = str(action.get("url", "")).strip()
                    if not re.match(r"^https?://", url, re.I):
                        return "ERROR: only http(s) URLs can be opened"
                    before = search_ui = foreground_window()
                    webbrowser.open(url)

            # Smart waits: continue as soon as the screen settles, instead of fixed sleeps.
            with timing.measure("waits"):
                if kind in ("open_app", "open_url"):
                    wait_for_new_window((search_ui, before), 6.0, self.guard)
                    wait_until_stable(0.2, 2.5, self.guard)
                elif kind == "wait":
                    if not self._sleep(max(0.0, min(float(action.get("seconds", 1)), 5.0))):
                        return "STOPPED by user (Esc Esc)"
                elif kind == "type":
                    wait_until_stable(0.03, 0.5, self.guard)
                else:
                    wait_until_stable(0.05, 1.2, self.guard)
            if self.guard.stopped:
                return "STOPPED by user (Esc Esc)"

            # Verification: did the action have any visible effect?
            if kind == "type" and element is not None and not action.get("enter"):
                value = uitree.read_value(element)
                text = str(action.get("text", ""))
                if value is not None and text and text not in value:
                    return (f'UNCHANGED: typed into "{name}", but the field shows '
                            f'"{value[:60]}" instead')
            if pic_before is not None:
                after = thumbnail()
                if changed_fraction(pic_before, after) < 0.002:
                    what = "scrolled" if kind == "scroll" else "clicked"
                    hint = (" (probably already at the end)" if kind == "scroll"
                            else "; it may need a different element, a double click or a key")
                    return f"UNCHANGED: {what}{how}, but nothing visibly changed{hint}"
        except pg.FailSafeException:
            self.guard.stop_event.set()
            return "STOPPED: mouse moved to a screen corner (fail-safe)"
        except ValueError as e:
            return f"ERROR: {e}"
        except Exception as e:
            return f"ERROR: {type(e).__name__}: {e}"
        return "OK" + how

    @staticmethod
    def _can_set_value(element, action) -> bool:
        """Fill the box directly only if it's empty or the model asked to replace it,
        so existing text is never silently wiped."""
        return bool(action.get("clear")) or not element.value
    @staticmethod
    def describe(action: dict, name: str = "") -> str:
        kind = action.get("type")
        target = f' "{name}"' if name else ""
        if kind == "click":
            return f"click{target}"
        if kind == "type":
            return f'type "{str(action.get("text", ""))[:80]}"{" into" + target if target else ""}'
        if kind == "key":
            return f"press {action.get('keys')}"
        if kind == "open_url":
            return f"open {action.get('url')}"
        if kind == "tab":
            return f"switch to tab {action.get('index')}"
        if kind == "open_app":
            return f"open {action.get('name')}"
        return f"{kind}{target}"
