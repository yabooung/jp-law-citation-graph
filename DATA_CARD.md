# Data Card — JLaw-CiteGraph v<!--v:version-->2.13.0<!--/v-->

## Source
- **e-Gov 法令検索** (https://laws.e-gov.go.jp/), official Japanese government law database (Digital Agency).
  Bulk download `all_xml.zip`, law list timestamp **<!--v:snapshot-->2026-12-28<!--/v-->**.
- **As-of date <!--v:as_of-->2026-12-29<!--/v-->.** Each law is taken at the version in force on that date. Versions with a
  later 施行日 are listed in `pending_versions.csv`.
- Japanese statutes are not subject to copyright (Copyright Act Art. 13). e-Gov law data is provided
  for reuse with source attribution.
- `eval/v2/nta_gold.jsonl` is derived from the National Tax Agency 質疑応答事例 (国税庁ホームページ,
  edited; attribution required).

## Scope
- **Included:** national statutes in force: 法律 <!--v:type:法律-->2,105<!--/v--> · 政令 <!--v:type:政令-->2,318<!--/v--> · 府省令 <!--v:type:府省令-->4,104<!--/v--> · 規則 <!--v:type:規則-->410<!--/v--> ·
  勅令 <!--v:type:勅令-->66<!--/v--> · 憲法 <!--v:type:憲法-->1<!--/v--> = **<!--v:laws-->9,004<!--/v--> laws** (from <!--v:law_versions-->10,470<!--/v--> e-Gov law versions).
- **Excluded:** local ordinances (条例), case law (判例), 通達, the text of repealed laws and of
  amending acts (一部改正法), and treaties as nodes. Citations *to* these exist in the text but have
  no target node.

## Graph (full build)
| Nodes | count | | Edges | count |
|---|---:|---|---|---:|
| Law | <!--v:nodes.laws-->9,004<!--/v--> | | CONTAINS (tree) | <!--v:contains-->1,890,128<!--/v--> |
| Hierarchy (編章節款目) | <!--v:nodes.hierarchy-->26,758<!--/v--> | | CITES | <!--v:cites-->2,017,806<!--/v--> |
| Article | <!--v:nodes.articles-->244,167<!--/v--> | | DELEGATES_TO (政令で定める → law) | <!--v:delegates-->68,309<!--/v--> |
| Paragraph | <!--v:nodes.paragraphs-->506,493<!--/v--> | | REFERS_TO_ATTACHMENT | <!--v:attachment_refs-->64,232<!--/v--> |
| Item | <!--v:nodes.items-->518,465<!--/v--> | | AMENDS | <!--v:amends-->126<!--/v--> |
| 附則 article / paragraph | <!--v:nodes.suppl_articles-->241,621<!--/v--> / <!--v:nodes.suppl_paragraphs-->328,465<!--/v--> | | | |
| Attachment (別表・様式…) | <!--v:nodes.attachments-->24,159<!--/v--> | | | |

Node ids are stable and readable: `129AC0000000089_a709` (民法第七百九条), `…_a10-2_p3_i12-2`
(第十条の二第三項第十二号の二), `…_asup-sp1-2` (附則第二条), `…_at-style-1` (様式第一).
Article-less provisions sit under a synthetic article `0`.

## Released files (`/data`)
All on Hugging Face (one tag per snapshot). The GitHub repo has all but the three `.jsonl.gz` files.

| File | Rows | Notes |
|---|---:|---|
| `laws.csv` | <!--v:laws-->9,004<!--/v--> | v1 columns + `enforcement_date`, `next_enforcement_date`, `pending_versions` |
| `cites_edges.jsonl.gz` | <!--v:ext_edges-->853,154<!--/v--> | citations of a named law (<!--v:ext_cross-->730,868<!--/v--> to another law, <!--v:ext_self-->122,286<!--/v--> to the law's own amended version such as 新法), article-level, v1 fields + node ids |
| `cites_law_to_law.csv` | <!--v:pairs-->82,640<!--/v--> | distinct src_law → tgt_law pairs with counts |
| `cites_all_edges.jsonl.gz` | <!--v:all_edges-->2,150,473<!--/v--> | every CITES / DELEGATES_TO / REFERS_TO_ATTACHMENT / AMENDS edge |
| `unresolved_citations.jsonl.gz` | <!--v:un.total-->186,755<!--/v--> | the citations the graph leaves without an edge, and why ([below](#unresolved_citationsjsonlgz--citations-without-an-edge)) |
| `unresolved_stats.json` | – | counts for `unresolved_citations.jsonl.gz` |
| `pending_versions.csv` | <!--v:pending-->1,465<!--/v--> | upcoming amendments (<!--v:pending_laws-->819<!--/v--> laws) |
| `pending_breaks.csv` | <!--v:pb.open-->1,150<!--/v--> | current citations whose target becomes 削除 or disappears when a pending amendment takes effect, and the date; citations the citing law fixes in time are left out (e-Gov bundle <!--v:pb.snapshot-->2026-12-28<!--/v-->) |
| `pending_breaks_stats.json` | – | counts for `pending_breaks.csv` |

Counting: one edge per (source node, target node). v1 counted mentions (see CHANGELOG).

**`confidence`** is on every edge: 1.0 unless the rule that made the link gives a lower value. It is a label of the rule, not
a measured probability. From v2.12.1 a reference back (`同条`, `同項`, a bare `第N項` or `第N号`) has at most that of the citation it refers to. Up to v2.11.0
`cites_all_edges.jsonl.gz` and the search index left it out where it was 1.0; there, read a missing value as 1.0.

### `extracted_from` / `via` — how an edge was resolved
| value | meaning |
|---|---|
| `canonical`, `promulgation`, `old_name`, `alias`, `prefix_stripped`, `suffix` | law named in the text, matched by exact title, 法令番号, 旧法令名, curated/official abbreviation, after stripping 新/旧, or by trailing match at a clause boundary |
| `defined_abbrev` | abbreviation defined in the same law: `水先法（…。以下「法」という。）` |
| `same_as_last` | 同法 / 同令: the latest cited law of that kind |
| `anaphora_family`, `amended_self` | bare 法/令 in a 施行令/施行規則 → parent act / sibling; 新法 → the law itself |
| `enum_carryover` | enumeration: `会社法第十条、第十一条` → both in 会社法 |
| `carry_fallback` | a bare `第N条` the citing law does not have → the law cited last in the same sentence, if it has that article (mostly 読み替え: `同法第三百五十三条中「第三百四十九条第四項」` → 会社法) (**confidence 0.7**) |
| `paren_carry` | a bare `第N条` opening a parenthetical that narrows another law's provision: `労働基準法第百十八条第一項（第六条及び第五十六条に係る部分に限る。）` → 労働基準法 |
| `rule_title` | a 人事院規則 cited by number and title: `人事院規則一一―八（職員の定年）第十条` |
| `law_number` | a 法令番号 used as the name: `昭和四十二年法律第百四号第一条の十五`, or a short name the law defines for it |
| `quoted_law`, `QUOTED_REF/第N条`, `QUOTED_REF/前項`, … | a citation inside `「…」` of a 読み替え, read from where the quoted text stands: in `同法第十七条第二項中「前項」とあるのは`, 前項 is 第十七条第一項 of that law (v2.11.0) |
| `QUOTED_REF/as_quoted` | the quoted words are found in the provision they come from, and the citation goes where it goes there (**confidence ≤ 0.65**, v2.11.0) |
| `QUOTED_REF/amended_words` | the words an amendment changes: in `第四条第一項の改正規定（「第三十条」を「第三十一条」に改める部分に限る。）`, 第三十条 is what 第四条第一項 cites (v2.11.0) |
| `…/co_amended` | an article or a short name of another law changed by the same amending act: `第三条中○○法第八条の改正規定、第十条の改正規定` → 第十条 of ○○法 (v2.11.0) |
| `read_on`, `name_paren`, `listed_below`, `paren_name`, `division_carry`, `name_before` | a bare `第N条` that belongs to a law named before a parenthetical, above a list of items, or at the head of a longer list (v2.11.0; `division_carry` v2.5.0) |
| `row_law` | a bare `第N条` in a table row that names its law (v2.11.0) |
| `table_words` | the first column of a 読み替え table does not name the law: the one whose articles contain the words the table replaces (**confidence 0.85**, v2.11.0) |
| `shared`, `enabling_act`, `family_def`, `own_title` | a short name every law defines alike (`通則法`), the act named in the enacting clause, a short name defined by a sibling order, the citing regulation itself (v2.11.0) |
| `amending_suppl` | the 附則 of an amending act (`平成十八年改正法附則第五条`). The act has no node of its own; the edge goes to its 附則 as printed in a law it amended (v2.11.0) |
| `…/other_copy` | the same, for a citation inside such a 附則 whose article is printed only in another law the act amended (v2.11.0) |
| `INTERNAL_PAT/amending_act` | an amending act's own article, when that act is in the graph (整備法 and the like) (v2.11.0) |
| `INTERNAL_PAT` | same-law `第N条` |
| `INTERNAL_PAT/only_here` | `第N条` at the end of another law's list, which that law does not have and the citing law has (v2.11.0) |
| `BARE_LOCATOR/第N項`, `…/第N号` | `第N項` with no article, `第N号` with no paragraph: of the citation it follows (`法第三条第一項及び第二項`), otherwise of the citing article or paragraph (v2.11.0) |
| `REFERENTIAL/前条`, `…/同項`, `…/前号`, … | relative references |
| `REFERENTIAL/旧法`, `…/新法`, `…/旧令`, `…/新規則`, … | the word alone, as a law: what the citing law defines it as (`law_only`, **confidence 0.65**; `pre_amendment` when it is the text before an amendment). Up to v2.10.0 always the citing law |
| `REFERENTIAL/前N項`, `…/前N条`, `…/前N号`, `…/前各項`, `…/前各条`, `…/前各号` | grouped references (`前二項`, `前三条`): one edge per provision, `raw` keeps the words of the text |
| `INTERNAL_PAT/amend_target` | bare `第N条` inside an amending law's 附則 whose wording points at the law the 附則 is printed in: `第十四条の改正規定`, `改正後の第七条` (**confidence 0.9**, v2.10.0) |
| `INTERNAL_PAT/amend_suppl` | bare `第N条` inside an amending law's 附則 whose wording does not settle whose article it is (**low confidence 0.4**) |
| `LEFTOVER/quoted_article`, `…/quoted_list` | an article in the words an amendment changes (`第三十九条第二項の改正規定（「第五条」を…`), of the law whose article of that number the amended provision cites, and the 項 or 号 listed after it (**confidence 0.65**, like all `LEFTOVER` unless said otherwise, v2.12.0) |
| `LEFTOVER/other_copy` | a citation in an amending act's 附則 that is linked where the same 附則 is printed in the law it amends (v2.12.0); **confidence at most that of the link there**, often 0.4 (v2.12.1) |
| `LEFTOVER/row_label`, `…/annex_row`, `…/next_cell` | a row of a table named by its label (`第六条の表第二十条の項`), words changed in the row of an act in a 別表, and `法第五条 → 漁業法第五条` in a table of readings (v2.12.0) |
| `LEFTOVER/list`, `…/name`, `…/applied`, `…/part`, `…/bracket`, `…/main_item`, `…/same_in_law` | articles listed after a linked one; a name with other words before it or used elsewhere in the law; `○○法第九条において準用する第七条`; an article after a 編 or 章 of another law; a new 項 in a parenthetical; an item of a law without articles; an article the citing law does not have and always cites of one law (v2.12.0) |
| `ATTACHMENT_REF_PAT/own`, `…/name`, `…/enum_carryover`, `…/quoted_law`, `…/article_before`, `…/named_before` | a 別表 or 様式 of the citing law, of a named law, of the law of the list, of the law a quotation comes from, of the article named before it, of the only law named before it that has such an annex. Up to v2.10.0 all went to the citing law |

### `fallback_level` — how deep the edge goes
| value | meaning |
|---|---|
| `exact` | the target is the provision the text names, at the depth it names |
| `item_to_paragraph`, `item_to_article` | the text names a 号, but the edge stops at the 項 or 条: no such item, or (`第N条第K号`) more than one paragraph has it |
| `paragraph_to_article` | the text names a 項 the target article does not have; the edge stops at the 条 |
| `law_only` | the law as a whole |

### `version` — edges that do not point at the text as cited
| value | meaning |
|---|---|
| `pre_amendment` | the citation names the text before an amendment (「旧○○法第N条」, 「改正前の○○法」). Confidence ≤ 0.7: the law is right, but only its current text is in the graph (<!--v:pre_amendment_edges-->25,096<!--/v--> citations of a named law) |
| `as_enacted` | the enacting clause of an order (`○○法第三条の規定に基づき`; the source is the Law node) uses the article numbers of the day the order was made (v2.11.0) |

### `unresolved_citations.jsonl.gz` — citations without an edge
One line per citation (not per pair of provisions), <!--v:un.total-->186,755<!--/v--> in <!--v:un.laws-->5,005<!--/v--> laws. <!--v:un.amend_suppl-->140,134<!--/v--> of them stand in the 附則 of amending acts;
`in_amending_suppl == false` leaves the other <!--v:un.outside_amend_suppl-->46,621<!--/v-->. Published from the snapshot of 2026-12-29 on.

| field | meaning |
|---|---|
| `src_law_id`, `src_law`, `src_article`, `src_section`, `src_node` | the citing provision, as in `cites_edges.jsonl.gz` |
| `raw`, `start`, `end` | the words of the citation and their place in the text of `src_node` (characters from 0) |
| `before`, `after` | up to 40 characters before and 30 after |
| `kind` | `external`: names another law or belongs to one named before it. `internal`: `第N条` of the citing law. `referential`: 前条, 同項, 旧法 … `bare_locator`: `第N項` or `第N号` alone. `annex`: 別表, 様式 |
| `reason` | see below |
| `law_name` | the name of the law as the program read it, when that law was not found; it can include words that stand before the name |
| `tgt_law_id`, `tgt_law` | the law the citation was read as pointing to, when there is one |
| `in_amending_suppl` | true in the 附則 of an amending act |

| `reason` | count | meaning |
|---|---:|---|
| `law_undecided` | <!--v:un.reason.law_undecided-->53,237<!--/v--> | a bare `第N条` in an amending act's 附則 that the law it is printed in does not have; it can be the act's own article, which is not in the graph |
| `provision_not_found` | <!--v:un.reason.provision_not_found-->78,892<!--/v--> | the law was found, but its current text has no such provision: deleted or renumbered since, or the citation was read wrongly |
| `antecedent_not_found` | <!--v:un.reason.antecedent_not_found-->22,749<!--/v--> | what a relative or bare reference counts from was not found: in a table, an annex or quoted words, or in a 附則 printed without the articles around it |
| `law_not_found` | <!--v:un.reason.law_not_found-->21,817<!--/v--> | the law is not among the current laws of the graph (repealed laws, treaties, 告示), or its name was not recognised |
| `follows_outside` | <!--v:un.reason.follows_outside-->6,067<!--/v--> | `第N項` or `第N号` listed after a citation of 旧法 or of an amending act |
| `follows_unresolved` | <!--v:un.reason.follows_unresolved-->3,993<!--/v--> | refers back to, or is listed after, a citation that is itself unresolved |

- The reasons are what the program found, not a human judgement. In the blind check an estimated 9.2% (6–12) of these citations, annexes not counted,
  could have been linked, so a line here does not mean that the target does not exist.
- The list is longer than the resolution rates below suggest: that table leaves out bare articles in
  amending acts' 附則, bare `第N項` and `第N号`, and annexes.
- Not in the list: citations of 旧法 or of an amending act without a node, and the 同条 or 同項 after them. `release_stats.json` counts them (`resolution_excluded`).

## Quality
- **Integrity:** 11 validation checks pass: id format, CONTAINS is a tree, no dangling edges,
  body-text floors, deterministic hash.
- **Resolution rates** (targets outside the corpus excluded, reported separately):

  | | resolved / extracted | rate |
  |---|---:|---:|
  | same-law citations | <!--v:res.internal.k-->348,329<!--/v--> / <!--v:res.internal.n-->357,149<!--/v--> | <!--v:res.internal-->97.5%<!--/v--> |
  | cross-law citations | <!--v:res.external.k-->960,035<!--/v--> / <!--v:res.external.n-->1,024,197<!--/v--> | <!--v:res.external-->93.7%<!--/v--> |
  | relative references | <!--v:res.referential.k-->555,181<!--/v--> / <!--v:res.referential.n-->581,988<!--/v--> | <!--v:res.referential-->95.4%<!--/v--> |

- **Precision:** 99.0% (297 of 300 random edges with confidence ≥ 0.7, 95% interval 97.1–99.7). Those
  edges are 97.7% of CITES. Below that confidence: `LEFTOVER` 91% (182 of 200, 86–94; those with 0.4: 37 of 45), `amend_suppl` 63% (19 of 30, 46–78), `QUOTED_REF/as_quoted`
  90% (54 of 60, 80–95), `旧法`/`新法` without an article 93% (56 of 60, 84–97). Read blind by three AI models
  (Claude), not checked by human experts.
- **Recall:** 97.9% (524 of 537, 96.2–99.3) of the citations in 220 random text chunks whose target is in the
  graph link to the right provision. Of the citations left without an edge, an estimated 9.2% (6–12) could have been linked.
  Details and limits: [docs/METHODOLOGY.md](docs/METHODOLOGY.md). Questions, answers and verdicts: `eval/blind/` in the
  [GitHub repository](https://github.com/yabooung/jp-law-citation-graph/tree/main/eval/blind).

## Known limitations / biases
- Current law only; `pending_versions.csv` gives dates and amending laws, not the future text.
- `pending_breaks.csv` reads the future text only to see which provisions become 削除 or disappear;
  a target that keeps its number but changes content is not detected, and a listed citation may
  still be fixed before the date. Spot-check 20/20, one reader, not blind.
- Citations to repealed or amending acts, treaties, case law and 通達 have no target.
- Subitems (イ・ロ・ハ) are folded into their item. Table cells are text inside the provision (tab between
  cells, newline between rows), not nodes; a citation of a table row goes to the whole 別表.
- Citation density is highest in tax, finance and company law, and the retrieval benchmark is tax-only.
- DELEGATES_TO links to the delegated-to law, not to a specific article.

## License
Data: CC BY 4.0 (attribute e-Gov and this repo; NTA for `eval/v2/nta_gold.jsonl`). Code: Apache-2.0.
