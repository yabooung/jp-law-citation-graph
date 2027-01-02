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
- **Tables** inside provisions are part of the text (v2.11.0): a tab between cells, a newline between rows.
  Up to v2.10.0 about 25,000 of them were dropped. Annexes that share a name get numbered ids, and annexes
  of a 附則 block are kept.

## Extraction
- Named law + locator: `法令名（法令番号。以下「X」という。）附則第N条の二第M項第K号の三`.
- Short tokens outside the name pattern: bare `法`/`令` (the parent act or order, from inside a
  施行令/施行規則), `同法`/`同令`, `新法`/`旧法`. Only a non-kanji character may precede them, so 「税法第」
  is not split.
- Same-law `第N条` and `附則第N条` / `附則第N項`, attachment refs (`別表第二`, `様式第三号`,
  bare `別表`), delegation (`政令で定める`), and relative references (`前条`, `同項`, `前号`,
  `前各号`, with trailing locators such as `同条第二項`; grouped forms such as `前二項`, `前三条`, `前二号`,
  `前各項` from v2.9.0).
- `第N項` with no article and `第N号` with no paragraph (v2.11.0). Rows of a 別表 (`別表第三の十四の項`), items
  of a form, and words that only contain a number (`第一号被保険者`, `第二項症`) are not citations.
- The text of tables, annexes and enacting clauses (`○○法第三条の規定に基づき`) is read like any other
  (v2.11.0).
- An over-captured clause in front of a law name is trimmed from the reference span, so any
  `前項` or `第N条` inside it is still extracted.

## Resolution
1. **Per-law definitions first.** `水先法（…。以下「法」という。）` makes `法` mean 水先法 in that law.
   Definitions of pre-amendment text (`改正前の…`, `旧…`) or of amending acts are marked out of scope.
2. **Short tokens.** `同法` → latest cited *Act* (outside a `「…」` quotation, not one named only inside
   it, v2.6.0); `同令` → latest cited order/ordinance. `新法第N条` → the law
   itself when the kinds match and no definition says otherwise. `旧法第N条` → out of scope (its article
   numbers are those of the old text). Bare `法`/`令` → the parent act or sibling order.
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
   word (`旧法令`, `新法人`, `共同法人`, `同条約`) are not references. From v2.9.0:
   - A bare `第N項` is an antecedent of `同項`/`同号`: in `第一項の請求があつたときは…同項` it is 第一項. When
     it is unclear whose paragraph it is (inside a quotation, a table row, a paragraph the article does
     not have), the `同項` after it has no target.
   - Grouped references (`前二項`, `前三条`, `前二号`, `前各項`) give one edge per provision, and only when
     every provision meant is in the same block (excerpted 附則 lack some).
   - `前条`, `次項`, `前二号` … inside a `「…」` quotation have no target: they are relative to the place
     where the quoted text is put, not to the citing provision.
   - In an amending law's 附則, `同条` that stands for the amending law's own article
     (`第四条の規定（同条中消費税法第二条…の改正規定`, `同条の規定による改正前の`) has no target.
6. **Scopes.** Lookups never mix 本則 and 附則. Citations inside amending-law 附則 blocks are
   excluded from the KPIs. A bare `第N条` there may be an article of the law the 附則 is printed in, of
   the amending law itself (not in the corpus), or of another law the same act amends. From v2.10.0 the
   wording decides (`amending_refs.py`):
   - `第十四条の改正規定`, `改正後の第七条` → this law's article, `INTERNAL_PAT/amend_target`
     (confidence 0.9).
   - `第一条の規定による改正後の…`, `第三条中○○法…の改正規定`, and, when the amending law is known to
     have articles, `第二条及び第三条の規定は…施行する` → the amending law's own article, no edge.
   - `第三条中○○法第八条及び第十条の改正規定` → 第十条 is ○○法's, no edge.
   - Wording that settles nothing → this law's article, `INTERNAL_PAT/amend_suppl` (confidence 0.4).
     Up to v2.9.0 all of them went here.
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

9. **Depth** (v2.9.0). `第三条第一号`, with no paragraph named, links to the item when only one paragraph
   of the article has it. An edge that stops above the provision the text names says so in
   `fallback_level` (`item_to_article`, `item_to_paragraph`, `paragraph_to_article`). Before v2.9.0
   about 50,000 such edges stopped at the article or paragraph and were marked `exact`.
10. **Rules added in v2.11.0.** They were written by reading the citations v2.10.0 left without a target
   and adding a rule wherever the text and the graph settle it.
   - **Bare paragraphs and items** (`BARE_LOCATOR`): of the citation they follow
     (`法第三条第一項及び第二項`), otherwise of the citing article or paragraph. No edge when that
     provision has no such paragraph.
   - **Quotations of a 読み替え** are read from where the quoted text stands. In
     `A法第十七条第二項中「前項」とあるのは`, 前項 is A法第十七条第一項; `法` in the quotation is what A法 calls
     `法` (`quoted_law`); and when the quoted words are found in the provision they come from, the
     citation goes where it goes there (`QUOTED_REF/as_quoted`, confidence ≤ 0.65). A 読み替え table is read the same way,
     row by row. When its first column does not say whose articles it lists, the law whose articles
     contain the replaced words is taken (`table_words`).
   - **Wording an amendment changes.** In `第四条第一項の改正規定（「第三十条」を「第三十一条」に改める部分に限る。）`
     the quoted articles are what 第四条第一項 cites, so they go where they go there; when the words are no
     longer in it, to the one law (the citing one or its parent act) that has them, or to the law whose
     neighbouring articles 第四条第一項 cites (`QUOTED_REF/amended_words`). When two laws remain possible
     there is no edge.
   - **Other laws of the same amendment.** In `第三条中○○法第八条の改正規定、第十条の改正規定`, 第十条 is ○○法's; an
     undefined short name (`新養護老人ホーム基準`) is the one law of that amendment whose title fits
     (`co_amended`). When the numbers fall back to the amending act's own next article
     (`第一条中○○規則第三条の二の改正規定、第二条の改正規定、第三条の改正規定`), 第二条 and 第三条 are that
     act's and get no edge.
   - **`旧法` and `新法` without an article** go to the law they are defined as (confidence 0.65), with
     `version: "pre_amendment"` when that is the text before an amendment. Up to v2.10.0 they always went to the
     citing law, which was often wrong: `改正前の本州四国連絡橋公団法（以下「旧法」という。）`. Without a
     definition they mean the citing law only in an amending act's 附則, and as part of a longer word
     (`旧法人`, `仮定新法`) they get no edge.
   - **Names.** The longest known title that ends at the locator is taken, so a title with `、` or of more
     than 40 characters is found. Former titles are learned from the law number written after them. A name
     followed by a law number that is not in the corpus gets no edge even when a current law has the same
     name: `所得税法（昭和二十二年法律第二十七号）` is the repealed act.
   - **Short names hold where their definition says.** `以下この条において「旧法」という。` is used in that
     article only, and a definition is not used before it is made.
   - **Lists.** `A法第一条（第三条を除く。）`, `A法中、次に掲げる規定` followed by items, and tables whose rows
     each name a law pass that law on to the bare articles in them.
   - **附則 of amending acts.** An amending act has no node, but its 附則 is printed with every law it
     amended. `平成十八年改正法附則第五条` goes to that 附則 (`amending_suppl`). A 附則 is often printed only in
     part, so an article missing from one copy, also a 前条 or 前二条, is looked up in the other copies
     (`other_copy`).
   - **Annexes** go to the law they belong to: `法別表第一` is that law's, `別表第一` the citing law's.
   - **Enacting clauses** are cited from the Law node with `version: "as_enacted"`, since their article
     numbers are those of the day the order was made.
11. **A last look with the finished graph** (v2.12.0, `LEFTOVER`, confidence 0.65 or less). The rules above read a citation where it
   stands. This stage takes the ones they left without a target and looks for evidence elsewhere in the graph. It only
   adds links, and only when the evidence points to one provision; a link with a confidence below 0.8 is no evidence,
   except for `other_copy` and `same_in_law`.
   - **What the amended provision cites** (`quoted_article`). In `第三十九条第二項の改正規定（「第五条」を…」` the 第五条 belongs to
     the law whose 第五条 that provision cites, unless the amended law has or had an article of that number itself.
   - **The same 附則 in another law** (`other_copy`). An amending act's 附則 is printed with every law it amends, and in one
     of them the citation may be linked. The copy gets at most the confidence of that link (v2.12.1).
   - **Tables**: the row a label names (`row_label`), the act a row of a 別表 is about (`annex_row`), the next cell of a
     table of readings (`next_cell`).
   - **Lists, names and the rest**: `list`, `quoted_list`, `name`, `applied`, `part`, `bracket`, `main_item`, `same_in_law`
     (see `DATA_CARD.md`).

## Quality

### Resolution rates
The numerators and denominators are in `jp_cites_stats.json`. Excluded from the denominators:
- 旧法 / 改正前 references, and from v2.5.1 the `同条`/`同項` that follow them: <!--v:excl.pre_amendment-->39,482<!--/v-->
- 改正法 references (likewise; from v2.10.0 with the amending law's own articles cited bare in its 附則): <!--v:excl.amending_law-->135,323<!--/v-->
- citations inside amending-law 附則: <!--v:excl.amend_suppl-->186,552<!--/v-->
- self and modifier tokens (本条, 各号): <!--v:excl.self-->129,910<!--/v-->

The rates are counted before the last stage (`LEFTOVER`), so the links it adds are not in them.

| | rate |
|---|---:|
| same-law | <!--v:res.internal-->97.5%<!--/v--> |
| cross-law | <!--v:res.external-->93.7%<!--/v--> |
| relative | <!--v:res.referential-->95.4%<!--/v--> |
| bare 第N項 / 第N号 (from v2.11.0) | <!--v:res.bare_locator-->92.1%<!--/v--> |

### Blind check of precision and recall (v2.11.0 and v2.12.0, 2026-12-29)
Same method as the earlier checks below: a random sample that had not been looked at while the rules were
written, read by three Claude models that saw the sentence and the law texts but not the graph's answer.
The answer two of them agree on counts. **No human expert has checked the answers**, and a misreading that
models of one family share would not show up. The e-Gov bundle is that of 2026-12-10. All questions, answers and
verdicts of the seven rounds are in [eval/blind](../eval/blind/README.md), with a script that recounts the figures below.

The bars were set before the first sample. A rule that missed its bar was fixed, dropped or given a lower
confidence, and measured again on a new sample; the table gives the last value for each row. Everything read in
one round became development material for the next, except the unresolved citations of the sixth round, which were not
looked at again. v2.11.0 is the graph of the fourth round, with the confidence of two groups lowered and two small errors fixed (`旧規則第二号様式` is a form,
not item 2; a `附則第N条` inside a quotation is looked up in the 附則, not the main articles). v2.12.0 is v2.11.0 plus the links measured in the seventh round;
every link of v2.11.0 is unchanged.

| | right / sample | 95% interval | bar set beforehand |
|---|---:|---|---|
| **random edges with confidence ≥ 0.7** (97.7% of CITES) | 297/300 = **99.0%** | 97.1–99.7 | ≥ 97% |
| **recall**: citations whose target is in the graph, in 220 random text chunks | 524/537 = **97.9%** | 96.2–99.3 | ≥ 95% |
| · `第N条` and relative references | 434/441 | 96.3–99.7 | |
| · bare `第N項`, `第N号` | 90/96 | 92.5–99.8 | |
| bare `第N項` · bare `第N号` | 45/45 · 45/45 | 92.1–100 each | ≥ 95% |
| citations in tables · in annexes and enacting clauses | 60/60 · 45/45 | 94.0–100 · 92.1–100 | ≥ 95% |
| 附則 of amending acts (`amending_suppl`) · `other_copy` · `amending_act` | 45/45 · 40/40 · 40/40 | 91.2–100 | ≥ 95% |
| newly recognised names · parent act and sibling orders | 44/45 · 39/40 | 88.4–99.6 · 87.1–99.6 | ≥ 95% |
| 読み替え: articles · relative words | 43/45 · 38/40 | 85.2–98.8 · 83.5–98.6 | ≥ 95% |
| `amended_words` · `co_amended` | 39/40 · 57/60 | 87.1–99.6 · 86.3–98.3 | ≥ 95% |
| `table_words` · `only_here` · all other new rules together | 40/40 · 40/40 · 45/45 | 91.2–100 | ≥ 95% |
| 別表 and 様式 (`REFERS_TO_ATTACHMENT`) | 60/60 | 94.0–100 | ≥ 95% |
| `QUOTED_REF/as_quoted` | 54/60 = 90.0% | 79.9–95.3 | **missed**: confidence now ≤ 0.65 |
| `旧法`, `新法` and the like without an article | 56/60 = 93.3% | 84.1–97.4 | **missed**: confidence now 0.65 |
| `LEFTOVER` (v2.12.0) | 182/200 = 91.0% | 86.2–94.2 | ≥ 95%: **missed**, confidence now 0.65 or less |
| unresolved citations that could have been linked, v2.11.0 | 21/150 = 14.0% | 9.3–20.5 | ≤ 10%: **missed** |
| · v2.12.0 (estimated, see below) | **9.2%** | 6.1–12.4 | ≤ 10% |
| right v2.10.0 links that were lost (estimated) | 0.05% | 0.01–0.17 | ≤ 0.5% |

- **The two main figures are from the third round.** 99.8% of the edges they were drawn from are unchanged in
  the released graph; the later changes only touched the groups measured again.
- **A fifth round was thrown away.** More rules were tried on what the fourth round had shown as linkable. Of the links
  they added or moved, 49 of 80 sampled were right (61%, 50–71), so they were taken out, as decided beforehand. With
  them 23 of 200 unresolved citations could still have been linked (11.5%, 7.8–16.7).
- **The sixth and seventh rounds** measured the last stage. In the sixth, 26 of 300 unresolved citations could still have been
  linked (8.7%, 6.0–12.4), but only 140 of 160 new links were right (87.5%, 81.5–91.8), under the 90% below which a version
  was to be dropped. The weaker evidence was taken out, which left 5,176 new links of 7,001, and those were measured on a
  new sample: 182 of 200. The rule set beforehand for 90–95% was to keep them at confidence 0.65.
- **The 9.2% was not sampled directly.** It is the sixth round's figure plus the links taken out after it, counted
  at the share of them that had been right (32 of 49). The upper end of its interval is above the bar.
- **Seven rounds against the same bars.** Every sample was new, but a bar measured that often is easier to pass by chance
  than one measured once. The share of unresolved citations that could be linked was, round by round, 22.5, 28.0, 13.0, 14.0,
  11.5 and 8.7%.
- **Most wrong `LEFTOVER` links are `other_copy`** (13 of 18; 78 of 91 right). One sentence is printed in many laws, so one
  misreading is repeated. Of the 91, 45 had been copied from links with confidence 0.4, and 37 of these were right (82.2%, 68.7–90.7);
  v2.12.0 gave them 0.65 all the same. From v2.12.1 they have 0.4. Of the links that keep 0.65, 143 of 153 are right (93.5%,
  88.4–96.4); two sampled links are not in the published snapshot. This split was made after the sample had been read.
- **Samples of 40 to 60 leave wide intervals.** `co_amended` meets its bar exactly, so its true precision may be
  below 95%.
- **The readers make mistakes too.** In the third round four citations scored as wrong turned out, on checking, to be
  read wrongly and linked rightly. The scores above are as the readers gave them.
- **Dropped.** A rule that read bare articles after `準用する` as the other law's was right in 31 of 40 and is not in
  this version.
- `amend_target` (confidence 0.9) is part of the first row. `amend_suppl` (0.4) is not; its rule is that of v2.10.0.

### Earlier blind checks (v2.9.0 and v2.10.0)
**v2.9.0 (2026-12-26).** Edges and text chunks were drawn at random from the whole graph (e-Gov bundle of 2026-12-10). The
plan, the scoring code and the sample were fixed before anyone read it. Readers saw the sentence and
the law texts, not the graph's answer, and wrote down which provision is cited.
- **Who read.** Three Claude models: two read everything independently (Sonnet 5.6, Haiku 5.5); the
  third (Opus 5.6) re-read, without being told why, the cases where they differed or both differed
  from the graph, plus a random 10% of the rest. **No human expert has checked the answers.** The
  rules were written with an assistant from the same model family, so a misreading they share would
  not show up.
- **Fresh samples.** Each version was measured on provisions that had not been looked at before,
  including while its rules were being written.

| | v2.7.0–v2.8.1 | v2.9.0 |
|---|---|---|
| edges outside `amend_suppl` (93% of CITES) | 251/260 = 96.5% (93.6–98.2) | **257/260 = 98.8% (96.7–99.6)** |
| `amend_suppl` (confidence 0.4) | 16/40 = 40% (26–55) | 9/40 = 22.5% (12–38) |

The two columns are different samples, so they do not by themselves show an improvement. On the same
366 citations, v2.8.1 links 310 to the right provision and v2.9.0 links 323, with none lost (exact
McNemar p < 0.001). In the v2.8.1 column, edges that stopped at the article or paragraph of a cited
item count as right; counted as wrong, it is 94.2% (90.7–96.5). The `amend_suppl` rule is the same in
both; over three samples it is right in 38 of 120 (32%, 24–40). v2.10.0 replaces it (next section).

Of the changed links in v2.9.0, all 80 sampled grouped references were right, and all 50 sampled links
that were removed had been wrong.

**Recall (v2.9.0).** In 200 random text chunks the readers found 416 `第N条` and relative references;
all were extracted. Bare `第N項`/`第N号` were not extracted before v2.11.0; counting them, 87% (82–92). Of the
366 citations whose target is in the graph, 87% (79–94) link to the right provision, 40 have no edge
and 3 go to another law.

**Bare articles in amending-law 附則 (v2.10.0, 2026-12-28).** The new rule was fixed first, then 170
citations it had not been developed on were drawn, stratified by its decision, and read by the same
three models, each reading all of them without seeing the decision; the answer two of them agree on
counts (all three agree on 158). Again **no human expert** has checked them. Counts are citations in
the e-Gov bundle of 2026-12-10. The bar set beforehand was 90% for links kept as `amend_target` and
for links removed, and at most 5% of the right links lost.

| decision | citations | right | |
|---|---:|---:|---|
| this law's article (`amend_target`, confidence 0.9) | 19,777 | 54/60 | 90.0% (79.9–95.3) |
| the amending law's own article, no edge | 69,975 | 60/60 | 100% (94.0–100) |
| another amended law's article, no edge | 684 | 18/20 | 90.0% (69.9–97.2) |
| undecided (`amend_suppl`, confidence 0.4) | 24,832 | 19/30 | 63.3% (45.5–78.1) |

`amend_target` meets the bar exactly, so its true precision may be below 90%; drop it by
`extracted_from` if that matters to you. Weighted by these counts, 29% of the v2.9.0 links at the same places were
right, and about 0.2% of the right ones are lost. Of the 6 wrong `amend_target` links, 3 are in the 附則
of an act that mainly amends another law, where `第五条の改正規定` is that other law's article.

Releases up to v2.8.1 gave precision as ≈99%. That came from the authors' own samples below and was
higher than the 96.5% the blind check found for the same version.

### Precision by rule: the authors' own samples
Edges were drawn at random per resolution rule (290 edges over 18 rules) and checked against the
source text and the target provision during development (v2.3–v2.7). Read the figures as the rule
authors' own check, not an independent measurement:
- **Who judged.** The people who wrote the rules: the developer working with an AI assistant, which
  read the e-Gov text for the recent samples. One judge per edge, not blind. A pattern misread when a
  rule was written can be misread again when its edges are judged.
- **Fixed, then re-sampled.** A rule whose sample showed errors was fixed and sampled again, so each
  figure is the sample taken after the last fix. That leans the figures upward.
- **Automatic checks are not gold.** Scripts used along the way (the parenthetical check in
  footnote ³, the check of citations to 「削除」 provisions) read the same textual markers as the
  resolver, so an error both share does not show up.
- **Precision only.** The samples hold edges the resolver made. Citations it never extracted are not
  in them (see the blind checks above for those).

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

¹ Right law in all 20; 3 (canonical) and 5 (prefix_stripped) cite the pre-amendment text (「旧○○法」「改正前の○○法」). Those <!--v:pre_amendment_edges-->25,110<!--/v--> edges carry `version: "pre_amendment"` and confidence 0.7 because only the current version is in the graph.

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
- items cited without a paragraph stopping at the article and marked `exact`; `同項` after a bare
  `第N項` falling back to the source's own paragraph; `前項`/`同条` swallowed into the law name that
  follows (`前項の規定は、抵当証券法第三条`); grouped `前二項` never extracted; `前条`/`前項` inside a
  quotation, and `同条` for the amending law's own article, linked as if they were the source's (v2.9.0)
- a bare `第N条` in an amending law's 附則 that is the amending law's own article linked to the law the
  附則 is printed in (v2.10.0)

- citations in tables, annexes and enacting clauses never read; bare `第N項`/`第N号` never extracted;
  citations inside 読み替え quotations read from the quoting provision, or not linked; `法別表第一` sent to the
  citing law's own annex; a title that a later act reused (`所得税法（昭和二十二年法律第二十七号）`) sent to the
  current law; `旧法`/`新法` standing alone always sent to the citing law (v2.11.0)

Remaining error types (v2.12.0):
- `LEFTOVER` links (about one in eleven): an article inside a 読み替え or in the row of a table, linked to the law being amended
  instead of the law that is read or listed there; an article of the amending act itself (`第四条のうち…の改正規定`)
- wording an amendment changes, when articles of the amending act stand before the provision it is in
  (`第五条中A法第五条の二の改正規定（「第三条」を…）`): the provision is sometimes not found, and the quoted articles stay
  without an edge or with `amend_suppl`
- `第N条の改正規定` in the 附則 of an act that mainly amends another law, when it is that other law's
  article (`amend_target`), and the bare articles left undecided (`amend_suppl`)
- lists that change law halfway, when the change can only be seen from the meaning
  (`Ａ法第四条、第五条及び第九条` where 第九条 is the citing law's and both laws have one)
- a `除く` parenthetical after another law's provision that excepts the citing law's own article
  (労働組合法 `一般社団法人…法律第七十八条（第八条に規定する場合を除く。）`) goes to the other law
- a 読み替え of a 読み替え, and table rows that hold two provisions at once: the quoted `前項` is read from the
  first of them
- `前項` that jumps over a paragraph an excerpted text leaves out
- citations of a table row or of a 号 inside an annex have no node to point at; bare items in annexes and
  tables are the largest group of missed links

What is left unresolved is mostly not in the graph: articles that no longer exist, amending acts whose
附則 is not printed with any law, repealed laws, treaties, 告示 and local ordinances. Every one is listed with the reason in
`unresolved_citations.jsonl.gz` (fields in `DATA_CARD.md`).

The multi-annotator protocol in [eval/EVAL_PROTOCOL.md](../eval/EVAL_PROTOCOL.md), carried out by human
readers, is the way to turn these into validated figures.

### Retrieval
See the README benchmark. On 1,186 NTA questions the citation graph raises Recall@10 from 0.31 to 0.51 over a
character-trigram BM25 baseline, with no embeddings. The weights (half of the score, from the top 20 of 100 chunks) have
not changed since the benchmark was added; there is no record of how they were first chosen. Since v2.13.0 the benchmark calls the same function as `jlawcite search --nl`; before, the
command ranked by BM25 alone.

## Limitations
- Current law only. Upcoming amendments are metadata (date, amending law), not future text.
- No node for repealed laws, amending acts, treaties, case law, 通達 or local ordinances.
- Subitems (イ・ロ・ハ) are folded into their item. Table cells are text, not nodes: a citation inside a table
  starts from the paragraph or annex that holds it, and a citation of a table row goes to the whole annex.
- DELEGATES_TO targets the delegated-to law, not an article.
- Precision and recall were measured by AI readers, not human experts, on 300 edges and 220 text
  chunks of one e-Gov bundle. The per-rule figures of v2.3–v2.7 are the rule authors' own small samples.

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
