"""Runs a firmware file in the emulator and lets a debugger connect to it.

    PYTHONPATH=emulator-rs poetry run python -m gdb_server FIRMWARE.bin

It listens on this computer only. Nothing is written to the file.
"""

from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path

from .framing import Channel
from .library import Machine, Refused
from .server import Server
from .target import PC, Target


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gdb_server", description=__doc__.split("\n")[0])
    p.add_argument("image", type=Path, help="your update file or dump")
    p.add_argument("--board", default="auto", help="board profile (default: found from the file)")
    p.add_argument("--learn", action="store_true", help="go on at hardware registers the profile does not know")
    p.add_argument("--run-to", type=lambda text: int(text, 0), metavar="ADDRESS", help="run to here before the debugger connects")
    p.add_argument("--port", type=int, default=1234, help="default 1234; 0 picks a free one")
    p.add_argument("--stdio", action="store_true", help="speak over standard input and output instead of a port")
    p.add_argument("--trace", action="store_true", help="show the packets that come in")
    a = p.parse_args(argv)
    try:
        target = Target(Machine(a.image.read_bytes(), a.board, a.learn))
        if a.run_to is not None:
            target.add_break(a.run_to)
            stop = target.run()
            target.remove_break(a.run_to)
            if stop.reason:
                raise Refused(stop.reason)
    except (OSError, Refused) as error:
        _say(f"error: {error}")
        return 2
    _say(f"board {target.machine.board}, stopped at {target.machine.registers()[PC]:#x} after {target.machine.instructions} instructions")
    if a.stdio:
        Server(target, Channel(0, 1), a.trace).serve()
        return 0
    with socket.create_server(("127.0.0.1", a.port)) as listener:
        _say(f"waiting for a debugger on 127.0.0.1:{listener.getsockname()[1]}")
        connection, _ = listener.accept()
    with connection:
        connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        Server(target, Channel(connection.fileno(), connection.fileno()), a.trace).serve()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
