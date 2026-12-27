"""Puts `calibration/` and what it uses on the import path, and keeps every test away from the real display and monitor."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for folder in ("firmware/livecal", "calibration/patches", "calibration"):
    sys.path.insert(0, str(ROOT / folder))


@pytest.fixture(autouse=True)
def no_hardware(monkeypatch):
    import mac_display
    from usb import bridge

    def refuse(*args, **options):
        raise AssertionError("a test reached for the real display or monitor")

    monkeypatch.setattr(mac_display, "run_tool", refuse)
    monkeypatch.setattr(bridge, "open_device", refuse)
