"""Write the citations the graph leaves without an edge, one per line, as a release data file.

    jlawcite build … --output work/parsed --dump-unresolved
    python tools/export_unresolved.py --parsed work/parsed --out work/release/data

Reads jp_unresolved_cites.jsonl (from --dump-unresolved) and jp_nodes.jsonl. Writes into --out:

    unresolved_citations.jsonl.gz   one line per citation; the fields are described in DATA_CARD.md
    unresolved_stats.json           counts by kind and reason

A citation known to point outside the graph (旧法第N条, an amending act without a node) is not an unresolved
citation: release_stats.json counts those under `resolution_excluded`.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from jlawcite.pipeline.export_release import _gz_text, _jsonl

BEFORE, AFTER = 40, 30          # characters of the text kept on each side of the citation


KINDS = ("external", "internal", "referential", "bare_locator", "annex")
REASONS = ("law_not_found", "provision_not_found", "law_undecided", "follows_unresolved", "follows_outside",
           "antecedent_not_found")


def reason(u: dict) -> str:
    """Why the citation has no edge (one of REASONS)."""
    kind, antecedent = u["kind"], u.get("antecedent")
    if kind == "external_law" or u.get("why") == "law":
        return "law_not_found"
    if kind == "internal":
        # a bare 第N条 in an amending act's 附則: that of the act or of the law it is printed in
        return "law_undecided" if u.get("amend_suppl") == "unknown" else "provision_not_found"
    if kind in ("external_target", "annex"):
        return "provision_not_found"
    if kind == "referential" and antecedent == "unresolved_law" and u["raw"][0] in "旧新":
        return "law_not_found"          # 「旧法」, 「新規則」: the word alone, for a law that was not found
    return {"missing_target": "provision_not_found",
            "unresolved_law": "follows_unresolved", "unresolved_relative": "follows_unresolved",
            "pre_amendment": "follows_outside", "amending_law": "follows_outside"}.get(antecedent, "antecedent_not_found")


def rows(parsed: Path):
    found = list(_jsonl(parsed / "jp_unresolved_cites.jsonl"))
    sources = {u["source"] for u in found}
    titles, nodes = {}, {}
    for n in _jsonl(parsed / "jp_nodes.jsonl"):
        if n["type"] == "Law":
            titles[n["id"]] = n["title"]
        if n["id"] in sources:
            nodes[n["id"]] = n
    for u in found:
        n = nodes[u["source"]]
        text, (start, end) = n["text"], u["span"]
        if text[start:end] != u["raw"]:
            raise ValueError(f"{u['source']}: {u['raw']!r} is not at {start}–{end}")
        name = u.get("law_name") or ""
        target = u.get("target_law") or (n["law_id"] if u["kind"] == "internal" and reason(u) != "law_undecided" else "")
        yield {
            "src_law_id": n["law_id"], "src_law": titles[n["law_id"]],
            "src_article": n["id"].split("_at-", 1)[1] if n["type"] == "Attachment" else n.get("article_path") or "",
            "src_section": n.get("section") or "main",
            "src_node": n["id"], "start": start, "end": end,
            "before": text[max(0, start - BEFORE):start], "raw": u["raw"], "after": text[end:end + AFTER],
            "kind": u["kind"].removesuffix("_law").removesuffix("_target"),
            "reason": reason(u),
            "law_name": "" if name.startswith("(") else name,
            "tgt_law_id": target, "tgt_law": titles.get(target, ""),
            "in_amending_suppl": n.get("section") == "suppl" and bool(n.get("suppl_amend_law_num")),
        }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--parsed", type=Path, required=True, help="output of `jlawcite build … --dump-unresolved`")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    by, laws = Counter(), set()
    with _gz_text(a.out / "unresolved_citations.jsonl.gz") as f:
        for r in rows(a.parsed):
            by[r["kind"], r["reason"], r["in_amending_suppl"]] += 1
            laws.add(r["src_law_id"])
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    count = lambda i, names: {x: sum(c for k, c in by.items() if k[i] == x) for x in names}  # noqa: E731
    stats = {"total": sum(by.values()), "laws": len(laws), "by_kind": count(0, KINDS), "by_reason": count(1, REASONS),
             "in_amending_suppl": sum(c for k, c in by.items() if k[2])}
    (a.out / "unresolved_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8",
                                                 newline="\n")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
