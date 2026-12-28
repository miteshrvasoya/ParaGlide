"""Numbers about commands, for the admin dashboard.

One row per command: when, how it ended, how long it took and which declared screen, report or
action it was about. Never what was said, unless the server's owner turns that on, and then only
for commands that failed. People are stored as a scrambled id, to be able to count them.
"""

from __future__ import annotations

import calendar
import hashlib
import hmac
import secrets
import time
from collections import Counter, OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from .db import Database

DAY = 86400
UNMET = ("unable", "not_understood")    # asked for something nothing could do
TEXT_DAYS = 14                      # what was said is deleted sooner than the numbers
RANGES = (1, 7, 30, 90)

# How a command ended, when it didn't simply work.
CANCELLED = {"declined", "stopped", "unanswered", "page_closed"}
FAILED = {"paused", "over_limit", "model_down", "unable", "not_understood", "confused", "gave_up", "app_error", "server_error",
          "too_many", "too_long", "speech_busy", "speech_failed", "misheard"}
# Also possible, on commands that worked: nothing_found, words_only.

# For "time saved": a rough guess of the seconds each would take by hand (finding the menu, the
# filters, the button). Only worked commands count, less the time AirHail itself took. The portal
# shows these figures next to the total, so nobody takes it for a measurement.
BY_HAND = {"screen": 10, "search": 15, "query": 30, "action": 45, "task": 30, "page": 15}
# "unheard" is a recording without speech. It isn't a command and isn't in the success rate.

def result_of(ok: bool, reason: str) -> str:
    if reason in CANCELLED:
        return "cancelled"
    return "failed" if reason in FAILED or not ok else "worked"


def percentile(ordered: list[int], share: float) -> int | None:
    """The nearest-rank percentile of sorted values."""
    if not ordered:
        return None
    rank = -(-len(ordered) * share // 1)                 # rounded up
    return ordered[max(0, min(len(ordered), int(rank)) - 1)]


class Stats:
    """Stores and sums up commands. All database work happens on one thread of its own, so a slow
    disk never delays a command, and a broken one never fails it."""

    def __init__(self, database: Database | None = None, days: float = 90, text: bool = False, log=print,
                 clock: Callable[[], float] = time.time, sample: bool = False):
        self.days, self.text, self.log, self.clock, self.sample = days, text, log, clock, sample
        self.db = database
        self.erased: set[str] = set()       # deleted accounts: a page still open records nothing
        self.words: set[str] = set()        # apps that keep the words of unmet requests
        self._opened = False
        self._salt = b""
        self._cleaned = 0.0
        self._warned = False
        self._refused: OrderedDict[tuple, float] = OrderedDict()
        self._thread = ThreadPoolExecutor(1, thread_name_prefix="stats")
        self._month: dict[str, tuple[float, int]] = {}

    @property
    def on(self) -> bool:
        return self.days > 0

    # -- writing ------------------------------------------------------------------
    def record(self, app: str, who: str, ok: bool, reason: str = "", *, path: str = "none",
               voice: bool = False, ms: int | None = None, kind: str = "", target: str = "",
               text: str | None = None, at: float | None = None,
               tokens: tuple[int, int] = (0, 0), model: str = "") -> float | None:
        """Returns what `mark_wrong` needs to point at this command."""
        if not self.on:
            return
        now = self.clock() if at is None else at
        if reason in ("too_many", "too_long", "speech_busy"):
            # Refusing costs nothing, so one person could write rows without end: once a minute.
            if now - self._refused.get((app, who, reason), float("-inf")) < 60:
                return
            self._refused[(app, who, reason)] = now
            self._refused.move_to_end((app, who, reason))
            if len(self._refused) > 1000:
                self._refused.popitem(last=False)
        result = "unheard" if reason == "unheard" else result_of(ok, reason)
        if app in self.erased:
            return None
        keep = self.text and result == "failed" or app in self.words and reason in UNMET
        said = text[:300] if text and keep else None
        row = (now, app, result, reason, path, int(voice), ms, who, kind, target[:80], said, *tokens, model[:80])
        self._thread.submit(self._write, row)
        return now

    def changed(self, app: str, who: str, title: str) -> None:
        """Something was changed by voice. `title` is one the app declared, or "" ."""
        if self.on and app not in self.erased:
            self._thread.submit(self._changed, self.clock(), app, who, title[:80])

    def _changed(self, at: float, app: str, who: str, title: str) -> None:
        try:
            self._open()
            hashed = hmac.new(self._salt, who.encode(), hashlib.sha256).hexdigest()[:16]
            with self.db.tx("app:" + app) as db:
                db.execute("INSERT INTO changes (at, app, who, title) VALUES (%s,%s,%s,%s)", (at, app, hashed, title))
                db.execute("DELETE FROM changes WHERE app = %s AND at < %s", (app, at - self.days * DAY))
        except Exception as e:
            self.log(f"A change made by voice couldn't be noted ({type(e).__name__}: {e}).")

    def changes(self, app: str, limit: int = 200) -> list[dict]:
        def read():
            self._open()
            with self.db.tx("app:" + app) as db:
                return [dict(r) for r in db.execute(
                    "SELECT at, who, title FROM changes WHERE app = %s AND at >= %s ORDER BY at DESC, id DESC LIMIT %s",
                    (app, self.clock() - self.days * DAY, limit)).fetchall()]
        return self._thread.submit(read).result()

    def mark_wrong(self, app: str, who: str, at: float) -> None:
        """The person says this reply wasn't what they meant. Only their own command can be marked."""
        if self.on:
            self._thread.submit(self._mark_wrong, app, who, at)

    def _mark_wrong(self, app: str, who: str, at: float) -> None:
        try:
            self._open()
            hashed = hmac.new(self._salt, who.encode(), hashlib.sha256).hexdigest()[:16]
            with self.db.tx() as db:
                db.execute("UPDATE commands SET wrong=1 WHERE app=%s AND who=%s AND at=%s", (app, hashed, at))
        except Exception as e:
            self.log(f"A 'that was wrong' couldn't be saved ({type(e).__name__}: {e}).")

    def _write(self, row: tuple) -> None:
        try:
            self._open()
            who = hmac.new(self._salt, row[7].encode(), hashlib.sha256).hexdigest()[:16]
            with self.db.tx() as db:
                db.execute("INSERT INTO commands (at, app, result, reason, path, voice, ms, who, kind, target, text, "
                           "tokens_in, tokens_out, model) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                           (*row[:7], who, *row[8:]))
            if self.clock() - self._cleaned > 3600:
                self._clean()
        except Exception as e:
            if not self._warned:
                self._warned = True
                self.log(f"The dashboard's numbers can't be saved ({type(e).__name__}: {e}).")

    def _open(self) -> None:
        if not self._opened:
            self.db = self.db or Database()
            with self.db.tx() as db:
                db.execute("INSERT INTO meta VALUES ('salt', %s) ON CONFLICT DO NOTHING", (secrets.token_hex(16),))
                self._salt = db.execute("SELECT value FROM meta WHERE name='salt'").fetchone()[0].encode()
            self._opened = True
            self._clean()

    def _clean(self) -> None:
        now = self._cleaned = self.clock()
        with self.db.tx() as db:
            db.execute("DELETE FROM commands WHERE at < %s", (now - self.days * DAY,))
            # Turning the setting off also deletes what was kept.
            db.execute("UPDATE commands SET text = NULL WHERE text IS NOT NULL AND at < %s", (now - TEXT_DAYS * DAY,))
            if not self.text:           # only what an app's own admin asked to keep stays
                db.execute("UPDATE commands SET text = NULL WHERE text IS NOT NULL AND NOT (reason IN ('unable','not_understood') "
                           "AND app IN (SELECT k.key FROM api_keys k JOIN apps a ON a.id = k.app_id "
                           "JOIN organisations o ON o.id = a.org_id WHERE o.keep_unmet))")

    def close(self) -> None:
        self._thread.shutdown()             # waits for what is still being written

    # -- reading ------------------------------------------------------------------
    def month_count(self, app: str) -> int:
        """Commands this calendar month (UTC), not counting recordings with no speech. Looked up at
        most every 30 seconds per app: it is asked at every command."""
        now = self.clock()
        known = self._month.get(app)
        if known and now - known[0] < 30:
            return known[1]
        if not self.on:
            return 0
        n = self._thread.submit(self._month_count, app, now).result()
        self._month[app] = (now, n)
        return n

    def _month_count(self, app: str, now: float) -> int:
        t = time.gmtime(now)
        start = calendar.timegm((t.tm_year, t.tm_mon, 1, 0, 0, 0))
        self._open()
        with self.db.tx("app:" + app) as db:
            return db.execute("SELECT count(*) FROM commands WHERE app = %s AND at >= %s AND result != 'unheard'",
                              (app, start)).fetchone()[0]

    def everything(self, app: str) -> list[dict]:
        """Every command kept for this app, for the customer's own copy."""
        def read():
            self._open()
            with self.db.tx("app:" + app) as db:
                return [dict(r) for r in db.execute(
                    "SELECT at, result, reason, path, voice, ms, who, kind, target, text, wrong FROM commands "
                    "WHERE app = %s ORDER BY at", (app,)).fetchall()]
        return self._thread.submit(read).result()

    def erase(self, app: str) -> None:
        """Delete the app's commands and remembered phrases."""
        self.erased.add(app)

        def gone():
            self._open()
            with self.db.tx("app:" + app) as db:
                db.execute("DELETE FROM commands WHERE app = %s", (app,))
                db.execute("DELETE FROM phrases WHERE app = %s", (app,))
                db.execute("DELETE FROM changes WHERE app = %s", (app,))
        self._thread.submit(gone).result()

    def unmet(self, app: str, days: int = 30) -> list[dict]:
        """What people asked that nothing could do, most asked first. Only what was kept."""
        def read():
            self._open()
            since = self.clock() - min(days, TEXT_DAYS) * DAY
            with self.db.tx("app:" + app) as db:
                return db.execute("SELECT min(text), count(*), max(at) FROM commands WHERE app = %s AND at >= %s "
                                  "AND text IS NOT NULL AND reason IN ('unable','not_understood') "
                                  "GROUP BY lower(rtrim(trim(text), '.?!')) ORDER BY count(*) DESC, max(at) DESC LIMIT 30",
                                  (app, since)).fetchall()
        return [{"text": r[0], "count": r[1], "last": r[2]} for r in self._thread.submit(read).result()]

    def spend(self, app: str, days: int, prices: dict) -> dict:
        """For the operator only: what the language model was used for. Speech-to-text isn't in it."""
        def read():
            self._open()
            with self.db.tx("app:" + app) as db:
                return db.execute("SELECT model, count(*) AS n, count(*) FILTER (WHERE tokens_in > 0) AS used, "
                                  "coalesce(sum(tokens_in),0) AS sent, coalesce(sum(tokens_out),0) AS got, "
                                  "count(*) FILTER (WHERE path = 'memory') AS remembered FROM commands "
                                  "WHERE app = %s AND at >= %s AND result != 'unheard' GROUP BY model",
                                  (app, self.clock() - days * DAY)).fetchall()
        rows = self._thread.submit(read).result()
        commands = sum(r[1] for r in rows)
        used = [r for r in rows if r[2]]
        priced = [(r, prices.get(r[0]) or prices.get("*")) for r in used]
        cost = sum(r[3] * p[0] + r[4] * p[1] for r, p in priced) / 1e6 if used and all(p for _, p in priced) else None
        return {"commands": commands, "model_commands": sum(r[2] for r in used),
                "remembered": sum(r[5] for r in rows), "tokens_in": sum(int(r[3]) for r in rows),
                "tokens_out": sum(int(r[4]) for r in rows), "models": sorted(r[0] for r in used),
                "cost": cost, "per_command": cost / commands if cost is not None and commands else None}

    def summary(self, app: str, days: int = 7, tz_minutes: int = 0) -> dict:
        """Everything the dashboard shows about one app. tz_minutes: the viewer's offset from UTC."""
        return self._thread.submit(self._summary, app, days, tz_minutes * 60).result()

    def _summary(self, app: str, days: int, tz: int) -> dict:
        self._open()
        now = self.clock()
        today = (now + tz) // DAY * DAY - tz                   # midnight where the viewer is
        start = today - (days - 1) * DAY
        step = 3600 if days == 1 else DAY
        with self.db.tx("app:" + app) as db:
            rows = [tuple(r.values()) for r in db.execute(
                "SELECT at, result, reason, path, voice, ms, who, kind, target FROM commands "
                "WHERE app = %s AND at >= %s AND at <= %s ORDER BY at, id", (app, start, now))]
            # The same stretch of time before it, so half of today isn't compared with a whole day.
            before = [tuple(r.values()) for r in db.execute(
                "SELECT result, ms FROM commands WHERE app = %s AND at >= %s AND at <= %s",
                (app, start - days * DAY, now - days * DAY))]
            first = db.execute("SELECT min(at) FROM commands WHERE app = %s", (app,)).fetchone()[0]
            recent = [tuple(r.values()) for r in db.execute(
                "SELECT at, reason, voice, kind, target, text FROM commands WHERE app = %s AND result = 'failed' "
                "AND at >= %s AND at <= %s ORDER BY at DESC, id DESC LIMIT 20", (app, start, now))]
            wrong = db.execute("SELECT count(*) FROM commands WHERE app = %s AND wrong = 1 AND at >= %s AND at <= %s",
                               (app, start, now)).fetchone()[0]

        buckets = [{"at": start + i * step, "worked": 0, "failed": 0, "cancelled": 0}
                   for i in range(24 if days == 1 else days)]
        reasons, notes, people = Counter(), Counter(), set()
        voice = 0
        speeds, used = defaultdict(list), defaultdict(Counter)
        hours = [{"worked": 0, "failed": 0, "cancelled": 0} for _ in range(24)]
        weekdays = [{"worked": 0, "failed": 0, "cancelled": 0} for _ in range(7)]
        inputs = {True: [], False: []}              # spoken or typed -> (result, ms)
        saved, helped = 0.0, 0
        present = [set() for _ in buckets]                  # who was active in each slot
        per_person, days_of = Counter(), defaultdict(set)
        for at, result, reason, path, spoken, ms, who, kind, target in rows:
            if result == "unheard":
                notes["unheard"] += 1
                continue
            people.add(who)
            slot = min(len(buckets) - 1, int((at - start) // step))
            buckets[slot][result] += 1
            present[slot].add(who)
            per_person[who] += 1
            days_of[who].add(int((at + tz) // DAY))
            voice += spoken
            hours[int((at + tz) // 3600 % 24)][result] += 1
            weekdays[int(((at + tz) // DAY + 3) % 7)][result] += 1          # Monday first
            inputs[bool(spoken)].append((result, ms))
            if result == "worked":
                if kind in BY_HAND and ms is not None and reason not in ("nothing_found", "words_only"):
                    saved += max(0, BY_HAND[kind] - ms / 1000)
                    helped += 1
                if ms is not None:
                    speeds[path].append(ms)
                if reason:
                    notes[reason] += 1
            else:
                reasons[(result, reason)] += 1
            if kind:
                used[(kind, target)][result] += 1
        every = sorted(ms for group in speeds.values() for ms in group)
        for bucket, active in zip(buckets, present):
            bucket["people"] = len(active)
        return {
            "days": days, "step": step, "sample": self.sample, "keep_days": self.days,
            "keeps_text": self.text, "text_days": TEXT_DAYS, "first": first,
            "totals": {**_totals([(r[1], r[5]) for r in rows]), "people": len(people), "voice": voice,
                       "slow_ms": percentile(every, 0.95), **{n: notes[n] for n in (
                           "unheard", "words_only", "nothing_found")}},
            "before": _totals(before) if first is not None and first <= start - days * DAY + DAY else None,
            "buckets": buckets,
            "speed": [{"path": p, "count": len(ms), "typical_ms": percentile(sorted(ms), 0.5),
                       "slow_ms": percentile(sorted(ms), 0.95)} for p, ms in sorted(speeds.items())],
            "reasons": [{"result": r, "reason": why, "count": n}
                        for (r, why), n in reasons.most_common()],
            "used": [{"kind": k, "target": t, "count": sum(c.values()), "worked": c["worked"],
                      "failed": c["failed"], "cancelled": c["cancelled"]}
                     for (k, t), c in sorted(used.items(), key=lambda x: -sum(x[1].values()))[:10]],
            "recent": [dict(zip(("at", "reason", "voice", "kind", "target", "text"), r)) for r in recent],
            "input": {"voice": _totals(inputs[True]), "typed": _totals(inputs[False])},
            "hours": hours, "weekdays": weekdays, "wrong": wrong,
            # Adoption. People are only counted, never listed.
            "often": [{"label": label, "people": sum(low <= n <= high for n in per_person.values())}
                      for label, low, high in (("1 command", 1, 1), ("2 to 5", 2, 5), ("6 to 20", 6, 20),
                                               ("More than 20", 21, float("inf")))],
            "returning": sum(len(d) > 1 for d in days_of.values()),
            "active_days": len({day for d in days_of.values() for day in d}),
            "failing": [{"kind": k, "target": t, "failed": c["failed"], "count": sum(c.values())}
                        for (k, t), c in sorted(used.items(), key=lambda x: (-x[1]["failed"], -sum(x[1].values())))
                        if c["failed"]][:10],
            "saved": {"seconds": round(saved), "commands": helped, "by_hand": BY_HAND},
        }


def _totals(rows: list[tuple]) -> dict:
    n = Counter(result for result, _ in rows)
    tried = n["worked"] + n["failed"]
    return {"commands": tried + n["cancelled"], "worked": n["worked"], "failed": n["failed"],
            "cancelled": n["cancelled"], "rate": n["worked"] / tried if tried else None,
            "typical_ms": percentile(sorted(ms for r, ms in rows if r == "worked" and ms is not None), 0.5)}


def fill_with_samples(stats: Stats, app: str) -> None:
    """Invented commands, to look at the dashboard before there are real ones."""
    import random
    r = random.Random(7)
    now = stats.clock()
    things = [("screen", "Sales invoices", 9), ("query", "Outstanding amount", 6), ("screen", "Stock", 5),
              ("search", "Customers", 5), ("screen", "Purchase bills", 3), ("action", "Record payment", 2),
              ("task", "Sales report", 2), ("page", "", 2)]
    for back in range(89, -1, -1):
        local = time.localtime(now - back * DAY)
        count = int(r.gauss(46 if local.tm_wday < 5 else 14, 7) * (1.25 - back / 180))
        for _ in range(max(2, count)):
            at = now - back * DAY - r.random() * 9 * 3600
            kind, target, _w = r.choices(things, [t[2] for t in things])[0]
            instant = r.random() < 0.62 and kind != "page"
            ok, why = True, ""
            x = r.random()
            if x < (0.05 if back < 30 else 0.11):
                ok, why = False, r.choices(["unable", "app_error", "model_down", "gave_up", "speech_failed"],
                                           [6, 4, 3, 2, 1])[0]
            elif x > 0.97:
                why = r.choice(["declined", "stopped"])
            elif x > 0.93:
                why = "nothing_found" if kind == "search" else ""
            if why in ("unable", "speech_failed"):
                kind, target = "", ""
            stats.record(app, f"person {int(abs(r.gauss(0, 7)))}", ok, why,
                         path="none" if why == "speech_failed" else "fast" if instant else "model",
                         voice=r.random() < 0.7, kind=kind, target=target, at=at,
                         ms=int(r.lognormvariate(6.3 if instant else 7.8, 0.4)))
