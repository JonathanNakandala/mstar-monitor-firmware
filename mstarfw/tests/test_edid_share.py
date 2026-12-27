"""`mstarfw edid read --share`: a copy of an EDID without what identifies one unit. Every EDID here is made up in the tests."""

import json
import os

import pytest
from tests.test_edid_dump_read import cta_block, make_edid
from typer.testing import CliRunner

from mstarfw.cli import app
from mstarfw.commands import _edid_share
from mstarfw.core.errors import RefusedError
from mstarfw.formats import edid_full, edid_share

runner = CliRunner()
TEXT = "SECRET123456"  # the serial text of make_edid
NUMBER = 0xDEADBEEF  # its serial number
SERIAL2 = 0x7A6B5C4D
CONTAINER = bytes(range(0xA0, 0xB0))
MICROSOFT = bytes([0x5C, 0x12, 0xCA, 3, 7]) + CONTAINER


def descriptor(tag, body):
    return bytes([0, 0, 0, tag, 0]) + body.ljust(13)[:13]


def cta(blocks=b"", dtds=b"", *, tail=b""):
    b = bytearray(128)
    b[0], b[1], b[2], b[3] = 2, 3, 4 + len(blocks), 0x70
    body = blocks + dtds
    b[4 : 4 + len(body)] = body
    b[127 - len(tail) : 127] = tail
    return edid_full.fix_checksum(bytes(b))


def did_block(tag, payload):
    return bytes([tag, 0, len(payload)]) + payload


def displayid(*blocks, version=0x20, section_ok=True):
    body = b"".join(blocks)
    b = bytearray(128)
    b[0:5] = bytes([0x70, version, len(body), 0, 0])
    b[5 : 5 + len(body)] = body
    b[5 + len(body)] = (-sum(b[1 : 5 + len(body)]) + (not section_ok)) % 256
    return edid_full.fix_checksum(bytes(b))


def join(*ext, base=None, **kw):
    b = bytearray(base or make_edid(ext=False, **kw))
    b[126] = len(ext)
    return edid_full.fix_checksum(bytes(b)) + b"".join(ext)


def with_descriptor(at, d):
    b = bytearray(make_edid(ext=False))
    b[at : at + 18] = d
    return edid_full.fix_checksum(bytes(b))


def product(serial=SERIAL2, week=7, name=b"MODEL"):
    return b"\x00\x11\x22\x34\x12" + serial.to_bytes(4, "little") + bytes([week, 22, len(name)]) + name


TILE = bytes([0x80, 0x11, 0, 0]) + (1919).to_bytes(2, "little") + (2159).to_bytes(2, "little") + bytes(5) + b"SYN\x01\x02" + SERIAL2.to_bytes(4, "little")


def share(blob):
    s = edid_share.scrub(blob)
    copy = bytes(s.data)
    edid_share.verify(blob, s, copy)
    return copy, [(b["block"], b["kind"]) for b in s.blanked]


def run(tmp_path, blob, *more, name="copy.bin"):
    src = tmp_path / "in.bin"
    src.write_bytes(blob)
    r = runner.invoke(app, ["edid", "read", str(src), "--share", str(tmp_path / name), *more])
    return r, tmp_path / name


def test_base_block_only_the_named_fields_change():
    blob = make_edid()
    copy, blanked = share(blob)
    assert blanked == [(0, "serial number"), (0, "week of making"), (0, "serial text")]
    assert {i for i in range(256) if blob[i] != copy[i]} <= {*range(12, 17), *range(95, 108), 127}
    assert copy[12:17] == bytes(5) and copy[17] == blob[17] and copy[95:108] == b"\n" + b" " * 12
    assert sum(copy[:128]) % 256 == 0 and copy[128:] == blob[128:]
    assert share(copy) == (copy, [])


def test_the_model_year_mark_in_the_week_field_stays():
    copy, blanked = share(make_edid(week=255))
    assert copy[16] == 255 and "week of making" not in [k for _, k in blanked]


@pytest.mark.parametrize("version", [0x12, 0x20])
def test_displayid_product_identification(version):
    blob = join(displayid(did_block(0x20 if version == 0x20 else 0, product()), version=version))
    copy, blanked = share(blob)
    assert {(1, "serial number"), (1, "week of making")} <= set(blanked)
    assert copy[128 + 8 :][:5] == blob[128 + 8 :][:5] and copy[128 + 13 : 128 + 18] == bytes(5) and copy[128 + 18] == 22
    size = copy[130]
    assert sum(copy[129 : 128 + 6 + size]) % 256 == 0 and sum(copy[128:]) % 256 == 0


@pytest.mark.parametrize("version,tag,payload,kind,gone", [
    (0x12, 0x0A, b"UNIT0099887", "serial text", b"UNIT0099887"), (0x12, 0x0B, b"any words", "free text", b"any words"),
    (0x12, 0x12, TILE, "serial number", SERIAL2.to_bytes(4, "little")), (0x20, 0x28, TILE, "serial number", SERIAL2.to_bytes(4, "little")),
    (0x20, 0x29, CONTAINER, "container id", CONTAINER), (0x20, 0x7E, b"\xca\x12\x5c\x03\x07" + CONTAINER, "container id", CONTAINER),
    (0x20, 0x81, bytes([0x75]) + MICROSOFT, "container id", CONTAINER)])
def test_displayid_blocks_with_a_serial_or_container_id(version, tag, payload, kind, gone):
    blob = join(cta_block(), displayid(did_block(tag, payload), did_block(0x03 if version == 0x12 else 0x22, bytes(range(1, 21))), version=version))
    copy, blanked = share(blob)
    assert gone in blob and gone not in copy and (2, kind) in blanked
    assert bytes(range(1, 21)) in copy and copy[128:256] == blob[128:256]


def test_microsoft_container_id_in_a_cta_block():
    copy, blanked = share(join(cta(bytes([0x75]) + MICROSOFT)))
    assert (1, "container id") in blanked and CONTAINER not in copy and MICROSOFT[:5] in copy


def test_serial_descriptor_in_a_cta_block():
    timing = make_edid(ext=False)[54:72]
    copy, blanked = share(join(cta(cta_block()[4 : cta_block()[2]], timing + descriptor(0xFF, b"UNIT0099887\n"))))
    assert (1, "serial text") in blanked and b"UNIT0099887" not in copy and timing in copy[128:]


def test_free_text_with_the_serial_in_it_is_blanked():
    copy, blanked = share(with_descriptor(54, descriptor(0xFE, TEXT.encode())))
    assert (0, "free text") in blanked and TEXT.encode() not in copy


def test_bytes_after_the_end_of_the_name_and_in_unused_space_are_blanked():
    copy, blanked = share(with_descriptor(72, descriptor(0xFC, b"MON\nLEFT0099")))
    assert (0, "bytes after the end of a text") in blanked and b"LEFT" not in copy and b"MON\n" in copy
    copy, blanked = share(with_descriptor(72, descriptor(0x10, b"LEFT0099")))
    assert (0, "bytes in unused space") in blanked and b"LEFT" not in copy
    limits = bytes([48, 144, 30, 140, 60, 1])
    copy, blanked = share(with_descriptor(108, descriptor(0xFD, limits + b"LEFT009")))
    assert (0, "bytes in unused space") in blanked and b"LEFT" not in copy and limits in copy
    section = bytearray(displayid(did_block(0x2B, bytes(5))))
    section[60:68] = b"LEFT0099"
    for ext in (cta(tail=b"LEFT0099"), edid_full.fix_checksum(bytes(section))):
        copy, blanked = share(join(ext))
        assert (1, "bytes in unused space") in blanked and b"LEFT" not in copy


@pytest.mark.parametrize("name", [TEXT, str(NUMBER), f"{NUMBER:X}"])
def test_a_serial_inside_the_model_name_is_refused(tmp_path, name):
    r, out = run(tmp_path, make_edid(name=name))
    assert r.exit_code == 3 and "also occurs in block 0" in r.output and name.lower() not in r.output.lower() and not out.exists()


def test_a_serial_in_a_displayid_name_is_refused():
    blob = join(displayid(did_block(0x20, product(name=TEXT.encode()))))
    with pytest.raises(RefusedError, match="also occurs in block 1"):
        share(blob)


def with_makers_descriptors(*places):
    b = bytearray(make_edid(ext=False))
    for at, tag, body in places:
        b[at : at + 18] = descriptor(tag, body)
    return edid_full.fix_checksum(bytes(b))


@pytest.mark.parametrize("places", [[(108, 0x00, b"PANEL0099")], [(72, 0x0F, b"UNIT0099887")],
                                    [(72, 0x00, TEXT.encode()), (90, 0x01, b"\xfe\x01\x02"), (108, 0x0F, TEXT.encode())]])
def test_the_makers_own_descriptors_are_blanked_and_their_tag_stays(tmp_path, places):
    blob = with_makers_descriptors(*places)
    r, out = run(tmp_path, blob, "--json")
    assert r.exit_code == 0, r.output
    copy, rows = out.read_bytes(), json.loads(r.stdout)["data"]["share"]["blanked"]
    assert [x["place"] for x in rows if x["kind"] == "maker's own descriptor"] == [f"descriptor {(at - 54) // 18 + 1}" for at, _, _ in places]
    for at, tag, body in places:
        assert copy[at : at + 18] == bytes([0, 0, 0, tag]) + bytes(14) and body not in copy
        assert body.decode("latin-1") not in r.output and body.hex() not in r.output
    changed = {12, 13, 14, 15, 16, 127} | {i for at, _, _ in places for i in range(at + 4, at + 18)} | set(range(95, 108))
    assert sum(copy) % 256 == 0 and {i for i in range(128) if blob[i] != copy[i]} <= changed
    assert share(copy) == (copy, [])


def test_the_check_finds_a_makers_descriptor_that_was_left():
    blob = with_makers_descriptors((72, 0x00, b"UNIT0099887"), (108, 0x0F, b"PANEL0099"))
    s = edid_share.scrub(blob)
    for at in (72, 108):
        left = bytearray(s.data)
        left[at : at + 18] = blob[at : at + 18]
        with pytest.raises(RefusedError, match="can identify"):
            edid_share.verify(blob, s, edid_full.fix_checksum(bytes(left)))


UNKNOWN = {
    "extension": (join(edid_full.fix_checksum(b"\x40" + bytes(127))), "block 1: unknown extension block, type 0x40"),
    "second extension": (join(cta_block(), edid_full.fix_checksum(b"\x99" + bytes(127))), "block 2: unknown extension block, type 0x99"),
    "block map": (join(edid_full.fix_checksum(b"\xf0\x02\x55" + bytes(125)), cta_block()), "block 1: unknown extension block, type 0xf0"),
    "maker": (join(cta(b"\x65\x11\x22\x33\x01\x02")), "unknown CTA-861 data block of maker 332211"),
    "video maker": (join(cta(b"\xe5\x01\x11\x22\x33\x01")), "unknown CTA-861 video data block of maker 332211"),
    "extended type": (join(cta(b"\xe2\x63\x01")), "extended type 99"),
    "undefined type": (join(cta(b"\xe2\x03\x01")), "extended type 3"),
    "reserved type": (join(cta(b"\xc2\x01\x01")), "unknown CTA-861 data block, type 6"),
    "too long": (join(cta(b"\x7f\x01\x01")), "runs past its end"),
    "microsoft": (join(cta(bytes([0x76]) + MICROSOFT + b"x")), "Microsoft data block of unexpected length"),
    "edid version": (edid_full.fix_checksum(make_edid(ext=False)[:18] + b"\x02" + make_edid(ext=False)[19:]), "unknown EDID version 2.4"),
    "displayid type": (join(displayid(did_block(0x55, b"abc"))), "unknown DisplayID 2.0 data block, type 0x55"),
    "displayid maker": (join(displayid(did_block(0x7E, b"\x11\x22\x33abc"))), "unknown DisplayID data block of maker 112233"),
    "displayid product": (join(displayid(did_block(0x20, product() + b"x"))), "product identification of unexpected length"),
    "displayid tile": (join(displayid(did_block(0x28, TILE + b"x"))), "tile description of unexpected length"),
    "displayid version": (join(displayid(version=0x35)), "unknown version"),
    "descriptor": (with_descriptor(72, descriptor(0x15, b"abc")), "descriptor 2 is of unknown type 0x15"),
    "maker's descriptor in a CTA block": (join(cta(dtds=descriptor(0x05, b"abc"))), "is of unknown type 0x05"),
    "after the timings": (join(cta(tail=b"x" * 60)), "data after the last timing"),
}


@pytest.mark.parametrize("case", UNKNOWN)
def test_unknown_parts_are_refused_by_name(tmp_path, case):
    blob, words = UNKNOWN[case]
    r, out = run(tmp_path, blob)
    assert r.exit_code == 3 and words in r.output and sorted(os.listdir(tmp_path)) == ["in.bin"], r.output


def test_damaged_files_are_refused(tmp_path):
    base = bytearray(make_edid())
    base[127] ^= 1
    cases = [(bytes(base), "block 0: wrong checksum"), (make_edid(ext_blob=cta_block(bad_checksum=True)), "block 1: wrong checksum"),
             (join(displayid(section_ok=False)), "checksum of the DisplayID section"), (make_edid()[:200], "multiple of 128"), (make_edid()[:128], "truncated"),
             (b"", "truncated"), (b"\x01" * 256, "header"), (make_edid(ext=False) + bytes(128), "wrong length")]
    for blob, words in cases:
        r, out = run(tmp_path, blob)
        assert r.exit_code == 3 and words in r.output and sorted(os.listdir(tmp_path)) == ["in.bin"], (words, r.output)


def test_hdmi_can_announce_more_blocks_than_the_base_block():
    more = displayid(did_block(0x20, product()))
    blob = join(cta(b"\xe2\x78\x02")) + more
    copy, blanked = share(blob)
    assert (2, "serial number") in blanked and copy[126] == 1 and len(copy) == 384
    assert edid_share.scrub(blob[:256]).notes and not edid_share.scrub(blob).notes
    with pytest.raises(RefusedError, match="wrong length"):
        edid_share.scrub(blob + more)


def test_known_parts_pass_and_the_report_names_no_value(tmp_path):
    ms = bytes([0x75]) + MICROSOFT
    blob = join(edid_full.fix_checksum(b"\xf0\x02\x70" + bytes(125)), cta(cta_block()[4 : cta_block()[2]] + ms),
                displayid(did_block(0x20, product()), did_block(0x2B, bytes(5)), did_block(0x29, CONTAINER)))
    for more in ([], ["--json"], ["--format", "md"]):
        r, out = run(tmp_path, blob, *more, name=f"copy{len(more)}{more[-1:]}.bin")
        assert r.exit_code == 0, r.output
        low = r.output.lower()
        values = [TEXT, str(NUMBER), f"{NUMBER:x}", str(SERIAL2), f"{SERIAL2:x}", CONTAINER.hex(), "AAAAAA999999", "week / year"]
        assert not [v for v in values if v.lower() in low] and "SYNTH27" in r.output and "2022" in r.output and "3840x2160@60" in r.output
        if "--json" in more:
            doc = json.loads(r.stdout)["data"]
            assert {"block": 3, "kind": "container id", "place": "DisplayID container id"} in doc["share"]["blanked"]
            assert doc["share"]["names"] == ["SYNTH27", "MODEL"] and doc["edid"]["serial"]["class"] == "none"
    again = runner.invoke(app, ["edid", "read", str(out), "--json"])
    assert again.exit_code == 0 and json.loads(again.stdout)["data"]["edid"]["all_checksums_ok"]


def test_existing_files_and_the_original_are_safe(tmp_path):
    blob = make_edid()
    (tmp_path / "copy.bin").write_bytes(b"precious")
    r, out = run(tmp_path, blob)
    assert r.exit_code == 3 and "--force" in r.output and out.read_bytes() == b"precious"
    r, out = run(tmp_path, blob[:-1] + b"\x00", "--force")  # a refusal keeps the old file, also with --force
    assert r.exit_code == 3 and out.read_bytes() == b"precious"
    r, out = run(tmp_path, blob, "--force")
    assert r.exit_code == 0 and out.read_bytes() == share(blob)[0]
    r, _ = run(tmp_path, blob, "--force", name="in.bin")
    assert r.exit_code == 3 and "same file" in r.output and (tmp_path / "in.bin").read_bytes() == blob
    os.link(tmp_path / "in.bin", tmp_path / "hard.bin")
    r = runner.invoke(app, ["edid", "read", str(tmp_path / "in.bin"), "--share", str(tmp_path / "hard.bin"), "--force"])
    assert r.exit_code == 3 and "same file" in r.output
    r, out = run(tmp_path, blob, "--out", str(tmp_path / "new.bin"), name="new.bin")
    assert r.exit_code == 3 and not out.exists()
    r = runner.invoke(app, ["edid", "read", str(tmp_path / "in.bin"), "--force"])
    assert r.exit_code == 2


def test_verify_finds_a_copy_that_is_not_right():
    blob = make_edid()
    s = edid_share.scrub(blob)
    good = bytes(s.data)

    def bad(at, value):
        b = bytearray(good)
        b[at] = value
        return b"".join(edid_full.fix_checksum(bytes(b[i : i + 128])) for i in range(0, len(b), 128))

    for copy, words in [(blob, "can identify"), (bad(12, 9), "can identify"), (bad(56, 1), "outside the blanked"), (good[:128], "outside the blanked")]:
        with pytest.raises(RefusedError, match=words):
            edid_share.verify(blob, s, copy)
    s.changed.update(range(256))  # even if a blanked field were declared too large, the picture facts must agree
    with pytest.raises(RefusedError, match="another picture"):
        edid_share.verify(blob, s, bad(56, 1))
    with pytest.raises(RefusedError, match="another picture"):
        edid_share.verify(blob, s, bad(17, 20))


def test_a_failed_check_after_writing_leaves_nothing(tmp_path, monkeypatch):
    real, seen = edid_share.verify, []

    def second_time_fails(*a):
        seen.append(sorted(os.listdir(tmp_path)))
        if len(seen) == 2:
            raise RefusedError("read back wrong")
        return real(*a)

    monkeypatch.setattr(_edid_share.edid_share, "verify", second_time_fails)
    r, _ = run(tmp_path, make_edid())
    assert r.exit_code == 3 and len(seen[1]) == 2 and sorted(os.listdir(tmp_path)) == ["in.bin"]
