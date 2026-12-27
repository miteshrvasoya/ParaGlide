"""Screen capture with DPI awareness and optional numbered element markers."""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import io
import threading
import time
from dataclasses import dataclass

import mss
from PIL import Image, ImageChops, ImageDraw, ImageFont

_dpi_set = False


def set_dpi_aware() -> None:
    """Make this process DPI aware so screenshot, UI Automation and mouse
    coordinates all use the same physical pixels. Must run before any of them."""
    global _dpi_set
    if _dpi_set:
        return
    _dpi_set = True
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


@dataclass
class Monitor:
    left: int
    top: int
    width: int
    height: int


@dataclass
class Screenshot:
    image: Image.Image  # scaled image that the model sees
    scale: float        # model pixels = physical pixels * scale
    monitor: Monitor

    def to_physical(self, x: float, y: float) -> tuple[int, int]:
        """Convert a point in screenshot (model) space to physical screen pixels."""
        return (
            int(round(x / self.scale)) + self.monitor.left,
            int(round(y / self.scale)) + self.monitor.top,
        )

    def to_model(self, x: float, y: float) -> tuple[int, int]:
        """Convert a physical screen point to screenshot (model) space."""
        return (
            int(round((x - self.monitor.left) * self.scale)),
            int(round((y - self.monitor.top) * self.scale)),
        )

    def to_data_url(self, quality: int = 70) -> str:
        buf = io.BytesIO()
        self.image.convert("RGB").save(buf, format="JPEG", quality=quality)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _foreground_center() -> tuple[int, int] | None:
    import ctypes.wintypes
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    rect = ctypes.wintypes.RECT()
    if not hwnd or not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return ((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)


def _pick(monitors: list[dict]) -> dict:
    """The monitor showing the active window; otherwise the primary one (at 0,0)."""
    screens = monitors[1:]  # [0] is the virtual screen spanning all monitors
    center = _foreground_center()
    if center:
        cx, cy = center
        for m in screens:
            if m["left"] <= cx < m["left"] + m["width"] and m["top"] <= cy < m["top"] + m["height"]:
                return m
    for m in screens:
        if m["left"] == 0 and m["top"] == 0:
            return m
    return screens[0]


def active_monitor() -> Monitor:
    with mss.mss() as sct:
        m = _pick(sct.monitors)
        return Monitor(m["left"], m["top"], m["width"], m["height"])


def capture(max_width: int = 1024) -> Screenshot:
    """Capture the monitor with the active window and scale it to at most max_width."""
    live = _live()
    if live is not None:
        shot = live.screenshot(max_width)
        if shot is not None:
            return shot
    with mss.mss() as sct:
        m = _pick(sct.monitors)
        raw = sct.grab(m)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    mon = Monitor(m["left"], m["top"], m["width"], m["height"])
    scale = min(1.0, max_width / img.width)
    if scale < 1.0:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    return Screenshot(img, scale, mon)


# -- waiting for the screen to settle ---------------------------------------------
_tls = threading.local()


def foreground_window() -> int:
    return ctypes.windll.user32.GetForegroundWindow() or 0


# Continuous capture (stream.ScreenStream), when running: helpers below use its
# frames instead of taking new screenshots.
_stream = None


def use_stream(stream) -> None:
    global _stream
    _stream = stream


def _live():
    s = _stream
    return s if s is not None and s.running else None


def thumbnail() -> Image.Image:
    """Tiny grayscale picture of the active monitor, for cheap change detection."""
    live = _live()
    if live is not None:
        thumb = live.thumbnail()
        if thumb is not None:
            return thumb
    sct = getattr(_tls, "sct", None)
    if sct is None:
        sct = _tls.sct = mss.mss()
    m = _pick(sct.monitors)
    raw = sct.grab(m)
    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    return img.reduce(8).convert("L")


def changed_fraction(a: Image.Image, b: Image.Image) -> float:
    if a.size != b.size:
        return 1.0
    diff = ImageChops.difference(a, b).point(lambda v: 255 if v > 24 else 0)
    return diff.histogram()[255] / (a.size[0] * a.size[1])


def wait_until_stable(min_wait: float = 0.05, max_wait: float = 1.5, guard=None,
                      interval: float = 0.07, threshold: float = 0.002) -> bool:
    """Return as soon as two pictures in a row look the same (a blinking caret
    doesn't count), or after max_wait. Returns True if the screen settled."""
    live = _live()
    if live is not None:
        return live.wait_until_stable(min_wait, max_wait, guard)
    time.sleep(min_wait)
    deadline = time.monotonic() + max(0.0, max_wait - min_wait)
    try:
        prev = thumbnail()
    except Exception:
        time.sleep(max(0.0, max_wait - min_wait) / 2)
        return False
    while time.monotonic() < deadline:
        if guard is not None and guard.stopped:
            return False
        time.sleep(interval)
        cur = thumbnail()
        if changed_fraction(prev, cur) < threshold:
            return True
        prev = cur
    return False


def wait_for_new_window(old: tuple, timeout: float = 6.0, guard=None) -> bool:
    """Wait until a window other than the ones in `old` is in front (app opened)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if guard is not None and guard.stopped:
            return False
        hwnd = foreground_window()
        if hwnd and hwnd not in old:
            return True
        time.sleep(0.05)
    return False


def draw_markers(shot: Screenshot, elements) -> None:
    """Draw a numbered box on each UI element ("set of marks") so a vision
    model can refer to elements by number instead of guessing pixels."""
    draw = ImageDraw.Draw(shot.image)
    try:
        font = ImageFont.truetype("arial.ttf", 12)
    except OSError:
        font = ImageFont.load_default()
    for el in elements:
        l, t = shot.to_model(el.rect[0], el.rect[1])
        r, b = shot.to_model(el.rect[2], el.rect[3])
        draw.rectangle([l, t, r, b], outline=(255, 0, 180), width=1)
        label = str(el.id)
        tw = draw.textlength(label, font=font)
        draw.rectangle([l, t, l + tw + 4, t + 14], fill=(255, 0, 180))
        draw.text((l + 2, t), label, fill=(255, 255, 255), font=font)


def console_rect() -> tuple[int, int, int, int] | None:
    """Screen rectangle of the console window AirHail prints to (classic console or
    Windows Terminal), or None if there isn't a visible one (tray mode)."""
    try:
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        h = kernel32.GetConsoleWindow()
        if not h:
            return None
        # Windows Terminal: the console window is a hidden stand-in owned by the
        # terminal's real window.
        owner = user32.GetWindow(h, 4)          # GW_OWNER
        for w in (h, owner):
            if w and user32.IsWindowVisible(w) and not user32.IsIconic(w):
                rc = ctypes.wintypes.RECT()
                if user32.GetWindowRect(w, ctypes.byref(rc)):
                    return rc.left, rc.top, rc.right, rc.bottom
    except Exception:
        pass
    return None
