"""Read clickable UI elements from Windows UI Automation (the accessibility tree).

This is our stand-in for Skydive's live video: element names and positions
come as text, so the model often doesn't need to guess pixels at all.
"""

from __future__ import annotations

import ctypes
import time
from dataclasses import dataclass, field

try:
    import uiautomation as auto
except ImportError:  # lets the rest of the app (and tests) run without it
    auto = None

INTERACTIVE_TYPES = {
    "ButtonControl", "EditControl", "MenuItemControl", "ListItemControl",
    "TabItemControl", "HyperlinkControl", "CheckBoxControl", "ComboBoxControl",
    "RadioButtonControl", "TreeItemControl", "DataItemControl", "SplitButtonControl",
    "MenuBarControl", "DocumentControl", "SliderControl", "SpinnerControl",
}


@dataclass
class Element:
    id: int
    type: str
    name: str
    rect: tuple[int, int, int, int]  # left, top, right, bottom in physical px
    is_password: bool = False
    value: str = ""
    window: str = ""
    # Live UI Automation object, used for direct actions and position checks.
    control: object = field(default=None, repr=False, compare=False)

    @property
    def center(self) -> tuple[int, int]:
        return ((self.rect[0] + self.rect[2]) // 2, (self.rect[1] + self.rect[3]) // 2)

    def describe(self) -> str:
        kind = self.type.replace("Control", "")
        text = f'[{self.id}] {kind} "{self.name[:60]}"'
        if self.value:
            text += f' value="{self.value[:40]}"'
        if self.is_password:
            text += " (password field: never type here)"
        return text


@dataclass
class UISnapshot:
    active_window: str = ""
    windows: list[str] = field(default_factory=list)
    elements: list[Element] = field(default_factory=list)
    source: str = "desktop"   # "desktop" (UI Automation) or "browser" (page DOM)
    extra: str = ""           # one more line for the model, e.g. scroll position

    def by_id(self, element_id) -> Element | None:
        for el in self.elements:
            if el.id == element_id:
                return el
        return None

    def describe(self) -> str:
        lines = [f"Active window: {self.active_window or '(none)'}"]
        if self.source == "browser":
            lines[0] = f"You are in the AirHail browser. Page: {self.active_window.removeprefix('AirHail browser: ')}"
            if self.windows:
                lines.append("Tabs: " + " | ".join(self.windows[:12]))
        elif self.windows:
            lines.append("Open windows: " + " | ".join(w[:50] for w in self.windows[:15]))
        if self.extra:
            lines.append(self.extra)
        if self.elements:
            lines.append("Clickable elements (id, type, name):")
            lines.extend(el.describe() for el in self.elements)
        else:
            lines.append("No accessible elements found; use screenshot coordinates.")
        return "\n".join(lines)


def _rect_ok(r, screen) -> bool:
    l, t, rr, b = r
    if rr - l < 4 or b - t < 4:
        return False
    sl, st, sw, sh = screen
    return l < sl + sw and rr > sl and t < st + sh and b > st


def _collect(root, out: list, screen, window_name: str, max_elements: int,
             deadline: float, max_depth: int) -> None:
    for ctrl, depth in auto.WalkControl(root, includeTop=False, maxDepth=max_depth):
        if len(out) >= max_elements or time.monotonic() > deadline:
            return
        try:
            if ctrl.ControlTypeName not in INTERACTIVE_TYPES or ctrl.IsOffscreen:
                continue
            br = ctrl.BoundingRectangle
            rect = (br.left, br.top, br.right, br.bottom)
            if not _rect_ok(rect, screen):
                continue
            name = (ctrl.Name or "").strip()
            value = ""
            if ctrl.ControlTypeName in ("EditControl", "ComboBoxControl"):
                try:
                    value = ctrl.GetValuePattern().Value or ""
                except Exception:
                    pass
            if not name and not value and ctrl.ControlTypeName != "EditControl":
                continue
            is_pw = bool(getattr(ctrl, "IsPassword", False))
            if is_pw:
                value = ""
            out.append(Element(len(out) + 1, ctrl.ControlTypeName, name, rect,
                               is_pw, value, window_name, ctrl))
        except Exception:
            continue  # elements can disappear mid-walk


# -- live checks and direct actions used by the executor ---------------------------
class Occluded(Exception):
    pass


def refresh_point(el: Element) -> tuple[int, int]:
    """Current clickable point of the element (it may have moved since the snapshot).
    Raises LookupError if it's gone or off screen."""
    ctrl = el.control
    if ctrl is None:
        return el.center
    try:
        if ctrl.IsOffscreen:
            raise LookupError(f'"{el.name}" is no longer visible')
        br = ctrl.BoundingRectangle
        if br.right - br.left < 2 or br.bottom - br.top < 2:
            raise LookupError(f'"{el.name}" is no longer on screen')
        x, y = (br.left + br.right) // 2, (br.top + br.bottom) // 2
        try:
            px, py, ok = ctrl.GetClickablePoint()
            if ok and br.left <= px <= br.right and br.top <= py <= br.bottom:
                x, y = px, py
        except Exception:
            pass
        return x, y
    except LookupError:
        raise
    except Exception as e:  # the element was destroyed
        raise LookupError(f'"{el.name}" is gone ({type(e).__name__})') from e


def _same_or_related(a, b, depth: int = 6) -> bool:
    """True if b is a, or one is inside the other (a few levels)."""
    try:
        if auto.ControlsAreSame(a, b):
            return True
        for start, target in ((b, a), (a, b)):
            node = start
            for _ in range(depth):
                node = node.GetParentControl()
                if node is None:
                    break
                if auto.ControlsAreSame(node, target):
                    return True
    except Exception:
        return True  # can't tell: don't block the click
    return False


def check_not_covered(el: Element, x: int, y: int) -> None:
    """Raise Occluded if something else (a popup, dialog, tooltip) is on top of the point."""
    if auto is None or el.control is None:
        return
    try:
        hit = auto.ControlFromPoint(x, y)
    except Exception:
        return
    if hit is None or _same_or_related(el.control, hit):
        return
    try:
        top = hit.GetTopLevelControl()
        if top is not None and top.Name == "AirHail status":
            return  # our own click-through overlay
        name = hit.Name or hit.ControlTypeName
    except Exception:
        name = "another window"
    raise Occluded(f'"{el.name}" is covered by "{name[:40]}"')


def bring_to_front(el: Element) -> None:
    """Make sure the element's window is the active one before clicking or typing."""
    if el.control is None:
        return
    try:
        top = el.control.GetTopLevelControl()
        if top is not None and top.NativeWindowHandle:
            import ctypes
            hwnd = top.NativeWindowHandle
            if ctypes.windll.user32.GetForegroundWindow() != hwnd:
                top.SetActive()
    except Exception:
        pass


def read_value(el: Element) -> str | None:
    try:
        return el.control.GetValuePattern().Value
    except Exception:
        return None


def try_set_value(el: Element, text: str) -> bool:
    """Fill a single-line text box directly (no keyboard, no clipboard). Only used
    for EditControls that look single-line, so a document is never overwritten."""
    if el.control is None or el.type != "EditControl" or el.is_password:
        return False
    if el.rect[3] - el.rect[1] > 60:   # tall box: probably multi-line, use the keyboard
        return False
    try:
        vp = el.control.GetValuePattern()
        if vp is None or vp.IsReadOnly:
            return False
        vp.SetValue(text)
        return True
    except Exception:
        return False


def try_toggle(el: Element) -> bool:
    if el.control is None or el.type != "CheckBoxControl":
        return False
    try:
        tp = el.control.GetTogglePattern()
        if tp is None:
            return False
        tp.Toggle()
        return True
    except Exception:
        return False


def try_select_tab(el: Element) -> bool:
    if el.control is None or el.type != "TabItemControl":
        return False
    try:
        sp = el.control.GetSelectionItemPattern()
        if sp is None:
            return False
        sp.Select()
        return True
    except Exception:
        return False


def top_window_titles(limit: int = 30) -> list[str]:
    """Titles of the visible top-level windows, front to back, without asking the
    windows anything (so a hung app can't slow this down)."""
    user32 = ctypes.windll.user32
    titles: list[str] = []
    cloaked = ctypes.c_int()
    PROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True       # hidden (minimized windows are kept: you can switch to them)
        if user32.GetWindowLongW(hwnd, -20) & 0x80:          # WS_EX_TOOLWINDOW
            return True
        if user32.GetWindow(hwnd, 4):                         # owned (dialog helpers)
            return True
        try:   # hidden "cloaked" app windows (suspended Store apps, other desktops)
            ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
            if cloaked.value:
                return True
        except Exception:
            pass
        buf = ctypes.create_unicode_buffer(256)
        # InternalGetWindowText never sends the window a message (GetWindowText can)
        if user32.InternalGetWindowText(hwnd, buf, 256) <= 0:
            return True
        title = buf.value.strip()
        if title and title not in ("AirHail status", "Program Manager") \
                and title not in titles:
            titles.append(title)
        return len(titles) < limit

    user32.EnumWindows(PROC(cb), 0)
    return titles


def snapshot(screen_rect, max_elements: int = 120, time_budget: float = 1.5) -> UISnapshot:
    """Collect visible interactive elements of the foreground window and the taskbar."""
    snap = UISnapshot()
    if auto is None:
        return snap
    deadline = time.monotonic() + time_budget
    try:
        # Window titles come from plain Win32 calls: listing them through UI
        # Automation asks every window to answer, and one that doesn't (a frozen app,
        # a hidden helper window) stalls it for 10-30 s.
        snap.windows = top_window_titles()

        fg = auto.GetForegroundControl()
        top = fg.GetTopLevelControl() if fg else None
        if top:
            snap.active_window = top.Name or top.ClassName
            _collect(top, snap.elements, screen_rect, snap.active_window,
                     max_elements, deadline, max_depth=25)

        # Taskbar (Start button, pinned apps) gets a small share of the budget.
        tray_hwnd = ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None)
        taskbar = auto.ControlFromHandle(tray_hwnd) if tray_hwnd else None
        if taskbar is not None:
            _collect(taskbar, snap.elements, screen_rect, "Taskbar",
                     max_elements + 25, deadline + 0.5, max_depth=8)
    except Exception:
        pass
    return snap
