"""`mstarfw map --svg` (kinds of data, synthetic images only) and the pictures that `scripts/gen_flash_map.py` keeps."""

import importlib.util
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core import containers
from mstarfw.image import flashmap, flashmap_kinds

ROOT = Path(__file__).resolve().parents[2]
runner = CliRunner()


def run(*args):
    return runner.invoke(app, [str(a) for a in args])


def script():
    spec = importlib.util.spec_from_file_location("gen_flash_map", ROOT / "scripts" / "gen_flash_map.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_parts_are_contiguous_and_named_like_the_map(synth):
    image = containers.parse_image(synth)
    parts = flashmap_kinds.parts(image)
    assert parts[0]["offset"] == 0 and sum(p["length"] for p in parts) == len(synth)
    assert all(a["offset"] + a["length"] == b["offset"] for a, b in zip(parts, parts[1:]))
    names = {p["name"] for p in parts}
    assert {e["name"] for e in flashmap.extents(image) if e["kind"] not in ("gap", "free")} <= names
    by_name = {p["name"]: p for p in parts}
    assert by_name["partition 0109"]["kind"] == "protected" and by_name["partition 0109"]["length"] == 131080
    assert by_name["partition 0810"]["kind"] == "menu" and by_name["partition d000"]["kind"] == "check"


def test_bytes_behind_the_image_are_empty_or_unknown(synth):
    parts = flashmap_kinds.parts(containers.parse_image(synth + bytes(8192) + b"\x5a" * 8192 + b"\xff" * 8192))
    tail = [p for p in parts if p["offset"] >= len(synth)]
    assert [p["kind"] for p in tail if p["length"] >= 4096][-2:] == ["unknown", "empty"]
    assert "signature" not in {p["kind"] for p in parts}


def test_svg_option_writes_every_region_and_keeps_the_text(tmp_path, synth_file):
    out = tmp_path / "m.svg"
    plain, both = run("map", synth_file), run("map", synth_file, "--svg", out)
    assert both.exit_code == 0 and both.stdout == plain.stdout
    text = out.read_text(encoding="utf-8")
    assert ET.fromstring(text).tag.endswith("svg")
    for part in flashmap_kinds.parts(containers.parse_image(synth_file.read_bytes())):
        assert f"{part['offset']:#09x}" in text and part["name"] in text
    assert "SECURE-R2-MARK" not in text and "SECRET-PM-CODE" not in text and "a5a5a5a5" not in text
    assert text.count("http") == 1
    assert run("map", synth_file, "--svg", out).exit_code == 3 and out.read_text(encoding="utf-8") == text


def test_two_files_two_bars(tmp_path):
    a, b, out = tmp_path / "a.bin", tmp_path / "b.bin", tmp_path / "m.svg"
    a.write_bytes(synthetic.build_image())
    b.write_bytes(synthetic.build_dough_like())
    assert run("map", a, b, "--svg", out, "--no-runs", "--quiet").exit_code == 0
    assert out.read_text(encoding="utf-8").count('fill="none" stroke="#767676"') == 2


def test_committed_pictures_are_up_to_date():
    assert script().main(["--check"]) == 0


def test_a_changed_value_is_noticed(monkeypatch, tmp_path):
    gen = script()
    from fwtool import layout

    monkeypatch.setattr(layout, "MODULE_AREA", layout.MODULE_AREA + layout.SECTOR)
    assert gen.main(["--check"]) == 1
    monkeypatch.undo()
    data = json.loads(gen.DATA.read_text(encoding="utf-8"))
    data["files"][0]["parts"][0]["length"] += 1
    changed = tmp_path / "maps.json"
    changed.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(gen, "DATA", changed)
    assert gen.main(["--check"]) == 1


def test_addresses_out_of_order_are_refused(monkeypatch):
    gen = script()
    from fwtool import layout

    monkeypatch.setattr(layout, "CODE_COPIES", (layout.CODE_COPIES[1], layout.CODE_COPIES[0]))
    with pytest.raises(ValueError, match="no longer in the order"):
        gen.dell_svg()


def test_the_map_names_the_tools_addresses():
    gen = script()
    from fwtool import layout

    picture = gen.DELL_SVG.read_text(encoding="utf-8")
    for lo, hi in [*gen.ranges("refuse"), *((c, c + layout.CODE_COPY_BYTES) for c in layout.CODE_COPIES)]:
        assert f"{lo:#08x}-{hi:#08x}" in picture
    assert "For this model only" in picture


def test_committed_data_holds_no_bytes_and_no_hashes():
    data = script().DATA.read_text(encoding="utf-8")
    assert not re.search(r"[0-9a-f]{16}", data.lower()) and "sha" not in data.lower()
    for f in json.loads(data)["files"]:
        assert sum(p["length"] for p in f["parts"]) == f["size"]
        assert all(set(p) <= {"offset", "length", "kind", "name", "what", "unpacked"} for p in f["parts"])


def test_importing_the_script_loads_no_device_library():
    before = set(sys.modules)
    script()
    loaded = {m.split(".")[0] for m in set(sys.modules) - before}
    assert not loaded & {"usb", "hid", "hidapi", "serial", "smbus", "smbus2"}
