"""A small always-on-top status pill at the bottom-right of the screen.

It shows whether AirHail is listening (with a live mic level bar), what it heard,
and what it is doing. Clicks go straight through it and it never takes focus, so
it can't get in the way of the agent or of you.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import queue
import threading
import time

TITLE = "AirHail status"

STATES = {
    #  state         dot colour   heading
    "idle":         ("#6b7280", "Ready"),
    "loading":      ("#a78bfa", "Loading speech model..."),
    "listening":    ("#ef4444", "Listening..."),
    "transcribing": ("#f59e0b", "Understanding..."),
    "heard":        ("#3b82f6", "Heard you"),
    "standby":      ("#7c3aed", "Listening for \u201cAirHail, ...\u201d"),
    "working":      ("#22c55e", "Working"),
    "live":         ("#ef4444", "● LIVE - streaming to Gemini"),
    "live_idle":    ("#7f1d1d", "Live mode ready (not streaming)"),
    "confirm":      ("#f59e0b", "Allow this?"),
    "paused":       ("#f59e0b", "Paused - you moved the mouse"),
    "done":         ("#22c55e", "Done"),
    "error":        ("#ef4444", "Problem"),
}


class Overlay:
    def __init__(self, enabled: bool = True, idle_hint: str = "Ready - type a command in the console"):
        self.enabled = enabled
        self.idle_hint = idle_hint
        self._q: queue.Queue = queue.Queue()
        self.level = 0.0
        self._ready = threading.Event()
        self._thread = None
        self._listeners = []    # called with (state, detail) on every set(), e.g. tray icon
        self._hwnds: list[int] = []   # status box and command box, for rects()
        if enabled:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            self._ready.wait(3)

    # -- public API (thread-safe) ---------------------------------------
    def set(self, state: str, detail: str = "") -> None:
        if self.enabled:
            self._q.put((state, detail))
        for listener in self._listeners:
            try:
                listener(state, detail)
            except Exception:
                pass

    def rects(self) -> list[tuple[int, int, int, int]]:
        """Screen rectangles of AirHail's own visible boxes (not the click
        highlight), so screen-change checks can ignore them."""
        out = []
        user32 = ctypes.windll.user32
        for h in list(self._hwnds):
            if h and user32.IsWindowVisible(h):
                rc = ctypes.wintypes.RECT()
                if user32.GetWindowRect(h, ctypes.byref(rc)):
                    out.append((rc.left, rc.top, rc.right, rc.bottom))
        return out

    def add_listener(self, fn) -> None:
        self._listeners.append(fn)

    def prompt_text(self, on_submit, hint: str = "Type a command and press Enter") -> bool:
        """Open a small text box above the status box (it takes the keyboard while
        open; focus goes back to the previous window afterwards). on_submit(text) runs
        on the overlay thread. Esc or clicking elsewhere cancels."""
        if not (self.enabled and self._thread and self._thread.is_alive()):
            return False
        self._q.put(("__prompt__", (on_submit, hint)))
        return True

    def ask(self, state: str, detail: str, buttons: list[tuple[str, str]], on_answer,
            timeout: float | None = None) -> None:
        """Show a question with buttons, e.g. [("Allow", "y"), ("Deny", "n")]. The box
        becomes clickable (it still never takes the keyboard focus). on_answer(value) is
        called on the overlay's thread when a button is clicked; the first button is the
        highlighted one. timeout shows a countdown only; the caller enforces it."""
        if self.enabled:
            self._q.put(("__ask__", (state, detail, buttons, on_answer, timeout)))

    def end_ask(self) -> None:
        """Hide the buttons (the question was answered some other way)."""
        if self.enabled:
            self._q.put(("__end_ask__", None))

    def highlight(self, rect, label: str = "", timeout: float = 0.5) -> bool:
        """Draw a frame around rect (left, top, right, bottom, physical px) and wait
        until it is on screen. Returns False if the overlay isn't running."""
        if not (self.enabled and self._thread and self._thread.is_alive()):
            return False
        done = threading.Event()
        self._q.put(("__hl__", (tuple(int(v) for v in rect), label, done)))
        return done.wait(timeout)

    def unhighlight(self, timeout: float = 0.5) -> None:
        """Remove the frame and wait until it is gone from the screen."""
        if not (self.enabled and self._thread and self._thread.is_alive()):
            return
        done = threading.Event()
        self._q.put(("__unhl__", done))
        done.wait(timeout)

    def close(self) -> None:
        """Tk must be torn down on its own thread, so wait for it to finish."""
        if self.enabled and self._thread and self._thread.is_alive():
            self._q.put(("__quit__", ""))
            self._thread.join(timeout=2)

    # -- tk thread -------------------------------------------------------
    def _run(self) -> None:
        try:
            import tkinter as tk
        except Exception:
            self.enabled = False
            self._ready.set()
            return

        W, H = 440, 84
        user32 = ctypes.windll.user32
        prev_fg = user32.GetForegroundWindow()   # Tk's first show takes focus: give it back
        root = tk.Tk()
        root.title(TITLE)
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.93)
        bg = "#111827"
        root.configure(bg=bg)

        # bottom-right corner of the primary work area (above the taskbar)
        work = ctypes.wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0)
        x, y = work.right - W - 16, work.bottom - H - 16
        root.geometry(f"{W}x{H}+{x}+{y}")

        canvas = tk.Canvas(root, width=W, height=H, bg=bg, highlightthickness=0)
        canvas.pack()
        dot = canvas.create_oval(16, 16, 30, 30, fill="#6b7280", outline="")
        heading = canvas.create_text(42, 23, anchor="w", fill="#f9fafb",
                                     font=("Segoe UI Semibold", 11), text="AirHail")
        detail = canvas.create_text(42, 40, anchor="nw", fill="#d1d5db", width=W - 56,
                                    font=("Segoe UI", 9), text="")
        bar_bg = canvas.create_rectangle(42, 68, W - 16, 73, fill="#374151", outline="")
        bar = canvas.create_rectangle(42, 68, 42, 73, fill="#ef4444", outline="")
        canvas.itemconfigure(bar_bg, state="hidden")
        state = {"name": "idle", "since": time.monotonic(), "deadline": None}
        ASK_H = 132                         # taller while showing buttons
        buttons_frame = tk.Frame(root, bg=bg)
        countdown = canvas.create_text(W - 16, 23, anchor="e", fill="#9ca3af",
                                       font=("Segoe UI", 9), text="")

        root.update_idletasks()
        self._make_click_through(root)
        self._hwnds = [user32.GetParent(root.winfo_id()) or root.winfo_id()]

        # Target highlight: a borderless window whose key colour is see-through, so only
        # the frame shows. Click-through and never focused, like the status box.
        KEY, HL = "#ff00fe", "#f59e0b"
        hl = tk.Toplevel(root)
        hl.title(TITLE)                 # same name: reliability checks ignore it
        hl.overrideredirect(True)
        hl.attributes("-topmost", True)
        hl.attributes("-transparentcolor", KEY)
        hl.configure(bg=KEY)
        hl_canvas = tk.Canvas(hl, bg=KEY, highlightthickness=0)
        hl_canvas.pack(fill="both", expand=True)
        hl.geometry("1x1+-32000+-32000")
        hl.update_idletasks()
        hl.update()
        self._make_click_through(hl)
        hl_hwnd = user32.GetParent(hl.winfo_id()) or hl.winfo_id()
        # From now on it's only shown, moved and hidden with SetWindowPos and
        # SWP_NOACTIVATE: showing a window the Tk way activates it, which would steal
        # focus from the app being driven (and close its open menus) right before a click.
        SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
        SWP_SHOWWINDOW, SWP_HIDEWINDOW, HWND_TOPMOST = 0x40, 0x80, -1
        user32.SetWindowPos(hl_hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_HIDEWINDOW)
        if prev_fg and user32.GetForegroundWindow() != prev_fg:
            user32.SetForegroundWindow(prev_fg)

        def show_highlight(rect, label, done) -> None:
            l, t, r, b = rect
            pad, th = 6, 3
            if r - l < 24:                      # a bare point: draw a small square
                cx, cy = (l + r) // 2, (t + b) // 2
                l, t, r, b = cx - 18, cy - 18, cx + 18, cy + 18
            l, t, r, b = l - pad, t - pad, r + pad, b + pad
            label_h = 20 if label else 0
            w, h = r - l, b - t
            top = t - label_h if t - label_h >= 0 else t
            hl.geometry(f"{w}x{h + label_h}+{l}+{top}")   # moving doesn't activate
            hl_canvas.configure(width=w, height=h + label_h)
            hl_canvas.delete("all")
            y0 = t - top
            hl_canvas.create_rectangle(th // 2 + 1, y0 + th // 2 + 1, w - th // 2 - 1,
                                       y0 + h - th // 2 - 1, outline=HL, width=th)
            if label:
                tw = min(w, 9 + 7 * len(label))
                ly = 0 if y0 else h
                hl_canvas.create_rectangle(0, ly, tw, ly + label_h, fill=HL, outline=HL)
                hl_canvas.create_text(5, ly + label_h // 2, anchor="w", fill="#111827",
                                      font=("Segoe UI Semibold", 9), text=label[:40])
            hl.update_idletasks()
            user32.SetWindowPos(hl_hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
            hl.update()
            done.set()

        def hide_highlight(done) -> None:
            user32.SetWindowPos(hl_hwnd, 0, 0, 0, 0, 0,
                                SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_HIDEWINDOW)
            hl.update()
            done.set()

        # Text box for typed commands (tray mode).
        prompt = {"win": None, "prev": None}

        def close_prompt(restore: bool = True) -> None:
            win = prompt["win"]
            if win is None:
                return
            prompt["win"] = None
            try:
                win.destroy()
            except Exception:
                pass
            if restore and prompt["prev"]:
                ctypes.windll.user32.SetForegroundWindow(prompt["prev"])

        def open_prompt(on_submit, hint) -> None:
            if prompt["win"] is not None:
                prompt["win"].focus_force()
                return
            prompt["prev"] = ctypes.windll.user32.GetForegroundWindow()
            PW, PH = W, 74
            win = tk.Toplevel(root)
            win.title("AirHail command")
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg="#1f2937", highlightthickness=2, highlightbackground="#22c55e")
            cur_h = root.winfo_height()
            win.geometry(f"{PW}x{PH}+{x}+{work.bottom - cur_h - PH - 24}")
            tk.Label(win, text=hint + "  (Esc to cancel)", bg="#1f2937", fg="#9ca3af",
                     font=("Segoe UI", 9)).pack(anchor="w", padx=12, pady=(8, 2))
            entry = tk.Entry(win, font=("Segoe UI", 11), bg="#111827", fg="#f9fafb",
                             insertbackground="#f9fafb", relief="flat")
            entry.pack(fill="x", padx=12, ipady=4)

            def submit(_e=None):
                text = entry.get().strip()
                close_prompt(restore=True)
                if text:
                    on_submit(text)

            entry.bind("<Return>", submit)
            entry.bind("<Escape>", lambda e: close_prompt())
            win.bind("<FocusOut>", lambda e: win.after(150, lambda: (
                prompt["win"] is win and win.focus_get() is None and close_prompt(False))))
            prompt["win"] = win
            win.update_idletasks()
            self._hwnds = self._hwnds[:1] + [user32.GetParent(win.winfo_id()) or win.winfo_id()]
            # A tool window can't take focus by default: allow it while typing.
            win.after(30, lambda: (ctypes.windll.user32.SetForegroundWindow(
                ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()),
                entry.focus_force()))

        def place(height: int) -> None:
            root.geometry(f"{W}x{height}+{x}+{work.bottom - height - 16}")
            canvas.configure(height=height)

        def end_ask() -> None:
            for child in buttons_frame.winfo_children():
                child.destroy()
            buttons_frame.place_forget()
            state["deadline"] = None
            canvas.itemconfigure(countdown, text="")
            place(H)
            self._make_click_through(root)

        def start_ask(name, text, buttons, on_answer, timeout) -> None:
            end_ask()
            apply(name, text)
            place(ASK_H)
            for i, (label, value) in enumerate(buttons):
                def clicked(v=value):
                    end_ask()
                    on_answer(v)
                primary = i == 0
                tk.Button(buttons_frame, text=label, command=clicked, width=10,
                          font=("Segoe UI Semibold" if primary else "Segoe UI", 10),
                          bg="#f59e0b" if primary else "#374151",
                          fg="#111827" if primary else "#f9fafb",
                          activebackground="#fbbf24" if primary else "#4b5563",
                          relief="flat", bd=0, cursor="hand2", padx=6, pady=3
                          ).pack(side="left", padx=(0, 8))
            buttons_frame.place(x=42, y=ASK_H - 44)
            state["deadline"] = time.monotonic() + timeout if timeout else None
            root.update_idletasks()
            self._make_clickable(root)

        def apply(name: str, text: str) -> None:
            colour, title = STATES.get(name, STATES["idle"])
            if name == "idle":
                title = self.idle_hint
            state["name"], state["since"] = name, time.monotonic()
            canvas.itemconfigure(dot, fill=colour)
            canvas.itemconfigure(heading, text=title)
            canvas.itemconfigure(detail, text=text[:140])
            listening = name == "listening"
            canvas.itemconfigure(bar_bg, state="normal" if listening else "hidden")
            canvas.itemconfigure(bar, state="normal" if listening else "hidden")

        def tick() -> None:
            try:
                while True:
                    name, text = self._q.get_nowait()
                    if name == "__quit__":
                        root.destroy()
                        return
                    if name == "__prompt__":
                        open_prompt(*text)
                    elif name == "__hl__":
                        show_highlight(*text)
                    elif name == "__unhl__":
                        hide_highlight(text)
                    elif name == "__ask__":
                        start_ask(*text)
                    elif name == "__end_ask__":
                        end_ask()
                    else:
                        apply(name, text)
            except queue.Empty:
                pass
            if state["deadline"]:
                left = max(0, int(state["deadline"] - time.monotonic() + 0.99))
                canvas.itemconfigure(countdown, text=f"{left}s")
            if state["name"] == "listening":
                # pulsing red dot + live level bar
                phase = (time.monotonic() - state["since"]) * 4
                r = 7 + 2 * abs((phase % 2) - 1)
                canvas.coords(dot, 23 - r, 23 - r, 23 + r, 23 + r)
                canvas.coords(bar, 42, 68, 42 + (W - 58) * min(1.0, self.level), 73)
            else:
                canvas.coords(dot, 16, 16, 30, 30)
            root.after(40, tick)

        apply("idle", "")
        self._ready.set()
        root.after(40, tick)
        root.mainloop()
        # Drop every Tk reference here, on the Tk thread, before the thread ends
        # (Tk objects freed on another thread crash the interpreter on exit).
        del canvas, root, buttons_frame, apply, tick, start_ask, end_ask, place
        del hl, hl_canvas, hl_hwnd, show_highlight, hide_highlight, open_prompt, close_prompt, prompt
        import gc
        gc.collect()

    @staticmethod
    def _set_style(root, clickable: bool) -> None:
        """Layered + no-activate always (focus is never taken from the app being
        driven); transparent to clicks except while asking a question."""
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_LAYERED, WS_EX_TRANSPARENT = 0x80000, 0x20
            WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80, 0x8000000
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            style |= WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
            style = (style & ~WS_EX_TRANSPARENT) if clickable else (style | WS_EX_TRANSPARENT)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        except Exception:
            pass

    @classmethod
    def _make_click_through(cls, root) -> None:
        cls._set_style(root, clickable=False)

    @classmethod
    def _make_clickable(cls, root) -> None:
        cls._set_style(root, clickable=True)
