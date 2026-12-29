"""What AirHail learns about an app by looking at it, and the rules that keep that to structure.

A *screen observation* describes one screen of an app: its route, the fields and buttons on it,
the columns of its tables. It never carries data: no field values, no table rows, nothing that
looks like a person's or a company's information. `sanitize_observation` enforces that on
everything a browser extension sends, whatever the extension did first.

The other functions here give the learned things stable names (`screen_key`, `element_key`), a
fingerprint for noticing when an app changed (`signature`), and a risk level (`risk_of`).
Storage and merging are in `server/airhail_server/modelstore.py`.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any
from urllib.parse import urlsplit

from . import safety

VERSION = 1
SCREEN_KINDS = ("list", "detail", "form", "dashboard", "report", "other")
ELEMENT_KINDS = ("field", "button", "link", "tab")
FIELD_TYPES = ("text", "search", "number", "date", "datetime", "time", "month", "choice", "radio",
               "checkbox", "textarea", "email", "tel", "url", "file", "range", "other")
LOCATOR_KINDS = ("role", "label", "attr", "text", "near")
LOCATOR_ATTRS = ("id", "name", "data-testid", "data-test", "aria-label", "placeholder", "type", "title")

MAX_ELEMENTS = 200
MAX_OPTIONS = 30
MAX_COLUMNS = 12
MAX_TABLES = 5
MAX_LABEL = 80
MAX_OPTION = 40
MAX_LOCATORS = 5
MAX_PATH = 6
MAX_MENU = 40                       # screens the menu leads to, noted before they are opened

# -- what counts as data -----------------------------------------------------------------------
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", re.I)
LONG_DIGITS = re.compile(r"\d{5,}")
ID_TAG = re.compile(r"#\s?\d")
MONEY = re.compile(r"[$€£₹¥]\s?\d|\d[\d,]*\.\d{2}\b|\b\d+(\.\d+)?\s?(usd|inr|eur|gbp|rs\.?)\b", re.I)
DATE = re.compile(r"\b\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\b")
HEX = re.compile(r"\b[0-9a-f]{12,}\b", re.I)
UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
PHONE = re.compile(r"(\+?\d[\d ()-]{8,}\d)")


def data_like(text: str) -> bool:
    """Does this look like somebody's data (an email, a number, a date, an id) and not a label?"""
    t = text or ""
    return bool(EMAIL.search(t) or LONG_DIGITS.search(t) or ID_TAG.search(t) or MONEY.search(t)
                or DATE.search(t) or HEX.search(t) or UUID.search(t) or PHONE.search(t))


def words(text: Any, limit: int = MAX_LABEL) -> str:
    return " ".join(str(text or "").split())[:limit]


def slug(text: str, limit: int = 40) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:limit]


# -- routes and keys ---------------------------------------------------------------------------
def _segment(seg: str) -> str:
    """A path segment that is an id, not a word, becomes {id}."""
    if not seg:
        return seg
    if seg.isdigit() or UUID.fullmatch(seg) or re.fullmatch(r"[0-9a-f]{8,}", seg, re.I):
        return "{id}"
    if len(seg) >= 10 and re.search(r"\d", seg) and re.search(r"[a-z]", seg, re.I):
        return "{id}"                               # mixed letters and digits: an id, not a word
    return seg


# The segment after one of these names somebody: "/in/asha-verma", "/users/ravi".
PEOPLE = {"in", "u", "users", "profile", "profiles", "people", "member", "members"}
NOT_NAMES = {"me", "new", "edit", "list", "all", "search", "settings", "profile", "home", "account"}


def _path(segments: list[str]) -> list[str]:
    out, before = [], ""
    for s in segments:
        if _segment(s) != s:
            out.append(_segment(s))
        elif s.startswith("@") or before in PEOPLE and s.lower() not in NOT_NAMES:
            out.append("{who}")
        else:
            out.append(s)
        before = s.lower()
    return out


def route_pattern(url: str) -> str:
    """"/orders/4521?status=open#/tab" -> "/orders/{id}" (the query's values are dropped, and a
    hash that is a route, as in "#/invoices/7", is kept as part of the route)."""
    u = urlsplit(url or "")
    path = "/" + "/".join(_path([s for s in u.path.split("/") if s]))
    if re.match(r"^!?/", u.fragment or ""):
        frag = u.fragment.lstrip("#!").split("?")[0]
        path += "#/" + "/".join(_path([s for s in frag.split("/") if s]))
    return path[:200]


def screen_key(route: str) -> str:
    """"/stocks/user/{id}/watchlist" -> "stocks.user.id.watchlist"; the root is "home"."""
    parts = [slug(p.replace("{id}", "id").replace("{who}", "who")) for p in re.split(r"[/#]+", route or "") if p]
    return ".".join(p for p in parts if p)[:120] or "home"


def element_key(kind: str, label: str, name: str = "") -> str:
    base = slug(label) or slug(name)
    return f"{kind}:{base}" if base else ""


def query_names(url: str) -> list[str]:
    """The names (never the values) of a screen's query parameters: its filters, as the app spells them."""
    from urllib.parse import parse_qsl
    return sorted({k for k, _ in parse_qsl(urlsplit(url or "").query, keep_blank_values=True) if slug(k) == k.lower()})[:20]


# -- risk -------------------------------------------------------------------------------------
def risk_of(kind: str, label: str, name: str = "") -> str:
    """safe, confirm or blocked. Fields and links only look; a button must earn "safe"."""
    if safety.is_money_action(label, name) or (kind == "button" and safety.is_money_button(label)):
        return "blocked"
    if kind != "button":
        return "safe"
    return "confirm" if safety.needs_yes(label) else "safe"


# -- sanitizing --------------------------------------------------------------------------------
def _generated_id(value: str) -> bool:
    """An id that a framework made up ("react-select-3-input", "ember1234") will not be there tomorrow."""
    return bool(re.search(r"\d{3,}", value) or HEX.search(value) or re.search(r"(^|[-_:])[0-9a-z]{1,2}\d", value)
                or re.search(r"[-_:]\d+([-_:]|$)", value))


def _locators(raw: Any, report: list) -> list[dict]:
    out: list[dict] = []
    for loc in (raw if isinstance(raw, list) else [])[:MAX_LOCATORS * 2]:
        if not isinstance(loc, dict) or loc.get("by") not in LOCATOR_KINDS:
            continue
        by = loc["by"]
        item: dict = {"by": by}
        if by == "attr":
            attr, value = str(loc.get("attr") or ""), words(loc.get("value"))
            if attr not in LOCATOR_ATTRS or not value:
                continue
            if attr == "id" and _generated_id(value):
                report.append(("locator", "an id that looks generated"))
                continue
            item.update(attr=attr, value=value)
        elif by == "role":
            role, name = slug(loc.get("role"), 30), words(loc.get("name"))
            if not role:
                continue
            item["role"] = role
            if name:
                item["name"] = name
        else:
            value = words(loc.get("value") or loc.get("name"))
            if not value:
                continue
            item["value"] = value
        if any(data_like(str(v)) for k, v in item.items() if k not in ("by", "attr")):
            report.append(("locator", "looks like data"))
            continue
        out.append(item)
        if len(out) == MAX_LOCATORS:
            break
    return out


def _element(raw: Any, report: list) -> dict | None:
    if not isinstance(raw, dict):
        return None
    for banned in ("value", "values", "rows", "text", "html", "innerText", "checked", "selected"):
        if banned in raw:
            report.append((banned, "values are never kept"))
    kind = raw.get("kind")
    if kind not in ELEMENT_KINDS:
        return None
    label, ftype = words(raw.get("label")), str(raw.get("type") or "").lower()[:20]
    name_attr = ""
    for loc in raw.get("locators") or []:
        if isinstance(loc, dict) and loc.get("by") == "attr" and loc.get("attr") == "name":
            name_attr = words(loc.get("value"), 40)
    if raw.get("private") or ftype in ("password", "hidden") or safety.is_secret_field(label, ftype, name_attr):
        report.append((label or "(unlabelled)", "a private or secret field"))
        return None
    if label and data_like(label):
        report.append((label[:20] + "…", "label looks like data"))
        return None
    locators = _locators(raw.get("locators"), report)
    key = element_key(kind, label, name_attr)
    if not key or (not label and not locators):
        return None
    out: dict = {"kind": kind, "key": key, "label": label, "role": slug(raw.get("role"), 30),
                 "required": bool(raw.get("required")), "locators": locators}
    if kind == "field":
        out["type"] = ftype if ftype in FIELD_TYPES else "other"
        options = raw.get("options")
        if isinstance(options, list) and options:
            clean = [words(o, MAX_OPTION) for o in options[:MAX_OPTIONS + 1] if isinstance(o, (str, int))]
            if len(options) > MAX_OPTIONS or any(not o or data_like(o) for o in clean):
                report.append((label, "choices look like data or are too many"))   # a customer list, not the app's own
            else:
                out["options"] = clean
    out["risk"] = risk_of(kind, label, name_attr)
    return out


def sanitize_observation(raw: Any) -> tuple[dict | None, list[tuple[str, str]]]:
    """Reduce an observation to structure. Returns (clean observation or None, what was dropped and why).
    The result never holds a field value, a table row or anything that looks like data."""
    report: list[tuple[str, str]] = []
    if not isinstance(raw, dict) or raw.get("v") != VERSION:
        return None, [("observation", "not version 1")]
    product = slug(raw.get("product"), 40)
    if not product or not isinstance(raw.get("url"), str):
        return None, [("observation", "needs a product and a url")]
    route = route_pattern(raw["url"])
    title = words(raw.get("title"))
    if data_like(title):
        report.append(("title", "looks like data"))
        title = ""
    path = [words(p, 40) for p in (raw.get("nav_path") or [])[:MAX_PATH] if isinstance(p, str)]
    path = [p for p in path if p and not data_like(p)]
    if "{who}" in route:                            # the title of somebody's page is their name
        title, path = "", []
    menu, listed = [], {route}
    for m in (raw.get("menu") or [])[:MAX_MENU * 2]:
        if not (isinstance(m, dict) and isinstance(m.get("url"), str) and len(menu) < MAX_MENU):
            continue
        to, name, group = route_pattern(m["url"]), words(m.get("title"), 40), words(m.get("group"), 40)
        if to in listed or "{" in to or not name or data_like(name) or data_like(group):
            continue
        listed.add(to)
        menu.append({"route": to, "key": screen_key(to), "title": name, "group": group})
    elements, seen = [], set()
    for e in (raw.get("elements") or [])[:MAX_ELEMENTS]:
        clean = _element(e, report)
        if clean and clean["key"] not in seen:
            seen.add(clean["key"])
            elements.append(clean)
    tables = []
    for t in (raw.get("tables") or [])[:MAX_TABLES]:
        if isinstance(t, dict):
            if "rows" in t:
                report.append(("table rows", "values are never kept"))
            cols = [words(c, 40) for c in (t.get("columns") or [])[:MAX_COLUMNS] if isinstance(c, str)]
            tables.append({"columns": [c for c in cols if c and not data_like(c)]})
    clean_obs = {"v": VERSION, "product": product, "host": words(raw.get("host"), 100).lower(), "route": route,
                 "key": screen_key(route), "title": title, "kind": raw.get("kind") if raw.get("kind") in SCREEN_KINDS else "other",
                 "nav_path": path, "filters": query_names(raw["url"]), "elements": elements, "tables": tables, "menu": menu}
    clean_obs["signature"] = signature(clean_obs)
    return clean_obs, report


def signature(obs: dict) -> str:
    """A fingerprint of a screen's structure, so a change in the app is noticed. Order doesn't matter."""
    parts = sorted(f"{e['kind']}|{slug(e['label'])}|{e.get('type', '')}" for e in obs.get("elements", []))
    parts += sorted("col|" + slug(c) for t in obs.get("tables", []) for c in t["columns"])
    return hashlib.sha1(("\n".join([obs.get("route", ""), *parts])).encode()).hexdigest()[:16]
