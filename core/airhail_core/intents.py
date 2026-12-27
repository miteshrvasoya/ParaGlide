"""Instant understanding of the most common requests, with no model call.

Most spoken commands in a business app are one of three shapes:

    "open purchase invoices from Apex for last month"   -> navigate, with filters
    "find invoice 4521" / "show customer Ravi Shah"     -> search, open the match
    "what were total sales this month?"                 -> query, answer out loud

These are matched here in well under a millisecond against the app's own manifest.
The matcher is deliberately cautious: when a word can't be explained (it isn't part
of a screen name, a date, a filter value or a name after "from/for/of"), it returns
None and the planner asks the language model instead. A wrong fast answer is worse
than a slower right one, and anything that changes data always goes to the model
(and to the user for confirmation).
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import lru_cache

from . import words as lang

# Words that carry no meaning for matching ("please show me the ...").
FILLERS = {
    "please", "pls", "plz", "can", "could", "would", "will", "you", "u", "i", "want", "wanna",
    "to", "like", "id", "i'd", "let", "lets", "let's", "me", "us", "show", "open", "go", "take",
    "navigate", "view", "see", "display", "bring", "pull", "up", "get", "give", "the", "a", "an",
    "all", "my", "our", "page", "screen", "list", "now", "quickly", "just", "hey", "ok", "okay",
    "tab", "section", "window", "over", "there", "here", "and", "then", "also", "need", "only",
    "um", "umm", "uh", "er", "hmm", "so",
} | lang.FILLERS
QUESTION = {"what", "whats", "what's", "how", "which", "who", "when", "tell", "much", "many", "is", "are", "was", "were", "did", "do", "does", "have",
            "has", "had", "we", "total", "number", "count", "of", "in", "there", "for", "so", "far",
            "it", "its", "it's", "current", "currently", "right", "made", "make", "got", "the",
            } | lang.QUESTION
QUESTION_START = {"what", "whats", "what's", "how", "which", "who", "when", "kya", "क्या",
                  "tell", "total", "count"}
PREPOSITIONS = {"from", "for", "of", "by", "with", "named", "called", "to", "in", "at", "about"}
# Requests that change something never take the fast path.
CHANGE_WORDS = {
    "create", "add", "new", "make", "delete", "remove", "update", "edit", "change", "modify",
    "send", "email", "mail", "share", "generate", "export", "download", "print", "pay", "cancel",
    "approve", "reject", "set", "assign", "submit", "record", "enter", "save", "mark", "post",
    "upload", "import", "close", "archive", "restore", "book", "schedule", "type", "fill",
    "click", "press", "select", "choose", "sort", "write", "reply", "forward", "call",
    "refund", "void", "block", "unblock", "activate", "deactivate", "enable", "disable", "merge",
    "duplicate", "copy", "rename", "reset", "lock", "unlock", "raise", "place", "buy", "charge",
    # "don't open ...", "not paid": the opposite of what the other words say
    "don't", "dont", "not", "never", "without", "except",
} | lang.CHANGE
# Start of a clause about the thing just named ("invoices that are overdue"), not a name.
CLAUSE = {"that", "which", "who", "whose", "where", "are", "is", "was", "were", "still"}
# Comparisons are never names, and no filter here can express them: the model decides.
COMPARE = {"above", "below", "under", "more", "less", "greater", "than", "between", "before",
           "after", "until", "till", "highest", "lowest", "biggest", "smallest"}
FIND = {"find", "search", "lookup", "look", "where", "is", "for"} | lang.FIND
ASKING_FOR = {"find", "search", "lookup", "look", "check", "where"} | lang.FIND
KEEP_APOSTROPHE = {"what's", "let's", "it's", "who's", "how's", "where's", "that's", "there's"}
# Words that say nothing about which screen or question is meant, in an app's own titles and
# keywords too ("when is my sip", "Holding in a stock"): they must not win a match.
STOP = {"my", "our", "i", "me", "you", "we", "us", "a", "an", "in", "at", "on", "of", "is", "are", "do",
        "does", "how", "what", "when", "which", "many", "much", "the", "to", "for", "from", "by"}
GENERIC = {"list", "all", "view", "page", "screen", "the", "my", "of", "and", "detail", "details"}
SYNONYMS = {"bill": "invoice", "vendor": "supplier", "client": "customer", "item": "product",
            "sale": "sales", "revenue": "sales", "settings": "setting", "dashboards": "dashboard",
            "home": "dashboard", "overview": "dashboard", "sell": "sales", "sold": "sales", "made": "make",
            **lang.SYNONYMS}
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
           "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "thirty": 30, "ninety": 90}
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
MONTHS.update({name.lower(): i for i, name in enumerate(calendar.month_abbr) if name})
MONTHS["sept"] = 9
AMBIGUOUS_MONTHS = {"may", "march", "mar", "jan", "dec"}   # also ordinary words / names

TOKEN = re.compile(rf"[#{lang.WORD_CHARS}][{lang.WORD_CHARS}\-/'.]*")


def plain(word: str) -> str:
    """Singular form, without synonyms ("bills" -> "bill")."""
    w = word.lower().strip(".'")
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss") and w != "sales":
        return w[:-1]
    return w


def stem(word: str) -> str:
    w = word.lower().strip(".'")
    w = SYNONYMS.get(w, w)
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 3 and w.endswith("s") and not w.endswith("ss") and w != "sales":
        w = w[:-1]
    return SYNONYMS.get(w, w)


def split_ident(ident: str) -> list[str]:
    """purchaseInvoices / purchase_invoices -> ['purchase', 'invoices']"""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", ident)
    return [w for w in re.split(r"[\s_\-.]+", spaced.lower()) if w]


@dataclass
class Tok:
    text: str          # as spoken (keeps capitals for names)
    low: str
    stem: str
    raw: str = ""      # singular without synonyms, to match an app's own keywords
    used: str = ""     # what explained it: filler, date, screen, enum, value...
    owner: bool = False     # said with 's: "Ravi Shah's"


def tokenize(text: str) -> list[Tok]:
    toks = []
    for m in TOKEN.finditer(lang.normalize(text)):
        raw = m.group(0).strip(".'")
        owner = raw.lower().endswith("'s") and raw.lower() not in KEEP_APOSTROPHE
        if owner:
            raw = raw[:-2]
        if raw:
            toks.append(Tok(raw, raw.lower(), stem(raw), plain(raw), owner=owner))
    return toks


@dataclass
class Match:
    kind: str                         # navigate | search | query
    calls: list[dict]
    say: str
    target: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)


# -- dates -----------------------------------------------------------------------
def _month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _quarter(d: date) -> tuple[date, date]:
    q = (d.month - 1) // 3
    start = date(d.year, q * 3 + 1, 1)
    return start, _month_range(start.year, q * 3 + 3)[1]


def _exact_dates(words: list[str], today: date) -> tuple[int, int, date, date, str] | None:
    """"5 november", "from 5 november to 10 november", "since 1 december". Returns
    (first word, end, from, to, label)."""
    found = []                                   # (first word, end, date)
    i = 0
    while i < len(words) - 1:
        a, b = words[i], words[i + 1]
        day = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?", a if b in MONTHS else b)
        month = MONTHS.get(b) or MONTHS.get(a)
        if not day or not month:
            i += 1
            continue
        j = i + 2
        year = int(words[j]) if j < len(words) and re.fullmatch(r"(19|20)\d\d", words[j]) else None
        try:
            d = date(year or today.year, month, int(day[1]))
            if year is None and d > today:
                d = d.replace(year=today.year - 1)
        except ValueError:                       # 31 June, 29 February
            return None
        j += year is not None
        found.append((i, j, d))
        i = j
    if not found or len(found) > 2:
        return None
    i, j, d = found[0]
    before = words[i - 1] if i else ""
    if len(found) == 2:
        i2, j2, d2 = found[1]
        if i2 != j + 1 or words[j] not in ("to", "and", "until", "till") or d2 < d:
            return None
        return i - (before in ("from", "between")), j2, d, d2, f"{d:%d %b} to {d2:%d %b}"
    if before in ("since", "from"):
        return i - 1, j, d, today, f"since {d:%d %b}"
    if before in ("before", "after", "until", "till", "by"):
        return None                              # open-ended: let the model decide
    return i - (before in ("on", "for", "of")), j, d, d, f"{d:%d %b}"


def find_dates(toks: list[Tok], today: date) -> tuple[date, date, str] | None:
    """Find a spoken period ("last month", "in november", "last 7 days") and mark its
    words as used. Returns (from, to, label) or None."""
    words = [lang.DATES.get(t.low, t.low) for t in toks]
    n = len(words)

    def mark(i: int, j: int) -> None:
        for k in range(i, j):
            toks[k].used = "date"

    exact = _exact_dates(words, today)
    if exact:
        i, j, frm, to, label = exact
        mark(i, j)
        return frm, to, label

    for i in range(n):
        w = words[i]
        nxt = words[i + 1] if i + 1 < n else ""
        nxt2 = words[i + 2] if i + 2 < n else ""
        if w in ("today", "todays"):
            mark(i, i + 1)
            return today, today, "today"
        if w in ("yesterday", "yesterdays"):
            d = today - timedelta(days=1)
            mark(i, i + 1)
            return d, d, "yesterday"
        if w in ("this", "current") and nxt in ("week", "month", "quarter", "year"):
            mark(i, i + 2)
            if nxt == "week":
                start = today - timedelta(days=today.weekday())
                return start, today, "this week"
            if nxt == "month":
                return today.replace(day=1), today, "this month"
            if nxt == "quarter":
                return _quarter(today)[0], today, "this quarter"
            return date(today.year, 1, 1), today, "this year"
        if w in ("last", "previous", "past") and nxt in (
                "week", "month", "quarter", "year"):
            mark(i, i + 2)
            if nxt == "week":
                end = today - timedelta(days=today.weekday() + 1)
                return end - timedelta(days=6), end, "last week"
            if nxt == "month":
                last = today.replace(day=1) - timedelta(days=1)
                return last.replace(day=1), last, "last month"
            if nxt == "quarter":
                start, _ = _quarter(today)
                return _quarter(start - timedelta(days=1)) + ("last quarter",)
            return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31), "last year"
        if w in ("this", "current", "last", "previous") and nxt in ("financial", "fiscal") \
                and nxt2 == "year":
            mark(i, i + 3)
            fy_start = today.year if today.month >= 4 else today.year - 1   # April-March
            if w in ("last", "previous"):
                return date(fy_start - 1, 4, 1), date(fy_start, 3, 31), "last financial year"
            return date(fy_start, 4, 1), today, "this financial year"
        if w in ("last", "past", "previous") and (nxt.isdigit() or nxt in NUMBERS) and \
                stem(nxt2) in ("day", "week", "month"):
            count = int(nxt) if nxt.isdigit() else NUMBERS[nxt]
            unit = stem(nxt2)
            mark(i, i + 3)
            days = count * {"day": 1, "week": 7, "month": 30}[unit]
            return today - timedelta(days=days - 1), today, f"last {count} {unit}s"
        if w in MONTHS:
            before = words[i - 1] if i else ""
            year = int(nxt) if re.fullmatch(r"(19|20)\d\d", nxt) else None
            if w in AMBIGUOUS_MONTHS and before not in ("in", "for", "of", "during") and not year:
                continue
            month = MONTHS[w]
            if year is None:
                year = today.year if month <= today.month else today.year - 1
            start = i - 1 if before in ("in", "for", "of", "during") else i
            mark(start, i + (2 if re.fullmatch(r"(19|20)\d\d", nxt) else 1))
            frm, to = _month_range(year, month)
            return frm, min(to, today) if frm <= today else to, \
                f"{calendar.month_name[month]} {year}"
    return None


# -- matching --------------------------------------------------------------------
def vocab(item: dict) -> frozenset[str]:
    return _vocab(item.get("title", ""), item.get("group", ""), item.get("id") or item.get("type") or "",
                  tuple(item.get("keywords", [])))


@lru_cache(maxsize=20_000)         # an app with 2,000 screens is asked about all day
def _vocab(title: str, group: str, ident: str, keywords: tuple) -> frozenset[str]:
    own = [w for k in keywords for w in lang.words(k)]
    words = lang.words(title) + lang.words(group) + split_ident(ident) + own
    return frozenset({stem(w) for w in words if w.lower() not in GENERIC and w.lower() not in STOP}
                     | {plain(w) for w in own if w.lower() not in STOP})


def _ranked(items: list[dict], toks: list[Tok]) -> list[tuple[dict, set[str]]]:
    """The best items by how much of their name was said: the top one, or all that tie for it."""
    free = {t.stem for t in toks if not t.used} | {t.raw for t in toks if not t.used}
    scored = []
    for item in items:
        hit = vocab(item) & free
        if hit:
            title = {stem(w) for w in lang.words(item.get("title") or item.get("type") or "")
                     if w.lower() not in GENERIC}
            # words matched, whole title said, words of the title said
            scored.append((len(hit), title <= hit, len(title & hit), item, hit))
    if not scored:
        return []
    scored.sort(key=lambda s: s[:3], reverse=True)
    return [(s[3], s[4]) for s in scored if s[:3] == scored[0][:3]]


def _best(items: list[dict], toks: list[Tok]) -> tuple[dict | None, set[str]]:
    """The item whose name covers the most words; None when two tie."""
    top = _ranked(items, toks)
    return top[0] if len(top) == 1 else (None, set())


def _choose(items: list[dict], toks: list[Tok], trial):
    """Run trial(item, hit, toks) on the best item. When several tie ("bills": sales or
    purchase?), try each on a copy of the sentence and take the one that explains every word,
    if exactly one does; otherwise let the model ask."""
    top = _ranked(items, toks)
    if len(top) == 1:
        return trial(top[0][0], top[0][1], toks)
    found = [m for item, hit in top if (m := trial(item, hit, [replace(t) for t in toks]))]
    return found[0] if len(found) == 1 else None


LOCATION = {"city", "town", "location", "state", "area", "region", "branch", "place", "country",
            "village", "district", "warehouse", "store"}


def _fill_params(spec: dict, toks: list[Tok], today: date, words_used: set[str],
                 loose: bool = False) -> dict | None:
    """Pull filter values for a screen/query out of the sentence. None = can't explain."""
    params: dict = {}
    # "search tasks for login" may use a search box; otherwise it would swallow names.
    finding = next((t for t in toks if t.low in ("search", "find") or t.low in lang.FIND), None)
    boxes = [p for p, s in spec.items() if s.get("match") == "search"]
    if finding and len(boxes) == 1:
        finding.used = finding.used or "filler"
        i = next((k for k, t in enumerate(toks) if t.low in ("for", "with", "named", "called")
                  and not t.used), None)
        if i is None or i + 1 >= len(toks) or i < toks.index(finding):
            return None
        for t in toks[i:]:
            t.used = "value"                   # free text: every word counts, also "page"
        return {boxes[0]: " ".join(t.text for t in toks[i + 1:])}
    else:
        spec = {p: s for p, s in spec.items() if not s.get("match")}
    date_params = [p for p, s in spec.items() if s["type"] == "date"]
    period = None
    if date_params:
        period = find_dates(toks, today)
    else:                                      # "my profit today": "today" is in the question's name
        probe = [replace(t) for t in toks]
        if find_dates(probe, today):
            said = [t for t, p in zip(toks, probe) if p.used == "date"]
            if said and all(t.stem in words_used or t.raw in words_used for t in said):
                for t in said:
                    t.used = t.used or "query"
            else:
                period = find_dates(toks, today)
    if period:
        frm, to, label = period
        lo = next((p for p in date_params if p.lower() in ("from", "start", "since", "datefrom",
                                                            "fromdate", "startdate")), None)
        hi = next((p for p in date_params if p.lower() in ("to", "end", "until", "dateto",
                                                            "todate", "enddate")), None)
        if lo and hi:
            params[lo], params[hi] = frm.isoformat(), to.isoformat()
        elif len(date_params) == 1 and frm == to:
            params[date_params[0]] = frm.isoformat()
        else:
            return None                        # a period was said but nowhere to put it
        params["_period"] = label

    if not _fill_enums(spec, toks, params, words_used):
        return None
    for name, s in spec.items():
        if s["type"] == "boolean" and stem(name) in {t.stem for t in toks if not t.used}:
            params[name] = True
            for t in toks:
                if t.stem == stem(name):
                    t.used = "param"

    numbers = [p for p, s in spec.items() if s["type"] in ("number", "id")]
    for i, t in enumerate(toks):
        if not t.used and re.fullmatch(r"#?[a-z]{0,4}-?\d+", t.low) and len(numbers) == 1:
            params[numbers[0]] = t.text.lstrip("#")
            t.used = "value"
            if i + 1 < len(toks) and not toks[i + 1].used and toks[i + 1].stem == stem(numbers[0]):
                toks[i + 1].used = "param"            # "30 days" for a parameter called days

    # Names after "from/for/of/by ...": "invoices from Apex Traders"
    strings = [p for p, s in spec.items() if s["type"] == "string"]
    i = 0
    while i < len(toks):
        t = toks[i]
        named = next((p for p in strings if stem(p) == t.stem and not t.used), None)
        if (t.low in PREPOSITIONS and not t.used) or named:
            j = i + 1
            if not named and j < len(toks):    # "from supplier Apex": the param is named
                named = next((p for p in strings if stem(p) == toks[j].stem), None)
                if named:
                    toks[j].used = "param"
                    j += 1
            value = []
            while j < len(toks) and _nameable(toks[j], words_used):
                after = next((p for p in strings if stem(p) == toks[j].stem), None)
                if after and value and not named:      # "in stationery category"
                    named = after
                    toks[j].used = "param"
                    break
                value.append(toks[j])
                j += 1
            if value:
                target = named or (strings[0] if len(strings) == 1 else None)
                if target is None and t.low in ("in", "at"):       # "customers in Pune"
                    places = [p for p in strings if p not in params
                              and set(split_ident(p)) & LOCATION]
                    target = places[0] if len(places) == 1 else None
                if target is None or target in params:
                    return None
                params[target] = " ".join(v.text for v in value)
                t.used = t.used or "prep"
                for v in value:
                    v.used = "value"
                i = j
                continue
        i += 1

    # Names before the thing they own: "Ravi Shah's invoices", "Apex Traders ke bills"
    for i, t in enumerate(toks):
        marked = i + 1 < len(toks) and toks[i + 1].low in lang.POSSESSIVE
        if not (t.owner or marked) or not _nameable(t, words_used):
            continue
        first = i
        while (first and _nameable(toks[first - 1], words_used)
               and toks[first - 1].low not in ASKING_FOR):     # "find Asha's": "find" isn't the name
            first -= 1
        if first and toks[first - 1].low in ASKING_FOR and not toks[first - 1].used:
            toks[first - 1].used = "filler"
        free = [p for p in strings if p not in params]
        if len(strings) != 1 or not free:
            return None
        params[free[0]] = " ".join(v.text for v in toks[first:i + 1])
        for v in toks[first:i + 1]:
            v.used = "value"
    if loose:                                   # "how much does ABC Traders owe": the name came first
        free = [p for p in strings if p not in params]
        run = [t for t in toks if not t.used and _nameable(t, words_used) and t.low not in FIND
               and t.low not in QUESTION]
        if len(free) == 1 and len(strings) == 1 and run and not _gap(toks, run):
            params[free[0]] = " ".join(t.text for t in run)
            for t in run:
                t.used = "value"
    return params


def _gap(toks: list[Tok], run: list[Tok]) -> bool:
    """Do these words sit apart, with something else between them?"""
    idx = [toks.index(t) for t in run]
    return idx[-1] - idx[0] + 1 != len(idx)


def _fill_enums(spec: dict, toks: list[Tok], params: dict, words_used: set[str]) -> bool:
    """Values from a fixed list: "unpaid", "in progress", or part of one ("Priya" for
    "Priya Nair") if only one has it. False when it could be two different filters."""
    values = [(name, v, [(w.lower(), stem(w)) for w in lang.words(v)])
              for name, s in spec.items() if s["type"] == "enum" for v in s["enum"]]
    spans = []                                     # (length, start, param, value)
    for name, value, words in values:
        for i in range(len(toks) - len(words) + 1 if words else 0):
            part = toks[i:i + len(words)]
            if all(not t.used and (t.low == low or t.stem == st)
                   for t, (low, st) in zip(part, words)):
                spans.append((len(words), i, name, value))
                break
    for size, i, name, value in sorted(spans, key=lambda s: -s[0]):
        if any(t.used for t in toks[i:i + size]) or name in params:
            continue
        if any(s[0] == size and s[1] == i and s[2] != name for s in spans):
            return False                           # "open" is a status and a type
        params[name] = value
        for t in toks[i:i + size]:
            t.used = "enum"
        for k in (i - 1, i + size):                 # "schedule H1": the parameter's own name
            if 0 <= k < len(toks) and not toks[k].used and toks[k].stem == stem(name):
                toks[k].used = "param"
    i = 0
    while i < len(toks):
        j = i
        while j < len(toks) and _nameable(toks[j], words_used) and len(toks[j].low) > 2:
            j += 1
            if toks[j - 1].owner:
                break
        run = {t.stem for t in toks[i:j]}
        hits = {(name, value) for name, value, words in values if len(words) > 1
                and run and run <= {st for _, st in words}}
        if len(hits) == 1 and next(iter(hits))[0] not in params:
            name, value = hits.pop()
            params[name] = value
            for t in toks[i:j]:
                t.used = "enum"
        i = max(j, i + 1)
    return True


def _nameable(t: Tok, words_used: set[str]) -> bool:
    """Could this word be part of a name (a customer, a city)?"""
    return not (t.used or t.stem in words_used or t.low in PREPOSITIONS or t.low in FILLERS
                or t.low in lang.PARTICLES or t.low in CLAUSE or t.low in COMPARE)


def _explained(toks: list[Tok], extra: set[str] = frozenset()) -> bool:
    for t in toks:
        if t.used:
            continue
        if t.low in FILLERS or t.low in extra or t.low in PREPOSITIONS \
                or t.low in lang.PARTICLES:
            t.used = "filler"
            continue
        return False
    return True


def _missing(spec: dict, params: dict) -> bool:
    """Something needed wasn't said: the model can ask for it."""
    return any(s.get("required") and name not in params for name, s in spec.items())


def _describe(params: dict, spec: dict) -> str:
    bits = []
    for name, value in params.items():
        if name.startswith("_") or spec.get(name, {}).get("type") == "date":
            continue
        kind = spec.get(name, {}).get("type")
        if kind == "boolean":
            bits.append(f"{' '.join(split_ident(name))} only")
        else:
            bits.append(str(value) if kind == "enum" else f"{' '.join(split_ident(name))} {value}")
    if "_period" in params:
        bits.append(params["_period"])
    return ", ".join(bits)


def _clean(params: dict) -> dict:
    return {k: v for k, v in params.items() if not k.startswith("_")}


def _filter_words(manifest: dict) -> set[str]:
    """Words the app itself uses as values or names of a filter ("Buy" orders, the "schedule"
    of a medicine). Said as part of a filter they don't change anything, and if they are not
    used up as one, the sentence is refused later anyway."""
    words = set()
    for item in manifest.get("screens", []) + manifest.get("queries", []):
        for name, spec in item.get("params", {}).items():
            if spec.get("type") == "enum":
                words.add(name.lower())
                words.update(str(v).lower() for v in spec.get("enum", []))
    return words


def _asking_make(toks: list[Tok], text: str) -> set[str]:
    """"how much did I make today" asks; "make a bill" does not."""
    first = toks[0].low
    asking = first in ("what", "whats", "what's", "which", "who") or (
        first == "how" and len(toks) > 1 and toks[1].low in ("much", "many"))
    return {"make"} if asking else set()


_POLITE = re.compile(r"^(?:(?:please|pls|ok|okay|hey|um+|uh|can you|could you|now|just) )+|(?: (?:please|now))+$")
_THING = r"(?:pop ?up|popup|dialog(?:ue)?|modal|window|box|banner|message)"
_CLOSE = re.compile(rf"(?:close|dismiss)(?: (?:it|this|that))?(?: (?:the|this|that))?(?: {_THING})?"
                    rf"|(?:cancel|remove) (?:the|this|that) {_THING}")
_STEP = re.compile(r"(?:(?:scroll|page|go|move)(?: the (?:page|screen|view))?(?: further| more)? (up|down)"
                   r"|scroll(?: the (?:page|screen|view))?(?: further| more)? (left|right))"
                   r"( (?:a (?:little(?: bit)?|bit)|slightly))?(?: more| further| again)?"
                   r"(?: (?:in|on) (?:the )?(table|list|sidebar|menu|page))?")
_END = re.compile(r"(?:scroll|go|jump|move)(?: all the way)?(?: back)? to (?:the )?(top|bottom|end)"
                  r"(?: of (?:the |this )?(?:page|screen|(table|list|sidebar|menu)))?")
_TO = re.compile(r"scroll(?: down| up)? to (?:the )?(.{2,60})")


def _on_the_page(text: str) -> Match | None:
    """Scrolling and closing a popup: they change nothing, whatever the app."""
    said = " ".join(re.sub(r"[^a-z0-9' ]+", " ", text.lower().replace("-", " ")).split())
    said = _POLITE.sub("", said)

    def made(tool: str, args: dict, say: str) -> Match:
        return Match("page", [{"tool": tool, "args": args}], say, {}, {})

    if _CLOSE.fullmatch(said):
        return made("close", {}, "Closed.")
    if m := _STEP.fullmatch(said):
        args = {"to": m[1] or m[2]}
        if m[3]:
            args["amount"] = "little"
        if m[4] and m[4] != "page":
            args["target"] = m[4]
        return made("scroll", args, f"Scrolling {args['to']}.")
    if m := _END.fullmatch(said):
        to = "top" if m[1] == "top" else "bottom"
        return made("scroll", {"to": to, **({"target": m[2]} if m[2] else {})}, f"Going to the {to}.")
    if m := _TO.fullmatch(said):
        return made("scroll", {"target": m[1]}, f"Scrolling to {m[1]}.")
    return None


def match(text: str, manifest: dict, today: date | None = None) -> Match | None:
    """Understand a request instantly, or return None to let the model handle it."""
    today = today or date.today()
    toks = tokenize(text)
    if not toks:
        return None
    if found := _on_the_page(text):
        return found
    lows = {t.low for t in toks}
    if lows & (CHANGE_WORDS - _filter_words(manifest) - _asking_make(toks, text)):
        return None
    for before, t in zip(toks, toks[1:]):       # "bill band karo": an unknown thing to do
        if t.low in lang.DOING and before.low not in FILLERS and before.low not in FIND:
            return None

    question = toks[0].low in QUESTION_START or text.strip().endswith("?") \
        or bool(lows & lang.ASKING)
    if question and manifest.get("queries"):
        found = _match_query(text, toks, manifest, today)
        if not found and toks[0].low == "which":     # "which invoices are unpaid": a list
            found = _match_screen(tokenize(text), manifest, today, CLAUSE)
        return found

    telling = (_match_query(text, tokenize(text), manifest, today)
               if lows & lang.TELLING else None)
    if telling and {stem(w) for w in lang.words(telling.target["title"])} <= {t.stem for t in toks}:
        return telling                 # "sales batao": the question's whole name was said
    return _match_search(toks, manifest) \
        or _match_screen(tokenize(text), manifest, today, CLAUSE) or telling


def _match_screen(toks: list[Tok], manifest: dict, today: date,
                  extra: set[str] = frozenset()) -> Match | None:
    # Dates first, so "may", "today" etc. are never taken for screen words.
    probe = [replace(t) for t in toks]
    find_dates(probe, today)
    for t, p in zip(toks, probe):
        if p.used:
            t.used = "date-probe"

    def trial(screen: dict, hit: set[str], toks: list[Tok]) -> Match | None:
        for t in toks:
            if t.used == "date-probe":
                t.used = ""
        for t in toks:
            if t.stem in hit or t.raw in hit:
                t.used = "screen"
        params = _fill_params(screen["params"], toks, today, hit)
        if params is None or _missing(screen["params"], params) or not _explained(toks, extra):
            return None
        clean = _clean(params)
        desc = _describe(params, screen["params"])
        say = f"Opening {screen['title']}" + (f": {desc}." if desc else ".")
        return Match("navigate", [{"tool": "navigate", "args": {"screen": screen["id"],
                                                                "params": clean}}],
                     say, screen, clean)

    found = _choose(manifest.get("screens", []), toks, trial)
    for t in toks:
        if t.used == "date-probe":
            t.used = ""
    return found


def _match_search(toks: list[Tok], manifest: dict) -> Match | None:
    """"find invoice 4521", "show customer Ravi Shah", "open bill INV-1042"."""
    for item in manifest.get("search", []):
        words = vocab(item)
        for i, t in enumerate(toks):
            if t.stem not in words:
                continue
            j = i + 1
            while j < len(toks) and toks[j].low in ("number", "no", "num", "#", "named", "called",
                                                    "id"):
                j += 1
            value = toks[j:]
            while value and (value[-1].low in FILLERS or value[-1].low in lang.FIND
                             or value[-1].low in lang.PARTICLES):
                value = value[:-1]             # "invoice 1042 kholo", "customer Ravi ko dhundo"
            if not value or value[0].low in PREPOSITIONS:
                break
            if not all(_nameable(v, frozenset()) for v in value):
                break
            if any(v.low in _filter_words(manifest) for v in value):
                break                          # "medicines schedule H1": a filter, not a name
            if t.low != t.raw and not any(c.isdigit() for v in value for c in v.low):
                break                          # "bills clear": several, so not one by name
            if len(value) > 1 and value[0].low.lstrip("#").isdigit():
                break                          # "1042 <something else>": not just a number
            known = frozenset().union(*(vocab(s) for s in manifest.get("screens", []))) | words
            probe = [replace(v) for v in value]
            if find_dates(probe, date.today()) or all(v.stem in known for v in value):
                break                            # "invoices last month" is a screen, not a name
            before = toks[:i]
            if any(b.low not in FILLERS and b.low not in FIND and b.stem not in known
                   for b in before):
                break
            query = " ".join(v.text for v in value)
            return Match("search", [{"tool": "search",
                                     "args": {"type": item["type"], "query": query}}],
                         f"Looking up {item['type']} {query}.", item, {"query": query})
    return _bare_search(toks, manifest)


def _bare_search(toks: list[Tok], manifest: dict) -> Match | None:
    """"search for Zenith Bank": an app with one thing to look up needs no type word. Only when
    it starts with search/find, and none of the words is a screen name or a date."""
    types = manifest.get("search", [])
    if len(types) != 1 or toks[0].low not in ("search", "find", "lookup", "look"):
        return None
    value = toks[1:]
    while value and value[0].low in ("up", "for", "me", "the", "a", "an", "named", "called"):
        value = value[1:]
    while value and (value[-1].low in FILLERS or value[-1].low in lang.PARTICLES):
        value = value[:-1]
    if not value or not all(_nameable(v, frozenset()) for v in value):
        return None
    known = frozenset().union(*(vocab(s) for s in manifest.get("screens", []))) | vocab(types[0])
    if any(v.stem in known or v.raw in known for v in value) \
            or find_dates([replace(v) for v in value], date.today()):
        return None
    query = " ".join(v.text for v in value)
    return Match("search", [{"tool": "search", "args": {"type": types[0]["type"], "query": query}}],
                 f"Looking up {types[0]['type']} {query}.", types[0], {"query": query})


def _match_query(text: str, toks: list[Tok], manifest: dict, today: date) -> Match | None:
    probe = [replace(t) for t in toks]
    find_dates(probe, today)
    for t, p in zip(toks, probe):
        if p.used:
            t.used = "date-probe"
    for t in toks:
        if t.low in QUESTION:
            t.used = t.used or "q"

    def trial(query: dict, hit: set[str], toks: list[Tok]) -> Match | None:
        own = vocab(query)         # "today" in a question named "Today's profit": a name, not a date
        hit = hit | {w for t in toks if t.used == "date-probe" for w in (t.stem, t.raw) if w in own}
        for t in toks:
            if t.used in ("date-probe", "q"):
                t.used = ""
        for t in toks:
            if t.stem in hit or t.raw in hit:
                t.used = "query"
        params = _fill_params(query["params"], toks, today, hit, loose=True)
        if params is None or _missing(query["params"], params) or not _explained(toks, QUESTION):
            return None
        clean = _clean(params)
        return Match("query", [{"tool": "query", "args": {"name": query["id"], "params": clean}}],
                     "", query, {**clean, **({"_period": params["_period"]}
                                             if "_period" in params else {})})

    found = _choose(manifest.get("queries", []), toks, trial)
    for t in toks:
        if t.used in ("date-probe", "q"):
            t.used = ""
    return found
