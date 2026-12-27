"""Tray mode helpers (no tray icon is shown by these tests)."""

import subprocess
import sys
from pathlib import Path

from airhail import tray
from airhail.console import EOF, Console


def test_console_without_stdin_takes_commands_from_put():
    c = Console(voice=False, stdin=False)
    c.put("open notepad")
    c.put("   ")                     # blank lines are ignored
    assert c.next() == "open notepad"
    c.quit()
    assert c.next() == EOF


def test_icon_colours_per_state():
    img = tray.icon_image(tray.COLOURS["working"])
    assert img.size == (64, 64)
    assert img.getpixel((32, 32))[3] == 255      # opaque middle
    assert img.getpixel((0, 0))[3] == 0          # transparent corner


def test_launch_command_uses_pythonw_and_keeps_options():
    target, args = tray.launch_command(["--voice", "--provider", "gemini", "--tray"])
    assert Path(target).name.lower() in ("pythonw.exe", "python.exe")
    assert args == "-m airhail --voice --provider gemini --tray"


def test_start_with_windows_shortcut(tmp_path):
    assert not tray.startup_enabled(tmp_path)
    tray.set_startup(True, ["--voice"], folder=tmp_path, workdir=str(tmp_path))
    link = tmp_path / tray.SHORTCUT_NAME
    assert link.exists()
    # read the shortcut back through the same COM object
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{link}');"
                          "$s.TargetPath; $s.Arguments; $s.WorkingDirectory"],
                         capture_output=True, text=True).stdout.splitlines()
    assert out[0].lower().endswith(("pythonw.exe", "python.exe"))
    assert out[1] == "-m airhail --voice --tray"
    assert out[2] == str(tmp_path)
    tray.set_startup(False, [], folder=tmp_path)
    assert not link.exists()


def test_single_instance_mutex():
    code = ("import sys; sys.path.insert(0, r'%s'); from airhail import tray; "
            "print(tray.already_running(), tray.already_running())" %
            Path(__file__).resolve().parents[1])
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout
    assert out.split() == ["False", "True"]     # first holder wins, a second sees it


def test_log_file_tee(tmp_path):
    old_out, old_err = sys.stdout, sys.stderr
    try:
        path = tray.redirect_output(tmp_path / "pg.log")
        print("hello tray")
    finally:
        sys.stdout, sys.stderr = old_out, old_err
    assert "hello tray" in path.read_text(encoding="utf-8")
