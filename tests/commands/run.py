"""Measure how well AirHail understands commands.

    python tests/commands/run.py                 instant matcher only (no network)
    python tests/commands/run.py --show          also list what went wrong or was passed on
    python tests/commands/run.py --model 30      also send up to 30 passed-on commands to
                                                 the configured language model

The instant matcher may be right, wrong, or pass the command on to the model.
Wrong is the failure that matters: the target is zero.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "core"))

from demo_manifest import MANIFEST  # noqa: E402
from airhail_core import intents, protocol  # noqa: E402
from airhail_core.planner import MODEL_DOWN, Planner  # noqa: E402

TODAY = date(2026, 12, 26)
KEYS = {"navigate": "screen", "query": "name", "action": "name", "task": "name"}
KINDS = {"navigate": "screens", "query": "queries", "action": "actions", "task": "tasks",
         "search": "search"}


@dataclass
class Case:
    line: int
    lang: str
    text: str
    expected: list[tuple]        # acceptable calls: (tool, target, params); ("none",) = nothing


def use_manifest(path: Path) -> None:
    """Measure another app: a manifest saved from a page (see tests/mocks/dump_manifests.py)."""
    global MANIFEST
    MANIFEST = protocol.normalize_manifest(json.loads(Path(path).read_text(encoding="utf-8")))


def norm(value) -> str:
    return re.sub(r"\s+", " ", str(value)).strip().lower()


def parse_call(spec: str) -> tuple:
    spec = spec.strip()
    if spec == "none":
        return ("none", "", {})
    tool, target, *rest = spec.split(" ", 2)
    if not protocol.find(MANIFEST, KINDS[tool], target):
        raise ValueError(f"the sample app has no {tool} {target}")
    tail = rest[0] if rest else ""
    if tool == "search":
        return (tool, target, {"query": norm(tail)})
    known = protocol.find(MANIFEST, KINDS[tool], target)["params"]
    params = {}
    for pair in filter(None, (p.strip() for p in tail.split(","))):
        k, v = pair.split("=", 1)
        if k not in known:
            raise ValueError(f"{target} has no parameter {k}")
        params[k] = norm(v)
    return (tool, target, params)


def load(path: Path = HERE / "acme.txt") -> list[Case]:
    cases = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        lang, text, expected = (p.strip() for p in line.split("|"))
        # " or " separates calls only when a call follows it
        parts = re.split(r" or (?=(?:navigate|search|query|action|task|none)\b)", expected)
        cases.append(Case(n, lang, text, [parse_call(p) for p in parts]))
    return cases


def simplify(call: dict) -> tuple:
    tool, args = call["tool"], call["args"]
    if tool == "search":
        return (tool, args.get("type"), {"query": norm(args.get("query"))})
    return (tool, args.get(KEYS.get(tool, "")),
            {k: norm(v) for k, v in (args.get("params") or {}).items()})


def instant(case: Case) -> tuple[str, tuple | None]:
    m = intents.match(case.text, MANIFEST, TODAY)
    if m is None:
        return "passed on", None
    got = simplify(m.calls[0])
    return ("right" if got in case.expected else "wrong"), got


def with_model(case: Case, planner) -> tuple[str, list]:
    """Run the whole planner against a pretend app that changes nothing."""
    calls: list[tuple] = []

    def app(tool, args, confirm=False):
        if tool == "show_results":
            return {"ok": True}
        calls.append(simplify({"tool": tool, "args": args}))
        if tool == "search":
            return {"ok": True, "data": [{"title": "Example", "screen": None}]}
        return {"ok": True, "data": {"say": "Done."}}

    out = planner.run(case.text, MANIFEST, {}, app, today=TODAY)
    if out.say == MODEL_DOWN:
        return "no answer", calls
    if not calls:
        ok = any(e[0] == "none" for e in case.expected)
    else:
        ok = all(c in case.expected for c in calls)
    return ("right" if ok else "wrong"), calls


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--file", type=Path, default=HERE / "acme.txt")
    ap.add_argument("--manifest", type=Path, help="the app's saved manifest (default: the Acme Books sample)")
    ap.add_argument("--model", type=int, default=0, metavar="N")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.manifest:
        use_manifest(args.manifest)
    cases = load(args.file)
    table: dict[str, Counter] = defaultdict(Counter)
    passed_on = []
    t0 = time.perf_counter()
    results = [(c, *instant(c)) for c in cases]
    ms = (time.perf_counter() - t0) * 1000 / len(cases)
    for c, verdict, got in results:
        table[c.lang][verdict] += 1
        if verdict == "passed on":
            passed_on.append(c)
        if args.show and verdict != "right":
            runnable = any(e[0] in ("navigate", "search", "query") for e in c.expected)
            if verdict == "wrong" or runnable:
                print(f"{verdict:9} {c.line:4} {c.text}   {got or ''}")
    print(f"{'':10}{'total':>7}{'instant':>9}{'wrong':>7}{'passed on':>11}")
    for lang, n in [*table.items(), ("all", sum(table.values(), Counter()))]:
        print(f"{lang:10}{sum(n.values()):7}{n['right']:9}{n['wrong']:7}{n['passed on']:11}")
    print(f"{ms:.2f} ms per command")

    if args.model:
        from airhail_server.app import build_llm
        from airhail_server.config import load_env
        load_env()
        planner = Planner(build_llm())
        step = max(1, len(passed_on) / args.model)
        sample = [passed_on[int(i * step)] for i in range(min(args.model, len(passed_on)))]
        tally: Counter = Counter()
        times = []
        for c in sample:
            t = time.perf_counter()
            verdict, calls = with_model(c, planner)
            times.append(time.perf_counter() - t)
            tally[verdict] += 1
            if verdict != "right":
                print(f"model {verdict} {c.line:4} {c.text}   {calls}")
        times.sort()
        print(f"model, {len(sample)} of {len(passed_on)} passed-on commands: {dict(tally)}, "
              f"median {times[len(times) // 2]:.1f} s, slowest {times[-1]:.1f} s")
    return 1 if any(v == "wrong" for _, v, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
