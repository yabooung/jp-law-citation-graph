"""eval/blind: the published accuracy figures can be recounted from the committed answers."""
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLIND = ROOT / "eval" / "blind"
spec = importlib.util.spec_from_file_location("blind_score", BLIND / "score.py")
score = importlib.util.module_from_spec(spec)
spec.loader.exec_module(score)
LINKS, CHUNKS = score.load("links.jsonl"), score.load("chunks.jsonl")
ROUNDS = json.loads((BLIND / "rounds.json").read_text(encoding="utf-8"))
METHODOLOGY = (ROOT / "docs" / "METHODOLOGY.md").read_text(encoding="utf-8")


def test_precision_of_random_links():
    assert score.precision(LINKS, "r3", "random_edges") == (297, 300)
    assert score.wilson(297, 300) == [99.0, 97.1, 99.7]
    assert all(r["graph"]["confidence"] >= 0.7 for r in LINKS if r["sample"] == "random_edges")


def test_recall_with_its_interval():
    assert score.recall(CHUNKS, ROUNDS, "r3") == (524, 537, [97.9, 96.2, 99.3])
    assert score.recall(CHUNKS, ROUNDS, "r3", lambda c: not c["bare"], draws=40)[:2] == (434, 441)
    assert score.recall(CHUNKS, ROUNDS, "r3", lambda c: c["bare"], draws=40)[:2] == (90, 96)


def test_groups_of_the_methodology_table():
    for rnd, sample, right, n in (
            ("r2", "bare_paragraph", 45, 45), ("r2", "bare_item", 45, 45), ("r2", "tables", 60, 60),
            ("r2", "annex_and_enacting_clause", 45, 45), ("r2", "amending_suppl", 45, 45), ("r4", "other_copy", 40, 40),
            ("r3", "amending_act", 40, 40), ("r2", "new_names", 44, 45), ("r3", "family", 39, 40),
            ("r2", "reading_article", 43, 45), ("r3", "reading_relative", 38, 40), ("r3", "amended_words", 39, 40),
            ("r4", "co_amended", 57, 60), ("r3", "table_words", 40, 40), ("r3", "only_here", 40, 40),
            ("r2", "other_new_rules", 45, 45), ("r3", "annex_links", 60, 60), ("r4", "as_quoted", 54, 60),
            ("r4", "old_new_law_words", 56, 60), ("r7", "leftover", 182, 200)):
        assert score.precision(LINKS, rnd, sample) == (right, n), (rnd, sample)
        assert f"{right}/{n}" in METHODOLOGY, (rnd, sample)
    assert score.precision(LINKS, "r3", "applied_here") == (31, 40)      # dropped rule
    assert score.precision(LINKS, "r5", "changed_links") == (49, 80)     # dropped version
    assert score.precision(LINKS, "r6", "leftover") == (141, 160)        # 140 before r6-P047 was rescored (README)


def test_citations_without_a_link_and_lost_links():
    assert [score.linkable(LINKS, r) for r in ("r1", "r2", "r3", "r4", "r5", "r6")] == \
        [(18, 80), (28, 100), (13, 100), (21, 150), (23, 200), (26, 300)]
    assert score.lost(LINKS, ROUNDS, "r4b") == (2, 100, [0.05, 0.01, 0.17])


def test_rows_are_consistent():
    ids = [r["id"] for r in LINKS + CHUNKS]
    assert len(ids) == len(set(ids)) == sum(m["questions"] for m in ROUNDS.values())
    for r in LINKS:
        assert {"A", "B"} <= set(r["readers"]), r["id"]
        assert ("C" in r["readers"]) or r["agreement"] == "a_and_b", r["id"]
        assert r["text"].count("⟦") == r["text"].count("⟧") == 1, r["id"]
        if r["agreement"] == "none":
            assert not r.get("right") and not r.get("linkable"), r["id"]
        if r.get("right") or r.get("linkable"):
            assert r["gold"]["nodes"], r["id"]
        if r.get("right") and r["kind"] in ("link", "annex_link"):       # the target, or an article that holds it
            t = r["graph"]["target"]
            assert any(n == t or n.startswith(t + "_") for n in r["gold"]["nodes"]), r["id"]
        if r["kind"] in ("link", "annex_link") and not r["right"] and r["agreement"] != "none":
            assert r["graph"]["target"] not in r["gold"]["nodes"], r["id"]
    for r in CHUNKS:
        for c in r["citations"]:
            s, e = c["at"]
            assert 0 <= s < e <= len(r["text"]) and r["text"][s:e] in c["citation"], (r["id"], c["citation"])
            assert not c["gold"]["in_graph"] or c["gold"]["nodes"], (r["id"], c["citation"])


def test_labels_are_in_english():
    for name in ("links.jsonl", "chunks.jsonl", "rounds.json", "README.md"):
        assert not re.search("[ㄱ-ㆎ가-힣]", (BLIND / name).read_text(encoding="utf-8")), name
