"""Which plans of the language model may be run again without it, and running them.

Only what is safe to repeat blindly: opening screens and reading data. Nothing that changes
anything, nothing that depends on what an earlier step found, nothing with free text in it (so no
names are ever remembered) and nothing with a date ("last month" means another month later)."""

from __future__ import annotations

import re

from . import intents, protocol

# Words that point at something said or shown before, so the same words can mean something else.
POINTING = {"it", "them", "those", "these", "that", "this", "same", "again", "also", "instead", "only",
            "next", "previous", "back", "him", "her", "their", "there", "here", "one", "ones", "other",
            "another", "first", "second", "third", "last", "more", "now", "then", "not"}
KINDS = {"navigate": ("screens", "screen"), "query": ("queries", "name")}
MAX_CALLS = 3


def normalize(text: str) -> str:
    return " ".join(t.low for t in intents.tokenize(text))


def keepable(text: str, manifest: dict, calls: list[dict], today) -> list[dict] | None:
    """The calls to remember for these words, or None."""
    toks = intents.tokenize(text)
    if not toks or not 0 < len(calls) <= MAX_CALLS or {t.low for t in toks} & POINTING:
        return None
    if intents.find_dates(toks, today) or re.search(r"\d", text):
        return None
    out = []
    for c in calls:
        kind = KINDS.get(c["tool"])
        args = c["args"]
        item = kind and protocol.find(manifest, kind[0], args.get(kind[1], ""))
        if not item or set(args) - {kind[1], "params"}:
            return None
        for name, value in (args.get("params") or {}).items():
            spec = item["params"].get(name)
            if not spec or spec["type"] not in ("enum", "boolean") or not isinstance(value, (str, bool)):
                return None
        out.append({"tool": c["tool"], "args": args})
    return out
