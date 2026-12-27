"""Lets a signed-in customer's commands use what was learned about the site they are on.

The page says what it can see now; a release (modelstore.py) says what AirHail has learned. They
are put together into one manifest for the planner, and every screen or button that comes from
the release gets a *target*: where it is and how to find it again. The extension uses the target.
"""

from __future__ import annotations

import json
import re

from airhail_core import protocol

# Addresses that are never opened by going to them: doing so can itself do something.
RISKY_ROUTE = re.compile(r"log-?out|sign-?out|delete|remove|destroy|cancel|approve|reject|pay|checkout|unsubscribe", re.I)


def usable(route: str) -> bool:
    """A route that can be opened: no id to fill in, and nothing that acts by being visited."""
    return (route.startswith("/") and not route.startswith("//") and "{id}" not in route
            and not RISKY_ROUTE.search(route))


def _title(text: str) -> str:
    return " ".join(str(text).split()).casefold()


def merge(manifest: dict, release: dict) -> tuple[dict, dict]:
    """(the manifest with the learned screens and buttons added, {(tool, id): target}).
    The page's own description wins: learning only fills what it doesn't say."""
    screens = [dict(s) for s in manifest["screens"]]
    by_title = {_title(s["title"]): s for s in screens}
    targets: dict[tuple[str, str], dict] = {}
    for s in release["screens"]:
        target = release["targets"]["screens"].get(s["id"])
        if not target or not usable(target["route"]):
            continue
        here = by_title.get(_title(s["title"]))
        if here is None:
            here = {**s, "id": f"learned.{s['id']}", "auto": True}
            screens.append(here)
            by_title[_title(s["title"])] = here
        elif here.get("params") or not s["params"]:
            continue                                  # the page can do this one by itself
        else:
            here["params"] = s["params"]
        targets[("navigate", here["id"])] = target

    actions = [dict(a) for a in manifest["actions"]]
    for a in release["actions"]:
        target = release["targets"]["actions"].get(a["id"])
        if not target or a["risk"] == "blocked" or not usable(target["route"]):
            continue
        actions.append({**a, "id": f"learned.{a['id']}"})
        targets[("action", f"learned.{a['id']}")] = target

    merged = protocol.normalize_manifest({**manifest, "screens": screens, "actions": actions})
    have = {("navigate", s["id"]) for s in merged["screens"]} | {("action", a["id"]) for a in merged["actions"]}
    return merged, {k: v for k, v in targets.items() if k in have}       # limits may have cut some


def spec(locator: dict) -> str:
    return json.dumps(locator, sort_keys=True, ensure_ascii=False)


def locatable(targets: dict) -> dict[int, set[str]]:
    """What a browser may report on: only elements and locators it was sent."""
    out: dict[int, set[str]] = {}
    for target in targets.values():
        for item in [*target.get("fields", {}).values(), *([target["button"]] if "button" in target else [])]:
            out.setdefault(item["element"], set()).update(spec(loc) for loc in item["locators"])
    return out
