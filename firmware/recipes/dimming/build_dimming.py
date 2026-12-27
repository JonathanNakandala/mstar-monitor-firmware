#!/usr/bin/env python3
"""Build and check patch.toml with the patch kit, at 0x376000 instead of the kit's usual cave start.

    poetry run python firmware/recipes/dimming/build_dimming.py [patch.py options]

0x375000 is used by the DDC patches (ddc_checks, ddc_new_codes); this code starts above them so that one image can hold both.
The code starts with a header the menu module relies on: a jump to `dim_menu`, then the four bytes "DIM1".
Emulator only.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "compiler/patchkit"))

import patch  # noqa: E402

CAVE = 0x376000
STOCK_ROUTINES = {
    "fw_blocks_to_zones": 0x2DD042,
    "fw_temporal_filter": 0x2DCE70,
    "fw_fall_register": 0x23BB07,
    "fw_rise_register": 0x23B9BC,
}
HEADER = '\tbg.j dim_menu\n\t.ascii "DIM1"\n'


class DimBuild(patch.Build):
    def __init__(self, *args) -> None:
        super().__init__(*args)
        self.defs.update(STOCK_ROUTINES)
        self.add_stub("dim_header", HEADER, None)  # the first stub: at CAVE


def main(argv: list[str]) -> int:
    patch.CAVE, patch.Build = CAVE, DimBuild
    return patch.main([str(Path(__file__).with_name("patch.toml")), *argv])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
