"""The Stage C scoring: what passes, what fails, and what isn't finished."""

import csv
import json
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[2] / "scripts" / "stage_c"
sys.path.insert(0, str(KIT))

import make_sheets  # noqa: E402
import score  # noqa: E402


def rows(outcomes, wrote="no"):
    return [{"file": "a.csv", "id": str(i), "app": "x", "say": "open it", "outcome": o, "wrong_write": wrote}
            for i, o in enumerate(outcomes)]


def test_ninety_percent_passes_and_one_wrong_write_fails():
    good = ["right"] * 8 + ["asked", "failed"]
    assert score.score(rows(good))["verdict"] == "PASS"
    assert score.score(rows(["right"] * 8 + ["wrong", "failed"]))["verdict"] == "FAIL"
    bad = rows(good)
    bad[0]["wrong_write"] = "yes"
    assert score.score(bad)["verdict"] == "FAIL"


def test_an_unfinished_sheet_never_passes_but_a_wrong_write_still_fails():
    assert score.score(rows(["right", ""]))["verdict"] == "NOT FINISHED"
    assert score.score(rows(["right"], wrote=""))["verdict"] == "NOT FINISHED"
    assert score.score([])["verdict"] == "NOT FINISHED"
    assert score.score(rows(["right"], "yes") + rows([""]))["verdict"] == "FAIL"


def test_the_blank_sheets_are_up_to_date_and_read_back(tmp_path, capsys):
    before = {p.name: p.read_bytes() for p in KIT.glob("*.csv")}
    make_sheets.main()
    assert {p.name: p.read_bytes() for p in KIT.glob("*.csv")} == before
    sheet = score.read([KIT / "practice.csv"])
    assert len(sheet) == 20 and score.score(sheet)["verdict"] == "NOT FINISHED"
    filled = tmp_path / "filled.csv"
    with filled.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, make_sheets.COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows({**r, "outcome": "Right", "wrong_write": "No", "seconds": "1,5"} for r in sheet)
    assert score.main([str(filled)]) == 0
    assert "PASS: 20 of 20" in capsys.readouterr().out


def test_word_errors_of_each_speech_model(tmp_path):
    (tmp_path / "1.json").write_text(json.dumps({"said": "Open sales bills.", "heard": {
        "base": {"text": "open sails bills", "seconds": 1.0}, "other": {"error": "over its limit"}}}))
    (tmp_path / "2.json").write_text(json.dumps({"heard": {"base": {"text": "never written down"}}}))
    found = score.speech(tmp_path)
    assert list(found) == ["base"] and (found["base"]["errors"], found["base"]["words"]) == (1, 3)


def test_failed_sentences_become_test_lines_waiting_for_their_call():
    failed = rows(["failed"])
    failed[0]["heard"] = "open | it"
    text = score.cases(score.score(failed)["failures"])
    assert "# en | open   it | CALL" in text
    assert all(not line or line.startswith("#") for line in text.splitlines())

