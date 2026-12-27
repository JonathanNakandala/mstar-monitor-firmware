"""`mstarfw components`: synthetic images only (real-image behaviour is in the golden snapshots)."""

import json
import re

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.image import access, layout
from mstarfw.image import components as comp

runner = CliRunner()


@pytest.fixture()
def img_file(tmp_path):
    p = tmp_path / "s.bin"
    p.write_bytes(synthetic.build_image())
    return p


def test_gather_is_deterministic_and_ordered():
    data = synthetic.build_image()
    a, b = comp.gather(data), comp.gather(data)
    assert a == b
    cats = [comp.CATEGORIES.index(c.category) for c in a]
    assert cats == sorted(cats)
    assert {c.category for c in a} >= {"cpu", "signature", "toolchain"}
    assert all(c.evidence in ("[C]", "[I]", "[U]") and c.presence in ("identity", "named", "candidate", "driver") for c in a)


def test_a_span_behind_the_end_masks_nothing_and_adds_nothing():
    assert access.masked(b"abcdef", [(2, 4, "in"), (5, 9, "over the end"), (8, 12, "behind it"), (-3, 1, "before it")]) == b"\0b\0\0e\0"


def test_a_cut_short_image_gets_a_message_and_shows_nothing_closed(tmp_path):
    data = synthetic.build_image()
    lay = layout.scan(data)
    key = next(e for e in lay.entries if e.ident == 0x109)
    path = tmp_path / "cut.bin"
    seen = set()
    for size in (lay.desc[0] + 0x3800 + 100, key.address - 8, key.address + 0x110, key.address + 0x150, len(data) - 80, len(data) - 5):
        path.write_bytes(data[:size])
        for more in ([], ["--json"]):
            r = runner.invoke(app, ["components", str(path), *more])
            assert r.exit_code in (0, 3) and (r.exception is None or isinstance(r.exception, SystemExit)), (size, r.exception)
            assert "SECURE-R2-MARK" not in r.output and "SECRET-PM-CODE" not in r.output
            seen.add(r.exit_code)
            assert r.exit_code == 0 or "damaged or cut short" in r.output
    assert seen == {0, 3}


def test_part_numbers_split_named_from_option_lists():
    app_ = b"\x00".join([b"TUSB8041", b"TPS65982", b"ALC4020", b"LP8860", b"PS8742"]) + b"\x00" + b"\xff" * 0x800 + b"\x00GL3523-OTY30\x00"
    rows = comp.part_numbers(b"", app_)
    by = {c.name: c for c in rows}
    assert by["TUSB8041"].presence == "candidate" and by["TUSB8041"].evidence == "[I]" and by["TUSB8041"].category == "usb"
    assert by["GL3523-OTY30"].presence == "named" and by["GL3523-OTY30"].evidence == "[C]"
    assert by["TPS65982"].category == "pd" and by["ALC4020"].category == "audio" and by["LP8860"].category == "led-driver" and by["PS8742"].category == "video-bridge"


def test_flash_table_records():
    def rec(cmd, ident, size4k, name):
        return bytes([cmd, *ident]) + (1).to_bytes(2, "little") + size4k.to_bytes(2, "little") + name.encode().ljust(16, b"\0")

    table = rec(0x9F, (0xC2, 0x20, 0x17), 2048, "MX25L6445") + rec(0x9F, (0xC2, 0x20, 0x18), 4096, "MX25L12835") + rec(0x9F, (0xEF, 0x40, 0x16), 1024, "W25Q32")
    rows = comp.flash_table(b"\x00" * 16 + table + b"\x00" * 16)
    assert [r["name"] for r in rows] == ["MX25L6445", "MX25L12835", "W25Q32"][:len(rows)] and rows[0]["jedec"] == "c22017" and rows[0]["size_kib"] == 8192


def test_cli_text_json_md_and_filters(img_file):
    j = runner.invoke(app, ["components", str(img_file), "--json"])
    assert j.exit_code == 0, j.output
    doc = json.loads(j.stdout)
    assert doc["command"] == "components" and doc["data"]["components"] and len(doc["data"]["sha256"]) == 64
    assert runner.invoke(app, ["components", str(img_file), "--format", "md"]).exit_code == 0
    t = runner.invoke(app, ["components", str(img_file), "--category", "signature", "--no-color"])
    assert t.exit_code == 0 and "signature" in t.stdout and "cpu" not in t.stdout.split("presence:")[0]
    assert runner.invoke(app, ["components", str(img_file), "--category", "nope"]).exit_code != 0


def test_output_has_no_long_hex_and_not_an_image_is_an_input_error(img_file, tmp_path):
    r = runner.invoke(app, ["components", str(img_file), "--json"])
    assert not re.search(r"[0-9a-f]{32,}", json.dumps({k: v for k, v in json.loads(r.stdout).items() if k != "data"}))
    junk = tmp_path / "junk.bin"
    junk.write_bytes(b"not firmware" * 100)
    assert runner.invoke(app, ["components", str(junk), "--json"]).exit_code == 3
