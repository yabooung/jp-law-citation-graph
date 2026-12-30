# Contributing to JLaw-CiteGraph

Thanks for your interest — issues and pull requests are welcome.
日本語・한국어での Issue / PR も歓迎・환영합니다.

## Ways to help (the roadmap)

The project's honest limitations *are* the roadmap. High-value contributions, roughly in order:

1. **Blind annotation round — turns preliminary metrics into validated ones.**
   Precision and recall have been checked blind only by AI models (December 2026, see `docs/METHODOLOGY.md`; every answer is in [`eval/blind/`](eval/blind/README.md)). The single most valuable contribution is an *independent, blind* labeling round by human readers:
   - **Precision:** for each edge in `eval/precision_sample.csv`, judge whether the resolved law is
     correct (O / X / unsure) **without** looking at the system's answer.
   - **Recall:** for each chunk in `eval/recall_gold_sample.csv`, mark any *external* (law-to-law)
     citation the system missed.
   - Then run `eval/compute_kappa.py` (inter-annotator agreement) and `eval/aggregate_precision.py`.
   - Full protocol: [`eval/EVAL_PROTOCOL.md`](eval/EVAL_PROTOCOL.md). This needs ≥2 annotators.
   - **Source errata:** read the confirmed and probable findings in [`errata/`](errata/README.md)
     without looking at our verdicts (two-pass protocol in
     [`eval/EVAL_PROTOCOL.md`](eval/EVAL_PROTOCOL.md#source-errata-two-pass-reading)). So far both
     passes were done by the same developer working with an AI assistant, so an independent reader is
     what is missing. A saving clause we overlooked, or the full 附則 of an amending act from the 官報,
     is just as useful.
   - **Pending breaks:** the spot-check of `data/pending_breaks.csv` (20/20) had one reader; a second,
     blind sample would give it a real number.

2. **Version-aware layer.** ~22% of edges are version-bound (`旧法` / `改正前`) and currently collapse
   to the *current* version. Resolving them to specific versions would enable amendment-propagation
   analysis — a frequently-requested use case the current graph cannot support.

3. **Coverage.** Local ordinances (条例), case law, or expanding the standard-abbreviation dictionary
   (`src/jlawcite/jp_law_aliases.json`).

4. **Report data issues.** A wrong edge or a missing citation is valuable signal — open an issue with
   the **data issue** template (`.github/ISSUE_TEMPLATE/`). Include the source law/article, the
   target, and an e-Gov link or quoted text if you can. For a source erratum, give its entry id
   (`SE-…`).

## Dev setup

```bash
pip install -e ".[dev]"            # Python 3.11+; core deps: pydantic, tqdm
python -m pytest                   # incl. an end-to-end two-law mini corpus

jlawcite fetch                     # e-Gov bulk XML → data/raw/law_xml
jlawcite build --input data/raw/law_xml --csv data/raw/law_xml/all_law_list.csv \
    --output data/parsed --dump-unresolved   # + every unresolved citation with context
jlawcite validate --data data/parsed
```

`--dump-unresolved` writes `jp_unresolved_cites.jsonl`, the starting point for improving
resolution (see `docs/ko/IMPROVING_THE_GRAPH.md` §7). The list for each published snapshot is on Hugging Face
(`data/unresolved_citations.jsonl.gz`, made from it by `tools/export_unresolved.py`).

The MCP server has its own dep: `pip install -e ".[mcp]"`.

## Guidelines

- **Keep the pipeline deterministic** — no LLM and no randomness in resolution. Reproducibility
  (same snapshot + same code → identical output) is a core property, not negotiable.
- **New resolution paths** must carry a `via` label and a `confidence`, so users can trust-filter.
- **Precision over recall** — prefer missing an edge to emitting a wrong one (the graph is a
  high-precision lower bound by design).
- **Back data/graph claims with how you measured** — measurement scripts live in `src/jlawcite/pipeline/` and `eval/`.
  A claimed number with no reproducible script won't be merged.
- Match the surrounding code style; keep comments in English.

## Reporting / questions

Use the issue templates in `.github/ISSUE_TEMPLATE/`:
- **Data issue** — a wrong or missing citation edge.
- **Bug report** — something in the code/pipeline.
- **Feature / help wanted** — an idea, or an offer to take on a roadmap item.
