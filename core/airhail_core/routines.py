"""The person's own commands: a phrase that stands for a list of commands.

A step is an ordinary command in words, so it goes through everything a spoken one does: the same
checks, the same questions before a change, the same things that are never run. `{customer}` in the
phrase takes whatever was said in that place, and the steps use it."""

from __future__ import annotations

import re

MAX_PHRASE = 80
MAX_STEP = 200
MAX_STEPS = 8
MAX_ROUTINES = 30
VARIABLE = re.compile(r"\{([^{}]*)\}")
NAME = re.compile(r"[a-z][a-z0-9_]{0,20}")


def clean(text: str) -> str:
    """The words, without the punctuation speech recognizers add around them."""
    return " ".join(w for w in (w.strip('.,!?;:"“”…') for w in str(text).split()) if w)


def check(phrase: str, steps: list) -> tuple[str, list[str]]:
    """(phrase, steps) tidied, or ValueError saying what to change, in words for the person."""
    phrase = clean(phrase)
    steps = [" ".join(str(s).split()) for s in steps if str(s).strip()]
    if len(phrase) > MAX_PHRASE:
        raise ValueError(f"Keep the phrase under {MAX_PHRASE} characters.")
    words = phrase.split()
    if len(words) < 2 or all(VARIABLE.fullmatch(w) for w in words):
        raise ValueError("Use at least two words, so it isn't said by accident.")
    for w in words:
        if ("{" in w or "}" in w) and not (VARIABLE.fullmatch(w) and NAME.fullmatch(w[1:-1])):
            raise ValueError("Write a variable as its own word, like {customer}.")
    names = [w[1:-1] for w in words if VARIABLE.fullmatch(w)]
    if len(names) != len(set(names)):
        raise ValueError("Each variable can be in the phrase once.")
    if any(VARIABLE.fullmatch(a) and VARIABLE.fullmatch(b) for a, b in zip(words, words[1:])):
        raise ValueError("Put a word between two variables, so it's clear where one ends.")
    if not 0 < len(steps) <= MAX_STEPS:
        raise ValueError(f"Add between 1 and {MAX_STEPS} steps.")
    if any(len(s) > MAX_STEP for s in steps):
        raise ValueError(f"Keep each step under {MAX_STEP} characters.")
    used = {n for s in steps for n in VARIABLE.findall(s)}
    if extra := used - set(names):
        raise ValueError(f"{{{sorted(extra)[0]}}} is in a step but not in the phrase.")
    if unused := set(names) - used:
        raise ValueError(f"{{{sorted(unused)[0]}}} is in the phrase but no step uses it.")
    return phrase, steps


def shape(phrase: str) -> str:
    """Two phrases with the same shape would be said the same way."""
    return VARIABLE.sub("{}", phrase.casefold())


def match(text: str, routines: list[dict]) -> tuple[dict, list[str]] | None:
    """The routine these words ask for, with its steps filled in. The one with most fixed words wins."""
    said = clean(text)
    best = None
    for r in routines:
        parts = VARIABLE.split(r["phrase"])                 # words, name, words, name, words
        pattern = "".join("(.+?)" if i % 2 else re.escape(p) for i, p in enumerate(parts))
        found = re.fullmatch(pattern, said, re.I)
        fixed = sum(len(p.split()) for p in parts[::2])
        if found and (best is None or fixed > best[0]):
            values = dict(zip(parts[1::2], found.groups()))
            best = (fixed, r, [VARIABLE.sub(lambda m: values[m[1]], s) for s in r["steps"]])
    return (best[1], best[2]) if best else None
