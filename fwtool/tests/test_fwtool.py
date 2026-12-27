"""fwtool against a synthetic 16 MB image and a simulated flash chip. No hardware."""

import random
import struct
import zlib
from pathlib import Path

import pytest
import realdump
from fwtool import builder, cli, flasher, layout, loader_emu, slots
from fwtool.checksums import crc16_partition, crc32_boot, solve_affine
from fwtool.fake import FakeBridge, Faults, PowerLost
from fwtool.firmware import Descriptor, app_stream, partitions, sha256
from fwtool.flash import FlashError
from fwtool.isp import IspFlash
from fwtool.manifest import PatchSet

PREFIX = 0x30080
AP = PREFIX + 0x3800
REAL_DUMP = realdump.PATH


def _packed(data: bytes) -> bytes:
    # Deliberately poor compression, so that a repacked stream has spare room as stock's does.
    c = zlib.compressobj(1, zlib.DEFLATED, -15, 8, zlib.Z_HUFFMAN_ONLY)
    return c.compress(data) + c.flush()


def _words(seed: int, size: int) -> bytes:
    rng = random.Random(seed)
    words = [rng.randbytes(8) for _ in range(500)]
    return b"".join(rng.choice(words) for _ in range(size // 8))


def make_image() -> bytes:
    image = bytearray(layout.FLASH_SIZE)
    image[:0x1000] = random.Random(1).randbytes(0x1000)  # "8051 stub"

    app = _words(2, 200_000)
    stream = _packed(app)
    length = layout.PREFIX_LENGTH + len(stream) + 6
    image[AP : AP + len(stream) + 10] = stream + struct.pack("<I", len(app)) + b"\x63\x7f\0\0\0\0"

    prefix = bytearray(layout.PREFIX_LENGTH)
    prefix[0x100:0x200] = random.Random(3).randbytes(0x100)
    struct.pack_into("<I", prefix, layout.INFO_MAGIC_AT, layout.INFO_MAGIC)
    prefix[layout.MARKER_AT : layout.MARKER_AT + 3] = layout.MARKER
    struct.pack_into("<II", prefix, layout.IMAGE_LENGTH_AT, length, 0x3800)

    strings = _words(4, 40_000)
    packed = _packed(strings)
    body = packed + struct.pack("<I", len(strings)) + b"\xbe\xef"
    body += bytes((-(len(body) + 2)) % 8)
    body += crc16_partition(body).to_bytes(2, "big")
    entries = [(0x0109, 0x15E478, 0x20008, 0), (0x0820, 0x1A2738, len(body), 4),
               (0xD000, 0x2C2258, 8, 0)]
    table = bytes.fromhex("54454c0958336900") + bytes.fromhex("007b0000")
    table += struct.pack(">H", len(entries)) + b"".join(struct.pack(">HIIB", *e) for e in entries)
    prefix[0x2000 : 0x2000 + len(table)] = table
    image[PREFIX : PREFIX + layout.PREFIX_LENGTH] = prefix

    image[0x15E478 : 0x15E478 + 0x20008] = random.Random(5).randbytes(0x20008)
    image[0x1A2738 : 0x1A2738 + len(body)] = body
    image[0x2C2264:0x2D0000] = b"\xff" * (0x2D0000 - 0x2C2264)
    end = PREFIX + length
    struct.pack_into("<6I", image, layout.DESCRIPTOR, PREFIX, 0x200000, 0x200000 + length, end, 0,
                     crc32_boot(bytes(image[PREFIX:end])))
    image[layout.TRAILER_CRC_AT : layout.TRAILER_CRC_AT + 4] = crc32_boot(
        bytes(image[: layout.TRAILER_CRC_AT])
    ).to_bytes(4, "big")
    return bytes(image)


BASE = make_image()


def patched(target: str, offset: int = 100, base: bytes = BASE) -> bytes:
    if target == "prefix":
        old = base[PREFIX + offset : PREFIX + offset + 4]
    elif target == "app":
        old = app_stream(base).data[offset : offset + 4]
    else:
        part = partitions(base)[0x0820]
        old = zlib.decompressobj(-15).decompress(base[part.address :])[offset : offset + 4]
    new = bytes(b ^ 0x55 for b in old)
    patch_set = PatchSet(
        name="t", description="t", base_sha256=sha256(base),
        patches=[{"target": target, "offset": offset, "expected": old, "replacement": new,
                  "note": "t"}],
    )
    return builder.build(base, patch_set)[0]


RESOURCE = patched("partition:0820")
APPLICATION = patched("app")


def machine(image: bytes = BASE, faults: Faults | None = None):
    bridge = FakeBridge(image, faults)
    return bridge, flasher.Flasher(IspFlash(bridge, sleep=lambda _seconds: None))


def reconnect(bridge: FakeBridge) -> flasher.Flasher:
    bridge.reconnect()
    return flasher.Flasher(IspFlash(bridge, sleep=lambda _seconds: None))


# -- checksums, builder, loader ---------------------------------------------------------------


def test_crc32_matches_a_bitwise_implementation():
    data = random.Random(6).randbytes(500)
    c = 0
    for byte in data:
        c ^= byte << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7 if c & 0x80000000 else c << 1) & 0xFFFFFFFF
    assert crc32_boot(data) == c


def test_forced_bytes_restore_a_crc():
    data = bytearray(random.Random(7).randbytes(1000))
    target = 0x12345678

    def evaluate(x):
        data[500:504] = x.to_bytes(4, "little")
        return crc32_boot(data)

    assert evaluate(solve_affine(evaluate, target)) == target


@pytest.mark.parametrize("target", ["app", "prefix", "partition:0820"])
def test_patched_image_boots_and_keeps_the_stock_checksum_words(target):
    offset = 0x200 if target == "prefix" else 100
    image = patched(target, offset)
    loader_emu.check_resources(image)
    assert loader_emu.boot(image).slot == "primary"
    assert image[layout.DESCRIPTOR : layout.DESCRIPTOR + 32] == BASE[0x10000:0x10020]
    assert image[0x2C2258:0x2C2264] == BASE[0x2C2258:0x2C2264]
    sectors = builder.changed_sectors(BASE, image)
    assert not any(layout.protected_reason(s) for s in sectors)


def test_resource_patch_touches_no_boot_checked_sector():
    sectors = builder.changed_sectors(BASE, RESOURCE)
    assert sectors and not builder.boot_critical(BASE, sectors)


@pytest.mark.parametrize(
    "patch",
    [
        {"target": "app", "offset": 0, "expected": "00000000", "replacement": "11111111"},
        {"target": "partition:0109", "offset": 0, "expected": "00", "replacement": "11"},
        {"target": "prefix", "offset": layout.IMAGE_LENGTH_AT, "expected": "00",
         "replacement": "11"},
    ],
)
def test_builder_refuses_bad_patches(patch):
    patch_set = PatchSet(name="t", description="t", base_sha256=sha256(BASE),
                         patches=[patch | {"note": "t"}])
    with pytest.raises(builder.BuildError):
        builder.build(BASE, patch_set)


def test_manifest_refuses_a_length_change_and_a_wrong_base():
    with pytest.raises(ValueError):
        PatchSet(name="t", description="t", base_sha256="0", patches=[
            {"target": "app", "offset": 0, "expected": "00", "replacement": "0000", "note": "t"}])
    with pytest.raises(builder.BuildError):
        builder.build(BASE, PatchSet(name="t", description="t", base_sha256="0", patches=()))


def test_loader_loops_on_a_bad_crc():
    image = bytearray(BASE)
    image[AP + 50] ^= 1
    with pytest.raises(loader_emu.WouldNotBoot):
        loader_emu.boot(bytes(image))


# -- second slot ------------------------------------------------------------------------------


def armed() -> bytes:
    return slots.arm(slots.add_second_slot(BASE, APPLICATION))


def test_second_slot_boots_and_falls_back():
    image = armed()
    result = loader_emu.boot(image)
    assert result.slot == "second" and result.app == app_stream(APPLICATION).data
    for offset in (slots.SLOT_MAGIC, slots.SLOT_PREFIX + 0x5000):
        broken = bytearray(image)
        broken[offset] ^= 1
        assert loader_emu.boot(bytes(broken)).slot == "primary"


def test_unarmed_slot_is_ignored_and_the_writer_refuses_to_arm():
    combined = slots.add_second_slot(BASE, APPLICATION)
    assert loader_emu.boot(combined).slot == "primary"
    bridge, engine = machine()
    with pytest.raises(flasher.Refused):
        engine.apply(slots.arm(combined), BASE, Path("/nonexistent/never-created"))
    assert not bridge.erased


@pytest.mark.parametrize("fraction", [0.0, 0.001, 0.3, 0.7, 0.999])
def test_power_loss_while_writing_the_armed_slot_leaves_the_primary_bootable(tmp_path, fraction):
    old = armed()
    new = slots.add_second_slot(old, patched("app", 5000))
    bridge, engine = machine(old)
    engine.apply(new, old, tmp_path / "count", commit_sectors=(slots.SLOT_DESCRIPTOR,))
    total = bridge.operations
    assert loader_emu.boot(bytes(bridge.memory)).slot == "second"

    bridge, engine = machine(old, Faults(power_loss_at=max(1, int(total * fraction))))
    with pytest.raises(PowerLost):
        engine.apply(new, old, tmp_path / "cut", commit_sectors=(slots.SLOT_DESCRIPTOR,))
    assert loader_emu.boot(bytes(bridge.memory)).slot == "primary"


# -- slot update that keeps the header --------------------------------------------------------


def stock_slot() -> bytes:
    return slots.arm(slots.add_second_slot(BASE, BASE))


def test_arming_sets_the_slot_offset_and_the_fixed_window():
    image = slots.add_second_slot(BASE, APPLICATION)
    desc = Descriptor.at(slots.arm(image), layout.DESCRIPTOR)
    assert (desc.second, desc.second_window) == (slots.SLOT_DESCRIPTOR, slots.FIXED_WINDOW)
    assert builder.changed_sectors(image, slots.arm(image)) == (layout.DESCRIPTOR,)


def test_slot_update_keeps_the_header_and_the_pointer_sector():
    old = stock_slot()
    new = slots.update_second_slot(old, APPLICATION)
    assert not set(builder.changed_sectors(old, new)) & {layout.DESCRIPTOR, *slots.LIVE_SECTORS}
    result = loader_emu.boot(new)
    assert result.slot == "second" and result.app == app_stream(APPLICATION).data


def test_slot_update_refuses_what_would_need_another_header_or_pointer_sector():
    with pytest.raises(slots.SlotError, match="no slot"):
        slots.update_second_slot(BASE, APPLICATION)
    longer = bytearray(APPLICATION)
    at = PREFIX + layout.IMAGE_LENGTH_AT
    struct.pack_into("<I", longer, at, struct.unpack_from("<I", longer, at)[0] + 16)
    with pytest.raises(slots.SlotError, match="another header"):
        slots.update_second_slot(stock_slot(), bytes(longer))
    unbuilt = bytearray(APPLICATION)
    unbuilt[PREFIX + 0x5000] ^= 1  # not a builder image: the primary's CRC is not kept
    with pytest.raises(slots.SlotError, match="CRC-32"):
        slots.update_second_slot(stock_slot(), bytes(unbuilt))
    moved = bytearray(APPLICATION)
    moved[PREFIX + 0x1800] ^= 1  # prefix byte in the sector of the magic pointer, CRC forced back
    spare = PREFIX + layout.PREFIX_LENGTH - 4
    builder._force(moved, spare, lambda c: crc32_boot(c[PREFIX : Descriptor.at(c, layout.DESCRIPTOR).end]),
                   Descriptor.at(BASE, layout.DESCRIPTOR).crc)
    with pytest.raises(slots.SlotError, match="would change"):
        slots.update_second_slot(stock_slot(), bytes(moved))


def test_power_loss_at_every_operation_of_a_slot_update_leaves_a_whole_application(tmp_path):
    old = stock_slot()
    new = slots.update_second_slot(old, APPLICATION)
    bridge, engine = machine(old)
    engine.apply(new, old, tmp_path / "count")
    total = bridge.operations
    assert bytes(bridge.memory) == new
    assert not set(bridge.erased) & {layout.DESCRIPTOR, *slots.LIVE_SECTORS}
    apps = {app_stream(BASE).data, app_stream(APPLICATION).data}
    for point in sorted({1, 2, total, *range(1, total + 1, max(1, total // 40))}):
        bridge, engine = machine(old, Faults(power_loss_at=point))
        with pytest.raises(PowerLost):
            engine.apply(new, old, tmp_path / f"cut{point}")
        assert loader_emu.boot(bytes(bridge.memory)).app in apps, point


# -- ISP framing ------------------------------------------------------------------------------


class Recorder:
    def __init__(self):
        self.sent = []

    def write(self, channel, data):
        self.sent.append((channel, bytes(data)))

    def read(self, channel, length):
        return bytes(length) if self.sent[-2][1][:2] != b"\x10\x05" else bytes([self.status.pop(0)])


def test_erase_framing():
    bus = Recorder()
    bus.status = [0, 2, 0]
    IspFlash(bus).erase_sector(0x1A2000)
    data = [d for c, d in bus.sent if c == 0x49 and d[:2] != b"\x10\x05" and d[0] == 0x10]
    assert data == [b"\x10\x06", b"\x10\x20\x1a\x20\x00", b"\x10\x04"]


@pytest.mark.parametrize("address", [0, 0x10000, 0x2F000, 0x15E000, 0x17E000, 0x2C2000, 0x1A2001])
def test_isp_layer_refuses_protected_sectors(address):
    bus = Recorder()
    with pytest.raises(FlashError):
        IspFlash(bus).erase_sector(address)
    assert not bus.sent


def test_page_program_may_not_cross_a_page():
    with pytest.raises(FlashError):
        IspFlash(Recorder()).program_page(0x1A2080, bytes(256))


def test_cores_are_halted_before_isp_is_entered_and_released_before_reset():
    bridge = FakeBridge(BASE)
    sent = []
    write = bridge.write
    bridge.write = lambda channel, data: (sent.append((channel, bytes(data))), write(channel, data))
    flash = IspFlash(bridge, sleep=lambda _seconds: None)
    flash.prepare_write()
    channels = [c for c, _ in sent]
    entry = channels.index(0x49)  # both ISP entries, then only the halt read-back (debug port, bridge)
    assert sent[2] == (0x59, b"SERDB") and channels[entry:entry + 4] == [0x49] * 4
    assert 0x49 not in channels[entry + 4:]
    assert bridge.registers[0x100FD7] & 0x80 and bridge.registers[0x426] & 0x01
    sent.clear()
    assert flash.reset() is False  # released; Dell never sends 0x24 after a write session
    assert not bridge.registers[0x426] & 0x01
    assert sent[-3:] == [(0x59, b"\x10\xc0\xc1\xff"), (0x59, b"\x34"), (0x59, b"\x45")]
    assert bridge.resets == 0


# -- flasher ----------------------------------------------------------------------------------


def test_apply_then_restore(tmp_path):
    bridge, engine = machine()
    written = engine.apply(RESOURCE, BASE, tmp_path)
    assert written and bytes(bridge.memory) == RESOURCE
    assert (tmp_path / "backup.bin").read_bytes() == BASE
    assert bridge.resets == 0  # the engine never resets; the command line does, on success
    engine.restore(tmp_path)
    assert bytes(bridge.memory) == BASE


def test_a_used_session_directory_is_refused(tmp_path):
    _, engine = machine()
    engine.apply(RESOURCE, BASE, tmp_path)
    with pytest.raises(flasher.Refused):
        engine.apply(BASE, BASE, tmp_path)


def test_boot_checked_sectors_need_the_flag_and_go_last_and_together(tmp_path):
    bridge, engine = machine()
    with pytest.raises(flasher.Refused):
        engine.apply(APPLICATION, BASE, tmp_path)
    assert not bridge.erased
    both = patched("partition:0820", base=BASE)
    target = bytearray(APPLICATION)
    part = slice(0x1A2000, 0x1C0000)
    target[part] = both[part]
    target = bytearray(target)
    target[layout.TRAILER_CRC_AT : layout.TRAILER_CRC_AT + 4] = crc32_boot(
        bytes(target[: layout.TRAILER_CRC_AT])
    ).to_bytes(4, "big")
    plan = flasher.Flasher._plan(BASE, bytes(target[:0x2C2000]) + BASE[0x2C2000:], True, ())
    critical = builder.boot_critical(BASE, plan)
    assert critical and plan[-len(critical):] == list(critical) and len(critical) < len(plan)


def test_reads_that_disagree_stop_before_writing(tmp_path):
    bridge, engine = machine(faults=Faults(corrupt_read={0x100000: 1}))
    with pytest.raises(flasher.Refused):
        engine.apply(RESOURCE, BASE, tmp_path)
    assert not bridge.erased and not (tmp_path / "backup.bin").exists()


@pytest.mark.parametrize("attribute,value", [("status_register", 0x3C), ("jedec", b"\0\0\0")])
def test_wrong_chip_state_stops_before_writing(tmp_path, attribute, value):
    bridge, engine = machine()
    setattr(bridge, attribute, value)
    with pytest.raises((flasher.Refused, FlashError)):
        engine.apply(RESOURCE, BASE, tmp_path)
    assert not bridge.erased


def test_target_that_would_not_boot_is_refused(tmp_path):
    broken = bytearray(APPLICATION)
    broken[AP + 10] ^= 1
    bridge, engine = machine()
    with pytest.raises(flasher.Refused):
        engine.apply(bytes(broken), BASE, tmp_path, allow_boot_critical=True)
    assert not bridge.erased


def test_restore_refuses_a_backup_that_would_not_boot(tmp_path):
    broken = bytearray(BASE)
    broken[AP + 10] ^= 1
    bridge, engine = machine(bytes(broken))
    engine.apply(BASE, BASE, tmp_path, allow_boot_critical=True)  # repairs the dead image
    assert bytes(bridge.memory) == BASE
    with pytest.raises(flasher.Refused):
        engine.restore(tmp_path)
    assert bytes(bridge.memory) == BASE


def _first_sector() -> int:
    return builder.changed_sectors(BASE, RESOURCE)[0]


def test_one_bad_page_is_retried(tmp_path):
    bridge, engine = machine(faults=Faults(corrupt_program={_first_sector() + 0x800: 1}))
    engine.apply(RESOURCE, BASE, tmp_path)
    assert bytes(bridge.memory) == RESOURCE


@pytest.mark.parametrize(
    "faults",
    [
        Faults(corrupt_program={_first_sector() + 0x800: 99}),
        Faults(stuck_erase={_first_sector()}),
    ],
    ids=["bad-page", "stuck-erase"],
)
def test_persistent_failure_stops_without_reset(tmp_path, faults):
    bridge, engine = machine(faults=faults)
    with pytest.raises(flasher.WriteFailed):
        engine.apply(RESOURCE, BASE, tmp_path)
    assert bridge.resets == 0


def _operations() -> int:
    return len(builder.changed_sectors(BASE, RESOURCE)) * 17


@pytest.mark.parametrize("point", [1, 2, 9, 17, 18, 40])
@pytest.mark.parametrize("finish", ["resume", "restore"])
def test_power_loss_then_resume_or_restore(tmp_path, point, finish):
    assert point <= _operations()
    bridge, engine = machine(faults=Faults(power_loss_at=point))
    with pytest.raises(PowerLost):
        engine.apply(RESOURCE, BASE, tmp_path)
    assert bridge.resets == 0
    getattr(reconnect(bridge), finish)(tmp_path)
    assert bytes(bridge.memory) == (RESOURCE if finish == "resume" else BASE)


def test_unstable_reads_of_the_interrupted_sector_do_not_block_recovery(tmp_path):
    bridge, engine = machine(faults=Faults(power_loss_at=2))
    with pytest.raises(PowerLost):
        engine.apply(RESOURCE, BASE, tmp_path)
    engine = reconnect(bridge)
    bridge.faults.flaky_read = {_first_sector() + 0xF00}  # half erased: marginal cells
    original = bridge._erase

    def erase(sector, half):  # a proper erase settles them
        original(sector, half)
        if sector == _first_sector():
            bridge.faults.flaky_read = set()

    bridge._erase = erase
    engine.restore(tmp_path)
    assert bytes(bridge.memory) == BASE


def test_a_single_usb_drop_is_retried_and_a_dead_link_stops(tmp_path):
    bridge, engine = machine()
    engine.apply(RESOURCE, BASE, tmp_path / "count")
    middle = bridge.writes // 2
    for drop in range(middle, middle + 6):
        bridge, engine = machine(faults=Faults(usb_drop_at=drop))
        try:
            engine.apply(RESOURCE, BASE, tmp_path / str(drop))
        except TimeoutError:
            assert bridge.resets == 0
            reconnect(bridge).resume(tmp_path / str(drop))
        assert bytes(bridge.memory) == RESOURCE


def test_a_corrupted_address_elsewhere_is_found_by_the_final_verify(tmp_path):
    bridge, engine = machine()
    program = bridge._program

    def stray(address, data, half):
        program(address, data, half)
        bridge.memory[0x400000] = 0x12

    bridge._program = stray
    with pytest.raises(flasher.WriteFailed, match="0x400000"):
        engine.apply(RESOURCE, BASE, tmp_path)
    bridge._program = program
    engine.restore(tmp_path)
    assert bytes(bridge.memory) == BASE


def test_command_line_dry_run_opens_nothing(tmp_path):
    (tmp_path / "base").write_bytes(BASE)
    (tmp_path / "target").write_bytes(RESOURCE)
    arguments = ["flash", "--base", str(tmp_path / "base"), "--target", str(tmp_path / "target")]
    assert cli.main(arguments) == 0  # conftest makes any HID access fail the test


def test_scratch_image_and_a_session_with_nothing_to_write(tmp_path):
    (tmp_path / "base").write_bytes(BASE)
    assert cli.main(["scratch", "--base", str(tmp_path / "base"), "--out",
                     str(tmp_path / "scratch")]) == 0
    scratch = (tmp_path / "scratch").read_bytes()
    assert builder.changed_sectors(BASE, scratch) == (cli.SCRATCH_SECTOR,)
    bridge, engine = machine()
    assert engine.apply(BASE, BASE, tmp_path / "rehearsal") == 0 and not bridge.erased
    assert engine.apply(scratch, BASE, tmp_path / "scratch-session") == 1


def test_command_line_releases_only_after_success_and_never_resets(tmp_path, monkeypatch):
    resets = []
    monkeypatch.setattr(IspFlash, "release", lambda self: resets.append(True))
    monkeypatch.setattr(IspFlash, "reset", lambda self: pytest.fail("0x24 after a write"))
    for name, data in (("base", BASE), ("target", RESOURCE), ("chip", BASE)):
        (tmp_path / name).write_bytes(data)
    arguments = ["flash", "--base", str(tmp_path / "base"), "--target", str(tmp_path / "target"),
                 "--session", str(tmp_path / "s"), "--simulate", str(tmp_path / "chip"), "--write"]
    assert cli.main(arguments) == 0 and len(resets) == 1
    assert cli.main(arguments) == 1 and len(resets) == 1  # used session: refused, no reset
    assert Descriptor.at(BASE, layout.DESCRIPTOR).second == 0


# -- the real dump, when present --------------------------------------------------------------


@pytest.mark.skipif(not REAL_DUMP.exists(), reason="flash dump not present")
def test_first_patch_on_the_real_dump():
    base = REAL_DUMP.read_bytes()
    manifest = Path(builder.__file__).parent / "patches" / "osd_plus_sign.json"
    image, report = builder.build(base, PatchSet.load(manifest))
    assert report.boot_critical_sectors == ()
    assert set(report.changed_sectors) <= set(range(0x1A2000, 0x1A9000, 0x1000))
    assert slots.arm(slots.add_second_slot(base, image))


# -- a target that holds a slot and a module, and the recovery path --------------------------------


def _with_module(image: bytes) -> bytes:
    """`image` with a module in its sector, placed by hand: module.install refuses a slot."""
    from fwtool import module

    packed = module.pack(bytes(range(1, 100)), module.build_id(app_stream(image).data))
    out = bytearray(image)
    out[layout.MODULE_AREA : layout.MODULE_AREA + len(packed)] = packed
    return bytes(out)


def _slot_images():
    slotted = slots.add_second_slot(BASE, RESOURCE)
    return slotted, slots.arm(slotted)


def test_the_slot_module_conflict_is_found_in_every_form():
    slotted, armed = _slot_images()
    assert slots.slot_module_conflict(BASE) is None
    assert slots.slot_module_conflict(slotted) is None and slots.slot_module_conflict(armed) is None
    assert slots.slot_module_conflict(_with_module(BASE)) is None
    assert "both" in slots.slot_module_conflict(_with_module(slotted))
    assert "arms" in slots.slot_module_conflict(_with_module(armed))
    descriptor_only = bytearray(_with_module(BASE))  # armed descriptor, no slot magic, with module
    struct.pack_into("<I", descriptor_only, layout.DESCRIPTOR + 0x18, slots.SLOT_DESCRIPTOR)
    assert "arms" in slots.slot_module_conflict(bytes(descriptor_only))


@pytest.mark.parametrize("kind", ["slot and module", "armed slot and module"])
def test_the_flasher_refuses_a_target_that_holds_a_slot_and_a_module(tmp_path, kind):
    slotted, armed = _slot_images()
    target = _with_module(slotted if kind == "slot and module" else armed)
    bridge, engine = machine(armed if kind == "armed slot and module" else slotted)
    with pytest.raises(flasher.Refused, match="module"):
        engine.apply(target, bridge_image(bridge), tmp_path / "s")
    assert not bridge.operations and not bridge.erased and not bridge.programmed
    assert not (tmp_path / "s").exists()  # nothing was even saved


def bridge_image(bridge: FakeBridge) -> bytes:
    return bytes(bridge.memory)


def test_resume_refuses_a_session_whose_target_holds_both(tmp_path):
    from fwtool.journal import Journal

    slotted, _ = _slot_images()
    target = _with_module(slotted)
    session = tmp_path / "s"
    session.mkdir()
    (session / "backup.bin").write_bytes(slotted)
    (session / "target.bin").write_bytes(target)
    Journal(backup_sha256=sha256(slotted), target_sha256=sha256(target), plan=[]).save(session)
    bridge, engine = machine(slotted)
    with pytest.raises(flasher.Refused, match="both"):
        engine.resume(session)
    assert not bridge.operations


def test_a_slot_alone_and_a_module_alone_are_still_written(tmp_path):
    slotted, _ = _slot_images()
    bridge, engine = machine(BASE)
    engine.apply(slotted, BASE, tmp_path / "a", allow_boot_critical=True)
    assert bytes(bridge.memory) == slotted
    bridge, engine = machine(BASE)
    engine.apply(_with_module(BASE), BASE, tmp_path / "b", allow_boot_critical=True)


def test_recover_waits_for_the_write_in_progress_before_write_disable():
    """WRDI while WIP is set is ignored by the chip: recover polls RDSR until WIP is clear first."""
    bridge = FakeBridge(BASE)
    bridge.in_isp = True
    busy = [3]  # the first reads report WIP
    answer = bridge._answer

    def slow(command):
        if command == b"\x05" and busy[0]:
            busy[0] -= 1
            return bytes([0x01])
        return answer(command)

    bridge._answer = slow
    sent = []
    write = bridge.write
    bridge.write = lambda channel, data: (sent.append(bytes(data)), write(channel, data))
    IspFlash(bridge, sleep=lambda _s: None, halt_cores=False).recover()
    wrdi = sent.index(b"\x10\x04") if b"\x10\x04" in sent else None
    assert wrdi is not None and busy[0] == 0  # every busy answer was consumed before WRDI
    assert sent[0] == b"\x12"
    assert sent[:wrdi].count(b"\x10\x05") >= 4
    assert sent[wrdi + 1] == b"\x12"


# -- read-only helpers the datasheet analysis recommended (never run on the monitor) -------------------


def test_rdscur_and_rdsfdp_read_through_the_fake_and_send_only_quiet_commands():
    bridge = FakeBridge(BASE)
    bridge.security_register, bridge.sfdp = 0x80, b"SFDP" + bytes(range(252))
    sent = []
    write = bridge.write
    bridge.write = lambda channel, data: (sent.append(bytes(data)), write(channel, data))
    flash = IspFlash(bridge, sleep=lambda _s: None, halt_cores=False)
    flash.enter()
    sent.clear()
    assert flash.read_security_register() == 0x80
    assert sent == [b"\x10\x2b", b"\x11", b"\x12"]
    sent.clear()
    assert flash.read_sfdp(0, 8) == b"SFDP\x00\x01\x02\x03"
    assert sent == [b"\x10\x5a\x00\x00\x00\x00", b"\x11", b"\x12"]
    assert flash.read_sfdp(0x10, 4) == bridge.sfdp[0x10:0x14]
    assert bridge.hazards == [] and not bridge.operations
    for bad in ((0x100, 1), (0xFF, 2), (0, 0), (0, 257)):
        with pytest.raises(FlashError):
            flash.read_sfdp(*bad)


def test_hash_guarded_patch_applies_only_to_the_matching_bytes():
    import hashlib
    from fwtool.manifest import Patch
    orig = b"\x01\x02\x03\x04"
    p = Patch(target="app", offset=2, expected_sha256=hashlib.sha256(orig[2:]).hexdigest(), length=2, replacement=b"\xaa\xbb", note="n")
    assert builder.apply_patches(orig, [p]) == b"\x01\x02\xaa\xbb"
    with pytest.raises(builder.BuildError, match="expected bytes"):
        builder.apply_patches(b"\x01\x02\x03\x05", [p])
    with pytest.raises(ValueError):
        Patch(target="app", offset=0, expected_sha256=p.expected_sha256, replacement=b"\xaa\xbb", note="n")  # hash without length
    with pytest.raises(ValueError):
        Patch(target="app", offset=0, expected=b"\x00\x00", expected_sha256=p.expected_sha256, length=2, replacement=b"\xaa\xbb", note="n")


def test_short_hash_guard_and_context_window_patch():
    """Anchor policy (D-C): `expected_sha256_16` plus `length`, and an `anchor_*` context window around a small edit."""
    import hashlib
    from fwtool.manifest import Patch
    orig = bytes(range(10, 60))
    h = hashlib.sha256(orig[10:12]).hexdigest()[:16]
    p = Patch(target="app", offset=10, expected_sha256_16=h, length=2, replacement=b"\xaa\xbb", note="n")
    assert builder.apply_patches(orig, [p]) == orig[:10] + b"\xaa\xbb" + orig[12:]
    with pytest.raises(builder.BuildError, match="expected bytes"):
        builder.apply_patches(orig[:10] + b"\x00\x00" + orig[12:], [p])
    w = hashlib.sha256(orig[6:40]).hexdigest()[:16]
    q = Patch(target="app", offset=10, expected=orig[10:11], replacement=b"\xaa", anchor_sha256_16=w, anchor_len=34, anchor_before=4, note="n")
    assert builder.apply_patches(orig, [q])[10] == 0xAA
    with pytest.raises(builder.BuildError, match="context hash"):
        builder.apply_patches(orig[:30] + b"\x00" + orig[31:], [q])
    with pytest.raises(ValueError):
        Patch(target="app", offset=10, expected=orig[10:11], replacement=b"\xaa", anchor_sha256_16=w, note="n")  # hash without length
    with pytest.raises(ValueError):
        Patch(target="app", offset=0, expected=b"\x00", expected_sha256_16=h, length=1, replacement=b"\xaa", note="n")  # two guards


def test_committed_fwtool_patches_obey_the_anchor_cap():
    import json
    from pathlib import Path
    from fwtool.manifest import MAX_LITERAL_BYTES, PatchSet
    for f in sorted((Path(__file__).resolve().parents[1] / "patches").glob("*.json")):
        ps = PatchSet.load(f)
        assert all(p.expected is None or len(p.expected) <= MAX_LITERAL_BYTES for p in ps.patches), f.name
        assert json.loads(f.read_text())["patches"]
