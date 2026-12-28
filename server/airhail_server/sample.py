"""A small made-up app for the portal's "Try a command" box. Only the instant matcher reads it:
nothing is run, nothing is counted, and no language model is called."""

from __future__ import annotations

from datetime import date

from airhail_core import intents, protocol

MANIFEST = protocol.normalize_manifest({
    "app": {"name": "Sample Books"},
    "screens": [
        {"id": "invoices", "title": "Invoices", "params": {
            "status": {"type": "enum", "enum": ["paid", "unpaid", "overdue"]},
            "from": {"type": "date"}, "to": {"type": "date"}}},
        {"id": "customers", "title": "Customers"},
        {"id": "products", "title": "Products"},
        {"id": "reports", "title": "Reports"},
    ],
    "search": [{"type": "customer"}, {"type": "invoice"}],
})
EXAMPLES = ["open customers", "show unpaid invoices", "open invoices for last month", "find customer Ravi"]


def attempt(text: str) -> dict:
    found = intents.match(text, MANIFEST, date.today())
    if not found:
        return {"understood": False, "say": "The instant matcher doesn't handle this one. In your app it would go "
                "to the language model.", "calls": []}
    return {"understood": True, "say": found.say, "calls": found.calls}
