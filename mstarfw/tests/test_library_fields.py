"""Optional per-version fields (`version_fields` in monitors_manual.json) reach versions.json; without them the output is unchanged;
`library verify` checks `sha256_file`. Synthetic images only."""

from __future__ import annotations

import hashlib
import json

import pytest

from mstarfw.core.errors import MstarfwError
from mstarfw.image import monitors
from test_library_tree import repo, run  # noqa: F401  (fixture reuse)


def _versions(repo):
    out = {}
    for p in (repo / "firmware-library").rglob("versions.json"):
        out[p] = p.read_text()
    return out


def _manual(repo):
    return repo / "firmware-library" / "monitors_manual.json"


def test_no_fields_output_is_unchanged_and_fields_are_added(repo):
    run(repo, "organise", "--write")
    assert run(repo, "monitors", "--write").exit_code == 0
    before = _versions(repo)
    mon_before = (repo / "firmware-library" / "monitors.json").read_text()
    vdoc = json.loads(next(iter(before.values())))
    assert all("source_kind" not in v and "redistribution" not in v for v in vdoc["versions"])
    sha = vdoc["versions"][0]["sha256"]
    man = json.loads(_manual(repo).read_text())
    man["monitors"][0]["version_fields"] = {sha[:12]: {"source_kind": "vendor-download", "source_url": "https://example.invalid/x", "container": "zip",
                                                       "base_for_recipes": ["r1"], "redistribution": "never"}}
    _manual(repo).write_text(json.dumps(man))
    assert run(repo, "monitors", "--write").exit_code == 0
    after = json.loads(next(iter(_versions(repo).values())))
    v = next(x for x in after["versions"] if x["sha256"] == sha)
    assert v["source_kind"] == "vendor-download" and v["container"] == "zip" and v["base_for_recipes"] == ["r1"]
    assert all("source_kind" not in x for x in after["versions"] if x["sha256"] != sha)
    assert (repo / "firmware-library" / "monitors.json").read_text() == mon_before  # monitors.json is unchanged
    man["monitors"][0].pop("version_fields")
    _manual(repo).write_text(json.dumps(man))
    run(repo, "monitors", "--write")
    assert _versions(repo) == before  # removing them returns the exact earlier bytes


@pytest.mark.parametrize("fields", [{"nope": "x"}, {"source_kind": "stolen"}, {"sha256_file": "abc"}, {"base_for_recipes": "r1"}, {"source_url": ""}])
def test_bad_fields_are_refused(fields):
    mon = {"id": "m", "version_fields": {"a" * 12: fields}}
    with pytest.raises(MstarfwError):
        monitors.check_version_fields(mon)
    with pytest.raises(MstarfwError):
        monitors.check_version_fields({"id": "m", "version_fields": {"zz": {"container": "zip"}}})


def test_verify_checks_sha256_file(repo):
    cat = json.loads((repo / "firmware-library" / "catalog.json").read_text())
    sha = next(r["sha256"] for r in cat["images"] if any(not L.get("member_of") for L in r["locations"]))
    man = json.loads(_manual(repo).read_text())
    man["monitors"][0]["version_fields"] = {sha[:12]: {"sha256_file": sha}}
    _manual(repo).write_text(json.dumps(man))
    r = run(repo, "verify")
    assert r.exit_code == 0 and json.loads(r.stdout)["data"]["sha256_file"][0]["state"] in ("ok", "missing")
    man["monitors"][0]["version_fields"] = {sha[:12]: {"sha256_file": hashlib.sha256(b"x").hexdigest()}}
    _manual(repo).write_text(json.dumps(man))
    r = run(repo, "verify")
    assert json.loads(r.stdout)["data"]["sha256_file"][0]["state"] == "unrecorded"
