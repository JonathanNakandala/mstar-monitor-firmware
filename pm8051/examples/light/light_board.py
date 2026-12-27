"""Build the light example, run it in the emulator's 8051 and draw what the light does.

    poetry run python pm8051/examples/light/light_board.py
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from mcu8051 import Mcu, McuError  # noqa: E402
from sdcc8051 import BuildError, build  # noqa: E402

BUTTON, LIGHT = 0x8000, 0x8001  # as in board.h
TICK = 1000  # instructions between two timer interrupts


class Board:
    """The program on the made-up board."""

    def __init__(self, program: bytes) -> None:
        self.mcu = Mcu(program)

    def ticks(self, count: int, button: int = 0) -> list[int]:
        """Hold the button at `button` for `count` ticks. Returns the light after each."""
        self.mcu.poke(BUTTON, button)
        levels = []
        for _ in range(count):
            self.mcu.run(TICK)
            levels.append(self.mcu.peek(LIGHT))
        return levels


def program(out: Path) -> bytes:
    made = build([HERE / "light.c"], out)
    assert made.base == 0
    return made.code


def main() -> int:
    try:
        code = program(HERE.parents[2] / "out/pm8051/light")
        board = Board(code)
    except (BuildError, McuError) as e:
        print(e, file=sys.stderr)
        return 1
    print(f"light.c is {len(code)} bytes of 8051 code\n\n button    light (each character is 5 ticks)")
    for label, count, button in (("released", 100, 0), ("5 ticks", 5, 1), ("released", 100, 0), ("held", 50, 1),
                                 ("released", 300, 0), ("held", 50, 1), ("released", 100, 0)):
        levels = board.ticks(count, button)
        print(f" {label:9} {''.join('_.:-=+*#@'[v // 25] for v in levels[::5])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
