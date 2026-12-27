"""Replacing the application of a FULL FLASH DUMP keeps the layout (slot, tail, every later partition, file length).

The dump is synthetic (a trailer over 1 KiB marks it as a full flash dump). Nothing is written to disk.
"""

import struct

import pytest

from mstarfw import synthetic
from mstarfw.core.checksums import crc32_boot
from mstarfw.core.errors import RefusedError
from mstarfw.image import edit
from mstarfw.image.model import FirmwareImage


def _noise(n):
    return bytes((i * 2654435761 >> 7) & 255 for i in range(n))


def _words(data, base):
    return {o: struct.unpack_from("<I", data, o)[0] for o in (base + 8, base + 12, base + 32)}  # not +20: the boot CRC word is recomputed


def test_shorter_stream_in_a_full_dump_keeps_size_tail_and_every_later_partition():
    data = synthetic.build_image(tail=2000)
    img = FirmwareImage.parse(data)
    assert img.package == "full-flash-dump"
    new_app = img.app.content[:1000] + bytes(3000) + img.app.content[4000:]
    res = edit.replace_application(img, new_app, acknowledge_possible_signature=True)
    new = res.image
    out = new.to_bytes()
    assert len(new.app.stream) < len(img.app.stream) and new.app.pad == len(img.app.stream) - len(new.app.stream) > 0
    assert len(out) == len(data)                                        # the file keeps its length
    assert new.layout_of() == img.layout_of()                           # every later partition at its stock address
    assert FirmwareImage.parse(out).layout_of() == img.layout_of()
    assert all(new.checks().values())                                   # descriptor (boot) CRC-32, trailer CRC-32, trailer position
    d, p = img.descriptor_at, img.prefix
    assert _words(out, d) == _words(data, d)                            # load end, range end, trailer position unchanged
    assert out[p + 0x114A:p + 0x114E] == data[p + 0x114A:p + 0x114E]    # length word unchanged: the loader derives the tail from it
    s, n = img.app_start, len(img.app.stream)
    assert out[s:s + len(new.app.stream)] == new.app.stream
    assert set(out[s + len(new.app.stream):s + n]) == {0}               # freed space is zero
    assert out[s + n:s + n + 6] == data[s + n:s + n + 6]                # tail at its stock offset, same inflated size
    assert struct.unpack_from("<I", out, d + 20)[0] == crc32_boot(out[p:s + n + 6])
    assert out[-len(img.rest) - 4:-len(img.rest)] == crc32_boot(out[:-len(img.rest) - 4]).to_bytes(4, "big")
    assert FirmwareImage.parse(out).app.content == new_app
    assert res.changes[0].note.endswith(f"slot kept (+{new.app.pad} zero bytes)")


def test_same_stream_is_byte_identical_and_a_second_edit_keeps_the_slot():
    data = synthetic.build_image(tail=2000)
    img = FirmwareImage.parse(data)
    same = edit.replace_application(img, img.app.content, stream=img.app.stream, acknowledge_possible_signature=True).image
    assert same.app.pad == 0 and same.to_bytes() == data
    short = edit.replace_application(img, img.app.content[:1000] + bytes(3000) + img.app.content[4000:]).image
    again = edit.patch_application(short, 0, short.app.content[:4], short.app.content[:4]).image  # a no-op patch re-encodes the content
    assert len(again.app.stream) + again.app.pad == len(img.app.stream)
    assert len(again.to_bytes()) == len(data) and again.layout_of() == img.layout_of()


def test_longer_stream_in_a_full_dump_is_refused():
    img = FirmwareImage.parse(synthetic.build_image(tail=2000))
    with pytest.raises(RefusedError, match="full flash dump keeps its layout") as e:
        edit.replace_application(img, img.app.content[:100] + _noise(3000) + img.app.content[3100:])
    assert "too many" in str(e.value)
    # the explicit opt-out is for callers that manage the layout themselves (tree.pack absorbs growth in the gap)
    assert edit.replace_application(img, img.app.content[:100] + _noise(3000) + img.app.content[3100:], keep_layout=False).image.app.pad == 0


def test_update_package_still_repacks():
    data = synthetic.build_image()  # 64-byte trailer: an update package
    img = FirmwareImage.parse(data)
    assert img.package == "update-package"
    new = edit.replace_application(img, img.app.content[:1000] + bytes(3000) + img.app.content[4000:]).image
    out = new.to_bytes()
    assert new.app.pad == 0 and len(out) == len(data) - (len(img.app.stream) - len(new.app.stream)) and all(new.checks().values())
    big = edit.replace_application(img, img.app.content[:100] + _noise(3000) + img.app.content[3100:]).image
    assert len(big.to_bytes()) > len(data) and all(big.checks().values())
