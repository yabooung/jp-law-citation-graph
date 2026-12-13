"""The version lines in the Korean docs agree with the change sections they summarize.

DATASET.md names the current dataset (resolver) version in its header table, and §3 gets a
"### 3.N vA → vB에서 고친 결함" section for every fix. GRAPH_SCHEMA's change table ends with
the same version. A new §3 section added without updating the header once shipped as
"v3.4" next to the v3.5 numbers (2026-12-13); these tests catch that.

Runs in the dev repo (docs/DATASET.md, docs/GRAPH_SCHEMA_V2.md) and in the public repo
(docs/ko/DATASET.md, docs/ko/GRAPH_SCHEMA.md).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _doc(*names: str) -> str:
    for folder in (ROOT / "docs", ROOT / "docs" / "ko"):
        for name in names:
            if (folder / name).exists():
                return (folder / name).read_text(encoding="utf-8")
    pytest.skip(f"{names[0]} not found")


def _key(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def _latest_fix_section(dataset: str) -> tuple[str, str]:
    """(section number, version) of the newest "vA → vB에서 고친 결함" section."""
    sections = re.findall(r"^### (3\.\d+) v[\d.]+ → v([\d.]+)에서 고친 결함", dataset, re.M)
    assert sections, "no '### 3.N vA → vB에서 고친 결함' section in DATASET.md"
    return max(sections, key=lambda s: _key(s[1]))


def test_dataset_header_names_latest_version():
    dataset = _doc("DATASET.md")
    section, latest = _latest_fix_section(dataset)
    row = re.search(r"^\| 데이터셋 버전 \| v([\d.]+)\b.*$", dataset, re.M)
    assert row, "header row '| 데이터셋 버전 | vX.Y …' not found in DATASET.md"
    assert row.group(1) == latest, f"DATASET.md header says v{row.group(1)}, §{section} adds v{latest}"
    assert f"§{section}" in row.group(0), f"DATASET.md header should point to §{section}"


def test_schema_change_table_ends_with_latest_version():
    _, latest = _latest_fix_section(_doc("DATASET.md"))
    schema = _doc("GRAPH_SCHEMA_V2.md", "GRAPH_SCHEMA.md")
    rows = re.findall(r"^\| v([\d.]+)(?: \([^)|]*\))? \| \d{4}-\d{2}-\d{2} \|", schema, re.M)
    assert rows, "change table rows '| vX.Y | YYYY-MM-DD |' not found in GRAPH_SCHEMA"
    assert rows[-1] == latest, f"GRAPH_SCHEMA change table ends at v{rows[-1]}, DATASET.md is at v{latest}"
