"""The manifest of the sample business app (examples/business-app), for tests."""

from airhail_core.protocol import normalize_manifest

DATES = {"from": {"type": "date"}, "to": {"type": "date"}}

MANIFEST = normalize_manifest({
    "app": {"name": "Acme Books", "description": "accounting, sales, purchases and inventory"},
    "screens": [
        {"id": "dashboard", "title": "Dashboard", "keywords": ["home"]},
        {"id": "salesInvoices", "title": "Sales invoices", "group": "Sales",
         "params": {"customer": {"type": "string"}, **DATES,
                    "status": {"type": "enum", "enum": ["paid", "unpaid", "overdue"]}}},
        {"id": "customers", "title": "Customers", "group": "Sales",
         "params": {"city": {"type": "string"}}},
        {"id": "purchaseInvoices", "title": "Purchase invoices", "group": "Purchases",
         "keywords": ["bills"],
         "params": {"supplier": {"type": "string"}, **DATES,
                    "status": {"type": "enum", "enum": ["paid", "unpaid", "overdue"]}}},
        {"id": "suppliers", "title": "Suppliers", "group": "Purchases"},
        {"id": "purchaseOrders", "title": "Purchase orders", "group": "Purchases"},
        {"id": "products", "title": "Products", "group": "Inventory",
         "params": {"category": {"type": "string"}}},
        {"id": "stock", "title": "Stock levels", "group": "Inventory", "keywords": ["stock"],
         "params": {"low": {"type": "boolean"}}},
        {"id": "gstSummary", "title": "GST summary", "group": "Reports", "keywords": ["tax"],
         "params": DATES},
        {"id": "users", "title": "Users", "group": "Settings"},
        {"id": "company", "title": "Company profile", "group": "Settings"},
    ],
    "search": [{"type": "invoice", "keywords": ["bill"]}, {"type": "customer"},
               {"type": "product", "keywords": ["medicine"]}],
    "queries": [
        {"id": "salesSummary", "title": "Sales", "keywords": ["revenue", "sold", "sale"],
         "params": DATES},
        {"id": "outstanding", "title": "Outstanding payments",
         "keywords": ["unpaid", "due", "pending", "receivable"]},
        {"id": "lowStock", "title": "Low stock items", "keywords": ["low", "reorder"]},
    ],
    "actions": [{"id": "createPurchaseOrder", "title": "Create purchase order", "risk": "confirm",
                 "params": {"supplier": {"type": "string", "required": True},
                            "product": {"type": "string", "required": True},
                            "quantity": {"type": "number", "required": True}}}],
    "tasks": [{"id": "generateReport", "title": "Generate report",
               "params": {"report": {"type": "enum", "enum": ["sales", "purchases", "gst",
                                                              "outstanding"]}, **DATES}}],
})
