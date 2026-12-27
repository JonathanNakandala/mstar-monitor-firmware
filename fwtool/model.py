"""Which monitor is this? Asked with read-only DDC/CI messages, over the USB hub, before anything changes it.

The hub's USB id does not say: the Dell UP3218K has the same one. Two answers are asked for, and both must be right:

  firmware number  Get VCP C9. The UP2718Q with firmware M2T102 answers 0x2902. Seen on the real monitor.
  model name       the capability string (message F3) must hold `model(UP2718Q)`. Read in the firmware and in the
                   emulator. NEVER SEEN on the real monitor over this route, so if the real answer differs, every
                   command that needs it refuses. That is meant: it fails closed.

A monitor that is in programming mode, halted, or without a running firmware answers neither. There only its flash
content can say which monitor it is (flasher.py compares the start-up area with the session's backup).
Standard library only.
"""

import time

from . import usb_bridge as usb

NAME = "Dell UP2718Q"
FIRMWARE = "M2T102"
FIRMWARE_NUMBER = 0x2902
MODEL = b"model(UP2718Q)"

CHANNEL = 0x37
TRIES = 5
MOST_PIECES = 64  # of the capability string, 32 bytes each


class OtherMonitor(Exception):
    """The monitor did not show that it is the one this tool is for. Nothing was changed."""


def _frame(payload: bytes) -> bytes:
    body = bytes([0x51, 0x80 | len(payload)]) + payload
    check = 0x6E
    for b in body:
        check ^= b
    return body + bytes([check])


def _parse(raw: bytes) -> bytes | None:
    """The body of a reply; None for a damaged one."""
    if len(raw) < 3 or raw[0] != 0x6E or not raw[1] & 0x80 or 3 + (raw[1] & 0x7F) > len(raw):
        return None
    end = 2 + (raw[1] & 0x7F)
    check = 0x50
    for b in raw[: end + 1]:
        check ^= b
    return None if check else bytes(raw[2:end])


def _ask(dev, payload: bytes, longest: int, fits, sleep) -> bytes:
    """One question; repeated while the reply is missing, damaged or not to this question."""
    for _ in range(TRIES):
        while dev.read(65, timeout=15):  # an old reply must not answer
            pass
        usb.report_write(dev, CHANNEL, _frame(payload))
        sleep(0.05)
        try:
            body = _parse(usb.report_read(dev, CHANNEL, longest + 3))
        except TimeoutError:
            continue
        if body is not None and fits(body):
            return body
        sleep(0.1)
    raise OtherMonitor("the monitor gives no usable answer to a read-only question, so it is not known which one it is. "
                       "Is it switched on, with a picture, and DDC/CI on in its menu?")


def firmware_number(dev, sleep=time.sleep) -> int:
    body = _ask(dev, b"\x01\xc9", 8, lambda b: len(b) == 8 and b[0] == 0x02 and b[2] == 0xC9, sleep)
    if body[1]:
        raise OtherMonitor("the monitor does not know the question for its firmware number (C9)")
    return body[6] << 8 | body[7]


def capabilities(dev, sleep=time.sleep) -> bytes:
    """The whole capability string, piece by piece."""
    out = b""
    for _ in range(MOST_PIECES):
        at = len(out).to_bytes(2, "big")
        body = _ask(dev, b"\xf3" + at, 35, lambda b: len(b) >= 3 and b[0] == 0xE3 and b[1:3] == at, sleep)
        if len(body) == 3:
            return out
        out += body[3:]
    raise OtherMonitor("the capability string does not end")


def start(dev, sleep=time.sleep) -> None:
    """Start the bridge at 100 kHz, the speed for DDC/CI."""
    report = bytearray(64)
    report[0], report[2] = usb.CMD_OPEN, 0x00
    dev.write(bytes([0]) + bytes(report))
    sleep(0.05)


def confirm(dev, sleep=time.sleep) -> str:
    """Raise OtherMonitor unless both answers are those of a UP2718Q with firmware M2T102. Returns what was seen."""
    try:
        start(dev, sleep)
        if (number := firmware_number(dev, sleep)) != FIRMWARE_NUMBER:
            raise OtherMonitor(f"the monitor's firmware number is {number:#06x}; a {NAME} with firmware {FIRMWARE} "
                               f"answers {FIRMWARE_NUMBER:#06x}. This tool is for that monitor and version only")
        if MODEL not in capabilities(dev, sleep):
            raise OtherMonitor(f"the monitor does not name itself a UP2718Q. This tool is for the {NAME} only")
    except OtherMonitor:
        raise
    except Exception as e:  # the USB library raises its own types
        raise OtherMonitor(f"the monitor could not be asked which one it is: {e}") from e
    return f"{NAME}, firmware {FIRMWARE}"


def look(dev, sleep=time.sleep) -> tuple[list[str], str | None]:
    """(what the monitor answered, why it is not confirmed or None). For `fwtool identify`: says both answers, so that a
    real one that differs from what is expected here can be seen. Neither holds anything of one monitor."""
    seen: list[str] = []
    problem = None
    try:
        start(dev, sleep)
        number = firmware_number(dev, sleep)
        seen.append(f"firmware number (C9)   {number:#06x}, expected {FIRMWARE_NUMBER:#06x}")
        if number != FIRMWARE_NUMBER:
            problem = "another firmware number"
        text = capabilities(dev, sleep)
        printable = "".join(chr(b) if 32 <= b < 127 else "." for b in text)
        seen.append(f"capability string      {printable}")
        if MODEL not in text:
            problem = problem or f"the capability string does not hold {MODEL.decode()}"
    except OtherMonitor as e:
        problem = problem or str(e)
    except Exception as e:  # the USB library raises its own types
        problem = problem or f"the monitor could not be asked: {e}"
    return seen, problem


def answers(dev, sleep=time.sleep) -> bool:
    """Whether a running firmware answers at all, whatever monitor it is."""
    start(dev, sleep)
    for question in (b"\x01\xc9", b"\x01\x10"):  # firmware number, brightness
        try:
            _ask(dev, question, 8, lambda b: len(b) == 8 and b[0] == 0x02, sleep)
            return True
        except OtherMonitor:
            continue
    return False


def open_confirmed():
    """The one connected monitor, after it said what it is. The only way in for a tool that changes a running monitor."""
    dev = usb.open_device()
    try:
        confirm(dev)
    except BaseException:
        dev.close()
        raise
    return dev
