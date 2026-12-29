"""The last look at the citations left without a target (v3.10).

The rules of `ingest_full` read a citation where it stands. This stage reads the ones they left with the
finished graph at hand: what the provision being amended cites, what the same 附則 printed in another law was
linked to, what the other rows of the table are. It only adds links: none that is there is changed, and a
citation is linked only if the evidence points to one provision. Links with a confidence below 0.8 are no
evidence (a citation that has one counts as not linked) except in `other_copy` and `same_in_law`, where the
citation itself was linked before.

The links get confidence 0.65: 182 of 200 were right in the blind check, under the 95% set for new rules. A
link of `other_copy` gets no more than the link it is copied from has, and what is listed after it no more than it.

The kinds of evidence, as `extracted_from` gives them:

    LEFTOVER/quoted_article     「第三十九条第二項の改正規定（「第五条」を…」: the law whose 第五条 第三十九条 cites
    LEFTOVER/quoted_list        「第三号」 in the same quotation, listed after a linked citation
    LEFTOVER/annex_row          「別表第一海岸法の項の改正規定（「第五条」を…」: an article of the act the row is about
    LEFTOVER/other_copy         the same 附則 printed in the law it amends, where the citation is linked
    LEFTOVER/name               a name with words of the sentence before it (「…順次法」), or used elsewhere in the law;
                                「同命令」 in a list of amended provisions
    LEFTOVER/next_cell          「法第五条｜漁業法第五条」 in a table of readings
    LEFTOVER/row_label          「第六条の表第二十条の項」: what the row of that table was linked to
    LEFTOVER/list               the articles listed after a linked one of another law
    LEFTOVER/applied            「○○法第九条において準用する第七条」
    LEFTOVER/part               「所得税法施行令第二編第一章及び第百六十七条の七」
    LEFTOVER/bracket            「第七十条に五項を加える改正規定（第十項に係る部分」
    LEFTOVER/main_item          an item of a law without articles
    LEFTOVER/same_in_law        an article the law does not have and always cites of one other law
"""
from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from functools import lru_cache

from jlawcite.numerals import kanji_to_int
from jlawcite.pipeline.ingest_full import _AMENDED_TITLES, _LAW_BETWEEN, _quote_spans, _same_level

_N = "[〇一二三四五六七八九十百千０-９]+"
_ART = rf"第{_N}条(?:[のノ]{_N})*"
_NODE = re.compile(r"([^_]+)(?:_a(?:sup-(sp\d+)-)?([\d-]+)?(?:_p(\d+))?(?:_i(.+))?)?$")
_INNER = re.compile(r"「[^「」]*」")
_BRACKET = re.compile(r"（[^（）]*）")
_LOCATOR = re.compile(rf"第({_N})(項|号)((?:の{_N})*)$")
_END_OF_CITATION = re.compile(
    rf"(附則)?第({_N})条((?:[のノ]{_N})*)(?:第({_N})項)?(?:第({_N})号((?:の{_N})*))?$")
# what may stand between two provisions of one list
_NESTED = r"（[^（「」]*?(?:（[^（）「」]*(?:（[^（）「」]*）[^（）「」]*)*）[^（）「」]*)*）"
_LISTED = re.compile(
    rf"(?:、|及び|並びに|又は|若しくは|から|まで|及ビ|又ハ|並ニ|若ハ|乃至|[イロハニホヘトチリヌルヲワ](?![ァ-ヶ])|（[０-９]+）"
    rf"|前段|後段|本文|ただし書|各号|\s|{_NESTED}|第{_N}号(?:の{_N})*|第{_N}項(?:の{_N})*|同[条項]|の規定)+$")
_LISTED_LOCATORS = re.compile(
    rf"(?:、|及び|並びに|又は|若しくは|から|まで|[イロハニホヘトチリヌ](?![ァ-ヶ])|前段|後段|本文|ただし書|各号|{_NESTED}"
    rf"|の表の?|同表の?|の?[上中下]欄|第{_N}号(?:の{_N})*|第{_N}項(?:の{_N})*|に?掲げる|の| )+$")
_LAW_WORD = re.compile(
    r"(?:法律|法|令|規則|規程|基準|細則)(?=の|第|（|目次|別表|附則|本則|中|、|及び|並びに|$)")
_NOT_A_NAME = re.compile(r"(?:改正法|省令|府令|政令|この法律|同.{0,3}|の法|の令)$")
_OLD = re.compile(r"(?:旧|新|改正前の|改正後の|廃止前の|沖縄の|琉球の|奄美群島の|による改正前|従前の|失効前の)$")
_WORDS_BEFORE_NAME = "のるたては、にびおニリハ中くり次"
_USED_NAME = re.compile(
    rf"(.{{1,40}}?)(?:（[^（）]*(?:（[^（）]*）[^（）]*)*）)?(?:附則)?(?:第{_N}条|第{_N}項|別表|$)", re.S)
_ACT_NUMBER = re.compile(rf"(明治|大正|昭和|平成|令和)({_N}|元)年[^（）]{{0,40}}?第({_N})号")
_ERA = {"明治": 1, "大正": 2, "昭和": 3, "平成": 4, "令和": 5}
# from the provision being amended to the quotation: 「の改正規定（同項第二号中「」
_TO_QUOTE = re.compile(r"(?:[^。]{0,40}?(?:改正規定|中|については)(?:（[^（）]{0,30})?)?[^。第]*")
_ROW_OF_ACT = re.compile(
    r"(?:別表(?:第[一二三四五六七八九十]+)?|同表|、|及び|並びに)?([^、。（）「」\t\n]{2,60}?)(?:（[^（）]{4,30}号）)?の項"
    r"(?:第[一二三四五六七八九十]+号|[イロハニホヘト]|の改正規定|中|（|同[項号]|〓|を|に|の下に|の次に|改める|加える|削る|部分|、"
    r"|及び|並びに|改め|加え|削り|に限る|を除く)*$")
_AMENDS = re.compile(r"[^。]*?(?:改正規定|に係る部分|を加え|とし、|とする|に改め|を削り)")
_OWN_WORDS = re.compile(r"(?<!改正)(?:の|各)規定(?!する改正)")
_BY_THIS_ACT = re.compile(r"(?:（[^（）]*）)?の規定(?:による(?:改正|廃止)|の施行|が施行)")
_APPLIED = re.compile(
    r"(?:（[^（）]*）)?(?:の規定により|において|の規定において)(?:読み替えて|読み替えられた|例による|準用し、)?"
    r"(?:準用する|準用される|適用する|適用される|準用する場合における)?")
_PARTS_OF_LAW = re.compile(
    rf"([^、。（）「」]{{2,60}}?)(?:（[^（）]*(?:（[^（）]*）[^（）]*)*）)?(?:第{_N}[編章節款目](?:の{_N})*)+(?:（[^（）]*）)?"
    rf"(?:、|及び|並びに|又は|若しくは|第{_N}[編章節款目](?:の{_N})*|（[^（）]*）)*$")
_ROW_FOLLOWS = re.compile(
    rf"(?:（[^（）]*）)?(?:(?:、|及び|並びに|から|まで|又は)(?:{_ART}|第{_N}項)(?:第{_N}項(?:の{_N})*)?(?:第{_N}号(?:の{_N})*)?"
    rf"(?:（[^（）]*）)?)*(?:の項|の[上中下]欄)")
_BRACKET_OPEN = re.compile(rf"（(?:第{_N}[項号](?:の{_N})*|から|まで|、|及び|並びに|又は|若しくは|[イロハニホ])*$")
_ADDS_PARAGRAPHS = re.compile(
    r"(?:に[^、。（）「」第]{0,12}(?:加える|改める)|の)?改正規定|の次に[^、。（）「」第]{0,12}加える改正規定|の規定")
_ADDS_ITEMS = re.compile(
    r"(?:各号)?(?:の次に[^、。（）「」第]{0,12}加える改正規定|に[^、。（）「」第]{0,12}加える改正規定|の改正規定"
    r"|に(?:規定する|掲げる|定める)[^、。（）「」第]{0,20}|列記以外の部分)?")


def _split(node: str) -> tuple:
    """(law, 附則 block or None, article, paragraph, item) of a node id."""
    m = _NODE.match(node)
    return m.groups() if m else (node.split("_")[0], None, None, None, None)


def _suffix(words: str) -> str:
    return "".join(f"-{kanji_to_int(w)}" for w in re.split("[のノ]", words)[1:])


def _path_in(raw: str):
    """(of the 附則, (article, paragraph, item)) that the words of a citation end with."""
    m = _END_OF_CITATION.search(raw)
    if not m:
        return None
    return bool(m.group(1)), (f"{kanji_to_int(m.group(2))}{_suffix(m.group(3))}",
                              kanji_to_int(m.group(4)) if m.group(4) else None,
                              f"{kanji_to_int(m.group(5))}{_suffix(m.group(6))}" if m.group(5) else None)


def _locator(raw: str):
    """('項' or '号', number) of a bare 「第二項」, 「第三号の二」."""
    m = _LOCATOR.search(raw)
    return (m.group(2), f"{kanji_to_int(m.group(1))}{_suffix(m.group(3))}") if m else None


def _blank_quotes(words: str) -> str:
    for _ in range(2):
        words = _INNER.sub("〓", words)
    return words


def _above(target: str, unit: str) -> str | None:
    """The node a paragraph (項) or an item (号) with another number would be under."""
    m = re.match(r"(.+?_a(?:sup-sp\d+-)?[\d-]+)(?:_p\d+.*)?$" if unit == "項" else r"(.+_p\d+)(?:_i.*)?$", target)
    return m.group(1) if m else None


_SURE = 0.8             # the least confidence of a link that is used as evidence
_CONFIDENCE = 0.65      # of the links this stage adds, at most
_AFTER_ANOTHER = {"list", "quoted_list", "applied", "bracket"}      # read from the link before them


def _without_target(edge: dict) -> dict:
    """An uncertain link as a citation that has no target."""
    place = _path_in(edge["raw"])
    return {"source": edge["source"], "raw": edge["raw"], "span": edge["span"], "kind": "unsure",
            **({"suppl": place[0], "path": place[1]} if place else {})}


class _Leftovers:
    def __init__(self, mentions, unresolved, wording, text_of, titles, names, known, original_suppl):
        self.wording, self.text, self.titles, self.known = wording, text_of, titles, known
        self.names = {n: lid for n, (lid, _) in names.items() if len(n) >= 4}
        self.names.update({t: i for i, t in titles.items()})
        self.tails = sorted(n[::-1] for n in self.names)
        self.original = original_suppl
        self.edges: dict[str, list[dict]] = {}
        self.all_edges: dict[str, list[dict]] = {}
        self.open: dict[str, list[dict]] = {}
        self.open_in_law: dict[str, list[dict]] = {}
        for e in mentions:
            self.all_edges.setdefault(e["source"], []).append(e)
            if e.get("confidence", 1) >= _SURE:
                self.edges.setdefault(e["source"], []).append(e)
            else:
                self.open.setdefault(e["source"], []).append(_without_target(e))
        for u in unresolved:
            if u["kind"] != "annex":
                self.open.setdefault(u["source"], []).append(u)
        for src, us in self.open.items():
            self.open_in_law.setdefault(src.split("_")[0], []).extend(us)
        self.sources: dict[str, list[str]] = {}
        for src in self.all_edges:
            self.sources.setdefault(src.split("_")[0], []).append(src)
        self.new: dict[str, dict[tuple[int, int], str]] = {}
        self.weak: dict[tuple[str, int, int], float] = {}   # new links with a confidence below _CONFIDENCE
        # the texts of 附則 printed in more than one law, and the highest article number of each law
        wanted = {self.text(s) for s in self.open if "_asup-" in s}
        copies: dict[str, list[str]] = {}
        self.largest: dict[str, int] = {}
        for node, words in wording.text.items():
            if "_asup-" in node:
                if words in wanted:
                    copies.setdefault(words, []).append(node)
            elif m := re.match(r"([^_]+)_a(\d+)", node):
                self.largest[m.group(1)] = max(self.largest.get(m.group(1), 0), int(m.group(2)))
        self.copies = {t: ids for t, ids in copies.items() if len(ids) > 1}
        for name in ("cited", "quotes", "events", "names_in", "names_used", "articles_cited", "laws_cited", "bare_articles"):
            setattr(self, name, lru_cache(20000)(getattr(self, f"_{name}")))

    # ---------- the graph so far ----------
    def _cited(self, src):
        """The links of a node in the order of the text: (end, start, raw, target)."""
        return sorted((e["span"][1], e["span"][0], e["raw"], e["target"]) for e in self.edges.get(src, ()))

    def _quotes(self, src):
        return _quote_spans(self.text(src))

    def quote(self, src, at):
        return next((q for q in self.quotes(src) if q[0] < at < q[1]), None)

    def home(self, node):
        """The law of a node of the main provisions or the original 附則; None for an amending law's 附則."""
        law, block, *_ = _split(node)
        return law if not block or block == self.original.get(law, "sp1") else None

    def at(self, law, suppl, path):
        """(the node nearest to a path in a law, whether it is the provision itself)."""
        art, para, item = path
        base = f"{law}_a{'sup-' + self.original.get(law, 'sp1') + '-' if suppl else ''}{art}"
        if not self.known(base):
            return None, False
        if para is None and item is not None:
            there = [f"{base}_p{k}_i{item}" for k in range(1, 30) if self.known(f"{base}_p{k}_i{item}")]
            return (there[0], True) if len(there) == 1 else (base, False)
        node = base + (f"_p{para}" if para else "") + (f"_i{item}" if item else "")
        return (node, True) if self.known(node) else (base, False)

    def exact(self, law, suppl, path, kind):
        node, exact = self.at(law, suppl, path)
        return (node, kind) if exact else None

    def under(self, base, unit, number):
        node = f"{base}_{'p' if unit == '項' else 'i'}{number}"
        return node if self.known(node) else None

    def before(self, src, at):
        """The last linked citation before a place: (end, start, raw, target)."""
        found = [x for x in self.cited(src) if x[0] <= at]
        found += [(b, a, self.text(src)[a:b], t) for (a, b), t in self.new.get(src, {}).items() if b <= at]
        return max(found) if found else None

    def parents(self, law):
        """The act (and its 施行令) an order or rule is named after."""
        title = self.titles.get(law, "")
        for tail in ("施行令", "施行規則", "施行細則"):
            if title.endswith(tail):
                act = title[:-len(tail)]
                return [self.names[n] for n in ((act,) if tail == "施行令" else (act + "施行令", act))
                        if self.names.get(n, law) != law]
        return []

    # ---------- names ----------
    def _names_in(self, src):
        """The names of laws in a text: (start, end, law; None if the corpus does not have it)."""
        text, out = self.text(src), []
        for m in _LAW_WORD.finditer(text):
            b = m.end()
            a = next((a for a in range(max(0, b - 90), b - 2) if text[a:b] in self.names), None)
            if a is not None:
                out.append((a, b, self.names[text[a:b]]))
            elif m.group() != "基準" and not _NOT_A_NAME.search(text[max(0, b - 6):b]):
                out.append((b - 2, b, None))
        return out

    def _scope(self, node):
        """Where a short name holds: the law, or one 附則 of an amending law."""
        law, block, *_ = _split(node)
        return law, None if not block or block == self.original.get(law, "sp1") else block

    def _in_scope(self, law, block, edges=None):
        for src in self.sources.get(law, ()):
            if self._scope(src)[1] == block:
                yield from (self.edges if edges is None else edges).get(src, ())

    def _names_used(self, law, block):
        """name → the law that citations with it were linked to, in one law (one link in fifty may differ)."""
        out: dict[str, Counter] = {}
        for e in self._in_scope(law, block):
            if e["extracted_from"].endswith(("/amending_suppl", "/amended_self", "/other_copy")):
                continue        # the target is where the 附則 of the act named is printed, or the act after it
            m = _USED_NAME.match(e["raw"])
            if m and not re.match("同|第|前|次|附則|この|本", m.group(1)):
                out.setdefault(m.group(1), Counter())[e["target"].split("_")[0]] += 1
        first = {name: laws.most_common(1)[0] for name, laws in out.items()}
        return {name: law for name, (law, n) in first.items() if n >= 0.98 * sum(out[name].values())}

    def _is_tail(self, name):
        """「臨時措置法」: the end of other names too."""
        i = bisect_right(self.tails, name[::-1])
        return i < len(self.tails) and self.tails[i].startswith(name[::-1])

    def by_name(self, src, words):
        """The law whose name `words` end with."""
        law, block = self._scope(src)
        used = [self.names_used(law, block)] + ([self.names_used(law, None)] if block else [])
        for k in range(len(words)):
            name = words[k:]
            if k and words[k - 1] not in _WORDS_BEFORE_NAME \
                    and not words[:k].endswith(("及び", "又は", "若しくは", "並びに", "又ハ")):
                continue
            if k and _OLD.search(words[:k]):
                return None
            if len(name) < 2 and (not k or name not in "法令") or re.match("[新旧]", name):
                continue
            for table in used:
                if name in table:
                    return table[name]
            if name in self.names and not (k and self._is_tail(name)):
                return self.names[name]
            for tail in ("施行令", "施行規則"):
                if name.endswith(tail) and len(name) > len(tail) + 1:
                    for table in used:
                        order = self.names.get(self.titles.get(table.get(name[:-len(tail)]), "?") + tail)
                        if order:
                            return order
        return None

    # ---------- the provision being amended ----------
    def _events(self, src):
        """The citations outside quotations, linked or not: (end, start, law, node). The law is "keep" for a
        同条 that was not linked, None where it is not known."""
        inside = lambda a: any(x < a < y for x, y in self.quotes(src))
        out = [(b, a, target.split("_")[0], target) for b, a, _, target in self.cited(src) if not inside(a)]
        for u in self.open.get(src, ()):
            a, b = u["span"]
            if inside(a):
                continue
            if u["kind"] == "external_target":
                law = u["target_law"]
            elif u["kind"] == "internal" and u.get("amend_suppl") == "host":
                law = src.split("_")[0]
            else:
                law = "keep" if re.match("同[条項号]", u["raw"]) else None
            out.append((b, a, law, None))
        return sorted(out, key=lambda x: x[:2])

    def host(self, src, quote):
        """(the law, the provision or None) whose words the quotation gives."""
        text = self.text(src)
        before = [x for x in self.events(src) if x[0] <= quote[0] and _same_level(text, x[0], quote[0], "（）")]
        if not before or before[-1][2] is None:
            return None, None
        end, start, law, node = before[-1]
        if law == "keep":
            k = next((x for x in reversed(before) if x[2] != "keep"), None)
            if not k or not k[2]:
                return None, None
            gap = _blank_quotes(text[k[0]:start])
            if "。" in gap or _LAW_BETWEEN.search(gap):
                return None, None
            law, node = k[2], None
        if node and self.level({"raw": text[start:end]}, node) != "exact":
            node = None         # the paragraph or item is not there any more
        gap = _blank_quotes(text[end:quote[0]])
        if _LAW_BETWEEN.search(gap) or _AMENDED_TITLES.search(gap) or "。" in gap or "目次" in gap:
            return None, None
        return law, node if node and _TO_QUOTE.fullmatch(gap) else None

    def article_nodes(self, node):
        """The whole article a node is in; of an item only the item, since the numbers of items move."""
        law, block, art, _, item = _split(node)
        if item:
            return self.wording.parts(node)
        return self.wording.parts(f"{law}_a{'sup-' + block + '-' if block else ''}{art}") if art else []

    def _articles_cited(self, law, suppl):
        """article number → the laws whose article of that number a law cites ("?" where one is not linked)."""
        out: dict[str, set[str]] = {}
        for e in self._in_scope(law, None):
            _, block, art, *_ = _split(e["target"])
            if art and bool(block) == suppl:
                out.setdefault(art, set()).add(self.home(e["target"]) or "?")
        for u in self.open_in_law.get(law, ()):
            if u.get("path") and bool(u.get("suppl")) == suppl and self._scope(u["source"])[1] is None:
                out.setdefault(u["path"][0], set()).add("?")
        return out

    def _laws_cited(self, law):
        """How often a law cites another, and an article of it."""
        out = Counter()
        for e in self._in_scope(law, None):
            target = _split(e["target"])
            out.update((target[0], (target[0], target[2])))
        return out

    def row_of_act(self, src, quote):
        """「別表第一海岸法（昭和三十一年法律第百一号）の項の改正規定（「…」」: the act of the row."""
        m = _ROW_OF_ACT.search(_blank_quotes(self.text(src)[max(0, quote[0] - 3000):quote[0]]))
        if not m:
            return None
        name = re.sub(r"^.*?別表(?:第[一二三四五六七八九十]+)?(?:の?[一二三四五六七八九十]+)?", "", m.group(1))
        for k in range(len(name)):
            if name[k:] in self.names:
                return self.names[name[k:]] if not k or name[k - 1] in "表及び並びに、" else None
        return None

    def quoted_article(self, u, quote):
        src, suppl = u["source"], bool(u.get("suppl"))
        text, (art, para, item) = self.text(src), u["path"]
        path = art, para, item
        act = self.row_of_act(src, quote)
        if act:
            return self.exact(act, suppl, path, "annex_row")
        law, node = self.host(src, quote)
        if not law:
            return None
        nodes = self.article_nodes(node) if node else []
        # the same article in the provision amended, as it reads now
        votes, same = Counter(), set()
        for n in nodes:
            for *_, target in self.cited(n):
                _, block, a, p, _ = _split(target)
                if a == art and bool(block) == suppl:
                    votes[self.home(target) or "?"] += 1
                    if para is not None and p == str(para):
                        same.add(self.home(target) or "?")
            votes["?"] += sum(1 for v in self.open.get(n, ()) if v.get("path") and v["path"][0] == art
                              and bool(v.get("suppl")) == suppl)
        votes = +votes
        if votes:
            there = votes if len(votes) == 1 else same
            home = next(iter(there)) if len(there) == 1 else "?"
            return self.exact(home, suppl, path, "quoted_article") if home != "?" else None
        # the other articles of the same quotations
        if nodes:
            quotes = self.quotes(src)
            k = quotes.index(quote)
            near = [q for q in quotes[max(0, k - 3):k + 4] if abs(q[0] - quote[0]) < 400]
            if any(a < x[0] < b for x in self.names_in(src) for a, b in near) \
                    or any(text[i:b - 1] in self.names for a, b in near for i in range(a + 1, b - 2)):
                return None         # 「A法」を「B法」に、「第四条」を…: the law is one that the quotations name
            numbers = {x for a, b in near if (a, b) in quotes[max(0, k - 2):k + 3]
                       for x in re.findall(_ART, text[a:b])}
            for n in nodes:
                for _, _, raw, target in self.cited(n):
                    m = re.search(_ART, raw)
                    if m and m.group() in numbers and bool(_split(target)[1]) == suppl:
                        votes[self.home(target) or "?"] += 1
                for v in self.open.get(n, ()):
                    m = re.search(_ART, v["raw"])
                    if m and m.group() in numbers and bool(v.get("suppl")) == suppl:
                        votes["?"] += 1
            if len(votes) == 1 and "?" not in votes:
                found = self.exact(next(iter(votes)), suppl, path, "quoted_article")
                if found:
                    return found
            if votes:
                return None
        else:
            return None
        # the law amended cites that article of one law only: of its own, of the act it is made under, of one that
        # this provision cites, or of one it cites all the time
        laws = self.articles_cited(law, suppl).get(art, set())
        home = next(iter(laws)) if len(laws) == 1 else "?"
        if home == "?":
            return None
        if home != law and (self.at(law, suppl, (art, None, None))[0]
                            or not suppl and "-" not in art and int(art) <= self.largest.get(law, 0)):
            return None         # the law amended has, or had, an article of that number itself
        times, of_article = self.laws_cited(law)[home], self.laws_cited(law)[home, art]
        if home in (law, *self.parents(law)) or times >= 100 and of_article >= 2 \
                or any(t.split("_")[0] == home for n in nodes for *_, t in self.cited(n)):
            return self.exact(home, suppl, path, "quoted_article")
        return None

    # ---------- the same 附則 in another law ----------
    def _in_amending_clause(self, text, end):
        """「第六十条の三に係る部分」, 「第八条の改正規定」 and not 「第八条の規定」 of the amending law."""
        rest = text[end:end + 1200].split("。")[0]
        for _ in range(4):
            rest = _INNER.sub("", _BRACKET.sub("", rest))
        m = _AMENDS.match(rest)
        return bool(m) and not _OWN_WORDS.search(m.group())

    def other_copy(self, u):
        """What the citation is linked to in the copy that the law amended itself has."""
        src, (start, end) = u["source"], u["span"]
        text = self.text(src)
        twins = [t for t in self.copies.get(text, ()) if t != src]
        if not twins or not self._in_amending_clause(text, end):
            return None
        found: dict[str, float] = {}        # target → the confidence of the link there
        for twin in twins:
            links = [e for e in self.all_edges.get(twin, ()) if tuple(e["span"]) == (start, end)]
            if len(links) == 1 and links[0]["target"].split("_")[0] == twin.split("_")[0]:
                target = links[0]["target"]
                found[target] = max(found.get(target, 0), links[0].get("confidence", 1))
        names = [x for x in self.names_in(src) if x[1] <= start and _same_level(text, x[1], start, "（）")
                 and not any(a < x[0] < b for a, b in self.quotes(src))]
        if names:       # 「同法」 and its like: the law named last
            found = {t: c for t, c in found.items() if t.split("_")[0] == names[-1][2]}
        if len(found) != 1:
            return None
        (target, confidence), = found.items()
        if confidence < _CONFIDENCE:
            self.weak[src, start, end] = confidence
        return target, "other_copy"

    def confidence(self, u, kind):
        """No link is surer than the one it was made from."""
        src, (start, end) = u["source"], u["span"]
        if kind != "other_copy" and kind in _AFTER_ANOTHER:
            last = self.before(src, start)
            if last and (src, last[1], last[0]) in self.weak:
                self.weak[src, start, end] = self.weak[src, last[1], last[0]]
        return self.weak.get((src, start, end), _CONFIDENCE)

    # ---------- names, lists, tables ----------
    def named(self, u):
        if u["kind"] != "external_law":
            return None
        name, place = u.get("law_name") or "", _path_in(u["raw"])
        if not place or name[:1] in ("(", "同") or re.search(r"旧|廃止前|改正前|失効前", u["raw"]) \
                or _OLD.search(self.text(u["source"])[max(0, u["span"][0] - 6):u["span"][0]]):
            return None
        law = self.by_name(u["source"], name)
        number = _ACT_NUMBER.search(u["raw"])
        if law and number:      # another act of that name: 「統計法（昭和二十二年法律第十八号）」
            year = 1 if number.group(2) == "元" else kanji_to_int(number.group(2))
            if not law.startswith(f"{_ERA[number.group(1)]}{year:02d}") or not law[-3:].isdigit() \
                    or int(law[-3:]) != kanji_to_int(number.group(3)) % 1000:
                return None
        return self.exact(law, *place, "name") if law else None

    def same_order(self, u):
        """「第一条中○○命令第十条の五…の改正規定、同命令第十三条の改正規定」: the law named last in the list."""
        src, (start, end), place = u["source"], u["span"], _path_in(u["raw"])
        m = re.search(rf"同(法|令|規則|省令|府令|命令)(?:附則)?第{_N}条[^同、]*$", u["raw"])
        text = self.text(src)
        if u["kind"] != "external_law" or not m or not place or "_asup-" not in src \
                or not self._in_amending_clause(text, end):
            return None
        at = start + m.start()
        names = [x for x in self.names_in(src) if x[1] <= at and _same_level(text, x[1], at)]
        if not names or not names[-1][2] or not re.search(r"(?:^|[中、\n]|及び|並びに)$", text[:names[-1][0]]) \
                or "。" in text[names[-1][1]:at]:
            return None
        law = names[-1][2]
        return self.exact(law, *place, "name") if (law[3:5] == "AC") == (m.group(1) == "法") else None

    def listed_locator(self, u, quote):
        """「第百九十八条第一号から第十号まで、第十八号」, once the article before is linked."""
        if u["kind"] != "bare_locator" or not self.new.get(u["source"]) and not quote:
            return None
        src, (start, _) = u["source"], u["span"]
        text, last, unit_no = self.text(src), self.before(src, start), _locator(u["raw"])
        if not last or not unit_no or quote and last[1] < quote[0]:
            return None
        end, _, raw, target = last
        gap = text[end:start]
        if not re.match(rf".*第{_N}(?:条|項|号)", raw, re.S) or not _LISTED_LOCATORS.fullmatch(gap) \
                or gap.count("（") != gap.count("）"):
            return None
        done = self.new.get(src, {})
        if any(end <= v["span"][0] and v["span"][1] <= start and re.search("[条法]", v["raw"])
               and tuple(v["span"]) not in done for v in self.open.get(src, ())):
            return None
        unit, number = unit_no
        both = re.match(rf"第({_N})項(?:の{_N})*第{_N}号(?:の{_N})*$", u["raw"])
        if unit == "項":
            base = _above(target, "項")
        elif both:
            base = _above(target, "項")
            base = base and self.under(base, "項", kanji_to_int(both.group(1)))
        else:
            paras = re.findall(rf"第({_N})項", _BRACKET.sub("", gap))
            if paras:
                base = _above(target, "項")
                base = base and self.under(base, "項", kanji_to_int(paras[-1]))
            else:
                base = _above(target, "号")
                if not base and self.known(f"{target}_p1") and not self.known(f"{target}_p2"):
                    base = f"{target}_p1"
        there = base and self.under(base, unit, number)
        return (there, "quoted_list" if quote else "list") if there else None

    def next_cell(self, u):
        src, (start, end), place = u["source"], u["span"], _path_in(u["raw"])
        text = self.text(src)
        if not place or "\t" not in text:
            return None
        row = text.rfind("\n", 0, start) + 1
        row_end = text.find("\n", end) if "\n" in text[end:] else len(text)
        left = max(row, text.rfind("\t", row, start) + 1)
        tab = text.find("\t", end, row_end)
        if tab < 0 or start - left > 1:
            return None
        right = text.find("\t", tab + 1, row_end)
        right = row_end if right < 0 else right
        if re.search("改正前|旧|廃止前|効力を有する|例による", text[tab:right]):
            return None
        there = {t for b, a, raw, t in self.cited(src) if tab < a < right and _path_in(raw) == place
                 and re.match(r"(?!同|この|前|次)[^第（）]{2,}(?:法|令|規則)(?:（.*）)?(?:附則)?第", raw, re.S)}
        return (there.pop(), "next_cell") if len(there) == 1 else None

    def listed_article(self, u):
        name = u.get("law_name") or ""
        if u["kind"] not in ("external_law", "internal") or not re.match("第|附則", u["raw"]) \
                or u["kind"] == "external_law" and not name.startswith("(enum"):
            return None
        src, (start, _), place = u["source"], u["span"], _path_in(u["raw"])
        text, last = self.text(src), self.before(src, start)
        if not last or not place or not re.search(rf"第{_N}条|[次前同]条", last[2]):
            return None
        gap = text[last[0]:start]
        if not _LISTED.fullmatch(gap) or "附則" in gap or re.search(r"[\t\n]", gap) and last[2] != u["raw"]:
            return None
        done = self.new.get(src, {})
        if any(last[0] <= v["span"][0] < start and re.search("[条法令]", v["raw"]) and tuple(v["span"]) not in done
               for v in self.open.get(src, ())):
            return None
        law = self.home(last[3])
        if not law or law == src.split("_")[0] and u["kind"] == "internal":
            return None
        return self.exact(law, place[0] or bool(_split(last[3])[1]), place[1], "list")

    def applied(self, u):
        src, (start, _), place = u["source"], u["span"], _path_in(u["raw"])
        last = self.before(src, start)
        if u["kind"] != "internal" or u.get("suppl") or not place or not last or last[0] == start \
                or not _APPLIED.fullmatch(self.text(src)[last[0]:start]):
            return None
        law = self.home(last[3])
        return self.exact(law, False, place[1], "applied") if law and law != src.split("_")[0] else None

    def after_part(self, u):
        src, (start, _), place = u["source"], u["span"], _path_in(u["raw"])
        if u["kind"] != "internal" or u.get("suppl") or not place:
            return None
        m = _PARTS_OF_LAW.search(self.text(src)[max(0, start - 160):start])
        law = m and self.by_name(src, m.group(1))
        return self.exact(law, False, place[1], "part") if law and law != src.split("_")[0] else None

    def main_item(self, u):
        """「本則に三号を加える改正規定（第四百五十五号に係る部分」 of a law without articles."""
        law, block = self._scope(u["source"])
        unit_no = _locator(u["raw"])
        if u["kind"] != "bare_locator" or not block or not unit_no or unit_no[0] != "号" \
                or not self.known(f"{law}_a0_p1") or self.known(f"{law}_a1") \
                or not self._in_amending_clause(self.text(u["source"]), u["span"][1]):
            return None
        there = self.under(f"{law}_a0_p1", *unit_no)
        return (there, "main_item") if there else None

    def in_bracket(self, u):
        """「第七十条に五項を加える改正規定（第十項に係る部分」, 「第九十五条第二項（第三号を除く。）」."""
        src, (start, _), unit_no = u["source"], u["span"], _locator(u["raw"])
        text = self.text(src)
        m = _BRACKET_OPEN.search(text, max(0, start - 200), start)
        last = self.before(src, m.start()) if m and unit_no and u["kind"] == "bare_locator" else None
        if not last:
            return None
        gap = text[last[0]:m.start()]
        if unit_no[0] == "項":
            base = _above(last[3], "項") if _ADDS_PARAGRAPHS.fullmatch(gap) else None
        elif _ADDS_ITEMS.fullmatch(gap):
            base = _above(last[3], "号")
            if not base and self.known(f"{last[3]}_p1") and not self.known(f"{last[3]}_p2"):
                base = f"{last[3]}_p1"
        else:
            base = None
        there = base and self.under(base, *unit_no)
        return (there, "bracket") if there else None

    def row_label(self, u):
        """「第五十条の二の表第三十八条の五第一項の項中」: what the row of that table was linked to."""
        src, (start, end), raw = u["source"], u["span"], u["raw"]
        text = self.text(src)
        if not re.match(_ART, raw) or not _ROW_FOLLOWS.match(text, end, end + 200):
            return None
        tables = [t for b, _, _, t in self.cited(src)
                  if b <= start and re.match(r"(?:（[^（）]*）)?の表", text[b:b + 80])]
        there = {t for n in (self.article_nodes(tables[-1]) if tables else ()) for _, a, words, t in self.cited(n)
                 if words == raw or words.endswith(raw) and self.text(n)[max(0, a - 1):a] == "\n"}
        return (there.pop(), "row_label") if len(there) == 1 else None

    def _bare_articles(self, law):
        """「第五十五条」 → the laws it was linked to in one law."""
        out: dict[str, set[str]] = {}
        for e in self._in_scope(law, None, self.all_edges):
            m = re.match(_ART, e["raw"])
            if m:
                out.setdefault(m.group(), set()).add(e["target"].split("_")[0])
        return out

    def same_in_law(self, u):
        src, (start, _) = u["source"], u["span"]
        m, law = re.match(_ART, u["raw"]), src.split("_")[0]
        if u["kind"] != "internal" or not m or "_asup-" in src or not u.get("path"):
            return None
        laws = self.bare_articles(law).get(m.group(), ())
        other = next(iter(laws)) if len(laws) == 1 else law
        if other == law or int(u["path"][0].split("-")[0]) <= self.largest.get(law, 0):
            return None
        text = self.text(src)
        a, b = text.rfind("\n", 0, start) + 1, text.find("\n", start)
        if "\t" not in text[a:b if b > 0 else len(text)] and not re.search("読み替え|とあるのは", text):
            return None
        cell = max(text.rfind(x, 0, start) for x in "\t\n。") + 1
        names = [x for x in self.names_in(src) if cell <= x[1] <= start]
        if names and names[-1][2] != other:
            return None
        done = self.new.get(src, {})
        loose = [v["span"] for v in self.open.get(src, ()) if cell <= v["span"][0] and v["span"][1] <= start
                 and tuple(v["span"]) not in done]
        if loose and _LISTED.fullmatch(text[loose[-1][1]:start]):
            return None
        return self.exact(other, False, tuple(u["path"]), "same_in_law")

    def level(self, u, target):
        """`fallback_level`: whether the target is the paragraph or item that the citation ends with."""
        *_, para, item = _split(target)
        place, bare = _path_in(u["raw"]), _locator(u["raw"])
        want_para, want_item = place[1][1:] if place else (None, None)
        if not place and bare:
            want_para, want_item = (bare[1], None) if bare[0] == "項" else (None, bare[1])
        if want_item is not None and item != want_item:
            return "item_to_paragraph" if para else "item_to_article"
        return "exact" if want_para is None or para == str(want_para) else "paragraph_to_article"

    # ---------- all of them ----------
    def solve(self, u):
        src, (start, end) = u["source"], u["span"]
        quote = self.quote(src, start)
        if quote and u["kind"] == "internal" and u.get("path"):
            found = self.quoted_article(u, quote)
            if found:
                return found
        if quote and u["kind"] == "bare_locator" and _locator(u["raw"]):
            found = self.listed_locator(u, quote)
            if found:
                return found
        if not quote:
            found = self.other_copy(u)
            if found:
                return found
        if _BY_THIS_ACT.match(self.text(src), end, end + 60):
            return None         # 「第三条の規定による改正後の」: an article of the amending law
        found = self.named(u) or (not quote and self.same_order(u)) or (not quote and self.listed_locator(u, None)) or self.next_cell(u)
        if found or quote:
            return found or None
        for rule in (self.listed_article, self.applied, self.after_part, self.main_item, self.in_bracket,
                     self.row_label, self.same_in_law):
            found = rule(u)
            if found:
                return found
        return None


def link_leftovers(mentions: list[dict], unresolved: list[dict], wording, text_of, titles: dict[str, str],
                   names: dict[str, tuple[str, str]], known, original_suppl: dict[str, str]) -> Counter:
    """Link what evidence elsewhere in the graph settles. `mentions` gets the new links, `unresolved` loses their
    citations. `text_of(id)` gives the text of a node, `known(id)` tells whether there is one, `names` maps every
    name of a law to (id, kind). Returns the number of links by kind."""
    stage = _Leftovers(mentions, unresolved, wording, text_of, titles, names, known, original_suppl)
    todo = [u for u in unresolved if u["kind"] != "annex"]
    solved, counts = set(), Counter()
    for _ in range(4):          # a link found may settle the next one of its list
        rest = []
        for u in todo:
            found = stage.solve(u)
            if not found or found[0] == u["source"]:
                rest.append(u)
                continue
            target, kind = found
            confidence = stage.confidence(u, kind)
            stage.new.setdefault(u["source"], {})[tuple(u["span"])] = target
            mentions.append({"source": u["source"], "target": target, "rel": "CITES", "raw": u["raw"],
                             "span": list(u["span"]), "fallback_level": stage.level(u, target),
                             "extracted_from": f"LEFTOVER/{kind}", "confidence": confidence})
            solved.add(id(u))
            counts[kind] += 1
        if len(rest) == len(todo):
            break
        todo = rest
    unresolved[:] = [u for u in unresolved if id(u) not in solved]
    return counts
