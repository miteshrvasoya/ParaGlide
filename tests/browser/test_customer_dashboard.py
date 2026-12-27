"""A customer signs in to the dashboard with their app key and sees their own setup."""

import socket
import threading
import time

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

import uvicorn  # noqa: E402
from playwright.sync_api import expect  # noqa: E402

from airhail_server.admin import hash_password  # noqa: E402
from airhail_server.app import create_app  # noqa: E402
from airhail_server.config import Settings  # noqa: E402


@pytest.fixture(scope="module")
def dashboard(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    folder = tmp_path_factory.mktemp("keys")
    settings = Settings(stt=False, llm=False, demo=False, operator=hash_password("boss", rounds=1000),
                        keys_file=str(folder / "keys.db"), stats_file=":memory:")
    server = uvicorn.Server(uvicorn.Config(create_app(settings, llm=None, log=lambda m: None),
                                           host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    with sync_api.sync_playwright() as p:
        browser = None
        for channel in ("msedge", "chrome"):
            try:
                browser = p.chromium.launch(channel=channel, headless=True)
                break
            except sync_api.Error:
                continue
        if browser is None:
            pytest.skip("no Edge or Chrome here")
        yield browser, f"http://127.0.0.1:{port}"
        browser.close()
    server.should_exit = True


def test_a_customer_sets_up_and_controls_their_voice(dashboard):
    browser, url = dashboard
    context = browser.new_context()
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())
    page.set_default_timeout(6000)

    # The operator makes the customer's app.
    page.goto(url + "/admin")
    page.fill("#key", "operator")
    page.fill("#password", "boss")
    page.click("#sign-in .main")
    page.fill("#n-name", "eVitalRx")
    page.fill("#n-origins", "https://app.evitalrx.example")
    page.click("#new-app .main")
    page.wait_for_selector("#made .value code")
    codes = page.locator("#made .value code").all_inner_texts()
    key, password = codes[0], codes[-1]
    page.click("#out-manage")

    # The customer signs in.
    page.fill("#key", key)
    page.fill("#password", password)
    page.click("#sign-in .main")
    page.wait_for_selector("#setup:not([hidden])")
    assert page.inner_text("#s-state") == "voice is on"
    checks = page.locator("#s-checks li")
    assert checks.count() == 5 and page.locator("#s-checks li.todo").count() == 5      # nothing has connected yet
    assert key in page.inner_text("#s-setup")

    # How to add it, for each framework, with their own key.
    for name, marker in (("React", "@airhail/react"), ("Angular", "provideAirHail"), ("Vue", "AirHailPlugin"), ("Script tag", "airhail.js")):
        page.click(f"#s-tabs button:text-is('{name}')")
        expect(page.locator("#s-code")).to_contain_text(marker)
        assert key in page.inner_text("#s-code")

    # A change needs the password again.
    page.fill("#s-setup textarea", "https://app.evitalrx.example\nhttps://staging.evitalrx.example")
    page.click("#s-setup button:text-is('Save addresses')")
    page.wait_for_selector("#s-setup .refused:not(:empty)")
    assert "password" in page.inner_text("#s-setup .refused").lower()
    page.fill("#s-setup input[type=password]", password)
    page.click("#s-setup button:text-is('Save addresses')")
    expect(page.locator("#s-changes")).to_contain_text("origins changed")

    # Voice off and on.
    page.click("#s-voice")
    expect(page.locator("#s-state")).to_have_text("voice is off")
    page.click("#s-voice")
    expect(page.locator("#s-state")).to_have_text("voice is on")

    # A new secret is shown once.
    page.fill("#s-setup input[type=password]", password)
    page.click("#s-setup button:text-is('Make a new secret')")
    page.wait_for_selector("#made2:not([hidden]) code")
    assert len(page.inner_text("#made2 code")) >= 32
    context.close()
    assert not [e for e in errors if "401" not in e]
