"""Lakeside Library: a sample app described to AirHail by airhail.json alone.

The pages contain one script tag and no other AirHail code. The questions and actions in
the file were imported from this app's own OpenAPI description. Made-up data, in memory.
"""

from __future__ import annotations

import secrets
from datetime import date, timedelta
from enum import Enum
from html import escape
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{title} - Lakeside Library</title>
<meta name="viewport" content="width=device-width"><style>body{{margin:0;font:16px Georgia,serif;color:#1d2b2a}}
nav{{background:#174b46;padding:12px 20px}}nav a{{color:#fff;margin-right:18px}}main{{padding:20px;max-width:860px}}
td,th{{text-align:left;padding:6px 14px 6px 0;border-bottom:1px solid #cdd8d6}}</style></head><body>
<nav><a href="/library/">Start</a><a href="/library/books">Books</a><a href="/library/loans">Loans</a></nav>
<main><h1>{title}</h1>{body}</main>
<script src="/sdk/airhail.js" data-key="pk_local_dev" data-config="/library/airhail.json"></script>
</body></html>"""


class Shelf(str, Enum):
    fiction = "FICTION"
    science = "SCIENCE"
    children = "CHILDRENS_BOOKS"


class Book(BaseModel):
    id: int
    title: str
    author: str
    shelf: Shelf
    available: bool


class BookList(BaseModel):
    items: list[Book]
    total: int


class Person(BaseModel):
    id: int
    name: str


class Borrower(BaseModel):
    id: int


class NewLoan(BaseModel):
    book_id: int
    member: Borrower
    due: date | None = None


class Loan(BaseModel):
    id: int
    book: str
    member: str
    due: date


class LoanStats(BaseModel):
    active: int
    overdue: int


class Login(BaseModel):
    name: str
    password: str


def table(head: list[str], rows: list[list]) -> str:
    cells = "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return "<table><tr>" + "".join(f"<th>{h}</th>" for h in head) + f"</tr>{cells}</table>"


def create_app() -> FastAPI:
    app = FastAPI(title="Lakeside Library", version="1.0")
    names = [("The Silent Harbour", "Nora Finch"), ("Rivers of Glass", "Amit Sen"), ("Why Stars Hum", "Lena Ortiz"),
             ("The Paper Fox", "Nora Finch"), ("Small Machines", "Amit Sen"), ("Moon Soup", "Tara Bell")]
    shelves = [Shelf.fiction, Shelf.fiction, Shelf.science, Shelf.children, Shelf.science, Shelf.children]
    books = [Book(id=i + 1, title=t, author=a, shelf=shelves[i], available=i % 3 != 1) for i, (t, a) in enumerate(names)]
    members = [Person(id=i + 1, name=n) for i, n in enumerate(["Ravi Kulkarni", "Sofia Marsh", "Leo Grant"])]
    today = date.today()
    loans = [Loan(id=1, book=names[1][0], member="Sofia Marsh", due=today - timedelta(days=3)),
             Loan(id=2, book=names[4][0], member="Leo Grant", due=today + timedelta(days=9))]

    def same_site(request: Request) -> None:
        """Changes need the token from this site's cookie, as many frameworks ask."""
        cookie = request.cookies.get("library_csrf")
        if not cookie or request.headers.get("x-csrf-token") != cookie:
            raise HTTPException(403, "missing CSRF token")

    # -- the API ----------------------------------------------------------------
    @app.get("/api/books", response_model=BookList, summary="List books", operation_id="listBooks")
    def list_books(author: str | None = None, shelf: Shelf | None = None, available: bool | None = None, page: int = 1):
        found = [b for b in books if (not author or author.lower() in b.author.lower())
                 and (shelf is None or b.shelf == shelf) and (available is None or b.available == available)]
        return BookList(items=found, total=len(found))

    @app.get("/api/members", response_model=list[Person], summary="Find members", operation_id="findMembers")
    def find_members(search: str = ""):
        return [m for m in members if search.lower() in m.name.lower()]

    @app.get("/api/loans/stats", response_model=LoanStats, summary="Get loan numbers", operation_id="loanStats")
    def loan_stats():
        return LoanStats(active=len(loans), overdue=sum(x.due < date.today() for x in loans))

    @app.post("/api/loans", response_model=Loan, summary="Lend a book", operation_id="lendBook",
              dependencies=[Depends(same_site)])
    def lend(new: NewLoan):
        book = next((b for b in books if b.id == new.book_id), None)
        member = next((m for m in members if m.id == new.member.id), None)
        if not book or not member:
            raise HTTPException(404, "no such book or member")
        if not book.available:
            raise HTTPException(409, f"{book.title} is already on loan")
        book.available = False
        loan = Loan(id=max((x.id for x in loans), default=0) + 1, book=book.title, member=member.name,
                    due=new.due or date.today() + timedelta(days=14))
        loans.append(loan)
        return loan

    @app.delete("/api/loans/{loan_id}", summary="Return a book", operation_id="returnBook",
                dependencies=[Depends(same_site)])
    def give_back(loan_id: int):
        loan = next((x for x in loans if x.id == loan_id), None)
        if not loan:
            raise HTTPException(404, "no such loan")
        loans.remove(loan)
        next(b for b in books if b.title == loan.book).available = True
        return {"book": loan.book}

    @app.post("/api/login", summary="Sign in")
    def login(data: Login):
        raise HTTPException(501, "only here so the importer has something to refuse")

    # -- the pages --------------------------------------------------------------
    def page(request: Request, title: str, body: str) -> HTMLResponse:
        r = HTMLResponse(PAGE.format(title=title, body=body))
        if "library_csrf" not in request.cookies:
            r.set_cookie("library_csrf", secrets.token_urlsafe(16), samesite="strict")
        return r

    @app.get("/", include_in_schema=False)
    def start(request: Request):
        return page(request, "Welcome", f"<p>{len(books)} books and {len(members)} members.</p>")

    @app.get("/books", include_in_schema=False)
    def books_page(request: Request, author: str = "", shelf: str = "", available: str = ""):
        found = [b for b in books if author.lower() in b.author.lower() and (not shelf or b.shelf.value == shelf)
                 and (not available or b.available == (available == "true"))]
        return page(request, "Books", f"<p>{len(found)} books</p>" + table(
            ["Title", "Author", "Shelf", "Available"],
            [[b.title, b.author, b.shelf.value, "yes" if b.available else "no"] for b in found]))

    @app.get("/members/{number}", include_in_schema=False)
    def member_page(request: Request, number: int):
        m = next((m for m in members if m.id == number), None)
        return page(request, escape(m.name) if m else "Nobody", table(
            ["Book", "Due"], [[x.book, x.due] for x in loans if m and x.member == m.name]))

    @app.get("/loans", include_in_schema=False)
    def loans_page(request: Request):
        return page(request, "Loans", table(["No.", "Book", "Member", "Due"], [[x.id, x.book, x.member, x.due] for x in loans]))

    @app.get("/airhail.json", include_in_schema=False)
    def config():
        return FileResponse(Path(__file__).parent / "airhail.json", media_type="application/json")

    return app
