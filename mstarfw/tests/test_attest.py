"""Release attestation of a built image. Synthetic images only (no vendor image needed); goldens in tests/golden/attest/."""
import copy
import hashlib
import json
import os
import re
from pathlib import Path

import pytest

from mstarfw import synthetic
from mstarfw.build import attest, fields, sealed
from mstarfw.build import manifest as man
from mstarfw.core.errors import RefusedError
from mstarfw.report import FORMATS, render

GOLDEN = Path(__file__).parent / "golden" / "attest"
CANARY = bytes.fromhex("c3a1f00d5e77b9042d6e8a13") * 3


class MemRef:
    def __init__(self, blob):
        self.blob, self.length = blob, len(blob)

    def write_into(self, buf, offset):
        buf[offset:offset + self.length] = self.blob


class MemStore:
    def __init__(self, image):
        self.blobs = {hashlib.sha256(image[r.start:r.end]).hexdigest(): image[r.start:r.end] for r in sealed.sealable(image)}

    def ref(self, sha16):
        (blob,) = [b for h, b in self.blobs.items() if h.startswith(sha16)]
        return MemRef(blob)


@pytest.fixture(scope="module")
def image():
    raw = synthetic.build_image(signature=True, raw_partitions={0x817: b"\x00" * 16 + CANARY + b"\x00" * 16})
    return fields.apply(raw)


@pytest.fixture(scope="module")
def doc(image):
    return man.from_image(image, "synthetic-stock")


@pytest.fixture(scope="module")
def store(image):
    return MemStore(image)


@pytest.fixture(scope="module")
def att(doc, store, image):
    return attest.attest(doc, store, base=image)


# ---------------------------------------------------------------- determinism and shape


def test_two_builds_are_byte_identical(doc, store, image, att):
    again = attest.attest(copy.deepcopy(doc), store, base=image)
    assert attest.render_json(again) == attest.render_json(att)
    assert again["attest_sha256"] == att["attest_sha256"]
    assert attest.diff(att, again) == []


def test_stock_rebuild_attests_the_stock_image(att, image):
    assert att["output"]["sha256"] == hashlib.sha256(image).hexdigest()
    assert att["footprint"]["sectors"] == 0
    assert all(f["placed"] is not None for f in att["computed"])  # `recomputed` marks words the field table changed after placement
    assert att["signature"][0]["status"] == "unchanged"
    assert att["verifiers"]["verdict"] in ("pass", "warn")
    assert not att["verifiers"]["complete"] and {s["id"] for s in att["verifiers"]["skipped"]} == {"V10-boot-judge"}
    assert attest.is_sealed_consistent(att)
    assert attest.check_image(att, image) == []


def test_every_manifest_region_is_recorded(att, doc):
    ids = {r["id"] for r in att["output"]["regions"]}
    assert {e["id"] for e in doc["sealed"] + doc["payload"] + doc["computed"]} <= ids
    assert [s["hash"] for s in att["inputs"]["sealed"]] == [s["hash"] for s in doc["sealed"]]
    assert len(att["computed"]) >= 19


def _validate(v, s, path="$"):
    """A small subset of JSON Schema (jsonschema is not installed): type, const, enum, pattern, required, properties, items."""
    errs = []
    t = s.get("type")
    if t:
        ts = t if isinstance(t, list) else [t]
        py = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "null": type(None)}
        if not any(isinstance(v, py[x]) and not (x == "integer" and isinstance(v, bool)) for x in ts):
            return [f"{path}: type {t}, got {type(v).__name__}"]
    if "const" in s and v != s["const"]:
        errs.append(f"{path}: const")
    if "enum" in s and v not in s["enum"]:
        errs.append(f"{path}: enum")
    if "pattern" in s and isinstance(v, str) and not re.search(s["pattern"], v):
        errs.append(f"{path}: pattern {s['pattern']}")
    if isinstance(v, dict):
        errs += [f"{path}: missing {k}" for k in s.get("required", []) if k not in v]
        for k, sub in s.get("properties", {}).items():
            if k in v:
                errs += _validate(v[k], sub, f"{path}.{k}")
        if isinstance(s.get("additionalProperties"), dict):
            for k, x in v.items():
                errs += _validate(x, s["additionalProperties"], f"{path}.{k}")
    if isinstance(v, list) and isinstance(s.get("items"), dict):
        for n, x in enumerate(v):
            errs += _validate(x, s["items"], f"{path}[{n}]")
    return errs


def test_attestation_matches_its_schema(att):
    assert _validate(att, attest.schema()) == []


def test_schema_rejects_damage(att):
    bad = copy.deepcopy(att)
    del bad["output"]["sha256"]
    bad["verifiers"]["verdict"] = "great"
    assert len(_validate(bad, attest.schema())) >= 2


# ---------------------------------------------------------------- no secrets


def test_no_sealed_byte_no_key_material(att, image, doc):
    text = attest.render_json(att)
    for fmt in FORMATS:
        text += render(attest.to_report(att), fmt)
    assert CANARY.hex() not in text.lower()
    # no long run of image bytes in hex: only 16- and 64-hex hashes appear
    for run in re.findall(r"[0-9a-f]{20,}", text):
        assert len(run) == 64, run[:20]
    # the signature tail (stage-2 / ecdsa string) is not copied
    sig = [s for s in doc["sealed"] if s["id"] == "trailer-text"][0]
    blob = image[man.num(sig["start"]):man.num(sig["start"]) + man.num(sig["length"])]
    assert blob.hex() not in text.lower() and blob not in text.encode("latin-1", "ignore")
    assert "sha256" in text and all(k not in att for k in ("bytes", "blob"))


def test_hashes_of_key_partitions_are_only_the_manifests(att, doc):
    # sealed entries carry the manifest hash verbatim; nothing else about the sealed regions is added
    for s, d in zip(att["inputs"]["sealed"], doc["sealed"]):
        assert set(s) == {"id", "start", "length", "hash", "overlay"} and s["hash"] == d["hash"]


# ---------------------------------------------------------------- change one input, exactly the dependent entries move


def _payload_doc(doc, image, tmp_path, pid, edit):
    d = copy.deepcopy(doc)
    d["expect"] = {"changed_sectors_max": 64}
    for p in d["payload"]:
        a, n = man.num(p["start"]), man.num(p["length"])
        blob = bytearray(image[a:a + n])
        if p["id"] == pid:
            edit(blob)
        (tmp_path / p["id"]).write_bytes(bytes(blob))
        p["source"] = p["id"]
    return d


def test_changing_one_payload_changes_only_dependent_entries(doc, store, image, tmp_path):
    pids = [p["id"] for p in doc["payload"]]
    victim = next(i for i in pids if i.startswith("partition-"))
    d0 = _payload_doc(doc, image, tmp_path, "none", lambda b: None)
    a0 = attest.attest(d0, store, base=image, manifest_dir=tmp_path)

    def poke(b):
        b[len(b) // 2] ^= 0x5A
    d1 = _payload_doc(doc, image, tmp_path, victim, poke)
    a1 = attest.attest(d1, store, base=image, manifest_dir=tmp_path)
    changed = attest.diff(a0, a1)
    assert f"inputs.payload:{victim}" in changed and f"output.region:{victim}" in changed and "output:image" in changed
    # no other payload, no sealed entry, no other region moved
    assert not [c for c in changed if c.startswith("inputs.sealed")]
    for other in pids:
        if other != victim:
            assert f"inputs.payload:{other}" not in changed
            assert f"output.region:{other}" not in changed
    for s in doc["sealed"]:
        assert f"output.region:{s['id']}" not in changed
    # every changed computed field is one whose declared inputs cover the poked byte or that depends on such a field
    moved = {c.split(":", 1)[1] for c in changed if c.startswith("computed:")}
    by_id = {f["id"]: f for f in a1["computed"]}
    a, n = man.num(next(p for p in doc["payload"] if p["id"] == victim)["start"]), man.num(next(p for p in doc["payload"] if p["id"] == victim)["length"])
    byte = a + n // 2

    def hit(fid, seen=()):
        f = by_id[fid]
        if any(int(x, 16) <= byte < int(y, 16) for x, y in f["inputs"]):
            return True
        return any(hit(dep, seen + (fid,)) for dep in f["deps"] if dep in by_id and dep not in seen)
    assert moved <= {f["id"] for f in a1["computed"] if hit(f["id"])}
    assert attest.diff(a0, a0) == [] and a0["attest_sha256"] != a1["attest_sha256"]


def test_changing_the_manifest_changes_the_manifest_hash_only_at_first(doc, store, image):
    d = copy.deepcopy(doc)
    d["name"] = "renamed"
    a = attest.attest(d, store, base=image)
    b = attest.attest(doc, store, base=image)
    # the name and manifest hash move, and the one verifier that reads the manifest (V08) with its report hash; nothing else
    assert attest.diff(a, b) == ["inputs:manifest_sha256", "name", "verifier:V08-manifest", "verifiers:report_sha256"]


def test_changing_the_base_changes_base_and_footprint(doc, store, image, tmp_path):
    d = _payload_doc(doc, image, tmp_path, "none", lambda b: None)
    with_base = attest.attest(d, store, base=image, manifest_dir=tmp_path)
    without = attest.attest(d, store, base=None, manifest_dir=tmp_path, no_base=True)
    assert without["inputs"]["base"] is None and any("no base" in n for n in without["notes"])
    assert without["output"]["sha256"] == with_base["output"]["sha256"]  # same manifest and payload files: same image
    ch = attest.diff(with_base, without)
    assert "inputs:base" in ch and "invariants" in ch and "signature" in ch and "output:image" not in ch
    assert not [c for c in ch if c.startswith(("computed:", "output.region:", "inputs.sealed", "inputs.payload"))]


# ---------------------------------------------------------------- image check


def test_check_image_catches_a_changed_byte_and_a_tampered_attestation(att, image):
    bad = bytearray(image)
    bad[len(bad) // 3] ^= 1
    probs = attest.check_image(att, bytes(bad))
    assert any("image sha256" in p for p in probs)
    forged = copy.deepcopy(att)
    forged["output"]["sha256"] = "0" * 64
    assert any("attest_sha256" in p for p in attest.check_image(forged, image))
    assert not attest.is_sealed_consistent(forged)


def test_a_failed_build_has_no_attestation(doc, store, image):
    d = copy.deepcopy(doc)
    d["expect"] = {"changed_sectors": 5}
    with pytest.raises(RefusedError):
        attest.attest(d, store, base=image)


# ---------------------------------------------------------------- renderers and goldens


def _golden_texts(att):
    # data-table file hashes move whenever a table is edited; the goldens do not pin them
    d = copy.deepcopy(att)
    for t in d["toolchain"]["tables"].values():
        t["sha256"] = "T" * 64
    d = attest.seal({k: v for k, v in d.items() if k != "attest_sha256"})
    rep = attest.to_report(d)
    return {"attest.json": attest.render_json(d), "attest.txt": render(rep, "text") + "\n", "attest.md": render(rep, "md"), "attest.html": render(rep, "html"),
            "attest.report.json": render(rep, "json") + "\n"}


@pytest.mark.parametrize("name", ["attest.json", "attest.txt", "attest.md", "attest.html", "attest.report.json"])
def test_golden(att, name):
    got = _golden_texts(att)[name]
    path = GOLDEN / name
    if os.environ.get("UPDATE_GOLDEN") == "attest":
        GOLDEN.mkdir(parents=True, exist_ok=True)
        path.write_text(got, encoding="utf-8")
    assert path.exists(), f"missing golden {path}; run with UPDATE_GOLDEN=attest"
    assert got == path.read_text(encoding="utf-8")


@pytest.mark.parametrize("fmt", FORMATS)
def test_renderers(att, fmt):
    out = render(attest.to_report(att), fmt)
    assert att["output"]["sha256"][:16] in out or fmt == "json"
    if fmt == "json":
        j = json.loads(out)
        assert j["command"] == "attest" and j["data"]["attest_sha256"] == att["attest_sha256"]
    if fmt == "html":
        assert "<script" not in out and out.startswith("<!DOCTYPE html>")


def test_typer_commands(att, doc, store, image, tmp_path, monkeypatch):
    import typer
    from typer.testing import CliRunner

    app = typer.Typer()
    attest.register(app)
    r = CliRunner()
    p = tmp_path / "a.json"
    p.write_text(attest.render_json(att))
    res = r.invoke(app, ["attest", "show", str(p), "--format", "md"])
    assert res.exit_code in (0, 1) and att["attest_sha256"] in res.output
    q = tmp_path / "b.json"
    other = copy.deepcopy(att)
    other["name"] = "other"
    q.write_text(attest.render_json(attest.seal(other)))
    res = r.invoke(app, ["attest", "diff", str(p), str(q), "--json"])
    assert json.loads(res.output)["data"]["differing"] == ["name"]
    # `make` takes the sealed regions from the base image: refuse cleanly without one
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps(doc))
    res = r.invoke(app, ["attest", "make", str(mf), "--json"])
    assert res.exit_code == 3 and "error" in res.output
