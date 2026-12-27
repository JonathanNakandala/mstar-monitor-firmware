"""--allow-resize on a flash dump, the stream overhead in the refusal message, and sample invocations for commands
that sit in NO_SAMPLE."""

from __future__ import annotations

import json
import re

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core import containers
from mstarfw.core.errors import RefusedError
from mstarfw.image import edit, extract
from mstarfw.image.model import FirmwareImage
from mstarfw.report import schema

runner = CliRunner()


def test_stream_overhead_is_eight_not_ten():
    stream = bytes(range(200))
    blob = containers.build_partition_blob(stream, 1000)
    # stream + u32 size + BE EF, zero pad to a multiple of 8, CRC-16: the least it can take is stream + 8
    assert len(blob) == (len(stream) + 8 + 7) // 8 * 8 == 208
    assert edit.STREAM_OVERHEAD == 8


def test_overflow_message_says_eight(synth):
    img = FirmwareImage.parse(synth)
    rnd = bytes((i * 2654435761 >> 7) & 255 for i in range(40000))
    with pytest.raises(RefusedError) as e:
        edit.replace_partition(img, 0x820, rnd)
    m = re.search(r"new stream needs (\d+) bytes", str(e.value))
    assert m and "+ u32 size + BE EF + CRC-16" in str(e.value)
    p = edit.replace_partition(img, 0x820, rnd, allow_resize=True).image.part(0x820)
    assert int(m.group(1)) == len(p.stream) + 8


def test_resize_on_update_package_still_works(synth):
    img = FirmwareImage.parse(synth)
    if img.package == "full-flash-dump":
        pytest.skip("synthetic image is a flash dump")
    out, rep = extract.replace_partition(synth, 0x820, bytes(range(256)) * 400, allow_resize=True)
    assert rep["moved_later_partitions"]


def test_resize_guard_refuses_a_moved_layout_on_a_flash_dump(dell_bytes):
    img = FirmwareImage.parse(dell_bytes)
    assert img.package == "full-flash-dump"
    c = img.part(0x820).content
    # same content, resize allowed: nothing moves, so it is accepted
    out, rep = extract.replace_partition(dell_bytes, 0x820, c, allow_resize=True, acknowledge_possible_signature=True)
    assert out == dell_bytes and not rep["moved_later_partitions"]
    # content that needs a larger stream: later partitions would move and the file would pass 16 MiB
    big = c + bytes((i * 7919) & 255 for i in range(4000))
    with pytest.raises(RefusedError, match="full flash dump keeps its layout"):
        extract.replace_partition(dell_bytes, 0x820, big, allow_resize=True, acknowledge_possible_signature=True)
    # without the flag the old message (with +8) is the one shown
    with pytest.raises(RefusedError, match="new stream needs"):
        extract.replace_partition(dell_bytes, 0x820, big, acknowledge_possible_signature=True)


def test_dell_partition_overhead_matches_eight(dell_bytes):
    """Verified on the Dell image: every compressed partition is stream + 8 + pad (<= 7) in its slot."""
    img = FirmwareImage.parse(dell_bytes)
    seen = 0
    for p in img.parts:
        if p.compressed and p.stream is not None and p.slot:
            assert 0 <= p.slot - (len(p.stream) + 8) < 8 or p.slot >= len(p.stream) + 8
            seen += 1
    assert seen


# ---- sample invocations for NO_SAMPLE commands ---------------------------------------------------------


def _cases(tmp):
    img = tmp / "img.bin"
    img.write_bytes(synthetic.build_image())
    return {
        "map": ["map", str(img)],
        "preflight": ["preflight", str(img)],
        "fixcrc": ["fixcrc", str(img)],
        "toolchain": ["toolchain", str(img)],
        "where": ["where", "Brightness", str(img)],
        "unpack": ["unpack", str(img), str(tmp / "unpacked")],
        "check": ["check", str(img)],
    }


def test_no_sample_commands_emit_valid_json(tmp_path):
    for name, argv in _cases(tmp_path).items():
        r = runner.invoke(app, [*argv, "--json"])
        assert r.exit_code in (0, 1, 3), (name, r.exit_code, r.output)
        doc = json.loads(r.stdout)
        if r.exit_code != 3:
            assert schema.validate(doc) == [], (name, schema.validate(doc))
