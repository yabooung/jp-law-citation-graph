"""download: fetch the search DB from a Hub-shaped tree (served over file://), pack/unpack."""
import gzip
import hashlib
import json
import lzma
import sys
import urllib.error
from pathlib import Path

import pytest

from jlawcite import search
from jlawcite.pipeline import download, ingest_full
from tests.test_ingest_e2e import ACT_ID, ACT_XML, ORD_ID, ORD_XML, _write

REPO = "someone/jp-law-citation-graph"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("raw")
    _write(base, f"{ACT_ID}_20200401_000000000000000", ACT_XML)
    _write(base, f"{ORD_ID}_20200401_000000000000000", ORD_XML)
    parsed = tmp_path_factory.mktemp("parsed")
    argv = sys.argv
    sys.argv = ["ingest_full", "--input", str(base), "--output", str(parsed),
                "--as-of", "20260101", "--aliases", str(base / "none.json")]
    try:
        ingest_full.main()
    finally:
        sys.argv = argv
    full = tmp_path_factory.mktemp("db") / "full.sqlite"
    search.build_index(parsed, full, progress=False)
    packed = full.with_name("packed.sqlite")
    search.pack(full, packed)
    return full, packed


def _chunks(db):
    import sqlite3
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT node_id, law_id, article_id, section, heading, body "
                           "FROM chunks ORDER BY rowid").fetchall()
    finally:
        con.close()


def _publish(root, rev, db, name):
    idx = root / "datasets" / REPO / "resolve" / rev / "index"
    idx.mkdir(parents=True)
    raw = db.read_bytes()
    (idx / name).write_bytes(lzma.compress(raw) if name.endswith(".xz") else gzip.compress(raw))
    (idx / "MANIFEST.json").write_text(json.dumps({
        "snapshot": rev if rev != "main" else "2026-10-27", "as_of": "20261029", "file": name,
        "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}))
    data = idx.parent / "data"
    data.mkdir()
    for f in download.DATA_FILES:
        (data / f).write_text(f)


@pytest.fixture
def hub(built, tmp_path, monkeypatch):
    full, packed = built
    _publish(tmp_path, "main", packed, "jp_search.sqlite.xz")
    _publish(tmp_path, "2026-09-27", full, "jp_search.sqlite.gz")   # older, unpacked layout
    api = tmp_path / "api" / "datasets" / REPO
    api.mkdir(parents=True)
    (api / "refs").write_text(json.dumps({"branches": [{"name": "main"}],
                                          "tags": [{"name": "2026-09-27"}, {"name": "2026-10-27"}]}))
    monkeypatch.setenv("JLAWCITE_HF_ENDPOINT", tmp_path.as_uri())
    monkeypatch.setenv("JLAWCITE_HF_REPO", REPO)
    return full


def test_pack_drops_chunks_and_unpack_restores_them(built, tmp_path):
    full, packed = built
    assert search.is_packed(packed) and not search.is_packed(full)
    copy = tmp_path / "copy.sqlite"
    copy.write_bytes(packed.read_bytes())
    search.unpack(copy, progress=False)
    assert not search.is_packed(copy)
    assert _chunks(copy) == _chunks(full)
    hits = search.SearchDB(copy).search("法律", limit=5)
    assert [h["node_id"] for h in hits] == [h["node_id"] for h in search.SearchDB(full).search("法律", limit=5)]


def test_download_unpacks_and_skips_when_current(hub, tmp_path, capsys):
    db = tmp_path / "out" / "jp_search.sqlite"
    m = download.download_db("main", db)
    assert m["snapshot"] == "2026-10-27"
    assert not search.is_packed(db) and _chunks(db) == _chunks(hub)
    assert all((db.parent / f).exists() for f in download.LAW_FILES)
    assert json.loads((db.parent / "jp_search.sqlite.json").read_text())["revision"] == "main"
    download.download_db("main", db)
    assert "up to date" in capsys.readouterr().err


def test_download_rejects_bad_checksum(hub, tmp_path):
    man = tmp_path / "datasets" / REPO / "resolve" / "main" / "index" / "MANIFEST.json"
    man.write_text(json.dumps({**json.loads(man.read_text()), "sha256": "0" * 64}))
    db = tmp_path / "out" / "jp_search.sqlite"
    with pytest.raises(RuntimeError, match="sha256"):
        download.download_db("main", db)
    assert not db.exists()


def test_old_gz_snapshot_data_and_list(hub, tmp_path):
    out = tmp_path / "data_out"
    db = tmp_path / "s.sqlite"
    assert download.main(["--snapshot", "2026-09-27", "--db", str(db), "--data", str(out)]) == 0
    assert db.read_bytes() == hub.read_bytes()
    assert sorted(p.name for p in out.iterdir()) == sorted(download.DATA_FILES)
    assert download.list_snapshots() == ["2026-10-27", "2026-09-27"]


def test_data_files_an_old_snapshot_lacks_are_skipped(hub, tmp_path, capsys):
    data = tmp_path / "datasets" / REPO / "resolve" / "2026-09-27" / "data"
    for f in download.ADDED_LATER:
        (data / f).unlink()
    out = tmp_path / "old"
    download.download_data("2026-09-27", out)
    assert {p.name for p in out.iterdir()} == set(download.DATA_FILES) - download.ADDED_LATER
    assert "unresolved_citations.jsonl.gz: not in snapshot 2026-09-27" in capsys.readouterr().err


def test_a_missing_edge_file_is_still_an_error(hub, tmp_path):
    (tmp_path / "datasets" / REPO / "resolve" / "main" / "data" / "cites_edges.jsonl.gz").unlink()
    with pytest.raises(urllib.error.URLError):
        download.download_data("main", tmp_path / "out")


def test_only_not_found_counts_as_missing():
    err = lambda code: urllib.error.HTTPError("u", code, "x", None, None)  # noqa: E731
    assert download._not_there(err(404)) and not download._not_there(err(503))
    assert not download._not_there(urllib.error.URLError(TimeoutError()))


# --- keeping a downloaded DB current ------------------------------------------------------------

def _republish_main(root, db, snapshot):
    """The Hub's `main` moves to a new snapshot (an unpacked .gz DB, so its sha256 differs)."""
    idx = root / "datasets" / REPO / "resolve" / "main" / "index"
    raw = db.read_bytes()
    (idx / "jp_search.sqlite.gz").write_bytes(gzip.compress(raw))
    (idx / "MANIFEST.json").write_text(json.dumps({
        "snapshot": snapshot, "as_of": "20261128", "file": "jp_search.sqlite.gz",
        "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}))


@pytest.fixture
def cached(hub, tmp_path, monkeypatch):
    monkeypatch.setattr(download, "SPARE_BYTES", 0)
    db = tmp_path / "cache" / "jp_search.sqlite"
    download.download_db("main", db)                       # snapshot 2026-10-27
    return db


def test_update_is_staged_then_used_at_the_next_start(hub, cached, tmp_path):
    db, t0 = cached, 1_000_000.0
    assert download.stage_update(db, now=t0) is None                       # up to date
    _republish_main(tmp_path, hub, "2026-11-27")
    assert download.stage_update(db, now=t0 + 60) is None                  # checked less than a day ago
    m = download.stage_update(db, now=t0 + download.CHECK_EVERY + 1)
    assert m["snapshot"] == "2026-11-27"
    assert download._meta(db)["snapshot"] == "2026-10-27"                  # the DB in use is untouched
    assert (db.parent / "next" / "jp_search.sqlite.json").exists()
    assert not list(db.parent.glob("next.*.tmp"))
    assert download.stage_update(db, now=t0 + 3 * download.CHECK_EVERY) is None   # already staged
    assert download.apply_staged(db)["snapshot"] == "2026-11-27"
    assert download._meta(db)["snapshot"] == "2026-11-27"
    assert not (db.parent / "next").exists()
    assert _chunks(db) == _chunks(hub)
    assert all((db.parent / f).exists() for f in download.LAW_FILES)
    assert download.apply_staged(db) is None


def test_a_pinned_snapshot_is_left_alone(hub, tmp_path):
    db = tmp_path / "cache" / "jp_search.sqlite"
    download.download_db("2026-09-27", db)
    assert download.stage_update(db, now=1e9) is None
    assert not (db.parent / download.CHECK_FILE).exists()                 # the Hub was not even asked


def _stage(db, snapshot, sha):
    stage = db.parent / "next"
    stage.mkdir()
    (stage / db.name).write_bytes(db.read_bytes())
    (stage / (db.name + ".json")).write_text(json.dumps({"snapshot": snapshot, "sha256": sha, "revision": "main"}))
    return stage


def test_an_older_staged_snapshot_is_discarded(cached):
    stage = _stage(cached, "2026-09-27", "x" * 64)
    assert download.apply_staged(cached) is None
    assert not stage.exists() and download._meta(cached)["snapshot"] == "2026-10-27"


def test_the_staged_snapshot_waits_while_the_db_is_in_use(cached, monkeypatch):
    stage = _stage(cached, "2026-11-27", "y" * 64)
    real = Path.replace

    def busy(self, target):
        if Path(target) == cached:
            raise PermissionError("in use by another process")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", busy)
    assert download.apply_staged(cached) is None
    assert (stage / "jp_search.sqlite.json").exists() and download._meta(cached)["snapshot"] == "2026-10-27"
