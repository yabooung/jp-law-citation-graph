# Evaluation protocol — turning preliminary figures into validated measurements

`docs/METHODOLOGY.md` reports precision and recall from a blind check **read by AI models** (December 2026).
Its questions, answers and verdicts are in [`blind/`](blind/README.md).
This is the protocol to upgrade them to validated, review-grade measurements. It requires **human
annotation** (the one thing the pipeline cannot self-supply).

## A. Precision — blind multi-annotator + κ
Goal: independent confirmation, free of confirmation bias.
1. ≥2 annotators label `precision_sample.csv` (50 edges × 8 resolution paths = 400) **blind** — i.e.
   *without* seeing the system's proposed verdict. (Use a labeling UI that hides the system label.)
   For each edge mark **O** (resolved law is correct) / **X** (wrong) / **?** (unsure).
2. Run `python compute_kappa.py <annotatorA.csv> <annotatorB.csv>` → inter-annotator agreement + Cohen's κ.
   κ ≥ 0.8 indicates reliable labels.
3. Run `python aggregate_precision.py` → per-path precision with Wilson CIs.
> Reports a *measured* precision with a confidence interval, replacing "0 confirmed errors."

## B. Recall — larger labeled gold
Goal: replace the n=32 estimate with a tight interval.
1. A human labels `recall_gold_sample.csv` (300 chunks, 附則-oversampled). For each chunk, read the
   text and mark, in `missed_count` / `missed_notes`, any **external** (law-to-law, article-level)
   citation the system did **not** capture (column `system_found`). Intra-law (same-law) references
   are out of scope, matching prior work.
2. Recall = found / (found + missed), with a Wilson CI over the (now larger) sample, broken down by
   section (main vs 附則).
> Replaces the §5 "~85–90% estimate" with a measured recall + CI.

## C. What "passing" looks like
- Precision: measured value + κ ≥ 0.8 + Wilson CI (not "0 confirmed errors").
- Recall: measured value + CI on ≥300 chunks (not n=32).
- Both reported per resolution path / section, with the out-of-scope (OOS) denominator stated.

Files: `precision_sample.csv`, `recall_gold_sample.csv`, `compute_kappa.py`, `aggregate_precision.py`.


## v2 additions (`eval/v2/`)
- `nta_gold.jsonl`: 1,598 NTA 質疑応答事例 cases (collected 2026-09-29), 1,186 with article-level answers. It serves as the
  retrieval benchmark (`jlawcite eval` → `nta_retrieval_results.json`).
- `precision_template_v2.csv`: 20 random edges per resolution rule from the v2 graph, with source
  context, for the blind precision round described in §A. Label column `label_O_X` is empty.
  The preliminary v2 figures in `docs/METHODOLOGY.md` came from a non-blind check during development.
- The v1 files (`precision_sample.csv`, `recall_gold_sample.csv`) refer to the v1 graph.

## Source errata: two-pass reading
For [`errata/source_errata.json`](../errata/README.md): citations of provisions that read 削除 or no
longer exist. The same steps serve the planned blind multi-annotator round.

**Grades.**

| Grade | Rule |
|---|---|
| confirmed | Two readings agree on steps 1–3 below; the deleting act is identified; its complete 附則 (or the act's full text in the 官報) has no clause keeping the provision in force. |
| probable | At least one reading agrees on steps 1–3, but the saving check (step 4) is incomplete: deleting act unknown, 附則 only an excerpt on e-Gov, or a saving clause that may cover it. |
| candidate | Found by the automatic check only, not read. |
| excluded | A reading found it is not a source problem (resolver error, staggered commencement, text says it means the old version). Kept with the reason. |

**One reading** (per row, from the e-Gov XML of the current version, never from our parsed text):
1. The citing provision contains the citation as recorded. Copy a minimal quote (one sentence or less).
2. Read in context, the citation refers to the recorded target law and provision: it is not inside a
   quoted 読み替え phrase, not a 同法 that belongs to another law, not the end of a range or an
   exclusion list, and not marked as old text (改正前の, 旧, 新, 改正後の).
3. The target reads 削除, lies inside a deleted range (「第X条から第Y条まで　削除」), or is absent.
4. Saving check. Find the deleting act in the e-Gov API v2 revision history
   (`https://laws.e-gov.go.jp/api/2/law_revisions/{law_id}`; walk back until the provision is not
   削除: the act of the revision after that one deleted it). `tools/check_errata.py --verify` prints
   the 附則 block once the act is recorded). In the cited law's XML, read that act's
   `SupplProvision`. `Extract="true"` means e-Gov carries only an excerpt (抄): the check is then
   incomplete unless the act's full text was read in the 官報 (record where). Look for clauses that
   keep the old provision in force (なお従前の例による, なおその効力を有する, 「旧…第N条」).

**Two passes.**
- Pass A and pass B are done by different readers. Pass B gets only the row (citing provision,
  citation, target) and the XML, not pass A's verdict or notes.
- Each pass records a verdict per row (stale reference yes / no / unsure) and, for "no", the reason.
- Disagreements are settled with the XML open; both first verdicts are kept. Report first-pass
  agreement as a raw percentage and Cohen's κ over yes/no.
- Each pass goes into the entry's `reviews` (pass, date, what was read). Readers are named only if
  they want credit.
- A finding that a later reading rejects moves to `excluded` with the reason; it is not deleted.

**What this measures.** It checks the findings that are listed. It says nothing about recall:
candidates come only from citations the resolver linked to a 削除 provision. Measuring recall would
need a random sample of all citations read for stale targets, including citations the resolver left
unresolved.

**Status (2026-12-14).** Pass 1 (2026-12-12) and pass 2 (2026-12-14) were done by the same developer
working with an AI assistant: neither blind nor independent. The 4 confirmed findings meet steps 1–4
twice, but not the different-readers rule above. An independent pass over the confirmed and probable
findings is the open task.

## Pending breaks: spot-check
For `data/pending_breaks.csv` (`jlawcite pending-breaks`): current citations whose target becomes
削除 or disappears when a pending amendment takes effect.

1. Draw n `open` rows at random with a fixed, recorded seed.
2. For each row, from the e-Gov XML: (a) the citing provision contains the citation and, read in
   context, refers to the target; (b) the target exists in the current version; (c) in the pending
   version named by `amend_law_num` and `break_date`, the target reads 削除 or is absent;
   (d) no version of the citing law in force on or before `break_date` changes the citation.
3. Report k/n with a Wilson interval, the bundle date, and who read it.

A row that passes is a genuine break according to the published data, not a prediction: the citing
law may still be amended before the date. The same steps on `citing_amended` rows (`--all`) check the
exclusions.

**Status (2026-12-14).** 20/20 open rows passed (seed 20261214, e-Gov bundle 2026-12-10; Wilson 95%
lower bound 0.84) and 8/8 sampled `citing_amended` rows were correctly excluded (seed 7). One reader
(the developer with an AI assistant), not blind.
