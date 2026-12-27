"""`mstarfw report --share` gives the hash of a published update file, and never that of a copy of a flash chip."""

import hashlib
import json

import pytest

from imagelib import REPO
from mstarfw import synthetic
from mstarfw.image import report_source
from test_report_page import run, words


@pytest.fixture(scope="module")
def data():
    return synthetic.build_image()


def catalogue(root, *rows):
    folder = root / "firmware-library"
    folder.mkdir(parents=True)
    (folder / "catalog.json").write_text(json.dumps({"images": [dict(zip(("sha256", "kind", "published"), r)) for r in rows]}))
    return report_source.published_updates(root)


def test_a_published_update_with_more_bytes_behind_it_gets_its_hash(data, tmp_path, monkeypatch):
    path = tmp_path / "update.bin"
    path.write_bytes(data + b"\x12\x34 more of the maker's")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest not in run(path, "--share")[0]
    monkeypatch.setattr(report_source, "published_updates", lambda repo: frozenset({digest}))
    assert digest in words(run(path, "--share", out=tmp_path / "listed.html")[0])


@pytest.mark.parametrize("size,kind", [(16 << 20, report_source.DUMP), (8 << 20, report_source.UNPROVEN)])
def test_a_copy_of_a_chip_gets_no_hash_even_when_listed(data, tmp_path, monkeypatch, size, kind):
    path = tmp_path / "copy.bin"
    path.write_bytes(data.ljust(size, b"\xff"))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    listed = catalogue(tmp_path / "repo", (digest, "update-package", True))
    assert digest in listed and report_source.kind_of(path.read_bytes(), listed) == kind
    monkeypatch.setattr(report_source, "published_updates", lambda repo: listed)
    page = run(path, "--share")[0]
    assert digest not in page and "No hash is given" in page


def test_only_published_updates_of_the_catalogue_count(tmp_path):
    a, b, c, d = (x * 64 for x in "abcd")
    rows = [(a, "update-package", True), (b, "update-package", False), (c, "full-flash-dump", True), (d, "update-package", None)]
    assert catalogue(tmp_path / "x", *rows) == {a}
    assert report_source.published_updates(None) == report_source.published_updates(tmp_path / "none") == frozenset()
    (tmp_path / "x/firmware-library/catalog.json").write_text("[]")
    assert report_source.published_updates(tmp_path / "x") == frozenset()
    shipped = REPO / "firmware-library/catalog.json"
    if shipped.is_file():
        rows = {r["sha256"][:8]: r for r in json.loads(shipped.read_text("utf-8"))["images"]}
        known = {x[:8] for x in report_source.published_updates(REPO)}
        assert {"8c11000b", "5b6a81d0", "dc25f350", "4034a08d", "3f515dbb"} <= known  # Dell UP2718Q, two UP3218K, HP U28, Dell U2718Q
        assert all(rows[k]["size"] < report_source.SMALLER_THAN_A_CHIP for k in known)
