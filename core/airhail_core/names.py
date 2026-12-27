"""Names for the ids in a confirmation: "book "Why Stars Hum" (3)" instead of "book id 3".

The names come from what the app itself answered while the request was worked out, never from
the model, so a wrong match shows. Book 1 and member 1 are different things: a name is used
only if the lookup was about the same kind of thing as the param, and nothing contradicts it.
In doubt there is no name and the person sees the id.
"""

from __future__ import annotations

import re
from typing import Any

# Keys that only wrap the answer: {"data": {"items": [...]}}
WRAPPERS = {"data", "items", "item", "results", "result", "rows", "records", "list", "first", "content",
            "value", "values", "matches", "hits", "top", "nodes", "node", "edges"}
VERBS = {"get", "list", "find", "fetch", "search", "all", "show", "read", "lookup", "query", "retrieve", "index"}
JOINTS = {"by", "for", "of", "in", "with", "from", "to", "per", "on"}
NAME_KEYS = ("name", "title", "full name", "display name", "label", "subject", "number", "code")
ID_KEYS = ("id", "number", "no", "code")
MAX_RECORDS = 2000


def words(text: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(text))
    return [w for w in re.split(r"[\W_]+", spaced) if w]


def singular(word: str) -> str:
    w = word.lower()
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if re.search(r"(ss|x|ch|sh)es$", w):
        return w[:-2]
    return w[:-1] if w.endswith("s") and not w.endswith("ss") else w


def kind_of(text: str) -> tuple[str, ...]:
    """What a lookup is about: "listOverdueBooks" -> (overdue, book), "loans by member" -> (loan,)."""
    out: list[str] = []
    for w in map(str.lower, words(text)):
        if w in JOINTS and out:
            break
        if w not in VERBS and w not in JOINTS:
            out.append(singular(w))
    return tuple(out)


def _clean(name: Any) -> str:
    return " ".join(re.sub(r"[\"“”\x00-\x1f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ", str(name)).split())[:60]


def _plain(value: Any) -> bool:
    return isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip() != ""


class Names:
    def __init__(self) -> None:
        self.seen: dict[tuple[tuple[str, ...], str], set[str]] = {}
        self.left = MAX_RECORDS

    def learn(self, manifest: dict, tool: str, args: dict, data: Any) -> None:
        """Remember the records in a lookup's answer."""
        if tool == "search":
            for item in data if isinstance(data, list) else []:
                if isinstance(item, dict):
                    params = item.get("params") if isinstance(item.get("params"), dict) else {}
                    ids = [v for k, v in params.items() if [w.lower() for w in words(k)][-1:] and
                           words(k)[-1].lower() in ID_KEYS] or (list(params.values()) if len(params) == 1 else [])
                    for v in [*ids, item.get("id")]:
                        self._add(kind_of(args.get("type", "")), v, item.get("title"))
        elif tool == "query":
            query = next((q for q in manifest.get("queries", []) if q["id"] == args.get("name")), {})
            kinds = {k for k in (kind_of(query.get("id", "")), kind_of(query.get("title", ""))) if k}
            self._walk(data, kinds)

    def _add(self, kind: tuple[str, ...], ident: Any, name: Any) -> None:
        if kind and _plain(ident) and _plain(name) and _clean(name) and _clean(name) != str(ident):
            self.seen.setdefault((kind, str(ident).strip().lower()), set()).add(_clean(name))

    def _walk(self, data: Any, kinds: set[tuple[str, ...]], depth: int = 0) -> None:
        if depth > 6 or self.left <= 0:
            return
        if isinstance(data, list):
            for x in data:
                self._walk(x, kinds, depth + 1)
            return
        if not isinstance(data, dict):
            return
        self.left -= 1
        flat = {" ".join(words(k)).lower(): v for k, v in data.items()}
        ident = next((flat[k] for k in ID_KEYS if _plain(flat.get(k))), None)
        if ident is not None:
            name = next((flat[k] for k in NAME_KEYS if _plain(flat.get(k)) and flat[k] != ident), None)
            if name is None and flat.get("first name"):
                name = f"{flat['first name']} {flat.get('last name') or ''}"
            for kind in kinds:
                self._add(kind, ident, name)
        for key, value in flat.items():
            if key.endswith(" id"):                      # {"book_id": 3, "book_title": "..."}
                thing = key[:-3]
                self._add(kind_of(thing), value, next(
                    (flat[k] for k in (f"{thing} name", f"{thing} title", thing) if _plain(flat.get(k))), None))
            if isinstance(value, (dict, list)):
                self._walk(value, kinds if key in WRAPPERS else {kind_of(key)} - {()}, depth + 1)

    def of(self, item: dict, params: dict) -> dict[str, str]:
        """{param: name} for the ids among an action's params."""
        out = {}
        for param, value in params.items():
            spec = item["params"].get(param, {})
            if spec.get("of"):
                thing = kind_of(spec["of"])
            else:
                parts = words(param)
                if len(parts) < 2 or parts[-1].lower() not in ("id", "number", "no", "code"):
                    continue                             # just "id" doesn't say what it is the id of
                thing = kind_of(" ".join(parts[:-1]))
            if not thing or not _plain(value):
                continue
            found: set[str] = set()
            for (kind, ident), names in self.seen.items():
                # The last word is the thing itself: "book loans" are loans, not books.
                if ident == str(value).strip().lower() and kind[-1] == thing[-1] and set(thing) <= set(kind):
                    found |= names
            if len(found) == 1:
                out[param] = found.pop()
        return out
