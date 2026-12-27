"""Bright Tools Rental: a sample app of the old kind. Every click loads a new page from the
server, forms are laid out in tables without proper labels, and nothing is registered with
AirHail: only the script tag at the end of the page. Made-up data, kept in memory.

Run it by itself for a site without any AirHail code, to try the browser extension on:
    python examples/classic-app/app.py          (http://127.0.0.1:8790/)
"""

from __future__ import annotations

from datetime import date, timedelta
from html import escape
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse

PEOPLE = ["Asha Verma", "Ben Carter", "Chitra Iyer", "Dev Malik", "Elena Rossi", "Farid Khan"]
TOOLS = ["Drill", "Ladder", "Generator", "Tile cutter", "Pressure washer"]
STATUSES = ["Reserved", "Out", "Returned", "Late"]

PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{title} - Bright Tools Rental</title>
<meta name="viewport" content="width=device-width"><style>
body{{font:14px Verdana,sans-serif;margin:0;background:#f3f0e8;color:#222}}#top{{background:#7a3b12;color:#fff;padding:10px 16px}}
#menu{{background:#e4d9c4;padding:8px 16px}}#menu a{{margin-right:16px;color:#5a2a0c}}#body{{padding:16px;max-width:960px}}
.data{{border-collapse:collapse;background:#fff}}.data td,.data th{{border:1px solid #cbb;padding:5px 9px}}.msg{{background:#dff0d0;padding:8px}}
</style></head><body><div id="top"><b>Bright Tools Rental</b></div>
<div id="menu" role="navigation"><a href="{root}/">Home</a><a href="{root}/bookings">Bookings</a>
<a href="{root}/customers">Customers</a><a href="{root}/tools">Tools</a></div>
<div id="body"><h1>{title}</h1>{body}</div>
{script}</body></html>"""
SDK = """<script src="/sdk/airhail.js"></script>
<script>window.pg = AirHail.init({ server: location.origin, key: "pk_local_dev", app: { name: "Bright Tools" } });</script>
"""


def new_data() -> list[dict]:
    start = date.today()
    return [{"id": 501 + i, "who": PEOPLE[i % 6], "tool": TOOLS[i * 3 % 5], "status": STATUSES[i * 7 % 4],
             "due": (start + timedelta(days=i % 9 - 4)).isoformat()} for i in range(24)]


def options(names, chosen="", empty="Any") -> str:
    first = f'<option value="">{empty}</option>' if empty else ""
    return first + "".join(f'<option{" selected" if n == chosen else ""}>{escape(n)}</option>' for n in names)


def create_app(sdk: bool = True) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.bookings = new_data()

    def page(request: Request, title: str, body: str) -> HTMLResponse:
        root = request.scope.get("root_path", "")
        return HTMLResponse(PAGE.format(title=escape(title), body=body.replace("@@", root), root=root,
                                        script=SDK if sdk else ""))

    def find(number: int) -> dict:
        return next((b for b in app.state.bookings if b["id"] == number), {})

    @app.get("/")
    def home(request: Request):
        late = sum(b["status"] == "Late" for b in app.state.bookings)
        return page(request, "Home", f"<p>{len(app.state.bookings)} bookings, {late} late.</p>"
                    '<p>Notes for today:</p><iframe src="@@/notes" width="420" height="120" title="Notes"></iframe>'
                    '<div style="display:none">Internal: margin 38 percent</div>')

    @app.get("/notes")
    def notes(saved: str = ""):
        return HTMLResponse(f'<body style="font:13px Verdana"><form method="get"><p>Shop note: {escape(saved) or "none"}</p>'
                            '<input name="saved" placeholder="Write a note"> <button>Show note</button></form></body>')

    @app.get("/bookings")
    def bookings(request: Request, customer: str = "", status: str = "", due: str = "", msg: str = ""):
        rows = [b for b in app.state.bookings if (not status or b["status"] == status)
                and customer.lower() in b["who"].lower() and (not due or b["due"] <= due)]
        table = "".join(
            f'<tr><td>{b["id"]}</td><td>{escape(b["who"])}</td><td>{b["tool"]}</td><td>{b["due"]}</td><td>{b["status"]}</td>'
            f'<td><a href="@@/bookings/{b["id"]}">Open</a> <form method="post" action="@@/bookings/{b["id"]}/delete" '
            f'style="display:inline"><input type="submit" value="Delete"></form></td></tr>' for b in rows)
        return page(request, "Bookings", (f'<p class="msg">{escape(msg)}</p>' if msg else "") + f"""
<form method="get"><table><tr><td>Customer:</td><td><input name="customer" value="{escape(customer)}"></td>
<td>Status:</td><td><select name="status">{options(STATUSES, status)}</select></td>
<td>Due by:</td><td><input type="date" name="due" value="{escape(due)}"></td>
<td><input type="submit" value="Filter"></td></tr></table></form>
<p><a href="@@/bookings/new">New booking</a> &nbsp; {len(rows)} found</p>
<table class="data"><tr><th>No.</th><th>Customer</th><th>Tool</th><th>Due</th><th>Status</th><th></th></tr>{table}</table>""")

    @app.get("/bookings/new")
    def new(request: Request):
        return page(request, "New booking", f"""<form method="post" action="@@/bookings"><table>
<tr><td>Customer</td><td><select name="who">{options(PEOPLE, empty="Choose")}</select></td></tr>
<tr><td>Tool</td><td><select name="tool">{options(TOOLS, empty="Choose")}</select></td></tr>
<tr><td>Return on</td><td><input type="date" name="due"></td></tr>
<tr><td>Pay by</td><td><input type="radio" name="pay" value="c" checked> Cash <input type="radio" name="pay" value="k"> Card</td></tr>
<tr><td>Card number</td><td><input name="card"></td></tr>
<tr><td></td><td><input type="submit" value="Save booking"></td></tr></table></form>""")

    @app.post("/bookings")
    async def create(request: Request):
        form = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items()}
        number = max(b["id"] for b in app.state.bookings) + 1
        app.state.bookings.insert(0, {"id": number, "who": form.get("who", "?"), "tool": form.get("tool", "?"),
                                      "due": form.get("due", ""), "status": "Reserved"})
        return RedirectResponse(f"{request.scope.get('root_path', '')}/bookings?msg=Booking+{number}+saved", 303)

    @app.get("/bookings/{number}")
    def booking(request: Request, number: int):
        b = find(number)
        return page(request, f"Booking {number}", "".join(f"<p><b>{k}:</b> {escape(str(v))}</p>" for k, v in b.items())
                    or "<p>There is no such booking.</p>")

    @app.post("/bookings/{number}/delete")
    def delete(request: Request, number: int):
        app.state.bookings = [b for b in app.state.bookings if b["id"] != number]
        return RedirectResponse(f"{request.scope.get('root_path', '')}/bookings?msg=Booking+{number}+deleted", 303)

    @app.get("/customers")
    def customers(request: Request):
        return page(request, "Customers", '<table class="data"><tr><th>Name</th><th>Bookings</th><th>Door PIN</th></tr>' + "".join(
            f'<tr><td>{p}</td><td>{sum(b["who"] == p for b in app.state.bookings)}</td><td>40{i}7</td></tr>'
            for i, p in enumerate(PEOPLE)) + "</table>")

    @app.get("/tools")
    def tools(request: Request):
        return page(request, "Tools", "<ul>" + "".join(f"<li>{t}</li>" for t in TOOLS) + "</ul>")

    return app


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(create_app(sdk=False), host="127.0.0.1", port=8790, log_level="warning")
