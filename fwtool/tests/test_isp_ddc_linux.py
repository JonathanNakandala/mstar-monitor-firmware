"""Offline tests of the Linux video-cable id read against a fake bus. No devices."""

import pytest

from fwtool.hdmi import linux_i2c as tool

EDID = bytes.fromhex("00ffffffffffff0010ac1941") + bytes(20) + b"DELL UP2718Q" + bytes(84)


class Bus:
    def __init__(self, edid=EDID, fail=()):
        self.edid, self.fail, self.log, self.closed = edid, set(fail), [], False

    def transfer(self, chip, data, read=0):
        self.log.append((chip, data, read))
        if len(self.log) - 1 in self.fail:
            raise OSError("NACK")
        return self.edid[:read] if chip == 0x50 else b"\xc2\x20\x18"[:read]

    def close(self):
        self.closed = True


def test_traffic_matches_the_mac_probe_without_reset():
    bus = Bus()
    assert tool.read_id(bus, sleep=lambda _: None) == b"\xc2\x20\x18"
    assert [(data, read) for _, data, read in bus.log] == [
        (b"MSTAR", 0),
        (b"\x12", 0),
        (b"\x10\x9f", 0),
        (b"\x11", 3),
        (b"\x12", 0),
    ]
    assert {chip for chip, _, _ in bus.log} == {0x49}


def test_no_isp_slave_stops_after_two_messages():
    bus = Bus(fail={0, 1})
    with pytest.raises(OSError):
        tool.read_id(bus, sleep=lambda _: None)
    assert len(bus.log) == 2


def test_find_bus_takes_the_one_with_the_monitor():
    buses = {"a": Bus(edid=bytes(128)), "b": Bus()}
    assert tool.find_bus(["a", "b"], buses.__getitem__) == ("b", buses["b"])
    assert buses["a"].closed and not buses["b"].closed
    assert all(chip == 0x50 for chip, _, _ in buses["a"].log)


@pytest.mark.parametrize("edids", [[bytes(128)], [EDID, EDID]])
def test_find_bus_refuses_none_or_two(edids):
    buses = {str(i): Bus(edid=e) for i, e in enumerate(edids)}
    with pytest.raises(OSError):
        tool.find_bus(list(buses), buses.__getitem__)


def test_only_graphics_ddc_buses(tmp_path):
    names = {"i2c-1": "SMBus PIIX4 adapter", "i2c-10": "nvkm-x-aux-0004", "i2c-4": "nvkm-x-bus-0000"}
    for entry, name in names.items():
        (tmp_path / entry).mkdir()
        (tmp_path / entry / "name").write_text(name + "\n")
    assert tool.ddc_buses(tmp_path) == ["/dev/i2c-4"]


def test_reset_sends_end_then_reset_only():
    bus = Bus()
    tool.leave_isp(bus, sleep=lambda _: None)
    assert bus.log == [(0x49, b"\x12", 0), (0x49, b"\x24", 0)]


class Late(Bus):
    """No answer for the first `silent` transactions, then the flash answers."""

    def __init__(self, silent):
        super().__init__(fail=range(silent))


def fake_clock(step=1.0):
    now = [0.0]

    def clock():
        now[0] += step
        return now[0]

    return clock


def test_wait_keeps_asking_then_holds_and_resets():
    bus, lines, slept = Late(silent=4), [], []
    assert tool.wait_for_id(bus, lines.append, fake_clock(), slept.append, hold=30)
    assert 30 in slept
    assert lines[0].startswith("no answer")
    assert "c2 20 18" in lines
    assert bus.log[-1] == (0x49, b"\x24", 0)


def test_wait_resets_after_a_timeout_and_after_ctrl_c():
    bus = Bus(fail=range(1000))
    lines = []
    assert not tool.wait_for_id(bus, lines.append, fake_clock(), lambda _: None, timeout=5)
    assert lines[-1].startswith("reset not acknowledged")

    bus = Bus(fail=range(2))

    def interrupt(seconds):
        if seconds == 0.1:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        tool.wait_for_id(bus, lines.append, fake_clock(), interrupt)
    assert bus.log[-1] == (0x49, b"\x24", 0)


def test_a_bus_without_access_is_skipped():
    class Monitor:
        def transfer(self, chip, data, read=0):
            return bytes(8) + b"\x10\xac" + b"UP2718Q".ljust(read - 10, b"\x00")

        def close(self):
            pass

    def open_bus(path):
        if path == "/dev/i2c-4":
            raise PermissionError(13, "Permission denied")
        return Monitor()

    path, _ = tool.find_bus(["/dev/i2c-4", "/dev/i2c-11"], open_bus=open_bus)
    assert path == "/dev/i2c-11"


# -- what stands between a reset and half written flash ----------------------------------------------


def _no_device(monkeypatch):
    monkeypatch.setattr(tool, "find_bus", lambda *a: pytest.fail("a device was looked for"))


def test_a_reset_needs_the_statement_that_no_write_is_unfinished(monkeypatch):
    _no_device(monkeypatch)
    with pytest.raises(SystemExit):
        tool.main(["--reset"])


@pytest.mark.parametrize("command", [["--reset", "--no-write-is-unfinished"], ["--execute"], ["--wait"]])
def test_nothing_that_resets_runs_while_a_session_is_unfinished(tmp_path, monkeypatch, capsys, command):
    from fwtool import private

    _no_device(monkeypatch)
    monkeypatch.setenv(private.ENV, str(tmp_path / "private"))
    session = private.of("desk").create("sessions") / "one"
    session.mkdir()
    (session / "journal.json").write_text("{ cut off")
    assert tool.main(command) == 1
    assert "may be unfinished" in capsys.readouterr().err
