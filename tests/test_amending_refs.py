"""Bare 「第N条」 in an amending law's 附則: whose article is it? (v3.8)"""
import pytest

from jlawcite.amending_refs import article_owner, names_own_articles
from jlawcite.citation import extract_external
from jlawcite.pipeline.ingest_full import _quote_spans

TITLE = "道路運送法"


def owner(marked: str, has_articles: bool = True, title: str = TITLE) -> str | None:
    """marked: text with the citation between ⟦ ⟧."""
    a = marked.index("⟦")
    b = marked.index("⟧") - 1
    text = marked.replace("⟦", "").replace("⟧", "")
    return article_owner(text, (a, b), _quote_spans(text), [e.span for e in extract_external(text)[0]],
                         has_articles, title)


@pytest.mark.parametrize("text", [
    "ただし、⟦第十四条第十五号⟧の改正規定は、同年十月一日から施行する。",
    "ただし、第十八条及び⟦第十九条の九⟧の改正規定は、平成七年一月十五日から施行する。",
    "第十条から第十条の三まで、⟦第七十二条⟧から第七十六条まで及び第七十八条の改正規定",
    "目次の改正規定、⟦第二十七条⟧に一項を加える改正規定、第二十七条の次に一条を加える改正規定",
    "ただし、第六十三条を⟦第六十四条⟧とする改正規定は、公布の日から施行する。",
    "⟦第九十六条第五項⟧の改正規定（「第九十条第三項」を改める部分に限る。）",
    "前条第二項の規定は、平成三年度における改正後の⟦第七十二条⟧の規定による調整交付金について準用する。",
    "改正後の第五条第二号並びに⟦第十条第二項⟧及び第三項の規定は、施行の日以後の行為について適用する。",
    "第二条中道路運送法第三条の改正規定及び⟦第八条⟧の改正規定",
    "この府令のうち第二条の二、⟦第九条第二項⟧、別表第一号及び別表第二号の改正規定は、昭和三十二年四月一日から施行する。",
])
def test_article_of_the_amended_law(text):
    assert owner(text) == "host"


@pytest.mark.parametrize("text", [
    "⟦第一条⟧の規定による改正後の外国為替管理令第十八条第一項の規定は、適用しない。",
    "この省令の施行の際現にある⟦第一条⟧による改正前の様式による用紙",
    "ただし、⟦第一条⟧中国民年金法第五十八条の改正規定は、公布の日から施行する。",
    "⟦第二条⟧中第五条の改正規定及び附則第三条の規定",
    "この法律（第二条及び⟦第三条⟧を除く。）は、平成十三年一月六日から施行する。",
    "ただし、⟦第二条⟧、第四条及び第七条の規定は、平成八年一月一日から施行する。",
    "⟦第三条⟧及び附則第五条の規定\n公布の日から起算して二年を超えない範囲内において政令で定める日",
    "第十二条、⟦第三十六条⟧及び第三十七条の規定、第四十二条中旅券法第三条の改正規定",
    "⟦第十条⟧の規定（旅券法第二十三条の改正規定に係る部分を除く。）\n公布の日",
    "⟦第一条⟧の規定（前条第三号に掲げる改正規定に限る。）による改正後の旅券法",
    "ただし、⟦第一条⟧中職業能力開発促進法（以下「能開法」という。）の目次の改正規定は、公布の日から施行する。",
    "第二条中歯科医師法施行規則第三号書式の改正規定、⟦第三条⟧中歯科技工士法施行規則第二号様式の改正規定",
    "⟦第一条⟧中別表東京都の部の改正規定\n平成十九年九月十日",
    "⟦第十九条⟧のうち農林中央金庫法第五十八条中第五項を第六項とする改正規定",
    "第三条中旅券法第八条の改正規定（次号に掲げる部分を除く。）、⟦第十九条⟧の規定、第二十五条中旅券法の改正規定並びに附則第二条の規定\n公布の日",
])
def test_article_of_the_amending_law(text):
    assert owner(text) == "amending"


def test_article_of_another_amended_law():
    assert owner("第三条中旅券法第八条の改正規定及び⟦第十条⟧の改正規定") == "other"
    assert owner("第三条中旅券法第八条の改正規定（「三年」を改める部分に限る。）及び⟦第十条⟧の改正規定") == "other"


@pytest.mark.parametrize("text", [
    "同条中「第百四条第三項」とあり、及び「⟦第百四条第四項⟧」とあるのは「第百十一条」とする。",
    "入国警備官の在職は、⟦第二条第一項第五号⟧の入国警備官の在職とみなす。",
    "⟦第十条第二項⟧の規定は、昭和四十一年分以後の所得税について適用する。",
])
def test_wording_that_does_not_settle_it(text):
    assert owner(text) is None


def test_commencement_list_needs_an_amending_law_with_articles():
    text = "ただし、⟦第六条⟧の規定は、昭和二十七年五月一日から施行する。"
    assert owner(text, has_articles=True) == "amending"
    assert owner(text, has_articles=False) is None


def test_names_own_articles():
    assert names_own_articles("第一条の規定による改正後の旅券法")
    assert not names_own_articles("附則第一条の規定による改正後の旅券法")
    assert not names_own_articles("この法律による改正後の旅券法第三条")
