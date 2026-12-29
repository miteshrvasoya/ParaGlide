"""Server settings, from environment variables (and the repo's .env file)."""

from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass, field
from pathlib import Path

from .db import LOCAL_URL

ROOT = Path(__file__).resolve().parents[2]          # the repository root

# Without AIRHAIL_SERVER_KEYS, one development key works, and only from pages on
# this computer, and from our browser extension (its id is fixed by "key" in its manifest).
# Real deployments set their own keys and allowed origins.
EXTENSION = "chrome-extension://djfamfkmolpepfcjnmjbeangdmjhldgn"
DEV_KEYS = {"pk_local_dev": ["http://127.0.0.1:*", "http://localhost:*", EXTENSION]}


def load_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass


def parse_keys(spec: str) -> dict[str, list[str]]:
    """'pk_live_abc=https://app.example.com|https://staging.example.com;pk_x=*'"""
    keys: dict[str, list[str]] = {}
    for part in filter(None, (p.strip() for p in spec.split(";"))):
        key, _, origins = part.partition("=")
        keys[key.strip()] = [o.strip() for o in origins.split("|") if o.strip()] or ["*"]
    return keys


def parse_secrets(spec: str) -> dict[str, str]:
    """'pk_app=sk_...;pk_other=sk_...'"""
    pairs = (p.strip().partition("=") for p in spec.split(";") if p.strip())
    return {key.strip(): secret.strip() for key, _, secret in pairs}


def parse_prices(spec: str) -> dict:
    """"gemini-x=0.1:0.4, *=1:2" -> {model: (price of a million tokens sent, and received)}."""
    out = {}
    for item in filter(None, (x.strip() for x in spec.split(","))):
        model, _, price = item.rpartition("=")
        try:
            sent, received = (float(x) for x in price.split(":"))
        except ValueError:
            raise ValueError(f"AIRHAIL_PRICES: write model=in:out, not {item!r}") from None
        out[model.strip() or "*"] = (sent, received)
    return out


@dataclass
class Settings:
    host: str = "127.0.0.1"
    port: int = 8780
    keys: dict[str, list[str]] = field(default_factory=lambda: dict(DEV_KEYS))
    # Keys with a secret need a signed token for each user (see auth.py).
    secrets: dict[str, str] = field(default_factory=dict)
    allow_unsigned: bool = False        # let keys without a secret work from other computers
    commands_per_minute: float = 30     # for one person
    connections_per_user: int = 20      # open tabs
    max_message_kb: int = 1024
    log_speech: bool = False            # write what people say, and the replies, to the log
    # The admin dashboard: app key -> password hash (python -m airhail_server --new-admin KEY).
    admins: dict[str, str] = field(default_factory=dict)
    # The person who runs the server: makes apps, keys and allowed addresses in the dashboard
    # (python -m airhail_server --new-operator). Empty = nobody can, and keys come from .env only.
    operator: str = ""
    # Kept in step with the apps made in the dashboard (keystore.py): apps whose own admin switched
    # voice off, and the most commands an app may give in a calendar month (0 or missing = no limit).
    paused: set[str] = field(default_factory=set)
    signup: bool = True                 # companies may make their own account in the customer portal
    free_limit: int = 500               # commands a month for an account made that way (0 = no limit)
    monthly_limits: dict[str, int] = field(default_factory=dict)
    database_url: str = ""      # PostgreSQL; empty: a throwaway schema (tests). from_env() sets a real one
    database_schema: str = ""
    personal: set = field(default_factory=set)      # keys of customers who use the extension themselves
    stats_days: float = 90              # how long its numbers are kept; 0 = keep none
    stats_text: bool = False            # also keep the words of commands that failed
    keep_unmet: set = field(default_factory=set)    # apps whose admin keeps the words of requests nothing could do
    phrases: bool = True                # a phrase that worked runs without the model next time
    share_agree: int = 2                # accounts that must see the same thing before it is shared
    smtp_url: str = ""                  # see mail.py
    mail_from: str = ""
    public_url: str = ""
    unverified: set = field(default_factory=set)    # apps whose owner hasn't confirmed their email
    prices: dict = field(default_factory=dict)      # model -> (per million tokens in, out); "*": any other
    stt_provider: str = "local"         # or "gemini": recordings go to Google
    stt_model: str = "base"
    stt_language: str | None = "en"
    stt_device: str = "cpu"             # or "cuda" for an NVIDIA graphics card
    stt_workers: int = 0                # people transcribed at the same time; 0 = by cores
    resume_minutes: float = 10          # how long a conversation survives without a connection
    stt: bool = True                    # load Whisper (off in tests / text-only setups)
    llm: bool = True
    demo: bool = True                   # serve the sample app at /demo and the SDK at /sdk

    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        s = cls()
        if os.environ.get("AIRHAIL_SERVER_KEYS"):
            s.keys = parse_keys(os.environ["AIRHAIL_SERVER_KEYS"])
        s.secrets = parse_secrets(os.environ.get("AIRHAIL_SERVER_SECRETS", ""))
        s.allow_unsigned = os.environ.get("AIRHAIL_ALLOW_UNSIGNED", "") == "1"
        s.log_speech = os.environ.get("AIRHAIL_LOG_SPEECH", "") == "1"
        s.admins = parse_secrets(os.environ.get("AIRHAIL_SERVER_ADMINS", ""))
        s.operator = os.environ.get("AIRHAIL_SERVER_OPERATOR", "").strip()
        s.signup = os.environ.get("AIRHAIL_SIGNUP", "1") != "0"
        s.free_limit = int(os.environ.get("AIRHAIL_FREE_LIMIT") or s.free_limit)
        s.database_url = os.environ.get("AIRHAIL_DATABASE_URL") or LOCAL_URL
        s.stats_days = float(os.environ.get("AIRHAIL_STATS_DAYS") or s.stats_days)
        s.max_message_kb = int(os.environ.get("AIRHAIL_MAX_MESSAGE_KB") or s.max_message_kb)
        s.stats_text = os.environ.get("AIRHAIL_STATS_TEXT", "") == "1"
        s.phrases = os.environ.get("AIRHAIL_PHRASES", "1") != "0"
        s.share_agree = int(os.environ.get("AIRHAIL_SHARE_AGREE") or s.share_agree)
        s.smtp_url = os.environ.get("AIRHAIL_SMTP_URL", "").strip()
        s.mail_from = os.environ.get("AIRHAIL_MAIL_FROM", "").strip()
        s.public_url = os.environ.get("AIRHAIL_PUBLIC_URL", "").strip()
        s.prices = parse_prices(os.environ.get("AIRHAIL_PRICES", ""))
        s.commands_per_minute = float(os.environ.get("AIRHAIL_COMMANDS_PER_MINUTE")
                                      or s.commands_per_minute)
        s.stt_provider = os.environ.get("AIRHAIL_STT", "").strip().lower() or "local"
        s.stt_model = os.environ.get("AIRHAIL_STT_MODEL", s.stt_model)
        lang = os.environ.get("AIRHAIL_STT_LANGUAGE", "en")
        s.stt_language = None if lang in ("", "auto") else lang
        s.stt_device = os.environ.get("AIRHAIL_STT_DEVICE") or s.stt_device
        s.stt_workers = int(os.environ.get("AIRHAIL_STT_WORKERS") or s.stt_workers)
        s.resume_minutes = float(os.environ.get("AIRHAIL_RESUME_MINUTES") or s.resume_minutes)
        for k, v in overrides.items():
            if v is not None:
                setattr(s, k, v)
        return s

    def key_allows(self, key: str, origin: str | None) -> bool:
        """May pages from this origin use this key? Signed keys are also checked for a
        valid token when the app says hello."""
        allowed = self.keys.get(key or "")
        if allowed is None:
            return False
        if not origin:
            # Not a browser. A token proves who it is; the development key only works on
            # this computer. A bare public key proves nothing.
            return key in self.secrets or key in DEV_KEYS
        return any(a == "*" or fnmatch.fnmatchcase(origin.lower(), a.lower()) for a in allowed)

    def problems(self) -> list[str]:
        """Settings that would be unsafe or can't work."""
        from .auth import MIN_SECRET
        out = [f"{k} in AIRHAIL_SERVER_SECRETS is not in AIRHAIL_SERVER_KEYS"
               for k in self.secrets if k not in self.keys]
        out += [f"the secret of {k} is too short (use --new-key to make one)"
                for k, s in self.secrets.items() if len(s) < MIN_SECRET]
        if self.stt_provider not in ("local", "gemini"):
            out.append(f"AIRHAIL_STT must be local or gemini, not {self.stt_provider!r}")
        from .admin import parse_hash
        for k, h in self.admins.items():
            if k not in self.keys:
                out.append(f"{k} in AIRHAIL_SERVER_ADMINS is not in AIRHAIL_SERVER_KEYS")
            if k == "operator":
                out.append("'operator' is not allowed as an app key: it is the name of the server's operator")
            try:
                parse_hash(h)
            except ValueError:
                out.append(f"the admin password of {k} is not a hash (use --new-admin {k} to make one)")
        if self.operator:
            try:
                parse_hash(self.operator)
            except ValueError:
                out.append("AIRHAIL_SERVER_OPERATOR is not a hash (use --new-operator to make one)")
        if self.host not in ("127.0.0.1", "localhost", "::1"):
            if any(k in self.keys for k in DEV_KEYS):
                out.append("the development key must not be reachable from other computers: "
                           "set AIRHAIL_SERVER_KEYS")
            bare = [k for k in self.keys if k not in self.secrets and k not in DEV_KEYS]
            if bare and not self.allow_unsigned:
                out.append(f"{', '.join(bare)} has no secret, so anyone could use it: set "
                           "AIRHAIL_SERVER_SECRETS (or AIRHAIL_ALLOW_UNSIGNED=1)")
        return out
