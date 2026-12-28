"""Whose article is a bare 「第N条」 in an amending law's 附則? (v3.8)

An amending law's 附則 sits inside the law it amended, and a bare 「第N条」 there is one of:

* ``"host"``     an article of the amended law, i.e. the law the 附則 is printed in:
                 「第十四条の改正規定」「第六十三条を第六十四条とする改正規定」「改正後の第七条」
* ``"amending"`` the amending law's own article, which is not in the corpus:
                 「第一条の規定による改正後の○○法」「第三条中○○法第五条の改正規定」
                 「第二条及び第三条の規定は、公布の日から施行する」
* ``"other"``    an article of another law amended by the same act:
                 「第三条中○○法第八条の改正規定、第十条の改正規定」
* ``None``       the wording does not settle it.

Only the wording decides; whether the amended law happens to have an article of that number does not.
"""
from __future__ import annotations

import re

from .numerals import kanji_to_int

_N = "[〇一二三四五六七八九十百千0-9０-９]+"
_LAWISH = r"(?:法律|法|令|規則|規程|基準|条例|告示)"

# One token of an enumeration: 「第三条、第五条から第七条まで並びに附則第二条」
_TOKEN = re.compile(
    rf"第{_N}(?:条|項|号|章|節|款|目|編|表)(?:[のノ]{_N}(?![条項号]))*"
    rf"|別(?:表|記|紙|図)(?:第{_N}号?)?(?:様式)?(?:第{_N}号?)?|第{_N}号様式|附則|同[条項号]|前[条項号]|次[条項号]|目次|題名"
    r"|の見出し|各号(?:列記以外の部分)?|ただし書|本文|前段|後段|から|まで|及び|並びに|又は|若しくは|、"
    r"|(?<=[条項号])の表|[イロハニホヘトチリヌ](?=[、及並又若からまで（])")
_TOKEN_BACK = re.compile(
    rf"(?:第{_N}(?:条|項|号)(?:[のノ]{_N})*|附則|同[条項号]|ただし書|から|まで|及び|並びに|又は|若しくは|、)$")

_BY_AMENDMENT = re.compile(r"(?:の規定)?〓?による(?:改正|廃止|改廃)|の規定〓?の施行")
_KAISEI = re.compile(r"の改正(?:規定|に係る|部分)")
_EDIT = re.compile(r"(?:の次に|の前に|に|を|とし|とする|の(?!規定)|中)[^。\n]*?改正規定")
_EDIT_PAST_RULE = re.compile(r"[^。\n]*?の規定[^。\n]*?改正規定")
_HEAD_HOST = re.compile(r"(?:改正[前後]の?|改正[前後]のこの(?:法律|政令|省令|規則|府令)|新|旧)$")
_THIS_ACT_EXCEPT = re.compile(r"この(?:法律|政令|省令|規則|府令|庁令|告示|命令|勅令|内閣府令)（$")
_IN_OTHER_LAW = re.compile(
    rf"中(?:第{_N}条|目次|題名|附則|別[表記紙図]|(?:第{_N}号)?様式|[^。、「」（）〓]{{2,60}}?{_LAWISH}〓?"
    rf"(?:の?第{_N}(?:[条編章節款]|号?様式|号書式)|の?目次|の?題名|の?附則|の?本則|の?別[表記紙図]|の?様式|の一部))")
_IN_FORCE = re.compile(r"の規定(?:並びに|及び|は|、|\n|$|（|を)|\n|$|を除く")
_GOVERNOR = re.compile(rf"第{_N}条(?:[のノ]{_N})*(?:（[^（）]*）)?中(?![「、。）])")
_GOVERNOR_NAME = re.compile(   # a title may hold 、 (「国会議員の歳費、旅費及び手当等に関する法律」)
    rf"[^「」（）。\n]{{1,80}}?{_LAWISH}(?=の?第{_N}(?:[条編章節款]|号?様式)|の?(?:目次|題名|附則|本則|別[表記紙図]|様式)|（|の一部|$)")
_GOVERNOR_BARE = re.compile(rf"第{_N}|目次|題名|附則|別[表記紙図]|様式")
_OWN_ARTICLE_AMENDS = re.compile(rf"(?<!附則)第{_N}条(?:の規定)?による改正[前後]")


def names_own_articles(text: str) -> bool:
    """True if the 附則 text shows that the amending law has articles (「第一条の規定による改正後の」)."""
    return "による改正" in text and bool(_OWN_ARTICLE_AMENDS.search(text))


def _close(text: str, i: int) -> int:
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "（":
            depth += 1
        elif text[j] == "）":
            depth -= 1
            if depth == 0:
                return j + 1
    return len(text)


def _open(text: str, i: int) -> int:
    """Start of the parenthetical that ends at i, or 0."""
    depth = 0
    for j in range(i - 1, -1, -1):
        if text[j] == "）":
            depth += 1
        elif text[j] == "（":
            depth -= 1
            if depth == 0:
                return j
    return 0


def _enum_end(text: str, p: int) -> int:
    while p < len(text):
        if text[p] == "（":
            p = _close(text, p)
            continue
        m = _TOKEN.match(text, p)
        if not m:
            break
        p = m.end()
    return p


def _enum_start(text: str, s: int) -> int:
    while s > 0:
        if text[s - 1] == "）":
            j = _open(text, s)
            if j == 0:
                break
            # A parenthetical inside the list, not a definition closing before it.
            if not _TOKEN_BACK.search(text[max(0, j - 24):j]):
                break
            s = j
            continue
        m = _TOKEN_BACK.search(text[max(0, s - 24):s])
        if not m:
            break
        s -= len(m[0])
    return s


def _sentence_start(text: str, i: int) -> int:
    """Start of the sentence (or line) i is in; a 。 or a line break inside an earlier （…） or 「…」
    does not end it."""
    depth = 0
    for j in range(i - 1, -1, -1):
        c = text[j]
        if c in "）」":
            depth += 1
        elif c in "（「" and depth:
            depth -= 1
        elif c in "。\n" and not depth:
            return j + 1
    return 0


def _blank(text: str) -> str:
    """text with every （…） and 「…」 replaced by one mark."""
    out, depth = [], 0
    for c in text:
        if c in "（「":
            depth += 1
            if depth == 1:
                out.append("〓")
        elif c in "）」" and depth:
            depth -= 1
        elif not depth:
            out.append(c)
    return "".join(out)


def _governor(text: str, start: int, head: int, title: str) -> str | None:
    """The law named by the last 「第N条中○○法」 before the list in its sentence:
    "self" (this law), "other", or None when there is no such phrase."""
    last = None
    for m in _GOVERNOR.finditer(text, start, head):
        if title and text.startswith(title, m.end()):
            last = title
        elif _GOVERNOR_BARE.match(text, m.end()):      # 「第二条中第五条の…」: the law named before, or this one
            last = last or "?"
        elif name := _GOVERNOR_NAME.match(text[:head], m.end()):
            last = name[0]
    if last is None:
        return None
    return "self" if last == "?" or last in title or title in last else "other"


def governor_name(text: str, span: tuple[int, int]) -> tuple[int, int] | None:
    """Where the law stands that 「第N条中○○法」 names for the list the citation at `span` is in, or None
    (v3.9)."""
    h = _enum_start(text, span[0])
    last = None
    for m in _GOVERNOR.finditer(text, _sentence_start(text, h), h):
        if not _GOVERNOR_BARE.match(text, m.end()):
            name = _GOVERNOR_NAME.match(text[:h], m.end())
            last = name.span() if name else last
    return last


_AMENDS_A_LAW = re.compile(rf"中(?![第同「])[^第、。（）〓]*{_LAWISH}")      # 「第一条中不動産登記規則第三条」, not 「第八十二条中第五号を」
_LISTED = re.compile(rf"(附則|本則)?第({_N})条((?:[のノ]{_N})*)")


def _mask(text: str) -> str:
    """text with what stands in （…） and 「…」 blanked, every place kept."""
    out, depth = [], 0
    for c in text:
        depth += c in "（「"
        out.append("〓" if depth else c)
        depth -= c in "）」" and depth > 0
    return "".join(out)


def _next_of_the_act(text: str, start: int, a: int) -> bool:
    """True if the article at `a` goes on with the amending law's own articles: 第二条 and 第三条 in 「第一条中
    不動産登記規則第三条の二の改正規定、第二条の改正規定、第三条の改正規定」. The articles of the law amended are
    listed in order, so a number that falls back to the one after the act's own last article is the act's (v3.9)."""
    before = _mask(text[start:a])
    if text.count("（", start, a) > text.count("）", start, a) or text.count("「", start, a) > text.count("」", start, a):
        return False
    masked, act, last, own = before + text[a:a + 40], None, None, False
    for m in _LISTED.finditer(masked):
        if m.start() > a - start:
            break
        if m[1]:
            own = False
            continue
        num = tuple(kanji_to_int(x) or 0 for x in re.split("[のノ]", m[2] + m[3]))
        before = masked[max(0, m.start() - 8):m.start()]
        if _AMENDS_A_LAW.match(masked, m.end()) and not re.search(rf"{_LAWISH}の?$|中$", before):
            act, last, own = num[0], (0,), True      # what follows is of the law it names
        elif act is None or re.search(rf"{_LAWISH}〓*の?$|中$", before):
            last, own = num, False
        elif len(num) == 1 and (num[0] > act if last is None else num[0] == act + 1 and num < last):
            act, last, own = num[0], None, True
        else:
            last, own = num, False
    return own


def article_owner(text: str, span: tuple[int, int], quotes: list[tuple[int, int]],
                  ext_spans: list[tuple[int, int]], has_articles: bool, title: str) -> str | None:
    """Owner of the bare 「第N条…」 at span; see the module docstring.

    quotes: 「…」 spans; ext_spans: spans of citations that name another law; has_articles: the
    amending law is known to have articles of its own (it amended several laws, or its 附則 says
    「第N条の規定による改正」); title: title of the law the 附則 is printed in.
    """
    a, b = span
    p = _enum_end(text, b)
    tail = text[p:p + 400]
    plain = _blank(tail)
    if _BY_AMENDMENT.match(plain) or _BY_AMENDMENT.match(_blank(text[b:b + 400])):
        return "amending"
    h = _enum_start(text, a)
    head = text[max(0, h - 24):h]
    if _HEAD_HOST.search(head):
        return "host"
    if any(x < a < y for x, y in quotes):
        return None
    if _THIS_ACT_EXCEPT.search(head) and tail.startswith("を除く"):
        return "amending"
    if tail.startswith("のうち"):      # 「第十九条のうち農林中央金庫法第五十八条中…」 = 第十九条中
        p, tail, plain = p + 2, "中" + tail[3:], "中" + plain[3:]
    if tail.startswith("中"):
        q = p + 1
        if q < len(text) and text[q] not in "「（" and any(q - 1 <= s <= q + 1 for s, _ in ext_spans):
            return "amending"
        if _IN_OTHER_LAW.match(plain) or (title and tail.startswith(title, 1)):
            return "amending"
    start = _sentence_start(text, h)
    if has_articles and "中" in text[start:a] and _next_of_the_act(text, start, a):
        return "amending"
    if _KAISEI.match(tail) or (_EDIT.match(plain) and not _EDIT_PAST_RULE.match(plain)):
        return "other" if _governor(text, start, h, title) == "other" else "host"
    if has_articles and _IN_FORCE.match(tail):
        sentence = re.split(r"[。\n]", _blank(text[start:]), maxsplit=1)[0]
        if "施行する" in sentence or re.search(r"(?:規定|条|項)〓?$", sentence):
            return "amending"
    return None
