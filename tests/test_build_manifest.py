"""The build manifest, the assembler and the `build` command. Synthetic images; real images only in memory."""
import copy
import hashlib
import json
import logging
import sys
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mstarfw" / "tests"))
import imagelib  # noqa: E402

from mstarfw import synthetic  # noqa: E402
from mstarfw.build import assemble as asm  # noqa: E402
from mstarfw.build import fields, manifest as man, regions as reg, sealed  # noqa: E402
from mstarfw.commands import build as build_cmd  # noqa: E402
from mstarfw.core.errors import FormatError, RefusedError  # noqa: E402
from mstarfw.image import identify  # noqa: E402

CANARY = bytes.fromhex("c3a1f00d5e77b9042d6e8a13") * 3
runner = CliRunner()
cli = typer.Typer()
build_cmd.register(cli)


class MemRef:
    def __init__(self, blob):
        self.blob, self.length = blob, len(blob)

    def write_into(self, buf, offset):
        buf[offset:offset + self.length] = self.blob


class MemStore:
    """In-memory stand-in for the sealed store (nothing sealed reaches a disk in the real-image test)."""
    def __init__(self, image):
        self.blobs = {hashlib.sha256(image[r.start:r.end]).hexdigest(): image[r.start:r.end] for r in sealed.sealable(image)}

    def ref(self, sha16):
        (blob,) = [b for h, b in self.blobs.items() if h.startswith(sha16)]
        return MemRef(blob)


@pytest.fixture(scope="module")
def image():
    raw = synthetic.build_image(signature=True, raw_partitions={0x817: b"\x00" * 16 + CANARY + b"\x00" * 16})
    return fields.apply(raw)  # the synthetic builder leaves some computed words stale; a stock image has none


@pytest.fixture(scope="module")
def doc(image):
    return man.from_image(image, "synthetic-stock")


@pytest.fixture()
def store(image):
    return MemStore(image)


def _build(doc, store, image, **kw):
    return asm.assemble(doc, store, base=image, **kw)


def test_stock_rebuild_is_byte_identical(doc, store, image):
    b = _build(doc, store, image)
    assert not b.problems and b.data == image
    assert b.info["footprint"]["sectors"] == 0 and b.info["signature"][0]["status"] == "unchanged"
    assert b.info["invariants"]["I1"] == "ok"


def test_stock_rebuild_without_base_for_file_payloads(doc, store, image, tmp_path):
    d = copy.deepcopy(doc)
    for p in d["payload"]:
        (tmp_path / p["id"]).write_bytes(image[man.num(p["start"]):man.num(p["start"]) + man.num(p["length"])])
        p["source"] = p["id"]
    b = asm.assemble(d, store, manifest_dir=tmp_path, no_base=True)
    assert b.data == image and any("no base" in n for n in b.notes)


def test_real_images_rebuild_identically():
    done = 0
    for label, path in sorted(imagelib.real_image_paths().items()):
        if path is None:
            continue
        try:
            data = identify.read_firmware(path)
        except FormatError:
            continue
        d = man.from_image(data, label)
        b = asm.assemble(d, MemStore(data), base=data)
        assert not b.problems and b.data == data, label
        done += 1
    if not done:
        pytest.skip("no real image present")


def test_payload_edit_recomputes_fields_and_marks_signature_stale(doc, store, image, tmp_path):
    d = copy.deepcopy(doc)
    p = next(x for x in d["payload"] if x["id"] == "partition-0820")
    a, n = man.num(p["start"]), man.num(p["length"])
    blob = bytearray(image[a:a + n])
    blob[n // 2] ^= 0x55
    (tmp_path / "p0820.bin").write_bytes(blob)
    p["source"] = "p0820.bin"
    d["expect"] = {"changed_sectors_max": 4, "forbidden": ["0x2000"]}
    b = _build(d, store, image, manifest_dir=tmp_path)
    assert not b.problems and b.data != image and len(b.data) == len(image)
    fields.require_fresh(b.data)
    assert any(f["changed"] for f in b.info["fields"])
    sig = b.info["signature"][0]
    assert sig["status"] == "stale-after-edit"
    t = next(r for r in reg.regions_of(image) if r.id == "trailer-text")
    assert b.data[t.start:t.end] == image[t.start:t.end]  # the signature tail is carried, bit for bit


def test_expect_mismatch_fails_and_cli_writes_nothing(doc, image, tmp_path):
    d = copy.deepcopy(doc)
    p = next(x for x in d["payload"] if x["id"] == "partition-0820")
    a, n = man.num(p["start"]), man.num(p["length"])
    blob = bytearray(image[a:a + n]); blob[3] ^= 1
    (tmp_path / "p.bin").write_bytes(blob)
    p["source"] = "p.bin"
    d["expect"] = {"changed_sectors": 0}
    (tmp_path / "m.json").write_text(json.dumps(d))
    (tmp_path / "base.bin").write_bytes(image)
    out = tmp_path / "out.bin"
    res = runner.invoke(cli, ["build", "run", str(tmp_path / "m.json"), str(out), "--base", str(tmp_path / "base.bin"), "--json"])
    assert res.exit_code == 1 and not out.exists() and "declared exactly 0" in res.output
    d["expect"] = {"changed_sectors_max": 5, "forbidden": ["0x0"]}
    (tmp_path / "m2.json").write_text(json.dumps(d))
    res = runner.invoke(cli, ["build", "run", str(tmp_path / "m2.json"), str(out), "--base", str(tmp_path / "base.bin"), "--json"])
    assert res.exit_code in (0, 1) and out.exists() and out.read_bytes() != image
    again = runner.invoke(cli, ["build", "run", str(tmp_path / "m2.json"), str(out), "--base", str(tmp_path / "base.bin")])
    assert again.exit_code == 3 and "never overwritten" in again.output


def test_invariant_negatives(doc, store, image):
    def mut(f):
        d = copy.deepcopy(doc)
        f(d)
        return d
    gap = mut(lambda d: d["payload"].pop(0))
    assert any("I3" in m and "gap" in m for m in _build(gap, store, image).problems)
    dup = mut(lambda d: d["payload"].append(dict(d["payload"][0])))
    assert any("I3" in m for m in _build(dup, store, image).problems)
    size = mut(lambda d: d["target"].__setitem__("flash_bytes", len(image) + 16))
    assert any("I2" in m for m in _build(size, store, image).problems)
    moved = mut(lambda d: [s for s in d["sealed"] if s["id"] == "partition-0109"][0].__setitem__("start", hex(man.num([s for s in d["sealed"] if s["id"] == "partition-0109"][0]["start"]) + 16)))
    assert any(m.startswith("I1") or "I3" in m for m in _build(moved, store, image).problems)
    other = mut(lambda d: d["base"].__setitem__("sha256_image", "0" * 64))
    assert any("base:" in m for m in _build(other, store, image).problems)


def test_relocated_sealed_region_needs_flag(doc, store, image):
    d = copy.deepcopy(doc)
    s = next(x for x in d["sealed"] if x["id"] == "trailer-text")
    f = d["fill"][0]
    shift = 16  # trailer text moves by 16, the fill after it shrinks: tiles still
    s["start"] = hex(man.num(s["start"]) + shift)
    f["start"] = hex(man.num(f["start"]) + shift)
    d["payload"][-1]["length"] = hex(man.num(d["payload"][-1]["length"]) + shift)
    assert any(m.startswith("I1") for m in _build(d, store, image).problems)


def test_refusals(doc, store, image, tmp_path):
    with pytest.raises(RefusedError, match="pin stage"):
        _build({**doc, "pins": ["boot-crc32"]}, store, image)
    big = copy.deepcopy(doc)
    p = big["payload"][1]
    (tmp_path / "big.bin").write_bytes(b"\0" * (man.num(p["length"]) + 1))
    p["source"] = "big.bin"
    with pytest.raises(RefusedError, match="over by 1"):
        _build(big, store, image, manifest_dir=tmp_path)
    esc = copy.deepcopy(doc)
    esc["payload"][1]["source"] = "../x.bin"
    with pytest.raises(RefusedError, match="leaves the manifest"):
        _build(esc, store, image, manifest_dir=tmp_path)
    with pytest.raises(FormatError):
        _build({**doc, "schema": "x"}, store, image)
    with pytest.raises(RefusedError):
        asm.assemble(doc, store, base=None)  # payloads from base need --base


def test_short_payload_needs_pad(doc, store, image, tmp_path):
    d = copy.deepcopy(doc)
    p = next(x for x in d["payload"] if x["id"] == "partition-0820")
    a, n = man.num(p["start"]), man.num(p["length"])
    (tmp_path / "s.bin").write_bytes(image[a:a + n - 4])
    p["source"] = "s.bin"
    with pytest.raises(RefusedError, match="pad"):
        _build(d, store, image, manifest_dir=tmp_path)
    p["pad"] = "base"
    assert _build(d, store, image, manifest_dir=tmp_path).data == image


def test_missing_store_blob_refused(doc, image):
    with pytest.raises(Exception):
        asm.assemble(doc, MemStore(synthetic.build_image(app_size=7000)), base=image)


def test_canary_never_in_any_report(tmp_path, image, caplog):
    caplog.set_level(logging.DEBUG)
    (tmp_path / "base.bin").write_bytes(image)
    mp = tmp_path / "m.json"
    d = man.from_image(image, "c")
    mp.write_text(json.dumps(d))
    assert CANARY not in mp.read_bytes()
    for fmt in ("text", "json", "md", "html"):
        out = tmp_path / f"o-{fmt}.bin"
        res = runner.invoke(cli, ["build", "run", str(mp), str(out), "--base", str(tmp_path / "base.bin"), "--format", fmt])
        assert res.exit_code == 0, res.output
        assert CANARY not in res.output.encode("latin-1", "ignore") and CANARY.hex() not in res.output
        assert CANARY in out.read_bytes()  # only the image carries it
    assert CANARY.hex() not in caplog.text


def test_init_command_and_manifest_validation(tmp_path, image):
    (tmp_path / "i.bin").write_bytes(image)
    res = runner.invoke(cli, ["build", "init", str(tmp_path / "i.bin"), str(tmp_path / "m.json"), "--json"])
    assert res.exit_code == 0
    d = man.load(tmp_path / "m.json")
    assert d["schema"] == "mstarfw.build/1" and CANARY.hex() not in json.dumps(d)
    assert runner.invoke(cli, ["build", "init", str(tmp_path / "i.bin"), str(tmp_path / "m.json")]).exit_code == 3
    assert man.validate({}) and man.validate({**d, "sealed": [{"id": "x", "hash": "md5:1", "start": 0, "length": 1}]})
    assert man.validate({**d, "expect": {"bogus": 1}}) and man.validate({**d, "base": 3})
    assert man.schema()["properties"]["schema"]["const"] == man.SCHEMA


def test_schema_accepts_generated_manifest(doc):
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(doc, man.schema())
