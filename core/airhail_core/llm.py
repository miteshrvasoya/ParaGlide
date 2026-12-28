"""Minimal client for OpenAI-compatible chat APIs (OpenRouter, Gemini, Ollama, ...)."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field

import requests

from . import timing  # noqa: F401


@dataclass
class Provider:
    name: str
    base_url: str
    key_env: str | None
    default_model: str | None  # None = pick automatically from the model list
    headers: dict = field(default_factory=dict)


PROVIDER_NAMES = ("gemini", "openrouter", "custom")


def get_provider(name: str) -> Provider:
    """Built lazily so values from .env are already loaded."""
    if name == "openrouter":
        # Free router: picks a free model that can handle the request (images too).
        return Provider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
                        os.environ.get("OPENROUTER_MODEL") or "openrouter/free",
                        {"X-Title": "AirHail"})
    if name == "gemini":
        return Provider("gemini", "https://generativelanguage.googleapis.com/v1beta/openai",
                        "GEMINI_API_KEY", os.environ.get("GEMINI_MODEL") or None)
    if name == "custom":
        # Any other OpenAI-compatible server, e.g. Ollama at http://localhost:11434/v1
        return Provider("custom",
                        os.environ.get("AIRHAIL_BASE_URL", "http://localhost:11434/v1"),
                        "AIRHAIL_API_KEY", os.environ.get("AIRHAIL_MODEL") or None)
    raise ValueError(f"Unknown provider {name!r}; choose from {PROVIDER_NAMES}")


def pick_provider(name: str | None) -> str:
    if name:
        return name
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("OPENROUTER_API_KEY"):
        return "openrouter"
    return "gemini"


class Reply(str):
    """The model's text, with what the call used. (Kept on the reply: many requests share a client.)"""
    usage: dict = {}
    model: str = ""


class LLMError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class LLMClient:
    def __init__(self, provider: Provider, model: str | None = None, timeout: float = 90,
                 schema: dict | None = None):
        self.provider = provider
        self.schema = schema
        # Structured output level, lowered automatically if the API rejects it.
        self.json_mode = "schema" if schema else "none"
        self.api_key = os.environ.get(provider.key_env, "") if provider.key_env else ""
        if provider.name != "custom" and not self.api_key:
            raise LLMError(
                f"Missing {provider.key_env}. Put it in a .env file next to the app "
                f"(see .env.example) or set it as an environment variable."
            )
        self.timeout = timeout
        # One kept-alive connection: a new secure connection costs ~0.4 s per call.
        self.http = requests.Session()
        self.http.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=32))
        self.reasoning_ok = True
        self.reasoning: str | None = None     # overrides AIRHAIL_REASONING for this client
        self.last_usage: dict = {}
        self.model = model or provider.default_model or self._auto_model()

    # -- HTTP ------------------------------------------------------------
    def _headers(self) -> dict:
        h = {"Content-Type": "application/json", **self.provider.headers}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def warm_up(self) -> None:
        """Open the connection now (e.g. while the user is still talking), so the next
        call doesn't wait for it. Any answer will do; nothing is sent but a HEAD."""
        try:
            self.http.head(f"{self.provider.base_url}/models", timeout=5)
        except requests.RequestException:
            pass

    def list_models(self) -> list[str]:
        r = self.http.get(f"{self.provider.base_url}/models", headers=self._headers(),
                         timeout=self.timeout)
        if r.status_code != 200:
            raise LLMError(f"Listing models failed ({r.status_code}): {r.text[:300]}")
        return sorted(m.get("id", "") for m in r.json().get("data", []))

    def _auto_model(self) -> str:
        """Gemini model names change often, so pick the newest 'flash' model."""
        models = [m.removeprefix("models/") for m in self.list_models()]
        flash = [m for m in models if re.fullmatch(r"gemini-[\d.]+-flash", m)]
        if not flash:
            flash = [m for m in models if "flash" in m and "image" not in m and "tts" not in m]
        if not flash:
            raise LLMError("Could not pick a model automatically; pass --model.")

        def version(m: str):
            nums = re.findall(r"\d+", m)
            return [int(n) for n in nums]

        return max(flash, key=version)

    def _reasoning_fields(self) -> dict:
        """Ask the model to think less: thinking adds seconds to every step.
        AIRHAIL_REASONING = low (default) | none | default (send nothing)."""
        if not self.reasoning_ok:
            return {}
        level = (self.reasoning or os.environ.get("AIRHAIL_REASONING", "low")).strip().lower()
        if level in ("", "default", "off"):
            return {}
        if self.provider.name == "gemini":
            return {"reasoning_effort": level}
        if self.provider.name == "openrouter":
            return {"reasoning": {"effort": "minimal" if level == "none" else level,
                                  "exclude": True}}
        return {}

    def _sleep(self, secs: float) -> None:
        time.sleep(secs)
        timing.add("rate-limit wait", secs)

    def _format_fields(self) -> dict:
        if self.json_mode == "schema":
            return {"response_format": {"type": "json_schema", "json_schema": {
                "name": "airhail_plan", "schema": self.schema}}}
        if self.json_mode == "object":
            return {"response_format": {"type": "json_object"}}
        return {}

    def _downgrade(self, error_text: str) -> bool:
        """An optional field was rejected (HTTP 400): drop the likely culprit.
        Returns False if there's nothing left to drop."""
        text = error_text.lower()
        reasoning = bool(self._reasoning_fields())
        if reasoning and ("reason" in text or "thinking" in text):
            self.reasoning_ok = False
        elif self.json_mode != "none" and any(w in text for w in
                                              ("response_format", "schema", "json")):
            self.json_mode = "object" if self.json_mode == "schema" else "none"
        elif self.json_mode != "none":
            self.json_mode = "object" if self.json_mode == "schema" else "none"
        elif reasoning:
            self.reasoning_ok = False
        else:
            return False
        return True

    def chat(self, messages: list[dict], max_tokens: int = 1000, retries: int = 4) -> str:
        body = {"model": self.model, "messages": messages, "max_tokens": max_tokens,
                "temperature": 0.2}
        self.last_usage = {}
        delay = 2.0
        attempt = 0
        downgrades = 0
        while attempt <= retries:
            extra = {**self._reasoning_fields(), **self._format_fields()}
            try:
                r = self.http.post(f"{self.provider.base_url}/chat/completions",
                                  headers=self._headers(), json={**body, **extra},
                                  timeout=self.timeout)
            except requests.RequestException as e:
                if attempt == retries:
                    raise LLMError(f"Network error: {e}") from e
                attempt += 1
                self._sleep(delay)
                delay *= 2
                continue
            # Some models reject structured output or the "think less" setting:
            # drop the optional field and retry at once (doesn't count as a retry).
            if r.status_code == 400 and extra and downgrades < 4 and (
                    # another request already dropped a field since this one was sent
                    extra != {**self._reasoning_fields(), **self._format_fields()}
                    or self._downgrade(r.text)):
                downgrades += 1
                continue
            attempt += 1
            # Free tiers rate-limit often: wait and retry.
            if r.status_code in (429, 500, 502, 503, 504) and attempt <= retries:
                try:
                    wait = float(r.headers.get("retry-after") or delay)
                except ValueError:
                    wait = delay
                self._sleep(min(wait, 30))
                delay *= 2
                continue
            if r.status_code != 200:
                raise LLMError(f"API error {r.status_code}: {r.text[:500]}",
                               status=r.status_code)
            data = r.json()
            self.last_usage = data.get("usage") or {}
            if "error" in data:
                raise LLMError(f"API error: {data['error']}")
            try:
                content = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError) as e:
                raise LLMError(f"Unexpected response: {str(data)[:500]}") from e
            if isinstance(content, list):  # some providers return content parts
                content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
            reply = Reply(content or "")
            reply.usage, reply.model = self.last_usage, self.model
            return reply
        raise LLMError("Gave up after retries.")


def parse_fallbacks(spec: str) -> list[tuple[str, str | None]]:
    """'openrouter:inclusionai/ling-3.0-flash-vl:free, gemini' ->
    [('openrouter', 'inclusionai/ling-3.0-flash-vl:free'), ('gemini', None)]"""
    out = []
    for item in spec.split(","):
        item = item.strip()
        if not item:
            continue
        name, _, model = item.partition(":")
        name = name.strip().lower()
        if name not in PROVIDER_NAMES:
            raise ValueError(f"unknown provider {name!r} in AIRHAIL_FALLBACK")
        out.append((name, model.strip() or None))
    return out


class FallbackLLM:
    """Primary model plus backups. When the current one fails (rate limit used up,
    server error, or keeps sending bad replies) it switches to the next one.
    Every new command starts again with the primary."""

    def __init__(self, primary: LLMClient, backups: list[tuple[str, str | None]],
                 log=print):
        self.clients: list[LLMClient] = [primary]
        self.pending = list(backups)    # created only when needed
        self.i = 0
        self.log = log

    @property
    def current(self) -> LLMClient:
        return self.clients[self.i]

    @property
    def model(self) -> str:
        return self.current.model

    @property
    def last_usage(self) -> dict:
        return self.current.last_usage

    @staticmethod
    def label(c: LLMClient) -> str:
        return f"{c.provider.name}:{c.model}"

    def describe(self) -> str:
        names = [self.label(c) for c in self.clients[1:]]
        names += [f"{p}:{m or 'default'}" for p, m in self.pending]
        return ", ".join(names) if names else "none"

    def has_backup(self) -> bool:
        return self.i + 1 < len(self.clients) or bool(self.pending)

    def _next(self) -> bool:
        if self.i + 1 < len(self.clients):
            self.i += 1
            return True
        while self.pending:
            name, model = self.pending.pop(0)
            try:
                first = self.clients[0]
                client = LLMClient(get_provider(name), model, timeout=first.timeout,
                                   schema=first.schema)
                client.reasoning = first.reasoning          # same speed settings as the first
                if first.schema is None and first.json_mode != "none":
                    client.json_mode = first.json_mode
            except (LLMError, ValueError, requests.RequestException) as e:
                self.log(f"  (backup {name} unavailable: {e})")
                continue
            self.clients.append(client)
            self.i = len(self.clients) - 1
            return True
        return False

    def switch(self, why: str) -> bool:
        old = self.current
        if not self._next():
            return False
        self.log(f"  ⚠ {self.label(old)} {why}; switching to backup {self.label(self.current)}")
        return True

    def reset(self) -> None:
        self.i = 0

    def warm_up(self) -> None:
        self.clients[0].warm_up()     # each command starts with the main model

    def chat(self, messages: list[dict]) -> str:
        while True:
            # With a backup available, give up on a struggling model sooner.
            retries = 1 if self.has_backup() else 4
            try:
                return self.current.chat(messages, retries=retries)
            except LLMError as e:
                if not self.switch(f"failed ({str(e)[:90]})"):
                    raise

    def list_models(self) -> list[str]:
        return self.current.list_models()
