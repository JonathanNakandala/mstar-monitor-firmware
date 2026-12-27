#!/usr/bin/env python3
"""Build the manager (manager.s, manager_safety.s) from source: the module that the start-up loader runs.

    poetry run python firmware/loader/build_manager.py           # writes firmware/loader/out/manager/manager-ab.module

As is, at your own risk. This works on files only. It needs your own dump (docs/firmware-files.md) and the tool copies of
`compiler/patchkit/patch.py --setup`. Nothing is written unless the module passes the check in lint_module.py.
"""

import argparse
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import asm  # noqa: E402
import build_loader as loader  # noqa: E402
import patch  # noqa: E402
from firmware.loader import lint_module  # noqa: E402
from fwtool import ladder, layout, module, slot  # noqa: E402

NAME = "manager-ab"
OUT = HERE / "out/manager"
STATE_SIZE = 48  # bytes of state at the start of the body, before the entry point (manager.s, manager_safety.s)
# While it is still loading, the manager answers "healthy" for this long after its first call. Well below the loader's 60 s.
VOUCH_TICKS = 30_000


def symbols() -> dict[str, int]:
    """Routines of Dell's program, and the CRC-32 routine of the start-up loader."""
    return {name: loader.SYMBOLS[name] for name in ("get_tick", "dcache_flush", "eeprom_read", "eeprom_write")} | {
        "flash_wrapper": 0x2A3B24,  # (flash offset, length, destination) -> 1; no size check
        "icache_invalidate": module.ICACHE_INVALIDATE,
        "crc32": loader.build()[1]["b_crc"],
    }


def constants(app_id: int) -> str:
    lines = []
    for name, value in {
        "BASE": module.LOAD, "FEATURE": slot.FEATURE, "APP": app_id, "MAGIC": int.from_bytes(slot.MAGIC, "little"),
        "LOADER_REC": module.STATE + 0x1038, "LOADER_CRC": module.STATE + 0x14,  # both in loader.s
        "EE_BAN": loader.EE_RECORD + slot.BAN_EE_OFFSET, "HEALTHY_WORD": loader.HEALTHY_WORD,
    }.items():
        lines += asm.halves(name, value)
    plain = {
        "DELAY": 0, "CHUNK": slot.CHUNK, "STATE_SIZE": STATE_SIZE, "FEATURE_MAX": slot.FEATURE_MAX,
        "RAM_MAX": slot.FEATURE_MAX // slot.RAM_UNIT, "SLOT_A_HI": slot.SLOTS[0] >> 16, "CMD_SKIP": slot.CMD_SKIP,
        "LOADER_MAGIC": int.from_bytes(loader.EE_MAGIC, "little"), "BAN_MAGIC": int.from_bytes(slot.BAN_MAGIC, "little"),
        "MANAGER_IF": slot.MANAGER_IF, "VOUCH_TICKS": VOUCH_TICKS,
        **{name.upper(): i for i, name in enumerate(slot.PHASES)},
        **{name: getattr(slot, name) for name in vars(slot) if name.startswith("E_")},
    }
    return "\n".join([*lines, *(f".equ {k}, {v}" for k, v in plain.items())]) + "\n"


def build() -> bytes:
    """The packed module: header and body, as they lie in flash."""
    if slot.SLOTS[1] != slot.SLOTS[0] + 0x10000 or slot.HEADER != 32:
        raise patch.PatchError("manager.s expects the two copies side by side, each with a header of 32 bytes")
    app_id = module.build_id(patch.stock_image().read_bytes())
    source = constants(app_id) + "".join((HERE / f).read_text() for f in ("manager.s", "manager_safety.s"))
    body = asm.build("manager", source, {"text": module.LOAD}, symbols())["text"]
    return module.pack(body, app_id, entry=STATE_SIZE)


def is_installed(packed: bytes) -> bool:
    """The same bytes as the manager that `fwtool` knows and that ran on a monitor."""
    return hashlib.sha256(packed.ljust(layout.SECTOR, b"\xff")).hexdigest() == ladder.MANAGER_SECTOR


def main() -> int:
    argparse.ArgumentParser(description=__doc__.split("\n")[0]).parse_args()
    try:
        packed = lint_module.check(NAME, build())
    except (patch.PatchError, lint_module.ModuleLintError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{NAME}.module").write_bytes(packed)
    print(f"{len(packed)} bytes; " + ("the manager that fwtool knows" if is_installed(packed) else "NOT the manager that fwtool knows"))
    print(f"written: {(OUT / f'{NAME}.module').relative_to(asm.ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
