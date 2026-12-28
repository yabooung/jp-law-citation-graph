"""Tables of a provision, read as sentences (v3.9).

「次の表の上欄に掲げる会社法の規定中同表の中欄に掲げる字句は、それぞれ同表の下欄に掲げる字句とする。」 followed by the
row 「第十条 | 前条 | 商工会議所法第九条」 says 「会社法第十条中「前条」とあるのは「商工会議所法第九条」とする」. The
citation rules know how to read that sentence, so each row is handed to them in this form: a
``View`` is such a text, with the place in the node's text each of its characters came from.
Words added to make the sentence (「会社法」, 「中「」) have no place, and citations found only there
are dropped.

* ``plain_view``   the text without its tables. The row labels of a table named in it are set in
                   quotation marks: 「第六条の表第二十条の項中「A」」 → 「第六条の表中「第二十条の項」中「A」」.
* ``read_tables``  one view per row. Which column holds the provision, the words replaced, and the
                   new words is read from the sentence before the table or from its first row.
"""
from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, field

from .law_names import is_word_not_law
from .numerals import NUMERAL_RE

_N = NUMERAL_RE


@dataclass
class View:
    text: str = ""
    # (start in view, end in view, start in the node's text), in order
    pieces: list[tuple[int, int, int]] = field(default_factory=list)
    start: int = 0                              # citations that begin before it are only context
    labels: list[tuple[int, int]] = field(default_factory=list)     # row labels set in 「」
    law: tuple[int, int] | None = None          # words naming the law of the bare articles after them
    row: bool = False
    guessed: tuple[int, int] | None = None      # the provision cell, when only the words replaced tell its law

    def add(self, text: str, at: int | None = None) -> None:
        """Append `text`, which stands at `at` in the node's text, or is made up (None)."""
        if at is not None and text:
            self.pieces.append((len(self.text), len(self.text) + len(text), at))
        self.text += text

    def place(self, pos: int) -> int:
        """Where `pos` stands in the node's text; for made-up words, where the text before them ends."""
        i = bisect_right(self.pieces, (pos, 1 << 60, 0)) - 1
        if i < 0:
            return 0
        a, b, at = self.pieces[i]
        return at + min(pos, b) - a

    def span(self, s: int, e: int) -> tuple[int, int] | None:
        """The part of view[s:e] that stands in the node's text, or None. Of a citation written in
        two cells (law | article), the part in the last one."""
        i = bisect_right(self.pieces, (e - 1, 1 << 60, 0)) - 1
        if i < 0:
            return None
        a, b, at = self.pieces[i]
        if e > b:
            return None
        while i > 0 and s < a and self.pieces[i - 1][1] == a and self.pieces[i - 1][2] + a - self.pieces[i - 1][0] == at:
            i -= 1                              # the next piece goes on where this one ends
            a, _, at = self.pieces[i]
        s = max(s, a)
        return (at + s - a, at + e - a)


# ---------- the text without its tables ----------
_LABEL = re.compile(
    rf"(?<=の表)(?P<label>(?=[^「」。\n]{{0,200}}?第{_N}条)[^「」。、\n（）]{{2,160}}?の項)(?=(?:（[^（）]*）)?(?:中|の改正規定|の規定|に|を|及び|、|の次))")


def plain_view(text: str, tables: list[tuple[int, int]]) -> View:
    v = View()
    pos = 0
    for a, b in [*sorted(tables), (len(text), len(text))]:
        for m in _LABEL.finditer(text, pos, a):
            v.add(text[pos:m.start("label")], pos)
            v.add("中「")
            s = len(v.text)
            v.add(m.group("label"), m.start("label"))
            v.labels.append((s, len(v.text)))
            v.add("」")
            pos = m.end("label")
        v.add(text[pos:a], pos)
        pos = b
    return v


# ---------- columns ----------
_WHICH = {"上": 0, "中": 1, "左": 0, "一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5}
_COLUMN = re.compile(
    r"(?P<col>上欄|中欄|下欄|左欄|右欄|上段|中段|下段|左の欄|右の欄|第[一二三四五六]欄|第[一二三四五六]の欄|同欄)に(?:掲げる|定める|規定する)"
    r"(?P<rest>(?:(?!同表|次の表|[上中下左右]欄|第[一二三四五六]欄)[^、。\n]){0,90})")
_LAWS = re.compile(r"(?:それぞれ|当該|これらの)?(?:法令|法律|政令|[省府]令|[^のにをが]{1,8}省令|命令|規則)(?:の|$)")
_PAREN = re.compile(r"（[^（）]*）")
_READS = re.compile(r"字句|読み?替え")
# column titles: 「法の規定中読み替える規定 | 読み替えられる字句 | 読み替える字句」
_TITLE = re.compile(r"読み?替え|字句|規定")
_TITLE_P = re.compile(r"規定|条項|箇所|条文|条名|読み?替える(?:べき)?(?:法|令|規則)$")


def _blank_parens(text: str) -> str:
    """`text` with every parenthetical removed."""
    old = None
    while old != text:
        old, text = text, _PAREN.sub("", text)
    return text


@dataclass
class Columns:
    kind: str                       # "reading" (字句 replaced), or "other"
    law: int | None = None          # column naming the law
    at: int | None = None           # column naming the provision
    old: int | None = None          # the words replaced
    new: tuple[int, ...] = ()       # the words put in their place
    of: str = ""                    # the law or provision the articles of column `at` belong to
    lead: str = ""                  # 「同項第二号イ中「百分の六十」とあるのは」, 「附則第一条第四号中」
    header: bool = False            # the first row holds column titles
    guessed: bool = False           # `of` was found by the words replaced, not read


def columns(head: str, rows: list[list[str]]) -> Columns:
    """What the columns of a table hold, from the text before it and its first row."""
    width = max((len(r) for r in rows), default=0)
    first = rows[0] if rows else []
    titles = " ".join(first)
    named = [c for c in first if re.fullmatch(r"第[一二三四五六]欄|[上中下]欄", c)]
    header = bool(named) and len(named) == len([c for c in first if c])
    # 「備考　この表の下欄の用語の意義及び字句の意味は…」 (地方自治法別表第一) tells nothing of the columns
    sentence = re.sub(r"[^。\n]*字句の意味[^。\n]*", "", _blank_parens(head[-3000:]))
    if "表" in sentence and not re.search(r"表の[^、。]*字句|次の表", sentence[-400:]):
        sentence = sentence[-400:]
    roles: dict[int, str] = {}
    of = ""
    last = None
    for m in _COLUMN.finditer(sentence):
        c = m.group("col")
        i = last if c == "同欄" else width - 1 if c[0] in "下右" else _WHICH.get(c[1] if c[0] == "第" else c[0])
        if i is None or i >= width:
            continue
        last = i
        what, kind, _ = re.match(r"(.*?)(規定|条項|字句|$)(.*)", m.group("rest")).groups()
        role = ("W" if kind == "字句" else ("P" if _PROVISIONS_OF.fullmatch(what) else "") if kind
                else "L" if _LAWS.match(what) else "")
        if not role or roles.get(i) == "W":
            continue
        roles[i] = role
        if role == "P" and not of:
            of = re.sub(r"(?:の改正|の|中)$", "", what)
            if not of:          # 「災害対策基本法施行令の次の表の上欄に掲げる規定」, 「旧ガス事業法の規定のうち次の表の…」
                before = re.search(r"([^、。「」]{2,80}?)(?:の規定)?の(?:うち、?)?(?:次|同)の?表の$", sentence[:m.start()])
                of = before.group(1) if before and _LAW_WORDS.search(before.group(1)) else ""
    short = [_blank_parens(c) for c in first]
    if len(rows) > 1 and not header and len([c for c in short if _TITLE.search(c)]) >= 2 \
            and any("字句" in c and "読" in c for c in short) and all(len(c) <= 45 and "。" not in c for c in short):
        roles = {i: "P" if _TITLE_P.search(c) else "W" if _READS.search(c) else "" for i, c in enumerate(short) if c}
        p = next((short[i] for i in roles if roles[i] == "P"), "")
        m = re.match(r"^(?:読み?替え(?:る|られる)(?:べき)?|読み?替えて適用する|準用する|適用する|読替えに係る)?(?P<of>.*?)"
                     r"(?:の規定|の条項|規定|条項|の箇所|箇所|の条文|の条名|$)", p)
        of = (re.sub(r"(?:の|中)$", "", m.group("of")) if m else "") or of
        header = True
    if not of and header:       # 「法第十七条第四項の場合における同条第九項の規定による法の規定の適用についての技術的読替えは、次の表のとおり」
        m = _APPLIED.search(sentence[-300:])
        of = m.group("of") if m else ""
    words = sorted(i for i, r in roles.items() if r == "W")
    at = next((i for i in sorted(roles) if roles[i] == "P" and (not words or i < words[0])), None)
    law = next((i for i in sorted(roles) if roles[i] == "L" and (at is None or i < at)), None)
    if at is None and law is not None and words and words[0] == law + 1:
        at, law = law, None         # 「上欄に掲げる規則…中欄に掲げる字句」: the column holds provisions
    out = Columns("other", law, at, of=_law_words(of), header=header)
    if not words and not (at is not None and _READS.search(sentence[-300:])):
        return out
    if not words:
        words = [i for i in range(at + 1, width)]
    if at is None and words and words[0] > 0 and width - words[0] >= 2 and header:
        at = words[0] - 1
    out.kind, out.at = "reading", at
    lead = ""
    if at is None or len(words) == 1:
        m = re.search(r"([^、。「」]{1,120}中「[^「」]*」とあるのは)、?(?:それぞれ|、)*(?:同|次の)表の", head)
        n = re.search(r"([^、。「」]{1,120}?)(?:の規定)?中(?:、)?(?:同|次の)表の", head)
        lead = m.group(1) if m else (n.group(1) + "中" if n and at is None and "欄" not in n.group(1) else "")
    if len(words) == 1 and at is not None and width - at >= 3:
        words = [i for i in range(at + 1, width)]       # only one of the two 字句 columns is named
    if len(words) >= 2:
        out.old, out.new = words[0], tuple(words[1:])
    else:
        out.new = tuple(words)
    out.lead = lead
    return out


_APPLIED = re.compile(
    r"(?:による|における|に規定する|により|について|場合の|、|。|\n|^)(?P<of>(?:(?!による|における|により|について)[^、。\n第]){0,60}(?:法律?|令|規則|基準))の規定"
    r"(?:の適用)?(?:について(?:の|は)|に(?:係る|関する))[^。\n]{0,40}(?:読み?替え|次の表)[^。\n]{0,60}[。\s]*$")
# 「規定」, 「これらの規定」, 「同条の規定」, 「平成十四年改正後の地方税法の規定」, not 「期間における第十五条の規定」
_PROVISIONS_OF = re.compile(
    r"(?!.*(?:における|について|に関する|に係る|期間|区分|場合|する者|者の|額[をにの]))(?:.*(?:[法律令則程準例]|[条項号](?:の[一二三四五六七八九十]+)*)の?(?:各|改正)?|(?:これら|同表|当該|それぞれ|次)?の?|他の|各|.*(?:読み?替える(?:べき)?))")
_LAW_WORDS = re.compile(r"(?:法律?|令|規則|細則|規程|基準|省令|府令|条例|規定|[条項号](?:の[一二三四五六七八九十]+)*|改正法|準則)$")
_LOCATOR_END = re.compile(r"([条項号])(?:の[一二三四五六七八九十]+)*$")


def _law_words(of: str) -> str:
    """The words of 「上欄に掲げる…の規定」 that name a law or a provision, or ""."""
    of = re.sub(r"^(?:それぞれ|当該|読み?替える(?:べき)?)", "", of).strip()
    of = re.sub(r"の規定$", "", of)
    if re.search(r"欄に(?:掲げる|定める|規定する)", of) or re.fullmatch(r"(?:これらの?|同表の.*|当該|他の|各|次の)?(?:規定|法令|法律|政令|省令|命令)?", of):
        return ""
    return of if _LAW_WORDS.search(of) else ""


# ---------- rows ----------
def grid(text: str, table: tuple[int, int]) -> list[list[tuple[str, int]]]:
    """Rows of (cell, where it starts in `text`)."""
    rows, pos = [], table[0]
    for line in text[table[0]:table[1]].split("\n"):
        row, at = [], pos
        for cell in line.split("\t"):
            row.append((cell, at))
            at += len(cell) + 1
        rows.append(row)
        pos += len(line) + 1
    return rows


_CITES = re.compile(r"[条項号]|別表|様式|書式|別記|別図|[付附]録|法|令|規則")
_ARTICLE = re.compile(rf"(?:附則)?第{_N}条(?:の{_N})*")
_BARE_START = re.compile(rf"(?:[一二三四五六七八九十〇]+\u3000)?(?P<loc>(?:附則)?第{_N}(?P<unit>条|項|号)|附則別表|別表|本則|目次)")
_RELATIVE_START = re.compile(r"(?:[一二三四五六七八九十]+\u3000)?(?:同|前|次)[条項号]")
_NUMBERED_LAW = re.compile(
    r"(?:[一二三四五六七八九十〇百]+\u3000)?[^、。（）「」\u3000]{2,80}(?:法律?|令|則|規程|基準|件|勅令)（(?:明治|大正|昭和|平成|令和)[^（）]*第[^（）]*号[^（）]*）")


def read_tables(text: str, tables: list[tuple[int, int]], head_of=None, law_of=None, is_law=None, rows_law=None):
    """Yield a View for each row that may hold a citation. `head_of` gives the sentence that says how
    to read an annex; `law_of(article)` the words naming the law of an article cited in the text
    before the table (「法第三十条から第四十条までの規定…上欄に掲げる規定中」: 第三十五条 → its law), "" for this
    law, or None. `is_law(words)` tells a law name the corpus knows. `rows_law(rows)` gives, for the
    provisions and the words replaced in each row, the law that has those words there, or None."""
    plain, pos = "", 0
    heads = []
    for a, b in sorted(tables):
        plain += text[pos:a]
        heads.append(plain.rstrip("\n"))
        pos = b
    for table, before in zip(sorted(tables), heads):
        rows = grid(text, table)
        cols = columns(before + ("" if not head_of else "\n" + head_of), [[c for c, _ in r] for r in rows])
        before = before[-2500:] if len(before) > 6000 else before
        if before and not before.endswith("。"):
            before += "。"
        if cols.header and rows:
            yield from _whole_row(View(), before, "", rows[0], cols, None)
            rows = rows[1:]
        if cols.kind == "reading" and cols.law is None and cols.at and is_law:
            # 「国税徴収法 | 第百四十条 | …」 though the sentence does not speak of the first column
            left = [_LEAD_NUMBER.sub("", r[cols.at - 1][0]) for r in rows if len(r) > cols.at and r[cols.at - 1][0]]
            if left and all(_NUMBERED_LAW.fullmatch(c) or _LAW_CELL.fullmatch(c) and is_law(c) for c in left):
                cols.law = cols.at - 1
        same = re.match(r"同(?:法|令|規則|省令|府令)$", cols.of)
        if same:            # 「道路法施行令…上欄に掲げる同令の規定中…高速自動車国道法施行令第十三条」: 同令 as it stands in the sentence
            at = [m.start() for m in re.finditer(rf"欄に(?:掲げる|定める|規定する){cols.of}", before)]
            if at:
                before += "\n" + before[max(0, at[-1] - 400):at[-1]].rsplit("。", 1)[-1]
        if rows_law and cols.kind == "reading" and None not in (cols.at, cols.old) and cols.law is None and not cols.of:
            cols.of = rows_law(_provisions_and_words(rows, cols)) or ""
            cols.guessed = bool(cols.of)
        maker = _reading_rows if cols.kind == "reading" else _other_rows
        yield from maker(before, rows, cols, law_of, is_law)


def _provisions_and_words(rows, cols: Columns) -> list[tuple[str, str]]:
    """(provisions, words replaced in them) of the rows whose first column names articles of no law."""
    out, at = [], ""
    for row in rows:
        row = _in_order(row, cols)
        cell = lambda i: row[i][0] if i < len(row) else ""
        at = cell(cols.at) or at
        if cell(cols.old) and _BARE_START.match(at) and not _law_inside(at):
            out.append((at, cell(cols.old)))
    return out


def _words(cell: str) -> str:
    """The cell as quoted words: unmatched quotation marks would open a quotation of their own."""
    depth = 0
    for ch in cell:
        depth += (ch == "「") - (ch == "」")
        if depth < 0:
            break
    return cell if depth == 0 else cell.replace("「", "『").replace("」", "』")


def _of(cell: str, cols: Columns, law_of) -> str:
    """Words to put before the provision in `cell`: the law named by the head of the table."""
    m = _BARE_START.match(cell)
    if not m:
        return ""
    if cols.of:
        if len(cols.of) > 2 and re.search(rf"において(?:読み替えて)?準用する{re.escape(cols.of)}", cell):
            return ""       # 「第四十三条において準用する独立行政法人通則法第五十条の四」: article 43 is not that law's
        end = _LOCATOR_END.search(cols.of)
        if end:
            return cols.of if m.group("unit") and "条項号".index(m.group("unit")) > "条項号".index(end.group(1)) else ""
        return cols.of
    art = _ARTICLE.match(m.group("loc") and cell[m.start("loc"):])
    return (law_of(art.group(0)) or "") if art and law_of else ""


def _in_order(row, cols: Columns):
    """The row with its cells moved to the columns of the roles, for a table whose cells span an uneven
    number of columns: the cells that are written, in order."""
    used = [i for i in (cols.law, cols.at, cols.old, *cols.new) if i is not None]
    written = [c for c in row if c[0]]
    if len(row) <= max(used) + 1 and all(row[i][0] or i == 0 for i in used if i < len(row)) or len(written) > len(used):
        return row
    out = [("", 0)] * (max(used) + 1)
    if len(written) < len(used):
        if row[0][0] or len(written) < 2:
            return row
        used = used[len(used) - len(written):]
    for i, c in zip(used, written):
        out[i] = c
    return out


def _cut(at: str) -> str:
    """The provision named in a cell without what follows its last locator (「…の表備考」, 「見出し」)."""
    depth, end = 0, 0
    for m in re.finditer(rf"[（）]|[条項号](?:の{_N})*[イロハニホヘトチリヌ]?", at):
        if m.group(0) in "（）":
            depth += 1 if m.group(0) == "（" else -1
        elif depth == 0:
            end = m.end()
    if not end or re.search(r"別表|様式|附則", at[end:]):
        return at
    if at[end:end + 1] == "（":
        for i in range(end, len(at)):
            depth += (at[i] == "（") - (at[i] == "）")
            if depth == 0:
                return at[:i + 1]
    return at[:end]


def _reading_rows(before: str, rows, cols: Columns, law_of, is_law=None):
    law = at = old = ""
    seen: list[str] = []            # provisions of the rows above, for 同条/同項
    told: list[str] = []            # new words of the rows above that name a law, for a 同法 in those of this row
    wide = max((len(r) for r in rows), default=0) > len([i for i in (cols.law, cols.at, cols.old, *cols.new) if i is not None])
    for row in rows:
        if wide:
            row = _in_order(row, cols)
        cell = lambda i: row[i] if i is not None and i < len(row) else ("", 0)
        (law_c, law_at), (at_c, at_at), (old_c, old_at) = cell(cols.law), cell(cols.at), cell(cols.old)
        if law_c:
            law, seen = law_c, []
        if at_c:
            at = at_c
        if old_c or at_c:
            old = old_c or old
        news = [cell(i) for i in cols.new]
        if not any(_CITES.search(c) for c in (at_c, old_c, *(n for n, _ in news))) and not at_c:
            continue
        v = View(row=True)
        v.add(before + "\n")
        if told and any(re.match(r"[^法令則]{0,400}同[法令規省府]", n) for n, _ in news):
            v.add("".join(f"「{_words(n)}」と、" for n in told[-2:]) + "\n")
        told += [n[:600] for n, _ in news if re.search(rf"(?<!同)(?:法|令|規則)(?:（[^（）]*）)?(?:附則)?第{_N}条", n)]
        if cols.lead and cols.at is None:
            v.start = len(v.text)
            v.add(cols.lead)
        elif cols.at is not None:
            if _RELATIVE_START.match(at) and seen:
                v.add("\n".join(seen[-6:]) + "\n")
            # 「第一号」, 「第二項」 alone after a row of 「第三条第一項…」 need no help: read as written
            v.start = len(v.text)
            base, label = at, ""
            m = re.match(rf"(?P<base>.*?の表)(?P<label>(?=.*第{_N}条|.*[法令則]).+?の項)", at)
            if m:
                base, label = m.group("base"), m.group("label")
            else:
                base = _cut(at)
            own_law = law if law and not _law_inside(base) else ""
            if own_law:
                if law_c:
                    v.add(law, law_at)
                else:
                    v.add(law)
            else:
                v.add(_of(at, cols, law_of))
            whole = v.text[v.start:]
            if cols.guessed and whole:
                v.guessed = (len(v.text), len(v.text) + len(base))
            if at_c:
                v.add(base, at_at)
            else:
                v.add(base)
            if not re.match(r"(?:[一二三四五六七八九十]+\u3000)?同[条項号]", at):
                seen = [whole + base]
            else:
                seen.append(whole + base)
            v.add("中")
            if label:
                v.add("「")
                s = len(v.text)
                v.add(label, at_at + len(base)) if at_c else v.add(label)
                v.labels.append((s, len(v.text)))
                v.add("」中")
        else:
            v.start = len(v.text)
        if cols.old is not None:
            v.add("「")
            v.add(_words(old), old_at if old_c else None)
            v.add("」とあるのは")
        elif cols.at is not None:
            v.add(cols.lead[cols.lead.rfind("中「") + 1:] if "中「" in cols.lead else "「」とあるのは")
        for k, (new, new_at) in enumerate(news):
            if new:
                v.add(("、" if k else "") + "「")
                v.add(_words(new), new_at)
                v.add("」と")
        v.add("する。")
        yield v
        # further columns (備考, 区分) are read as they stand
        used = {cols.law, cols.at, cols.old, *cols.new}
        rest = [(c, p) for i, (c, p) in enumerate(row) if i not in used and _CITES.search(c)]
        for c, p in rest:
            w = View(row=True)
            w.add(before + "\n")
            w.start = len(w.text)
            w.add(c, p)
            yield w


def _law_inside(cell: str) -> bool:
    """True if `cell` itself names a law before its first article."""
    m = re.search(rf"第{_N}[条項号]", cell)
    return bool(re.search(r"(?:法律?|令|規則|規程|基準)(?:（[^（）]*）)?(?:附則)?$", cell[:m.start()] if m else cell))


RULE_CELL = re.compile(r"(?:人事院)?規則([一二三四五六七八九十〇]+[―－ー‐−][一二三四五六七八九十〇]+)(?:（[^（）]*(?:（[^（）]*）[^（）]*)*）)?")   # 「規則一一―八（職員の定年）」
_LEAD_NUMBER = re.compile(r"^[一二三四五六七八九十〇百]+(?:の[一二三四五六七八九十]+)*\u3000")
_SHORT_LAW_CELL = re.compile(r"[一-鿿々ァ-ヶー]{0,14}(?:法|令|規則)")
_LAW_CELL = re.compile(r"[^。「」\u3000]{2,80}?(?:法律?|令|則|規程|基準|件|準則)(?:（[^（）]*(?:（[^（）]*）[^（）]*)*）)?")


def _other_rows(before: str, rows, cols: Columns, law_of, is_law=None):
    above: list[tuple[str, int]] = []
    law = ""                # the law a cell names by itself, for the articles in the cells after it
    law_col = None

    def names_law(i: int, c: str, row) -> bool:
        if RULE_CELL.fullmatch(c):
            return True
        if _SHORT_LAW_CELL.fullmatch(c) and not is_word_not_law(c) and _ARTICLE.match(row[i + 1][0] if i + 1 < len(row) else ""):
            return True         # 「法 | 第五十五条第二項の提示の文書」
        if not c or not _LAW_CELL.fullmatch(_LEAD_NUMBER.sub("", c)):
            return False
        # by its number, by its column, or because the corpus knows the name
        return bool(_NUMBERED_LAW.fullmatch(c)) or i in (cols.law, law_col) or bool(is_law and is_law(c))

    for row in rows:
        named = next(((i, c, p) for i, (c, p) in enumerate(row) if names_law(i, c, row)), None)
        if named:
            law_col, law = named[0], named[1]
        elif law_col is not None and row[law_col:law_col + 1] and row[law_col][0]:
            law = ""        # another entry in that column
        if any(_CITES.search(c) for c, _ in row):
            yield from _whole_row(View(), before, "\n".join(c for c, _ in above if c), row, cols, law_of,
                                  law if law and not named else "", law_col if named else None)
        above = [*above, *row][-12:]


def _whole_row(v: View, before: str, above: str, row, cols: Columns, law_of, law: str = "", law_col=None):
    v.row = True
    if before:
        v.add(before + "\n")
    if above:
        v.add(above[-1500:] + "\n")
    v.start = len(v.text)
    if law:
        v.law = (len(v.text), len(v.text) + len(law))
        v.start += len(law) + 1
        v.add(law + "\n")
    for i, (c, p) in enumerate(row):
        if not c:
            continue
        if i == cols.at and cols.of and _BARE_START.match(c):
            v.add(_of(c, cols, law_of))
        s = len(v.text)
        v.add(c, p)
        if i == law_col:
            v.law = (s, len(v.text))
        v.add("\n")
    yield v


def quoted_cells(text: str, tables: list[tuple[int, int]], head_of: str | None = None) -> list[tuple[int, int]]:
    """Places in `text` of the cells that hold words replaced and words put in their place."""
    out, plain, pos = [], "", 0
    for a, b in sorted(tables):
        plain += text[pos:a]
        pos = b
        rows = grid(text, (a, b))
        cols = columns(plain + ("\n" + head_of if head_of else ""), [[c for c, _ in r] for r in rows])
        if cols.kind != "reading":
            continue
        for row in rows[1 if cols.header else 0:]:
            out += [(row[i][1], row[i][1] + len(row[i][0])) for i in (cols.old, *cols.new)
                    if i is not None and i < len(row) and row[i][0]]
    return out
