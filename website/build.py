"""Builds the docs pages of the site from docs/*.md:  python website/build.py

Needs nothing but Python. With --check it only says whether the pages are up to date.
"""

from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
PAGES = [("index", "docs/quick-start.md", "Quick start"), ("integration-guide", "docs/integration-guide.md", "Integration guide"),
         ("config-file", "docs/config-file.md", "Describe your app in a file"), ("extension", "connectors/extension/README.md", "Browser extension"),
         ("architecture", "docs/architecture.md", "Architecture"), ("protocol", "docs/protocol.md", "Protocol"), ("security", "SECURITY.md", "Security")]
BY_SOURCE = {(ROOT / src).resolve(): name for name, src, _ in PAGES}

BUILDER = """<div class="builder">
<form id="make" autocomplete="off"><label>Your app's name<input id="m-app" value="Acme Books" maxlength="60"></label>
<label>Listening<select id="m-listen"><option value="push">Push to talk</option><option value="after-task">Hands-free</option><option value="always">Wake word</option></select></label>
<label id="m-wakebox" hidden>Wake word<input id="m-wake" value="Hey Acme" maxlength="40"></label>
<fieldset><legend>Screens people open most</legend><div id="m-screens"></div><button type="button" class="btn small ghost" id="m-add">Add a screen</button></fieldset></form>
<div class="code"><button type="button" class="copy">Copy</button><pre tabindex="0"><code id="m-out"></code></pre></div></div>"""


def slug(text: str) -> str:
    return re.sub(r"\s+", "-", re.sub(r"[^\w\s-]", "", re.sub(r"[`*]", "", text).lower()).strip())


def link(label: str, target: str, source: Path) -> str:
    if re.match(r"https?://", target):
        return f'<a href="{html.escape(target)}">{label}</a>'
    path, _, at = target.partition("#")
    name = BY_SOURCE.get((source.parent / path).resolve()) if path else ""
    if name is None:                                 # a file of the project that isn't on the site
        return label
    if re.sub("<[^>]+>", "", label).endswith(".md"):  # say the page's name, not the file's
        label = next(title for page, _, title in PAGES if page == name)
    return f'<a href="{name + ".html" if name else ""}{"#" + at if at else ""}">{label}</a>'


def inline(text: str, source: Path) -> str:
    codes: list[str] = []

    def keep(m):
        codes.append(f"<code>{html.escape(m[1], quote=False)}</code>")
        return f"\0{len(codes) - 1}\0"
    text = html.escape(re.sub(r"`([^`]+)`", keep, text), quote=False)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: link(m[1], html.unescape(m[2]), source), text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\s][^*]*)\*(?![\w*])", r"<em>\1</em>", text)
    return re.sub(r"\0(\d+)\0", lambda m: codes[int(m[1])], text)


def convert(text: str, source: Path) -> tuple[str, list[tuple[int, str, str, str]]]:
    """Markdown as used in docs/: headings, lists, tables, code, quotes."""
    lines, out, heads, i = text.splitlines(), [], [], 0
    bullet = re.compile(r"^(\s*)([*-]|\d+\.)\s+(.*)")
    while i < len(lines):
        s = lines[i]
        if not s.strip():
            i += 1
        elif s.strip() == "<!-- builder -->":
            out.append(BUILDER)
            i += 1
        elif s.startswith("```"):
            end = next(j for j in range(i + 1, len(lines)) if lines[j].startswith("```"))
            out.append(code(lines[i + 1:end]))
            i = end + 1
        elif m := re.match(r"(#{1,4}) (.+)", s):
            level, at = len(m[1]), slug(m[2])
            heads.append((level, re.sub(r"[`*]", "", m[2]), at, ""))
            out.append(f'<h{level} id="{at}">{inline(m[2], source)}</h{level}>')
            i += 1
        elif s.startswith("|"):
            end = next((j for j in range(i, len(lines)) if not lines[j].startswith("|")), len(lines))
            rows = [[c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", r.strip()[1:-1])] for r in lines[i:end]]
            head = "".join(f'<th scope="col">{inline(c, source)}</th>' for c in rows[0])
            body = "".join("<tr>" + "".join(f'<td data-l="{html.escape(re.sub("[`*]", "", h))}">{inline(c, source)}</td>'
                                             for h, c in zip(rows[0], r)) + "</tr>" for r in rows[2:])
            out.append(f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')
            i = end
        elif s.startswith(">"):
            while i < len(lines) and lines[i].startswith(">"):       # notes for maintainers only
                i += 1
        elif m := bullet.match(s):
            tag, items = ("ol" if m[2][0].isdigit() else "ul"), []
            while i < len(lines) and (m := bullet.match(lines[i])):
                parts, i, extra = [m[3]], i + 1, ""
                while i < len(lines) and (lines[i].startswith("  ") or not lines[i].strip() and i + 1 < len(lines) and lines[i + 1].startswith("  ")):
                    if lines[i].strip().startswith("```"):
                        end = next(j for j in range(i + 1, len(lines)) if lines[j].strip().startswith("```"))
                        extra += code([x.strip() for x in lines[i + 1:end]])
                        i = end
                    else:
                        parts.append(lines[i].strip())
                    i += 1
                items.append(f"<li>{inline(' '.join(p for p in parts if p), source)}{extra}</li>")
                if i + 1 < len(lines) and not lines[i].strip() and bullet.match(lines[i + 1]):
                    i += 1
            out.append(f"<{tag}>{''.join(items)}</{tag}>")
        else:
            start = i
            while i < len(lines) and lines[i].strip() and (i == start or not re.match(r"#|```|\||>|\s*([*-]|\d+\.)\s", lines[i])):
                i += 1
            out.append(f"<p>{inline(' '.join(x.strip() for x in lines[start:i]), source)}</p>")
    return "\n".join(out), heads


def code(lines: list[str]) -> str:
    return ('<div class="code"><button type="button" class="copy">Copy</button><pre tabindex="0"><code>'
            + html.escape("\n".join(lines), quote=False) + "</code></pre></div>")


def sections(body: str, page: str, title: str) -> list[dict]:
    """What the search looks through: one entry for each heading."""
    out = []
    for m in re.finditer(r'<h([1-4]) id="([^"]*)">(.*?)</h\1>(.*?)(?=<h[1-4] id|\Z)', body, re.S):
        plain = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()  # noqa: E731
        rest = m[4].replace(BUILDER, " ").replace(">Copy<", "><")
        out.append({"p": page, "t": title, "h": plain(m[3]), "i": m[2], "x": plain(rest)})
    return out


def build() -> dict[Path, str]:
    files, index = {}, []
    for n, (name, src, title) in enumerate(PAGES):
        body, heads = convert((ROOT / src).read_text(encoding="utf-8"), ROOT / src)
        index += sections(body, name, title)
        nav = "".join(f'<a href="{p}.html"{" aria-current=page" if p == name else ""}>{t}</a>' for p, _, t in PAGES)
        toc = "".join(f'<a href="#{at}">{html.escape(h)}</a>' for level, h, at, _ in heads if level == 2)
        turn = "".join(f'<a href="{PAGES[k][0]}.html" class="{c}"><small>{w}</small>{PAGES[k][2]}</a>'
                       for k, w, c in ((n - 1, "Previous", "prev"), (n + 1, "Next", "next")) if 0 <= k < len(PAGES))
        files[HERE / "docs" / f"{name}.html"] = PAGE.format(title=html.escape(title), nav=nav, toc=toc, body=body, turn=turn)
    files[HERE / "assets" / "search-index.js"] = "window.DOCS=" + json.dumps(index, ensure_ascii=False).replace("</", "<\\/") + ";\n"
    return files


PAGE = """<!doctype html>
<!-- Made by website/build.py from the Markdown files. Edit those. -->
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} - AirHail docs</title>
<link rel="icon" href="../assets/icon.svg">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400..700&family=JetBrains+Mono:wght@400;600&family=Unbounded:wght@400..700&display=swap">
<link rel="stylesheet" href="../assets/site.css"><link rel="stylesheet" href="../assets/docs.css">
</head>
<body class="docs">
<a class="skip" href="#main">Skip to content</a>
<header class="top"><a class="logo" href="../index.html"><svg viewBox="0 0 40 28" aria-hidden="true"><path d="M2 15C8 2 32 2 38 15c-5-4-8-4-12-2-4-2-8-2-12 0-4-2-7-2-12 2Z"/><path class="l" d="M4 15 20 27 36 15M14 13l6 14 6-14"/></svg>AirHail</a>
<div class="find"><label class="sr" for="q">Search the docs</label><input id="q" type="search" placeholder="Search the docs" autocomplete="off"><div id="hits" hidden></div></div>
<nav aria-label="Main"><a href="../index.html#demo">Demo</a></nav></header>
<div class="shell">
<nav class="side" aria-label="Documentation">{nav}</nav>
<main id="main">
{body}
<div class="turn">{turn}</div>
</main>
<nav class="toc" aria-label="On this page"><b>On this page</b>{toc}</nav>
</div>
<script src="../assets/search-index.js"></script><script src="../assets/docs.js"></script>
</body></html>
"""


if __name__ == "__main__":
    made = build()
    if "--check" in sys.argv:
        old = [p.name for p, text in made.items() if not p.is_file() or p.read_text(encoding="utf-8") != text]
        print("Out of date: " + ", ".join(old) + ". Run python website/build.py" if old else "Up to date")
        raise SystemExit(bool(old))
    for path, text in made.items():
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    print(f"built {len(made)} files")
