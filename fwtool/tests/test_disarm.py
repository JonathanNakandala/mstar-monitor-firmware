"""The quick disarm, against the fake chip."""

import pytest

from fwtool import cli, disarm, layout, module
from fwtool.fake import FakeBridge, Faults
from fwtool.isp import ISP_CHANNEL, WRITE, IspFlash

TARGET = layout.MODULE_AREA
PACKED = module.pack(bytes(range(1, 201)), 0x1234)
FRAME = bytes([WRITE, 0x02, 0x37, 0x40, 0x03, 0xD0])


@pytest.fixture(scope="module")
def image() -> bytes:
    """Non-zero everywhere below the free area, except where the real dump has zeros that a
    repeated byte lands on."""
    out = bytearray(b"\x5a" * layout.FREE_AREA) + bytearray(layout.FLASH_SIZE - layout.FREE_AREA)
    start, end = layout.MODULE_LANDING
    out[start:end] = bytes(end - start)
    return module.install(bytes(out), PACKED)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def run(bridge, *, write=True, absent=0, **options):
    """`absent` opens fail first, as before the hub has enumerated."""
    state = {"absent": absent, "closed": 0}

    def close():
        state["closed"] += 1

    def open_flash():
        if state["absent"]:
            state["absent"] -= 1
            raise OSError("no device")
        if bridge.dead:
            bridge.reconnect()
        return IspFlash(bridge, sleep=lambda _s: None, halt_cores=False), close

    clock = Clock()
    return disarm.run(open_flash, write=write, clock=clock, sleep=clock.sleep, **options)


def changed(before: bytes, bridge: FakeBridge) -> list[int]:
    after = bytes(bridge.memory)
    return [at for s in range(0, len(before), 4096) if before[s : s + 4096] != after[s : s + 4096]
            for at in range(s, s + 4096) if before[at] != after[at]]


def test_it_changes_one_byte_erases_nothing_and_disarms(image):
    bridge = FakeBridge(image)
    assert run(bridge) == disarm.Outcome.DISARMED
    assert changed(image, bridge) == [disarm.AT]
    assert bridge.memory[TARGET : TARGET + 4] == b"AEM@"
    assert not bridge.erased and bridge.programmed == [disarm.AT] and bridge.resets == 1
    with pytest.raises(module.ModuleError, match="no module header"):
        module.unpack(bytes(bridge.memory[TARGET : TARGET + 4096]), 0x1234)


def test_it_reads_only_the_header_and_the_check_bytes_and_stays_off_the_debug_channel(image):
    bridge = FakeBridge(image)
    sent = []
    write = bridge.write
    bridge.write = lambda c, d: (sent.append((c, bytes(d))), write(c, d))
    run(bridge)
    assert {c for c, _ in sent} == {ISP_CHANNEL}
    reads = {d[2:5] for _, d in sent if d[:2] == bytes([WRITE, 0x03])}
    assert reads == {TARGET.to_bytes(3, "big"), disarm.TWIN.to_bytes(3, "big")}
    assert [d for _, d in sent if d[:2] == FRAME[:2]] == [FRAME]


@pytest.mark.parametrize("armed", [True, False])
def test_probe_programs_nothing(image, armed):
    start = image if armed else module.install(image, None)
    bridge = FakeBridge(start)
    assert run(bridge, write=False) == disarm.Outcome.PROBED
    assert not bridge.operations and bytes(bridge.memory) == start and not bridge.resets


def test_nothing_is_written_without_a_module(image):
    bridge = FakeBridge(module.install(image, None))
    assert run(bridge) == disarm.Outcome.NOT_ARMED
    assert not bridge.operations


@pytest.mark.parametrize("address", [0, disarm.TWIN, 0x30000, layout.FREE_AREA, TARGET - 1, TARGET + module.HEADER])
def test_addresses_outside_the_free_area_are_refused(address):
    with pytest.raises(disarm.DisarmError, match="outside the module header"):
        disarm.program_byte(None, address)


# -- one lost or repeated byte in the program frame ---------------------------------------------


def mangled(image, change):
    bridge = FakeBridge(image)
    write = bridge.write
    left = [1]

    def bad_write(channel, data):
        if data == FRAME and left[0]:
            left[0] -= 1
            data = change(data)
        write(channel, data)

    bridge.write = bad_write
    return bridge


@pytest.mark.parametrize("index", range(len(FRAME)))
@pytest.mark.parametrize("kind", ["lost", "repeated"])
def test_one_lost_or_repeated_byte_damages_nothing(image, index, kind):
    keep = 0 if kind == "lost" else 2
    bridge = mangled(image, lambda d: d[:index] + d[index : index + 1] * keep + d[index + 1 :])
    assert run(bridge) == disarm.Outcome.DISARMED  # the second try gets through
    # nothing but the module sector, not even the twin or the other free-area landing spot
    assert all(TARGET <= at < TARGET + layout.SECTOR for at in changed(image, bridge))
    assert bridge.memory[TARGET : TARGET + 4] != module.MAGIC


def test_the_module_block_is_not_a_chip_command():
    """A lost opcode byte makes the next one the opcode: 0x52 and 0x60 would erase."""
    listed = {0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x0B, 0x15, 0x16, 0x17, 0x18, 0x20, 0x27,
              0x28, 0x29, 0x2B, 0x2C, 0x2D, 0x2F, 0x30, 0x35, 0x38, 0x3B, 0x52, 0x5A, 0x60, 0x66,
              0x68, 0x6B, 0x7E, 0x90, 0x98, 0x99, 0x9F, 0xA6, 0xA7, 0xAB, 0xAF, 0xB0, 0xB1, 0xB9,
              0xBB, 0xC0, 0xC1, 0xC7, 0xD8, 0xE0, 0xE1, 0xE2, 0xE3, 0xE4, 0xEB, 0xF5}
    assert layout.MODULE_AREA >> 16 not in listed  # MX25L12835F command table


def test_no_write_if_a_repeated_byte_would_change_the_twin(image):
    other = bytearray(image)
    other[disarm.TWIN] = 0x12
    bridge = FakeBridge(bytes(other))
    with pytest.raises(disarm.DisarmError, match="would change"):
        run(bridge)
    assert not bridge.operations and not bridge.resets


# -- faults -------------------------------------------------------------------------------------


def test_waits_for_the_device_to_appear(image):
    assert run(FakeBridge(image), absent=50) == disarm.Outcome.DISARMED


def test_gives_up_when_the_device_never_appears(image):
    bridge = FakeBridge(image)
    with pytest.raises(disarm.DisarmError, match="no device"):
        run(bridge, absent=10**9, wait=5)
    assert not bridge.writes


@pytest.mark.parametrize("drop", range(1, 49))  # a run makes 48 transport writes
def test_a_usb_drop_anywhere_is_retried(image, drop):
    bridge = FakeBridge(image, Faults(usb_drop_at=drop))
    # NOT_ARMED cannot come out of a run that wrote
    assert run(bridge) == disarm.Outcome.DISARMED
    assert changed(image, bridge) == [disarm.AT] and not bridge.erased


def test_power_loss_during_the_write_is_retried(image):
    bridge = FakeBridge(image, Faults(power_loss_at=1))
    assert run(bridge) == disarm.Outcome.DISARMED
    assert changed(image, bridge) == [disarm.AT]


def test_a_chip_that_does_not_answer_yet_is_retried(image):
    bridge = FakeBridge(image)
    answers = [bytes(3)] * 5
    identify = IspFlash.identify

    class Slow(IspFlash):
        def identify(self):
            return answers.pop() if answers else identify(self)

    clock = Clock()
    assert disarm.run(lambda: (Slow(bridge), lambda: None), write=True, clock=clock,
                      sleep=clock.sleep) == disarm.Outcome.DISARMED


def test_unstable_header_reads_never_lead_to_a_write(image):
    bridge = FakeBridge(image, Faults(flaky_read={TARGET}))
    with pytest.raises(disarm.DisarmError, match="differ"):
        run(bridge, wait=2)
    assert not bridge.operations and not bridge.resets


def test_one_bad_header_read_is_not_taken_as_disarmed(image):
    bridge = FakeBridge(image, Faults(corrupt_read={TARGET: 1}))
    assert run(bridge) == disarm.Outcome.DISARMED
    assert bridge.memory[TARGET : TARGET + 4] == b"AEM@"


@pytest.mark.parametrize("fault", ["ignored", "protected"])
def test_a_write_that_does_not_take_is_reported_without_reset(image, fault):
    bridge = FakeBridge(image)
    if fault == "ignored":
        bridge._program = lambda *args: None
    else:
        bridge.status_register = 0x3C
    with pytest.raises(disarm.DisarmError):
        run(bridge, wait=2)
    assert bytes(bridge.memory) == image and not bridge.resets
    assert bridge.operations <= disarm.WRITE_ATTEMPTS


# -- command line -------------------------------------------------------------------------------


def test_command_line(image, tmp_path):
    chip = tmp_path / "chip"
    chip.write_bytes(image)
    assert cli.main(["quick-disarm"]) == 0  # conftest makes any HID access fail the test
    assert cli.main(["quick-disarm", "--simulate", str(chip)]) == 0
    assert cli.main(["quick-disarm", "--probe", "--simulate", str(chip)]) == 0
    assert chip.read_bytes() == image
    assert cli.main(["quick-disarm", "--write", "--simulate", str(chip)]) == 0
    assert chip.read_bytes()[TARGET : TARGET + 4] == b"AEM@"
    with pytest.raises(SystemExit):
        cli.main(["quick-disarm", "--write", "--probe"])


class Order(FakeBridge):
    """Notes whether the 8051 was held each time a byte was programmed."""

    def _execute(self, command):
        if command[:1] == b"\x02":
            self.held = [*getattr(self, "held", []), self.registers.get(0x42A, 0) & 0x01]
        super()._execute(command)


def halting(bridge, **options):
    def open_flash():
        return IspFlash(bridge, sleep=lambda _s: None), lambda: None

    clock = Clock()
    return disarm.run(open_flash, clock=clock, sleep=clock.sleep, **options)


def test_a_write_halts_the_processors_first_and_never_sends_the_reset(image):
    bridge = Order(image)
    assert halting(bridge, write=True) == disarm.Outcome.DISARMED
    assert bridge.held == [1] and bridge.programmed == [disarm.AT]
    assert bridge.registers[0x42A] == 0 and not bridge.resets  # released, not reset


def test_a_probe_halts_nothing(image):
    bridge = Order(image)
    assert halting(bridge, write=False) == disarm.Outcome.PROBED
    assert not bridge.registers and not bridge.resets


def test_nothing_is_programmed_when_the_halt_fails(image):
    class Deaf(FakeBridge):
        def _debug(self, data):
            pass

    bridge = Deaf(image)
    with pytest.raises(disarm.DisarmError, match="halt|pause"):
        halting(bridge, write=True, wait=1.0)
    assert not bridge.operations and bytes(bridge.memory) == image and not bridge.resets
