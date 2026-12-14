# How JLaw-CiteGraph is built (v2)

The pipeline, the resolution rules and the quality picture. For using the data see the
[README](../README.md); for the schema see the [DATA_CARD](../DATA_CARD.md). Every rule, with
examples, is in the Korean spec [docs/ko/GRAPH_SCHEMA.md](ko/GRAPH_SCHEMA.md) §4.

## Pipeline

```
e-Gov all_xml.zip ─ jlawcite fetch ─▶ {law_id}_{施行日}_{改正ID}/*.xml + all_law_list.csv
   ─ jlawcite build --as-of D ─▶ pick the version in force on D per law (later ones → pending)
      Pass 1   XML → nodes + CONTAINS tree
      Pass 1.5 name resources: titles, 法令番号, 旧法令名, official short names (LawTitle@Abbrev),
               curated + mined aliases, per-law definitions (以下「X」という。), 法–施行令–施行規則 family
      Pass 2   per text node: extract citations → resolve → CITES / DELEGATES_TO / REFERS_TO_ATTACHMENT / AMENDS
   ─ jlawcite validate (11 checks) ─ jlawcite export / index / eval
```

Deterministic: no LLM, no randomness. Same snapshot + same as-of date + same code → same graph.

## Parsing
- Nodes: Law, Hierarchy (編章節款目), Article, Paragraph, Item, 附則 article/paragraph, Attachment.
- **Article-less provisions** (paragraphs placed directly under 本則 or 附則) go under a synthetic
  article `0`. Without it, 865 laws had no body text and most 附則 blocks were lost.
- **Branch numbers** (第一章の二, 第十二号の二) keep their full path (`1-2`, `12-2`); truncating them
  made siblings collide and dropped whole chapters.
- **Full text** includes inline markup (Ruby, Sup, Sub, ArithFormula, QuoteStruct); ruby readings
  are removed.
- Each 附則 block is its own scope (`sp{i}`); the first block without `AmendLawNum` is the enactment
  附則. Attachments get kind-aware ids.

## Extraction
- Named law + locator: `法令名（法令番号。以下「X」という。）附則第N条の二第M項第K号の三`.
- Short tokens outside the name pattern: bare `法`/`令` (the parent act or order, from inside a
  施行令/施行規則), `同法`/`同令`, `新法`/`旧法`. Only a non-kanji character may precede them, so 「税法第」
  is not split.
- Same-law `第N条` and `附則第N条` / `附則第N項`, attachment refs (`別表第二`, `様式第三号`,
  bare `別表`), delegation (`政令で定める`), and relative references (`前条`, `同項`, `前号`,
  `前各号`, with trailing locators such as `同条第二項`).
- An over-captured clause in front of a law name is trimmed from the reference span, so any
  `前項` or `第N条` inside it is still extracted.

## Resolution
1. **Per-law definitions first.** `水先法（…。以下「法」という。）` makes `法` mean 水先法 in that law.
   Definitions of pre-amendment text (`改正前の…`, `旧…`) or of amending acts are marked out of scope.
2. **Short tokens.** `同法` → latest cited *Act* (outside a `「…」` quotation, not one named only inside
   it, v2.6.0); `同令` → latest cited order/ordinance. `新法` → the law
   itself when the kinds match. `旧法` → out of scope. Bare `法`/`令` → the parent act or sibling order.
3. **Name index.** 法令番号 → exact title → 旧法令名 → alias / official short name → strip
   `新`/`旧`/`改正前の` → trim over-grab → trailing match. Trimming and trailing match cut only at a
   clause, particle or version boundary, never inside a compound name (so 失業保険法 does not become
   保険法).
4. **Enumeration carryover.** `会社法第八百三十三条第二項、第八百三十四条` and
   `第百八十五条から第百八十七条まで` keep the first law and its 附則 scope when only connectors,
   parentheses or `第N項` stand between the parts. Pre-1946 connectors (`乃至`, `及`, `及ビ`, `及ヒ`,
   `並ニ`, `並ヒニ`, `又ハ`, `若ハ`) and a subitem letter after `第N号` (`第二号ハ又は第二十八条`) count too. When the nearest
   citation sits inside a parenthetical of the enumeration
   (`法第百二十八条第一項（法第百二十九条第二項において準用する場合を含む。）、第百四十三条第一項`), the
   carry looks further back, past citations inside closed parentheticals, up to 8 citations and 600
   characters; it then yields to the citing law when only the citing law has the cited paragraph
   or item. A carried `第N条` followed by `の規定による改正` is the amending law's own article, not the
   enumeration's law (v2.6.0). A `第N条` carried from a short name (`同法`, a name defined in the
   citing law, bare `法`/`令`) whose target is 「削除」 goes to the citing law when the citing law has
   that provision and it is not deleted (`…第七十一条第一項第一号又は第七十五条第二項第四号` after
   `同法第百三十二条第一項`, 商標法). This does not apply after a full law name: old laws list another
   law's articles that were deleted later (`民法施行法第二条、第三条、…`). It also does not apply
   in an amending law's 附則 (v2.7.0).
5. **Relative references.** `同条` → the last *article* cited in the text (or the source article if
   none); `同項` → the last citation that names a *paragraph* (or the source paragraph if none);
   `同号` likewise. If that citation names a law outside the corpus (`旧法第N条`, an amending act, a
   name that did not resolve), the `同条`/`同項`/`同号` after it has no target either. A citation
   inside a `「…」` quotation (読み替え: `第五条中「第三条第一項」とあるのは…と、同条第二項中`) is not an
   antecedent of a token outside the quotation. `前条`/`次条` must be numerically adjacent (excerpted
   附則 skip articles). `前号`/`前各号` use the item list. `旧法`/`新法`/`同法`/`同条` inside a longer
   word (`旧法令`, `新法人`, `共同法人`, `同条約`) are not references.
6. **Scopes.** Lookups never mix 本則 and 附則. Citations inside amending-law 附則 blocks are
   flagged `INTERNAL_PAT/amend_suppl` (confidence 0.4) and excluded from the KPIs.
7. **Bare articles that are not the citing law's** (v2.6.0).
   - `この省令第三条`, `この政令`, `この法律`, `本令` → the citing law's own article; inside an amending
     law's 附則, the amending law's (`amending_law`); `改正前のこの法律` → `pre_amendment`.
   - A bare `第N条` right after a parenthetical holding a 法令番号 or a definition
     (`…告示（平成十五年厚生労働省告示第百九十六号）第六十三条`, `…法律（以下「整理法」という。）第二条`), or
     after `条約`/`協定`/`議定書`, belongs to a law whose name did not resolve: counted as an unresolved
     law, not linked to the citing law. Not when the name before the parenthetical is the citing
     law's own or `この法律`, and not after `準用`/`適用`/`除く`/`限る`/`場合を含む` parentheticals.
   - Node text joins table columns with a newline. `改正前厚生年金保険法⏎第一条` is still a citation of
     that law; when the text before the newline is not a law (`…従うべき基準⏎第六条の四`), the article is
     the citing law's own.
   - `第四十九条ノ三` is article 49-3 (pre-1946 branch number); `第三条の一部` is not a branch.
   - The same holds after a pre-1946 definition (`…施行令（以下令といふ。）第三条`), a promulgation
     parenthetical without a number (`漁船特殊規則（昭和九年逓信・農林省令）第六条`), and a 人事院規則
     number with a title that is not in the corpus (v2.7.0).
   - A law number used as the name (`昭和四十二年法律第百四号第一条の十五`, `法律第百五十五号附則第十条`) is
     resolved two ways. The first is a short name the citing law defines
     (`以下「法律第百五十五号」という。`). The second is the 法令番号 itself
     (`INTERNAL_PAT/law_number`). Otherwise the citation counts as an unresolved law; it is usually an
     amending act (v2.7.0).
   - `人事院規則一一―八（職員の定年）第十条` and `規則一一―一〇（職員の降給）第五条`: the extractor's law
     names stop at the parenthesis. The rule's title is its number plus that parenthetical, which
     gives `INTERNAL_PAT/rule_title` (v2.7.0).
   - A bare `第N条` that opens a parenthetical right after another law's citation belongs to that law
     when the parenthetical narrows the cited provision, that is, when its first clause ends in
     `限る`/`除く`. Example: `労働基準法第百十八条第一項（第六条及び第五十六条に係る部分に限る。）`, as
     `INTERNAL_PAT/paren_carry`. Bare `第N項`/`第N号`, connectors and closed parentheticals may stand
     between the citation and the parenthetical (`…第八十一条第一号、第二号（第九条第一項…に限る。）`).
     The citing law keeps the article when it matches the cited item or paragraph more deeply.
     Example: `法第二十三条第二項第一号及び第三号（…）（第六条第一項第五号…を除く。）` in 国税通則法施行令. The rule does not apply to
     `会社更生法第四十二条第二項（第三十一条において準用する場合を含む。）`. There the article is the
     citing law's own, and the other law's would be written `同法第三十一条` (v2.7.0).
8. **Fallback to the law cited last in the sentence** (`INTERNAL_PAT/carry_fallback`, confidence
   0.7, v2.6.0). A bare `第N条` the citing law does not have goes to the law cited last in the same
   sentence, if that law has it. Most are 読み替え: `同法第三百五十三条中「第三百四十九条第四項」とあるのは`
   → 会社法第三百四十九条第四項. Inside a 読み替え quotation, citations outside the quotations come first.
   Not used in amending laws (titles with `改正する`, `整備・整理に関する`, `廃止する`), whose own articles
   are mostly not in the corpus, nor for `第N条の規定による改正`, nor right after a name that did not
   resolve.

## Quality

### Resolution rates
The numerators and denominators are in `jp_cites_stats.json`. Excluded from the denominators:
- 旧法 / 改正前 references, and from v2.5.1 the `同条`/`同項` that follow them: <!--v:excl.pre_amendment-->31,861<!--/v-->
- 改正法 references (likewise): <!--v:excl.amending_law-->49,707<!--/v-->
- citations inside amending-law 附則: <!--v:excl.amend_suppl-->289,356<!--/v-->
- self and modifier tokens (本条, 各号): <!--v:excl.self-->123,707<!--/v-->

| | rate |
|---|---:|
| same-law | <!--v:res.internal-->97.1%<!--/v--> |
| cross-law | <!--v:res.external-->81.7%<!--/v--> |
| relative | <!--v:res.referential-->90.0%<!--/v--> |

### Precision (preliminary)
Edges were drawn at random per resolution rule (290 edges over 18 rules) and checked against the
source text and the target provision during development. Read the figures as the rule authors' own
check, not an independent measurement:
- **Who judged.** The people who wrote the rules: the developer working with an AI assistant, which
  read the e-Gov text for the recent samples. One judge per edge, not blind. A pattern misread when a
  rule was written can be misread again when its edges are judged.
- **Fixed, then re-sampled.** A rule whose sample showed errors was fixed and sampled again, so each
  figure is the sample taken after the last fix. That leans the figures upward.
- **Automatic checks are not gold.** Scripts used along the way (the parenthetical check in
  footnote ³, the check of citations to 「削除」 provisions) read the same textual markers as the
  resolver, so an error both share does not show up.
- **Precision only.** The samples hold edges the resolver made. Citations it never extracted are not
  in them: how many it misses has not been measured for v2 (resolution rates above count only the
  citations it extracted).

| rule | edges | sample correct | precision (95% Wilson) |
|---|---:|---:|---|
| `INTERNAL_PAT` | 309,325 | 20/20 | 100% (84–100) |
| `NAKED_LAW_PAT/defined_abbrev` | 200,120 | 10/10 | 100% (72–100) |
| `EXTERNAL_FULL_PAT/canonical` | 140,552 | 20/20 ¹ | 100% (84–100) |
| `REFERENTIAL/前項` | 112,188 | 10/10 | 100% (72–100) |
| `INTERNAL_PAT/enum_carryover` | 89,847 | 10/10 | 100% (72–100) |
| `REFERENTIAL/同条` | 62,858 | 17/20 | 85% (64–95) |
| `NAKED_LAW_PAT/same_as_last` | 61,144 | 19/20 | 95% (76–99) |
| `EXTERNAL_FULL_PAT/promulgation` | 55,857 | 10/10 | 100% (72–100) |
| `EXTERNAL_FULL_PAT/defined_abbrev` | 46,313 | 10/10 | 100% (72–100) |
| `REFERENTIAL/前各号` | 45,808 | 10/10 | 100% (72–100) |
| `REFERENTIAL/前条` | 44,687 | 20/20 | 100% (84–100) |
| `REFERENTIAL/同項` | 33,108 | 9/10 | 90% (60–98) |
| `EXTERNAL_FULL_PAT/prefix_stripped` | 17,713 | 20/20 ¹ | 100% (84–100) |
| `INTERNAL_PAT/carry_fallback` | 2,804 | 29/30 ² | 97% (83–99) — confidence 0.7 |
| `INTERNAL_PAT/paren_carry` | 464 | 20/20 ³ | 100% (84–100) ⁴ |
| `INTERNAL_PAT/rule_title` | 172 | 20/20 ³ | 100% (84–100) |
| `INTERNAL_PAT/law_number` | 142 | 20/20 ³ | 100% (84–100) |
| `INTERNAL_PAT/amend_suppl` | 106,323 | 4/10 | 40% (17–69) — excluded from KPIs, confidence 0.4 |

¹ Right law in all 20; 3 (canonical) and 5 (prefix_stripped) cite the pre-amendment text (「旧○○法」「改正前の○○法」). Those <!--v:pre_amendment_edges-->12,966<!--/v--> edges carry `version: "pre_amendment"` and confidence 0.7 because only the current version is in the graph.

² Drawn from the 2026-12-10 bundle (v2.6.0). The wrong edge was a carry cut short by a parenthetical
holding eight citations (地方税法 「法人税法第六十八条（…）、第六十九条、第六十九条の二」), fixed before release.

³ v2.7.0, drawn at random from a build of the same bundle; the edge counts are from that build.
`paren_carry` was first written for every parenthetical after another law's citation. An automatic
check found it wrong for most 「…において準用する場合を含む」 parentheticals (68 wrong, 39 right of the
decidable ones), so it was narrowed to 限る/除く before the sample was drawn.

⁴ 446 of the 464 `paren_carry` edges come from one list of disqualifying offences that seven National
Public Safety Commission regulations share (警備業の要件に関する規則, 古物営業法施行規則, …), so the
sample mostly checks that list. All 18 edges from the other 13 laws were read: 16 right, 1 wrong
(労働組合法 「…第七十八条（第八条に規定する場合を除く。）」, where 第八条 is 労働組合法's own), 1 unclear.

Weighted by edge count, the sampled rules (86% of CITES) come to about 99% (98.7%; 94% with
`amend_suppl`). With 10–20 edges per
rule, one rule's interval is wide: 10/10 still bounds the rate only above 72%. The error classes
found and fixed were:
- `同条` taking `前項` as its antecedent
- `前条` jumping over missing articles in excerpted 附則
- joint-ministry 法令番号 (運輸省・建設省令) not parsed
- titles ending in `…に関する省令` cut to a bare token
- `同法` pointing at a cabinet order
- `同条`/`同項` after a citation of a law outside the corpus (`旧法第N条`, an amending act) falling back
  to the source's own article (v2.5.1)
- `同項` skipping to the source's own paragraph when the nearest citation names no paragraph, and
  `同条`/`同項` taking a citation quoted in a 読み替え as antecedent (v2.5.1)
- `旧法令`, `新法人`, `共同法人`, `同条約` read as `旧法`, `新法`, `同法`, `同条` (v2.5.1)
- an enumeration losing its law when a parenthetical with other citations stands between the parts;
  bare articles of an unparsed law name, of a table heading, or of 「この省令」 sent to the citing law;
  `第N条ノM` read as `第N条`; `同法` taking a law named inside a 読み替え quotation (v2.6.0)
- bare articles after a 法令番号 used as the name, a 人事院規則 number with its title, `といふ。`, or a
  promulgation parenthetical without a number sent to the citing law; articles in a `…に係る部分に限る`
  parenthetical of another law's provision sent to the citing law; a carry from `同法` landing on a
  「削除」 article while the citing law has it (v2.7.0)

Remaining error types:
- article numbers inside 読み替え quotations (`…中「第X条」とあるのは…`) when the citing law also has
  that article, so the fallback does not apply
- `同項` after a bare `第N項` of the same article (bare paragraphs are not extracted, so it falls back
  to the source's own paragraph)
- `同章`-style division references, and a 人事院規則 cited by number alone (`規則一四―一七第四条`)
- a law named without an article is not an antecedent of `同法`
  (`信用金庫法の目次の改正規定、同法第四十六条`)
- a law defined by a parenthetical (`…法律（以下「整理法」という。）第二条`) is counted as unresolved,
  not resolved through the definition; a long name may be matched by its tail
  (`…除染するための業務等に係る電離放射線障害防止規則第二十条` read as 電離放射線障害防止規則)
- a `除く` parenthetical after another law's provision that excepts the citing law's own article
  (労働組合法 `一般社団法人…法律第七十八条（第八条に規定する場合を除く。）`) goes to the other law

The blind, multi-annotator protocol in [eval/EVAL_PROTOCOL.md](../eval/EVAL_PROTOCOL.md) is the way to
turn these into validated figures.

### Retrieval
See the README benchmark. On 1,186 NTA questions the citation graph raises Recall@10 from 0.31 to 0.51 over a
character-trigram BM25 baseline, with no embeddings.

## Limitations
- Current law only. Upcoming amendments are metadata (date, amending law), not future text.
- No node for repealed laws, amending acts, treaties, case law, 通達 or local ordinances.
- Subitems (イ・ロ・ハ) are folded into their item. Tables keep text only.
- DELEGATES_TO targets the delegated-to law, not an article.
- Precision figures are the rule authors' own check: small, single-judge, non-blind samples taken
  after fixes. Extraction recall (citations the extractor misses) is not measured for v2.

## Related work
- **弁護士ドットコム (DDS 2026)** built a citation graph over e-Gov statutes (条・項・号) together with
  books, guidelines and court decisions. It reports P 98.8 / R 92.1 for law-to-law citations; same-law
  references are outside its evaluation, and the graph is not public.
  [paper](https://dbsj.org/wp-content/uploads/2025/11/dds-vol4-no3.pdf)
- **[DaisukeHori/japan-law](https://github.com/DaisukeHori/japan-law)** publishes about 112k article-level
  cross-references for about 8,000 laws (CC0), without an accuracy evaluation.
- Reference resolution in Japanese statutes goes back to Tran, Nguyen & Shimazu (ICAIL 2013). Using
  citation structure for statute retrieval has been shown on the Japanese Civil Code (Mizuno & Kano,
  COLIEE 2025; Vuong et al., *Applied Intelligence* 2025) and on Belgian law (Louis et al., EACL 2023).

JLaw-CiteGraph adds same-law and relative references (前条・同条・同項・前号・同法), version selection with
upcoming amendments, per-rule precision, and a retrieval evaluation over the whole corpus, all as open data.
