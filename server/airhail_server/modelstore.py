"""The App Model: what AirHail has learned about apps, kept once and used for everybody.

Two layers live in the same tables. The *shared* layer (workspace "") describes a product as
such. A *workspace* layer holds what one customer's own use of the product taught us. Anything
new lands in the workspace layer; `promote` copies to the shared layer only what at least K
different workspaces agree on, so one customer's own setup (their custom fields, their list of
customers) never reaches another customer. `view` reads both, the workspace winning.

Only structure is kept (see `airhail_core.appmodel`): no values, no rows. `compile_manifest`
turns the model into the same manifest an ERP's SDK would send, so the planner, the matcher and
the safety rules are the same in both modes.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from airhail_core import appmodel, protocol
from airhail_core.appmodel import slug

SOURCES = {"extension": 1, "recorded": 2, "authored": 3, "sdk": 4}
PROMOTE_K = 3                       # different workspaces that must agree
STALE_AFTER = 3                     # observations in a row that no longer show an element
KEEP_OBSERVATIONS_DAYS = 30
MAX_PRODUCTS = 2000
MAX_OWN_PRODUCTS = 50                # sites one workspace can add on its own
MAX_TOKENS = 10
HOST = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, host_patterns TEXT NOT NULL DEFAULT '[]',
  visibility TEXT NOT NULL DEFAULT 'shared', owner_workspace TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'active', created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS workspaces (id TEXT PRIMARY KEY, share INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS screens (
  id INTEGER PRIMARY KEY, product TEXT NOT NULL, workspace TEXT NOT NULL DEFAULT '', key TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '', group_path TEXT NOT NULL DEFAULT '', route TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'other', signature TEXT NOT NULL DEFAULT '', columns TEXT NOT NULL DEFAULT '[]',
  filters TEXT NOT NULL DEFAULT '[]', source TEXT NOT NULL DEFAULT 'extension', rank INTEGER NOT NULL DEFAULT 1,
  seen INTEGER NOT NULL DEFAULT 0, tenants INTEGER NOT NULL DEFAULT 1, drift INTEGER NOT NULL DEFAULT 0,
  first_seen REAL NOT NULL, last_seen REAL NOT NULL, stale INTEGER NOT NULL DEFAULT 0,
  UNIQUE (product, workspace, key));
CREATE TABLE IF NOT EXISTS elements (
  id INTEGER PRIMARY KEY, screen_id INTEGER NOT NULL REFERENCES screens(id) ON DELETE CASCADE,
  key TEXT NOT NULL, kind TEXT NOT NULL, role TEXT NOT NULL DEFAULT '', label TEXT NOT NULL DEFAULT '',
  type TEXT NOT NULL DEFAULT '', required INTEGER NOT NULL DEFAULT 0, risk TEXT NOT NULL DEFAULT 'confirm',
  options TEXT, locators TEXT NOT NULL DEFAULT '[]', source TEXT NOT NULL DEFAULT 'extension',
  rank INTEGER NOT NULL DEFAULT 1, seen INTEGER NOT NULL DEFAULT 0, missed INTEGER NOT NULL DEFAULT 0,
  last_seen REAL NOT NULL, stale INTEGER NOT NULL DEFAULT 0, UNIQUE (screen_id, key));
CREATE TABLE IF NOT EXISTS observations (id INTEGER PRIMARY KEY, product TEXT NOT NULL, workspace TEXT NOT NULL,
  at REAL NOT NULL, signature TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vocabulary (workspace TEXT NOT NULL, product TEXT NOT NULL, value TEXT NOT NULL,
  added REAL NOT NULL, PRIMARY KEY (workspace, product, value));
CREATE TABLE IF NOT EXISTS ext_tokens (id INTEGER PRIMARY KEY, hash TEXT NOT NULL UNIQUE, workspace TEXT NOT NULL,
  label TEXT NOT NULL DEFAULT '', created REAL NOT NULL, last_used REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS screens_lookup ON screens (product, workspace);
CREATE INDEX IF NOT EXISTS obs_at ON observations (at);
"""


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _camel(text: str) -> str:
    w = [x for x in re.split(r"[^a-z0-9]+", text.lower()) if x]
    s = "".join(x if i == 0 else x.capitalize() for i, x in enumerate(w))
    return s if s[:1].isalpha() else ("p" + s if s else "")


class ModelStore:
    def __init__(self, path: str | Path = ":memory:", clock=time.time):
        self.clock = clock
        self.lock = threading.RLock()
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA secure_delete = ON")          # deleted knowledge is really gone
        self.db.executescript(SCHEMA)

    # -- products ------------------------------------------------------------------------------
    def add_product(self, ident: str, name: str, hosts: list[str], *, visibility: str = "shared",
                    owner_workspace: str = "") -> str:
        ident = slug(ident, 40)
        if not ident or visibility not in ("shared", "private"):
            raise ValueError("a product needs a name and a visibility of shared or private")
        if visibility == "private" and not owner_workspace:
            raise ValueError("a private product belongs to a workspace")
        hosts = [h.strip().lower() for h in hosts if h.strip()]
        with self.lock, self.db:
            if self.db.execute("SELECT COUNT(*) FROM products").fetchone()[0] >= MAX_PRODUCTS:
                raise ValueError("too many products")
            self.db.execute("INSERT OR REPLACE INTO products VALUES (?,?,?,?,?,'active',COALESCE("
                            "(SELECT created FROM products WHERE id=?),?))",
                            (ident, name.strip()[:80], _json(hosts), visibility, owner_workspace, ident, self.clock()))
        return ident

    def product_for_host(self, host: str, workspace: str = "") -> str | None:
        """The product a website belongs to: "app.groww.in" matches "groww.in" and "*.groww.in"."""
        host = (host or "").lower().split(":")[0]
        for row in self.db.execute("SELECT id, host_patterns, visibility, owner_workspace FROM products WHERE status='active'"):
            if row["visibility"] == "private" and row["owner_workspace"] != workspace:
                continue
            for p in json.loads(row["host_patterns"]):
                base = p[2:] if p.startswith("*.") else p
                if host == base or host.endswith("." + base):
                    return row["id"]
        return None

    def product_for(self, workspace: str, host: str) -> str | None:
        """The product for a site, or a new one that only this workspace sees. A site AirHail has not
        met yet is still learned, but it is private until the team makes it a shared product."""
        host = (host or "").lower().split(":")[0].strip(".")
        if not HOST.match(host) or "." not in host and host != "localhost":
            return None
        found = self.product_for_host(host, workspace)
        if found:
            return found
        with self.lock:
            own = self.db.execute("SELECT COUNT(*) FROM products WHERE owner_workspace=?", (workspace,)).fetchone()[0]
            if own >= MAX_OWN_PRODUCTS:
                return None
            return self.add_product(host, host, [host], visibility="private", owner_workspace=workspace)

    # -- extension sign-in -----------------------------------------------------------------------
    def make_token(self, workspace: str, label: str = "") -> str:
        """A token for one browser. Only a hash is kept, so a copy of the database can't be used."""
        token = "axt_" + secrets.token_urlsafe(32)
        with self.lock, self.db:
            self._touch_workspace(workspace)
            rows = self.db.execute("SELECT id FROM ext_tokens WHERE workspace=? ORDER BY created", (workspace,)).fetchall()
            for old in rows[:max(0, len(rows) - MAX_TOKENS + 1)]:         # the oldest browsers are signed out
                self.db.execute("DELETE FROM ext_tokens WHERE id=?", (old["id"],))
            self.db.execute("INSERT INTO ext_tokens (hash, workspace, label, created) VALUES (?,?,?,?)",
                            (hashlib.sha256(token.encode()).hexdigest(), workspace, label[:60], self.clock()))
        return token

    def token_workspace(self, token: str) -> str | None:
        h = hashlib.sha256((token or "").encode()).hexdigest()
        row = self.db.execute("SELECT id, workspace, last_used FROM ext_tokens WHERE hash=?", (h,)).fetchone()
        if row is None:
            return None
        if self.clock() - row["last_used"] > 300:
            with self.lock, self.db:
                self.db.execute("UPDATE ext_tokens SET last_used=? WHERE id=?", (self.clock(), row["id"]))
        return row["workspace"]

    def tokens(self, workspace: str) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT id, label, created, last_used FROM ext_tokens WHERE workspace=? ORDER BY created DESC", (workspace,))]

    def revoke_token(self, workspace: str, ident: int) -> bool:
        with self.lock, self.db:
            return self.db.execute("DELETE FROM ext_tokens WHERE id=? AND workspace=?", (ident, workspace)).rowcount > 0

    def sharing(self, workspace: str) -> bool:
        r = self.db.execute("SELECT share FROM workspaces WHERE id=?", (workspace,)).fetchone()
        return True if r is None else bool(r["share"])

    def summary(self, workspace: str) -> list[dict]:
        """What AirHail knows about this workspace's apps, for the customer to see."""
        out = []
        for p in self.db.execute("SELECT * FROM products WHERE status='active'"):
            mine = self.db.execute(
                "SELECT COUNT(*) n, MAX(last_seen) at, SUM(stale) stale FROM screens WHERE product=? AND workspace=?",
                (p["id"], workspace)).fetchone()
            if not mine["n"]:
                continue
            els = self.db.execute("SELECT COUNT(*) FROM elements WHERE stale=0 AND screen_id IN "
                                  "(SELECT id FROM screens WHERE product=? AND workspace=?)", (p["id"], workspace)).fetchone()[0]
            out.append({"product": p["id"], "name": p["name"], "hosts": json.loads(p["host_patterns"]),
                        "private": p["visibility"] == "private", "screens": mine["n"], "elements": els,
                        "last_seen": mine["at"], "changed": self.db.execute(
                            "SELECT COUNT(*) FROM screens WHERE product=? AND workspace=? AND drift>0", (p["id"], workspace)).fetchone()[0]})
        return sorted(out, key=lambda x: -(x["last_seen"] or 0))

    def visible(self, product: str, workspace: str) -> bool:
        p = self._product(product)
        return bool(p) and p["status"] == "active" and (p["visibility"] == "shared" or p["owner_workspace"] == workspace)

    def set_status(self, product: str, status: str) -> None:
        """The kill switch: a product that is not "active" is neither learned nor compiled."""
        with self.lock, self.db:
            self.db.execute("UPDATE products SET status=? WHERE id=?", (status, product))

    def _product(self, product: str):
        return self.db.execute("SELECT * FROM products WHERE id=?", (product,)).fetchone()

    def set_sharing(self, workspace: str, share: bool) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT INTO workspaces VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET share=excluded.share",
                            (workspace, int(share), self.clock()))

    def _touch_workspace(self, workspace: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO workspaces VALUES (?,1,?)", (workspace, self.clock()))

    # -- learning ------------------------------------------------------------------------------
    def ingest(self, workspace: str, raw: dict, *, source: str = "extension") -> dict:
        """Take one observation from a customer's browser. Returns {accepted, dropped, drift, screen}."""
        if not workspace:
            raise ValueError("an observation belongs to a workspace")
        clean, dropped = appmodel.sanitize_observation(raw)
        report = {"accepted": False, "dropped": [{"what": w, "why": y} for w, y in dropped], "drift": False}
        if clean is None:
            return report
        product = self._product(clean["product"])
        if product is None or product["status"] != "active":
            report["dropped"].append({"what": "observation", "why": "unknown or switched-off product"})
            return report
        with self.lock, self.db:
            self._touch_workspace(workspace)
            report["drift"] = self._merge(clean["product"], workspace, clean, source)
            self.db.execute("INSERT INTO observations (product, workspace, at, signature, payload) VALUES (?,?,?,?,?)",
                            (clean["product"], workspace, self.clock(), clean["signature"], _json(clean)))
        report.update(accepted=True, screen=clean["key"])
        return report

    def _merge(self, product: str, workspace: str, obs: dict, source: str) -> bool:
        now, rank = self.clock(), SOURCES.get(source, 1)
        row = self.db.execute("SELECT * FROM screens WHERE product=? AND workspace=? AND key=?",
                              (product, workspace, obs["key"])).fetchone()
        group = " > ".join(obs["nav_path"][:-1])
        title = obs["title"] or (obs["nav_path"][-1] if obs["nav_path"] else "")
        columns = [c for t in obs["tables"] for c in t["columns"]]
        drift = False
        if row is None:
            sid = self.db.execute(
                "INSERT INTO screens (product, workspace, key, title, group_path, route, kind, signature, columns, filters,"
                " source, rank, seen, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)",
                (product, workspace, obs["key"], title, group, obs["route"], obs["kind"], obs["signature"],
                 _json(columns), _json(obs["filters"]), source, rank, now, now)).lastrowid
        else:
            sid = row["id"]
            drift = bool(row["signature"]) and row["signature"] != obs["signature"] and rank >= row["rank"]
            better = rank >= row["rank"]                      # a lower source only fills what is empty
            self.db.execute(
                "UPDATE screens SET title=?, group_path=?, kind=?, signature=?, columns=?, filters=?, source=?, rank=?,"
                " seen=seen+1, drift=drift+?, last_seen=?, stale=0 WHERE id=?",
                (title if better and title else row["title"] or title,
                 group if better and group else row["group_path"] or group,
                 obs["kind"] if better and obs["kind"] != "other" else row["kind"],
                 obs["signature"] if better else row["signature"],
                 _json(columns) if better and columns else row["columns"],
                 _json(obs["filters"]) if better and obs["filters"] else row["filters"],
                 source if better else row["source"], max(rank, row["rank"]), int(drift), now, sid))
        have = set()
        for e in obs["elements"]:
            have.add(e["key"])
            old = self.db.execute("SELECT * FROM elements WHERE screen_id=? AND key=?", (sid, e["key"])).fetchone()
            options = _json(e["options"]) if "options" in e else None
            if old is None:
                self.db.execute(
                    "INSERT INTO elements (screen_id, key, kind, role, label, type, required, risk, options, locators,"
                    " source, rank, seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1,?)",
                    (sid, e["key"], e["kind"], e["role"], e["label"], e.get("type", ""), int(e["required"]), e["risk"],
                     options, _json(e["locators"]), source, rank, now))
            else:
                better = rank >= old["rank"]
                # a stricter risk always wins, whoever said it
                risk = max(e["risk"], old["risk"], key=("safe", "confirm", "blocked").index)
                self.db.execute(
                    "UPDATE elements SET role=?, label=?, type=?, required=?, risk=?, options=?, locators=?, source=?, rank=?,"
                    " seen=seen+1, missed=0, last_seen=?, stale=0 WHERE id=?",
                    (e["role"] if better and e["role"] else old["role"], e["label"] or old["label"],
                     e.get("type", "") if better and e.get("type") else old["type"], int(e["required"]), risk,
                     options if better and options else old["options"],
                     _json(e["locators"]) if better and e["locators"] else old["locators"],
                     source if better else old["source"], max(rank, old["rank"]), now, old["id"]))
        for old in self.db.execute("SELECT id, key, missed FROM elements WHERE screen_id=?", (sid,)).fetchall():
            if old["key"] not in have:                        # known, but not on this screen today
                missed = old["missed"] + 1
                self.db.execute("UPDATE elements SET missed=?, stale=? WHERE id=?",
                                (missed, int(missed >= STALE_AFTER), old["id"]))
        return drift

    def ingest_manifest(self, workspace: str, product: str, manifest: dict) -> int:
        """An ERP's own description (what its SDK sends in `hello`) is the best source there is."""
        manifest = protocol.normalize_manifest(manifest)
        n = 0
        with self.lock, self.db:
            self._touch_workspace(workspace)
            for s in manifest["screens"]:
                fields = [{"kind": "field", "label": name, "type": {"enum": "choice", "boolean": "checkbox"}.get(p["type"], p["type"]),
                           "options": p.get("enum"), "locators": []} for name, p in s["params"].items()]
                obs, _ = appmodel.sanitize_observation({
                    "v": 1, "product": product, "url": "/" + s["id"], "title": s["title"],
                    "nav_path": [s["group"], s["title"]] if s["group"] else [s["title"]], "elements": fields, "tables": []})
                if obs:
                    obs["key"] = slug(s["id"], 80) or obs["key"]
                    self._merge(product, workspace, obs, "sdk")
                    n += 1
            for name in manifest["vocabulary"]:
                self.add_vocabulary(workspace, product, name)
        return n

    def add_vocabulary(self, workspace: str, product: str, value: str) -> None:
        value = appmodel.words(value, 60)
        if value:
            with self.lock, self.db:
                self.db.execute("INSERT OR IGNORE INTO vocabulary VALUES (?,?,?,?)", (workspace, product, value, self.clock()))

    # -- reading -------------------------------------------------------------------------------
    def _screens(self, product: str, workspace: str) -> list[dict]:
        out = []
        for s in self.db.execute("SELECT * FROM screens WHERE product=? AND workspace=? AND stale=0", (product, workspace)):
            els = [dict(e) for e in self.db.execute("SELECT * FROM elements WHERE screen_id=? AND stale=0", (s["id"],))]
            for e in els:
                e["options"] = json.loads(e["options"]) if e["options"] else None
                e["locators"] = json.loads(e["locators"])
            out.append({**dict(s), "columns": json.loads(s["columns"]), "filters": json.loads(s["filters"]), "elements": els})
        return out

    def view(self, product: str, workspace: str) -> list[dict]:
        """The shared layer with this workspace's own knowledge on top. Another workspace's is never here."""
        row = self._product(product)
        if row is None or row["status"] != "active":
            return []
        merged: dict[str, dict] = {s["key"]: s for s in self._screens(product, "")}
        for s in self._screens(product, workspace) if workspace else []:
            base = merged.get(s["key"])
            if base:
                keep = {e["key"]: e for e in base["elements"]}
                keep.update({e["key"]: e for e in s["elements"]})
                s = {**base, **{k: v for k, v in s.items() if v not in ("", None, [])}, "elements": list(keep.values())}
            merged[s["key"]] = s
        for s in merged.values():
            s["confidence"] = round(min(0.99, s["seen"] / (s["seen"] + 2) + 0.05 * (s["tenants"] - 1)), 2)
        return sorted(merged.values(), key=lambda s: (s["group_path"], s["title"]))

    def vocabulary(self, workspace: str, product: str) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT value FROM vocabulary WHERE workspace=? AND product=? ORDER BY value",
                                              (workspace, product))]

    def compile_manifest(self, product: str, workspace: str) -> dict:
        """The model, as the manifest an ERP's SDK would have sent. The planner needs nothing else."""
        row = self._product(product)
        raw = {"app": {"name": row["name"] if row else product, "description": ""}, "screens": [], "actions": [],
               "vocabulary": self.vocabulary(workspace, product)}
        for s in self.view(product, workspace):
            params = {}
            for e in s["elements"]:
                kind = {"choice": "enum", "radio": "enum", "checkbox": "boolean", "number": "number", "date": "date",
                        "text": "string", "search": "string", "email": "string"}.get(e.get("type", ""))
                name = _camel(e["label"])
                if e["kind"] != "field" or not kind or not name or e["risk"] == "blocked":
                    continue
                if kind == "enum":
                    if not e["options"]:
                        continue
                    params[name] = {"type": "enum", "enum": e["options"]}
                else:
                    params[name] = {"type": kind}
            sid = re.sub(r"[^A-Za-z0-9_.\-]", "_", s["key"])
            if not sid[:1].isalpha():
                sid = "s" + sid
            raw["screens"].append({"id": sid, "title": s["title"] or s["key"], "group": s["group_path"].split(" > ")[0],
                                   "description": "", "params": params, "auto": s["confidence"] < 0.8})
            for e in s["elements"]:
                if e["kind"] == "button":
                    raw["actions"].append({"id": f"{sid}.{slug(e['label']) or 'button'}", "title": e["label"],
                                           "description": f"on {s['title'] or s['key']}", "risk": e["risk"]})
        raw["actions"] = list({a["id"]: a for a in raw["actions"]}.values())
        return protocol.normalize_manifest(raw)

    # -- sharing -------------------------------------------------------------------------------
    def promote(self, product: str, k: int = PROMOTE_K) -> dict:
        """Copy to the shared layer what at least `k` workspaces (that allow sharing) agree on.
        Dropdown choices only when the whole list is the same, so a customer's own list never gets out."""
        row = self._product(product)
        if row is None or row["status"] != "active" or row["visibility"] == "private":
            return {"screens": 0, "elements": 0}
        with self.lock, self.db:
            sharers = {r[0] for r in self.db.execute("SELECT id FROM workspaces WHERE share=1")}
            by_screen: dict[str, list[dict]] = {}
            for ws in sharers:
                for s in self._screens(product, ws):
                    by_screen.setdefault(s["key"], []).append(s)
            made_screens = made_elements = 0
            now = self.clock()
            for key, group in by_screen.items():
                if len(group) < k:
                    continue
                best = max(group, key=lambda s: s["seen"])
                sid = self.db.execute(
                    "INSERT INTO screens (product, workspace, key, title, group_path, route, kind, signature, columns, filters,"
                    " source, rank, seen, tenants, first_seen, last_seen) VALUES (?,'',?,?,?,?,?,?,?,?,'extension',1,?,?,?,?) "
                    "ON CONFLICT(product, workspace, key) DO UPDATE SET title=excluded.title, group_path=excluded.group_path,"
                    " route=excluded.route, kind=excluded.kind, signature=excluded.signature, columns=excluded.columns,"
                    " filters=excluded.filters, seen=excluded.seen, tenants=excluded.tenants, last_seen=excluded.last_seen, stale=0 "
                    "RETURNING id",
                    (product, key, best["title"], best["group_path"], best["route"], best["kind"], best["signature"],
                     _json(best["columns"]), _json(best["filters"]), sum(s["seen"] for s in group), len(group), now, now)).fetchone()[0]
                made_screens += 1
                by_element: dict[str, list[dict]] = {}
                for s in group:
                    for e in s["elements"]:
                        by_element.setdefault(e["key"], []).append(e)
                for ekey, es in by_element.items():
                    if len(es) < k:
                        continue
                    top = max(es, key=lambda e: e["seen"])
                    options = None
                    if top["options"] is not None:
                        same = [e for e in es if e["options"] == top["options"]]
                        options = top["options"] if len(same) >= k else None
                    types = {e["type"] for e in es}
                    agreed = [loc for loc in top["locators"]
                              if sum(loc in e["locators"] for e in es) >= k]
                    risk = max((e["risk"] for e in es), key=("safe", "confirm", "blocked").index)
                    self.db.execute(
                        "INSERT INTO elements (screen_id, key, kind, role, label, type, required, risk, options, locators, source,"
                        " rank, seen, last_seen) VALUES (?,?,?,?,?,?,0,?,?,?,'extension',1,?,?) "
                        "ON CONFLICT(screen_id, key) DO UPDATE SET role=excluded.role, label=excluded.label, type=excluded.type,"
                        " risk=excluded.risk, options=excluded.options, locators=excluded.locators, seen=excluded.seen,"
                        " last_seen=excluded.last_seen, stale=0",
                        (sid, ekey, top["kind"], top["role"], top["label"], top["type"] if len(types) == 1 else "",
                         risk, _json(options) if options is not None else None, _json(agreed),
                         sum(e["seen"] for e in es), now))
                    made_elements += 1
        return {"screens": made_screens, "elements": made_elements}

    # -- forgetting ----------------------------------------------------------------------------
    def forget_workspace(self, workspace: str, product: str | None = None) -> dict:
        """Delete everything this workspace taught us (about one product, or all). What others already
        share stays: it is theirs too. A private product with nothing left is removed."""
        if not workspace:
            raise ValueError("the shared layer is not a workspace")
        sel, arg = ("AND product=?", (product,)) if product else ("", ())
        with self.lock, self.db:
            screens = self.db.execute(f"DELETE FROM screens WHERE workspace=? {sel}", (workspace, *arg)).rowcount
            obs = self.db.execute(f"DELETE FROM observations WHERE workspace=? {sel}", (workspace, *arg)).rowcount
            words = self.db.execute(f"DELETE FROM vocabulary WHERE workspace=? {sel}", (workspace, *arg)).rowcount
            if product:
                self.db.execute("DELETE FROM products WHERE id=? AND visibility='private' AND owner_workspace=?", (product, workspace))
            else:
                self.db.execute("DELETE FROM products WHERE visibility='private' AND owner_workspace=?", (workspace,))
                self.db.execute("DELETE FROM ext_tokens WHERE workspace=?", (workspace,))
                self.db.execute("DELETE FROM workspaces WHERE id=?", (workspace,))
        return {"screens": screens, "observations": obs, "vocabulary": words}

    def prune(self, days: int = KEEP_OBSERVATIONS_DAYS) -> int:
        with self.lock, self.db:
            return self.db.execute("DELETE FROM observations WHERE at < ?", (self.clock() - days * 86400,)).rowcount

    def close(self) -> None:
        self.db.close()
