# The blind check of December 2026: questions, answers and verdicts

The precision of 99.0% and the recall of 97.9% in the main README come from the files in this folder. They hold every
question that was asked, what each reader answered, and how the graph was scored against it, so the figures can be
recounted and single verdicts can be disputed.

> **The answers were given by AI models, not by legal experts.** Three Claude models read the sentences without seeing the graph's
> answer, and what two of them agree on counts as right. The rules of the graph were written with an assistant from the
> same model family, so a misreading they share does not show up here.

```bash
python eval/blind/score.py        # recount every round (no install needed, Python 3.11+)
python eval/blind/score.py r3     # the round with the two main figures
```

## Files

| File | Content |
|---|---|
| `links.jsonl` | 4,385 questions about one citation each: is this link right, could this citation have been linked? |
| `chunks.jsonl` | 640 random passages with the 1,999 citations found in them, for recall |
| `rounds.json` | for each round: the random seed, how many links or passages each sample was drawn from |
| `INSTRUCTIONS.md`, `INSTRUCTIONS.ko.md` | what the readers were told (translation and the Korean original) |
| `score.py` | recounts the figures from the files above |

## How it was done
1. The rules were frozen, then a random sample was drawn from places that had not been read while the rules were being written.
2. Reader A (Claude Sonnet 5.6) and reader B (Claude Haiku 5.5) each read everything on their own. They had the sentence and
   the texts of the laws, not the graph's answer, nor which sample a question belonged to.
3. Where A and B differed, reader C (Claude Opus 5.6) read the question too, without being shown their answers.
4. The answer that two readers share is the right one (`gold`). If all three differ, `agreement` is `none` and the link counts as wrong.
5. What was read in one round could be used to improve the rules for the next, which was measured on a new sample.
   The exception is the unresolved citations of round 6, which were not looked at again.

| Round | What was measured | Outcome |
|---|---|---|
| `r1` | first version of the new rules | several groups under the bar; rules fixed |
| `r2` | the same, with tables, annexes and enacting clauses added | three groups under the bar; rules fixed |
| `r3` | **the two main figures**, and the new or changed groups | one rule dropped, two groups measured again |
| `r3b` | links of v2.10.0 that were lost, with a corrected sample | within the bar |
| `r4`, `r4b` | the groups changed since `r3`; lost links again | released as v2.11.0, with the confidence of two groups lowered |
| `r5` | more rules for citations left without a link | 61% right: that version was dropped |
| `r6` | a last stage that adds links (`LEFTOVER`) | 88% right: that version was dropped, the stage narrowed |
| `r7` | the narrowed stage | 91% right: released as v2.12.0 with confidence 0.65 |

The bars set beforehand, and what each figure does and does not show, are in
[docs/METHODOLOGY.md](../../docs/METHODOLOGY.md#blind-check-of-precision-and-recall-v2110-and-v2120-2026-12-29).

## Fields

**Both files**

| Field | Meaning |
|---|---|
| `id`, `round` | `r3-P001` is question P001 of round 3 |
| `source` | node of the provision that holds the text (the id format is explained in [docs/ko/GRAPH_SCHEMA.md](../../docs/ko/GRAPH_SCHEMA.md)) |
| `law_id`, `law_title` | the citing law |
| `section`, `amending_act_num` | `main`, `original_suppl` (附則 from when the law was made) or `amending_suppl` (附則 of an amending act, with that act's date and number) |
| `text` | the passage as the readers saw it; `…` marks where it was cut |
| `text_before`, `table_lead`, `table_first_row` | context shown with it |
| `laws_with_the_same_suppl` | other laws that carry the 附則 of the same amending act, as listed to the readers from round 4 on (`…`: the list was cut) |
| `readers` | the answers of A, B and, where asked, C |

An answer has `law` (`this law`, `the amending act`, `unknown`, `not a citation`, or a title), `part`, `article`, `paragraph`, `item` (or
`annex`), and `old` (true: the text before an amendment). `"3~4"` is a range, `"56-2"` is 第五十六条の二.

**`gold`** is the answer that counts, with two fields added: `nodes`, the provisions in the graph that it refers to (all members of a range; the next
larger unit if the item or paragraph is not in the graph), and `in_graph`, true if it is a provision, not a whole law, that the graph holds.
The ids are those of the graph built from the e-Gov bundle of 2026-12-10. Laws change, so some may be missing from a later snapshot.

**`links.jsonl`**

| Field | Meaning |
|---|---|
| `kind` | `link`: a link of the graph. `unresolved`: a citation it left without one. `lost`: a link of the previous version that is gone. `annex_link`, `annex_unresolved`: the same for 別表 and 様式 |
| `sample` | the group it was drawn from. `random_edges` is drawn from all links with confidence ≥ 0.7; most others are one rule or a few |
| `citation` | the cited words; in `text` they are marked ⟦ ⟧, sometimes only from the article number on |
| `graph` | the link that was judged: `target`, `rule`, and the `confidence` it had when the sample was drawn |
| `agreement` | `a_and_b`, `two_of_three` or `none` |
| `verdict`, `right` | see below |
| `linkable` | for citations without a link: true if two readers name a provision that is in the graph |
| `lost` | for `lost`: true if the old link was right and the new version has no right link there. Here a question on which all three differ counts as lost |

**`chunks.jsonl`**: `citations` lists what at least two readers found, or both if they agreed. `at` gives the place in `text`, `bare` is true for a 第N項 or 第N号
with no article, `quoted` for one inside the 「」 of a 読み替え or amending clause, and `graph` has the targets and rules of the links at that place.
`zone` is how the passages were drawn: `main` (main provisions and original 附則), `amending_suppl`, `tables_and_annexes`, and `no_citation_pattern`.

## When a link counts as right

| `verdict` | |
|---|---|
| `right` | the target is the provision the readers name, or one of the range they name |
| `right_marked_broader` | it stops at the article or paragraph, and says so in `fallback_level`. Counted as right |
| `right_broader` | it stops there without saying so. Counted as right (3 links) |
| `wrong_law`, `wrong_suppl`, `wrong_article`, `wrong_paragraph`, `wrong_item`, `wrong_annex`, `not_a_citation` | what is wrong first, from law down to item. Counted as wrong |
| `no_edge` | passages only: the graph has no link there |

- The 附則 of an amending act is printed in every law it amended. All printings count as the same provision, so a link can be right though its target
  is in another law than the `nodes` listed. That happens in 6 of the `lost` rows.
- Titles are compared with the current title, former titles and common abbreviations. A hand-made table maps about 50 further old titles to current laws. It was
  extended after the answers had been read, by looking at titles and law numbers only, not at the graph's links.

## Known problems
- **The `lost_links` samples of `r1`, `r2` and `r3` were drawn wrongly**: places in the old text were compared with a new text that had shifted. Do not use
  them. `r3b` and `r4b` replace them.
- **One verdict of round 6 changed after a fault in the scoring program was fixed** (`r6-P047`, a law number written in a shortened form). The figure used for the decision was
  140 of 160; the files give 141.
- **Readers make mistakes.** On checking the source, seven links scored as wrong turned out to be right: `r3-P054`, `r3-P214`, `r3-P242`, `r3-P274`, `r2-P137`, `r2-P744` and
  `r2-P899`. The verdicts were left as the readers gave them. Links scored as right were not checked again in the same way.
- **The same sentence is printed in many laws**, so some questions are near copies of each other. The intervals treat them as independent and are
  narrower than they should be.
- **Left out here**: the readers' short remarks, which are mostly in Korean, and the law texts they could search (2.5 GB, from the e-Gov bundle of 2026-12-10).

## Using it to test another tool
- Use `chunks.jsonl`. Its passages were drawn from the whole corpus (except provisions read while the rules were written), whatever links the graph had there. The samples in `links.jsonl` start from this graph's links.
- Leave out citations with `agreement` `none`. For recall as reported here, also leave out those with `in_graph` false.
- A target is right if it is in `gold.nodes`. Weight by `chunk_population` in `rounds.json`, as `score.py` does, or report each `zone` on its own.
- **It is not a fair test for `jlawcite` from v2.11.0 on**, because the rules were improved with what earlier rounds showed.

Corrections are welcome: open an issue with the question's `id` and the text that shows what the citation refers to. Answers from people who know Japanese law would be worth
more than anything in this folder ([protocol](../EVAL_PROTOCOL.md)).

## License
CC BY 4.0, like the other data ([DATA_LICENSE.md](../../DATA_LICENSE.md)). The passages are from e-Gov 法令データ. This is not legal advice.
