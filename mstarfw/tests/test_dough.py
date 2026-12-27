"""Golden tests on the real Dough packages and on the Dough-shaped synthetic image.

The archive path comes from MSTARFW_DOUGH_ARCHIVE (default: firmware-library/dough-archive). The tests
skip when the ZIPs are absent or are Git LFS pointers. No vendor bytes are committed; the tests read them in place.
"""

import csv
import hashlib
import os
from pathlib import Path

import pytest

from mstarfw import synthetic
from mstarfw.codecs import resources
from mstarfw.core import containers
from mstarfw.image import extract, identify

REPO = Path(__file__).resolve().parents[2]
MStar_MODELS = {"ES07D02", "ES07D03", "ES07DC9"}


def _archive() -> Path:
    return Path(os.environ.get("MSTARFW_DOUGH_ARCHIVE", REPO / "firmware-library/dough-archive"))


@pytest.fixture(scope="module")
def manifest():
    root = _archive()
    path = root / "MANIFEST.csv"
    if not path.exists():
        pytest.skip(f"Dough archive absent ({root}); set MSTARFW_DOUGH_ARCHIVE")
    with path.open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    first = root / rows[0]["local_path"]
    if not first.exists() or first.read_bytes().startswith(identify.LFS_PREFIX):
        pytest.skip("Dough ZIPs are absent or Git LFS pointers (run git lfs pull in the archive)")
    return root, rows


def _scaler_rows(rows):
    seen, out = set(), []
    for r in rows:
        if r["component"] == "scaler" and set(r["models"].split("|")) & MStar_MODELS and r["sha256"] not in seen:
            seen.add(r["sha256"])
            out.append(r)
    return out


@pytest.mark.needs_dump
def test_every_zip_matches_the_manifest(manifest):
    root, rows = manifest
    assert len(rows) == 45
    for r in rows:
        p = root / r["local_path"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == r["sha256"], r["local_path"]
        assert p.stat().st_size == int(r["size_bytes"])


@pytest.mark.needs_dump
def test_mstar_scaler_packages_parse_and_rebuild(manifest):
    root, rows = manifest
    scalers = _scaler_rows(rows)
    assert len(scalers) == 13
    for r in scalers:
        data = identify.read_firmware(root / r["local_path"])
        img = containers.parse_image(data)
        assert all(img.checks.values()), r["local_path"]
        assert img.descriptor_at == 0x10000 and img.prefix == 0x30080 and img.table_at == 0x32080
        assert containers.assemble(img, {}) == data, r["local_path"]
        assert img.rest == b"" and 1 <= len(img.gap) <= 7
        assert img.partitions[0x109].opaque_reason and img.partitions[0x109].entry.length == 0x20008
        ids = set(img.partitions)
        assert {0x110, 0x111, 0x112, 0x120, 0x121, 0x122, 0x817, 0x827, 0xD000} <= ids
        assert not ids & {0x810, 0x820, 0x880}
        # 0x10F (front-end code) is in every package except the 1169 betas
        assert (0x10F in ids) == ("1169" not in r["local_path"])


@pytest.mark.needs_dump
def test_dough_fonts_store_only_the_rows_inside_each_box(manifest):
    root, rows = manifest
    r = next(x for x in _scaler_rows(rows) if x["version"] == "108" and x["component"] == "scaler")
    img = containers.parse_image(identify.read_firmware(root / r["local_path"]))
    for ident in (0x110, 0x111, 0x120, 0x121):
        assert resources.Font.parse(img.partitions[ident].content).glyphs == []
    for ident, n in ((0x112, 228), (0x122, 303)):
        f = resources.Font.parse(img.partitions[ident].content)
        assert f.serialise() == img.partitions[ident].content
        assert f.bpp == 1 and f.width == f.height == 18 and f.stride == 54
        assert f.boxed and len(f.glyphs) == n
        assert [len(g) for g in f.glyphs] == [f.row_bytes * box[3] for box in f.bbox]


@pytest.mark.needs_dump
def test_dough_extract_writes_the_menu_partitions_and_nothing_closed(manifest, tmp_path):
    """0817 and 0827 are menu pictures and texts in this listed file, so extract writes them; the closed ones stay out."""
    root, rows = manifest
    r = next(x for x in _scaler_rows(rows) if x["version"] == "108")
    data = identify.read_firmware(root / r["local_path"])
    m = extract.extract_image(data, tmp_path / "out")
    written = {p.name for p in (tmp_path / "out" / "parts").iterdir()}
    assert written == {"0110.bin", "0111.bin", "0112.bin", "0120.bin", "0121.bin", "0122.bin", "0817.bin", "0827.bin"}
    opaque = {p["id"] for p in m["parts"] if "opaque" in p}
    assert {"0109", "010f", "d000"} <= opaque


@pytest.mark.needs_dump
def test_dough_v108_verify_rebuilds_identically(manifest):
    root, rows = manifest
    r = next(x for x in _scaler_rows(rows) if x["version"] == "108")
    data = identify.read_firmware(root / r["local_path"])
    rep = extract.verify_image(data)
    assert rep.identical and rep.application.method == "gzip133"
    assert {p.method for p in rep.parts} <= {"gzip133", "opaque", "raw"}  # nothing needs symbol replay


@pytest.mark.needs_dump
@pytest.mark.slow
def test_all_dough_mstar_packages_verify(manifest):
    root, rows = manifest
    for r in _scaler_rows(rows):
        assert extract.verify_image(identify.read_firmware(root / r["local_path"])).identical, r["local_path"]


@pytest.mark.needs_dump
def test_other_dough_packages_are_not_mstar_images(manifest):
    root, rows = manifest
    others = [r for r in rows if r["component"] == "scaler" and not set(r["models"].split("|")) & MStar_MODELS
              and not r["local_path"].endswith("beta006.zip")]
    assert len(others) == 21
    for r in others:
        ident = identify.identify(root / r["local_path"])
        assert ident.kind == "zip" and ident.details["inner"]["kind"] == "unknown", r["local_path"]


# ---- synthetic, no vendor bytes ----------------------------------------------------------------------------


def test_dough_like_synthetic_round_trips():
    data = synthetic.build_dough_like()
    img = containers.parse_image(data)
    assert all(img.checks.values()) and img.rest == b"" and len(img.gap) == 5
    assert containers.assemble(img, {}) == data
    assert extract.verify_image(data).identical
    assert resources.Font.parse(img.partitions[0x112].content).stride == 54


def test_tight_font_round_trip_and_pixels():
    f = resources.Font.parse(synthetic.make_tight_font(6))
    assert f.serialise() == synthetic.make_tight_font(6)
    assert len(f.glyph_pixels(5)) == 18 and len(f.glyph_pixels(5)[0]) == 18
    assert f.glyph_pixels(0) == f.glyph_pixels(0) and f.glyph_pixels(f.index(0x41 + 5)) == f.glyph_pixels(5)
    assert f.glyph_pixels(1) == f.glyph_pixels(1) and f.pack_glyph(f.glyph_pixels(1)) != b""


def test_unrecognised_compressed_partition_is_not_written(tmp_path):
    img = synthetic.build_image({0x110: synthetic.make_font(2), 0x7777: b"not a container " * 8})
    m = extract.extract_image(img, tmp_path / "o")
    rec = next(p for p in m["parts"] if p["id"] == "7777")
    assert "opaque" in rec and not (tmp_path / "o/parts/7777.bin").exists()
