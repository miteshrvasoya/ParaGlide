"""Where "my commands" are kept. A personal account's are the person's own; a business account's
are for everyone using its app."""

from __future__ import annotations

import json
import time

from airhail_core import routines

from .db import Database


class Routines:
    def __init__(self, database: Database, log=print, clock=time.time):
        self.db, self.log, self.clock = database, log, clock

    def all(self, app: str) -> list[dict]:
        with self.db.tx("app:" + app) as db:
            return [{"id": r[0], "phrase": r[1], "steps": json.loads(r[2])} for r in db.execute(
                "SELECT id, phrase, steps FROM routines WHERE app=%s ORDER BY id", (app,))]

    def for_command(self, app: str) -> list[dict]:
        """As `all`, but never fails a command."""
        try:
            return self.all(app)
        except Exception as e:
            self.log(f"Routines can't be read ({type(e).__name__}).")
            return []

    def save(self, app: str, phrase: str, steps: list, ident: int | None = None) -> int:
        phrase, steps = routines.check(phrase, steps)
        have = self.all(app)
        if any(routines.shape(r["phrase"]) == routines.shape(phrase) and r["id"] != ident for r in have):
            raise ValueError("Another of your commands is said the same way.")
        with self.db.tx("app:" + app) as db:
            if ident is None:
                if len(have) >= routines.MAX_ROUTINES:
                    raise ValueError(f"That's the most you can have ({routines.MAX_ROUTINES}). Delete one first.")
                return db.execute("INSERT INTO routines (app, phrase, steps, at) VALUES (%s,%s,%s,%s) RETURNING id",
                                  (app, phrase, json.dumps(steps), self.clock())).fetchone()[0]
            if not db.execute("UPDATE routines SET phrase=%s, steps=%s, at=%s WHERE app=%s AND id=%s",
                              (phrase, json.dumps(steps), self.clock(), app, ident)).rowcount:
                raise ValueError("That command isn't there any more.")
            return ident

    def delete(self, app: str, ident: int | None = None) -> None:
        """One, or all of them when the account goes."""
        with self.db.tx("app:" + app) as db:
            if ident is None:
                db.execute("DELETE FROM routines WHERE app=%s", (app,))
            else:
                db.execute("DELETE FROM routines WHERE app=%s AND id=%s", (app, ident))
