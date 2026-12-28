"""v3.9: citations whose law only the quoted provision, the replaced words or the amending act tells, laws without
articles, and annexes titled in other words than the reference to them."""
import json
import re
import sys

import pytest

from jlawcite.amending_refs import article_owner
from jlawcite.citation import extract_referential
from jlawcite.annex_refs import annex_labels, extract_annex_refs, find_annex
from jlawcite.pipeline import ingest_full
from tests.test_short_names import _articles, _paragraph
from tests.test_tables_annexes import T, _amending, _annex, _article, _law, _with_table

WORDS, SWAP, CHECK = "997AC0000000090", "997M60000000091", "997AC0000000100"
SHOP, STORE, ORDER, PLAIN = "997AC0000000010", "997AC0000000020", "997CO0000000010", "997CO0000000020"
RULE, FIX, CARE, HOME = "997M60000000010", "997AC0000000040", "997M60000000050", "997M60000000060"
NOTICE, NUMBERED, LIST, FORM = "997M60000000070", "997RJNJ08012000", "997RJNJ01034000", "997M60000000080"

LAWS = {
    SHOP: _law("令和三年法律第十号", "店舗登録法", _articles({
        1: [T, T], 2: ["前条第一項の登録を受けた営業者は、倉庫管理法第五条の二の届出をする。", T], 3: [T], 4: ["倉庫管理法第三十条の届出とする。", T]}),
        amending=_amending("令和五年法律第四十号", {
            1: ["この法律は、公布の日から施行する。ただし、第二条第一項の改正規定（「第三条」を「第四条第二項」に改める部分に限る。）は、この限りでない。",
                "第二条の改正規定中「倉庫管理法第五条の二」を改める部分は、第九条の規定とともに施行する。"],
            2: ["第四条第一項の改正規定（「第三十条」を「第三十一条」に改める部分に限る。）は、公布の日から施行する。"],
            3: ["倉庫管理法第三条又は附則第二条の規定は、適用しない。"]})),
    STORE: _law("令和三年法律第二十号", "倉庫管理法", _articles({1: [T, T], 3: [T], 4: [T]}).replace(
        "</MainProvision>", "") + '<Chapter Num="2"><ChapterTitle>第二章　届出</ChapterTitle>' + _articles({"5": [T], "5_2": [T], 6: [T], 30: [T], 31: [T]}) + "</Chapter>"),
    ORDER: _law("令和三年政令第十号", "店舗登録法施行令", _articles({
        1: ["店舗登録法第一条第二項の登録とする。"],
        2: ["法第二条の規定の適用については、同条第一項中「第五条の二」とあるのは「第六条、第三条及び第四条」とする。",
            "法第二条第一項中「営業者は」とあるのは「当該第三項の営業者は」とする。", T],
        3: ["店舗の営業者に係る倉庫管理法第五条の二の規定による届出その他の倉庫の営業者の届出とする。"]}),
        amending=_amending("令和六年政令第四十号", {
            1: ["この政令は、公布の日から施行する。ただし、第三条の改正規定（「第一条」を「第一条の二」に改める部分に限る。）は、この限りでない。",
                "目次の改正規定（「第一条」を「第三条」に改める部分に限る。）は、公布の日から施行する。"]})),
    # no articles
    PLAIN: _law("令和三年政令第二十号", "店舗登録法第三条の届出を定める政令", _paragraph(1, T) + _paragraph(2, T)),
    RULE: _law("令和三年総務省令第十号", "店舗登録規則", _articles({
        1: ["店舗登録法第三条の届出を定める政令第二項の届出とする。"],
        2: ["店舗登録法（第四条において「準用登録法」という。）第一条第二項の届出とする。",
            "倉庫管理法第一条第二項の届出及び同法第二章（第五条の二を除く。）の届出とする。"]}),
               amending=_amending("令和七年総務省令第十一号", {2: ["旧規則の規定によりされた届出は、なお効力を有する。"]})),
    # an amending act that is itself in the corpus
    FIX: _law("令和五年法律第四十号", "店舗登録法等の一部を改正する法律", _articles({9: ["店舗登録法第一条の届出とする。"]})),
    # two ordinances amended by one, whose 附則 is printed in both
    CARE: _law("令和三年厚生労働省令第五十号", "指定訪問店舗の設備及び運営に関する基準", _articles({1: [T], 2: [T]}),
               amending=_amending("令和六年厚生労働省令第六号", {
                   1: ["この省令は、公布の日から施行する。ただし、第六十一条、第七十二条及び第八十三条の改正規定は、この限りでない。"],
                   2: ["新倉庫用品取扱基準第六十一条の規定は、適用しない。", "次条の規定の施行前にした行為については、なお従前の例による。"]})),
    HOME: _law("令和三年厚生労働省令第六十号", "倉庫用品取扱基準", _articles({1: [T], 61: [T], 72: [T], 83: [T]}),
               amending=_amending("令和六年厚生労働省令第六号", {1: ["この省令は、公布の日から施行する。"],
                                                        3: ["前条に定めるもののほか、必要な事項は、告示で定める。"]})),
    # the law of the articles in a table is told by the words replaced
    NOTICE: _law("令和三年総務省令第七十号", "店舗読替規則", _article(1, _with_table(
        "店舗登録法施行令第三条の規定による技術的読替えは、次の表の上欄に掲げる規定中同表の中欄に掲げる字句を同表の下欄に掲げる字句に読み替えるものとする。",
        [["第三条", "店舗の営業者に係る", "倉庫の営業者に係る"], ["第一条", "店舗登録法第一条第二項の登録", "店舗登録法第三条の登録"],
         ["第二条", "同条第一項中", "同条第二項中"]]))),
    FORM: _law("令和三年総務省令第八十号", "倉庫様式規則", _articles({
        1: ["倉庫管理法（令和三年法律第二十号。以下「法」という。）の届出とする。"],
        2: ["第三十条において準用する法第一条第二項の届出とする。", "法第五条の二において準用する店舗登録法第一条第二項、第三十一条において準用する同法第三条の届出とする。"]})),
    WORDS: _law("令和三年法律第九十号", "店舗年金法", _articles({
        1: ["改正前の倉庫管理法（以下「旧法」という。）の規定による年金は、旧法の年金とする。", "旧法倉庫及び仮定旧法の年金は、支給しない。"],
        2: ["新法の年金とする。"]})),
    SWAP: _law("令和三年総務省令第九十一号", "店舗読替省令", _article(1, _with_table(
        "店舗登録法第二条の規定の準用については、次の表の上欄に掲げる規定中同表の中欄に掲げる字句は、それぞれ同表の下欄に掲げる字句に読み替えるものとする。",
        [["第一項", "店舗登録法", "倉庫管理法"], ["", "前条第一項", "第三条第一項"]]))),
    CHECK: _law("令和三年法律第百号", "店舗検査法", _articles({2: [("次に掲げる者とする。", [T, T])]})
        + "</MainProvision><SupplProvision>" + _articles({1: [T], 2: [T]}) + "</SupplProvision><MainProvision>",
        amending=_amending("令和五年法律第五十号", {1: ["第二条中「次に掲げる者」とあるのは「附則第二条に掲げる者」とする。"]}))
        .replace("<MainProvision></MainProvision>", ""),
    NUMBERED: _law("令和三年人事院規則八―一二", "人事院規則八―一二（店舗の届出）", _articles({1: [T], 4: [T]})),
    LIST: _law("令和三年人事院規則一―三四", "人事院規則一―三四（店舗文書の管理）", _articles({1: ["別表に掲げる文書とする。"]}),
               after=_annex("別表", [["根拠", "文書"], ["規則八―一二（店舗の届出）", "第四条の届出の文書"], ["", "第一条の届出の文書"]])),
}


@pytest.fixture(scope="module")
def cites(tmp_path_factory):
    base, out = tmp_path_factory.mktemp("raw"), tmp_path_factory.mktemp("parsed")
    for lid, xml in LAWS.items():
        d = base / f"{lid}_20230401_000000000000000"
        d.mkdir()
        (d / f"{d.name}.xml").write_text(xml, encoding="utf-8")
    argv, sys.argv = sys.argv, ["ingest_full", "--input", str(base), "--output", str(out), "--as-of",
                                "20260101", "--aliases", str(base / "none.json")]
    try:
        ingest_full.main()
    finally:
        sys.argv = argv
    edges = [json.loads(l) for l in (out / "jp_cites_edges.jsonl").open(encoding="utf-8")]
    return lambda source: {e["target"]: e for e in edges if e["source"] == source}


def test_words_an_amendment_changes(cites):
    """「第二条第一項の改正規定（「第三条」を「第四条第二項」に改める部分に限る。）」: the amended law's articles."""
    got = cites(f"{SHOP}_asup-sp1-1_p1")
    assert set(got) == {f"{SHOP}_a2_p1", f"{SHOP}_a3", f"{SHOP}_a4_p2"}
    assert got[f"{SHOP}_a3"]["extracted_from"] == "QUOTED_REF/amended_words" and got[f"{SHOP}_a3"]["confidence"] < 0.9


def test_article_of_an_amending_act_in_the_corpus(cites):
    """第九条, which this law does not have, is the amending act's own."""
    got = cites(f"{SHOP}_asup-sp1-1_p2")
    assert got[f"{FIX}_a9"]["extracted_from"] == "INTERNAL_PAT/amending_act"
    assert set(got) == {f"{FIX}_a9", f"{SHOP}_a2", f"{STORE}_a5-2"}


def test_other_law_of_the_same_amendment(cites):
    got = cites(f"{CARE}_asup-sp1-1_p1")
    assert set(got) == {f"{HOME}_a61", f"{HOME}_a72", f"{HOME}_a83"}
    assert {e["extracted_from"] for e in got.values()} == {"INTERNAL_PAT/co_amended"}
    assert set(cites(f"{CARE}_asup-sp1-2_p1")) == {f"{HOME}_a61"}


def test_law_only_the_quoted_provision_names(cites):
    """「同条第一項中「第五条の二」とあるのは「第六条、第三条及び第四条」とする」: the articles are those of the law that the
    provision cites there."""
    got = cites(f"{ORDER}_a2_p1")
    assert set(got) == {f"{SHOP}_a2", f"{SHOP}_a2_p1", f"{STORE}_a5-2", f"{STORE}_a6", f"{STORE}_a3", f"{STORE}_a4"}
    assert got[f"{STORE}_a6"]["extracted_from"] == "QUOTED_REF/as_quoted"


def test_table_whose_law_the_replaced_words_tell(cites):
    got = cites(f"{NOTICE}_a1_p1")
    assert {f"{ORDER}_a1", f"{ORDER}_a2", f"{ORDER}_a3"} < set(got)
    assert got[f"{ORDER}_a1"]["extracted_from"] == "EXTERNAL_FULL_PAT/table_words"
    assert got[f"{ORDER}_a1"]["confidence"] == 0.85
    assert not [t for t in got if t.startswith(NOTICE)]


def test_law_without_articles_and_names_before_a_parenthesis(cites):
    assert f"{PLAIN}_a0_p2" in cites(f"{RULE}_a1_p1")
    assert set(cites(f"{RULE}_a2_p1")) == {f"{SHOP}_a1_p2"}
    assert set(cites(f"{RULE}_a2_p2")) == {f"{STORE}_a1_p2", f"{STORE}_a5-2", STORE}


def test_rows_under_a_numbered_rule(cites):
    assert set(cites(f"{LIST}_at-0")) == {f"{NUMBERED}_a4", f"{NUMBERED}_a1"}


def test_annexes_titled_in_other_words():
    def index(*titles):
        out = {}
        for i, (title, tag) in enumerate(titles):
            for key in annex_labels(title, tag):
                out.setdefault(key, []).append(str(i))
        return out

    def find(text, idx, rows=False):
        return [find_annex(idx, r.label, r.strict, rows) for r in extract_annex_refs(text)]
    notes = index(("別記第一号", "AppdxNote"), ("別記第二号", "AppdxNote"))
    assert find("別記第二号様式", notes) == [["1"]] and find("第二号様式", notes) == [[]]
    assert find("附録様式", index(("附録", "Appdx"))) == [["0"]]
    forms = index(("第一号書式", "AppdxFormat"), ("第二号書式", "AppdxFormat"))
    assert find("別表第二号書式", forms) == [["1"]]
    assert find("第二号書式の一般会計歳入外月計突合表", forms) == [["1"]]


def test_article_near_those_the_amended_provision_cites(cites):
    """「第四条第一項の改正規定（「第三十条」を「第三十一条」に…）」, where 第四条第一項 has 「倉庫管理法第三十条」."""
    got = cites(f"{SHOP}_asup-sp1-2_p1")
    assert set(got) == {f"{SHOP}_a4_p1", f"{STORE}_a30", f"{STORE}_a31"}
    assert got[f"{STORE}_a31"]["confidence"] == 0.65


def test_article_both_the_order_and_its_act_have(cites):
    """Which 第一条 the words of an order name is not told, but in its table of contents they are its own."""
    assert set(cites(f"{ORDER}_asup-sp1-1_p1")) == {f"{ORDER}_a3"}
    assert set(cites(f"{ORDER}_asup-sp1-1_p2")) == {f"{ORDER}_a1", f"{ORDER}_a3"}


def test_supplement_after_another_law(cites):
    assert set(cites(f"{SHOP}_asup-sp1-3_p1")) == {f"{STORE}_a3", f"{SHOP}_asup-sp1-2"}


def test_article_in_which_another_law_is_applied(cites):
    """第三十条 of 「第三十条において準用する法第一条第二項」 is not given to 倉庫管理法: which law it is of is not told."""
    assert set(cites(f"{FORM}_a2_p1")) == {f"{STORE}_a1_p2"}


def test_running_articles_of_the_amending_act():
    text = ("ただし、第一条中倉庫登録規則第三条の二の改正規定、第二条の改正規定、第三条の改正規定（店舗登録規則第三十二条の改正規定を除く。）"
            "及び第九条から第十二条までの改正規定並びに附則第二条の規定は、公布の日から施行する。")
    own = {m.group(0): article_owner(text, m.span(), [], [], True, "店舗届出規則")
           for m in re.finditer(r"(?<!附則)第[一二三九十]+条(?:の二)?", text)}
    assert own["第三条の二"] == own["第三十二条"] == "other"
    assert {own[k] for k in ("第一条", "第二条", "第三条", "第九条", "第十二条")} == {"amending"}
    text = "第三条中倉庫管理法第八条の改正規定、第十条の改正規定、第四条中店舗登録法目次の改正規定、第五条の改正規定、第三条の二の改正規定及び第五条の改正規定"
    own = [article_owner(text, m.span(), [], [], True, "店舗届出規則") for m in re.finditer(r"第[一二三四五八十]+条(?:の二)?", text)]
    assert own == ["amending", "other", "other", "amending", "other", "other", "other"]


def test_old_and_new_law_as_words(cites):
    """「旧法」 is the law it is defined as; not this law, up to v3.8 it was."""
    assert set(cites(f"{WORDS}_a1_p1")) == {STORE} and cites(f"{WORDS}_a1_p1")[STORE]["version"] == "pre_amendment"
    assert cites(f"{WORDS}_a1_p2") == {}                    # 「旧法倉庫」, 「仮定旧法」: a longer word
    assert cites(f"{WORDS}_a2_p1") == {}                    # not defined, and nothing was amended
    got = cites(f"{RULE}_asup-sp1-2_p1")                    # an amendment of 店舗登録規則
    assert set(got) == {RULE} and got[RULE]["version"] == "pre_amendment"


def test_neighbour_printed_in_another_copy(cites):
    """「次条」 of 附則第二条 is 附則第三条 of the same amending ordinance, printed only in the other ordinance."""
    assert set(cites(f"{CARE}_asup-sp1-2_p2")) == {f"{HOME}_asup-sp1-3"}
    assert set(cites(f"{HOME}_asup-sp1-3_p1")) == {f"{CARE}_asup-sp1-2"}


def test_words_that_name_another_law(cites):
    """Where a table reads 店舗登録法 as 倉庫管理法, the articles in its new words are not of the former."""
    assert not any(t.startswith(SHOP) for t in cites(f"{SWAP}_a1_p1") if t != f"{SHOP}_a2")


def test_supplement_quoted_words_cite(cites):
    """「第二条中「…」とあるのは「附則第二条に掲げる者」とする」 in an amending 附則: of the enactment 附則 of the law whose words are given."""
    assert cites(f"{CHECK}_asup-sp2-1_p1")[f"{CHECK}_asup-sp1-2"]["extracted_from"] == "QUOTED_REF/第N条"


def test_form_of_the_old_rules():
    """「旧規則第二号様式」 is a form, not item 2."""
    assert [r.raw for r in extract_referential("旧規則第二号様式による。旧規則第二号による。")] == ["旧規則", "旧規則第二号"]
