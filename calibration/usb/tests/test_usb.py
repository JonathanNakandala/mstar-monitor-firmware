"""The messages' framing and the bridge's reports, against a fake USB device."""

import pytest
from usb import bridge, ddcci, messages


def reply(data: bytes) -> bytes:
    body = bytes([ddcci.WRITE_SEED, 0x80 | len(data)]) + data
    return body + bytes([ddcci.checksum(ddcci.READ_SEED, body)])


class Device:
    """Answers each read request with the next of `answers`."""

    def __init__(self, *answers):
        self.answers, self.reports, self.waiting = list(answers), [], []

    def write(self, report):
        assert len(report) == 65 and report[0] == 0
        self.reports.append(bytes(report[1:]))
        if report[1] == bridge.CMD_READ_REQ:
            data = self.answers.pop(0)
            self.waiting.append(bytes([bridge.CMD_READ_RESP, report[2], len(data), 0]) + data.ljust(60, b"\0"))

    def read(self, size, timeout):
        return self.waiting.pop(0) if self.waiting else b""


def test_a_request_is_the_standards_frame():
    assert ddcci.request(bytes([0x01, 0x10])) == bytes.fromhex("51820110ac")  # "get brightness"


def test_a_reply_is_taken_apart():
    good = reply(b"\x02\x00\x10")
    assert ddcci.parse_reply(good + b"\0\0") == b"\x02\x00\x10"
    assert ddcci.parse_reply(b"\x6e\x80\xbe") == b"", "the null message"
    for bad in (good[:-1] + bytes([good[-1] ^ 1]), b"\0" + good[1:], good[:-2], b""):
        assert ddcci.parse_reply(bad) is None


def test_a_message_travels_to_the_monitor_and_back(monkeypatch):
    monkeypatch.setattr(ddcci.time, "sleep", lambda s: None)
    answer = bytes([messages.OPCODE]) + bytes(15)
    device = Device(reply(answer))
    transport = messages.HidTransport.__new__(messages.HidTransport)
    transport.dev = device
    assert messages.ask(transport, messages.payload(3, b"\1\2")) == answer
    sent, asked = device.reports
    frame = ddcci.request(bytes([0xB5, 3, 1, 2]))
    assert sent[:4] == bytes([bridge.CMD_WRITE, 0x37, len(frame), 0]) and sent[4 : 4 + len(frame)] == frame
    assert asked[:6] == bytes([bridge.CMD_READ_REQ, 0x37, messages.REPLY_BYTES, 0, 0, 0])


class Wire:
    def __init__(self, *answers):
        self.answers, self.sent = list(answers), []

    def exchange(self, message):
        self.sent.append(message)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_a_lost_reply_is_asked_for_again_three_times_at_most():
    good = bytes([messages.OPCODE]) + bytes(15)
    wire = Wire(TimeoutError(), b"\0" * 19, reply(good))
    assert messages.ask(wire, b"x") == good and wire.sent == [b"x"] * 3
    with pytest.raises(messages.Stop, match="no valid reply"):
        messages.ask(Wire(*[TimeoutError()] * 3), b"x")


def test_a_monitor_that_is_locked_is_named_and_not_asked_twice():
    wire = Wire(b"\x6e\x80\xbe")
    with pytest.raises(messages.Stop, match="not armed"):
        messages.ask(wire, b"x")
    assert len(wire.sent) == 1


def test_long_data_is_split_and_a_short_answer_is_an_error():
    device = Device(b"abc")
    bridge.report_write(device, 0x37, bytes(range(70)))
    assert [(r[2], r[3]) for r in device.reports] == [(60, 0xFF), (10, 0)]
    with pytest.raises(TimeoutError):
        bridge.report_read(device, 0x37, 5, timeout_ms=5)


@pytest.mark.skipif(bridge.fcntl is None, reason="no file locks here")
def test_a_second_process_is_refused(monkeypatch, tmp_path):
    path = tmp_path / "lock"
    monkeypatch.setattr(bridge, "_lock", None)
    with path.open("w") as other:
        bridge.fcntl.flock(other, bridge.fcntl.LOCK_EX)
        with pytest.raises(RuntimeError, match="another process"):
            bridge.lock_bridge(str(path))


def test_the_tools_ask_which_monitor_it_is_before_anything_else(monkeypatch):
    import importlib

    from fwtool import model, usb_bridge

    # conftest.py replaces open_device; this is the real one, over a hub that is a fake.
    real = importlib.util.spec_from_file_location("usb.real_bridge", bridge.__file__)
    fresh = importlib.util.module_from_spec(real)
    real.loader.exec_module(fresh)
    closed = []

    class Other(Device):
        def close(self):
            closed.append(True)

    monkeypatch.setattr(usb_bridge, "open_device", lambda: Other(*[reply(b"\x02\x00\xc9\x00\xff\xff\x11\x01")] * 9))
    with pytest.raises(model.OtherMonitor, match="0x1101"):
        fresh.open_device()
    assert closed == [True]
