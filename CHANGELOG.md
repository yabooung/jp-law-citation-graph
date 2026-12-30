# Changelog

## Web page, update 2 — 2026-12-31 (no new package version)

- 条文引用チェック now works on textbooks and articles, not only on rules and contracts:
  - It shows how many 「第○条」 have no law name (they are read as articles of the document itself and not checked), and lets the reader choose the law they belong to.
  - It reads the short form without 第 (「民法709条」, 「36条3項」).
- Fixed: an article of the 附則 whose number goes on from the main provisions (労働基準法第136条) was reported as not in the law in force. 88 laws have such articles.
- Fixed: 「同法」 after a law with a two-character name (民法, 刑法); lists broken across lines.
- Tried on 32 public documents, now including contract forms, a condominium code, guidelines, teaching material and encyclopedia articles: of 2,099 citations with a law name,
  18 were reported as not in the law in force. 8 old numbers, 1 wrong number, 6 "before" columns of comparison tables, 2 old numbers cited as such, 1 character misread from a PDF.
  In 12 explanatory texts, 1,067 articles without a law name were read with the law chosen; 4 were reported (2 old numbers, 1 about the past, 1 misreading). Compared with the law text by an AI model, not by a legal expert.

## Web page — 2026-12-31 (no new package version)

- **New page [条文引用チェック](https://yabooung.github.io/jp-law-citation-graph/check/)** (in Japanese, nothing to install). Paste a document that
  cites national laws: each cited 条・項・号 is looked up in the law in force and in the amendments that are promulgated but not yet in force
  (number gone, 「削除」, text changed, moved to another number). It also lists the laws that cite a given article. The text stays in the browser.
- Tried on 13 public documents (ordinances, university and company rules): of 822 citations of national laws, 6 were reported as not in the law in force.
  5 were old numbers left after an amendment, 1 was the "before" column of a comparison table. Read by an AI model, not by a legal expert.
- Not covered: a number that stays while its content was replaced by an earlier amendment, 附則, ordinances, notices and case law.
- `check/data/` is rebuilt by the monthly refresh (`tools/build_check_pending.py`, `tools/build_check_data.py`).

## v2.14.0 — 2026-12-30

**`jlawcite download --data DIR` now gets every release data file.** It left out the list of citations without an edge
(`unresolved_citations.jsonl.gz`, published the same day, see below) and `pending_breaks.csv`, and the counts of both, although its help said "all".

- With `--snapshot`, a file that did not exist yet in that snapshot is skipped with a message. A missing edge or law file is still an error.
- The graph, the search and the other commands are as before.

## Data — 2026-12-30: the citations without an edge (no new package version)

- **New file `unresolved_citations.jsonl.gz` on Hugging Face**: every citation the graph leaves without an edge, one line each, with the words, the
  text around them, the law it was read as pointing to (if any) and one of six reasons. The monthly refresh makes it with every snapshot, and
  `unresolved_stats.json` has the counts. Fields and reasons: `DATA_CARD.md`.
- The reasons are the program's own. An estimated 9.2% of these citations could have been linked; reports of such lines are welcome as issues.
- The graph itself is as before. `jlawcite download --data` gets the new file from v2.14.0 on.

## Evaluation data — 2026-12-30 (no new package version)

- **The blind check behind the 99.0% and 97.9% can now be recounted.** [`eval/blind/`](eval/blind/README.md) has all seven rounds: 4,385
  questions about single citations and 640 passages with 1,999 citations, what each of the three AI readers answered, the verdicts, and `score.py`,
  which gives the published figures from them. Rounds whose rules were dropped are included. The answers are still those of AI models, not of legal experts.
- **Corrected:** the README said that the citations without a link are published as a list. They are only counted in `release_stats.json`; a
  local build writes the list (`jlawcite build … --dump-unresolved`).

## v2.13.0 — 2026-12-29

**A question sentence is now ranked with the citation graph, as in the benchmark.** The README reported Recall@10 0.51
for "BM25 + 1-hop citation graph", but only `jlawcite eval` did that: `jlawcite search --nl` and the MCP tool
`search_statutes(natural=true)` ranked by BM25 alone. They now add the articles that the best matches cite. The data
does not change.

- **What a user of `search --nl` gets**, on the 1,186 NTA tax questions with the default options: a right article among the
  first 10 results for 600 questions (50.6%) instead of 341 (28.8%). 282 questions gain one and 23 lose it. The
  questions are all about tax; other fields have not been measured.
- **One row per article**, not per paragraph. A row says which results cite it (`← 引用元`, `cited_by` in JSON).
  `--law`, `--type` and `--section` hold for the cited articles too.
- **If you read the JSON of `search --nl`:** `score` is now larger for better rows (it was BM25, smaller for better).
  `--no-graph` gives the old output.
- New in the Python API: `SearchDB.search_question(...)`. `SearchDB.search(..., natural=True)` is as before.
- `jlawcite eval` calls `search_question`, so the benchmark measures what is shipped. Its figures are the same: the ranking
  is that of the earlier benchmark, with the same weights. Keyword search (without `--nl`) is as before.

## v2.12.1 — 2026-12-29

**Some links of v2.12.0 and earlier were marked surer than the links they rest on.** This version corrects their
`confidence`. No link is added, removed or moved.

- **`LEFTOVER/other_copy`** (v2.12.0) copies a link from another printing of the same 附則. 862 of its 1,600 links were copied from
  links with confidence 0.4 but carried 0.65. They now have 0.4, and so do four links listed after them. In the
  sample of v2.12.0, 37 of 45 such links were right (82%, 69–91), and 143 of 153 others (93%, 88–96); two sampled links are not in
  the published snapshot. The sample
  was split after it had been read, so take the two figures as a rough guide.
- **References back** (`同条第二項`, `同項`, a bare `第二項` or `第三号`) are right only if the citation they refer back to is.
  They now carry at most its confidence: 84,540 links, 2,712 of which fall below 0.7.
- With `confidence >= 0.7`, 97.7% of CITES remain. The 99.0% precision was measured on that group before this change, which takes
  2,712 of about two million links out of it.
- An unpublished run of the refresh workflow now keeps its data for five days, so a release can be compared with the last one first.

## v2.12.0 — 2026-12-29

One more look at the citations v2.11.0 left without an edge, now with the finished graph at hand. **Nothing that was
linked changes**: all 2,410,636 linked places of v2.11.0 are the same, and 5,176 are added, which makes 3,394 new CITES edges
(counted on the e-Gov bundle of 2026-12-10). On the published snapshot, 2026-12-28, CITES goes from 2,014,416 to 2,017,806.

- **New `extracted_from` values, `LEFTOVER/…`, all with confidence 0.65.** For example, in
  `第三十九条第二項の改正規定（「第五条」を…」` the 第五条 belongs to the law whose 第五条 that provision cites; the same 附則 printed
  in another law may have the link already. The kinds are listed in `DATA_CARD.md`.
- **Their accuracy: 91% (182 of 200, 95% interval 86.2–94.2).** The bar for a new rule is 95%. As decided before
  the sample was drawn, they are kept with a lower confidence, so `confidence >= 0.7` leaves all of them out. Above that
  line the graph is that of v2.11.0, with the same 99.0% precision; those edges are 97.8% of CITES.
- **Citations without an edge that could still be linked: 9.2%** (6.1–12.4), down from 14%. The bar was 10%.
- **These bars were measured seven times** while the rules were written, each time on a new sample; two versions that
  missed were thrown away. Every value is in `docs/METHODOLOGY.md`. Three AI models read the samples; no
  human expert has checked them.
- **Every edge now has a `confidence`.** `cites_all_edges.jsonl.gz` and the search index left it out where it was 1.0, on
  62% of CITES, so a plain `confidence >= 0.7` filter dropped them. In data from earlier versions, read a missing value as 1.0.
- **Retrieval benchmark**: every question ranks as in v2.11.0. The one question fewer than v2.10.0 in the top 10 (601 → 600)
  is within chance: nine questions are found by v2.10.0 only and eight by v2.11.0 only (McNemar p = 1.0).
- If you use every edge whatever its confidence, expect about one in eleven of the new ones to be wrong.

## v2.11.0 — 2026-12-29

The citations earlier versions left without an edge. They were read group by group, and a rule was added wherever
the text and the graph settle the target. Measured by building the same e-Gov bundle (2026-12-10, 9,002 laws,
as-of 2026-12-11) with v2.10.0 and with this version: **CITES 1,425,995 → 2,013,020**, `REFERS_TO_ATTACHMENT`
37,575 → 64,175, linked places in the text 1,558,908 → 2,320,280.

- **Accuracy**, read blind by three Claude models on samples not looked at before. **No human expert has checked
  this.** Edges with confidence ≥ 0.7 (98.0% of CITES): **99.0%** right (297 of 300, 95% interval 97.1–99.7).
  Recall: **97.9%** of the citations whose target is in the graph link to the right provision (524 of 537,
  96.2–99.3); it was 87% in v2.9.0, or 76% counting bare `第N項`/`第N号`. Of the citations still
  without an edge, 14% (21 of 150) could have been linked; the bar was 10%. All bars, and what missed them, are in
  `docs/METHODOLOGY.md`.
- **New text.** Tables inside provisions (25,182 of them had been dropped) are part of the provision's text: a tab
  between cells, a newline between rows. Citations in tables (145,302 places), in 別表 and 様式 (61,525) and
  in enacting clauses (16,452, `version: "as_enacted"`, source is the Law node) are linked.
- **New kinds of citation.** Bare `第N項` (205,555 places) and `第N号` (105,223); citations inside `「…」` of a
  読み替え or of an amendment, read from the provision the quoted text stands in; the 附則 of amending acts
  (`平成十八年改正法附則第五条`), which are printed with the laws they amended.
- **Names.** Titles of more than 40 characters or with `、`, former titles, and short names, which now hold only where
  their definition says.
- **Wrong links corrected** (40,479 places removed or moved): `旧法`/`新法` alone always went to the citing law; a
  repealed act that shares its title with a current one (`所得税法（昭和二十二年法律第二十七号）`) went to the current
  one; `法別表第一` went to the citing law's own annex. About 0.05% of the links that had been right are
  lost.
- **If you filter:** `confidence >= 0.7` leaves out `amend_suppl` (0.4), `QUOTED_REF/as_quoted` (≤ 0.65) and `旧法`/`新法`
  without an article (0.65). New values of `extracted_from` are in `DATA_CARD.md`; new values of `version`
  (`as_enacted`) and new source node types of CITES (`Law`, `Attachment`) may need a look in your code.
- **A build takes about 20 minutes** instead of 5, and the text of provisions with tables is longer.
- **Retrieval benchmark** (same bundle): BM25 + graph Recall@10 0.5067 → 0.5059 (601 → 600 of 1,186
  questions), MRR@50 0.3591 → 0.3504. BM25 alone goes from 0.3052 to
  0.3111. More links do not improve this ranking, which adds a score for every citation of the same article; it
  was left as it is rather than tuned on the benchmark.
- `pending-breaks` lists 1,421 open breaks on that bundle instead of 1,091.
- Numbers in the docs that come from `/data` change with the next Hugging Face snapshot.

## v2.10.0 — 2026-12-28

Bare `第N条` in amending laws' 附則, the graph's least accurate rule. Measured by building the same e-Gov
bundle (2026-12-10, 9,002 laws, as-of 2026-12-11) with v2.9.0 and with this version: **CITES
1,492,704 → 1,425,995**. The graph is smaller because wrong links were removed.

- **What was wrong.** In an amending law's 附則, `第三条` can be an article of the law the 附則 is printed
  in, of the amending law itself, or of another law the same act amends. All of them were linked to the
  first, with confidence 0.4 (`INTERNAL_PAT/amend_suppl`), and about a third were right.
- **Links removed**: 69,975 citations of the amending law's own articles (`第一条の規定による改正後の…`,
  `第三条中○○法…の改正規定`, `第二条及び第三条の規定は…施行する`), 684 of another amended law's, and 179
  `同条`/`同項`/`同号` that depended on them. In a blind check 78 of 80 sampled removals were right; about
  0.2% of the links that had been right are lost.
- **New rule name `INTERNAL_PAT/amend_target`** (confidence 0.9): 19,777 citations whose wording points
  at this law (`第十四条の改正規定`, `改正後の第七条`). 54 of 60 sampled are right (90.0%, 95% interval
  79.9–95.3). **If you drop `INTERNAL_PAT/amend_suppl` or filter on confidence, decide whether to keep
  these**: they used to be in that group.
- **`INTERNAL_PAT/amend_suppl`** (confidence 0.4) now holds only the 24,832 citations whose wording does
  not settle it; 19 of 30 sampled are right (63%, 46–78).
- Read by three Claude models that did not see the rule's decision. **No human expert has checked
  this.** Everything else is unchanged; its precision was 98.8% in v2.9.0. See `docs/METHODOLOGY.md`.
- `release_stats.json`: `resolution_excluded.amending_law` now includes the amending laws' own articles
  cited bare in their 附則 and `resolution_excluded.amend_suppl` the other amended laws', so the first
  goes up and the second goes down. Resolution rates leave them out, as before.
- **Retrieval benchmark** (same bundle): BM25 + graph Recall@10 0.5067 as before, MRR@50 0.3590 → 0.3591.
  `pending-breaks` lists 1,091 open breaks, as before.
- Numbers in the docs that come from `/data` change with the next Hugging Face snapshot.

## v2.9.0 — 2026-12-26

Resolver fixes for errors found in the first blind check of precision and recall, and a corrected
precision figure. Measured by building the same e-Gov bundle (2026-12-10, 9,002 laws, as-of
2026-12-11) with v2.8.1 and with this version: **CITES 1,415,529 → 1,492,704**; edges that point at
their own source 8,497 → 1,548.

- **Precision was overstated.** Releases up to v2.8.1 said ≈99%, from the rule authors' own samples. A
  blind check of that version gives **96.5%** (251 of 260 random edges, 95% interval 93.6–98.2). This
  version, on a fresh sample, gives **98.8%** (257 of 260, 96.7–99.6). Both leave out `amend_suppl`
  edges (confidence 0.4), which are right about a third of the time (38 of 120; the docs said about
  40%). The readers were three Claude models that did not see the graph's answers; **no human expert
  has checked this**. On the same 366 citations v2.8.1 links 310 to the right provision and this
  version 323, none lost. Recall is measured for the first time. See `docs/METHODOLOGY.md`.
- **Grouped references**: `前二項`, `前三条`, `前二号`, `前各項` and the like were never extracted (about
  27,000 places). They now give one edge per provision (`REFERENTIAL/前N項`, `前N条`, `前N号`, `前各項`,
  `前各条`), at 24,663 places. When a provision meant is missing from the block (mostly excerpted
  附則), none is linked. 80 of 80 sampled are right.
- **Items cited without a paragraph**: `第三条第一号` stopped at the article and was marked `exact`. It
  now links to the item when only one paragraph has it (58,296 places). Edges that still stop above the
  cited provision say so with two new `fallback_level` values, `item_to_article` (2,888) and
  `item_to_paragraph` (5,623). **If you filter on `fallback_level == "exact"`, these are no longer
  included.**
- **`同項`/`同号` after a bare `第N項`** (`第一項の請求があつたときは…同項`) took the citing paragraph itself;
  they now take the bare paragraph (16,474 places), or have no target when it is unclear whose
  paragraph it is (1,265).
- **`前項の規定は、○○法第N条`**: the extractor read `前項` as part of the law's name. Both are linked now
  (6,838 places).
- **Links removed**: `前条`, `前項` and the like inside a `「…」` quotation (7,490 places; they are relative
  to where the quoted text goes) with the `同条`/`同項` that depend on them (675), and `同条` for an amending
  law's own article (1,039). 50 of 50 sampled had been wrong. The counts here and under grouped
  references are against an intermediate build that already had the other fixes in this list.
- **Resolution rate of relative references falls** (90.0% → 88.4% on that bundle) because these removed
  links count as unresolved. Same-law (97.1%) and cross-law (81.7% → 81.8%) rates hardly move.
- **Retrieval benchmark** (same bundle): BM25 + graph Recall@10 0.5051 → 0.5067, MRR@50 0.3576 → 0.3590;
  BM25 alone unchanged. `pending-breaks` lists 1,091 open breaks on that bundle instead of 1,077.
- Numbers in the docs that come from `/data` change with the next Hugging Face snapshot.

## v2.8.1 — 2026-12-15

`jlawcite mcp` keeps downloaded data current. Until now it downloaded a snapshot only when it found
no data, so a server set up once kept answering from that snapshot. The graph, the resolver (v3.5)
and the data are the same as in v2.8.0.

- At start, at most once a day, the server compares the latest snapshot on Hugging Face with the one
  it downloaded. A newer one is downloaded in the background into `~/.cache/jlawcite/next/` while the
  old data stays in use, and the next start moves it into place before anything opens it (an open
  SQLite file cannot be replaced on Windows, and the law graph is held in memory). The swap waits if
  another process still has the DB open.
- Left alone: a snapshot pinned with `jlawcite download --snapshot`, and data from `$JLAWCITE_DATA`,
  `$JLAWCITE_DB` or `./data`. `JLAWCITE_NO_UPDATE=1` turns the check off. With less than the DB's
  size plus 500 MB free, it reports the new snapshot instead of downloading it. Offline, it serves
  what is there.
- `download.stage_update` / `download.apply_staged` do the work; tests cover staging, the next-start
  swap, a pinned snapshot, an older staged snapshot and a DB in use.

## v2.8.0 — 2026-12-14

A new command, `jlawcite pending-breaks`, and the public source errata. The graph, the resolver
(v3.5) and the data snapshot (e-Gov 2026-12-11) are the same as in v2.7.0.

- **`jlawcite pending-breaks`**: current citations (本則 → 条・項・号) whose target becomes 「削除」 or
  disappears when a pending amendment takes effect, with the date and the amending law. A citation
  that the citing law's own pending amendment changes on or before that date is reported as
  `citing_amended` and left out by default (`--all` shows it). `--until YYYYMMDD` stops at a date.
  Each row says whether the citation sits inside a range, an exclusion list or a quotation. On the
  e-Gov bundle of 2026-12-10 (as-of 2026-12-11, 1,311 pending versions): 1,803 breaks, 726 fixed by the
  citing law in time, **1,077 open** (1,006 plain citations; 1,074 from another law; 200 citing laws,
  49 target laws). The largest groups are 高圧ガス保安法 ordinances (219, 2026-12-21) and 金融商品取引法
  (289 over two dates). Spot-check: 20 random open rows all genuine according to the data, and 8
  random `citing_amended` rows all correctly left out; one reader, not blind (Wilson 95% lower bound
  0.84 for 20/20). Released as `data/pending_breaks.csv` and `pending_breaks_stats.json`, regenerated
  by the monthly refresh.
- **Source errata** (`errata/`): citations in the current e-Gov text of provisions that read 削除,
  graded confirmed (4 findings, 18 citations), probable (45, 71) and excluded (12, 58, with the
  reason); 5,018 automatic candidates, mostly in 附則, are counted but not listed. "Confirmed" needs two
  readings and the deleting act's complete 附則 read without finding a saving clause; both readings
  were by the same developer working with an AI assistant. JSON + CSV, English and Japanese READMEs.
  `tools/check_errata.py` writes the CSV, enforces the grade rules (tested) and re-checks the entries
  against a bundle (`--verify`); the monthly refresh runs it and puts changes in the job summary.
  Grade scheme after [krlaw](https://github.com/CodeBBakGoSu/krlaw); no krlaw data is used.
- **Eval protocol**: a two-pass reading protocol with the grade definitions for the source errata,
  and the spot-check steps for pending breaks (`eval/EVAL_PROTOCOL.md`). CONTRIBUTING lists an
  independent reading of both as open tasks.
- **Docs: precision caveats.** The precision figures are now described as the rule authors' own
  check: one judge (the developer working with an AI assistant), not blind, sampled again after each
  fix, automatic checks that read the same markers as the resolver, and no measure of citations the
  extractor misses. README, DATA_CARD and the Korean docs still said 180 edges, five error classes
  and "checked by hand"; they now say 290 edges over 18 rules. The weighted figure for the current
  table is 98.7% (≈99%, was given as ≈98%); 94% with `amend_suppl`. The Korean remaining-error list
  dropped the law-number case fixed in v2.7.0.

## v2.7.0 — 2026-12-12

Resolver fixes for mistakes found while checking the 466 citations of 「削除」 (deleted) provisions
as possible errors in the e-Gov text. Measured by building the same e-Gov bundle (2026-12-10, 9,002
laws, as-of 2026-12-11) with v2.6.0 and with this version: **CITES 1,416,079 → 1,415,529**: 237
edges added, 787 removed, 414 moved to another target. Another 288 keep their target but now come
from a direct rule instead of `carry_fallback` (confidence 0.7 → 1.0). Other edge types unchanged.

- **Parentheticals that narrow another law's provision**, `INTERNAL_PAT/paren_carry`:
  in 「労働基準法第百十八条第一項（第六条及び第五十六条に係る部分に限る。）」 the bare 第六条 is 労働基準法's,
  not the citing law's. Only when the parenthetical's first clause ends in 限る/除く (nested
  parentheticals skipped). Bare 第N項/第N号, connectors and closed parentheticals may stand between
  the citation and the parenthetical (「…第八十一条第一号、第二号（第九条第一項…に限る。）」). The citing law
  keeps the article when it matches the cited item or paragraph more deeply. 「会社更生法第四十二条第二項
  （第三十一条において準用する場合を含む。）」 keeps the citing law: there the other law's article would
  be written 「同法第三十一条」. A first version that took every parenthetical was wrong more often than
  right for 準用 parentheticals (automatic check: 68 wrong, 39 right) and was narrowed before release.
  464 edges; 20 of 20 sampled right. 446 of them come from one list of disqualifying offences shared
  by seven National Public Safety Commission regulations. Of the other 18, 16 are right, 1 wrong
  (労働組合法 「（第八条に規定する場合を除く。）」 is its own 第八条) and 1 unclear.
- **人事院規則 by number and title**, `INTERNAL_PAT/rule_title`: 「人事院規則一一―八（職員の定年）第十条」,
  「規則一一―一〇（職員の降給）第五条」. The extractor's law names stop at the parenthesis; the rule's
  title is its number plus the parenthetical. 172 edges; 20 of 20 right.
- **A law number used as the name**, `INTERNAL_PAT/law_number`: 「昭和四十二年法律第百四号第一条の十五」,
  「法律第百五十五号附則第十条」. First a short name the citing law defines (以下「法律第百五十五号」という。),
  then the 法令番号. 142 edges; 20 of 20 right. When neither matches (usually an amending act not
  in the corpus) the citation counts as an unresolved law instead of the citing law's article.
- **More bare articles that are not the citing law's** (counted as an unresolved law): after a
  pre-1946 definition 「（以下令といふ。）」, a promulgation parenthetical without a number
  (「漁船特殊規則（昭和九年逓信・農林省令）第六条」), and a 人事院規則 number with a title that is not in
  the corpus.
- **A carried article whose target is 「削除」**: a 第N条 carried from 同法, a name defined in the
  citing law or bare 法/令, landing on a deleted provision, goes to the citing law when the citing
  law has that provision live (商標法 「…準用する同法第百三十二条第一項、…又は第七十五条第二項第四号」).
  Not after a full law name: old laws list another law's articles that were deleted later
  (「民法施行法第二条、第三条、…」), and a first version that ignored this was right in 3 of 33 moves.
  Not in an amending law's 附則, whose lists name articles as they were then. 5 citations.
- **Pre-1946 connectors 及ヒ and 並ヒニ** continue an enumeration.
- **Removed edges**: 673 own-law edges, all wrong: 577 after a law number of a law not in the corpus
  (「改正後の法律第五十一号附則第十五条」), 16 after an amending 人事院規則, 12 after 「といふ」, 11 after an
  unnumbered promulgation parenthetical, the rest mostly enumerations after such names. Also 92
  amending-law 附則 edges (confidence 0.4) of the same kinds, and 19 同条 whose antecedent was such a
  name.
- **Resolution rates**: same-law 96.8% → 97.1% (300,325 / 310,362 → 299,503 / 308,598); cross-law
  82.0% → 81.7% (689,095 / 840,852 → 689,781 / 843,886): citations that were wrongly the citing
  law's now count as cross-law, and some of them do not resolve. Relative unchanged (90.0%).
- Of the 35 resolver mistakes listed while checking the 「削除」 citations, 15 are fixed. The rest
  (同法 after a law named without an article, defined names in other forms, 同章-style divisions,
  long names cut short) are listed under remaining error types in docs/METHODOLOGY.md.
- **Release files**: `paren_carry`, `rule_title` and `law_number` edges go into `cites_edges.jsonl.gz`
  and `cites_law_to_law.csv` like `enum_carryover`.
- Retrieval benchmark on the same bundle: unchanged (BM25 Recall@10 0.3052; BM25+graph Recall@10
  0.5051, MRR@50 0.3576). `jlawcite validate` V01–V11 pass.
- The numbers in the docs change at the next monthly refresh: they are generated from `/data`, which
  this release does not rebuild.

## v2.6.0 — 2026-12-12

Resolver fixes for bare article numbers (第N条) whose law the old rules lost: enumerations broken by a
parenthetical, 読み替え text, unparsed law names, pre-1946 notation. Measured by building the same e-Gov
bundle (2026-12-10, 9,002 laws, as-of 2026-12-11) with v2.5.1 and with this version:
**CITES 1,411,898 → 1,416,079 (+0.3%)**: 13,750 edges added, 9,563 removed, 3,900 moved to another
target. Other edge types unchanged (AMENDS 118 → 119).

- **Enumerations continue past parentheticals.** In
  「法第百二十八条第一項（法第百二十九条第二項において準用する場合を含む。）、第百四十三条第一項」 the nearest
  earlier citation is inside the parenthetical, so the carry gave up and 第百四十三条 went to the citing
  law. The carry now looks further back, past citations inside closed parentheticals (up to 8 citations
  and 600 characters), and yields to the citing law when only the citing law has the cited paragraph or
  item exactly. Of 40 moved edges sampled, 34 are right (v2.5.1: 2).
- **Fallback to the law cited last in the sentence**, `INTERNAL_PAT/carry_fallback`, confidence 0.7:
  a bare 第N条 the citing law does not have goes to the law cited last in the same sentence, if that law
  has it. Most are 読み替え: 「同法第三百五十三条中「第三百四十九条第四項」とあるのは」 → 会社法第三百四十九条第四項.
  Inside a 読み替え quotation, citations outside the quotations come first. Not used in amending laws
  (titles with 改正する / 整備・整理に関する / 廃止する), for 「第N条の規定による改正」, or right after a law name
  that did not resolve. 2,804 edges; a fresh sample of 30 has 29 right.
- **Bare articles that are not the citing law's.**
  - 「この省令第三条」「この政令」「この法律」「本令」 are the citing law's own articles (338 unresolved
    citations resolve). Inside an amending law's 附則 they are the amending law's (`amending_law`), and
    「改正前のこの法律」 is `pre_amendment`.
  - A bare 第N条 right after a parenthetical with a 法令番号 or a definition
    (「…告示（平成十五年厚生労働省告示第百九十六号）第六十三条」, 「…法律（以下「整理法」という。）第二条」), or
    after 条約/協定/議定書, belongs to a law whose name did not resolve. It now counts as an unresolved law
    instead of linking to the citing law. The exceptions are a name before the parenthetical that is
    the citing law's own (or この法律), and parentheticals of 準用/適用/除く/限る/場合を含む. 2,188 edges
    removed; 14 of 14 sampled were wrong.
  - Node text joins table columns with a newline. When the text before the newline is not a law
    (「…従うべき基準⏎第六条の四」), the article is the citing law's own; 「改正前厚生年金保険法⏎第一条」 still
    cites that law.
  - A carried 第N条 followed by 「の規定による改正」 is the amending law's own article, not the
    enumeration's law.
- **Pre-1946 notation.** 乃至・及・及ビ・並ニ・又ハ・若ハ are enumeration connectors (10 of 10 sampled
  right). 「第四十九条ノ三」 is article 49-3 (3,408 places in the text), where it was read as 第四十九条;
  「第三条の一部」 is not a branch number. A subitem letter after 第N号 (「第二号ハ又は第二十八条」) does not
  break an enumeration.
- **`同法` outside a 「…」 quotation does not take a law named only inside it**, as for 同条 in v2.5.1.
  976 edges move; of 12 sampled, about 10 are right (v2.5.1: 0).
- **The same-law resolution rate goes up mostly because its denominator shrinks**: 302,953 / 325,590
  (93.0%) → 300,325 / 310,362 (96.8%). Citations that were never the citing law's leave it. About
  13,600 now resolve in another law (enumeration carryover +9,243, fallback 4,332 citations), and about
  7,100 count as citations of an unresolved law. Unresolved same-law citations fall from 22,637 to 10,037.
- **The cross-law rate goes down slightly**: 674,993 / 820,511 (82.3%) → 689,095 / 840,852 (82.0%).
  Wrong edges become unresolved: 「船員保険法第三十三条ノ十」 used to resolve to 第三十三条, but 33-10 is not
  in the current law. The bare articles of unparsed names above also count as unresolved.
- **Amending-law 附則 edges (confidence 0.4, outside the KPIs)**: resolved citations 157,432 → 151,199.
  Most removed edges pointed at the host law's article with the same number. Of 20 sampled removals,
  19 were wrong: articles of the amending law itself in 施行期日 lists, articles of a law defined in a
  parenthetical, 第N条ノM read as 第N条. One was probably right (the host law under its former name).
- **Release files**: `carry_fallback` edges go into `cites_edges.jsonl.gz` and `cites_law_to_law.csv`
  like `enum_carryover`. Before, the export would have kept them only in `cites_all_edges.jsonl.gz`.
- Retrieval benchmark on the same bundle: BM25 unchanged (Recall@10 0.3052); BM25+graph Recall@10
  unchanged (0.5051), MRR@50 0.3574 → 0.3576. `jlawcite validate` V01–V11 pass.
- The numbers in the docs change at the next monthly refresh: they are generated from `/data`, which
  this release does not rebuild.

## v2.5.1 — 2026-12-04

Resolver fixes found by checking 30 random edges of the 2026-12-01 snapshot against the e-Gov text
(26 correct, 2 wrong, 2 undecidable); both wrong edges are fixed here, together with the rule families
behind them. Measured by building the 2026-09-27 snapshot with v2.5.0 and with this version:
**CITES 1,418,223 → 1,403,760 (−1.0%)**: 22,282 edges removed, 7,819 added. Other edge types unchanged.

- **`同条`/`同項`/`同号` after a citation of a law outside the corpus have no target.** In
  「旧法第二条第一項…同条第二項」 or 「○○法の一部を改正する法律（…）附則第三条…同条」 the antecedent was not
  recorded, so the token fell back to the citing article itself. The antecedent is now kept; when it is
  out of scope (`pre_amendment`, `amending_law`) the follow-up is excluded from the resolution rate like
  the antecedent, otherwise it counts as unresolved.
- **`同項` takes the nearest citation that names a paragraph** (「第三条第二項…第五条…同項」 → 第三条第二項).
  Before, a paragraph-less citation in between sent it to the citing paragraph.
- **Citations quoted in a 読み替え are not antecedents.** In 「第五条第一項中「第三条第二項」とあるのは…と、
  同条第二項中」 the 同条 is 第五条, not the quoted 第三条. A token inside the same quotation still sees them.
- **Law tokens inside longer words are not references**: `旧法令`/`新法令`, `旧法人`/`新法人`/`共同法人`,
  `旧法定…`, `同法務局`, `旧令による共済組合等…`/`旧令特別措置法`, `同条約`/`同条例`. The excluded following
  characters were chosen from a corpus count (新法+令 1,247, 新法+人 1,231, 旧法+人 1,085, 旧法+令 772,
  共同法人 313, 同条+約 120).
- Edges by rule, v2.5.0 → v2.5.1 on that snapshot: removed 同条 12,176 · 同項 8,857 · 旧法 701 · 新法 343 ·
  旧令 132 · 同法 73; added 同条 5,254 · 同項 2,565. Random samples were read against the text at
  each step: 78 removed edges, all wrong; of 24 added edges in the final diff, 22 correct, 1 unclear and
  1 wrong. The wrong one is a known remaining error: `同項` after a bare 「第N項」 of the same article falls
  back to the citing paragraph (bare paragraphs are not extracted; before, it took a quoted citation).
- **The relative-reference rate goes down, because wrong edges used to count as resolved**: 486,940 /
  527,858 (92.2%) → 461,909 / 514,120 (89.8%); 6,275 + 4,788 follow-ups move to the excluded
  `pre_amendment` / `amending_law` counts in `release_stats.json`. The numbers in the docs change at the
  next monthly refresh (they are generated from `/data`, which this release does not rebuild).
- Retrieval benchmark on the same snapshot: BM25 unchanged (Recall@10 0.3052); BM25+graph Recall@10
  0.5059 → 0.5042, MRR@50 0.3593 → 0.3564 — inside the regression gate (−0.02). `jlawcite validate`
  V01–V11 pass.
- Hugging Face snapshots up to 2026-12-01 were built with v2.5.0; the next published snapshot uses the fix.
- Monthly refresh: **the Hugging Face token is checked first** (`tools/check_hf_token.py`: valid, can
  read the dataset repo, has write access) — on 2026-11-01 and 11-03 the run failed with an expired token
  only after the full build. The schedule moves off the top of the hour (18:17 UTC; the 12-01 run started
  21 hours late), and the full test suite runs before the commit to `main`, since commits made by the
  workflow do not trigger `tests`.
- `dist/` and `build/` are ignored.

Also in this release (on `main` since 2026-10-21):

- **The two `.jsonl.gz` edge files are on Hugging Face only** (`jlawcite download --data DIR`, or the
  dataset's `data/`, tagged per snapshot). Git stores a compressed file in full on every change, so
  committing them monthly added ~28 MB to the history each time; the CSVs and `release_stats.json` stay
  in the repo (they are stored as diffs, a few KB a month). `release_stats.json` gains `article_links`
  and `pre_amendment_edges`, so the docs are rendered without the edge files.
- **`/data` follows the monthly refresh.** After each real Hugging Face publish, the workflow commits
  the same build's `/data`, `eval/v2/nta_retrieval_results.json` and `explorer.html` to `main`, so the
  repo and the latest snapshot tag no longer drift apart (before, `/data` changed only on code releases).
  The regression gate therefore compares each month with the previous published one.
- **Doc numbers are generated.** `tools/render_docs.py` fills every count, rate and date in the READMEs,
  DATA_CARD, DATA_LICENSE, METHODOLOGY and CITATION.cff from `/data` and the benchmark results
  (`<!--v:KEY-->` markers); `tests/test_render_docs.py` fails when a doc is out of date. This corrected
  numbers left over from v3.2: same-law resolution 92.9% → 93.0% (301,863 / 324,412), the cross-law and
  relative-reference counts, citations inside amending-law 附則 295,023 → 294,990, and the
  `pre_amendment` edge count 16,311 → 13,034 (the edges in `/data` that carry `version: "pre_amendment"`;
  16,311 was a pipeline counter). Also the release badge and BibTeX version (2.3.0 → 2.5.0).
- `release_stats.json` adds `nodes` (by type), `resolution` (resolved / extracted), `resolution_excluded`
  and `egov_law_versions`. gzip files are written with a fixed header time, so the same build gives the
  same bytes.

## v2.5.0 — 2026-10-20

- **Extraction fix: articles in parentheses after another law's 編・章・節・款・目.** In
  「行政手続法第二章（申請に対する処分）（第八条（理由の提示）を除く。）」 the 第八条 is 行政手続法's, but it
  was resolved to the citing law's own 第八条. Such a 第N条 (and the 「、」 list that follows it, also after
  「及び第三章（…）（」) now carries the law of the division reference (`extracted_from`
  `INTERNAL_PAT/division_carry`, `via` `division_carry` in `cites_edges`). On the 2026-09-27 snapshot:
  **962 edges added** (284 division_carry, 676 list carry-over, 2 同条) and **387 wrong same-law edges removed**;
  20 random changed edges checked against the text, all correct. Example: laws citing 行政手続法第8条 3 → 7.
- `/data` rebuilt from the same snapshot: CITES 1,417,648 → 1,418,223, citations of another law
  526,919 → 527,879, law→law pairs 70,577 → 70,600; `laws.csv` and `pending_versions.csv` unchanged.
  The retrieval benchmark is unchanged (BM25+graph Recall@10 0.5059).
- Hugging Face snapshots published before this release (2026-09-27 … 2026-10-03) were built with the old
  extraction; the next published snapshot uses the fix.
- Monthly refresh: a **regression gate** (`tools/regression_gate.py`) now runs after the retrieval benchmark and
  stops the publish if the new snapshot is clearly worse than the release in this repo (Recall@10 −0.02,
  citation edges −3%, delegation edges −5%, laws −2%, …; increases never fail). The table goes to the job
  summary; `workflow_dispatch skip_gate=true` overrides once.

## v2.4.1 — 2026-10-09

- The Hugging Face dataset moved to **`yabooung/jp-law-citation-graph`** (account renamed). `jlawcite download`,
  `jlawcite mcp` and `tools/publish_hf.py` now default to the new id. The old id still redirects, so earlier
  versions keep working; set `JLAWCITE_HF_REPO` to override. Data and code are otherwise unchanged.

## v2.4.0 — 2026-10-01

- **Removed `jlawcite.nta_processor` and `jlawcite.citation.parse_kankeihrei`** (the NTA resolver used
  until 2.2). It kept only the first citation of each 関係法令 line and attached 施行令 articles to the
  parent act. Use `jlawcite.pipeline.resolve_gold` (`parse_refs`, `resolve_case`), which has produced
  `eval/v2/nta_gold.jsonl` since 2.3.0. The graph, the search index and the benchmark numbers are unchanged.
- `tools/publish_hf.py` also uploads the NTA gold (`eval/nta_gold.jsonl`, the `nta_retrieval` config;
  `--gold`, default `eval/v2/nta_gold.jsonl`), so the monthly refresh keeps it in sync with the repo.

## v2.3.0 — 2026-09-30

- **NTA benchmark gold rebuilt** (`eval/v2/nta_gold.jsonl`): 質疑応答事例 re-collected on 2026-09-29
  (1,598 cases; 1,186 with article-level answers, was 1,700 / 1,170). NTA ids are not stable (70 ids
  now point to a different question), so queries and answers come from one collection. The new resolver
  reads every article in a 「、」 list (the old one kept only the first per line), attaches 施行令 articles
  to the 施行令 rather than the parent act, and parses full-width 枝番 (「第22条の２」 → a22-2).
  Recall@10 on the 2026-09-27 snapshot: BM25 0.244 → 0.305, BM25+graph 0.459 → 0.506. The old gold
  gives identical numbers on the same DB, so the change comes from the gold alone.
- **`resolve_gold` rewritten** with that resolver. It reads a one-line-per-case JSONL collection and
  reproduces `eval/v2/nta_gold.jsonl` byte for byte from the 2026-09-29 collection. `nta_processor`
  (the old resolver) is no longer used by the pipeline.

## v2.2.0 — 2026-09-29

- **MCP server in the package**: `jlawcite mcp` (extra `[mcp]`). One line for Claude Code:
  `claude mcp add jlawcite -- uvx --from "jlawcite[mcp]" jlawcite mcp`. With no data present it
  downloads the latest snapshot in the background on first start. `mcp/server.py` is now a shim.
- **Lighter download**: the search DB is shipped packed (no chunk table / FTS index, xz):
  **~115 MB instead of ~680 MB**. `jlawcite download` rebuilds the dropped tables locally
  (~1 min; identical chunks and search results) and also saves laws.csv, cites_law_to_law.csv and
  pending_versions.csv next to the DB. Snapshots published before this keep the gzip layout and
  still download.
- `tools/publish_hf.py --force` (and the workflow's `force` input) republishes a snapshot.

## v2.1.0 — 2026-09-29

- **`jlawcite download`** fetches the prebuilt search DB (gzip, ~680 MB; sha256-checked) from the
  Hugging Face dataset into `~/.cache/jlawcite/`, so `pip install jlawcite` works without a local
  build. `--snapshot YYYY-MM-DD` pins a snapshot, `--list` shows them, `--data DIR` adds the release files.
- **Monthly refresh.** A scheduled workflow rebuilds from the latest e-Gov bulk download, validates,
  and publishes data, index and benchmark results to Hugging Face, tagged with the e-Gov snapshot date.
  The data files in this git repo change only with code releases.
- The default search DB is `$JLAWCITE_DB`, else `data/search/jp_search.sqlite`, else the download cache.

## v2.0.0 — 2026-09-29 (e-Gov snapshot 2026-09-27)

v2 replaces the v1 pipeline with a structure-level graph builder, adds an embedding-free
search index and a retrieval benchmark, and measures precision per resolution rule.

### Data
- **Snapshot** e-Gov 2026-09-27 (10,648 law versions → 8,998 laws). Each law is taken at the
  version **in force on the as-of date** (2026-09-29). The 1,649 upcoming amendments (841 laws)
  are listed in `data/pending_versions.csv`, and `laws.csv` gains `enforcement_date`,
  `next_enforcement_date` and `pending_versions`.
- **Structure-level graph.** The full build has 1.89M nodes: Law, Hierarchy, Article, Paragraph,
  Item, 附則 articles and paragraphs, and Attachment. Its edges are CITES (incl. same-law
  references and 前条/同項/前号 …), DELEGATES_TO, REFERS_TO_ATTACHMENT and AMENDS.
  `data/cites_all_edges.jsonl.gz` ships every edge; the node file is a release asset.
- **`cites_edges.jsonl.gz` keeps the v1 fields** and adds `src_node`, `tgt_node`, `src_section`,
  `fallback_level`. **Counting changed:** v1 wrote one line per citation *mention*, so the same
  article pair repeated. Its 1,212,708 lines are 173,844 distinct (src law, src article,
  tgt law, tgt article) links. v2 writes one edge per (source node, target node): 621,623 edges,
  453,390 distinct article-level links (**×2.6** over v1).
- **Law→law pairs** 55,651 → **70,577**. Hubs: 地方自治法 cited by 1,250 laws (v1: 1,220),
  個人情報保護法 by 111 (v1: 110).

### Pipeline fixes that change the data
- Article-less 本則 / 附則 (paragraphs directly under the provision) were dropped. 865 laws had no
  body text and about 60% of 附則 blocks were lost. They now sit under a synthetic article `0`.
- Branch numbers (第一章の二, 第十二号の二) collided with their base number and dropped whole
  subtrees; they are kept as `1-2` / `12-2`.
- Inline markup (Ruby, Sup, Sub, ArithFormula, QuoteStruct) truncated about 54k sentences
  (about 1.4M characters). Full text is now kept, and ruby readings are dropped.
- Attachments get kind-aware ids (`at-1` 別表, `at-style-1` 様式, …), kanji and full-width
  numbers are read, and 21,550 attachments are kept (2,483 before).

### Resolution
- Bare 法/令 and 同法/新法/旧法 tokens are handled outside the law-name pattern. In v1, 「法第十条」 in
  a 施行令 could land on the 施行令's own 第十条.
- Per-law abbreviation definitions (以下「法」という。, 16.8k) and official short names
  (LawTitle@Abbrev, 3.2k) are used.
- Enumeration carryover (「会社法第十条、第十一条」), scoped 本則 / 附則 lookup, 同条/同項/同号 bound
  to the preceding citation, and 前号/次号/前各号 are added.
- The v1 boundary guard (no 失業保険法 → 保険法 collapse) and the mined standard abbreviations
  are carried over.
- Citations naming pre-amendment text (「旧○○法」「改正前の○○法」) keep their edge to the current
  law but carry `version: "pre_amendment"` and confidence ≤ 0.7 (16,311 edges).
- Citations inside amending-law 附則 blocks are flagged (`INTERNAL_PAT/amend_suppl`,
  confidence 0.4) and kept out of the KPIs.

### New
- `jlawcite` CLI: `fetch`, `build`, `validate`, `export`, `index`, `search`, `get`, `refs`, `law`,
  `pending`, `eval`.
- Search index (SQLite FTS5 trigram): `jlawcite get 民法第七百九条`, BM25 keyword and
  natural-language search, and citation-graph navigation.
- Retrieval benchmark on 1,170 NTA 質疑応答事例 questions (`eval/v2/`).
- MCP server: `pending_amendments`, `get_provision` and `search_statutes` are added.
- Precision measured per resolution rule (180 hand-checked edges); see `docs/METHODOLOGY.md`.
- 177 tests, including an end-to-end two-law mini corpus.

### Compatibility
- `laws.csv`, `cites_law_to_law.csv` and `cites_edges.jsonl.gz` keep their v1 columns. New columns
  are appended.
- `from jlawcite import citation, resolver, parser` still works. `src/build_graph.py`,
  `src/fetch_egov.py` and `src/mine_abbreviations.py` are replaced by `jlawcite fetch` /
  `jlawcite build`. The mined abbreviations are merged into `src/jlawcite/jp_law_aliases.json`.
- The core now needs `pydantic` and `tqdm` (`pip install -e .`). v1 was standard-library only.

## v1.0.0 — 2026-06-26 (e-Gov snapshot 2026-06-23)
First release: the law→law external citation graph (8,980 laws), the `jlawcite` resolver,
explorer, MCP server and evaluation protocol.
