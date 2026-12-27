"""Apps, keys and allowed origins kept in a database, so they can be managed from the dashboard.

Keys set in `.env` (AIRHAIL_SERVER_KEYS) keep working and can't be changed here. Everything made
in the dashboard lives in this store. The rest of the server only reads `Settings.keys`,
`Settings.secrets` and `Settings.admins`, so the store keeps those three in step with the
database: a change here takes effect on the next connection, with no restart.

A signing secret has to be known to the server to check tokens, so it is stored as it is. Protect
the database file like `.env`, and keep it out of Git (the whole /data folder already is).
Dashboard passwords are different: only a slow hash is kept.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import threading
import time
from urllib.parse import urlsplit

from .auth import new_secret
from .config import Settings

MAX_ORIGINS = 20
MAX_APPS = 500
SCHEMA = """
CREATE TABLE IF NOT EXISTS apps (
  key TEXT PRIMARY KEY, name TEXT NOT NULL, origins TEXT NOT NULL, secret TEXT NOT NULL DEFAULT '',
  admin_hash TEXT NOT NULL DEFAULT '', disabled INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL, changed REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit (at REAL NOT NULL, action TEXT NOT NULL, key TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
"""


def hash_password(password: str) -> str:
    from .admin import hash_password as hash_   # admin.py imports this module
    return hash_(password)


class StoreError(ValueError):
    """Something the operator asked for that can't be done; the message says why."""


def check_origin(origin: str) -> str:
    """One allowed origin: https://app.example.com, http://localhost:3000, https://*.example.com,
    http://localhost:* or a browser extension. Never a bare "*", and never a path."""
    o = (origin or "").strip()
    if not o or o == "*":
        raise StoreError("Give the address of the app, such as https://app.example.com. A bare * would let any website use the key.")
    if re.fullmatch(r"chrome-extension://[a-p]{32}", o):
        return o
    parts = urlsplit(o)
    host = parts.netloc
    if parts.scheme not in ("http", "https") or not host or parts.path not in ("", "/") or parts.query \
            or parts.fragment or "@" in host or " " in o:
        raise StoreError(f"{o!r} isn't an address like https://app.example.com (no path, no spaces)")
    name, _, port = host.partition(":")
    if port and port != "*" and not (port.isdigit() and 0 < int(port) < 65536):
        raise StoreError(f"{o!r} has a wrong port")
    if not re.fullmatch(r"(\*\.)?[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?", name) or ".." in name:
        raise StoreError(f"{o!r} has a wrong host name")
    if name.startswith("*.") and name.count(".") < 2:
        raise StoreError(f"{o!r} would match every site of a whole top-level domain")
    if parts.scheme == "http" and name not in ("localhost", "127.0.0.1") and not name.endswith(".localhost"):
        raise StoreError(f"{o!r}: use https, except for localhost")
    return f"{parts.scheme}://{host}".lower()


def check_origins(origins) -> list[str]:
    if not isinstance(origins, list) or not origins:
        raise StoreError("Add at least one allowed address.")
    if len(origins) > MAX_ORIGINS:
        raise StoreError(f"At most {MAX_ORIGINS} addresses.")
    out: list[str] = []
    for o in origins:
        o = check_origin(str(o))
        if o not in out:
            out.append(o)
    return out


def check_name(name) -> str:
    name = " ".join(str(name or "").split())
    if not name or len(name) > 80:
        raise StoreError("Give the app a name of up to 80 characters.")
    return name


class KeyStore:
    def __init__(self, settings: Settings, file: str = ":memory:"):
        self.settings = settings
        self.fixed = set(settings.keys)               # from .env (or the development key): read-only
        self._lock = threading.Lock()
        self._db = sqlite3.connect(file, check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)
        self._load()

    # -- keeping Settings in step ------------------------------------------------
    def _load(self) -> None:
        with self._lock:
            rows = self._db.execute("SELECT * FROM apps").fetchall()
        for r in rows:
            self._apply(r)

    def _apply(self, r: sqlite3.Row) -> None:
        s, key = self.settings, r["key"]
        if key in self.fixed:
            return
        for table in (s.keys, s.secrets, s.admins):
            table.pop(key, None)
        if r["disabled"]:
            return
        s.keys[key] = json.loads(r["origins"])
        if r["secret"]:
            s.secrets[key] = r["secret"]
        if r["admin_hash"]:
            s.admins[key] = r["admin_hash"]

    def _forget(self, key: str) -> None:
        for table in (self.settings.keys, self.settings.secrets, self.settings.admins):
            table.pop(key, None)

    def _log(self, action: str, key: str, note: str = "") -> None:
        self._db.execute("INSERT INTO audit VALUES (?,?,?,?)", (time.time(), action, key, note[:200]))
        self._db.execute("DELETE FROM audit WHERE at < ?", (time.time() - 365 * 86400,))

    # -- reading ----------------------------------------------------------------
    def _row(self, key: str) -> sqlite3.Row:
        r = self._db.execute("SELECT * FROM apps WHERE key=?", (key,)).fetchone()
        if r is None:
            raise StoreError("There is no such app in the store. Keys from .env can't be changed here.")
        return r

    @staticmethod
    def _public(r: sqlite3.Row) -> dict:
        return {"key": r["key"], "name": r["name"], "origins": json.loads(r["origins"]), "source": "dashboard",
                "signed": bool(r["secret"]), "has_admin": bool(r["admin_hash"]), "disabled": bool(r["disabled"]),
                "created": r["created"], "changed": r["changed"]}

    def list(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM apps ORDER BY created").fetchall()
        s = self.settings
        out = [{"key": k, "name": k, "origins": list(o), "source": "env", "signed": k in s.secrets,
                "has_admin": k in s.admins, "disabled": False, "created": None, "changed": None}
               for k, o in s.keys.items() if k in self.fixed]
        return out + [self._public(r) for r in rows]

    def audit(self, limit: int = 30) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM audit ORDER BY at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # -- changing ---------------------------------------------------------------
    def create(self, name, origins, signed: bool = True) -> dict:
        """The new app, with its secret and dashboard password. This is the only time they are shown."""
        name, origins = check_name(name), check_origins(origins)
        if not signed and self.settings.host not in ("127.0.0.1", "localhost", "::1") \
                and not self.settings.allow_unsigned:
            raise StoreError("This server is reachable from other computers, so every key needs a signing "
                            "secret. Leave 'sign in with tokens' on.")
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:24] or "app"
        key, secret, password = f"pk_{slug}_{secrets.token_hex(4)}", (new_secret() if signed else ""), secrets.token_urlsafe(12)
        now = time.time()
        with self._lock:
            if self._db.execute("SELECT COUNT(*) FROM apps").fetchone()[0] >= MAX_APPS:
                raise StoreError(f"At most {MAX_APPS} apps.")
            self._db.execute("INSERT INTO apps VALUES (?,?,?,?,?,0,?,?)",
                             (key, name, json.dumps(origins), secret, hash_password(password), now, now))
            self._log("created", key, name)
            self._db.commit()
            self._apply(self._row(key))
        return {**self.get(key), "secret": secret, "password": password}

    def get(self, key: str) -> dict:
        with self._lock:
            return self._public(self._row(key))

    def update(self, key: str, name=None, origins=None, disabled=None) -> dict:
        with self._lock:
            r = self._row(key)
            new = {"name": check_name(name) if name is not None else r["name"],
                   "origins": json.dumps(check_origins(origins)) if origins is not None else r["origins"],
                   "disabled": int(bool(disabled)) if disabled is not None else r["disabled"]}
            self._db.execute("UPDATE apps SET name=?, origins=?, disabled=?, changed=? WHERE key=?",
                             (new["name"], new["origins"], new["disabled"], time.time(), key))
            changes = [w for w, a, b in (("renamed", r["name"], new["name"]), ("origins changed", r["origins"], new["origins"]),
                                         ("disabled" if new["disabled"] else "enabled", r["disabled"], new["disabled"]))
                       if a != b]
            self._log("updated", key, ", ".join(changes))
            self._db.commit()
            self._apply(self._row(key))
        return self.get(key)

    def rotate_secret(self, key: str) -> str:
        """A new signing secret. Tokens made with the old one stop working at once."""
        secret = new_secret()
        with self._lock:
            self._row(key)
            self._db.execute("UPDATE apps SET secret=?, changed=? WHERE key=?", (secret, time.time(), key))
            self._log("secret rotated", key)
            self._db.commit()
            self._apply(self._row(key))
        return secret

    def reset_password(self, key: str) -> str:
        password = secrets.token_urlsafe(12)
        with self._lock:
            self._row(key)
            self._db.execute("UPDATE apps SET admin_hash=?, changed=? WHERE key=?",
                             (hash_password(password), time.time(), key))
            self._log("dashboard password reset", key)
            self._db.commit()
            self._apply(self._row(key))
        return password

    def delete(self, key: str) -> None:
        with self._lock:
            r = self._row(key)
            self._db.execute("DELETE FROM apps WHERE key=?", (key,))
            self._log("deleted", key, r["name"])
            self._db.commit()
            self._forget(key)
