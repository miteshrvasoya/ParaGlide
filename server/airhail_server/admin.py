"""The AirHail team's dashboard (/admin): the operator makes apps, keys, allowed addresses and
limits, and can look at any app's numbers. Customers don't sign in here: they use the customer
portal (portal.py). The server keeps a slow hash of each password, never the password.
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

    def __init__(self, clock=time.monotonic, rate: float = 1 / 30, burst: float = 10):
        self.clock, self.rate, self.burst = clock, rate, burst
        self._open: dict[str, tuple[str, float]] = {}
        self._tries: dict[str, Bucket] = {}
        self._lock = threading.Lock()

    def may_try(self, address: str) -> bool:
        """Ten tries at once, then one every half minute."""
        with self._lock:
            if len(self._tries) > 1000:
                self._tries = {a: b for a, b in self._tries.items() if not b.full}
            bucket = self._tries.setdefault(address, Bucket(self.rate, self.burst, self.clock))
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

    def end_all(self, key: str) -> None:
        with self._lock:
            self._open = {t: v for t, v in self._open.items() if v[0] != key}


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




def same_site(request: Request) -> None:
    """Other websites may not sign anyone in or out."""
    origin = request.headers.get("origin")
    # Behind a proxy (such as `npm run dev` in portal/) the page's address arrives as X-Forwarded-Host.
    # A website can't make a visitor's browser send that header, so it can't be used to get past this.
    hosts = {request.headers.get("host"), request.headers.get("x-forwarded-host")}
    if origin and urlsplit(origin).netloc not in hosts:
        raise HTTPException(403, "wrong origin")


def add_dashboard(app: FastAPI, settings: Settings, stats: Stats, store: KeyStore | None = None) -> None:
    signed_in = SignIns()

    def operator(request: Request) -> None:
        if signed_in.key_of(request.cookies.get(COOKIE)) != OPERATOR or not settings.operator or store is None:
            raise HTTPException(401, "sign in as the operator first")

    def refuse_bad(e: StoreError):
        return HTTPException(422, str(e))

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
        if not settings.operator:
            raise HTTPException(503, "no operator has been set up on this server")
        if not signed_in.may_try(request.client.host if request.client else ""):
            raise HTTPException(429, "too many tries")
        stored = settings.operator if body.key.strip() == OPERATOR else None
        if not password_ok(body.password, stored or NOBODY) or not stored:
            raise HTTPException(403, "wrong name or password")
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
        operator(request)
        return JSONResponse({"role": "operator", "key": OPERATOR}, headers=HEADERS)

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

    @app.get("/admin/api/summary", include_in_schema=False)
    def summary(request: Request, app: str, days: int = 7, tz: int = 0):
        """The operator looking at one app's numbers. Customers use the portal."""
        operator(request)
        if days not in RANGES or not -14 * 60 <= tz <= 14 * 60:
            raise HTTPException(422, "unknown range")
        return JSONResponse({"key": app, "signed": app in settings.secrets, "on": stats.on,
                             **stats.summary(app, days, tz), "spend": stats.spend(app, days, settings.prices)}, headers=HEADERS)
