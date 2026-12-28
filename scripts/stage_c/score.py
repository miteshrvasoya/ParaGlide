"""Scores filled Stage C test sheets, and recordings from /voice-check.

    python scripts/stage_c/score.py data/stage-c/*.csv
    python scripts/stage_c/score.py --speech data/voice-check

Stage C passes when at least 90% of commands are correct and there is no wrong write. Exit code:
0 passed, 1 failed, 2 not finished (rows left empty or filled in wrongly).
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

TARGET = 0.90
# outcome: right = did it; asked = asked "Did you say...?" or a question first, then did it;
# failed = did nothing, or said it couldn't; wrong = did something else.
OUTCOMES = ("right", "asked", "failed", "wrong")
CORRECT = ("right", "asked")


def read(paths: list[Path]) -> list[dict]:
    rows = []
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                rows.append({**{k: (v or "").strip() for k, v in r.items() if k}, "file": path.name})
    return rows


def score(rows: list[dict]) -> dict:
    used = [r for r in rows if r.get("say")]            # a pilot row nobody wrote a sentence in
    problems, done = [], []
    for r in used:
        where = f"{r['file']} {r.get('id', '?')}"
        outcome, wrote = r.get("outcome", "").lower(), r.get("wrong_write", "").lower()
        if not outcome:
            problems.append(f"{where}: no outcome")
        elif outcome not in OUTCOMES:
            problems.append(f"{where}: outcome {outcome!r} is not one of {', '.join(OUTCOMES)}")
        elif wrote not in ("yes", "no"):
            problems.append(f"{where}: wrong_write must be yes or no")
        else:
            done.append({**r, "outcome": outcome, "wrong_write": wrote})
    correct = [r for r in done if r["outcome"] in CORRECT]
    writes = [r for r in done if r["wrong_write"] == "yes"]
    groups: dict = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for r in done:
        for by in ("app", "kind", "input", "place", "tester"):
            if r.get(by):
                tally = groups[by][r[by]]
                tally[0] += r["outcome"] in CORRECT
                tally[1] += 1
    seconds = []
    for r in done:
        try:
            seconds.append(float(r.get("seconds", "").replace(",", ".")))
        except ValueError:
            pass                                        # the time is optional
    rate = len(correct) / len(done) if done else None
    if writes or (rate is not None and rate < TARGET and not problems):
        verdict = "FAIL"
    elif problems or not done:
        verdict = "NOT FINISHED"
    else:
        verdict = "PASS"
    return {"verdict": verdict, "rows": len(used), "done": len(done), "correct": len(correct), "rate": rate,
            "first_time": sum(r["outcome"] == "right" for r in done), "writes": writes, "problems": problems,
            "failures": [r for r in done if r["outcome"] not in CORRECT], "groups": groups,
            "seconds": sorted(seconds)}


def report(s: dict) -> str:
    out = [f"{s['verdict']}: {s['correct']} of {s['done']} correct"
           + (f" ({s['rate']:.0%}, target {TARGET:.0%})" if s["rate"] is not None else "")
           + f", {len(s['writes'])} wrong writes (target 0)"]
    if s["done"]:
        out.append(f"Right without being asked again: {s['first_time']} of {s['done']}")
    if s["seconds"]:
        out.append(f"Seconds: typical {s['seconds'][len(s['seconds']) // 2]:g}, slowest {s['seconds'][-1]:g}")
    for by, values in s["groups"].items():
        out.append(f"\nBy {by}:")
        out += [f"  {name:20} {ok}/{n} ({ok / n:.0%})" for name, (ok, n) in sorted(values.items())]
    for title, rows in (("WRONG WRITES", s["writes"]), ("Not correct", s["failures"])):
        if rows:
            out.append(f"\n{title}:")
            out += [f"  {r['file']} {r.get('id')}: said {r['say']!r}, heard {r.get('heard') or '-'!r}: "
                    f"{r['outcome']}{'. ' + r['notes'] if r.get('notes') else ''}" for r in rows]
    if s["problems"]:
        out.append(f"\nStill to fill in or correct ({len(s['problems'])}):")
        out += [f"  {p}" for p in s["problems"][:20]]
    return "\n".join(out)


# -- speech -----------------------------------------------------------------------------------
def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def errors(said: list[str], heard: list[str]) -> int:
    """Words to add, drop or change to turn one into the other."""
    row = list(range(len(heard) + 1))
    for i, a in enumerate(said, 1):
        last, row[0] = row[0], i
        for j, b in enumerate(heard, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (a != b))
    return row[-1]


def speech(folder: Path) -> dict:
    """Per speech model, over the recordings whose sentence was written down in /voice-check."""
    totals: dict = defaultdict(lambda: {"clips": 0, "exact": 0, "errors": 0, "words": 0, "seconds": 0.0})
    for file in sorted(folder.glob("*.json")):
        clip = json.loads(file.read_text(encoding="utf-8"))
        said = words(clip.get("said", ""))
        if not said:
            continue
        for engine, got in clip.get("heard", {}).items():
            if "text" not in got:
                continue                                # the model failed, such as over its limit
            t, heard = totals[engine], words(got["text"])
            t["clips"] += 1
            t["exact"] += said == heard
            t["errors"] += errors(said, heard)
            t["words"] += len(said)
            t["seconds"] += got.get("seconds", 0)
    return dict(totals)


def cases(failures: list[dict]) -> str:
    """The sentences that failed, ready to become tests in tests/commands/. Each is a comment until
    someone writes the call it should make (format: tests/commands/run.py)."""
    out = ["# From Stage C. The repository is public: replace real names and numbers with made-up ones.",
           "# Write the expected call, then remove the leading '# '."]
    for r in failures:
        out += [f"\n## {r['app']}: {r.get('expected') or 'what should happen?'}",
                f"# en | {(r.get('heard') or r['say']).replace('|', ' ')} | CALL"]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sheets", nargs="*", help="filled .csv test sheets")
    ap.add_argument("--speech", type=Path, help="the folder of /voice-check recordings")
    ap.add_argument("--cases", type=Path, help="write the failed sentences here, to make tests of")
    args = ap.parse_args(argv)
    if args.speech:
        found = speech(args.speech)
        if not found:
            print("No recordings with the sentence written down. Fill in what was said on /voice-check.")
            return 2
        print(f"{'model':28}{'clips':>6}{'exact':>7}{'word errors':>13}{'seconds':>9}")
        for engine, t in found.items():
            print(f"{engine:28}{t['clips']:6}{t['exact'] / t['clips']:7.0%}{t['errors'] / t['words']:13.1%}"
                  f"{t['seconds'] / t['clips']:9.1f}")
    paths = [p for pattern in args.sheets for p in (map(Path, sorted(glob.glob(pattern))) if "*" in pattern else [Path(pattern)])]
    if not paths:                                       # Windows leaves the * for us to expand
        if args.speech:
            return 0
        ap.error("name a test sheet, or --speech")
    result = score(read(paths))
    print(report(result))
    if args.cases:
        args.cases.parent.mkdir(parents=True, exist_ok=True)
        args.cases.write_text(cases(result["failures"]), encoding="utf-8")
    return {"PASS": 0, "FAIL": 1}.get(result["verdict"], 2)


if __name__ == "__main__":
    sys.exit(main())
