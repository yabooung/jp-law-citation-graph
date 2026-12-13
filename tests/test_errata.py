"""errata/source_errata.json follows the grade rules, and the CSV is generated from it (tools/check_errata.py)."""
import copy
import csv
import importlib.util
import io
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_errata", ROOT / "tools" / "check_errata.py")
check_errata = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_errata)
DOC = check_errata.load()


def test_committed_file_follows_the_rules_and_csv_is_current():
    assert check_errata.problems(DOC) == []
    assert check_errata.main(["--check"]) == 0, "run: python tools/check_errata.py"


def _confirmed():
    return copy.deepcopy(next(e for e in DOC["entries"] if e["grade"] == "confirmed"))


def test_confirmed_needs_two_passes():
    e = _confirmed()
    e["reviews"] = e["reviews"][:1]
    assert any("two reading passes" in p for p in check_errata.problems({**DOC, "entries": [e]}))


def test_confirmed_needs_a_complete_suppl_without_saving_clause():
    for change in ({"suppl_complete": False}, {"result": "suppl_excerpt_only"},
                   {"result": "saving_clause_found"}, {"suppl_amend_law_num": None}):
        e = _confirmed()
        e["saving_check"].update(change)
        assert any("complete 附則" in p for p in check_errata.problems({**DOC, "entries": [e]})), change


def test_excluded_needs_a_reason():
    e = copy.deepcopy(next(x for x in DOC["entries"] if x["grade"] == "excluded"))
    del e["reason"]
    assert any("needs a reason" in p for p in check_errata.problems({**DOC, "entries": [e]}))


def test_csv_has_one_row_per_occurrence():
    rows = list(csv.DictReader(io.StringIO(check_errata.to_csv(DOC))))
    assert len(rows) == sum(len(e["occurrences"]) for e in DOC["entries"])
    assert list(rows[0]) == check_errata.COLUMNS
    assert all(r["citing_url"] == f"https://laws.e-gov.go.jp/law/{r['citing_law_id']}" for r in rows)


def test_summary_counts_entries_and_rows():
    s = check_errata.summary(DOC)
    assert sum(s["entries"].values()) == len(DOC["entries"])
    assert s["rows"]["confirmed"] == sum(len(e["occurrences"]) for e in DOC["entries"] if e["grade"] == "confirmed")
