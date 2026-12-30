"""The browser extension in a real Edge, on sites that know nothing about AirHail.

Edge is needed: current Chrome only loads unpacked extensions by hand. The copy under test may
already use pages on this computer, because nobody can click the browser's own question here.
"""

import base64
import hashlib
import importlib.util
import json
import shutil
import socket
import threading
import time

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

import uvicorn  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse  # noqa: E402

from airhail_server.app import ROOT, create_app  # noqa: E402
from airhail_server.config import EXTENSION, Settings  # noqa: E402
from test_pages import Script, click, fill, go, step  # noqa: E402

DIST = ROOT / "connectors/extension/dist"
pytestmark = pytest.mark.skipif(not (DIST / "content.js").is_file(), reason="build connectors/extension first")
POLICY = "default-src 'none'; img-src 'self'; frame-src 'self'; form-action 'self'; require-trusted-types-for 'script'"


class Hearing:
    """Stands in for Whisper: whatever is said, it hears this."""
    error, text, confidence = None, "open customers", None

    def __init__(self):
        self.ready, self.peak = threading.Event(), 0
        self.ready.set()

    def transcribe(self, audio, context="", hint=None):
        self.peak = max(self.peak, float(abs(audio).max()) if len(audio) else 0)
        from airhail_core.stt import Heard
        return Heard.of(self.text, self.confidence)


def serve(app):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return server, f"http://127.0.0.1:{port}"


def load(path):
    spec = importlib.util.spec_from_file_location("plain_classic", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wait(page, js, arg=None, seconds=8):
    """wait_for_function, for pages whose policy forbids eval."""
    end = time.time() + seconds
    while time.time() < end:
        try:
            if page.evaluate(js, arg):
                return
        except sync_api.Error:
            pass                                         # between two pages
        page.wait_for_timeout(60)
    raise AssertionError(f"never true: {js}")


class World:
    """The browser with the extension, a voice server, and sites."""

    def __init__(self, context, ident, model, server, classic, react, home):
        self.context, self.ident, self.model = context, ident, model
        self.server, self.classic, self.react, self.home = server, classic, react, home

    def ask(self, **message):
        return self.home.evaluate("m => chrome.runtime.sendMessage(m)", message)

    def open(self, url):
        page = self.context.new_page()
        page.set_default_timeout(6000)
        page.goto(url)
        return page

    def tree(self, page):
        """Everything in the page, closed parts too: [(tag, text, node id)]."""
        cdp = self.context.new_cdp_session(page)
        root = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})["root"]
        out = []

        def walk(n, inside):
            attrs = n.get("attributes") or []
            inside = inside or "data-airhail-widget" in attrs
            if inside and n["nodeName"] not in ("STYLE", "OPTION"):
                text = " ".join(c["nodeValue"] for c in n.get("children", []) if c["nodeName"] == "#text")
                out.append((n["nodeName"].lower(), text.strip(), n["backendNodeId"], attrs))
            if n["nodeName"] != "STYLE":
                for c in [*n.get("children", []), *n.get("shadowRoots", [])]:
                    walk(c, inside)
        walk(root, False)
        return cdp, out

    def panel(self, page):
        return " | ".join(t for _, t, _, _ in self.tree(page)[1] if t)

    def until(self, page, text, seconds=8):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if text in self.panel(page):
                    return
            except sync_api.Error:
                pass                                     # between two pages
            page.wait_for_timeout(80)
        raise AssertionError(f"no {text!r} in: {self.panel(page)}")

    def press(self, page, label):
        cdp, parts = self.tree(page)
        node = next(i for tag, t, i, a in parts if tag == "button" and (t == label or label in a))
        x1, y1, x2, _, _, y2, *_ = cdp.send("DOM.getBoxModel", {"backendNodeId": node})["model"]["border"]
        page.mouse.click((x1 + x2) / 2, (y1 + y2) / 2)

    def on(self, url, path="/"):
        assert self.ask(t="enable", site=url) == {}
        page = self.open(url + path)
        self.until(page, "Ready")
        return page

    def on_always(self, url, path):
        assert self.ask(t="enable", site=url) == {}
        page = self.open(url + path)
        self.until(page, 'Say "Hey RX"')
        return page

    def say(self, page, text, *steps):
        self.model.steps[:] = steps
        page.keyboard.press("Alt+k")
        page.keyboard.type(text)
        page.keyboard.press("Enter")


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("extension")
    copy = tmp / "copy"
    shutil.copytree(DIST, copy)
    manifest = json.loads((copy / "manifest.json").read_text())
    manifest["host_permissions"] = ["http://127.0.0.1/*"]
    (copy / "manifest.json").write_text(json.dumps(manifest))

    model, hearing = Script(), Hearing()
    voice_app = create_app(Settings(stt=False, commands_per_minute=1000), llm=model,
                           transcriber=hearing, log=lambda m: None)
    voice, voice_url = serve(voice_app)
    plain = load(ROOT / "examples/classic-app/app.py").create_app(sdk=False)

    @plain.middleware("http")
    async def strict(request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = POLICY
        response.headers["Permissions-Policy"] = "microphone=()"
        return response
    classic, classic_url = serve(plain)

    spa = FastAPI()
    html = (ROOT / "examples/react-app/index.html").read_text(encoding="utf-8")
    html = "\n".join(x for x in html.splitlines() if "airhail.js" not in x and "AirHail.init" not in x)
    spa.get("/react/dist/app.js")(lambda: FileResponse(ROOT / "examples/react-app/dist/app.js"))
    spa.get("/react/{path:path}")(lambda path: HTMLResponse(html))
    react, react_url = serve(spa)

    with sync_api.sync_playwright() as p:
        try:
            context = p.chromium.launch_persistent_context(str(tmp / "profile"), channel="msedge", headless=False, args=[
                "--headless=new", f"--disable-extensions-except={copy}", f"--load-extension={copy}",
                "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
        except sync_api.Error:
            pytest.skip("no Edge here")
        worker = (context.service_workers or [context.wait_for_event("serviceworker")])[0]
        ident = worker.url.split("/")[2]
        home = context.new_page()
        home.goto(f"chrome-extension://{ident}/options.html")
        home.fill("#server", voice_url)
        home.click("#save")
        wait(home, "document.querySelector('#saved').textContent.includes('ready')")
        home.evaluate("chrome.runtime.sendMessage({t: 'agree'})")        # the popup's box
        w = World(context, ident, model, voice_url, classic_url, react_url, home)
        w.hearing, w.copy, w.play, w.tmp, w.app = hearing, copy, p, tmp, voice_app
        yield w
        context.close()
    for s in (voice, classic, react):
        s.should_exit = True


@pytest.fixture(autouse=True)
def clean(world):
    yield
    for page in world.context.pages:
        if page != world.home:
            page.close()
    for site in (world.classic, world.react):
        world.ask(t="disable", site=site)
    world.model.steps.clear()
    world.model.seen.clear()


def test_the_id_is_the_one_the_server_allows(world):
    key = json.loads((DIST / "manifest.json").read_text())["key"]
    ident = "".join(chr(97 + int(c, 16)) for c in hashlib.sha256(base64.b64decode(key)).hexdigest()[:32])
    assert EXTENSION == f"chrome-extension://{ident}" and world.ident == ident
    s = Settings()
    assert s.key_allows("pk_local_dev", EXTENSION)
    assert not s.key_allows("pk_local_dev", "chrome-extension://" + "a" * 32)
    assert not s.key_allows("pk_local_dev", "https://example.com")


def test_it_asks_for_no_site_in_advance():
    m = json.loads((DIST / "manifest.json").read_text())
    assert "host_permissions" not in m and "content_scripts" not in m and "tabs" not in m["permissions"]


def test_nothing_is_switched_on_without_agreeing(world):
    world.home.evaluate("chrome.storage.local.remove('consent')")
    try:
        assert "Agree" in world.ask(t="enable", site=world.classic)["error"]
        assert world.ask(t="sites")["consent"] is False
    finally:
        world.ask(t="agree")


def test_off_until_switched_on_and_off_again(world):
    page = world.open(world.classic)
    page.wait_for_timeout(500)
    assert world.panel(page) == ""
    world.ask(t="enable", site=world.classic)            # the open page gets it without a reload
    world.until(page, "Ready")
    other = world.open(world.react + "/react/tasks")
    other.wait_for_timeout(500)
    assert world.panel(other) == ""                      # another port is another site
    world.ask(t="disable", site=world.classic)
    wait(page, "!document.querySelector('[data-airhail-widget]')")
    page.reload()
    page.wait_for_timeout(500)
    assert world.panel(page) == ""


def test_commands_over_page_loads_on_a_strict_site(world):
    page = world.on(world.classic)
    world.say(page, "show Asha's returned bookings", step(go("bookings")),
              step(fill("Customer", "Asha"), fill("Status", "Returned"), click("Filter")), step(done=True))
    page.wait_for_url("**/bookings?customer=Asha&status=Returned*")
    world.until(page, "| ok |")
    assert not world.model.steps
    page.goto(world.classic)                             # learned: no model now
    world.until(page, "Ready")
    world.model.seen.clear()
    world.say(page, "late bookings")
    page.wait_for_url("**status=Late*")
    assert not world.model.seen


def test_a_react_site_notices_what_is_filled_in(world):
    page = world.on(world.react, "/react/tasks")
    world.say(page, "tasks about billing", step(fill("Find a task", "billing")), step(done=True))
    wait(page, """() => { const r = [...document.querySelectorAll('[role=row]')].slice(1);
      return r.length > 0 && r.length < 10 && r.every(x => /billing/i.test(x.textContent)); }""")


@pytest.mark.parametrize("answer", ["No", "Yes, do it"])
def test_changes_ask_first(world, answer):
    page = world.on(world.classic, "/bookings")
    before = page.locator("table.data tr").count()
    world.say(page, "delete booking 502", step(click("Delete", row="502")), step(done=True))
    world.until(page, "Yes, do it")
    assert page.locator("table.data tr").count() == before
    world.press(page, answer)
    if answer == "No":
        page.wait_for_timeout(500)
        assert page.locator("table.data tr").count() == before
    else:
        page.wait_for_url("**deleted*")


def test_the_page_cannot_reach_it(world):
    page = world.on(world.classic, "/bookings")
    world.say(page, "delete booking 503", step(click("Delete", row="503")), step(done=True))
    world.until(page, "Yes, do it")
    found = page.evaluate("""() => { const w = document.querySelector('[data-airhail-widget]');
      dispatchEvent(new KeyboardEvent('keydown', { key: 'l', altKey: true, bubbles: true }));
      return { root: w.shadowRoot, sdk: typeof AirHail, chrome: typeof chrome?.runtime?.connect,
        kept: Object.keys(localStorage).length, tab: Object.keys(sessionStorage).filter(k => k.startsWith('airhail:')) }; }""")
    assert found == {"root": None, "sdk": "undefined", "chrome": "undefined", "kept": 0, "tab": []}
    assert "Listening" not in world.panel(page)


def test_a_page_cannot_switch_the_microphone_on(world):
    page = world.on(world.classic)
    page.evaluate("""() => { for (const k of ['pk_local_dev', 'extension']) {
      sessionStorage.setItem(`airhail:${k}::mode`, 'always'); localStorage.setItem(`airhail:${k}::mode`, 'always'); } }""")
    page.reload()
    world.until(page, "Ready")
    page.wait_for_timeout(500)
    assert "Always listening" not in world.panel(page)
    assert world.home.evaluate("chrome.offscreen.hasDocument()") is False


def test_always_listening_with_a_wake_word(world, monkeypatch):
    from airhail_server import session
    real = session.Utterance
    monkeypatch.setattr(session, "Utterance", lambda *a, **kw: real(*a, **{**kw, "silence_after": 0.3}))
    home = world.home

    def save(always, wake="Hey RX"):
        home.select_option("#mode", "always" if always else "push")
        home.fill("#wake", wake)
        home.evaluate("document.querySelector('#saved').textContent = ''")
        home.click("#save")
    save(True, "hey")
    wait(home, "document.querySelector('#saved').textContent.includes('every conversation')")
    save(True)
    wait(home, "document.querySelector('#saved').textContent.includes('ready')")
    try:
        assert world.ask(t="enable", site=world.classic) == {}
        page = world.open(world.classic + "/")
        world.until(page, 'Say "Hey RX"')
        page.wait_for_timeout(2500)                          # "open customers", without the wake word
        assert "/customers" not in page.url
        world.hearing.text = "Hey RX, open customers"
        page.wait_for_url("**/customers", timeout=9000)
        world.hearing.text = "open customers"
        world.until(page, 'Say "Hey RX"')                    # goes on after a full page load
        other = world.on_always(world.react, "/react/")
        world.until(page, "Listening in another tab")
        assert 'Say "Hey RX"' in world.panel(other)
    finally:
        world.hearing.text = "open customers"
        save(False)
        wait(home, "document.querySelector('#saved').textContent.includes('ready')")


def test_it_steps_aside_for_the_sites_own_airhail(world):
    assert world.ask(t="enable", site=world.server) == {}
    page = world.open(world.server + "/classic/")
    wait(page, "window.pg && pg.state === 'idle'")
    page.wait_for_timeout(700)
    assert page.locator("[data-airhail-widget]").count() == 1
    world.ask(t="disable", site=world.server)


def test_the_worker_may_fall_asleep(world):
    page = world.on(world.classic)
    cdp = world.context.browser.new_browser_cdp_session() if world.context.browser else world.context.new_cdp_session(world.home)
    targets = cdp.send("Target.getTargets")["targetInfos"]
    worker = next(t for t in targets if t["type"] == "service_worker" and world.ident in t["url"])
    cdp.send("Target.closeTarget", {"targetId": worker["targetId"]})
    page.wait_for_timeout(1500)
    world.until(page, "Ready")
    assert page.locator("[data-airhail-widget]").count() == 1
    world.say(page, "open customers")
    page.wait_for_url("**/customers")


def test_bad_requests_to_the_worker(world):
    assert "can't work" in world.ask(t="enable", site="chrome://settings")["error"]
    assert "can't work" in world.ask(t="enable", site=world.classic + "/path")["error"]
    assert "didn't allow" in world.ask(t="enable", site="https://example.com")["error"]
    assert world.ask(t="sites")["sites"] == []


@pytest.mark.parametrize("address, told", [
    ("http://voice.example.com", "Use https"), ("nonsense", "isn't an address"), ("javascript:alert(1)", "Use https"),
    ("http://127.0.0.1:9", "doesn't answer")])
def test_settings_explain_a_wrong_server(world, address, told):
    page = world.open(f"chrome-extension://{world.ident}/options.html")
    page.fill("#server", address)
    page.click("#save")
    wait(page, "t => document.querySelector('#saved').textContent.includes(t)", told)
    page.fill("#server", world.server)
    page.click("#save")
    wait(page, "document.querySelector('#saved').textContent.includes('ready')")


def recording(world):
    return world.home.evaluate("""async () => (await chrome.offscreen.hasDocument())
      && (await chrome.runtime.getContexts({ contextTypes: ['OFFSCREEN_DOCUMENT'] })).length > 0""")


def test_a_spoken_command_on_a_site_that_forbids_the_microphone(world):
    """The site's policy says microphone=(); the extension records in its own hidden page."""
    page = world.on(world.classic)
    page.keyboard.press("Alt+l")
    world.until(page, "Listening")
    page.wait_for_timeout(1500)                          # the test microphone beeps every second
    if "/customers" not in page.url:
        page.keyboard.press("Alt+l")
    page.wait_for_url("**/customers")
    assert world.hearing.peak > 0.01 and recording(world)


def test_a_tab_that_is_put_away_stops_listening(world):
    page = world.on(world.classic)
    page.keyboard.press("Alt+l")
    world.until(page, "Listening")
    # Tabs aren't really hidden in a browser without a window, so tell the extension's script.
    world.home.evaluate("""async (url) => { const [t] = await chrome.tabs.query({ url: url + '/*' });
      await chrome.scripting.executeScript({ target: { tabId: t.id }, func: () => {
        Object.defineProperty(document, 'hidden', { get: () => true });
        document.dispatchEvent(new Event('visibilitychange')); } }); }""", world.classic)
    world.until(page, "Stopped")


def test_without_permission_it_says_what_to_do(world):
    context = world.play.chromium.launch_persistent_context(str(world.tmp / "second"), channel="msedge", headless=False, args=[
        "--headless=new", f"--disable-extensions-except={world.copy}", f"--load-extension={world.copy}",
        "--use-fake-device-for-media-stream"])
    try:
        (context.service_workers or [context.wait_for_event("serviceworker")])
        home = context.new_page()
        home.goto(f"chrome-extension://{world.ident}/options.html")
        home.fill("#server", world.server)
        home.click("#save")
        wait(home, "document.querySelector('#saved').textContent.includes('ready')")
        home.evaluate("chrome.runtime.sendMessage({t: 'agree'})")
        w = World(context, world.ident, world.model, world.server, world.classic, world.react, home)
        page = w.on(world.classic)
        with context.expect_page() as opened:
            page.keyboard.press("Alt+l")
        assert opened.value.url.endswith("options.html#microphone")
        w.until(page, "Allow the microphone in the AirHail tab")
        page.bring_to_front()
        w.say(page, "open customers")                    # typing still works
        page.wait_for_url("**/customers")
    finally:
        context.close()


def test_did_you_say_no_then_yes(world):
    """Not sure what was said: ask. "No" offers the text to correct, "Yes" does it."""
    page = world.on(world.classic)
    world.hearing.confidence = -0.7

    def talk():
        page.keyboard.press("Alt+l")
        world.until(page, "Listening")
        page.wait_for_timeout(1500)
        if "Did you say" not in world.panel(page):
            page.keyboard.press("Alt+l")
        world.until(page, 'Did you say "open customers"?')
    talk()
    world.press(page, "No")
    world.until(page, "say it again, or correct it here")
    assert "/customers" not in page.url
    page.keyboard.press("End")                           # the text is in the box, ready to edit
    page.keyboard.press("Enter")
    page.wait_for_url("**/customers")
    page.goto(world.classic + "/bookings")
    world.until(page, "Opening Customers")               # connected: the conversation is back
    talk()
    world.press(page, "Yes, do it")
    page.wait_for_url("**/customers")


def test_learning_an_app_sends_structure_and_never_values(world):
    import requests
    me = requests.Session()
    me.get = lambda path, **kw: requests.Session.get(me, world.server + path, **kw)
    me.post = lambda path, **kw: requests.Session.post(me, world.server + path, **kw)
    made = me.post("/portal/api/sign-up", json={"kind": "personal", "owner": "Priya Shah", "email": "learn@acme.example",
                                                 "password": "a good long password"})
    assert made.status_code == 200, made.text
    code = me.post("/portal/api/extension/code").json()["code"]
    assert world.ask(t="connect", code=code) == {}
    assert world.ask(t="learning") == {"signedIn": True}
    world.home.evaluate("""async () => { const s = (await chrome.storage.local.get('settings')).settings || {};
        await chrome.storage.local.set({settings: {...s, learn: true}}); }""")
    world.ask(t="restart")
    page = world.on(world.classic, "/bookings")
    page.fill("input[name=customer]", "Asha Verma")            # typed into the page: must never leave it
    page.keyboard.press("Tab")
    end = time.time() + 15
    apps = []
    while time.time() < end and not apps:
        apps = me.get("/portal/api/learned").json()["apps"]
        time.sleep(0.3)
    assert apps and apps[0]["screens"] >= 1 and apps[0]["private"]
    dump = world.app.state.database.dump()
    assert "Asha" not in dump and "Verma" not in dump
    assert "Customer" in dump or "customer" in dump             # the field's name is structure, and was kept
    # Where AirHail is on reaches their portal, and a command there counts for their own account.
    assert world.classic in [s["site"] for s in me.get("/portal/api/sites").json()["sites"]]
    world.say(page, "show late bookings", step(go("bookings")), step(done=True))
    end = time.time() + 15
    while time.time() < end and not me.get("/portal/api/summary").json()["totals"]["commands"]:
        time.sleep(0.3)
    assert me.get("/portal/api/summary").json()["totals"]["commands"] >= 1
    world.ask(t="signout")
    assert world.ask(t="learning") == {"signedIn": False}


def test_keep_listening_needs_no_wake_word_and_is_the_choice_on_every_site(world):
    """Chosen once, it holds on the sites that are on; "stop listening" ends it everywhere."""
    keep = """async mode => { const s = (await chrome.storage.local.get('settings')).settings || {};
        await chrome.storage.local.set({settings: {...s, mode}}); }"""
    try:
        world.home.evaluate(keep, "continuous")
        assert world.ask(t="enable", site=world.classic) == {}
        page = world.open(world.classic + "/bookings")
        world.until(page, "stop listening")                     # the mic is on, with no press
        page.keyboard.press("Alt+k")
        page.keyboard.type("stop listening")
        page.keyboard.press("Enter")
        wait(world.home, "async () => (await chrome.storage.local.get('settings')).settings.mode === 'push'")
    finally:
        world.home.evaluate(keep, "push")
        world.ask(t="restart")


def test_cards_names_and_badges_on_a_social_page(world):
    """What every card can do is learned; who is on the cards is not."""
    import requests
    me = requests.Session()
    made = me.post(world.server + "/portal/api/sign-up", json={"kind": "personal", "owner": "Mina Test",
                   "email": "cards@acme.example", "password": "a good long password"})
    assert made.status_code == 200, made.text
    assert world.ask(t="connect", code=me.post(world.server + "/portal/api/extension/code").json()["code"]) == {}
    world.home.evaluate("""async () => { const s = (await chrome.storage.local.get('settings')).settings || {};
        await chrome.storage.local.set({settings: {...s, learn: true}}); }""")
    world.ask(t="restart")

    def learned():
        with world.app.state.database.tx() as db:
            return {r[0] for r in db.execute("SELECT e.label FROM elements e JOIN screens s ON s.id=e.screen_id "
                                             "WHERE s.key='feed'")}

    page = world.on(world.classic, "/bookings")
    page.evaluate("""() => { history.pushState({}, '', '/feed');
        const make = (tag, text, attrs = {}) => { const e = document.createElement(tag); e.textContent = text;
          for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
        const cards = [['asha-test', 'Asha Test'], ['ravi-test', 'Ravi Test']].map(([id, name], i) => {
          const card = make('div', '', { role: 'article' });
          card.append(make('h2', 'Feed post number ' + i, { style: 'position:absolute;width:1px;overflow:hidden' }),
            make('a', name, { href: `/in/${id}/` }), make('button', 'Like'), make('button', 'Comment'));
          return card; });
        (document.querySelector('main') || document.body).replaceChildren(...cards); }""")
    wait_until = time.time() + 15
    while time.time() < wait_until and "Like" not in learned():
        time.sleep(0.3)
    assert {"Like", "Comment"} <= learned()
    assert not {"Asha Test", "Ravi Test"} & learned()
    world.ask(t="signout")


def test_learn_this_app_lists_what_is_left_to_open(world):
    """The guide counts the screens opened and goes on across page loads; Done takes it away."""
    import requests
    me = requests.Session()
    made = me.post(world.server + "/portal/api/sign-up", json={"kind": "personal", "owner": "Meena Iyer",
                   "email": "guide@acme.example", "password": "a good long password"})
    assert made.status_code == 200, made.text
    code = me.post(world.server + "/portal/api/extension/code").json()["code"]
    assert world.ask(t="connect", code=code) == {}
    world.home.evaluate("""async () => { const s = (await chrome.storage.local.get('settings')).settings || {};
        await chrome.storage.local.set({settings: {...s, learn: true}}); }""")
    world.ask(t="restart")
    page = world.on(world.classic, "/bookings")
    assert world.ask(t="sites")["learning"] is True
    tab = world.home.evaluate("async u => (await chrome.tabs.query({url: u + '/*'}))[0].id", world.classic)
    assert world.ask(t="guide", tab=tab) == {"ok": True}
    box = "document.querySelector('airhail-guide')?.shadowRoot.textContent || ''"
    wait(page, f"({box}).includes('Screens opened: 1.')")
    assert "Open these from the menu" in page.evaluate(box)
    page.goto(world.classic + "/customers")
    wait(page, f"({box}).includes('Screens opened: 2.')")
    page.locator("airhail-guide button").click()
    assert page.locator("airhail-guide").count() == 0
    page.goto(world.classic + "/bookings")
    world.until(page, "Alt+K")
    page.wait_for_timeout(2500)
    assert page.locator("airhail-guide").count() == 0
    world.ask(t="signout")


def test_commands_run_from_what_was_learned(world):
    """On a site with no AirHail in it: filters and a button this browser no longer remembers, and a
    screen that isn't in the menu, all from what the server learned."""
    import requests
    me = requests.Session()
    made = me.post(world.server + "/portal/api/sign-up", json={"kind": "personal", "owner": "Ravi Nair",
                   "email": "run@acme.example", "password": "a good long password"})
    assert made.status_code == 200, made.text
    code = me.post(world.server + "/portal/api/extension/code").json()["code"]
    assert world.ask(t="connect", code=code) == {}
    world.home.evaluate("""async () => { const s = (await chrome.storage.local.get('settings')).settings || {};
        await chrome.storage.local.set({settings: {...s, learn: true}}); }""")
    world.ask(t="restart")

    def read(key):                                             # opened and read, not only named in a menu
        with world.app.state.database.tx() as db:
            return db.execute("SELECT count(*) FROM elements e JOIN screens s ON s.id=e.screen_id WHERE s.key=%s "
                              "AND s.workspace=(SELECT workspace FROM ext_tokens ORDER BY created DESC LIMIT 1)",
                              (key,)).fetchone()[0]

    page = world.on(world.classic, "/bookings")
    for path in ("/bookings", "/bookings/new"):
        page.goto(world.classic + path)
        end = time.time() + 15
        while time.time() < end and not read(path.strip("/").replace("/", ".")):
            time.sleep(0.3)
        assert read(path.strip("/").replace("/", ".")), path

    world.ask(t="disable", site=world.classic)                 # what this browser remembered is gone
    page.close()
    page = world.on(world.classic, "/")

    def home():                                                # a fresh page, the panel up and connected
        page.goto(world.classic + "/")
        world.until(page, "Alt+K")
        page.wait_for_timeout(1500)

    # A filter of a screen this browser now knows nothing about.
    late = {"tool": "navigate", "args": {"screen": "bookings", "params": {"status": "Late"}}}
    world.say(page, "show me the bookings that are late please", step(lambda s: late, done=True))
    page.wait_for_url("**/bookings?*status=Late*")

    # A screen that no menu leads to.
    home()
    new = {"tool": "navigate", "args": {"screen": "learned.bookings.new"}}
    world.say(page, "take me to where bookings are made", step(lambda s: new, done=True))
    page.wait_for_url("**/bookings/new")

    # A button on that screen, asked for from elsewhere: it is pressed on the new page.
    def rows():
        import re
        return int(re.search(r"(\d+) bookings", requests.get(world.classic + "/").text).group(1))
    before = rows()
    save = {"tool": "action", "args": {"name": "learned.bookings.new.save-booking"}}
    home()
    world.say(page, "get that booking stored", step(lambda s: save, done=True))
    page.wait_for_url("**/bookings?msg=*")                      # saving isn't asked about
    assert rows() == before + 1
    with world.app.state.database.tx() as db:
        assert db.execute("SELECT count(*) FROM locator_outcomes WHERE worked > 0").fetchone()[0] >= 1
    world.ask(t="signout")
