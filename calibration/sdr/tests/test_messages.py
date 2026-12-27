"""Number formats, and which messages may leave this program."""

import numpy as np
import pytest
from sdr import checks, fit, workflow
from sdr import encode as enc
from sdr.monitor import BadReply, HidTransport, Monitor, Refused, is_read_payload, is_write_payload
from sdr.sim import SimMeter, SimMonitor
from sdr.targets import srgb_eotf


def rig():
    sim = SimMonitor()
    sim.select(6)
    return sim, Monitor(sim, delay=0)


def test_full_scales():
    ones = lambda t: enc.to_codes(np.ones((3, t.entries)), t).max()  # noqa: E731
    assert (ones(enc.PRE), ones(enc.GAMMA), ones(enc.POST)) == (0x3FC0, 0x0FF0, 0x3FC0)
    with pytest.raises(ValueError):
        enc.to_codes(np.full((3, 256), 1.01), enc.GAMMA)


def test_pass_through_is_the_firmwares_own():
    codes = fit.identity().codes()
    assert codes["degamma"][0, ::4].tolist() == [64 * i for i in range(256)]
    assert codes["gamma"][0].tolist() == [16 * i for i in range(256)]
    assert codes["final"][0].tolist() == [16 * min(j, 1020) for j in range(1024)]


def top_levels(scales):
    """The level check through straight tables whose 1.0 is `scales` (de-gamma, gamma, final)."""
    sim, monitor = rig()
    monitor.writable = True
    for table, x, scale in zip((enc.PRE, enc.GAMMA, enc.POST),
                               (np.repeat(fit.X256, 4), fit.X256, np.arange(1024) / 1023), scales, strict=True):
        monitor.write_table(table, np.rint(np.tile(x, (3, 1)) * scale).astype(np.uint16))
    return checks.check_levels(SimMeter(sim), 200.0)


def test_the_fields_largest_numbers_as_full_scale_would_clip_the_top_codes():
    with pytest.raises(checks.Clipped) as refused:
        top_levels((0x3FFF, 0x0FFF, 0x3FFF))
    assert refused.value.steps == {f"{c} 253 to 255" for c in checks.CHANNELS}
    top_levels((enc.PRE.scale, enc.GAMMA.scale, enc.POST.scale))


def test_degamma_expansion_keeps_every_fourth_entry_exact():
    values = np.tile(srgb_eotf(np.arange(256) / 255), (3, 1))
    assert np.array_equal(enc.expand_degamma(values)[:, ::4], values)


def test_table_messages_cover_the_table_in_order():
    spans = list(enc.chunks(enc.POST))
    assert spans[0] == (0, 0, 32) and spans[-1] == (2, 2048 - 32, 32)
    assert sum(s[2] for s in spans) == 3 * 2048
    assert enc.table_write(enc.POST, 2, 0x7E0, bytes(32))[:6] == bytes([0xF0, 0x30, 2, 32, 0x07, 0xE0])
    for bad in ((3, 0, 32), (0, 1, 2), (0, 0x7E0, 34), (0, 0x800, 2)):
        with pytest.raises(ValueError):
            enc.table_read(enc.POST, *bad)


def test_matrix_round_trip_with_negative_coefficients():
    matrix = np.array([[1.0, -0.25, 0], [-0.001, 0.5, 3.9], [-3.99, 0, 0.999]])
    payload = enc.matrix_write(matrix)
    assert len(payload) == 20 and payload[2:6] == bytes([0x04, 0x00, 0x3F, 0x00])
    assert enc.decode_matrix(payload[2:]) == enc.matrix_codes(matrix)
    with pytest.raises(ValueError):
        enc.matrix_write(np.eye(3) * 4)


@pytest.mark.parametrize("payload", [
    "f1 02",  # looks like a read, saves
    "f1 73", "f0 73 01", "f0 79", "f0 79 01", "f0 70 00", "f0 72 00 02 00 00 01 02",  # uniformity: 73 stores for f1 too
    "f1 14 00", "f0 14 00", "f1 35", "f1 36", "f1 37", "f0 35", "f0 36", "f0 37",  # clear, or load tables, for both
    "f1 04", "f1 08", "f1 44", "f0 40 01 01 01 1a 00 00",
    "01 c0", "03 f0 05", "03 10 00 32", "03 d0 00", "03 04 00 01", "c0 00", "c0 11 03", "c8 02 e1 00 01",
    "f0 12 00 65",  # contrast above 100: the monitor does not check it
])
def test_messages_that_are_not_on_the_list_are_never_sent(payload):
    data = bytes.fromhex(payload)
    assert not is_read_payload(data) and not is_write_payload(data)
    sim, monitor = rig()
    monitor.writable = monitor.saving_allowed = monitor.select_by_message = True
    with pytest.raises(Refused):
        monitor._write(data)
    with pytest.raises(Refused):
        monitor._exchange(data, 2)
    assert sim.sent == []


def test_a_save_is_not_a_read():
    assert is_write_payload(enc.SAVE_FRAME) and not is_read_payload(enc.SAVE_FRAME)


def test_writes_and_the_save_need_arming():
    sim, monitor = rig()
    with pytest.raises(Refused, match="not armed"):
        monitor.write_matrix(np.eye(3))
    with pytest.raises(Refused, match="not armed"):
        monitor.save()
    monitor.writable = True
    with pytest.raises(Refused, match="saving"):
        monitor.save()
    assert sim.sent == [] and not monitor.save_sent


def test_selecting_a_slot_is_refused_when_off_or_with_smart_hdr():
    sim, monitor = rig()
    with pytest.raises(Refused, match="off"):
        monitor.select_slot(1)
    monitor.select_by_message, sim.hdr = True, 1
    with pytest.raises(Refused, match="Smart HDR"):
        monitor.select_slot(1)
    assert not any(p[0] == 0x03 for p in sim.sent)
    sim.hdr = 0
    monitor.select_slot(1)
    assert [p for p in sim.sent if p[0] == 0x03] == [b"\x03\xf0\x00\x05"]


@pytest.mark.parametrize("state", ["preset", "hdr"])
def test_wrong_monitor_state_is_refused(state):
    sim, monitor = rig()
    sim.select(0 if state == "preset" else 6)
    sim.hdr = int(state == "hdr")
    with pytest.raises(Refused):
        monitor.require_slot(2)


def test_a_damaged_table_message_is_sent_again():
    sim, monitor = rig()
    monitor.writable = True
    codes = fit.identity().codes()["final"]
    sim.corrupt_next_write = True
    monitor.write_table(enc.POST, codes)
    assert np.array_equal(monitor.read_table(enc.POST), codes)
    assert np.array_equal(monitor.read_table(enc.POST, step=28), codes)


def test_a_reply_counts_only_when_it_came_twice():
    sim, monitor = rig()
    real, count = sim.receive, iter(range(100))

    def changing(length):  # a right checksum, another value every time
        reply = real(length)
        return sim._reply(bytes([0, next(count)])) if reply[1] == 0x82 else reply

    sim.receive = changing
    with pytest.raises(BadReply, match="no two replies agreed"):
        monitor.read_level(enc.SUB_CONTRAST)


def test_read_back_mismatch_is_refused():
    sim, monitor = rig()
    monitor.writable = True
    written = workflow.send_settings(monitor, fit.identity())
    sim.staging[enc.POST.record_offset + 100] ^= 1
    with pytest.raises(Refused, match="final"):
        workflow.read_back(monitor, written)


def test_the_real_monitor_is_opened_only_through_the_model_check(monkeypatch):
    from fwtool import model
    from usb import bridge

    monkeypatch.undo()  # the refusal of calibration/conftest.py; no USB below: the check itself is replaced
    monkeypatch.setattr(model.usb, "open_device", lambda: pytest.fail("opened the hub without the check"))

    def other():
        raise model.OtherMonitor("another monitor")

    monkeypatch.setattr(model, "open_confirmed", other)
    assert bridge.model is model
    with pytest.raises(model.OtherMonitor):
        HidTransport()
