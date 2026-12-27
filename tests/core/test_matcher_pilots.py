"""Matcher behaviour found by the pilot mocks: ties settled by what each choice can explain,
filter words that look like change words, names said before the question word."""

import json
from datetime import date
from pathlib import Path

import pytest

from airhail_core import intents, protocol

MOCKS = Path(__file__).resolve().parents[1] / "mocks"
TODAY = date(2026, 12, 27)


def manifest(name):
    return protocol.normalize_manifest(json.loads((MOCKS / f"{name}.manifest.json").read_text(encoding="utf-8")))


def got(name, text):
    m = intents.match(text, manifest(name), TODAY)
    return m and (m.kind, m.target.get("id") or m.target.get("type"), m.params)


@pytest.mark.parametrize("name,text,expected", [
    # two screens or questions fit the words; only one can explain the rest
    ("pharmacy", "how much is outstanding", ("query", "outstanding", {})),
    ("pharmacy", "how much stock of paracetamol 500mg do we have", ("query", "stockOf", {"medicine": "paracetamol 500mg"})),
    ("pharmacy", "how much does ABC Traders owe", ("query", "customerOutstanding", {"customer": "ABC Traders"})),
    ("broker", "what is my balance", ("query", "fundsAvailable", {})),
    ("broker", "how much is Zenith Bank trading at", ("query", "priceOf", {"stock": "Zenith Bank"})),
    # words that mean "change" elsewhere, but here are a filter's name or value
    ("broker", "show my buy orders", ("navigate", "orders", {"side": "Buy"})),
    ("pharmacy", "show H1 schedule medicines", ("navigate", "medicines", {"schedule": "H1"})),
    ("pharmacy", "medicines schedule H1", ("navigate", "medicines", {"schedule": "H1"})),   # not a medicine called "schedule H1"
    # a date word that is part of the question's own name
    ("broker", "what is my profit today", ("query", "todaysPnL", {})),
    ("pharmacy", "what is expiring in 30 days", ("query", "expiringSoon", {"days": "30"})),
    ("pharmacy", "open customers in Pune", ("navigate", "customers", {"city": "Pune"})),
    ("broker", "search for Zenith Bank", ("search", "stock", {"query": "Zenith Bank"})),
    ("broker", "find Veda Pharma", ("search", "stock", {"query": "Veda Pharma"})),
])
def test_understood_instantly(name, text, expected):
    assert got(name, text) == expected


@pytest.mark.parametrize("name,text", [
    ("pharmacy", "show ABC Traders unpaid bills"),            # sales or purchase: both fit, so ask
    ("broker", "buy 10 shares of Orion Steel"),
    ("broker", "place a buy order"),
    ("broker", "how do I make an order"),                     # a "how to", not a question about data
    ("pharmacy", "schedule a report"),
    ("broker", "search for"),
    ("broker", "find holdings in profit"),                    # a screen, not a stock name
    ("broker", "search for orders today"),
    ("pharmacy", "how much does ABC Traders owe us today"),
])
def test_left_to_the_model(name, text):
    assert got(name, text) is None
