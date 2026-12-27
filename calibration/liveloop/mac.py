"""What macOS does to the picture, checked before a calibration starts: the HDR switch and the brightness slider of the monitor.

macOS multiplies every HDR level by a factor that belongs to the slider's position (`--host-scale`). With the slider
somewhere else the loop would calibrate a wrong picture. This only reads; `patches/mac_display.py` can set both."""

import subprocess
import sys

from .link import Stop
from .patches import HOST_SCALE

SLIDER = 0.83  # where HOST_SCALE was found
TOLERANCE = 0.003  # of the slider: about 1 % of light


def add(parser) -> None:
    parser.add_argument("--slider", type=float, metavar="0..1",
                        help=f"the brightness slider position that --host-scale belongs to (default {SLIDER} for {HOST_SCALE})")


def read_status() -> dict:
    from mac_display import run_tool

    return run_tool(["status"])


def wanted_slider(host_scale: float, slider: float | None) -> float:
    if slider is not None:
        return slider
    if host_scale != HOST_SCALE:
        raise Stop(f"--host-scale {host_scale:g} needs --slider: the position of the brightness slider it was found at")
    return SLIDER


def check(host_scale: float, slider: float | None = None, read=read_status, platform: str | None = None) -> None:
    """Stops unless HDR is on and the slider is where the factor was found."""
    if (platform or sys.platform) != "darwin":
        print("Not a Mac: whether HDR is on and how the system scales the levels is NOT checked.")
        return
    wanted = wanted_slider(host_scale, slider)
    try:
        state = read()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e:
        raise Stop(f"cannot read the Mac's HDR switch and brightness slider: {e}") from e
    if not state.get("hdr"):
        raise Stop("HDR is off for this monitor in macOS: turn on System Settings > Displays > High Dynamic Range")
    now = state.get("brightness")
    if now is None:
        raise Stop("macOS gives no brightness for this monitor, so the light level of the patches is not known")
    if abs(now - wanted) > TOLERANCE:
        raise Stop(f"the Mac's brightness slider for this monitor is at {now:.3f}, and --host-scale {host_scale:g} belongs to "
                   f"{wanted:g}. Set it with: python calibration/patches/mac_display.py brightness {wanted:g}")
