"""The monitor's state as far as the menu shows it, and which rows it greys out or leaves out.

The conditions were read in the program and are listed in docs/dell-up2718q/menu-map.md. A row that is not named here is always
enabled. Not modelled: conditions of rows whose code was not followed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ENABLED, GREYED, LEFT_OUT = "enabled", "greyed", "left out"
PRESETS = ["Standard", "ComfortView", "Movie", "Game", "Color Temp.", "Color Space", "Custom Color"]
STANDARD, MOVIE, GAME, BY_TEMPERATURE, BY_SPACE = 0, 2, 3, 4, 5
CALIBRATED = (5, 6)  # colour spaces CAL1 and CAL2


@dataclass
class Monitor:
    """A monitor with one input and factory-like settings, unless told otherwise."""

    input: int = 0  # 0 DP, 1 mDP, 2 HDMI 1, 3 HDMI 2
    second_input: int | None = None  # the input of the other window in PIP or PBP
    pip: str = "off"  # off, pip or pbp
    preset: int = 0  # place in PRESETS
    space: int = 0  # 0 Adobe RGB, 1 sRGB, 2 DCI-P3, 3 BT.2020, 4 BT.709, 5 CAL1, 6 CAL2
    smart_hdr: bool = False
    hdr_signal: bool = False
    backlight_off: bool = False  # switched off by the computer
    usb_hosts: tuple[bool, bool] = (False, False)  # a computer on each USB upstream port
    temperature: int = 2  # 0 to 5: 5000K to 10000K
    info: dict = field(default_factory=dict)  # other texts for the Display Info page, see `info`
    levels: dict[int, int] = field(default_factory=dict)  # window -> value of its bar
    chosen: dict[int, int] = field(default_factory=dict)  # row -> which of its choices

    @property
    def hdr(self) -> bool:
        return self.smart_hdr and self.hdr_signal


MODEL = "Dell UltraSharp 27 Monitor"  # as the title of the menu
MODEL_NUMBER = "UP2718Q"
INPUTS = ["DP", "mDP", "HDMI 1", "HDMI 2"]


def info(m: Monitor) -> dict[str, str]:
    """What the Display Info page says about this state."""
    first, second = INPUTS[m.input], INPUTS[m.second_input] if m.second_input is not None else "--"
    out = {"model": f"Dell {MODEL_NUMBER}", "input": first, "main": first, "sub": second, "current": "3840 x 2160, 60Hz",
           "maximum": "3840 x 2160, 60Hz", "pbp": "Off", "pip": "Off", "dp": "DP1.4", "usb": "--"}
    if m.pip != "off":
        out[m.pip] = "On"
    return out | m.info


# Windows that stand for an input: those of the main menu, of the second PIP/PBP window and of the shortcut.
INPUT_ROWS = {0x88: 0, 0x8B: 1, 0x8E: 2, 0x91: 3, 0x1C0: 0, 0x1C3: 1, 0x1C6: 2, 0x1C9: 3, 0x349: 0, 0x34C: 1, 0x34F: 2, 0x352: 3}


def _brightness(m: Monitor) -> str:
    return GREYED if m.hdr or m.backlight_off else ENABLED


def _pip_only(m: Monitor) -> str:
    return LEFT_OUT if m.pip == "off" else ENABLED


def _not_with_pip(m: Monitor) -> str:
    return ENABLED if m.pip == "off" else GREYED


def _movie_or_game(m: Monitor) -> str:
    return LEFT_OUT if m.preset not in (MOVIE, GAME) else GREYED if m.hdr else ENABLED


RULES = {
    0x2D: lambda m: GREYED if m.preset == BY_SPACE and m.space in CALIBRATED else ENABLED,  # Brightness/Contrast
    0x7F: _brightness,
    0x35E: _brightness,
    0x94: _not_with_pip,
    0xB0: _not_with_pip,
    0xB8: _not_with_pip,
    0x346: _not_with_pip,
    0xA0: _movie_or_game,  # Hue
    0xA2: _movie_or_game,  # Saturation
    0xB6: lambda m: GREYED if m.hdr or m.preset not in (STANDARD, BY_TEMPERATURE) else ENABLED,
    0xCA: _pip_only,
    0xCC: lambda m: LEFT_OUT if m.pip == "off" else GREYED if m.pip == "pbp" else ENABLED,
    0xCE: lambda m: LEFT_OUT if m.pip == "off" else ENABLED if all(m.usb_hosts) else GREYED,
    0xD0: _pip_only,
    0xD2: _pip_only,
    0xD4: _pip_only,
    0x104: lambda m: GREYED if any(m.usb_hosts) else ENABLED,
}


def state_of(window: int, monitor: Monitor) -> str:
    if window in INPUT_ROWS:
        return GREYED if monitor.second_input == INPUT_ROWS[window] else ENABLED
    rule = RULES.get(window)
    return rule(monitor) if rule else ENABLED


def windows_that_are(state: str, monitor: Monitor) -> list[int]:
    return [w for w in (*RULES, *INPUT_ROWS) if state_of(w, monitor) == state]
