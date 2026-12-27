"""Always listening in a real browser: only the wake word starts anything, and only in one tab.

The microphone plays a tone for a second, then two of quiet, again and again. What was "said"
is up to the test.
"""

import wave

import numpy as np
import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_extension import Hearing, serve  # noqa: E402

from airhail_server.app import ROOT, create_app  # noqa: E402
from airhail_server.config import Settings  # noqa: E402

pytestmark = pytest.mark.skipif(not (ROOT / "sdk/web/dist/airhail.js").is_file(), reason="build sdk/web first")
ALWAYS = """sessionStorage.setItem(Object.keys(sessionStorage).find(k => k.endsWith('resume'))
    .replace('resume', 'mode'), 'always')"""


@pytest.fixture(scope="module")
def room(tmp_path_factory):
    sound = tmp_path_factory.mktemp("mic") / "a.wav"
    tone = np.sin(np.arange(16000) / 5) * 9000
    with wave.open(str(sound), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(np.concatenate([tone, np.zeros(32000)]).astype("<i2").tobytes())
    hearing = Hearing()
    server, url = serve(create_app(Settings(stt=False, commands_per_minute=1000), llm=None, transcriber=hearing,
                                   log=lambda m: None))
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="msedge", args=["--use-fake-device-for-media-stream",
                                        "--use-fake-ui-for-media-stream", f"--use-file-for-fake-audio-capture={sound}"])
        except sync_api.Error:
            pytest.skip("no Edge here")
        yield browser, url, hearing
        browser.close()
    server.should_exit = True


@pytest.fixture
def page(room):
    browser, url, hearing = room
    hearing.text = "open customers"
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(20000)
    page.goto(url + "/demo")
    page.wait_for_function("window.pg && pg.state === 'idle'")
    page.evaluate("pg.setWakeWords(['Hey RX'])")
    page.evaluate(ALWAYS)
    page.reload()                                        # it starts by itself, without a click
    page.wait_for_function("pg.state === 'standby'")
    page.evaluate("""() => { window.ignored = 0; const h = pg.handle.bind(pg);
        pg.handle = m => { if (m.type === 'ignored') ignored++; h(m); }; }""")
    yield page
    context.close()


def at(page):
    return page.evaluate("location.hash")


def test_nothing_happens_without_the_wake_word(page, room):
    page.wait_for_function("ignored >= 2")
    assert at(page) == "" and page.evaluate("pg.state") == "standby"
    room[2].text = "Hey RX, open customers"
    page.wait_for_function("location.hash === '#/sales/customers'")
    room[2].text = "open suppliers"                      # also right after a command
    before = page.evaluate("ignored")
    page.wait_for_function("n => ignored >= n + 2", arg=before)
    assert at(page) == "#/sales/customers" and page.evaluate("pg.state") == "standby"


def test_the_wake_word_alone_then_the_command(page, room):
    room[2].text = "Hey RX."
    page.wait_for_function("pg.state === 'listening'")
    room[2].text = "open customers"
    page.wait_for_function("location.hash === '#/sales/customers'")
    page.wait_for_function("pg.state === 'standby'")


def test_it_goes_on_after_typing_and_after_escape(page):
    assert page.evaluate("pg.run('open customers')")["ok"]
    page.wait_for_function("pg.state === 'standby'")
    page.keyboard.press("Escape")
    page.wait_for_function("ignored >= 1 && pg.state === 'standby'")


def test_only_one_tab_listens(page, room):
    other = page.context.new_page()
    other.goto(room[1] + "/demo")
    other.wait_for_function("window.pg && pg.state === 'idle'")
    other.evaluate("pg.setMode('always')")
    other.wait_for_function("pg.state === 'standby'")
    page.wait_for_function("pg.state === 'idle' && !pg.mic.running")
    page.evaluate("dispatchEvent(new Event('focus'))")   # the person comes back
    page.wait_for_function("pg.state === 'standby'")
    other.wait_for_function("pg.state === 'idle' && !pg.mic.running")
    assert other.evaluate("pg.wakeWords()") == ["Hey RX"]            # the same person


def test_people_choose_their_own_words(page):
    page.evaluate("pg.open()")
    box = page.get_by_label("Wake words")
    assert box.input_value() == "Hey RX"
    box.fill("Hey Maya , ok; computer")
    box.press("Enter")
    assert page.evaluate("pg.wakeWords()") == ["Hey Maya", "ok computer"]
    box.fill("")
    box.press("Enter")
    assert box.input_value() == "Acme, Hey Acme"
    page.evaluate("pg.setMode('push')")
    page.wait_for_timeout(300)
    assert not box.is_visible() and not page.evaluate("pg.mic.running")
