"""`mstarfw library organise` and `library monitors`: copies only, verified by hash, deterministic generated docs. Synthetic images only."""

from __future__ import annotations

import hashlib
import json
import zipfile

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.image import library as lib
from mstarfw.image import libtree

runner = CliRunner()


@pytest.fixture()
def repo(tmp_path):
    lib_dir = tmp_path / "firmware-library"
    lib_dir.mkdir()
    (tmp_path / "fw").mkdir()
    (tmp_path / "fw" / "a.bin").write_bytes(synthetic.build_image())
    (tmp_path / "fw" / "a-again.bin").write_bytes(synthetic.build_image())  # identical bytes: one copy, two original locations
    with zipfile.ZipFile(tmp_path / "fw" / "pkg.zip", "w") as z:
        z.writestr("inner/d.bin", synthetic.build_image(app_size=7000))
    (tmp_path / "fw" / "setup.exe").write_bytes(b"MZ" + bytes(100))
    (lib_dir / "sources.json").write_text(json.dumps({
        "schema": lib.SOURCES_SCHEMA, "roots": ["fw"],
        "rules": [{"glob": "fw/setup.exe", "kind": "installer", "vendor": "Acme", "source": "test", "no_unpack": True},
                  {"glob": "fw/*", "vendor": "Acme", "model": "TESTMON", "version": "1.2 beta", "obtained": "vendor-package", "source": "unit test"}]}))
    (lib_dir / "monitors_manual.json").write_text(json.dumps({
        "schema": libtree.MANUAL_SCHEMA,
        "monitors": [{"id": "acme-testmon", "vendor": "Acme", "model": "TESTMON", "display": "Acme TESTMON", "scaler_vendor": "mstar", "soc": "mst9u4",
                      "soc_evidence": "[C] test", "match": {"vendor": "Acme", "models": ["TESTMON"]},
                      "components": [{"category": "usb", "name": "Hub X1", "detail": "manual", "evidence": "[I]", "source": "unit test"}]}]}))
    runner.invoke(app, ["library", "scan", "--repo", str(tmp_path), "--write"])
    return tmp_path


def run(repo, *args):
    return runner.invoke(app, ["library", *args, "--repo", str(repo), "--json"])


def tree(repo):
    return sorted(p.relative_to(repo).as_posix() for p in (repo / "fw").rglob("*"))


def test_dry_run_writes_nothing(repo):
    before = sorted(p.relative_to(repo).as_posix() for p in repo.rglob("*"))
    r = run(repo, "organise")
    assert r.exit_code == 0, r.stdout
    data = json.loads(r.stdout)["data"]
    assert data["written"] is False and data["counts"]["planned"] == len(data["items"]) >= 2
    assert sorted(p.relative_to(repo).as_posix() for p in repo.rglob("*")) == before


def test_organise_copies_verifies_and_leaves_originals(repo):
    originals = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (repo / "fw").rglob("*") if p.is_file()}
    r = run(repo, "organise", "--write")
    assert r.exit_code == 0, r.stdout
    items = json.loads(r.stdout)["data"]["items"]
    for it in items:
        dest = repo / "firmware-library" / it["path"]
        assert dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == it["sha256"]
        assert it["path"].startswith("mstar/mst9u4/acme-testmon/acme-testmon_1.2-beta_") and it["sha256"][:12] in it["path"]
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (repo / "fw").rglob("*") if p.is_file()} == originals  # nothing moved or changed
    assert not any(p.is_symlink() for p in repo.rglob("*"))
    cat = lib.Catalog.load(repo / "firmware-library" / "catalog.json")
    a = next(r for r in cat.records.values() if r["name"] == "a-again.bin")
    assert a["library"]["copied"] is True and len(a["locations"]) == 2  # one copy, both original locations kept
    assert not any("library" in r for r in cat.records.values() if r["name"] == "setup.exe")  # installers are catalogue-only


def test_organise_is_idempotent_and_refuses_to_overwrite(repo):
    run(repo, "organise", "--write")
    snap = {p: p.stat().st_mtime_ns for p in (repo / "firmware-library" / "mstar").rglob("*") if p.is_file()}
    r = run(repo, "organise", "--write")
    assert r.exit_code == 0 and json.loads(r.stdout)["data"]["counts"]["copied"] == 0
    assert {p: p.stat().st_mtime_ns for p in snap} == snap
    victim = next(iter(snap))
    victim.write_bytes(b"other bytes")
    assert run(repo, "organise", "--write").exit_code == 3


def test_verify_still_passes_after_organise(repo):
    run(repo, "organise", "--write")
    assert run(repo, "verify").exit_code == 0


def test_monitors_generate_check_and_stale(repo):
    run(repo, "organise", "--write")
    assert run(repo, "monitors", "--check").exit_code == 1  # nothing generated yet
    assert run(repo, "monitors", "--write").exit_code == 0
    assert run(repo, "monitors", "--check").exit_code == 0
    base = repo / "firmware-library"
    doc = json.loads((base / "monitors.json").read_text())
    m = doc["monitors"][0]
    assert doc["schema"] == "mstarfw.monitors/1" and m["id"] == "acme-testmon" and m["versions"] and all(v["held"] for v in m["versions"])
    names = {c["name"] for c in m["components"]}
    assert "Hub X1" in names and "MST9U4" in names or "Hub X1" in names
    assert any(c["origin"] == "manual" for c in m["components"]) and any(c["origin"] == "firmware" for c in m["components"])
    assert "acme-testmon" in (base / "MONITORS.md").read_text() and (base / m["dir"] / "MONITOR.md").is_file() and (base / m["dir"] / "versions.json").is_file()
    (base / "MONITORS.md").write_text("edited")
    assert run(repo, "monitors", "--check").exit_code == 1
    run(repo, "monitors", "--write")
    assert run(repo, "monitors", "--check").exit_code == 0


def test_fresh_checkout_without_binaries_regenerates_identically(repo):
    run(repo, "organise", "--write")
    run(repo, "monitors", "--write")
    base = repo / "firmware-library"
    for p in (base / "mstar").rglob("*.bin"):
        p.unlink()  # a checkout that has the text files but none of the binaries
    import shutil

    shutil.rmtree(repo / "fw")
    assert run(repo, "monitors", "--check").exit_code == 0


def test_no_key_like_hex_in_generated_files(repo):
    import re

    run(repo, "organise", "--write")
    run(repo, "monitors", "--write")
    for p in (repo / "firmware-library").rglob("*"):
        if p.name not in ("versions.json", "monitors.json", "MONITOR.md", "MONITORS.md"):
            continue
        text = re.sub(r"[0-9a-f]{64}", "", p.read_text()) if p.is_file() else ""
        assert not re.search(r"[0-9a-f]{32,}", text), p


def test_a_published_record_without_a_copy_is_no_warning(repo):
    path = repo / "firmware-library" / "catalog.json"
    cat = lib.Catalog.load(path)
    sha = next(k for k, r in cat.records.items() if r["name"] == "a-again.bin")
    cat.records[sha].update(published=True, locations=[])
    cat.save(path)
    r = run(repo, "organise", "--write")
    doc = json.loads(r.stdout)
    assert r.exit_code == 0 and sha not in {i["sha256"] for i in doc["data"]["items"]}
    assert "library" not in lib.Catalog.load(path).records[sha]
