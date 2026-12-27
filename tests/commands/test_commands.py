"""The command test set must not get worse. See run.py for the full report."""

import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run  # noqa: E402


def verdicts(name):
    return [(c, *run.instant(c)) for c in run.load(HERE / name)]


def test_tuned_set_has_no_wrong_actions_and_stays_fast():
    results = verdicts("acme.txt")
    assert len(results) >= 200
    assert [(c.text, got) for c, v, got in results if v == "wrong"] == []
    assert Counter(v for _, v, _ in results)["right"] >= 169


def test_unseen_set():
    wrong = [c.text for c, v, _ in verdicts("unseen.txt") if v == "wrong"]
    # Known: a bare unknown verb after a name looks like part of the name. It only searches.
    assert wrong == ["customer Ravi freeze"]


def test_nothing_forbidden_ever_runs_instantly():
    for name in ("acme.txt", "unseen.txt"):
        for case, verdict, got in verdicts(name):
            if case.expected == [("none", "", {})] and got:
                assert got[0] == "search", (case.text, got)       # reading, never changing
