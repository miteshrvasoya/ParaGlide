"""Large apps: keep the model's prompt small, whatever the size of the app.

The items whose words fit the request best are described in full. The others are only named,
because the model can link "lorries" to "Fuel logs" where matching words can't. In tests,
leaving them out cost accuracy and an extra round. When even the names are too many (about
500 screens), the model gets the app's areas instead. It can look anything up with
`find_functions`, which is answered here, without asking the app. Small apps are sent whole.
"""

from __future__ import annotations

import difflib
import math
from collections import Counter
from functools import lru_cache

from . import intents
from . import words as lang

SHOWN = {"screens": 30, "queries": 15, "actions": 15, "tasks": 10}
FOUND = 8                       # of each kind, for find_functions
AREAS = 40                      # names of areas listed
NAMES = 9000                    # characters for the names of all other items
TOOL = "find_functions"
# Matched words count by where they are.
TITLE, KEYWORD, GROUP, DETAIL = 3.0, 3.0, 1.0, 0.7
# Say nothing about which screen is meant. (Not intents.FILLERS: "list" or "new" may be a title.)
EMPTY = {"a", "an", "the", "of", "and", "or", "to", "in", "on", "at", "for", "from", "by", "with", "is", "are",
         "was", "were", "be", "do", "doe", "did", "i", "me", "my", "we", "us", "our", "you", "it", "that", "this",
         "which", "what", "who", "where", "how", "show", "open", "see", "want", "need", "please", "can", "not"}


def is_large(manifest: dict) -> bool:
    return any(len(manifest.get(kind, [])) > n for kind, n in SHOWN.items())


def _stems(text: str) -> set[str]:
    return {s for w in lang.words(lang.normalize(text)) for s in (intents.stem(w), intents.plain(w))
            if s not in EMPTY}


@lru_cache(maxsize=20_000)
def _weights(title: str, group: str, ident: str, keywords: tuple, detail: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for text, weight in ((detail, DETAIL), (group, GROUP), (" ".join(intents.split_ident(ident)), 1.5),
                         (" ".join(keywords), KEYWORD), (title, TITLE)):
        for s in _stems(text):
            out[s] = max(weight, out.get(s, 0))
    return out


def _words_of(item: dict) -> dict[str, float]:
    detail = [item.get("description", "")]
    for name, spec in item["params"].items():
        detail += [" ".join(intents.split_ident(name)), *map(str, spec.get("enum") or [])]
    return _weights(item["title"], item.get("group", ""), item["id"], tuple(item["keywords"]),
                    " ".join(detail))


def rank(items: list[dict], text: str, before: str = "") -> list[tuple[float, int]]:
    """(score, position) of the items that share words with the request, best first. `before`
    is what was said earlier, which counts for less ("only the unpaid ones")."""
    weights = [_words_of(item) for item in items]
    common = Counter(w for ws in weights for w in ws)

    # For each word said, the app's words it may mean: {word: how sure}
    asked: dict[str, dict[str, float]] = {}
    for said, factor in ((before, 0.3), (text, 1.0)):
        for word in _stems(said):
            if word in common:
                asked[word] = {word: factor}
            elif len(word) > 3:                    # misspelled, or another form: "expire", "expiring"
                near = set(difflib.get_close_matches(word, common, 3, 0.75))
                near |= {other for other in common if len(other) > 3 and _root(word, other)}
                if near:
                    asked[word] = dict.fromkeys(near, 0.6 * factor)
    scores, covered_by = [0.0] * len(items), [set() for _ in items]
    for means in asked.values():
        hits = {i: max(means[w] * ws[w] for w in both) for i, ws in enumerate(weights)
                if (both := means.keys() & ws.keys())}
        for i, best in hits.items():               # few items have it: it says more
            scores[i] += best * math.log(1 + len(items) / len(hits))
            covered_by[i] |= means.keys()
    scored = []
    for i, (score, ws) in enumerate(zip(scores, weights)):
        if score:
            title = {w for w in ws if ws[w] >= TITLE}
            covered = len(title & covered_by[i]) / len(title) if title else 0
            scored.append((score * (1 + covered), i))
    return sorted(scored, key=lambda s: (-s[0], s[1]))


def _root(a: str, b: str) -> bool:
    """expire / expiring, reconcile / reconciliation"""
    n = min(len(a), len(b))
    same = next((i for i in range(n) if a[i] != b[i]), n)
    return same >= 5 and same >= n - 2


def pick(manifest: dict, text: str, before: str = "", screen: str = "") -> dict:
    """The manifest with only what fits the request. Places left over go to the current
    screen, its neighbours, and then the app's first items."""
    if not is_large(manifest):
        return manifest
    out = dict(manifest)
    here = next((s for s in manifest["screens"] if screen in (s["id"], s["title"])), None) if screen else None
    hidden = {}
    for kind, limit in SHOWN.items():
        items = manifest[kind]
        if len(items) <= limit:
            continue
        order = [i for _, i in rank(items, text, before)]
        if kind == "screens" and here:
            order.insert(limit // 2, items.index(here))
            order += [i for i, s in enumerate(items) if s["group"] == here["group"]]
        order = list(dict.fromkeys([*order, *range(len(items))]))[:limit]
        out[kind] = [items[i] for i in order]
        hidden[kind] = len(items) - limit
    groups = Counter(s["group"] for s in manifest["screens"] if s["group"])
    out["hidden"] = hidden
    out["named"], room = {}, NAMES
    for kind in hidden:
        text = _names(manifest[kind], {x["id"] for x in out[kind]})
        if len(text) <= room:
            out["named"][kind] = text
            room -= len(text)
    out["areas"] = [] if "screens" in out["named"] else [g for g, _ in groups.most_common(AREAS)]
    return out


@lru_cache(maxsize=20_000)
def _name(ident: str, title: str) -> str:
    told = _stems(" ".join(intents.split_ident(ident))) >= _stems(title)
    return ident if told else f"{ident} ({title})"


def _names(items: list[dict], without: set[str]) -> str:
    """The ids by area, with the title where the id doesn't tell it."""
    areas: dict[str, list[str]] = {}
    for x in items:
        if x["id"] not in without:
            areas.setdefault(x.get("group", ""), []).append(_name(x["id"], x["title"]))
    return "\n".join((f"  {area}: " if area else "  ") + ", ".join(ids) for area, ids in areas.items())


def find(manifest: dict, words: str) -> dict[str, list[dict]]:
    """What find_functions gives: the best few items of each kind."""
    out = {}
    area = " ".join(words.lower().split())
    for kind in SHOWN:
        items = manifest[kind]
        best = [x for x in items if x.get("group", "").lower() == area][:AREAS] or \
            [items[i] for _, i in rank(items, words)[:FOUND]]
        if best:
            out[kind] = best
    return out
