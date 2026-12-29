"""Recompute the published figures from the files in this folder. Python 3.11+, no other package.

    python eval/blind/score.py              # every round
    python eval/blind/score.py r3           # one round

`right` in the files was decided when the answers were scored; this script counts, it does not judge again.
How a verdict was reached is in README.md."""
import collections
import json
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name):
    with open(HERE / name, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def wilson(x, n, z=1.959964):
    """Share in per cent with its 95% Wilson interval."""
    if not n:
        return None
    p, d = x / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(100 * v, 1) for v in (p, (c - h) / d, (c + h) / d)]


def precision(links, rnd, sample):
    """Judged links of one sample: (right, read)."""
    q = [r for r in links if r["round"] == rnd and r["sample"] == sample and "right" in r and r["kind"] != "lost"]
    return sum(r["right"] for r in q), len(q)


def linkable(links, rnd, kind="unresolved"):
    """Citations without an edge: (how many could have been linked, read)."""
    q = [r for r in links if r["round"] == rnd and r["kind"] == kind]
    return sum(r["linkable"] for r in q), len(q)


def lost(links, rounds, rnd):
    """Links of the previous version that are gone: (right ones lost, read, estimated % of all previous links)."""
    q = [r for r in links if r["round"] == rnd and r["kind"] == "lost"]
    x, m = sum(r["lost"] for r in q), rounds[rnd]
    share = m["population"]["links_only_in_previous_version"] / m["links_in_previous_version"] if q else 0
    return x, len(q), [round(p * share, 2) for p in wilson(x, len(q)) or ()]


def recall(chunks, rounds, rnd, keep=lambda c: True, draws=4000):
    """Citations whose target is in the graph: (linked to it, read, [%, low, high]).

    The chunks were drawn by zone, so the share is weighted by how many chunks each zone has in the corpus. The interval
    redraws whole chunks within each zone, because citations in one chunk are not independent."""
    zones, count = collections.defaultdict(list), {}
    for r in chunks:
        if r["round"] == rnd:
            q = [c for c in r["citations"] if c["gold"]["in_graph"] and c["agreement"] != "none" and keep(c)]
            zones[r["zone"]].append(r["id"])
            count[r["id"]] = sum(c["right"] for c in q), len(q)
    weight = {z: rounds[rnd]["chunk_population"][z] / len(ids) for z, ids in zones.items()}

    def share(pick):
        x = sum(weight[z] * count[i][0] for z in pick for i in pick[z])
        n = sum(weight[z] * count[i][1] for z in pick for i in pick[z])
        return 100 * x / n if n else float("nan")

    rng = random.Random(5)
    redrawn = sorted(share({z: rng.choices(ids, k=len(ids)) for z, ids in zones.items()}) for _ in range(draws))
    ci = [round(v, 1) for v in (share(zones), redrawn[draws // 40], redrawn[draws - draws // 40 - 1])]
    return sum(c[0] for c in count.values()), sum(c[1] for c in count.values()), ci


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    links, chunks = load("links.jsonl"), load("chunks.jsonl")
    rounds = json.loads((HERE / "rounds.json").read_text(encoding="utf-8"))
    chosen = (sys.argv[1:] if argv is None else argv) or list(rounds)
    unknown = [r for r in chosen if r not in rounds]
    if unknown:
        print(f"no such round: {', '.join(unknown)} (there are {', '.join(rounds)})")
        return 2

    def line(name, x, n, ci, unit="%"):
        print(f"  {name:<44}{x:>4}/{n:<4}" + (f"{ci[0]:>7}{unit}  ({ci[1]}–{ci[2]})" if ci else ""))

    for rnd in chosen:
        print(rnd)
        for s in dict.fromkeys(r["sample"] for r in links if r["round"] == rnd and "right" in r and r["kind"] != "lost"):
            x, n = precision(links, rnd, s)
            line(f"right: {s}", x, n, wilson(x, n))
        for kind in ("unresolved", "annex_unresolved"):
            x, n = linkable(links, rnd, kind)
            if n:
                line(f"could have been linked: {kind}", x, n, wilson(x, n))
        x, n, est = lost(links, rounds, rnd)
        if n:
            line("right links lost, as % of all earlier links", x, n, est)
        if any(r["round"] == rnd for r in chunks):
            for name, keep in (("recall", lambda c: True), ("recall: articles and relative references", lambda c: not c["bare"]),
                               ("recall: bare 第N項, 第N号", lambda c: c["bare"])):
                line(name, *recall(chunks, rounds, rnd, keep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
