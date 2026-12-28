"""Names in what was heard: "Ravishama" -> "Ravi Sharma", when the app has told us about them."""

from __future__ import annotations

import difflib
import re

from datetime import date

from .words import WORD

# How alike two names must sound. In between, it could also be someone the app didn't tell us
# about ("Amit Patel" is 0.84 like "Anita Patel"), so the person is asked.
LIKELY, CERTAIN = 0.8, 0.9
# Letters that sound alike, or that Whisper swaps in Indian names.
SOUNDS = [("ph", "f"), ("bh", "b"), ("dh", "d"), ("th", "t"), ("kh", "k"), ("gh", "g"), ("sh", "s"),
          ("ch", "c"), ("ck", "k"), ("w", "v"), ("z", "s"), ("q", "k"), ("y", "i"), ("h", "")]


def _sound(text: str) -> str:
    text = text.lower()
    for a, b in SOUNDS:
        text = text.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", text)


def _alike(a: str, b: str) -> float:
    """Consonants count for more: accents change vowels ("Rave Shema" is Ravi Sharma)."""
    def ratio(x, y):
        return difflib.SequenceMatcher(None, x, y).ratio()

    def bones(x):
        return x[:1] + re.sub("[aeiou]", "", x[1:])
    return 0.4 * ratio(a, b) + 0.6 * ratio(bones(a), bones(b))


def fix_names(text: str, names: list[str], common: set[str] = frozenset()) -> tuple[str, bool]:
    """Replace what sounds like one of the names by that name. Words in `common` (the app's
    screens, everyday words) are never taken for a name on their own. Also returns whether every change is certain."""
    said = list(WORD.finditer(text or ""))
    known = []
    for name in names:
        parts = WORD.findall(name)
        key = _sound("".join(parts))
        if len(key) >= 4:
            known.append((name, len(parts), key))
    found = []
    for start in range(len(said)):
        for size in range(1, 5):
            if start + size > len(said):
                break
            words = [m.group(0) for m in said[start:start + size]]
            if any(w.isdigit() for w in words) or all(w.lower() in common for w in words) \
                    or words[0].lower() in common or words[-1].lower() in common:
                continue
            key = _sound("".join(words))
            for name, n, want in known:
                if abs(size - n) > 1 or key[:1] != want[:1] \
                        or abs(len(key) - len(want)) > max(1, len(want) // 6):    # "Ravi" isn't "Ravi Shah"
                    continue
                if (r := _alike(key, want)) >= LIKELY:
                    exact = "".join(words).lower() == "".join(WORD.findall(name)).lower()
                    found.append((r + exact, size, start, name))
    # The best matches first; two names can't share a word, and two equally good ones are a guess.
    out, taken, certain = [], set(), True
    for r, size, start, name in sorted(found, key=lambda f: (-f[0], -f[1])):
        span = set(range(start, start + size))
        rivals = {f[3] for f in found if f[3] != name and f[2] == start and f[1] == size and r - f[0] < 0.03}
        if span & taken:
            continue
        # "Ravi Shah Irma": Ravi Shah is there, but more of it sounds like Ravi Sharma.
        longer = max((f for f in found if f[1] > size and f[0] >= CERTAIN and f[3] != name
                      and span < set(range(f[2], f[2] + f[1]))), default=None)
        if longer:
            r, size, start, name = min(longer[0], LIKELY), *longer[1:]
            span, rivals = set(range(start, start + size)), set()
        taken |= span
        if not rivals:
            certain = certain and r >= CERTAIN
            out.append((said[start].start(), said[start + size - 1].end(), name))
    for a, b, name in sorted(out, reverse=True):
        text = text[:a] + name + text[b:]
    return text, certain


# Everyday words of commands. Together with the app's own titles they are never "corrected".
COMMON = set("""
a all an and any at by create customer customers delete do edit export find for from get give go have her
his how i in invoice invoices is it last list me money month much my new number of on open order orders our
out over overdue owe owes paid payment payments please print product products purchase record report reports
rupees sale sales save search send set show since stock supplier suppliers tell that the their them this
to today total unpaid up us was week were what when where which who with year yesterday you your
""".split())


def common_words(manifest: dict) -> set[str]:
    out = set(COMMON)
    for kind in ("screens", "queries", "actions", "tasks"):
        for item in manifest.get(kind, []):
            for text in (item["title"], item.get("group") or "", *item["keywords"]):
                out.update(w.lower() for w in WORD.findall(text))
    return out


def names_of(manifest: dict) -> list[str]:
    """The names the app gave us, the choices of its filters, and its own longer titles
    ("totals ills" is Total sales)."""
    items = [item for kind in ("screens", "queries", "actions", "tasks") for item in manifest.get(kind, [])]
    choices = [str(c) for item in items for spec in item["params"].values() for c in spec.get("enum") or []]
    titles = [item["title"] for item in items if len(WORD.findall(item["title"])) > 1]
    return list(dict.fromkeys([*(manifest.get("vocabulary") or []), *choices, *titles]))


UNITS = re.compile(r"(\d)\s+(mg|mcg|ml|gm|kg|iu|g)\b", re.IGNORECASE)


# A phone number read out digit by digit can come back as "9.0.33.07.14.26". Four dots or more:
# dates, amounts and versions have fewer.
DOTTED = re.compile(r"(?<![\d.])\d+(?:\.\d+){4,}(?!\.?\d)")


def tidy(text: str) -> str:
    """How people write what was said: "500 mg" is "500mg" in a medicine's name, and a long number
    has no dots in it."""
    def number(m: re.Match) -> str:
        digits = m[0].replace(".", "")
        return digits if len(digits) >= 8 else m[0]
    return DOTTED.sub(number, UNITS.sub(r"\1\2", text or ""))


def unknown_values(text: str, manifest: dict, names: list[str], today: date | None = None) -> list[str]:
    """Names in a command that the app never told us about: "customers in Pune" when only
    customers were listed, or "sales in voices" for "sales invoices". A misheard word that
    isn't corrected would be used as a filter without anyone noticing, so the person is asked.

    Only for apps that gave a list of names (`vocabulary`; otherwise nothing is known to be unknown), and
    not for numbers, which can't be listed ("invoice 1042")."""
    if not manifest.get("vocabulary"):         # the titles and choices alone say nothing about people
        return []
    from . import intents
    found = intents.match(text, manifest, today)
    if not found:
        return []
    if found.kind == "search":
        values = [str(found.params.get("query", ""))]
    else:
        spec = found.target.get("params", {})
        values = [str(v) for k, v in found.params.items() if spec.get(k, {}).get("type") == "string"]
    known = {w.lower() for name in names for w in WORD.findall(name)}
    return [v for v in values if v and not any(c.isdigit() for c in v)
            and not all(w.lower() in known for w in WORD.findall(v))]
