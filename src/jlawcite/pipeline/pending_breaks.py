"""Soon-to-break citations ("pending breaks").

A citation in the text in force today can stop pointing at anything on a known future date:
an amendment that is already promulgated but not yet in force (未施行) deletes the cited
条 / 項 / 号 (「削除」) or removes it from the law (renumbered away, folded into a range
deletion). This command lists those citations from the graph and the e-Gov XML of every
pending version, before the date comes.

    jlawcite pending-breaks --parsed data/parsed --raw data/raw/law_xml \\
        [--until YYYYMMDD] [--out pending_breaks.csv] [--stats pending_breaks_stats.json] \\
        [--all] [--json]

What is checked (deterministic, no LLM):
  * citations from 本則 (main provisions) to 本則 provisions, as resolved in the graph;
    relative references (前条・同項 …) and citations marked as pointing at the pre-amendment
    text (旧法 / 改正前) are left out;
  * the target law's pending versions in 施行日 order: the first version in which the cited
    node is 「削除」 (`deleted`: the provision itself, a parent 条/項, or a range
    「第X条から第Y条まで　削除」) or no longer exists (`removed`) gives the break date;
  * the citing law's own pending versions: if one taking effect on or before the break date
    no longer has the citation text in the citing provision (the provision was rewritten,
    removed or renumbered), the row is `citing_amended` (most likely fixed by the same
    amendment package) and is left out of the default output; otherwise it is `open`.

Not covered: a cited number that stays but changes meaning (第十条を削り、第十一条を第十条と
する moves new text under an old number), laws repealed outright by a pending act (e-Gov
publishes no pending version for them), 附則 citations, and anything e-Gov does not publish
as a pending version. `context` tags each row the way the source-errata review does:
`quote` (inside a 「…」 reading-replacement), `range` (endpoint of 「から…まで」), `excl`
(inside 「（…を除く。）」); `plain` when at least one occurrence has none of these.

Output columns: see `COLUMNS`. Rows are sorted, files are written with LF line ends, and the
stats file has no timestamps, so the same snapshot gives the same bytes.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from jlawcite.parser import list_law_versions, parse_law_xml, split_current_pending

COLUMNS = [
    "break_date", "enforcement_note", "status", "change",
    "citing_law_id", "citing_law", "citing_provision", "citation",
    "target_law_id", "target_law", "target_provision",
    "amend_law_num", "amend_law_name", "citing_amended_on", "context", "rule",
    "citing_node", "target_node", "citing_url", "target_url",
]
_DELETED = "削除"
_NODE_RE = re.compile(r"^(?P<law>[0-9A-Za-z]+)_a(?P<art>[0-9][0-9-]*)"
                      r"(?:_p(?P<para>\d+)(?:_i(?P<item>\d+(?:-\d+)*))?)?$")


def provision_label(node_id: str) -> str:
    """'…_a6-3_p5_i2-2' → '第6条の3第5項第2号の2' (main-provision node ids only)."""
    m = _NODE_RE.match(node_id)
    if not m:
        return node_id
    head, *branch = m["art"].split("-")
    out = f"第{head}条" + "".join(f"の{b}" for b in branch)
    if m["para"]:
        out += f"第{m['para']}項"
    if m["item"]:
        ihead, *ibranch = m["item"].split("-")
        out += f"第{ihead}号" + "".join(f"の{b}" for b in ibranch)
    return out


def _ancestors(node_id: str) -> list[str]:
    """The node and its 項 / 条 ancestors, innermost first."""
    out, cur = [node_id], node_id
    for sep in ("_i", "_p"):
        if sep in cur.rsplit("_a", 1)[-1]:
            cur = cur[: cur.rindex(sep)]
            out.append(cur)
    return out


def _range_deleted_articles(xml_path: Path) -> set[str]:
    """Article paths covered by 「第X条から第Y条まで　削除」 in the main provision.

    e-Gov writes such a block as one <Article Num="X:Y">; the graph parser skips it, so the
    articles in the range simply have no node. Only whole-number endpoints are expanded."""
    out: set[str] = set()
    root = ET.parse(xml_path).getroot()
    main = root.find(".//MainProvision")
    if main is None:
        return out
    for art in main.iter("Article"):
        num = art.get("Num") or ""
        if ":" not in num:
            continue
        lo, _, hi = num.partition(":")
        if lo.isdigit() and hi.isdigit() and int(lo) <= int(hi):
            out.update(str(i) for i in range(int(lo), int(hi) + 1))
    return out


@dataclass
class VersionState:
    """Main-provision nodes of one law version: text by id, which are 削除."""
    title: str = ""
    text: dict[str, str] = field(default_factory=dict)
    deleted: set[str] = field(default_factory=set)
    range_deleted: set[str] = field(default_factory=set)   # article paths

    def status(self, node_id: str) -> str:
        """'alive', 'deleted' (削除 itself or under a 削除 parent / range) or 'removed'."""
        m = _NODE_RE.match(node_id)
        if m and m["art"] in self.range_deleted:
            return "deleted"
        if any(a in self.deleted for a in _ancestors(node_id)):
            return "deleted"
        return "alive" if node_id in self.text else "removed"


def load_state(xml_path: Path) -> VersionState:
    records, _, stats = parse_law_xml(xml_path)
    st = VersionState()
    if stats.error:
        return st
    paras: dict[str, list[bool]] = defaultdict(list)
    for r in records:
        if r.type == "Law":
            st.title = r.title
        if r.section != "main" or r.type not in ("Article", "Paragraph", "Item"):
            continue
        txt = (r.text or "").strip()
        st.text[r.id] = r.text or ""
        if r.type in ("Paragraph", "Item") and txt == _DELETED:
            st.deleted.add(r.id)
        if r.type == "Paragraph" and r.parent_id:
            paras[r.parent_id].append(txt == _DELETED)
    st.deleted |= {a for a, flags in paras.items() if flags and all(flags)}
    st.range_deleted = _range_deleted_articles(xml_path)
    return st


def _quote_depth(text: str, pos: int) -> int:
    return text[:pos].count("「") - text[:pos].count("」")


def context_tags(text: str, start: int, end: int) -> list[str]:
    """Same tags as the source-errata candidate list: range / excl / quote."""
    tags = []
    before, after = text[:start].rstrip(), text[end:]
    if before.endswith(("から", "乃至")) or re.match(r"(?:第[^、。]{0,12}?)?(?:まで|から|乃至)", after):
        tags.append("range")
    depth, i = 0, start
    while i > 0:
        i -= 1
        if text[i] == "）":
            depth += 1
        elif text[i] == "（":
            if depth == 0:
                d2, close = 0, None
                for j in range(i, len(text)):
                    d2 += text[j] == "（"
                    d2 -= text[j] == "）"
                    if d2 == 0:
                        close = j
                        break
                if close and re.search(r"を除く。?$", text[i:close]):
                    tags.append("excl")
                break
            depth -= 1
    if _quote_depth(text, start) > 0:
        tags.append("quote")
    return tags


def occurrence_context(text: str, raw: str) -> str:
    """'plain' if any occurrence of `raw` has no tag, else the tags seen ('quote', 'excl+range', …)."""
    seen: set[str] = set()
    found = False
    for m in re.finditer(re.escape(raw), text):
        found = True
        tg = context_tags(text, m.start(), m.end())
        if not tg:
            return "plain"
        seen.update(tg)
    return "+".join(sorted(seen)) if found else "not_found"


def _jsonl(path: Path):
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def _law_of(node_id: str) -> str:
    return node_id.split("_", 1)[0]


def _keep_edge(e: dict) -> bool:
    if e.get("rel", "CITES") != "CITES" or "version" in e:
        return False
    src, tgt = e["source"], e["target"]
    if "_asup" in src or "_asup" in tgt or "_a" not in tgt:
        return False
    return not e.get("extracted_from", "").startswith("REFERENTIAL")


def find_breaks(parsed: Path, raw: Path, until: str | None = None,
                csv_path: Path | None = None, log=lambda m: None) -> tuple[list[dict], dict]:
    """All pending breaks (open and citing_amended) and the summary counts."""
    as_of = json.loads((parsed / "jp_parse_stats.json").read_text(encoding="utf-8"))["as_of"]
    pending: dict[str, list[dict]] = defaultdict(list)
    for p in _jsonl(parsed / "jp_pending_versions.jsonl"):
        pending[p["law_id"]].append(p)
    for v in pending.values():
        v.sort(key=lambda p: (p["enforcement_date"], p["mst_id"]))
    n_versions = sum(len(v) for v in pending.values())

    csv_path = csv_path if csv_path and csv_path.exists() else None
    current_xml = {law: split_current_pending(vs, as_of)[0].xml_path
                   for law, vs in list_law_versions(raw, csv_path).items()}

    cache: dict[Path, VersionState] = {}

    def state(path: Path) -> VersionState:
        if path not in cache:
            cache[path] = load_state(path)
        return cache[path]

    # 1. citations into laws that have a pending version
    by_target_law: dict[str, list[dict]] = defaultdict(list)
    n_edges = 0
    for e in _jsonl(parsed / "jp_cites_edges.jsonl"):
        if _keep_edge(e) and _law_of(e["target"]) in pending:
            by_target_law[_law_of(e["target"])].append(e)
            n_edges += 1
    log(f"{n_edges} citations into {len(by_target_law)} laws with pending versions")

    # 2. first pending version of the target law in which the cited node is gone
    broken: dict[str, tuple[dict, str]] = {}
    titles: dict[str, str] = {}
    already = 0
    for law in sorted(by_target_law):
        if law not in current_xml:
            continue
        cur = state(current_xml[law])
        titles[law] = cur.title
        targets = {e["target"] for e in by_target_law[law]}
        live = {t for t in targets if cur.status(t) == "alive"}
        already += len(targets) - len(live)
        for p in pending[law]:
            if not live or (until and p["enforcement_date"] > until):
                break
            st = state(raw / p["xml_relpath"])
            for t in sorted(live):
                s = st.status(t)
                if s != "alive":
                    broken[t] = (p, s)
            live -= set(broken)
        cache.clear()   # target states are no longer needed; keep memory flat
    log(f"{len(broken)} cited nodes break before {until or 'the last pending date'}")

    # 3. does the citing law change the citing provision on or before that date?
    rows: dict[tuple, dict] = {}
    edges_by_citing: dict[str, list[dict]] = defaultdict(list)
    for law_edges in by_target_law.values():
        for e in law_edges:
            if e["target"] in broken:
                edges_by_citing[_law_of(e["source"])].append(e)
    for law in sorted(edges_by_citing):
        if law not in current_xml:
            continue
        cur = state(current_xml[law])
        for e in edges_by_citing[law]:
            p, change = broken[e["target"]]
            date, src, raw_txt = p["enforcement_date"], e["source"], e["raw"]
            src_text = cur.text.get(src, "")
            if not src_text or src_text.strip() == _DELETED:
                continue
            amended_on = ""
            for q in pending.get(law, []):
                qs = state(raw / q["xml_relpath"])
                if qs.status(src) != "alive" or raw_txt not in qs.text.get(src, ""):
                    amended_on = q["enforcement_date"]
                    break
            status = "citing_amended" if amended_on and amended_on <= date else "open"
            tgt_law = _law_of(e["target"])
            key = (date, law, src, e["target"], raw_txt)
            rows[key] = {
                "break_date": date,
                "enforcement_note": p.get("enforcement_note") or "",
                "status": status,
                "change": change,
                "citing_law_id": law,
                "citing_law": cur.title,
                "citing_provision": provision_label(src),
                "citation": raw_txt,
                "target_law_id": tgt_law,
                "target_law": titles.get(tgt_law) or p.get("law_title") or tgt_law,
                "target_provision": provision_label(e["target"]),
                "amend_law_num": p.get("amend_law_num") or "",
                "amend_law_name": p.get("amend_law_name") or "",
                "citing_amended_on": amended_on,
                "context": occurrence_context(src_text, raw_txt),
                "rule": e.get("extracted_from", ""),
                "citing_node": src,
                "target_node": e["target"],
                "citing_url": f"https://laws.e-gov.go.jp/law/{law}",
                "target_url": p.get("url") or f"https://laws.e-gov.go.jp/law/{tgt_law}",
            }
        cache.clear()
    out = [rows[k] for k in sorted(rows)]

    snap = raw / "_snapshot.json"
    snapshot = ""
    if snap.exists():
        s = json.loads(snap.read_text(encoding="utf-8"))
        snapshot = (s.get("zip_csv_timestamp") or s.get("fetched_at") or "")[:10]
    opened = [r for r in out if r["status"] == "open"]
    stats = {
        "egov_snapshot": snapshot,
        "as_of": as_of,
        "until": until or "",
        "pending_versions": n_versions,
        "laws_with_pending_versions": len(pending),
        "citations_into_those_laws": n_edges,
        "cited_nodes_already_gone": already,
        "breaks": len(out),
        "citing_amended": len(out) - len(opened),
        "open": len(opened),
        "open_plain": sum(1 for r in opened if r["context"] == "plain"),
        "open_by_change": dict(sorted(Counter(r["change"] for r in opened).items())),
        "open_by_context": dict(sorted(Counter(r["context"] for r in opened).items())),
        "open_cross_law": sum(1 for r in opened if r["citing_law_id"] != r["target_law_id"]),
        "open_citing_laws": len({r["citing_law_id"] for r in opened}),
        "open_target_laws": len({r["target_law_id"] for r in opened}),
        "open_by_year": dict(sorted(Counter(r["break_date"][:4] for r in opened).items())),
    }
    return out, stats


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def _print_table(rows: list[dict]) -> None:
    for r in rows:
        print(f"{r['break_date']}  {r['citing_law']} {r['citing_provision']} 「{r['citation']}」"
              f" → {r['target_law']} {r['target_provision']} [{r['change']}, {r['context']}]"
              f"  ← {r['amend_law_num']}"
              + (f"  (citing law amended {r['citing_amended_on']})" if r["citing_amended_on"] else ""))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--parsed", type=Path, default=Path("data/parsed"),
                    help="build output (jp_cites_edges / jp_pending_versions / jp_parse_stats)")
    ap.add_argument("--raw", type=Path, default=Path("data/raw/law_xml"),
                    help="the e-Gov XML bundle the build was made from (pending versions are read here)")
    ap.add_argument("--csv", type=Path, default=None, help="all_law_list.csv (default: <raw>/all_law_list.csv)")
    ap.add_argument("--until", default=None, help="only breaks on or before YYYYMMDD")
    ap.add_argument("--all", action="store_true", help="also list rows the citing law amends in time")
    ap.add_argument("--out", type=Path, default=None, help="write the listed rows here as CSV (open only unless --all)")
    ap.add_argument("--stats", type=Path, default=None, help="write summary JSON here")
    ap.add_argument("--json", action="store_true", help="print JSON Lines instead of a table")
    a = ap.parse_args(argv)

    rows, stats = find_breaks(a.parsed, a.raw, a.until, a.csv or a.raw / "all_law_list.csv",
                              log=lambda m: print(f"[pending-breaks] {m}", file=sys.stderr))
    shown = rows if a.all else [r for r in rows if r["status"] == "open"]
    if a.out:
        write_csv(shown, a.out)
    if a.stats:
        a.stats.parent.mkdir(parents=True, exist_ok=True)
        a.stats.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8", newline="\n")
    if not a.out:
        if a.json:
            for r in shown:
                print(json.dumps(r, ensure_ascii=False))
        else:
            _print_table(shown)
    print(f"[pending-breaks] open {stats['open']} (plain {stats['open_plain']}), "
          f"citing law amended in time {stats['citing_amended']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
