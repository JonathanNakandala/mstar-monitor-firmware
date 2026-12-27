"""The Custom menu's hook groups (block.h) and the hooks inside stock functions, which take the recipes' own assembly. For
build_custom.py."""

import tomllib
from pathlib import Path

import patch

RECIPES = Path(__file__).resolve().parents[1] / "recipes"
(MENU, ZONES, DDC, LUT, TONE, MODES, DIM, CAL, LAG, FIX_DDC, FIX_RESET, FIX_STANDBY, FIX_FSLIMIT, OVERSCAN, SDR_DIM, STEPS, FIX_RANGE,
 UNIFORMITY) = (1 << i for i in range(18))
# Recipes taken as they are (their code and places), written when first turned on.
BACKLIGHT_RECIPES = ((SDR_DIM, "sdr_dimming"), (STEPS, "led_steps"))
FIX_BYTES = 0x533590  # fixes.h FIX_BYTE: DDC, reset, standby, FreeSync, overscan


def gate(register: str, which: int, off: str) -> str:
    """Branch to `off` unless the manager still calls the block (phase 3) and fix byte `which` is set."""
    lines = []
    for at, test in ((0x532520, f"bg.bnei {register},0x3,{off}"), (FIX_BYTES + which, f"bg.beqi {register},0x0,{off}")):
        lines += [f"bg.movhi {register},{at >> 16:#x}", f"bg.lbz {register},{at & 0xFFFF:#x}({register})", test]
    return "\n".join(lines) + "\n"


def recipe_sites(name: str) -> list[dict]:
    return tomllib.loads((RECIPES / name / "patch.toml").read_text())["instructions"]


def edit(asm: str, old: str, new: str) -> str:
    if asm.count(old) != 1:
        raise patch.PatchError(f"the recipe's assembly has no single {old!r}")
    return asm.replace(old, new)


def site_hooks(backlight: bool) -> list[tuple[int, dict]]:
    """(group, instruction block): the recipes' own assembly with a gate that falls back to the replaced instructions, and the
    overscan choice (recipes/overscan makes the same two values 100 for good)."""
    standby = recipe_sites("standby_race")[0]
    choose, clamp = recipe_sites("freesync_limit")
    armed = "bn.bnei r7,0x0,.Lkeep\n"
    standby_asm = gate("r7", 2, ".Lstock") + edit(standby["asm"], armed, armed + ".Lstock:\n")
    mode8 = "bg.bnei r11,0x8,.Ldone\n"  # after it, r7 is the block's own scratch
    choose_asm = edit(choose["asm"], mode8, mode8 + gate("r7", 3, ".Ldone"))
    clamp_asm = gate("r4", 3, ".Lraw") + edit(clamp["asm"], "bt.mov r10,r3", ".Lraw:\nbt.mov r10,r3")
    percent = "bn.ori r5,r0,0x61\n" + gate("r6", 4, ".Lpercent") + "bn.ori r5,r0,0x64\n.Lpercent:\nbt.mov r6,r5\n"
    overscan = {"at": 0x262EF7, "expect": "bn.ori r5,r0,0x61\nbn.ori r6,r0,0x61", "asm": percent}
    return [
        (FIX_STANDBY, standby | {"asm": standby_asm}),
        (FIX_FSLIMIT, choose | {"asm": choose_asm}),
        (FIX_FSLIMIT, clamp | {"asm": clamp_asm}),
        (OVERSCAN, overscan),
        (UNIFORMITY, recipe_sites("uniformity_in_hdr")[0]),
        *((group, site) for group, name in BACKLIGHT_RECIPES if backlight for site in recipe_sites(name)),
    ]
