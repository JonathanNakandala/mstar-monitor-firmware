"""Flash operations over a simulated DDC/I2C bus, with single faults. No device, no IOKit."""

import pytest

from fwtool.fake import ChipBridge
from fwtool import layout
from fwtool.flash import FlashError
from fwtool.hdmi import ddc_isp
from fwtool.hdmi.ddc_isp import DdcFlash
from fwtool.hdmi.fake_ddc import BusFault, DdcResponder, Nack, single_faults

QUIET = {"sleep": lambda _: None}
ERASE_AT, PROGRAM_AT, MODULE_AT = 0x950000, 0x95A1FC, 0x374100
PROGRAM_DATA = bytes([0x12, 0xFF, 0x34, 0x56])  # one 0xFF is skipped; the page ends after it


def make_image() -> bytes:
    image = bytearray((bytes(range(1, 256)) + b"\x5a") * (layout.FLASH_SIZE // 256))
    image[0x029400:0x030000] = b"\xff" * (0x030000 - 0x029400)  # erased padding
    image[0x023700:0x023800] = bytes(0x100)  # where the module's repeated opcode lands: zero
    image[0x2D0000:] = bytes(layout.FLASH_SIZE - 0x2D0000)  # free flash is zero-filled
    image[0x374000:0x375000] = b"\xff" * 0x1000  # erased target sectors
    image[0x95A000:0x95B000] = b"\xff" * 0x1000
    image[ERASE_AT : ERASE_AT + 0x1000] = bytes(range(1, 256)) * 16 + bytes(16)  # to be erased
    return bytes(image)


IMAGE = make_image()


def session(faults=(), **kw):
    bus = DdcResponder(IMAGE, faults, **kw)
    return bus, DdcFlash(bus, **QUIET)


def scenario_erase(flash):
    flash.prepare_write()
    flash.erase_sector(ERASE_AT)


def scenario_program(flash):
    flash.prepare_write()
    flash.program_verified(PROGRAM_AT, PROGRAM_DATA)


def scenario_module(flash):
    flash.prepare_write()
    flash.program_verified(MODULE_AT, bytes([0x80, 0x01]))


# -- what is sent ------------------------------------------------------------------------------


def test_identify_read_and_clean_operations():
    bus, flash = session()
    flash.enter()
    assert flash.identify() == layout.JEDEC_ID
    assert flash.read(0x10, 40) == IMAGE[0x10:0x38]
    scenario_erase(flash)
    assert flash.blank_check(ERASE_AT, 0x100) and bytes(bus.memory[ERASE_AT : ERASE_AT + 4096]) == b"\xff" * 4096
    scenario_program(flash)
    assert bytes(bus.memory[PROGRAM_AT : PROGRAM_AT + 4]) == bytes([0x12, 0xFF, 0x34, 0x56])
    flash.reset()
    assert bus.chip.resets == 1 and bus.log[-1] == ("W", 0x49, b"\x24")


def test_reads_are_at_most_16_bytes_and_resend_the_command():
    bus, flash = session()
    flash.enter()
    flash.read(0x1000, 40)
    reads = [e for e in bus.log if e[0] == "R"]
    assert [e[3] for e in reads] == [16, 16, 8] and all(e[2] == 0x11 for e in reads)
    with pytest.raises(ValueError):
        DdcFlash(bus, read_chunk=17)


# -- the address policy ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "address",
    [0x0, 0x20000, 0x160000, 0x2C3000, 0x400000, 0x500000, 0x93FF00, 0xA60000, 0xA70100, 0xD80000,
     0xC70000, 0xB90010, 0x2D0000, 0x600000],
)
def test_refused_program_addresses_send_nothing(address):
    bus, flash = session()
    with pytest.raises(FlashError):
        flash.program_page(address, b"\x00")
    assert bus.log == []


def test_refuses_a_landing_that_is_not_padding_or_zero():
    image = bytearray(IMAGE)
    image[0x02A1A1] = 0x00  # padding byte already programmed (0x00 is fine...)
    image[0x02A1A2] = 0x5A  # ...but this one is not erased
    bus = DdcResponder(bytes(image))
    flash = DdcFlash(bus, **QUIET)
    flash.enter()
    with pytest.raises(FlashError, match="would program"):
        flash.program_page(0xA1A100, b"\x01")
    assert not [e for e in bus.log if e[0] == "W" and e[2][:2] == b"\x10\x02"]


def test_erase_refuses_protected_and_unaligned():
    bus, flash = session()
    for address in (0x10000, 0x2D0000 + 1, 0x15F000):
        with pytest.raises(FlashError):
            flash.erase_sector(address)
    assert bus.log == []


# -- single faults: nothing outside the intended page ----------------------------------------------


def changed(before: bytes | bytearray, after: bytearray) -> set[int]:
    """Addresses whose byte differs (compared in 4 KB pieces)."""
    out = set()
    for start in range(0, layout.FLASH_SIZE, 4096):
        if before[start : start + 4096] != after[start : start + 4096]:
            out.update(i for i in range(start, start + 4096) if before[i] != after[i])
    return out


def allowed_outside(address: int) -> set[int]:
    """Where a single fault may legitimately put bytes: the 2 landing bytes of a repeated opcode
    (zero or erased padding, checked by DdcFlash before programming)."""
    landing = ddc_isp.landing_of(address)
    return {landing, landing + 1}


def campaign(scenario, region: range, extra: set[int], target: int):
    clean, flash = session()
    scenario(flash)
    log = list(clean.log)
    runs = silent = 0
    for fault in single_faults(log):
        bus, flash = session([fault])
        try:
            scenario(flash)
            returned = True
        except (OSError, FlashError):
            returned = False
        runs += 1
        assert bus.chip.hazards == [] and bus.chip.unwanted == [], fault  # no hazardous chip command
        stray = changed(IMAGE, bus.memory) - set(region) - extra
        assert not stray, (fault, sorted(stray)[:8])
        # recover, then the operation can be repeated cleanly
        try:
            flash.recover()
        except (OSError, FlashError):
            pass
        if returned:
            silent += scenario_result_wrong(scenario, bus, target)
    return runs, silent


UNCHANGED_ERASES: list[bytes] = []


def scenario_result_wrong(scenario, bus, target) -> int:
    """1 if the operation reported success but the target is not as asked (silent corruption)."""
    if scenario is scenario_erase:
        sector = bytes(bus.memory[target : target + 4096])
        if sector == IMAGE[target : target + 4096]:
            # The chip rejected a damaged erase command and DdcFlash.erase_sector does not read
            # back, so it returned. Not silent corruption: the sector is untouched and the
            # flasher's blank check after every erase (Flasher._write_sector) refuses to go on.
            UNCHANGED_ERASES.append(sector)
            return 0
        return int(sector != b"\xff" * 4096)
    want = {scenario_program: PROGRAM_DATA, scenario_module: bytes([0x80, 0x01])}[scenario]
    page = bytearray(IMAGE[target : target + len(want)])
    for i, b in enumerate(want):
        page[i] &= b
    return int(bytes(bus.memory[target : target + len(want)]) != bytes(page))


def test_every_single_fault_of_an_erase_stays_in_the_sector():
    UNCHANGED_ERASES.clear()
    runs, silent = campaign(scenario_erase, range(ERASE_AT, ERASE_AT + 4096), set(), ERASE_AT)
    assert runs > 150 and silent == 0
    # A damaged erase frame is rejected by the chip and erase_sector returns without noticing (the
    # erase frame is the one fault that shows, 11 of them today). None of those sectors is blank, so
    # the blank check that the flasher makes after every erase catches each.
    assert UNCHANGED_ERASES and all(sector != b"\xff" * 4096 for sector in UNCHANGED_ERASES)


def test_every_single_fault_of_a_program_stays_in_the_page_or_padding():
    page = PROGRAM_AT - PROGRAM_AT % 256
    runs, silent = campaign(
        scenario_program, range(page, page + 256), allowed_outside(PROGRAM_AT), PROGRAM_AT
    )
    assert runs > 500 and silent == 0


def test_every_single_fault_of_a_module_program_stays_in_the_page():
    page = MODULE_AT - MODULE_AT % 256
    runs, silent = campaign(scenario_module, range(page, page + 256), allowed_outside(MODULE_AT), MODULE_AT)
    assert runs > 150 and silent == 0


def test_a_repeated_opcode_byte_lands_only_on_the_checked_bytes():
    """The fault the doc calls out: `02 02 a2 a1 a0 d` programs `a0 d` at 02 a2 a1."""
    for address, byte_changed in ((PROGRAM_AT, True), (MODULE_AT, False)):
        runs = [
            f for f in single_faults(_log(scenario_program if address == PROGRAM_AT else scenario_module))
            if f.kind == "repeated" and f.byte == 1
        ]
        hits = 0
        for fault in runs:
            bus, flash = session([fault])
            try:
                (scenario_program if address == PROGRAM_AT else scenario_module)(flash)
            except (OSError, FlashError):
                pass
            outside = changed(IMAGE, bus.memory) - set(range(address - address % 256, address - address % 256 + 256))
            assert outside <= allowed_outside(address)
            hits += bool(outside)
        assert (hits > 0) == byte_changed


def _log(scenario):
    bus, flash = session()
    scenario(flash)
    return bus.log


def test_a_timeout_mid_erase_leaves_a_recoverable_chip():
    """A timeout after the erase command: the chip erases anyway; recover, repeat, same result."""
    clean, flash = session()
    scenario_erase(flash)
    erase_cmd = next(i for i, e in enumerate(clean.log, 1) if e[0] == "W" and e[2][:2] == b"\x10\x20")
    for number in (erase_cmd, erase_cmd + 1):  # the command, its END
        bus, flash = session([BusFault(number, "timeout_after")])
        with pytest.raises(TimeoutError):
            scenario_erase(flash)
        flash.recover()
        scenario_erase(flash)
        assert bytes(bus.memory[ERASE_AT : ERASE_AT + 4096]) == b"\xff" * 4096
        assert changed(IMAGE, bus.memory) <= set(range(ERASE_AT, ERASE_AT + 4096))


@pytest.mark.parametrize("operation", [1, 2, 3])
def test_power_loss_mid_program_stays_in_the_page(operation):
    from fwtool.fake import Faults

    bus = DdcResponder(IMAGE)
    bus.chip.faults = Faults(power_loss_at=operation)
    with pytest.raises(OSError):
        scenario_program(DdcFlash(bus, **QUIET))
    page = PROGRAM_AT - PROGRAM_AT % 256
    assert changed(IMAGE, bus.memory) <= set(range(page, page + 256))


def test_nothing_is_retried():
    """A NACK on the program frame is raised; the frame is on the bus exactly once."""
    clean, flash = session()
    scenario_program(flash)
    first = next(i for i, e in enumerate(clean.log, 1) if e[0] == "W" and e[2][:2] == b"\x10\x02")
    bus, flash = session([BusFault(first, "nack_before")])
    with pytest.raises(Nack):
        scenario_program(flash)
    assert sum(e[0] == "W" and e[2][:2] == b"\x10\x02" for e in bus.log) == 1


# -- what the guard is for, and what it cannot cover -----------------------------------------------


def test_the_hazard_is_real_a_lost_02_at_block_d8_erases_the_block_named_by_a1():
    """With the refusal bypassed, a lost 02 in `02 d8 a1 a0 d` leaves the 4-byte frame
    `d8 a1 a0 d`: a 64 KB block erase of block a1, which for a1 < 3 is boot code."""
    bus = DdcResponder(IMAGE)
    assert IMAGE[0x20000:0x30000] != b"\xff" * 0x10000
    for stream in (b"MSTAR", b"\x10\x06", b"\x12", b"\x10\xd8\x02\x34\x80", b"\x12"):
        bus.chip.write(0x49, stream)  # the 02 of `02 d8 02 34 80` is lost
    assert bytes(bus.memory[0x20000:0x30000]) == b"\xff" * 0x10000
    assert ddc_isp.program_refusal(0xD80234)  # which is why this module refuses it


class LenientChip(ChipBridge):
    """A chip that executes an erase from its first 4 bytes and ignores the rest: the assumption
    fwtool.layout makes about the real chip turned round."""

    def _execute(self, command: bytes) -> None:
        if command[:1] == b"\x20" and len(command) > 4:
            command = command[:4]
        super()._execute(command)


def test_containment_of_erases_rests_on_the_chip_ignoring_extra_bytes():
    clean, flash = session()
    scenario_erase(flash)
    cmd = next(i for i, e in enumerate(clean.log, 1) if e[0] == "W" and e[2][:2] == b"\x10\x20")
    fault = BusFault(cmd, "repeated", 1)  # `10 20 20 95 00 00`: chip frame `20 20 95 00 00`
    bus = DdcResponder(IMAGE, [fault], chip_factory=LenientChip)
    flash = DdcFlash(bus, **QUIET)
    try:
        scenario_erase(flash)
    except (OSError, FlashError):
        pass
    assert changed(IMAGE, bus.memory) - set(range(ERASE_AT, ERASE_AT + 4096))  # 0x209500: application
    # the same fault on the strict chip does nothing outside (the campaign above)
    bus = DdcResponder(IMAGE, [fault])
    try:
        scenario_erase(DdcFlash(bus, **QUIET))
    except (OSError, FlashError):
        pass
    assert not changed(IMAGE, bus.memory) - set(range(ERASE_AT, ERASE_AT + 4096))


# -- halting through the register adapter --------------------------------------------------------------


def test_halt_sequence_runs_through_the_adapter_and_reset_releases():
    bus = DdcResponder(IMAGE)
    flash = DdcFlash(bus, halt_cores=True, **QUIET)
    flash.prepare_write()
    assert bus.chip.registers[0x42A] & 1  # halted (the fake's model)
    flash.reset()  # releases the 8051 and sends no 0x24 after a halt, as Dell does
    assert bus.chip.resets == 0 and not bus.chip.registers[0x42A] & 1


def test_register_reads_without_a_bus_method_are_refused():
    class NoRegisters(DdcResponder):
        read_register = None

    flash = DdcFlash(NoRegisters(IMAGE), halt_cores=True, **QUIET)
    with pytest.raises(FlashError, match="register"):
        flash.prepare_write()


def test_short_read_and_shifted_read_are_detected_by_verify():
    clean, flash = session()
    scenario_program(flash)
    reads = [i for i, e in enumerate(clean.log, 1) if e[0] == "R" and e[3] == 16]
    for kind in ("short", "lost", "repeated"):
        bus, flash = session([BusFault(reads[-1], kind, 0)])
        with pytest.raises(FlashError):
            scenario_program(flash)


def test_the_hazard_list_and_padding_are_derived_from_layout():
    assert ddc_isp.HAZARD_OPCODES == layout.OPCODE_BLOCKS
    assert {0x98, 0xDC, 0xE1, 0xE3, 0xE4} <= set(ddc_isp.HAZARD_OPCODES)
    assert "WRSPB" not in ddc_isp.HAZARD_OPCODES[0xA7] and "RDSPBLK" in ddc_isp.HAZARD_OPCODES[0xA7]
    assert "SPBLK" in ddc_isp.HAZARD_OPCODES[0xA6]
    assert ddc_isp.PADDING == (layout.PADDING_START, layout.PADDING_END)
    for opcode in layout.OPCODE_BLOCKS:
        assert ddc_isp.program_refusal(opcode << 16)
