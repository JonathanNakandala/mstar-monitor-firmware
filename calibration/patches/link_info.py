#!/usr/bin/env python3
"""Read what macOS reports about the display link, for measure.py's --link-format.

Without --execute it prints the two commands it would run. With it, it runs `system_profiler SPDisplaysDataType -json` and
`ioreg -lw0 -r -d 6 -c IOMobileFramebufferShim`, which open no window and write nothing, and prints the resolution, the refresh
rate and every ioreg line whose key looks like a pixel encoding, colour depth or colorimetry.

Not verified: that macOS reports the pixel encoding here at all. If nothing matches, look at the monitor's own information page.
"""

import argparse
import json
import re
import subprocess
import sys

COMMANDS = (["system_profiler", "SPDisplaysDataType", "-json"],
            ["ioreg", "-lw0", "-r", "-d", "6", "-c", "IOMobileFramebufferShim"])
KEY = re.compile(r"pixel.?encoding|colou?r.?depth|bits.?per|colou?rimetry|link.?rate|"
                 r"chroma|ycbcr|dynamic.?range", re.I)


def parse_system_profiler(text: str) -> list[dict]:
    """[{name, resolution, refresh_hz}] for each display in system_profiler's JSON."""
    out = []
    for gpu in json.loads(text).get("SPDisplaysDataType", []):
        for d in gpu.get("spdisplays_ndrvs", []):
            mode = d.get("_spdisplays_resolution") or d.get("spdisplays_resolution") or ""
            found = re.search(r"(\d+)\s*x\s*(\d+).*?@\s*([\d.]+)\s*Hz", mode)
            pixels = d.get("_spdisplays_pixels", "")
            px = re.search(r"(\d+)\s*x\s*(\d+)", pixels)
            out.append({"name": d.get("_name", ""),
                        "resolution": f"{px.group(1)}x{px.group(2)}" if px else
                        (f"{found.group(1)}x{found.group(2)}" if found else "unknown"),
                        "refresh_hz": float(found.group(3)) if found else None})
    return out


def parse_ioreg(text: str) -> list[str]:
    """The ioreg property lines whose key mentions encoding, depth, colorimetry and the like."""
    return [line.strip() for line in text.splitlines()
            if '"' in line and "=" in line and KEY.search(line.split("=")[0])]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--execute", action="store_true", help="run the two read-only queries")
    if not parser.parse_args(argv).execute:
        print("DRY RUN: nothing was run. With --execute this script would run:")
        for command in COMMANDS:
            print("  " + " ".join(command))
        return 0
    profiler = subprocess.run(COMMANDS[0], capture_output=True, text=True, check=True).stdout
    ioreg = subprocess.run(COMMANDS[1], capture_output=True, text=True, check=False).stdout
    for d in parse_system_profiler(profiler):
        print(f"display {d['name']}: resolution {d['resolution']} refresh {d['refresh_hz']} Hz")
    lines = parse_ioreg(ioreg)
    print("\n".join(lines) if lines else "no pixel encoding or depth key found in ioreg")
    return 0


if __name__ == "__main__":
    sys.exit(main())
