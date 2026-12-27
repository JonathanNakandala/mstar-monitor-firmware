"""The exact bytes of the programming protocol, as other programs that speak it send them.

Every expected byte string below was seen in Dell's update program for the Mac or in an open source tool for these
chips. Nothing here touches hardware.
"""

import pytest
from fwtool import layout
from fwtool.fake import FakeBridge
from fwtool.isp import HidTransport, IspFlash

IMAGE = bytes(layout.FLASH_SIZE)


def traced(bridge):
    sent = []
    write = bridge.write
    bridge.write = lambda channel, data: (sent.append((channel, bytes(data))), write(channel, data))
    return sent


def script(address: bytes) -> bytes:
    """IIC::read_mstar_reg(_r2): E0 E8 n B2 10 addr E1 E8 01 B3 E9 01 E2, sent to channel 1."""
    return bytes([0xE0, 0xE8, len(address) + 2, 0xB2, 0x10]) + address + bytes(
        [0xE1, 0xE8, 0x01, 0xB3, 0xE9, 0x01, 0xE2])


def test_halt_sequence_is_dells_byte_for_byte():
    bridge = FakeBridge(IMAGE)
    sent = traced(bridge)
    IspFlash(bridge, sleep=lambda _s: None).prepare_write()
    singles = lambda *b: [(0x59, bytes([x])) for x in b]  # noqa: E731
    r2 = bytes.fromhex("00100fd7")
    expected = (
        # ISP::disable_wp, second core: exit_debug, enter_debug, iic_bus4_config, r/m/w 0x100FD7
        singles(0x34, 0x45) + [(0x59, b"SERDB")] + singles(0x80, 0x82, 0x85, 0x53, 0x7F, 0x35, 0x71)
        + [(0x01, script(r2)), (0x59, b"\x10" + r2 + b"\x80"), (0x01, script(r2))]
        + singles(0x34, 0x45)
        # 8051: enter_debug, single step, iic_bus0_config, 0x426 |= 1, 0x428 &= 0xFE, read 0x42A
        + [(0x59, b"SERDB"), (0x59, b"\x10\xc0\xc1\x53")]
        + singles(0x80, 0x82, 0x84, 0x51, 0x7F, 0x37, 0x61, 0x35, 0x71)
        + [(0x01, script(b"\x04\x26")), (0x59, b"\x10\x04\x26\x01"),
           (0x01, script(b"\x04\x28")), (0x59, b"\x10\x04\x28\x00"), (0x01, script(b"\x04\x2a"))]
        # enter_isp twice: "MSTAR", then END
        + [(0x49, b"MSTAR"), (0x49, b"\x12")] * 2
        # ours, not Dell's: both halts read back in ISP, no register write
        + singles(0x34, 0x45) + [(0x59, b"SERDB")] + singles(0x80, 0x82, 0x85, 0x53, 0x7F, 0x35, 0x71)
        + [(0x01, script(r2))] + singles(0x34, 0x45) + [(0x59, b"SERDB"), (0x59, b"\x10\xc0\xc1\x53")]
        + singles(0x80, 0x82, 0x84, 0x51, 0x7F, 0x37, 0x61, 0x35, 0x71) + [(0x01, script(b"\x04\x2a"))]
    )
    assert sent == expected


def test_release_is_dells_enable_wp_and_reset_and_no_0x24_follows():
    bridge = FakeBridge(IMAGE)
    flash = IspFlash(bridge, sleep=lambda _s: None)
    flash.prepare_write()
    sent = traced(bridge)
    assert flash.release() is True
    # enable_wp_and_reset: 0x426 &= FE, 0x428 &= FE, read 0x42A; then exit single step; exit_debug.
    assert sent[0] == (0x01, script(b"\x04\x26")) and sent[1] == (0x59, b"\x10\x04\x26\x00")
    assert sent[3] == (0x59, b"\x10\x04\x28\x00")
    assert sent[-3:] == [(0x59, b"\x10\xc0\xc1\xff"), (0x59, b"\x34"), (0x59, b"\x45")]
    assert not any(c == 0x49 for c, _ in sent) and bridge.resets == 0
    # In the Mac updater nothing calls SCALAR::exit_isp (0x100007db0) and enable_wp_and_reset
    # contains no 0x24 (isp_cross_check.md 6.1). Releasing twice does nothing the second time.
    assert flash.release() is False and len(traced(bridge)) == 0


def test_reset_after_a_halt_releases_and_sends_no_0x24_but_an_unhalted_session_still_does():
    bridge = FakeBridge(IMAGE)
    flash = IspFlash(bridge, sleep=lambda _s: None)
    flash.prepare_write()
    assert flash.reset() is False and bridge.resets == 0
    read_only = FakeBridge(IMAGE)
    quiet = IspFlash(read_only, sleep=lambda _s: None, halt_cores=False)
    quiet.enter()
    assert quiet.reset() is True and read_only.resets == 1  # 0x24 seen to reboot the monitor [L]


def isp_trace(action):
    bridge = FakeBridge(IMAGE)
    flash = IspFlash(bridge, sleep=lambda _s: None)
    bridge.in_isp = True
    sent = traced(bridge)
    action(flash)
    return [d for c, d in sent if c == 0x49]


RDSR = [b"\x10\x05", b"\x11", b"\x12"]
# Ours, not Dell's: the poll with write enable set carries filler (isp.RDSR_WHILE_ENABLED).
RDSR_ENABLED = [b"\x10\x05\x9f" + b"\xff" * 7, b"\x11", b"\x12"]


def test_erase_sequence_is_dells_with_a_4kb_opcode_and_a_wip_wait_after():
    got = isp_trace(lambda f: f.erase_sector(0x1A2000))
    assert got == (RDSR + [b"\x10\x06", b"\x12"] + RDSR_ENABLED + [b"\x10\x20\x1a\x20\x00", b"\x12"]
                   + RDSR + [b"\x10\x04", b"\x12"])
    # Dell's spi_block_erase: WREN, END, wait WEL, 10 D8 hi 00 00, END, wait WIP, WRDI, END.


def test_full_page_frame_is_dells_spi_program_frame():
    page = bytes(range(1, 256)) + b"\x01"
    got = isp_trace(lambda f: f.program_page(0x1A2000, page))
    assert b"\x10\x02\x1a\x20\x00" + page in got  # one message: 5 + 256 = 261 bytes, one END after
    assert len(got[got.index(b"\x10\x02\x1a\x20\x00" + page) + 1]) == 1


def test_free_flash_is_programmed_one_byte_per_command_which_nobody_else_does():
    got = isp_trace(lambda f: f.program_page(layout.SAFE_FROM, b"\x12\xff\x34"))
    frames = [m for m in got if m[:2] == b"\x10\x02"]
    assert frames == [b"\x10\x02\x94\x00\x00\x12", b"\x10\x02\x94\x00\x02\x34"]


def test_a_261_byte_write_is_five_hid_reports_with_more_flags():
    from fwtool import usb_bridge

    class Device:
        def __init__(self):
            self.reports = []

        def write(self, data):
            self.reports.append(bytes(data))

    device = Device()
    usb_bridge.report_write(device, 0x49, b"\x10\x02\x1a\x20\x00" + bytes(256))
    assert [(r[3], r[4]) for r in device.reports] == [(60, 0xFF)] * 4 + [(21, 0x00)]


class Device:
    """What HidTransport writes to: records the raw 65-byte HID writes."""

    def __init__(self):
        self.reports = []

    def write(self, data):
        self.reports.append(bytes(data))


def speed_report(speed: int) -> bytes:
    """`95 00 <speed>` in a 64-byte report, behind the report-id byte 0 (hidapi)."""
    return bytes([0, 0x95, 0, speed]) + bytes(61)


def test_hid_transport_sends_dells_speed_reports():
    device = Device()
    transport = HidTransport(device)
    transport.open()
    transport.set_speed(100)
    transport.set_speed(400)
    assert device.reports == [speed_report(2), speed_report(0), speed_report(2)]
    assert all(len(r) == 65 for r in device.reports)
    with pytest.raises(ValueError):
        transport.set_speed(200)  # SDK knows 200 kHz (speed byte 1); we do not use it
    assert len(device.reports) == 3


def test_open_at_100khz_sends_speed_zero():
    device = Device()
    HidTransport(device, khz=100).open()
    assert device.reports == [speed_report(0)]


class SpeedBridge(FakeBridge):
    """A fake bridge whose speed changes land in the same ordered trace as its writes."""

    def __init__(self, image):
        super().__init__(image)
        self.trace = []
        write = self.write
        self.write = lambda channel, data: (self.trace.append((channel, bytes(data))),
                                            write(channel, data))

    def set_speed(self, khz):
        super().set_speed(khz)
        self.trace.append(("speed", khz))


def test_dells_speeds_are_the_default_100_for_halt_and_release_400_between():
    bridge = SpeedBridge(IMAGE)
    flash = IspFlash(bridge, sleep=lambda _s: None)
    flash.prepare_write()
    trace = bridge.trace
    assert trace[0] == ("speed", 100)  # before the first debug-port byte
    assert trace[1] == (0x59, b"\x34")
    last_isp_entry = max(i for i, (c, d) in enumerate(trace) if c == 0x49 and d == b"MSTAR")
    assert trace[last_isp_entry + 1] == (0x49, b"\x12")
    # after the last ISP entry only the halt read-back (debug port and bridge), still at 100 kHz
    assert trace[-1] == ("speed", 400)
    assert {c for c, _ in trace[last_isp_entry + 2:-1]} == {0x01, 0x59}
    # no debug-port byte is sent at 400 kHz, and none of the erase/program traffic at 100 kHz
    assert [c for c, _ in trace if c == "speed"] == ["speed", "speed"]
    trace.clear()
    flash.release()
    assert trace[0] == ("speed", 100) and trace[1][0] == 0x01
    assert all(c in (0x01, 0x59) for c, _ in trace[1:])
    assert bridge.speeds == [100, 400, 100]


def test_speed_switching_can_be_turned_off_and_is_skipped_when_nothing_is_halted():
    bridge = SpeedBridge(IMAGE)
    flash = IspFlash(bridge, sleep=lambda _s: None, halt_khz=None)
    flash.prepare_write()
    flash.release()
    assert bridge.speeds == []
    other = SpeedBridge(IMAGE)
    IspFlash(other, sleep=lambda _s: None, halt_cores=False).prepare_write()
    assert other.speeds == []


def test_speed_report_goes_to_the_device_through_the_flash_object():
    """HidTransport.set_speed is what IspFlash calls: the whole chain, with a recording device."""
    device = Device()
    transport = HidTransport(device)
    transport.write = lambda channel, data: None  # the halt traffic itself is not under test here
    transport.read = lambda channel, length: b"\x81" * length  # reads as both processors held
    flash = IspFlash(transport, sleep=lambda _s: None)
    flash.prepare_write()
    assert device.reports == [speed_report(0), speed_report(2)]
    flash.release()
    assert device.reports[2:] == [speed_report(0)]
