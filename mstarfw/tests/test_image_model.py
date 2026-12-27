"""FirmwareImage model, writer and edit primitives (round-trip law on every real image; edits on the synthetic one)."""

import pytest

from mstarfw import synthetic
from mstarfw.core import containers
from mstarfw.core.errors import GuardError, RefusedError
from mstarfw.image import edit
from mstarfw.image.model import FirmwareImage
from mstarfw.image.writer import write_new


@pytest.mark.needs_dump
def test_round_trip_is_byte_identical_on_every_real_image(real_image):
    label, data = real_image
    img = FirmwareImage.parse(data)
    assert img.to_bytes() == data, label
    assert all(img.checks().values())


@pytest.mark.needs_dump
def test_rebuilding_every_blob_from_its_stream_matches_the_stored_bytes(real_image):
    """The writer's CRC-16, BE EF and size logic reproduces what the vendor tool stored."""
    _, data = real_image
    img = FirmwareImage.parse(data)
    for p in img.parts:
        if p.compressed and not p.opaque:
            assert containers.build_partition_blob(p.stream, len(p.content), p.slot) == p.stored


@pytest.mark.parametrize("builder", [synthetic.build_image, synthetic.build_dough_like])
def test_synthetic_round_trip(builder):
    data = builder()
    img = FirmwareImage.parse(data)
    assert img.to_bytes() == data and img.sha256() == FirmwareImage.parse(img.to_bytes()).sha256()
    assert img.describe()["partitions"][0]["id"] == img.parts[0].label()


def test_writer_matches_legacy_assemble_after_an_edit(synth):
    img = FirmwareImage.parse(synth)
    new = synthetic.make_bitmaps(seed=5)
    res = edit.replace_partition(img, 0x810, new, allow_resize=True)
    old = containers.parse_image(synth)
    blob = res.image.part(0x810).blob()
    assert res.image.to_bytes() == containers.assemble(old, {0x810: blob})
    assert all(res.image.checks().values())
    assert img.part(0x810).content != new  # the input image is unchanged


def test_replace_partition_changes_list_and_resize(synth):
    img = FirmwareImage.parse(synth)
    big = bytes(range(256)) * 400
    with pytest.raises(RefusedError):
        edit.replace_partition(img, 0x820, big)
    res = edit.replace_partition(img, 0x820, big, allow_resize=True)
    (ch,) = res.changes
    assert ch.kind == "partition-replace" and ch.target == "0820" and ch.new_length == len(big)
    out = FirmwareImage.parse(res.image.to_bytes())
    assert out.part(0x820).content == big and all(out.checks().values())
    assert out.part(0x820).address != img.layout_of()[0x820][0] or out.part(0x820).length != img.part(0x820).length


def test_patch_partition_guard(synth):
    img = FirmwareImage.parse(synth)
    old = img.part(0x820).content[8:12]
    res = edit.patch_partition(img, 0x820, 8, b"\x01\x02\x03\x04", old, allow_resize=True)
    assert res.image.part(0x820).content[8:12] == b"\x01\x02\x03\x04" and res.changes[0].kind == "partition-patch"
    with pytest.raises(GuardError):
        edit.patch_partition(img, 0x820, 8, b"\x01\x02\x03\x04", b"\xff\xff\xff\xff")
    assert img.part(0x820).content[8:12] == old


def test_patch_application_and_chain(synth):
    img = FirmwareImage.parse(synth)
    old = img.app.content[100:104]
    r1 = edit.patch_application(img, 100, b"ABCD", old)
    assert r1.image.app.content[100:104] == b"ABCD"
    out = FirmwareImage.parse(r1.image.to_bytes())
    assert out.app.content[100:104] == b"ABCD" and all(out.checks().values())
    with pytest.raises(GuardError):
        edit.patch_application(img, 100, b"ABCD", b"zzzz")


def test_patch_file_only_in_raw_partitions(synth):
    img = FirmwareImage.parse(synth)
    with pytest.raises(RefusedError):
        edit.patch_file(img, 0x100, b"\0", b"\0")  # boot area
    with pytest.raises(RefusedError):
        edit.patch_file(img, img.layout_of()[0x109][0] + 4, b"\0", b"\0")  # Secure R2
    with pytest.raises(RefusedError):
        edit.patch_file(img, img.layout_of()[0x820][0] + 4, b"\0", b"\0")  # compressed partition


def test_opaque_and_signature_guards(synth):
    img = FirmwareImage.parse(synth)
    for ident in (0x109, 0xD000):
        with pytest.raises(RefusedError):
            edit.replace_partition(img, ident, b"x")
    signed = FirmwareImage.parse(synthetic.build_image(signature=True))
    assert signed.possible_signature >= 128
    with pytest.raises(RefusedError):
        edit.replace_partition(signed, 0x810, synthetic.make_bitmaps())
    res = edit.replace_partition(signed, 0x810, synthetic.make_bitmaps(), acknowledge_possible_signature=True)
    assert res.image.rest == signed.rest and res.image.to_bytes().endswith(signed.rest)


def test_changes_never_carry_opaque_bytes(synth):
    img = FirmwareImage.parse(synth)
    res = edit.replace_partition(img, 0x810, synthetic.make_bitmaps(seed=5), allow_resize=True)
    blob = repr(res.changes).encode()
    assert b"SECURE-R2-MARK" not in blob and b"SECRET-PM-CODE" not in blob


def test_write_new_never_overwrites(synth, tmp_path):
    img = FirmwareImage.parse(synth)
    out = tmp_path / "o.bin"
    assert write_new(img, out) == len(synth) and out.read_bytes() == synth
    with pytest.raises(RefusedError):
        write_new(img, out)


def test_restream_with_same_streams_is_identity(synth):
    img = FirmwareImage.parse(synth)
    same = edit.restream(img, {p.ident: p.stream for p in img.parts if p.stream}, img.app.stream)
    assert same.to_bytes() == synth
