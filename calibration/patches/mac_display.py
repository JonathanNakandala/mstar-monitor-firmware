#!/usr/bin/env python3
"""The Dell's macOS brightness slider and HDR switch (mac_display.swift), for the measurement scripts.

    mac_display.py status
    mac_display.py brightness 1.0
    mac_display.py hdr on|off

The slider exists only with HDR on: in SDR the brightness reads null and cannot be set. The colour
profile is reported and never changed. Nothing here sends anything to the monitor over DDC.
"""

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "mac_display.swift"
BINARY = HERE / "build/mac_display"


def run_tool(args):
    if not BINARY.exists() or BINARY.stat().st_mtime < SOURCE.stat().st_mtime:
        BINARY.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["swiftc", "-O", str(SOURCE), "-o", str(BINARY)], check=True)
    done = subprocess.run([str(BINARY), *args], capture_output=True, text=True, check=False)
    if done.returncode:
        raise RuntimeError(done.stderr.strip() or f"mac_display exit {done.returncode}")
    return json.loads(done.stdout)


def apply(hdr=None, brightness=None, run=run_tool):
    """Set what is asked, HDR first, and return the state as read back. Raises if it did not take."""
    state = run(["status"])
    if hdr is not None and state["hdr"] != (hdr == "on"):
        state = run(["hdr", hdr])
    if hdr is not None and state["hdr"] != (hdr == "on"):
        raise RuntimeError(f"HDR is not {hdr} after switching")
    if brightness is not None:
        if not state["hdr"]:
            raise RuntimeError("the brightness slider exists only with HDR on")
        state = run(["brightness", f"{brightness:g}"])
        if state["brightness"] is None or abs(state["brightness"] - brightness) > 0.01:
            raise RuntimeError(f"brightness reads {state['brightness']}, wanted {brightness:g}")
    return state


if __name__ == "__main__":
    print(json.dumps(run_tool(sys.argv[1:] or ["status"])))
