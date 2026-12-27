"""The admin dashboard: how voice commands are doing in one app.

Each app key has its own admin password, and a sign-in only ever sees that key's numbers. The
server keeps a slow hash of the password, never the password.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .config import Settings
from .keystore import KeyStore, StoreError
from .limits import Bucket
from .metrics import RANGES, Stats

PAGES = Path(__file__).with_name("dashboard")
COOKIE = "airhail_admin"
OPERATOR = "operator"               # sign in with this instead of an app key to manage apps
LASTS = 12 * 3600                   # seconds a sign-in is good for
ROUNDS = 600_000
# Nobody's password: checked for unknown keys, so refusing them takes as long.
NOBODY = f"pbkdf2:{ROUNDS}:{'A' * 22}:{'A' * 43}"
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                               "connect-src 'self'; img-src 'self' data:; form-action 'none'; "
                               "base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


def hash_password(password: str, rounds: int = ROUNDS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return ":".join(["pbkdf2", str(rounds), *(base64.urlsafe_b64encode(b).rstrip(b"=").decode()
                                              for b in (salt, digest))])


def parse_hash(text: str) -> tuple[int, bytes, bytes]:
    """ValueError if it isn't one of ours."""
    kind, rounds, salt, digest = text.split(":")
    salt, digest = (base64.urlsafe_b64decode(x + "=" * (-len(x) % 4)) for x in (salt, digest))
    if kind != "pbkdf2" or not 0 < int(rounds) <= 10_000_000 or len(salt) < 16 or len(digest) != 32:
        raise ValueError("not a password hash")
    return int(rounds), salt, digest


def password_ok(password: str, stored: str) -> bool:
    rounds, salt, digest = parse_hash(stored)
    return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds), digest)


class SignIns:
    """Who is signed in. Kept in memory: restarting the server signs everyone out."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._open: dict[str, tuple[str, float]] = {}
        self._tries: dict[str, Bucket] = {}
        self._lock = threading.Lock()

    def may_try(self, address: str) -> bool:
        """Ten tries at once, then one every half minute."""
        with self._lock:
            if len(self._tries) > 1000:
                self._tries = {a: b for a, b in self._tries.items() if not b.full}
            bucket = self._tries.setdefault(address, Bucket(1 / 30, 10, self.clock))
            return bucket.take()

    def start(self, key: str) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            now = self.clock()
            self._open = {t: v for t, v in self._open.items() if v[1] > now}
            self._open[token] = (key, now + LASTS)
        return token

    def key_of(self, token: str | None) -> str | None:
        with self._lock:
            key, until = self._open.get(token or "", (None, 0))
            return key if until > self.clock() else None

    def end(self, token: str | None) -> None:
        with self._lock:
            self._open.pop(token or "", None)


class SignIn(BaseModel):
    key: str = Field(max_length=200)
    password: str = Field(max_length=200)


class NewApp(BaseModel):
    name: str = Field(max_length=200)
    origins: list[str] = Field(max_length=50)
    signed: bool = True


class AppChanges(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    origins: list[str] | None = Field(default=None, max_length=50)
    disabled: bool | None = None
    monthly_limit: int | None = Field(default=None, ge=0, le=10_000_000)


class Confirm(BaseModel):
    password: str = Field(max_length=200)


class MyOrigins(Confirm):
    origins: list[str] = Field(max_length=50)


class Voice(BaseModel):
    on: bool


def add_dashboard(app: FastAPI, settings: Settings, stats: Stats, store: KeyStore | None = None) -> None:
    signed_in = SignIns()

    def who(request: Request) -> str:
        key = signed_in.key_of(request.cookies.get(COOKIE))
        if key is None or key not in settings.admins:
            raise HTTPException(401, "sign in first")
        return key

    def operator(request: Request) -> None:
        if signed_in.key_of(request.cookies.get(COOKIE)) != OPERATOR or not settings.operator or store is None:
            raise HTTPException(401, "sign in as the operator first")

    def refuse_bad(e: StoreError):
        return HTTPException(422, str(e))

    def same_site(request: Request) -> None:
        """Other websites may not sign anyone in or out."""
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            raise HTTPException(403, "wrong origin")

    @app.get("/admin", include_in_schema=False)
    def page():
        return FileResponse(PAGES / "index.html", headers=HEADERS)

    @app.get("/admin/{name}", include_in_schema=False)
    def part(name: str):
        if name not in ("dashboard.js", "dashboard.css"):
            raise HTTPException(404)
        return FileResponse(PAGES / name, headers=HEADERS)

    @app.post("/admin/api/sign-in", include_in_schema=False)
    def sign_in(body: SignIn, request: Request):
        same_site(request)
        if not settings.admins and not settings.operator:
            raise HTTPException(503, "no admin has been set up on this server")
        if not signed_in.may_try(request.client.host if request.client else ""):
            raise HTTPException(429, "too many tries")
        stored = settings.operator if body.key.strip() == OPERATOR else settings.admins.get(body.key.strip())
        if not password_ok(body.password, stored or NOBODY) or not stored:
            raise HTTPException(403, "wrong key or password")
        answer = JSONResponse({"ok": True}, headers=HEADERS)
        secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        answer.set_cookie(COOKIE, signed_in.start(body.key.strip()), max_age=LASTS, path="/admin",
                          httponly=True, samesite="strict", secure=secure)
        return answer

    @app.post("/admin/api/sign-out", include_in_schema=False)
    def sign_out(request: Request):
        same_site(request)
        signed_in.end(request.cookies.get(COOKIE))
        answer = JSONResponse({"ok": True}, headers=HEADERS)
        answer.delete_cookie(COOKIE, path="/admin")
        return answer

    @app.get("/admin/api/me", include_in_schema=False)
    def me(request: Request):
        key = signed_in.key_of(request.cookies.get(COOKIE))
        if key is None or not (key == OPERATOR and settings.operator or key in settings.admins):
            raise HTTPException(401, "sign in first")
        return JSONResponse({"role": "operator" if key == OPERATOR else "app", "key": key}, headers=HEADERS)

    # -- apps and keys: the operator only ------------------------------------------
    @app.get("/admin/api/apps", include_in_schema=False)
    def apps(request: Request):
        operator(request)
        return JSONResponse({"apps": store.list(), "changes": store.audit(),
                             "local": settings.host in ("127.0.0.1", "localhost", "::1")}, headers=HEADERS)

    @app.post("/admin/api/apps", include_in_schema=False)
    def create_app_(body: NewApp, request: Request):
        same_site(request)
        operator(request)
        try:
            return JSONResponse(store.create(body.name, body.origins, body.signed), headers=HEADERS)
        except StoreError as e:
            raise refuse_bad(e) from None

    @app.patch("/admin/api/apps/{key}", include_in_schema=False)
    def change_app(key: str, body: AppChanges, request: Request):
        same_site(request)
        operator(request)
        try:
            return JSONResponse(store.update(key, body.name, body.origins, body.disabled, body.monthly_limit),
                                headers=HEADERS)
        except StoreError as e:
            raise refuse_bad(e) from None

    @app.post("/admin/api/apps/{key}/rotate-secret", include_in_schema=False)
    def rotate(key: str, request: Request):
        same_site(request)
        operator(request)
        try:
            return JSONResponse({"secret": store.rotate_secret(key)}, headers=HEADERS)
        except StoreError as e:
            raise refuse_bad(e) from None

    @app.post("/admin/api/apps/{key}/reset-password", include_in_schema=False)
    def reset(key: str, request: Request):
        same_site(request)
        operator(request)
        try:
            return JSONResponse({"password": store.reset_password(key)}, headers=HEADERS)
        except StoreError as e:
            raise refuse_bad(e) from None

    @app.delete("/admin/api/apps/{key}", include_in_schema=False)
    def remove(key: str, request: Request):
        same_site(request)
        operator(request)
        try:
            store.delete(key)
        except StoreError as e:
            raise refuse_bad(e) from None
        return JSONResponse({"ok": True}, headers=HEADERS)

    # -- an app's own admin: its setup, its connection check, its voice switch -----------
    def mine(request: Request) -> tuple[str, dict]:
        """The signed-in app, and its entry in the store. Apps set in .env are read-only here."""
        key = who(request)
        if store is None:
            raise HTTPException(409, "apps are not managed on this server")
        try:
            return key, store.get(key)
        except StoreError:
            raise HTTPException(409, "This app's settings are in the server's .env. Ask whoever runs the server to change them.") from None

    def again(request: Request, key: str, password: str) -> None:
        """Changes that could lock people out or leak a secret need the password again."""
        if not signed_in.may_try(request.client.host if request.client else ""):
            raise HTTPException(429, "too many tries")
        stored = settings.admins.get(key)
        if not stored or not password_ok(password, stored):
            raise HTTPException(403, "That password isn't right.")

    def checks(key: str, a: dict) -> list[dict]:
        """What the customer should look at, in the order they would do it. state: ok, todo, wrong."""
        h = store.health(key)
        out = []
        seen = h["last_ok"]
        if seen:
            out.append({"id": "connected", "state": "ok", "title": "A page connected with this key",
                        "detail": f"Last seen {date_text(seen)}."})
        else:
            bad = next((r for r in h["refused"] if r["result"] == "bad_origin"), None)
            out.append({"id": "connected", "state": "wrong" if bad else "todo", "title": "A page connected with this key",
                        "detail": (f"A page at {bad['origin'] or 'an unknown address'} tried and was refused: add that address "
                                   "to the allowed addresses below.") if bad else
                        "No page has connected in the last 7 days. Add the SDK with your key to a page and open it."})
        if a["signed"]:
            token = next((r for r in h["refused"] if r["result"] == "bad_token"), None)
            out.append({"id": "tokens", "state": "wrong" if token and not seen else "ok" if seen else "todo",
                        "title": "Your backend signs sign-in tokens correctly",
                        "detail": (f"A token was refused: {token['detail']}. Check the secret, the app key in `aud` and the expiry."
                                   if token else "Pages with a valid token connect." if seen
                                   else "Not tested yet: your backend signs a token for each user and the page passes it as getToken.")})
        d = h["described"]
        told = d and (d["screens"] + d["queries"] + d["actions"] + d["tasks"] + d["searches"])
        out.append({"id": "described", "state": "ok" if told else "todo", "title": "Your app told AirHail what it can do",
                    "detail": (f"{d['screens']} screens, {d['queries']} questions, {d['actions']} actions, {d['tasks']} tasks, "
                               f"{d['searches']} searches." if told else
                               "Nothing is registered yet, so AirHail can only read your menus. Register your main screens and questions.")})
        out.append({"id": "names", "state": "ok" if d and d["names"] else "todo", "title": "Names are supplied for speech",
                    "detail": (f"{d['names']} names (customers, products, cities).") if d and d["names"] else
                    "Give the names people say (customers, products, cities) as `vocabulary`. Words not on the list are checked with the person first."})
        worked = stats.summary(key, 90)["totals"]["worked"] if stats.on else 0
        out.append({"id": "worked", "state": "ok" if worked else "todo", "title": "A voice command worked",
                    "detail": f"{worked:,} commands have worked." if worked else "Say or type a command in your page to try it."})
        return out

    def date_text(at: float) -> str:
        ago = time.time() - at
        return "just now" if ago < 90 else f"{int(ago // 60)} minutes ago" if ago < 3600 else \
            f"{int(ago // 3600)} hours ago" if ago < 86400 else f"{int(ago // 86400)} days ago"

    @app.get("/admin/api/my/app", include_in_schema=False)
    def my_app(request: Request):
        key = who(request)
        try:
            a = store.get(key) if store else None
        except StoreError:
            a = None
        base = a or {"key": key, "name": key, "origins": settings.keys.get(key, []), "signed": key in settings.secrets,
                     "paused": False, "disabled": False, "monthly_limit": 0, "created": None}
        limit = base["monthly_limit"]
        return JSONResponse({**base, "source": "dashboard" if a else "env", "used_this_month": stats.month_count(key) if stats.on else None,
                             "checks": checks(key, base) if store else [], "changes": store.audit(20, key) if a else []},
                            headers=HEADERS)

    @app.patch("/admin/api/my/origins", include_in_schema=False)
    def my_origins(body: MyOrigins, request: Request):
        same_site(request)
        key, _ = mine(request)
        again(request, key, body.password)
        try:
            return JSONResponse(store.update(key, origins=body.origins, by="customer"), headers=HEADERS)
        except StoreError as e:
            raise refuse_bad(e) from None

    @app.post("/admin/api/my/rotate-secret", include_in_schema=False)
    def my_rotate(body: Confirm, request: Request):
        same_site(request)
        key, a = mine(request)
        if not a["signed"]:
            raise HTTPException(409, "This app doesn't use sign-in tokens, so it has no secret.")
        again(request, key, body.password)
        return JSONResponse({"secret": store.rotate_secret(key, by="customer")}, headers=HEADERS)

    @app.post("/admin/api/my/voice", include_in_schema=False)
    def my_voice(body: Voice, request: Request):
        same_site(request)
        key, _ = mine(request)
        return JSONResponse(store.set_paused(key, not body.on), headers=HEADERS)

    @app.get("/admin/api/summary", include_in_schema=False)
    def summary(request: Request, days: int = 7, tz: int = 0, app: str = ""):
        if app:                                    # the operator looking at one app's numbers
            operator(request)
            key = app
        else:
            key = who(request)
        if days not in RANGES or not -14 * 60 <= tz <= 14 * 60:
            raise HTTPException(422, "unknown range")
        return JSONResponse({"key": key, "signed": key in settings.secrets, "on": stats.on,
                             **stats.summary(key, days, tz)}, headers=HEADERS)
