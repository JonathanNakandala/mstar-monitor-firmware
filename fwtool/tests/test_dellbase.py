"""A patch set names Dell's firmware, not one monitor's dump: which bases fit, and which place is named when one does not.
On a made-up firmware; the last tests are on Dell's real one and are skipped without it."""

import hashlib
import json
import os
from pathlib import Path

import pytest
import realdump
from fwtool import builder, dellbase, layout
from fwtool.checksums import crc32_boot
from fwtool.firmware import Descriptor, app_stream, partitions, sha256
from fwtool.manifest import ManifestError, PatchSet
from test_fwtool import BASE

PATCHES = sorted((Path(builder.__file__).parent / "patches").glob("*.json"))
NAME = "made-up/1"
WORD = layout.TRAILER_CRC_AT
END = 0x2C2264
UPDATE = Path(os.environ.get("UP2718Q_UPDATE", realdump.ROOT / "firmware-library" / "UP2718Q-update.dat"))


@pytest.fixture(autouse=True)
def made_up(monkeypatch):
    """The made-up image as a known firmware, with the places of the real one."""
    areas = tuple(dellbase.Area(a.start, a.end, a.name, hashlib.sha256(BASE[a.start : a.end]).hexdigest())
                  for a in dellbase.M2T102.areas)
    monkeypatch.setitem(dellbase.KNOWN, NAME, dellbase.Firmware(NAME, areas, int.from_bytes(BASE[WORD : WORD + 4], "big")))


def changed(at: int, *, refit: bool = False, value: int = 0xA5) -> bytes:
    """BASE with one other byte; `refit` also corrects the stored checksum, as somebody who made an image would."""
    image = bytearray(BASE)
    image[at] ^= value
    if refit:
        image[WORD : WORD + 4] = crc32_boot(bytes(image[:WORD])).to_bytes(4, "big")
    return bytes(image)


def patch_set(base: bytes = BASE, **more) -> PatchSet:
    old = app_stream(base).data[100:104]
    return PatchSet(name="t", description="t", patches=[
        {"target": "app", "offset": 100, "expected": old, "replacement": bytes(b ^ 0x55 for b in old), "note": "t"}],
        **(more or {"firmware": NAME}))


def second_unit() -> bytes:
    """The same firmware on another monitor: something else in every place that may differ."""
    image = bytearray(BASE)
    for n, (start, end, _why) in enumerate(dellbase.MAY_DIFFER):
        for at in (start, (start + end) // 2, end - 4):
            image[at : at + 4] = bytes([n + 1, 2, 3, 4])
    return bytes(image)


def test_the_same_firmware_on_another_monitor_builds():
    other = second_unit()
    assert other != BASE and dellbase.problem(other, NAME) is None
    image, report = builder.build(other, patch_set())
    first, _ = builder.build(BASE, patch_set())
    assert builder.changed_sectors(other, image) == builder.changed_sectors(BASE, first) == report.changed_sectors
    for start, end, _why in dellbase.MAY_DIFFER:
        assert image[start:end] == other[start:end]  # carried over
    assert report.base_sha256 == sha256(other) and report.image_sha256 == sha256(image)  # the session pins this one image


def test_naming_the_firmware_builds_what_naming_the_image_builds():
    assert builder.build(BASE, patch_set()) == builder.build(BASE, patch_set(base_sha256=sha256(BASE)))


CHECKED = [(at, f"{a.start:#08x}-{a.end:#08x} ({a.name})") for a in dellbase.M2T102.areas for at in (a.start, a.end - 1)]


@pytest.mark.parametrize(("at", "place"), CHECKED, ids=[hex(at) for at, _ in CHECKED])
def test_one_changed_byte_is_refused_and_its_area_named(at, place):
    # with the stored checksum forced back to its old value too: then only the area's own check can see it
    image = bytearray(changed(at))
    spare = next(s for s in (0x28000, 0x2B000) if not s <= at < s + 4)

    def value(x: int) -> int:
        image[spare : spare + 4] = x.to_bytes(4, "little")
        return crc32_boot(bytes(image[:WORD]))

    from fwtool.checksums import solve_affine

    value(solve_affine(value, int.from_bytes(BASE[WORD : WORD + 4], "big")))
    why = dellbase.problem(bytes(image), NAME)
    assert place in why and "checksum" not in why
    with pytest.raises(builder.BuildError, match="not an unchanged"):
        builder.build(bytes(image), patch_set())


@pytest.mark.parametrize(("start", "end"), [(a, b) for a, b, _ in dellbase.UNUSED])
def test_free_flash_that_this_project_uses_must_be_empty(start, end):
    for at in (start, end - 1):
        for value in (0x01, 0xFF):
            why = dellbase.problem(changed(at, value=value), NAME)
            assert f"{start:#08x}-{end:#08x}" in why and "not empty" in why
    with pytest.raises(builder.BuildError, match="not empty"):
        builder.build(changed(start), patch_set())


@pytest.mark.parametrize("start", [a for a, _ in dellbase.LEFT_OUT])
def test_the_places_without_a_checksum_of_their_own_are_covered_by_dells(start):
    why = dellbase.problem(changed(start), NAME)
    assert "the firmware checksum does not fit" in why
    # An image made to fit itself is not this firmware either.
    assert "the stored firmware checksum" in dellbase.problem(changed(start, refit=True), NAME)
    for image in (changed(start), changed(start, refit=True)):
        with pytest.raises(builder.BuildError):
            builder.build(image, patch_set())


def test_a_base_that_already_holds_something_is_refused():
    clamp = builder.build(BASE, patch_set())[0]
    assert "partition table and application" in dellbase.problem(clamp, NAME)
    with_module = bytearray(BASE)
    with_module[layout.MODULE_AREA : layout.MODULE_AREA + 4] = b"MOD1"
    assert "loader's module" in dellbase.problem(bytes(with_module), NAME)


def test_other_firmware_and_other_sizes_are_refused():
    assert "does not know" in dellbase.problem(BASE, "dell-up2718q/M2T101")
    assert "16 MB" in dellbase.problem(BASE[:END], NAME)
    assert dellbase.problem(BASE, dellbase.M2T102.name)  # the made-up one is not Dell's
    with pytest.raises(builder.BuildError, match="does not know"):
        builder.build(BASE, patch_set(firmware="x"))


def test_a_refusal_names_places_only():
    why = dellbase.problem(changed(0x40000), NAME)
    assert not any(a.sha256[:8] in why for a in dellbase.KNOWN[NAME].areas)


def test_every_place_is_checked_or_listed_as_one_that_may_differ():
    spans = sorted([*((a.start, a.end) for a in dellbase.M2T102.areas), *dellbase.LEFT_OUT, (WORD, WORD + 4),
                    *((a, b) for a, b, _ in (*dellbase.UNUSED, *dellbase.MAY_DIFFER))])
    joined = [spans[0]]
    for start, end in spans[1:]:
        assert start <= joined[-1][1], f"nothing said about {joined[-1][1]:#x}-{start:#x}"
        joined.append((start, max(end, joined[-1][1])))
    assert joined[0][0] == 0 and joined[-1][1] == layout.FLASH_SIZE


def test_everything_a_build_or_a_module_touches_is_checked():
    fixed = [(a.start, a.end) for a in dellbase.M2T102.areas]
    empty = [(a, b) for a, b, _ in dellbase.UNUSED]

    def inside(start: int, end: int, spans) -> bool:
        return any(a <= start and end <= b for a, b in spans)

    desc = Descriptor.at(BASE, layout.DESCRIPTOR)
    assert inside(layout.DESCRIPTOR, layout.DESCRIPTOR + 32, fixed) and inside(desc.prefix, desc.end, fixed)
    assert inside(*layout.MODULE_LANDING, fixed) and inside(layout.PADDING_START, layout.PADDING_END, fixed)
    for part in partitions(BASE).values():
        if part.compressed:
            assert inside(part.address, part.address + part.length, fixed)
    assert inside(layout.MODULE_AREA, layout.MODULE_AREA + layout.SECTOR, empty)
    assert all(inside(at, at + layout.CODE_COPY_BYTES, empty) for at in layout.CODE_COPIES)
    assert inside(*layout.CALIBRATION_AREA, empty)


def test_a_patch_set_names_one_thing_only(tmp_path):
    for more in ({}, {"firmware": NAME, "base_sha256": "0" * 64}):
        with pytest.raises(ValueError, match="exactly one"):
            PatchSet(name="t", description="t", patches=(), **more)
    files = []
    for i, name in enumerate((NAME, "other")):
        files.append(tmp_path / f"{i}.json")
        files[-1].write_text(json.dumps({"name": str(i), "description": "d", "firmware": name, "patches": []}))
    with pytest.raises(ManifestError, match="different base"):
        PatchSet.load_all(files)


def test_the_patch_files_here_name_the_firmware_and_no_dump():
    assert len(PATCHES) == 7
    for path in PATCHES:
        loaded = PatchSet.load(path)
        assert loaded.firmware == dellbase.M2T102.name and "sha256\": \"" not in path.read_text().split('"patches"')[0], path.name


@pytest.mark.skipif(not realdump.PATH.exists(), reason="flash dump not present")
@pytest.mark.parametrize("path", PATCHES, ids=[p.stem for p in PATCHES])
def test_the_real_dump_builds_the_same_as_when_it_is_named_itself(path):
    base, loaded = realdump.PATH.read_bytes(), PatchSet.load(path)
    itself = loaded.model_copy(update={"firmware": None, "base_sha256": sha256(base)})
    assert builder.build(base, loaded) == builder.build(base, itself)


@pytest.mark.skipif(not UPDATE.exists(), reason="Dell's update file not present")
def test_the_checksums_fit_dells_own_update_file():
    image = UPDATE.read_bytes()
    base = image + b"\xff" * (layout.FREE_AREA - len(image)) + bytes(layout.FLASH_SIZE - layout.FREE_AREA)
    assert dellbase.problem(base, dellbase.M2T102.name) is None
