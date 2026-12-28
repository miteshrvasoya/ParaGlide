"""The customer portal's API (/portal/api): what a company that uses AirHail sees and does.

A customer signs in with their app key and dashboard password and only ever reaches their own
app. The AirHail team's dashboard (admin.py) is a separate place with a separate sign-in: this
one never accepts the operator, and that one never accepts a customer.

The pages are a Next.js app (/portal, built from the portal/ folder).
"""

from __future__ import annotations

import csv
import io
import json
import re
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.staticfiles import StaticFiles

from . import sample
from .config import EXTENSION
from .admin import HEADERS, LASTS, NOBODY, OPERATOR, SignIn, SignIns, password_ok, same_site
from .config import Settings
from .mail import Mail
from .keystore import SIGNUP_RESERVE, KeyStore, StoreError, check_email
from .metrics import RANGES, TEXT_DAYS, Stats

COOKIE = "airhail_portal"
SITE = Path(__file__).resolve().parents[2] / "portal" / "out"
# Next.js writes its start-up data into the page, so scripts can't be limited to files only.
PAGE_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' data:; connect-src 'self'; form-action 'self'; base-uri 'none'; "
                               "frame-ancestors 'none'; object-src 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}


NEXT_DATA = re.compile(r"^(?P<folder>(?:[^/]+/)*)(?P<name>__next\.[^./]+)\.(?P<rest>[^/]+)\.txt$")


class Confirm(BaseModel):
    password: str = Field(max_length=200)


class MyOrigins(Confirm):
    origins: list[str] = Field(max_length=50)


class SignUp(BaseModel):
    kind: str = Field(default="business", pattern="^(business|personal)$")
    owner: str = Field(max_length=200)
    email: str = Field(max_length=300)
    name: str = Field(default="", max_length=200)      # the company or app (business only)
    password: str = Field(max_length=200)
    origins: list[str] = Field(default_factory=list, max_length=50)
    signed: bool = True


class PortalSignIn(SignIn):
    kind: str = Field(default="", pattern="^(business|personal|)$")     # which sign-in page they used


class Voice(BaseModel):
    on: bool


class Attempt(BaseModel):
    text: str = Field(max_length=200)


class KeepUnmet(BaseModel):
    keep: bool


class Routine(BaseModel):
    id: int | None = None
    phrase: str = Field(max_length=200)
    steps: list[str] = Field(max_length=20)


class RoutineId(BaseModel):
    id: int


class NewPassword(Confirm):
    new_password: str = Field(max_length=200)


class Forgot(BaseModel):
    email: str = Field(max_length=300)


class Token(BaseModel):
    token: str = Field(max_length=200)


class Reset(Token):
    password: str = Field(max_length=200)


class Pages(StaticFiles):
    """The built portal, with security headers. Pages are never cached, so a new build shows at once."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 404 and (flat := NEXT_DATA.match(path.replace("\\", "/"))):
            # Next.js asks for "a/__next.x.a.__PAGE__.txt" but exports "a/__next.x/a/__PAGE__.txt".
            nested = f"{flat['folder']}{flat['name']}/{flat['rest'].replace('.', '/')}.txt"
            response = await super().get_response(nested, scope)
        for k, v in PAGE_HEADERS.items():
            response.headers[k] = v
        if path.endswith(".html") or path in ("", "."):
            response.headers["Cache-Control"] = "no-store"
        return response


def add_portal(app: FastAPI, settings: Settings, stats: Stats, store: KeyStore | None = None, model=None,
               mail: Mail | None = None, routines=None) -> None:
    signed_in = SignIns()
    signing_up = SignIns(rate=1 / 900, burst=5)        # five new accounts from one address, then one every 15 minutes

    mail = mail or Mail(settings)
    mailing = SignIns(rate=1 / 300, burst=5)           # emails asked for from one address

    def may_mail(request: Request) -> None:
        if not mailing.may_try(request.client.host if request.client else ""):
            raise HTTPException(429, "too many tries")

    def confirmation(key: str, email: str) -> None:
        link = mail.link("verify", store.email_token(key, "verify", 2 * 86400))
        mail.send(email, "Confirm your email for AirHail",
                  f"Open this link to confirm your email address. It works once, for two days.\n\n{link}\n\n"
                  "If you didn't make an AirHail account, ignore this email.\n")

    def who(request: Request) -> str:
        key = signed_in.key_of(request.cookies.get(COOKIE))
        if key is None or key not in settings.admins:
            raise HTTPException(401, "sign in first")
        return key

    def entry(key: str) -> dict | None:
        """The app in the key store, or None for one set in the server's .env (read-only)."""
        try:
            return store.get(key) if store else None
        except StoreError:
            return None

    def kind_of(key: str) -> str:
        return "personal" if key in settings.personal else "business"

    def business(request: Request) -> tuple[str, dict]:
        key, a = mine(request)
        if kind_of(key) != "business":
            raise HTTPException(403, "That is a setting for business accounts.")
        return key, a

    def mine(request: Request) -> tuple[str, dict]:
        key = who(request)
        a = entry(key)
        if a is None:
            raise HTTPException(409, "This app's settings are in the server's .env. Ask whoever runs the server to change them.")
        return key, a

    def again(request: Request, key: str, password: str) -> None:
        """Changes that could lock people out or leak a secret need the password again."""
        if not signed_in.may_try(request.client.host if request.client else ""):
            raise HTTPException(429, "too many tries")
        stored = settings.admins.get(key)
        if not stored or not password_ok(password, stored):
            raise HTTPException(403, "That password isn't right.")

    def ago(at: float) -> str:
        d = time.time() - at
        return "just now" if d < 90 else f"{int(d // 60)} minutes ago" if d < 3600 else \
            f"{int(d // 3600)} hours ago" if d < 86400 else f"{int(d // 86400)} days ago"

    def checks(key: str, a: dict) -> list[dict]:
        """What to look at, in the order a customer would do it. state: ok, todo or wrong."""
        h = store.health(key) if store else {"last_ok": None, "ok": 0, "refused": [], "described": None}
        seen, out = h["last_ok"], []
        if seen:
            out.append({"id": "connected", "state": "ok", "title": "A page connected with this key",
                        "detail": f"Last seen {ago(seen)}."})
        else:
            bad = next((r for r in h["refused"] if r["result"] == "bad_origin"), None)
            out.append({"id": "connected", "state": "wrong" if bad else "todo", "title": "A page connected with this key",
                        "detail": (f"A page at {bad['origin'] or 'an unknown address'} tried and was refused. Add that address "
                                   "to the allowed addresses in Settings.") if bad else
                        "No page has connected in the last 7 days. Add the SDK with your key to a page and open it."})
        if a["signed"]:
            token = next((r for r in h["refused"] if r["result"] == "bad_token"), None)
            out.append({"id": "tokens", "state": "wrong" if token and not seen else "ok" if seen else "todo",
                        "title": "Your backend signs sign-in tokens correctly",
                        "detail": (f"A token was refused: {token['detail']}. Check the secret, the app key in the aud claim and the expiry."
                                   if token else "Pages with a valid token connect." if seen
                                   else "Not tested yet: your backend signs a token for each user and the page passes it as getToken.")})
        d = h["described"]
        told = d and (d["screens"] + d["queries"] + d["actions"] + d["tasks"] + d["searches"])
        out.append({"id": "described", "state": "ok" if told else "todo", "title": "Your app told AirHail what it can do",
                    "detail": (f"{d['screens']} screens, {d['queries']} questions, {d['actions']} actions, {d['tasks']} tasks, "
                               f"{d['searches']} searches." if told else
                               "Nothing is registered yet, so AirHail can only read your menus. Register your main screens and questions.")})
        out.append({"id": "names", "state": "ok" if d and d["names"] else "todo", "title": "Names are supplied for speech",
                    "detail": (f"{d['names']} names (customers, products, cities)." if d and d["names"] else
                               "Give the names people say (customers, products, cities) as vocabulary. "
                               "Words not on the list are checked with the person first.")})
        worked = stats.summary(key, 90)["totals"]["worked"] if stats.on else 0
        out.append({"id": "worked", "state": "ok" if worked else "todo", "title": "A voice command worked",
                    "detail": f"{worked:,} commands have worked in the last 90 days." if worked else "Say or type a command in your page to try it."})
        return out

    # -- making an account -------------------------------------------------------------
    @app.get("/portal/api/config", include_in_schema=False)
    def config():
        return JSONResponse({"signup": bool(settings.signup and store), "free_limit": settings.free_limit,
                             "kinds": ["business", "personal"], "email": bool(mail.on and store),     # so a newer page can tell an older server
                             "may_skip_tokens": settings.host in ("127.0.0.1", "localhost", "::1") or settings.allow_unsigned},
                            headers=HEADERS)

    @app.post("/portal/api/sign-up", include_in_schema=False)
    def sign_up(body: SignUp, request: Request):
        same_site(request)
        if not (settings.signup and store):
            raise HTTPException(403, "Sign-up isn't open on this server. Ask your AirHail contact for an account.")
        if not signing_up.may_try(request.client.host if request.client else ""):
            raise HTTPException(429, "Too many sign-ups from this address. Try again later.")
        try:
            me_ = body.kind == "personal"            # a person with the extension: no app, no secret
            made = store.create(body.owner if me_ else body.name, [EXTENSION] if me_ else body.origins,
                                False if me_ else body.signed, email=check_email(body.email), owner=body.owner,
                                password=body.password, verified=not mail.on, plan="free" if settings.free_limit else "",
                                monthly_limit=settings.free_limit, reserve=SIGNUP_RESERVE, kind=body.kind)
        except StoreError as e:
            raise HTTPException(409 if "already exists" in str(e) else 422, str(e)) from None
        if mail.on:
            confirmation(made["key"], made["email"])
        answer = JSONResponse({"key": made["key"], "name": made["name"], "secret": made["secret"],
                               "signed": made["signed"], "kind": body.kind, "free_limit": settings.free_limit}, headers=HEADERS)
        secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        answer.set_cookie(COOKIE, signed_in.start(made["key"]), max_age=LASTS, path="/portal",
                          httponly=True, samesite="strict", secure=secure)
        return answer

    # -- signing in ------------------------------------------------------------------
    @app.post("/portal/api/sign-in", include_in_schema=False)
    def sign_in(body: PortalSignIn, request: Request):
        same_site(request)
        if not settings.admins:
            raise HTTPException(503, "no customer has a portal password on this server yet")
        if not signed_in.may_try(request.client.host if request.client else ""):
            raise HTTPException(429, "too many tries")
        key = body.key.strip()
        if "@" in key:                                   # an email address: find the app it belongs to
            key = (store.key_of_email(key) if store else None) or ""
        stored = settings.admins.get(key) if key != OPERATOR else None
        if not password_ok(body.password, stored or NOBODY) or not stored:
            raise HTTPException(403, "wrong key or password")
        if body.kind and body.kind != kind_of(key):      # only said once the password was right
            raise HTTPException(403, "This is a customer account. Use the customer sign-in." if kind_of(key) == "personal"
                                else "This is a business account. Use the business sign-in.")
        answer = JSONResponse({"ok": True, "kind": kind_of(key)}, headers=HEADERS)
        secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        answer.set_cookie(COOKIE, signed_in.start(key), max_age=LASTS, path="/portal",
                          httponly=True, samesite="strict", secure=secure)
        return answer

    @app.post("/portal/api/sign-out", include_in_schema=False)
    def sign_out(request: Request):
        same_site(request)
        signed_in.end(request.cookies.get(COOKIE))
        answer = JSONResponse({"ok": True}, headers=HEADERS)
        answer.delete_cookie(COOKIE, path="/portal")
        return answer

    @app.get("/portal/api/me", include_in_schema=False)
    def me(request: Request):
        key = who(request)
        a = entry(key)
        return JSONResponse({"key": key, "name": a["name"] if a else key, "editable": a is not None,
                             "email": a["email"] if a else "", "owner": a["owner"] if a else "",
                             "kind": kind_of(key), **({"unverified": True} if mail.on and key in settings.unverified else {})}, headers=HEADERS)

    # -- looking around ------------------------------------------------------------------
    @app.get("/portal/api/changes", include_in_schema=False)
    def changes(request: Request):
        key = who(request)
        return JSONResponse({"on": stats.on, "days": stats.days, "rows": stats.changes(key) if stats.on else []},
                            headers=HEADERS)

    @app.get("/portal/api/try", include_in_schema=False)
    def examples(request: Request):
        who(request)
        return JSONResponse({"examples": sample.EXAMPLES, "screens": [s["title"] for s in sample.MANIFEST["screens"]]},
                            headers=HEADERS)

    @app.post("/portal/api/try", include_in_schema=False)
    def attempt(body: Attempt, request: Request):
        same_site(request)
        who(request)
        return JSONResponse(sample.attempt(body.text), headers=HEADERS)

    # -- my commands ---------------------------------------------------------------------
    @app.get("/portal/api/routines", include_in_schema=False)
    def my_routines(request: Request):
        key = who(request)
        return JSONResponse({"rows": routines.all(key) if routines else []}, headers=HEADERS)

    @app.post("/portal/api/routines", include_in_schema=False)
    def save_routine(body: Routine, request: Request):
        same_site(request)
        key = who(request)
        try:
            ident = routines.save(key, body.phrase, body.steps, body.id)
        except ValueError as e:
            raise HTTPException(422, str(e))
        return JSONResponse({"id": ident}, headers=HEADERS)

    @app.post("/portal/api/routines/delete", include_in_schema=False)
    def delete_routine(body: RoutineId, request: Request):
        same_site(request)
        routines.delete(who(request), body.id)
        return JSONResponse({"ok": True}, headers=HEADERS)

    # -- links sent by email -----------------------------------------------------------
    @app.post("/portal/api/resend", include_in_schema=False)
    def resend(request: Request):
        same_site(request)
        key, a = mine(request)
        may_mail(request)
        if mail.on and key in settings.unverified:
            confirmation(key, a["email"])
        return JSONResponse({"ok": True}, headers=HEADERS)

    @app.post("/portal/api/verify", include_in_schema=False)
    def verify(body: Token, request: Request):
        same_site(request)
        may_mail(request)
        if not (store and store.use_email_token(body.token, "verify")):
            raise HTTPException(403, "That link has been used or has expired. Sign in to get a new one.")
        return JSONResponse({"ok": True}, headers=HEADERS)

    @app.post("/portal/api/forgot", include_in_schema=False)
    def forgot(body: Forgot, request: Request):
        same_site(request)
        if not (mail.on and store):
            raise HTTPException(403, "This server can't send email. Ask your AirHail contact to reset your password.")
        may_mail(request)
        email = body.email.strip().lower()
        key = store.key_of_email(email) if email else None
        if key:
            link = mail.link("reset", store.email_token(key, "reset", 3600))
            mail.send(email, "Reset your AirHail password",
                      f"Open this link to choose a new password. It works once, for one hour.\n\n{link}\n\n"
                      "If you didn't ask for this, ignore this email: your password is unchanged.\n")
        return JSONResponse({"ok": True}, headers=HEADERS)       # the same whether there is an account

    @app.post("/portal/api/reset", include_in_schema=False)
    def reset(body: Reset, request: Request):
        same_site(request)
        may_mail(request)
        try:
            key = store.use_email_token(body.token, "reset", body.password) if store else None
        except StoreError as e:
            raise HTTPException(422, str(e)) from None
        if not key:
            raise HTTPException(403, "That link has been used or has expired. Ask for a new one.")
        signed_in.end_all(key)
        return JSONResponse({"ok": True, "kind": kind_of(key)}, headers=HEADERS)

    # -- their data ----------------------------------------------------------------------
    @app.get("/portal/api/my-data", include_in_schema=False)
    def my_data(request: Request):
        key, a = mine(request)
        d = {"account": {k: a[k] for k in ("key", "name", "owner", "email", "kind", "plan", "origins", "created")},
             "commands": stats.everything(key) if stats.on else [],
             "changes_by_voice": stats.changes(key, 100_000) if stats.on else [], "activity": store.activity(key),
             "learned": model.everything("app:" + key) if model else {},
             "my_commands": routines.all(key) if routines else []}
        return Response(json.dumps(d, indent=1, default=str), media_type="application/json", headers={
            **HEADERS, "Content-Disposition": 'attachment; filename="airhail-my-data.json"'})

    @app.post("/portal/api/delete-account", include_in_schema=False)
    def delete_account(body: Confirm, request: Request):
        same_site(request)
        key, _ = mine(request)
        again(request, key, body.password)
        if stats.on:
            stats.erase(key)
        if model:
            model.forget_workspace("app:" + key)
        if routines:
            routines.delete(key)
        store.erase(key)
        signed_in.end_all(key)
        answer = JSONResponse({"ok": True}, headers=HEADERS)
        answer.delete_cookie(COOKIE, path="/portal")
        return answer

    # -- the app ---------------------------------------------------------------------
    @app.get("/portal/api/app", include_in_schema=False)
    def my_app(request: Request):
        key = who(request)
        a = entry(key)
        base = a or {"key": key, "name": key, "origins": settings.keys.get(key, []), "signed": key in settings.secrets,
                     "paused": False, "disabled": False, "monthly_limit": 0, "created": None, "changed": None}
        server = str(request.base_url).rstrip("/")
        if request.headers.get("x-forwarded-proto") == "https":
            server = server.replace("http://", "https://", 1)
        h = store.health(key) if store else {"last_ok": None, "described": None}
        return JSONResponse({
            **base, "editable": a is not None, "server": server, "kind": kind_of(key),
            "integration": {"last_connected": h["last_ok"], "described": h["described"]},
            "used_this_month": stats.month_count(key) if stats.on else None,
            "checks": checks(key, base), "changes": store.audit(30, key) if a else [],
            "commands_per_minute": settings.commands_per_minute,
            "connections_per_user": settings.connections_per_user,
            "keeps": {"on": stats.on, "days": stats.days, "text": stats.text, "text_days": TEXT_DAYS,
                      "unmet": key in settings.keep_unmet},
        }, headers=HEADERS)

    @app.get("/portal/api/summary", include_in_schema=False)
    def summary(request: Request, days: int = 7, tz: int = 0):
        key = who(request)
        if days not in RANGES or not -14 * 60 <= tz <= 14 * 60:
            raise HTTPException(422, "unknown range")
        return JSONResponse({"key": key, "signed": key in settings.secrets, "on": stats.on,
                             "monthly_limit": settings.monthly_limits.get(key, 0),
                             **stats.summary(key, days, tz)}, headers=HEADERS)

    @app.get("/portal/api/export.csv", include_in_schema=False)
    def export(request: Request, days: int = 30, tz: int = 0):
        key = who(request)
        if days not in RANGES or not -14 * 60 <= tz <= 14 * 60:
            raise HTTPException(422, "unknown range")
        d = stats.summary(key, days, tz)
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["start (UTC)", "worked", "failed", "cancelled"])
        for b in d["buckets"]:
            w.writerow([time.strftime("%Y-%m-%d %H:%M", time.gmtime(b["at"])), b["worked"], b["failed"], b["cancelled"]])
        return Response(out.getvalue(), media_type="text/csv", headers={
            **HEADERS, "Content-Disposition": f'attachment; filename="airhail-{key}-{days}d.csv"'})

    # -- changes -----------------------------------------------------------------------
    @app.patch("/portal/api/origins", include_in_schema=False)
    def origins(body: MyOrigins, request: Request):
        same_site(request)
        key, _ = business(request)
        again(request, key, body.password)
        try:
            return JSONResponse(store.update(key, origins=body.origins, by="customer"), headers=HEADERS)
        except StoreError as e:
            raise HTTPException(422, str(e)) from None

    @app.post("/portal/api/rotate-secret", include_in_schema=False)
    def rotate(body: Confirm, request: Request):
        same_site(request)
        key, a = business(request)
        if not a["signed"]:
            raise HTTPException(409, "This app doesn't use sign-in tokens, so it has no secret.")
        again(request, key, body.password)
        return JSONResponse({"secret": store.rotate_secret(key, by="customer")}, headers=HEADERS)

    @app.post("/portal/api/voice", include_in_schema=False)
    def voice(body: Voice, request: Request):
        same_site(request)
        key, _ = business(request)
        return JSONResponse(store.set_paused(key, not body.on), headers=HEADERS)

    @app.get("/portal/api/unmet", include_in_schema=False)
    def unmet(request: Request):
        key = who(request)
        if kind_of(key) != "business":
            raise HTTPException(403, "That report is for business accounts.")
        on = key in settings.keep_unmet
        return JSONResponse({"on": on, "days": TEXT_DAYS, "rows": stats.unmet(key) if on and stats.on else []},
                            headers=HEADERS)

    @app.post("/portal/api/unmet", include_in_schema=False)
    def keep_unmet(body: KeepUnmet, request: Request):
        same_site(request)
        key, _ = business(request)
        return JSONResponse(store.set_keep_unmet(key, body.keep), headers=HEADERS)

    @app.post("/portal/api/password", include_in_schema=False)
    def password(body: NewPassword, request: Request):
        same_site(request)
        key, _ = mine(request)
        again(request, key, body.password)
        try:
            store.set_password(key, body.new_password)
        except StoreError as e:
            raise HTTPException(422, str(e)) from None
        signed_in.end(request.cookies.get(COOKIE))               # sign in again with the new one
        answer = JSONResponse({"ok": True}, headers=HEADERS)
        answer.delete_cookie(COOKIE, path="/portal")
        return answer

    if model is not None:                                      # must come before the pages are mounted
        from .extension_api import add_extension
        def customer(request: Request) -> str:
            key = who(request)
            if kind_of(key) != "personal":
                raise HTTPException(403, "The browser extension is for customer accounts.")
            return key
        add_extension(app, model, customer, again)

    # -- the pages -----------------------------------------------------------------------
    if (SITE / "index.html").is_file():
        app.mount("/portal", Pages(directory=SITE, html=True), name="portal")
