"""PostgreSQL: connections, migrations and keeping one customer's rows from another.

A `Database` is one schema in one database. Every operation runs in its own transaction:

    with database.tx() as db:                      # the server itself: sees everything
    with database.tx("app:pk_acme_1") as db:       # for one customer: the database hides the rest

The second form switches to the `airhail_tenant` role, which row-level security applies to
(migration 0004). A query that forgets its `WHERE workspace = ...` still returns only that
customer's rows.

`Database()` without a URL is a throwaway schema, removed when the program ends. Tests use it.
"""

from __future__ import annotations

import atexit
import os
import queue
import re
import secrets
import threading
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg import sql

LOCAL_URL = "postgresql://airhail:airhail-local-only@127.0.0.1:54330/airhail"       # docker-compose.yml
MIGRATIONS = Path(__file__).with_name("migrations")
MAX_CONNECTIONS = 10                      # per database URL, in one server process
TENANT_ROLE = "airhail_tenant"
Error = psycopg.Error


class Unavailable(RuntimeError):
    pass


class Row(dict):
    """A result row read by column name or by position."""

    def __getitem__(self, key):
        return list(self.values())[key] if isinstance(key, int) else dict.__getitem__(self, key)


def _rows(cursor):
    names = [c.name for c in cursor.description or ()]
    return lambda values: Row(zip(names, values))


def _clean(value):
    """PostgreSQL text can't hold a NUL character, and a browser can send one."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


class _Connection:
    def __init__(self, raw: psycopg.Connection):
        self.raw = raw

    def execute(self, query: str, params: tuple = ()):
        return self.raw.execute(query, [_clean(p) for p in params] or None)


class _Pool:
    def __init__(self, url: str):
        self.url = url
        self.idle: queue.LifoQueue = queue.LifoQueue()
        self.room = threading.BoundedSemaphore(MAX_CONNECTIONS)

    def take(self) -> psycopg.Connection:
        self.room.acquire()
        try:
            while True:
                try:
                    conn = self.idle.get_nowait()
                except queue.Empty:
                    return psycopg.connect(self.url, autocommit=True, row_factory=_rows, connect_timeout=5)
                if not conn.closed and not conn.broken:
                    return conn
        except BaseException:
            self.room.release()
            raise

    def give(self, conn: psycopg.Connection) -> None:
        if not conn.closed and not conn.broken:
            self.idle.put(conn)
        self.room.release()


_pools: dict[str, _Pool] = {}
_pools_lock = threading.Lock()
_temporary: list["Database"] = []


def _pool(url: str) -> _Pool:
    with _pools_lock:
        return _pools.setdefault(url, _Pool(url))


def test_url() -> str:
    return os.environ.get("AIRHAIL_TEST_DATABASE_URL") or LOCAL_URL + "_test"


class Database:
    def __init__(self, url: str = "", schema: str = ""):
        self.temporary = not url and not schema
        self.url = url or test_url()
        self.schema = schema or (f"t_{os.getpid()}_{secrets.token_hex(5)}" if self.temporary else "public")
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", self.schema):
            raise ValueError("a schema name is lower-case letters, digits and _")
        self._pool = _pool(self.url)
        self._here = threading.local()
        self._ready = False
        self._migrating = threading.Lock()

    # -- transactions --------------------------------------------------------------------------
    @contextmanager
    def tx(self, workspace: str | None = None):
        """One transaction. Inside another one on the same thread it joins it."""
        self.migrate()
        outer = getattr(self._here, "conn", None)
        if outer is not None:
            with outer.raw.transaction():
                before = self._here.workspace
                if workspace is not None and workspace != before:
                    self._scope(outer, workspace)
                    yield outer
                    self._scope(outer, before)          # on an error the savepoint puts it back
                else:
                    yield outer
            return
        with self._connection() as conn:
            with conn.raw.transaction():
                conn.execute("SELECT set_config('search_path', %s, true)", (self.schema,))
                if workspace is not None:
                    self._scope(conn, workspace)
                self._here.conn, self._here.workspace = conn, workspace
                try:
                    yield conn
                finally:
                    self._here.conn = self._here.workspace = None

    def _scope(self, conn: _Connection, workspace: str | None) -> None:
        if workspace is None:
            conn.execute("RESET ROLE")
        else:
            conn.execute(f"SET LOCAL ROLE {TENANT_ROLE}")
        conn.execute("SELECT set_config('airhail.workspace', %s, true)", (workspace or "",))
        self._here.workspace = workspace

    @contextmanager
    def _connection(self):
        try:
            raw = self._pool.take()
        except psycopg.OperationalError as e:
            raise Unavailable(
                "AirHail can't reach its database. For local development start it with "
                "'docker compose up -d db', or set AIRHAIL_DATABASE_URL."
            ) from e
        try:
            yield _Connection(raw)
        finally:
            self._pool.give(raw)

    # -- the schema ----------------------------------------------------------------------------
    def migrate(self) -> list[str]:
        """Apply the migrations that haven't run yet. Returns their names."""
        if self._ready:
            return []
        with self._migrating:
            if self._ready:
                return []
            applied = []
            with self._connection() as conn, conn.raw.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(727274)")     # one server at a time
                conn.raw.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(self.schema)))
                if self.temporary:
                    _temporary.append(self)
                conn.execute("SELECT set_config('search_path', %s, true)", (self.schema,))
                conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations "
                             "(name text PRIMARY KEY, at timestamptz NOT NULL DEFAULT now())")
                done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations")}
                for file in sorted(MIGRATIONS.glob("*.sql")):
                    if file.name not in done:
                        conn.raw.execute(file.read_text(encoding="utf-8"))
                        conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (file.name,))
                        applied.append(file.name)
            self._ready = True
            return applied

    def drop(self) -> None:
        with self._connection() as conn:
            conn.raw.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))
        self._ready = False

    def dump(self) -> str:
        """Every row of every table as text, so a test can check what was never stored."""
        with self.tx() as db:
            tables = [r[0] for r in db.execute("SELECT tablename FROM pg_tables WHERE schemaname=%s", (self.schema,))]
            return "\n".join(f"{t}: {r[0]}" for t in tables for r in db.execute(f'SELECT x::text FROM "{t}" x'))


@atexit.register
def _drop_temporary() -> None:
    for database in _temporary:
        try:
            database.drop()
        except Exception:
            pass                        # the test run cleans up leftovers when it starts
