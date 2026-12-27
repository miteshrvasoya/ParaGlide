"""The contract between an app (through the web SDK) and the AirHail voice server.

An app describes what it can do in a *manifest*:

    {
      "app":     {"name": "Acme Books", "description": "accounting and inventory"},
      "screens": [{"id": "purchaseInvoices", "title": "Purchase invoices",
                   "group": "Purchases", "keywords": ["bills"],
                   "params": {"supplier": {"type": "string"},
                              "from": {"type": "date"}, "to": {"type": "date"},
                              "status": {"type": "enum", "enum": ["paid", "unpaid"]}}}],
      "search":  [{"type": "invoice", "keywords": ["bill"], "description": "..."}],
      "queries": [{"id": "salesSummary", "title": "Sales summary", "params": {...}}],
      "actions": [{"id": "createPurchaseOrder", "params": {...}, "risk": "confirm"}],
      "tasks":   [{"id": "generateReport", "params": {...}}]
    }

and, with every command, a small *context* of the screen the user is on (title,
fields, buttons, a short text summary; never screenshots).

The server answers with *calls* that the SDK runs inside the app, with the user's
own login:

    navigate {screen, params}      open a screen, with filters filled in
    search   {type, query}         look records up through the app
    query    {name, params}        read-only data, to answer a question
    action   {name, params}        do something (risky ones are confirmed first)
    task     {name, params}        start a background job; the user keeps working
    fill     {ref, value, enter?}  set a field on the current screen
    look     {}                    describe the current screen (used after a page load)
    click    {ref}                 press a button on the current screen
    show_results {title, items}    let the user pick one of several matches

Each call gets a result back: {"ok": bool, "data": ..., "error": "..."}.
"""

from __future__ import annotations

import re
from typing import Any

from . import safety

PROTOCOL_VERSION = 1

TOOLS = ("navigate", "search", "query", "action", "task", "fill", "click", "show_results",
         "scroll", "close")
SCROLL_TO = ("up", "down", "left", "right", "top", "bottom")

PARAM_TYPES = ("string", "number", "date", "enum", "boolean", "id")

# Limits keep a hostile or careless page from sending megabytes to the planner.
MAX_ITEMS = 2000             # of each kind; the model sees only what fits, see retrieval.py
MAX_SEARCH = 50
MAX_ENUM = 50
MAX_NAMES = 500
MAX_TEXT = 300
MAX_CONTEXT_TEXT = 4000


class ManifestError(ValueError):
    pass


def _text(value: Any, limit: int = MAX_TEXT) -> str:
    return str(value or "").strip()[:limit]


def _ident(value: Any, what: str) -> str:
    v = _text(value, 80)
    if not re.fullmatch(r"[A-Za-z][\w.\-]*", v):
        raise ManifestError(f"{what} id {value!r} must start with a letter and use letters, "
                            f"digits, '_', '-' or '.'")
    return v


def _params(raw: Any, where: str) -> dict:
    if raw in (None, ""):
        return {}
    if not isinstance(raw, dict):
        raise ManifestError(f"{where}: params must be an object")
    out = {}
    for name, spec in list(raw.items())[:30]:
        name = _ident(name, f"{where} param")
        if isinstance(spec, str):
            spec = {"type": spec}
        spec = dict(spec or {})
        kind = spec.get("type", "string")
        if kind not in PARAM_TYPES:
            raise ManifestError(f"{where}: param {name!r} has unknown type {kind!r} "
                                f"(use one of {', '.join(PARAM_TYPES)})")
        clean = {"type": kind}
        if spec.get("description"):
            clean["description"] = _text(spec["description"])
        if kind == "enum":
            values = [_text(v, 60) for v in (spec.get("enum") or []) if _text(v, 60)]
            if not values:
                raise ManifestError(f"{where}: enum param {name!r} needs a list of values")
            clean["enum"] = values[:MAX_ENUM]
        if spec.get("required"):
            clean["required"] = True
        if spec.get("of"):                              # what an id belongs to, see names.py
            clean["of"] = _text(spec["of"], 60)
        if spec.get("match") in ("search", "model"):    # not for instant commands, see intents
            clean["match"] = spec["match"]
        out[name] = clean
    return out


def _keywords(raw: Any) -> list[str]:
    if isinstance(raw, str):
        raw = [raw]
    return [_text(k, 60).lower() for k in (raw or []) if _text(k, 60)][:30]


def _cut(raw: dict) -> list[str]:
    """What the limits leave out, said to the developer instead of silently dropped."""
    out = []
    for kind, limit in (("screens", MAX_ITEMS), ("search", MAX_SEARCH), ("queries", MAX_ITEMS),
                        ("actions", MAX_ITEMS), ("tasks", MAX_ITEMS), ("vocabulary", MAX_NAMES)):
        items = _list(raw.get(kind))
        if len(items) > limit:
            out.append(f"{kind}: only the first {limit} of {len(items)} are used")
        if kind in ("search", "vocabulary"):
            continue
        for item in _dicts(items, limit):
            params = item.get("params") if isinstance(item.get("params"), dict) else {}
            for name, spec in params.items():
                values = _list(spec.get("enum")) if isinstance(spec, dict) else []
                if len(values) > MAX_ENUM:
                    out.append(f"{kind}: {_text(item.get('id'), 80)}.{_text(name, 80)} has {len(values)} "
                               f"values and only the first {MAX_ENUM} are used; make it a \"string\"")
    return out if len(out) <= 20 else [*out[:20], f"and {len(out) - 20} more"]


def normalize_manifest(raw: dict) -> dict:
    """Check an app's manifest and return a cleaned copy. Raises ManifestError."""
    if not isinstance(raw, dict):
        raise ManifestError("manifest must be an object")
    app = raw.get("app") or {}
    out: dict = {"app": {"name": _text(app.get("name"), 80) or "this app",
                         "description": _text(app.get("description"))},
                 "screens": [], "search": [], "queries": [], "actions": [], "tasks": [],
                 # Names people say (customers, products), to hear them right. Only for speech.
                 "vocabulary": list(dict.fromkeys(v for v in (_text(x, 60) for x in _list(
                     raw.get("vocabulary"))[:MAX_NAMES] if isinstance(x, str)) if v)),
                 "warnings": _cut(raw)}
    seen: set[tuple[str, str]] = set()

    def unique(kind: str, ident: str) -> None:
        if (kind, ident) in seen:
            raise ManifestError(f"two {kind} share the id {ident!r}")
        seen.add((kind, ident))

    for s in (raw.get("screens") or [])[:MAX_ITEMS]:
        sid = _ident(s.get("id"), "screen")
        unique("screens", sid)
        out["screens"].append({
            "id": sid, "title": _text(s.get("title"), 80) or sid,
            "group": _text(s.get("group"), 80),
            "description": _text(s.get("description")),
            "keywords": _keywords(s.get("keywords")),
            "params": _params(s.get("params"), f"screen {sid}"),
            "auto": bool(s.get("auto")),            # found by the SDK, not declared
        })
    for s in (raw.get("search") or [])[:MAX_SEARCH]:
        t = _ident(s.get("type"), "search type")
        unique("search", t)
        out["search"].append({"type": t, "description": _text(s.get("description")),
                              "keywords": _keywords(s.get("keywords"))})
    for kind in ("queries", "actions", "tasks"):
        for s in (raw.get(kind) or [])[:MAX_ITEMS]:
            ident = _ident(s.get("id"), kind[:-1])
            unique(kind, ident)
            item = {"id": ident, "title": _text(s.get("title"), 80) or ident,
                    "description": _text(s.get("description")),
                    "keywords": _keywords(s.get("keywords")),
                    "params": _params(s.get("params"), f"{kind[:-1]} {ident}")}
            if kind != "queries":
                item["risk"] = "blocked" if s.get("risk") == "blocked" or safety.is_money_action(
                    ident, item["title"]) else "confirm" if s.get("risk") == "confirm" else "safe"
            out[kind].append(item)
    return out


def normalize_context(raw: Any) -> dict:
    """The current screen as the SDK saw it, trimmed to a safe size."""
    if not isinstance(raw, dict):
        return {}
    ctx: dict = {"screen": _text(raw.get("screen"), 80), "title": _text(raw.get("title"), 120),
                 "url": _text(raw.get("url"), 300)}
    ctx["dialog"] = _text(raw.get("dialog"), 120)
    ctx["fields"] = [
        {**_control(f), "type": _text(f.get("type"), 20), "value": _text(f.get("value"), 120),
         **({"options": [_text(o, 60) for o in f["options"][:40]]}
            if isinstance(f.get("options"), list) else {}),
         **({"group": _text(f.get("group"), 60)} if f.get("group") else {})}
        for f in _dicts(raw.get("fields"), 80) if f.get("ref")]
    ctx["buttons"] = [
        {**_control(b), **{k: _text(b.get(k), 40) for k in ("kind", "state") if b.get(k)},
         **({"changes": True} if b.get("changes") else {})}
        for b in _dicts(raw.get("buttons"), 120) if b.get("ref")]
    ctx["tables"] = [
        {"title": _text(t.get("title"), 80), "columns": _cells(t.get("columns")),
         "rows": [_cells(r) for r in _list(t.get("rows"))[:30]],
         "total": t["total"] if isinstance(t.get("total"), int) else 0}
        for t in _dicts(raw.get("tables"), 5)]
    ctx["text"] = _text(raw.get("text"), MAX_CONTEXT_TEXT)
    return {k: v for k, v in ctx.items() if v}


def _list(raw: Any) -> list:
    return raw if isinstance(raw, list) else []


def _dicts(raw: Any, limit: int) -> list[dict]:
    return [x for x in _list(raw)[:limit] if isinstance(x, dict)]


def _cells(raw: Any) -> list[str]:
    return [_text(c, 60) for c in _list(raw)[:12]]


def _control(raw: dict) -> dict:
    """What fields and buttons have in common."""
    at = raw.get("at")
    where = isinstance(at, list) and len(at) == 2 and all(type(n) is int and n >= 0 for n in at)
    return {"ref": _text(raw.get("ref"), 20), "label": _text(raw.get("label"), 80),
            **({"row": _text(raw.get("row"), 60)} if raw.get("row") else {}),
            **({"at": at} if where else {})}


def find(manifest: dict, kind: str, ident: str) -> dict | None:
    key = "type" if kind == "search" else "id"
    return next((x for x in manifest.get(kind, []) if x.get(key) == ident), None)


def _missing(item: dict, args: dict) -> list[str]:
    return [p for p, spec in item["params"].items()
            if spec.get("required") and p not in (args.get("params") or {})]


def validate_call(manifest: dict, context: dict, tool: str, args: dict) -> str | None:
    """Return an error message if a planned call can't be right, else None."""
    if tool not in TOOLS:
        return f"unknown tool {tool!r}"
    if not isinstance(args, dict):
        return "args must be an object"
    if tool == "navigate":
        screen = find(manifest, "screens", args.get("screen", ""))
        if not screen:
            return f"no screen called {args.get('screen')!r}"
        bad = [p for p in (args.get("params") or {}) if p not in screen["params"]]
        if bad:
            return f"screen {screen['id']} has no params {bad}"
        missing = _missing(screen, args)
        if missing:
            return f"screen {screen['id']} needs {missing}"
    elif tool in ("query", "action", "task"):
        kind = {"query": "queries", "action": "actions", "task": "tasks"}[tool]
        item = find(manifest, kind, args.get("name", ""))
        if not item:
            return f"no {tool} called {args.get('name')!r}"
        bad = [p for p in (args.get("params") or {}) if p not in item["params"]]
        if bad:
            return f"{tool} {item['id']} has no params {bad}"
        missing = _missing(item, args)
        if missing:
            return f"{tool} {item['id']} needs {missing}"
    elif tool == "search":
        if not find(manifest, "search", args.get("type", "")):
            return f"no search type {args.get('type')!r}"
    elif tool == "scroll":
        if args.get("to") not in (None, "", *SCROLL_TO):
            return f"\"to\" must be one of {', '.join(SCROLL_TO)}"
        if not args.get("to") and not str(args.get("target") or "").strip():
            return 'scroll needs "to" or "target"'
    elif tool in ("fill", "click"):
        pool = context.get("fields" if tool == "fill" else "buttons", [])
        if not any(x.get("ref") == args.get("ref") for x in pool):
            return f"no {('field' if tool == 'fill' else 'button')} {args.get('ref')!r} on this screen"
    return None
