#!/usr/bin/env python3
"""Build the start-up loader (loader.s, loader_load.s, loader_record.s) from source.

    poetry run python firmware/loader/build_loader.py            # writes firmware/loader/out/safe_loader.json
    poetry run python firmware/loader/build_loader.py --check    # only compares with fwtool/patches/safe_loader.json

As is, at your own risk: a wrong loader can keep the monitor from starting. This works on files only. It needs your own
dump (docs/firmware-files.md) and the tool copies of `compiler/patchkit/patch.py --setup`.

The code is larger than any one stretch of unused zeros in the start-up part of Dell's program, so it is written as `.b_*`
blocks that each end in a jump, and this script packs them into the stretches. That nothing reads or writes those zeros
while the monitor runs was read from the code and not seen to be wrong; it is not proven.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import asm  # noqa: E402
import patch  # noqa: E402
from fwtool import builder, layout, module  # noqa: E402

OUT = HERE / "out"
MANIFEST = asm.ROOT / "fwtool/patches/safe_loader.json"
SOURCES = ("loader.s", "loader_load.s", "loader_record.s")

PREFIX_RAM, PREFIX_FLASH = 0x200000, 0x30080  # the start-up part of the program: where it runs and where it lies in flash
ENTRY = 0x200107  # bg.movhi r7,0xa020, the one instruction that is replaced
PATCH_AT = 0x200EC4  # the code that runs once per start
SPARE = 0xF7C  # offset of four bytes that `fwtool build` sets so that the stored CRC still fits
TAIL_END = PREFIX_RAM + SPARE
# Stretches of zeros in flash sector 0x30000: RAM start and room. 0x2003c4 is part of the module interface (.icache). The
# blocks also use what is left behind the code at PATCH_AT.
GAPS = [(0x200004, 252), (0x2001CC, 52)] + [(0x200000 + 0x100 * n + 0xC4, 60) for n in (2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13)]

HEAP_WORD = 0x469CD4  # where the heap starts; raised, so that nothing else uses the memory of the module
SITE = 0x264BD1  # the main loop's last call, which the loader takes over
STANDBY_SENDER = 0x241C95  # what is called there
SYMBOLS = {  # routines of Dell's program that the loader calls
    "standby_sender": STANDBY_SENDER,
    "get_tick": 0x2B054C,
    "flash_read": 0x29E212,  # (flash offset, RAM destination, length) -> 1 if done
    "dcache_flush": 0x2DF09C,  # (address, length)
    "pm_read": 0x2112E6,  # (address) -> byte that the standby processor publishes
    "eeprom_read": 0x2497A9,  # (offset, RAM buffer, length)
    "eeprom_write": 0x2497C9,  # (offset, RAM buffer, length); handles the write-protect pin
    "entry_resume": ENTRY + 4,
}
KEY_ADDRESS = 0x5F80  # the byte with the buttons that the standby processor publishes
SKIP_KEY = 0x02  # the Exit button
DELAY_TICKS = 30_000  # ms of plain Dell before the module is loaded
HEALTHY_TICKS = 60_000  # ms after loading from which "healthy" counts
POWER_REQUEST = 0x46BAE0  # word: 1 standby, 2 off
EE_RECORD = 0x1FF00  # settings memory, 6 bytes for the attempt record; blank on the one monitor it was used on
EE_MAGIC = b"LS"
HEALTHY_WORD = int.from_bytes(b"OKAY", "big")


def constants(old: bytes, new: bytes) -> str:
    """The `.equ` lines in front of the sources. `old` and `new`: the four bytes of the call at SITE."""
    lines = []
    for name, value in {
        "STATE": module.STATE, "HEAPW": HEAP_WORD, "OLDBRK": module.STOCK_BREAK, "NEWBRK": module.NEW_BREAK, "SITE": SITE,
        "ABI": module.build_id(patch.stock_image().read_bytes()), "MAGIC": int.from_bytes(module.MAGIC, "little"),
        "MODULE_FLASH": layout.MODULE_AREA, "EE": EE_RECORD, "HEALTHY_WORD": HEALTHY_WORD,
    }.items():
        lines += asm.halves(name, value)
    low = POWER_REQUEST & 0xFFFF  # a signed offset of a load
    plain = {f"OLD{i}": b for i, b in enumerate(old)} | {f"NEW{i}": b for i, b in enumerate(new)} | {
        "MAX_BODY": module.MAX_BODY, "KEY_XDATA": KEY_ADDRESS, "SKIP_KEY": SKIP_KEY, "DELAY_TICKS": DELAY_TICKS,
        "HEALTHY_TICKS": HEALTHY_TICKS, "EE_MAGIC": int.from_bytes(EE_MAGIC, "little"),
        "REQ_HI": (POWER_REQUEST + 0x8000) >> 16, "REQ_LO": low - 0x10000 if low >= 0x8000 else low}
    return "\n".join([*lines, *(f".equ {k}, {v}" for k, v in plain.items())]) + "\n"


def pack(found: dict[str, int]) -> dict[str, int]:
    """Section: RAM address. The fixed ones first, then the blocks, largest first, each into the first stretch with room."""
    where = {"entry": ENTRY, "icache": module.ICACHE_INVALIDATE, "patch": PATCH_AT}
    if found["entry"] != 4 or found["patch"] > TAIL_END - PATCH_AT or found["icache"] > 60:
        raise patch.PatchError(f"a fixed section does not fit: {found}")
    runs = [list(g) for g in GAPS] + [[PATCH_AT + found["patch"], TAIL_END - PATCH_AT - found["patch"]]]
    for name in sorted((n for n in found if n.startswith("b_")), key=lambda n: (-found[n], n)):
        run = next((r for r in runs if found[name] <= r[1]), None)
        if run is None:
            raise patch.PatchError(f"no room for block {name} ({found[name]} bytes); free {[r[1] for r in runs]}")
        where[name] = run[0]
        run[0] += found[name]
        run[1] -= found[name]
    if set(found) != set(where):
        raise patch.PatchError(f"sections without a place: {sorted(set(found) - set(where))}")
    return where


def build() -> tuple[list[dict], dict[str, int]]:
    """The patches of the start-up part, as fwtool's patch files list them, and where each block went."""
    builder.check_module_area(layout.MODULE_AREA)
    prefix = patch.read_dump()[PREFIX_FLASH : PREFIX_FLASH + layout.PREFIX_LENGTH]
    old = patch.stock_image().read_bytes()[SITE - patch.APP_BASE :][:4]
    source = "".join((HERE / name).read_text() for name in SOURCES)
    # The new call depends on where `tick` goes, and no size depends on the bytes of the call.
    found = asm.sizes("loader", constants(old, bytes(4)) + source)
    where = pack(found)
    new = asm.build("site", '.section .site,"ax"\n bg.jal target\n', {"site": SITE}, {"target": where["b_tick"]})["site"]
    code = asm.build("loader", constants(old, new) + source, where, SYMBOLS)
    patches = []
    for section, address in sorted(where.items(), key=lambda item: item[1]):
        data, at = code[section], address - PREFIX_RAM
        was = prefix[at : at + len(data)]
        if len(data) != found[section] or (section != "entry" and any(was)):
            raise patch.PatchError(f"section {section} does not fit its place")
        guard = {"expected": was.hex()} if len(was) <= 32 else {
            "expected_sha256_16": hashlib.sha256(was).hexdigest()[:16], "length": len(was)}
        patches.append({"target": "prefix", "offset": at, **guard, "replacement": data.hex(),
                        "note": f".{section} at RAM {address:#x}"})
    return patches, where


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="write nothing, only compare")
    args = parser.parse_args()
    try:
        patches, _ = build()
    except patch.PatchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    known = json.loads(MANIFEST.read_text())
    same = patches == known["patches"]
    print(f"{sum(len(p['replacement']) // 2 for p in patches)} bytes in {len(patches)} pieces; "
          + ("the same as" if same else "NOT the same as") + f" {MANIFEST.relative_to(asm.ROOT)}")
    if not args.check:
        OUT.mkdir(exist_ok=True)
        (OUT / "safe_loader.json").write_text(json.dumps(known | {"patches": patches}, indent=2) + "\n")
        print(f"written: {(OUT / 'safe_loader.json').relative_to(asm.ROOT)}")
    return 0 if same else 1


if __name__ == "__main__":
    raise SystemExit(main())
