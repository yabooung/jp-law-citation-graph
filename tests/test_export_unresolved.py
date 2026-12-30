"""tools/export_unresolved.py: the list of citations without an edge, built from a small corpus end to end."""
import gzip
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from jlawcite.pipeline import ingest_full

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("export_unresolved", ROOT / "tools" / "export_unresolved.py")
export_unresolved = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export_unresolved)

ACT, ORDER = "999AC0000000101", "999CO0000000102"


def _law(num: str, title: str, *articles: str) -> str:
    body = "".join(f'<Article Num="{i}"><ArticleTitle>第{"一二三四五"[i - 1]}条</ArticleTitle><Paragraph Num="1"><ParagraphSentence>'
                   f"<Sentence>{t}</Sentence></ParagraphSentence></Paragraph></Article>" for i, t in enumerate(articles, 1))
    return (f'<?xml version="1.0" encoding="UTF-8"?><Law><LawNum>{num}</LawNum><LawBody><LawTitle>{title}</LawTitle>'
            f"<MainProvision>{body}</MainProvision></LawBody></Law>")


LAWS = {
    ACT: _law("令和二年法律第百一号", "基本法", "この法律は、試験を目的とする。", "第九条の届出をする。"),
    ORDER: _law("令和二年政令第百二号", "基本法施行令",
                "基本法（令和二年法律第百一号。以下「法」という。）第一条の目的に従う。",
                "法第七条の登録は、毎年する。",
                "廃止事業法第三条第一項の許可及び同条第二項の届出は、様式による。",
                "別表第三に掲げる事項とする。"),
}


@pytest.fixture(scope="module")
def released(tmp_path_factory):
    raw, parsed, out = (tmp_path_factory.mktemp(n) for n in ("raw", "parsed", "out"))
    for law_id, xml in LAWS.items():
        d = raw / f"{law_id}_20200401_000000000000000"
        d.mkdir()
        (d / f"{d.name}.xml").write_text(xml, encoding="utf-8")
    argv = sys.argv
    sys.argv = ["ingest_full", "--input", str(raw), "--output", str(parsed), "--as-of", "20261211",
                "--aliases", str(raw / "none.json"), "--dump-unresolved"]
    try:
        ingest_full.main()
    finally:
        sys.argv = argv
    assert export_unresolved.main(["--parsed", str(parsed), "--out", str(out)]) == 0
    with gzip.open(out / "unresolved_citations.jsonl.gz", "rt", encoding="utf-8") as f:
        rows = [json.loads(x) for x in f]
    return parsed, out, rows


def _row(rows, raw):
    return next(r for r in rows if r["raw"] == raw)


def test_every_row_has_the_same_fields_and_types(released):
    rows = released[2]
    assert rows and len({tuple((k, type(v)) for k, v in r.items()) for r in rows}) == 1     # the dataset viewer needs it


def test_a_linked_citation_is_not_listed(released):
    parsed, _, rows = released
    linked = {json.loads(x)["raw"] for x in (parsed / "jp_cites_edges.jsonl").open(encoding="utf-8")}
    assert linked and not linked & {r["raw"] for r in rows}


def test_reasons(released):
    rows = released[2]
    own = _row(rows, "第九条")
    assert (own["kind"], own["reason"], own["tgt_law_id"]) == ("internal", "provision_not_found", ACT)
    other = _row(rows, "法第七条")
    assert (other["kind"], other["reason"], other["tgt_law"]) == ("external", "provision_not_found", "基本法")
    gone = _row(rows, "廃止事業法第三条第一項")
    assert (gone["kind"], gone["reason"], gone["law_name"], gone["tgt_law_id"]) == ("external", "law_not_found", "廃止事業法", "")
    after = _row(rows, "同条第二項")
    assert (after["kind"], after["reason"]) == ("referential", "follows_unresolved")
    assert (_row(rows, "別表第三")["kind"], _row(rows, "別表第三")["reason"]) == ("annex", "provision_not_found")


def test_words_around_the_citation(released):
    r = _row(released[2], "同条第二項")
    assert r["before"] == "廃止事業法第三条第一項の許可及び" and r["after"] == "の届出は、様式による。"
    assert (r["src_node"], r["start"], r["end"]) == (f"{ORDER}_a3_p1", 16, 21)


@pytest.mark.parametrize("found, expected", [
    ({"kind": "internal", "amend_suppl": "unknown"}, "law_undecided"),
    ({"kind": "internal", "amend_suppl": "host"}, "provision_not_found"),
    ({"kind": "annex", "why": "law"}, "law_not_found"),
    ({"kind": "bare_locator", "antecedent": "missing_target"}, "provision_not_found"),
    ({"kind": "bare_locator", "antecedent": "pre_amendment"}, "follows_outside"),
    ({"kind": "bare_locator", "antecedent": "table_row"}, "antecedent_not_found"),
    ({"kind": "referential", "antecedent": "unresolved_relative"}, "follows_unresolved"),
    ({"kind": "referential", "antecedent": "unresolved_law", "raw": "同条第二項"}, "follows_unresolved"),
    ({"kind": "referential", "antecedent": "unresolved_law", "raw": "旧法"}, "law_not_found"),
    ({"kind": "referential"}, "antecedent_not_found"),
])
def test_reason_of_what_the_builder_writes(found, expected):
    assert export_unresolved.reason(found) == expected and expected in export_unresolved.REASONS


def test_stats_count_the_rows(released):
    _, out, rows = released
    st = json.loads((out / "unresolved_stats.json").read_text(encoding="utf-8"))
    assert st["total"] == len(rows) == sum(st["by_kind"].values()) == sum(st["by_reason"].values())
    assert tuple(st["by_kind"]) == export_unresolved.KINDS and tuple(st["by_reason"]) == export_unresolved.REASONS  # 0 too: the docs name them all


def test_same_input_gives_the_same_bytes(released, tmp_path):
    parsed, out, _ = released
    export_unresolved.main(["--parsed", str(parsed), "--out", str(tmp_path)])
    for f in ("unresolved_citations.jsonl.gz", "unresolved_stats.json"):
        assert (tmp_path / f).read_bytes() == (out / f).read_bytes()


def test_a_span_that_does_not_match_the_text_is_an_error(released, tmp_path):
    parsed = released[0]
    for f in ("jp_nodes.jsonl", "jp_unresolved_cites.jsonl"):
        (tmp_path / f).write_bytes((parsed / f).read_bytes())
    p = tmp_path / "jp_unresolved_cites.jsonl"
    first, *rest = p.read_text(encoding="utf-8").splitlines()
    p.write_text("\n".join([json.dumps({**json.loads(first), "span": [0, 1]}), *rest]), encoding="utf-8")
    with pytest.raises(ValueError):
        list(export_unresolved.rows(tmp_path))
