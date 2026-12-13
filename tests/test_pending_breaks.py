"""Pending breaks: current citations whose target a promulgated, not-yet-in-force amendment
deletes or removes. Built end to end on a three-law mini corpus (ingest, then the check)."""
import csv
import json
import sys

import pytest

from jlawcite.pipeline import ingest_full, pending_breaks
from jlawcite.pipeline.pending_breaks import VersionState, occurrence_context, provision_label

BASE_ID = "999AC0000000101"    # 基本法: amended twice before it changes again
USER_ID = "999CO0000000102"    # 基本法施行令: cites 基本法, never amended → open breaks
FIXED_ID = "999AC0000000103"   # 関係法: its own pending version rewrites the citation in time


def _law(num: str, title: str, articles: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Law><LawNum>{num}</LawNum><LawBody><LawTitle>{title}</LawTitle>
<MainProvision>{articles}</MainProvision>
<SupplProvision><Paragraph Num="1"><ParagraphSentence><Sentence>この法律は、公布の日から施行する。</Sentence></ParagraphSentence></Paragraph></SupplProvision>
</LawBody></Law>"""


def _art(num: str, *paras: str) -> str:
    kanji = {"1": "一", "2": "二", "3": "三", "4": "四", "5": "五", "6": "六"}
    ps = "".join(f'<Paragraph Num="{i}"><ParagraphSentence><Sentence>{t}</Sentence></ParagraphSentence></Paragraph>'
                 for i, t in enumerate(paras, 1))
    return f'<Article Num="{num}"><ArticleTitle>第{kanji.get(num, num)}条</ArticleTitle>{ps}</Article>'


BASE_NOW = _law("令和二年法律第百一号", "基本法", "".join([
    _art("1", "この法律は、試験を目的とする。"),
    _art("2", "届出をしなければならない。", "前項の届出は、書面でする。"),
    _art("3", "登録を受けなければならない。"),
    _art("4", "報告をしなければならない。"),
    _art("5", "検査をする。"),
]))
# 2027-04-01: 第二条 becomes 「削除」 and 第三条 is removed outright (renumbered away).
BASE_2027 = _law("令和二年法律第百一号", "基本法", "".join([
    _art("1", "この法律は、試験を目的とする。"),
    _art("2", "削除"),
    _art("4", "報告をしなければならない。"),
    _art("5", "検査をする。"),
]))
# 2028-04-01: 第四条 and 第五条 become a range deletion.
BASE_2028 = _law("令和二年法律第百一号", "基本法", "".join([
    _art("1", "この法律は、試験を目的とする。"),
    _art("2", "削除"),
    '<Article Num="4:5"><ArticleTitle>第四条及び第五条</ArticleTitle>'
    '<Paragraph Num="1"><ParagraphSentence><Sentence>削除</Sentence></ParagraphSentence></Paragraph></Article>',
]))
USER_NOW = _law("令和二年政令第百二号", "基本法施行令", "".join([
    _art("1", "基本法（令和二年法律第百一号。以下「法」という。）第二条第一項の届出は、様式による。"),
    _art("2", "法第三条の登録は、毎年する。"),
    _art("3", "法第一条の目的に従う。"),
    _art("4", "法第五条の検査は、年一回とする。"),
    _art("5", "法第四条の報告は、電子情報処理組織を使用する方法による。"),
]))
FIXED_NOW = _law("令和二年法律第百三号", "関係法", "".join([
    _art("1", "基本法第二条第一項の届出をした者は、登録を要しない。"),
]))
FIXED_2027 = _law("令和二年法律第百三号", "関係法", "".join([
    _art("1", "基本法第一条の目的に従う者は、登録を要しない。"),
]))

VERSIONS = [
    (BASE_ID, "20200401_000000000000000", BASE_NOW, "基本法", ""),
    (BASE_ID, "20270401_509AC0000000001", BASE_2027, "基本法", "基本法の一部を改正する法律"),
    (BASE_ID, "20280401_510AC0000000002", BASE_2028, "基本法", "基本法の一部を改正する法律"),
    (USER_ID, "20200401_000000000000000", USER_NOW, "基本法施行令", ""),
    (FIXED_ID, "20200401_000000000000000", FIXED_NOW, "関係法", ""),
    (FIXED_ID, "20270401_509AC0000000001", FIXED_2027, "関係法", "基本法の一部を改正する法律"),
]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    raw = tmp_path_factory.mktemp("raw")
    rows = []
    for law_id, mst, xml, title, amend in VERSIONS:
        d = raw / f"{law_id}_{mst}"
        d.mkdir()
        (d / f"{d.name}.xml").write_text(xml, encoding="utf-8")
        rows.append(f"法律,x,{title},,,,{amend},{'令和九年法律第一号' if amend else ''},,,,"
                    f"{law_id},https://laws.e-gov.go.jp/law/{law_id}/{mst},\n")
    csv_fp = raw / "all_law_list.csv"
    csv_fp.write_text("法令種別,法令番号,法令名,法令名読み,旧法令名,公布日,改正法令名,改正法令番号,"
                      "改正法令公布日,施行日,施行日備考,法令ID,本文URL,未施行\n" + "".join(rows),
                      encoding="utf-8-sig")
    parsed = tmp_path_factory.mktemp("parsed")
    argv = sys.argv
    sys.argv = ["ingest_full", "--input", str(raw), "--csv", str(csv_fp), "--output", str(parsed),
                "--as-of", "20261211", "--aliases", str(raw / "none.json")]
    try:
        ingest_full.main()
    finally:
        sys.argv = argv
    return raw, parsed


@pytest.fixture(scope="module")
def result(built):
    raw, parsed = built
    rows, stats = pending_breaks.find_breaks(parsed, raw, csv_path=raw / "all_law_list.csv")
    return {(r["citing_node"], r["target_node"]): r for r in rows}, stats


def test_deleted_provision_breaks_on_its_date(result):
    rows, _ = result
    r = rows[(f"{USER_ID}_a1_p1", f"{BASE_ID}_a2_p1")]
    assert (r["break_date"], r["change"], r["status"]) == ("20270401", "deleted", "open")
    assert r["target_provision"] == "第2条第1項" and r["citing_provision"] == "第1条第1項"
    assert r["amend_law_name"] == "基本法の一部を改正する法律"
    assert r["context"] == "plain"


def test_removed_article_breaks(result):
    rows, _ = result
    r = rows[(f"{USER_ID}_a2_p1", f"{BASE_ID}_a3")]
    assert (r["break_date"], r["change"], r["status"]) == ("20270401", "removed", "open")


def test_range_deletion_counts_as_deleted_and_uses_the_later_date(result):
    rows, _ = result
    assert rows[(f"{USER_ID}_a4_p1", f"{BASE_ID}_a5")]["change"] == "deleted"
    r = rows[(f"{USER_ID}_a5_p1", f"{BASE_ID}_a4")]
    assert (r["break_date"], r["change"]) == ("20280401", "deleted")


def test_surviving_target_is_not_listed(result):
    rows, _ = result
    assert not any(t == f"{BASE_ID}_a1" for _, t in rows)


def test_citing_law_amended_in_time_is_marked_and_left_out_by_default(result, built, tmp_path):
    rows, stats = result
    r = rows[(f"{FIXED_ID}_a1_p1", f"{BASE_ID}_a2_p1")]
    assert (r["status"], r["citing_amended_on"]) == ("citing_amended", "20270401")
    assert stats["open"] == 4 and stats["citing_amended"] == 1
    raw, parsed = built
    out = tmp_path / "pb.csv"
    pending_breaks.main(["--parsed", str(parsed), "--raw", str(raw), "--out", str(out),
                         "--stats", str(tmp_path / "st.json")])
    got = list(csv.DictReader(out.open(encoding="utf-8")))
    assert len(got) == 4 and {g["status"] for g in got} == {"open"}
    assert list(got[0]) == pending_breaks.COLUMNS
    assert b"\r\n" not in out.read_bytes()
    assert json.loads((tmp_path / "st.json").read_text(encoding="utf-8"))["open"] == 4


def test_until_cuts_later_breaks(built):
    raw, parsed = built
    rows, stats = pending_breaks.find_breaks(parsed, raw, until="20271231",
                                             csv_path=raw / "all_law_list.csv")
    assert {r["break_date"] for r in rows} == {"20270401"}
    assert stats["until"] == "20271231"


def test_output_is_deterministic(built, tmp_path):
    raw, parsed = built
    for name in ("a", "b"):
        pending_breaks.main(["--parsed", str(parsed), "--raw", str(raw), "--all",
                             "--out", str(tmp_path / f"{name}.csv"), "--stats", str(tmp_path / f"{name}.json")])
    assert (tmp_path / "a.csv").read_bytes() == (tmp_path / "b.csv").read_bytes()
    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()


def test_provision_label():
    assert provision_label("999AC0000000101_a6-3_p5_i2-2") == "第6条の3第5項第2号の2"
    assert provision_label("999AC0000000101_a10") == "第10条"


def test_status_follows_deleted_parents():
    st = VersionState(text={"L_a2": "", "L_a2_p1": "削除", "L_a2_p1_i1": "x"}, deleted={"L_a2_p1"})
    assert st.status("L_a2_p1_i1") == "deleted"
    assert st.status("L_a9") == "removed"


def test_context_tags():
    assert occurrence_context("第三条から第五条までの規定", "第五条") == "range"
    assert occurrence_context("（第五条を除く。）", "第五条") == "excl"
    assert occurrence_context("「第五条」とあるのは", "第五条") == "quote"
    assert occurrence_context("第五条の規定、「第五条」", "第五条") == "plain"


def test_cli_dispatches_pending_breaks():
    from jlawcite import cli
    assert cli._MODULES["pending-breaks"] == "pending_breaks"
