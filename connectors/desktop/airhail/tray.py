"""System tray mode: AirHail runs in the background with no console window.

The tray icon shows the current state by colour, and its menu offers Talk, Type a
command, Stop, Live mode, Start with Windows, Open log and Quit. The talk shortcut
works from any app, exactly as in console mode.
"""

from __future__ import annotations

import ctypes
import io
import os
import subprocess
import sys
from pathlib import Path

LOG_PATH = Path.home() / ".airhail" / "airhail.log"
SHORTCUT_NAME = "AirHail.lnk"
_MUTEX_NAME = "Local\\AirHailTray"

# state -> icon colour (same colours as the status box)
COLOURS = {
    "idle": "#6b7280", "loading": "#a78bfa", "listening": "#ef4444",
    "transcribing": "#f59e0b", "standby": "#7c3aed", "heard": "#3b82f6", "working": "#22c55e",
    "live": "#ef4444", "live_idle": "#7f1d1d", "confirm": "#f59e0b",
    "paused": "#f59e0b", "done": "#22c55e", "error": "#ef4444",
}


def icon_image(colour: str, size: int = 64):
    """A round icon with a paper-plane-like glide mark in the state colour."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, size - 2, size - 2), fill="#111827", outline=colour, width=size // 10)
    s = size / 64
    d.polygon([(16 * s, 34 * s), (48 * s, 18 * s), (36 * s, 48 * s), (31 * s, 38 * s)],
              fill=colour)
    return img


# -- single instance ------------------------------------------------------------
_mutex = None


def already_running() -> bool:
    """True if another tray AirHail holds the mutex (two would fight over the
    talk shortcut). The mutex is kept for the life of this process."""
    global _mutex
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _mutex = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
    return kernel32.GetLastError() == 183          # ERROR_ALREADY_EXISTS


def message_box(text: str, title: str = "AirHail") -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)
    except Exception:
        pass


# -- log file instead of a console ------------------------------------------------
class _Tee(io.TextIOBase):
    def __init__(self, *streams):
        self.streams = [s for s in streams if s is not None]

    def write(self, text):
        for s in self.streams:
            try:
                s.write(text)
                s.flush()
            except Exception:
                pass
        return len(text)

    def flush(self):
        pass


def redirect_output(path: Path = LOG_PATH) -> Path:
    """Send prints to a log file (and to the console too, if there is one)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 2_000_000:      # keep it small
        path.replace(path.with_suffix(".old.log"))
    f = open(path, "a", encoding="utf-8", buffering=1)
    sys.stdout = _Tee(f, sys.stdout)
    sys.stderr = _Tee(f, sys.stderr)
    return path


# -- start with Windows -------------------------------------------------------------
def startup_folder() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / \
        "Programs" / "Startup"


def launch_command(argv: list[str]) -> tuple[str, str]:
    """pythonw.exe (no console window) plus the current arguments."""
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    target = str(pythonw if pythonw.exists() else exe)
    args = ["-m", "airhail"] + [a for a in argv if a != "--tray"] + ["--tray"]
    return target, subprocess.list2cmdline(args)


def startup_enabled(folder: Path | None = None) -> bool:
    return ((folder or startup_folder()) / SHORTCUT_NAME).exists()


def set_startup(enabled: bool, argv: list[str], folder: Path | None = None,
                workdir: str | None = None) -> None:
    """Add or remove a shortcut in the user's Startup folder."""
    link = (folder or startup_folder()) / SHORTCUT_NAME
    if not enabled:
        link.unlink(missing_ok=True)
        return
    target, args = launch_command(argv)
    workdir = workdir or os.getcwd()
    q = lambda s: "'" + str(s).replace("'", "''") + "'"      # PowerShell single quotes
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + q(link) + ");"
        "$s.TargetPath = " + q(target) + ";"
        "$s.Arguments = " + q(args) + ";"
        "$s.WorkingDirectory = " + q(workdir) + ";"
        "$s.Description = 'AirHail voice computer assistant';"
        "$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                   check=True, capture_output=True, creationflags=0x08000000)


# -- the tray icon -----------------------------------------------------------------
class Tray:
    def __init__(self, *, on_talk=None, on_type=None, on_stop=None, on_live=None,
                 live_state=lambda: False, on_hands_free=None,
                 hands_free_state=lambda: False, on_quit=None, talk_label="Talk",
                 argv=None, log_path: Path | None = None):
        import pystray
        self._pystray = pystray
        self.argv = list(argv or [])
        self.log_path = log_path
        self._state = "idle"
        self._images = {}
        self._on_quit = on_quit
        Item, Menu = pystray.MenuItem, pystray.Menu
        items = []
        if on_talk:
            items.append(Item(talk_label, lambda: on_talk(), default=True))
        if on_type:
            items.append(Item("Type a command...", lambda: on_type(), default=not on_talk))
        items.append(Item("Stop current task", lambda: on_stop and on_stop(),
                          enabled=lambda item: self._state not in ("idle", "done", "error",
                                                                   "live_idle")))
        items.append(Menu.SEPARATOR)
        if on_hands_free:
            items.append(Item("Always listening (say \"AirHail, ...\")",
                              lambda: on_hands_free(),
                              checked=lambda item: hands_free_state()))
        if on_live:
            items.append(Item("Live mode (Gemini)", lambda: on_live(),
                              checked=lambda item: live_state()))
        items.append(Item("Start with Windows", self._toggle_startup,
                          checked=lambda item: startup_enabled()))
        if log_path:
            items.append(Item("Open log", lambda: os.startfile(str(log_path))))
        items.append(Menu.SEPARATOR)
        items.append(Item("Quit AirHail", self._quit))
        self.icon = pystray.Icon("AirHail", self._image("idle"), "AirHail - Ready",
                                 Menu(*items))

    def _image(self, state: str):
        colour = COLOURS.get(state, COLOURS["idle"])
        if colour not in self._images:
            self._images[colour] = icon_image(colour)
        return self._images[colour]

    def _toggle_startup(self) -> None:
        try:
            set_startup(not startup_enabled(), self.argv)
        except Exception as e:
            print(f"(Couldn't change Start with Windows: {e})")
        self.icon.update_menu()

    def _quit(self) -> None:
        if self._on_quit:
            self._on_quit()

    def start(self) -> None:
        self.icon.run_detached()
        self.icon.visible = True

    def on_state(self, state: str, detail: str = "") -> None:
        """Overlay listener: recolour the icon and update its tooltip."""
        if state == self._state and not detail:
            return
        self._state = state
        try:
            self.icon.icon = self._image(state)
            title = state.replace("_", " ").capitalize()
            self.icon.title = (f"AirHail - {title}" + (f": {detail}" if detail else ""))[:120]
            self.icon.update_menu()
        except Exception:
            pass

    def notify(self, text: str) -> None:
        try:
            self.icon.notify(text[:250], "AirHail")
        except Exception:
            pass

    def stop(self) -> None:
        try:
            self.icon.visible = False
            self.icon.stop()
        except Exception:
            pass
