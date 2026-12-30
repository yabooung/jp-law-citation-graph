"""check/ (条文引用チェック): the logic in Node, and the data files the page reads."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "check" / "data"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_logic():
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "check_page.test.mjs")],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.fixture(scope="module")
def data():
    return {n: json.loads((DATA / f"{n}.json").read_text(encoding="utf-8"))
            for n in ("names", "pending", "incoming", "meta")}


def test_data_covers_the_release(data):
    stats = json.loads((ROOT / "data" / "release_stats.json").read_text(encoding="utf-8"))
    n = data["names"]
    assert len(n["laws"]) == len(n["shape"]) == stats["laws"]
    assert data["meta"]["current"] == stats["egov_snapshot"]
    assert all(0 <= i < len(n["laws"]) and k in (0, 1, 2, 3) for _, i, k in n["names"])


def test_well_known_provisions(data):
    n = data["names"]
    ids = {law[1]: i for i, law in enumerate(n["laws"])}
    civil = n["shape"][ids["民法"]]
    assert re.search(r"(^|;)709:1:", civil) and "38-84" in civil.split("|")[1]
    assert not re.search(r"(^|;)5000:", civil)
    assert str(ids["建築基準法"]) in data["incoming"]
    suppl = n["suppl"][str(ids["労働基準法"])].split(",")  # 附則 numbered on from the main provisions
    assert "136" in suppl and "1" not in suppl and str(ids["民法"]) not in n["suppl"]


def test_pending_changes(data):
    laws = len(data["names"]["laws"])
    assert len(data["pending"]) > 100
    for law, versions in data["pending"].items():
        assert int(law) < laws
        assert [v[0] for v in versions] == sorted(v[0] for v in versions)
        for date, _note, _amend, _num, url, changes in versions:
            assert re.fullmatch(r"\d{8}", date) and url.startswith("https://laws.e-gov.go.jp/")
            assert all(re.fullmatch(r"x|d|c|m:[0-9-]+(\.\d+)?", c) for c in changes.values())


def test_page_sends_nothing():
    """The page promises that the pasted text stays in the browser: it only reads its own data files."""
    src = (ROOT / "check" / "index.html").read_text(encoding="utf-8") + (ROOT / "check" / "check.js").read_text(encoding="utf-8")
    assert re.findall(r"fetch\([^)]*\)", src) == ["fetch(`data/${f}.json`)"]
    assert not re.search(r"XMLHttpRequest|sendBeacon|WebSocket|EventSource|localStorage|document\.cookie|<form[^>]+action|<script[^>]+src=", src)
