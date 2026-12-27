"""Packets of the gdb remote protocol, `$data#checksum`, over a pair of file descriptors."""

from __future__ import annotations

import os
import select

INTERRUPT = 0x03


class Closed(Exception):
    """The debugger went away."""


def frame(data: bytes) -> bytes:
    return b"$%b#%02x" % (data, sum(data) & 0xFF)


def unescape(data: bytes) -> bytes:
    """In binary data `}` announces a byte that was changed by 0x20."""
    out, rest = bytearray(), iter(data)
    for b in rest:
        out.append(next(rest, 0) ^ 0x20 if b == 0x7D else b)
    return bytes(out)


class Channel:
    def __init__(self, read_from: int, write_to: int) -> None:
        self.read_from, self.write_to = read_from, write_to
        self.waiting = bytearray()
        self.acknowledge = True

    def _fill(self, timeout: float | None = None) -> bool:
        if not select.select([self.read_from], [], [], timeout)[0]:
            return False
        try:
            got = os.read(self.read_from, 65536)
        except ConnectionError:
            got = b""
        if not got:
            raise Closed
        self.waiting += got
        return True

    def _write(self, data: bytes) -> None:
        view = memoryview(data)
        try:
            while view:
                view = view[os.write(self.write_to, view) :]
        except (BrokenPipeError, ConnectionError) as error:
            raise Closed from error

    def send(self, data: bytes) -> None:
        """Send a packet, again if the other side answers `-`."""
        self._write(frame(data))
        while self.acknowledge:
            if not self.waiting:
                self._fill()
            if self.waiting[0] not in b"+-":
                return  # an interrupt or the next packet: leave it for receive()
            if self.waiting.pop(0) == ord("+"):
                return
            self._write(frame(data))

    def interrupted(self) -> bool:
        """Whether the user pressed Ctrl-C meanwhile. Does not wait."""
        while self._fill(0):
            pass
        if INTERRUPT in self.waiting:
            self.waiting.remove(INTERRUPT)
            return True
        return False

    def receive(self) -> bytes:
        """The next packet's data. An interrupt while nothing runs is dropped."""
        while True:
            start = self.waiting.find(b"$")
            end = self.waiting.find(b"#", start) if start >= 0 else -1
            if end < 0 or len(self.waiting) < end + 3:
                self._fill()
                continue
            data, check = bytes(self.waiting[start + 1 : end]), bytes(self.waiting[end + 1 : end + 3])
            del self.waiting[: end + 3]
            good = check.lower() == b"%02x" % (sum(data) & 0xFF)
            if self.acknowledge:
                self._write(b"+" if good else b"-")
            if good:
                return data
