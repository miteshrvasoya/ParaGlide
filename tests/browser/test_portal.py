"""The customer portal (Next.js, portal/out) against the real Python server, in a real browser."""

import socket
import threading
import time
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
import uvicorn  # noqa: E402
from playwright.sync_api import expect  # noqa: E402

from airhail_server.admin import hash_password  # noqa: E402
from airhail_server.app import create_app  # noqa: E402
from airhail_server.config import Settings  # noqa: E402

BUILT = Path(__file__).resolve().parents[2] / "portal" / "out" / "index.html"
pytestmark = pytest.mark.skipif(not BUILT.is_file(), reason="build the portal first: cd portal; npm ci; npm run build")


def start(tmp_path_factory):
    """A voice server with one app, on a free port."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    folder = tmp_path_factory.mktemp("portal")
    settings = Settings(stt=False, llm=False, demo=False, operator=hash_password("boss", rounds=1000))
    web = create_app(settings, llm=None, log=lambda m: None)
    made = web.state.store.create("eVitalRx", ["https://app.evitalrx.example"])
    web.state.store.update(made["key"], monthly_limit=100)
    server = uvicorn.Server(uvicorn.Config(web, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return server, {"url": f"http://127.0.0.1:{port}", "app": web, "made": made}


@pytest.fixture(scope="module")
def portal(tmp_path_factory):
    server, info = start(tmp_path_factory)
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
        yield {"browser": browser, **info}
        browser.close()
    server.should_exit = True


@pytest.fixture
def own_portal(portal, tmp_path_factory):
    """A server of its own, in the same browser: the sign-in limit is per address, and the other tests have used theirs."""
    server, info = start(tmp_path_factory)
    yield {"browser": portal["browser"], **info}
    server.should_exit = True


def sign_in(page, url, key, password):
    page.goto(url + "/portal/")
    expect(page).to_have_url(url + "/portal/login/")                  # asked first: which kind of account
    page.get_by_role("link", name="As a business").click()
    page.fill("#key", key)
    page.fill("#password", password)
    page.click("button.primary")


def sign_out(page):
    page.locator("summary[aria-label='Account menu']").click()
    page.get_by_role("button", name="Sign out").click()


def go(page, name):
    page.locator("nav.nav").get_by_role("link", name=name).click()


def test_the_whole_portal(portal):
    url, made, web = portal["url"], portal["made"], portal["app"]
    key, password = made["key"], made["password"]
    page = portal["browser"].new_context().new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and not any(c in m.text for c in ("401", "403")) else None)   # refused sign-ins are expected
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status == 404 else None)
    page.set_default_timeout(8000)

    # Signing in: wrong password first, and the operator's name is no use here.
    sign_in(page, url, key, "not the password")
    expect(page.get_by_role("alert").filter(has_text="wrong key or password")).to_be_visible()
    page.fill("#key", "operator")
    page.fill("#password", "boss")
    page.click("button.primary")
    expect(page.get_by_role("alert").filter(has_text="wrong key or password")).to_be_visible()
    page.fill("#key", key)
    page.fill("#password", password)
    page.click("button.primary")
    expect(page.get_by_role("heading", name="Hello, eVitalRx")).to_be_visible()
    expect(page.locator(".top .badge.on, .top .badge.off")).to_have_text("voice is on")

    # Something has happened in the app: a page connected, and some commands.
    store, stats = web.state.store, web.state.stats
    store.record_seen(key, "bad_origin", "https://staging.evitalrx.example")
    for i in range(6):
        stats.record(key, f"u{i % 3}", True, "", path="fast", voice=bool(i % 2), ms=40 + i, kind="screen", target="Sales invoices")
    stats.record(key, "u1", False, "unable", kind="query", target="Outstanding amount")
    stats.record(key, "u2", False, "misheard", voice=True)
    stats.summary(key, 1)

    # Setup: the check names the refused address; framework code carries this app's key.
    go(page, "Setup & connection")
    expect(page.get_by_role("heading", name="Setup & connection")).to_be_visible()
    expect(page.locator(".checks li.wrong")).to_contain_text("https://staging.evitalrx.example")
    for name, marker in (("React", "@airhail/react"), ("Next.js", "use client"), ("Angular", "provideAirHail"),
                         ("Vue", "AirHailPlugin"), ("Script tag", "data-key")):
        page.get_by_role("group", name="Framework").get_by_role("button", name=name, exact=True).click()
        expect(page.locator("pre").first).to_contain_text(marker)
        expect(page.locator("pre").first).to_contain_text(key)
    for name, marker in (("Python", "jwt.encode"), ("Java", "Jwts.builder"), ("C#", "JwtSecurityToken"), ("Node.js", "SignJWT")):
        page.get_by_role("group", name="Backend language").get_by_role("button", name=name, exact=True).click()
        expect(page.locator("pre").nth(1)).to_contain_text(marker)
        expect(page.locator("pre").nth(1)).to_contain_text(f'"{key}"')
    store.record_seen(key, "ok", "https://app.evitalrx.example")
    store.record_described(key, "https://app.evitalrx.example",
                           {"screens": [{}, {}], "queries": [{}], "actions": [], "tasks": [], "search": [], "vocabulary": ["Asha"]})
    page.get_by_role("button", name="Check again").click()
    expect(page.locator(".checks li.ok")).to_have_count(5, timeout=12000)         # connected, tokens, described, names, worked

    # Usage and failures show the numbers, and no words.
    go(page, "Analytics")
    sync_api.expect(page.get_by_role("group", name="Active people over time")).to_be_visible()
    sync_api.expect(page.get_by_text("came back on another day")).to_be_visible()
    go(page, "Usage")
    expect(page.locator(".tile .value").first).to_have_text("75%")                 # 6 worked of 8 tried
    expect(page.get_by_text("Sales invoices").first).to_be_visible()
    page.get_by_role("button", name="Show as table").click()
    expect(page.get_by_role("columnheader", name="Success rate")).to_be_visible()
    with page.expect_download() as d:
        page.get_by_role("link", name="Download as CSV").click()
    assert d.value.suggested_filename.endswith(".csv")
    go(page, "Failures")
    expect(page.get_by_text("Nothing in your app for it").first).to_be_visible()
    expect(page.get_by_text("Misheard").first).to_be_visible()
    expect(page.get_by_text("What people say isn't kept")).to_be_visible()

    # Settings: voice off and on, addresses, secret, password. Each risky change asks for the password.
    go(page, "Settings")
    page.get_by_role("button", name="Switch voice off…").click()
    page.get_by_role("button", name="Yes, switch voice off for everyone").click()
    expect(page.locator(".top .badge.on, .top .badge.off")).to_have_text("voice is off")
    page.get_by_role("button", name="Switch voice on").click()
    expect(page.locator(".top .badge.on, .top .badge.off")).to_have_text("voice is on")

    page.fill("#origins", "https://app.evitalrx.example\nhttps://staging.evitalrx.example")
    form = page.locator("form").filter(has=page.locator("#origins"))
    form.get_by_label("Your portal password, to confirm").fill("wrong")
    form.get_by_role("button", name="Save addresses").click()
    expect(form.get_by_role("alert")).to_contain_text("password isn't right")
    form.get_by_label("Your portal password, to confirm").fill(password)
    form.get_by_role("button", name="Save addresses").click()
    expect(form.get_by_role("status")).to_contain_text("Saved")

    page.get_by_role("button", name="Make a new secret…").click()
    secret_form = page.locator("form").filter(has=page.get_by_role("button", name="Make a new secret"))
    secret_form.get_by_label("Your portal password, to confirm").fill(password)
    secret_form.get_by_role("button", name="Make a new secret").click()
    expect(page.locator(".reveal code")).to_contain_text("sk_")
    assert page.locator(".reveal code").inner_text() != made["secret"]
    page.get_by_role("button", name="I have saved it").click()
    expect(page.locator(".reveal")).to_have_count(0)

    # The change log has all of it.
    go(page, "Activity")
    for text in ("origins changed", "secret rotated", "voice paused", "voice resumed"):
        expect(page.get_by_role("cell", name=text).first).to_be_visible()

    go(page, "Help")
    expect(page.get_by_role("heading", name="Why commands fail, and what to do")).to_be_visible()

    # New password: signed out, the old one fails, the new one works.
    go(page, "Settings")
    page.fill("#new", "a much longer password")
    page.fill("#again", "a much longer password")
    form = page.locator("form").filter(has=page.locator("#new"))
    form.get_by_label("Your portal password, to confirm").fill(password)
    form.get_by_role("button", name="Change password").click()
    expect(page).to_have_url(url + "/portal/login/business/")
    page.fill("#key", key)
    page.fill("#password", password)
    page.click("button.primary")
    expect(page.get_by_role("alert").filter(has_text="wrong key or password")).to_be_visible()
    page.fill("#password", "a much longer password")
    page.click("button.primary")
    expect(page.get_by_role("heading", name="Hello, eVitalRx")).to_be_visible()

    # Sign out ends it, and the pages need a sign-in again.
    sign_out(page)
    expect(page).to_have_url(url + "/portal/login/business/")
    page.goto(url + "/portal/usage/")
    expect(page).to_have_url(url + "/portal/login/")
    assert not errors, errors


def test_the_team_dashboard_is_a_separate_place(portal):
    url = portal["url"]
    page = portal["browser"].new_context().new_page()
    page.set_default_timeout(8000)
    page.goto(url + "/admin")
    expect(page.get_by_role("heading", name="AirHail team dashboard")).to_be_visible()
    page.fill("#key", portal["made"]["key"])                       # a customer's key and password are refused here
    page.fill("#password", "a much longer password")
    page.click("#sign-in .main")
    expect(page.locator("#refused")).not_to_have_text("")
    page.fill("#key", "operator")
    page.fill("#password", "boss")
    page.click("#sign-in .main")
    expect(page.get_by_role("heading", name="Apps and keys")).to_be_visible()
    assert page.request.get(url + "/portal/api/app").status == 401  # the operator's sign-in is no use in the portal


def test_a_company_signs_up_and_starts_using_airhail(portal):
    url, web = portal["url"], portal["app"]
    page = portal["browser"].new_context().new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(8000)

    # From the sign-in page to the sign-up page.
    page.goto(url + "/portal/login/")
    page.get_by_role("link", name="Create an account").click()
    page.get_by_role("link", name="As a business").click()
    expect(page.get_by_role("heading", name="Create your account")).to_be_visible()
    expect(page.get_by_text("Free: 500 commands a month")).to_be_visible()

    # A website typed loosely is tidied into an address; a weak password can't be sent.
    page.fill("#owner", "Priya Shah")
    page.fill("#company", "Acme Billing")
    page.fill("#email", "priya@acme.example")
    page.fill("#site", "app.acme.example/invoices")
    expect(page.locator("code", has_text="https://app.acme.example").first).to_be_visible()
    page.fill("#new-password", "short")
    page.get_by_role("button", name="Create account").click()
    expect(page.get_by_role("heading", name="Create your account")).to_be_visible()      # the browser refused it
    page.fill("#new-password", "a good long password")
    expect(page.locator(".strength")).to_be_visible()
    page.get_by_role("button", name="Create account").click()

    # Step 2: the key and the secret, once. Can't go on before saying it is saved.
    expect(page.get_by_role("heading", name="Your account is ready")).to_be_visible()
    key = page.locator(".value-line code").nth(0).inner_text()
    secret = page.locator(".value-line code").nth(1).inner_text()
    assert key.startswith("pk_acme_billing_") and secret.startswith("sk_")
    expect(page.get_by_role("button", name="Continue to setup")).to_be_disabled()
    page.get_by_label("I have saved my secret").check()
    page.get_by_role("button", name="Continue to setup").click()

    # In the portal, new: a welcome card, their plan, their name.
    expect(page.get_by_role("heading", name="Setup & connection")).to_be_visible()
    expect(page.locator(".top .badge", has_text="Free plan")).to_be_visible()
    expect(page.locator(".checks li.todo")).to_have_count(5)
    page.locator("nav.nav").get_by_role("link", name="Overview").click()
    expect(page.get_by_role("heading", name="Get started")).to_be_visible()
    page.locator("summary[aria-label='Account menu']").click()
    expect(page.locator(".pop")).to_contain_text("priya@acme.example")
    page.locator(".pop").get_by_role("link", name="Settings").click()
    expect(page.locator(".card", has=page.get_by_role("heading", name="Account", exact=True))).to_contain_text("Priya Shah")
    assert web.state.settings.monthly_limits[key] == 500

    # Their app connects and the welcome card moves on.
    store = web.state.store
    store.record_seen(key, "ok", "https://app.acme.example")
    store.record_described(key, "https://app.acme.example", {"screens": [{}], "queries": [], "actions": [], "tasks": [], "search": [], "vocabulary": ["Asha"]})
    page.locator("nav.nav").get_by_role("link", name="Overview").click()
    expect(page.locator(".welcome li.ok")).to_have_count(4, timeout=12000)

    # Sign out, and in again with the email.
    sign_out(page)
    expect(page).to_have_url(url + "/portal/login/business/")
    page.fill("#key", "priya@acme.example")
    page.fill("#password", "a good long password")
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", name="Hello, Acme Billing")).to_be_visible()

    # The same email can't sign up again.
    sign_out(page)
    page.goto(url + "/portal/signup/business/")
    page.fill("#owner", "Someone Else")
    page.fill("#company", "Other")
    page.fill("#email", "priya@acme.example")
    page.fill("#site", "other.example")
    page.fill("#new-password", "another long password")
    page.get_by_role("button", name="Create account").click()
    expect(page.get_by_role("alert").filter(has_text="already exists")).to_be_visible()
    assert not errors, errors


def test_a_customer_has_their_own_sign_up_sign_in_and_dashboard(own_portal):
    url, web = own_portal["url"], own_portal["app"]
    page = own_portal["browser"].new_context().new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(8000)

    page.goto(url + "/portal/")
    expect(page.get_by_role("heading", name="How do you want to sign in?")).to_be_visible()
    page.get_by_role("link", name="Create an account").click()
    page.get_by_role("link", name="As a customer").click()
    expect(page.locator("#company")).to_have_count(0)                   # no app, address or secret to give
    expect(page.locator("#site")).to_have_count(0)
    page.fill("#owner", "Asha Rao")
    page.fill("#email", "asha@home.example")
    page.fill("#new-password", "a good long password")
    page.get_by_role("button", name="Create account").click()

    # Their own dashboard: the sites, and a code for the extension.
    expect(page.get_by_role("heading", name="My sites")).to_be_visible()
    expect(page.locator("nav.nav").get_by_role("link")).to_have_count(4)
    page.get_by_role("button", name="Get a code").click()
    code = page.locator("code[aria-label='Your code']").inner_text()
    assert len(code) >= 6
    key = web.state.store.key_of_email("asha@home.example")
    ws = "app:" + key
    token = web.state.model.make_token(ws)                              # what the extension does with the code
    web.state.model.set_sites(token, ["https://app.example.com"])
    obs = {"v": 1, "host": "app.example.com", "url": "/orders", "title": "Orders", "nav_path": ["Orders"],
           "elements": [{"kind": "field", "label": "Status", "type": "choice", "options": ["Open", "Closed"], "locators": []}],
           "tables": []}
    web.state.model.ingest(ws, {**obs, "product": web.state.model.product_for(ws, obs["host"])})
    page.reload()
    expect(page.get_by_text("https://app.example.com")).to_be_visible()
    expect(page.get_by_text("1 screen, 1 fields and buttons")).to_be_visible()

    go(page, "Overview")
    expect(page.get_by_role("heading", name="Hello, Asha")).to_be_visible()
    expect(page.locator(".tiles")).to_contain_text("Sites on")

    # A business page sends them back to their own.
    page.goto(url + "/portal/setup/")
    expect(page).to_have_url(url + "/portal/me/")

    go(page, "My sites")
    page.get_by_role("button", name="Delete…").click()
    page.get_by_label("Your portal password, to confirm").fill("wrong password!")
    page.get_by_role("button", name="Delete what was learned").click()
    expect(page.get_by_role("alert").filter(has_text="isn't right")).to_be_visible()
    page.get_by_label("Your portal password, to confirm").fill("a good long password")
    page.get_by_role("button", name="Delete what was learned").click()
    expect(page.get_by_text("Nothing yet.")).to_be_visible()
    assert web.state.model.summary(ws) == []

    # Signing out lands on the customer sign-in; the business one refuses them.
    sign_out(page)
    expect(page).to_have_url(url + "/portal/login/personal/")
    page.goto(url + "/portal/login/business/")
    page.fill("#key", "asha@home.example")
    page.fill("#password", "a good long password")
    page.click("button.primary")
    expect(page.get_by_role("alert").filter(has_text="customer account")).to_be_visible()
    assert not errors
