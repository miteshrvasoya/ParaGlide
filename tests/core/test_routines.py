"""My commands: what may be saved, and what words ask for one."""

import pytest

from airhail_core import routines


def one(phrase, *steps):
    phrase, steps = routines.check(phrase, list(steps))
    return {"phrase": phrase, "steps": steps}


def test_variables_take_what_was_said_in_their_place():
    r = one("chase up {customer}", "show unpaid invoices for {customer}", "open customers")
    found = routines.match("Chase up ABC Traders.", [r])
    assert found[1] == ["show unpaid invoices for ABC Traders", "open customers"]
    assert routines.match("please chase up ABC", [r]) is None
    assert routines.match("chase up", [r]) is None


def test_the_one_with_more_fixed_words_wins():
    wide, narrow = one("check {thing}", "show {thing}"), one("check the till", "show cash")
    assert routines.match("check the till", [wide, narrow])[0] is narrow
    assert routines.match("check stock", [wide, narrow])[1] == ["show stock"]


@pytest.mark.parametrize("phrase, steps", [
    ("yes", ["show x"]),
    ("{a} {b}", ["{a} {b}"]),
    ("do {a} {b}", ["{a} {b}"]),
    ("do {a}{b}", ["x"]),
    ("do it for {Name}", ["{Name}"]),
    ("morning check", []),
    ("morning check", ["show {who}"]),
    ("morning check {who}", ["show it"]),
    ("morning check", ["a"] * 9),
])
def test_what_cannot_be_saved(phrase, steps):
    with pytest.raises(ValueError):
        routines.check(phrase, steps)
