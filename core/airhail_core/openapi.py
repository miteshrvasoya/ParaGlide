"""Turning an OpenAPI (or Swagger 2) description into the parts of airhail.json.

Requests that read become questions or searches. Requests that change something are only
taken when asked for by name, and always need the person's yes. Whatever can't be said in a
sentence (files, lists of objects, passwords) is left out, with the reason.
"""

from __future__ import annotations

import fnmatch
import re
from typing import Any

from . import safety
from .names import singular
from .names import words as _words

METHODS = ("get", "post", "put", "patch", "delete")
READ_VERBS = {"get", "list", "fetch", "retrieve", "show", "find", "read", "search", "query", "all", "index"}
SIGN_IN = re.compile(r"/(log-?in|log-?out|sign-?in|sign-?up|sign-?out|auth|oauth2?|tokens?|sessions?|"
                     r"passwords?|register|refresh|health|metrics|openapi)(/|$|\.)", re.I)
SEARCH_PARAMS = ("q", "query", "search", "term", "keyword", "text", "s")
NOT_SAID = {"page", "limit", "offset", "per_page", "perpage", "page_size", "pagesize", "cursor", "size",
            "skip", "take", "sort", "order", "order_by", "orderby", "sort_by", "fields", "include", "expand",
            "format", "locale", "lang"}
MAX_PARAMS = 12


class SpecError(ValueError):
    pass


class _Skip(Exception):
    """This endpoint can't be used, and why."""


def _camel(words: list[str]) -> str:
    words = [a for w in words if (a := re.sub(r"[^A-Za-z0-9]", "", w))]
    s = "".join(w.lower() if i == 0 else w[0].upper() + w[1:].lower() for i, w in enumerate(words))
    return s if re.match(r"[a-z]", s) else "x" + s


class Importer:
    def __init__(self, spec: Any):
        if not isinstance(spec, dict) or not isinstance(spec.get("paths"), dict):
            raise SpecError("this isn't an OpenAPI file: it has no \"paths\"")
        self.spec = spec
        self.swagger = str(spec.get("swagger", "")).startswith("2")

    # -- reading the file ------------------------------------------------------
    def ref(self, node: Any, seen: tuple = ()) -> dict:
        """Follow $ref and join allOf."""
        if not isinstance(node, dict):
            return {}
        if "$ref" in node:
            path = str(node["$ref"])
            if not path.startswith("#/"):
                raise _Skip(f"it refers to another file ({path[:60]})")
            if path in seen or len(seen) > 20:
                raise _Skip("its data refers to itself")
            at: Any = self.spec
            for part in path[2:].split("/"):
                part = part.replace("~1", "/").replace("~0", "~")
                at = at.get(part) if isinstance(at, dict) else None
            if at is None:
                raise _Skip(f"{path[:60]} is missing from the file")
            return self.ref(at, (*seen, path))
        if isinstance(node.get("allOf"), list):
            out = {k: v for k, v in node.items() if k != "allOf"}
            for part in node["allOf"]:
                p = self.ref(part, seen)
                out = {**p, **out, "properties": {**(p.get("properties") or {}), **(out.get("properties") or {})},
                       "required": [*(p.get("required") or []), *(out.get("required") or [])]}
            return out
        for key in ("anyOf", "oneOf"):                     # "string or null"
            real = [x for x in node.get(key) or [] if isinstance(x, dict) and x.get("type") != "null"]
            if len(real) == 1:
                return {**{k: v for k, v in node.items() if k != key}, **self.ref(real[0], seen)}
        return node

    def base(self) -> str:
        if self.swagger:
            return self.spec.get("basePath") or "/"
        servers = self.spec.get("servers") or [{}]
        url = servers[0].get("url") if isinstance(servers[0], dict) else None
        return url if url and "{" not in url else "/"

    # -- one value -------------------------------------------------------------
    def param(self, name: str, schema: dict, description: str = "", required: bool = False) -> dict:
        kind = schema.get("type")
        if isinstance(kind, list):
            kind = next((k for k in kind if k != "null"), None)
        if schema.get("format") == "binary" or kind == "file":
            raise _Skip(f"\"{name}\" is a file")
        out: dict = {"type": "string"}
        values = [v for v in schema.get("enum") or [] if v is not None]
        if values:
            nice = {" ".join(_words(str(v))).lower() or str(v): v for v in values}
            out = {"type": "enum", "enum": list(nice)}
            if any(k != v for k, v in nice.items()):
                out = {"type": "enum", "values": nice}
        elif kind == "boolean":
            out["type"] = "boolean"
        elif kind in ("integer", "number"):
            if re.search(r"(^|[_.\-])id$|Id$", name):
                out.update(type="id", send="number")
            else:
                out["type"] = "number"
        elif kind == "string" and schema.get("format") in ("date", "date-time"):
            out["type"] = "date"
        elif kind in ("array", "object") or schema.get("properties"):
            raise _Skip(f"\"{name}\" is a list or a group of values")
        text = " ".join(str(description or schema.get("description") or "").split())[:200]
        if text:
            out["description"] = text
        if required:
            out["required"] = True
        return out

    def add(self, params: dict, name: str, schema: Any, description: str, required: bool, where: str) -> None:
        """Add a value people can say, or leave it out if the request works without it."""
        if name.lower() in NOT_SAID and not required:
            return
        if safety.is_secret_field(name):
            if required:
                raise _Skip(f"it needs \"{name}\", which must not be spoken")
            return
        try:
            p = self.param(name, self.ref(schema), description, required)
        except _Skip:
            if required:
                raise
            return
        ident = _camel(_words(name)) or "value"
        while ident in params:
            ident += "2"
        if ident != name:
            p["as"] = name
        if where:
            p["in"] = where
        params[ident] = p

    def body(self, params: dict, schema: dict, prefix: str = "", required: bool = True, depth: int = 0) -> None:
        needed = set(schema.get("required") or []) if required else set()
        for name, raw in (schema.get("properties") or {}).items():
            must = name in needed
            try:
                s = self.ref(raw)
            except _Skip:
                if must:
                    raise
                continue
            if s.get("readOnly"):
                continue
            if s.get("properties") and depth < 2:
                self.body(params, s, f"{prefix}{name}.", must, depth + 1)
            else:
                self.add(params, prefix + name, s, "", must, "")

    # -- one endpoint ----------------------------------------------------------
    def endpoint(self, method: str, path: str, op: dict, shared: list) -> tuple[str, dict]:
        """("queries" | "search" | "actions", entry), or _Skip."""
        if op.get("deprecated"):
            raise _Skip("it is deprecated")
        if SIGN_IN.search(path):
            raise _Skip("it is about signing in or the server itself")
        params: dict = {}
        body = None
        merged = {}
        for raw in [*shared, *(op.get("parameters") or [])]:
            p = self.ref(raw)
            merged[(p.get("in"), p.get("name"))] = p
        for (where, name), p in merged.items():
            if where == "body":
                body = self.ref(p.get("schema"))
            elif where == "formData":
                raise _Skip("it takes a form, not JSON")
            elif where in ("header", "cookie"):
                if p.get("required"):
                    raise _Skip(f"it needs the {where} \"{name}\"; add it to api.headers yourself if you want this one")
            elif where in ("path", "query") and name:
                schema = p.get("schema") or p
                self.add(params, name, schema, p.get("description") or "", where == "path" or bool(p.get("required")),
                         "query" if where == "query" and method not in ("get", "delete") else "")
        owner = re.search(r"([^/{}]+)/\{id\}", path)          # /orders/{id}: the id of an order
        if owner and _words(owner[1]) and "id" in params:
            params["id"]["of"] = " ".join([*_words(owner[1])[:-1], singular(_words(owner[1])[-1])]).lower()
        content = self.ref(op.get("requestBody")).get("content") if op.get("requestBody") else None
        if content:
            media = next((v for k, v in content.items() if "json" in k), None)
            if media is None:
                raise _Skip("it takes a file or a form, not JSON")
            body = self.ref(media.get("schema"))
        if body is not None:
            if body.get("type") == "array" or not body.get("properties"):
                raise _Skip("it takes a list or free-form data")
            self.body(params, body)
        if len(params) > MAX_PARAMS:
            keep = [k for k, v in params.items() if v.get("required")]
            if len(keep) > MAX_PARAMS:
                raise _Skip(f"it needs {len(keep)} values, too many to say")
            keep += [k for k in params if k not in keep][:MAX_PARAMS - len(keep)]
            params = {k: params[k] for k in params if k in keep}

        nouns = [w for part in path.split("/") if part and "{" not in part for w in _words(part)
                 if not re.fullmatch(r"api|v\d+|rest", w, re.I)]
        summary = " ".join(str(op.get("summary") or "").split()).rstrip(".")
        title = summary or " ".join(_words(op.get("operationId") or "")) or f"{method} {' '.join(nouns)}"
        if method == "get":
            words = title.split()
            while len(words) > 1 and words[0].lower() in READ_VERBS | {"the", "a", "an", "of"}:
                words = words[1:]                   # "List invoices": people say "invoices"
            title = " ".join(words)
        title = (title[:1].upper() + title[1:])[:80]
        entry: dict = {"title": title}
        text = " ".join(str(op.get("description") or "").split())[:200]
        if text and text.lower() != title.lower():
            entry["description"] = text
        request: dict = {"path": path.lstrip("/")}
        if method != "get":
            risk = "blocked" if safety.is_money_action(op.get("operationId") or "", title, path) else "confirm"
            entry.update(params=params, request={"method": method.upper(), **request}, risk=risk)
            return "actions", {k: v for k, v in entry.items() if v != {}}

        items, shape = self.items(op)
        find = next((k for k, v in params.items() if v.get("as", k).lower() in SEARCH_PARAMS), None)
        name = next((n for n in ("title", "name", "label", "number", "code", "subject") if n in shape), None)
        if find and items is not None and name and not any(
                v.get("required") for k, v in params.items() if k != find):
            entry = {"request": request, "param": params[find].get("as", find), "title": f"{{{name}}}"}
            if items:
                entry["items"] = items
            return "search", {**({"description": text} if text else {}), **entry}
        entry.update(params=params, request=request)
        if items:
            entry["pick"] = items
        return "queries", {k: v for k, v in entry.items() if v != {}}

    def items(self, op: dict) -> tuple[str | None, dict]:
        """Where the list is in the answer ("" = the answer itself), and the fields of one item."""
        try:
            responses = op.get("responses") or {}
            ok = self.ref(next((v for k, v in responses.items() if str(k).startswith("2")), {}))
            schema = ok.get("schema") or next(
                (v.get("schema") for k, v in (ok.get("content") or {}).items() if "json" in k), {})
            schema = self.ref(schema)
            if schema.get("type") == "array":
                return "", self.ref(schema.get("items")).get("properties") or {}
            lists = [(k, self.ref(v)) for k, v in (schema.get("properties") or {}).items()]
            lists = [(k, v) for k, v in lists if v.get("type") == "array"]
            if len(lists) == 1:
                return lists[0][0], self.ref(lists[0][1].get("items")).get("properties") or {}
        except _Skip:
            pass
        return None, {}

    # -- all of it -------------------------------------------------------------
    def run(self, include: list[str] = (), exclude: list[str] = ()) -> tuple[dict, list[tuple[str, str]]]:
        """(config, [(endpoint, what became of it)]). Patterns look like "POST /invoices*";
        without a method they mean any, without `include` all that only read."""
        def hit(patterns, method: str, path: str) -> bool:
            for p in patterns:
                m = re.match(r"(?:(\w+)\s+)?(\S+)$", p.strip())
                if m and (not m[1] or m[1].lower() == method) and fnmatch.fnmatchcase(path, m[2]):
                    return True
            return False

        info = self.spec.get("info") if isinstance(self.spec.get("info"), dict) else {}
        config: dict = {"version": 1, "app": {"name": str(info.get("title") or "My app")[:80]},
                        "api": {"base": self.base()}}
        report = []
        for path, item in self.spec["paths"].items():
            if not isinstance(item, dict):
                continue
            for method in METHODS:
                op = item.get(method)
                if not isinstance(op, dict):
                    continue
                what = f"{method.upper()} {path}"
                if hit(exclude, method, path):
                    continue
                if not hit(include, method, path) if include else method != "get":
                    report.append((what, "not chosen" if include else
                                   f"not taken: it may change data. To allow it: --include \"{what}\""))
                    continue
                try:
                    kind, entry = self.endpoint(method, path, op, item.get("parameters") or [])
                except _Skip as why:
                    report.append((what, f"skipped: {why}"))
                    continue
                group = config.setdefault(kind, {})
                nouns = [w for part in path.split("/") if part and "{" not in part for w in _words(part)]
                ident = _camel(_words(str(op.get("operationId") or ""))) if op.get("operationId") else \
                    _camel([method, *nouns, *(["by", "id"] if path.rstrip("/").endswith("}") else [])])
                if kind == "search":                       # its name is what people say: "find customer Ravi"
                    ident = _camel(_words(nouns[-1])) if nouns else ident
                    ident = singular(ident)
                ident, n = ident[:70], 2
                while ident in group:
                    ident, n = f"{ident.rstrip('0123456789')}{n}", n + 1
                group[ident] = entry
                report.append((what, f"{kind}.{ident}" + (" (asks first)" if kind == "actions" else "")))
        return config, report


def merge(old: dict, new: dict) -> dict:
    """Add what's new to a file someone may have edited: what is there stays as it is."""
    def key(x: Any) -> tuple | None:
        r = x.get("request") if isinstance(x, dict) else None
        return (r.get("method", "GET"), str(r["path"]).lstrip("/")) if isinstance(r, dict) and r.get("path") else None

    kinds = ("search", "queries", "actions", "tasks")
    known = {key(x) for k in kinds for x in (old.get(k) or {}).values()}
    out = {**new, **old}
    for kind in kinds:
        if kind not in new:
            continue
        out[kind] = dict(old.get(kind) or {})
        for ident, x in new[kind].items():
            if key(x) in known:
                continue
            name, n = ident, 2
            while name in out[kind]:
                name, n = f"{ident}{n}", n + 1
            out[kind][name] = x
        if not out[kind]:
            del out[kind]
    return out
