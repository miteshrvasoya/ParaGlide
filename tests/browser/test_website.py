"""The product site: its docs pages match docs/, links work, the lessons can be finished, and the
snippet it builds runs against a real voice server."""

import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from test_pages import ROOT, site  # noqa: F401

WEB = ROOT / "website"


@pytest.fixture
def page(site):  # noqa: F811
    g = site[1].new_page(reduced_motion="reduce")
    errors = []
    g.on("pageerror", lambda e: errors.append(str(e)))
    yield g
    g.close()
    assert not errors


def test_docs_pages_are_built_from_the_current_markdown():
    r = subprocess.run([sys.executable, str(WEB / "build.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_every_link_on_the_site_leads_somewhere():
    pages = {p.resolve(): p.read_text(encoding="utf-8") for p in WEB.rglob("*.html")}
    assert len(pages) == 8
    for path, text in pages.items():
        for target in re.findall(r'(?:href|src)="([^"]*)"', re.sub(r"<pre.*?</pre>", "", text, flags=re.S)):
            if target.startswith("http"):
                continue
            file, _, at = target.partition("#")
            to = (path.parent / file).resolve() if file else path
            assert to.exists(), (path.name, target)
            assert not at or f'id="{at}"' in pages[to], (path.name, target)


def test_all_seven_lessons_can_be_finished(page):
    page.goto((WEB / "index.html").as_uri())
    for n in range(7):
        page.wait_for_function("n => document.querySelectorAll('.lessons .done').length === n", arg=n)
        if n:
            page.wait_for_function("n => document.querySelectorAll('.lessons button')[n].hasAttribute('aria-current')", arg=n)
        page.click("#doit")
        if n == 5:
            page.click("#yes")
        if n == 6:
            page.get_by_text("Ignored, as it should be").wait_for()
            page.click("#doit")
    page.get_by_text("You can fly").wait_for()


def test_the_built_snippet_works_on_a_real_page(page, site):  # noqa: F811
    base = site[2]
    page.goto((WEB / "docs/index.html").as_uri())
    page.fill("#m-app", "Bob's \"shop\" </script>")
    snippet = page.inner_text("#m-out").replace("http://127.0.0.1:8780", base)

    class Shop(BaseHTTPRequestHandler):        # a real page: Edge keeps made-up ones from local servers
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((f"<h1>Shop</h1>{snippet}" if self.path == "/" else "<h1>Sales</h1>").encode())

        def log_message(self, *_):
            pass

    shop = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=shop.serve_forever, daemon=True).start()
    try:
        page.goto(f"http://127.0.0.1:{shop.server_port}/")
        page.wait_for_function("typeof pg !== 'undefined' && pg.state === 'idle'", timeout=10000)
        page.evaluate("pg.run('unpaid sales invoices this month'); 0")
        page.wait_for_url("**/sales-invoices?*", timeout=10000)
        assert "status=unpaid" in page.url and "from=" in page.url
    finally:
        shop.shutdown()
