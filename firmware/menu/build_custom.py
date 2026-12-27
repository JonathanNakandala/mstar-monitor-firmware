#!/usr/bin/env python3
"""Build the Custom menu from source with this project's compiler.

    poetry run python firmware/menu/build_custom.py           # menu.bin, menu.json: the plain menu
    poetry run python firmware/menu/build_custom.py --live    # menu_live.bin, menu_live.json: with live calibration

As is, at your own risk. This works on files only. It needs your own dump (docs/firmware-files.md) and the tool copies of
`compiler/patchkit/patch.py --setup`. How the result gets to a monitor: docs/dell-up2718q/build-the-menu.md.

Every build is checked here (firmware/loader/lint_module.py), and one that does not pass is not written. The exception is
--backlight, for the emulator: SDR dimming and fine backlight steps change the LED frame, which the check refuses, and so does
`fwtool copy`.

More variants for the emulator, none seen on a monitor: --developer (functions sent over DDC/CI and interpreted, firmware/devload)
and --calstore (a calibration block for the 3D table in flash, and with --verified a choice that is saved in the EEPROM).
"""

import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(p) for p in (ROOT, ROOT / "mstarfw/src", ROOT / "compiler/patchkit", Path(__file__).resolve().parent)]

import patch  # noqa: E402
from firmware.loader import lint_module  # noqa: E402
from fwtool import ladder, module, slot  # noqa: E402
from menu_sites import (  # noqa: E402
    BACKLIGHT_RECIPES, CAL, DDC, DIM, FIX_DDC, FIX_RANGE, FIX_RESET, LAG, LUT, MENU, MODES, RECIPES, TONE, UNIFORMITY, ZONES, site_hooks,
)

HERE = Path(__file__).resolve().parent
WORK = ROOT / ".mstarfw/menu"  # git ignores it
DEVLOAD, LIVECAL = ROOT / "firmware/devload", ROOT / "firmware/livecal"
NAMES = {"plain": "menu", "live": "menu_live", "backlight": "menu_bl", "developer": "menu_dev", "calstore": "menu_cal"}
# The order of the files is the order of their code in the build.
SOURCES = ("install", "menu", "keys", "screens", "submenus", "patterns", "hdr", "backlight", "latency", "signal", "fixes", "options",
           "pixcomp_block", "uniform_block")
CAL_SOURCES = ("cal", "cal_load", "cal_store", "cal_menu")
DEV_SOURCES = ("vm", "proto", "dev_glue", "dev_screen")
LIVE_SOURCES = ("live_proto", "live_glue", "live_screen", "settings", "cube")
# No merging of equal ends: two stock calls merged into one indirect call would be unreadable to the check.
FLAGS = ["-Oz", "-mllvm", "-enable-tail-merge=false"]
# (group, stock function, our replacement): "around" hooks at a function entry; the original is orig_<name>.
WRAPS = [
    (MENU, "main_menu_open", "page_open"),
    (MENU, "window_show", "page_show"),
    (MENU, "window_move", "page_move"),
    (MENU, "zui_state_text_win_proc", "page_paint"),
    (MENU, "osd_main_menu_action_dispatcher", "page_action"),
    (FIX_DDC, "ddc_ci_command_dispatch", "fix_ddc_parse"),
    (FIX_DDC, "dell_cal_subcode_dispatch", "fix_ddc_vendor"),
    (MODES, 0x20877A, "modes_load_normal"),
    (MODES, 0x23E921, "modes_contrast"),
    (MODES, 0x2B6265, "block_hdr_switch"),
    (TONE, "hdr_metadata_sanitise", "block_sanitise"),
    (LUT, "pq_st2084_lut513_build", "block_build_lut"),
    (TONE, 0x216925, "block_edid_load"),
    (FIX_RANGE, 0x2B95E1, "fix_hdr_range"),  # the HDR input conversion
]
CAL_WRAPS = [(CAL, "factory_reset_user_settings", "cal_factory_reset")]
# (group, call site, stock callee, our replacement): the 4-byte `bg.jal` there gets another target.
CALLS = [
    (ZONES, 0x2DEA6A, 0x2DD042, "block_zones"),
    (DDC, 0x210643, 0x2781D2, "block_ddc"),
    (DIM, 0x2DEA9F, 0x2DCE70, "dim_temporal"),
    (DIM, 0x2DCEB1, 0x23BB07, "dim_fall"),
    (DIM, 0x2DCEB8, 0x23B9BC, "dim_rise"),
    # The source primaries routine's two calls (Pleasing: always BT.2020).
    (TONE, 0x2B5E68, 0x2B5782, "block_primaries"),
    (TONE, 0x2B621A, 0x2B5782, "block_primaries"),
    (LAG, 0x24187E, 0x2233EE, "block_sync_mode"),  # the frame sync selector's choice
    (FIX_RESET, 0x270C0A, 0x20B91E, "fix_cal_erase"),  # the reset executor's CAL erase
    (UNIFORMITY, 0x2B639C, 0x26E805, "uniformity_standard_apply"),  # HDR entry's apply of Standard
]
CAL_CALLS = [(CAL, 0x2B8EB8, 0x2B751A, "cal_table")]  # the HDR download takes the 3D table's address
LIVE_CALLS = [  # stock's loader of HDR Vivid (0x2087d7): its matrix and final table writes
    (MODES, 0x20880F, 0x2B3232, "live_vivid_matrix"),
    (MODES, 0x208843, 0x23E703, "live_vivid_final"),
]
DEV_REPLACE = {"block_ddc": "dev_ddc", "block_build_lut": "dev_build_lut"}  # ours in front of the block's
LIVE_REPLACE = {"block_ddc": "dev_ddc", "modes_load_normal": "live_load_normal"}
# Run-time addresses of stock routines that are not in the generated header.
ROUTINES = {
    "fw_get_tick": 0x2B054C,
    "fw_eeprom_read": 0x2497A9,
    "fw_pattern_full": 0x20B471,
    "fw_pattern_window": 0x20B573,
    "fw_pattern_colour": 0x2090AE,
    "fw_osd_timer_reload": 0x259DFA,
    "fw_ui_event": 0x259780,
    "fw_scaler_read": 0x242402,
    "fw_scaler_write": 0x242477,
    "fw_reg_read": 0x2A460B,
    "fw_reg_bits": 0x2A4662,
    "fw_icache_invalidate": module.ICACHE_INVALIDATE,
    "fw_irq_off": 0x2DF116,
    "fw_irq_on": 0x2DF12B,
    "fw_blocks_to_zones": 0x2DD042,
    "fw_sync_mode": 0x2233EE,  # (mode, pipe)
    "fw_temporal_filter": 0x2DCE70,
    "fw_fall_register": 0x23BB07,
    "fw_rise_register": 0x23B9BC,
    # The Signal screen (signal.c): stock readers, none of which writes.
    "fw_riu_read": 0x242402,
    "fw_capture_width": 0x221B5E,
    "fw_capture_height": 0x2206F9,
    "fw_mode_refresh": 0x245D14,
    "fw_freesync_active": 0x211873,
    "fw_cal_slots_erase_all": 0x20B91E,
    # Not a routine: the application's version text "M2T102", read for the Firmware row of Others.
    "fw_version_text": 0x37EA2C,
}
CAL_ROUTINES = {"fw_eeprom_write": 0x2497C9}  # not in the live build: it cannot write the EEPROM
DEV_ROUTINES = {"fw_pm_read": 0x2112E6}  # the byte with the buttons that the standby processor publishes
LIVE_ROUTINES = DEV_ROUTINES | {"fw_riu_write_masked": 0x24269F}  # (address, value, mask)
# Addresses that the tests look at, in the .json file.
SYMBOLS = ("page_mode", "screen", "master_on", "backlight", "lag_on", "state", "start_flags", "shown")
CAL_SYMBOLS = ("cal_table_state", "cal_why", "choice")
DEV_SYMBOLS = ("dev", "dev_curve_applied", "dev_title", "dev_text")
LIVE_SYMBOLS = ("dev", "block", "in_force", "source", "live_loads", "live_applied", "live_stages", "neutral", "zones_full", "dev_title",
                "dev_text")
ENTRY = struct.Struct("<IIB7s7sx")  # struct hook in install.c


def jal(at: int, target: int) -> bytes:
    """`bg.jal`: the opcode of `bg.j` with bit 0 clear."""
    word = int.from_bytes(patch.encode_bg_j(at, target), "big")
    return (word & ~1).to_bytes(4, "big")


class BlockBuild(patch.Build):
    """The patch kit's trampolines and link, with the menu body as the "cave". The hooks are not applied to the program: they go
    into the block's own table, and the block writes them after it has checked every place."""

    groups: dict[int, int]
    calls: list

    def apply(self, code: bytes, syms: dict) -> dict:
        app, base = self.stock.app, patch.APP_BASE
        found = []
        for h in self.hooks:
            at, n = h["addr"], h["n"]
            old = app[at - base : at - base + n]
            target = syms[h["target"]][0]
            found.append((self.groups[at], h["name"], at, old, patch.pad(patch.encode_bg_j(at, target), n), target))
        for group, at, callee, ours in self.calls:
            old = app[at - base : at - base + 4]
            if old != jal(at, callee):
                raise patch.PatchError(f"{at:#x}: stock does not call {callee:#x} there")
            found.append((group, f"call_{at:x}", at, old, jal(at, syms[ours][0]), syms[ours][0]))
        out = bytearray(code)
        start = syms["block_hooks"][0] - patch.CAVE
        if len(found) * ENTRY.size != syms["block_hooks"][1]:
            raise patch.PatchError("block_hooks in install.c does not have one entry per hook")
        hooks = []
        for i, (group, name, at, old, new, target) in enumerate(found):
            if not 4 <= len(old) == len(new) <= 7:
                raise patch.PatchError(f"{name}: unexpected hook length {len(old)}")
            ENTRY.pack_into(out, start + i * ENTRY.size, at, group, len(old), old, new)
            hooks.append({"name": name, "group": group, "address": at, "old": old.hex(), "new": new.hex(), "target": target})
        return {"code": bytes(out), "syms": syms, "hooks": hooks}


def build(variant: str = "plain", verified: bool = False) -> tuple[bytes, dict]:
    """(body, the facts for its .json file). `variant`: a key of NAMES."""
    if variant not in NAMES or (verified and variant != "calstore"):
        raise ValueError(f"no such variant: {variant}{' --verified' if verified else ''}")
    live, developer, backlight = (variant == v for v in ("live", "developer", "backlight"))
    calstore = variant == "calstore" or live  # the live build has the 3D table and its tests from there
    work = WORK / variant
    work.mkdir(parents=True, exist_ok=True)
    patch.CAVE, patch.CAVE_END = slot.FEATURE, slot.FEATURE + slot.FEATURE_MAX
    desc = work / "custom.toml"
    desc.write_text('name = "custom-menu"\n')
    block = BlockBuild(desc, work, patch.Stock())
    replace = LIVE_REPLACE if live else DEV_REPLACE if developer else {}
    calls = CALLS + (CAL_CALLS if calstore else []) + (LIVE_CALLS if live else [])
    block.calls = [(group, at, callee, replace.get(ours, ours)) for group, at, callee, ours in calls]
    wraps = [(group, ref, replace.get(ours, ours)) for group, ref, ours in WRAPS] + (CAL_WRAPS if calstore else [])
    flags, paths, symbols = list(FLAGS), [HERE / f"{s}.c" for s in SOURCES], SYMBOLS
    if calstore:
        flags += ["-DCALSTORE", f"-DCAL_APP_ID={ladder.APP_ID:#x}u", f"-DCAL_VERIFIED={int(verified)}"]
        paths += [HERE / f"{s}.c" for s in CAL_SOURCES]
        symbols += CAL_SYMBOLS
        if not live:
            block.defs.update(CAL_ROUTINES)
    if backlight:
        flags += ["-DBACKLIGHT_RECIPES"]
        paths += [RECIPES / name / f"{name}.c" for _, name in BACKLIGHT_RECIPES]
    if developer:
        flags += ["-DDEVLOAD", f"-I{DEVLOAD}"]
        paths += [DEVLOAD / f"{s}.c" for s in DEV_SOURCES]
        symbols += DEV_SYMBOLS
        block.defs.update(DEV_ROUTINES)
    if live:
        flags += ["-DDEVLOAD", "-DLIVECAL", f"-I{DEVLOAD}"]
        paths += [LIVECAL / f"{s}.c" for s in LIVE_SOURCES]
        symbols += LIVE_SYMBOLS
        block.defs.update(LIVE_ROUTINES)
    block.groups = {}
    for group, ref, ours in wraps:
        block.function_hook(ref, ours, "wrap-around")
        block.groups[block.hooks[-1]["addr"]] = group
    for i, (group, site) in enumerate(site_hooks(backlight)):
        block.site_hook(i, site)
        block.groups[block.hooks[-1]["addr"]] = group
    block.defs.update(ROUTINES)
    built = block.link([patch.compile_c(path, work, flags, HERE) for path in paths])
    body, syms = built["code"], built["syms"]
    if len(body) > slot.FEATURE_MAX:
        raise patch.PatchError(f"the body is {len(body)} bytes, {slot.FEATURE_MAX} fit")
    return body, {
        "body_bytes": len(body), "load": slot.FEATURE, "entry": syms["module_entry"][0] - slot.FEATURE, "interface": slot.MANAGER_IF,
        "hooks": built["hooks"], "symbols": {name: syms[name][0] for name in symbols},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    which = parser.add_mutually_exclusive_group()
    for variant, about in (("live", "with live calibration"), ("backlight", "with SDR dimming and fine backlight steps; for the emulator"),
                           ("developer", "with developer mode; for the emulator"), ("calstore", "with the calibrated mode; for the emulator")):
        which.add_argument(f"--{variant}", action="store_const", const=variant, dest="variant", help=about)
    parser.add_argument("--verified", action="store_true", help="with --calstore: able to save the choice")
    args = parser.parse_args()
    variant = args.variant or "plain"
    if args.verified and variant != "calstore":
        parser.error("--verified needs --calstore")
    try:
        body, info = build(variant, args.verified)
        packed = slot.pack(body, 0, slot.SLOTS[0], 1, entry=info["entry"], interface=info["interface"])
        lint_module.check("custom-menu", packed, diagnostic=variant == "backlight", hooks=info["hooks"])
    except (patch.PatchError, lint_module.ModuleLintError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    name = "menu_calv" if args.verified else NAMES[variant]
    (HERE / f"{name}.bin").write_bytes(body)
    (HERE / f"{name}.json").write_text(json.dumps(info, indent=1) + "\n")
    print(f"{name}.bin, {name}.json: {len(body)} of {slot.FEATURE_MAX} bytes")
    print(f"digest {ladder.body_digest(body, info['entry'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
