"""Instant commands with filters that were learned from a page."""

from datetime import date

import pytest

from airhail_core.intents import match
from airhail_core.protocol import normalize_manifest

MANIFEST = normalize_manifest({"app": {"name": "Pulse"}, "screens": [
    {"id": "tasks", "title": "Tasks", "auto": True, "params": {
        "findATask": {"type": "string", "match": "search"},
        "status": {"type": "enum", "enum": ["To do", "In progress", "Blocked", "Done"]},
        "owner": {"type": "enum", "enum": ["Maya Lin", "Omar Haddad", "Priya Nair", "Priya Shah"]},
        "due": {"type": "date", "match": "model"}}},
    {"id": "deals", "title": "Deals", "auto": True, "params": {
        "status": {"type": "enum", "enum": ["Open", "Won"]},
        "stage": {"type": "enum", "enum": ["Won", "Early stage"]}}}]})


@pytest.mark.parametrize("text, params", [
    ("only blocked tasks", {"status": "Blocked"}),
    ("show tasks in progress", {"status": "In progress"}),
    ("to do tasks", {"status": "To do"}),
    ("Omar's tasks", {"owner": "Omar Haddad"}),
    ("blocked tasks for Maya", {"status": "Blocked", "owner": "Maya Lin"}),
    ("tasks for Priya Nair", {"owner": "Priya Nair"}),
    ("search tasks for login page", {"findATask": "login page"}),
    ("open tasks", {}),
    ("tasks for Priya", None),              # two people
    ("tasks for Zubin", None),              # nobody: not a text search either
    ("tasks for Maya Patel", None),         # someone else
    ("tasks today", None),                  # "due by" isn't "due on"
    ("blocked or done tasks", None),
    ("tasks not done", None),
    ("won deals", None),                    # a status and a stage
])
def test_learned_filters(text, params):
    m = match(text, MANIFEST, date(2026, 12, 26))
    assert (m.calls[0]["args"]["params"] if m else None) == params
