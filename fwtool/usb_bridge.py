"""The USB hub of the Dell UP2718Q as a bridge to the monitor's control bus, over USB HID.

The one place that opens the hub: the flash tool, the EEPROM tool and the calibration tools all come through
`open_device`. Other Dell monitors carry a hub with the same USB id (the UP3218K does), so finding one proves nothing:
model.py asks the monitor what it is before anything changes it. Needs the `hid` package and the hidapi library, but
only when a device is opened.
"""

import os
import re
import tempfile
import time

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None

VID = 0x0424
PID = 0x274C

CMD_OPEN = 0x95
CMD_WRITE = 0x92
CMD_READ_REQ = 0x93
CMD_READ_RESP = 0x94

ISP_ADDR = 0x92  # 8-bit I2C address; channel = ISP_ADDR >> 1 = 0x49
CHANNEL = ISP_ADDR >> 1


LOCK_PATH = os.path.join(tempfile.gettempdir(), f"fwtool-hid-{VID:04x}-{PID:04x}.lock")
_lock: int | None = None  # held until the process ends


def lock_bridge(path: str = LOCK_PATH) -> None:
    """Refuse a second process: its reports would interleave with ours inside one SPI transaction,
    or change the bridge speed, and a read-only tool could reset the monitor during a write."""
    global _lock
    if fcntl is None or _lock is not None:
        return
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise RuntimeError(f"another process is using the monitor's bridge (lock {path})") from None
    _lock = fd


class NotOneMonitor(RuntimeError):
    """No hub, or more than one: nothing was opened."""


def one_path(devices: list[dict]) -> bytes:
    """The path of the only matching hub. The USB library may list one hub several times (once per use on macOS, once
    per collection on Windows); those are one."""
    paths = {}
    for d in devices:
        if (d["vendor_id"], d["product_id"]) == (VID, PID):
            path = d["path"] if isinstance(d["path"], bytes) else str(d["path"]).encode()
            paths.setdefault(re.sub(rb"(?i)&col[0-9a-f]+", b"", path), d["path"])
    if not paths:
        raise NotOneMonitor(f"no monitor found on USB (hub {VID:04x}:{PID:04x}). Is the monitor's USB cable connected?")
    if len(paths) > 1:
        raise NotOneMonitor(f"{len(paths)} USB hubs of this kind are connected. This tool cannot tell which monitor it "
                            "would talk to: unplug the USB cable of every other monitor")
    return next(iter(paths.values()))


def open_device():
    """The hub of the one monitor that is connected. Refuses when there are several."""
    import hid  # only here, so that files can be worked on without the USB library

    path = one_path(hid.enumerate())
    lock_bridge()
    return hid.Device(path=path)


def report_write(dev, channel: int, data: bytes) -> None:
    """HID_PnP::write(channel, data, len) - chunked, 60 payload bytes per 64-byte report."""
    offset = 0
    total = len(data)
    while offset < total or total == 0:
        chunk = data[offset : offset + 60]
        more = 0xFF if (offset + len(chunk)) < total else 0x00
        report = bytearray(64)
        report[0] = CMD_WRITE
        report[1] = channel
        report[2] = len(chunk)
        report[3] = more
        report[4 : 4 + len(chunk)] = chunk
        dev.write(bytes([0x00]) + bytes(report))
        offset += len(chunk)
        if total == 0:
            break


class ReadFramingError(OSError):
    """A read reply that is not exactly what was asked for (surplus bytes, a bad byte count, an
    extra report after the last one). The data cannot be trusted; drain and read again."""


def drain(dev, quiet_ms: int = 50, limit: int = 4096) -> int:
    """Discard every input report until the device has been silent for `quiet_ms`. Returns how
    many were discarded. A reply abandoned after a timeout (or one byte too long) leaves reports
    that would otherwise be taken as the start of the NEXT read."""
    dropped = 0
    while dropped < limit and dev.read(65, timeout=quiet_ms):
        dropped += 1
    return dropped


def resync(dev, quiet_ms: int = 100) -> int:
    """After a failed read: close the SPI transaction (0x12) and drain. A reply that is only very
    late can still arrive after this; a whole read is therefore made twice."""
    report_write(dev, CHANNEL, bytes([0x12]))
    return drain(dev, quiet_ms)


# The two fixed waits of a strict read. Neither is a settle time the bridge needs: both are the host
# listening for reports it did not ask for . The reply
# carries no request number, so a report is only known to be this request's by there being no other.
STRICT_QUIET_MS = 20  # before the request: a late reply to an abandoned request is discarded
STRICT_AFTER_MS = 5  # after the reply: a further report means one of the two was not ours


def report_read(dev, channel: int, length: int, timeout_ms: int = 3000, *, strict: bool = False,
                quiet_ms: int = STRICT_QUIET_MS) -> bytes:
    """HID_PnP::read(channel, len) - send 0x93 request, collect 0x94 response(s).

    The default keeps the old behaviour for DDC/CI callers: surplus bytes in the last report are
    silently cut off. `strict=True` (all ISP flash reads) first drains stale input, then refuses a
    byte count above 60, surplus bytes, or any further report after the last one, raising
    ReadFramingError; a reply that stays short raises TimeoutError. Either way only an exactly
    `length`-byte reply is ever returned.

    `quiet_ms=0` only looks at what is already queued, without waiting. It is for a caller that knows
    nothing is outstanding (fwtool's HidTransport, "short" read wait). If something is queued after
    all, the full quiet window is listened for as well. The check after the reply is never shortened."""
    if strict and drain(dev, quiet_ms) and quiet_ms < STRICT_QUIET_MS:
        drain(dev, STRICT_QUIET_MS)
    req = bytearray(64)
    req[0] = CMD_READ_REQ
    req[1] = channel
    req[2:6] = length.to_bytes(4, "little")
    dev.write(bytes([0x00]) + bytes(req))

    out = bytearray()
    deadline = time.monotonic() + (timeout_ms / 1000.0)
    while len(out) < length and time.monotonic() < deadline:
        remaining_ms = int(max(0.0, deadline - time.monotonic()) * 1000) or 1
        resp = dev.read(65, timeout=remaining_ms)
        if not resp:
            continue
        resp = bytes(resp)
        if resp[0] == CMD_READ_RESP:
            header, data_start = resp[1:4], 4
        elif len(resp) > 1 and resp[1] == CMD_READ_RESP:
            header, data_start = resp[2:5], 5
        else:
            continue
        valid_count = header[1]
        if strict and (valid_count > 60 or len(out) + valid_count > length):
            raise ReadFramingError(
                f"reply report carries {valid_count} bytes with {len(out)} of {length} already read")
        payload = resp[data_start : data_start + valid_count]
        out.extend(payload[: length - len(out)])
    if len(out) < length:
        raise TimeoutError(f"wanted {length} bytes, got {len(out)}")
    if strict and dev.read(65, timeout=STRICT_AFTER_MS):
        raise ReadFramingError(f"extra report after the {length} requested bytes")
    return bytes(out)


def enter_isp(dev) -> None:
    init = bytearray(64)
    init[0] = CMD_OPEN
    init[2] = 0x02
    dev.write(bytes([0x00]) + bytes(init))
    report_write(dev, CHANNEL, b"MSTAR")
    report_write(dev, CHANNEL, bytes([0x12]))


def exit_isp(dev) -> None:
    report_write(dev, CHANNEL, bytes([0x24]))


def _spi_query(dev, header: bytes, length: int) -> bytes:
    """header, 0x11, strict read, 0x12. On any failure the transaction is closed and the input
    drained before the exception goes on, so a retry starts from a clean bridge."""
    report_write(dev, CHANNEL, header)
    report_write(dev, CHANNEL, bytes([0x11]))
    try:
        data = report_read(dev, CHANNEL, length, strict=True)
    except (TimeoutError, ReadFramingError):
        resync(dev)
        raise
    report_write(dev, CHANNEL, bytes([0x12]))
    return data


def spi_cmd_read(dev, cmd: int, length: int) -> bytes:
    """SCALAR::spi_read_data(cmd, buf, len): no address, e.g. JEDEC ID (0x9F)."""
    return _spi_query(dev, bytes([0x10, cmd]), length)


def spi_read_at(dev, addr: int, length: int) -> bytes:
    """Address-based SPI read (cmd 0x03 + 3-byte big-endian address), per
    SCALAR::spi_verify's framing: write_seq([0x10, 0x03, hi, mid, lo]), write_single(0x11),
    read(len), write_single(0x12). Returns exactly `length` bytes or raises."""
    header = bytes([0x10, 0x03, (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF])
    return _spi_query(dev, header, length)
