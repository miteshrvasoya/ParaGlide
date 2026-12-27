"""The database itself keeps customers apart: even a query that forgets to filter shows nothing
of another customer's. Plus the copy from the SQLite files used before."""

import json
import sqlite3

import pytest

from airhail_server.config import Settings
from airhail_server.db import Database, Error
from airhail_server.import_sqlite import run
from airhail_server.keystore import KeyStore
from airhail_server.metrics import Stats
from airhail_server.modelstore import ModelStore

A, B = "app:pk_a", "app:pk_b"


def page(label, host="shop.example"):
    return {"v": 1, "host": host, "url": "/orders", "title": "Orders", "nav_path": ["Orders"], "tables": [],
            "elements": [{"kind": "field", "label": label, "type": "text", "locators": []}]}


@pytest.fixture
def filled():
    database = Database()
    model, stats = ModelStore(database), Stats(database)
    for ws, label in ((A, "Alpha filter"), (B, "Bravo filter")):
        product = model.product_for(ws, "shop.example" if ws == A else "other.example")
        model.ingest(ws, {**page(label), "product": product})
        model.add_vocabulary(ws, product, label.split()[0])
        model.make_token(ws)
        element = model.release(product, ws)["targets"]["screens"]["orders"]["fields"]
        model.record_outcomes(ws, [(next(iter(element.values()))["element"], "{}", True)])
        stats.record(ws.removeprefix("app:"), "someone", True)
    stats.month_count("pk_a")                   # waits for the writing
    yield database
    database.drop()


TABLES = {"commands": "app", "screens": "workspace", "vocabulary": "workspace", "observations": "workspace",
          "ext_tokens": "workspace", "workspaces": "id", "releases": "workspace", "locator_outcomes": "workspace", "products": "owner_workspace"}


@pytest.mark.parametrize("table,column", TABLES.items())
def test_a_query_with_no_filter_shows_only_your_own_rows(filled, table, column):
    with filled.tx(A) as db:
        seen = {r[0].removeprefix("app:") for r in db.execute(f"SELECT {column} FROM {table}")}
    assert seen == {"pk_a"}
    with filled.tx() as db:                     # the server itself does see both
        assert len({r[0] for r in db.execute(f"SELECT {column} FROM {table}")}) == 2


def test_elements_follow_their_screen(filled):
    with filled.tx(A) as db:
        assert [r[0] for r in db.execute("SELECT label FROM elements")] == ["Alpha filter"]


def test_another_customers_rows_cannot_be_changed_or_made(filled):
    with filled.tx(A) as db:
        for table, column in TABLES.items():
            assert db.execute(f"DELETE FROM {table} WHERE {column} IN (%s, %s)", (B, "pk_b")).rowcount == 0, table
        assert db.execute("UPDATE elements SET label='taken' WHERE label='Bravo filter'").rowcount == 0
    with pytest.raises(Error):
        with filled.tx(A) as db:
            db.execute("INSERT INTO vocabulary VALUES (%s,'x','planted',0)", (B,))
    with pytest.raises(Error):
        with filled.tx(A) as db:                # nor write into what everybody shares
            db.execute("INSERT INTO screens (product, workspace, key, first_seen, last_seen) VALUES ('x','','k',0,0)")


def test_keys_and_passwords_are_out_of_reach(filled):
    for table in ("accounts", "api_keys", "organisations", "audit_log", "meta"):
        with pytest.raises(Error, match="permission denied"):
            with filled.tx(A) as db:
                db.execute(f"SELECT * FROM {table}")


def test_the_limit_to_one_customer_ends_with_its_transaction(filled):
    with filled.tx():
        with filled.tx(A) as db:
            assert db.execute("SELECT count(*) FROM screens").fetchone()[0] == 1
        with pytest.raises(Error):
            with filled.tx(A) as db:
                db.execute("SELECT * FROM accounts")
        with filled.tx() as db:
            assert db.execute("SELECT count(*) FROM screens").fetchone()[0] == 2


def test_the_old_sqlite_files_are_copied_once_and_left_alone(tmp_path):
    keys = tmp_path / "keys.db"
    old = sqlite3.connect(keys)                 # the first version, before the later columns
    old.executescript("""CREATE TABLE apps (key TEXT PRIMARY KEY, name TEXT NOT NULL, origins TEXT NOT NULL,
      secret TEXT NOT NULL DEFAULT '', admin_hash TEXT NOT NULL DEFAULT '', disabled INTEGER NOT NULL DEFAULT 0,
      created REAL NOT NULL, changed REAL NOT NULL);""")
    old.execute("INSERT INTO apps VALUES ('pk_old', 'Old app', ?, 's3cret', 'hash', 1, 1, 2)",
                (json.dumps(["https://old.example"]),))
    old.commit()
    old.close()
    before = keys.read_bytes()
    database = Database()
    assert run(database, keys, tmp_path / "none.db", tmp_path / "none.db")["apps"] == 1
    assert keys.read_bytes() == before
    settings = Settings(keys={})
    app = next(a for a in KeyStore(settings, database).list() if a["key"] == "pk_old")
    assert app["name"] == "Old app" and app["disabled"] and app["kind"] == "business" and app["signed"]
    with pytest.raises(SystemExit):
        run(database, keys, tmp_path / "none.db", tmp_path / "none.db")
    database.drop()
