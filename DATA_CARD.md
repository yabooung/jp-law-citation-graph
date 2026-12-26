# Data Card — JLaw-CiteGraph v<!--v:version-->2.9.0<!--/v-->

## Source
- **e-Gov 法令検索** (https://laws.e-gov.go.jp/), official Japanese government law database (Digital Agency).
  Bulk download `all_xml.zip`, law list timestamp **<!--v:snapshot-->2026-12-14<!--/v-->**.
- **As-of date <!--v:as_of-->2026-12-15<!--/v-->.** Each law is taken at the version in force on that date. Versions with a
  later 施行日 are listed in `pending_versions.csv`.
- Japanese statutes are not subject to copyright (Copyright Act Art. 13). e-Gov law data is provided
  for reuse with source attribution.
- `eval/v2/nta_gold.jsonl` is derived from the National Tax Agency 質疑応答事例 (国税庁ホームページ,
  edited; attribution required).

## Scope
- **Included:** national statutes in force: 法律 <!--v:type:法律-->2,103<!--/v--> · 政令 <!--v:type:政令-->2,315<!--/v--> · 府省令 <!--v:type:府省令-->4,108<!--/v--> · 規則 <!--v:type:規則-->410<!--/v--> ·
  勅令 <!--v:type:勅令-->66<!--/v--> · 憲法 <!--v:type:憲法-->1<!--/v--> = **<!--v:laws-->9,003<!--/v--> laws** (from <!--v:law_versions-->10,318<!--/v--> e-Gov law versions).
- **Excluded:** local ordinances (条例), case law (判例), 通達, the text of repealed laws and of
  amending acts (一部改正法), and treaties as nodes. Citations *to* these exist in the text but have
  no target node.

## Graph (full build)
| Nodes | count | | Edges | count |
|---|---:|---|---|---:|
| Law | <!--v:nodes.laws-->9,003<!--/v--> | | CONTAINS (tree) | <!--v:contains-->1,886,135<!--/v--> |
| Hierarchy (編章節款目) | <!--v:nodes.hierarchy-->26,751<!--/v--> | | CITES | <!--v:cites-->1,415,784<!--/v--> |
| Article | <!--v:nodes.articles-->244,054<!--/v--> | | DELEGATES_TO (政令で定める → law) | <!--v:delegates-->67,961<!--/v--> |
| Paragraph | <!--v:nodes.paragraphs-->506,229<!--/v--> | | REFERS_TO_ATTACHMENT | <!--v:attachment_refs-->37,581<!--/v--> |
| Item | <!--v:nodes.items-->517,920<!--/v--> | | AMENDS | <!--v:amends-->119<!--/v--> |
| 附則 article / paragraph | <!--v:nodes.suppl_articles-->241,363<!--/v--> / <!--v:nodes.suppl_paragraphs-->328,197<!--/v--> | | | |
| Attachment (別表・様式…) | <!--v:nodes.attachments-->21,621<!--/v--> | | | |

Node ids are stable and readable: `129AC0000000089_a709` (民法第七百九条), `…_a10-2_p3_i12-2`
(第十条の二第三項第十二号の二), `…_asup-sp1-2` (附則第二条), `…_at-style-1` (様式第一).
Article-less provisions sit under a synthetic article `0`.

## Released files (`/data`)
All on Hugging Face (one tag per snapshot). The GitHub repo has all but the two `.jsonl.gz` edge files.

| File | Rows | Notes |
|---|---:|---|
| `laws.csv` | <!--v:laws-->9,003<!--/v--> | v1 columns + `enforcement_date`, `next_enforcement_date`, `pending_versions` |
| `cites_edges.jsonl.gz` | <!--v:ext_edges-->638,781<!--/v--> | citations of a named law (<!--v:ext_cross-->543,727<!--/v--> to another law, <!--v:ext_self-->95,054<!--/v--> to the law's own amended version such as 新法), article-level, v1 fields + node ids |
| `cites_law_to_law.csv` | <!--v:pairs-->71,197<!--/v--> | distinct src_law → tgt_law pairs with counts |
| `cites_all_edges.jsonl.gz` | <!--v:all_edges-->1,521,445<!--/v--> | every CITES / DELEGATES_TO / REFERS_TO_ATTACHMENT / AMENDS edge |
| `pending_versions.csv` | <!--v:pending-->1,314<!--/v--> | upcoming amendments (<!--v:pending_laws-->724<!--/v--> laws) |
| `pending_breaks.csv` | <!--v:pb.open-->1,077<!--/v--> | current citations whose target becomes 削除 or disappears when a pending amendment takes effect, and the date; citations the citing law fixes in time are left out (e-Gov bundle <!--v:pb.snapshot-->2026-12-14<!--/v-->) |
| `pending_breaks_stats.json` | – | counts for `pending_breaks.csv` |

Counting: one edge per (source node, target node). v1 counted mentions (see CHANGELOG).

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
| `INTERNAL_PAT` | same-law `第N条` |
| `REFERENTIAL/前条`, `…/同項`, `…/前号`, … | relative references |
| `REFERENTIAL/前N項`, `…/前N条`, `…/前N号`, `…/前各項`, `…/前各条`, `…/前各号` | grouped references (`前二項`, `前三条`): one edge per provision, `raw` keeps the words of the text |
| `INTERNAL_PAT/amend_suppl` | `第N条` inside an amending law's 附則 (**low confidence 0.4**) |

### `fallback_level` — how deep the edge goes
| value | meaning |
|---|---|
| `exact` | the target is the provision the text names, at the depth it names |
| `item_to_paragraph`, `item_to_article` | the text names a 号, but the edge stops at the 項 or 条: no such item, or (`第N条第K号`) more than one paragraph has it |
| `paragraph_to_article` | the text names a 項 the target article does not have; the edge stops at the 条 |
| `law_only` | the law as a whole |

Edges whose citation names the pre-amendment text (「旧○○法第N条」, 「改正前の○○法」) carry
`version: "pre_amendment"` and confidence ≤ 0.7: the law is right, but only its current text is in the graph (<!--v:pre_amendment_edges-->12,966<!--/v--> edges).

## Quality
- **Integrity:** 11 validation checks pass: id format, CONTAINS is a tree, no dangling edges,
  body-text floors, deterministic hash.
- **Resolution rates** (targets outside the corpus excluded, reported separately):

  | | resolved / extracted | rate |
  |---|---:|---:|
  | same-law citations | <!--v:res.internal.k-->299,519<!--/v--> / <!--v:res.internal.n-->308,614<!--/v--> | <!--v:res.internal-->97.1%<!--/v--> |
  | cross-law citations | <!--v:res.external.k-->689,927<!--/v--> / <!--v:res.external.n-->844,058<!--/v--> | <!--v:res.external-->81.7%<!--/v--> |
  | relative references | <!--v:res.referential.k-->465,008<!--/v--> / <!--v:res.referential.n-->516,939<!--/v--> | <!--v:res.referential-->90.0%<!--/v--> |

- **Precision:** 98.8% (257 of 260 random edges, 95% interval 96.7–99.6) outside `amend_suppl`, read
  blind by three AI models (Claude). Not checked by human experts. `amend_suppl` edges are right about
  a third of the time (38 of 120).
- **Recall:** all 416 `第N条` and relative references in 200 random text chunks were extracted; 87%
  (79–94) of those whose target is in the graph link to the right provision. Details and limits:
  [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## Known limitations / biases
- Current law only; `pending_versions.csv` gives dates and amending laws, not the future text.
- `pending_breaks.csv` reads the future text only to see which provisions become 削除 or disappear;
  a target that keeps its number but changes content is not detected, and a listed citation may
  still be fixed before the date. Spot-check 20/20, one reader, not blind.
- Citations to repealed or amending acts, treaties, case law and 通達 have no target.
- Subitems (イ・ロ・ハ) are folded into their item; tables keep text but not structure.
- Citation density is highest in tax, finance and company law, and the retrieval benchmark is tax-only.
- DELEGATES_TO links to the delegated-to law, not to a specific article.

## License
Data: CC BY 4.0 (attribute e-Gov and this repo; NTA for `eval/v2/nta_gold.jsonl`). Code: Apache-2.0.
