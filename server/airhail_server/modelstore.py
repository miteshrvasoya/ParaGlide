"""The App Model: what AirHail has learned about apps, kept once and used for everybody.

Two layers live in the same tables. The *shared* layer (workspace "") describes a product as
such, once per website. A *workspace* layer holds only what one customer saw that the shared layer
doesn't have. What at least K different workspaces agree on is copied to the shared layer (and the
copies are dropped), so one customer's own setup (their custom fields, their list of customers)
never reaches another customer. When the site changes, the new form is agreed on the same way and
what nobody sees any more goes stale. `view` reads both, the workspace winning.

Only structure is kept (see `airhail_core.appmodel`): no values, no rows. `compile_manifest`
turns the model into the same manifest an ERP's SDK would send, so the planner, the matcher and
the safety rules are the same in both modes.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time

from airhail_core import appmodel, protocol
from airhail_core.appmodel import slug

from .db import Database
from .learned import spec

SOURCES = {"extension": 1, "recorded": 2, "authored": 3, "sdk": 4}
PROMOTE_K = 2                       # different workspaces that must agree
STALE_SHARED = 6                    # observations in a row, from anyone sharing, without a shared element
STALE_AFTER = 3                     # observations in a row that no longer show an element
KEEP_OBSERVATIONS_DAYS = 30
MAX_PRODUCTS = 20000
MAX_OWN_PRODUCTS = 200               # sites one workspace can add on its own
MAX_TOKENS = 10
MAX_SITES = 100
KEEP_RELEASES = 10
SITE = re.compile(r"^https?://[a-z0-9.-]{1,253}(:\d{1,5})?$")
HOST = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")
# Sites on somebody's own network: theirs alone, never shared.
INSIDE = re.compile(r"^([\d.]+|localhost|[^.]+|.+\.(local|localhost|internal|intranet|lan|corp|home|test))$")

def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _camel(text: str) -> str:
    w = [x for x in re.split(r"[^a-z0-9]+", text.lower()) if x]
    s = "".join(x if i == 0 else x.capitalize() for i, x in enumerate(w))
    return s if s[:1].isalpha() else ("p" + s if s else "")


def _covered(mine: dict, shared: dict | None) -> bool:
    """Is what was seen already in the shared layer, so a copy of its own would add nothing?"""
    return bool(shared) and all(mine.get(f) == shared.get(f) for f in ("label", "role", "risk", "options")) \
        and (mine.get("type") or "") in ("", shared.get("type") or "") \
        and all(loc in mine["locators"] for loc in shared["locators"]) and bool(shared["locators"] or not mine["locators"])


def _shape(content: dict) -> str:
    """What a release would do: screens, buttons and where they are."""
    screens = [{k: v for k, v in x.items() if k != "auto"} for x in content["screens"]]

    def plain(x):
        if isinstance(x, dict):
            return {k: sorted(v, key=_json) if k == "locators" else plain(v) for k, v in x.items() if k != "element"}
        return x
    return json.dumps([screens, content["actions"], plain(content["targets"])], sort_keys=True)


class ModelStore:
    def __init__(self, database: Database | None = None, clock=time.time, agree: int = PROMOTE_K):
        self.clock = clock
        self.agree = max(1, agree)
        self.lock = threading.RLock()           # writes that read first wait their turn
        self.db = database or Database()

    # -- products ------------------------------------------------------------------------------
    def add_product(self, ident: str, name: str, hosts: list[str], *, visibility: str = "shared",
                    owner_workspace: str = "") -> str:
        ident = slug(ident, 40)
        if not ident or visibility not in ("shared", "private"):
            raise ValueError("a product needs a name and a visibility of shared or private")
        if visibility == "private" and not owner_workspace:
            raise ValueError("a private product belongs to a workspace")
        hosts = [h.strip().lower() for h in hosts if h.strip()]
        with self.lock, self.db.tx() as db:
            if db.execute("SELECT count(*) FROM products").fetchone()[0] >= MAX_PRODUCTS:
                raise ValueError("too many products")
            db.execute("INSERT INTO products VALUES (%s,%s,%s,%s,%s,'active',%s) ON CONFLICT (id) DO UPDATE SET "
                       "name=excluded.name, host_patterns=excluded.host_patterns, visibility=excluded.visibility, "
                       "owner_workspace=excluded.owner_workspace, status=excluded.status",
                       (ident, name.strip()[:80], _json(hosts), visibility, owner_workspace, self.clock()))
        return ident

    def product_for_host(self, host: str, workspace: str = "") -> str | None:
        """The product a website belongs to: "app.groww.in" matches "groww.in" and "*.groww.in"."""
        host = (host or "").lower().split(":")[0]
        with self.db.tx() as db:
            rows = db.execute("SELECT id, host_patterns, visibility, owner_workspace FROM products "
                              "WHERE status='active' ORDER BY created, id").fetchall()
        rows = [r for r in rows if r["visibility"] != "private" or r["owner_workspace"] == workspace]
        plain = host.removeprefix("www.")
        for row in rows:                             # a site met on its own: that host alone
            if "=" + plain in json.loads(row["host_patterns"]):
                return row["id"]
        for row in rows:
            for p in json.loads(row["host_patterns"]):
                base = p[2:] if p.startswith("*.") else p
                if host == base or host.endswith("." + base):
                    return row["id"]
        return None

    def product_for(self, workspace: str, host: str) -> str | None:
        """The product for a site, made the first time anyone meets it: one for everybody, or for a
        site on somebody's own network, one that only they see."""
        host = (host or "").lower().split(":")[0].strip(".")
        if not HOST.match(host) or "." not in host and host != "localhost":
            return None
        with self.lock:
            found = self.product_for_host(host, workspace)
            if found:
                return found
            with self.db.tx(workspace) as db:
                own = db.execute("SELECT count(*) FROM products WHERE owner_workspace=%s", (workspace,)).fetchone()[0]
            if own >= MAX_OWN_PRODUCTS:
                return None
            if INSIDE.match(host):
                ident = slug(f"{host}-{hashlib.sha256(workspace.encode()).hexdigest()[:6]}", 40)
                return self.add_product(ident, host, [host], visibility="private", owner_workspace=workspace)
            plain = host.removeprefix("www.")
            ident = slug(plain, 40)
            if self._product(ident):                  # two long names that start the same
                ident = f"{ident[:31]}-{hashlib.sha256(plain.encode()).hexdigest()[:8]}"
            return self.add_product(ident, plain, ["=" + plain], owner_workspace=workspace)

    # -- extension sign-in -----------------------------------------------------------------------
    def make_token(self, workspace: str, label: str = "") -> str:
        """A token for one browser. Only a hash is kept, so a copy of the database can't be used."""
        token = "axt_" + secrets.token_urlsafe(32)
        with self.lock, self.db.tx(workspace) as db:
            self._touch_workspace(db, workspace)
            rows = db.execute("SELECT id FROM ext_tokens WHERE workspace=%s ORDER BY created, id", (workspace,)).fetchall()
            for old in rows[:max(0, len(rows) - MAX_TOKENS + 1)]:         # the oldest browsers are signed out
                db.execute("DELETE FROM ext_tokens WHERE id=%s", (old["id"],))
            db.execute("INSERT INTO ext_tokens (hash, workspace, label, created) VALUES (%s,%s,%s,%s)",
                       (hashlib.sha256(token.encode()).hexdigest(), workspace, label[:60], self.clock()))
        return token

    def token_workspace(self, token: str) -> str | None:
        h = hashlib.sha256((token or "").encode()).hexdigest()
        with self.db.tx() as db:                    # before we know whose it is
            row = db.execute("SELECT id, workspace, last_used FROM ext_tokens WHERE hash=%s", (h,)).fetchone()
            if row is None:
                return None
            if self.clock() - row["last_used"] > 300:
                db.execute("UPDATE ext_tokens SET last_used=%s WHERE id=%s", (self.clock(), row["id"]))
        return row["workspace"]

    def tokens(self, workspace: str) -> list[dict]:
        with self.db.tx(workspace) as db:
            return [dict(r) for r in db.execute(
                "SELECT id, label, created, last_used FROM ext_tokens WHERE workspace=%s ORDER BY created DESC, id DESC",
                (workspace,))]

    def set_sites(self, token: str, sites: list[str]) -> None:
        """The sites one browser has the extension switched on for, as it last told us."""
        h = hashlib.sha256((token or "").encode()).hexdigest()
        with self.lock, self.db.tx() as db:
            row = db.execute("SELECT id, workspace FROM ext_tokens WHERE hash=%s", (h,)).fetchone()
            if row is None:
                return
            clean = sorted({s.lower() for s in sites if isinstance(s, str) and SITE.match(s.lower())})[:MAX_SITES]
            with self.db.tx(row["workspace"]) as mine:
                mine.execute("DELETE FROM ext_sites WHERE token=%s", (row["id"],))
                for s in clean:
                    mine.execute("INSERT INTO ext_sites VALUES (%s,%s,%s,%s)", (row["id"], row["workspace"], s, self.clock()))

    def sites(self, workspace: str) -> list[str]:
        with self.db.tx(workspace) as db:
            return [r[0] for r in db.execute(
                'SELECT site FROM ext_sites WHERE workspace=%s GROUP BY site ORDER BY site COLLATE "C"', (workspace,))]

    def revoke_token(self, workspace: str, ident: int) -> bool:
        with self.lock, self.db.tx(workspace) as db:          # its sites go with it
            return db.execute("DELETE FROM ext_tokens WHERE id=%s AND workspace=%s", (ident, workspace)).rowcount > 0

    def sharing(self, workspace: str) -> bool:
        with self.db.tx(workspace) as db:
            r = db.execute("SELECT share FROM workspaces WHERE id=%s", (workspace,)).fetchone()
        return True if r is None else bool(r["share"])           # on until switched off

    def summary(self, workspace: str) -> list[dict]:
        """What AirHail knows about this workspace's apps, for the customer to see."""
        out = []
        with self.db.tx(workspace) as db:
            for p in db.execute("SELECT * FROM products WHERE status='active' ORDER BY created, id").fetchall():
                mine = db.execute("SELECT count(*) AS n, max(last_seen) AS at, count(*) FILTER (WHERE drift>0) AS changed "
                                  "FROM screens WHERE product=%s AND workspace=%s", (p["id"], workspace)).fetchone()
                if not mine["n"]:
                    continue
                els = db.execute(
                    "SELECT count(DISTINCT (s.key, e.key)) FROM elements e JOIN screens s ON s.id=e.screen_id WHERE e.stale=0 "
                    "AND s.product=%s AND s.workspace IN (%s,'') AND s.key IN (SELECT key FROM screens WHERE product=%s "
                    "AND workspace=%s)", (p["id"], workspace, p["id"], workspace)).fetchone()[0]
                latest = db.execute("SELECT version, content FROM releases WHERE product=%s AND workspace=%s AND retired=0 "
                                    "ORDER BY version DESC LIMIT 1", (p["id"], workspace)).fetchone()
                pin = db.execute("SELECT r.version, r.content FROM release_pins x JOIN releases r USING (workspace, product, version) "
                                 "WHERE x.workspace=%s AND x.product=%s", (workspace, p["id"])).fetchone()
                serving = pin or latest
                back = serving and self._earlier(db, p["id"], workspace, serving["version"], json.loads(serving["content"]))
                problems = [dict(r) for r in db.execute(
                    "SELECT screen, label, at FROM site_alerts WHERE workspace=%s AND product=%s AND at>%s ORDER BY at DESC LIMIT 10",
                    (workspace, p["id"], self.clock() - 30 * 86400)).fetchall()]
                out.append({"went_back": bool(pin), "can_go_back": back is not None, "problems": problems,
                            "product": p["id"], "name": p["name"], "hosts": [h.lstrip("=") for h in json.loads(p["host_patterns"])],
                            "private": p["visibility"] == "private", "screens": mine["n"], "elements": els,
                            "last_seen": mine["at"], "changed": mine["changed"]})
        return sorted(out, key=lambda x: -(x["last_seen"] or 0))

    def visible(self, product: str, workspace: str) -> bool:
        p = self._product(product)
        return bool(p) and p["status"] == "active" and (p["visibility"] == "shared" or p["owner_workspace"] == workspace)

    def everything(self, workspace: str) -> dict:
        """What this workspace taught us, for the customer's own copy."""
        with self.db.tx(workspace) as db:
            products = [r[0] for r in db.execute("SELECT id FROM products ORDER BY id").fetchall()]
            screens = {p: self._screens(db, p, workspace) for p in products}
            words = [dict(r) for r in db.execute("SELECT product, value FROM vocabulary WHERE workspace=%s "
                                                 "ORDER BY product, value", (workspace,)).fetchall()]
        return {"screens": {p: s for p, s in screens.items() if s}, "names": words,
                "sites": self.sites(workspace), "browsers": self.tokens(workspace), "sharing": self.sharing(workspace)}

    def set_status(self, product: str, status: str) -> None:
        """The kill switch: a product that is not "active" is neither learned nor compiled."""
        with self.lock, self.db.tx() as db:
            db.execute("UPDATE products SET status=%s WHERE id=%s", (status, product))

    def _product(self, product: str):
        with self.db.tx() as db:
            return db.execute("SELECT * FROM products WHERE id=%s", (product,)).fetchone()

    def set_sharing(self, workspace: str, share: bool) -> None:
        with self.lock, self.db.tx(workspace) as db:
            db.execute("INSERT INTO workspaces VALUES (%s,%s,%s) ON CONFLICT(id) DO UPDATE SET share=excluded.share",
                       (workspace, int(share), self.clock()))

    def _touch_workspace(self, db, workspace: str) -> None:
        db.execute("INSERT INTO workspaces VALUES (%s,1,%s) ON CONFLICT DO NOTHING", (workspace, self.clock()))

    # -- learning ------------------------------------------------------------------------------
    def _tidy(self) -> None:
        """Once a day, delete what the extension sent longer ago than it is kept."""
        if self.clock() - getattr(self, "_pruned", 0) >= 86400:
            self._pruned = self.clock()
            self.prune()

    def ingest(self, workspace: str, raw: dict, *, source: str = "extension") -> dict:
        """Take one observation from a customer's browser. Returns {accepted, dropped, drift, screen}."""
        self._tidy()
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
        with self.lock, self.db.tx(workspace) as db:
            self._touch_workspace(db, workspace)
            known = self._shared_elements(db, clean["product"], clean["key"])
            report["drift"] = self._merge(db, clean["product"], workspace, clean, source, known)
            self._note_menu(db, clean["product"], workspace, clean)
            if any(not _covered(e, known.get(e["key"])) for e in clean["elements"]) or not known:
                db.execute("INSERT INTO observations (product, workspace, at, signature, payload) VALUES (%s,%s,%s,%s,%s)",
                           (clean["product"], workspace, self.clock(), clean["signature"], _json(clean)))
        if known and self.sharing(workspace):
            self._watch(clean["product"], clean)
        report.update(accepted=True, screen=clean["key"], screens=[clean["key"], *(m["key"] for m in clean["menu"])])
        return report

    def _shared_elements(self, db, product: str, key: str) -> dict[str, dict]:
        rows = db.execute("SELECT e.* FROM elements e JOIN screens s ON s.id=e.screen_id WHERE s.product=%s AND "
                          "s.workspace='' AND s.key=%s AND e.stale=0", (product, key)).fetchall()
        return {r["key"]: {**dict(r), "options": json.loads(r["options"]) if r["options"] else None,
                           "locators": json.loads(r["locators"])} for r in rows}

    def _note_menu(self, db, product: str, workspace: str, obs: dict) -> None:
        """Screens the menu leads to are known before anyone opens them."""
        for m in obs.get("menu", []):
            if db.execute("SELECT 1 FROM screens WHERE product=%s AND workspace IN (%s,'') AND key=%s",
                          (product, workspace, m["key"])).fetchone():
                continue
            db.execute("INSERT INTO screens (product, workspace, key, title, group_path, route, kind, signature, columns,"
                       " filters, source, rank, seen, first_seen, last_seen) VALUES (%s,%s,%s,%s,%s,%s,'other','','[]','[]',"
                       "'extension',1,1,%s,%s)", (product, workspace, m["key"], m["title"], m["group"], m["route"],
                                                  self.clock(), self.clock()))

    def _watch(self, product: str, obs: dict) -> None:
        """Has a shared screen changed? What is missing time after time, for everyone, goes stale."""
        have = {e["key"] for e in obs["elements"]}
        with self.lock, self.db.tx() as db:
            row = db.execute("SELECT id FROM screens WHERE product=%s AND workspace='' AND key=%s",
                             (product, obs["key"])).fetchone()
            if not row:
                return
            db.execute("UPDATE screens SET last_seen=%s WHERE id=%s", (self.clock(), row["id"]))
            for e in db.execute("SELECT id, key, missed FROM elements WHERE screen_id=%s", (row["id"],)).fetchall():
                missed = 0 if e["key"] in have else e["missed"] + 1
                db.execute("UPDATE elements SET missed=%s, stale=%s WHERE id=%s",
                           (missed, int(missed >= STALE_SHARED), e["id"]))

    def _merge(self, db, product: str, workspace: str, obs: dict, source: str, known: dict | None = None) -> bool:
        now, rank = self.clock(), SOURCES.get(source, 1)
        row = db.execute("SELECT * FROM screens WHERE product=%s AND workspace=%s AND key=%s",
                              (product, workspace, obs["key"])).fetchone()
        group = " > ".join(obs["nav_path"][:-1])
        title = obs["title"] or (obs["nav_path"][-1] if obs["nav_path"] else "")
        columns = [c for t in obs["tables"] for c in t["columns"]]
        drift = False
        if row is None:
            sid = db.execute(
                "INSERT INTO screens (product, workspace, key, title, group_path, route, kind, signature, columns, filters,"
                " source, rank, seen, first_seen, last_seen) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1,%s,%s) RETURNING id",
                (product, workspace, obs["key"], title, group, obs["route"], obs["kind"], obs["signature"],
                 _json(columns), _json(obs["filters"]), source, rank, now, now)).fetchone()[0]
        else:
            sid = row["id"]
            drift = bool(row["signature"]) and row["signature"] != obs["signature"] and rank >= row["rank"]
            better = rank >= row["rank"]                      # a lower source only fills what is empty
            db.execute(
                "UPDATE screens SET title=%s, group_path=%s, kind=%s, signature=%s, columns=%s, filters=%s, source=%s, rank=%s,"
                " seen=seen+1, drift=drift+%s, last_seen=%s, stale=0 WHERE id=%s",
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
            old = db.execute("SELECT * FROM elements WHERE screen_id=%s AND key=%s", (sid, e["key"])).fetchone()
            options = _json(e["options"]) if "options" in e else None
            if old is None and _covered(e, (known or {}).get(e["key"])):
                continue                              # everybody has it already: not kept twice
            if old is None:
                db.execute(
                    "INSERT INTO elements (screen_id, key, kind, role, label, type, required, risk, options, locators,"
                    " source, rank, seen, last_seen) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1,%s)",
                    (sid, e["key"], e["kind"], e["role"], e["label"], e.get("type", ""), int(e["required"]), e["risk"],
                     options, _json(e["locators"]), source, rank, now))
            else:
                better = rank >= old["rank"]
                # a stricter risk always wins, whoever said it
                risk = max(e["risk"], old["risk"], key=("safe", "confirm", "blocked").index)
                db.execute(
                    "UPDATE elements SET role=%s, label=%s, type=%s, required=%s, risk=%s, options=%s, locators=%s, source=%s, rank=%s,"
                    " seen=seen+1, missed=0, last_seen=%s, stale=0 WHERE id=%s",
                    (e["role"] if better and e["role"] else old["role"], e["label"] or old["label"],
                     e.get("type", "") if better and e.get("type") else old["type"], int(e["required"]), risk,
                     options if better and options else old["options"],
                     _json(e["locators"]) if better and e["locators"] else old["locators"],
                     source if better else old["source"], max(rank, old["rank"]), now, old["id"]))
        for old in db.execute("SELECT id, key, missed FROM elements WHERE screen_id=%s ORDER BY id", (sid,)).fetchall():
            if old["key"] not in have:                        # known, but not on this screen today
                missed = old["missed"] + 1
                db.execute("UPDATE elements SET missed=%s, stale=%s WHERE id=%s",
                                (missed, int(missed >= STALE_AFTER), old["id"]))
        return drift

    def ingest_manifest(self, workspace: str, product: str, manifest: dict) -> int:
        """An ERP's own description (what its SDK sends in `hello`) is the best source there is."""
        manifest = protocol.normalize_manifest(manifest)
        n = 0
        with self.lock, self.db.tx(workspace) as db:
            self._touch_workspace(db, workspace)
            for s in manifest["screens"]:
                fields = [{"kind": "field", "label": name, "type": {"enum": "choice", "boolean": "checkbox"}.get(p["type"], p["type"]),
                           "options": p.get("enum"), "locators": []} for name, p in s["params"].items()]
                obs, _ = appmodel.sanitize_observation({
                    "v": 1, "product": product, "url": "/" + s["id"], "title": s["title"],
                    "nav_path": [s["group"], s["title"]] if s["group"] else [s["title"]], "elements": fields, "tables": []})
                if obs:
                    obs["key"] = slug(s["id"], 80) or obs["key"]
                    self._merge(db, product, workspace, obs, "sdk")
                    n += 1
            for name in manifest["vocabulary"]:
                self.add_vocabulary(workspace, product, name)
        return n

    def add_vocabulary(self, workspace: str, product: str, value: str) -> None:
        value = appmodel.words(value, 60)
        if value:
            with self.lock, self.db.tx(workspace) as db:
                db.execute("INSERT INTO vocabulary VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                           (workspace, product, value, self.clock()))

    # -- reading -------------------------------------------------------------------------------
    def _screens(self, db, product: str, workspace: str, key: str | list[str] | None = None) -> list[dict]:
        out = []
        only, args = ("AND key = ANY(%s)", ([key] if isinstance(key, str) else key,)) if key else ("", ())
        for s in db.execute(f"SELECT * FROM screens WHERE product=%s AND workspace=%s AND stale=0 {only} ORDER BY id",
                            (product, workspace, *args)).fetchall():
            els = [dict(e) for e in db.execute("SELECT * FROM elements WHERE screen_id=%s AND stale=0 ORDER BY id", (s["id"],))]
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
        with self.db.tx(workspace) as db:
            shared = self._screens(db, product, "")
            own = self._screens(db, product, workspace) if workspace else []
        merged: dict[str, dict] = {s["key"]: s for s in shared}
        for s in own:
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
        with self.db.tx(workspace) as db:
            return [r[0] for r in db.execute(
                'SELECT value FROM vocabulary WHERE workspace=%s AND product=%s ORDER BY value COLLATE "C"', (workspace, product))]

    def compile_manifest(self, product: str, workspace: str) -> dict:
        """The model, as the manifest an ERP's SDK would have sent. The planner needs nothing else."""
        return protocol.normalize_manifest(self._compile(product, workspace)[0])

    def _compile(self, product: str, workspace: str, order=lambda element: element["locators"]) -> tuple[dict, dict]:
        """(the manifest, where each of its screens and buttons is and how to find it)."""
        row = self._product(product)
        raw = {"app": {"name": row["name"] if row else product, "description": ""}, "screens": [], "actions": [],
               "vocabulary": self.vocabulary(workspace, product)}
        targets: dict = {"screens": {}, "actions": {}}

        def find(e) -> dict:
            return {"element": e["id"], "label": e["label"], "type": e.get("type", ""), "locators": order(e)}

        for s in self.view(product, workspace):
            params, fields = {}, {}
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
                fields[name] = find(e)
            sid = re.sub(r"[^A-Za-z0-9_.\-]", "_", s["key"])
            if not sid[:1].isalpha():
                sid = "s" + sid
            title = s["title"] or s["key"]
            raw["screens"].append({"id": sid, "title": title, "group": s["group_path"].split(" > ")[0],
                                   "description": "", "params": params, "auto": s["confidence"] < 0.8})
            place = {"route": s["route"], "title": title}
            targets["screens"][sid] = {**place, "fields": fields}
            for e in s["elements"]:
                if e["kind"] == "button":
                    aid = f"{sid}.{slug(e['label']) or 'button'}"
                    raw["actions"].append({"id": aid, "title": e["label"], "description": f"on {title}", "risk": e["risk"]})
                    if e["risk"] != "blocked":
                        targets["actions"][aid] = {**place, "button": find(e), "risk": e["risk"]}
        raw["actions"] = list({a["id"]: a for a in raw["actions"]}.values())
        return raw, targets

    # -- releases: what is served, and taking it back ----------------------------------------------
    def release(self, product: str, workspace: str) -> dict:
        """{version, screens, actions, targets} for this customer. A new version is kept whenever
        what was learned, or the order of the ways to find something, has changed."""
        pinned = self._pinned(product, workspace)
        if pinned:
            return pinned
        with self.db.tx(workspace) as db:
            record = {(r["element_id"], r["locator"]): (r["worked"], r["failed"])
                      for r in db.execute("SELECT element_id, locator, worked, failed FROM locator_outcomes WHERE workspace=%s",
                                          (workspace,))}

        def order(e):
            def standing(locator):                     # proven first, untried next, failing last
                worked, failed = record.get((e["id"], spec(locator)), (0, 0))
                return 0 if worked > failed else 2 if failed else 1
            return sorted(e["locators"], key=standing)

        raw, targets = self._compile(product, workspace, order)
        content = {"screens": raw["screens"], "actions": raw["actions"], "targets": targets}
        text = json.dumps(content, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(text.encode()).hexdigest()
        with self.lock, self.db.tx(workspace) as db:
            mine = (product, workspace)
            same = db.execute("SELECT version, retired FROM releases WHERE product=%s AND workspace=%s AND hash=%s "
                              "ORDER BY version DESC LIMIT 1", (*mine, digest)).fetchone()
            if same and not same["retired"]:
                return {**content, "version": same["version"]}
            if same:                                   # taken back: serve the last good one instead
                good = db.execute("SELECT version, content FROM releases WHERE product=%s AND workspace=%s AND retired=0 "
                                  "ORDER BY version DESC LIMIT 1", mine).fetchone()
                empty = {"screens": [], "actions": [], "targets": {"screens": {}, "actions": {}}, "version": 0}
                return {**json.loads(good["content"]), "version": good["version"]} if good else empty
            version = db.execute("SELECT coalesce(max(version), 0) + 1 FROM releases WHERE product=%s AND workspace=%s",
                                 mine).fetchone()[0]
            db.execute("INSERT INTO releases (product, workspace, version, hash, content, at) VALUES (%s,%s,%s,%s,%s,%s)",
                       (*mine, version, digest, text, self.clock()))
            db.execute("DELETE FROM releases WHERE product=%s AND workspace=%s AND version <= %s", (*mine, version - KEEP_RELEASES))
        return {**content, "version": version}

    def _pinned(self, product: str, workspace: str) -> dict | None:
        """The version the customer went back to, if they did."""
        with self.db.tx(workspace) as db:
            r = db.execute("SELECT r.version, r.content FROM release_pins p JOIN releases r USING (workspace, product, version) "
                           "WHERE p.workspace=%s AND p.product=%s", (workspace, product)).fetchone()
        return {**json.loads(r["content"]), "version": r["version"]} if r else None

    def _earlier(self, db, product: str, workspace: str, version: int, content: dict) -> int | None:
        """The newest version before this one that would act differently. Versions that differ
        only in which way of finding something is tried first don't count."""
        for r in db.execute("SELECT version, content FROM releases WHERE product=%s AND workspace=%s AND version<%s "
                            "AND retired=0 ORDER BY version DESC", (product, workspace, version)).fetchall():
            if _shape(json.loads(r["content"])) != _shape(content):
                return r["version"]
        return None

    def go_back(self, product: str, workspace: str) -> bool:
        """Serve the version before the one in use, until `use_latest`. Pressing again goes further."""
        if not self.visible(product, workspace):
            return False
        now = self.release(product, workspace)
        with self.lock, self.db.tx(workspace) as db:
            version = self._earlier(db, product, workspace, now["version"], now)
            if version is None:
                return False
            db.execute("INSERT INTO release_pins VALUES (%s,%s,%s) ON CONFLICT (workspace, product) "
                       "DO UPDATE SET version=excluded.version", (workspace, product, version))
        return True

    def use_latest(self, product: str, workspace: str) -> None:
        with self.lock, self.db.tx(workspace) as db:
            db.execute("DELETE FROM release_pins WHERE workspace=%s AND product=%s", (workspace, product))

    # -- a site that stopped matching --------------------------------------------------------------
    def add_problem(self, workspace: str, product: str, screen: str, label: str = "") -> bool:
        """Note something that couldn't be found. True: tell the owner now (once a day a product)."""
        now = self.clock()
        with self.lock, self.db.tx(workspace) as db:
            new = db.execute("INSERT INTO site_alerts (workspace, product, screen, label, at) VALUES (%s,%s,%s,%s,%s) "
                             "ON CONFLICT DO NOTHING", (workspace, product, screen, label, now)).rowcount
            if not new:
                db.execute("UPDATE site_alerts SET at=%s WHERE workspace=%s AND product=%s AND screen=%s AND label=%s",
                           (now, workspace, product, screen, label))
                return False
            if db.execute("SELECT 1 FROM site_alerts WHERE workspace=%s AND product=%s AND mailed>%s",
                          (workspace, product, now - 86400)).fetchone():
                return False
            db.execute("UPDATE site_alerts SET mailed=%s WHERE workspace=%s AND product=%s AND screen=%s AND label=%s",
                       (now, workspace, product, screen, label))
        return True

    def clear_problem(self, workspace: str, product: str, screen: str, label: str = "") -> None:
        with self.lock, self.db.tx(workspace) as db:
            db.execute("DELETE FROM site_alerts WHERE workspace=%s AND product=%s AND screen=%s AND label=%s",
                       (workspace, product, screen, label))

    def retire_release(self, product: str, workspace: str) -> bool:
        """Take back the newest version, for a site that changed or something learned wrongly."""
        with self.lock, self.db.tx(workspace) as db:
            return db.execute("UPDATE releases SET retired=1 WHERE id = (SELECT id FROM releases WHERE product=%s AND "
                              "workspace=%s AND retired=0 ORDER BY version DESC LIMIT 1)", (product, workspace)).rowcount > 0

    def record_outcomes(self, workspace: str, outcomes: list[tuple[int, str, bool]]) -> None:
        """Which ways of finding an element worked in this customer's browser."""
        with self.lock, self.db.tx(workspace) as db:
            for element, locator, ok in outcomes:
                db.execute("INSERT INTO locator_outcomes SELECT %s,%s,%s,%s,%s WHERE EXISTS (SELECT 1 FROM elements WHERE id=%s) "
                           "ON CONFLICT (workspace, element_id, locator) DO UPDATE SET "
                           "worked=locator_outcomes.worked+excluded.worked, failed=locator_outcomes.failed+excluded.failed",
                           (workspace, element, locator, int(ok), int(not ok), element))

    # -- sharing -------------------------------------------------------------------------------
    def promote(self, product: str, k: int | None = None, screen: str | list[str] | None = None) -> dict:
        """Copy to the shared layer what at least `k` workspaces (that allow sharing) agree on.
        Dropdown choices only when the whole list is the same, so a customer's own list never gets out."""
        k = k or self.agree
        row = self._product(product)
        if row is None or row["status"] != "active" or row["visibility"] == "private":
            return {"screens": 0, "elements": 0}
        with self.lock, self.db.tx() as db:           # the one job that reads across customers
            sharers = [r[0] for r in db.execute("SELECT id FROM workspaces WHERE share=1 ORDER BY id")]
            by_screen: dict[str, list[dict]] = {}
            for ws in sharers:
                for s in self._screens(db, product, ws, screen):
                    by_screen.setdefault(s["key"], []).append(s)
            made_screens = made_elements = 0
            now = self.clock()
            for key, group in by_screen.items():
                if len(group) < k:
                    continue
                best = max(group, key=lambda s: (bool(s["elements"]), s["last_seen"]))
                sid = db.execute(
                    "INSERT INTO screens (product, workspace, key, title, group_path, route, kind, signature, columns, filters,"
                    " source, rank, seen, tenants, first_seen, last_seen) VALUES (%s,'',%s,%s,%s,%s,%s,%s,%s,%s,'extension',1,%s,%s,%s,%s) "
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
                    top = max(es, key=lambda e: e["last_seen"])      # the site as it is now
                    options = None
                    if top["options"] is not None:
                        same = [e for e in es if e["options"] == top["options"]]
                        options = top["options"] if len(same) >= k else None
                    types = {e["type"] for e in es}
                    agreed = [loc for loc in top["locators"]
                              if sum(loc in e["locators"] for e in es) >= k]
                    risk = max((e["risk"] for e in es), key=("safe", "confirm", "blocked").index)
                    db.execute(
                        "INSERT INTO elements (screen_id, key, kind, role, label, type, required, risk, options, locators, source,"
                        " rank, seen, last_seen) VALUES (%s,%s,%s,%s,%s,%s,0,%s,%s,%s,'extension',1,%s,%s) "
                        "ON CONFLICT(screen_id, key) DO UPDATE SET role=excluded.role, label=excluded.label, type=excluded.type,"
                        " risk=excluded.risk, options=excluded.options, locators=excluded.locators, seen=excluded.seen,"
                        " last_seen=excluded.last_seen, stale=0, missed=0",
                        (sid, ekey, top["kind"], top["role"], top["label"], top["type"] if len(types) == 1 else "",
                         risk, _json(options) if options is not None else None, _json(agreed),
                         sum(e["seen"] for e in es), now))
                    made_elements += 1
                shared = self._shared_elements(db, product, key)
                for s in group:
                    for e in s["elements"]:
                        if _covered(e, shared.get(e["key"])):
                            db.execute("DELETE FROM elements WHERE id=%s", (e["id"],))
        return {"screens": made_screens, "elements": made_elements}

    # -- forgetting ----------------------------------------------------------------------------
    def forget_workspace(self, workspace: str, product: str | None = None) -> dict:
        """Delete everything this workspace taught us (about one product, or all). What others already
        share stays: it is theirs too. A private product with nothing left is removed."""
        if not workspace:
            raise ValueError("the shared layer is not a workspace")
        sel, arg = ("AND product=%s", (product,)) if product else ("", ())
        with self.lock, self.db.tx(workspace) as db:
            screens = db.execute(f"DELETE FROM screens WHERE workspace=%s {sel}", (workspace, *arg)).rowcount
            db.execute(f"DELETE FROM releases WHERE workspace=%s {sel}", (workspace, *arg))
            if not product:
                db.execute("DELETE FROM locator_outcomes WHERE workspace=%s", (workspace,))
            db.execute(f"DELETE FROM release_pins WHERE workspace=%s {sel}", (workspace, *arg))
            db.execute(f"DELETE FROM site_alerts WHERE workspace=%s {sel}", (workspace, *arg))
            obs = db.execute(f"DELETE FROM observations WHERE workspace=%s {sel}", (workspace, *arg)).rowcount
            words = db.execute(f"DELETE FROM vocabulary WHERE workspace=%s {sel}", (workspace, *arg)).rowcount
            if product:
                db.execute("DELETE FROM products WHERE id=%s AND visibility='private' AND owner_workspace=%s", (product, workspace))
            else:
                db.execute("DELETE FROM products WHERE visibility='private' AND owner_workspace=%s", (workspace,))
                db.execute("DELETE FROM ext_tokens WHERE workspace=%s", (workspace,))
                db.execute("DELETE FROM workspaces WHERE id=%s", (workspace,))
        if not product:
            with self.db.tx() as db:                  # shared sites stay; who met them first is forgotten
                db.execute("UPDATE products SET owner_workspace='' WHERE visibility='shared' AND owner_workspace=%s",
                           (workspace,))
        return {"screens": screens, "observations": obs, "vocabulary": words}

    def prune(self, days: int = KEEP_OBSERVATIONS_DAYS) -> int:
        with self.lock, self.db.tx() as db:
            return db.execute("DELETE FROM observations WHERE at < %s", (self.clock() - days * 86400,)).rowcount

    def close(self) -> None:
        pass                        # connections belong to the pool in db.py
