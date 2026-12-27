"""The second guard on a base that is not listed by its sha256: a patched or later dump keeps every
protected range of the listed images with its layout, and what cannot be placed is refused. Synthetic images only."""

import hashlib
import struct

import pytest
from fwtool import firmware, protected_guard

APP_AT, TABLE_AT, KEY_AT, KEY_LEN = 0x33880, 0x32080, 0x40000, 0x100
DANGEROUS = (0x100, 0x140)  # application offsets
AP_CODE = (0x200, 0x240)  # application offsets of a dangerous family range given as a run-time address
FLASH = (0x12000, 0x12100)


def make(app: bytes, *, key_at: int = KEY_AT, osd: int = 0) -> bytes:
    """The application is stored unpacked in the application region; `_app` reads it back."""
    image = bytearray(0x60000)
    entries = [(0x0109, key_at, KEY_LEN, 0), (0x0820, 0x50000, 0x100, 0)]
    table = protected_guard.TABLE_MAGIC + bytes(4) + struct.pack(">H", len(entries))
    table += b"".join(struct.pack(">HIIB", *e) for e in entries)
    image[TABLE_AT : TABLE_AT + len(table)] = table
    image[APP_AT : APP_AT + len(app)] = app
    image[0x50000] = osd
    return bytes(image)


def _app(image: bytes) -> bytes:
    return image[APP_AT : APP_AT + 0x400]


def _set(data: bytes, at: int, value: int = 0x5A) -> bytes:
    return data[:at] + bytes([data[at] ^ value]) + data[at + 1 :]


APP = bytes(range(256)) * 4
STOCK = make(APP)


def _range(domain: str, space: str, ident: str, lo: int, hi: int, **more) -> dict:
    return {"domain": domain, "kind": "image", "space": space, "id": ident, "start": hex(lo), "end": hex(hi),
            "reason": "test", **more}


def _docs(sha: str, *, hashed: bool = True) -> list[dict]:
    digest = hashlib.sha256(APP[DANGEROUS[0] : DANGEROUS[1]]).hexdigest()[:16] if hashed else None
    shift = protected_guard.APP_BASE
    return [{"family": "fam", "images": [{
        "image_sha256": sha, "name": "stock", "table": hex(TABLE_AT),
        "ranges": [{**_range("hdcp", "flash", "0109", KEY_AT, KEY_AT + KEY_LEN), "kind": "partition"},
                   _range("hdcp", "flash", "pm-key", *FLASH)],
        "dangerous": [_range("dangerous", "app-offset", "table", *DANGEROUS, sha256_16=digest)]}],
        "dangerous_family_ranges": [_range("dangerous", "ap-code", "setter", AP_CODE[0] + shift, AP_CODE[1] + shift)]}]


DOCS = _docs(hashlib.sha256(STOCK).hexdigest())


def check(base: bytes, target: bytes, docs: list[dict] = DOCS, content=_app) -> list[str]:
    return protected_guard.check(base, target, app_content=content, docs=docs, catalogue={})


def patched_app(at: int, base: bytes = STOCK) -> bytes:
    return _set(base, APP_AT + at)


# a base one earlier write away from stock, three ways: another partition, the application, both
BASES = [make(APP, osd=1), patched_app(0x300), patched_app(0x300, make(APP, osd=1))]


@pytest.mark.parametrize("base", [STOCK, *BASES], ids=["listed", "osd", "app", "both"])
@pytest.mark.parametrize(("at", "name"), [(APP_AT + DANGEROUS[0], "table"), (APP_AT + AP_CODE[0], "setter"),
                                          (FLASH[0] + 4, "pm-key")])
def test_every_range_is_enforced_on_a_patched_base(base, at, name):
    assert any(name in p for p in check(base, _set(base, at)))


@pytest.mark.parametrize("base", BASES, ids=["osd", "app", "both"])
def test_clean_changes_on_a_patched_base_stay_clean(base):
    assert check(base, base) == []
    assert check(base, _set(base, 0x50001)) == []
    assert check(base, _set(base, APP_AT + 0x301)) == []
    assert check(base, STOCK) == []  # back to stock: no protected range differs


def test_an_unlisted_layout_is_refused():
    moved = make(APP, key_at=KEY_AT + 0x1000)
    assert any("no listed image" in p for p in check(moved, _set(moved, 0x50001)))
    assert any("no listed image" in p for p in check(moved, patched_app(0x300, moved)))
    assert check(moved, moved) == []


def test_an_unlisted_layout_keeps_the_partition_id_rule():
    moved = make(APP, key_at=KEY_AT + 0x1000)
    docs = [{**DOCS[0], "partition_id_rule": {"hdcp_ids": ["0109"]}}]
    problems = check(moved, _set(moved, KEY_AT + 0x1000), docs)
    assert any("partition-id-rule/0109" in p for p in problems)


@pytest.mark.parametrize("base", [patched_app(DANGEROUS[0]), make(APP[1:] + b"\0")], ids=["changed-there", "shifted"])
def test_an_application_without_the_listed_bytes_cannot_be_changed(base):
    assert any("hashed dangerous ranges" in p for p in check(base, patched_app(0x300, base)))
    assert any("hashed dangerous ranges" in p for p in check(base, STOCK))
    assert check(base, _set(base, 0x50001)) == []  # the application is untouched
    assert any("pm-key" in p for p in check(base, _set(base, FLASH[0])))


def test_a_listed_image_without_a_hashed_range_cannot_vouch_for_an_application():
    docs = _docs(hashlib.sha256(STOCK).hexdigest(), hashed=False)
    base = make(APP, osd=1)
    assert any("hashed dangerous ranges" in p for p in check(base, patched_app(0x300, base), docs))
    assert check(STOCK, patched_app(0x300), docs) == []  # the listed image itself is placed by its sha256


def test_without_a_readable_application_the_change_is_refused():
    base = make(APP, osd=1)

    def broken(_image):
        raise firmware.ImageError("no stream")

    assert any("cannot be read" in p for p in check(base, patched_app(0x300, base), content=broken))
    assert check(base, patched_app(0x300, base), content=None)


def test_the_real_data_places_a_dell_layout_and_no_other():
    docs = protected_guard.load_data()
    image = bytearray(0x200000)
    table = protected_guard.TABLE_MAGIC + bytes(4) + struct.pack(">HHIIB", 1, 0x0109, 0x15E478, 0x20008, 0)
    image[TABLE_AT : TABLE_AT + len(table)] = table
    image = bytes(image)
    family, ranges, candidates = protected_guard._ranges_for(image, protected_guard.partition_entries(image), docs)
    names = {im["name"] for im in candidates}
    assert {"full 16 MiB flash dump, stock M2T102", "dell-up2718q_M2T102_update-image_8c11000b63e1.dat"} <= names
    assert names <= {"full 16 MiB flash dump, stock M2T102", "dell-up2718q_M2T102_update-image_8c11000b63e1.dat", "synthetic"}
    assert family in ("dell-up2718q", None)
    assert {"fald-config-struct", "backlight setter", "pm-key-range-documented"} <= {r["id"] for r in ranges}
