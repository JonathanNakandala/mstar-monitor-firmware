"""Which monitor is it: one hub only, and two right answers before anything that changes it."""

import sys

import pytest
from fwtool import model, usb_bridge
from fwtool.fake import FakeBridge, SimMonitor

QUIET = {"sleep": lambda _s: None}


def hub(path, vid=usb_bridge.VID, pid=usb_bridge.PID):
    return {"vendor_id": vid, "product_id": pid, "path": path}


def monitor(**kw):
    return SimMonitor(FakeBridge(bytes(0x1000)), **kw)


def test_no_hub_or_two_hubs_open_nothing():
    with pytest.raises(usb_bridge.NotOneMonitor, match="no monitor"):
        usb_bridge.one_path([hub(b"a", pid=1)])
    with pytest.raises(usb_bridge.NotOneMonitor, match="2 USB hubs"):
        usb_bridge.one_path([hub(b"a"), hub(b"b")])


def test_one_hub_listed_twice_is_one():
    assert usb_bridge.one_path([hub(b"a"), hub(b"a"), hub(b"z", vid=1)]) == b"a"
    listed = [hub(rb"\\?\HID#VID_0424&PID_274C&Col01#7"), hub(rb"\\?\HID#VID_0424&PID_274C&Col02#7")]
    assert usb_bridge.one_path(listed) == listed[0]["path"]


def test_open_device_refuses_two_before_opening(monkeypatch):
    monkeypatch.setattr(sys.modules["hid"], "enumerate", lambda: [hub(b"a"), hub(b"b")])
    with pytest.raises(usb_bridge.NotOneMonitor):  # hid.Device would fail the test
        usb_bridge.open_device()


def test_a_up2718q_is_confirmed_with_read_only_questions():
    dev = monitor()
    assert model.confirm(dev, **QUIET) == "Dell UP2718Q, firmware M2T102"
    assert {frame[2] for frame in dev.sent} == {0x01, 0xF3}  # Get VCP and the capability request, nothing else


@pytest.mark.parametrize("kw, why", [
    ({"number": 0x2901}, "firmware number"),
    ({"capabilities": b"(model(UP3218K))"}, "does not name itself"),  # the same USB id
    ({"capabilities": b""}, "does not name itself"),
    ({"answer": lambda data: None}, "no usable answer"),
    ({"answer": lambda data: data[:5] + b"\x55" + data[6:]}, "no usable answer"),  # damaged on the way
])
def test_anything_else_is_refused(kw, why):
    with pytest.raises(model.OtherMonitor, match=why):
        model.confirm(monitor(**kw), **QUIET)


def test_a_monitor_in_programming_mode_is_not_confirmed():
    dev = monitor()
    dev.bridge.in_isp = True
    with pytest.raises(model.OtherMonitor):
        model.confirm(dev, **QUIET)


def test_open_confirmed_closes_a_monitor_it_refuses(monkeypatch):
    dev = monitor(number=1)
    monkeypatch.setattr(usb_bridge, "open_device", lambda: dev)
    monkeypatch.setattr(model.time, "sleep", lambda _s: None)
    with pytest.raises(model.OtherMonitor):
        model.open_confirmed()
    assert dev.closed


def test_a_real_write_is_refused_before_programming_mode(monkeypatch, tmp_path):
    """The flash command itself: another monitor gets two questions and nothing more."""
    from types import SimpleNamespace

    from fwtool import cli

    dev = monitor(number=0x1234)
    monkeypatch.setattr(usb_bridge, "open_device", lambda: dev)
    monkeypatch.setattr(model.time, "sleep", lambda _s: None)
    args = SimpleNamespace(simulate=None, command="flash", i2c_khz=400, usb_read_wait=None, no_halt=False, halt_khz=100)
    with pytest.raises(model.OtherMonitor):
        cli._device(args)
    assert b"MSTAR" not in dev.sent and not dev.bridge.in_isp
