"""Browser control through the page itself (Playwright over the Chrome DevTools Protocol).

Websites built with Chrome or Electron show almost nothing to Windows UI Automation,
so for the web AirHail drives its own browser window instead: it reads the page's
real buttons, links and fields, screenshots just the page, and clicks or types through
the browser engine. That works even while the window is in the background, and it
never moves your mouse.

The browser uses its own profile (~/.airhail/browser-profile): sign in to sites there
once and they stay signed in. Set AIRHAIL_CDP_URL to drive your own Chrome or Edge
instead (start it with --remote-debugging-port=9222).
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

from PIL import Image

from .screen import Monitor, Screenshot
from .uitree import Element, UISnapshot

PROFILE_DIR = Path.home() / ".airhail" / "browser-profile"
# Where the profile lived when the app was called Freefall (sign-ins move along).
OLD_PROFILE_DIRS: list[Path] = [Path.home() / ".freefall" / "browser-profile"]
DEFAULT_PORT = 9333   # local DevTools port of the app's own browser

_PF = os.environ.get("ProgramFiles", r"C:\Program Files")
_PF86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
_LAD = os.environ.get("LOCALAPPDATA", "")
BROWSER_PATHS = {
    "msedge": [rf"{_PF86}\Microsoft\Edge\Application\msedge.exe",
               rf"{_PF}\Microsoft\Edge\Application\msedge.exe"],
    "chrome": [rf"{_PF}\Google\Chrome\Application\chrome.exe",
               rf"{_PF86}\Google\Chrome\Application\chrome.exe",
               rf"{_LAD}\Google\Chrome\Application\chrome.exe" if _LAD else ""],
}


def migrate_old_profile() -> None:
    """Keep the user's sign-ins when the profile folder moves (e.g. after a rename)."""
    if PROFILE_DIR.exists():
        return
    for old in OLD_PROFILE_DIRS:
        if old.is_dir():
            PROFILE_DIR.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.move(str(old), str(PROFILE_DIR))
                try:
                    old.parent.rmdir()   # remove the old folder if it's now empty
                except OSError:
                    pass
            except OSError:
                pass
            return

# Collects visible interactive elements, tags each with data-pg-id, returns their info.
COLLECT_JS = r"""
({max, start}) => {
  const SEL = 'a[href],button,input,select,textarea,summary,[role=button],[role=link],' +
    '[role=checkbox],[role=radio],[role=tab],[role=menuitem],[role=option],[role=switch],' +
    '[role=combobox],[role=textbox],[role=searchbox],[contenteditable=""],' +
    '[contenteditable=true],[onclick],[tabindex]:not([tabindex="-1"])';
  // Every element, including those inside open shadow roots (web components).
  const all = [];
  (function walk(root) {
    for (const el of root.querySelectorAll('*')) {
      all.push(el);
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  })(document);
  // Is `inner` inside `outer`, also across shadow-root boundaries?
  const within = (outer, inner) => {
    for (let n = inner; n; n = n.parentNode || n.host) if (n === outer) return true;
    return false;
  };
  // elementFromPoint that looks inside shadow roots
  const deepAt = (x, y) => {
    let t = document.elementFromPoint(x, y);
    while (t && t.shadowRoot) {
      const inner = t.shadowRoot.elementFromPoint(x, y);
      if (!inner || inner === t) break;
      t = inner;
    }
    return t;
  };
  const vw = innerWidth, vh = innerHeight, out = [];
  let hidden = 0;
  for (const el of all) {
    if (el.hasAttribute('data-pg-id')) el.removeAttribute('data-pg-id');
    if (!el.matches(SEL)) continue;
    if (el.disabled || (el.type === 'hidden')) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    const st = getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none' || +st.opacity === 0) continue;
    if (r.bottom < 0 || r.right < 0 || r.top > vh || r.left > vw) { hidden++; continue; }
    // skip elements fully covered by something else (e.g. behind a modal)
    const cx = Math.min(Math.max(r.left + r.width / 2, 0), vw - 1);
    const cy = Math.min(Math.max(r.top + r.height / 2, 0), vh - 1);
    const top = deepAt(cx, cy);
    if (top && top !== el && !within(el, top) && !within(top, el)) {
      const lbl = el.labels && [...el.labels].some(l => within(l, top));
      if (!lbl) continue;
    }
    if (out.length >= max) { hidden++; continue; }
    const tag = el.tagName.toLowerCase(), role = el.getAttribute('role') || '';
    const type = (el.getAttribute('type') || '').toLowerCase();
    let kind = 'Button';
    if (tag === 'a' || role === 'link') kind = 'Link';
    else if (tag === 'select' || role === 'combobox' || role === 'option') kind = 'ComboBox';
    else if (type === 'checkbox' || role === 'checkbox' || role === 'switch') kind = 'CheckBox';
    else if (type === 'radio' || role === 'radio') kind = 'RadioButton';
    else if (role === 'tab') kind = 'TabItem';
    else if (tag === 'textarea' || el.isContentEditable || role === 'textbox' ||
             role === 'searchbox' ||
             (tag === 'input' && !['button','submit','reset','image','file','range','color']
                                   .includes(type))) kind = 'Edit';
    const text = (el.innerText || '').trim().replace(/\s+/g, ' ');
    const name = el.getAttribute('aria-label') || (kind === 'Edit' ? '' : text) ||
      el.getAttribute('placeholder') || el.getAttribute('title') || el.getAttribute('alt') ||
      (el.labels && el.labels[0] ? el.labels[0].innerText.trim() : '') ||
      el.getAttribute('name') || (type === 'submit' ? (el.value || 'Submit') : '') || text;
    let value = '';
    if (kind === 'Edit') value = el.isContentEditable ? (el.innerText || '') : (el.value || '');
    else if (kind === 'CheckBox' || kind === 'RadioButton')
      value = (el.checked || el.getAttribute('aria-checked') === 'true') ? 'checked' : 'unchecked';
    else if (tag === 'select' && el.selectedOptions[0]) value = el.selectedOptions[0].text;
    const id = start + out.length;
    el.setAttribute('data-pg-id', String(id));
    out.push({id, kind, name: name.slice(0, 80), value: String(value).slice(0, 60),
              password: type === 'password' ||
                /^cc-|one-time-code/.test(el.getAttribute('autocomplete') || ''),
              rect: [r.left, r.top, r.right, r.bottom].map(Math.round)});
  }
  return {elements: out, more: hidden, scrollY: Math.round(scrollY),
          height: document.documentElement.scrollHeight, vw, vh};
}
"""

# Where the frame's content starts inside its <iframe> box (border + padding).
FRAME_INSET_JS = """el => { const s = getComputedStyle(el);
  return [el.clientLeft + parseFloat(s.paddingLeft), el.clientTop + parseFloat(s.paddingTop)]; }"""

# Which points (page coordinates) really show this iframe, not something on top of it?
FRAME_VISIBLE_JS = """(el, pts) => pts.map(([x, y]) => document.elementFromPoint(x, y) === el)"""

# Cheap fingerprint of the page to tell whether an action changed anything.
STATE_JS = """(focus) => {
  const all = [];   // all elements, shadow roots included
  (function walk(root) { for (const el of root.querySelectorAll('*')) {
    all.push(el); if (el.shadowRoot) { all.push(el.shadowRoot); walk(el.shadowRoot); } } })(document);
  let a = document.activeElement;
  while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
  const shadowText = all.filter(n => n instanceof ShadowRoot)
    .reduce((s, r) => s + (r.textContent || '').length, 0);
  return [location.href, Math.round(scrollY),
    (document.body ? document.body.innerText.length : 0) + shadowText, all.length,
    // only a focused *field* counts
    (focus && a && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)))
      ? a.outerHTML.slice(0, 200) : '',
    all.filter(e => /^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName))
       .map(e => e.value + e.checked).join('|')
  ].join('#');
}"""

SENSITIVE_FOCUS_JS = """() => { if (window !== top && !document.hasFocus()) return false;
  let e = document.activeElement;
  while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement;
  if (!e) return false;
  return (e.type || '').toLowerCase() === 'password' ||
         /^cc-|one-time-code/.test(e.getAttribute('autocomplete') || ''); }"""

# Browser shortcuts the page itself can't receive, done through the browser instead.
BROWSER_KEYS = {"ctrl+t": "new_tab", "ctrl+w": "close_tab", "alt+left": "back",
                "alt+right": "forward", "browserback": "back", "f5": "reload",
                "ctrl+r": "reload", "ctrl+tab": "next_tab", "ctrl+shift+tab": "prev_tab"}

PW_KEY = {"ctrl": "Control", "control": "Control", "alt": "Alt", "shift": "Shift",
          "win": "Meta", "enter": "Enter", "return": "Enter", "esc": "Escape",
          "escape": "Escape", "tab": "Tab", "space": " ", "backspace": "Backspace",
          "delete": "Delete", "del": "Delete", "up": "ArrowUp", "down": "ArrowDown",
          "left": "ArrowLeft", "right": "ArrowRight", "pageup": "PageUp",
          "pagedown": "PageDown", "home": "Home", "end": "End"}


class BrowserUnavailable(RuntimeError):
    pass


def _host(url: str) -> str:
    try:
        from urllib.parse import urlparse
        return urlparse(url).hostname or ""
    except ValueError:
        return ""


def playwright_installed() -> bool:
    try:
        import playwright  # noqa: F401
        return True
    except ImportError:
        return False


def pw_keys(spec: str) -> str:
    parts = [p.strip().lower() for p in spec.replace(" ", "").split("+") if p.strip()]
    out = []
    for p in parts:
        if p in PW_KEY:
            out.append(PW_KEY[p])
        elif len(p) == 1:
            out.append(p)
        elif p.startswith("f") and p[1:].isdigit():
            out.append(p.upper())
        else:
            out.append(p.capitalize())
    return "+".join(out)


class Browser:
    """One AirHail-controlled browser. All calls must come from the same thread."""

    def __init__(self, channel: str | None = None, cdp_url: str | None = None,
                 max_width: int = 1024, log=print, port: int | None = None):
        self.channel = (channel or os.environ.get("AIRHAIL_BROWSER", "msedge")).lower()
        self.own_cdp_url = cdp_url or os.environ.get("AIRHAIL_CDP_URL") or None
        self.port = port or int(os.environ.get("AIRHAIL_BROWSER_PORT", DEFAULT_PORT))
        self.max_width = max_width
        self.log = log
        self._pw = None
        self._browser = None
        self.context = None
        self.page = None
        self.active = False       # True while the agent is working in the browser

    # -- lifecycle -------------------------------------------------------------
    # The browser is started as an ordinary, separate program with a local DevTools
    # port, and we connect to it. When the app exits we only disconnect, so the browser
    # window stays open, and the next run reconnects to the same window.
    @property
    def cdp_url(self) -> str:
        return self.own_cdp_url or f"http://127.0.0.1:{self.port}"

    @property
    def running(self) -> bool:
        try:
            return self._browser is not None and self._browser.is_connected()
        except Exception:
            return False

    def _endpoint_up(self) -> bool:
        try:
            with urllib.request.urlopen(self.cdp_url.rstrip("/") + "/json/version",
                                        timeout=0.5) as r:
                return r.status == 200
        except Exception:
            return False

    def _find_exe(self) -> str | None:
        order = [self.channel] + [c for c in ("msedge", "chrome", "chromium")
                                  if c != self.channel]
        for ch in order:
            for path in BROWSER_PATHS.get(ch, []):
                if path and os.path.isfile(path):
                    return path
            if ch == "chromium" and self._pw is not None:
                try:   # Playwright's own Chromium, if "playwright install chromium" was run
                    path = self._pw.chromium.executable_path
                    if os.path.isfile(path):
                        return path
                except Exception:
                    pass
        return None

    def _launch(self) -> None:
        exe = self._find_exe()
        if exe is None:
            raise BrowserUnavailable("No Edge or Chrome found. Install one, or run "
                                     "'python -m playwright install chromium'")
        migrate_old_profile()
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        args = [exe, f"--remote-debugging-port={self.port}", f"--user-data-dir={PROFILE_DIR}",
                "--no-first-run", "--no-default-browser-check", "--start-maximized",
                "about:blank"]
        flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(args, creationflags=flags, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        end = time.monotonic() + 15
        while time.monotonic() < end:
            if self._endpoint_up():
                return
            time.sleep(0.2)
        raise BrowserUnavailable(
            f"The browser started but its control port {self.port} didn't open. If that "
            f"browser profile is already open without it, close that window and try again.")

    def start(self) -> None:
        if self.running:
            return
        self.close()
        if not playwright_installed():
            raise BrowserUnavailable("Browser control needs Playwright: "
                                     "pip install -r requirements.txt")
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        try:
            if not self._endpoint_up():
                if self.own_cdp_url:
                    raise BrowserUnavailable(f"Nothing is listening at {self.own_cdp_url}")
                self._launch()
            self._browser = self._pw.chromium.connect_over_cdp(self.cdp_url)
            contexts = self._browser.contexts
            self.context = contexts[0] if contexts else self._browser.new_context()
            try:   # block downloads while we're connected
                cdp = self._browser.new_browser_cdp_session()
                cdp.send("Browser.setDownloadBehavior", {"behavior": "deny"})
            except Exception:
                pass
        except BrowserUnavailable:
            self.close()
            raise
        except Exception as e:
            self.close()
            raise BrowserUnavailable(f"Couldn't start the browser: {e}") from e
        self.context.on("page", self._on_new_page)
        pages = self.context.pages
        self.page = pages[-1] if pages else self.context.new_page()

    def _on_new_page(self, page) -> None:
        self.page = page  # follow links that open a new tab

    def close(self) -> None:
        """Disconnect. The browser window itself stays open for you."""
        try:
            if self._pw is not None:
                self._pw.stop()   # drops the connection; doesn't close the browser
        except Exception:
            pass
        self._pw = self._browser = self.context = self.page = None
        self.active = False

    def _current_page(self):
        if self.page is None or self.page.is_closed():
            pages = [p for p in self.context.pages if not p.is_closed()]
            self.page = pages[-1] if pages else self.context.new_page()
        return self.page

    def is_foreground(self) -> bool:
        """Is our browser the window the user is looking at?"""
        if not self.running:
            return False
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            buf = ctypes.create_unicode_buffer(512)
            ctypes.windll.user32.GetWindowTextW(hwnd, buf, 512)
            title = buf.value
            page_title = self._current_page().title()
            if page_title and title.startswith(page_title[:40]):
                return True
            return self.active and any(b in title for b in ("Edge", "Chrome", "Chromium"))
        except Exception:
            return False

    # -- observe ---------------------------------------------------------------
    def observe(self, with_image: bool = True):
        page = self._current_page()
        try:
            page.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception:
            pass
        info, elements = self._collect(page)
        tabs = []
        for i, p in enumerate(self.context.pages, 1):
            try:
                t = p.title() or p.url
            except Exception:
                t = "(loading)"
            tabs.append(f"tab {i}: {t[:45]}" + (" (current)" if p == page else ""))
        try:
            title = page.title()
        except Exception:
            title = ""
        below = max(0, info["height"] - info["scrollY"] - info["vh"])
        ui = UISnapshot(f"AirHail browser: {title[:60]} - {page.url[:120]}", tabs, elements)
        ui.source = "browser"
        ui.extra = (f"Page scrolled {info['scrollY']}px; about {below}px more below."
                    + (f" {info['more']} more elements are off screen or not listed."
                       if info["more"] else ""))
        shot = None
        if with_image:
            png = page.screenshot(type="jpeg", quality=70, scale="css", timeout=10000)
            img = Image.open(io.BytesIO(png))
            vw, vh = img.size
            scale = min(1.0, self.max_width / vw)
            if scale < 1.0:
                img = img.resize((int(vw * scale), int(vh * scale)), Image.LANCZOS)
            shot = Screenshot(img.convert("RGB"), scale, Monitor(0, 0, vw, vh))
        return shot, ui

    def _collect(self, page, max_elements: int = 120, max_frames: int = 12):
        """Elements of the page and of its iframes (cross-site ones too), with
        positions in page coordinates and one shared numbering."""
        main = page.main_frame
        info = main.evaluate(COLLECT_JS, {"max": max_elements, "start": 1})
        vw, vh = info["vw"], info["vh"]
        self._frames = {}
        elements = []
        for e in info["elements"]:
            elements.append(self._element(e, 0, 0, "browser"))
            self._frames[e["id"]] = main
        next_id = 1 + len(info["elements"])
        more = info["more"]
        frames = [f for f in page.frames if f is not main][:max_frames]
        for frame in frames:
            budget = max_elements - len(elements)
            try:
                box, top_el = self._frame_box(frame, main, vw, vh)
                if box is None:
                    continue
                if budget <= 0:
                    more += 1
                    continue
                sub = frame.evaluate(COLLECT_JS, {"max": budget, "start": next_id})
            except Exception:
                continue  # frame navigated away or is still loading
            next_id += len(sub["elements"]) + 1
            more += sub["more"]
            host = _host(frame.url)
            same_site = host == _host(page.url)
            label = "browser" if same_site else f"frame {host}"
            found = []
            for e in sub["elements"]:
                el = self._element(e, box[0], box[1], label)
                cx, cy = el.center
                if not (box[2] <= cx <= box[4] and box[3] <= cy <= box[5]):
                    more += 1   # scrolled out of the iframe's visible area
                    continue
                if not same_site and host:
                    el.name = f"{el.name} [in {host}]"[:100]
                found.append(el)
            if found and top_el is not None:
                # drop elements hidden behind something drawn over the iframe (a modal ...)
                visible = top_el.evaluate(FRAME_VISIBLE_JS, [list(el.center) for el in found])
                found = [el for el, ok in zip(found, visible) if ok]
            for el in found:
                self._frames[el.id] = frame
            elements.extend(found)
        info["more"] = more
        return info, elements

    @staticmethod
    def _element(e: dict, dx: float, dy: float, window: str) -> Element:
        l, t, r, b = e["rect"]
        rect = (round(l + dx), round(t + dy), round(r + dx), round(b + dy))
        return Element(e["id"], e["kind"] + "Control", e["name"], rect, e["password"],
                       "" if e["password"] else e["value"], window)

    @staticmethod
    def _frame_box(frame, main, vw, vh):
        """Where the frame's content sits in the page: (dx, dy, l, t, r, b) with the
        visible area clipped to every parent iframe and the window; None if unseen.
        Also returns the top-level <iframe> element, used for the cover check."""
        dx = dy = 0.0
        l, t, r, b = 0.0, 0.0, float(vw), float(vh)
        top_el = None
        chain = []
        f = frame
        while f is not None and f is not main:
            chain.append(f)
            f = f.parent_frame
        for f in reversed(chain):            # from the outermost iframe inwards
            el = f.frame_element()
            bb = el.bounding_box()           # already in page coordinates
            if not bb or bb["width"] < 30 or bb["height"] < 20:
                return None, None
            ix, iy = el.evaluate(FRAME_INSET_JS)
            dx, dy = bb["x"] + ix, bb["y"] + iy
            l, t = max(l, bb["x"]), max(t, bb["y"])
            r, b = min(r, bb["x"] + bb["width"]), min(b, bb["y"] + bb["height"])
            if top_el is None:
                top_el = el
        if r - l < 10 or b - t < 10:
            return None, None
        return (dx, dy, l, t, r, b), top_el

    def _locator(self, page, element: Element):
        frame = getattr(self, "_frames", {}).get(element.id, page.main_frame)
        if frame.is_detached():
            frame = page.main_frame
        return frame.locator(f'[data-pg-id="{element.id}"]')

    # -- target highlight ------------------------------------------------------
    _HL_DRAW = """
      const d = document.createElement('div');
      d.setAttribute('data-pg-highlight', '1');
      Object.assign(d.style, {position: 'fixed', left: (r[0] - 5) + 'px', top: (r[1] - 5) + 'px',
        width: (r[2] - r[0] + 10) + 'px', height: (r[3] - r[1] + 10) + 'px',
        border: '3px solid #f59e0b', borderRadius: '4px', boxSizing: 'border-box',
        zIndex: '2147483647', pointerEvents: 'none', margin: '0'});
      (document.body || document.documentElement).appendChild(d);
    """
    _HL_ELEMENT_JS = "(el) => { const b = el.getBoundingClientRect(); " \
                     "const r = [b.left, b.top, b.right, b.bottom];" + _HL_DRAW + "}"
    _HL_POINT_JS = "([x, y]) => { const r = [x - 16, y - 16, x + 16, y + 16];" + _HL_DRAW + "}"
    _HL_REMOVE_JS = "() => document.querySelectorAll('[data-pg-highlight]')" \
                    ".forEach(d => d.remove())"

    def highlight(self, action: dict, element: Element | None, shot) -> object | None:
        """Outline the target inside the page. Returns the frame to clean up, or None."""
        try:
            page = self._current_page()
            if element is not None:
                loc = self._locator(page, element)
                loc.evaluate(self._HL_ELEMENT_JS, timeout=1000)
                return getattr(self, "_frames", {}).get(element.id, page.main_frame)
            if shot is not None and "x" in action:
                x, y = shot.to_physical(float(action["x"]), float(action["y"]))
                page.main_frame.evaluate(self._HL_POINT_JS, [x, y])
                return page.main_frame
        except Exception:
            pass
        return None

    def unhighlight(self, frame) -> None:
        try:
            frame.evaluate(self._HL_REMOVE_JS)
        except Exception:
            pass

    # -- act -------------------------------------------------------------------
    def _state(self, page, focus: bool = True) -> str:
        parts = []
        for frame in page.frames[:12]:   # a click inside an iframe changes only that frame
            try:
                parts.append(frame.evaluate(STATE_JS, focus))
            except Exception:
                parts.append("navigating" if frame is page.main_frame else "")
        return "\n".join(parts)

    def _sensitive_focus(self, page) -> bool:
        for frame in page.frames[:12]:
            try:
                if frame.evaluate(SENSITIVE_FOCUS_JS):
                    return True
            except Exception:
                pass
        return False

    def _settle(self, page) -> None:
        try:
            page.wait_for_load_state("domcontentloaded", timeout=4000)
        except Exception:
            pass
        time.sleep(0.25)

    def goto(self, url: str) -> str:
        self.start()
        self.active = True
        page = self._current_page()
        if page.url not in ("about:blank", "") and not page.url.startswith(("edge://", "chrome://")):
            page = self.context.new_page()   # keep what was open, use a new tab
            self.page = page
        page.goto(url, wait_until="domcontentloaded", timeout=20000)
        page.bring_to_front()
        return "OK (opened in the AirHail browser)"

    def execute(self, action: dict, element: Element | None, shot) -> str:
        """Run one action on the current page. Returns OK / UNCHANGED / BLOCKED / ERROR."""
        from playwright.sync_api import Error as PWError, TimeoutError as PWTimeout
        page = self._current_page()
        kind = action.get("type")
        loc = self._locator(page, element) if element else None
        focus = kind != "click"   # moving focus by clicking isn't a real change
        before = self._state(page, focus)
        pages_before = len(self.context.pages)
        try:
            if kind == "click":
                opts = dict(button=action.get("button", "left"), timeout=4000)
                if loc is not None:
                    (loc.dblclick if action.get("double") else loc.click)(**opts)
                elif shot is not None and "x" in action:
                    x, y = shot.to_physical(float(action["x"]), float(action["y"]))
                    page.mouse.click(x, y, button=opts["button"],
                                     click_count=2 if action.get("double") else 1)
                else:
                    return "ERROR: click needs an element or x/y"
            elif kind == "type":
                text = str(action.get("text", ""))
                if loc is not None:
                    current = element.value
                    editable = loc.evaluate("e => e.isContentEditable")
                    if not editable and (action.get("clear") or not current):
                        loc.fill(text, timeout=4000)
                    else:
                        loc.click(timeout=4000)
                        if action.get("clear"):
                            page.keyboard.press("Control+a")
                        page.keyboard.type(text, delay=5)
                else:
                    if self._sensitive_focus(page):
                        return "REFUSED: the focused field is a password or card field. " \
                               "Ask the user to type it."
                    page.keyboard.type(text, delay=5)
                if action.get("enter"):
                    page.keyboard.press("Enter")
            elif kind == "key":
                spec = str(action.get("keys", "")).lower().replace(" ", "")
                special = BROWSER_KEYS.get(spec)
                if special:
                    return self._browser_command(special)
                page.keyboard.press(pw_keys(spec))
            elif kind == "scroll":
                if loc is not None:
                    box = loc.bounding_box()
                    if box:
                        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                amount = max(1, min(int(action.get("amount", 3)), 20))
                sign = -1 if action.get("direction", "down") == "up" else 1
                page.mouse.wheel(0, sign * amount * 100)
            elif kind == "tab":
                return self._switch_tab(int(action.get("index", 1)))
            else:
                return f"ERROR: {kind} is not a browser action"
        except PWTimeout as e:
            msg = str(e)
            if "intercepts pointer events" in msg:
                cover = (msg.split("intercepts pointer events")[0].strip().splitlines()[-1]
                         .strip().lstrip("- ")[:80])
                return f"BLOCKED: something covers it ({cover}). Close or scroll past it first"
            return "ERROR: the element didn't become clickable in time"
        except PWError as e:
            return f"ERROR: {str(e).splitlines()[0][:150]}"
        if kind == "click":   # a new tab can take a moment to appear
            end = time.monotonic() + 0.6
            while len(self.context.pages) == pages_before and time.monotonic() < end:
                page.wait_for_timeout(50)
        self._settle(self._current_page())
        if len(self.context.pages) > pages_before:
            return "OK (it opened a new tab, now the current tab)"
        after = self._state(self._current_page(), focus)
        clicked_field = kind == "click" and element is not None and element.type == "EditControl"
        if after == before and kind in ("click", "scroll", "type") and not clicked_field:
            hint = (" (probably the end of the page)" if kind == "scroll"
                    else "; try another element or a different way")
            return f"UNCHANGED: nothing on the page changed{hint}"
        if kind == "type" and loc is not None and not action.get("enter"):
            try:
                value = loc.evaluate("e => e.isContentEditable ? e.innerText : e.value")
                if value is not None and text not in value:
                    return f'UNCHANGED: the field shows "{value[:60]}" instead'
            except Exception:
                pass
        return "OK"

    def _browser_command(self, cmd: str) -> str:
        page = self._current_page()
        if cmd == "new_tab":
            self.page = self.context.new_page()
            self.page.bring_to_front()
        elif cmd == "close_tab":
            page.close()
            self._current_page().bring_to_front()
        elif cmd == "back":
            if page.go_back(timeout=10000) is None:
                return "UNCHANGED: there is no previous page"
        elif cmd == "forward":
            page.go_forward(timeout=10000)
        elif cmd == "reload":
            page.reload(timeout=20000)
        elif cmd in ("next_tab", "prev_tab"):
            pages = self.context.pages
            i = pages.index(page) + (1 if cmd == "next_tab" else -1)
            return self._switch_tab(i % len(pages) + 1)
        self._settle(self._current_page())
        return "OK"

    def _switch_tab(self, index: int) -> str:
        pages = self.context.pages
        if not 1 <= index <= len(pages):
            return f"ERROR: there is no tab {index} (there are {len(pages)})"
        self.page = pages[index - 1]
        self.page.bring_to_front()
        return "OK"
