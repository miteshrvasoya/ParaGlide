import pytest

from airhail_server import session


@pytest.fixture(autouse=True)
def short_page_loads(monkeypatch):
    """Commands wait for the next page to connect; tests shouldn't wait as long."""
    monkeypatch.setattr(session, "PAGE_LOAD", 0.5)
