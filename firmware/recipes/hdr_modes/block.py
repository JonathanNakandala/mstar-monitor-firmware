#!/usr/bin/env python3
"""Make the data block this recipe reads from flash: the values of its two choices, with a checksum.

    poetry run python firmware/recipes/hdr_modes/block.py SPEC.json --out sector.bin

SPEC.json has up to two objects, "calibrated" and "reference". Their values are listed in firmware/livecal/format1.py;
"curve" and "clip_nits" are refused, because only the custom menu reads them. A choice that is left out gets the
defaults, which keep the factory matrix and table. The custom menu has its own, newer block (firmware/livecal/format2.py).

This program only writes a file. It sends nothing to a monitor."""

import argparse
import importlib.util
import json
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CHOICES = ("calibrated", "reference")
SECTOR = 0x1000

_spec = importlib.util.spec_from_file_location("livecal_format1", ROOT / "firmware/livecal/format1.py")
format1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(format1)


def block(spec: dict) -> bytes:
    if set(spec) - set(CHOICES):
        raise ValueError(f"only {' and '.join(CHOICES)}")
    for name, values in spec.items():
        if format1.CURVE_KEYS & set(values):
            raise ValueError(f"{name}: this recipe reads no curve and no clip")
    body = b"".join(format1.choice(spec.get(name, {})) for name in CHOICES)
    return b"HDRP" + struct.pack("<HHI", 1, 12 + len(body), zlib.crc32(body)) + body


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    data = block(json.loads(args.spec.read_text()))
    args.out.write_bytes(data.ljust(SECTOR, b"\xff"))
    print(f"{args.out}: {len(data)} of {SECTOR} bytes used")


if __name__ == "__main__":
    main()
