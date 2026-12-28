"""v3.9 rules on a small corpus written as plain sentences: what a short law name stands for, bare
第N項/第N号, 同号/前号, wording read into another law's provision (読み替え), numbered rules."""
import json
import sys

import pytest

from jlawcite.pipeline import ingest_full

ACT, ORDER, RULE = "999AC0000000010", "999CO0000000010", "999M60000000010"      # テスト法, 施行令, 施行規則
SAMPLE, SAMPLE_ORDER = "999AC0000000020", "999CO0000000020"                     # 見本法, 見本法施行令
INSPECT = "999M50004700003"             # 見本検査規則, made under 見本法 by four ministries
ENFORCE = "999AC0000000030"             # 見本法施行法
NPA, NPA2, NPA_WORDS = "999RJNJ08018000", "999RJNJ09008000", "999RJNJ01002000"  # 人事院規則
HOST = "999AC0000000040"                # 別見本法
LISTS = "999AC0000000050"               # 準用法


def _sentence(text):
    return f"<Sentence>{text}</Sentence>"


def _paragraph(n, body):
    text, items = body if isinstance(body, tuple) else (body, [])
    out = f'<Paragraph Num="{n}"><ParagraphSentence>{_sentence(text)}</ParagraphSentence>'
    for i, item in enumerate(items, 1):
        out += (f'<Item Num="{i}"><ItemTitle>{i}</ItemTitle><ItemSentence>{_sentence(item)}'
                "</ItemSentence></Item>")
    return out + "</Paragraph>"


def _articles(articles):
    return "".join(
        f'<Article Num="{n}"><ArticleTitle>第{n}条</ArticleTitle>'
        + "".join(_paragraph(i, b) for i, b in enumerate(paragraphs, 1)) + "</Article>"
        for n, paragraphs in articles.items())


def _law(number, title, articles, enact="", suppl=None, amending=()):
    xml = (f"<Law><LawNum>{number}</LawNum><LawBody><LawTitle>{title}</LawTitle>"
           + (f"<EnactStatement>{enact}</EnactStatement>" if enact else "")
           + f"<MainProvision>{_articles(articles)}</MainProvision>")
    if suppl:
        xml += f"<SupplProvision>{_articles(suppl)}</SupplProvision>"
    for num, arts in amending:
        xml += f'<SupplProvision AmendLawNum="{num}" Extract="true">{_articles(arts)}</SupplProvision>'
    return xml + "</LawBody></Law>"


T = "届出をする。"
FOUR = "令和二年厚生省・農林水産省・通商産業省・建設省令第三号"

LAWS = {
    ACT: _law("令和二年法律第十号", "テスト法", {
        1: [T, T, T], 2: [("次に掲げる者とする。", [T, T, T])],
        3: ["第四条第二項の規定による認可を受けた者は、届出をする。", T],
        4: [T, T], 5: [("次のとおりとする。", [T, T])]},
        suppl={1: [T, T], 2: [T]},
        amending=[("令和五年法律第五号", {
            1: ["第一条の規定による改正後の別見本法（以下「新別見本法」という。）第二条の規定は、適用しない。"],
            2: ["改正後の法第四条第二項の規定は、改正前の法第四条第一項の認可について準用する。"]})]),
    ORDER: _law("令和二年政令第十号", "テスト法施行令", {
        1: ["法第三条第一項の政令で定める者は、法第四条第一項の認可を受けた者とする。"],
        2: [T, "第一項の規定により届出をした者は、テスト法第一条第一項及び第二項の認可を受けた者とみなす。"],
        3: [("次に掲げる者とする。", ["テスト法第二条第一号に掲げる者及び同号に規定する者", "前号に掲げる者（同号の認可を受けた者に限る。）"])],
        4: ["テスト法第二条第一号若しくは第三号又は第五条第二号に掲げる者とする。"]}),
    RULE: _law("令和二年総務省令第十号", "テスト法施行規則", {
        1: ["令第二条第二項の届出は、法附則第一条第二項の例による。"],
        2: ["見本法施行令第一条の規定は、届出について準用する。この場合において、同条中「法第三条第一項」とあるのは"
            "「法第三条第二項」と、「第二条第一項」とあるのは「第二条第二項」と、「第五条」とあるのは「第七条」と読み替えるものとする。"]}),
    SAMPLE: _law("令和二年法律第二十号", "見本法", {
        1: [T], 2: [T, T], 3: [T, T], 7: [T]}, suppl={1: [T], 2: [T, T]}),
    SAMPLE_ORDER: _law("令和二年政令第二十号", "見本法施行令", {
        1: ["法第三条第一項の規定により第二条第一項及び第五条の届出をした者とする。"], 2: [T, T], 5: [T]}),
    INSPECT: _law(FOUR, "見本検査規則", {
        1: ["法第二条第二項の検査は、令第二条第一項の例による。"],
        2: ["見本取締法第二条第一項の検査を受けた者とする。"],
        3: ["旧見本法第二条第一項の検査及び同条第二項の届出をした者とする。"],
        4: ["テスト法の規定による届出であって、その性質上見本法第二条第一項に該当するもの、その他法第三条第一項の認可とする。"]},
        enact="見本法（令和二年法律第二十号）第二条第二項の規定に基づき、見本検査規則を次のように定める。"),
    ENFORCE: _law("令和二年法律第三十号", "見本法施行法", {
        1: ["法第二条第一項の届出をした者とする。"],
        2: [f"見本検査規則（{FOUR}。以下「選定省令」という。）第一条の検査とする。"],
        3: ["選定省令第二条の検査とする。"],
        4: ["見本取締法（令和二年法律第二十号）第二条の検査とする。"],
        5: ["テスト法附則第一条第二項及び見本法附則第二項の届出とする。"]}),
    LISTS: _law("令和二年法律第五十号", "準用法", {
        1: ["見本法第一章第二節（届出に関する部分に限る。）、同章第三節（第二条第二項及び第三条第一項を除く。）及び第七条の規定を準用する。"],
        2: ["見本法第二章（第二条を除く。）の規定並びに第三条、第七条の届出とする。"],
        3: ["見本法（第二条第一項、第三条及び第七条を除く。）の規定は、第一条の届出について準用する。"],
        4: ["見本法（第一章（第三条を除く。）の規定に限る。）又は旧見本法（第二条第二項を除く。）の届出とする。"],
        5: ["見本法（第二条において準用する場合を含む。）の届出とする。"],
        6: [("見本法中、次に掲げる規定に基づく届出とする。", ["第二条第二項及び第三条", "別表に掲げる届出で第七条に規定するもの"])],
        7: [T]}),
    NPA_WORDS: _law("人事院規則一―二", "人事院規則一―二（用語の定義）", {1: [T]}),
    NPA: _law("人事院規則八―一八", "人事院規則八―一八（採用試験）", {1: [T], 2: [T, T], 3: [T]}),
    NPA2: _law("人事院規則九―八", "人事院規則九―八（初任給）", {
        1: ["規則八―一八第二条第二項の採用試験であって、同規則第三条の規定によるものとする。"]}),
    HOST: _law("令和二年法律第四十号", "別見本法", {1: [T], 2: [T, T]}, amending=[("令和五年法律第五号", {
        3: ["新別見本法第二条第二項の規定は、適用しない。"]})]),
}


@pytest.fixture(scope="module")
def cites(tmp_path_factory):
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
    edges = [json.loads(l) for l in (out / "jp_cites_edges.jsonl").open(encoding="utf-8")]

    def of(source):
        return {e["target"]: e for e in edges if e["source"] == source}
    return of


def test_bare_paragraph_and_item(cites):
    """「第一項の規定」 is this article's; 「…第一項及び第二項」, 「第二条第一号若しくは第三号」 go on from the citation."""
    assert set(cites(f"{ORDER}_a2_p2")) == {f"{ORDER}_a2_p1", f"{ACT}_a1_p1", f"{ACT}_a1_p2"}
    assert set(cites(f"{ORDER}_a4_p1")) == {f"{ACT}_a2_p1_i1", f"{ACT}_a2_p1_i3", f"{ACT}_a5_p1_i2"}


def test_same_item(cites):
    """同号 is the item named last, 前号 included."""
    assert set(cites(f"{ORDER}_a3_p1_i1")) == {f"{ACT}_a2_p1_i1"}
    assert set(cites(f"{ORDER}_a3_p1_i2")) == {f"{ORDER}_a3_p1_i1"}


def test_act_a_regulation_was_made_under(cites):
    """法/令 of a rule whose title names no act: from its enacting clause; of ○○法施行法: ○○法."""
    assert set(cites(f"{INSPECT}_a1_p1")) == {f"{SAMPLE}_a2_p2", f"{SAMPLE_ORDER}_a2_p1"}
    assert set(cites(f"{ENFORCE}_a1_p1")) == {f"{SAMPLE}_a2_p1"}
    assert set(cites(f"{RULE}_a1_p1")) == {f"{ORDER}_a2_p2", f"{ACT}_asup-sp1-1_p2"}


def test_older_title_and_text_before_an_amendment(cites):
    """An older title is learned from the law number written after it; 旧○○法 keeps its link, marked."""
    got = cites(f"{INSPECT}_a2_p1")
    assert set(got) == {f"{SAMPLE}_a2_p1"} and "version" not in got[f"{SAMPLE}_a2_p1"]
    old = cites(f"{INSPECT}_a3_p1")
    assert set(old) == {f"{SAMPLE}_a2_p1", f"{SAMPLE}_a2_p2"}
    assert all(e["version"] == "pre_amendment" and e["confidence"] <= 0.7 for e in old.values())


def test_name_after_a_phrase(cites):
    assert set(cites(f"{INSPECT}_a4_p1")) == {f"{SAMPLE}_a2_p1", f"{SAMPLE}_a3_p1"}


def test_number_of_an_order_by_four_ministries(cites):
    assert f"{INSPECT}_a1" in cites(f"{ENFORCE}_a2_p1")
    assert set(cites(f"{ENFORCE}_a3_p1")) == {f"{INSPECT}_a2"}


def test_supplementary_paragraph_of_another_law(cites):
    """「見本法附則第二項」 is not this law's 附則."""
    assert f"{ACT}_asup-sp1-1_p2" in cites(f"{ENFORCE}_a5_p1")
    assert not [t for t in cites(f"{ENFORCE}_a5_p1") if t.startswith(ENFORCE)]


def test_words_read_into_another_law(cites):
    """「同条中「法第三条第一項」とあるのは」: 法, and a bare article number, as the quoted order uses them;
    「第七条」, which only its parent act has, is left out."""
    got = set(cites(f"{RULE}_a2_p1"))
    assert got == {f"{SAMPLE_ORDER}_a1", f"{SAMPLE}_a3_p1", f"{SAMPLE}_a3_p2", f"{SAMPLE_ORDER}_a2_p1",
                   f"{SAMPLE_ORDER}_a2_p2", f"{SAMPLE_ORDER}_a5"}


def test_numbered_rule(cites):
    assert set(cites(f"{NPA2}_a1_p1")) == {f"{NPA}_a2_p2", f"{NPA}_a3"}


def test_amended_act_itself(cites):
    """「改正後の法」 in an amending law's 附則 is the act it stands in; 「改正前の法」 has no text here."""
    assert set(cites(f"{ACT}_asup-sp2-2_p1")) == {f"{ACT}_a4_p2"}


def test_definition_in_another_copy_of_the_same_supplement(cites):
    """「新別見本法」 is defined in 附則第一条, printed only in the other amended act."""
    assert set(cites(f"{HOST}_asup-sp1-3_p1")) == {f"{HOST}_a2_p2"}


def test_lists_of_divisions_and_articles(cites):
    """A list of another law's chapters and articles stays with that law, until 「の規定並びに」."""
    assert set(cites(f"{LISTS}_a1_p1")) == {f"{SAMPLE}_a2_p2", f"{SAMPLE}_a3_p1", f"{SAMPLE}_a7"}
    assert set(cites(f"{LISTS}_a2_p1")) == {f"{SAMPLE}_a2", f"{LISTS}_a3", f"{LISTS}_a7"}


def test_law_named_as_a_whole_with_its_exceptions(cites):
    """「見本法（第二条第一項…を除く。）」: the articles in the parenthesis are that law's."""
    assert set(cites(f"{LISTS}_a3_p1")) == {f"{SAMPLE}_a2_p1", f"{SAMPLE}_a3", f"{SAMPLE}_a7", f"{LISTS}_a1"}
    got = cites(f"{LISTS}_a4_p1")
    assert set(got) == {f"{SAMPLE}_a3", f"{SAMPLE}_a2_p2"} and got[f"{SAMPLE}_a2_p2"]["version"] == "pre_amendment"
    assert set(cites(f"{LISTS}_a5_p1")) == {f"{LISTS}_a2"}


def test_items_listing_provisions_of_another_law(cites):
    assert set(cites(f"{LISTS}_a6_p1_i1")) == {f"{SAMPLE}_a2_p2", f"{SAMPLE}_a3"}
    assert set(cites(f"{LISTS}_a6_p1_i2")) == {f"{LISTS}_a7"}
