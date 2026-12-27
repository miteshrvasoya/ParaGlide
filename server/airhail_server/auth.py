"""Who is connecting: signed sign-in tokens from the app's own backend.

The app key in the web page is public, so by itself it proves nothing. The app's backend
knows who is signed in; it signs a short-lived token with the app's secret, and the SDK
passes it on. Tokens are standard JWTs (HS256), so any language can make them:

    header  {"alg": "HS256", "typ": "JWT"}
    claims  {"aud": "<app key>", "sub": "<user id>", "exp": <unix time, at most 1 hour ahead>}
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

MAX_LIFE = 3600            # seconds a token may be valid for
LEEWAY = 30                # allowed clock difference
MIN_SECRET = 32            # characters


class TokenError(ValueError):
    pass


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)


def _sign(secret: str, body: str) -> bytes:
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()


def new_secret() -> str:
    return "sk_" + secrets.token_urlsafe(32)


def make_token(secret: str, key: str, user: str, seconds: int = 900) -> str:
    """For Python backends and tests; other languages can use any JWT library."""
    now = int(time.time())
    parts = [{"alg": "HS256", "typ": "JWT"}, {"aud": key, "sub": user, "iat": now, "exp": now + seconds}]
    body = ".".join(_b64(json.dumps(p, separators=(",", ":")).encode()) for p in parts)
    return f"{body}.{_b64(_sign(secret, body))}"


def check_token(token: object, secret: str, key: str, now: float | None = None) -> tuple[str, float]:
    """Return (user id, expiry time) of a valid token, or raise TokenError."""
    now = time.time() if now is None else now
    if not isinstance(token, str) or not token:
        raise TokenError("no token")
    if len(token) > 4096 or token.count(".") != 2 or not token.isascii():
        raise TokenError("not a token")
    body, _, signature = token.rpartition(".")
    try:
        # Check the signature before reading anything the token says.
        if not hmac.compare_digest(_unb64(signature), _sign(secret, body)):
            raise TokenError("wrong signature")
        header, claims = (json.loads(_unb64(p)) for p in body.split("."))
    except TokenError:
        raise
    except ValueError as e:
        raise TokenError("not a token") from e
    if not isinstance(header, dict) or not isinstance(claims, dict) or header.get("alg") != "HS256":
        raise TokenError("wrong algorithm")
    if claims.get("aud") != key:
        raise TokenError("made for another app key")
    user, exp, nbf = claims.get("sub"), claims.get("exp"), claims.get("nbf", 0)
    if isinstance(user, int) and not isinstance(user, bool):
        user = str(user)
    if not isinstance(user, str) or not user or len(user) > 200:
        raise TokenError("no user id (sub)")
    if any(isinstance(t, bool) or not isinstance(t, (int, float)) for t in (exp, nbf)):
        raise TokenError("no expiry time (exp)")
    if not now - LEEWAY < exp:
        raise TokenError("expired")
    if not exp <= now + MAX_LIFE + LEEWAY:
        raise TokenError("valid for too long (at most 1 hour)")
    if not nbf <= now + LEEWAY:
        raise TokenError("not valid yet")
    return user, float(exp)
