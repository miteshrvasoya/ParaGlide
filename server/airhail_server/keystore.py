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
CREATE TABLE IF NOT EXISTS seen (at REAL NOT NULL, key TEXT NOT NULL, result TEXT NOT NULL, origin TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS seen_key_at ON seen (key, at);
CREATE TABLE IF NOT EXISTS described (key TEXT PRIMARY KEY, at REAL NOT NULL, origin TEXT NOT NULL, screens INTEGER NOT NULL,
  queries INTEGER NOT NULL, actions INTEGER NOT NULL, tasks INTEGER NOT NULL, searches INTEGER NOT NULL, names INTEGER NOT NULL);
"""
# Added after the first version: databases made then get these columns when they are opened.
NEW_COLUMNS = (("paused", "INTEGER NOT NULL DEFAULT 0"), ("monthly_limit", "INTEGER NOT NULL DEFAULT 0"),
               ("email", "TEXT NOT NULL DEFAULT ''"), ("owner", "TEXT NOT NULL DEFAULT ''"), ("plan", "TEXT NOT NULL DEFAULT ''"))
SIGNUP_RESERVE = 50            # apps kept free for the operator when people sign up themselves
SEEN_KEEP = 200                 # connection records kept per app
SEEN_EVERY = {"ok": 600, "other": 60}      # seconds between two records of the same kind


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


EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s.]{2,}$")


def check_email(email) -> str:
    e = str(email or "").strip().lower()
    if not EMAIL.match(e) or len(e) > 254:
        raise StoreError("Enter a valid email address.")
    return e


def check_owner(owner) -> str:
    owner = " ".join(str(owner or "").split())
    if not owner or len(owner) > 80:
        raise StoreError("Enter your name (up to 80 characters).")
    return owner


def check_password(password) -> str:
    if not isinstance(password, str) or not 10 <= len(password) <= 200:
        raise StoreError("A password needs at least 10 characters.")
    return password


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
        have = {r["name"] for r in self._db.execute("PRAGMA table_info(apps)")}
        for name, kind in NEW_COLUMNS:
            if name not in have:
                self._db.execute(f"ALTER TABLE apps ADD COLUMN {name} {kind}")
        self._db.execute("CREATE UNIQUE INDEX IF NOT EXISTS apps_email ON apps (email) WHERE email != ''")
        self._db.commit()
        self._noted: dict[tuple[str, str], float] = {}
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
        for table in (s.keys, s.secrets, s.admins, s.monthly_limits):
            table.pop(key, None)
        s.paused.discard(key)
        if r["disabled"]:
            return
        if r["paused"]:
            s.paused.add(key)
        if r["monthly_limit"]:
            s.monthly_limits[key] = r["monthly_limit"]
        s.keys[key] = json.loads(r["origins"])
        if r["secret"]:
            s.secrets[key] = r["secret"]
        if r["admin_hash"]:
            s.admins[key] = r["admin_hash"]

    def _forget(self, key: str) -> None:
        for table in (self.settings.keys, self.settings.secrets, self.settings.admins, self.settings.monthly_limits):
            table.pop(key, None)
        self.settings.paused.discard(key)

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
                "paused": bool(r["paused"]), "monthly_limit": r["monthly_limit"],
                "email": r["email"], "owner": r["owner"], "plan": r["plan"],
                "created": r["created"], "changed": r["changed"]}

    def list(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM apps ORDER BY created").fetchall()
        s = self.settings
        out = [{"key": k, "name": k, "origins": list(o), "source": "env", "signed": k in s.secrets,
                "has_admin": k in s.admins, "disabled": False, "paused": False, "monthly_limit": 0,
                "email": "", "owner": "", "plan": "", "created": None, "changed": None}
               for k, o in s.keys.items() if k in self.fixed]
        return out + [self._public(r) for r in rows]

    def audit(self, limit: int = 30, key: str | None = None) -> list[dict]:
        with self._lock:
            rows = (self._db.execute("SELECT * FROM audit WHERE key=? ORDER BY at DESC LIMIT ?", (key, limit))
                    if key else self._db.execute("SELECT * FROM audit ORDER BY at DESC LIMIT ?", (limit,))).fetchall()
        return [dict(r) for r in rows]

    # -- changing ---------------------------------------------------------------
    def create(self, name, origins, signed: bool = True, *, email: str = "", owner: str = "",
               password: str | None = None, plan: str = "", monthly_limit: int = 0, reserve: int = 0) -> dict:
        """The new app, with its secret and dashboard password. This is the only time they are shown.
        A person signing up chooses their own password (and has an email); the operator's apps get one made."""
        name, origins = check_name(name), check_origins(origins)
        email = check_email(email) if email else ""
        owner = check_owner(owner) if owner else ""
        chosen = check_password(password) if password is not None else None
        if not signed and self.settings.host not in ("127.0.0.1", "localhost", "::1") \
                and not self.settings.allow_unsigned:
            raise StoreError("This server is reachable from other computers, so every key needs a signing "
                            "secret. Leave 'sign in with tokens' on.")
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:24] or "app"
        key, secret = f"pk_{slug}_{secrets.token_hex(4)}", (new_secret() if signed else "")
        password = chosen if chosen is not None else secrets.token_urlsafe(12)
        now = time.time()
        with self._lock:
            if self._db.execute("SELECT COUNT(*) FROM apps").fetchone()[0] >= MAX_APPS - reserve:
                raise StoreError("We can't take new sign-ups right now. Please contact AirHail." if reserve
                                 else f"At most {MAX_APPS} apps.")
            if email and self._db.execute("SELECT 1 FROM apps WHERE email=?", (email,)).fetchone():
                raise StoreError("An account with this email already exists. Sign in instead.")
            self._db.execute("INSERT INTO apps (key, name, origins, secret, admin_hash, disabled, created, changed, "
                             "monthly_limit, email, owner, plan) VALUES (?,?,?,?,?,0,?,?,?,?,?,?)",
                             (key, name, json.dumps(origins), secret, hash_password(password), now, now,
                              int(monthly_limit), email, owner, plan))
            self._log("created", key, f"{name} (signed up by {email})" if email else name)
            self._db.commit()
            self._apply(self._row(key))
        return {**self.get(key), "secret": secret, "password": password}

    def get(self, key: str) -> dict:
        with self._lock:
            return self._public(self._row(key))

    def update(self, key: str, name=None, origins=None, disabled=None, monthly_limit=None, by: str = "operator") -> dict:
        with self._lock:
            r = self._row(key)
            if monthly_limit is not None and not 0 <= int(monthly_limit) <= 10_000_000:
                raise StoreError("The monthly limit is a number of commands from 0 (no limit) to 10,000,000.")
            new = {"name": check_name(name) if name is not None else r["name"],
                   "origins": json.dumps(check_origins(origins)) if origins is not None else r["origins"],
                   "disabled": int(bool(disabled)) if disabled is not None else r["disabled"],
                   "limit": int(monthly_limit) if monthly_limit is not None else r["monthly_limit"]}
            self._db.execute("UPDATE apps SET name=?, origins=?, disabled=?, monthly_limit=?, changed=? WHERE key=?",
                             (new["name"], new["origins"], new["disabled"], new["limit"], time.time(), key))
            changes = [w for w, a, b in (("renamed", r["name"], new["name"]), ("origins changed", r["origins"], new["origins"]),
                                         ("disabled" if new["disabled"] else "enabled", r["disabled"], new["disabled"]),
                                         (f"monthly limit {new['limit'] or 'removed'}", r["monthly_limit"], new["limit"]))
                       if a != b]
            self._log("updated", key, ", ".join(changes) + (f" (by {by})" if by != "operator" else ""))
            self._db.commit()
            self._apply(self._row(key))
        return self.get(key)

    def set_paused(self, key: str, paused: bool, by: str = "customer") -> dict:
        """The app's own admin switches voice off or on for all its users. Different from `disabled`,
        which is the operator turning the whole app off."""
        with self._lock:
            r = self._row(key)
            if bool(r["paused"]) != paused:
                self._db.execute("UPDATE apps SET paused=?, changed=? WHERE key=?", (int(paused), time.time(), key))
                self._log("voice paused" if paused else "voice resumed", key, f"by {by}")
                self._db.commit()
                self._apply(self._row(key))
        return self.get(key)

    def rotate_secret(self, key: str, by: str = "operator") -> str:
        """A new signing secret. Tokens made with the old one stop working at once."""
        secret = new_secret()
        with self._lock:
            self._row(key)
            self._db.execute("UPDATE apps SET secret=?, changed=? WHERE key=?", (secret, time.time(), key))
            self._log("secret rotated", key, "" if by == "operator" else f"by {by}")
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

    def key_of_email(self, email: str) -> str | None:
        """The app of the account with this email, or None."""
        with self._lock:
            r = self._db.execute("SELECT key FROM apps WHERE email=?", (str(email or "").strip().lower(),)).fetchone()
        return r["key"] if r else None

    def set_password(self, key: str, password: str, by: str = "customer") -> None:
        """The app's own admin chooses a new dashboard password."""
        check_password(password)
        with self._lock:
            self._row(key)
            self._db.execute("UPDATE apps SET admin_hash=?, changed=? WHERE key=?",
                             (hash_password(password), time.time(), key))
            self._log("dashboard password changed", key, f"by {by}")
            self._db.commit()
            self._apply(self._row(key))

    def delete(self, key: str) -> None:
        with self._lock:
            r = self._row(key)
            self._db.execute("DELETE FROM apps WHERE key=?", (key,))
            self._log("deleted", key, r["name"])
            self._db.commit()
            self._forget(key)

    # -- what the app's connections looked like, for the "is it working?" check ----------
    def record_seen(self, key: str, result: str, origin: str = "", detail: str = "") -> None:
        """A connection with this key: "ok", "bad_origin", "bad_token", "paused". Never what was said.
        Not every time: an app with a thousand users would write a thousand rows a minute."""
        now = time.time()
        gap = SEEN_EVERY["ok" if result == "ok" else "other"]
        mark = (key, f"{result}|{origin}")
        if now - self._noted.get(mark, 0) < gap:
            return
        if len(self._noted) > 5000:
            self._noted.clear()
        self._noted[mark] = now
        try:
            with self._lock:
                self._db.execute("INSERT INTO seen VALUES (?,?,?,?,?)", (now, key, result, origin[:200], detail[:200]))
                self._db.execute("DELETE FROM seen WHERE key=? AND at NOT IN "
                                 "(SELECT at FROM seen WHERE key=? ORDER BY at DESC LIMIT ?)", (key, key, SEEN_KEEP))
                self._db.commit()
        except sqlite3.Error:
            pass                            # a note about a connection must never stop the connection

    def record_described(self, key: str, origin: str, manifest: dict) -> None:
        """How much of the app the page told us about, from its latest hello."""
        counts = [sum(1 for s in manifest.get("screens", []) if not s.get("auto")), len(manifest.get("queries", [])),
                  len(manifest.get("actions", [])), len(manifest.get("tasks", [])), len(manifest.get("search", [])),
                  len(manifest.get("vocabulary") or [])]
        try:
            with self._lock:
                self._db.execute("INSERT OR REPLACE INTO described VALUES (?,?,?,?,?,?,?,?,?)",
                                 (key, time.time(), origin[:200], *counts))
                self._db.commit()
        except sqlite3.Error:
            pass

    def health(self, key: str, days: int = 7) -> dict:
        since = time.time() - days * 86400
        with self._lock:
            ok = self._db.execute("SELECT MAX(at), COUNT(*) FROM seen WHERE key=? AND result='ok' AND at>=?",
                                  (key, since)).fetchone()
            refused = self._db.execute(
                "SELECT result, origin, detail, MAX(at) AS last, COUNT(*) AS n FROM seen WHERE key=? AND result!='ok' "
                "AND at>=? GROUP BY result, origin, detail ORDER BY last DESC LIMIT 10", (key, since)).fetchall()
            d = self._db.execute("SELECT * FROM described WHERE key=?", (key,)).fetchone()
        return {"last_ok": ok[0], "ok": ok[1], "refused": [dict(r) for r in refused],
                "described": dict(d) if d else None}
