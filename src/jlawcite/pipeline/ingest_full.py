"""Full-corpus ingestion: walk e-Gov XML directory → graph JSONL (v2.0).

See `docs/GRAPH_SCHEMA_V2.md` for the authoritative schema.

Usage:
    jlawcite build \
        --input data/raw/law_xml \
        --csv data/raw/law_xml/all_law_list.csv \
        --output data/parsed

Outputs:
    data/parsed/jp_nodes.jsonl          — Law / Hierarchy / Article / Paragraph /
                                          Item / SupplArticle / SupplParagraph /
                                          Attachment
    data/parsed/jp_contains_edges.jsonl — strict tree (Law-rooted)
    data/parsed/jp_cites_edges.jsonl    — citations (Phase 3 enhances resolution)
    data/parsed/jp_parse_stats.json     — per-law stats
    data/parsed/jp_cites_stats.json     — citation resolution stats
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from bisect import bisect_left
from collections import Counter
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from types import SimpleNamespace

from tqdm import tqdm

from jlawcite.amending_refs import article_owner, governor_name, names_own_articles
from jlawcite.annex_refs import ROW_WORDS, annex_labels, extract_annex_refs, find_annex, of_supplement
from jlawcite.numerals import NUMERAL_RE, kanji_to_int
from jlawcite.reading_tables import RULE_CELL, plain_view, quoted_cells, read_tables
from jlawcite.law_names import (
    _GENERIC,
    _OKINAWAN_NUMBER,
    OUTSIDE,
    PRE,
    _enclosing_quote,
    Definition,
    Definitions,
    LawNames,
    acts_of_enactment,
    before_amendment,
    extract_definitions,
    is_act,
    law_mentions,
    law_number_key,
    name_target,
    outside,
    read_scope,
    same_number,
    split_target,
)
from jlawcite.citation import (
    extract_amendments,
    extract_bare_locators,
    extract_delegations,
    extract_divisions,
    extract_law_parens,
    extract_external,
    extract_internal,
    ENUM_GAP_PAT,
    _IROHA,
    _NUM,
    _PAREN2,
    extract_referential,
)
from jlawcite.resolver import (
    LawNameIndex,
    ResolvedLaw,
    build_law_contexts,
    section_key,
    is_amending_law_name,
    load_aliases,
    normalize_promulgation,
    resolve_referential,
)
from jlawcite.parser import list_law_versions, parse_law_xml, split_current_pending

_DEFAULT_ALIAS_PATH = Path(__file__).resolve().parent.parent / "jp_law_aliases.json"


NAKED_ANAPHORA = {"法", "法律", "令", "施行令", "施行規則", "規則", "省令"}

# Short law tokens from NAKED_LAW_PAT (see citation_extractor).
_SAME_AS_LAST = {"同法", "同令", "同規則", "同省令", "同府令", "同命令", "同規程", "同条例"}
_AMENDED = {"新法": "法", "新令": "令", "新規則": "規則"}
_PRE_AMENDMENT = {"旧法", "旧令", "旧規則"}

# law_id type code → which bare token names the law itself.
def _self_token(law_id: str) -> str:
    code = law_id[3:5]
    if code == "AC":
        return "法"
    if code == "CO":
        return "令"
    return "規則"


class _Namer:
    """What the short and long law names in one provision mean (v3.9): the law's own definitions,
    the family of an act and its orders, the act a regulation was made under, and, for 同法,
    the law named last before it."""

    def __init__(self, text, law_id, order, section, suppl_tag, article, names, defs, family,
                 parents, enabling, titles, quotes, rules=None, place=None, acts=None, own_act=None,
                 act_law=None):
        self.text, self.law_id, self.order = text, law_id, order
        self.place = place or (lambda pos: pos)     # position in the node's text (see reading_tables)
        self.rules = rules or {}            # numbers of 人事院規則
        # number of an amending law → where its 附則 stands; that of the law whose 附則 this is
        self.acts, self.own_act = acts or {}, own_act
        self.act_law = act_law or {}        # those that are laws of the corpus themselves
        self.block = f"suppl:{suppl_tag or ''}" if section == "suppl" else "main"
        self.article = article
        self.names, self.defs = names, defs
        self.family, self.parents, self.enabling, self.titles = family, parents, enabling, titles
        self.quotes = quotes
        self._named: list[tuple[int, str, str]] | None = None    # (end, target, kind)
        self._cited: list[tuple[int, str, str]] = []
        self.before: _Namer | None = None       # of the text just before in the same paragraph

    def defined(self, short: str, offset: int) -> str | None:
        return self.defs.get(short, self.order, self.place(offset), self.block, self.article,
                             self.is_quoted(offset))

    def defined_ending_at(self, end: int) -> tuple[int, str] | None:
        return self.defs.longest_ending_at(self.text, end, self.order, self.place(end), self.block,
                                           self.article, self.is_quoted(end - 1))

    def is_quoted(self, pos: int) -> bool:
        return any(a <= pos < b for a, b in self.quotes)

    def cited(self, end: int, target: str, name: str = "") -> None:
        """Note a citation of another law, resolved or not, as a possible antecedent."""
        self._cited.append((end, target, _target_kind(target, name, self.titles)))

    def last_named(self, token: str, pos: int) -> str | None:
        """The law 同法/同令/… at `pos` stands for: the one of that kind named last before it.
        A law outside the corpus is an antecedent too, and then there is no target."""
        if self._named is None:
            self._named = [(e, tgt, _target_kind(tgt, self.text[s:e] or self.text[max(0, e - 4):e],
                                               self.titles))
                           for s, e, tgt in law_mentions(self.text, self.names, self.law_id,
                                                         self.defined_ending_at)]
            if self.rules and "規則" in self.text:
                # 「規則八―一八第二十四条の規定により…同規則第三条第一項」
                self._named += [(m.end(), self.rules.get(re.sub(r"[‐－−ー]", "―", m.group(1)),
                                                         "amending_law"), "R")
                                for m in _RULE_NUMBER_IN_TEXT.finditer(self.text)]
        kinds = _TOKEN_KINDS[token]
        cands = [(e, tgt) for e, tgt, k in self._named + self._cited if e <= pos and k in kinds]
        q = next(((a, b) for a, b in self.quotes if a <= pos < b), None)
        # 「…」とあるのは「租税特別措置法第四十二条の四…」と、同法第六十九条…: a law named inside a
        # quotation is not the antecedent of a 同法 outside it (v3.4). Inside one, the same
        # quotation comes first, then the ones before it (the wording being replaced), then the rest.
        out = [c for c in cands if not any(a < c[0] <= b for a, b in self.quotes)]
        if q:
            cands = [c for c in cands if q[0] < c[0]] or [c for c in cands if c not in out] or out
        else:
            cands = out
        if not _open_depth(self.text, pos):
            # 「会社法第九百三十七条…、第八百七十五条（非訟事件手続法の規定の適用除外）…同法第八百二十五条」:
            # a law named only inside a parenthetical closed since is not meant (v3.9).
            cands = [c for c in cands if not _in_closed_paren(self.text, c[0], pos)] or cands
        if not cands and self.before and not q:
            return self.before.last_named(token, len(self.before.text))     # the item or lead before (v3.9)
        return max(cands, key=lambda c: c[0])[1] if cands else None

    def parent_act(self) -> str | None:
        """The act a regulation carries out: 「○○法施行規則」 → ○○法, else from its enacting
        clause. With several acts there, the one its title names, else the first."""
        parent = self.parents.get(self.law_id)
        if parent:
            return parent
        acts = [a for a in self.enabling if is_act(a)]
        if not acts or is_act(self.law_id):
            return None
        own = self.titles.get(self.law_id, "")
        named = [a for a in acts if (t := self.titles.get(a, "")) and (t in own or len(t) > 5 and t.removesuffix("法") in own)]
        return max(named, key=lambda a: len(self.titles[a])) if named else acts[0]


def _open_depth(text: str, pos: int) -> int:
    """How many parentheses are open at `pos`, counted within the innermost quotation."""
    depth = 0
    for ch in reversed(text[max(0, pos - 1500):pos]):
        if ch == "）":
            depth -= 1
        elif ch == "（":
            depth += 1
            if depth > 0:
                return depth
        elif ch == "「" and depth == 0:
            return 0
    return 0


def _in_closed_paren(text: str, at: int, pos: int) -> bool:
    """True if `at` is inside a parenthetical that closes before `pos`."""
    depth = 0
    for ch in text[at:pos]:
        if ch == "（":
            depth += 1
        elif ch == "）":
            depth -= 1
            if depth < 0:
                return True
    return False


_TOKEN_KINDS = {"同法": "A", "同令": "OR", "同規則": "R", "同省令": "R", "同府令": "R", "同命令": "R", "同規程": "R", "同条例": "AOR"}


def _law_kind(law_id: str, title: str = "") -> str:
    """A act, O order, R rule. 出入国管理及び難民認定法 is a 政令 by number but an act by name."""
    if is_act(law_id) or title.endswith(("法", "法律")):
        return "A"
    return "O" if law_id[3:5] in ("CO", "IO") else "R"


def _target_kind(target: str, name: str, titles: dict[str, str]) -> str:
    law_id = split_target(target)[0]
    return _law_kind(law_id, titles.get(law_id, "")) if law_id else _name_kind(name)


def _name_kind(name: str) -> str:
    if name.endswith(("法", "法律", "憲法")):
        return "A"
    return "O" if name.endswith(("政令", "施行令", "勅令")) else "R"


def _collect_definitions(records: list[dict], enacting: dict[str, str], names, titles,
                         amended_by: dict[str, set[str]] | None = None, tables: dict | None = None,
                         annex_heads: dict | None = None, act_law: dict | None = None) -> dict:
    """Short names defined in each law, in document order (v3.9)."""
    out: dict[str, Definitions] = {}

    def read(text, law_id, order, block, article, sole=False, cells=(), within=False, own_act=None):
        found = extract_definitions(text)
        if not found:
            return
        defs = out.setdefault(law_id, Definitions())
        for short, end, offset, clause in found:
            target = name_target(text, end, names, law_id,
                                 lambda s: defs.get(s, order, offset, block, article), sole, own_act)
            if target is None and (short in _BARE_TOKENS and _other_law_named(text, end, enacting.get(law_id), law_id)
                                   or short in _AMENDED and _other_law_amended(text, end, law_id)):
                target = _UNRESOLVED_LAW        # 「地方鉄道法施行規則（以下「規則」という。）」: not the usual 規則
            if target:
                quote = next((c for c in cells if c[0] <= offset < c[1]), None) or _enclosing_quote(text, offset)
                d = read_scope(Definition(short, target, order, offset, block, article,
                                          quote=quote, clause=clause), clause)
                d.annex = article if within and not d.limited else ""
                d.limited = d.limited or within         # a name defined in an annex holds in that annex
                defs.add(d)

    def _other_law_named(text, end, enact, law_id):
        """True if the words that end at `end` are the name of a law the corpus does not know."""
        m = re.search(r"(?:^|[^一-鿿々ァ-ヶー])((?!改正後|この|当該)[一-鿿々ァ-ヶー][^、。「」（）\n]{2,60}(?:法律?|令|規則|規程))$",
                      text[max(0, end - 64):end])
        if not m or re.search(r"改正[前後]の|に(?:よる|基づく)", m.group(1)):
            return False
        acts = [titles.get(a, "") for a in acts_of_enactment(enact, names)] if enact else []
        return not any(SequenceMatcher(None, m.group(1), t).ratio() >= 0.75 for t in [*acts, titles.get(law_id, "")])

    def _other_law_amended(text, end, law_id):
        """「第百十九条の規定による改正後の通運事業法（以下「新法」という。）」: a law the corpus does not know"""
        m = re.search(r"第[^第、。]{1,12}条の規定による改正後の([^、。「」（）\n]{3,60}(?:法律?|令|規則|規程))$", text[max(0, end - 100):end])
        return bool(m) and SequenceMatcher(None, m.group(1), titles.get(law_id, "")).ratio() < 0.5

    for law_id, text in enacting.items():
        read(text, law_id, -1, "main", "")
    shared: dict[str, str] = {}            # act → the rule that defines words for all its rules
    for i, r in enumerate(records):
        if r["type"] not in _TEXT_BEARING:
            continue
        text = r.get("text") or ""
        if "」と" in text or "をいう" in text:
            num = act_number(r)
            spans = (tables or {}).get(r["id"], ())
            annex = r["type"] == "Attachment"
            read(text, r["law_id"], i, section_key(r), r["id"] if annex else r.get("article_path") or "",
                 bool(num) and len((amended_by or {}).get(num, ())) == 1,
                 quoted_cells(text, spans, (annex_heads or {}).get(r["id"])) if spans else (), annex, num)
        m = _SHARED_DEFINITIONS.search(text)
        if m:
            hit = names.ending_at(text, m.start())
            if hit:
                shared.setdefault(hit[1], r["law_id"])
    # The 附則 of one amending law are printed in every law it amended, often in part: the article
    # that defines 「新指定障害福祉サービス基準」 may stand in another law's copy.
    pool: dict[str, dict[str, set[str]]] = {}
    copies: dict[tuple[str, str], str] = {}
    for r in records:
        num = act_number(r)
        if num:
            copies[(r["law_id"], section_key(r))] = num
    for law_id, defs in out.items():
        for ds in defs.by_name.values():
            for d in ds:
                num = copies.get((law_id, d.block))
                if num and not d.quote and (not d.limited or len(d.short) >= 4):
                    pool.setdefault(num, {}).setdefault(d.short, set()).add(d.target)
    # What the amending law, itself in the corpus, defines in its own articles: 「新法」 in 都市計画法施行法
    for num, act in (act_law or {}).items():
        own: dict[str, set[str]] = {}
        for ds in out[act].by_name.values() if act in out else ():
            for d in ds:
                if not d.quote and not d.block.startswith("suppl:sp") and (not d.limited or len(d.short) >= 4):
                    own.setdefault(d.short, set()).add(d.target)
        for short, targets in own.items():
            pool.setdefault(num, {}).setdefault(short, targets)
    for (law_id, block), num in copies.items():
        if num in pool:
            out.setdefault(law_id, Definitions()).copies[block] = {
                s: next(iter(t)) for s, t in pool[num].items() if len(t) == 1}
    # 人事院規則一―二（用語の定義） defines 「法」, 「給与法」, … for every rule of the Authority;
    # 電波法施行規則第二条 does so for the rules made under 電波法.
    npa = next((lid for lid, title in titles.items() if title.startswith("人事院規則一―二（")), None)
    for law_id in titles:
        base = None
        if law_id[3:7] == "RJNJ":
            base = npa
        elif law_id in enacting and shared:
            acts = [a for a in (*acts_of_enactment(enacting[law_id], names), _BASIS_NOT_PRINTED.get(law_id)) if a in shared]
            base = shared[acts[0]] if acts else None
        if base and base != law_id and base in out:
            out.setdefault(law_id, Definitions()).base = out[base]
    return out


_BARE_TOKENS = frozenset({"法", "令", "規則", "施行令", "施行規則", "省令", "府令"})


def act_number(record: dict):
    """The amending law a 附則 belongs to: its number, or what is printed for it."""
    num = record.get("suppl_amend_law_num")
    return num and (law_number_key(num) or num)


_SHARED_DEFINITIONS = re.compile(r"に基[づく]く?(?:規則|命令|省令)の規定の解釈に関しては")


def _resolve_naked(er, namer: _Namer):
    """Resolve a NAKED_LAW_PAT token. Returns (ResolvedLaw | None, skip_reason | None)."""
    name = er.law_name_raw
    if name in _SAME_AS_LAST:
        hit = namer.last_named(name, er.span[0])
        lid, reason, pre = split_target(hit)
        if lid:
            return ResolvedLaw(lid, 0.85, "same_as_last", pre), None
        return None, reason if reason in _OUT_OF_SCOPE else None
    if name in _PRE_AMENDMENT:
        # Text before amendment — not in the corpus (only the current version is).
        return None, "pre_amendment"
    base = _AMENDED.get(name, name)
    title = namer.titles.get(namer.law_id, "")
    before = namer.text[max(0, er.span[0] - 40):er.span[0]]
    if name in _AMENDED and not namer.own_act:
        return None, None       # 「新法」 not defined, and no amendment of this law speaks here (v3.9)
    if name in _AMENDED and (base == _self_token(namer.law_id)
                             or title.endswith(base) and not is_act(namer.law_id)):
        return ResolvedLaw(namer.law_id, 0.85, "amended_self"), None
    if namer.block != "main" and title.endswith((base, base + "律")) and re.search(r"改正[前後]の$", before):
        # 「改正前の規則第十八条」 in the 附則 of 無線局運用規則: this rule (v3.9)
        if before.endswith("前の"):
            return None, "pre_amendment"
        return ResolvedLaw(namer.law_id, 0.85, "amended_self"), None
    if namer.own_act and getattr(er, "suppl", False) and not is_act(namer.law_id):
        # 「この政令は、法附則第一条第二号に掲げる規定の施行の日から施行する」: the act that made this amendment
        # necessary, not the one the order was made under (v3.9)
        if re.match(r"[^、。]{0,40}(?:施行の日|の施行|施行する)", namer.text[er.span[1]:er.span[1] + 60]) \
                or base not in NAKED_ANAPHORA or not namer.parents.get(namer.law_id):
            return None, None
    if base == "規則" and "_at-" in namer.article and title.endswith("規則") and namer.law_id[3:5] not in ("AC", "CO"):
        return ResolvedLaw(namer.law_id, 0.85, "own_title"), None      # 「様式第一号〔規則第七条第一項〕」 (v3.9)
    hit = _resolve_naked_anaphora_family(base, namer.law_id, namer.family, namer.parents) \
        or _enabling_law(base, namer)
    if hit is None and namer.block == "main" and base in ("規則", "施行規則") and title.endswith("施行規則"):
        hit = ResolvedLaw(namer.law_id, 0.85, "own_title")     # 「法第二条…又は規則第三条」 in the 規則 itself (v3.9)
    if hit is None and namer.block != "main" \
            and not namer.text[:er.span[0]].endswith(("に関する", "に基づく", "を定める", "に係る指定")) and base in _OWN_TOKENS.get(namer.law_id[3:5], ("規則", "省令")):
        # 「改正後の法第四十九条の八」 in the 附則 of a law that amends this act: this act (v3.9)
        if before_amendment(namer.text, er.span[0]):
            return None, "pre_amendment"
        hit = ResolvedLaw(namer.law_id, 0.85, "amended_self")
    return hit, None


_OWN_TOKENS = {"AC": ("法",), "CO": ("令",), "IO": ("令",)}
_ENFORCES = re.compile(r"(?:施行法|の施行に関する法律)$")


def _enabling_law(token: str, namer: _Namer):
    """「法」/「令」/「施行規則」 of a regulation whose title does not follow 「○○法施行規則」:
    the act named in its enacting clause, and that act's order and rule (v3.9)."""
    act = namer.parent_act()
    title = namer.titles.get(namer.law_id, "")
    if _AMENDING_TITLE.search(title):
        return None
    if token in ("法", "法律") and act is None and _ENFORCES.search(title):
        act = namer.names.canonical_id(_ENFORCES.sub("", title))        # 皇室経済法施行法 → 皇室経済法
    if token in ("令", "施行令") and title.endswith("令施行規則"):
        order = namer.names.canonical_id(title[:-4])    # 有線電気通信設備令施行規則
        if order:
            return ResolvedLaw(order, 0.85, "enabling_act")
    if token in ("法", "法律"):
        return ResolvedLaw(act, 0.85, "enabling_act") if act else None
    if token in ("令", "施行令"):
        orders = [o for o in namer.enabling if o[3:5] == "CO"]
        target = orders[0] if len(orders) == 1 else namer.family.get(act, {}).get("政令")
    else:
        target = namer.family.get(act, {}).get("省令")
    return ResolvedLaw(target, 0.85, "enabling_act") if target and target != namer.law_id else None


def _resolve_naked_anaphora_family(
    naked_name: str,
    src_law_id: str,
    family_index: dict,
    reverse_family: dict,
):
    """v2.2 anaphora cross-family — naked '法/令/施行令' 등을 source family transform.

    - source 가 child (시행령/시행규칙) + naked '法' → parent (모법) 로 resolve
    - source 가 parent (모법) + naked '令/施行令' → 政令 child 로 resolve
    - source 가 parent + naked '規則/施行規則' → 省令 child 로 resolve
    - source 가 child + naked sibling kind → 같은 parent 의 다른 child (sibling)
    """
    if naked_name not in NAKED_ANAPHORA:
        return None
    if naked_name in {"法", "法律"}:
        parent = reverse_family.get(src_law_id)
        if parent:
            return ResolvedLaw(parent, 0.85, "anaphora_family")
        return None
    if naked_name in {"令", "施行令"}:
        target = family_index.get(src_law_id, {}).get("政令")
        if target:
            return ResolvedLaw(target, 0.85, "anaphora_family")
    if naked_name in {"規則", "施行規則", "省令"}:
        target = family_index.get(src_law_id, {}).get("省令")
        if target:
            return ResolvedLaw(target, 0.85, "anaphora_family")
    parent = reverse_family.get(src_law_id)
    if parent:
        if naked_name in {"令", "施行令"}:
            target = family_index.get(parent, {}).get("政令")
            if target and target != src_law_id:
                return ResolvedLaw(target, 0.80, "anaphora_family")
        if naked_name in {"規則", "施行規則", "省令"}:
            target = family_index.get(parent, {}).get("省令")
            if target and target != src_law_id:
                return ResolvedLaw(target, 0.80, "anaphora_family")
    return None


def _load_old_names_from_csv(csv_fp: Path) -> dict[str, str]:
    """Read CSV col[4] '旧法令名' and map each previous name → current law_id.

    Returns dict[old_name → law_id]. Multiple comma-separated old names per
    row are split. Conflicts are resolved by latest 施行日 (already enforced
    upstream by find_law_xmls when CSV is provided, so we just take last).
    """
    import csv as _csv
    out: dict[str, str] = {}
    if not csv_fp or not csv_fp.exists():
        return out
    with csv_fp.open(encoding="utf-8-sig") as f:
        r = _csv.reader(f)
        try:
            next(r)
        except StopIteration:
            return out
        for row in r:
            if len(row) < 13:
                continue
            old_field = row[4]
            law_id = row[11]
            if not old_field or not law_id:
                continue
            for old_name in old_field.split(","):
                old_name = old_name.strip()
                if old_name:
                    out[old_name] = law_id
    return out


_FIRST_SUPPL = "first"      # the tag, while parsing, of an annex of the law's first 附則

# Node types that carry text and so need citation extraction (annexes, and the enacting clause of a
# law node, since v3.9).
_TEXT_BEARING = {"Paragraph", "SupplParagraph", "Item", "Attachment"}

# Article-equivalents (parent of paragraphs) — used as fallback target.
_ARTICLE_LEVEL = {"Article", "SupplArticle"}


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _record_to_node_dict(rec) -> dict:
    """ParsedRecord → flat node dict (matches GraphNode field set)."""
    d = {
        "id": rec.id,
        "type": rec.type,
        "title": rec.title,
        "text": rec.text or "",
        "law_id": rec.law_id,
        "parent_id": rec.parent_id,
        "section": rec.section or "main",
        "article_path": rec.article_path,
        "paragraph_num": rec.paragraph_num,
        "item_num": rec.item_num,
        "suppl_tag": rec.suppl_tag,
        "is_active": rec.is_active,
        "jurisdiction": rec.jurisdiction,
        "schema_version": "v2.0",
    }
    # Enrich from raw_attributes (mst_id, law_title, etc.)
    for k in ("mst_id", "law_title", "level", "level_path", "appdx_tag",
              "attachment_subtype", "synthetic", "promulgation_no",
              "item_path", "suppl_amend_law_num", "abbrevs"):
        if k in rec.raw_attributes:
            d[k] = rec.raw_attributes[k]
    return d


def main():
    ap = argparse.ArgumentParser(description="JP full-corpus ingest (v2.0)")
    ap.add_argument("--input", required=True, type=Path,
                    help="e-Gov XML base directory (data/raw/law_xml)")
    ap.add_argument("--csv", type=Path, default=None,
                    help="all_law_list.csv (optional, improves law_name)")
    ap.add_argument("--output", required=True, type=Path,
                    help="Output directory (data/parsed)")
    ap.add_argument("--limit", type=int, default=None,
                    help="Limit number of XMLs (for testing)")
    ap.add_argument("--no-cites", action="store_true",
                    help="Skip 2-pass citation extraction (faster, edges-only)")
    ap.add_argument("--aliases", type=Path, default=_DEFAULT_ALIAS_PATH,
                    help="Path to law alias JSON (default: src/jlawcite/jp_law_aliases.json)")
    ap.add_argument("--dump-unresolved", action="store_true",
                    help="Write jp_unresolved_cites.jsonl (every unresolved citation with "
                         "context) for diagnosis")
    ap.add_argument("--as-of", default=date.today().strftime("%Y%m%d"),
                    help="YYYYMMDD reference date: ingest the version in force on this "
                         "date; later versions go to jp_pending_versions.jsonl (default: today)")
    ap.add_argument("--dump-mentions", action="store_true",
                    help="Write jp_mentions.jsonl (every resolved citation with its character "
                         "span, before duplicates are dropped) for evaluation")
    args = ap.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    corpus = parse_corpus(args)
    if args.no_cites:
        print("[ingest] --no-cites set, skipping CITES extraction", file=sys.stderr)
        return
    link_corpus(args, corpus)


def parse_corpus(args) -> SimpleNamespace:
    """Pass 1: read every XML, write the nodes and CONTAINS edges, and return what pass 2 needs."""
    # ---------- Load resolver assets ----------
    aliases = load_aliases(args.aliases) if args.aliases else {}
    print(f"[ingest] Loaded {len(aliases)} aliases from {args.aliases}", file=sys.stderr)

    old_names = _load_old_names_from_csv(args.csv) if args.csv else {}
    print(f"[ingest] Loaded {len(old_names)} 旧法令名 mappings from CSV",
          file=sys.stderr)

    # ---------- Pass 1: parse all XMLs ----------
    all_records: list[dict] = []
    all_contains_edges: list[dict] = []
    all_stats: list[dict] = []
    law_name_to_id: dict[str, str] = {}
    promulgation_to_id: dict[str, str] = {}
    enacting: dict[str, str] = {}          # law_id → enacting clause (制定文)
    tables: dict[str, list[tuple[int, int]]] = {}       # node id → where its tables stand in its text
    # (law_id, suppl_tag of the 附則 the annex belongs to, or None) → {label: node ids}
    annexes: dict[tuple[str, str | None], dict[str, list[str]]] = {}

    # v2 specificity-aware index, scoped so 本則 and each 附則 block never mix:
    # scope + (art_path,)                    → Article id
    # scope + (art_path, pnum)               → Paragraph id
    # scope + (art_path, pnum, item_path)    → Item id
    # scope = ("M", law_id) for 本則, ("S", law_id, suppl_tag) for a 附則 block.
    article_index: dict[tuple, str] = {}
    # law_id → suppl_tag of the original (enactment) 附則, i.e. the first block
    # without AmendLawNum. 「附則第N条」 in 本則 text points there.
    original_suppl: dict[str, str] = {}

    # One version per law (in force at --as-of) goes into the graph; versions
    # with a later 施行日 are emitted as pending-amendment metadata.
    selected: list[tuple] = []
    for versions in list_law_versions(args.input, args.csv).values():
        selected.append(split_current_pending(versions, args.as_of))
    selected.sort(key=lambda t: t[0].law_id)
    if args.limit:
        selected = selected[: args.limit]

    pending_records: list[dict] = []
    for current, pending, _ in selected:
        prev = current
        for v in pending:
            pending_records.append({
                "law_id": v.law_id,
                "law_title": v.law_name,
                "mst_id": v.mst_id,
                "enforcement_date": v.enforcement_date,
                "enforcement_note": v.enforcement_note,
                "amend_law_name": v.amend_law_name,
                "amend_law_num": v.amend_law_num,
                "amend_promulgation_date": v.amend_promulgation_date,
                "supersedes_mst_id": prev.mst_id,
                "url": v.url,
                "xml_relpath": v.xml_path.relative_to(args.input).as_posix(),
            })
            prev = v

    print(f"[ingest] as_of={args.as_of}: {len(selected)} laws "
          f"({sum(1 for *_, f in selected if not f)} not yet in force), "
          f"{len(pending_records)} pending versions", file=sys.stderr)

    for current, pending, in_force in tqdm(selected, desc="Parse XML"):
        records, edges, stats = parse_law_xml(current.xml_path, current.law_name or None)
        if stats.error:
            tqdm.write(f"[skip] {xml_path.name}: {stats.error}")
            continue

        law_id = None
        for rec in records:
            if rec.type == "Law":
                law_id = rec.id
                if rec.raw_attributes.get("enact"):
                    enacting[law_id] = rec.raw_attributes["enact"]
                law_name_to_id[rec.title] = law_id
                prom = rec.raw_attributes.get("promulgation_no")
                if prom:
                    norm = normalize_promulgation(prom)
                    if norm:
                        promulgation_to_id[norm] = law_id

            # Build specificity-aware index.
            if rec.law_id and rec.article_path:
                if rec.section == "suppl":
                    scope = ("S", rec.law_id, rec.suppl_tag)
                    if (rec.type == "SupplArticle"
                            and "suppl_amend_law_num" not in rec.raw_attributes):
                        original_suppl.setdefault(rec.law_id, rec.suppl_tag)
                else:
                    scope = ("M", rec.law_id)
                if rec.type in _ARTICLE_LEVEL:
                    article_index[scope + (rec.article_path,)] = rec.id
                elif rec.type in ("Paragraph", "SupplParagraph") and rec.paragraph_num:
                    article_index[scope + (rec.article_path, rec.paragraph_num)] = rec.id
                elif rec.type == "Item" and rec.paragraph_num:
                    item_path = rec.raw_attributes.get("item_path") or str(rec.item_num)
                    article_index[scope + (rec.article_path, rec.paragraph_num,
                                           item_path)] = rec.id
                    # 第N条第K号 (no paragraph): the item, when only one paragraph has it;
                    # "" marks an item number found in several paragraphs (v3.6).
                    k = scope + (rec.article_path, None, item_path)
                    article_index[k] = "" if k in article_index else rec.id

            if rec.type == "Attachment" and rec.law_id:
                # 「附則別表第一」 printed after the law's own annexes is one of its first 附則
                first = not rec.suppl_tag and of_supplement(rec.title)
                here = annexes.setdefault((rec.law_id, _FIRST_SUPPL if first else rec.suppl_tag), {})
                untitled = [""] if (rec.title or "0") == "0" else []
                for label in annex_labels(rec.title, rec.raw_attributes["appdx_tag"], rec.text) or untitled:
                    here.setdefault(label, []).append(rec.id)
            if rec.raw_attributes.get("tables"):
                tables[rec.id] = rec.raw_attributes["tables"]

            node = _record_to_node_dict(rec)
            if rec.type == "Law":
                node["enforcement_date"] = current.enforcement_date
                node["is_active"] = in_force
                node["pending_version_count"] = len(pending)
                node["next_enforcement_date"] = pending[0].enforcement_date if pending else None
            all_records.append(node)

        for src, tgt, rel in edges:
            all_contains_edges.append({"source": src, "target": tgt, "rel": rel})

        all_stats.append({
            "law_id": law_id,
            "law_name": stats.law,
            "articles": stats.articles,
            "paragraphs": stats.paragraphs,
            "items": stats.items,
            "suppl_articles": stats.suppl_articles,
            "suppl_paragraphs": stats.suppl_paragraphs,
            "suppl_items": stats.suppl_items,
            "hierarchy": stats.hierarchy,
            "attachments": stats.attachments,
            "skipped": stats.skipped,
            "dup_ids": stats.dup_ids,
        })

    for law, tag in [k for k in annexes if k[1] == _FIRST_SUPPL]:
        to = annexes.setdefault((law, original_suppl.get(law, "")), {})
        for label, ids in annexes.pop((law, tag)).items():
            to.setdefault(label, []).extend(ids)

    # ---------- Pass 1 outputs ----------
    nodes_fp = args.output / "jp_nodes.jsonl"
    contains_fp = args.output / "jp_contains_edges.jsonl"
    stats_fp = args.output / "jp_parse_stats.json"

    write_jsonl(nodes_fp, all_records)
    write_jsonl(contains_fp, all_contains_edges)
    write_jsonl(args.output / "jp_pending_versions.jsonl", pending_records)
    stats_fp.write_text(
        json.dumps({
            "as_of": args.as_of,
            "totals": {
                "pending_versions": len(pending_records),
                "laws_not_yet_in_force": sum(1 for *_, f in selected if not f),
                "laws": sum(1 for r in all_records if r["type"] == "Law"),
                "hierarchy": sum(1 for r in all_records if r["type"] == "Hierarchy"),
                "articles": sum(1 for r in all_records if r["type"] == "Article"),
                "paragraphs": sum(1 for r in all_records if r["type"] == "Paragraph"),
                "items": sum(1 for r in all_records if r["type"] == "Item"),
                "suppl_articles": sum(1 for r in all_records if r["type"] == "SupplArticle"),
                "suppl_paragraphs": sum(1 for r in all_records if r["type"] == "SupplParagraph"),
                "attachments": sum(1 for r in all_records if r["type"] == "Attachment"),
            },
            "per_law": all_stats,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[ingest] Pass 1 done. {len(all_records):,} nodes, "
          f"{len(all_contains_edges):,} CONTAINS edges", file=sys.stderr)

    return SimpleNamespace(
        all_records=all_records, law_name_to_id=law_name_to_id,
        promulgation_to_id=promulgation_to_id, article_index=article_index,
        original_suppl=original_suppl, annexes=annexes, tables=tables,
        aliases=aliases, old_names=old_names, enacting=enacting)


def link_corpus(args, corpus: SimpleNamespace, only_laws: set[str] | None = None) -> None:
    """Pass 2: extract and resolve the citations. `only_laws` limits the citing laws (development)."""
    all_records = corpus.all_records
    law_name_to_id, promulgation_to_id = corpus.law_name_to_id, corpus.promulgation_to_id
    article_index, original_suppl = corpus.article_index, corpus.original_suppl
    annexes, tables = corpus.annexes, corpus.tables
    aliases, old_names = corpus.aliases, corpus.old_names

    # ---------- Build resolution assets ----------
    # Official short names from LawTitle@Abbrev (激甚法 → 激甚災害に…法律).
    # A short name claimed by two laws is ambiguous and skipped.
    abbrev_claims: dict[str, set[str]] = {}
    for r in all_records:
        if r["type"] == "Law":
            for ab in r.get("abbrevs") or []:
                abbrev_claims.setdefault(ab, set()).add(r["title"])
    official = {ab: next(iter(t)) for ab, t in abbrev_claims.items()
                if len(t) == 1 and ab not in law_name_to_id}
    aliases = {**official, **aliases}   # curated aliases win
    print(f"[ingest] Official abbreviations (LawTitle@Abbrev): {len(official):,}",
          file=sys.stderr)
    law_contexts = build_law_contexts(all_records)

    # Short names each law defines, with the part of the law they hold in (v3.9).
    known_law_ids = {r["id"] for r in all_records if r["type"] == "Law"}
    law_titles = {r["id"]: r["title"] for r in all_records if r["type"] == "Law"}
    names = LawNames(law_name_to_id, {n: i for n, i in old_names.items() if i in known_law_ids},
                     aliases, promulgation_to_id)
    learned = names.learn_old_titles(r["text"] for r in all_records if r.get("text"))
    derived = names.derive_old_titles()
    print(f"[ingest] Older titles read from law numbers: {len(learned):,}; of orders and rules named after "
          f"those acts: {len(derived):,}", file=sys.stderr)
    # Amending laws known to have articles of their own (v3.8): they amended several laws in the
    # corpus, or their 附則 says 「第N条の規定による改正」.
    amended_by: dict[object, set[str]] = {}
    with_articles: set[tuple[str, str]] = set()
    printed: dict[object, Counter] = {}     # amending law → the 附則 blocks it is printed in, by size
    for r in all_records:
        num = act_number(r)
        if num:
            amended_by.setdefault(num, set()).add(r["law_id"])
            printed.setdefault(num, Counter())[(r["law_id"], r.get("suppl_tag"))] += 1
            if names_own_articles(r.get("text") or ""):
                with_articles.add((r["law_id"], r.get("suppl_tag")))
    # The 附則 of an amending law, the fullest copy first (v3.9)
    acts = {num: sorted(blocks, key=lambda b: (-blocks[b], not is_act(b[0]), b))
            for num, blocks in printed.items() if isinstance(num, tuple)}
    # An amending law may be in the corpus itself (整備法, 施行法, an act that amended others in its 附則): its
    # own articles are then in the graph, and its 附則 there is the first copy (v3.9).
    act_law: dict[tuple, str] = {}
    for r in all_records:
        num = law_number_key(r.get("promulgation_no")) if r["type"] == "Law" else None
        if num in acts:
            act_law[num] = r["id"]
            if r["id"] in original_suppl:
                acts[num].insert(0, (r["id"], original_suppl[r["id"]]))
    article_index = _Copies(article_index, acts)
    annex_heads = _annex_heads(all_records, annexes, tables, names, law_titles)
    definitions = _collect_definitions(all_records, corpus.enacting, names, law_titles, amended_by, tables,
                                       annex_heads, act_law)
    print(f"[ingest] Short names defined: "
          f"{sum(len(v) for d in definitions.values() for v in d.by_name.values()):,} "
          f"across {len(definitions):,} laws", file=sys.stderr)

    added, dropped = names.adopt_definitions(definitions)
    print(f"[ingest] Short names shared by the corpus: {added:,} added, {dropped:,} ambiguous ones "
          "dropped", file=sys.stderr)
    name_index = LawNameIndex(
        canonical_to_id=law_name_to_id,
        promulgation_to_id=promulgation_to_id,
        alias_to_canonical={a: t for a, t in aliases.items() if a in names.names},
        old_to_id=old_names,
    )

    # Law family map: source_law_id → {'政令': cabinet_order_law_id, '省令': ..., ...}
    # Used by DELEGATES_TO resolution. Built from title suffix matching.
    family_index = _build_family_index(law_name_to_id)
    print(f"[ingest] Family index: {sum(len(v) for v in family_index.values())} relations",
          file=sys.stderr)

    # v2.2 — child → parent reverse map (anaphora_family 의 'naked 法' → parent resolve)
    reverse_family: dict[str, str] = {}
    for parent_id, kinds in family_index.items():
        for _kind, child_id in kinds.items():
            reverse_family[child_id] = parent_id
    print(f"[ingest] Reverse family (child→parent): {len(reverse_family)}", file=sys.stderr)

    # ---------- Pass 2: citation extraction ----------
    print("[ingest] Pass 2: extracting CITES / DELEGATES_TO / REFERS_TO_ATTACHMENT...",
          file=sys.stderr)
    delegates_edges: list[dict] = []
    attaches_edges: list[dict] = []
    amends_edges: list[dict] = []

    cites_edges: list[dict] = []
    cites_stats = _Tally({
        "internal_resolved_exact": 0,
        "internal_resolved_paragraph_to_article": 0,
        "internal_unresolved": 0,
        "external_resolved_exact": 0,
        "external_resolved_paragraph_to_article": 0,
        "external_unresolved_law": 0,         # law_name not found
        "external_unresolved_target": 0,      # law found but article not in index
        "referential_resolved": 0,
        "referential_unresolved": 0,
        "referential_self": 0,
        "by_via": _Tally({"promulgation": 0, "canonical": 0, "old_name": 0,
                          "alias": 0, "prefix_stripped": 0, "suffix": 0,
                          "anaphora_family": 0, "same_as_last": 0, "amended_self": 0}),
        # Out of KPI scope (target text is not in the corpus / ambiguous):
        "external_pre_amendment": 0,          # 旧法第N条 — pre-amendment text
        "external_amending_law": 0,           # 改正法第N条 — amending acts are not in e-Gov
        "internal_amend_suppl_resolved": 0,   # 第N条 inside an amending law's 附則
        "internal_amend_suppl_unresolved": 0,
        "internal_amending_law": 0,           # 「第一条の規定による改正後の」 — the amending law's own (v3.8)
        "internal_amend_suppl_other_law": 0,  # 「第三条中○○法…、第十条の改正規定」 — another amended law (v3.8)
    })

    deleted_ids = _deleted_provisions(all_records)
    wording = _Wording(all_records)
    rules_by_number = _rules_by_number(law_name_to_id)
    text_records = [(i, r) for i, r in enumerate(all_records)
                    if (r["type"] in _TEXT_BEARING or r["type"] == "Law") and r.get("text")
                    and (only_laws is None or r["law_id"] in only_laws)]
    unresolved_dump: list[dict] = []

    def note_unresolved(kind: str, rec: dict, span: tuple[int, int], raw: str, **extra):
        unresolved_dump.append({"kind": kind, "source": rec["id"], "raw": raw, "span": span, **extra})
    enabling = _enabling_laws(corpus.enacting, names, reverse_family)
    no_definitions = Definitions()

    order_of = {r["id"]: i for i, r in enumerate(all_records)}

    # short names the other regulations under the same act define (電波法: 「設備規則」) (v3.9)
    siblings: dict[tuple[str, str], set[str]] = {}
    for lid, defs in definitions.items():
        for act in enabling.get(lid, ()):
            for short, ds in defs.by_name.items():
                if len(short) > 3:
                    siblings.setdefault((act, short), set()).update(d.target for d in ds if not d.quote)

    def namer_at(text: str, law_id: str, order: int, rec: dict, quotes, place=None) -> _Namer:
        namer = _namer_at(text, law_id, order, rec, quotes, place)
        namer.siblings = siblings
        return namer

    def _namer_at(text: str, law_id: str, order: int, rec: dict, quotes, place=None) -> _Namer:
        return _Namer(text, law_id, order, rec.get("section") or "main", rec.get("suppl_tag"),
                      rec["id"] if rec["type"] == "Attachment" else rec.get("article_path") or "",
                      names, definitions.get(law_id, no_definitions),
                      family_index, reverse_family, enabling.get(law_id, ()), law_titles, quotes,
                      rules_by_number if law_id[3:7] == "RJNJ" else None, place, acts, act_number(rec), act_law)

    def act_suppl(act: str, ref, law_id: str):
        """(scope, (target, fallback level)) of a provision of the 附則 of an amending law: as printed
        in the citing law, else in the fullest copy that has it (v3.9)."""
        best = None
        for law, tag in sorted(acts.get(getattr(act, "number", None), ()), key=lambda b: b[0] != law_id):
            scope = ("S", law, tag)
            hit = _resolve_target(article_index, scope, ref.article_path, ref.paragraph, ref.item_path)
            if hit and (best is None or hit[1] == "exact"):
                best = scope, hit
                if hit[1] == "exact":
                    break
        return best

    def link_act_suppl(act: str, ref, rec: dict, explicit: list, anchors: list) -> bool:
        """Link 「改正法附則第三条」, if the corpus has that provision."""
        found = act_suppl(act, ref, rec["law_id"])
        if not found:
            return False
        scope, (tgt_id, fb) = found
        explicit.append((ref.span[1], scope, ref.article_path, ref.paragraph, ref.item_path, True))
        anchors.append((ref.span[1], act, True))
        if tgt_id != rec["id"]:
            cites_edges.append({
                "source": rec["id"], "target": tgt_id, "rel": "CITES", "raw": ref.raw, "span": ref.span,
                "fallback_level": fb, "confidence": 0.9, "extracted_from": "EXTERNAL_FULL_PAT/amending_suppl"})
        cites_stats[f"external_resolved_{fb}"] = cites_stats.get(f"external_resolved_{fb}", 0) + 1
        cites_stats["by_via"]["amending_suppl"] = cites_stats["by_via"].get("amending_suppl", 0) + 1
        return True

    again: list[dict] = []
    readings: list[dict] = []           # what quoted wording cites, for _settle_readings (v3.9)
    outputs = [cites_edges, attaches_edges, delegates_edges, amends_edges, unresolved_dump, readings]
    mark: tuple | None = None
    last_namer: tuple = ("", None, "")      # (paragraph, the names in its lead or the item before, where)
    list_laws: dict[str, str] = {}      # {paragraph: the other law whose provisions its items list}
    passing = SimpleNamespace(explicit=[], tables=tables, annex_heads=annex_heads, outputs=outputs,
                              own_id="", titles=law_titles, index=article_index,
                              is_law=lambda words: _known_law(words, names), wording=wording, names=names,
                              known=known_law_ids, parents=reverse_family, family=family_index,
                              original_suppl=original_suppl)
    for order, rec, view, inside in _views(tqdm(text_records, desc="Extract cites"), again, passing):
        text = view.text
        cites_stats.start = view.start
        # `inside`: {quotation: the citation of another law's provision it is read into}, known
        # once the provision has been read; it is then read again (v3.9).
        if inside:
            for out, n in zip(outputs, mark[0]):
                del out[n:]
            by_via = cites_stats["by_via"]
            cites_stats.clear()
            cites_stats.update(mark[1])
            by_via.clear()
            by_via.update(mark[1]["by_via"])
            dict.__setitem__(cites_stats, "by_via", by_via)
        elif "中「" in text:
            mark = ([len(x) for x in outputs],
                    {k: dict(v) if isinstance(v, dict) else v for k, v in cites_stats.items()})
        src_law_id = rec["law_id"]
        src_key = rec["id"]
        src_section = rec.get("section") or "main"
        src_art_path = rec.get("article_path") or ""
        src_pnum = rec.get("paragraph_num")
        # In an amending law's 附則 block, bare 第N条 may mean the amending
        # law's own articles, which are not in the corpus.
        in_amend_suppl = src_section == "suppl" and bool(rec.get("suppl_amend_law_num"))
        amending_act = act_law.get(act_number(rec)) if in_amend_suppl else None
        own_suppl_scope = (("S", src_law_id, rec.get("suppl_tag")) if in_amend_suppl
                           else _suppl_scope(original_suppl, src_law_id))
        own_scope = (("S", src_law_id, rec.get("suppl_tag")) if src_section == "suppl"
                     else ("M", src_law_id))
        src_skey = section_key(rec)
        src_item_path = rec.get("item_path") or (
            str(rec["item_num"]) if rec.get("item_num") is not None else None)
        # Explicit citations in this text, for 同条/同項/同号 antecedents:
        # (span_end, scope, art_path, pnum, item_path, names_article)
        # names_article is False for 前項/次項/同項 — 同条 skips those.
        # scope ("X", reason) marks a citation of a law outside the corpus
        # (旧法第N条, an amending act, an unresolved name): it is still the
        # antecedent of a following 同条/同項/同号, which then has no target.
        explicit: list[tuple] = []
        passing.explicit = explicit
        # (span_end, outcome) of external citations, for enumeration carryover
        # into following bare 第N条 (「会社法第十条、第十一条」). outcome is the
        # law_id, or an out-of-scope reason / _UNRESOLVED_LAW when the law of
        # the first citation could not be resolved (the rest stay external).
        # Internal citations are anchors too (_SELF), so 「附則第三条、第六条」
        # keeps the 附則 scope. Entries: (span_end, outcome, is_suppl).
        ext_anchors: list[tuple[int, str, bool]] = []
        # ends of citations whose law is written short (同法, 「法」 defined in this law, bare
        # 法/令), and of the bare articles carried from them (v3.5)
        abbrev_ends: set[int] = set()
        word_ends: set[int] = set()        # ends of articles in amended words, whose law is a guess
        old_ends: set[int] = set()      # and of those of a text before an amendment (v3.9)

        quoted_ext = _quote_spans(text)
        # Laws named so far, with or without an article, for 同法/同令 (v3.9).
        namer = namer_at(text, src_law_id, order, rec, quoted_ext, view.place)
        if rec["type"] in ("Paragraph", "SupplParagraph", "Item") and not view.row:
            lead_key = src_key.split("_i")[0]
            if rec["type"] == "Item" and last_namer[0] == lead_key:
                namer.before = last_namer[1] if last_namer[2] != src_key else last_namer[1].before
            last_namer = lead_key, namer, src_key
        row_law = None              # 「災害対策基本法（昭和…号） | 第二条第一号」: the law of the row (v3.9)
        if view.law:
            a, z = view.law
            z = text.rfind("（", a, z) if text[z - 1:z] == "）" and text.rfind("（", a, z) > a else z
            row_law = split_target(name_target(text, view.law[1], names, src_law_id,
                                               lambda s: namer.defined(s, z)))
            rule = RULE_CELL.fullmatch(text, *view.law)
            if rule:
                row_law = rules_by_number.get(re.sub(r"[－ー‐−]", "―", rule.group(1))), None, False

        ext_refs, spans = extract_external(text)
        returned_spans: set[tuple[int, int]] = set()
        for er in ext_refs:
            cites_stats.at(er.span)
            own = _SELF_NAME.search(er.law_name_raw)
            # In an amending law's 附則, 「この省令第一条」 is the amending law's article.
            own_amend = bool(own) and in_amend_suppl
            if own and not own_amend \
                    and not _PRE_AMENDMENT_PREFIX.search(er.law_name_raw[:own.start()].rstrip()):
                # 「この政令第百条の二」「この省令第三条」: this law's own article —
                # give the span back to the internal extractor (v3.4).
                returned_spans.add(er.span)
                continue
            if own_amend and amending_act and not er.suppl:
                resolved, skip = ResolvedLaw(amending_act, 0.9, "amending_act"), None
            elif own_amend:
                resolved, skip = None, outside("amending_law", act_number(rec))
            elif own:
                resolved, skip = None, "pre_amendment"   # 「改正前のこの法律第十一条」
            elif row_law and row_law[0] and rec["type"] == "Attachment" and er.law_name_raw in NAKED_ANAPHORA \
                    and er.span[0] >= view.law[1]:
                # 「医薬品…法施行令 | 第十一条第四項の規定により…法第五十六条第七項の規定による公表」: the row's 法 (v3.9)
                resolved, skip = _resolve_naked_anaphora_family(
                    er.law_name_raw, row_law[0], family_index, reverse_family), None
            else:
                resolved, skip = _resolve_ext_name(er, namer, name_index)
                base = next((b for (a, z), b in inside.items() if a <= er.span[0] < z), None)
                if base and er.law_name_raw not in _SAME_AS_LAST \
                        and (resolved is None or resolved.via in _ABBREV_VIAS) \
                        and not namer.defs.quoted_here(er.law_name_raw, order):
                    # 「同令第二十九条中「法第二十二条第三項」とあるのは」: 法 as 同令 defines it (v3.9)
                    hit = _resolve_target(article_index, *base[1:5])
                    there = all_records[order_of[hit[0]]] if hit else None
                    r2, skip2 = _resolve_ext_name(er, namer_at(
                        text, base[1][1], order_of[hit[0]], there, quoted_ext), name_index) \
                        if there else (None, None)
                    here = resolved and resolved.law_id in known_law_ids and _resolve_target(
                        article_index, _suppl_scope(original_suppl, resolved.law_id) if er.suppl
                        else ("M", resolved.law_id), er.article_path, er.paragraph, er.item_path)
                    away = r2 and r2.law_id in known_law_ids and _resolve_target(
                        article_index, _suppl_scope(original_suppl, r2.law_id) if er.suppl
                        else ("M", r2.law_id), er.article_path, er.paragraph, er.item_path)
                    if here and here[1] == "exact" and not (away and away[1] == "exact"):
                        pass        # 「…とあるのは「令附則第五条第一項において準用する…」」: this law's 令
                    elif r2 or skip2 or not is_act(base[1][1]):
                        resolved, skip = r2, skip2
                        if r2:
                            r2.via = "quoted_law"
            if skip or resolved is None or resolved.law_id not in known_law_ids:
                if not (er.linebreak and not skip):
                    namer.cited(er.span[1], skip or _UNRESOLVED_LAW, er.law_name_raw)
            else:
                namer.cited(er.span[1], (PRE if resolved.pre_amendment else "") + resolved.law_id)
            if skip:
                if er.suppl and link_act_suppl(skip, er, rec, explicit, ext_anchors):
                    continue
                cites_stats[f"external_{skip}"] = cites_stats.get(f"external_{skip}", 0) + 1
                ext_anchors.append((er.span[1], skip, er.suppl))
                explicit.append((er.span[1], ("X", skip), er.article_path, er.paragraph,
                                 er.item_path, True))
                continue
            if (resolved is None or resolved.law_id not in known_law_ids) and er.linebreak:
                # 「…従うべき基準<newline>第六条の四」: a column heading that is no
                # law, then this law's own article — give the span back (v3.4).
                returned_spans.add(er.span)
                continue
            if resolved is None or resolved.law_id not in known_law_ids:
                # (old-name CSV mappings can point at laws absent from the corpus)
                cites_stats["external_unresolved_law"] += 1
                note_unresolved("external_law", rec, er.span, er.raw, law_name=er.law_name_raw)
                ext_anchors.append((er.span[1], _UNRESOLVED_LAW, er.suppl))
                explicit.append((er.span[1], ("X", _UNRESOLVED_LAW), er.article_path, er.paragraph,
                                 er.item_path, True))
                continue
            cites_stats["by_via"][resolved.via] = cites_stats["by_via"].get(resolved.via, 0) + 1
            scope = (_suppl_scope(original_suppl, resolved.law_id) if er.suppl
                     else ("M", resolved.law_id))
            if resolved.pre_amendment or _names_pre_amendment(
                    er.law_name_raw, law_titles.get(resolved.law_id, "")):
                scope = _OldScope(scope) if scope else scope
                old_ends.add(er.span[1])
            explicit.append((er.span[1], scope, er.article_path, er.paragraph, er.item_path, True))
            ext_anchors.append((er.span[1], resolved.law_id, er.suppl))
            if resolved.via in _ABBREV_VIAS:
                abbrev_ends.add(er.span[1])
            edge = _resolve_target(article_index, scope, er.article_path,
                                   er.paragraph, er.item_path)
            if edge is None:
                cites_stats["external_unresolved_target"] += 1
                note_unresolved("external_target", rec, er.span, er.raw,
                                target_law=resolved.law_id, via=resolved.via)
                continue
            tgt_id, fb = edge
            e = {
                "source": src_key, "target": tgt_id, "rel": "CITES",
                "raw": er.raw, "span": er.span, "fallback_level": fb,
                "confidence": resolved.confidence,
                "extracted_from": f"{'NAKED_LAW_PAT' if er.naked else 'EXTERNAL_FULL_PAT'}/{resolved.via}",
            }
            if isinstance(scope, _OldScope):
                # 「旧○○法第N条」「改正前の○○法第N条」: right law, but the article text
                # cited is the pre-amendment one; only the current version is in the graph.
                e["version"] = "pre_amendment"
                e["confidence"] = min(e["confidence"], 0.7)
                cites_stats["external_pre_amendment_collapsed"] = cites_stats.get(
                    "external_pre_amendment_collapsed", 0) + 1
            cites_edges.append(e)
            cites_stats[f"external_resolved_{fb}"] = cites_stats.get(
                f"external_resolved_{fb}", 0) + 1

        # Divisions of other laws right before a parenthesis (v3.3): a bare 第N条
        # opening that parenthesis is that law's article —
        # 「行政手続法第二章（申請に対する処分）（第八条（理由の提示）を除く。）」.
        div_anchors: list[tuple[int, str]] = []
        div_law: str | None = None
        for d in extract_divisions(text, mask_spans=spans):
            if not d.chained:
                resolved, skip = _resolve_ext_name(d, namer, name_index)
                div_law = (resolved.law_id if resolved and not skip
                           and resolved.law_id in known_law_ids else None)
            if div_law:
                div_anchors.append((d.span[1], div_law))

        # 「中小企業退職金共済法（第二十六条を除く。）の規定」: a law named as a whole, then the parts of it
        # that count or do not (v3.9). {position of that （: law id or skip reason}
        named_parens: dict[int, str] = {}
        for d in extract_law_parens(text, mask_spans=spans):
            if re.search(r"(?:この|(?<![一-鿿])本)(?:法律?|政令|省令|府令|命令|規則|令)$", d.law_name_raw):
                if in_amend_suppl:
                    named_parens[d.span[1]] = amending_act or "amending_law"
                continue
            resolved, skip = _resolve_ext_name(d, namer, name_index)
            if not resolved and not skip and not re.search(
                    r"(?:法律?|(?<![法命政省府])令|(?:する|める)[省府]令|規則)$", d.law_name_raw):
                continue            # 「法令（第四十六条の六第二項を除く。）」, 「厚生労働省令（第六十二条…」: no law's name
            named_parens[d.span[1]] = (skip or _UNRESOLVED_LAW) if skip or not resolved else resolved.law_id
            if resolved and resolved.pre_amendment:
                old_ends.add(d.span[1])
        lead = _LISTED_BELOW.search(text) if rec["type"] == "Paragraph" and "次" in text else None
        if lead:
            g = "a" if lead.group("a") else "b"
            d = SimpleNamespace(law_name_raw=lead.group(g), promulgation=None, span=lead.span(g), naked=False)
            resolved, skip = _resolve_ext_name(d, namer, name_index)
            if resolved and not skip and not resolved.pre_amendment and resolved.law_id != src_law_id:
                list_laws[src_key] = resolved.law_id
        lead_law = list_laws.get(src_key.rsplit("_i", 1)[0]) if rec["type"] == "Item" else None
        lead_here = None        # the same within a node: 「次に掲げる感染症法の規定により…<改行>イ<改行>第十二条第一項」
        here = _LISTED_BELOW.search(text) if rec["type"] in ("Item", "Paragraph") and "\nイ\n" in text else None
        if here and text.find("\nイ\n") > here.end():
            g = "a" if here.group("a") else "b"
            d = SimpleNamespace(law_name_raw=here.group(g), promulgation=None, span=here.span(g), naked=False)
            resolved, skip = _resolve_ext_name(d, namer, name_index)
            if resolved and not skip and not resolved.pre_amendment and resolved.law_id != src_law_id:
                lead_here = here.end(), resolved.law_id

        # Internal refs (same law)
        if returned_spans:
            spans = [s for s in spans if s not in returned_spans]
        int_refs = extract_internal(text, mask_spans=spans)
        co_host = None          # the law whose articles the 附則 lists, if another one this act amended (v3.9)
        if in_amend_suppl and "改正規定" in text and len(amended_by[act_number(rec)]) > 1:
            co_host = _co_host(text, int_refs, quoted_ext, [e.span for e in ext_refs], src_law_id,
                               amended_by[act_number(rec)], article_index, law_titles)
        for ir in int_refs:
            cites_stats.at(ir.span)
            div_carry = next((lid for end, lid in div_anchors
                              if lid != src_law_id and not ir.suppl and text[end:ir.span[0]] == "（"), None)
            skipped = paren_carried = False
            carry_from = None
            named_at = _named_paren(text, ir.span[0], named_parens) if named_parens else None
            named = named_parens.get(named_at)
            if named is None and lead_here and ir.span[0] > lead_here[0] \
                    and re.search(r"\n[イ-ン]\n(?:第[^\n]*)?$", text[:ir.span[0]]):
                own = _resolve_target(article_index, ("M", src_law_id), ir.article_path, ir.paragraph, ir.item_path)
                far = _resolve_target(article_index, ("M", lead_here[1]), ir.article_path, ir.paragraph, ir.item_path)
                if far and (far[1] == "exact" or not own or own[1] != "exact"):
                    named, named_at = lead_here[1], None
            if named is None and lead_law and _ITEM_HEAD.fullmatch(text, 0, ir.span[0]):
                # 「優先出資法中、次に掲げる規定に基づく書面」 <item> 「第二十二条第一項及び第三項」 (v3.9)
                own = _resolve_target(article_index, ("M", src_law_id), ir.article_path, ir.paragraph, ir.item_path)
                far = _resolve_target(article_index, ("M", lead_law), ir.article_path, ir.paragraph, ir.item_path)
                if far and (far[1] == "exact" or not own or own[1] != "exact"):
                    named, named_at = lead_law, None
            if named is None and lead_law and not ir.suppl and text[ir.span[0] - 1:ir.span[0]] == "（" and any(
                    x[1] == ("M", lead_law) and x[0] <= ir.span[0] for x in explicit):
                # 「第五十三条の五第四項（第一号に係る部分に限る。）（第六十七条において準用する場合を含む。）」 there
                own = _resolve_target(article_index, ("M", src_law_id), ir.article_path, ir.paragraph, ir.item_path)
                far = _resolve_target(article_index, ("M", lead_law), ir.article_path, ir.paragraph, ir.item_path)
                if far and far[1] == "exact" and (not own or own[1] != "exact"):
                    named, named_at = lead_law, None
            if named and _DEFINED_EXCEPT.match(text, ir.span[1]):
                named = None        # 「法律（第二十九条第一号イを除き、以下「法」という。）」: an article of this order
            if named and named != src_law_id:
                div_carry, carry, carry_suppl, carry_from = named, named, False, named_at
            elif div_carry:
                carry, carry_suppl = div_carry, False
            else:
                carry, carry_suppl, skipped, carry_from = _enum_carry_ex(text, ir.span[0],
                                                                         ext_anchors)
                if carry_from in word_ends and not ir.suppl:
                    carry = None        # 「「第三条第三項、第四条若しくは第五条第一項」を」: each by itself
                if carry is None and not ir.suppl:
                    chain = _division_carry(text, ir.span[0], ext_anchors, div_anchors)
                    if chain and chain != src_law_id:
                        # 「会社法第七編第二章第四節（…）、同編第三章第一節（第八百六十八条第二項…」 (v3.9)
                        own_d = _match_depth(article_index, ("M", src_law_id), ir.article_path,
                                             ir.paragraph, ir.item_path)
                        far_d = _match_depth(article_index, ("M", chain), ir.article_path,
                                             ir.paragraph, ir.item_path)
                        if far_d and far_d >= own_d:
                            div_carry = carry = chain
                if carry is None and not ir.suppl:
                    pc = _paren_carry(text, ir.span[0], ext_anchors, src_law_id)
                    if pc:
                        # 「…法第八十三条第一項第一号（第九条及び第五十三条…に係る部分に限
                        # る。）」: a bare article opening the parenthetical right after a
                        # citation of another law is that law's — unless this law matches the
                        # cited article/paragraph/item more deeply (v3.5).
                        own_d = _match_depth(article_index, ("M", src_law_id), ir.article_path,
                                             ir.paragraph, ir.item_path)
                        far_d = _match_depth(article_index, ("M", pc), ir.article_path,
                                             ir.paragraph, ir.item_path)
                        if far_d and far_d >= own_d:
                            carry, carry_suppl, paren_carried = pc, False, True
                            carry_from = ir.span[0] - 1
                if carry not in (None, _SELF, _UNRESOLVED_LAW) and carry not in _OUT_OF_SCOPE \
                        and _OWN_AMENDING_ARTICLE.match(text, ir.span[1]):
                    # 「…第五条の九第二号イ並びに第三条の規定による改正後の…」: the
                    # amending law's own article, not the enumeration's law (v3.4).
                    carry, carry_suppl, skipped = None, False, False
            if skipped and carry not in (None, _SELF) and carry not in _OUT_OF_SCOPE \
                    and carry != _UNRESOLVED_LAW and not (ir.suppl or carry_suppl):
                # A carry that reached past a parenthetical yields to this law when
                # only this law has the cited paragraph/item exactly (「第五十七条にお
                # いて準用する土地区画整理法第五十五条第十項（…）、第五十九条第十二項」).
                own = _resolve_target(article_index, ("M", src_law_id), ir.article_path,
                                      ir.paragraph, ir.item_path)
                far = _resolve_target(article_index, ("M", carry), ir.article_path,
                                      ir.paragraph, ir.item_path)
                if own and own[1] == "exact" and (far is None or far[1] != "exact"):
                    carry, carry_suppl = _SELF, False
            if carry not in (None, _SELF, _UNRESOLVED_LAW) and carry not in _OUT_OF_SCOPE \
                    and not (ir.suppl or carry_suppl or in_amend_suppl) and carry_from in abbrev_ends:
                # A citation carried from 同法/法/令 that lands on a 「削除」 provision, while this
                # law has a live one of that number, is this law's: 「…第四十一条において、若しく
                # は第四十五条第一項において準用する同法第百七十四条第三項」. Not after a full law
                # name: 「民法施行法第二条、第三条、…」 in an old law lists articles deleted since;
                # nor in an amending law's 附則, whose lists name articles as they were then (v3.5).
                far = _resolve_target(article_index, ("M", carry), ir.article_path,
                                      ir.paragraph, ir.item_path)
                if far and far[0] in deleted_ids:
                    own = _resolve_target(article_index, ("M", src_law_id), ir.article_path,
                                          ir.paragraph, ir.item_path)
                    if own and own[1] == "exact" and own[0] not in deleted_ids:
                        carry, carry_suppl = _SELF, False
                        cites_stats["carry_to_deleted_kept_self"] = cites_stats.get(
                            "carry_to_deleted_kept_self", 0) + 1
            if carry not in (None, _SELF, _UNRESOLVED_LAW) and carry not in _OUT_OF_SCOPE and not named \
                    and not (ir.suppl or carry_suppl or in_amend_suppl or row_law) and rec["type"] != "Attachment" \
                    and carry_from not in old_ends and rec["type"] != "Law" \
                    and (_resolve_target(article_index, ("M", carry), ir.article_path, ir.paragraph, ir.item_path)
                         or ("", ""))[1] not in ("exact", "item_to_paragraph") \
                    and (view.row or not re.match(r"[^。「]{0,60}中「", text[ir.span[1]:])) \
                    and (src_section != "suppl" and _applied_before(text, ir.span[0], carry, ext_anchors)
                         or _APPLIED_HERE.match(text, ir.span[1])
                         or _last_is_own(text, ir.span[0], src_section, law_titles.get(src_law_id, ""),
                                         _resolve_target(article_index, ("M", carry), ir.article_path, None, None))
                         and _cites_live(explicit, ir.span[0], ("M", carry), article_index)):
                # 「第百八条において準用する銀行法第五十二条の五十三…並びに第百二十条において準用する同法…」,
                # 「法第二条第三項第一号又は第二条の二第八号」: an article (or a paragraph of it) that law does not
                # have and this law has to the paragraph and item is this law's (v3.9). Not one in the middle of a
                # list, which that law may have had once; the last of a list only as _last_is_own says.
                own = _resolve_target(article_index, ("M", src_law_id), ir.article_path, ir.paragraph, ir.item_path)
                if own and own[1] == "exact" and own[0] not in deleted_ids:
                    explicit.append((ir.span[1], ("M", src_law_id), ir.article_path, ir.paragraph, ir.item_path, True))
                    ext_anchors.append((ir.span[1], _SELF, False))
                    cites_edges.append({
                        "source": src_key, "target": own[0], "rel": "CITES", "raw": ir.raw, "span": ir.span,
                        "fallback_level": own[1], "extracted_from": "INTERNAL_PAT/only_here"})
                    cites_stats["by_via"]["only_here"] = cites_stats["by_via"].get("only_here", 0) + 1
                    continue
            suppl = ir.suppl or carry_suppl
            if carry in _OUT_OF_SCOPE:
                if suppl and link_act_suppl(carry, ir, rec, explicit, ext_anchors):
                    continue
                cites_stats[f"external_{carry}"] += 1
                ext_anchors.append((ir.span[1], carry, suppl))
                explicit.append((ir.span[1], ("X", carry), ir.article_path, ir.paragraph,
                                 ir.item_path, True))
                continue
            if carry == _UNRESOLVED_LAW:
                cites_stats["external_unresolved_law"] += 1
                note_unresolved("external_law", rec, ir.span, ir.raw, law_name="(enum carryover)")
                ext_anchors.append((ir.span[1], carry, suppl))
                explicit.append((ir.span[1], ("X", carry), ir.article_path, ir.paragraph,
                                 ir.item_path, True))
                continue
            if carry and carry != _SELF:
                # Enumerated continuation of an external citation.
                scope = (_suppl_scope(original_suppl, carry) if suppl else ("M", carry))
                if in_amend_suppl and ir.suppl and not carry_suppl and own_suppl_scope \
                        and ir.article_path not in (None, "0") and not (scope and _resolve_target(article_index, scope, ir.article_path, None, None)):
                    # 「改正前確定給付企業年金法第九十一条の二第五項又は附則第六十三条第二項」: of the 附則 it stands in,
                    # when that law's has no such article (v3.9)
                    own = _resolve_target(article_index, own_suppl_scope, ir.article_path, ir.paragraph, ir.item_path)
                    if own:
                        explicit.append((ir.span[1], own_suppl_scope, ir.article_path, ir.paragraph, ir.item_path, True))
                        ext_anchors.append((ir.span[1], _SELF, True))
                        if own[0] != src_key:
                            cites_edges.append({
                                "source": src_key, "target": own[0], "rel": "CITES", "raw": ir.raw, "span": ir.span,
                                "fallback_level": own[1], "extracted_from": "INTERNAL_PAT/only_here"})
                            cites_stats["by_via"]["only_here"] = cites_stats["by_via"].get("only_here", 0) + 1
                        continue
                if carry_from in old_ends:
                    scope = _OldScope(scope) if scope else scope
                    old_ends.add(ir.span[1])
                explicit.append((ir.span[1], scope, ir.article_path, ir.paragraph,
                                 ir.item_path, True))
                ext_anchors.append((ir.span[1], carry, suppl))
                if carry_from in abbrev_ends:
                    abbrev_ends.add(ir.span[1])
                edge = _resolve_target(article_index, scope, ir.article_path,
                                       ir.paragraph, ir.item_path)
                if edge is None:
                    cites_stats["external_unresolved_target"] += 1
                    note_unresolved("external_target", rec, ir.span, ir.raw, target_law=carry, via="enum_carryover",
                                    suppl=ir.suppl, path=(ir.article_path, ir.paragraph, ir.item_path))
                    continue
                tgt_id, fb = edge
                via = ("division_carry" if div_carry
                       else "paren_carry" if paren_carried else "enum_carryover")
                if named and via == "division_carry":
                    via = "name_paren" if named_at is not None else "listed_below"
                cites_edges.append({
                    "source": src_key, "target": tgt_id, "rel": "CITES",
                    "raw": ir.raw, "span": ir.span, "fallback_level": fb,
                    "extracted_from": f"INTERNAL_PAT/{via}", **_old_text(scope),
                })
                cites_stats[f"external_resolved_{fb}"] = cites_stats.get(
                    f"external_resolved_{fb}", 0) + 1
                cites_stats["by_via"][via] = cites_stats["by_via"].get(via, 0) + 1
                continue
            named_law, named_via, named_old = None, None, False
            if carry is None and row_law and ir.span[0] >= view.law[1] and row_law[0] != src_law_id:
                # Every bare article of the row is that law's, also in a parenthesis; one it does not have may be
                # this law's in a table of a provision, not in an annex that lists laws.
                far = row_law[0] and _resolve_target(
                    article_index, _suppl_scope(original_suppl, row_law[0]) if suppl else ("M", row_law[0]),
                    ir.article_path, ir.paragraph, ir.item_path)
                near = _resolve_target(article_index, own_suppl_scope if suppl else ("M", src_law_id),
                                       ir.article_path, ir.paragraph, ir.item_path)
                if far or row_law[0] is None or rec["type"] == "Attachment" or not near or near[1] != "exact":
                    named_law, named_old, named_via = row_law[0] or _UNRESOLVED_LAW, row_law[2], "row_law"
            if carry is None and named_law is None:
                named_law, named_old = _numbered_rule_law(text, ir.span[0], rules_by_number)
                named_via = "rule_title"
                if named_law == "amending_law":
                    cites_stats["external_amending_law"] += 1
                    ext_anchors.append((ir.span[1], named_law, suppl))
                    explicit.append((ir.span[1], ("X", named_law), ir.article_path, ir.paragraph,
                                     ir.item_path, True))
                    continue
                if named_law is None:
                    named_law = _law_number_law(text, ir.span[0], namer.defined, promulgation_to_id)
                    named_via = "law_number"
                if named_law is None:
                    named_law, reason = _law_before_paren(text, ir.span[0], namer)
                    named_via = "paren_name"
                    if named_law is None and not reason:
                        named_law, named_old, reason = _law_right_before(text, ir.span[0], namer)
                        named_via = "name_before"
                    if reason:
                        # 「国民年金法の一部を改正する法律（昭和…号）附則第六項」, 「旧民法（…）第二条」
                        if suppl and link_act_suppl(reason, ir, rec, explicit, ext_anchors):
                            continue
                        cites_stats[f"external_{reason}"] = cites_stats.get(f"external_{reason}", 0) + 1
                        ext_anchors.append((ir.span[1], reason, ir.suppl))
                        explicit.append((ir.span[1], ("X", reason), ir.article_path, ir.paragraph,
                                         ir.item_path, True))
                        continue
            if named_law == _UNRESOLVED_LAW:
                cites_stats["external_unresolved_law"] += 1
                note_unresolved("external_law", rec, ir.span, ir.raw, law_name=f"({named_via})")
                ext_anchors.append((ir.span[1], _UNRESOLVED_LAW, suppl))
                explicit.append((ir.span[1], ("X", _UNRESOLVED_LAW), ir.article_path, ir.paragraph,
                                 ir.item_path, True))
                continue
            if rec["type"] == "Law" and carry is None and named_law is None:
                # An enacting clause cites the acts it is based on, never this law: a bare article there is
                # one of the act named last (v3.9).
                last = next((a[1] for a in reversed(ext_anchors) if a[0] <= ir.span[0]), None)
                far = last in known_law_ids and _resolve_target(
                    article_index, _suppl_scope(original_suppl, last) if suppl else ("M", last),
                    ir.article_path, ir.paragraph, ir.item_path)
                if not far:
                    cites_stats["external_unresolved_law"] += 1
                    note_unresolved("external_law", rec, ir.span, ir.raw, law_name="(enacting clause)")
                    ext_anchors.append((ir.span[1], last if last and last != _SELF else _UNRESOLVED_LAW, suppl))
                    explicit.append((ir.span[1], ("X", _UNRESOLVED_LAW), ir.article_path, ir.paragraph,
                                     ir.item_path, True))
                    continue
                named_law, named_via = last, "enum_carryover"
            if named_law and named_law != src_law_id and named_law in known_law_ids:
                # 「人事院規則一一―八（職員の定年）第十条」: the extractor's law names stop at the
                # parenthesis; the rule's title is its number plus that parenthetical.
                # 「昭和四十二年法律第百四号第一条の十五」: a law number used as the name (v3.5).
                scope = _suppl_scope(original_suppl, named_law) if ir.suppl else ("M", named_law)
                if named_old and scope:
                    scope = _OldScope(scope)
                    old_ends.add(ir.span[1])
                explicit.append((ir.span[1], scope, ir.article_path, ir.paragraph,
                                 ir.item_path, True))
                ext_anchors.append((ir.span[1], named_law, ir.suppl))
                edge = _resolve_target(article_index, scope, ir.article_path,
                                       ir.paragraph, ir.item_path)
                if edge is None:
                    cites_stats["external_unresolved_target"] += 1
                    continue
                tgt_id, fb = edge
                cites_edges.append({
                    "source": src_key, "target": tgt_id, "rel": "CITES",
                    "raw": ir.raw, "span": ir.span, "fallback_level": fb,
                    "extracted_from": f"INTERNAL_PAT/{named_via}", **_old_text(scope),
                })
                cites_stats[f"external_resolved_{fb}"] = cites_stats.get(
                    f"external_resolved_{fb}", 0) + 1
                cites_stats["by_via"][named_via] = cites_stats["by_via"].get(named_via, 0) + 1
                continue
            if carry is None and named_law != src_law_id and _after_unparsed_law_name(
                    text, ir.span[0], law_titles.get(src_law_id, "")):
                # 「…告示（平成十五年厚生労働省告示第百九十六号）第六十三条」「条約第六条」:
                # an article of a law (or treaty) whose name was not resolved, not
                # this law's own (v3.4).
                cites_stats["external_unresolved_law"] += 1
                note_unresolved("external_law", rec, ir.span, ir.raw, law_name="(unparsed name)")
                ext_anchors.append((ir.span[1], _UNRESOLVED_LAW, suppl))
                explicit.append((ir.span[1], ("X", _UNRESOLVED_LAW), ir.article_path,
                                 ir.paragraph, ir.item_path, True))
                continue
            base = next((b for (a, z), b in inside.items() if a <= ir.span[0] < z), None)
            if base and any(a[1] == src_law_id and a[0] <= ir.span[0] and _APPLIED_IN.fullmatch(
                    text, a[0], ir.span[0]) for a in ext_anchors):
                base = None         # 「商標法附則第十三条において準用する第四十四条第一項」, in the words read into another law
            if base and named_law is None:
                near = _resolve_target(article_index, own_suppl_scope if suppl else ("M", src_law_id),
                                       ir.article_path, ir.paragraph, ir.item_path)
                far = _resolve_target(
                    article_index, (base[1] if base[1][0] == "S" else _suppl_scope(original_suppl, base[1][1]))
                    if suppl else ("M", base[1][1]), ir.article_path, ir.paragraph, ir.item_path)
                if near and near[1] == "exact" and not (far and far[1] == "exact"):
                    base = None     # 「第百四条第一項」とあるのは「第百二条の十七第二項」: only this law has it
            if base and named_law is None:
                # 「会社法第八百三十一条第一項中「第三百四十六条第一項」とあるのは」: an article number
                # inside the quotation is that law's (v3.9).
                law = base[1][1]
                scope = (base[1] if base[1][0] == "S" else _suppl_scope(original_suppl, law)) if suppl \
                    else ("M", law)
                if isinstance(base[1], _OldScope) and scope:
                    scope = _OldScope(scope)
                    old_ends.add(ir.span[1])
                explicit.append((ir.span[1], scope, ir.article_path, ir.paragraph, ir.item_path, True))
                ext_anchors.append((ir.span[1], law, suppl))
                edge = _resolve_target(article_index, scope, ir.article_path, ir.paragraph, ir.item_path)
                if edge is None:
                    cites_stats["external_unresolved_target"] += 1
                    note_unresolved("external_target", rec, ir.span, ir.raw, target_law=law, via="quoted_law",
                                    suppl=suppl, path=(ir.article_path, ir.paragraph, ir.item_path))
                    continue
                cites_edges.append({
                    "source": src_key, "target": edge[0], "rel": "CITES",
                    "raw": ir.raw, "span": ir.span, "fallback_level": edge[1],
                    "extracted_from": "QUOTED_REF/第N条", **_old_text(scope),
                })
                cites_stats[f"external_resolved_{edge[1]}"] = cites_stats.get(
                    f"external_resolved_{edge[1]}", 0) + 1
                cites_stats["by_via"]["quoted_law"] = cites_stats["by_via"].get("quoted_law", 0) + 1
                continue
            words_of = _amended_provision(text, ir.span[0], explicit, quoted_ext, namer, src_law_id) \
                if in_amend_suppl and named_law is None and not base else None
            if words_of and words_of[0] == _HOST:
                words_of = co_host or src_law_id, words_of[1]
            if words_of and words_of[0] in known_law_ids:
                # 「電気事業法目次の改正規定（「第三十三条」を「第三十四条」に改める部分に限る。）」 (v3.9)
                act = None if is_act(words_of[0]) else reverse_family.get(words_of[0]) or next(
                    (a for a in enabling.get(words_of[0], ()) if is_act(a)), None)
                above = [x for x in (act and family_index.get(act, {}).get("政令"), act) if x and x != words_of[0]]
                edge, scope, sure = _in_amended_law(ir, words_of[0], suppl, article_index, original_suppl, above,
                                                    words_of[1] is None and _CONTENTS.search(text[:ir.span[0]]) is not None)
                explicit.append((ir.span[1], scope or ("X", _UNRESOLVED_LAW), ir.article_path, ir.paragraph, ir.item_path, True))
                ext_anchors.append((ir.span[1], scope[1] if scope else _UNRESOLVED_LAW, suppl))
                if not suppl:
                    word_ends.add(ir.span[1])
                if edge is None:
                    cites_stats["internal_amend_suppl_unresolved"] += 1
                    note_unresolved("internal", rec, ir.span, ir.raw, suppl=suppl, amend_suppl="words",
                                    path=(ir.article_path, ir.paragraph, ir.item_path))
                    continue
                cites_edges.append({
                    "source": src_key, "target": edge[0], "rel": "CITES", "raw": ir.raw, "span": ir.span,
                    "fallback_level": edge[1], "confidence": 0.85 if sure else 0.5,
                    "extracted_from": "QUOTED_REF/amended_words",
                    **({} if suppl else {"path": (ir.article_path, ir.paragraph, ir.item_path)}),
                    **({} if sure else {"unsure": True})})
                cites_stats["internal_amend_suppl_resolved"] += 1
                cites_stats["by_via"]["amended_words"] = cites_stats["by_via"].get("amended_words", 0) + 1
                continue
            read_on = None
            if not suppl:
                read_on = _read_on_law(text, ir.span, quoted_ext, ext_anchors, article_index, wording,
                                       ("M", src_law_id), (ir.article_path, ir.paragraph, ir.item_path))
            if read_on:
                # 「同令第二十九条中「…」とあるのは「…」と、第三十条中「…」とあるのは」 (v3.9)
                scope = ("M", read_on)
                explicit.append((ir.span[1], scope, ir.article_path, ir.paragraph, ir.item_path, True))
                ext_anchors.append((ir.span[1], read_on, False))
                tgt_id, fb = _resolve_target(article_index, scope, ir.article_path, ir.paragraph,
                                             ir.item_path)
                cites_edges.append({
                    "source": src_key, "target": tgt_id, "rel": "CITES",
                    "raw": ir.raw, "span": ir.span, "fallback_level": fb,
                    "extracted_from": "INTERNAL_PAT/read_on",
                })
                cites_stats[f"external_resolved_{fb}"] = cites_stats.get(
                    f"external_resolved_{fb}", 0) + 1
                cites_stats["by_via"]["read_on"] = cites_stats["by_via"].get("read_on", 0) + 1
                continue
            owner = None
            if in_amend_suppl and not suppl:
                num = act_number(rec)
                owner = article_owner(
                    text, ir.span, quoted_ext, [e.span for e in ext_refs],
                    len(amended_by[num]) > 1 or (src_law_id, rec.get("suppl_tag")) in with_articles,
                    law_titles.get(src_law_id, ""))
            if owner == "amending" and amending_act:
                # 「第十九条の規定による改正後の」 in the 附則 of a 整備法 that is itself in the corpus (v3.9)
                scope = ("M", amending_act)
                edge = _resolve_target(article_index, scope, ir.article_path, ir.paragraph, ir.item_path)
                if edge:
                    explicit.append((ir.span[1], scope, ir.article_path, ir.paragraph, ir.item_path, True))
                    ext_anchors.append((ir.span[1], _SELF, suppl))
                    cites_edges.append({
                        "source": src_key, "target": edge[0], "rel": "CITES", "raw": ir.raw, "span": ir.span,
                        "fallback_level": edge[1], "confidence": 0.9, "extracted_from": "INTERNAL_PAT/amending_act"})
                    cites_stats[f"external_resolved_{edge[1]}"] = cites_stats.get(f"external_resolved_{edge[1]}", 0) + 1
                    cites_stats["by_via"]["amending_act"] = cites_stats["by_via"].get("amending_act", 0) + 1
                    continue
            other_law = None
            if owner == "other":
                at = governor_name(text, ir.span)
                hit = at and namer.names.ending_at(text, at[1])
                other_law = hit[1] if hit and hit[0] == at[0] else None
            elif owner == "host" and co_host:
                other_law = co_host
            if other_law in known_law_ids and other_law != src_law_id:
                # 「第三条中○○法第八条の改正規定、第十条の改正規定」; and in an act that amended several laws,
                # a list whose articles only another of them has (v3.9)
                scope = ("M", other_law)
                explicit.append((ir.span[1], scope, ir.article_path, ir.paragraph, ir.item_path, True))
                ext_anchors.append((ir.span[1], _SELF, suppl))
                edge = _resolve_target(article_index, scope, ir.article_path, ir.paragraph, ir.item_path)
                if edge is None:
                    cites_stats["external_unresolved_target"] += 1
                    note_unresolved("external_target", rec, ir.span, ir.raw, target_law=other_law, via="co_amended")
                    continue
                cites_edges.append({
                    "source": src_key, "target": edge[0], "rel": "CITES", "raw": ir.raw, "span": ir.span,
                    "fallback_level": edge[1], "confidence": 0.85, "extracted_from": "INTERNAL_PAT/co_amended"})
                cites_stats[f"external_resolved_{edge[1]}"] = cites_stats.get(f"external_resolved_{edge[1]}", 0) + 1
                cites_stats["by_via"]["co_amended"] = cites_stats["by_via"].get("co_amended", 0) + 1
                continue
            if owner in ("amending", "other"):
                # Not this law's article: no edge, and a following 同条 has no target either.
                reason = "amending_law" if owner == "amending" else _UNRESOLVED_LAW
                cites_stats["internal_amending_law" if owner == "amending"
                            else "internal_amend_suppl_other_law"] += 1
                explicit.append((ir.span[1], ("X", reason), ir.article_path, ir.paragraph,
                                 ir.item_path, True))
                ext_anchors.append((ir.span[1], _SELF, suppl))
                continue
            scope = own_suppl_scope if suppl else ("M", src_law_id)
            explicit.append((ir.span[1], scope, ir.article_path, ir.paragraph, ir.item_path, True))
            ext_anchors.append((ir.span[1], _SELF, suppl))
            edge = _resolve_target(article_index, scope, ir.article_path,
                                   ir.paragraph, ir.item_path)
            # Citations inside an amending law's 附則 block are kept out of the
            # KPI: bare 第N条 may denote the amending law's own article, and
            # 附則第N条 its own 附則, which e-Gov usually carries only as 抄.
            # Bare 第N条 whose wording says it is this law's (「第十四条の改正規定」) is tagged
            # amend_target; one that says nothing is kept with lower confidence (v3.8).
            ambiguous = in_amend_suppl and not suppl and owner is None
            if edge is None and src_section == "suppl" and not in_amend_suppl and not suppl:
                # 附則 whose articles go on from the last one of the main provisions: 「第百三十条から前条まで」 (v3.9)
                edge = _resolve_target(article_index, own_scope, ir.article_path, ir.paragraph, ir.item_path)
                if edge:
                    explicit[-1] = (ir.span[1], own_scope, *explicit[-1][2:])
                    ext_anchors[-1] = (ir.span[1], _SELF, True)
            if edge is None and not in_amend_suppl and not suppl \
                    and not _AMENDING_TITLE.search(law_titles.get(src_law_id, "")):
                # This law has no such article: a bare 第N条 left over from an
                # enumeration the carry rule could not follow. Use the law cited
                # last in the same sentence if it has the article (v3.4). Not in
                # amending laws, whose own articles are mostly not in the corpus.
                fb_law = _fallback_law(text, ir.span[0], ext_anchors[:-1], ir.span[1])
                fb_edge = (_resolve_target(article_index, ("M", fb_law), ir.article_path,
                                           ir.paragraph, ir.item_path) if fb_law else None)
                if fb_edge:
                    tgt_id, fb = fb_edge
                    cites_edges.append({
                        "source": src_key, "target": tgt_id, "rel": "CITES",
                        "raw": ir.raw, "span": ir.span, "fallback_level": fb, "confidence": 0.7,
                        "extracted_from": "INTERNAL_PAT/carry_fallback",
                    })
                    ext_anchors[-1] = (ir.span[1], fb_law, False)
                    explicit[-1] = (ir.span[1], ("M", fb_law), ir.article_path, ir.paragraph,
                                    ir.item_path, True)
                    cites_stats[f"external_resolved_{fb}"] = cites_stats.get(
                        f"external_resolved_{fb}", 0) + 1
                    cites_stats["by_via"]["carry_fallback"] = cites_stats["by_via"].get(
                        "carry_fallback", 0) + 1
                    continue
            if edge is None and amending_act and owner is None and not suppl and amending_act != src_law_id \
                    and not any(a < ir.span[0] < b for a, b in quoted_ext):
                # 「第二百三十九条第一項第一号…の規定は、公布の日から」 in the 附則 of an act that is itself in the
                # corpus: an article only that act has (v3.9)
                scope = ("M", amending_act)
                edge = _resolve_target(article_index, scope, ir.article_path, ir.paragraph, ir.item_path)
                if edge:
                    explicit[-1] = (ir.span[1], scope, *explicit[-1][2:])
                    cites_edges.append({
                        "source": src_key, "target": edge[0], "rel": "CITES", "raw": ir.raw, "span": ir.span,
                        "fallback_level": edge[1], "confidence": 0.85, "extracted_from": "INTERNAL_PAT/amending_act"})
                    cites_stats[f"external_resolved_{edge[1]}"] = cites_stats.get(f"external_resolved_{edge[1]}", 0) + 1
                    cites_stats["by_via"]["amending_act"] = cites_stats["by_via"].get("amending_act", 0) + 1
                    continue
            if edge is None:
                # Neither this 附則 nor this law has it (v3.9): 「新規則第七条の二の八第一項中「…」とあるのは「…附則第三条の二の
                # 三第一項」」 is of the 附則 of the law whose words are given.
                there = None
                if suppl:
                    q = next((x for x in quoted_ext if x[0] < ir.span[0] < x[1]), None)
                    at = q and _quote_base(text, q, sorted(explicit, key=lambda x: x[0]), quoted_ext)
                    if at and at[1] and at[1][0] != "X":
                        there = _suppl_scope(original_suppl, at[1][1])
                hit = there and _resolve_target(article_index, there, ir.article_path, ir.paragraph, ir.item_path)
                if hit and hit[1] == "exact":
                    explicit[-1] = (ir.span[1], there, *explicit[-1][2:])
                    ext_anchors[-1] = (ir.span[1], there[1] if there[1] != src_law_id else _SELF, suppl)
                    if hit[0] != src_key:
                        cites_edges.append({
                            "source": src_key, "target": hit[0], "rel": "CITES", "raw": ir.raw, "span": ir.span,
                            "fallback_level": hit[1], "confidence": 0.8, "extracted_from": "QUOTED_REF/第N条"})
                        cites_stats["by_via"]["only_there"] = cites_stats["by_via"].get("only_there", 0) + 1
                    continue
                cites_stats["internal_amend_suppl_unresolved" if in_amend_suppl
                            else "internal_unresolved"] += 1
                note_unresolved("internal", rec, ir.span, ir.raw, suppl=suppl,
                                path=(ir.article_path, ir.paragraph, ir.item_path),
                                **({"amend_suppl": owner or "unknown"} if in_amend_suppl else {}))
                continue
            tgt_id, fb = edge
            e = {
                "source": src_key, "target": tgt_id, "rel": "CITES",
                "raw": ir.raw, "span": ir.span, "fallback_level": fb,
                "extracted_from": ("INTERNAL_PAT/amend_suppl" if ambiguous else
                                   "INTERNAL_PAT/amend_target" if owner == "host" else "INTERNAL_PAT"),
            }
            if ambiguous:
                e["confidence"] = 0.4
            elif owner == "host":
                e["confidence"] = 0.9   # 54 of 60 in the blind sample of v3.8
            if in_amend_suppl:
                cites_stats["internal_amend_suppl_resolved"] += 1
            else:
                cites_stats[f"internal_resolved_{fb}"] = cites_stats.get(
                    f"internal_resolved_{fb}", 0) + 1
            cites_edges.append(e)

        # Annexes and forms (別表第一, 様式第三号, 法別表第二) — emit REFERS_TO_ATTACHMENT
        before = None           # (end, law, tag of the 附則, pre-amendment) of the reference before
        for ar in extract_annex_refs(text):
            cites_stats.at(ar.span)
            if any(a <= ar.span[0] < b for a, b in spans):
                continue
            law, tag, old, via = _annex_law(ar, text, namer, name_index, before, ext_anchors, old_ends,
                                            inside, own_suppl_scope, original_suppl, explicit, annexes)
            before = (ar.span[1], law, tag, old)
            if law is None or law in OUTSIDE or law not in known_law_ids:
                outside_law = law in _OUT_OF_SCOPE or law == "notice"
                key = "attaches_outside" if outside_law else "attaches_unresolved_law"
                cites_stats[key] = cites_stats.get(key, 0) + 1
                if not outside_law:
                    note_unresolved("annex", rec, ar.span, ar.raw, why="law")
                continue
            rows = bool(ROW_WORDS.match(text[ar.span[1]:ar.span[1] + 70])) or \
                not (in_amend_suppl or old) or ar.raw.endswith("号")
            found = find_annex(annexes.get((law, tag), {}), ar.label, ar.strict, rows)
            if not found and not (in_amend_suppl or ar.suppl or old):
                named = {a[1] for a in ext_anchors if a[1] in known_law_ids and (a[1], None) in annexes}
                if via == "enum_carryover" and law != src_law_id:
                    # 「令第三条第一項第一号｜様式第二｜様式第三」: this law's, the one before it having none such
                    found, via = find_annex(annexes.get((src_law_id, None), {}), ar.label, ar.strict), "own"
                elif via == "own" and (src_law_id, None) not in annexes and (
                        any(a < ar.span[0] < b for a, b in quoted) or _IN_ROW.search(text, 0, ar.span[0])):
                    # 「公庫法の規定の適用については…「又は別表第一」とあるのは」, in a law that has no annex
                    hits = [f for f in (find_annex(annexes[(n, None)], ar.label, ar.strict) for n in named) if f]
                    found, via = hits[0] if len(hits) == 1 else [], "named_before"
            if found and found != [src_key]:
                for tgt_id in found:
                    attaches_edges.append({
                        "source": src_key, "target": tgt_id,
                        "rel": "REFERS_TO_ATTACHMENT", "raw": ar.raw, "span": ar.span,
                        "extracted_from": f"ATTACHMENT_REF_PAT/{via}",
                        **({"version": "pre_amendment", "confidence": 0.7} if old else
                           {"confidence": 0.85} if via == "named_before" else {}),
                    })
                cites_stats["attaches_resolved"] = cites_stats.get("attaches_resolved", 0) + 1
            elif not found:
                cites_stats["attaches_unresolved"] = cites_stats.get("attaches_unresolved", 0) + 1
                note_unresolved("annex", rec, ar.span, ar.raw, target_law=law, label=ar.label, via=via)

        # Delegations (政令で定める / 省令で定める …) — emit DELEGATES_TO
        for dr in extract_delegations(text, mask_spans=spans):
            cites_stats.at(dr.span)
            tgt_law_id = family_index.get(src_law_id, {}).get(dr.target_kind)
            if tgt_law_id:
                delegates_edges.append({
                    "source": src_key, "target": tgt_law_id,
                    "rel": "DELEGATES_TO",
                    "raw": dr.raw,
                    "fallback_level": "law_only",
                    "extracted_from": f"DELEGATION/{dr.target_kind}",
                })
                cites_stats["delegates_resolved"] = cites_stats.get(
                    "delegates_resolved", 0) + 1
            else:
                cites_stats["delegates_unresolved"] = cites_stats.get(
                    "delegates_unresolved", 0) + 1

        # AMENDS — only meaningful when source is a Suppl* node.
        if rec["type"] in ("SupplArticle", "SupplParagraph"):
            for am in extract_amendments(text):
                cites_stats.at(am.span)
                art_path = "-".join([str(am.article_num)] + [str(e) for e in am.eda]) \
                           if am.eda else str(am.article_num)
                edge = _resolve_target(article_index, ("M", src_law_id), art_path,
                                       am.paragraph, None)
                if edge is None:
                    cites_stats["amends_unresolved"] = cites_stats.get(
                        "amends_unresolved", 0) + 1
                    continue
                tgt_id, fb = edge
                amends_edges.append({
                    "source": src_key, "target": tgt_id, "rel": "AMENDS",
                    "raw": am.raw, "fallback_level": fb,
                    "extracted_from": "AMEND_PAT",
                })
                cites_stats["amends_resolved"] = cites_stats.get(
                    "amends_resolved", 0) + 1

        # Referential refs (前条 / 同項 / 同法 / 新法 / etc.)
        if src_art_path or rec["type"] == "Attachment":
            explicit.sort()
            ctx = law_contexts.get((src_law_id, src_skey))
            quoted = _quote_spans(text)
            refs = extract_referential(text, mask_spans=spans)
            taken = spans + [ir.span for ir in int_refs] + [r.span for r in refs]
            for ref in sorted(refs + extract_bare_locators(text, taken), key=lambda r: r.span):
                cites_stats.at(ref.span)
                if ref.kind in ("第N項", "第N号", "表の項", "表の号") or (ref.kind == "本条" and ref.paragraph):
                    e = _bare_locator(ref, text, explicit, own_scope, src_art_path, src_pnum,
                                      article_index, quoted, _amended_provision(
                                          text, ref.span[0], explicit, quoted, namer, src_law_id)
                                      if in_amend_suppl else None, in_amend_suppl)
                    if e[1] == ("X", "named_paragraph") and ref.kind == "第N項":
                        # 「…に関する政令第一項」: a law that has no articles (v3.9)
                        at = _law_named_at(text, ref.span[0], ref.span[1], namer, name_index)
                        if at and article_index.get(("M", at[0], "0", ref.paragraph)):
                            scope = ("M", at[0])
                            e = (e[0], _OldScope(scope) if at[1] else scope, "0", *e[3:])
                    words = wording.replaced(text, ref.span[1], ref.span[0]) if own_scope[0] == "M" else None
                    if words and ref.kind in ("第N項", "第N号"):
                        # 「…第一項中「A」とあるのは「B」と、第三項中「C」とあるのは」
                        is_item = ref.kind == "第N号"
                        named = [x for x in explicit if x[0] <= ref.span[0]
                                 and not any(a < x[0] <= b for a, b in quoted)]
                        near = [(e[0], x[1], x[2], x[3] if is_item else ref.paragraph, ref.item_path, e[5])
                                for x in reversed(named) if not is_item or x[5] != ""]
                        e = _by_wording(e, near, lambda x: x[1:5], article_index, wording, words)
                    explicit.append(e)
                    explicit.sort(key=lambda e: e[0])
                    if ref.kind in ("表の項", "表の号"):
                        continue
                    outside_reason = e[1][1] if e[1] and e[1][0] == "X" else None
                    hit = None if outside_reason else _resolve_target(article_index, *e[1:5])
                    if hit is None and ref.kind == "第N号" and outside_reason == "missing_paragraph" \
                            and tables.get(src_key):
                        continue            # 「第四十五号、第四十六号…に掲げる事項については」: rows of the table here
                    key = "bare_locator_resolved" if hit else "bare_locator_unresolved"
                    cites_stats[key] = cites_stats.get(key, 0) + 1
                    if hit is None:
                        note_unresolved("bare_locator", rec, ref.span, ref.raw,
                                        antecedent=outside_reason or "missing_target")
                    elif hit[0] != src_key:
                        # 「第一項の規定により…」, 「…第三条第一項及び第二項」 (v3.9)
                        cites_edges.append({
                            "source": src_key, "target": hit[0], "rel": "CITES",
                            "raw": ref.raw, "span": ref.span, "fallback_level": hit[1],
                            "extracted_from": "BARE_LOCATOR/" + ("本条" if ref.kind == "本条" else ref.kind),
                            **_old_text(e[1]),
                        })
                    if ref.kind != "本条":
                        continue
                if ref.kind in _SELF_OR_MODIFIER:
                    # 本条/本項 (self) and 各号 (「次の各号」「第一項各号」 modifier)
                    cites_stats["referential_self"] += 1
                    continue
                q = next((x for x in quoted if x[0] <= ref.span[0] < x[1]), None) \
                    if ref.kind in _POSITIONAL else None
                targets = _resolve_referential_ref(
                    ref, explicit, own_scope, src_art_path, src_pnum, src_item_path,
                    ctx, article_index, quoted,
                    amending=in_amend_suppl and _is_amending_article(ref, text, spans),
                    base=(_quote_base(text, q, explicit, quoted, ref.span[0]) or (_amended_provision(
                        text, ref.span[0], explicit, quoted, namer, src_law_id) or (0, None))[1]) if q else None,
                    contexts=law_contexts, text=text, wording=wording)
                if targets is None and ref.kind in _AMENDMENT_WORDS:
                    word = _amendment_word(ref, namer)
                    if word is None:
                        continue            # part of a longer word (「旧法中型免許」, 「仮定新法」)
                    lid, reason, pre = split_target(word)
                    if lid is None:
                        key = f"referential_{reason if reason in _OUT_OF_SCOPE else 'unresolved'}"
                        cites_stats[key] = cites_stats.get(key, 0) + 1
                        if reason not in _OUT_OF_SCOPE:
                            note_unresolved("referential", rec, ref.span, ref.raw, antecedent=_UNRESOLVED_LAW)
                        continue
                    cites_edges.append({
                        "source": src_key, "target": lid, "rel": "CITES", "raw": ref.raw, "span": ref.span,
                        "fallback_level": "law_only", "extracted_from": f"REFERENTIAL/{ref.kind}",
                        **(_old_text(_OldScope()) if pre else {}), "confidence": 0.65})   # 56 of 60 right in a blind check
                    cites_stats["referential_resolved"] += 1
                    continue
                if targets is None:
                    resolved = resolve_referential(
                        ref.kind, src_law_id, src_skey, src_art_path, src_pnum,
                        law_contexts,
                        last_external_law_id=_law_token_target(ref, namer),
                        src_item_path=src_item_path,
                    )
                    targets = [(resolved.target_id, resolved.fallback_level)] if resolved else []
                if not targets:
                    reason = getattr(targets, "reason", None)
                    if reason is None and ref.kind in ("前条", "次条", "前項", "次項"):
                        # An excerpted 附則 lacks it, but it is still what a following
                        # 同条/同項 means (「前条第一項の規定…同項」), so that has no target (v3.6).
                        explicit.append((ref.span[1], ("X", "unresolved_relative"), "",
                                         ref.paragraph or (0 if ref.kind[1] == "項" else None),
                                         ref.item_path, ref.kind[1] == "条"))
                        explicit.sort(key=lambda e: e[0])
                    if reason in _OUT_OF_SCOPE:
                        # 「旧法第十条…同条第二項」: out of scope like its antecedent
                        key = f"referential_{reason}"
                        cites_stats[key] = cites_stats.get(key, 0) + 1
                        continue
                    cites_stats["referential_unresolved"] += 1
                    note_unresolved("referential", rec, ref.span, ref.raw,
                                    **({"antecedent": reason} if reason else {}))
                    continue
                old = _old_text(next((e[1] for e in reversed(explicit) if e[0] == ref.span[1]), ()))
                for tgt_id, fb in targets:
                    cites_edges.append({
                        "source": src_key, "target": tgt_id, "rel": "CITES",
                        "raw": ref.raw, "span": ref.span, "fallback_level": fb,
                        "extracted_from": f"{'QUOTED_REF' if q else 'REFERENTIAL'}/{ref.kind}", **old,
                    })
                cites_stats["referential_resolved"] += 1
            if not inside and "中「" in text:
                found = _quoted_from_other_laws(text, explicit, quoted, src_law_id, article_index, wording)
                if found:
                    again.append(found)
            if not again and ("中「" in text or "改正規定" in text and "「" in text):
                readings += _readings(text, view, explicit, quoted, article_index, src_key, namer)

    block_of = article_index.act_of
    for x in cites_edges:
        if "_asup-" in x["source"] and "_asup-" in x["target"] and x["source"].split("_")[0] != x["target"].split("_")[0] \
                and not x["extracted_from"].endswith("/amending_suppl"):
            a, b = (all_records[order_of[x[k]]] for k in ("source", "target"))
            num = block_of.get((a["law_id"], a.get("suppl_tag")))
            if num is not None and num == block_of.get((b["law_id"], b.get("suppl_tag"))):
                # 「附則第五条」, not printed in this copy of the 附則 but in that one
                x["extracted_from"] = x["extracted_from"].split("/")[0] + "/other_copy"
        if "_" not in x["source"]:
            # An enacting clause keeps the article numbers of the day the order was made (v3.9).
            x.setdefault("version", "as_enacted")
    if getattr(args, "defer_readings", False):          # development: other laws are read elsewhere
        write_jsonl(args.output / "jp_readings.jsonl", readings)
    else:
        moved = _settle_readings(readings, cites_edges, unresolved_dump, wording, order_of.__contains__)
        cites_stats["as_quoted"] = moved
        from jlawcite.pipeline.leftovers import link_leftovers       # it uses the helpers of this module
        late = link_leftovers(cites_edges, unresolved_dump, wording,
                              lambda i: all_records[order_of[i]]["text"] or "",
                              law_titles, names.names, order_of.__contains__, original_suppl)
        cites_stats["leftovers"] = dict(late)
        print(f"[ingest] Leftovers linked: {sum(late.values()):,}", file=sys.stderr)
        print(f"[ingest] Confidence lowered to that of the citation referred back to: {_no_surer_than_antecedent(cites_edges):,}",
              file=sys.stderr)
    if args.dump_mentions:
        write_jsonl(args.output / "jp_mentions.jsonl", cites_edges)
        write_jsonl(args.output / "jp_annex_mentions.jsonl", attaches_edges)
    for es in (cites_edges, attaches_edges, delegates_edges, amends_edges):
        for e in es:
            e.pop("span", None)

    # Dedup by (source, target, rel)
    seen = set()
    deduped = []
    for e in cites_edges:
        k = (e["source"], e["target"], e["rel"])
        if k not in seen:
            seen.add(k)
            deduped.append(e)

    cites_fp = args.output / "jp_cites_edges.jsonl"
    write_jsonl(cites_fp, deduped)

    # Dedup the rel-specific edge sets too (separate output files per rel)
    delegates_dedup = _dedup_edges(delegates_edges)
    attaches_dedup = _dedup_edges(attaches_edges)
    amends_dedup = _dedup_edges(amends_edges)
    write_jsonl(args.output / "jp_delegates_edges.jsonl", delegates_dedup)
    write_jsonl(args.output / "jp_attaches_edges.jsonl", attaches_dedup)
    write_jsonl(args.output / "jp_amends_edges.jsonl", amends_dedup)

    if args.dump_unresolved:
        for u in unresolved_dump:
            t, (a, b) = all_records[order_of[u["source"]]]["text"], u["span"]
            u["before"], u["after"] = t[max(0, a - 30):a], t[b:b + 15]
        write_jsonl(args.output / "jp_unresolved_cites.jsonl", unresolved_dump)

    cites_stats["total_edges_raw"] = len(cites_edges)
    cites_stats["total_edges_deduped"] = len(deduped)
    cites_stats["delegates_total"] = len(delegates_dedup)
    cites_stats["attaches_total"] = len(attaches_dedup)
    cites_stats["amends_total"] = len(amends_dedup)
    (args.output / "jp_cites_stats.json").write_text(
        json.dumps(cites_stats, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[ingest] Pass 2 done. "
          f"CITES={len(deduped):,} (raw {len(cites_edges):,}), "
          f"DELEGATES_TO={len(delegates_dedup):,}, "
          f"REFERS_TO_ATTACHMENT={len(attaches_dedup):,}, "
          f"AMENDS={len(amends_dedup):,}", file=sys.stderr)


_REFERS_BACK = ("REFERENTIAL/同", "BARE_LOCATOR/第N")


def _no_surer_than_antecedent(mentions: list[dict]) -> int:
    """「同条第二項」 or 「第三項」 is right only if the citation it refers back to is: it gets at most the confidence
    of the nearest citation before it, in the same provision, of the article it points at (v3.10). Links stay as
    they are. Returns the number of citations lowered."""
    article = lambda node: re.sub(r"_[pi].*", "", node)
    by_source: dict[str, list[dict]] = {}
    for e in mentions:
        by_source.setdefault(e["source"], []).append(e)
    lowered = 0
    for source, cited in by_source.items():
        if all(e.get("confidence", 1.0) >= 1.0 for e in cited):
            continue
        nearest: dict[str, float] = {}
        for e in sorted(cited, key=lambda e: tuple(e["span"])):
            there, sure = article(e["target"]), e.get("confidence", 1.0)
            if there != article(source) and e["extracted_from"].startswith(_REFERS_BACK) and nearest.get(there, 1.0) < sure:
                e["confidence"] = sure = nearest[there]
                lowered += 1
            nearest[there] = sure
    return lowered


class _Tally(dict):
    """Counts of citations. Those of a citation that is only context (it begins before `start`, see
    reading_tables.View) are not kept (v3.9)."""
    start = 0
    _skip = False

    def at(self, span: tuple[int, int]) -> None:
        self._skip = span[1] <= self.start
        self["by_via"]._skip = self._skip

    def __setitem__(self, key, value):
        if not self._skip:
            super().__setitem__(key, value)


def _views(records, again: list[dict], passing):
    """(order, record, view, {}) for the text of every record without its tables, then for every row
    of its tables read as a sentence (v3.9); and each once more with what the loop body puts in
    `again`. The citations found in a view are moved to their place in the node's text."""

    def passes(order, rec, view):
        marks = [len(x) for x in passing.outputs]
        yield order, rec, view, {}
        while again:
            yield order, rec, view, again.pop()
        for out, n in zip(passing.outputs[:-1], marks):
            kept = []
            for e in out[n:]:
                if "span" not in e:
                    kept.append(e)
                    continue
                at = view.span(*e["span"]) if e["span"][1] > view.start else None
                if at:
                    if view.guessed and view.guessed[0] < e["span"][1] <= view.guessed[1] and "target" in e \
                            and e["extracted_from"].startswith(("EXTERNAL_FULL_PAT", "INTERNAL_PAT/enum")):
                        e["extracted_from"] = "EXTERNAL_FULL_PAT/table_words"
                        e["confidence"] = min(e.get("confidence") or 1.0, 0.85)
                    e["span"], e["raw"] = at, rec["text"][at[0]:at[1]]
                    kept.append(e)
            out[n:] = kept

    for order, rec in records:
        tables = passing.tables.get(rec["id"], ())
        plain = plain_view(rec["text"], tables)
        if plain.text.strip():
            yield from passes(order, rec, plain)
        if not tables:
            continue
        cited, text = list(passing.explicit) if plain.text.strip() else [], plain.text
        cited.sort(key=lambda e: e[0])
        for view in read_tables(rec["text"], tables, passing.annex_heads.get(rec["id"]),
                                lambda article: _law_cited_with(article, cited, text, rec["law_id"], passing),
                                passing.is_law, lambda rows: _law_with_words(rows, cited, text, rec["law_id"], passing)):
            yield from passes(order, rec, view)


# Rules whose enacting clause, as printed, does not name the act they were made under.
_BASIS_NOT_PRINTED = {"336M50001000040": "325AC0000000131"}       # 無線機器型式検定規則: 電波法


def _enabling_laws(enacting: dict[str, str], names, parents: dict[str, str]) -> dict[str, list[str]]:
    """{regulation: the laws its enacting clause names}. Of a rule made under an order alone (航空法関係手数料規則:
    「航空法関係手数料令…第八条…の規定に基づき」), also the act of that order (v3.9)."""
    out = {lid: acts_of_enactment(e, names) for lid, e in enacting.items()}
    for lid, act in _BASIS_NOT_PRINTED.items():
        if lid in out and act not in out[lid]:
            out[lid] = [*out[lid], act]
    for lid, laws in list(out.items()):
        if len(laws) == 1 and laws[0][3:5] == "CO" and lid[3:5] != "CO":
            order = laws[0]
            acts = [parents[order]] if order in parents else [a for a in out.get(order, ()) if is_act(a)]
            if len(acts) == 1:
                out[lid] = [order, acts[0]]
    return out


def _known_law(words: str, names) -> bool:
    """True if `words` (a cell of a table) are the name of a law of the corpus."""
    words = re.sub(r"（.*$", "", re.sub(r"^[一二三四五六七八九十〇百の]+\u3000", "", words))
    hit = names.ending_at(words, len(words)) if words else None
    return bool(hit) and hit[0] == 0


def _law_cited_with(article: str, cited, text: str, own_id: str, passing) -> str | None:
    """Words naming the law of `article` (「第三十五条」), cited, or within a range cited, in the text
    before a table: 「法第三十条から第四十条までの規定…次の表の上欄に掲げる規定中」. "" for this law; None if it is
    not cited there."""
    m = _ARTICLE_WORDS.fullmatch(article)
    path = _article_path(m.group(2), m.group(3))
    key = [int(x) for x in path.split("-")]
    found = None
    entries = [e for e in cited if e[5] is True]
    for k, e in enumerate(entries):
        if e[2] == path:
            found = e
        elif k + 1 < len(entries) and text[e[0]:e[0] + 2] == "から" and entries[k + 1][1] == e[1] \
                and e[2] and entries[k + 1][2]:
            lo, hi = ([int(x) for x in p[2].split("-")] for p in (e, entries[k + 1]))
            if lo <= key <= hi:
                found = e
    if found is None:
        # 「法第○条の規定による技術的読替えは、次の表のとおりとする」: the one other law named, if only it has the article
        laws = {e[1][1] for e in entries if e[1] and e[1][0] == "M"} - {own_id}
        if len(laws) != 1 or passing.index.get(("M", own_id, path)) or not passing.index.get(("M", *laws, path)):
            return None
        return passing.titles.get(laws.pop(), "")
    scope = found[1]
    if not scope:
        return None
    if scope[0] == "X":
        return {"pre_amendment": "旧法", "amending_law": "改正する法律"}.get(scope[1], "不明法")
    if scope[1] == own_id:
        return ""
    return ("改正前の" if isinstance(scope, _OldScope) else "") + passing.titles.get(scope[1], "")


_ARTICLE_WORDS = re.compile(rf"(附則)?第({NUMERAL_RE})条((?:の{NUMERAL_RE})*)")


def _law_with_words(rows, cited, text: str, own_id: str, passing) -> str | None:
    """The title of the law whose provisions have the words a table replaces in them: 「法第十条第四項の規定による
    技術的読替えは、次の表のとおりとする」 with the row 「第十三条 | 都道府県知事 | 指定都市の長」. The laws considered are this
    one, those cited before the table, those named in the provisions cited there, and their orders and
    rules. None if the words do not tell (v3.9)."""
    rows = [(_ARTICLE_WORDS.findall(re.sub(r"（[^（）]*）", "", at)), _squeeze(words)[0]) for at, words in rows]
    rows = [(arts, words) for arts, words in rows if arts and len(words) >= 2][:60]
    if not rows:
        return None
    laws = {own_id}
    for e in cited:
        if not e[1] or e[1][0] != "M" or e[1][1] in laws and e[1][1] != own_id:
            continue
        laws.add(e[1][1])
        hit = _resolve_target(passing.index, *e[1:5])
        for node in passing.wording.parts(hit[0])[:12] if hit else ():
            laws.update(law for *_, law in law_mentions(passing.wording.text[node], passing.names, e[1][1])
                        if law in passing.known)
    for law in list(laws):
        parent = passing.parents.get(law)
        laws.update({parent, *passing.family.get(law, {}).values(), *passing.family.get(parent, {}).values()} - {None})

    def share(law) -> float:
        n = 0
        for arts, words in rows:
            for suppl, num, eda in arts[:6]:
                scope = _suppl_scope(passing.original_suppl, law) if suppl else ("M", law)
                target = scope and passing.index.get(scope + (_article_path(num, eda),))
                if target and any(words in _squeeze(passing.wording.text[p])[0] for p in passing.wording.parts(target)):
                    n += 1
                    break
        return n / len(rows)
    ranked = sorted(((share(law), law == own_id, law) for law in laws), reverse=True)
    if ranked[0][1] or ranked[0][0] < 0.5 or len(ranked) > 1 and ranked[1][0] > ranked[0][0] - 0.25:
        return None
    if len(rows) < 3 and sum(len(words) for _, words in rows) < 12:
        return None                 # 「知事」 may stand anywhere
    return passing.titles.get(ranked[0][2])


def _article_path(num: str, eda: str) -> str:
    return "-".join(str(kanji_to_int(x)) for x in [num, *re.findall(rf"の({NUMERAL_RE})", eda or "")])


_ANNEX_HEAD = re.compile(r"[^。]*(?:別表|様式)[^。、]{0,30}の?(?:上欄|左欄|第一欄)に掲げる[^。]*。?")


def _annex_heads(records: list[dict], annexes: dict, tables: dict, names, titles) -> dict[str, str]:
    """{annex: the sentence of its law that says how its columns are read} (「別表第一の上欄に掲げる規定中
    同表の中欄に掲げる字句は…」), 「同法の規定」 there written with the law's name (v3.9)."""
    out: dict[str, str] = {}
    for r in records:
        t = r.get("text") or ""
        if "別表" not in t or "欄に掲げる" not in t or r["type"] == "Attachment":
            continue
        for m in _ANNEX_HEAD.finditer(t):
            head = m.group(0)
            same = re.search(r"同法(?=の規定)", head)
            if same:
                law = [split_target(x[2]) for x in law_mentions(t, names, r["law_id"]) if x[1] <= m.start() + same.start()
                       and _target_kind(x[2], t[x[0]:x[1]], titles) == "A"][-1:]
                if law and law[0][0] and not law[0][2]:
                    head = head[:same.start()] + titles.get(law[0][0], "同法") + head[same.end():]
            for ref in extract_annex_refs(head):
                key = (r["law_id"], r.get("suppl_tag") if ref.suppl else None)
                for i in find_annex(annexes.get(key, {}), ref.label, ref.strict):
                    if i in tables and i not in out:
                        out[i] = re.sub(r"別表[^。、]{0,30}?の?(?=上欄|左欄|第一欄)", "次の表の", head)
    return out


def _law_named_at(text: str, end: int, ref_end: int, namer, name_index, suppl=False) -> tuple[str, bool] | None:
    """(law or the reason it is not known, pre-amendment) of the name that ends at `end`, before an annex or a
    paragraph; None if no name does."""
    prev = text[max(0, end - 12):end]
    if not re.search(r"(?:法|令|則|程|準|律|例|号|件)$", prev):
        return None
    ref = SimpleNamespace(law_name_raw=_LAST_WORD.search(text[max(0, end - 60):end]).group(0),
                          promulgation=None, naked=False, suppl=suppl, span=(0, 0))
    tok = _TOKEN_AT_END.search(text[max(0, end - 24):end]) or _NAKED_ALONE.search(prev)
    ref.span = (end - len(ref.law_name_raw), ref_end)
    known = namer.names.ending_at(text, end) or namer.defined_ending_at(end)
    if not known and tok:
        ref = SimpleNamespace(law_name_raw=tok.group(1), promulgation=None, naked=True, suppl=suppl,
                              span=(end - len(tok.group(1)), ref_end))
    if not ref.law_name_raw or not (known or tok or re.search(r"(?:法律?|則|程|準|[政省府]令|施行令|令)$", ref.law_name_raw)) \
            or not known and re.search(r"(?:(?:方|手)法|命令|[項号]の?)$", ref.law_name_raw):
        return None
    hit, skip = _resolve_ext_name(ref, namer, name_index)
    return (hit.law_id, hit.pre_amendment) if hit else (skip or _UNRESOLVED_LAW, False)


def _annex_law(ar, text: str, namer, name_index, before, anchors, old_ends, inside, own_suppl, original_suppl,
               explicit=(), annexes=None) -> tuple[str | None, str | None, bool, str]:
    """(law, tag of the 附則 it belongs to, pre-amendment, how the law was read) of a reference to an
    annex (v3.9; before, 「法別表第一」 was taken for this law's own)."""
    s = ar.span[0]
    own = namer.law_id
    end = s - 1 if text[s - 1:s] == "の" else s

    def tag_of(law):
        if not ar.suppl:
            return None
        scope = own_suppl if law == own else _suppl_scope(original_suppl, law)
        return scope[2] if scope else ""

    def named(target, via):
        law, reason, pre = split_target(target)
        return (law or reason, tag_of(law), pre, via)

    prev = text[max(0, end - 12):end]
    if _SELF_NAME.search(prev):
        pre = before_amendment(text, end - len(_SELF_NAME.search(prev).group(0)))
        return ("amending_law" if namer.own_act and not ar.suppl and not pre else own), tag_of(own), pre, "own"
    if re.search(r"[法令則程準律例号）件]$", prev):
        close = prev.endswith("）")
        if close:
            target = name_target(text, end, namer.names, own, lambda n: namer.defined(n, end))
            if target:
                return named(target, "name")
        else:
            at = _law_named_at(text, end, ar.span[1], namer, name_index, ar.suppl)
            if at:
                return at[0], tag_of(at[0]), at[1], "name"
    if _PRE_AMENDMENT_PREFIX.search(prev):
        return own, tag_of(own), True, "own"
    if re.search(r"(?:告示|条約|議定書|協定|附属書|通達)$", prev):
        return "notice", None, False, "name"
    # 「保険業法施行規則第五十九条第二項に規定する別紙様式第七号」: of the law of that provision, if it has one
    of = re.search(r"(?:に規定する|に定める|に掲げる|の)$", text[max(0, s - 6):s])
    if of:
        at = next((x for x in explicit if x[0] == s - len(of.group(0)) and x[1][0] == "M" and x[1][1] != own), None)
        if at and find_annex((annexes or {}).get((at[1][1], None), {}), ar.label, ar.strict):
            return at[1][1], None, isinstance(at[1], _OldScope), "article_before"
    def has(law):
        return bool(find_annex((annexes or {}).get((law, None), {}), ar.label, ar.strict))
    at = next((x for x in explicit if x[0] == s and x[1][0] == "M" and x[1][1] != own), None)
    if at and not ar.suppl and has(at[1][1]):
        return at[1][1], None, isinstance(at[1], _OldScope), "article_before"      # 「免許法第五条第一項別表第一」
    q = next((b for (a, z), b in inside.items() if a <= s < z), None)
    if q:
        return q[1][1], tag_of(q[1][1]), isinstance(q[1], _OldScope), "quoted_law"
    if before and before[1] != own and not ar.suppl and _FORMS_LISTED.fullmatch(text, before[0], s) and has(before[1]):
        # 「水先法施行規則第一号様式による水先人免許申請書、第三号様式による水先免状再交付申請書」
        return before[1], None, before[3], "enum_carryover"
    if before and ENUM_GAP_PAT.match(_ROW.sub("", text[before[0]:s]) or "、") and len(text[before[0]:s]) < 200:
        return before[1], before[2] if not ar.suppl else tag_of(before[1]), before[3], "enum_carryover"
    law, _, _, at = _enum_carry_ex(text, s, anchors)
    if law and law != _SELF:
        return law, tag_of(law), at in old_ends, "enum_carryover"
    return own, tag_of(own), False, "own"


_IN_ROW = re.compile(r"\t[^\n]*$")
_FORMS_LISTED = re.compile(r"(?:（[^（）]*）)?(?:による|の)[^、。「」（）]{1,40}?(?:（[^（）]*）)?(?:、|及び|並びに|又は|若しくは|及|並ニ)")
_LAST_WORD = re.compile(r"[^、。（）「」『』\n\t\u3000]*$")
_NAKED_ALONE = re.compile(r"(?:^|[^一-鿿々ァ-ヶー])(同法|同令|同規則|同省令|同府令|[新旧]?(?:法|令|規則)|施行令|施行規則|省令)$")
# 「別表第一の三の項、別表第二」, 「別表第一第三号」
_ROW = re.compile(rf"^(?:の?[^、。（）「」及並又若]{{1,12}}の?(?:項|号|欄|部|款))+")


def _quoted_from_other_laws(text: str, explicit, quoted, own_law: str, index, wording) -> dict:
    """{quotation: the citation it is read into} for the 「…」 that quote, or replace, the words of a
    provision of another law (「会社法第八百三十一条第一項中「A」とあるのは、「B」と」). Not when the words
    replaced stand in this law's provision of that number and not in the other's."""
    out, verdict = {}, {}
    for q in quoted:
        base = _quote_base(text, q, explicit, quoted)
        if not base or not base[1] or base[1][0] == "X" or base[1][1] == own_law:
            continue
        if base[0] not in verdict:
            far = _resolve_target(index, *base[1:5])
            near = _resolve_target(index, ("M", own_law), *base[2:5])
            words = wording._NOISE.sub("", text[q[0] + 1:q[1] - 1])
            verdict[base[0]] = bool(far) and not (
                near and not wording.found(far[0], words) and wording.found(near[0], words))
        if verdict[base[0]]:
            out[q] = base
    return out


def _readings(text: str, view, explicit, quoted, index, source: str, namer) -> list[dict]:
    """The quotations that give words of a provision (「第三条第二項中「前項の届出」とあるのは」), those that give
    the words put in their place, and the labels of the rows of its tables, with the citations in
    them (v3.9): {source, provisions, words, kind, at: {span in the node's text: span in the words}}."""
    out = []
    old = None
    for k, q in enumerate(quoted):
        if q[1] <= view.start:
            continue
        label = (q[0] + 1, q[1] - 1) in view.labels
        kind = "label" if label else "new" if k and re.fullmatch(r"とあるのは、?", text[quoted[k - 1][1]:q[0]]) else "old"
        base = _quote_base(text, q, explicit, quoted)
        if not base and not label:
            base, kind = _amended_words_of(text, q, explicit, quoted), "amended"
        if kind != "new":
            old = None
        if not base or not base[1] or base[1][0] == "X":
            continue
        targets = [t[0] for t in [_resolve_target(index, *e[1:5]) for e in _provisions_read(text, q, base, explicit)] if t]
        words = text[q[0] + 1:q[1] - 1]
        r = {"source": source, "of": targets, "words": words, "kind": kind,
             "at": [q[0] + 1, q[1] - 1], "old": old}
        named = namer.names.ending_at(text, q[1] - 1) or namer.defined_ending_at(q[1] - 1)
        if named and named[0] == q[0] + 1:
            r["law"] = split_target(named[1])[0]        # the words are the name of a law, and nothing else
        a, b = view.span(*r["at"]) or (None, None) if words else (None, None)
        if a is None:
            continue
        r["at"] = [a, b]
        if kind != "new":
            old = [a, b]
        out.append(r)
    return out


def _amended_words_of(text: str, q, explicit, quoted):
    """The provision whose amendment the quotation `q` is part of: 「第二条第二号の改正規定（「A」を「B」に改める部分に限
    る。）」. Its text today may have the words B (or A)."""
    prev = next((e for e in reversed(explicit)
                 if e[0] <= q[0] and not any(a < e[0] <= b for a, b in quoted)), None)
    if not prev or q[0] - prev[0] > 1500:
        return None
    gap, pos = "", prev[0]
    for a, b in quoted:
        if prev[0] <= a and b <= q[0]:
            gap += text[pos:a] + "〓"
            pos = b
    return prev if _AMENDED_GAP.match(gap + text[pos:q[0]]) else None


_AMENDED_GAP = re.compile(
    r"(?:[イロハニホヘトチリヌ]|（[^（）〓]*）)*の改正規定(?:中|（|のうち)?"
    r"(?:〓|を|に|の下に|の次に|の上に|改める|加える|削る|部分|改め|加え|削り|、|及び|並びに)*$")


_HOST = "host"
_AMENDED_AT = re.compile(
    rf"(?:第{NUMERAL_RE}[項号](?:の{NUMERAL_RE})*|[イロハニホヘトチリヌ]|（[^（）〓]*）|各号(?:列記以外の部分)?|ただし書|本文|前段|後段|の?見出し|の)*"
    r"(?:(?P<edit>の?改正規定)(?:中|のうち)?|中)(?:（(?:同[条項号]|第[^、。（）〓]{1,12}[項号])?中?)?"
    r"(?:〓|を|に|の下に|の次に|の上に|の前に|から|まで|改める|加える|削る|部分|改め|加え|削り|とし|、|及び|並びに|又は|に限る|を除く)*$")
_AMENDED_TITLES = re.compile(
    r"の?(?:目次|題名|本則|第[^、。（）〓]{1,9}[編章節款目]の?(?:[編章節款目]名)?)(?P<edit>の?改正規定)?(?:中|（)?"
    r"(?:〓|を|に|の下に|の次に|の上に|の前に|から|まで|改める|加える|削る|部分|改め|加え|削り|とし|、|及び|並びに|又は|に限る|を除く)*$")
_EDITED = re.compile(r"(?:を|に|の下に|の次に|の上に|の前に)")
_LAW_BETWEEN = re.compile(r"(?<!同)(?:法律?|令|規則|規程|基準)の?(?:目次|題名|附則|本則|別[表記紙図]|様式|第)|第[^、。（）〓]{1,9}条中[^、。（）〓同第]")


def _amended_provision(text: str, pos: int, explicit, quoted, namer, own_law: str):
    """(law, entry of the provision or None) whose words the quotation around `pos` gives, in the 附則 of an
    amending law: 「第二条第二号の改正規定（「A」を「B」に改める部分に限る。）」, 「電気事業法目次の改正規定（「…」」.
    The law is _HOST where none is named. None if `pos` is in no such quotation (v3.9)."""
    q = next((x for x in quoted if x[0] < pos < x[1]), None)
    if q is None or not _EDITED.match(text, q[1]):
        return None
    start = max(0, q[0] - 1500)
    gap, idx, i = [], [], start
    for a, b in quoted:
        if b <= start or a < i:
            continue
        if a >= q[0]:
            break
        gap += [*text[i:a], "〓"]
        idx += [*range(i, a), a]
        i = b
    gap += text[i:q[0]]
    idx += range(i, q[0])
    line = "".join(gap)
    prev = next((e for e in reversed(explicit) if start <= e[0] <= q[0] and e[5] is not None
                 and not any(a < e[0] <= b for a, b in quoted) and _same_level(text, e[0], q[0], "（）")), None)
    if prev:
        m = _AMENDED_AT.fullmatch(line, bisect_left(idx, prev[0]))
        if m and (m.group("edit") or "改正規定" in text[q[1]:q[1] + 400]):
            if prev[1] is None or prev[1][0] == "X":
                return None
            return _HOST if prev[1] == ("M", own_law) else prev[1][1], prev
    titles = _AMENDED_TITLES.search(line)
    if prev and not titles and prev[1] and prev[1][0] != "X" and "改正規定" in text[prev[0]:q[1] + 400]:
        gap = line[bisect_left(idx, prev[0]):]
        if "。" not in gap and not _LAW_BETWEEN.search(gap):
            # 「…第三十九条の四十八の改正規定、同条第三項の改正規定（「」: the law is still that one
            return _HOST if prev[1] == ("M", own_law) else prev[1][1], None
    m = titles
    if m and (m.group("edit") or "改正規定" in text[q[1]:q[1] + 400]):
        at = idx[m.start()] if m.start() < len(idx) else q[0]
        token = re.search(r"(同法|同令|同規則|同省令|同府令)$", text[:at])
        if token:
            return split_target(namer.last_named(token.group(1), at))[0], None
        known, short = namer.names.ending_at(text, at), namer.defined_ending_at(at)
        if short and (known is None or short[0] <= known[0]):
            return split_target(short[1])[0], None
        if known:
            return known[1], None
        if re.search(r"(?:^|[。、\n中（]|及び|並びに|ただし、)$", text[:at]):
            return _HOST, None
    return None


def _in_amended_law(ref, law: str, suppl: bool, index, original_suppl, above: list[str], contents: bool):
    """((target, fallback level) or None, scope, sure) of a bare article in quoted words of `law`. An order or rule
    may quote an article of the order or act it carries out (`above`) from the middle of a list: a provision only
    that has is that one's. Not sure if both have it, or if neither does and only the article is found:
    _settle_readings keeps such a link only where the amended provision bears it out. `contents`: the words are
    of the table of contents, whose articles are the law's own (v3.9)."""
    def look(lid):
        scope = _suppl_scope(original_suppl, lid) if suppl else ("M", lid)
        return _resolve_target(index, scope, ref.article_path, ref.paragraph, ref.item_path), scope
    hit, scope = look(law)
    if suppl or contents:
        return hit, scope, True
    upper = next(((up, s) for up, s in map(look, above) if up and up[1] == "exact"), None)
    if not hit or hit[1] != "exact":
        return (*upper, True) if upper else (hit, scope, False)
    return hit, scope, not upper


# 「目次の改正規定（「…」を「…」に、「」: within the quotations that change the table of contents
_CONTENTS = re.compile(r"目次(?:の改正規定|中)(?:（[^（）「]*)?(?:「[^「」]*」[^「」。（）]{0,60})*「[^「」]*\Z")


def _co_host(text: str, refs, quoted, ext_spans, own_law: str, laws, index, titles) -> str | None:
    """Another law amended by the act whose 附則 this is, if the articles listed for amendment are that law's:
    「この省令は、公布の日から施行する。ただし、第三百九十六条、第四百五条…の改正規定は」, printed also in the
    other ordinances the same ordinance amended (v3.9)."""
    paths = {(r.article_path, r.paragraph, r.item_path) for r in refs if not r.suppl
             and not any(a < r.span[0] < b for a, b in quoted) and governor_name(text, r.span) is None
             and article_owner(text, r.span, quoted, ext_spans, True, titles.get(own_law, "")) == "host"}
    if not paths:
        return None

    def share(law):
        return sum(bool(index.get(("M", law, p[0]))) for p in paths) / len(paths)
    own = share(own_law)
    if own >= 0.6:
        return None
    ranked = sorted(((share(law), law) for law in laws if law != own_law), reverse=True)
    if not ranked or ranked[0][0] < 0.7 or ranked[0][0] - own < 0.4 or len(ranked) > 1 and ranked[1][0] > ranked[0][0] - 0.3:
        return None
    law = ranked[0][1]
    # small article numbers are found in any law
    weight = sum(1.0 if "-" in p[0] or int(p[0].split("-")[0]) >= 60 else 0.35
                 for p in paths if index.get(("M", law, p[0])))
    return law if weight >= 1.5 else None


def _provisions_read(text: str, q, base, explicit) -> list[tuple]:
    """`base` and the provisions listed with it: 「第三条第一項及び第五条中「…」」."""
    out = [base]
    for e in reversed([e for e in explicit if e[0] < base[0]]):
        if not ENUM_GAP_PAT.match(re.sub(rf"第{NUMERAL_RE}(?:条|項|号)(?:の{NUMERAL_RE})*|同[条項]", "", text[e[0]:out[-1][0]]) or "、"):
            break
        if e[1] and e[1][0] != "X":
            out.append(e)
    return out


def _settle_readings(readings: list[dict], mentions: list[dict], unresolved: list[dict], wording,
                     known=None) -> int:
    """Citations in quoted wording, as the provision that has the words cites them: in 「第三条第二項中「前項
    の届出」とあるのは」 the 前項 is what it is at that place of 第三条第二項. Words put in place of others keep
    the citations they share with them, and the law of their first bare article. Row labels of a table
    (「…の表第二十条の項」) are citations only in this way. Where the provision no longer has the words, a
    citation counted from its place (前条, 同項) is kept with low confidence. `known(id)` tells whether the
    graph has a node. Returns the number of citations changed or added (v3.9)."""
    if not readings:
        _drop_unsure(mentions, unresolved)
        return 0
    wanted = {n for r in readings for t in r["of"] for n in wording.parts(t)}
    cited: dict[str, dict[tuple[int, int], list[dict]]] = {}
    sources = {r["source"] for r in readings}
    for e in mentions:
        if e["source"] in wanted or e["source"] in sources:
            cited.setdefault(e["source"], {}).setdefault(tuple(e["span"]), []).append(e)
    failed: dict[str, dict[tuple[int, int], dict]] = {}
    for u in unresolved:
        if u["source"] in sources:
            failed.setdefault(u["source"], {})[tuple(u["span"])] = u
    drop: set[int] = set()
    solved: set[int] = set()
    added: list[dict] = []
    changed = 0
    by_end: dict[str, dict[int, tuple[int, int]]] = {}

    def cited_at(node, p, z):
        """What the provision cites at p–z of its text, or from before p: the words quoted may begin after the
        name of the law (「令第三百三十六条第四項」 → 中「第三百三十六条第四項」とあるのは)."""
        here = cited.get(node, {})
        if (p, z) in here:
            return here[p, z]
        if node not in by_end:
            by_end[node] = {b: (a, b) for a, b in here}
        span = by_end[node].get(z)
        return here[span] if span and span[0] < p and wording.text[node][p:p + 1] == "第" else []
    by_place = {(r["source"], *r["at"]): r for r in readings}
    moved: dict[tuple, str | None] = {}         # (source, span) of an article now given to another law: the law it had

    def put(source, span, raw, targets: list[dict]):
        nonlocal changed
        here = cited.get(source, {}).get(span, [])
        gone = replaced.get(source, ()) if r["kind"] == "new" and r["source"] == source else ()
        if targets and targets[0]["target"].split("_")[0] in gone and raw[:1] == "第" \
                and not re.search(r"[前次同][条項]", r["words"][:span[0] - r["at"][0]]):
            drop.update(id(e) for e in here if e["target"].split("_")[0] in gone)
            return
        if {e["target"] for e in here} == {e["target"] for e in targets}:
            for e in here:
                if e["extracted_from"] == "QUOTED_REF/amended_words":
                    e["confidence"] = 0.95      # the provision has the words, and cites the same there
            return
        changed += 1
        drop.update(id(e) for e in here)
        u = failed.get(source, {}).get(span)
        if u:
            solved.add(id(u))
        new = [{"source": source, "target": e["target"], "rel": "CITES", "raw": raw, "span": list(span),
                "fallback_level": e["fallback_level"], "extracted_from": "QUOTED_REF/as_quoted",
                **({"version": e["version"]} if "version" in e else {}),
                "confidence": min(e.get("confidence") or 1.0, 0.65)}    # 54 of 60 right in a blind check
               for e in targets if e["target"] != source]
        added.extend(new)
        cited.setdefault(source, {})[span] = new

    # 「租税条約等実施特例法」とあるのは「外国居住者等所得相互免除法」: where the text replaces one law by another, the
    # articles in its other new words are not those of the law replaced.
    replaced: dict[str, set[str]] = {}
    for r in readings:
        old = by_place.get((r["source"], *r["old"])) if r["old"] else None
        if r["kind"] == "new" and old and old.get("law") and r.get("law") and old["law"] != r["law"]:
            replaced.setdefault(r["source"], set()).add(old["law"])

    for r in readings:
        a, b = r["at"]
        source, raw_at = r["source"], lambda span: r["words"][span[0] - a:span[1] - a]
        inner = [s for s in {*cited.get(source, {}), *failed.get(source, {})} if a <= s[0] and s[1] <= b]
        if not inner:
            continue
        inner.sort()
        r["cites"], r["found"] = {}, False
        old = by_place.get((source, *r["old"])) if r["old"] else None
        if r["kind"] == "new":
            first = run = None      # run: (law, end) of the list that stands in place of an article of that law
            for span in inner:
                raw = raw_at(span)
                here = cited.get(source, {}).get(span, [])
                u = failed.get(source, {}).get(span)
                if run and known and raw[:1] == "第" and "条" in raw and (
                        path := u.get("path") if u and not u.get("suppl") else here and _path_of(here[0]["target"])):
                    # 「第五十六条」 → 「第八十条、第八十一条、第八十五条」: all of the law of the first
                    if ENUM_GAP_PAT.match(r["words"][run[1] - a:span[0] - a]):
                        there, exact = _deepest(run[0], path, known)
                        if there:
                            put(source, span, raw, [{
                                "target": there, "fallback_level": "exact" if exact else "paragraph_to_article"}])
                            run = run[0], span[1]
                            continue
                    run = None
                like = (old or {}).get("cites", {}).get(raw)
                if not like and raw[:2] in ("同法", "同令") and not _NAMES_LAW.search(r["words"][:span[0] - a]):
                    # 「第三十六条第一項」 → 「第百三十八条第一項において準用する同法第三十六条第一項」
                    like = (old or {}).get("cites", {}).get(raw[2:])
                if like:
                    put(source, span, raw_at(span), like)
                here = cited.get(source, {}).get(span, [])
                if not here:
                    u = failed.get(source, {}).get(span)
                    lead = next((es for x, es in (old or {}).get("cites", {}).items() if x[:1] == "第" and es), None)
                    home = lead and _BARE_ARTICLE.match(lead[0]["target"])
                    if first is None and u and u.get("path") and not u.get("suppl") and home and known and "_as" not in home.group(1) \
                            and (span[0] == a or r["words"][span[0] - a - 1] in "、「（"):
                        art, pnum, item = u["path"]     # not an article of this law
                        there = f"{home.group(1)}_a{art}"
                        for deeper in (f"_p{pnum}" if pnum else None, f"_i{item}" if pnum and item else None):
                            if deeper and known(there + deeper):
                                there += deeper
                        if known(there):
                            exact = there.count("_") - home.group(1).count("_") == 1 + bool(pnum) + bool(item)
                            put(source, span, raw_at(span), [{
                                "target": there, "fallback_level": "exact" if exact else "paragraph_to_article"}])
                            first, run = cited[source][span], (home.group(1), span[1])
                    continue
                path = _BARE_ARTICLE.match(here[0]["target"])
                if first is None and path and not like and raw_at(span)[:1] == "第" and old and known \
                        and (span[0] == a or r["words"][span[0] - a - 1] in "、「（"):
                    lead = next(((x, es) for x, es in old.get("cites", {}).items() if x[:1] == "第" and es), None)
                    home = lead and _BARE_ARTICLE.match(lead[1][0]["target"])
                    if home and home.group(1) != path.group(1) and "_as" not in home.group(1):
                        there = home.group(1) + path.group(2)
                        if known(there):
                            put(source, span, raw_at(span), [{**here[0], "target": there}])
                            run = home.group(1), span[1]
                first = first or here
            loose = bool(old) and not old.get("found")
        else:
            places = wording.places(r["of"], r["words"])
            r["found"] = bool(places)
            for span in inner:
                seen = []
                for node, at in places:
                    p, z = at(span[0] - a), at(span[1] - 1 - a) + 1
                    seen.append(cited_at(node, p, z))
                seen = [x for x in seen if x]
                if seen and all({e["target"] for e in x} == {e["target"] for e in seen[0]} for x in seen):
                    put(source, span, raw_at(span), seen[0])
                    r["cites"][raw_at(span)] = seen[0]
                elif r["kind"] == "label":
                    drop.update(id(e) for e in cited.get(source, {}).pop(span, []))
            loose = not places and r["kind"] == "old"
        for span in inner:
            # An article that the provision cites elsewhere in its text, of another law: 「第百六十七条の七第三項から
            # 第六項までの規定の」 where it says 「所得税法施行令第百六十七条の七第三項」, 「「第十七条から」の下に「…」を加える」
            # where it says 「商業登記法第一条の三から…」
            u, here = failed.get(source, {}).get(span), cited.get(source, {}).get(span, [])
            guess = here[0] if len(here) == 1 and here[0]["extracted_from"] == "QUOTED_REF/amended_words" \
                and here[0]["confidence"] < 0.95 else None
            path = u["path"] if u and id(u) not in solved and u.get("path") and not u.get("suppl") else \
                guess and guess.get("path")
            if not path or not known:
                continue
            art, pnum, item = path
            homes = {m.group(1) for t in r["of"] for n in wording.parts(t) for es in cited.get(n, {}).values() for e in es
                     if (m := _BARE_ARTICLE.match(e["target"])) and "_as" not in m.group(1)
                     and re.match(rf"_a{re.escape(art)}(?:_|$)", m.group(2))}
            guessed = guess and guess["target"].split("_")[0]
            if guessed in homes:
                guess["confidence"] = 0.95
                guess.pop("unsure", None)
            elif len(homes) == 1:
                there, exact = _deepest(homes.pop(), path, known)
                if there:
                    put(source, span, raw_at(span), [{
                        "target": there, "fallback_level": "exact" if exact else "paragraph_to_article",
                        "confidence": 0.8}])
                    moved[source, span] = guessed
            elif guess or r["kind"] in ("old", "amended"):
                near = _nearest_law(art, r, cited, wording, 8 if guess else 3)
                there, exact = _deepest(near[1], path, known) if near else (None, False)
                if not exact:
                    continue
                if near[1] == guessed:
                    guess.pop("unsure", None)
                elif not guess or "unsure" in guess or near[0] <= 3 or any(
                        e["target"].startswith(f"{guessed}_") for t in r["of"] for n in wording.parts(t)
                        for es in cited.get(n, {}).values() for e in es):
                    put(source, span, raw_at(span), [{"target": there, "fallback_level": "exact", "confidence": 0.8}])
                    moved[source, span] = guessed
        if loose:
            for span in inner:
                for e in cited.get(source, {}).get(span, []):
                    if _COUNTED_FROM_PLACE.match(e["extracted_from"]):
                        e["confidence"] = min(e.get("confidence") or 1.0, 0.6)
    if known:
        # 「第百九十七条第一項第一号から第四号まで若しくは第七号」: the paragraphs and items listed after an article
        # whose law only the quoted provision tells.
        had: dict[str, set[str]] = {}
        for (source, _), law in moved.items():
            if law:
                had.setdefault(source, set()).add(law)
        for source in {**failed, **had}:
            todo = sorted([s for s, u in failed.get(source, {}).items()
                           if u["kind"] == "bare_locator" and id(u) not in solved]
                          + [s for s, es in cited.get(source, {}).items() if source in had and len(es) == 1
                             and es[0]["extracted_from"].startswith("BARE_LOCATOR")
                             and es[0]["target"].split("_")[0] in had[source]])
            if not todo:
                continue
            text = wording.text[source]
            heads = sorted(s for s, es in cited.get(source, {}).items() if len(es) == 1
                           and es[0]["extracted_from"] == "QUOTED_REF/as_quoted" and "条" in es[0]["raw"])
            for span in todo:
                head = next((s for s in reversed(heads) if s[1] <= span[0]), None)
                if head is None or not ENUM_GAP_PAT.match(text[head[1]:span[0]]):
                    continue
                edge = cited[source][head][0]
                m = _BARE_ARTICLE.match(edge["target"])
                if not m or "_as" in m.group(1):
                    continue
                path = _locators(text[head[0]:head[1]] + text[head[1]:span[1]])
                there, exact = _deepest(m.group(1), (_path_of(edge["target"])[0], *path), known)
                if there and exact:
                    put(source, span, text[span[0]:span[1]], [{
                        "target": there, "fallback_level": "exact",
                        **{k: edge[k] for k in ("confidence", "version") if k in edge}}])
    mentions[:] = [e for e in mentions if id(e) not in drop] + [e for e in added if id(e) not in drop]
    unresolved[:] = [u for u in unresolved if id(u) not in solved]
    _drop_unsure(mentions, unresolved)
    return changed


def _drop_unsure(mentions: list[dict], unresolved: list[dict]) -> None:
    """Take back the links that _in_amended_law was not sure of and no provision bears out (of those that could be
    checked, one in five was right), and the fields only _settle_readings needs."""
    kept = []
    for e in mentions:
        path = e.pop("path", None)
        if e.pop("unsure", False):
            unresolved.append({"kind": "internal", "source": e["source"], "raw": e["raw"], "span": e["span"],
                               "suppl": False, "amend_suppl": "words", "path": path})
        else:
            kept.append(e)
    mentions[:] = kept


def _nearest_law(art: str, r: dict, cited, wording, reach: int) -> tuple[float, str] | None:
    """(distance, law) of the law of which the provisions `r["of"]` cite the article nearest in number to `art`: a list
    of articles is in order, and its law is named once, at its head. Only if no other law's is nearly as near,
    or the article differs in its branch number alone; a small number is found in any law (v3.9)."""
    here = _numbers(art)
    best: dict[str, float] = {}
    for n in {n for t in r["of"] for n in wording.parts(t)}:
        for es in cited.get(n, {}).values():
            for e in es:
                m = _BARE_ARTICLE.match(e["target"])
                if not m or "_as" in m.group(1):
                    continue
                there = _numbers(_path_of(e["target"])[0])
                far = abs(there[0] - here[0]) + (0.1 * abs(there[1] - here[1]) if there[0] == here[0] else 0)
                best[m.group(1)] = min(far, best.get(m.group(1), 99))
    ranked = sorted((far, law) for law, far in best.items())
    if not ranked:
        return None
    far, gap = ranked[0][0], (ranked[1][0] if len(ranked) > 1 else 99) - ranked[0][0]
    if gap > 0 and (far < 1 or far <= reach and gap >= 5 and (here[0] >= 20 or reach > 3 and far <= 3)):
        return ranked[0]
    return None


def _numbers(art: str) -> tuple[int, int]:
    n = [int(x) for x in art.split("-")]
    return n[0], n[1] if len(n) > 1 else 0


_BARE_ARTICLE = re.compile(r"(.+)(_a[\d-]+(?:_p.+)?)$")


def _path_of(node: str) -> tuple:
    """(article, paragraph, item) of a node id."""
    m = re.search(r"_a([\d-]+)(?:_p(\d+)(?:_i([\d-]+))?)?$", node)
    return (m.group(1), int(m.group(2)) if m.group(2) else None, m.group(3)) if m else ()


def _deepest(law: str, path: tuple, known) -> tuple[str | None, bool]:
    """(the node of `law` nearest to `path`, whether it is the provision itself)."""
    art, pnum, item = path
    there = f"{law}_a{art}"
    if not known(there):
        return None, False
    if item and not pnum and known(f"{there}_p1_i{item}"):
        return f"{there}_p1_i{item}", True
    if pnum and known(f"{there}_p{pnum}"):
        there += f"_p{pnum}"
        if item and known(f"{there}_i{item}"):
            return f"{there}_i{item}", True
        return there, not item
    return there, not pnum and not item


def _locators(text: str) -> tuple[int | None, str | None]:
    """(paragraph, item) that a list of locators has come to at its end: 「第百九十七条第一項第一号から第四号」 → 1, 4."""
    pnum = item = None
    for m in re.finditer(rf"第({NUMERAL_RE})(条|項|号)((?:の{NUMERAL_RE})*)", re.sub(r"（[^（）]*）", "", text)):
        if m.group(2) == "条":
            pnum = item = None
        elif m.group(2) == "項":
            pnum, item = kanji_to_int(m.group(1)), None
        else:
            item = _article_path(m.group(1), m.group(3))
    return pnum, item
_NAMES_LAW = re.compile(r"(?<!同)(?:法律?|令|規則)(?:（[^（）]*）)?(?:附則)?第")
_COUNTED_FROM_PLACE = re.compile(r"(?:QUOTED_REF|REFERENTIAL)/(?:[前次同]|other_copy)|BARE_LOCATOR/")


def _old_text(scope) -> dict:
    """Edge fields for a citation of a text before an amendment."""
    return {"version": "pre_amendment", "confidence": 0.7} if isinstance(scope, _OldScope) else {}


_AMENDMENT_WORDS = frozenset({"新法", "旧法", "新令", "旧令", "新規則", "旧規則"})
_WORD_GOES_ON = re.compile(
    r"(?=[一-鿿々ァ-ヶー])(?!別[表紙記]|様式|書式|附則(?!使用済)|第|施行|適用(?![一-鿿])|及|並|又|若|等|中(?![一-鿿])|以|違反|所定|相当|前文|本則|目次)")


def _amendment_word(ref, namer: _Namer) -> str | None:
    """Target of a 新法/旧法 written without an article: what it is defined as, else the law whose amendment's 附則
    this is; None if it is only part of a longer word. Up to v3.8 it was always taken for this law, also where
    「改正前の本州四国連絡橋公団法（次項において「旧法」という。）」 makes it another one (v3.9)."""
    text, (a, b) = namer.text, ref.span
    if _WORD_GOES_ON.match(text, b):
        return None
    hit = namer.defined_ending_at(b)
    if hit and hit[0] <= a:
        return hit[1]                       # also 「令和五年旧法」, 「四年新法」
    if re.search(r"(?:年|仮定|改正|の国の|[ァ-ヶー])$", text[max(0, a - 6):a]):
        return None
    base, title = ref.kind[1:], namer.titles.get(namer.law_id, "")
    if namer.own_act and (base == _self_token(namer.law_id) or title.endswith(base) and not is_act(namer.law_id)):
        return ("" if ref.kind[0] == "新" else PRE) + namer.law_id
    return _UNRESOLVED_LAW


def _law_token_target(ref, namer: _Namer) -> str | None:
    """The law a 同法/同令 written without an article stands for."""
    if ref.kind not in _TOKEN_KINDS:
        return None
    return split_target(namer.last_named(ref.kind, ref.span[0]))[0]


def _dedup_edges(edges: list[dict]) -> list[dict]:
    seen: set[tuple] = set()
    out: list[dict] = []
    for e in edges:
        k = (e["source"], e["target"], e["rel"])
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


# Suffix patterns that map a parent statute name to its delegated forms.
_FAMILY_SUFFIX_TO_KIND: list[tuple[str, str]] = [
    # ('施行令', '政令') — Cabinet Order delegated by an Act
    ("施行令", "政令"),
    ("施行規則", "省令"),  # often called 省令; some are 内閣府令
    ("施行細則", "規則"),
]


def _build_family_index(name_to_id: dict[str, str]) -> dict[str, dict[str, str]]:
    """Map source_law_id → {target_kind: target_law_id} for DELEGATES_TO.

    Heuristic: '○○法施行令' is the 政令 family member of '○○法'.
    """
    out: dict[str, dict[str, str]] = {}
    for name, lid in name_to_id.items():
        for suffix, kind in _FAMILY_SUFFIX_TO_KIND:
            if not name.endswith(suffix):
                continue
            base = name[: -len(suffix)]
            parent_id = name_to_id.get(base)
            if parent_id and parent_id != lid:
                out.setdefault(parent_id, {})[kind] = lid
    return out


_SELF_OR_MODIFIER = {"本条", "本項", "本法", "本令", "本規則", "各号"}
_GROUP_KINDS = {"前N条", "前各条", "前N項", "前各項", "前N号"}
# Relative to the place the text stands in (同条/同項/同号 have an antecedent instead).
_POSITIONAL = {"前条", "次条", "前項", "次項", "前号", "次号", "前各号"} | _GROUP_KINDS


class _Copies(dict):
    """The index of provisions, in which one that a 附則 printed in part (抄) lacks is found in the other
    copies of the 附則 of the same amending law, the fullest first (v3.9)."""

    def __init__(self, index: dict, acts: dict):
        super().__init__(index)
        self.act_of = {block: num for num, blocks in acts.items() for block in blocks}
        rank = {block: k for blocks in acts.values() for k, block in enumerate(blocks)}
        best: dict[tuple, tuple[int, str]] = {}
        for key, node in index.items():
            if key[0] != "S" or not node:
                continue
            num = self.act_of.get(key[1:3])
            if num is not None:
                k, r = (num, *key[3:]), rank[key[1:3]]
                if k not in best or r < best[k][0]:
                    best[k] = r, node
        self.elsewhere = {k: node for k, (_, node) in best.items()}

    def get(self, key, default=None):
        hit = super().get(key)
        if hit is None and key[0] == "S":
            num = self.act_of.get(key[1:3])
            if num is not None:
                hit = self.elsewhere.get((num, *key[3:]))
        return default if hit is None else hit


class _OldScope(tuple):
    """The scope of a citation of a text before an amendment (「旧○○法第N条」); the citations that
    follow it (同条第二項, 及び第五条) are of that text too (v3.9)."""


class _OutsideCorpus(list):
    """No targets, because the antecedent of 同条/同項/同号 is a citation of a
    law outside the corpus. `reason` is that citation's skip reason
    (_OUT_OF_SCOPE member) or _UNRESOLVED_LAW."""

    def __init__(self, reason: str):
        super().__init__()
        self.reason = reason


def _quote_spans(text: str) -> list[tuple[int, int]]:
    """Outermost 「…」 spans. Unbalanced brackets are ignored."""
    if "「" not in text:
        return []
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "「":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "」" and depth:
            depth -= 1
            if depth == 0:
                out.append((start, i + 1))
    return out


# 「第四条の規定の施行の際現に同条の規定による改正前の○○法…」
_AMENDING_ARTICLE_TAIL = re.compile(r"の規定(?:による(?:改正|廃止)|の施行)")


def _is_amending_article(ref, text: str, ext_spans: list[tuple[int, int]]) -> bool:
    """True if a 同条 in an amending law's 附則 is that law's own article: 「第四条の規定（同条中
    消費税法第二条…の改正規定」 (an article that amends another law) and 「同条の規定による改正前の」
    (v3.7)."""
    if ref.kind != "同条" or ref.paragraph or ref.item:
        return False
    end = ref.span[1]
    return bool(_AMENDING_ARTICLE_TAIL.match(text, end)) or (
        text[end:end + 1] == "中" and any(s in (end, end + 1) for s, _ in ext_spans))   # the name may keep 中


def _resolve_group(kind: str, count: int | None, own_scope, src_art_path, src_pnum, src_item_path,
                   ctx, index) -> list[tuple[str, str]]:
    """前N項/前各項, 前N条/前各条, 前N号 → every provision meant, or [] unless all of them are in
    the block (an excerpted 附則 may lack some) (v3.7)."""
    if kind in ("前N項", "前各項"):
        if not src_pnum:
            return []
        first = src_pnum - count if count else 1
        ids = [index.get(own_scope + (src_art_path, p)) for p in range(first, src_pnum)] if first > 0 else []
    elif kind == "前N号":
        items = ctx.item_ids_by_para.get((src_art_path, src_pnum), [])
        idx = next((i for i, (ip, _) in enumerate(items) if ip == src_item_path), None)
        ids = [i for _, i in items[idx - count:idx]] if idx is not None and idx >= count else []
    else:
        paths, idx = ctx.article_paths, ctx.art_path_to_idx.get(src_art_path)
        if idx is not None and count and own_scope[0] == "S" and not (idx >= count and all(
                _adjacent_articles(a, b) for a, b in zip(paths[idx - count:idx], paths[idx - count + 1:idx + 1]))):
            ids, path = [], src_art_path        # some not printed here, perhaps in another copy (v3.9)
            for _ in range(count):
                path = path and _neighbour(index, own_scope, path, -1)
                ids.insert(0, path and index.get(own_scope + (path,)))
            return [(i, "exact") for i in ids] if all(ids) else []
        if idx is None or idx < (count or 1):
            return []
        run = paths[idx - count if count else 0:idx + 1]
        if not all(_adjacent_articles(a, b) for a, b in zip(run, run[1:])) or (
                not count and run[0] != "1"):
            return []
        ids = [ctx.article_id_by_path.get(p) for p in run[:-1]]
    return [(i, "exact") for i in ids] if ids and all(ids) else []


class _Wording:
    """The words of provisions, as evidence of which one is cited: in 「同項中「A」とあるのは「B」と」
    the provision cited has the words A (v3.9)."""

    _READS = re.compile(r"(?:の規定)?中「")
    _LISTED = re.compile(r"(?:この場合において、|[とし]、|とあり、|及び|並びに)$")
    _NOISE = re.compile(r"[\s（）()、。]")

    def __init__(self, records):
        self.text = {r["id"]: r.get("text") or "" for r in records if r["type"] != "Law"}
        self.paragraphs: dict[str, list[str]] = {}
        self.items: dict[str, list[str]] = {}
        for i in self.text:
            head, sep, tail = i.rpartition("_p")
            if sep and tail.isdigit():
                self.paragraphs.setdefault(head, []).append(i)
            head, sep, tail = i.rpartition("_i")
            if sep and "_p" in head:
                self.items.setdefault(head, []).append(i)
        self._last = ("", "")
        self._plain: dict[str, tuple[str, list[int]]] = {}

    def parts(self, target: str) -> list[str]:
        """The nodes that hold the text of a provision: itself, its paragraphs and their items."""
        paras = self.paragraphs.get(target, [])
        return [n for p in (target, *paras) for n in (p, *self.items.get(p, ())) if n in self.text]

    def places(self, targets: list[str], words: str) -> list[tuple[str, object]]:
        """[(node, position in `words` → position in the node's text)] where the provisions have the
        words. Line breaks and spaces do not count."""
        plain = _squeeze(words)[0]
        out = []
        for node in dict.fromkeys(n for t in targets for n in self.parts(t)):
            if node not in self._plain:
                if len(self._plain) > 400:
                    self._plain.clear()
                self._plain[node] = _squeeze(self.text[node])
            text, origin = self._plain[node]
            at = text.find(plain) if plain else -1
            while at >= 0 and len(out) < 60:
                counts = _squeeze_index(words)
                out.append((node, lambda i, at=at, origin=origin, counts=counts: origin[at + counts[i]]))
                at = text.find(plain, at + 1)
        return out

    def replaced(self, text: str, end: int, start: int | None = None) -> str | None:
        """The words A, if the citation that ends at `end` is followed by 中「A」とあるのは. With
        `start`, only where one reading follows another or 「この場合において、」, not in 「…第二条第一項の
        適用については、同項中」, where the antecedent is plain."""
        m = self._READS.match(text, end)
        if not m or start is not None and not self._LISTED.search(text[max(0, start - 9):start]):
            return None
        depth, i = 1, m.end()
        while i < len(text) and depth:
            depth += (text[i] == "「") - (text[i] == "」")
            i += 1
        words = self._NOISE.sub("", text[m.end():i - 1])
        return words if len(words) >= 5 and text.startswith("とあ", i) else None

    def found(self, target: str | None, words: str) -> bool:
        if not target:
            return False
        if self._last[0] != target:
            parts = [self.text.get(target, ""), *(self.text[p] for p in self.paragraphs.get(target, ()))]
            self._last = (target, self._NOISE.sub("", "".join(parts)))
        return words in self._last[1]


def _squeeze(text: str) -> tuple[str, list[int]]:
    """`text` without white space, and where each character that is left stood."""
    origin = [i for i, ch in enumerate(text) if not ch.isspace()]
    return "".join(text[i] for i in origin), origin


def _squeeze_index(text: str) -> list[int]:
    """For each position of `text`, how many characters other than white space come before it."""
    out, n = [], 0
    for ch in text:
        out.append(n)
        n += not ch.isspace()
    return out


def _by_wording(entry, others, locate, index, wording, words: str | None):
    """`entry`, or the first of `others` whose provision has the replaced `words` when that of
    `entry` is in the graph and lacks them. `locate(e)` gives the scope and locators cited if `e` is
    the antecedent."""
    def target(e):
        scope, *path = locate(e)
        hit = _resolve_target(index, scope, *path) if scope and scope[0] != "X" else None
        return hit[0] if hit and hit[1] == "exact" else None

    own = target(entry) if words and entry else None
    if not own or wording.found(own, words):
        return entry
    return next((e for e in others if wording.found(target(e), words)), entry)


def _same_level(text: str, a: int, b: int, marks: str = "（）「」") -> bool:
    """True unless a （ or 「 (those in `marks`) that is open at `a` is closed before `b`."""
    gap = text[a:b]
    for left, right in zip(marks[::2], marks[1::2]):
        depth = 0
        for ch in gap if right in gap else "":
            depth += (ch == left) - (ch == right)
            if depth < 0:
                return False
    return True


def _antecedent(text: str, before, at: int, fits, exists, quoted=(), item: bool = False):
    """The citation 同条/同項/同号 at `at` stands for: the last one that `fits`, but one in a
    parenthetical closed since yields to one outside it in the same sentence and quotation, unless
    only the former has the provision named (`exists`): in
    「第二十五条第四項（第二十六条第二項において準用する場合を含む。）の規定による届出を受理し、同条第六項」 it is
    第二十五条 (v3.9). An `item` (同号) outside must also be in the last provision named there. Between two parentheticals (「…（第四条において同じ。）又は…（同条において同じ。）」)
    it is the last one."""
    last = next((e for e in reversed(before) if fits(e)), None)
    if last is None or not text or _same_level(text, last[0], at, "（）"):
        return last
    depth = 0
    for i in range(last[0], at):
        depth += (text[i] == "（") - (text[i] == "）")
        if depth < 0:
            break
    if text.count("（", i, at) >= text.count("）", i, at):
        return last             # `at` is in a parenthetical opened since
    start = max([_sentence_start(text, at), *(a for a, b in quoted if a < at < b)])
    outer = next((e for e in reversed(before) if fits(e) and e[0] >= start
                  and _same_level(text, e[0], at, "（）")), None)
    if outer is None or exists(last) and not exists(outer):
        return last
    if item and any(e[0] > outer[0] and not fits(e) and _same_level(text, e[0], at, "（）") for e in before):
        # 「第二条第十五号に掲げる行為に対する府令第十六条第一項（第十号に係る部分に限る。）の…同号」
        return last
    return outer


# Before a paragraph of this article: 「（以下第三項までにおいて…」, 「その他第一項の…」, 「この条第二項」
_NOT_A_NAME = re.compile(r"(?:(?<![一-鿿])以下|その他|(?:この|(?<![一-鿿])本)条|(?<![一-鿿])毎年|当該|の際|[ノのる]外|以後|した後|の結果|職務上|計算上|納期限後|[ぁ-ん]等)$")


def _bare_locator(ref, text: str, explicit, own_scope, src_art_path, src_pnum, index, quoted,
                  words_of=None, amending: bool = False) -> tuple:
    """Entry (see `explicit`) for a 第N項 written without an article or a 第N号 written without a
    paragraph: the antecedent of a following 同項/同号 (「第一項の請求があつたときは…同項」, v3.6) and
    itself a citation (v3.9).

    Article (and paragraph, for 第N号): those of the citation it continues (「法第三条第一項及び
    第二項」, 「第五条中「第一項」」, 「法第三条（第一項に係る部分に限る。）」, 「第一項第一号又は第二号」);
    inside a 読み替え quotation, those of the provision being read differently; otherwise the
    citing article (paragraph). Without a known one — after a name (「旧第二項」「別表第一第二項」), or
    when the citing article has no such paragraph — the entry has no target, so a following
    同項 gets none either. names_article is None (同条 skips it, and 同号 does too unless it names an
    item) or "" for 第N号 (同項 skips it too: 「前項第四号から第七号まで（第五号ハを除く。）、同項第九号」)."""
    s, end = ref.span
    is_item = ref.kind in ("第N号", "表の号")

    def entry(scope, art=src_art_path, pnum=src_pnum if is_item else ref.paragraph):
        return end, scope, art, pnum, ref.item_path, "" if is_item else None

    if ref.kind == "本条":
        return entry(own_scope)
    if ref.kind in ("表の項", "表の号"):
        prev = next((e for e in reversed(explicit) if e[0] <= s), None)
        if prev and prev[1] and prev[1][0] != "X" and re.fullmatch(r"の(?:表の?)?", text[prev[0]:s]):
            # 「第四十三条第一項の表の第一号及び第四号」: rows of the table in 第四十三条第一項
            return end, prev[1], prev[2], prev[3], "表", ""
        return entry(("X", "table_row"))
    q = next((x for x in quoted if x[0] < s < x[1]), None)
    # The last citation before it, passing over those in a parenthetical closed since:
    # 「…第二項若しくは第三項（同条第六項において準用する場合を含む。）又は第五項」.
    prev = next((e for e in reversed(explicit) if e[0] <= s and _same_level(text, e[0], s)), None)
    if prev:
        gap = text[prev[0]:s]
        named = prev[4] if is_item else prev[3]     # the citation it continues names an item/paragraph
        if (named is None and re.fullmatch(r"(?:本文|ただし書|前段|後段|各号(?:列記以外の部分)?)?（", gap)) or gap and ENUM_GAP_PAT.match(gap) and (
                named is not None or gap.endswith("中「") or (gap[0] == "（" and gap[-1] == "）")):
            return entry(prev[1], prev[2], prev[3] if is_item else ref.paragraph)
        if is_item and prev[4] is None and gap in ("中", "中「"):
            return entry(prev[1], prev[2], prev[3])                 # 「第一項中第三号を…」
        if not gap and not is_item and prev[3] is not None and prev[4] is None:
            return entry(prev[1], prev[2])                          # 「第三十条第二項第三項」, before 1946 (v3.9)
    if prev and amending and prev[1] and prev[1][0] != "X" and _RENUMBERED.fullmatch(text, prev[0], s) \
            and (not q or q[0] < prev[0]):
        # 「介護保険法第百十五条の四十五中第五項を第九項とし、第四項の次に四項を加える改正規定」 (v3.9)
        return entry(prev[1], prev[2], prev[3] if is_item else ref.paragraph)
    if q:
        base = _quote_base(text, q, explicit, quoted, s)
        if not base and words_of and not _MID_LIST.match(text, q[0] + 1):
            base = words_of[1]      # 「第十八条の改正規定（「第三項」を「第四項」に改める部分に限る。）」 (v3.9)
        if base and (base[3] is not None or not is_item):
            return entry(base[1], base[2], base[3] if is_item else ref.paragraph)
        return entry(("X", "quoted_paragraph"))
    base = _quote_base(text, (s, s), explicit, quoted, read_on=True)
    if base:                # 「同項第三号中「…」とあるのは「…」と、第四号中「…」とあるのは」
        return entry(base[1], base[2], base[3] if is_item else ref.paragraph)
    if re.search(r"[一-鿿々）](?<!乃至)(?<!中)\Z", text[:s]) and not _NOT_A_NAME.search(text[max(0, s - 6):s]):   # \Z: 「二<newline>第六項の」 is not a name
        return entry(("X", "named_paragraph"))
    key = own_scope + ((src_art_path, src_pnum, ref.item_path) if is_item else (src_art_path, ref.paragraph))
    if index.get(key):
        return entry(own_scope)
    if is_item:
        # 「前項第四号から第七号までの規定は…第五号の」: an item this paragraph does not have is that
        # of the paragraph named last, if it has one.
        prev = next((e for e in reversed(explicit) if e[0] <= s and e[3] is not None and e[5] != ""
                     and not any(a < e[0] <= b for a, b in quoted)), None)
        if prev and prev[1] and prev[1][0] != "X" and index.get(prev[1] + (*prev[2:4], ref.item_path)):
            return entry(prev[1], prev[2], prev[3])
    return entry(("X", "missing_paragraph"))


# Between the parts of one article that an amendment renumbers, moves or adds to: 「第五十八条中第十一号を第十五号
# とし、第十号を第十四号とし、第六号から第九号までを四号ずつ繰り下げ、第五号」
_RENUMBERED = re.compile(
    rf"(?:の?改正規定|中|のうち|を|とし|とする|から|まで|の次に|の前に|に|と|の|同[条項号]|第{NUMERAL_RE}[項号](?:の{NUMERAL_RE})*|[一二三四五六七八九十]+[項号]"
    r"|ずつ|繰り[下上]げ|次の|ように|加え|加える|削り|削る|改め|改める|ただし書|本文|前段|後段|各号(?:列記以外の部分)?|[イロハニホヘトチリヌ]"
    r"|（(?=第[^（）]*(?:に係る部分|を除く|に限る))|（[^（）]*）|、|及び|並びに|又は|若しくは)+")
_MID_LIST = re.compile(r"、|及び|並びに|又は|若しくは|から|まで")
# What may stand between the provision whose wording is changed and the quotation (quotations
# removed): 「第十七条第二項中「前項」とあり、及び「…」とあるのは「…」と、「…」とあるのは」.
_READ_AS_GAP = re.compile(
    rf"(?:第{NUMERAL_RE}号(?:の{NUMERAL_RE})*)?(?:[イロハニホヘトチリヌ](?:(?:、|及び|並びに|又は|若しくは|から)[イロハニホヘトチリヌ])*(?:まで)?)?"
    r"(?:（[^（）]*）|各号列記以外の部分|各号|本文|ただし書|前段|後段"
    r"|の規定|の表|\s)*(?:の適用については)?[、，]?中(?:とあるのは|とあるのも|とあり|とする|と読み替え|と|、|，|及び|並びに|又は"
    r"|若しくは|の下に|を加え|は|これらの規定|\s)*$")


# 「…中「…」とあるのは「…」と、」: the reading goes on with another part of the same provision.
_READ_ON_GAP = re.compile(_READ_AS_GAP.pattern[:-1] + r"(?<=と)[、，]?(?:及び|並びに)?$")


def _quote_base(text: str, q: tuple[int, int], explicit, quoted, at: int | None = None,
                read_on: bool = False):
    """The provision whose wording the quotation `q` gives (読み替え): 「第十七条第二項中「前項」とある
    のは「…」と」 → 第十七条第二項's entry in `explicit`, or None. A 前項 or 第一項 in the quotation
    (at `at`, not in a quotation within it) is counted from there (v3.9). `read_on`: q is the
    place after 「…」と、."""
    if at is not None and text.count("「", q[0], at) - text.count("」", q[0], at) > 1:
        return None
    prev = next((e for e in reversed(explicit)
                 if e[0] <= q[0] and not any(a < e[0] <= b for a, b in quoted)), None)
    if not prev:
        return None
    gap, pos = "", prev[0]
    for a, b in quoted:
        if prev[0] <= a and b <= q[0]:
            gap += text[pos:a]
            pos = b
    gap += text[pos:q[0]]
    return prev if (_READ_ON_GAP if read_on else _READ_AS_GAP).match(gap) else None


def _resolve_referential_ref(ref, explicit, own_scope, src_art_path, src_pnum,
                             src_item_path, ctx, index,
                             quoted: list[tuple[int, int]] = (),
                             amending: bool = False, base=None, contexts=None,
                             text: str = "", wording=None) -> list[tuple[str, str]] | None:
    """Structural referential tokens. Returns [(target_id, fallback_level)]
    ([] = unresolved), or None when the token is not handled here (law-level
    tokens like 同法/新法 go to resolve_referential).

    同条/同項/同号 refer to the nearest preceding explicit citation in the same
    text (「第十条…同条第二項」); without one they fall back to the source's
    own article / paragraph. If that citation names a law outside the corpus
    the result is an empty _OutsideCorpus carrying the reason. Citations inside
    a 「…」 quotation are not antecedents of a token outside it.
    前条/次条/前項/次項/前号/次号 navigate the source's own 本則 or 附則 block. A trailing locator (同条第二項) narrows
    the target. Resolved 同条/同項 become antecedents for later tokens.
    `amending`: a 同条 that is the amending law's own article (_is_amending_article), not in
    the corpus. A 前項 etc. inside a 「…」 quotation is relative to the place the quoted text is
    put (読み替え), not to this provision (v3.7): `base` when the text says which, else no target.
    """
    kind = ref.kind
    before = [e for e in explicit if e[0] <= ref.span[0]]
    if quoted and not any(s <= ref.span[0] < e for s, e in quoted):
        # 読み替え: in 「第五条第二項中「第三条第一項」とあるのは「第四条第一項」と、同項中…」
        # the quoted citations are text being replaced, not antecedents of 同項.
        before = [b for b in before if not any(s < b[0] <= e for s, e in quoted)]
    elif quoted:
        # nor, in 「前号」とあるのは「同号」, what the words with 同号 replace (v3.9)
        k = next(k for k, (s, e) in enumerate(quoted) if s <= ref.span[0] < e)
        if k and re.fullmatch(r"とあるのは、?", text[quoted[k - 1][1]:quoted[k][0]]):
            before = [b for b in before if not quoted[k - 1][0] < b[0] <= quoted[k - 1][1]]
    # 同条 means the last *article* named: in 「第二十五条…準用する。この場合に
    # おいて、前項…同条第二項」 the antecedent is 第二十五条, not 前項's article.

    def exists(e):
        """Whether the law of entry `e` has the provision the token would then name (同条第二項)."""
        path = {"同条": (e[2], ref.paragraph, ref.item_path), "同項": (e[2], e[3], ref.item_path),
                "同号": (e[2], e[3], e[4])}[kind]
        while path[-1] is None:
            path = path[:-1]
        return bool(e[1]) and (kind != "同号" or e[4] is not None) and bool(index.get(e[1] + path))

    def antecedent(fits):
        # Not in a 附則: the text it reads differently is often that of its time.
        words = wording.replaced(text, ref.span[1], ref.span[0]) if wording and own_scope[0] == "M" else None
        return _by_wording(
            _antecedent(text, before, ref.span[0], fits, exists, quoted, kind == "同号"),
            [e for e in reversed(before) if fits(e)] if words else (),
            lambda e: (e[1], e[2], *{"同条": (ref.paragraph, ref.item_path), "同項": (e[3], ref.item_path),
                                     "同号": (e[3], e[4])}[kind]), index, wording, words)

    prev_article = antecedent(lambda e: e[5]) if kind == "同条" else None

    # 同号 and 前号 name no paragraph themselves: a later 同項 looks past them, as past 第N号.
    flag = "" if kind[-1] == "号" else kind in ("同条", "前条", "次条")

    def resolve(scope, art, pnum, item):
        if scope and scope[0] == "X":
            # The antecedent names a law outside the corpus. Keep the chain
            # (「旧法第十条…同条第二項…同項第三号」) and report no target, instead
            # of falling back to the source's own article.
            explicit.append((ref.span[1], scope, art, pnum, item, flag))
            explicit.sort(key=lambda e: e[0])
            return _OutsideCorpus(scope[1])
        # Kept as an antecedent even when the graph lacks it (「旧法人税法第四条の五第三項…同項」),
        # so that a later 同項 does not reach further back (v3.9).
        hit = _resolve_target(index, scope, art, pnum, item)
        explicit.append((ref.span[1], scope, art, pnum, item, flag))
        explicit.sort(key=lambda e: e[0])
        return [hit] if hit else _OutsideCorpus("missing_target")

    if amending:
        return resolve(("X", "amending_law"), "", None, None)
    if kind in _POSITIONAL and base and base[1] and base[1][0] != "X":
        # 「第十七条第二項中「前項」とあるのは」: counted from 第十七条第二項 (v3.9).
        _, own_scope, src_art_path, src_pnum, src_item_path, _ = base
        ctx = contexts.get((own_scope[1], "main" if own_scope[0] == "M" else f"suppl:{own_scope[2] or ''}"))
        if src_pnum is None and kind[-1] != "条" and ctx:
            # 「第五条中「前項」」: an article of two paragraphs has only one 前項
            count = len(ctx.paragraph_ids_by_path.get(src_art_path, []))
            src_pnum = {"前項": 2, "次項": 1}.get(kind) if count == 2 else 1 if count == 1 else None
        if not ctx or (src_pnum is None and kind[-1] != "条"):
            return _OutsideCorpus("quoted_relative")
    elif kind in _POSITIONAL and any(s <= ref.span[0] < e for s, e in quoted):
        return _OutsideCorpus("quoted_relative") if kind in _GROUP_KINDS or kind == "前各号" \
            else resolve(("X", "quoted_relative"), "", ref.paragraph or (0 if kind[1] == "項" else None),
                         ref.item_path)
    if kind in _GROUP_KINDS:
        return _resolve_group(kind, ref.count, own_scope, src_art_path, src_pnum, src_item_path,
                              ctx, index) if ctx else []
    if kind == "同条":
        scope, art = ((prev_article[1], prev_article[2]) if prev_article
                      else (own_scope, src_art_path))
        return resolve(scope, art, ref.paragraph, ref.item_path)
    if kind == "同項":
        # 同項 means the last *paragraph* named: in 「A法第三条第二項第四号…A法第九条各号…
        # （同項第二号」 the antecedent is 第三条第二項, not the paragraph-less 第九条.
        prev_para = antecedent(lambda e: e[3] is not None and e[5] != "")
        if prev_para:
            return resolve(prev_para[1], prev_para[2], prev_para[3], ref.item_path)
        if src_pnum is None:
            return []
        return resolve(own_scope, src_art_path, src_pnum, ref.item_path)
    if kind == "同号":
        # The last *item* named: 「前条第一号の事業主は、前項の承認があつた後も、…同号」 is 第一号, although
        # 前項 stands between (v3.9).
        prev = antecedent(lambda e: e[4] is not None)
        return resolve(prev[1], prev[2], prev[3], prev[4]) if prev else []

    if ctx is None:
        return None if kind not in ("前条", "次条", "前項", "次項", "前各号") else []
    if kind in ("前条", "次条"):
        idx = ctx.art_path_to_idx.get(src_art_path)
        if idx is None:
            return []
        new_idx = idx + (-1 if kind == "前条" else 1)
        tgt_path = ctx.article_paths[new_idx] if 0 <= new_idx < len(ctx.article_paths) else None
        if own_scope[0] == "S" and not (tgt_path and _adjacent_articles(
                *((tgt_path, src_art_path) if kind == "前条" else (src_art_path, tgt_path)))):
            # not printed here, perhaps in another copy of the 附則 (v3.9)
            path = _neighbour(index, own_scope, src_art_path, new_idx - idx)
            return resolve(own_scope, path, ref.paragraph, ref.item_path) if path else []
        if tgt_path is None:
            return []
        # 抄 (excerpted) 附則 blocks skip articles: 附則第十四条's 前条 must be
        # 第十三条, not whatever excerpted article happens to precede it.
        if not _adjacent_articles(tgt_path, src_art_path) if kind == "前条"                 else not _adjacent_articles(src_art_path, tgt_path):
            return []
        return resolve(own_scope, tgt_path, ref.paragraph, ref.item_path)
    if kind in ("前項", "次項"):
        paras = ctx.paragraph_ids_by_path.get(src_art_path, [])
        idx = next((i for i, (pn, _) in enumerate(paras) if pn == src_pnum), None)
        if idx is None:
            return []
        step = -1 if kind == "前項" else 1
        new_idx = idx + step
        if own_scope[0] == "S" and src_pnum and not (0 <= new_idx < len(paras) and paras[new_idx][0] == src_pnum + step):
            # a 附則 printed in part: the paragraph of that number, perhaps in another copy (v3.9)
            return resolve(own_scope, src_art_path, src_pnum + step, ref.item_path) \
                if index.get(own_scope + (src_art_path, src_pnum + step)) else []
        if not 0 <= new_idx < len(paras):
            return []
        return resolve(own_scope, src_art_path, paras[new_idx][0], ref.item_path)
    if kind in ("前号", "次号"):
        items = [ip for ip, _ in ctx.item_ids_by_para.get((src_art_path, src_pnum), [])]
        idx = items.index(src_item_path) + (-1 if kind == "前号" else 1) if src_item_path in items else -1
        if own_scope[0] == "S" and src_item_path and src_item_path.isdigit() and not (0 <= idx < len(items) and (
                _adjacent_articles(*((items[idx], src_item_path) if kind == "前号" else (src_item_path, items[idx]))))):
            path = str(int(src_item_path) + (-1 if kind == "前号" else 1))      # as for 前項 (v3.9)
            return resolve(own_scope, src_art_path, src_pnum, path) \
                if index.get(own_scope + (src_art_path, src_pnum, path)) else []
        return resolve(own_scope, src_art_path, src_pnum, items[idx]) if 0 <= idx < len(items) else []
    if kind == "前各号":
        # In an Item: every earlier sibling Item (「前各号に掲げるもののほか」).
        items = ctx.item_ids_by_para.get((src_art_path, src_pnum), [])
        idx = next((i for i, (ip, _) in enumerate(items) if ip == src_item_path), None)
        if not idx:
            return []
        return [(iid, "exact") for _, iid in items[:idx]]
    return None


def _adjacent_articles(prev_path: str, next_path: str) -> bool:
    """True if article `next_path` can directly follow `prev_path`
    (10 → 11, 10 → 10-2, 10-2 → 10-3, 10-2 → 11). 第0条 (synthetic) never."""
    a = [int(x) for x in prev_path.split("-")]
    b = [int(x) for x in next_path.split("-")]
    if a[0] == 0 or b[0] == 0:
        return False
    if b[0] == a[0] + 1 and len(b) == 1:
        return True
    return b[0] == a[0] and len(b) > 1 and b > a


def _neighbour(index, scope, path: str, step: int) -> str | None:
    """The article before (step -1) or after (1) `path` in a 附則, by its number and in any copy (`_Copies`)."""
    n, _, eda = path.partition("-")
    if "-" in eda or n == "0":
        return None

    def last_branch(n):
        k = 1
        while index.get(scope + (f"{n}-{k + 1}",)):
            k += 1
        return n if k == 1 else f"{n}-{k}"
    if step > 0:
        near = (f"{n}-{int(eda or 1) + 1}", str(int(n) + 1))
    else:
        near = (n if eda == "2" else f"{n}-{int(eda) - 1}",) if eda else (last_branch(str(int(n) - 1)),)
    return next((p for p in near if index.get(scope + (p,))), None)


def _resolve_ext_name(er, namer: _Namer, name_index):
    """Resolve the law named by an external ref. Returns (ResolvedLaw | None,
    out-of-scope reason | None). Order: the definition of the name in force here → short tokens
    (法/同法/新法) → the law number → the longest defined or known name the text ends with
    there → the older name index.

    「旧○○法第N条」 with a known name keeps its link, marked pre-amendment; 「旧法第N条」 names
    no law by itself and is left out of scope."""
    name, start = er.law_name_raw, er.span[0]
    end = start + len(name)
    known = namer.names.ending_at(namer.text, end)

    def answer(target, conf, via, at):
        lid, reason, pre = split_target(target)
        if lid is None:
            number = getattr(reason, "number", None)
            if number in namer.act_law and not getattr(er, "suppl", False):
                return ResolvedLaw(namer.act_law[number], conf, via), None     # 「改正法第三条」 (v3.9)
            if number in namer.acts and reason not in _OUT_OF_SCOPE:
                reason = outside("amending_law", number)
            return None, reason if reason in _OUT_OF_SCOPE else None
        named = known and known[0] >= at and known[1] == lid and known[2] != "shared"
        if pre and not named:
            return None, "pre_amendment"
        return ResolvedLaw(lid, conf, via, pre or before_amendment(namer.text, at)), None

    if er.naked and known and known[0] < start and known[2] != "shared" and re.match(r"[ぁ-ゟ]", namer.text[start - 1]):
        return ResolvedLaw(known[1], 0.95, known[2], before_amendment(namer.text, known[0])), None    # 「あへん法」 (v3.9)
    defined = namer.defined(name, start)
    if defined:
        return answer(defined, 0.95, "defined_abbrev", start)
    if er.naked:
        return _resolve_naked(er, namer)
    if name == "内閣官房令" and namer.titles.get(namer.law_id, "").endswith(name):
        return ResolvedLaw(namer.law_id, 0.85, "own_title"), None
    if name in ("準用法", "準用令"):      # 「…において準用する法（以下「準用法」という。）第二十二条」 (v3.9)
        token = SimpleNamespace(law_name_raw=name[2:], span=(start + 2, er.span[1]), suppl=getattr(er, "suppl", False), naked=True)
        return _resolve_ext_name(token, namer, name_index)
    resolved = _resolve_naked_anaphora_family(name, namer.law_id, namer.family, namer.parents)
    if resolved:
        return resolved, None
    if er.promulgation:
        key = normalize_promulgation(er.promulgation)
        lid = name_index.promulgation_to_id.get(key) if key else None
        if lid:
            return ResolvedLaw(lid, 1.0, "promulgation", _names_pre_amendment(name, namer.titles.get(lid, ""))), None
        if key and (known is None or known[2] != "old_name" or namer.text[known[0]:end] in namer.names.derived
                    and not same_number(key, namer.names.number_of.get(known[1]))):
            # A numbered law that is not in the corpus: repealed or amending, whatever its name
            # (「所得税法（昭和二十二年法律第二十七号）」 is not today's 所得税法) (v3.9).
            number = law_number_key(er.promulgation)
            return None, outside("amending_law", number) \
                if is_amending_law_name(name) or number in namer.acts else None
    short = namer.defined_ending_at(end)
    if short and (known is None or short[0] <= known[0]):
        return answer(short[1], 0.95, "defined_abbrev", short[0])
    if known and (not is_amending_law_name(name) or is_amending_law_name(namer.text[known[0]:end])):
        s, lid, via = known
        if via == "shared" and before_amendment(namer.text, s):
            return None, "pre_amendment"        # 「旧通則法」: which law's older text is not said
        conf = {"canonical": 1.0, "old_name": 0.95}.get(via, 0.9)
        if s > 0 and namer.text[s - 1] in "旧新":
            conf, via = round(conf - 0.05, 2), "prefix_stripped"
        return ResolvedLaw(lid, conf, via, before_amendment(namer.text, s)), None
    tail = _TOKEN_AT_END.search(name)
    if tail and not is_amending_law_name(name):
        # 「前条の規定は、令附則第五条において令附則第四条…」, 「第一条中同法第百十四条の三」: the
        # extractor took the words before a bare token for part of the name (v3.9).
        at = start + tail.start(1)
        token = SimpleNamespace(law_name_raw=tail.group(1), span=(at, er.span[1]))
        defined = namer.defined(tail.group(1), at)
        if defined:
            return answer(defined, 0.9, "defined_abbrev", at)
        return _resolve_naked(token, namer)
    if _OKINAWAN_LAW.search(namer.text[max(0, end - 40):end]) or _OKINAWAN_NUMBER.match(namer.text, end):
        return None, None
    resolved = name_index.resolve(name, None)
    if resolved is None and namer.block == "main":
        under = {t for act in namer.enabling for n in range(4, len(name) + 1)
                 for t in namer.siblings.get((act, name[-n:]), ())
                 if n == len(name) or re.match(r"[ぁ-ゟ、]", name[-n - 1])}
        if len(under) == 1 and split_target(min(under))[0] and not split_target(min(under))[2]:
            return ResolvedLaw(min(under), 0.85, "family_def"), None
    if resolved is None and is_amending_law_name(name):
        return None, "amending_law"
    if resolved is None and namer.block != "main":
        other = _co_amended_law(name, namer)
        if other:
            return ResolvedLaw(other[0], 0.85, "co_amended", other[1]), None
        own = _older_name_of_this_law(name, namer.titles.get(namer.law_id, ""))
        if own is not None:
            pre = bool(re.search(r"(?:改正前の|旧)$", own))
            return ResolvedLaw(namer.law_id, 0.8, "amended_self", pre), None
    return resolved, None


_OKINAWAN_LAW = re.compile(r"沖縄の(?!復帰|振興)[^、。（）「」]{1,34}$")


def _older_name_of_this_law(name: str, title: str) -> str | None:
    """The words before the name, if `name` ends with an older title (「改正後の特定無線設備の技術基準適合証明に関
    する規則」 in 特定無線設備の技術基準適合証明等に関する規則) or an undefined short name (「新設備規則」 in
    無線設備規則) of the law whose 附則 this is, else None (v3.9)."""
    m = re.search(r"(?:改正[前後]の|[新旧])(?=[^新旧の]|[^新旧].)", name)
    lead = name[:m.end()] if m else ""
    rest = name[len(lead):]
    if len(rest) < 4 or not title or rest[-1] != title[-1]:
        return None
    if len(rest) >= 8 and SequenceMatcher(None, rest, title).ratio() >= 0.8:
        return lead
    if not m or _GENERIC.match(rest) or re.search("[ぁ-ゟ]", rest):
        return None
    chars = iter(title)
    return lead if rest[0] in title and all(c in chars for c in rest) else None


def _co_amended_law(name: str, namer) -> tuple[str, bool] | None:
    """(law id, pre-amendment) of an undefined short name of another law changed by the act whose 附則 this is:
    「新養護老人ホーム基準」 is 養護老人ホームの設備及び運営に関する基準, not 特別養護老人ホームの… of the same act (v3.9)."""
    m = re.search(r"(改正[前後]の|[新旧])(?=[^新旧の])", name)
    rest = name[m.end():] if m else ""
    core = re.sub(r"(?:基準|規則|省令|府令|法律|政令|法|令)$", "", rest)
    if len(core) < 4 or core == rest or re.search(r"[ぁ-ゟ]", core) and len(core) < 8:
        return None
    ranks: dict[int, set[str]] = {}
    for law in {b[0] for b in namer.acts.get(namer.own_act, ())} | {namer.law_id}:
        title = namer.titles.get(law, "")
        if title[-1:] == rest[-1] and core in title:
            ranks.setdefault(0 if title.startswith(core) else 1, set()).add(law)
    best = ranks[min(ranks)] if ranks else set()
    if len(best) != 1 or namer.law_id in best:
        return None
    return next(iter(best)), m.group(1) in ("旧", "改正前の")


def _law_right_before(text: str, start: int, namer) -> tuple[str | None, bool, str | None]:
    """(law id or _UNRESOLVED_LAW, pre-amendment, out-of-corpus reason) of the law named right before
    the bare article at `start` in words the extractor does not take for a law's name: 「拳銃規範第十八条」,
    「同法第七章中第三十一条の次に」 (v3.9)."""
    if start == 0 or text[start - 1] in "\n\t　 ":
        return None, False, None
    head = text[max(0, start - 60):start]
    m = _TOKEN_DIVISION.search(head)
    if m:
        lid, reason, pre = split_target(namer.last_named(m.group(1), start - len(head) + m.start(1)))
        return (lid, pre, None) if lid else (None, False, reason) if reason in _OUT_OF_SCOPE else (None, False, None)
    if not re.search(r"[一-鿿々ァ-ヶー]$", head) or re.search(r"この(?:法律|政令|省令|府令|庁令|命令|規則|規程)$", head):
        return None, False, None        # also 「同法第二十条の二又はこの規則第六条の二第一項」
    known, short = namer.names.ending_at(text, start), namer.defined_ending_at(start)
    if short and (known is None or short[0] <= known[0]):
        lid, reason, pre = split_target(short[1])
        return (lid, pre or before_amendment(text, short[0]), None) if lid else \
            (None, False, reason) if reason in _OUT_OF_SCOPE else (_UNRESOLVED_LAW, False, None)
    if known:
        return known[1], before_amendment(text, known[0]), None
    return (_UNRESOLVED_LAW, False, None) if _OTHER_RULES.search(head) else (None, False, None)


_TOKEN_DIVISION = re.compile(rf"(同法|同令|同規則|同省令|同府令)(?:第{_NUM}(?:編|章|節|款|目)(?:の{_NUM})*)*中$")
_OTHER_RULES = re.compile(
    r"(?<!この)(?<!本)(?:規範|典範|憲章|規約|約款|定款|条例|告示|協約|条約|議定書|協定|細則|通達|手続|標準方式|附属書[一二三四五六七八九十]*)$")


_TOKEN_AT_END = re.compile(
    r"(?:(?<!に関する)(?<!に基づく)(?<!を定める)[ぁ-ゟ、中・]|^|日[前後]|その他|[項のる]表|[のるた]際|(?:計算|性質)上)(同法|同令|同規則|同省令|同府令|[新旧]?(?:法|令|規則)|施行令|施行規則)$")


def _deleted_provisions(records: list[dict]) -> set[str]:
    """Ids of main-provision paragraphs/items whose whole text is 「削除」, and of the
    articles all of whose paragraphs are (v3.5). A carried citation landing on one
    of these is suspect when the citing law has a live provision of that number."""
    deleted: set[str] = set()
    paras: dict[str, list[bool]] = {}
    for r in records:
        if r.get("section") != "main" or r["type"] not in ("Paragraph", "Item"):
            continue
        gone = (r.get("text") or "").strip() == "削除"
        if gone:
            deleted.add(r["id"])
        if r["type"] == "Paragraph" and r.get("article_path"):
            paras.setdefault(f'{r["law_id"]}_a{r["article_path"]}', []).append(gone)
    deleted.update(a for a, st in paras.items() if all(st))
    return deleted


_UNRESOLVED_LAW = "unresolved_law"
_OUT_OF_SCOPE = {"pre_amendment", "amending_law"}
_SELF = "self"


_PRE_AMENDMENT_PREFIX = re.compile(r"(?:改正前の?|廃止前の?|旧)$")
# A law naming itself: 「この省令」「この政令」「本令」 (the extractor's name may carry
# words before it, e.g. 「…規定並びにこの政令」).
_SELF_NAME = re.compile(r"(?:この|本)(?:法律|政令|省令|府令|規則|命令|勅令|令)$")


def _names_pre_amendment(raw_name: str, title: str) -> bool:
    """True if the cited name puts 旧 / 改正前の directly before the resolved law's
    title (「改正前の消防法」, 「旧不動産登記法」); a title that itself starts with
    旧 (旧令による共済組合等…) does not count."""
    if not title:
        return False
    k = raw_name.rfind(title)
    return k > 0 and bool(_PRE_AMENDMENT_PREFIX.search(raw_name[:k].rstrip()))


_RULE_NUMBER_IN_TEXT = re.compile(r"規則([〇一二三四五六七八九十]+(?:[―‐－−ー][〇一二三四五六七八九十]+)+)")
_RULE_NUMBER = re.compile(r"(?:人事院)?規則([〇一二三四五六七八九十]+(?:[―‐－−ー][〇一二三四五六七八九十]+)+)$")


def _rules_by_number(titles: dict[str, str]) -> dict[str, str]:
    """{「一二―〇」: law id} of the rules of the National Personnel Authority, whose title is their
    number plus a parenthetical (人事院規則一二―〇（職員の懲戒）)."""
    out = {}
    for title, lid in titles.items():
        m = re.match(r"人事院規則(\S+?)（", title)
        if m:
            out[re.sub(r"[‐－−ー]", "―", m.group(1))] = lid
    return out


def _numbered_rule_law(text: str, start: int, rules: dict[str, str]) -> tuple[str | None, bool]:
    """(law id, pre-amendment) of 「(人事院)規則<number>」, with or without a parenthetical, right before
    the article at `start` (v3.5; without one since v3.9). The id is "amending_law" for a rule
    that amends another (九―八―一八)."""
    head = text[:start].rstrip()
    if head.endswith("）"):
        i = head.rfind("（")
        if i < 0:
            return None, False
        head = head[:i]
    m = _RULE_NUMBER.search(head)
    if not m:
        return None, False
    num = re.sub(r"[‐－−ー]", "―", m.group(1))
    lid = rules.get(num) or ("amending_law" if num.count("―") > 1 else None)
    return lid, before_amendment(text, re.search(r"(?:人事院)?規則$", head[:m.start(1)]).start())


# how a law name resolved when it was written short: 同法/同令, a name defined in this law
# (以下「法」という。), bare 法/令 for the parent act or sibling order
_ABBREV_VIAS = frozenset({"same_as_last", "defined_abbrev", "anaphora_family", "enabling_act",
                          "amended_self", "quoted_law", "co_amended"})


def _paren_limits_part(text: str, open_at: int) -> bool:
    """True if the parenthetical opening at `open_at` begins with a clause that narrows
    the provision before it: 「（第六条に係る部分に限る。）」, 「（第五十八条第四項に係る部分を
    除く。）」. Nested parentheses are skipped, so 「（第三十八条第一項（…）及び第二項に係る
    部分に限る。）」 counts too."""
    depth, clause = 0, []
    for ch in text[open_at:]:
        if ch == "（":
            depth += 1
            continue
        if ch == "）":
            depth -= 1
            if depth == 0:
                break
            continue
        if depth == 1:
            if ch == "。":
                break
            clause.append(ch)
    return "".join(clause).endswith(("限る", "除く", "限ル", "除ク"))


_ERA_LAW_NUMBER = re.compile(
    r"(?:明治|大正|昭和|平成|令和)(?:元|[〇一二三四五六七八九十百千]+|[0-9０-９]+)年"
    r"[一-鿿ァ-ー・、／]{0,110}?(?:法律|政令|勅令|省令|府令|庁令|閣令|官房令|規則|規程|告示)第(?:[〇一二三四五六七八九十百千]+|[0-9０-９]+)号$")


def _law_number_law(text: str, start: int, defined,
                    promulgation_to_id: dict[str, str]) -> str | None:
    """Law id of a law number used as the name right before the article at `start`
    (「昭和四十二年法律第百四号第一条の十五」, 「法律第百五十五号附則第十条」): a short name this
    law defines (以下「法律第百五十五号」という。), else the 法令番号 itself (v3.5)."""
    head = text[:start].rstrip()
    m = _LAW_NUMBER_AS_NAME.search(head)
    if not m:
        return None
    lo = max(head.rfind(c, 0, m.start()) for c in "、。（）「」 　\n") + 1
    for i in range(lo, m.start() + 1):
        target = defined(head[i:], start)
        if target:
            return split_target(target)[0]
    era = _ERA_LAW_NUMBER.search(head[lo:])
    if era:
        norm = normalize_promulgation(era.group(0))
        if norm:
            return promulgation_to_id.get(norm)
    return None


# what may stand between another law's citation and the 「（」 of a narrowing parenthetical:
# connectors, bare 第N項/第N号 of the same provision, closed parentheticals
# (「第二百九十四条第一号（…に限る。）、第三号若しくは第十二号（」)
_PAREN_GAP = re.compile(
    r"(?:、|及び|並びに|又は|若しくは"
    r"|第[〇一二三四五六七八九十百千]+(?:項|号)(?:の[〇一二三四五六七八九十百千]+)*"
    r"|（[^（）]*(?:（[^（）]*）[^（）]*)*）)*")


def _paren_carry(text: str, start: int, anchors: list[tuple[int, str, bool]],
                 src_law_id: str) -> str | None:
    """The other law whose citation comes right before the 「（」 that the bare 第N条 at
    `start` opens, when that parenthetical narrows the cited provision
    (「労働基準法第百十八条第一項（第六条及び第五十六条に係る部分に限る。）」, also after
    「…第八十一条第一号、第二号（」). Not for 「会社更生法第四十二条第二項（第三十一条において
    準用する場合を含む。）」: there the bare article is the citing law's own, and the other
    law's would be written 「同法第…条」 (v3.5)."""
    if start == 0 or text[start - 1] != "（" or not _paren_limits_part(text, start - 1):
        return None
    open_at = start - 1
    for end, outcome, suppl in sorted((a for a in anchors if a[0] <= open_at),
                                      key=lambda a: a[0], reverse=True):
        gap = text[end:open_at]
        if gap.count("）") > gap.count("（"):
            continue                      # a citation inside a closed parenthetical
        if len(gap) > 200 or not _PAREN_GAP.fullmatch(gap):
            return None
        if suppl or outcome in (_SELF, _UNRESOLVED_LAW, src_law_id) or outcome in _OUT_OF_SCOPE:
            return None
        return outcome
    return None


def _enum_carry(text: str, start: int,
                anchors: list[tuple[int, str, bool]]) -> tuple[str | None, bool]:
    """(outcome, is_suppl) of the citation that a bare 第N条 at `start`
    continues, if only enumeration connectors / parentheticals separate them;
    (None, False) otherwise. outcome is a law_id, _SELF, or a skip reason.

    The nearest anchor can sit inside a parenthetical of the enumeration
    (「法第百二十八条第一項（法第百二十九条第二項において準用する場合を含む。）、
    第百四十三条第一項」): its gap to `start` fails, so earlier anchors are tried
    too. A farther anchor passes only if everything after it is connectors and
    balanced parentheses, i.e. the nearer anchors are all inside those
    parentheses (v3.4)."""
    outcome, suppl, _, _ = _enum_carry_ex(text, start, anchors)
    return outcome, suppl


_DIVISION = rf"(?:(?:第{_NUM}|同)(?:編|章|節|款|目)(?:の{_NUM})*)+"
_DIVISION_CHAIN = re.compile(
    rf"^[イロハニホヘト]?(?:{_DIVISION}|各号列記以外の部分|各号|本文|ただし書|前段|後段|から|まで|及び|並びに|又は|若しくは|、)*$")
_DIVISION_LAST = re.compile(rf"{_DIVISION}$")


def _division_carry(text: str, start: int, anchors, divisions) -> str | None:
    """The other law whose divisions and articles are being listed up to the bare article at `start`
    (「A法第七編第二章第四節（特別清算に関する訴え）、同編第三章第一節（第八百六十八条…」), or None (v3.9)."""
    prior = sorted([(e, law) for e, law, suppl in anchors if e <= start and not suppl]
                   + [(e, law) for e, law in divisions if e <= start], key=lambda a: a[0], reverse=True)
    listed = {e for e, _ in divisions}
    tried = 0
    for end, law in prior:
        if start - end > 4000:
            break
        rest, depth, at = [], 0, end
        for ch in text[end:start]:
            if ch == "（":
                depth += 1
                rest.append(ch)
            elif ch == "）":
                depth -= 1
                if depth < 0:
                    break
                while rest.pop() != "（":
                    pass
            else:
                rest.append(ch)
        if depth < 0:
            continue                # inside a parenthetical closed since
        gap = "".join(rest)
        if gap.count("（") > 1 or "（" in gap[:-1]:
            return None
        head = gap[:-1] if gap.endswith("（") else gap
        if gap.endswith("（") and not (_DIVISION_LAST.search(head) or not head and end in listed):
            return None
        if _DIVISION_CHAIN.match(head) and (end in listed or re.search(_DIVISION, head)):
            return law if law not in (_SELF, _UNRESOLVED_LAW) and law not in _OUT_OF_SCOPE else None
        tried += 1
        if tried > 3:
            break
    return None


_LISTED_BELOW = re.compile(
    r"(?P<a>[一-鿿々ぁ-ゟァ-ヶー]{0,60}?(?:法律?|令|規則|規程|基準))(?:（[^（）]*）)?(?:の規定)?(?:中|のうち)、?次(?:に|の各号に)掲げる(?:規定|条項)"
    r"|次(?:に|の各号に)掲げる(?!事項|場合|書類|者|もの|金額)(?P<b>[一-鿿々ぁ-ゟァ-ヶー]{1,60}?(?:法律?|令|規則|規程|基準))(?:（[^（）]*）)?の(?:各)?規定")
_DEFINED_EXCEPT = re.compile(r"[^（）「」。]{0,80}を除き、?(?:以下)?[^（）。]{0,20}「")
_ITEM_HEAD = re.compile(r"\s*(?:[^\n]{0,8}\n)?\s*")


def _cites_live(explicit: list[tuple], pos: int, scope: tuple, article_index) -> bool:
    """True if the citation before `pos` is of `scope` and that law has the provision."""
    before = max((x for x in explicit if x[0] <= pos), key=lambda x: x[0], default=None)
    return bool(before and before[1] == scope and _resolve_target(article_index, *before[1:5]))


def _last_is_own(text: str, pos: int, section: str, title: str, far) -> bool:
    """True if the article at `pos` may go from the act's (or order's) to this rule's own: 「法第五十条の五並びに第
    百六十六条の二」. Only after a bare 法/令, in the main provisions of a rule that is not a transitional one, whose
    lists name articles deleted since; after 及び only when that law has no article of the number (`far`)."""
    m = _LAST_OF_LIST.search(text[:pos])
    if not m or section != "main" or _TRANSITIONAL.search(title) or far and m.group(0) == "及び":
        return False
    last = None
    for last in _LAW_OF_LIST.finditer(text, _sentence_start(text, pos), pos):
        pass
    return bool(last) and last.group(1) in ("法", "令")


_LAW_OF_LIST = re.compile(r"((?:[一-鿿々]+)?(?:法律?|令|規則|規程|基準))(?:（[^（）]*(?:（[^（）]*）[^（）]*)*）)?(?:附則)?第")
_TRANSITIONAL = re.compile(r"経過措置|の施行に伴う|暫定|整備")


def _applied_before(text: str, pos: int, carry: str, anchors: list[tuple]) -> bool:
    """True if the law of the list at `pos` was named in 「…において準用する○○法第…条」 (the provisions listed
    are this law's, with that law's article inside one of them) and none after it."""
    s = _sentence_start(text, pos)
    m = max(_APPLIED_LAW.finditer(text, s, pos), key=lambda x: x.end(), default=None)
    return bool(m) and all(o == carry for e, o, _ in anchors if m.start() < e <= pos)


_APPLIED_LAW = re.compile(r"において[^、。「」（）]{0,12}準用する[^、。「」（）]{1,60}?第")
_APPLIED_HERE = re.compile(r"(?:の規定)?(?:（[^（）]*）)?において(?:[^、。「」（）]{0,12})?準用する")
_LAST_OF_LIST = re.compile(r"(?:及び|並びに|又は|若しくは)$")
_LAW_NUMBER_NOTE = re.compile(r"(?:明治|大正|昭和|平成|令和)[^（）。]{4,60}号")


def _named_paren(text: str, start: int, opened: dict[int, str]) -> int | None:
    """The p in `opened` if the article at `start` is the first one in the parenthesis at p, or comes after
    divisions only (「法（第五章、第五十五条の五…に限る。）」, 「港湾労働法（第四章（第二十三条を除く。）の
    規定に限る。）」) (v3.9)."""
    pos = start
    for _ in range(2):
        depth, words, i = 0, [], pos - 1
        while i >= 0 and start - i < 1000:
            ch = text[i]
            if ch == "）":
                depth += 1
            elif ch == "（":
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0:
                if ch == "。" and text.rfind("（", 0, i) in opened \
                        and _LAW_NUMBER_NOTE.fullmatch(text, text.rfind("（", 0, i) + 1, i):
                    i = text.rfind("（", 0, i)      # 「関税法（昭和二十九年法律第六十一号。第百九条…」
                    break
                if ch in "。「」\n":
                    return None
                words.append(ch)
            i -= 1
        else:
            return None
        if not _DIVISION_CHAIN.match("".join(reversed(words))):
            return None
        if i in opened:
            return i
        pos = i
        if not re.search(rf"{_DIVISION}$", text[max(0, i - 30):i]):
            return None
    return None


def _enum_carry_ex(text: str, start: int, anchors: list[tuple[int, str, bool]]
                   ) -> tuple[str | None, bool, bool, int | None]:
    """_enum_carry plus whether nearer anchors were skipped (they sat inside a
    parenthetical of the enumeration), and the end of the anchor carried from."""
    prior = sorted((a for a in anchors if a[0] <= start), key=lambda a: a[0], reverse=True)
    tried = 0
    for i, anchor in enumerate(prior):
        gap = text[anchor[0]:start]
        if len(gap) > _CARRY_MAX_GAP:
            break
        if gap.count("）") > gap.count("（"):
            # Inside a parenthetical that closes before `start`: its gap can
            # never match, and it does not use up the look-back (「第六十八条（…
            # 八つの引用…）、第六十九条」).
            continue
        tried += 1
        if tried > _CARRY_MAX_ANCHORS:
            break
        # A leading subitem letter only after 第N号 (「第二号ハ又は」, not 「第三条ハ、」).
        if ENUM_GAP_PAT.match(gap) and (not gap or gap[0] not in _IROHA
                                        or text[anchor[0] - 1] == "号"):
            return anchor[1], anchor[2], i > 0, anchor[0]
    return None, False, False, None


# Bounds for the look-back in _enum_carry (a gap is connectors plus parentheticals):
# anchors outside closed parentheticals, and characters.
_CARRY_MAX_ANCHORS = 8
_CARRY_MAX_GAP = 600


def _sentence_start(text: str, pos: int) -> int:
    """Start of the sentence holding `pos`: after the last 。 outside
    parentheses and quotes (「…を含む。）」 does not end a sentence)."""
    depth = 0
    for i in range(pos - 1, -1, -1):
        c = text[i]
        if c in "）」":
            depth += 1
        elif c in "（「":
            depth -= 1
        elif c == "。" and depth <= 0:
            return i + 1
    return 0


_PROMULGATION_IN_PAREN = re.compile(rf"年.*第{_NUM}号")
# 「漁船特殊規則（昭和九年逓信・農林省令）」: a promulgation note without a number (v3.5).
_UNNUMBERED_PROMULGATION = re.compile(r"年.*(?:法律|政令|勅令|省令|府令|規則|告示)$")
# 「人事院規則一一―八（職員の定年）」: a numbered rule whose title follows in parentheses (v3.5).
_NUMBERED_RULE_NAME = re.compile(r"規則[〇一二三四五六七八九十]+(?:[―‐－−ー][〇一二三四五六七八九十]+)+$")
# 「昭和五十四年法律第七十三号第三条」: a law number standing in for the name (v3.5).
_LAW_NUMBER_AS_NAME = re.compile(rf"(?:法律|政令|勅令|省令|府令|規則|告示)第{_NUM}号$")
# 「第五条の規定による改正後の同法」: the amending law's own article.
_OWN_AMENDING_ARTICLE = re.compile(r"(?:の規定)?による改正")
_AMENDING_TITLE = re.compile(r"改正する|(?:整備|整理)(?:等)?に関する|廃止する")


_TREATY_TAIL = re.compile(r"(?:条約|協定|議定書)$")
_PAREN_NOTE = re.compile(r"場合を含む|準用|適用|除く|限る")


def _read_on_law(text: str, span, quoted, anchors, index, wording, own, path) -> str | None:
    """The other law whose reading an article without a law name goes on with: 「同令第二十九条中「…」と
    あるのは「…」と、第三十条中「…」とあるのは」 (v3.9). The words replaced decide between that law and this
    one; without them, that law if it has the provision."""
    prev = next((a for a in reversed(anchors) if a[0] <= span[0]
                 and not any(x < a[0] <= y for x, y in quoted)), None)
    if not prev or prev[1] in (_SELF, _UNRESOLVED_LAW) or prev[1] in _OUT_OF_SCOPE \
            or any(x < span[0] < y for x, y in quoted) or not _READ_FOLLOWS.match(text, span[1]):
        return None
    gap, pos = "", prev[0]
    for a, b in quoted:
        if prev[0] <= a and b <= span[0]:
            gap += text[pos:a]
            pos = b
    if not _READ_ON_ARTICLE.search(gap + text[pos:span[0]]):
        return None
    far = _resolve_target(index, ("M", prev[1]), *path)
    if not far:
        return None
    near = _resolve_target(index, own, *path)
    words = wording.replaced(text, span[1])
    if words:
        far_has, near_has = wording.found(far[0], words), wording.found(near and near[0], words)
        if far_has != near_has:
            return prev[1] if far_has else None
    return prev[1] if far[1] == "exact" or not near else None


# the text (quotations removed) from that law's article to this one, both being read differently
_APPLIED_IN = re.compile(r"(?:の規定)?(?:において|により)(?:読み替えて)?(?:準用|適用)(?:する|される)(?:同法|同令)?")
_READ_FOLLOWS = re.compile(
    rf"(?:{_PAREN2}|第{NUMERAL_RE}[条項号](?:の{NUMERAL_RE})*|各号|の規定|各号列記以外の部分|本文|ただし書|前段|後段"
    r"|見出し|、|及び|並びに|から|まで|の)*中「")
_READ_ON_ARTICLE = re.compile(r"中(?:とあ(?:るのは|るのも|り))[^。]*と[、，]?(?:及び|並びに)?$")


def _law_before_paren(text: str, start: int, namer) -> tuple[str | None, str | None]:
    """(law id, None) or (None, out-of-corpus reason) of the law whose name stands before the
    parenthetical that ends right before `start`: 「…の規定による改正後の一般職給与法（次項において
    「読替え後の一般職給与法」という。）第十一条の三第二項」 (v3.9). (None, None) if there is none."""
    head = text[:start].rstrip()
    if not head.endswith("）") or not _after_unparsed_law_name(text, start, namer.titles.get(namer.law_id, "")):
        return None, None
    target = name_target(text, len(head), namer.names, namer.law_id, lambda s: namer.defined(s, start))
    lid, reason, pre = split_target(target)
    if lid and not pre and lid != namer.law_id:
        return lid, None
    return None, "pre_amendment" if pre else reason if reason in _OUT_OF_SCOPE else None


def _after_unparsed_law_name(text: str, start: int, own_title: str = "") -> bool:
    """True if the article at `start` belongs to a law whose name the extractor
    did not resolve: right after a parenthetical holding a promulgation number
    or a definition (「…施行規則（平成十五年…省令第一号）第二十九条」, 「…法律（以下
    「整理法」という。）第二条」), or after 条約/協定/議定書 (v3.4). Not when the
    name before the parenthetical is this law's own (「改正後の○○規則（以下「新規則」
    という。）第九十八条」)."""
    head = text[:start].rstrip()
    if _TREATY_TAIL.search(head) or _LAW_NUMBER_AS_NAME.search(head):
        return True
    if not head.endswith("）"):
        return False
    depth = 0
    for i in range(len(head) - 1, -1, -1):
        if head[i] == "）":
            depth += 1
        elif head[i] == "（":
            depth -= 1
            if depth == 0:
                inner = head[i + 1:-1]
                if _PAREN_NOTE.search(re.sub(r"「[^「」]*」", "", inner)):     # 「（…において準用する場合を含む。）」
                    return False
                name = head[:i].rstrip()
                if _SELF_NAME.search(name) or (own_title and name.endswith(own_title)):
                    return False                  # 「この法律（以下「新法」という。）第六条」
                return bool(_PROMULGATION_IN_PAREN.search(inner)
                            or _UNNUMBERED_PROMULGATION.search(inner)
                            or _NUMBERED_RULE_NAME.search(name)
                            # 「…施行令（以下令といふ。）」: pre-1946 spelling (v3.5)
                            or inner.endswith(("という。", "という", "といふ。", "といふ", "ト謂フ", "ト称ス")))
    return False


def _quote_depths(text: str, s: int, stop: int) -> list[int]:
    """Depth of 「」 nesting at each position of text[s:stop+1], counted from s."""
    depths, d = [], 0
    for i in range(s, stop + 1):
        depths.append(d)
        if i < len(text):
            if text[i] == "「":
                d += 1
            elif text[i] == "」":
                d = max(0, d - 1)
    return depths


def _fallback_law(text: str, start: int,
                  anchors: list[tuple[int, str, bool]], end: int | None = None) -> str | None:
    """Law of the nearest resolved external citation earlier in the same
    sentence, for a bare 第N条 whose article this law does not have (v3.4).

    Inside a 読み替え quotation the bare article belongs to the law whose text
    is being read differently, so citations inside the quotations are passed
    over when one outside them exists (「法人税法第七十二条第一項第二号中「…」と
    あるのは「…租税特別措置法第六十八条の二…並びに第六十九条第一項…」」 →
    法人税法第六十九条)."""
    if _after_unparsed_law_name(text, start):
        return None
    if end is not None and _OWN_AMENDING_ARTICLE.match(text, end):
        return None
    s = _sentence_start(text, start)
    depth = _quote_depths(text, s, start)
    cands = [(e, outcome) for e, outcome, _ in anchors
             if s <= e <= start and outcome not in _OUT_OF_SCOPE
             and outcome not in (_SELF, _UNRESOLVED_LAW)]
    if depth[-1] > 0:
        outside = [c for c in cands if depth[c[0] - s] < depth[-1]]
        cands = outside or cands
    return max(cands)[1] if cands else None


def _suppl_scope(original_suppl: dict[str, str], law_id: str) -> tuple | None:
    tag = original_suppl.get(law_id)
    return ("S", law_id, tag) if tag else None


def _match_depth(index: dict[tuple, str], scope: tuple, art_path: str,
                 pnum: int | None, item_path: str | None) -> int:
    """How deep a citation matches in `scope`: 3 item, 2 paragraph, 1 article, 0 none.
    pnum None with an item: the item, when a single paragraph has it (v3.6)."""
    if item_path is not None and index.get(scope + (art_path, pnum, item_path)):
        return 3
    if pnum is not None and index.get(scope + (art_path, pnum)):
        return 2
    return 1 if index.get(scope + (art_path,)) else 0


def _resolve_target(
    index: dict[tuple, str],
    scope: tuple | None,
    art_path: str,
    pnum: int | None,
    item_path: str | None,
) -> tuple[str, str] | None:
    """Specificity-aware lookup. See docs §4.1.

    Returns (target_id, fallback_level) or None.
    Fallback levels: 'exact' | 'paragraph_to_article' | 'item_to_article' |
    'item_to_paragraph' | 'law_only'. A target coarser than the citation is never
    called 'exact' (v3.6; before, a missing item was).

    Note: 'law_only' fallback is intentionally NOT used here in Phase 2 —
    Phase 3 wires that in along with promulgation matching. For now,
    Article-level fallback is the lowest specificity.
    """
    if scope is None:
        return None
    # Item exact (pnum None: 第N条第K号, an item only one paragraph of the article has)
    if item_path is not None:
        tgt = index.get(scope + (art_path, pnum, item_path))
        if tgt:
            return tgt, "exact"
    # Paragraph exact
    if pnum is not None:
        tgt = index.get(scope + (art_path, pnum))
        if tgt:
            return tgt, "exact" if item_path is None else "item_to_paragraph"
    # Article-level (either pnum was None, or specific paragraph not found)
    tgt = index.get(scope + (art_path,))
    if tgt:
        # Distinguish "paragraph requested but only article known" from
        # "article-only request"
        fb = ("paragraph_to_article" if pnum is not None
              else "item_to_article" if item_path is not None else "exact")
        return tgt, fb
    return None


if __name__ == "__main__":
    main()
