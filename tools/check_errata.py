"""Source errata (errata/source_errata.json): write the CSV, check the file's rules, re-verify against e-Gov.

    python tools/check_errata.py                       # rewrite errata/source_errata.csv from the JSON
    python tools/check_errata.py --check               # the JSON follows the grade rules and the CSV is up to date
    python tools/check_errata.py --verify --raw data/raw/law_xml [--as-of YYYYMMDD]

--verify reads the e-Gov bundle (`jlawcite fetch`) and, for every entry that is not excluded, checks
that each citing provision still contains the citation and that the cited provision still reads 削除
(or is gone). For entries that name the deleting act, it prints that act's 附則 block as the cited
law's XML carries it: whether e-Gov marks it as an excerpt (抄) and which saving phrases it contains.
That output is an aid for the reader doing the saving check, not a verdict.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "errata"
GRADES = ("confirmed", "probable", "candidate", "excluded")
KINDS = ("stale_reference", "missing_pre_amendment_marker", "staggered_commencement", "resolver_error", "not_an_error")
SAVING = ("no_saving_clause", "saving_clause_found", "suppl_excerpt_only", "deleting_act_unknown", "not_applicable")
COLUMNS = ["id", "grade", "kind", "scope", "low_value", "citing_law_id", "citing_law", "citing_provision",
           "citation", "target_law_id", "target_law", "target_provision", "target_text", "deleted_date",
           "deleted_by", "saving_check", "passes", "summary", "reason", "citing_node", "target_node",
           "citing_url", "target_url"]
SAVING_WORDS = ("なお従前の例による", "なおその効力を有する", "なお効力を有する", "改正前の")
URL = "https://laws.e-gov.go.jp/law/{}"


def load(root: Path = ROOT) -> dict:
    return json.loads((root / "errata" / "source_errata.json").read_text(encoding="utf-8"))


def rows(doc: dict) -> list[dict]:
    out = []
    for e in doc["entries"]:
        for o in e["occurrences"]:
            out.append({
                "id": e["id"], "grade": e["grade"], "kind": e["kind"], "scope": e["scope"],
                "low_value": str(e["low_value"]).lower(),
                "citing_law_id": o["citing_law_id"], "citing_law": o["citing_law"],
                "citing_provision": o["citing_provision"], "citation": o["citation"],
                "target_law_id": o["target_law_id"], "target_law": o["target_law"],
                "target_provision": o["target_provision"], "target_text": e["target_text"],
                "deleted_date": e["deleted"]["date"] or "", "deleted_by": e["deleted"]["by"] or "",
                "saving_check": e["saving_check"]["result"], "passes": str(len(e["reviews"])),
                "summary": e["summary"], "reason": e.get("reason", ""),
                "citing_node": o["citing_node"] or "", "target_node": o["target_node"] or "",
                "citing_url": URL.format(o["citing_law_id"]),
                "target_url": URL.format(o["target_law_id"]) if o["target_law_id"] else "",
            })
    return out


def to_csv(doc: dict) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows(doc))
    return buf.getvalue()


def summary(doc: dict) -> dict:
    """Counts by grade: findings (entries) and citation rows (occurrences)."""
    entries = Counter(e["grade"] for e in doc["entries"])
    places = Counter()
    for e in doc["entries"]:
        places[e["grade"]] += len(e["occurrences"])
    return {"entries": {g: entries.get(g, 0) for g in GRADES}, "rows": {g: places.get(g, 0) for g in GRADES},
            "unreviewed_candidates": sum(v for k, v in doc["unreviewed_candidates"].items() if k != "note")}


def problems(doc: dict) -> list[str]:
    """The grade rules. A finding is 'confirmed' only after two readings and a saving check that read the
    deleting act's complete 附則 and found nothing keeping the provision in force."""
    bad = []
    ids = [e["id"] for e in doc["entries"]]
    if len(ids) != len(set(ids)):
        bad.append("duplicate ids")
    for e in doc["entries"]:
        i, g, s = e["id"], e["grade"], e["saving_check"]
        if g not in GRADES or e["kind"] not in KINDS or s["result"] not in SAVING:
            bad.append(f"{i}: unknown grade, kind or saving_check result")
        if not e["occurrences"]:
            bad.append(f"{i}: no occurrences")
        if not e["reviews"]:
            bad.append(f"{i}: no review recorded")
        if g == "confirmed":
            if len({r["pass"] for r in e["reviews"]}) < 2:
                bad.append(f"{i}: confirmed needs two reading passes")
            if s["result"] != "no_saving_clause" or s.get("suppl_complete") is not True or not s.get("suppl_amend_law_num"):
                bad.append(f"{i}: confirmed needs the deleting act's complete 附則 read with no saving clause")
            if not (e["deleted"]["date"] and e["deleted"]["by"]):
                bad.append(f"{i}: confirmed needs the deletion date and act")
            if any(not (o["citing_node"] and o["target_node"]) for o in e["occurrences"]):
                bad.append(f"{i}: confirmed needs node ids for every occurrence")
            if e["kind"] != "stale_reference":
                bad.append(f"{i}: only stale references can be confirmed")
        if g == "excluded" and not e.get("reason"):
            bad.append(f"{i}: excluded needs a reason")
        if g != "excluded" and e.get("reason"):
            bad.append(f"{i}: reason is for excluded entries")
    return bad


def _num(text: str) -> str:
    return re.sub(r"\s+", "", text)


def verify(doc: dict, raw: Path, as_of: str | None) -> int:
    from jlawcite.parser import list_law_versions, split_current_pending
    from jlawcite.pipeline.pending_breaks import load_state
    import xml.etree.ElementTree as ET
    from datetime import date

    as_of = as_of or date.today().strftime("%Y%m%d")
    csv_path = raw / "all_law_list.csv"
    versions = list_law_versions(raw, csv_path if csv_path.exists() else None)
    cache = {}

    def current(law: str):
        if law not in versions:
            return None
        return split_current_pending(versions[law], as_of)[0].xml_path

    def state(law: str):
        if law not in cache:
            p = current(law)
            cache[law] = load_state(p) if p else None
        return cache[law]

    failed = 0
    for e in doc["entries"]:
        if e["grade"] == "excluded":
            continue
        for o in e["occurrences"]:
            if not (o["citing_node"] and o["target_node"]):
                print(f"{e['id']}  {o['citing_law']} {o['citing_provision']}: no node ids, read by hand")
                continue
            src, tgt = state(o["citing_law_id"]), state(o["target_law_id"])
            msgs = []
            if src is None or o["citing_node"] not in src.text:
                msgs.append("citing provision not found")
            elif _num(o["citation"]) not in _num(src.text[o["citing_node"]]):
                msgs.append("citation no longer in the text")
            if tgt is None:
                msgs.append("cited law not in the bundle")
            elif tgt.status(o["target_node"]) == "alive":
                msgs.append("cited provision is in force again")
            ok = not msgs
            failed += not ok
            print(f"{e['id']}  {'ok  ' if ok else 'FAIL'}  {o['citing_law']} {o['citing_provision']} → "
                  f"{o['target_law']} {o['target_provision']}" + ("" if ok else "  (" + "; ".join(msgs) + ")"))
        act = e["saving_check"].get("suppl_amend_law_num")
        if act:
            law = e["occurrences"][0]["target_law_id"]
            root = ET.parse(current(law)).getroot()
            blocks = [b for b in root.iter("SupplProvision") if b.get("AmendLawNum") == act]
            for b in blocks:
                text = _num("".join(b.itertext()))
                hits = [w for w in SAVING_WORDS if w in text]
                print(f"{e['id']}  附則 of {act}: {'excerpt (抄)' if b.get('Extract') == 'true' else 'complete'}, "
                      f"{len(text)} chars, saving phrases: {', '.join(hits) or 'none'}")
            if not blocks:
                print(f"{e['id']}  附則 of {act}: not found in {law}")
    print(f"{failed} occurrence(s) no longer match", file=sys.stderr)
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="only check the rules and that the CSV is up to date")
    ap.add_argument("--verify", action="store_true", help="re-check the entries against an e-Gov bundle")
    ap.add_argument("--raw", type=Path, help="e-Gov bundle (jlawcite fetch), for --verify")
    ap.add_argument("--as-of", help="version date for --verify (default today)")
    ap.add_argument("--root", type=Path, default=ROOT)
    a = ap.parse_args(argv)
    doc = load(a.root)
    bad = problems(doc)
    for b in bad:
        print(b, file=sys.stderr)
    if a.verify:
        if not a.raw:
            ap.error("--verify needs --raw")
        return verify(doc, a.raw, a.as_of) or (1 if bad else 0)
    path = a.root / "errata" / "source_errata.csv"
    new = to_csv(doc)
    old = path.read_bytes().decode("utf-8") if path.exists() else ""
    if a.check:
        if new != old:
            print("out of date: errata/source_errata.csv (run: python tools/check_errata.py)", file=sys.stderr)
        return 1 if bad or new != old else 0
    if new != old:
        path.write_bytes(new.encode("utf-8"))
    print(json.dumps(summary(doc), ensure_ascii=False))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
