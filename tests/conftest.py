import pytest


@pytest.fixture(autouse=True)
def judge_speech_by_loudness(request, monkeypatch):
    """Tests "speak" with plain tones, which the real speech detector rightly ignores."""
    if "real_speech" in request.keywords:
        return
    try:
        from airhail_server import speech
    except ImportError:
        return

    def none():
        raise ImportError("not in this test")
    monkeypatch.setattr(speech, "SpeechDetector", none)


# -- the database the server tests use -------------------------------------------------------------
# Each server a test makes gets its own throwaway schema in this database (see airhail_server/db.py).

def pytest_sessionstart(session):
    try:
        import psycopg
        from airhail_server.db import test_url
    except ImportError:
        return                                              # no server extras: no server tests
    url = test_url()
    base, name = url.rsplit("/", 1)
    try:
        with psycopg.connect(base + "/postgres", autocommit=True, connect_timeout=5) as db:
            if not db.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
                db.execute(f'CREATE DATABASE "{name}"')
        with psycopg.connect(url, autocommit=True, connect_timeout=5) as db:
            for (old,) in db.execute("SELECT nspname FROM pg_namespace WHERE nspname ~ '^(t|keep)_'").fetchall():
                db.execute(f'DROP SCHEMA "{old}" CASCADE')       # left by a run that was stopped
    except psycopg.OperationalError as e:
        raise SystemExit(f"The tests need PostgreSQL. Start it with: docker compose up -d db\n{e}")
