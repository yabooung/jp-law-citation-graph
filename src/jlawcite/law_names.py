"""Law names as they stand in the text (v3.9).

* ``LawNames.ending_at``     the longest known law name that ends at a position. The extractor's
                             pattern cuts names at 40 characters and at 「、」, so
                             「医薬品、医療機器等の品質、…に関する法律（以下「法」という。）」 was lost.
* ``extract_definitions``    short names a law defines, with the part of the law they hold in:
                             「（…号。以下この条において「旧法」という。）」, 「「法」とは、…をいう」,
                             a definition table 「法<newline>電波法をいう」.
* ``Definitions``            the definition of a short name in force at a given provision.
* ``act_of_enactment``       the act a regulation was made under, from its enacting clause
                             (「電波法（…）の規定に基づき、…」): what a bare 「法」 means there.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .resolver import normalize_promulgation
from .numerals import NUMERAL_RE, kanji_to_int

_NUM = NUMERAL_RE
X_PRE_AMENDMENT = "pre_amendment"
X_AMENDING = "amending_law"
X_UNRESOLVED = "unresolved_law"
OUTSIDE = frozenset({X_PRE_AMENDMENT, X_AMENDING, X_UNRESOLVED})
PRE = "pre:"        # 「旧民法」, 「改正前の消防法」: a law of the corpus, but its text before an amendment


class Outside(str):
    """A member of OUTSIDE that is the law of this number. An amending law is not in the corpus, but its
    附則 is, printed with each law it amended (「昭和六十年改正法附則第五条」)."""
    number: tuple | None = None


def outside(reason: str, number: tuple | None) -> str:
    out = Outside(reason)
    out.number = number
    return out


_LAW_NUMBER_PARTS = re.compile(
    rf"({'明治|大正|昭和|平成|令和'})(元|[0-9０-９〇一二三四五六七八九十百]+)年(?:[^年月第]{{1,4}}月[^月日第]{{1,4}}日)?([^第（）]*)第([0-9０-９〇一二三四五六七八九十百千]+)号")


def law_number_key(text: str | None) -> tuple | None:
    """(era, year, kind, number) of a law number, however it is written: 「平成一四年八月一二日政令第二七七号」
    and 「平成十四年政令第二百七十七号」 are one."""
    m = _LAW_NUMBER_PARTS.search(text or "")
    if not m:
        return None

    def value(s):
        s = s.translate(_DIGITS)
        if s == "元":
            return 1
        if len(s) > 1 and not re.search("[十百千]", s):
            s = "".join(str("〇一二三四五六七八九".index(c)) if c in "〇一二三四五六七八九" else c for c in s)
        return int(s) if s.isdigit() else kanji_to_int(s)

    return m.group(1), value(m.group(2)), re.sub(r"[\s、・]", "", m.group(3)), value(m.group(4))


_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")


def split_target(target: str | None) -> tuple[str | None, str | None, bool]:
    """(law_id, out-of-corpus reason, names the text before an amendment) of a target string."""
    if target is None or target in OUTSIDE:
        return None, target, target == X_PRE_AMENDMENT
    if target.startswith(PRE):
        return target[len(PRE):], None, True
    return target, None, False

# What may stand right before a law name. A kanji not listed here makes a longer, different
# name (失業|保険法).
_BEFORE_NAME = set("中、。，．・／（）「」『』〕】〔【　 \t\n旧新現後前該")
_ERA = r"(?:明治|大正|昭和|平成|令和)"
_NUMW = _NUM.replace("[", "[０-９")
_PROM = re.compile(
    rf"（{_ERA}(?:元|{_NUMW})年[一-鿿ァ-ー・、]{{0,110}}?"
    rf"(?:法律|政令|省令|府令|庁令|官房令|規則|規程|条約|勅令|告示|命令|訓令|閣令)第{_NUMW}号")
# 「…法の一部を改正する法律」, 「…法等の施行に伴う関係政令の整備に関する政令」: the name goes on.
_NAME_GOES_ON = re.compile(
    r"(?:等)?(?:の(?:一部|全部)を(?:改正|改廃)|を(?:廃止|改正)する|の施行に(?:伴う|関する)(?!こと|事項|事務|業務)"
    r"|(?:の規定)?に基づく[^、。（）「」]{0,60}(?:政令|省令|府令|規則|命令|告示|規程)|関係|施行(?!の際|の日|の前|前|後|の時)|による(?:日本|厚生|国家|地方|長期|職務)|の一部改正|及び[^、。（）「」]{2,40}の一部を改正)")
_AMENDING_NAME = re.compile(
    r"(?:改正する(?:等の)?|廃止する(?:等の)?|改廃する|(?:整備|整理|措置)(?:等)?に関する)"
    r"(?:法律|政令|省令|府令|内閣府令|規則|命令|勅令)$|(?:改正|整備|整理|廃止)(?:法|令|政令|省令|府令|規則|法律)$")
_BEFORE_AMENDMENT = re.compile(
    r"(?:(?:改正|廃止|施行|統合|移行)前の?(?:[^、。（）「」]{0,12}の)?|旧|従前の"
    r"|効力を有する(?:ものと(?:された|される|して読み替えられた))?)$")
_LAWLIKE = re.compile(r"(?:法|令|則|程|準|法律|条約|協定|命令|告示|規範|典範|憲章|標準方式|特別手続|取扱手続|第[^第]{1,9}号)$")
# laws of Okinawa under American rule: 「沖縄の土地収用法（千九百五十二年立法第六十七号）」 is not 土地収用法
_OKINAWAN = re.compile(r"沖縄の[旧]?$")
_OKINAWAN_NUMBER = re.compile(r"（千九百[^（）]{1,8}年[^（）]{0,12}第")
_NOT_LAW = re.compile(r"(?:方法|手法|用法|製法|療法|司令|指令|辞令|伝令|日程|工程|過程|課程|行程|原則|水準|標準|作法|寸法)$")


def is_word_not_law(word: str) -> bool:
    """True of 「方法」, 「命令」, … which end like a law name."""
    return bool(_NOT_LAW.search(word)) or word in ("命令", "法令")


_SELF = re.compile(r"(?:この|(?<![一-鿿])本)(?:法律|政令|省令|府令|庁令|内閣府令|規則|命令|勅令|告示|規程|法|令)$")


_BEFORE_NAME_RE = re.compile(r"(?:準用|[のるた]際|その他|(?:計算|性質)上|、直接|[同次の]表|(?:別表|第)[一二三四五六七八九十]+(?:の[一二三四五六七八九十]+)*)$")


_NOT_TITLE = re.compile(r"改正前の|改正後の|廃止前の|規定による|附則第|^条|^第|^別表|の際|条第|施行日前の|^構造")
_GENERIC = re.compile(r"(?:通則|措置|特別措置|暫定措置|緊急措置|臨時措置|経過措置|特例|特例等|促進|施行|整備|改正|基準"
                      r"|本土|推進|振興|設置|施行規則|施行令)(?:法|令|政令|省令|府令|規則)?$")
# words of a sentence, not of a title
_NOT_A_TITLE = re.compile(r"[一-鿿][ニハノヲガモ][一-鿿]|スル|ついて|その他|の規定により|以下|で小型|する[者区]|した|いる|において|直接|同日|[項号]の|にあつては|ては|は、")
_NOT_A_START = re.compile(r"又は|及び|並びに|若しくは|以下|法第|号|表|取扱官庁|施行日|令による|[ァ-ヶ]")
_NAME_MAY_START = re.compile(
    r"(?:[旧新中]|前の|後の|従前の|による|に基づく|に規定する|準用する|適用する|及び|又は|並びに|若しくは|ついては"
    r"|おける|ついての|おいて|とする|[同次]表|第[一二三四五六七八九十]+)")


_KATAKANA_PARTICLE = frozenset("ニヲハガトノモヘテシルスキバド")
_HIRAGANA = re.compile("[ぁ-ゟ]")


def _starts_name(text: str, s: int) -> bool:
    """True if a law name may start at `s`: not in the middle of a longer word."""
    if s == 0 or text[s - 1] in _BEFORE_NAME or "぀" <= text[s - 1] <= "ゟ":
        return True
    if text[s - 1] in _KATAKANA_PARTICLE and text[s:s + 1] > "ー":
        return not _HIRAGANA.search(text[max(0, s - 12):s])     # 「準用スル鉄道事業法」, not ガス事業法
    return bool(_BEFORE_NAME_RE.search(text[max(0, s - 8):s]))


def is_act(law_id: str) -> bool:
    return law_id[3:5] in ("AC", "DF", "DT", "DH")


_TO_HIRAGANA = str.maketrans({chr(c): chr(c - 0x60) for c in range(0x30A1, 0x30F7)})


class LawNames:
    """Every name the corpus knows: titles, 旧法令名, official and curated short names."""

    def __init__(self, canonical: dict[str, str], old: dict[str, str], alias: dict[str, str],
                 promulgation: dict[str, str]):
        self.names: dict[str, tuple[str, str]] = {}
        for name, lid in canonical.items():
            self.names[name] = (lid, "canonical")
        for name, lid in old.items():
            self.names.setdefault(name, (lid, "old_name"))
        for name, title in alias.items():
            if title in canonical:
                self.names.setdefault(name, (canonical[title], "alias"))
        for title, lid in canonical.items():
            m = re.match(rf"{_ERA}[^（]{{4,20}}号（(.+)）$", title)     # 昭和…号（私的独占の禁止及び…法律）
            if m:
                self.names.setdefault(m.group(1), (lid, "canonical"))
        for name, (lid, _) in list(self.names.items()):
            # 「立木ニ関スル法律」 is cited as 「立木に関する法律」 today
            if re.search(r"[一-鿿][ニノヲハスト]", name) and not re.search(r"[ぁ-ゟ]", name):
                self.names.setdefault(name.translate(_TO_HIRAGANA), (lid, "old_name"))
        self.promulgation = promulgation
        self.derived: dict[str, str] = {}
        self.title_of = {lid: name for name, lid in canonical.items()}
        self.number_of = {lid: num for num, lid in promulgation.items()}
        self._index()

    def _index(self) -> None:
        lengths: dict[str, set[int]] = {}
        for name in self.names:
            if len(name) >= 2:
                lengths.setdefault(name[-2:], set()).add(len(name))
        self._lengths = {k: sorted(v, reverse=True) for k, v in lengths.items()}

    def learn_old_titles(self, texts) -> dict[str, str]:
        """Older titles of laws in the corpus, read from the law number written after them:
        「老人保健法（昭和五十七年法律第八十号）」 is today's 高齢者の医療の確保に関する法律. Returns
        {old title: law_id} and adds them to the known names."""
        tails: dict[str, Counter] = {}
        others: dict[str, set] = {}             # name → its law numbers outside the corpus
        cut: set[tuple[str, str]] = set()       # heads after 「、」, perhaps the end of a longer title
        for text in texts:
            if "年" not in text or "（" not in text:
                continue
            for m in _PROM.finditer(text):
                head = re.split(r"[、。（）「」『』\n　 ]", text[max(0, m.start() - 90):m.start()])[-1]
                if not _LAWLIKE.search(head):
                    continue
                key = normalize_promulgation(m.group(0)[1:]) or ""
                lid = self.promulgation.get(key)
                if not lid:
                    for s in self._starts(head):
                        others.setdefault(head[s:], set()).add(key)
                    continue
                hit = self.ending_at(text, m.start())
                if not (hit and hit[1] == lid):
                    tails.setdefault(lid, Counter())[head] += 1
                    at = m.start() - len(head)
                    if at and text[at - 1] == "、":
                        cut.add((lid, head))
        found: dict[str, set[str]] = {}
        for lid, heads in tails.items():
            while heads:
                votes: Counter = Counter()
                firm = set()        # starts at a boundary other than 及び/又は, which names contain
                for head, n in heads.items():
                    for s, is_firm in self._starts(head).items():
                        votes[head[s:]] += n
                        if is_firm:
                            firm.add(head[s:])
                votes = Counter({x: n for x, n in votes.items() if x in firm and not _NOT_TITLE.search(x)})
                if not votes:
                    break
                top = max(votes.values())
                name = max((x for x, n in votes.items() if n >= 0.8 * top), key=len)
                if top < 2:
                    for head in heads:
                        once = self._title_seen_once(head, lid, (lid, head) in cut)
                        if once and once not in others:
                            found.setdefault(once, set()).add(lid)
                    break
                if self._amends(name, lid):
                    break
                # The name of an older law may have been given again (国有林野法 of 1899 and of 1951):
                # it now means the later one. A number of the same year or later is that of another
                # law, whose citations misprint it.
                if all(year_of(k) < year_of(self.number_of.get(lid)) for k in others.get(name, ())):
                    found.setdefault(name, set()).add(lid)
                heads = Counter({h: n for h, n in heads.items() if not h.endswith(name)})
        learned = {name: next(iter(lids)) for name, lids in found.items()
                   if len(lids) == 1 and name not in self.names}
        for name, lid in learned.items():
            self.names[name] = (lid, "old_name")
        self._index()
        return learned

    def derive_old_titles(self) -> dict[str, str]:
        """Older titles of the orders and rules named after an act that had another title: 精神薄弱者福祉法 is
        知的障害者福祉法, so 精神薄弱者福祉法施行令 is 知的障害者福祉法施行令. Returns them and adds them to the
        known names."""
        old: dict[str, list[str]] = {}
        for name, (lid, via) in self.names.items():
            if via == "old_name" and len(name) >= 5 and lid in self.title_of:
                old.setdefault(self.title_of[lid], []).append(name)
        found: dict[str, set[str]] = {}
        for title, lid in ((t, i) for i, t in self.title_of.items()):
            for n in range(5, len(title)):
                for name in old.get(title[:n], ()):
                    found.setdefault(name + title[n:], set()).add(lid)
        self.derived = {name: next(iter(lids)) for name, lids in found.items()
                        if len(lids) == 1 and name not in self.names}
        for name, lid in self.derived.items():
            self.names[name] = (lid, "old_name")
        self._index()
        return self.derived

    def _amends(self, name: str, lid: str) -> bool:
        """True for the title of an amending law, not for 「労働者派遣事業の…就業条件の整備等に関する法律」."""
        if not _AMENDING_NAME.search(name):
            return False
        now = self.title_of.get(lid, "")
        return bool(re.search(r"一部を改正|の施行に伴う|廃止", name)) or \
            SequenceMatcher(None, name, now).ratio() < 0.6

    def _title_seen_once(self, head: str, lid: str, cut: bool) -> str | None:
        """The older title of `lid` in words written only once with its number (「優生保護法（昭和二十三年法律
        第百五十六号）」), or None. Such a title is like today's or stands alone."""
        now = self.title_of.get(lid, "")
        best = None
        for s, firm in self._starts(head).items():
            name = head[s:]
            if s and head[s - 1] == now[:1] and name[:3] == now[1:4]:
                name = head[s - 1:]         # 「中」 of 中国残留邦人等の…, not of 「第三条中」
            if not firm or len(name) < 5 or _NOT_A_START.match(name) or _NOT_TITLE.search(name) \
                    or self._amends(name, lid) or _GENERIC.match(name) or _NOT_A_TITLE.search(name):
                continue
            like = SequenceMatcher(None, name, now).ratio()
            if (like >= 0.6 or s == 0 or head[:s].endswith(("前の", "後の", "旧"))) \
                    and like >= 0.3 and not (cut and s == 0 and name[:4] != now[:4]) \
                    and (best is None or like > best[0]):
                best = like, name
        return best and best[1]

    def canonical_id(self, title: str) -> str | None:
        """The law of this title today, or None."""
        lid, via = self.names.get(title, (None, None))
        return lid if via == "canonical" else None

    def adopt_definitions(self, definitions: dict) -> tuple[int, int]:
        """Short names (known without a definition in the law at hand) checked against what the
        laws themselves define: 「通則法」 is 独立行政法人通則法 in all 216 laws that define it, so it
        means that elsewhere too; 「特別措置法」 is defined in many ways, so it means nothing
        without a definition. Returns (names added or corrected, names dropped)."""
        votes: dict[str, Counter] = {}
        for defs in definitions.values():
            for short, ds in defs.by_name.items():
                if len(short) >= 3:
                    votes.setdefault(short, Counter()).update({d.target for d in ds})
        lately = {s: Counter() for s in votes}      # by law, whether before an amendment or not
        for short, count in votes.items():
            for target, n in count.items():
                lately[short][split_target(target)[0] or target] += n
        added = dropped = 0
        for short, count in votes.items():
            target, top = count.most_common(1)[0]
            total = sum(count.values())
            known = self.names.get(short)
            if known and known[1] != "alias":
                continue
            if total >= 5 and top >= 0.9 * total and split_target(target)[1:] == (None, False):
                if not known or known[0] != target:
                    self.names[short] = (target, "shared")
                    added += 1
            elif known and total >= 3 and lately[short][known[0]] < 0.6 * total:
                del self.names[short]
                dropped += 1
        for short in [n for n, (_, via) in self.names.items() if via == "alias" and _GENERIC.match(n)]:
            if short not in votes or votes[short].most_common(1)[0][1] < 5:
                del self.names[short]
                dropped += 1
        self._index()
        return added, dropped

    @staticmethod
    def _starts(head: str) -> dict[int, bool]:
        """Where a law name may start in `head`: position → True unless it follows 及び/又は/…"""
        out = {0: True}
        for k in _NAME_MAY_START.finditer(head):
            out[k.end()] = k.group(0) not in ("及び", "又は", "並びに", "若しくは")
        return {s: f for s, f in out.items() if len(head) - s >= 3 and not "぀" <= head[s] <= "ゟ"}

    def ending_at(self, text: str, end: int, min_len: int = 2) -> tuple[int, str, str] | None:
        """(start, law_id, via) of the longest known name that ends at `end`."""
        for n in self._lengths.get(text[max(0, end - 2):end], ()):
            if n < min_len:
                break
            s = end - n
            if s < 0:
                continue
            hit = self.names.get(text[s:end])
            if hit and _starts_name(text, s):
                if s and text[s - 1] in "の旧" and _OKINAWAN.search(text[max(0, s - 5):s]) \
                        or _OKINAWAN_NUMBER.match(text, end):
                    return None
                return s, hit[0], hit[1]
        return None


def before_amendment(text: str, start: int) -> bool:
    """True if the name that starts at `start` is written 「旧…」, 「改正前の…」, 「廃止前の…」."""
    return bool(_BEFORE_AMENDMENT.search(text[max(0, start - 40):start]))


def close_of(text: str, open_at: int) -> int:
    """Position after the 「）」 that closes the 「（」 at `open_at` (or the end of the text)."""
    depth = 0
    for i in range(open_at, len(text)):
        if text[i] == "（":
            depth += 1
        elif text[i] == "）":
            depth -= 1
            if depth == 0:
                return i + 1
    return len(text)


def open_before(text: str, pos: int, limit: int = 700) -> int | None:
    """Position of the 「（」 that encloses `pos`, or None."""
    depth = 0
    for i in range(pos - 1, max(-1, pos - limit), -1):
        if text[i] == "）":
            depth += 1
        elif text[i] == "（":
            if depth == 0:
                return i
            depth -= 1
    return None


def _skip_closed(text: str, end: int) -> tuple[int, int | None]:
    """`end` moved left over the parentheticals that close there, and where the first opened."""
    first = None
    while end > 0 and text[end - 1] == "）":
        depth, i = 0, end - 1
        while i >= 0:
            if text[i] == "）":
                depth += 1
            elif text[i] == "（":
                depth -= 1
                if depth == 0:
                    break
            i -= 1
        if i < 0:
            break
        first, end = i, i
    return end, first


# ---------- definitions ----------
_DEF_TAIL = re.compile(r"「([^「」\n]{1,40})」と(?:いう|いふ|する|略称する)")
_DEF_TOHA = re.compile(r"「([^「」\n]{1,40})」とは[、,]?「?([^\n。」]{2,160}?)」?を(?:いう|いい)")
# 「「労組法」、「労調法」及び「行労法」とは、それぞれ労働組合法、労働関係調整法及び行政執行法人の労働関係に関する法律をいう」
_DEF_PAIRS = re.compile(r"(?P<shorts>(?:「[^「」\n]{1,40}」(?:、|及び|又は)?){2,})とは、それぞれ(?P<full>[^。「」\n]{6,900}?)をいう")
_QUOTED = re.compile(r"「([^「」]+)」")
_AND = re.compile(r"、|及び|又は")


def _blank(text: str, a: int, b: int) -> str:
    """text[a:b] with its parentheticals blanked out, the same length."""
    out, depth = [], 0
    for ch in text[a:b]:
        depth += ch == "（"
        out.append("　" if depth else ch)
        depth -= ch == "）"
    return "".join(out)


# 「改正前国共済令<newline>…一部を改正する等の政令（平成二十七年政令第三百四十四号。以下「…」という。）第一条の規定による改正前の
# 国家公務員共済組合法施行令（…）をいう」
_DEF_TABLE = re.compile(
    r"(?:^|\n)[ 　]*([^\n「」、。（）]{1,40})\n((?:[^\n。（）]|（[^（）\n]*(?:（[^（）\n]*）[^（）\n]*)*）){2,300}?)をいう")
_ART = re.compile(rf"(附則)?第({_NUM})条((?:の{_NUM})*)(から(附則)?第({_NUM})条((?:の{_NUM})*)まで)?")
_LIMITED = re.compile(r"この(?:条|項|号|表|注|様式|別表)|次(?:条|項|号)|前(?:条|項|号)|同(?:条|項|号)|第[〇一二三四五六七八九十百千]+(?:条|項|号)")


def _path(num: str, eda: str) -> str:
    return "-".join([str(kanji_to_int(num))] + [str(kanji_to_int(x)) for x in re.findall(rf"の({_NUM})", eda or "")])


@dataclass
class Definition:
    short: str
    target: str                 # law_id or a member of OUTSIDE
    order: int                  # position of the provision in the law
    offset: int                 # position in its text
    block: str                  # 本則 or one 附則
    article: str
    limited: bool = False       # holds in this article (and `articles`) only
    quote: tuple | None = None  # written inside a quotation (読み替え): holds in it only
    articles: tuple = ()        # further articles named: 「次条及び附則第四条において」
    ranges: tuple = ()
    next_article: bool = False
    clause: str = ""
    annex: str = ""             # defined in this annex without a narrower scope


def read_scope(d: Definition, clause: str) -> Definition:
    """Read 「以下この条及び次条において」. 「以下」 alone, or with この章/節/附則, holds from here on."""
    m = _LIMITED.search(clause)
    if not m:
        return d
    d.limited = True
    d.next_article = "次条" in clause
    arts, ranges = [], []
    for a in _ART.finditer(clause):
        if a.group(4):
            ranges.append((_path(a.group(2), a.group(3)), _path(a.group(6), a.group(7))))
        arts.append(_path(a.group(2), a.group(3)))
    if re.search(rf"この条から(?:附則)?第({_NUM})条((?:の{_NUM})*)まで", clause):
        r = re.search(rf"この条から(?:附則)?第({_NUM})条((?:の{_NUM})*)まで", clause)
        ranges.append((d.article, _path(r.group(1), r.group(2))))
    r = re.search(rf"以下(?:附則)?第({_NUM})条((?:の{_NUM})*)まで", clause)
    if r:
        ranges.append((d.article, _path(r.group(1), r.group(2))))
    d.articles, d.ranges = tuple(arts), tuple(ranges)
    return d


def _key(path: str) -> tuple[int, ...]:
    return tuple(int(x) if x.isdigit() else 0 for x in path.split("-")) if path else (0,)


_ERAS = {"明治": 1867, "大正": 1911, "昭和": 1925, "平成": 1988, "令和": 2018}


def year_of(key: str | None) -> int:
    """Western year of a normalized law number (0 if it has none)."""
    m = re.match(r"(明治|大正|昭和|平成|令和)(\d+)年", key or "")
    return _ERAS[m.group(1)] + int(m.group(2)) if m else 0


def same_number(key: str, own: str | None) -> bool:
    """True if two normalized law numbers agree in era and year or in kind and number: the text
    misprints the number of a law it names in full (「災害対策基本法（昭和三十三年法律第二百二十三号）」 is
    昭和36年法律第223号). An older law of the same name differs in both."""
    a, b = (re.match(r"(\D+\d+)年(.*)$", x or "") for x in (key, own))
    return bool(a and b) and (a.group(1) == b.group(1) or a.group(2) == b.group(2))


def numbered_law(text: str, end: int, prom: re.Match, names: LawNames) -> tuple[int, str]:
    """(start of the name, target) of a law named with its number: name ends at `end`."""
    key = normalize_promulgation(prom.group(0)[1:]) or ""
    lid = names.promulgation.get(key)
    hit = names.ending_at(text, end)
    if lid is None and hit and (hit[2] == "old_name" or same_number(key, names.number_of.get(hit[1]))):
        lid = hit[1]
    start = hit[0] if hit and lid == hit[1] else max(text.rfind(ch, 0, end) for ch in "、。（）「」\n") + 1
    if lid is None:
        head = text[max(0, end - 60):end]
        return start, outside(X_AMENDING if _AMENDING_NAME.search(head) else X_UNRESOLVED,
                              law_number_key(prom.group(0)))
    before = text[max(0, start - 40):start] if hit and lid == hit[1] else text[max(0, start - 1):end]
    pre = _BEFORE_AMENDMENT.search(before) if hit and lid == hit[1] else re.search(r"(?:改正|廃止)前の", before)
    return start, PRE + lid if pre else lid


def name_target(text: str, end: int, names: LawNames, own_id: str, lookup=None,
                sole_amended: bool = False, own_act: tuple | None = None) -> str | None:
    """The law named by the words that end at `end` (a definition's name, which may be followed
    by its law number in a parenthetical): a law id, PRE + a law id, a member of OUTSIDE, or None
    when unreadable. `lookup(short)` gives short names defined earlier; `sole_amended` says the
    text belongs to an amending law known to amend only `own_id`; `own_act` is the number of that
    amending law, which 「この法律（以下「改正法」という。）」 in its 附則 names."""
    stem, first = _skip_closed(text, end)
    if first is not None:
        prom = _PROM.match(text, first)
        if prom:
            return numbered_law(text, stem, prom, names)[1]
    head = text[max(0, stem - 60):stem]
    s = _SELF.search(head)
    if s:
        if own_act and not re.search(r"(?:改正|廃止)[前後]の?$|旧$|新$", head[:s.start()]):
            return outside(X_AMENDING, own_act)
        return (PRE if _BEFORE_AMENDMENT.search(head[:s.start()]) else "") + own_id
    hit = names.ending_at(text, stem)
    if hit and hit[2] == "shared" and before_amendment(text, hit[0]):
        return X_PRE_AMENDMENT      # 「旧通則法」 is not always the older text of 通則法
    if hit:
        return (PRE if _BEFORE_AMENDMENT.search(text[max(0, hit[0] - 40):hit[0]]) else "") + hit[1]
    if lookup:
        for n in range(min(30, stem), 0, -1):
            a = stem - n
            tgt = lookup(text[a:stem]) if _starts_name(text, a) else None
            if tgt:
                if tgt in OUTSIDE or tgt.startswith(PRE):
                    return tgt
                return (PRE if _BEFORE_AMENDMENT.search(text[max(0, a - 40):a]) else "") + tgt
    if _AMENDING_NAME.search(head):
        return X_AMENDING
    m = re.search(r"(改正後の|改正前の)(?:法|令|規則|省令|府令)$", head)
    if m:       # 「この省令による改正後の規則（以下「新規則」という。）」
        return (PRE if m.group(1) == "改正前の" else "") + own_id
    m = re.search(r"(この(?:法律|政令|省令|府令|内閣府令|命令|規則)[^、。「」]{0,30}による)?改正(後|前)の[^、。（）「」]{4,}$", head)
    if m and m.group(1) and sole_amended:
        # an older name of this law: 「この省令による改正後の（old title）（以下「新規則」という。）」
        return (PRE if m.group(2) == "前" else "") + own_id
    if (m and m.group(2) == "前") or re.search(r"(?:廃止前の|旧)[^、。（）「」]{2,}$", head):
        return X_PRE_AMENDMENT
    return None


def _enclosing_quote(text: str, pos: int) -> tuple[int, int] | None:
    """Span of the outermost 「…」 around `pos`, or None."""
    depth, start = 0, None
    for i in range(pos):
        if text[i] == "「":
            depth += 1
            if depth == 1:
                start = i
        elif text[i] == "」" and depth:
            depth -= 1
    if not depth:
        return None
    for i in range(pos, len(text)):
        if text[i] == "「":
            depth += 1
        elif text[i] == "」":
            depth -= 1
            if not depth:
                return start, i + 1
    return start, len(text)


def extract_definitions(text: str) -> list[tuple[str, int, int, str]]:
    """[(short name, end of the full name, offset, scope clause)] of the law-like short names
    `text` defines."""
    out = []
    if "」と" in text:
        for m in _DEF_TAIL.finditer(text):
            short = m.group(1)
            if not _LAWLIKE.search(short) or _NOT_LAW.search(short):
                continue
            o = open_before(text, m.start())
            if o is None:
                continue
            clause = text[o + 1:m.start()]
            # the clause of this definition: after the last 。 outside nested parentheses
            depth, cut = 0, 0
            for i, ch in enumerate(clause):
                if ch == "（":
                    depth += 1
                elif ch == "）":
                    depth -= 1
                elif ch == "。" and depth == 0:
                    cut = i + 1
            clause = clause[cut:]
            if not ("以下" in clause or "において" in clause or not clause):
                continue
            if _PROM.match(text, o):
                # 「…法律（昭和…号。以下「法」という。）」: name_target reads the number from `o`
                out.append((short, close_of(text, o), m.start(), clause))
            else:
                out.append((short, o, m.start(), clause))
        for m in _DEF_TOHA.finditer(text):
            if _LAWLIKE.search(m.group(1)) and not _NOT_LAW.search(m.group(1)):
                out.append((m.group(1), m.end(2), m.start(), ""))
        for m in _DEF_PAIRS.finditer(text) if "とは、それぞれ" in text else ():
            shorts = list(_QUOTED.finditer(m.group("shorts")))
            full, a = [], m.start("full")
            for sep in _AND.finditer(_blank(text, m.start("full"), m.end("full"))):
                full.append(a + sep.start())
            full.append(m.end("full"))
            if len(full) == len(shorts):
                out += [(s.group(1), end, m.start(), "") for s, end in zip(shorts, full)
                        if _LAWLIKE.search(s.group(1)) and not _NOT_LAW.search(s.group(1))]
    if "をいう" in text and "\n" in text:
        for m in _DEF_TABLE.finditer(text):
            if _LAWLIKE.search(m.group(1)) and not _NOT_LAW.search(m.group(1)):
                out.append((m.group(1), m.end(2), m.start(1), ""))
    return out


@dataclass
class Definitions:
    """Short names of one law (or, for 人事院規則, of the rule that defines them for all)."""
    by_name: dict[str, list[Definition]] = field(default_factory=dict)
    base: "Definitions | None" = None
    # 附則 block → names defined in other laws' copies of the same amending law's 附則
    copies: dict[str, dict[str, str]] = field(default_factory=dict)
    _lengths: dict[str, list[int]] | None = None

    def add(self, d: Definition) -> None:
        self.by_name.setdefault(d.short, []).append(d)
        self._lengths = None

    def quoted_here(self, short: str, order: int) -> bool:
        """True if `short` is defined inside a quotation of the provision at `order`."""
        return any(d.quote and d.order == order for d in self.by_name.get(short, ()))

    def get(self, short: str, order: int, offset: int, block: str, article: str,
            quoted: bool = False) -> str | None:
        """Target of `short` at a provision: the nearest definition before it that holds there,
        in its own block first, then in 本則. `quoted`: the use stands inside a quotation, where a
        definition quoted earlier in the same provision holds (読み替え: 「…（以下「新法」という。）」,
        「新法第三条」)."""
        ds = self.by_name.get(short)
        if ds:
            here = (order, offset)
            if quoted:
                for d in reversed(ds):
                    if d.quote and d.order == order and d.offset <= offset:
                        return d.target
            free = [d for d in ds if not d.quote]
            for blk in ((block, "main") if block != "main" else ("main",)):
                best = None
                for d in free:
                    if d.block != blk or (d.limited and (blk != block or not self._holds(d, article))):
                        continue
                    if (d.order, d.offset) <= here:
                        best = d
                    else:
                        if best is None and not d.limited:
                            best = d        # defined further on (a definition table, 第二条)
                        if not d.limited:
                            break
                if best:
                    return best.target
        if short in self.copies.get(block, ()):
            return self.copies[block][short]
        if ds and "_at-" in article:
            # 「附則様式第三」 uses what 「附則様式第一」 defines
            for d in reversed(ds):
                if d.annex and d.block == block and d.order < order and not d.quote:
                    return d.target
        if ds:
            # A 附則 printed in part (抄) may lack its definition; take what every other
            # definition in the law agrees on. A distinctive name (four characters or more) may
            # also come from one of limited scope.
            others = {d.target for d in (ds if len(short) >= 4 else free)
                      if len(short) >= 4 or not d.limited}
            if len(others) == 1:
                only = next(iter(others))
                if split_target(only)[1:] == (None, False):
                    return only
        return self.base.get(short, 1 << 60, 0, "main", "") if self.base else None

    @staticmethod
    def _holds(d: Definition, article: str) -> bool:
        if article == d.article or article in d.articles:
            return True
        k = _key(article)
        if any(_key(a) <= k <= _key(b) for a, b in d.ranges):
            return True
        if d.next_article:              # 次条 of 第三条: 第四条, or 第三条の二
            a = _key(d.article)
            return (k == (a[0] + 1,) or (len(k) == len(a) + 1 and k[:-1] == a)
                    or (len(a) > 1 and k == a[:-1] + (a[-1] + 1,)))
        return False

    def longest_ending_at(self, text: str, end: int, order: int, offset: int, block: str,
                          article: str, quoted: bool = False) -> tuple[int, str] | None:
        """(start, target) of the longest defined short name that ends at `end`:
        「機構に係る通則法」, 「信用基金は、通則法」 → 通則法."""
        if self._lengths is None:
            sizes: dict[str, set[int]] = {}
            for s in (list(self.by_name) + list(self.base.by_name if self.base else ())
                      + [s for d in self.copies.values() for s in d]):
                if len(s) >= 2:
                    sizes.setdefault(s[-1], set()).add(len(s))
            self._lengths = {k: sorted(v, reverse=True) for k, v in sizes.items()}
        for n in self._lengths.get(text[end - 1:end], ()):
            a = end - n
            if a >= 0 and _starts_name(text, a):
                target = self.get(text[a:end], order, offset, block, article, quoted)
                if target:
                    return a, target
        return None


# ---------- the act a regulation was made under ----------
_BASIS = re.compile(r"(?:の規定)?(?:の委任)?に(?:基[づき]|基い|依り|より|伴い)|を(?:実施|施行)する")


def acts_of_enactment(enact: str, names: LawNames) -> list[str]:
    """Law ids named with a promulgation number in an enacting clause, in order: the acts and
    orders the regulation was made under."""
    out: list[str] = []
    for m in _PROM.finditer(enact):
        lid = names.promulgation.get(normalize_promulgation(m.group(0)[1:]) or "")
        if not lid:
            hit = names.ending_at(enact, m.start())
            lid = hit[1] if hit and hit[2] != "alias" else None
        if lid and lid not in out:
            out.append(lid)
    return out


# ---------- law names without an article, as antecedents of 同法 ----------
_NAME_END = re.compile(r"(?:法律|法|令|則|規程|基準|憲法)(?![律令則人定的務制学科案名文上外])")


def law_mentions(text: str, names: LawNames, own_id: str, defined=None) -> list[tuple[int, int, str]]:
    """[(start, end, target)] of the laws named in `text`, with or without an article: known
    names, short names (`defined(end)` → (start, target)), and names with a law number that is
    not in the corpus."""
    out: list[tuple[int, int, str]] = []
    for m in _NAME_END.finditer(text):
        end = m.end()
        prom = _PROM.match(text, end)
        if prom:
            s, target = numbered_law(text, end, prom, names)
            out.append((s, end, target))
            continue
        hit = names.ending_at(text, end)
        short = defined(end) if defined else None
        if hit and not (short and short[0] <= hit[0]):
            if _NAME_GOES_ON.match(text, end):
                continue
            pre = before_amendment(text, hit[0])
            out.append((hit[0], end, X_PRE_AMENDMENT if pre and hit[2] == "shared"
                        else (PRE if pre else "") + hit[1]))
        elif short:
            out.append((short[0], end, short[1]))
        elif _AMENDING_NAME.search(text[max(0, end - 60):end]) and not _SELF.search(text[max(0, end - 8):end]):
            out.append((end, end, X_AMENDING))
    # a name inside a longer one (所得税法 in 所得税法施行令) is not a mention
    return [x for i, x in enumerate(out)
            if not any(y[0] <= x[0] and x[1] < y[1] for y in out[i + 1:i + 4])]
