"""Checking airhail.json, the file that describes an app without JavaScript."""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Any

from . import protocol, retrieval, safety

SCHEMA = json.loads((Path(__file__).parent / "config.schema.json").read_text(encoding="utf-8"))
HOLE = re.compile(r"\{([\w.\-]+)\}")
KINDS = {"object": dict, "array": list, "string": str, "boolean": bool, "number": (int, float)}


def _kind(value: Any, name: str) -> bool:
    return isinstance(value, KINDS[name]) and not (name == "number" and isinstance(value, bool))


def _shape(value: Any, schema: dict, where: str) -> list[str]:
    """Problems with the file's shape. Covers the parts of JSON Schema that ours uses."""
    if "$ref" in schema:
        schema = SCHEMA["definitions"][schema["$ref"].rsplit("/", 1)[1]]
    if "anyOf" in schema:
        options = [_shape(value, s, where) for s in schema["anyOf"]]
        return [] if [] in options else options[1 if isinstance(value, dict) else 0]
    if "enum" in schema:
        ok = any(value == v and type(value) is type(v) for v in schema["enum"])
        return [] if ok else [f"{where}: must be one of {', '.join(map(str, schema['enum']))}"]
    kinds = schema.get("type", [])
    kinds = [kinds] if isinstance(kinds, str) else kinds
    if kinds and not any(_kind(value, k) for k in kinds):
        return [f"{where}: must be {' or '.join(kinds)}"]
    out = []
    if isinstance(value, dict):
        known, rest = schema.get("properties", {}), schema.get("additionalProperties", True)
        out += [f"{where}: \"{k}\" is missing" for k in schema.get("required", []) if k not in value]
        for k, v in value.items():
            at = f"{where}.{k}" if where else k
            if k in known:
                out += _shape(v, known[k], at)
            elif rest is False:
                near = difflib.get_close_matches(k, known, 1)
                out.append(f"{at}: unknown setting" + (f"; did you mean \"{near[0]}\"?" if near else ""))
            elif isinstance(rest, dict):
                out += _shape(v, rest, at)
    elif isinstance(value, list) and "items" in schema:
        for i, v in enumerate(value):
            out += _shape(v, schema["items"], f"{where}[{i}]")
    return out


def _spec(p: Any) -> dict:
    return {"type": p} if isinstance(p, str) else p


def check(config: Any) -> tuple[list[str], list[str]]:
    """(errors, warnings) in a config."""
    errors = _shape(config, SCHEMA, "")
    if errors:
        return errors, []
    warnings: list[str] = []
    for name, value in (config.get("api", {}).get("headers") or {}).items():
        literal = re.sub(r"\{[^}]*\}", "", value).strip()
        if (safety.is_secret_field(name.replace("-", " ")) or re.search(r"auth|key", name, re.I)) \
                and literal.lower() not in ("", "bearer", "token", "basic"):
            errors.append(f"api.headers.{name}: anyone can read this file, so it can't hold a key. "
                          "Take it from the page, for example {localStorage:token}")

    def params(where: str, x: dict, path: str, extra: set[str] = frozenset()) -> None:
        specs = {k: _spec(v) for k, v in (x.get("params") or {}).items()}
        for name, s in specs.items():
            if safety.is_secret_field(name, s.get("as", "")):
                errors.append(f"{where}.params.{name}: passwords and other secrets can't be spoken; leave it out")
            if s["type"] == "enum" and not s.get("enum") and not s.get("values"):
                errors.append(f"{where}.params.{name}: an enum needs \"enum\" or \"values\"")
            odd = set(s.get("values", {})) ^ set(s.get("enum", [])) if s.get("values") and s.get("enum") else set()
            if odd:
                errors.append(f"{where}.params.{name}: \"enum\" and \"values\" differ in {', '.join(sorted(odd))}")
        names = set(specs) | {s["as"] for s in specs.values() if s.get("as")} | extra
        errors.extend(f"{where}: {{{h}}} in the path has no param" for h in HOLE.findall(path) if h not in names)

    screens = config.get("screens") or {}
    for sid, s in screens.items():
        if re.match(r"[a-z][a-z0-9+.\-]*:|//", s["path"], re.I):
            errors.append(f"screens.{sid}.path: must be an address inside the app, such as \"/invoices\"")
        params(f"screens.{sid}", s, s["path"])
    for kind in ("search", "queries", "actions", "tasks"):
        for ident, x in (config.get(kind) or {}).items():
            where, req = f"{kind}.{ident}", x["request"]
            if re.match(r"[a-z][a-z0-9+.\-]*:|//", req["path"], re.I) or ".." in req["path"].split("/"):
                errors.append(f"{where}.request.path: must be relative to api.base")
            reads = req.get("method", "GET") == "GET" or req.get("readOnly")
            if kind in ("search", "queries") and not reads:
                errors.append(f"{where}: {req['method']} may change data. Make it an action, or set "
                              "readOnly if it only reads")
            if kind in ("actions", "tasks") and not reads and x.get("risk") == "safe":
                warnings.append(f"{where}: will still ask first, because {req['method']} may change data")
            if req.get("readOnly") and req.get("method") in ("PUT", "PATCH", "DELETE"):
                errors.append(f"{where}: a {req['method']} is never read-only")
            if kind == "search":
                hole = HOLE.findall(req["path"])
                params(where, {}, req["path"], {x.get("param") or (hole[0] if hole else "q")})
                if x.get("screen") and x["screen"] not in screens:
                    warnings.append(f"{where}.screen: \"{x['screen']}\" isn't in this file (fine if it is in a menu)")
                target = screens.get(x.get("screen"), {}).get("params") or {}
                if x.get("screen") in screens:
                    errors.extend(f"{where}.params.{p}: the screen has no such param"
                                  for p in x.get("params") or {} if p not in target)
            else:
                params(where, x, req["path"])
    for kind in ("screens", "queries", "actions", "tasks"):
        n = len(config.get(kind) or {})
        if n > protocol.MAX_ITEMS:
            errors.append(f"{kind}: {n} is too many (at most {protocol.MAX_ITEMS})")
        elif n > retrieval.SHOWN[kind]:
            warnings.append(f"{kind}: with {n}, the language model is shown the {retrieval.SHOWN[kind]} that fit a "
                            "request best. Clear titles and keywords in people's own words decide which")
    if not errors:
        try:
            protocol.normalize_manifest(manifest_of(config))
        except protocol.ManifestError as e:
            errors.append(str(e))
    return errors, warnings


def manifest_of(config: dict) -> dict:
    """What the SDK would tell the server about this app."""
    def params(x: dict, path: str) -> dict:
        out = {}
        for name, raw in (x.get("params") or {}).items():
            s = _spec(raw)
            out[name] = {k: s[k] for k in ("type", "description", "enum", "required", "of") if k in s}
            if s.get("values") and not s.get("enum"):
                out[name].update(type="enum", enum=list(s["values"]))
            if {name, s.get("as")} & set(HOLE.findall(path)):
                out[name]["required"] = True
        return out

    def named(ident: str, x: dict, path: str) -> dict:
        return {"id": ident, **{k: x[k] for k in ("title", "group", "description", "keywords") if k in x},
                "params": params(x, path)}

    out = {"app": config.get("app") or {},
           "screens": [named(i, s, s["path"]) for i, s in (config.get("screens") or {}).items()],
           "search": [{"type": t, **{k: s[k] for k in ("description", "keywords") if k in s}}
                      for t, s in (config.get("search") or {}).items()]}
    for kind in ("queries", "actions", "tasks"):
        out[kind] = []
        for ident, x in (config.get(kind) or {}).items():
            reads = x["request"].get("method", "GET") == "GET" or x["request"].get("readOnly")
            out[kind].append({**named(ident, x, x["request"]["path"]),
                              "risk": "blocked" if x.get("risk") == "blocked" else
                                      x.get("risk", "safe") if reads else "confirm"})
    return out
