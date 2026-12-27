#!/usr/bin/env python3
"""Record what macOS is doing to the picture before a measuring session.

Without --execute it prints the commands and runs nothing. With it, it runs three queries that write nothing and open no window:

    /usr/libexec/corebrightnessdiag status-info     True Tone, Night Shift, auto brightness
    system_profiler SPDisplaysDataType -json         mode of each display
    ioreg -lw0 -r -d 6 -c IOMobileFramebufferShim    SDR white in cd/m2, link properties

and writes one JSON file to out/measurements/. What no query shows is passed by hand with --note KEY=VALUE (repeatable): profile,
hdr, night_shift_schedule, sdr_brightness, link_format, dither. It lists what is not as it should be and then exits with 1, so
that a script can stop on it.

The key names were read from the output of macOS 27.2 with only the built-in display attached. Whether an external monitor gives
the same ones is not verified.
"""

import argparse
import datetime as dt
import json
import plistlib
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from link_info import parse_ioreg, parse_system_profiler  # noqa: E402

RESULTS = HERE.parents[1] / "out/measurements"
COMMANDS = {"corebrightness": ["/usr/libexec/corebrightnessdiag", "status-info"],
            "profiler": ["system_profiler", "SPDisplaysDataType", "-json"],
            "ioreg": ["ioreg", "-lw0", "-r", "-d", "6", "-c", "IOMobileFramebufferShim"]}
# What the hand-entered notes should say; None = any value, but it must be given.
WANTED_NOTES = {"profile": None, "hdr": None, "night_shift_schedule": "off",
                "sdr_brightness": None, "link_format": None, "dither": None}
LEVEL = re.compile(r'"(IOMFBBrightnessLevel|BLNitsCap)"\s*=\s*(\d+)')


def parse_corebrightness(data: bytes) -> dict:
    """Per display: True Tone, Night Shift strength now, auto brightness; plus the lid state."""
    # Piped, the tool prints the same state a second time as plain text after the XML.
    end = data.find(b"</plist>")
    top = plistlib.loads(data[:end + len(b"</plist>")] if end >= 0 else data)
    displays = {}
    for uuid, d in top.get("CBDisplays", {}).items():
        colour = d.get("ColorModule", {}).get("ColorModule", {})
        info = d.get("Display", {})
        displays[uuid] = {
            "built_in": bool(info.get("DisplayServicesIsBuiltInDisplay")),
            "true_tone_available": colour.get("ColorAdaptationAvailable"),
            "true_tone_enabled": colour.get("ColorAdaptationEnabled"),
            "true_tone_active": colour.get("ColorAdaptationActive"),
            "night_shift_factor": colour.get("CBAggregatedConfig", {}).get("BlueLightReductionFactor"),
            "white_target_xy": colour.get("ColorRamp", {}).get("ColorRampWhitePointTarget"),
            "auto_brightness": d.get("AutoBrightness", {}).get("CBAutoBrightnessEnabled"),
            "sdr_nits": info.get("EDRState", {}).get("SDR"),
        }
    return {"lid_closed": top.get("CBClamshellState"), "displays": displays}


def parse_levels(text: str) -> list[dict]:
    """IOMFBBrightnessLevel (16.16 fixed point, cd/m2 of SDR white) and BLNitsCap, as found."""
    return [{"key": key, "raw": int(raw), "nits": int(raw) / 65536 if "Level" in key else int(raw)}
            for key, raw in LEVEL.findall(text)]


def parse_notes(items) -> dict:
    notes = {}
    for item in items or []:
        key, sep, value = item.partition("=")
        if not sep or key not in WANTED_NOTES:
            raise SystemExit(f"--note takes KEY=VALUE with KEY one of {', '.join(WANTED_NOTES)}")
        notes[key] = value.strip()
    return notes


def problems(state: dict) -> list[str]:
    """What is not as it should be. An empty list means ready to measure."""
    out = []
    for uuid, d in state.get("corebrightness", {}).get("displays", {}).items():
        name = "built-in display" if d.get("built_in") else f"display {uuid[:8]}"
        if d.get("true_tone_enabled") or d.get("true_tone_active"):
            out.append(f"True Tone is on ({name}): it can also tint an external display")
        if d.get("night_shift_factor"):
            out.append(f"Night Shift is active now ({name}, factor {d['night_shift_factor']:g})")
        if d.get("auto_brightness"):
            out.append(f"automatic brightness is on ({name})")
        target = d.get("white_target_xy")
        if target and (abs(target[0] - 0.3127) > 0.001 or abs(target[1] - 0.329) > 0.001):
            out.append(f"white point target is {target[0]:.4f}, {target[1]:.4f}, not D65 ({name})")
    if "corebrightness" not in state:
        out.append("True Tone and Night Shift state was not read")
    notes = state.get("notes", {})
    for key, wanted in WANTED_NOTES.items():
        if key not in notes:
            out.append(f"--note {key}=... not given")
        elif wanted is not None and notes[key].lower() != wanted:
            out.append(f"{key} is {notes[key]!r}, it should be {wanted!r}")
    return out


def collect(run=None) -> dict:
    run = run or (lambda cmd: subprocess.run(cmd, capture_output=True, check=False).stdout)
    raw = {name: run(cmd) for name, cmd in COMMANDS.items()}
    state = {"time": dt.datetime.now().isoformat(timespec="seconds")}
    if raw["corebrightness"]:
        state["corebrightness"] = parse_corebrightness(raw["corebrightness"])
    if raw["profiler"]:
        state["modes"] = parse_system_profiler(raw["profiler"].decode(errors="replace"))
    ioreg = raw["ioreg"].decode(errors="replace")
    state["levels"] = parse_levels(ioreg)
    state["link_properties"] = parse_ioreg(ioreg)
    return state


def main(argv=None, run=None, results=RESULTS) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--execute", action="store_true", help="run the three read-only queries")
    parser.add_argument("--note", action="append", metavar="KEY=VALUE")
    args = parser.parse_args(argv)
    notes = parse_notes(args.note)
    if not args.execute:
        print("DRY RUN: nothing was run. With --execute this script would run:")
        for cmd in COMMANDS.values():
            print("  " + " ".join(cmd))
        return 0
    state = collect(run)
    state["notes"] = notes
    state["problems"] = problems(state)
    results.mkdir(parents=True, exist_ok=True)
    path = results / f"{state['time'].replace('-', '').replace(':', '').replace('T', '-')}_mac_state.json"
    path.write_text(json.dumps(state, indent=1) + "\n")
    for line in state["problems"]:
        print(f"NOT READY: {line}")
    print(path)
    return 1 if state["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
