"""Handle simple commands locally, with no LLM call at all.

"open notepad and type hello" becomes [open_app notepad, type "hello"] in
microseconds. Anything this doesn't fully understand goes to the model.
"""

from __future__ import annotations

import re
from urllib.parse import quote_plus

# Phrases mapped straight to key presses.
KEY_COMMANDS = {
    r"(close|exit|quit) (this |the |current )?(window|app|application|program|tab)?": None,
    r"(minimi[sz]e)( (this|the|current) window| it)?": "win+down",
    r"(maximi[sz]e)( (this|the|current) window| it)?": "win+up",
    r"show (the )?desktop|go to (the )?desktop": "win+d",
    r"switch (the )?(window|app)s?|next window": "alt+tab",
    r"select all": "ctrl+a",
    r"copy( (that|this|it))?": "ctrl+c",
    r"paste( (that|this|it))?": "ctrl+v",
    r"cut( (that|this|it))?": "ctrl+x",
    r"undo( (that|this|it))?": "ctrl+z",
    r"redo( (that|this|it))?": "ctrl+y",
    r"save( (this|the|it)( file)?)?": "ctrl+s",
    r"(new|open a new|open new) tab": "ctrl+t",
    r"close (this |the )?tab": "ctrl+w",
    r"refresh|reload( (the |this )?page)?": "f5",
    r"go back": "alt+left",
    r"go forward": "alt+right",
    r"(press )?enter": "enter",
    r"(press )?escape|(press )?esc": "escape",
    r"task manager|open task manager": "ctrl+shift+escape",
    r"(open )?settings": "win+i",
    r"(open )?file explorer|(open )?explorer|open my files": "win+e",
    r"lock (the )?(screen|computer|pc)": None,  # deliberately not automated
}

FILLER = re.compile(r"^(please |hey |ok |okay |can you |could you |would you |just )+", re.I)
SPLIT = re.compile(r"\s*(?:,\s*)?\b(?:and then|then|and|after that)\b\s*", re.I)
URLISH = re.compile(r"^(https?://\S+|(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}(?:/\S*)?)$", re.I)

# Things that sound like "open X" but need the model (it's a file, a setting...).
NOT_APPS = re.compile(r"\b(file|folder|document|email|mail|message|chat|the|my|last|recent|"
                      r"a|an|for|to|with|in|on|of|from|new|this|that|timer|alarm|reminder)\b",
                      re.I)


def _clean(text: str) -> str:
    text = FILLER.sub("", text.strip().rstrip(".!?")).strip()
    return text


def _parse_one(part: str) -> list[dict] | None:
    p = _clean(part)
    low = p.lower()
    if not low:
        return None

    m = re.fullmatch(r"(?:open|go to|visit|browse to)\s+(\S+)", low)
    if m and URLISH.match(m.group(1)):
        url = m.group(1)
        return [{"type": "open_url", "url": url if url.startswith("http") else "https://" + url}]

    m = re.fullmatch(r"(?:search|google|look up)(?: (?:google|the web|online|the internet))?"
                     r"(?: for)? (.+)", p, re.I)
    if m:
        return [{"type": "open_url",
                 "url": "https://www.google.com/search?q=" + quote_plus(m.group(1))}]

    m = re.fullmatch(r"(?:open|launch|start|run)\s+(?:the\s+)?(?:app\s+)?([a-z0-9 .+-]{2,40}?)"
                     r"(?:\s+app)?", low)
    if m and not NOT_APPS.search(m.group(1)):
        return [{"type": "open_app", "name": m.group(1).strip()}]

    # Only "type" means literal text; "write a poem" means compose, so the model handles it.
    m = re.fullmatch(r"(?:type|type out|enter the text)\s+(.+)", p, re.I | re.S)
    if m:
        text = m.group(1).strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
            text = text[1:-1]
        return [{"type": "type", "text": text}]

    m = re.fullmatch(r"scroll (up|down)(?: (\d+|a lot|a little|more))?", low)
    if m:
        amount = {"a lot": 15, "a little": 2, "more": 5, None: 5}.get(m.group(2))
        if amount is None:
            amount = int(m.group(2))
        return [{"type": "scroll", "direction": m.group(1), "amount": amount}]

    m = re.fullmatch(r"press\s+([a-z0-9+ ]{1,30})", low)
    if m:
        return [{"type": "key", "keys": m.group(1).replace(" plus ", "+").replace(" ", "")}]

    for pattern, keys in KEY_COMMANDS.items():
        if re.fullmatch(pattern, low):
            if keys is None:
                if low.startswith(("close", "exit", "quit")):
                    return [{"type": "key", "keys": "alt+f4"}]
                return None
            return [{"type": "key", "keys": keys}]
    return None


def parse(command: str) -> list[dict] | None:
    """Return actions if EVERY part of the command is understood, else None."""
    command = command.strip()
    if not command or len(command) > 200:
        return None
    # "type ..." swallows the rest, so "type milk and eggs" stays one part.
    m = re.search(r"\btype\b", command, re.I)
    if m:
        head, tail = command[:m.start()], command[m.start():]
        parts = [p for p in SPLIT.split(head) if p.strip()] + [tail]
    else:
        parts = [p for p in SPLIT.split(command) if p.strip()]
    actions: list[dict] = []
    for part in parts:
        acts = _parse_one(part)
        if acts is None:
            return None
        actions.extend(acts)
    return actions or None
