"""`mstarfw library`: catalogue schema, determinism, prefix lookup, verify, no firmware content. Synthetic images only."""

from __future__ import annotations

import json
import zipfile

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.image import library as lib

runner = CliRunner()


@pytest.fixture()
def repo(tmp_path):
    (tmp_path / "firmware-library").mkdir()
    (tmp_path / "fw").mkdir()
    (tmp_path / "fw" / "a.bin").write_bytes(synthetic.build_image())
    (tmp_path / "fw" / "a-copy.bin").write_bytes(synthetic.build_image())  # same bytes: a duplicate
    (tmp_path / "fw" / "c.bin").write_bytes(synthetic.build_image(app_size=7000))
    with zipfile.ZipFile(tmp_path / "fw" / "pkg.zip", "w") as z:
        z.writestr("inner/d.bin", synthetic.build_dough_like())
        z.writestr("readme.pdf", b"%PDF doc")
    (tmp_path / "fw" / "setup.exe").write_bytes(b"MZ" + bytes(100))
    (tmp_path / "secret").mkdir()
    (tmp_path / "secret" / "mine.bin").write_bytes(b"personal")
    (tmp_path / "firmware-library" / "sources.json").write_text(json.dumps({
        "schema": lib.SOURCES_SCHEMA, "roots": ["fw", "secret"],
        "excluded": [{"path": "secret", "reason": "personal data, excluded"}],
        "rules": [{"glob": "fw/setup.exe", "kind": "installer", "vendor": "Acme", "source": "test", "no_unpack": True},
                  {"glob": "fw/*", "vendor": "Acme", "model": "TESTMON", "obtained": "vendor-package", "source": "unit test"}]}))
    return tmp_path


def scan(repo, *extra):
    return runner.invoke(app, ["library", "scan", "--repo", str(repo), "--json", *extra])


def catalog(repo):
    return json.loads((repo / "firmware-library" / "catalog.json").read_text())


def test_scan_is_a_dry_run_unless_write(repo):
    r = scan(repo)
    assert r.exit_code == 0 and not (repo / "firmware-library" / "catalog.json").exists()
    assert json.loads(r.stdout)["data"]["written"] is False
    assert scan(repo, "--write").exit_code == 0 and (repo / "firmware-library" / "catalog.json").exists()


def test_schema_records_and_chain_of_custody(repo):
    scan(repo, "--write")
    doc = catalog(repo)
    assert doc["schema"] == "mstarfw.library/2"
    by_name = {r["name"]: r for r in doc["images"]}
    a = by_name["a-copy.bin"]  # the name follows the primary (first sorted) location of the duplicate pair
    assert len(a["sha256"]) == 64 and len(a["sha1"]) == 40 and len(a["md5"]) == 32 and a["size"] == (repo / "fw/a.bin").stat().st_size
    assert a["family"].startswith("mstar") and a["partitions"] and a["checks"]["parse"] == "ok"
    assert len(a["locations"]) == 2 and {x["path"] for x in a["locations"]} == {"fw/a.bin", "fw/a-copy.bin"}  # duplicate merged
    zrec = by_name["pkg.zip"]
    child = by_name["d.bin"]
    assert child["parent"] == zrec["sha256"] and child["sha256"] in zrec["children"]
    assert any(m["name"] == "readme.pdf" for m in zrec["members"])
    assert by_name["setup.exe"]["kind"] == "installer"
    assert "mine.bin" not in by_name and doc["excluded"] == [{"path": "secret", "reason": "personal data, excluded"}]
    assert lib.check_catalog(lib.Catalog.load(repo / "firmware-library" / "catalog.json")) == []


def test_opaque_partitions_never_carry_a_hash_and_a_legacy_hash_is_dropped_on_rescan(repo):
    """No digest of Secure R2 / key partition bytes is computed or stored; a stray legacy one is dropped by a rescan; check_catalog flags it."""
    scan(repo, "--write")
    cat_path = repo / "firmware-library" / "catalog.json"
    text = cat_path.read_text()
    assert "SECURE-R2-MARK" not in text and "SECRET-PM-CODE" not in text
    doc = json.loads(text)
    a = next(r for r in doc["images"] if r["name"] == "a-copy.bin")
    p109 = next(p for p in a["partitions"] if p["id"] == "0109")
    assert p109["opaque"] and "sha256_prefix16" not in p109 and p109["hash_status"] == "withheld-by-policy"
    assert all("sha256_prefix16" not in x and x["hash_status"] == "withheld-by-policy" for x in a.get("pm_key_regions", []))
    p109["sha256_prefix16"] = "0123456789abcdef"  # a record from before the rule
    cat_path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    assert any("carries a hash of protected bytes" in e for e in lib.check_catalog(lib.Catalog.load(cat_path)))
    scan(repo, "--write")
    again = next(r for r in json.loads(cat_path.read_text())["images"] if r["name"] == "a-copy.bin")
    p = next(p for p in again["partitions"] if p["id"] == "0109")
    assert "sha256_prefix16" not in p and p["hash_status"] == "withheld-by-policy"
    assert lib.check_catalog(lib.Catalog.load(cat_path)) == []


def test_check_catalog_flags_missing_hash_status_and_pm_region_hashes(repo):
    scan(repo, "--write")
    cat_path = repo / "firmware-library" / "catalog.json"
    doc = json.loads(cat_path.read_text())
    a = next(r for r in doc["images"] if r["name"] == "a-copy.bin")
    del next(p for p in a["partitions"] if p["id"] == "0109")["hash_status"]
    a["pm_key_regions"] = [{"bank": 0, "flash_offset": 1, "length": 2, "label": "x", "sha256_prefix16": "0123456789abcdef"}]
    cat_path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    errs = lib.check_catalog(lib.Catalog.load(cat_path))
    assert any("partition 0109 lacks hash_status" in e for e in errs)
    assert any("pm_key_regions entry carries a hash" in e for e in errs)
    assert any("pm_key_regions entry lacks hash_status" in e for e in errs)


def test_deterministic_and_idempotent(repo):
    scan(repo, "--write")
    first = (repo / "firmware-library" / "catalog.json").read_bytes()
    r = scan(repo, "--write")
    assert json.loads(r.stdout)["data"]["written"] is False
    assert (repo / "firmware-library" / "catalog.json").read_bytes() == first
    (repo / "firmware-library" / "catalog.json").unlink()
    scan(repo, "--write")
    again = json.loads((repo / "firmware-library" / "catalog.json").read_text())
    assert again == json.loads(first)


def test_no_long_hex_outside_hash_fields(repo):
    scan(repo, "--write")
    assert lib.long_hex_outside_hash_fields(catalog(repo)) == []
    assert lib.long_hex_outside_hash_fields({"x": {"note": "a" * 40}}) != []


def test_prefix_lookup(repo):
    scan(repo, "--write")
    sha = next(r for r in catalog(repo)["images"] if r["name"] == "c.bin")["sha256"]
    r = runner.invoke(app, ["library", "show", sha[:8], "--repo", str(repo), "--json"])
    assert r.exit_code == 0 and json.loads(r.stdout)["data"]["image"]["sha256"] == sha
    assert runner.invoke(app, ["library", "show", "abc", "--repo", str(repo), "--json"]).exit_code == 3  # too short
    assert runner.invoke(app, ["library", "show", "0000ffff", "--repo", str(repo), "--json"]).exit_code == 3  # not found
    cat = lib.Catalog.load(repo / "firmware-library" / "catalog.json")
    cat.records["f" * 64] = {**cat.records[sha], "sha256": "f" * 64}
    cat.records["f" * 63 + "e"] = {**cat.records[sha], "sha256": "f" * 63 + "e"}
    with pytest.raises(lib.LibraryError, match="ambiguous"):
        cat.resolve("ffff")


def test_find_and_lookup(repo):
    scan(repo, "--write")
    f = runner.invoke(app, ["library", "find", "--model", "testmon", "--repo", str(repo), "--json"])
    assert f.exit_code == 0 and json.loads(f.stdout)["data"]["count"] >= 3
    assert runner.invoke(app, ["library", "find", "--model", "nonesuch", "--repo", str(repo), "--json"]).exit_code == 1
    known = runner.invoke(app, ["library", "lookup", str(repo / "fw/a-copy.bin"), "--repo", str(repo), "--json"])
    assert known.exit_code == 0 and json.loads(known.stdout)["data"]["known"] is True
    new = repo / "new.bin"
    new.write_bytes(synthetic.build_image(app_size=8000))
    unk = runner.invoke(app, ["library", "lookup", str(new), "--repo", str(repo), "--json"])
    d = json.loads(unk.stdout)["data"]
    assert unk.exit_code == 1 and d["known"] is False and d["closest"] and "family" in d["closest"][0]["shared"]


def test_verify_detects_missing_and_changed(repo):
    scan(repo, "--write")
    ok = runner.invoke(app, ["library", "verify", "--repo", str(repo), "--json"])
    assert ok.exit_code == 0
    (repo / "fw/c.bin").write_bytes(b"tampered")
    (repo / "fw/a.bin").unlink()
    r = runner.invoke(app, ["library", "verify", "--repo", str(repo), "--json"])
    doc = json.loads(r.stdout)
    states = {(x["path"], x["state"]) for x in doc["data"]["locations"]}
    assert r.exit_code == 1 and ("fw/c.bin", "changed") in states and ("fw/a.bin", "missing") in states and ("fw/a-copy.bin", "ok") in states


def test_verify_reads_the_organised_copy_when_the_original_is_gone(repo):
    scan(repo, "--write")
    cpath = repo / "firmware-library" / "catalog.json"
    cat = lib.Catalog.load(cpath)
    rec = next(r for r in cat.records.values() if r["name"] == "c.bin")
    lp = repo / "firmware-library" / "x" / "c.bin"
    lp.parent.mkdir(parents=True)
    lp.write_bytes((repo / "fw/c.bin").read_bytes())
    rec["library"] = {"path": "x/c.bin", "copied": True}
    cat.save(cpath)
    (repo / "fw/c.bin").unlink()
    r = runner.invoke(app, ["library", "verify", "--repo", str(repo), "--json"])
    assert r.exit_code == 0, r.stdout


def test_v1_catalogue_is_migrated_on_load(repo):
    scan(repo, "--write")
    cpath = repo / "firmware-library" / "catalog.json"
    doc = json.loads(cpath.read_text())
    doc["schema"] = "mstarfw.library/1"
    for r in doc["images"]:
        for L in r["locations"]:
            L.update({"library_path": "images/x/y.bin", "move": True})
    cpath.write_text(json.dumps(doc))
    cat = lib.Catalog.load(cpath)
    assert cat.to_doc()["schema"] == "mstarfw.library/2"
    assert all("library_path" not in L and "move" not in L for r in cat.records.values() for L in r["locations"])


def test_plan_move_is_gone():
    names = {c.name for c in __import__("typer").main.get_command(app).commands["library"].commands.values()}
    assert "plan-move" not in names and {"organise", "monitors"} <= names


def test_add_needs_write(repo):
    new = repo / "fw" / "extra.bin"
    new.write_bytes(synthetic.build_image(app_size=9000))
    r = runner.invoke(app, ["library", "add", str(new), "--source", "unit", "--note", "n", "--repo", str(repo), "--json"])
    assert r.exit_code == 0 and not (repo / "firmware-library" / "catalog.json").exists()
    runner.invoke(app, ["library", "add", str(new), "--source", "unit", "--note", "n", "--write", "--repo", str(repo)])
    rec = catalog(repo)["images"][0]
    assert rec["provenance"]["source"] == "unit" and rec["provenance"]["note"] == "n"


def test_report_formats(repo):
    scan(repo, "--write")
    for fmt, start in (("md", "# "), ("html", "<!DOCTYPE html>")):
        r = runner.invoke(app, ["library", "list", "--repo", str(repo), "--format", fmt])
        assert r.exit_code == 0 and r.stdout.startswith(start)
    assert lib.render_markdown(lib.Catalog.load(repo / "firmware-library" / "catalog.json")).startswith("# Firmware library catalogue")


def test_trailer_parse_and_signature_shape():
    rest = b"UP2718Q" + bytes(9) + b"M2T102" + bytes(10) + b"2017-11-14 15:50" + bytes(16) + b"D15E" + bytes(12) + b"AB" * 132 + bytes(8)
    t = lib.parse_trailer(rest)
    assert t["version"] == "M2T102" and t["tag"] == "D15E" and t["signature_hex_len"] == 264
    assert lib.signature_tail(rest, t) == {"type": "ecdsa-hex-ascii", "length": 264}
    assert lib.signature_tail(b"", {})["type"] == "none"
    assert lib.parse_trailer(b"garbage") == {}


def publish(repo, **facts):
    """Make the record of fw/a.bin one that came with the project: no place on this computer, and facts of its own."""
    path = repo / "firmware-library" / "catalog.json"
    cat = lib.Catalog.load(path)
    sha = lib.hash_file(repo / "fw" / "a.bin")["sha256"]
    r = cat.records[sha]
    cat.records = {sha: {**{k: r[k] for k in ("sha256", "sha1", "md5", "size", "kind", "family")}, "name": "maker.dat", "published": True, "locations": [],
                         "provenance": {"source": "the maker's page"}, **facts}}
    cat.save(path)
    return sha


def test_a_published_record_needs_no_file(repo):
    scan(repo, "--write")
    sha = publish(repo, vendor="Maker", model="M1", version="7")
    for cmd in (["list"], ["show", sha[:8]], ["verify"], ["find", "--model", "M1"], ["lookup", str(repo / "fw" / "a-copy.bin")]):
        r = runner.invoke(app, ["library", *cmd, "--repo", str(repo)])
        assert r.exit_code == 0, (cmd, r.output)
    assert "maker.dat" in lib.render_markdown(lib.Catalog.load(repo / "firmware-library" / "catalog.json"))


def test_scanning_your_copy_keeps_what_a_published_record_says(repo):
    scan(repo, "--write")
    sha = publish(repo, vendor="Maker", model="M1", version="7")
    assert scan(repo, "--write").exit_code == 0
    r = next(x for x in catalog(repo)["images"] if x["sha256"] == sha)
    assert (r["name"], r["vendor"], r["model"], r["version"], r["provenance"]) == ("maker.dat", "Maker", "M1", "7", {"source": "the maker's page"})
    assert [x["path"] for x in r["locations"]] == ["fw/a-copy.bin", "fw/a.bin"] and r["published"] is True
    assert r["checks"]["parse"] == "ok"  # and the contents were read
    again = (repo / "firmware-library" / "catalog.json").read_bytes()
    scan(repo, "--write")
    assert (repo / "firmware-library" / "catalog.json").read_bytes() == again
    (repo / "fw" / "a.bin").write_bytes(b"other")
    assert runner.invoke(app, ["library", "verify", "--repo", str(repo)]).exit_code == 1
