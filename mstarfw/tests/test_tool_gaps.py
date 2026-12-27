"""Gaps found by running the tool on unfamiliar files: encrypted ZIP members, wording that claimed the Dell
UP2718Q for every image, the chip name, `library monitors` writing by default. Synthetic files only."""

import io
import json
import struct
import zipfile

import pytest
from typer.testing import CliRunner

from mstarfw import protected, protected_layout, synthetic
from mstarfw.cli import app
from mstarfw.core.checksums import crc16_partition
from mstarfw.image import components as comp
from mstarfw.image import identify, layout, lint, modelid, triage_image

runner = CliRunner()


def locked_zip(path, locked=("a.bin",), plain=()):
    """A ZIP whose `locked` members carry the encryption flag (bit 0) in both headers."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in (*locked, *plain):
            z.writestr(n, synthetic.build_image() if n.endswith(".bin") else b"x")
    data = bytearray(buf.getvalue())
    for magic, flag_at, name_len_at, name_at in ((b"PK\x03\x04", 6, 26, 30), (b"PK\x01\x02", 8, 28, 46)):
        at = data.find(magic)
        while at >= 0:
            n = struct.unpack_from("<H", data, at + name_len_at)[0]
            if data[at + name_at: at + name_at + n].decode() in locked:
                data[at + flag_at] |= 1
            at = data.find(magic, at + 4)
    path.write_bytes(bytes(data))
    return path


@pytest.fixture()
def unlisted(monkeypatch):
    """No listed image has this layout either (the test session lists the synthetic one by layout)."""
    monkeypatch.setattr(protected_layout, "match", lambda data: (None, [], []))


def test_identify_reports_encrypted_members_instead_of_crashing(tmp_path):
    r = runner.invoke(app, ["identify", str(locked_zip(tmp_path / "l.zip"))])
    doc = json.loads(r.stdout)
    assert r.exit_code == 0 and doc["kind"] == "zip" and doc["encrypted_members"] == ["a.bin"] and "not read" in doc["note"]
    mixed = json.loads(runner.invoke(app, ["identify", str(locked_zip(tmp_path / "m.zip", plain=("b.bin",)))]).stdout)
    assert mixed["member"] == "b.bin" and mixed["inner"]["kind"] == "mstar-image" and mixed["encrypted_members"] == ["a.bin"]


def test_identify_archive_lists_a_locked_zip(tmp_path):
    locked_zip(tmp_path / "l.zip")
    r = runner.invoke(app, ["identify", "--archive", str(tmp_path)])
    assert r.exit_code == 0 and "1 encrypted member(s) not read: a.bin" in r.stdout


def test_reading_commands_refuse_an_encrypted_member_cleanly(tmp_path):
    r = runner.invoke(app, ["check", str(locked_zip(tmp_path / "l.zip"))])
    assert r.exit_code == 3 and "encrypted" in r.output


def test_identify_hints_for_unknown_files(tmp_path):
    cut = identify.identify(synthetic.build_image()[:100_000])
    pkg = identify.identify(b"xar!" + bytes(64))
    assert cut.kind == pkg.kind == "unknown"
    assert "mstarfw check" in cut.details["hint"] and "mstarfw triage" in pkg.details["hint"]


def test_triage_prefers_the_boot_code_soc_string():
    lay = layout.scan(synthetic.build_image())
    both = triage_image.soc_guess({"boot_soc": "MST9U4", "soc_strings": ["MST9U1"]}, lay, True)
    app_only = triage_image.soc_guess({"soc_strings": ["MST9U1"]}, lay, True)
    assert (both["guess"], both["grade"]) == ("MST9U4", "[C]") and "boot" in both["basis"]
    assert (app_only["guess"], app_only["grade"]) == ("MST9U1", "[I]") and "application" in app_only["basis"]
    data = bytearray(synthetic.build_image())
    data[0x100:0x107] = b"MST9U4\0"
    assert triage_image.strings_of(bytes(data), layout.scan(bytes(data)))["boot_soc"] == "MST9U4"


def test_check_words_for_the_dell_only_when_it_is_one(unlisted):
    plain = synthetic.build_image()
    at = layout.scan(plain).trailer_at + 4
    block = b"UP2718Q\0M2T102\0" b"2017-11-14 15:50\0D15E\0"
    dell = plain[:at] + block + plain[at + len(block):]
    assert modelid.is_up2718q(dell) and not modelid.is_up2718q(plain)
    a, b = lint.lint(dell), lint.lint(plain)
    text = lambda rep: " ".join(f.message for f in rep.findings)  # noqa: E731
    assert "Dell's updater requires" in text(a) and "stock value" in text(a)
    assert "Dell" not in text(b) and "stock value" not in text(b)
    assert b.exit_code == a.exit_code


def test_up2718q_is_recognised_by_layout_when_changed(monkeypatch):
    monkeypatch.setattr(protected_layout, "match", lambda data: (modelid.FAMILY, [], []))
    assert modelid.is_up2718q(synthetic.build_image())


def broken_stream() -> tuple[bytes, str]:
    """Synthetic image with one compressed partition's stream damaged and its CRC-16 recomputed."""
    data = bytearray(synthetic.build_image())
    e = next(e for e in layout.scan(bytes(data)).entries if e.ident == 0x810)
    data[e.address] = 0x07  # reserved DEFLATE block type: cannot inflate
    data[e.address + e.length - 2: e.address + e.length] = crc16_partition(bytes(data[e.address: e.address + e.length - 2])).to_bytes(2, "big")
    return bytes(data), "part-0810"


def test_check_inflates_the_partitions_of_an_unlisted_image(unlisted):
    data, code = broken_stream()
    assert next(f for f in lint.lint(data).findings if f.code == code).level == "fail"


def test_components_reads_an_unlisted_image(unlisted):
    """Someone exploring a new firmware must see what is in it."""
    data = bytearray(synthetic.build_image())
    data[0x100:0x107] = b"MST9U4\0"
    found = comp.gather(bytes(data))
    assert any(c.category == "scaler" and c.name == "MST9U4" for c in found)
    assert {"osd", "language", "toolchain"} <= {c.category for c in found}


def test_a_sealed_partition_stays_closed_in_an_unlisted_image(unlisted, monkeypatch):
    data = synthetic.build_image()
    lay = layout.scan(data)
    before = comp._contents(data, lay)
    monkeypatch.setattr(comp, "NEVER_OPEN", comp.NEVER_OPEN | {0x810})
    assert len(comp._contents(data, lay)) == len(before) - 1


def test_components_reads_a_listed_image(monkeypatch):
    monkeypatch.setattr(protected, "ranges_for_image", lambda sha: ("synthetic", [], "image"))
    data = bytearray(synthetic.build_image())
    data[0x100:0x107] = b"MST9U4\0"
    assert any(c.category == "scaler" and c.name == "MST9U4" for c in comp.gather(bytes(data)))


def test_replace_help_says_what_allow_resize_does():
    r = runner.invoke(app, ["replace", "--help"], env={"COLUMNS": "200", "NO_COLOR": "1"})
    assert "grow past its slot" in " ".join(r.stdout.replace("│", " ").split())
