"""The way to the monitor for the calibration tools: the USB hub of the Dell UP2718Q as a bridge to its control bus.

The bridge itself is `fwtool/usb_bridge.py`, shared with the flash tool, so that there is one place that opens the hub,
one lock, and one check of the model. Other Dell monitors have a hub with the same USB id. `open_device` therefore
refuses when there are several, and asks the monitor which one it is, with read-only messages, before anything is sent
that could change it (`fwtool/model.py`; part of that check was never seen on a real monitor, and refuses if in doubt).
"""

import sys
import time
from pathlib import Path

try:
    from fwtool import model
except ImportError:  # started from another folder: fwtool is next to calibration
    sys.path.append(str(Path(__file__).resolve().parents[2]))
    from fwtool import model

from fwtool.usb_bridge import (  # noqa: F401  used by ddcci.py and the tests
    CMD_OPEN,
    CMD_READ_REQ,
    CMD_READ_RESP,
    CMD_WRITE,
    LOCK_PATH,
    PID,
    VID,
    _lock,
    fcntl,
    lock_bridge,
    report_read,
    report_write,
)


def open_device():
    """The bridge of the one monitor that is connected, after it said that it is a UP2718Q with firmware M2T102."""
    return model.open_confirmed()


def open_channel(dev) -> None:
    """Start the bridge at 100 kHz. Nothing gets through before this. At 400 kHz replies often repeat a byte."""
    init = bytearray(64)
    init[0] = CMD_OPEN
    dev.write(bytes([0x00]) + bytes(init))
    time.sleep(0.05)
