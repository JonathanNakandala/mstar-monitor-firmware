import io
import json
import zipfile

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.codecs import resources
from mstarfw.core import containers
from mstarfw.core.checksums import crc16_partition, crc32_boot
from mstarfw.core.errors import BoundsError, FormatError, RefusedError
from mstarfw.core.io import Reader
from mstarfw.image import extract, identify

runner = CliRunner()


def test_checksums_known_values():
    assert crc32_boot(b"") == 0
    assert crc32_boot(b"123456789") == 0x89A1897F  # CRC-32/MPEG-2 check value is 0x0376E6E7 before the final xor
    assert crc16_partition(b"123456789") == 0xFEE8  # CRC-16/UMTS (poly 0x8005, init 0, not reflected)


def test_reader_bounds():
    r = Reader(b"\1\2\3\4")
    assert r.u32be() == 0x01020304
    with pytest.raises(BoundsError):
        r.u8()
    with pytest.raises(BoundsError):
        Reader(b"ab").slice(1, 5)


def test_synthetic_parse_assemble_identity(synth):
    img = containers.parse_image(synth)
    assert all(img.checks.values())
    assert containers.assemble(img, {}) == synth
    assert {p.entry.ident for p in img.partitions.values() if p.opaque_reason} == {0x109, 0xD000}


def test_verify_synthetic(synth):
    r = extract.verify_image(synth)
    assert r.identical and r.application.method in ("zlib", "gzip133")  # tiny content: both encoders agree


def test_identify_kinds(synth):
    assert identify.identify(synth).kind == "mstar-image"
    assert identify.identify(synthetic.make_bitmaps()).kind == "mst-bitmaps"
    assert identify.identify(b"version https://git-lfs.github.com/spec/v1\noid sha256:00\nsize 1\n").kind == "lfs-pointer"
    assert identify.identify(b"\0" * 100).kind == "unknown"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", "x")
        z.writestr("ES07D03_USB_update.bin", synth)
    r = identify.identify(buf.getvalue())
    assert r.kind == "zip" and r.details["inner"]["kind"] == "mstar-image"
    with pytest.raises(FormatError):
        containers.parse_image(b"\0" * 100)


def test_extract_writes_parts_and_never_pm_or_0109(synth, tmp_path):
    out = tmp_path / "out"
    m = extract.extract_image(synth, out)
    files = [p for p in out.rglob("*") if p.is_file()]
    blob = b"".join(p.read_bytes() for p in files)
    assert b"SECRET-PM-CODE" not in blob and b"SECURE-R2-MARK" not in blob
    assert not any("0109" in p.name for p in files if p.parent.name == "parts")
    ids = {p["id"]: p for p in m["parts"]}
    assert "opaque" in ids["0109"] and "file" not in ids["0109"] and "sha256" not in ids["0109"]
    assert m["opaque"][0]["offset"] == 0 and m["opaque"][0]["length"] == 0x30080
    assert "sha256" not in m["opaque"][0]
    assert (out / "parts/0810.bin").read_bytes() == synthetic.make_bitmaps()
    assert list((out / "images/0810").glob("*.png")) and (out / "strings/0820.json").exists()
    assert json.loads((out / "manifest.json").read_text())["parts"]
    for p in files:
        assert out.resolve() in p.resolve().parents


def test_extract_refuses_overwrite(synth, tmp_path):
    (tmp_path / "x").write_text("keep")
    with pytest.raises(RefusedError):
        extract.extract_image(synth, tmp_path)
    extract.extract_image(synth, tmp_path, force=True)


def test_unrecognised_raw_partition_is_opaque(tmp_path):
    img = synthetic.build_image({0x110: synthetic.make_font(2)})
    # turn partition 0110 into a raw (flags 0) partition: key-like material must not be extracted
    parsed = containers.parse_image(img)
    e = parsed.partitions[0x110].entry
    raw = bytearray(img)
    i = [x.ident for x in parsed.entries].index(0x110)
    raw[parsed.table_at + 14 + 11 * i + 10] = 0
    raw[e.address : e.address + 16] = b"KEYMATERIAL-RAW!"
    m = extract.extract_image(bytes(raw), tmp_path / "o")
    rec = next(p for p in m["parts"] if p["id"] == "0110")
    assert "opaque" in rec and b"KEYMATERIAL" not in b"".join(p.read_bytes() for p in (tmp_path / "o").rglob("*") if p.is_file())


def test_replace_partition_same_size_and_resize(synth):
    new = synthetic.make_bitmaps(sizes=((8, 6, 1), (5, 5, 4), (7, 3, 2), (4, 4, 3)), seed=77)
    out, rep = extract.replace_partition(synth, 0x810, new, allow_resize=True)
    img = containers.parse_image(out)
    assert all(img.checks.values()) and img.partitions[0x810].content == new
    assert img.partitions[0x820].content == containers.parse_image(synth).partitions[0x820].content
    big = bytes(range(256)) * 400
    with pytest.raises(RefusedError):
        extract.replace_partition(synth, 0x820, big)
    out2, rep2 = extract.replace_partition(synth, 0x820, big, allow_resize=True)
    assert rep2["moved_later_partitions"] and all(containers.parse_image(out2).checks.values())
    assert containers.parse_image(out2).partitions[0x820].content == big


def test_replace_refuses_opaque_and_signature(synth):
    with pytest.raises(RefusedError):
        extract.replace_partition(synth, 0x109, b"x")
    signed = synthetic.build_image(signature=True)
    with pytest.raises(RefusedError):
        extract.replace_partition(signed, 0x810, synthetic.make_bitmaps())
    out, _ = extract.replace_partition(signed, 0x810, synthetic.make_bitmaps(), acknowledge_possible_signature=True)
    assert containers.parse_image(out).rest.startswith(b"0123456789abcdef")


def test_replace_keeps_boot_area(synth):
    out, _ = extract.replace_partition(synth, 0x810, synthetic.make_bitmaps(seed=5), allow_resize=True)
    assert out[:0x10000] == synth[:0x10000] and out[0x10020:0x30080] == synth[0x10020:0x30080]


def test_cli_end_to_end(synth, tmp_path):
    fw = tmp_path / "fw.bin"
    fw.write_bytes(synth)
    assert runner.invoke(app, ["identify", str(fw)]).exit_code == 0
    r = runner.invoke(app, ["list", str(fw)])
    assert r.exit_code == 0 and "opaque" in r.output
    r = runner.invoke(app, ["extract", str(fw), "--out", str(tmp_path / "x")])
    assert r.exit_code == 0, r.output
    assert runner.invoke(app, ["extract", str(fw), "--out", str(tmp_path / "x")]).exit_code == 3
    r = runner.invoke(app, ["verify", str(fw)])
    assert r.exit_code == 0 and "identical: True" in r.output
    # edit a picture, rebuild
    from mstarfw.formats import images

    resources.BitmapContainer.parse((tmp_path / "x/parts/0810.bin").read_bytes())
    (tmp_path / "new.png").write_bytes(images.png_encode(5, 5, bytes([10, 20, 30, 255]) * 25))
    r = runner.invoke(app, ["encode", str(tmp_path / "x/parts/0810.bin"), "--index", "1", "--png", str(tmp_path / "new.png"),
                            "--out", str(tmp_path / "part.bin")])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["replace", str(fw), "--part", "0810", "--content", str(tmp_path / "part.bin"), "--out",
                            str(tmp_path / "new.bin"), "--allow-resize"])
    assert r.exit_code == 0, r.output
    new = containers.parse_image((tmp_path / "new.bin").read_bytes())
    assert resources.BitmapContainer.parse(new.partitions[0x810].content).bitmaps[1].data[:4] == bytes([30, 20, 10, 255])
    assert runner.invoke(app, ["replace", str(fw), "--part", "0810", "--content", str(tmp_path / "part.bin"), "--out",
                               str(tmp_path / "new.bin")]).exit_code == 3  # exists
    lfs = tmp_path / "lfs.zip"
    lfs.write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:aa\nsize 9\n")
    assert runner.invoke(app, ["list", str(lfs)]).exit_code == 3


def test_library_never_configures_logging():
    import subprocess
    import sys

    code = ("import structlog, logging; from mstarfw import synthetic, extract, containers, identify, cli;"
            "d=synthetic.build_image(); extract.verify_image(d); identify.identify(d);"
            "import sys; sys.exit(1 if structlog.is_configured() or logging.getLogger().handlers else 0)")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True).returncode == 0
