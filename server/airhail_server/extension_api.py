"""The browser extension's way in: sign in through the portal, send what it saw, fetch what is known.

The extension never sees the customer's password. A customer who is signed in to the portal asks
for a one-time code, the extension swaps it for a token of its own, and the portal can list and
revoke those tokens. The token belongs to a workspace; everything learned lands in that
workspace's layer of the App Model (modelstore.py).

For now a workspace is the customer's AirHail app ("app:<key>"). Splitting accounts from
workspaces comes later and will keep these routes as they are.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .admin import SignIns
from .modelstore import ModelStore

CODE_SECONDS = 300
MAX_BODY = 200_000
MAX_OBSERVATIONS = 200


def workspace_of(key: str) -> str:
    return "app:" + key


class Codes:
    """One-time codes that a signed-in customer hands to the extension. Kept in memory."""

    def __init__(self, clock=time.monotonic):
        self.clock, self._open, self._lock = clock, {}, threading.Lock()

    def make(self, workspace: str) -> str:
        code = secrets.token_urlsafe(9)
        with self._lock:
            now = self.clock()
            self._open = {c: v for c, v in self._open.items() if v[1] > now}
            if len(self._open) > 1000:
                self._open.clear()
            self._open[code] = (workspace, now + CODE_SECONDS)
        return code

    def use(self, code: str) -> str | None:
        with self._lock:
            found = self._open.pop(code, None)
        return found[0] if found and found[1] > self.clock() else None


class Connect(BaseModel):
    code: str = Field(min_length=6, max_length=64)
    label: str = Field(default="", max_length=60)


class Upload(BaseModel):
    observations: list[dict] = Field(max_length=MAX_OBSERVATIONS)


class Forget(BaseModel):
    password: str = Field(max_length=200)
    product: str | None = Field(default=None, max_length=60)


class Product(BaseModel):
    product: str = Field(max_length=60)


class Sites(BaseModel):
    sites: list[str] = Field(max_length=200)


class Sharing(BaseModel):
    share: bool


def add_extension(app: FastAPI, model: ModelStore, who, again) -> None:
    """`who(request)` gives the signed-in customer's app key; `again(request, key, password)` checks the password."""
    codes = Codes()
    exchanging = SignIns(rate=1 / 30, burst=10)
    uploading = SignIns(rate=2, burst=60)

    def ext(request: Request) -> str:
        head = request.headers.get("authorization", "")
        workspace = model.token_workspace(head[7:]) if head.lower().startswith("bearer ") else None
        if workspace is None:
            raise HTTPException(401, "sign the extension in again")
        return workspace

    # -- the customer, in the portal ---------------------------------------------------------
    @app.post("/portal/api/extension/code")
    def code(request: Request):
        return {"code": codes.make(workspace_of(who(request))), "expires_in": CODE_SECONDS}

    @app.get("/portal/api/extension")
    def browsers(request: Request):
        ws = workspace_of(who(request))
        return {"browsers": model.tokens(ws), "sharing": model.sharing(ws)}

    @app.delete("/portal/api/extension/{ident}")
    def sign_out_browser(request: Request, ident: int):
        if not model.revoke_token(workspace_of(who(request)), ident):
            raise HTTPException(404, "no such browser")
        return {"ok": True}

    @app.get("/portal/api/sites")
    def sites(request: Request):
        """The sites their browsers have AirHail on, with what has been learned about each."""
        ws = workspace_of(who(request))
        learned = model.summary(ws)
        out, seen = [], set()
        for site in model.sites(ws):
            product = model.product_for_host(site.split("://", 1)[1], ws)
            found = next((a for a in learned if a["product"] == product), None)
            seen.add(product)
            out.append({"site": site, "on": True, "learned": found})
        for a in learned:
            if a["product"] not in seen:            # learned, and since switched off
                out.append({"site": a["name"], "on": False, "learned": a})
        return {"sites": out}

    @app.get("/portal/api/learned")
    def learned(request: Request):
        ws = workspace_of(who(request))
        return {"apps": model.summary(ws), "sharing": model.sharing(ws)}

    @app.post("/portal/api/learned/sharing")
    def sharing(request: Request, body: Sharing):
        model.set_sharing(workspace_of(who(request)), body.share)
        return {"sharing": body.share}

    @app.post("/portal/api/learned/back")
    def back(request: Request, body: Product):
        if not model.go_back(body.product, workspace_of(who(request))):
            raise HTTPException(409, "There is no earlier version to go back to.")
        return {"ok": True}

    @app.post("/portal/api/learned/latest")
    def latest(request: Request, body: Product):
        model.use_latest(body.product, workspace_of(who(request)))
        return {"ok": True}

    @app.post("/portal/api/learned/forget")
    def forget(request: Request, body: Forget):
        key = who(request)
        again(request, key, body.password)
        return model.forget_workspace(workspace_of(key), body.product or None)

    # -- the extension -----------------------------------------------------------------------
    @app.post("/v1/ext/connect")
    def connect(request: Request, body: Connect):
        if not exchanging.may_try(request.client.host if request.client else ""):
            raise HTTPException(429, "too many tries")
        ws = codes.use(body.code.strip())
        if ws is None:
            raise HTTPException(403, "That code has expired. Get a new one in the portal.")
        # The key is what the extension connects with, so their commands count for their account.
        return {"token": model.make_token(ws, body.label), "key": ws.removeprefix("app:")}

    @app.post("/v1/ext/sites")
    def switched_on(request: Request, body: Sites):
        ext(request)
        model.set_sites(request.headers["authorization"][7:], body.sites)
        return {"ok": True}

    @app.post("/v1/model/observations")
    async def observations(request: Request, body: Upload):
        ws = ext(request)
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            raise HTTPException(413, "too much at once")
        if not uploading.may_try(hashlib.sha256(ws.encode()).hexdigest()):
            raise HTTPException(429, "slow down")
        accepted, dropped = 0, []
        for raw in body.observations:
            product = model.product_for(ws, str(raw.get("host") or "")) if isinstance(raw, dict) else None
            if product is None:
                dropped.append({"what": "observation", "why": "unknown site"})
                continue
            raw = {**raw, "product": product}                  # the server decides the product, not the browser
            r = model.ingest(ws, raw)
            accepted += bool(r.get("accepted"))
            if r.get("accepted") and model.sharing(ws):
                model.promote(product, screen=r["screens"])
            dropped += r.get("dropped", [])
        return {"accepted": accepted, "dropped": dropped[:50]}

    @app.get("/v1/model/{product}")
    def manifest(request: Request, product: str, response: Response):
        ws = ext(request)
        if not model.visible(product, ws):
            raise HTTPException(404, "unknown app")
        m = model.compile_manifest(product, ws)
        etag = '"' + hashlib.sha1(json.dumps(m, sort_keys=True).encode()).hexdigest()[:16] + '"'
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag})
        response.headers["ETag"] = etag
        return m
