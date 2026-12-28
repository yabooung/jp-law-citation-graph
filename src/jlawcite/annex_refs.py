"""References to annexes and forms: 別表第一, 第三号様式の二, 別記様式第五号, 附則別表第二 (v3.9).

An annex is known by its label, read in the same way from its title and from a reference to it:
「別記第一号様式」, 「第一号様式」 and 「別記様式第一号」 are all the form 1. The words 別記/別紙 are kept in a
second, stricter label for the laws that number both.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .numerals import NUMERAL_RE, kanji_to_int

_N = NUMERAL_RE
# 「別表第一の三の項」 is row 三 of 別表第一, not 別表第一の三.
_EDA = rf"(?:(?![のノ]{_N}(?:[のノ]{_N})*の?(?:項|部|款|欄|条))(?:[のノ](?!一[般部定切時覧]){_N})+)?"
_PAREN = rf"(?:[（(]{_N}(?:の{_N})*[）)])?"

_PRE = "別記|別紙|付録|附録"

# One reference. A label without a number (「別表に掲げる」, 「様式による」) must not run into a longer word.
_REF = (
    rf"(?:(?P<pre>{_PRE}|別表(?=第{_N}号{_EDA}(?:様式|書式)(?!第)))?第(?P<n1>{_N})号?(?P<e1>{_EDA})(?P<k1>様式|書式)(?P<e1b>{_EDA})"
    rf"|(?P<pre2>{_PRE})?(?P<k2>様式|書式)第?(?P<n2>{_N})(?:号)?(?P<e2>{_EDA})(?:号)?"
    # 「別表第二様式第四」 is a form within 別表第二
    rf"|(?P<k3t>別表)第?(?P<n3t>{_N})(?P<e3t>{_EDA})(?:様式|書式)第(?P<st>{_N})(?P<ste>{_EDA})"
    rf"|(?P<k3>別表|別記|別図|別紙|付録|附録)第?(?P<n3>{_N})(?:号(?:表(?=[のノ]{_N}|[ァ-ヶ]))?)?(?P<e3>{_EDA})(?:号)?(?!様式|書式)"
    # 「様式」 alone is the word for a layout (「申請書の様式は、別記様式による」), not a reference
    r"|(?P<k4>別表|別記|別図|別紙|付録|附録)(?![第一-鿿々])"
    rf"|(?P<pre5>{_PRE})(?P<k5>様式|書式)(?!第))"
    rf"(?P<paren>{_PAREN})(?:(?P<sub>別表|付表|附表|別紙(?=第?{_N}(?!号?(?:様式|書式))))(?:第?(?P<sn>{_N})(?P<se>{_EDA}))?)?"
)
ANNEX_REF_PAT = re.compile(rf"(?P<suppl>附則)?{_REF}")
_KIND = {"別表": "T", "様式": "S", "書式": "F", "別記": "N", "別図": "G", "別紙": "P", "付録": "A", "附録": "A"}


@dataclass
class AnnexRef:
    raw: str
    span: tuple[int, int]
    label: str              # 「S3-2」
    strict: str             # the same with 別記/別紙, if written
    suppl: bool = False


def _num(first: str | None, *eda: str | None) -> str:
    if not first:
        return ""
    ns = [first] + [x for e in eda for x in re.findall(rf"[のノ]({_N})", e or "")]
    return "-".join(str(kanji_to_int(x)) for x in ns)


def _labels(m: re.Match) -> tuple[str, str]:
    g = m.groupdict()
    kind = next(g[k] for k in ("k1", "k2", "k3t", "k3", "k4", "k5") if g[k])
    pre = next((g[k] for k in ("pre", "pre2", "pre5") if g[k]), "").replace("附", "付")
    num = _num(g["n1"], g["e1"], g["e1b"]) or _num(g["n2"], g["e2"]) or _num(g["n3"], g["e3"]) or _num(g["n3t"], g["e3t"])
    out = _KIND[kind] + num
    if g["paren"]:
        out += "(" + _num(*re.fullmatch(rf"[（(]({_N})((?:の{_N})*)[）)]", g["paren"]).groups()) + ")"
    if g["st"]:
        out += "/S" + _num(g["st"], g["ste"])
    if g["sub"]:
        out += "/" + _num(g["sn"], g["se"])
    return out, pre + out


def of_supplement(title: str) -> bool:
    """Whether an annex printed after the law's own is one of its first 附則 (「附則別表第一」)."""
    return bool(re.match(r"[（(【\s]*附則", title or ""))


def annex_labels(title: str, appdx_tag: str, text: str = "") -> list[str]:
    """Labels an annex answers to, the strict one first. [] when its title has none. An annex printed in parts
    whose titles are all 「別表第十二」 has the number of the part at the head of its text: 「（五）」."""
    labels = _title_labels(title, appdx_tag)
    part = re.match(rf"\s*[（(]({_N})((?:の{_N})*)[）)]\s*(?:\n|$)", text or "")
    if part and labels and "(" not in labels[0]:
        labels.append(labels[-1] + f"({_num(*part.groups())})")
    return labels


def _title_labels(title: str, appdx_tag: str) -> list[str]:
    t = unicodedata.normalize("NFKC", title or "")
    t = re.sub(r"\([^()]*関係\)|\s.*$", "", re.sub(r"^[・\s]+|[【】]", "", t))
    whole = re.fullmatch(r"\(([^()]*)\)", t)            # 「（別記第１号様式）」
    t = re.sub(r"^附則", "", whole.group(1) if whole else t)
    t = re.sub(r"^\((別[記紙表])\)", r"\1", t)          # 「（別記）様式第１号」, 「（別表）第一号表」
    if re.fullmatch("様式|書式", t):
        return [_KIND[t]]
    m = ANNEX_REF_PAT.match(t)
    if not m:
        n = re.match(rf"第({_N})(?:号|(?=表))(表)?({_EDA})", t)      # 「第一号」 of a form, 「第三号表の二」, 「第五表」
        if not n:
            return []
        kind = "T" if n.group(2) or appdx_tag.endswith("Table") else "F" if appdx_tag.endswith("Format") else "S"
        return [kind + _num(n.group(1), n.group(3))]
    label, strict = _labels(m)
    return [strict, label] if strict != label else [label]


def extract_annex_refs(text: str) -> list[AnnexRef]:
    out = []
    if not re.search(r"別[表記図紙]|様式|書式|[付附]録", text):
        return out
    text = text.replace("千葉", "〓葉")       # 「別表第一千葉県の項」
    for m in ANNEX_REF_PAT.finditer(text):
        label, strict = _labels(m)
        out.append(AnnexRef(m.group(0), m.span(), label, strict, bool(m.group("suppl"))))
    return out


def find_annex(index: dict[str, list[str]], label: str, strict: str = "", rows: bool = False) -> list[str]:
    """Ids of the annex with this label; of all its parts when it is printed in parts
    (「別表第六」 → 別表第六（一）, 別表第六（二））; of the annex a row or a table of which is named
    (「令別表第一（一）項イ」, 「別表第一の二の表」, 「別表第十一号」 of an unnumbered 別表; the last two only
    with `rows`, set when the wording is that of a row or of the law in force)."""
    for key in (strict, label):
        if key and key in index:
            return index[key]
    if label[0] in "SF" and strict.startswith(("別記", "付録")):
        # 「別記第六号様式」, 「附録様式」 of a law whose annexes are titled 「別記第六号」, 「附録」
        kind = "N" if strict[0] == "別" else "A"
        if len(index.get(kind + label[1:], ())) == 1:
            return index[kind + label[1:]]
    if label[0] == "T" and len(index.get("別表S" + label[1:], ())) == 1:
        return index["別表S" + label[1:]]       # 「別表第一号、第二号又は第三号の様式」 of forms titled 「別表第一号様式」
    if len(label) == 1 and set(index) == {""} and len(index[""]) == 1:
        return index[""]                        # the only annex of the law, printed without a title
    whole = re.sub(r"\(.*|/.*", "", label)
    if whole != label:
        family = whole.split("-")[0] + "("
        if any(k.startswith((family, whole + "(")) for k in index):
            return []                       # its parts have titles of their own, and this is none of them
        return index.get(whole) or (find_annex(index, whole, "", rows) if rows else [])
    if label[1:] == "":
        return []
    parts = [i for key, ids in index.items() if key.startswith(label + "(") and "/" not in key for i in ids]
    if parts or not rows or label[0] not in "TNP":
        return parts
    whole = label
    while "-" in whole:
        whole = whole.rsplit("-", 1)[0]
        if whole in index:
            return index[whole] if len(index[whole]) == 1 else []
        if any(k.startswith(whole + "-") for k in index):
            return []
    kind = label[0]
    if any(re.match(kind + r"\d", k) for k in index):
        return []
    return index[kind] if len(index.get(kind, ())) == 1 else []


# What follows the number of a row or a table within an annex: 「別表第一の二の表」, 「別表八十一の項」
ROW_WORDS = re.compile(r"^(?:[のノ]?(?:項|表|部|款)|・|、[^。]{0,60}?の項)")
