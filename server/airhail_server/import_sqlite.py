"""Copy the data of the SQLite files AirHail used before into PostgreSQL.

    python -m airhail_server.import_sqlite            # data/keys.db, stats.db and model.db

The SQLite files are only read, and stay as they are. It refuses to run into a database that
already has accounts, so running it twice can't double anything.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from pathlib import Path

from .config import ROOT, Settings
from .db import Database

LEARNED = ("products", "workspaces", "screens", "elements", "observations", "vocabulary", "ext_tokens", "ext_sites")
SERIAL = ("screens", "elements", "observations", "ext_tokens")


def _read(path: Path) -> sqlite3.Connection | None:
    if not path.is_file():
        return None
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def _rows(db: sqlite3.Connection, table: str) -> list[dict]:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
        return []
    return [dict(r) for r in db.execute(f"SELECT * FROM {table}")]


def _insert(db, table: str, row: dict) -> None:
    names = ", ".join(f'"{n}"' for n in row)
    db.execute(f"INSERT INTO {table} ({names}) VALUES ({', '.join(['%s'] * len(row))})", tuple(row.values()))


def _accounts(source: sqlite3.Connection, db) -> int:
    apps = _rows(source, "apps")
    for a in apps:
        account = db.execute(
            "INSERT INTO accounts (email, password_hash, name, created_at) VALUES (%s,%s,%s,to_timestamp(%s)) RETURNING id",
            (a.get("email") or None, a["admin_hash"], a.get("owner") or "", a["created"])).fetchone()[0]
        org = db.execute(
            "INSERT INTO organisations (kind, name, plan, monthly_limit, paused, created_at) "
            "VALUES (%s,%s,%s,%s,%s,to_timestamp(%s)) RETURNING id",
            (a.get("kind") or "business", a["name"], a.get("plan") or "", a.get("monthly_limit") or 0,
             bool(a.get("paused")), a["created"])).fetchone()[0]
        db.execute("INSERT INTO memberships (account_id, org_id) VALUES (%s,%s)", (account, org))
        app = db.execute(
            "INSERT INTO apps (org_id, name, allowed_origins, disabled_at, created_at, changed_at) "
            "VALUES (%s,%s,%s,CASE WHEN %s THEN now() END,to_timestamp(%s),to_timestamp(%s)) RETURNING id",
            (org, a["name"], json.loads(a["origins"]), bool(a["disabled"]), a["created"], a["changed"])).fetchone()[0]
        db.execute("INSERT INTO api_keys (key, app_id, secret, created_at) VALUES (%s,%s,%s,to_timestamp(%s))",
                   (a["key"], app, a["secret"], a["created"]))
    keys = {a["key"] for a in apps}
    for r in _rows(source, "audit"):
        db.execute("INSERT INTO audit_log (at, app_key, action, note) VALUES (to_timestamp(%s),%s,%s,%s)",
                   (r["at"], r["key"], r["action"], r["note"]))
    for r in _rows(source, "seen"):
        if r["key"] in keys:
            db.execute("INSERT INTO connection_log (at, key, result, origin, detail) VALUES (to_timestamp(%s),%s,%s,%s,%s)",
                       (r["at"], r["key"], r["result"], r["origin"], r["detail"]))
    for r in _rows(source, "described"):
        if r["key"] in keys:
            db.execute("INSERT INTO app_manifests VALUES (%s,to_timestamp(%s),%s,%s,%s,%s,%s,%s,%s)",
                       tuple(r[n] for n in ("key", "at", "origin", "screens", "queries", "actions", "tasks", "searches", "names")))
    return len(apps)


def run(database: Database, keys: Path, stats: Path, model: Path) -> dict:
    """Everything in one transaction: it all arrives, or nothing does."""
    done = {"apps": 0, "commands": 0, "screens": 0}
    with database.tx() as db:
        for table in ("api_keys", "commands", "products"):
            if db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                raise SystemExit("That database already has data in it, so nothing was copied.")
        if source := _read(keys):
            done["apps"] = _accounts(source, db)
        if source := _read(stats):
            for r in _rows(source, "meta"):          # the salt: the same people stay the same people
                db.execute("INSERT INTO meta VALUES (%s,%s) ON CONFLICT (name) DO UPDATE SET value=excluded.value",
                           (r["name"], r["value"]))
            for r in _rows(source, "commands"):
                _insert(db, "commands", r)
                done["commands"] += 1
        if source := _read(model):
            tokens = {r["id"] for r in _rows(source, "ext_tokens")}
            for table in LEARNED:
                for r in _rows(source, table):
                    if table != "ext_sites" or r["token"] in tokens:
                        _insert(db, table, r)
                        done["screens"] += table == "screens"
            for table in SERIAL:                     # new rows continue after the copied ids
                db.execute(f"SELECT setval('{table}_id_seq', coalesce((SELECT max(id) FROM {table}), 0) + 1, false)")
    return done


def main() -> None:
    Settings.from_env()                              # reads .env
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("keys", "stats", "model"):
        ap.add_argument(f"--{name}", type=Path,
                        default=os.environ.get(f"AIRHAIL_{name.upper()}_FILE") or ROOT / "data" / f"{name}.db")
    args = ap.parse_args()
    database = Database(Settings.from_env().database_url)
    done = run(database, Path(args.keys), Path(args.stats), Path(args.model))
    print(f"Copied {done['apps']} apps, {done['commands']} commands and {done['screens']} learned screens.")


if __name__ == "__main__":
    main()
