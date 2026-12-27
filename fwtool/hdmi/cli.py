"""`python3 fwtool hdmi ...`: programming mode over the HDMI cable, from a Linux computer. Needs only Python itself, and root.

    check       find the monitor on the graphics card's DDC buses by its EDID. Nothing else is sent
    id          the same, then read the flash chip's id, and let the monitor restart
    wait        ask until the flash answers while the monitor starts, hold, then restart it. This is the evidence for
                `fwtool record hdmi-answers`
    reset       let the monitor leave programming mode. Needs --no-write-is-unfinished
    backup      read the whole chip twice into the private folder (--unit, --folder)
    compare     compare two whole reads. Opens nothing
    recover     compare the chip with a good image of THIS monitor, and with --write put it back
    bundle      copy the few files this needs into a folder, to take to the Linux computer
"""

from __future__ import annotations

import sys

COMMANDS = {
    "check": ("linux_i2c", ["--check"]),
    "id": ("linux_i2c", ["--execute"]),
    "wait": ("linux_i2c", ["--wait"]),
    "reset": ("linux_i2c", ["--reset"]),
    "backup": ("dump", ["backup"]),
    "compare": ("dump", ["compare"]),
    "recover": ("recover", []),
    "bundle": ("recover_bundle", []),
}


def main(argv: list[str]) -> int:
    import importlib

    if not argv or argv[0] not in COMMANDS:
        print(__doc__)
        return 0 if argv in ([], ["-h"], ["--help"]) else 2
    module, first = COMMANDS[argv[0]]
    return importlib.import_module(f"{__package__}.{module}").main([*first, *argv[1:]])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
