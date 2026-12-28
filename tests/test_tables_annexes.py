"""v3.9: tables read as sentences, annexes and enacting clauses as sources, references to annexes, the 附則 of
amending laws as targets, and wording looked up in the provision that has it."""
import json
import sys

import pytest

from jlawcite.annex_refs import annex_labels, extract_annex_refs, find_annex
from jlawcite.law_names import LawNames, extract_definitions, law_mentions
from jlawcite.reading_tables import columns, plain_view, read_tables
from jlawcite.pipeline import ingest_full
from tests.test_short_names import _articles, _paragraph, _sentence

ACT, OTHER, RULE, AMENDED = "998AC0000000010", "998AC0000000020", "998M60000000010", "998AC0000000030"
ENFORCING, LISTS, PARTS = "998AC0000000040", "998M60000000050", "998M60000000060"
NOTES = "998M60000000070"
T = "届出をする。"


def _table(rows):
    return "<TableStruct><Table>" + "".join(
        "<TableRow>" + "".join(f"<TableColumn>{_sentence(c)}</TableColumn>" for c in row) + "</TableRow>"
        for row in rows) + "</Table></TableStruct>"


def _with_table(text, rows):
    return _paragraph(1, text).replace("</Paragraph>", _table(rows) + "</Paragraph>")


def _law(number, title, main, enact="", after="", amending=""):
    return (f"<Law><LawNum>{number}</LawNum><LawBody><LawTitle>{title}</LawTitle>"
            + (f"<EnactStatement>{enact}</EnactStatement>" if enact else "")
            + f"<MainProvision>{main}</MainProvision>{after}{amending}</LawBody></Law>")


def _article(n, inner):
    return f'<Article Num="{n}"><ArticleTitle>第{n}条</ArticleTitle>{inner}</Article>'


def _annex(title, rows, related=""):
    return (f"<AppdxTable><AppdxTableTitle>{title}</AppdxTableTitle>"
            + (f"<RelatedArticleNum>{related}</RelatedArticleNum>" if related else "") + _table(rows) + "</AppdxTable>")


def _amending(num, articles, extra=""):
    return f'<SupplProvision AmendLawNum="{num}" Extract="true">{_articles(articles)}{extra}</SupplProvision>'


LAWS = {
    ACT: _law("令和二年法律第十号", "台帳法", _articles({1: [T, T], 2: ["前条第一項の届出をした者とする。", T], 3: [T], 4: [T]})
              + _article(5, _with_table("保存法第二条の規定は、台帳について準用する。この場合において、次の表の上欄に掲げる同法の規定中同表の"
                                        "中欄に掲げる字句は、それぞれ同表の下欄に掲げる字句に読み替えるものとする。",
                                        [["第二条第一項", "前条第二項", "台帳法第四条"], ["第二条第二項", "第三条", "第一条第二項"]]))
              + _article(6, _with_table("次の表の上欄に掲げる者は、同表の下欄に掲げる規定による届出をする。",
                                        [["甲", "第三条"], ["乙", "保存法第三条"]])),
              after=_annex("別表第一", [["一", "第三条の届出"]], "（第二条関係）") + _annex("別表第二", [["一", "保存法第一条"]])
              + _annex("附則別表第一", [["一", T]]) + _annex("【第三号様式】", [["一", T]]),
              amending=_amending("令和五年法律第五号", {
                  1: ["この法律は、公布の日から施行する。"], 2: [T, T],
                  3: ["この法律（以下「改正法」という。）附則第二条第二項の届出とする。", "改正法第二条の届出とする。"]})),
    OTHER: _law("令和二年法律第二十号", "保存法", _articles({
        1: [T, T], 2: ["前条第二項の規定による届出をした者とする。", "第三条の届出をした者とする。"], 3: [T]}),
        after=_annex("別表第一", [["一", T]]),
        amending=_amending("令和五年法律第五号", {1: [T], 4: [T]})),
    RULE: _law("令和二年総務省令第十号", "台帳検査規則", _articles({
        1: ["法別表第一及び別表第二に掲げる届出とする。"], 2: ["別表に掲げる届出とする。"],
        3: ["台帳法及び保存法の一部を改正する法律（令和五年法律第五号。以下「五年改正法」という。）附則第四条の届出とする。"],
        4: ["五年改正法附則第二条第一項及び第二項の届出とする。"],
        5: ["台帳法（第二条第一項を除き、以下「法」という。）の届出とする。"],
        6: ["台帳法第五条の表第二条第一項の項中「台帳法第四条」とあるのは「台帳法第三条」とする。"],
        7: ["保存法別表第一及び別表の届出とする。"]}),
        enact="台帳法（令和二年法律第十号）第一条第二項、第三条及び保存法（令和二年法律第二十号）第二条の規定に基づき、台帳検査規則を次のように定める。",
        after=_annex("別表", [["一", "台帳法第四条"]])),
    AMENDED: _law("令和二年法律第三十号", "台帳施設設備管理法", _articles({1: [T], 2: [T], 3: [T]}),
                  amending=_amending("令和六年法律第六号", {1: ["新施設設備管理法第二条の規定は、適用しない。"]})
                  # the 附則 of a 整備法 that is itself in the corpus, printed in part
                  + _amending("令和七年法律第四十号", {
                      1: ["この法律は、公布の日から施行する。ただし、附則第三条第二項及び第三項の規定は、この限りでない。"],
                      2: ["第二条の規定による改正後の台帳施設設備管理法の規定は、次条の届出について適用する。", "新法第三条の届出とする。"]})),
    # a 整備法: its own articles and the short names it defines
    PARTS: _law("令和二年総務省令第六十号", "届出検査規程", _articles({
        1: ["台帳法（令和二年法律第十号。第一条第二項及び第三条の規定に限る。）の届出とする。",
            "次に掲げる保存法の規定による届出とする。\nイ\n第一条第一項、同条第二項（第二条第二項において準用する場合を含む。）、第三条\nロ\n第二条第一項",
            "届出（以下第四項までにおいて「届出」という。）とする。", "届出の方法その他第三項の届出に必要な事項は、別に定める。"],
        2: ["保存法第一条第二項、同条第一項及び第三条の届出とする。"], 3: [T],
        4: ["第五条第一項中「第二条第一項」とあるのは「第四条」とする。"],
        5: ["台帳法第二条第一項の届出とする。"]})),
    NOTES: _law("令和二年総務省令第七十号", "届出様式規程", _articles({
        1: ["台帳法の規定を適用する場合においては、同法の規定（第一条第二項及び第三条を除く。）中「甲」とあるのは「乙」とする。"],
        2: ["届出（台帳法（令和二年法律第十号。第四条第二項において「台帳法」という。）の届出をいう。）とする。"],
        3: ["第五条において準用する保存法第一条第二項及び第四条第二項の届出とする。",
            "第五条において準用する保存法第一条第一項、第二項、第三条第二項、第四条第二項及び第五条第二項の届出とする。",
            "保存法第一条第一項、第四条第二項及び第三条の届出とする。"],
        4: [T, T], 5: ["第一項症の届出とする。", T],
        6: ["次に掲げる届出とする。\nイ\n台帳法第一条第二項の届出", "台帳法の施行の際現に同法第三条の届出をした者及びあへん法第二条の届出をした者とする。",
            "台帳法の規定に基づく届出の様式に係る同法第四条の届出とする。"]})
        + _article(7, "<Paragraph Num='1'><ParagraphNum/><ParagraphSentence><Sentence>次に掲げる届出とする。</Sentence></ParagraphSentence>"
                   "<Item Num='1'><ItemTitle>一</ItemTitle><ItemSentence><Sentence>保存法第一条第一項の届出</Sentence></ItemSentence></Item>"
                   "<Item Num='2'><ItemTitle>二</ItemTitle><ItemSentence><Sentence>同法第三条の届出</Sentence></ItemSentence></Item></Paragraph>")),
    "998AC0000000080": _law("令和二年法律第八十号", "あへん法", _articles({1: [T], 2: [T]})),
    "998AC0000000090": _law("令和二年法律第九十号", "台帳手続法", _articles({
        1: ["台帳法の規定を準用する。この場合において、別表の上欄に掲げる同法の規定中同表の中欄に掲げる字句は、それぞれ同表の下欄に掲げる字句に読み替えるものとする。"],
        2: [T], 3: [T]}), after=_annex("別表", [["第一条第二項", "甲", "乙"], ["第三条", "丙", "丁"]])),
    ENFORCING: _law("令和七年法律第四十号", "保存法の施行に伴う関係法律の整備等に関する法律",
                    _articles({1: ["保存法（令和二年法律第二十号。以下「新法」という。）の届出とする。"], 2: [T]}),
                    after=f"<SupplProvision>{_articles({1: [T], 2: [T, T], 3: [T, T, T]})}</SupplProvision>"),
    # a table that names a law in one column and its articles in the next
    LISTS: _law("令和二年総務省令第五十号", "書面保存規則", _articles({1: [T], 2: ["別表に掲げる規定とする。"], 3: [T]}),
                after=_annex("別表", [["法令名", "規定"], ["台帳法", "第一条第二項（第三条において準用する場合を含む。）及び第四条"],
                                    ["", "第二条第一項"], ["保存法（令和二年法律第二十号）", "第二条"], ["廃止された台帳規則", "第三条"]])),
}


@pytest.fixture(scope="module")
def graph(tmp_path_factory):
    base, out = tmp_path_factory.mktemp("raw"), tmp_path_factory.mktemp("parsed")
    for lid, xml in LAWS.items():
        d = base / f"{lid}_20200401_000000000000000"
        d.mkdir()
        (d / f"{d.name}.xml").write_text(xml, encoding="utf-8")
    argv, sys.argv = sys.argv, ["ingest_full", "--input", str(base), "--output", str(out), "--as-of",
                                "20260101", "--aliases", str(base / "none.json")]
    try:
        ingest_full.main()
    finally:
        sys.argv = argv
    edges = [json.loads(l) for f in ("jp_cites_edges", "jp_attaches_edges") for l in (out / f"{f}.jsonl").open(encoding="utf-8")]
    return lambda source, rel="CITES": {e["target"]: e for e in edges if e["source"] == source and e["rel"] == rel}


def test_replacement_table(graph):
    """Row: provision | words | new words. The provision is the other law's, its 前条 counted from there."""
    got = set(graph(f"{ACT}_a5_p1"))
    assert {f"{OTHER}_a2", f"{OTHER}_a2_p1", f"{OTHER}_a2_p2", f"{OTHER}_a1_p2", f"{ACT}_a4", f"{OTHER}_a3"} <= got
    assert not {f"{ACT}_a2_p1", f"{ACT}_a4_p2"} & got


def test_other_table(graph):
    assert set(graph(f"{ACT}_a6_p1")) == {f"{ACT}_a3", f"{OTHER}_a3"}


def test_annex_and_enacting_clause_as_sources(graph):
    assert set(graph(f"{ACT}_at-1")) == {f"{ACT}_a2", f"{ACT}_a3"}
    assert set(graph(f"{RULE}_at-0")) == {f"{ACT}_a4"}
    assert set(graph(RULE)) == {f"{ACT}_a1_p2", f"{ACT}_a3", f"{OTHER}_a2"}
    assert {e["version"] for e in graph(RULE).values()} == {"as_enacted"}


def test_references_to_annexes(graph):
    got = graph(f"{RULE}_a1_p1", "REFERS_TO_ATTACHMENT")
    assert len(got) == 2 and all(t.startswith(ACT) for t in got)
    assert [t for t in graph(f"{RULE}_a2_p1", "REFERS_TO_ATTACHMENT") if t.startswith(RULE)]
    # 「別表」 after a law whose only annex is numbered: this rule's
    assert {t.split("_")[0] for t in graph(f"{RULE}_a7_p1", "REFERS_TO_ATTACHMENT")} == {OTHER, RULE}


def test_supplement_of_an_amending_law(graph):
    """「改正法附則第N条」 is the 附則 printed in this law, else in another law it amended; 「改正法第N条」 is not here."""
    assert set(graph(f"{ACT}_asup-sp1-3_p1")) == {f"{ACT}_asup-sp1-2_p2"}
    assert not graph(f"{ACT}_asup-sp1-3_p2")
    assert set(graph(f"{RULE}_a3_p1")) == {f"{OTHER}_asup-sp1-4"}
    assert set(graph(f"{RULE}_a4_p1")) == {f"{ACT}_asup-sp1-2_p1", f"{ACT}_asup-sp1-2_p2"}


def test_exception_in_a_definition(graph):
    """「台帳法（第二条第一項を除き、以下「法」という。）」: 第二条第一項 of this rule."""
    assert not [t for t in graph(f"{RULE}_a5_p1") if t.startswith(ACT)]


def test_undefined_short_name_of_this_law(graph):
    assert set(graph(f"{AMENDED}_asup-sp1-1_p1")) == {f"{AMENDED}_a2"}


def test_supplement_printed_in_part(graph):
    # 附則第三条, 次条: in the copy of the 整備法 itself; 第二条の規定による改正後の: its own article; 新法: as it defines it
    first, second = graph(f"{AMENDED}_asup-sp2-1_p1"), graph(f"{AMENDED}_asup-sp2-2_p1")
    assert {t.split("_", 1)[1].split("-", 2)[-1]: e["extracted_from"] for t, e in first.items()} \
        == {"3_p2": "INTERNAL_PAT/other_copy", "3_p3": "BARE_LOCATOR/other_copy"}
    assert all(t.startswith(ENFORCING) for t in first)
    assert second[f"{ENFORCING}_a2"]["extracted_from"] == "INTERNAL_PAT/amending_act"
    assert [e["extracted_from"] for t, e in second.items() if t != f"{ENFORCING}_a2"] == ["REFERENTIAL/other_copy"]
    assert set(graph(f"{AMENDED}_asup-sp2-2_p2")) == {f"{OTHER}_a3"}


def test_table_listing_provisions_by_law(graph):
    assert set(graph(f"{LISTS}_at-0")) == {f"{ACT}_a1_p2", f"{ACT}_a3", f"{ACT}_a4", f"{ACT}_a2_p1", f"{OTHER}_a2"}


def test_articles_listed_after_the_name_of_a_law(graph):
    assert set(graph(f"{PARTS}_a1_p1")) == {f"{ACT}_a1_p2", f"{ACT}_a3"}
    assert set(graph(f"{PARTS}_a1_p2")) == {f"{OTHER}_a1_p1", f"{OTHER}_a1_p2", f"{OTHER}_a2_p2", f"{OTHER}_a3",
                                            f"{OTHER}_a2_p1"}
    assert set(graph(f"{PARTS}_a2_p1")) == {f"{OTHER}_a1_p2", f"{OTHER}_a1_p1", f"{OTHER}_a3"}


def test_articles_noted_after_the_name_of_a_law(graph):
    assert set(graph(f"{NOTES}_a1_p1")) == {ACT, f"{ACT}_a1_p2", f"{ACT}_a3"}      # 「同法の規定（…を除く。）」
    assert f"{NOTES}_a4_p2" in graph(f"{NOTES}_a2_p1")      # where the short name is used, not 台帳法第四条
    assert not graph(f"{NOTES}_a5_p1")                      # 「第一項症」 is a grade of disability


def test_what_the_same_law_is(graph):
    assert set(graph(f"{NOTES}_a6_p2")) == {f"{ACT}_a3", "998AC0000000080_a2"}
    assert f"{ACT}_a4" in graph(f"{NOTES}_a6_p3")
    assert set(graph(f"{NOTES}_a7_p1_i2")) == {f"{OTHER}_a3"}                      # the law of the item before
    assert {f"{ACT}_a1_p2", f"{ACT}_a3"} <= set(graph("998AC0000000090_at-0"))    # 「別表の上欄に掲げる同法の規定」


def test_article_only_this_law_has(graph):
    assert set(graph(f"{NOTES}_a3_p1")) == {f"{NOTES}_a5", f"{OTHER}_a1_p2", f"{NOTES}_a4_p2"}


    assert set(graph(f"{NOTES}_a3_p2")) == {f"{NOTES}_a5", f"{OTHER}_a1_p1", f"{OTHER}_a1_p2", f"{NOTES}_a3_p2",
                                            f"{NOTES}_a4_p2", f"{NOTES}_a5_p2"}
    assert f"{NOTES}_a4_p2" not in graph(f"{NOTES}_a3_p3")     # 保存法 may have had 第四条 once


def test_paragraph_after_an_ordinary_word(graph):
    assert set(graph(f"{PARTS}_a1_p3")) == {f"{PARTS}_a1_p4"}
    assert set(graph(f"{PARTS}_a1_p4")) == {f"{PARTS}_a1_p3"}


def test_quotation_that_begins_after_the_name_of_the_law(graph):
    # 第五条 cites 「台帳法第二条第一項」; the words quoted and those put in their place are of 台帳法
    assert set(graph(f"{PARTS}_a4_p1")) == {f"{PARTS}_a5_p1", f"{ACT}_a2_p1", f"{ACT}_a4"}


def test_law_of_a_replacement_table():
    def of(head, first=("読み替える規定", "読み替えられる字句", "読み替える字句")):
        return columns(head, [list(first), ["第二条", "前条", "第三条"]]).of

    assert of("台帳法の規定の適用については、次の表の上欄に掲げる同法の規定中同表の中欄に掲げる字句は、同表の下欄に掲げる字句とする。") == "同法"
    assert of("届出についての台帳法の次の表の上欄に掲げる規定（第三条を除く。）の適用については、これらの規定中同表の中欄に掲げる字句は、"
              "同表の下欄に掲げる字句とする。").endswith("台帳法")
    assert of("なおその効力を有するものとされる旧台帳法の規定のうち次の表の上欄に掲げる規定中同表の中欄に掲げる字句は、同表の下欄に"
              "掲げる字句に読み替えるものとする。", ("第一条", "届出", "申請")).endswith("旧台帳法")
    assert of("法第十七条第四項の場合における同条第九項の規定による法の規定の適用についての技術的読替えは、次の表のとおりとする。") == "法"


def test_definition_with_a_long_parenthetical():
    text = ("七\n改正前保存令\n保存法施行令等の一部を改正する等の政令（令和五年政令第三百四十四号。以下「整備政令」という。）第一条の規定に"
            "よる改正前の保存法施行令（令和二年政令第二百七号）をいう。")
    assert [d[0] for d in extract_definitions(text)] == ["整備政令", "改正前保存令"]


def test_views_keep_places():
    head = "次の表の上欄に掲げる法の規定中同表の中欄に掲げる字句は、同表の下欄に掲げる字句とする。"
    text = head + "\n第三条\t前条\t法第一条\n"
    tables = [(len(head) + 1, len(text) - 1)]
    assert plain_view(text, tables).text.strip() == head
    view, = read_tables(text, tables)
    assert view.text[view.start:] == "法第三条中「前条」とあるのは「法第一条」とする。"
    i = view.text.index("前条")
    assert text[slice(*view.span(i, i + 2))] == "前条" and view.span(view.start, view.start + 1) is None


def test_annex_labels():
    assert annex_labels("別表第一の二（第三条関係）", "AppdxTable") == ["T1-2"]
    assert annex_labels("別記様式第五号", "AppdxStyle") == ["別記S5", "S5"]
    assert [(r.label, r.suppl) for r in extract_annex_refs("別表第一の三の項、第三号様式の二及び附則別表第二")] == [
        ("T1", False), ("S3-2", False), ("T2", True)]
    # parts under one title, a prefix in parentheses, and 「様式」 as an ordinary word
    assert annex_labels("別表第十二", "AppdxStyle", "（五）\n明細書") == ["T12", "T12(5)"]
    assert annex_labels("（別記）様式第１号", "AppdxStyle") == ["別記S1", "S1"]
    assert annex_labels("【第三号様式】", "AppdxStyle") == ["S3"] and annex_labels("第五表", "AppdxTable") == ["T5"]
    assert [r.label for r in extract_annex_refs("別表第二様式第四、別表第一千葉県の項、様式第一別紙四")] == ["T2/S4", "T1", "S1/4"]
    assert [r.raw for r in extract_annex_refs("申請書の様式は、別記様式による。改正前の様式による用紙")] == ["別記様式"]


def test_rows_and_parts_of_annexes():
    index = {"T1": ["a"], "T2": ["b"], "T3-2": ["c"], "T6(1)": ["d"], "T6(2)": ["e"], "T6-2": ["f"]}
    assert find_annex(index, "T1-2", rows=True) == ["a"]            # 「別表第一の二の表」
    assert find_annex(index, "T1-2") == []                          # perhaps a 別表第一の二 deleted since
    assert find_annex(index, "T3-4", rows=True) == []               # 別表第三の二 exists, 別表第三の四 does not
    assert find_annex(index, "T6") == ["d", "e"]
    assert find_annex(index, "T6-2(3)") == []                       # its parts have titles of their own
    assert find_annex({"別記N4": ["a"], "N4": ["a"], "別記S12-2": ["b"], "S12-2": ["b"]}, "S4", "別記S4") == ["a"]
    assert find_annex({"別表S1": ["a"], "S1": ["a"]}, "T1") == ["a"]        # 「別表第一号…の様式」
    assert find_annex({"": ["a"]}, "F", "別紙F") == ["a"] and find_annex({"": ["a"]}, "F1") == []
    assert find_annex({"T": ["a"]}, "T81", rows=True) == ["a"]      # 「別表八十一の項」 of an unnumbered 別表


def _rows(head, rows, **kw):
    table = "\n".join("\t".join(r) for r in rows)
    text = head + "\n" + table
    return [v for v in read_tables(text, [(len(head) + 1, len(text))], **kw)]


def test_column_that_names_the_laws():
    known = {"国税通則法", "国税徴収法"}.__contains__
    rows = [["国税通則法", "第三十八条", "税務署長", "総裁"], ["国税徴収法", "第四十七条", "徴収職員", "職員"]]
    for head in ("次の表の第一欄に掲げるこれらの法律の同表の第二欄に掲げる規定中同表の第三欄に掲げる字句は、それぞれ同表の第四欄に掲げる字句とする。",
                 "次の表の第二欄に掲げる規定中同表の第三欄に掲げる字句は、それぞれ同表の第四欄に掲げる字句とする。"):
        got = _rows(head, rows, is_law=known, rows_law=lambda r: "国税通則法")
        assert ["国税徴収法第四十七条中「徴収職員」" in v.text for v in got] == [False, True]


def test_same_order_at_the_head_of_a_column():
    head = ("甲法施行令第十八条の規定を準用する。この場合において、次の表の上欄に掲げる同令の規定中同表の中欄に掲げる字句は、"
            "乙法施行令第十三条の規定により読み替えた同表の下欄に掲げる字句とする。")
    view, = _rows(head, [["第一条", "道路", "高速道路"]])
    before = view.text[:view.text.index("同令第一条中")]
    assert before.rstrip().endswith("次の表の上")


def test_short_name_alone_in_a_cell():
    rows = [["区分", "", "例"], ["法", "第五十五条の文書", "甲"], ["", "第六十条の文書", "乙"], ["方法", "第三条の文書", "丙"]]
    laws = [v.text[v.law[0]:v.law[1]] if v.law else None for v in _rows("保存期間", rows)]
    assert laws == ["法", "法", None]


def test_names_defined_in_pairs():
    text = "「甲法」、「乙法」及び「乙法施行令」とは、それぞれ甲に関する法律、乙に関する法律（令和二年法律第一号）及び乙に関する法律施行令をいう。"
    ends = {s: text[:e] for s, e, _, _ in extract_definitions(text)}
    assert ends["甲法"].endswith("甲に関する法律") and ends["乙法施行令"].endswith("乙に関する法律施行令")
    assert "乙に関する法律" in ends["乙法"][-24:]


def test_act_of_the_order_a_rule_was_made_under():
    names = LawNames({"航空法": "A" * 3 + "AC1", "航空法関係手数料令": "B" * 3 + "CO1"}, {}, {}, {})
    enacting = {"CCCM01": "航空法関係手数料令（平成九年政令第二百八十四号）第八条の規定に基づき、この省令を定める。",
                "BBBCO1": "内閣は、航空法（昭和二十七年法律第二百三十一号）第百三十五条の規定に基づき、この政令を制定する。"}
    assert ingest_full._enabling_laws(enacting, names, {})["CCCM01"] == ["BBBCO1", "AAAAC1"]


def test_law_whose_enforcement_is_spoken_of():
    names = LawNames({"経営強化法": "AAAAC1"}, {}, {}, {})
    assert [t for *_, t in law_mentions("経営強化法の施行に関すること（同法第六条", names, "X")] == ["AAAAC1"]
    assert not law_mentions("経営強化法の施行に関する規則", names, "X")
