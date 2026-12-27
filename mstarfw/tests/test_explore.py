"""Exploring an image that is not listed: what `triage` says about it, what stays closed, and that every suggested next step
works. Synthetic images only; the marker stands for protected bytes."""

import gzip
import json
import shlex

import pytest
from typer.testing import CliRunner

from mstarfw import protected, synthetic
from mstarfw.cli import app
from mstarfw.core.checksums import crc16_partition
from mstarfw.image import anatomy
from mstarfw.image.model import FirmwareImage

runner = CliRunner()
MARKER = "CLOSED-MARKER-DO-NOT-SHOW"
OPEN_TEXT = "OPEN-PARTITION-TEXT"
CLOSED = (0x010A, 0x010F, 0x0816, 0x0817, 0x0826, 0x0827)


def _marked(name: str) -> bytes:
    return (f"\0{MARKER}-{name}\0" * 8).encode()


def _image() -> bytes:
    """Every protected and sealed id carries the marker (0816 and 0826: no menu container); so does the standby program area."""
    parts = {0x110: synthetic.make_font(6), 0x810: synthetic.make_bitmaps(), 0x820: synthetic.make_strings(), 0x830: f"\0{OPEN_TEXT}\0".encode() * 8}
    parts.update({i: _marked(f"{i:04x}") for i in CLOSED if i != 0x010F})
    data = bytearray(synthetic.build_image(parts, raw_partitions={0x10F: _marked("010f")}, secret=b"MST9U4 boot"))
    data[0x12000 : 0x12000 + 40] = _marked("standby")[:40]
    return bytes(data)


@pytest.fixture()
def unlisted(tmp_path, monkeypatch):
    monkeypatch.setattr(protected, "ranges_for_image", lambda sha: (None, [], "rule"))
    monkeypatch.chdir(tmp_path)
    p = tmp_path / "new firmware.bin"
    p.write_bytes(_image())
    return p


def _run(*args):
    return runner.invoke(app, [str(a) for a in args])


def _triage(path) -> dict:
    r = _run("triage", path, "--json")
    assert r.exit_code == 0, r.output
    return json.loads(r.stdout)["data"]["images"][0]


def test_triage_says_how_an_unlisted_image_is_put_together(unlisted):
    im = _triage(unlisted)
    assert im["protected"]["basis"] == "rule" and "not a listed file" in im["protected"]["note"]
    assert im["soc"]["guess"] == "MST9U4" and im["strings"]["app_inflated"] > 0
    holds = {r["part"]: r["holds"] for r in im["layout"]}
    assert holds["0810"].startswith("menu pictures (") and holds["0820"].startswith("menu text (") and holds["0110"].startswith("font (")
    assert holds["0830"] == "unknown data" and holds["application"].startswith("main program")
    assert holds["010f"] == "probably input chip firmware (not a listed image): protected, not opened"  # only probably, and still closed
    assert {holds[f"{i:04x}"] for i in (0x109, *CLOSED) if i != 0x10F} == {"protected, not opened"}
    closed = next(r for r in im["layout"] if r["part"] == "010a")
    assert closed["address"] and closed["stored"] and closed["crc16"] == "good" and closed["unpacked"] is None


@pytest.mark.parametrize("args", [["triage"], ["triage", "--json"], ["components"], ["components", "--json"], ["classify"], ["classify", "--json"],
                                  ["rawstrings", "-o", "-", "--enc", "ascii,utf8,utf16le"], ["rawstrings", "--allow-unclassified", "-o", "-"],
                                  ["list"], ["list", "--json"], ["map"], ["map", "--json"], ["resources"], ["strings", "list"], ["app-strings", "list"],
                                  ["toolchain"]], ids=" ".join)
def test_closed_contents_never_appear(unlisted, args):
    words = [a for a in args if not a.startswith("-") and a not in ("-", "ascii,utf8,utf16le")]
    r = _run(*words, unlisted, *args[len(words):])
    assert r.exit_code in (0, 1), r.output
    assert MARKER not in r.output


def test_rawstrings_reads_the_open_partitions_of_an_unlisted_image(unlisted):
    r = _run("rawstrings", unlisted, "-o", "-")
    assert r.exit_code == 0 and OPEN_TEXT in r.output


def test_extract_writes_no_closed_partition(unlisted, tmp_path):
    assert _run("extract", unlisted, "--out", tmp_path / "x").exit_code == 0
    written = {p.name for p in (tmp_path / "x" / "parts").iterdir()}
    assert "0810.bin" in written and not written & {f"{i:04x}.bin" for i in CLOSED}
    assert all(MARKER.encode() not in p.read_bytes() for p in (tmp_path / "x").rglob("*") if p.is_file())
    assert {p.ident for p in FirmwareImage.read(unlisted).parts if p.content is None} >= set(CLOSED)


def test_a_listed_image_keeps_its_partitions(tmp_path, monkeypatch):
    monkeypatch.setattr(protected, "ranges_for_image", lambda sha: ("synthetic", [], "image"))
    p = tmp_path / "listed.bin"
    p.write_bytes(synthetic.build_image({0x826: synthetic.make_strings()}))
    assert FirmwareImage.read(p).part(0x826).content is not None


def test_every_next_step_works(unlisted):
    im = _triage(unlisted)
    commands = [shlex.split(s["command"])[1:] for s in im["next_steps"]]
    assert {"map", "extract", "bitmaps", "strings", "components", "rawstrings"} <= {c[0] for c in commands}
    for command in commands:
        r = _run(*command)
        assert r.exit_code == 0, (command, r.output)
        assert MARKER not in r.output


def test_an_image_in_a_package_is_copied_out_first(unlisted, tmp_path):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("small.bin", synthetic.build_image(app_size=200))
        z.writestr("big.bin", _image())
    pack = tmp_path / "p.zip"
    pack.write_bytes(buf.getvalue())
    r = _run("triage", pack, "--json")
    steps = [im["next_steps"][0]["command"] for im in json.loads(r.stdout)["data"]["images"]]
    assert any(s.startswith("mstarfw triage ") and s.endswith("--out out/images") for s in steps)


def test_a_closed_partition_is_not_loaded_as_strings(unlisted):
    r = _run("strings", "get", unlisted, "0826:0")
    assert r.exit_code != 0 and MARKER not in r.output


def test_menu_data_in_0816_and_0826_is_opened(tmp_path, unlisted):
    """The Samsung G5 keeps its menu there; a changed copy must stay explorable. 0817 and 0827 stay closed whatever they hold."""
    p = tmp_path / "g5 like.bin"
    menu = {0x816: synthetic.make_bitmaps(), 0x826: synthetic.make_strings(), 0x817: synthetic.make_bitmaps(), 0x827: synthetic.make_strings()}
    p.write_bytes(synthetic.build_image(menu))
    holds = {r["part"]: r["holds"] for r in _triage(p)["layout"]}
    assert "menu pictures" in holds["0816"] and "menu text" in holds["0826"]
    assert holds["0817"] == holds["0827"] == "protected, not opened"
    assert _run("strings", "list", p).exit_code == 0


def test_the_crc_leaves_out_a_header_in_front_of_the_stream():
    """The UP3218K has a partition whose 16-byte header is not covered by the CRC-16 at its end."""
    stream = gzip.compress(b"made up" * 40, mtime=0)
    body = stream + crc16_partition(stream).to_bytes(2, "big")
    whole = b"\x01" * 16 + body
    row = anatomy._partition(whole, 0x881, 0, len(whole), True, frozenset(), skip=16)
    assert row["crc16"] == "good"
    assert anatomy._partition(whole, 0x881, 0, len(whole), True, frozenset())["crc16"] == "bad"
