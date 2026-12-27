"""Continuous screen capture: a background thread keeps the latest frame in memory.

Instead of taking a fresh screenshot every time the agent looks or waits, this thread
samples the monitor with the active window a few times a second (faster while
someone is waiting for the screen to settle) and remembers:

* the latest full frame, ready to hand out as a Screenshot instantly,
* a tiny grayscale thumbnail of every frame, for change detection,
* when the screen last changed.

Frames live only in memory and are replaced as new ones arrive; nothing is saved.
It runs only while a command is being worked on (start / pause between commands).
It is also the frame source for live mode, which streams frames to the model.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import mss
from PIL import Image

from .screen import Monitor, Screenshot, _pick, changed_fraction

CHANGE_THRESHOLD = 0.002   # share of thumbnail pixels that must differ (caret blink doesn't)


@dataclass
class Frame:
    image: Image.Image       # full resolution, physical pixels (never modified)
    thumb: Image.Image       # 1/8 size grayscale, for change detection
    monitor: Monitor
    at: float                # time.monotonic() when captured
    seq: int


class ScreenStream:
    def __init__(self, fps: float = 4.0, fast_fps: float = 15.0):
        self.fps = max(0.5, fps)
        self.fast_fps = max(self.fps, fast_fps)
        self._lock = threading.Condition()
        self._frame: Frame | None = None
        self._last_change = 0.0
        self._running = threading.Event()   # capturing (not paused)
        self._alive = True
        self._boost = 0                      # >0 while someone waits for the screen
        self._seq = 0
        self._started_at = 0.0
        self._shot_cache: tuple[int, int, Screenshot] | None = None
        self.capture_ms = 0.0                # last capture cost, for the timing notes
        # () -> list of (left, top, right, bottom) screen rects that change detection
        # ignores, e.g. AirHail's own status box with its moving mic level bar.
        self.ignore = None
        self._thread = threading.Thread(target=self._loop, name="screen-stream", daemon=True)
        self._thread.start()

    # -- control --------------------------------------------------------------
    def start(self) -> None:
        if self._running.is_set():
            return            # already capturing: keep the current frames
        # frames from before a pause are stale: readers wait for a new one
        self._started_at = time.monotonic()
        self._running.set()

    def pause(self) -> None:
        self._running.clear()

    def stop(self) -> None:
        self._alive = False
        self._running.set()
        self._thread.join(timeout=2)

    @property
    def running(self) -> bool:
        return self._running.is_set() and self._alive

    # -- capture thread -------------------------------------------------------
    def _loop(self) -> None:
        sct = None
        prev_thumb = None
        while self._alive:
            if not self._running.wait(timeout=0.5):
                continue
            if not self._alive:
                break
            t0 = time.monotonic()
            try:
                if sct is None:
                    sct = mss.mss()
                m = _pick(sct.monitors)
                raw = sct.grab(m)
                img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                thumb = img.reduce(8).convert("L")
                self._mask(thumb, m)
            except Exception:
                sct = None      # e.g. display change or remote session switch: retry
                time.sleep(0.2)
                continue
            now = time.monotonic()
            self.capture_ms = (now - t0) * 1000
            changed = prev_thumb is None or changed_fraction(prev_thumb, thumb) >= CHANGE_THRESHOLD
            prev_thumb = thumb
            with self._lock:
                self._seq += 1
                self._frame = Frame(img, thumb, Monitor(m["left"], m["top"], m["width"],
                                                        m["height"]), now, self._seq)
                if changed:
                    self._last_change = now
                self._lock.notify_all()
            period = 1.0 / (self.fast_fps if self._boost > 0 else self.fps)
            time.sleep(max(0.0, period - (time.monotonic() - t0)))
        if sct is not None:
            try:
                sct.close()
            except Exception:
                pass

    def _mask(self, thumb: Image.Image, m: dict) -> None:
        if self.ignore is None:
            return
        try:
            rects = self.ignore() or []
        except Exception:
            return
        from PIL import ImageDraw
        draw = None
        for l, t, r, b in rects:
            box = ((l - m["left"]) // 8, (t - m["top"]) // 8,
                   (r - m["left"]) // 8 + 1, (b - m["top"]) // 8 + 1)
            if box[2] <= 0 or box[3] <= 0 or box[0] >= thumb.width or box[1] >= thumb.height:
                continue
            draw = draw or ImageDraw.Draw(thumb)
            draw.rectangle(box, fill=0)

    # -- reading ----------------------------------------------------------------
    def frame(self, newer_than: float = 0.0, timeout: float = 1.0) -> Frame | None:
        """The latest frame, waiting (up to timeout) for one captured after newer_than."""
        newer_than = max(newer_than, self._started_at)
        end = time.monotonic() + timeout
        with self._lock:
            while self._frame is None or self._frame.at <= newer_than:
                left = end - time.monotonic()
                if left <= 0 or not self.running:
                    break
                self._boost += 1
                try:
                    self._lock.wait(left)
                finally:
                    self._boost -= 1
            return self._frame

    def screenshot(self, max_width: int = 1024, newer_than: float = 0.0) -> Screenshot | None:
        """Latest frame as a scaled Screenshot (a private copy: safe to draw on)."""
        f = self.frame(newer_than)
        if f is None:
            return None
        scale = min(1.0, max_width / f.image.width)
        cached = self._shot_cache
        if cached and cached[0] == f.seq and cached[1] == max_width:
            base = cached[2]
        else:
            img = f.image
            if scale < 1.0:
                img = img.resize((round(img.width * scale), round(img.height * scale)),
                                 Image.LANCZOS)
            base = Screenshot(img, scale, f.monitor)
            self._shot_cache = (f.seq, max_width, base)
        return Screenshot(base.image.copy(), base.scale, base.monitor)

    def thumbnail(self, newer_than: float = 0.0) -> Image.Image | None:
        f = self.frame(newer_than)
        return f.thumb if f else None

    def last_change(self) -> float:
        return self._last_change

    def wait_until_stable(self, min_wait: float = 0.05, max_wait: float = 1.5, guard=None,
                          quiet: float = 0.07) -> bool:
        """Return once the screen hasn't changed for `quiet` seconds (after min_wait),
        or after max_wait. Captures faster while waiting. True if it settled."""
        start = time.monotonic()
        deadline = start + max_wait
        self._boost += 1
        try:
            time.sleep(min_wait)
            seen = 0
            last_seq = -1
            while time.monotonic() < deadline:
                if guard is not None and guard.stopped:
                    return False
                f = self.frame(newer_than=time.monotonic() - 0.001, timeout=0.3)
                if f is None:
                    return False
                if f.seq != last_seq:
                    seen += 1
                    last_seq = f.seq
                # need two fresh frames, and no change for `quiet` seconds
                if seen >= 2 and f.at - max(self._last_change, start + min_wait) >= quiet:
                    return True
            return False
        finally:
            self._boost -= 1
