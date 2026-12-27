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
import sqlite3
import time
from collections import Counter, OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

DAY = 86400
TEXT_DAYS = 14                      # what was said is deleted sooner than the numbers
RANGES = (1, 7, 30, 90)

# How a command ended, when it didn't simply work.
CANCELLED = {"declined", "stopped", "unanswered", "page_closed"}
FAILED = {"paused", "over_limit", "model_down", "unable", "not_understood", "confused", "gave_up", "app_error", "server_error",
          "too_many", "too_long", "speech_busy", "speech_failed", "misheard"}
# Also possible, on commands that worked: nothing_found, words_only.
# "unheard" is a recording without speech. It isn't a command and isn't in the success rate.

SCHEMA = """
CREATE TABLE IF NOT EXISTS commands (
  at REAL NOT NULL, app TEXT NOT NULL, result TEXT NOT NULL, reason TEXT NOT NULL,
  path TEXT NOT NULL, voice INTEGER NOT NULL, ms INTEGER, who TEXT NOT NULL,
  kind TEXT NOT NULL, target TEXT NOT NULL, text TEXT);
CREATE INDEX IF NOT EXISTS commands_app_at ON commands (app, at);
CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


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

    def __init__(self, file: str = ":memory:", days: float = 90, text: bool = False, log=print,
                 clock: Callable[[], float] = time.time, sample: bool = False):
        self.days, self.text, self.log, self.clock, self.sample = days, text, log, clock, sample
        self.file = file
        self._db: sqlite3.Connection | None = None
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
               text: str | None = None, at: float | None = None) -> None:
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
        said = text[:300] if text and self.text and result == "failed" else None
        row = (now, app, result, reason, path, int(voice), ms, who, kind, target[:80], said)
        self._thread.submit(self._write, row)

    def _write(self, row: tuple) -> None:
        try:
            db = self._open()
            who = hmac.new(self._salt, row[7].encode(), hashlib.sha256).hexdigest()[:16]
            with db:
                db.execute("INSERT INTO commands VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (*row[:7], who, *row[8:]))
            if self.clock() - self._cleaned > 3600:
                self._clean(db)
        except Exception as e:
            if not self._warned:
                self._warned = True
                self.log(f"The dashboard's numbers can't be saved ({type(e).__name__}: {e}).")

    def _open(self) -> sqlite3.Connection:
        if self._db is None:
            if self.file != ":memory:":
                Path(self.file).parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.file, timeout=10)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute("PRAGMA secure_delete=ON")        # deleted words are really gone
            db.executescript(SCHEMA)
            with db:
                db.execute("INSERT OR IGNORE INTO meta VALUES ('salt', ?)", (secrets.token_hex(16),))
            self._salt = db.execute("SELECT value FROM meta WHERE name='salt'").fetchone()[0].encode()
            self._db = db
            self._clean(db)
        return self._db

    def _clean(self, db: sqlite3.Connection) -> None:
        now = self._cleaned = self.clock()
        with db:
            db.execute("DELETE FROM commands WHERE at < ?", (now - self.days * DAY,))
            # Turning the setting off also deletes what was kept.
            db.execute("UPDATE commands SET text = NULL WHERE text IS NOT NULL AND at < ?",
                       (now - TEXT_DAYS * DAY if self.text else now + DAY,))

    def close(self) -> None:
        def shut():
            if self._db is not None:
                self._db.close()
                self._db = None
        self._thread.submit(shut).result()
        self._thread.shutdown()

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
        return self._open().execute("SELECT COUNT(*) FROM commands WHERE app = ? AND at >= ? "
                                    "AND result != 'unheard'", (app, start)).fetchone()[0]

    def summary(self, app: str, days: int = 7, tz_minutes: int = 0) -> dict:
        """Everything the dashboard shows about one app. tz_minutes: the viewer's offset from UTC."""
        return self._thread.submit(self._summary, app, days, tz_minutes * 60).result()

    def _summary(self, app: str, days: int, tz: int) -> dict:
        db, now = self._open(), self.clock()
        today = (now + tz) // DAY * DAY - tz                   # midnight where the viewer is
        start = today - (days - 1) * DAY
        step = 3600 if days == 1 else DAY
        rows = db.execute("SELECT at, result, reason, path, voice, ms, who, kind, target FROM commands "
                          "WHERE app = ? AND at >= ? AND at <= ? ORDER BY at", (app, start, now)).fetchall()
        # The same stretch of time before it, so half of today isn't compared with a whole day.
        before = db.execute("SELECT result, ms FROM commands WHERE app = ? AND at >= ? AND at <= ?",
                            (app, start - days * DAY, now - days * DAY)).fetchall()
        first = db.execute("SELECT MIN(at) FROM commands WHERE app = ?", (app,)).fetchone()[0]

        buckets = [{"at": start + i * step, "worked": 0, "failed": 0, "cancelled": 0}
                   for i in range(24 if days == 1 else days)]
        reasons, notes, people = Counter(), Counter(), set()
        voice = 0
        speeds, used = defaultdict(list), defaultdict(Counter)
        for at, result, reason, path, spoken, ms, who, kind, target in rows:
            if result == "unheard":
                notes["unheard"] += 1
                continue
            people.add(who)
            buckets[min(len(buckets) - 1, int((at - start) // step))][result] += 1
            voice += spoken
            if result == "worked":
                if ms is not None:
                    speeds[path].append(ms)
                if reason:
                    notes[reason] += 1
            else:
                reasons[(result, reason)] += 1
            if kind:
                used[(kind, target)][result] += 1
        every = sorted(ms for group in speeds.values() for ms in group)
        recent = db.execute("SELECT at, reason, voice, kind, target, text FROM commands WHERE app = ? AND "
                            "result = 'failed' AND at >= ? AND at <= ? ORDER BY at DESC LIMIT 20",
                            (app, start, now)).fetchall()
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
