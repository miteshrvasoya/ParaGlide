"""Phrase memory: a phrase the model worked out once runs without it the next time.

Each person has their own, kept by screen, so one person's page can't decide what another person's
words do. Like the statistics, database work never fails a command."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time

from .db import Database

KEEP_DAYS = 90


class Phrases:
    def __init__(self, database: Database, log=print, clock=time.time):
        self.db, self.log, self.clock = database, log, clock
        self._salt = b""

    def _key(self, who: str, screen: str, phrase: str) -> tuple[str, str]:
        if not self._salt:
            with self.db.tx() as db:
                db.execute("INSERT INTO meta VALUES ('salt', %s) ON CONFLICT DO NOTHING", (secrets.token_hex(16),))
                self._salt = db.execute("SELECT value FROM meta WHERE name='salt'").fetchone()[0].encode()
        def scramble(text: str, n: int) -> str:
            return hmac.new(self._salt, text.encode(), hashlib.sha256).hexdigest()[:n]
        return scramble(who, 16), scramble(json.dumps([screen, phrase]), 40)

    def find(self, app: str, who: str, screen: str, phrase: str) -> list[dict] | None:
        try:
            w, h = self._key(who, screen, phrase)
            with self.db.tx("app:" + app) as db:
                r = db.execute("UPDATE phrases SET at=%s WHERE app=%s AND who=%s AND hash=%s AND at>=%s RETURNING calls",
                               (self.clock(), app, w, h, self.clock() - KEEP_DAYS * 86400)).fetchone()
            return json.loads(r[0]) if r else None
        except Exception as e:
            self.log(f"Phrase memory can't be read ({type(e).__name__}).")
            return None

    def remember(self, app: str, who: str, screen: str, phrase: str, calls: list[dict]) -> None:
        try:
            w, h = self._key(who, screen, phrase)
            with self.db.tx("app:" + app) as db:
                db.execute("INSERT INTO phrases (app, who, hash, calls, at) VALUES (%s,%s,%s,%s,%s) "
                           "ON CONFLICT (app, who, hash) DO UPDATE SET calls=excluded.calls, at=excluded.at",
                           (app, w, h, json.dumps(calls), self.clock()))
                db.execute("DELETE FROM phrases WHERE app=%s AND at<%s", (app, self.clock() - KEEP_DAYS * 86400))
        except Exception as e:
            self.log(f"Phrase memory can't be saved ({type(e).__name__}).")

    def forget(self, app: str, who: str, screen: str, phrase: str) -> None:
        try:
            w, h = self._key(who, screen, phrase)
            with self.db.tx("app:" + app) as db:
                db.execute("DELETE FROM phrases WHERE app=%s AND who=%s AND hash=%s", (app, w, h))
        except Exception as e:
            self.log(f"Phrase memory can't be changed ({type(e).__name__}).")
