"""Apps, keys and allowed origins kept in a database, so they can be managed from the dashboard.

Keys set in `.env` (AIRHAIL_SERVER_KEYS) keep working and can't be changed here. Everything made
in the dashboard lives in this store. The rest of the server only reads `Settings.keys`,
`Settings.secrets` and `Settings.admins`, so the store keeps those three in step with the
database: a change here takes effect on the next connection, with no restart.

A signing secret has to be known to the server to check tokens, so it is stored as it is. Protect
the database and its backups like `.env`.
Dashboard passwords are different: only a slow hash is kept.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
from urllib.parse import urlsplit

from .auth import new_secret
from .config import Settings
from .db import Database, Error

MAX_ORIGINS = 20
MAX_APPS = 500
# One row per key, put together from the account, the organisation, the app and the key.
APPS = """
SELECT k.key, a.name, a.allowed_origins AS origins, k.secret, c.password_hash AS admin_hash,
       (a.disabled_at IS NOT NULL) AS disabled, o.paused, o.keep_unmet, o.monthly_limit, coalesce(c.email, '') AS email,
       (c.verified_at IS NULL) AS unverified,
       c.name AS owner, o.plan, o.kind, extract(epoch FROM a.created_at)::float8 AS created,
       extract(epoch FROM a.changed_at)::float8 AS changed, a.id AS app_id, o.id AS org_id, c.id AS account_id
FROM api_keys k
JOIN apps a ON a.id = k.app_id
JOIN organisations o ON o.id = a.org_id
JOIN memberships m ON m.org_id = o.id AND m.role = 'owner'
JOIN accounts c ON c.id = m.account_id
WHERE k.revoked_at IS NULL
"""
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


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class KeyStore:
    def __init__(self, settings: Settings, database: Database | None = None):
        self.settings = settings
        self.fixed = set(settings.keys)               # from .env (or the development key): read-only
        self._lock = threading.Lock()
        self.db = database or Database()
        self._noted: dict[tuple[str, str], float] = {}
        self._load()

    # -- keeping Settings in step ------------------------------------------------
    def _load(self) -> None:
        with self.db.tx() as db:
            rows = db.execute(APPS).fetchall()
        for r in rows:
            self._apply(r)

    def _apply(self, r) -> None:
        s, key = self.settings, r["key"]
        if key in self.fixed:
            return
        for table in (s.keys, s.secrets, s.admins, s.monthly_limits):
            table.pop(key, None)
        s.paused.discard(key)
        s.personal.discard(key)
        s.keep_unmet.discard(key)
        s.unverified.discard(key)
        if r["disabled"]:
            return
        if r["kind"] == "personal":
            s.personal.add(key)
        if r["paused"]:
            s.paused.add(key)
        if r["keep_unmet"]:
            s.keep_unmet.add(key)
        if r["unverified"]:
            s.unverified.add(key)
        if r["monthly_limit"]:
            s.monthly_limits[key] = r["monthly_limit"]
        s.keys[key] = list(r["origins"])
        if r["secret"]:
            s.secrets[key] = r["secret"]
        if r["admin_hash"]:
            s.admins[key] = r["admin_hash"]

    def _forget(self, key: str) -> None:
        for table in (self.settings.keys, self.settings.secrets, self.settings.admins, self.settings.monthly_limits):
            table.pop(key, None)
        self.settings.paused.discard(key)
        self.settings.personal.discard(key)
        self.settings.keep_unmet.discard(key)
        self.settings.unverified.discard(key)

    def _log(self, db, action: str, key: str, note: str = "") -> None:
        db.execute("INSERT INTO audit_log (app_key, action, note) VALUES (%s,%s,%s)", (key, action, note[:200]))
        db.execute("DELETE FROM audit_log WHERE at < now() - interval '365 days'")

    # -- reading ----------------------------------------------------------------
    def _row(self, db, key: str):
        r = db.execute(APPS + " AND k.key=%s", (key,)).fetchone()
        if r is None:
            raise StoreError("There is no such app in the store. Keys from .env can't be changed here.")
        return r

    @staticmethod
    def _public(r) -> dict:
        return {"key": r["key"], "name": r["name"], "origins": list(r["origins"]), "source": "dashboard",
                "signed": bool(r["secret"]), "has_admin": bool(r["admin_hash"]), "disabled": bool(r["disabled"]),
                "paused": bool(r["paused"]), "monthly_limit": r["monthly_limit"],
                "email": r["email"], "owner": r["owner"], "plan": r["plan"],
                "kind": r["kind"], "created": r["created"], "changed": r["changed"]}

    def list(self) -> list[dict]:
        with self.db.tx() as db:
            rows = db.execute(APPS + " ORDER BY a.created_at, k.key").fetchall()
        s = self.settings
        out = [{"key": k, "name": k, "origins": list(o), "source": "env", "signed": k in s.secrets,
                "has_admin": k in s.admins, "disabled": False, "paused": False, "monthly_limit": 0,
                "email": "", "owner": "", "plan": "", "kind": "business", "created": None, "changed": None}
               for k, o in s.keys.items() if k in self.fixed]
        return out + [self._public(r) for r in rows]

    def audit(self, limit: int = 30, key: str | None = None) -> list[dict]:
        where, args = ("WHERE app_key=%s ", (key,)) if key else ("", ())
        with self.db.tx() as db:
            rows = db.execute("SELECT extract(epoch FROM at)::float8 AS at, action, app_key AS key, note "
                              f"FROM audit_log {where}ORDER BY audit_log.at DESC, id DESC LIMIT %s", (*args, limit)).fetchall()
        return [dict(r) for r in rows]

    # -- changing ---------------------------------------------------------------
    def create(self, name, origins, signed: bool = True, *, email: str = "", owner: str = "",
               password: str | None = None, plan: str = "", monthly_limit: int = 0, reserve: int = 0,
               kind: str = "business", verified: bool = True) -> dict:
        """The new app, with its secret and dashboard password. This is the only time they are shown.
        A person signing up chooses their own password (and has an email); the operator's apps get one made."""
        name, origins = check_name(name), check_origins(origins)
        email = check_email(email) if email else ""
        owner = check_owner(owner) if owner else ""
        chosen = check_password(password) if password is not None else None
        # A personal account has no backend to sign tokens: its browser proves itself with the
        # extension's own token instead (session.py).
        if not signed and kind != "personal" and self.settings.host not in ("127.0.0.1", "localhost", "::1") \
                and not self.settings.allow_unsigned:
            raise StoreError("This server is reachable from other computers, so every key needs a signing "
                            "secret. Leave 'sign in with tokens' on.")
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:24] or "app"
        key, secret = f"pk_{slug}_{secrets.token_hex(4)}", (new_secret() if signed else "")
        password = chosen if chosen is not None else secrets.token_urlsafe(12)
        with self._lock:
            with self.db.tx() as db:
                if db.execute("SELECT count(*) FROM api_keys").fetchone()[0] >= MAX_APPS - reserve:
                    raise StoreError("We can't take new sign-ups right now. Please contact AirHail." if reserve
                                     else f"At most {MAX_APPS} apps.")
                if email and db.execute("SELECT 1 FROM accounts WHERE email=%s", (email,)).fetchone():
                    raise StoreError("An account with this email already exists. Sign in instead.")
                account = db.execute("INSERT INTO accounts (email, password_hash, name, verified_at) "
                                     "VALUES (%s,%s,%s, CASE WHEN %s THEN now() END) RETURNING id",
                                     (email or None, hash_password(password), owner, verified)).fetchone()[0]
                org = db.execute("INSERT INTO organisations (kind, name, plan, monthly_limit) VALUES (%s,%s,%s,%s) "
                                 "RETURNING id", (kind, name, plan, int(monthly_limit))).fetchone()[0]
                db.execute("INSERT INTO memberships (account_id, org_id) VALUES (%s,%s)", (account, org))
                app = db.execute("INSERT INTO apps (org_id, name, allowed_origins) VALUES (%s,%s,%s) RETURNING id",
                                 (org, name, origins)).fetchone()[0]
                db.execute("INSERT INTO api_keys (key, app_id, secret) VALUES (%s,%s,%s)", (key, app, secret))
                self._log(db, "created", key, f"{name} (signed up by {email})" if email else name)
                row = self._row(db, key)
            self._apply(row)
        return {**self.get(key), "secret": secret, "password": password}

    def get(self, key: str) -> dict:
        with self.db.tx() as db:
            return self._public(self._row(db, key))

    def _change(self, key: str, change) -> None:
        """`change(db, row)` in one transaction, then bring Settings up to date."""
        with self._lock:
            with self.db.tx() as db:
                change(db, self._row(db, key))
                row = self._row(db, key)
            self._apply(row)

    def update(self, key: str, name=None, origins=None, disabled=None, monthly_limit=None, by: str = "operator") -> dict:
        def change(db, r):
            if monthly_limit is not None and not 0 <= int(monthly_limit) <= 10_000_000:
                raise StoreError("The monthly limit is a number of commands from 0 (no limit) to 10,000,000.")
            new = {"name": check_name(name) if name is not None else r["name"],
                   "origins": check_origins(origins) if origins is not None else list(r["origins"]),
                   "disabled": bool(disabled) if disabled is not None else r["disabled"],
                   "limit": int(monthly_limit) if monthly_limit is not None else r["monthly_limit"]}
            db.execute("UPDATE apps SET name=%s, allowed_origins=%s, changed_at=now(), "
                       "disabled_at = CASE WHEN %s THEN coalesce(disabled_at, now()) END WHERE id=%s",
                       (new["name"], new["origins"], new["disabled"], r["app_id"]))
            db.execute("UPDATE organisations SET monthly_limit=%s WHERE id=%s", (new["limit"], r["org_id"]))
            changes = [w for w, a, b in (("renamed", r["name"], new["name"]), ("origins changed", list(r["origins"]), new["origins"]),
                                         ("disabled" if new["disabled"] else "enabled", r["disabled"], new["disabled"]),
                                         (f"monthly limit {new['limit'] or 'removed'}", r["monthly_limit"], new["limit"]))
                       if a != b]
            self._log(db, "updated", key, ", ".join(changes) + (f" (by {by})" if by != "operator" else ""))
        self._change(key, change)
        return self.get(key)

    def set_paused(self, key: str, paused: bool, by: str = "customer") -> dict:
        """The app's own admin switches voice off or on for all its users. Different from `disabled`,
        which is the operator turning the whole app off."""
        def change(db, r):
            if bool(r["paused"]) != paused:
                db.execute("UPDATE organisations SET paused=%s WHERE id=%s", (bool(paused), r["org_id"]))
                db.execute("UPDATE apps SET changed_at=now() WHERE id=%s", (r["app_id"],))
                self._log(db, "voice paused" if paused else "voice resumed", key, f"by {by}")
        self._change(key, change)
        return self.get(key)

    def set_keep_unmet(self, key: str, keep: bool, by: str = "customer") -> dict:
        """Whether the words of requests nothing could do are kept, for the report. Switching it
        off deletes what was kept."""
        def change(db, r):
            if bool(r["keep_unmet"]) != keep:
                db.execute("UPDATE organisations SET keep_unmet=%s WHERE id=%s", (bool(keep), r["org_id"]))
                if not keep:
                    db.execute("UPDATE commands SET text = NULL WHERE app=%s AND reason IN ('unable','not_understood')",
                               (key,))
                self._log(db, "keeping unmet requests" if keep else "unmet requests deleted", key, f"by {by}")
        self._change(key, change)
        return self.get(key)

    def rotate_secret(self, key: str, by: str = "operator") -> str:
        """A new signing secret. Tokens made with the old one stop working at once."""
        secret = new_secret()

        def change(db, r):
            db.execute("UPDATE api_keys SET secret=%s WHERE key=%s", (secret, key))
            db.execute("UPDATE apps SET changed_at=now() WHERE id=%s", (r["app_id"],))
            self._log(db, "secret rotated", key, "" if by == "operator" else f"by {by}")
        self._change(key, change)
        return secret

    def _new_password(self, key: str, password: str, action: str, note: str = "") -> None:
        def change(db, r):
            db.execute("UPDATE accounts SET password_hash=%s WHERE id=%s", (hash_password(password), r["account_id"]))
            db.execute("UPDATE apps SET changed_at=now() WHERE id=%s", (r["app_id"],))
            self._log(db, action, key, note)
        self._change(key, change)

    def reset_password(self, key: str) -> str:
        password = secrets.token_urlsafe(12)
        self._new_password(key, password, "dashboard password reset")
        return password

    def key_of_email(self, email: str) -> str | None:
        """The app of the account with this email, or None."""
        with self.db.tx() as db:
            r = db.execute(APPS + " AND c.email=%s ORDER BY a.created_at", (str(email or "").strip().lower(),)).fetchone()
        return r["key"] if r else None

    def set_password(self, key: str, password: str, by: str = "customer") -> None:
        """The app's own admin chooses a new dashboard password."""
        check_password(password)
        self._new_password(key, password, "dashboard password changed", f"by {by}")

    # -- links sent by email -------------------------------------------------------------
    def email_token(self, key: str, kind: str, seconds: int) -> str:
        """A one-use token for this app's owner. Making one ends the earlier ones of its kind."""
        token = secrets.token_urlsafe(32)
        with self.db.tx() as db:
            r = self._row(db, key)
            db.execute("DELETE FROM email_tokens WHERE expires < now() OR (account_id=%s AND kind=%s)",
                       (r["account_id"], kind))
            db.execute("INSERT INTO email_tokens VALUES (%s,%s,%s, now() + make_interval(secs => %s))",
                       (_digest(token), r["account_id"], kind, seconds))
        return token

    def use_email_token(self, token: str, kind: str, password: str | None = None) -> str | None:
        """The app the link was for, or None if it is used, old or made up. Following a link from
        the email also confirms the address; a reset link sets the new password."""
        if password is not None:
            check_password(password)
        with self._lock:
            with self.db.tx() as db:
                found = db.execute("DELETE FROM email_tokens WHERE hash=%s AND kind=%s AND expires > now() "
                                   "RETURNING account_id", (_digest(token), kind)).fetchone()
                r = found and db.execute(APPS + " AND c.id=%s ORDER BY a.created_at", (found[0],)).fetchone()
                if not r:
                    return None
                key = r["key"]
                db.execute("UPDATE accounts SET verified_at=coalesce(verified_at, now()) WHERE id=%s", (found[0],))
                if password is not None:
                    db.execute("UPDATE accounts SET password_hash=%s WHERE id=%s", (hash_password(password), found[0]))
                self._log(db, "password reset by email" if password is not None else "email confirmed", key)
                row = self._row(db, key)
            self._apply(row)
        return key

    def claim_warning(self, key: str, mark: str) -> str:
        """The owner's email if this warning is now ours to send; "" if it, or a higher one, went
        already, or they have no confirmed address."""
        with self.db.tx() as db:
            r = self._row(db, key)
            if not r["email"] or r["unverified"]:
                return ""
            done = db.execute("UPDATE organisations SET limit_warned=%s WHERE id=%s AND limit_warned < %s",
                              (mark, r["org_id"], mark)).rowcount
        return r["email"] if done else ""

    def activity(self, key: str) -> list[dict]:
        return self.audit(10_000, key)

    def erase(self, key: str) -> None:
        """The customer deletes their account: it goes, and so does the record of it, which
        holds their name and email. One line with the key alone remains."""
        with self._lock:
            with self.db.tx() as db:
                r = self._row(db, key)
                db.execute("DELETE FROM organisations WHERE id=%s", (r["org_id"],))
                db.execute("DELETE FROM accounts WHERE id=%s AND NOT EXISTS "
                           "(SELECT 1 FROM memberships WHERE account_id=%s)", (r["account_id"], r["account_id"]))
                db.execute("DELETE FROM audit_log WHERE app_key=%s", (key,))
                self._log(db, "deleted by customer", key)
            self._forget(key)

    def delete(self, key: str) -> None:
        with self._lock:
            with self.db.tx() as db:
                r = self._row(db, key)
                db.execute("DELETE FROM organisations WHERE id=%s", (r["org_id"],))     # apps and keys go with it
                db.execute("DELETE FROM accounts WHERE id=%s AND NOT EXISTS "
                           "(SELECT 1 FROM memberships WHERE account_id=%s)", (r["account_id"], r["account_id"]))
                self._log(db, "deleted", key, r["name"])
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
            with self.db.tx() as db:
                db.execute("INSERT INTO connection_log (key, result, origin, detail) SELECT %s,%s,%s,%s "
                           "WHERE EXISTS (SELECT 1 FROM api_keys WHERE key=%s)", (key, result, origin[:200], detail[:200], key))
                db.execute("DELETE FROM connection_log WHERE key=%s AND ctid NOT IN "
                           "(SELECT ctid FROM connection_log WHERE key=%s ORDER BY at DESC LIMIT %s)", (key, key, SEEN_KEEP))
        except (Error, RuntimeError):
            pass                            # a note about a connection must never stop the connection

    def record_described(self, key: str, origin: str, manifest: dict) -> None:
        """How much of the app the page told us about, from its latest hello."""
        counts = [sum(1 for s in manifest.get("screens", []) if not s.get("auto")), len(manifest.get("queries", [])),
                  len(manifest.get("actions", [])), len(manifest.get("tasks", [])), len(manifest.get("search", [])),
                  len(manifest.get("vocabulary") or [])]
        try:
            with self.db.tx() as db:
                db.execute("INSERT INTO app_manifests (key, origin, screens, queries, actions, tasks, searches, names) "
                           "SELECT %s,%s,%s,%s,%s,%s,%s,%s WHERE EXISTS (SELECT 1 FROM api_keys WHERE key=%s) "
                           "ON CONFLICT (key) DO UPDATE SET at=now(), origin=excluded.origin, screens=excluded.screens, "
                           "queries=excluded.queries, actions=excluded.actions, tasks=excluded.tasks, "
                           "searches=excluded.searches, names=excluded.names", (key, origin[:200], *counts, key))
        except (Error, RuntimeError):
            pass

    def health(self, key: str, days: int = 7) -> dict:
        since = time.time() - days * 86400
        with self.db.tx() as db:
            ok = db.execute("SELECT extract(epoch FROM max(at))::float8, count(*) FROM connection_log "
                            "WHERE key=%s AND result='ok' AND at>=to_timestamp(%s)", (key, since)).fetchone()
            refused = db.execute(
                "SELECT result, origin, detail, extract(epoch FROM max(at))::float8 AS last, count(*) AS n "
                "FROM connection_log WHERE key=%s AND result!='ok' AND at>=to_timestamp(%s) "
                "GROUP BY result, origin, detail ORDER BY last DESC LIMIT 10", (key, since)).fetchall()
            d = db.execute("SELECT key, extract(epoch FROM at)::float8 AS at, origin, screens, queries, actions, "
                           "tasks, searches, names FROM app_manifests WHERE key=%s", (key,)).fetchone()
        return {"last_ok": ok[0], "ok": ok[1], "refused": [dict(r) for r in refused],
                "described": dict(d) if d else None}
